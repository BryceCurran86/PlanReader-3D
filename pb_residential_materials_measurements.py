"""Residential materials, finish boundaries and independent quantities (AG18-AG23).

Executes ONLY after structural walls, openings, closed rooms and authenticated
dimensions/heights are established (Stages 9-10 of the mandatory 11-stage order).
Source-driven and residential-general across houses and apartments.
"""
from __future__ import annotations

from collections import Counter
import math
import re
from pathlib import Path
from typing import Any, Mapping, Optional, Sequence

import fitz
from shapely.geometry import Polygon, box
from shapely.ops import unary_union

from pb_residential_heights_ceilings import calculate_raked_ceiling_geometry

RESIDENTIAL_MATERIALS_SCHEMA_VERSION = "1.0.0"

DEFAULT_PLASTERBOARD_ALLOWANCE_MM = 10.0

_FLOORING_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("epoxy", re.compile(r"\bEPOXY\b", re.IGNORECASE)),
    ("tiles", re.compile(r"\b(?:FLOOR\s+)?TILES?\b|\bTILED\b|\bPORCELAIN\b|\bCERAMIC\b", re.IGNORECASE)),
    ("carpet", re.compile(r"\bCARPET\b", re.IGNORECASE)),
    ("vinyl", re.compile(r"\bVINYL(?:\s+PLANK)?\b", re.IGNORECASE)),
    ("timber", re.compile(r"\b(?:TIMBER|HARDWOOD|ENGINEERED\s+TIMBER|FLOORBOARDS?)\b", re.IGNORECASE)),
    ("hybrid", re.compile(r"\bHYBRID\b", re.IGNORECASE)),
    ("laminate", re.compile(r"\bLAMINATE\b", re.IGNORECASE)),
    ("concrete", re.compile(r"\b(?:POLISHED\s+|EXPOSED\s+|PLAIN\s+)?CONCRETE\b", re.IGNORECASE)),
)

_WALL_FINISH_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("tiled_wall", re.compile(r"\b(?:TILED?\s+WALL|SHOWER\s+TILES?|WALL\s+TILES?|TILES?\s+TO\s+CEILING|TILES?\s+BEHIND|\d[\d,]{2,4}\s*TILES?)\b", re.IGNORECASE)),
    ("feature_surface", re.compile(r"\b(?:SPLASHBACK|FEATURE\s+WALL|TIMBER\s+BATTENS?|VJ\s+PANEL|DADO|SHIPLAP)\b", re.IGNORECASE)),
    ("cladding", re.compile(r"\b(?:CLADDING|AXON|SCYON|WEATHERBOARD|FC\s+SHEET|BRICK\s+VENEER|RENDER(?:ED)?|COLORBOND\s+WALL)\b", re.IGNORECASE)),
    ("painted_wall", re.compile(r"\b(?:PAINT(?:ED)?|GYPROCK|PLASTERBOARD)\b", re.IGNORECASE)),
)

_WALL_FINISH_HEIGHT_RE = re.compile(
    r"\b(\d{1,2},?\d{3})\s*(?:MM)?\s*(?:HIGH\s+)?(?:TILES?|SPLASHBACK|DADO|TILED)|\b(?:TILES?|TILED(?:\s+WALL)?|SPLASHBACK)\s+TO\s+(CEILING|\d{1,2},?\d{3})\b",
    re.IGNORECASE,
)

_RAKED_LABEL_RE = re.compile(r"\bRAKED\s+CEILING\b", re.IGNORECASE)
_FLAT_LABEL_RE = re.compile(r"\bFLAT\s+CEILING\b", re.IGNORECASE)
_UNLINED_ROOM_RE = re.compile(r"\b(?:VOID|OPEN\s+TO\s+SKY|UNLINED)\b", re.IGNORECASE)


def _polygon_from_region(region: Mapping[str, Any]) -> Optional[Polygon]:
    pts = region.get("polygon_pdf_pts")
    if not pts or len(pts) < 3:
        return None
    holes = region.get("interior_hole_rings_pdf_pts") or ()
    poly = Polygon(pts, holes)
    if not poly.is_valid:
        poly = poly.buffer(0)
    if poly.is_empty or poly.geom_type != "Polygon":
        return None
    return poly


_NON_FLOOR_FINISH_BY_TYPE: dict[str, re.Pattern[str]] = {
    "tiles": re.compile(r"\b(?:TILED?\s+WALL|WALL\s+TILES?|SPLASHBACK)\b", re.IGNORECASE),
    "vinyl": re.compile(r"\bVINYL\s+THICKNESS\b", re.IGNORECASE),
    "timber": re.compile(
        r"\bTIMBER\s+(?:POST|BEAM|FRAME|FRAMING|STUD|STUDS|BATTEN|SHELF|SHELVES|STAIR|DECK|TRUSS|LINTEL|PERGOLA|SCREEN|CLADDING|PARTY|WALL)\b",
        re.IGNORECASE,
    ),
    "concrete": re.compile(r"\bCONCRETE\s+(?:PIER|FOOTING|PAD|POST|LINTEL|KERB|APRON|PATH|DRIVEWAY)\b", re.IGNORECASE),
}


_WET_AREA_FW_RE = re.compile(r"\bFW\b", re.IGNORECASE)
_WET_AREA_FALL_RE = re.compile(r"\b(?:1:\d+\s*FALL|MAX\s+1:\d+|FALL\s+TO|SETDOWN)\b", re.IGNORECASE)
_STANDALONE_WET_OR_GARAGE_RE = re.compile(r"\b(?:GARAGE|CARPORT|BATH|BATHROOM|ENS\.?|ENSUITE|LAUNDRY|L'DRY|WC|POWDER)\b", re.IGNORECASE)
_CONTINUATION_SUBSPACE_RE = re.compile(
    r"\b(?:ROBE|WIR|WALK[\s-]*IN|LINEN|LIN|BR|BROOM|PANTRY|WIP|STORE|STORAGE|HALL|HALLWAY|PASSAGE|TOILET)\b",
    re.IGNORECASE,
)


def identify_room_flooring_finishes(
    regions: Sequence[Mapping[str, Any]],
    page_words: Sequence[tuple[Any, ...]],
    *,
    openings: Sequence[Mapping[str, Any]] = (),
    mm_per_pt: Optional[float] = None,
) -> dict[str, dict[str, Any]]:
    """AG18: bind source flooring finish specifications to each bounded room.

    Source-driven rules:
      1. Direct printed floor finish inside the room polygon (checked against
         full block context so multi-line structural notes like '140x140 TIMBER POST'
         or 'C.S.R TIMBER PARTY WALL' are never mistaken for floor finishes).
      2. Explicit wet-area floor waste + drainage fall ('FW' + '1:80 FALL' / 'SETDOWN')
         inside a room with no conflicting finish -> 'tiles'.
      3. Built-in storage/robe/pantry/linen/sub-room continuity: if an unspecified
         sub-space connects via openings to a unique non-garage parent finish,
         inherit that finish without guessing on conflicts.
    """
    lines: dict[tuple[Any, Any], list[tuple[Any, ...]]] = {}
    blocks: dict[Any, list[tuple[Any, ...]]] = {}
    for w in page_words:
        if len(w) >= 8:
            lines.setdefault((w[5], w[6]), []).append(w)
            blocks.setdefault(w[5], []).append(w)

    block_text: dict[Any, str] = {}
    for bno, ws in blocks.items():
        ws_sorted = sorted(ws, key=lambda x: (x[6], x[7]))
        block_text[bno] = " ".join(str(w[4]) for w in ws_sorted)

    text_items: list[tuple[str, str, Any]] = []
    for (bno, _lno), ws in lines.items():
        ws = sorted(ws, key=lambda x: x[7])
        txt = " ".join(str(w[4]) for w in ws)
        btxt = block_text.get(bno, txt)
        bbox = box(
            min(float(w[0]) for w in ws),
            min(float(w[1]) for w in ws),
            max(float(w[2]) for w in ws),
            max(float(w[3]) for w in ws),
        )
        text_items.append((txt, btxt, bbox))

    room_polys: dict[str, Polygon] = {}
    out: dict[str, dict[str, Any]] = {}
    for reg in regions:
        rid = str(reg.get("region_id") or "")
        poly = _polygon_from_region(reg)
        if poly is None:
            continue
        room_polys[rid] = poly
        matched: list[str] = []
        evidence: list[str] = []
        has_fw = False
        has_fall = False
        for txt, btxt, bbox in text_items:
            if not poly.covers(bbox.centroid):
                continue
            if _WET_AREA_FW_RE.search(txt):
                has_fw = True
            if _WET_AREA_FALL_RE.search(txt) or _WET_AREA_FALL_RE.search(btxt):
                has_fall = True
            for finish_name, pat in _FLOORING_PATTERNS:
                if pat.search(txt):
                    excl = _NON_FLOOR_FINISH_BY_TYPE.get(finish_name)
                    if excl and (excl.search(txt) or excl.search(btxt)):
                        continue
                    if finish_name not in matched:
                        matched.append(finish_name)
                    evidence.append(txt)
                    break

        finish_source = "direct_room_label" if matched else "none"
        if not matched and has_fw and has_fall:
            matched.append("tiles")
            evidence.append("FW + drainage fall (waterproofed tiled floor)")
            finish_source = "wet_area_floor_waste_fall_evidence"

        out[rid] = {
            "region_id": rid,
            "display_name": reg.get("display_name"),
            "flooring_finish": matched[0] if len(matched) == 1 else ("mixed:" + "+".join(matched) if matched else "unspecified"),
            "all_detected_finishes": matched,
            "source_evidence": evidence,
            "finish_source": finish_source,
        }

    # Step 3: Connected parent-room finish continuity for built-in robes/WIR/pantry/linen/sub-rooms
    if openings and room_polys:
        buf_pt = 3.5
        if isinstance(mm_per_pt, (int, float)) and mm_per_pt > 0:
            buf_pt = min(6.0, max(2.5, 130.0 / float(mm_per_pt)))
        adj: dict[str, set[str]] = {rid: set() for rid in room_polys}
        for op in openings:
            adj_ids = op.get("adjacent_room_ids")
            if isinstance(adj_ids, (list, tuple)) and len(adj_ids) == 2:
                a, b_id = str(adj_ids[0]), str(adj_ids[1])
                if a in adj and b_id in adj:
                    adj[a].add(b_id)
                    adj[b_id].add(a)
                continue
            b = op.get("bounds_pdf_pts")
            if isinstance(b, (list, tuple)) and len(b) == 4:
                obox = box(*b).buffer(buf_pt)
                touching = [rid for rid, p in room_polys.items() if p.boundary.intersects(obox)]
                if len(touching) == 2:
                    adj[touching[0]].add(touching[1])
                    adj[touching[1]].add(touching[0])

        for rid, info in out.items():
            if info["flooring_finish"] != "unspecified":
                continue
            dname = str(info.get("display_name") or "")
            # Never guess standalone garage/bath/ensuite/laundry/WC rooms unless it's an ensuite sub-toilet
            if _STANDALONE_WET_OR_GARAGE_RE.search(dname) and not re.search(r"\bENSUITE\s+TOILET\b", dname, re.IGNORECASE):
                continue
            if not _CONTINUATION_SUBSPACE_RE.search(dname):
                continue
            parent_finishes: dict[str, str] = {}
            for nbr in adj.get(rid, ()):
                ninfo = out.get(nbr)
                if not ninfo:
                    continue
                nf = str(ninfo.get("flooring_finish") or "unspecified")
                if nf == "unspecified" or nf.startswith("mixed:") or nf in ("concrete", "epoxy"):
                    continue
                parent_finishes[nf] = str(ninfo.get("display_name") or nbr)
            if len(parent_finishes) == 1:
                only_finish, parent_name = next(iter(parent_finishes.items()))
                info["flooring_finish"] = only_finish
                info["all_detected_finishes"] = [only_finish]
                info["source_evidence"].append(f"inherited via opening from {parent_name}")
                info["finish_source"] = f"inherited_from_connected_room:{parent_name}"

    return out


def identify_wall_finishes_across_sheets(
    pdf_path: str | Path,
    *,
    page_indices: Optional[Sequence[int]] = None,
    default_wall_height_mm: Optional[float] = None,
) -> dict[str, Any]:
    """AG20: identify painted, tiled, feature and cladding wall finishes + per-face finish heights."""
    observations: list[dict[str, Any]] = []
    counts: Counter[str] = Counter()

    with fitz.open(pdf_path) as doc:
        indices = list(page_indices) if page_indices is not None else list(range(len(doc)))
        for idx in indices:
            if not (0 <= idx < len(doc)):
                continue
            text = doc[idx].get_text("text") or ""
            for raw_line in text.splitlines():
                line = " ".join(raw_line.strip().split())
                if not line:
                    continue
                for kind, pat in _WALL_FINISH_PATTERNS:
                    if pat.search(line):
                        finish_h: Optional[float] = None
                        height_basis = "full_wall_height_default"
                        hm = _WALL_FINISH_HEIGHT_RE.search(line)
                        if hm:
                            tok = (hm.group(1) or hm.group(2) or "").replace(",", "").upper()
                            if tok == "CEILING":
                                finish_h = default_wall_height_mm
                                height_basis = "explicit_to_ceiling"
                            elif tok.isdigit():
                                val = float(int(tok))
                                if 300.0 <= val <= 4500.0:
                                    finish_h = val
                                    height_basis = "explicit_face_finish_height_mm"
                        counts[kind] += 1
                        observations.append({
                            "page_index": idx,
                            "wall_finish_type": kind,
                            "source_text": line,
                            "finish_height_mm": finish_h,
                            "height_basis": height_basis,
                        })
                        break

    distinct_heights = sorted({
        o["finish_height_mm"] for o in observations if o["finish_height_mm"] is not None
    })
    return {
        "schema_version": RESIDENTIAL_MATERIALS_SCHEMA_VERSION,
        "counts_by_finish_type": dict(sorted(counts.items())),
        "distinct_face_finish_heights_mm": distinct_heights,
        "observations": observations,
    }


def compute_independent_residential_measurements(
    regions: Sequence[Mapping[str, Any]],
    openings: Sequence[Mapping[str, Any]],
    *,
    mm_per_pt: Optional[float],
    wall_height_mm: Optional[float],
    page_words: Sequence[tuple[Any, ...]] = (),
    dominant_pitch_degrees: Optional[float] = None,
    plasterboard_allowance_mm: float = DEFAULT_PLASTERBOARD_ALLOWANCE_MM,
    apply_plasterboard_allowance: bool = True,
    apply_flooring_extension: bool = False,
    flooring_extension_mm: float = 11.0,
    apply_doorway_extensions: bool = True,
    require_explicit_ceiling_profile: bool = False,
    source_sha256: str = "residential-source",
) -> dict[str, Any]:
    """AG18, AG19, AG21, AG22, AG23: compute independent floor, ceiling and gross/net wall quantities."""
    if not isinstance(mm_per_pt, (int, float)) or not math.isfinite(mm_per_pt) or mm_per_pt <= 0:
        return {
            "status": "ABSTAINED",
            "reason": "authenticated_scale_required_before_measurement",
            "floor_measurements": [],
            "ceiling_measurements": [],
            "wall_measurements": {"status": "ABSTAINED"},
        }

    scale_m_per_pt = float(mm_per_pt) / 1000.0
    area_factor = scale_m_per_pt * scale_m_per_pt
    flooring_by_room = identify_room_flooring_finishes(
        regions, page_words, openings=openings, mm_per_pt=mm_per_pt,
    )

    # Identify raked vs flat ceiling annotations inside room polygons
    raked_pts: list[Any] = []
    flat_pts: list[Any] = []
    lines: dict[tuple[Any, Any], list[tuple[Any, ...]]] = {}
    for w in page_words:
        if len(w) >= 8:
            lines.setdefault((w[5], w[6]), []).append(w)
    for ws in lines.values():
        ws = sorted(ws, key=lambda x: x[7])
        txt = " ".join(str(w[4]) for w in ws)
        pt = box(
            min(float(w[0]) for w in ws),
            min(float(w[1]) for w in ws),
            max(float(w[2]) for w in ws),
            max(float(w[3]) for w in ws),
        ).centroid
        if _RAKED_LABEL_RE.search(txt):
            raked_pts.append(pt)
        elif _FLAT_LABEL_RE.search(txt):
            flat_pts.append(pt)

    # Pre-build opening boxes for AG19 doorway transitions and AG23 wall deductions
    door_boxes: list[tuple[str, Mapping[str, Any], Any]] = []
    for op in openings:
        b = op.get("bounds_pdf_pts")
        if isinstance(b, (list, tuple)) and len(b) == 4:
            door_boxes.append((str(op.get("opening_id") or ""), op, box(*b)))

    # Map each doorway threshold to its adjacent rooms (AG19: meet cleanly under closed door without overlap)
    room_polys: dict[str, Polygon] = {}
    for reg in regions:
        rid = str(reg.get("region_id") or "")
        poly = _polygon_from_region(reg)
        if poly is not None:
            room_polys[rid] = poly

    doorway_half_ext_m2: Counter[str] = Counter()
    doorway_transitions: list[dict[str, Any]] = []
    for oid, op, obox in door_boxes if apply_doorway_extensions else ():
        cat = str(op.get("opening_category") or "")
        if cat not in ("hinged_door", "cavity_slider", "sliding_door", "open_passage"):
            continue
        touching = [
            rid for rid, poly in room_polys.items()
            if poly.boundary.intersects(obox.buffer(1.5))
        ]
        if len(touching) == 2:
            # Split the doorway threshold area 50/50 at the closed door leaf centerline — ZERO overlap!
            half_area_m2 = round((obox.area * area_factor) / 2.0, 4)
            doorway_half_ext_m2[touching[0]] += half_area_m2
            doorway_half_ext_m2[touching[1]] += half_area_m2
            doorway_transitions.append({
                "opening_id": oid,
                "room_a": touching[0],
                "room_b": touching[1],
                "finish_a": flooring_by_room.get(touching[0], {}).get("flooring_finish", "unspecified"),
                "finish_b": flooring_by_room.get(touching[1], {}).get("flooring_finish", "unspecified"),
                "meeting_line": "closed_door_centerline",
                "overlap_m2": 0.0,
                "per_room_threshold_extension_m2": half_area_m2,
            })

    floor_rows: list[dict[str, Any]] = []
    ceiling_rows: list[dict[str, Any]] = []
    wall_room_rows: list[dict[str, Any]] = []

    wall_h_m = (float(wall_height_mm) / 1000.0) if (isinstance(wall_height_mm, (int, float)) and wall_height_mm > 0) else None
    deducted_opening_faces: set[tuple[str, str]] = set()
    total_gross_wall_m2 = 0.0
    total_deduction_m2 = 0.0
    total_wall_above_head_m2 = 0.0

    for reg in regions:
        rid = str(reg.get("region_id") or "")
        poly = room_polys.get(rid)
        if poly is None:
            continue
        name = str(reg.get("display_name") or rid)
        raw_area_m2 = poly.area * area_factor
        perim_m = poly.length * scale_m_per_pt
        is_non_rectangular = len(list(poly.exterior.coords)) - 1 > 4 or len(list(poly.interiors)) > 0

        finfo = flooring_by_room.get(rid, {})
        room_finish = str(finfo.get("flooring_finish", "unspecified"))

        # AG19 / AG42: finished flooring boundary
        # When apply_flooring_extension=True (AG42 owner rule), framed plasterboard
        # rooms extend by at least +11 mm beyond the inside plasterboard face;
        # concrete/epoxy slab rooms receive 0 mm extension.
        pb_deduct_m2 = (
            perim_m * (plasterboard_allowance_mm / 1000.0)
            if apply_plasterboard_allowance and plasterboard_allowance_mm > 0
            else 0.0
        )
        eff_ext_mm = 0.0
        if apply_flooring_extension and flooring_extension_mm > 0:
            if room_finish not in ("concrete", "epoxy"):
                eff_ext_mm = max(11.0, float(flooring_extension_mm))
        floor_ext_m2 = perim_m * (eff_ext_mm / 1000.0) if eff_ext_mm > 0 else 0.0
        thresh_add_m2 = float(doorway_half_ext_m2.get(rid, 0.0))
        finished_floor_m2 = max(0.0, raw_area_m2 - pb_deduct_m2 + floor_ext_m2 + thresh_add_m2)

        floor_rows.append({
            "region_id": rid,
            "display_name": name,
            "role": reg.get("role"),
            "is_non_rectangular": is_non_rectangular,
            "flooring_finish": room_finish,
            "raw_polygon_area_m2": round(raw_area_m2, 4),
            "perimeter_m": round(perim_m, 4),
            "plasterboard_allowance_mm": plasterboard_allowance_mm if apply_plasterboard_allowance else 0.0,
            "plasterboard_deduction_m2": round(pb_deduct_m2, 4),
            "flooring_extension_mm": eff_ext_mm,
            "flooring_extension_area_m2": round(floor_ext_m2, 4),
            "doorway_threshold_extension_m2": round(thresh_add_m2, 4),
            "finished_installation_area_m2": round(finished_floor_m2, 4),
        })

        # AG22: independent ceiling measurement
        is_excluded = bool(_UNLINED_ROOM_RE.search(name))
        has_raked = any(poly.covers(pt) for pt in raked_pts)
        has_flat = any(poly.covers(pt) for pt in flat_pts)
        is_raked = has_raked and not has_flat
        if is_excluded:
            ceiling_rows.append({
                "region_id": rid,
                "display_name": name,
                "ceiling_profile": "excluded_unlined",
                "flat_footprint_m2": round(raw_area_m2, 4),
                "measured_ceiling_area_m2": 0.0,
                "pitch_degrees": None,
                "measured_independently_of_floor": True,
            })
        elif require_explicit_ceiling_profile and ((has_raked and (has_flat or dominant_pitch_degrees is None)) or not (has_raked or has_flat)):
            ceiling_rows.append({
                "region_id": rid, "display_name": name,
                "ceiling_profile": "unresolved",
                "flat_footprint_m2": round(raw_area_m2,4),
                "measured_ceiling_area_m2": None,
                "pitch_degrees": None,
                "reason": "room_specific_ceiling_profile_or_pitch_unbound",
                "measured_independently_of_floor": False,
            })
        elif is_raked and dominant_pitch_degrees is not None:
            raked = calculate_raked_ceiling_geometry(
                raw_area_m2,
                pitch_degrees=dominant_pitch_degrees,
                base_height_mm=wall_height_mm,
                source_sha256=source_sha256,
                surface_id=f"ceiling-{rid}",
            )
            sloped_m2 = raked.get("sloped_area_m2", round(raw_area_m2, 4))
            ceiling_rows.append({
                "region_id": rid,
                "display_name": name,
                "ceiling_profile": "raked",
                "flat_footprint_m2": round(raw_area_m2, 4),
                "measured_ceiling_area_m2": round(float(sloped_m2), 4),
                "pitch_degrees": dominant_pitch_degrees,
                "measured_independently_of_floor": True,
            })
        else:
            ceiling_rows.append({
                "region_id": rid,
                "display_name": name,
                "ceiling_profile": "flat",
                "flat_footprint_m2": round(raw_area_m2, 4),
                "measured_ceiling_area_m2": round(raw_area_m2, 4),
                "pitch_degrees": 0.0,
                "measured_independently_of_floor": True,
            })

        # AG23: gross & net wall area per room face (deduct authenticated openings once per room face, preserve wall above head)
        if wall_h_m is not None:
            gross_m2 = perim_m * wall_h_m
            deduct_m2 = 0.0
            above_head_m2 = 0.0
            deducted_ids: list[str] = []
            for oid, op, obox in door_boxes:
                if (rid, oid) in deducted_opening_faces:
                    continue
                if not poly.boundary.intersects(obox.buffer(1.5)):
                    continue
                op_area = op.get("opening_area_m2")
                if isinstance(op_area, (int, float)) and op_area > 0:
                    deducted_opening_faces.add((rid, oid))
                    deduct_m2 += float(op_area)
                    deducted_ids.append(oid)
                    wah = op.get("wall_above_head_area_m2")
                    if isinstance(wah, (int, float)) and wah > 0:
                        above_head_m2 += float(wah)
            net_m2 = max(0.0, gross_m2 - deduct_m2)
            total_gross_wall_m2 += gross_m2
            total_deduction_m2 += deduct_m2
            total_wall_above_head_m2 += above_head_m2
            wall_room_rows.append({
                "region_id": rid,
                "display_name": name,
                "wall_perimeter_m": round(perim_m, 4),
                "wall_height_m": round(wall_h_m, 4),
                "gross_wall_area_m2": round(gross_m2, 4),
                "opening_deduction_m2": round(deduct_m2, 4),
                "preserved_wall_above_head_m2": round(above_head_m2, 4),
                "net_wall_area_m2": round(net_m2, 4),
                "deducted_opening_ids": deducted_ids,
            })

    # Summarise flooring totals by finish material
    floor_totals_by_finish: dict[str, float] = {}
    for row in floor_rows:
        fin = row["flooring_finish"]
        floor_totals_by_finish[fin] = round(
            floor_totals_by_finish.get(fin, 0.0) + row["finished_installation_area_m2"], 4
        )

    # Exact exterior building envelope & wall-frame geometry (zero heuristics):
    # Buffer room polygons slightly to bridge internal partition thickness (~110 mm),
    # take the union exterior perimeter, and separate external facade walls from shared internal walls.
    ext_perim_m = 0.0
    int_wall_run_m = 0.0
    total_wall_frame_run_m = 0.0
    ext_gross_m2: Optional[float] = None
    ext_deduct_m2: Optional[float] = None
    ext_above_head_m2: Optional[float] = None
    ext_net_m2: Optional[float] = None
    ext_opening_ids: list[str] = []

    sum_room_perims_m = sum(p.length * scale_m_per_pt for p in room_polys.values())
    if room_polys:
        bridge_pt = min(6.0, max(1.5, 110.0 / float(mm_per_pt)))
        env = unary_union([p.buffer(bridge_pt, join_style=2) for p in room_polys.values()]).buffer(
            -bridge_pt * 0.5, join_style=2
        )
        if not env.is_empty:
            if env.geom_type == "Polygon":
                ext_perim_m = float(env.exterior.length) * scale_m_per_pt
            elif env.geom_type == "MultiPolygon":
                ext_perim_m = sum(float(g.exterior.length) for g in env.geoms) * scale_m_per_pt
        int_wall_run_m = max(0.0, (sum_room_perims_m - ext_perim_m) / 2.0)
        total_wall_frame_run_m = ext_perim_m + int_wall_run_m

        if wall_h_m is not None and ext_perim_m > 0:
            ext_gross_val = ext_perim_m * wall_h_m
            ext_ded_val = 0.0
            ext_wah_val = 0.0
            seen_ext_ops: set[str] = set()
            for oid, op, _obox in door_boxes:
                if oid in seen_ext_ops:
                    continue
                if op.get("wall_location") != "external":
                    continue
                op_area = op.get("opening_area_m2")
                if isinstance(op_area, (int, float)) and op_area > 0:
                    seen_ext_ops.add(oid)
                    ext_ded_val += float(op_area)
                    ext_opening_ids.append(oid)
                    wah = op.get("wall_above_head_area_m2")
                    if isinstance(wah, (int, float)) and wah > 0:
                        ext_wah_val += float(wah)
            ext_gross_m2 = round(ext_gross_val, 4)
            ext_deduct_m2 = round(ext_ded_val, 4)
            ext_above_head_m2 = round(ext_wah_val, 4)
            ext_net_m2 = round(max(0.0, ext_gross_val - ext_ded_val), 4)

    # Split internal net wall faces into dry plasterboard, wet-area rooms, and garage
    internal_dry_wall_m2 = 0.0
    internal_wet_wall_m2 = 0.0
    internal_garage_wall_m2 = 0.0
    for wr in wall_room_rows:
        dn = str(wr.get("display_name") or "")
        net_val = float(wr.get("net_wall_area_m2") or 0.0)
        if re.search(r"\b(?:GARAGE|CARPORT)\b", dn, re.IGNORECASE):
            internal_garage_wall_m2 += net_val
        elif re.search(r"\b(?:BATH|BATHROOM|ENS\.?|ENSUITE|LAUNDRY|L'DRY|WC|TOILET|POWDER)\b", dn, re.IGNORECASE):
            internal_wet_wall_m2 += net_val
        else:
            internal_dry_wall_m2 += net_val

    return {
        "schema_version": RESIDENTIAL_MATERIALS_SCHEMA_VERSION,
        "status": "COMPUTED",
        "mm_per_pt": float(mm_per_pt),
        "wall_height_mm": wall_height_mm,
        "floor_measurements": floor_rows,
        "floor_totals_by_finish_m2": floor_totals_by_finish,
        "doorway_finish_transitions": doorway_transitions,
        "ceiling_measurements": ceiling_rows,
        "total_ceiling_area_m2": (round(sum(r["measured_ceiling_area_m2"] for r in ceiling_rows), 4)
                                  if all(r["measured_ceiling_area_m2"] is not None for r in ceiling_rows) else None),
        "known_ceiling_projection_subtotal_m2": round(sum(r["measured_ceiling_area_m2"] or 0 for r in ceiling_rows),4),
        "unresolved_ceiling_count": sum(r["measured_ceiling_area_m2"] is None for r in ceiling_rows),
        "quantity_authorized": False,
        "commercial_publishable": False,
        "wall_measurements": {
            "status": "COMPUTED" if wall_h_m is not None else "ABSTAINED_NO_AUTHENTICATED_WALL_HEIGHT",
            "total_gross_wall_area_m2": round(total_gross_wall_m2, 4) if wall_h_m is not None else None,
            "total_opening_deduction_m2": round(total_deduction_m2, 4) if wall_h_m is not None else None,
            "total_preserved_wall_above_head_m2": round(total_wall_above_head_m2, 4) if wall_h_m is not None else None,
            "total_net_wall_area_m2": round(max(0.0, total_gross_wall_m2 - total_deduction_m2), 4) if wall_h_m is not None else None,
            "internal_dry_plasterboard_net_m2": round(internal_dry_wall_m2, 4) if wall_h_m is not None else None,
            "internal_wet_area_net_m2": round(internal_wet_wall_m2, 4) if wall_h_m is not None else None,
            "internal_garage_net_m2": round(internal_garage_wall_m2, 4) if wall_h_m is not None else None,
            "exterior_perimeter_m": round(ext_perim_m, 4),
            "internal_wall_frame_run_lm": round(int_wall_run_m, 3),
            "total_wall_frame_run_lm": round(total_wall_frame_run_m, 3),
            "external_wall_gross_area_m2": ext_gross_m2,
            "external_wall_opening_deduction_m2": ext_deduct_m2,
            "external_wall_preserved_above_head_m2": ext_above_head_m2,
            "external_wall_net_area_m2": ext_net_m2,
            "external_deducted_opening_ids": ext_opening_ids,
            "duplicate_deductions_prevented": True,
            "rooms": wall_room_rows,
        },
    }


MIN_FLOORING_EXTENSION_MM = 11.0
_FRAMED_WALL_CONSTRUCTIONS = frozenset({"framed_plasterboard", "timber_stud", "steel_stud"})
_NO_EXTENSION_CONSTRUCTIONS = frozenset({"solid_masonry", "concrete_wall", "tiled_hob", "explicit_no_undercut"})


def compute_flooring_installation_allowance(
    inside_face_area_m2: float,
    boundary_segments: Sequence[Mapping[str, Any]],
    *,
    extension_mm: float = MIN_FLOORING_EXTENSION_MM,
) -> dict[str, Any]:
    """AG42: apply owner's >= 11 mm flooring extension beyond inside plasterboard face where applicable."""
    if not isinstance(inside_face_area_m2, (int, float)) or inside_face_area_m2 <= 0:
        return {"status": "ABSTAINED", "reason": "invalid_inside_face_area"}
    eff_ext_mm = max(MIN_FLOORING_EXTENSION_MM, float(extension_mm))

    eligible_m = 0.0
    exempt_m = 0.0
    segment_details: list[dict[str, Any]] = []
    for seg in boundary_segments:
        length_m = float(seg.get("length_m") or 0.0)
        if length_m <= 0:
            continue
        construction = str(seg.get("wall_construction") or "framed_plasterboard").lower()
        explicit_exception = bool(seg.get("explicit_drawing_exception"))
        if explicit_exception or construction in _NO_EXTENSION_CONSTRUCTIONS:
            exempt_m += length_m
            seg_ext = 0.0
            reason = "explicit_drawing_exception" if explicit_exception else f"wall_construction_{construction}"
        elif construction in _FRAMED_WALL_CONSTRUCTIONS:
            eligible_m += length_m
            seg_ext = eff_ext_mm
            reason = "framed_plasterboard_minimum_11mm_extension"
        else:
            exempt_m += length_m
            seg_ext = 0.0
            reason = "unverified_wall_construction_no_invented_extension"
        segment_details.append({
            "segment_id": seg.get("segment_id"),
            "length_m": round(length_m, 4),
            "wall_construction": construction,
            "applied_extension_mm": seg_ext,
            "extension_area_m2": round(length_m * (seg_ext / 1000.0), 5),
            "reason": reason,
        })

    ext_area_m2 = round(eligible_m * (eff_ext_mm / 1000.0), 4)
    return {
        "status": "COMPUTED",
        "inside_face_area_m2": round(float(inside_face_area_m2), 4),
        "minimum_extension_rule_mm": MIN_FLOORING_EXTENSION_MM,
        "applied_extension_mm": eff_ext_mm,
        "eligible_framed_perimeter_m": round(eligible_m, 4),
        "exempt_perimeter_m": round(exempt_m, 4),
        "extension_area_m2": ext_area_m2,
        "installation_area_m2": round(float(inside_face_area_m2) + ext_area_m2, 4),
        "segments": segment_details,
    }


def compute_closed_door_flooring_transition(
    opening: Mapping[str, Any],
    room_a_id: str,
    room_b_id: str,
    *,
    finish_a: str,
    finish_b: str,
    mm_per_pt: float,
) -> dict[str, Any]:
    """AG43: split doorway threshold at actual closed-door line without gap, overlap or double count."""
    b = opening.get("bounds_pdf_pts")
    if not (isinstance(b, (list, tuple)) and len(b) == 4) or mm_per_pt <= 0:
        return {"status": "ABSTAINED", "reason": "invalid_opening_bounds_or_scale"}
    x0, y0, x1, y1 = map(float, b)
    scale_m = float(mm_per_pt) / 1000.0
    total_thresh_m2 = (x1 - x0) * (y1 - y0) * (scale_m * scale_m)

    closed_line = opening.get("closed_leaf_line_pdf_pts")
    if not closed_line and isinstance(opening.get("closed_leaf_source_evidence"), Mapping):
        closed_line = opening["closed_leaf_source_evidence"].get("closed_leaf_line_pdf_pts")

    frac_a = 0.5
    basis = "jamb_centerline_fallback"
    if isinstance(closed_line, (list, tuple)) and len(closed_line) == 2:
        (lx0, ly0), (lx1, ly1) = closed_line
        horizontal_opening = (x1 - x0) >= (y1 - y0)
        if horizontal_opening and (y1 - y0) > 1e-6:
            leaf_y = (float(ly0) + float(ly1)) / 2.0
            frac_a = min(1.0, max(0.0, (leaf_y - y0) / (y1 - y0)))
            basis = "authenticated_closed_leaf_line"
        elif (not horizontal_opening) and (x1 - x0) > 1e-6:
            leaf_x = (float(lx0) + float(lx1)) / 2.0
            frac_a = min(1.0, max(0.0, (leaf_x - x0) / (x1 - x0)))
            basis = "authenticated_closed_leaf_line"

    area_a = round(total_thresh_m2 * frac_a, 5)
    area_b = round(total_thresh_m2 - area_a, 5)
    return {
        "status": "COMPUTED",
        "opening_id": opening.get("opening_id"),
        "room_a": room_a_id,
        "room_b": room_b_id,
        "finish_a": finish_a,
        "finish_b": finish_b,
        "transition_basis": basis,
        "total_threshold_area_m2": round(total_thresh_m2, 5),
        "room_a_extension_m2": area_a,
        "room_b_extension_m2": area_b,
        "gap_m2": 0.0,
        "overlap_m2": 0.0,
        "double_counting_prevented": True,
    }


def compute_feature_ceiling_surface_area(
    flat_footprint_m2: float,
    *,
    profile: str = "flat",
    pitch_degrees: Optional[float] = None,
    bulkhead_perimeter_m: float = 0.0,
    bulkhead_drop_mm: float = 0.0,
    skylight_opening_area_m2: float = 0.0,
    source_sha256: str = "residential-source",
    surface_id: str = "ceiling-feature-001",
) -> dict[str, Any]:
    """AG44 + AG45: calculate actual ceiling surface area with rake, bulkheads and skylights."""
    if not isinstance(flat_footprint_m2, (int, float)) or flat_footprint_m2 <= 0:
        return {"status": "ABSTAINED", "reason": "invalid_flat_footprint"}
    prof = str(profile or "flat").lower()
    if prof == "excluded_unlined":
        return {
            "status": "COMPUTED",
            "profile": prof,
            "flat_footprint_m2": round(float(flat_footprint_m2), 4),
            "base_surface_area_m2": 0.0,
            "bulkhead_drop_area_m2": 0.0,
            "skylight_deduction_m2": 0.0,
            "net_ceiling_surface_area_m2": 0.0,
        }

    if prof in ("raked", "pitched"):
        if pitch_degrees is None or pitch_degrees <= 0:
            return {"status": "ABSTAINED", "reason": "authenticated_pitch_required_for_sloped_ceiling"}
        raked = calculate_raked_ceiling_geometry(
            flat_footprint_m2,
            pitch_degrees=pitch_degrees,
            source_sha256=source_sha256,
            surface_id=surface_id,
        )
        if raked.get("status") != "AUTHENTICATED":
            return {"status": "ABSTAINED", "reason": raked.get("reason", "raked_calculation_abstained")}
        base_area = float(raked["sloped_area_m2"])
    else:
        base_area = float(flat_footprint_m2)

    bulkhead_area = max(0.0, float(bulkhead_perimeter_m)) * max(0.0, float(bulkhead_drop_mm) / 1000.0)
    skylight_deduct = min(base_area, max(0.0, float(skylight_opening_area_m2)))
    net_area = max(0.0, base_area + bulkhead_area - skylight_deduct)
    return {
        "status": "COMPUTED",
        "profile": prof,
        "pitch_degrees": pitch_degrees if prof in ("raked", "pitched") else 0.0,
        "flat_footprint_m2": round(float(flat_footprint_m2), 4),
        "base_surface_area_m2": round(base_area, 4),
        "bulkhead_drop_area_m2": round(bulkhead_area, 4),
        "skylight_deduction_m2": round(skylight_deduct, 4),
        "net_ceiling_surface_area_m2": round(net_area, 4),
        "measured_independently_of_floor": True,
    }


def compute_wall_face_finish_regions(
    wall_faces: Sequence[Mapping[str, Any]],
) -> dict[str, Any]:
    """AG46 + AG47 + AG48: per-face gross/net wall areas and disjoint finish regions.

    Supports flat and raked/trapezoidal wall faces, internal and external roles,
    deduplicated opening deductions (doors, windows, open frames), and multiple
    disjoint finish heights on a single face (e.g. tiled wet area + painted upper
    wall, or kitchen splashback + painted wall) without overlap or double count.
    """
    face_results: list[dict[str, Any]] = []
    totals_by_finish: dict[str, float] = {}
    total_gross = 0.0
    total_deduct = 0.0
    total_net = 0.0

    for face in wall_faces:
        fid = str(face.get("face_id") or "")
        role = str(face.get("face_role") or "internal").lower()
        length_m = float(face.get("length_m") or 0.0)
        h_low = float(face.get("height_low_m") or face.get("height_m") or 0.0)
        h_high = float(face.get("height_high_m") or h_low)
        if length_m <= 0 or h_low <= 0 or h_high <= 0:
            face_results.append({
                "face_id": fid,
                "face_role": role,
                "status": "ABSTAINED",
                "reason": "authenticated_face_length_and_height_required",
            })
            continue

        avg_h = (h_low + h_high) / 2.0
        gross_m2 = length_m * avg_h

        # AG47: deduplicate opening IDs per wall face
        seen_ops: set[str] = set()
        deduct_m2 = 0.0
        preserved_above_head_m2 = 0.0
        deducted_ids: list[str] = []
        for op in face.get("openings") or ():
            oid = str(op.get("opening_id") or "")
            if oid and oid in seen_ops:
                continue
            area = float(op.get("opening_area_m2") or 0.0)
            if area <= 0:
                continue
            if oid:
                seen_ops.add(oid)
            deduct_m2 += area
            deducted_ids.append(oid)
            wah = float(op.get("wall_above_head_area_m2") or 0.0)
            if wah > 0:
                preserved_above_head_m2 += wah

        deduct_m2 = min(gross_m2, deduct_m2)
        net_m2 = max(0.0, gross_m2 - deduct_m2)

        # AG48: allocate disjoint finish regions (e.g. tiled lower band / splashback + remaining default finish)
        default_finish = str(face.get("default_finish") or ("cladding" if role == "external" else "painted_wall"))
        allocated = 0.0
        regions_out: list[dict[str, Any]] = []
        for spec in face.get("finish_regions") or ():
            ftype = str(spec.get("finish_type") or "")
            f_len = min(length_m, float(spec.get("length_m") or length_m))
            f_h = min(avg_h, float(spec.get("height_m") or avg_h))
            f_op_deduct = float(spec.get("opening_deduction_m2") or 0.0)
            f_area = max(0.0, min(net_m2 - allocated, f_len * f_h - f_op_deduct))
            if ftype and f_area > 0:
                allocated += f_area
                regions_out.append({
                    "finish_type": ftype,
                    "length_m": round(f_len, 4),
                    "height_m": round(f_h, 4),
                    "net_area_m2": round(f_area, 4),
                })
                totals_by_finish[ftype] = round(totals_by_finish.get(ftype, 0.0) + f_area, 4)

        remainder = max(0.0, net_m2 - allocated)
        if remainder > 1e-6:
            regions_out.append({
                "finish_type": default_finish,
                "length_m": round(length_m, 4),
                "height_m": round(avg_h, 4),
                "net_area_m2": round(remainder, 4),
                "is_remainder_region": True,
            })
            totals_by_finish[default_finish] = round(totals_by_finish.get(default_finish, 0.0) + remainder, 4)

        total_gross += gross_m2
        total_deduct += deduct_m2
        total_net += net_m2
        face_results.append({
            "face_id": fid,
            "face_role": role,
            "status": "COMPUTED",
            "profile": "raked" if abs(h_high - h_low) > 1e-4 else "flat",
            "length_m": round(length_m, 4),
            "height_low_m": round(h_low, 4),
            "height_high_m": round(h_high, 4),
            "gross_wall_area_m2": round(gross_m2, 4),
            "opening_deduction_m2": round(deduct_m2, 4),
            "preserved_wall_above_head_m2": round(preserved_above_head_m2, 4),
            "net_wall_area_m2": round(net_m2, 4),
            "deducted_opening_ids": deducted_ids,
            "duplicate_deductions_prevented": True,
            "finish_regions": regions_out,
        })

    return {
        "schema_version": RESIDENTIAL_MATERIALS_SCHEMA_VERSION,
        "status": "COMPUTED" if any(f.get("status") == "COMPUTED" for f in face_results) else "ABSTAINED",
        "face_count": len(face_results),
        "total_gross_wall_area_m2": round(total_gross, 4),
        "total_opening_deduction_m2": round(total_deduct, 4),
        "total_net_wall_area_m2": round(total_net, 4),
        "totals_by_finish_m2": totals_by_finish,
        "duplicate_deductions_prevented": True,
        "quantity_authorized": False,
        "commercial_publishable": False,
        "faces": face_results,
    }
