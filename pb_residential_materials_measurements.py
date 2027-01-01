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
from shapely.geometry import Point, Polygon, box
from shapely.ops import unary_union

from pb_residential_heights_ceilings import (
    ceiling_falls,
    calculate_raked_ceiling_geometry,
    extract_line_and_wrapped_text_spans,
)
from pb_residential_opening_rules import room_is_at_opening
from pb_shared_native_vector_inventory import page_text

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

_RAKED_LABEL_RE = re.compile(r"\b(?:RAK|SLOP)(?:ED|ING)\s+CEILING\b", re.IGNORECASE)
_FLAT_LABEL_RE = re.compile(r"\bFLAT\s+CEILING\b", re.IGNORECASE)
MIN_INSIDE_PARENT_SHARE = 0.5


def zones_inside_their_parent(
    regions: Sequence[Mapping[str, Any]], figured_room_matches: Optional[Mapping[str, Any]],
) -> dict[str, str]:
    """Zones of an open-plan room that are drawn inside the room itself, by region id, with the room's id.

    LIVING, MEALS and FAMILY may each have a printed size and also lie in the one traced KITCHEN / MEALS / LIVING
    region. Everything on them is already measured there. A robe that only shares its bedroom's printed floor size has
    its own outline beside the bedroom, so it is not one of these.
    """
    polys = {str(r.get("region_id") or ""): _polygon_from_region(r) for r in regions}
    out: dict[str, str] = {}
    for rid, poly in polys.items():
        parent = str(((figured_room_matches or {}).get(rid) or {}).get("included_in_parent_region_id") or "")
        room = polys.get(parent)
        if poly is not None and room is not None and parent != rid and poly.area > 0 \
                and poly.intersection(room).area / poly.area >= MIN_INSIDE_PARENT_SHARE:
            out[rid] = parent
    return out


_UNLINED_ROOM_RE = re.compile(r"\b(?:VOID|OPEN\s+TO\s+SKY|UNLINED)\b", re.IGNORECASE)

_VOID_RE = re.compile(r"\bVOID\b", re.IGNORECASE)


def _only_names(pattern: re.Pattern, name: str) -> bool:
    """Every name of the space says so: a garage with "VOID OVER" printed in one corner is still a garage."""
    parts = [p for p in str(name).split(" / ") if p.strip()]
    return bool(parts) and all(pattern.search(p) for p in parts)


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
    "tiles": re.compile(r"\b(?:TILED?\s+(?:WALL|SHELF|NICHE|HOB|SPLASH)|WALL\s+TILES?|SPLASHBACK|TO\s+CEILING\s+TILES?|TILES?\s+TO\s+CEILING)\b", re.IGNORECASE),
    "vinyl": re.compile(r"\bVINYL\s+THICKNESS\b", re.IGNORECASE),
    "timber": re.compile(
        r"\bTIMBER\s+(?:POST|BEAM|FRAME|FRAMING|STUD|STUDS|BATTEN|SHELF|SHELVES|STAIR|DECK|TRUSS|LINTEL|PERGOLA|SCREEN|CLADDING|PARTY|WALL)\b",
        re.IGNORECASE,
    ),
    "concrete": re.compile(r"\bCONCRETE\s+(?:PIER|FOOTING|PAD|POST|LINTEL|KERB|APRON|PATH|DRIVEWAY)\b", re.IGNORECASE),
}


_WET_AREA_FW_RE = re.compile(r"\bFW\b", re.IGNORECASE)
_WET_AREA_FALL_RE = re.compile(r"\b(?:1:\d+\s*FALL|MAX\s+1:\d+|FALL\s+TO|SETDOWN)\b", re.IGNORECASE)
_STANDALONE_WET_OR_GARAGE_RE = re.compile(r"\b(?:GARAGE|CARPORT|BATH|BATHROOM|ENS\.?|ENSUITE|LAUNDRY|L'DRY|WC|POWDER|WET ROOM)\b", re.IGNORECASE)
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
    from pb_residential_finish_codes import words_with_codes_spelled

    page_words = words_with_codes_spelled(page_words)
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
        if not matched:
            raw_hints = reg.get("finish_hints") or []
            hint_map = {
                "tile": "tiles",
                "tiles": "tiles",
                "tiled": "tiles",
                "carpet": "carpet",
                "timber": "timber",
                "vinyl": "vinyl",
                "concrete": "concrete",
                "epoxy": "epoxy",
            }
            for raw_h in raw_hints:
                norm_h = hint_map.get(str(raw_h or "").strip().lower())
                if norm_h and norm_h not in matched:
                    matched.append(norm_h)
                    evidence.append(f"native_finish_hint:{raw_h}")
            if matched:
                finish_source = "native_vector_finish_hint"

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
            text = page_text(doc[idx], "text") or ""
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


_DIMENSIONED_TO_FRAME_RE = re.compile(
    r"\bDIMENSIONS?\s+(?:SHOWN\s+)?(?:ARE|IS|TO\s+BE)\s+(?:TAKEN\s+)?(?:(?:TO|FROM)\s+)?(?:THE\s+)?(?:OUTSIDE\s+OF\s+|FACE\s+OF\s+)?"
    r"(?:(?:STRUCTURAL|TIMBER|WALL|STEEL)\s+)*(?:FRAM(?:E|ES|ING)|STUDS?(?:\s+WORK|\s+WALLS?)?)\b",
    re.IGNORECASE,
)
_DIMENSIONED_TO_LINING_RE = re.compile(
    r"\bDIMENSIONS?\s+(?:SHOWN\s+)?(?:ARE|IS|TO\s+BE)\s+(?:(?:TAKEN\s+)?(?:TO|FROM)\s+(?:THE\s+)?(?:OUTSIDE\s+OF\s+|FACE\s+OF\s+)?(?:THE\s+)?"
    r"(?:PLASTERBOARD|LININGS?|FINISHED\s+(?:FACE|WALL|SURFACE)S?)|CLEAR\s+INTERNAL)\b",
    re.IGNORECASE,
)


def read_dimension_face_basis(page_words: Sequence[tuple[Any, ...]]) -> dict[str, Any]:
    """CL08: which face of the wall a plan says its sizes run to, read only from the plan's own note.

    An overhang note ("all overhangs are dimensioned from outside of timber frame") is not about rooms.
    """
    ordered = page_words
    if page_words and all(len(w) >= 8 for w in page_words):
        ordered = sorted(page_words, key=lambda w: (w[5], w[6], w[7]))
    text = " ".join(str(w[4]) for w in ordered if len(w) > 4)
    frame, lining = _DIMENSIONED_TO_FRAME_RE.search(text), _DIMENSIONED_TO_LINING_RE.search(text)
    if bool(frame) == bool(lining):
        return {"basis": "conflicting_notes" if frame else "not_printed", "printed_note": None}
    return {"basis": "wall_frame" if frame else "finished_lining", "printed_note": " ".join((frame or lining).group(0).split()).upper()}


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
    figured_sizes_run_to_frame: bool = False,
    apply_flooring_extension: bool = False,
    flooring_extension_mm: float = 11.0,
    apply_doorway_extensions: bool = True,
    require_explicit_ceiling_profile: bool = False,
    figured_room_matches: Optional[Mapping[str, Mapping[str, Any]]] = None,
    exterior_wall_envelope: Mapping[str, Any] | None = None,
    source_sha256: str = "residential-source",
    floor_to_floor_mm: Optional[float] = None,
) -> dict[str, Any]:
    """AG18, AG19, AG21, AG22, AG23: compute independent floor, ceiling and gross/net wall quantities.

    CL10: when ``exterior_wall_envelope`` is a CANDIDATE traced from the drawn
    external wall faces, its outer-ring perimeter is the exterior perimeter;
    otherwise the room-union envelope below is used (unchanged behaviour).
    """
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
    # (supports both single-line and 2-line wrapped CAD tags like "[RAKED\nCEILING]").
    raked_pts: list[Any] = []
    flat_pts: list[Any] = []
    single_spans, wrapped_pairs = extract_line_and_wrapped_text_spans(page_words)
    matched_raked_lines: set[int] = set()
    matched_flat_lines: set[int] = set()
    for idx_s, (txt, bb) in enumerate(single_spans):
        pt = box(*bb).centroid
        if _RAKED_LABEL_RE.search(txt):
            raked_pts.append(pt)
            matched_raked_lines.add(idx_s)
        elif _FLAT_LABEL_RE.search(txt):
            flat_pts.append(pt)
            matched_flat_lines.add(idx_s)
    falls = [(Point(x, y), way) for x, y, way in ceiling_falls(page_words)]
    used_pair_raked: set[int] = set()
    used_pair_flat: set[int] = set()
    for pair_txt, pair_bb, i1, i2 in wrapped_pairs:
        pt = box(*pair_bb).centroid
        if (
            _RAKED_LABEL_RE.search(pair_txt)
            and i1 not in matched_raked_lines and i2 not in matched_raked_lines
            and i1 not in used_pair_raked and i2 not in used_pair_raked
        ):
            raked_pts.append(pt)
            used_pair_raked.update((i1, i2))
        elif (
            _FLAT_LABEL_RE.search(pair_txt)
            and i1 not in matched_flat_lines and i2 not in matched_flat_lines
            and i1 not in used_pair_flat and i2 not in used_pair_flat
        ):
            flat_pts.append(pt)
            used_pair_flat.update((i1, i2))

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
        if cat not in ("door", "hinged_door", "cavity_slider", "sliding_door", "open_passage"):
            continue
        touching = [
            rid for rid, poly in room_polys.items()
            if room_is_at_opening(poly, obox, mm_per_pt)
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

    from pb_residential_room_geometry import _classify_space
    from pb_residential_wall_envelope import OUTDOOR_SPACE_RE

    inside_parent = zones_inside_their_parent(regions, figured_room_matches)
    outdoor = {str(r.get("region_id") or "") for r in regions if OUTDOOR_SPACE_RE.search(str(r.get("display_name") or ""))
               and (_classify_space(str(r.get("display_name") or ""), "") == "outdoor_covered"          # "ENTRY PORTICO" is a porch, not an entry
                    or not re.search(r"\b(?:LIVING|KITCHEN|MEALS|DINING|FAMILY|ENTRY)\b(?!\s+COURT)", str(r.get("display_name") or ""), re.IGNORECASE))}
    open_to_sky = {str(r.get("region_id") or "") for r in regions if str(r.get("region_id") or "") in outdoor
                   and re.search(r"\b(?:COURT|COURT\s?YARD|LIGHT\s?WELL|OPEN\s+TO\s+SKY)\b", str(r.get("display_name") or ""), re.IGNORECASE)}
    open_sided = {str(r.get("region_id") or "") for r in regions if r.get("room_basis") == "drawn_edges_round_an_open_side"}
    unlined_walls: list[dict[str, Any]] = []
    floor_rows: list[dict[str, Any]] = []
    ceiling_rows: list[dict[str, Any]] = []
    wall_room_rows: list[dict[str, Any]] = []

    wall_h_m = (float(wall_height_mm) / 1000.0) if (isinstance(wall_height_mm, (int, float)) and wall_height_mm > 0) else None
    from pb_residential_room_ceiling_heights import room_ceiling_heights
    own_heights_mm = room_ceiling_heights(regions, page_words) if wall_h_m is not None else {}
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
        # When an authenticated wall-bounded printed finished dimension exists
        # (AG01-AG08), preserve raw traced geometry and reconcile finished area
        # without double counting enclosed built-in robes/cupboards.
        fig_info = (figured_room_matches or {}).get(rid) or {}
        included_in_parent_id = fig_info.get("included_in_parent_region_id")
        figured_area_val = fig_info.get("figured_area_m2")
        pb_deduct_m2 = (
            perim_m * (plasterboard_allowance_mm / 1000.0)
            if apply_plasterboard_allowance and plasterboard_allowance_mm > 0 and rid not in outdoor
            else 0.0
        )
        eff_ext_mm = 0.0
        if apply_flooring_extension and flooring_extension_mm > 0:
            if room_finish not in ("concrete", "epoxy"):
                eff_ext_mm = max(11.0, float(flooring_extension_mm))
        floor_ext_m2 = perim_m * (eff_ext_mm / 1000.0) if eff_ext_mm > 0 else 0.0
        thresh_add_m2 = float(doorway_half_ext_m2.get(rid, 0.0))
        # nobody lays floor over the hole a stair comes up through, or where its treads stand; the ceiling runs over both
        stair_m2 = float(reg.get("open_stair_m2") or 0.0) + float(reg.get("stair_left_out_m2") or 0.0)
        water_m2 = float(reg.get("pool_m2") or 0.0)
        traced_finished_floor_m2 = max(0.0, raw_area_m2 - stair_m2 - water_m2 - pb_deduct_m2 + floor_ext_m2 + thresh_add_m2)
        if isinstance(figured_area_val, (int, float)) and math.isfinite(figured_area_val) and figured_area_val > 0:
            finished_floor_m2 = max(0.0, float(figured_area_val) - (pb_deduct_m2 if figured_sizes_run_to_frame else 0.0))
            floor_basis = str(fig_info.get("basis") or "authenticated_figured_finished_dimensions")
        else:
            finished_floor_m2 = traced_finished_floor_m2
            floor_basis = "traced_inside_face_with_installation_allowance"

        floor_row: dict[str, Any] = {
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
            "traced_finished_area_m2": round(traced_finished_floor_m2, 4),
            "figured_finished_area_m2": round(float(figured_area_val), 4) if isinstance(figured_area_val, (int, float)) else None,
            "figured_dimensions_mm": fig_info.get("dimensions_mm"),
            "measurement_basis": floor_basis,
            "included_in_parent_figured_region_id": included_in_parent_id,
            "included_subregion_ids": list(fig_info.get("included_subregion_ids") or ()),
            "finished_installation_area_m2": round(finished_floor_m2, 4),
        }
        shares = reg.get("finish_shares")
        if shares and set(shares) == set(finfo.get("all_detected_finishes") or ()):
            floor_row["finish_shares"] = dict(shares)
        if water_m2:
            floor_row["pool_left_out_m2"] = round(water_m2, 4)
        if stair_m2:
            floor_row["stair_left_out_m2"] = round(stair_m2, 4)
        if reg.get("primary_region_area_m2") is not None:
            floor_row["primary_region_area_m2"] = reg["primary_region_area_m2"]
            floor_row["attached_subregion_areas_m2"] = list(reg.get("attached_subregion_areas_m2") or ())
        if rid in open_to_sky:
            floor_row["open_to_sky"] = True
        elif _only_names(_VOID_RE, name):
            floor_row["void_to_below"] = True          # the floor is the one below, counted there
        floor_rows.append(floor_row)

        # AG22: independent ceiling measurement
        is_excluded = _only_names(_UNLINED_ROOM_RE, name) or rid in open_to_sky or rid in open_sided      # its lining is measured with the eaves
        has_raked = any(poly.covers(pt) for pt in raked_pts)
        has_flat = any(poly.covers(pt) for pt in flat_pts)
        fig_ceil_profile = str(fig_info.get("ceiling_profile") or "").lower()
        if fig_ceil_profile == "raked":
            has_raked = True
        elif fig_ceil_profile == "flat" and not has_raked:
            has_flat = True
        is_raked = has_raked and not has_flat
        ceil_plan_area_m2 = (
            float(figured_area_val)
            if isinstance(figured_area_val, (int, float)) and math.isfinite(figured_area_val) and figured_area_val > 0
            and not fig_info.get("included_subregion_ids")
            else raw_area_m2
        )
        if rid in inside_parent:
            ceiling_rows.append({
                "region_id": rid,
                "display_name": name,
                "ceiling_profile": "counted_in_open_plan_room",
                "counted_in_region_id": inside_parent[rid],
                "flat_footprint_m2": round(ceil_plan_area_m2, 4),
                "measured_ceiling_area_m2": 0.0,
                "pitch_degrees": None,
                "measured_independently_of_floor": True,
            })
        elif is_excluded:
            ceiling_rows.append({
                "region_id": rid,
                "display_name": name,
                "ceiling_profile": "excluded_unlined",
                "flat_footprint_m2": round(ceil_plan_area_m2, 4),
                "measured_ceiling_area_m2": 0.0,
                "pitch_degrees": None,
                "measured_independently_of_floor": True,
            })
        elif require_explicit_ceiling_profile and ((has_raked and (has_flat or dominant_pitch_degrees is None)) or not (has_raked or has_flat)):
            ceiling_rows.append({
                "region_id": rid, "display_name": name,
                "ceiling_profile": "unresolved",
                "flat_footprint_m2": round(ceil_plan_area_m2, 4),
                "measured_ceiling_area_m2": None,
                "pitch_degrees": None,
                "reason": "room_specific_ceiling_profile_or_pitch_unbound",
                "measured_independently_of_floor": False,
            })
        elif is_raked and dominant_pitch_degrees is not None:
            raked = calculate_raked_ceiling_geometry(
                ceil_plan_area_m2,
                pitch_degrees=dominant_pitch_degrees,
                base_height_mm=wall_height_mm,
                source_sha256=source_sha256,
                surface_id=f"ceiling-{rid}",
            )
            sloped_m2 = raked.get("sloped_area_m2", round(ceil_plan_area_m2, 4))
            ceil_entry: dict[str, Any] = {
                "region_id": rid,
                "display_name": name,
                "ceiling_profile": "raked",
                "flat_footprint_m2": round(ceil_plan_area_m2, 4),
                "measured_ceiling_area_m2": round(float(sloped_m2), 4),
                "pitch_degrees": dominant_pitch_degrees,
                "measured_independently_of_floor": True,
            }
            ways = {way for pt, way in falls if poly.covers(pt)}
            if len(ways) == 1:
                ceil_entry["falls_towards"] = ways.pop()
            if reg.get("primary_region_area_m2") is not None:
                ceil_entry["primary_region_raked_area_m2"] = round(
                    float(reg["primary_region_area_m2"]) / math.cos(math.radians(float(dominant_pitch_degrees))), 4
                )
            ceiling_rows.append(ceil_entry)
        else:
            ceiling_rows.append({
                "region_id": rid,
                "display_name": name,
                "ceiling_profile": "flat",
                "flat_footprint_m2": round(ceil_plan_area_m2, 4),
                "measured_ceiling_area_m2": round(ceil_plan_area_m2, 4),
                "pitch_degrees": 0.0,
                "measured_independently_of_floor": True,
            })

        # AG23: gross & net wall area per room face (deduct authenticated openings once per room face, preserve wall above head)
        if rid in inside_parent or rid in outdoor:
            # no lining of their own: one is measured with its room, the other is open air or outside cladding
            unlined_walls.append({"region_id": rid, "display_name": name, "wall_perimeter_m": round(perim_m, 4),
                                  "counted_in_region_id": inside_parent.get(rid),
                                  "reason": "counted_in_open_plan_room" if rid in inside_parent else "outdoor_space"})
        elif wall_h_m is not None:
            room_h_m = own_heights_mm[rid] / 1000.0 if rid in own_heights_mm else wall_h_m
            gross_m2 = perim_m * room_h_m
            deduct_m2 = 0.0
            above_head_m2 = 0.0
            deducted_ids: list[str] = []
            for oid, op, obox in door_boxes:
                if (rid, oid) in deducted_opening_faces:
                    continue
                if not room_is_at_opening(poly, obox, mm_per_pt):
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
                "wall_height_m": round(room_h_m, 4),
                **({"wall_height_basis": "printed_in_the_room"} if rid in own_heights_mm else {}),
                "gross_wall_area_m2": round(gross_m2, 4),
                "opening_deduction_m2": round(deduct_m2, 4),
                "preserved_wall_above_head_m2": round(above_head_m2, 4),
                "net_wall_area_m2": round(net_m2, 4),
                "deducted_opening_ids": deducted_ids,
            })

    # Summarise flooring totals by finish material (zero double counting of enclosed robes/cupboards)
    # A deck, porch or balcony is measured, but it is not floor of the house and its ceiling is not a room's: each has its own total.
    from pb_residential_wall_envelope import _all_outdoors
    outdoor_ids = {r["region_id"] for r in floor_rows if _all_outdoors(str(r.get("display_name") or ""))}
    for row in (*floor_rows, *ceiling_rows):
        if row["region_id"] in outdoor_ids:
            row["outdoors"] = True
    indoor_ceilings = [r for r in ceiling_rows if not r.get("outdoors")]
    floor_totals_by_finish: dict[str, float] = {}
    outdoor_floor_by_finish: dict[str, float] = {}
    for row in floor_rows:
        if row.get("included_in_parent_figured_region_id") or row.get("open_to_sky") or row.get("void_to_below"):
            continue
        fin = row["flooring_finish"]
        for kind, share in (row.get("finish_shares") or {fin: 1.0}).items():
            into = outdoor_floor_by_finish if row.get("outdoors") else floor_totals_by_finish
            into[kind] = round(into.get(kind, 0.0) + share * row["finished_installation_area_m2"], 4)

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

    all_room_polys = room_polys
    room_polys = {rid: p for rid, p in all_room_polys.items() if rid not in inside_parent and rid not in outdoor}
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
        ext_perim_basis = "room_union_envelope"
        if (
            isinstance(exterior_wall_envelope, Mapping)
            and exterior_wall_envelope.get("status") == "CANDIDATE"
            and isinstance(exterior_wall_envelope.get("perimeter_m"), (int, float))
            and exterior_wall_envelope["perimeter_m"] > 0
        ):
            ext_perim_m = float(exterior_wall_envelope["perimeter_m"])
            ext_perim_basis = str(exterior_wall_envelope.get("basis") or "traced_exterior_wall_envelope")
        elif outer_wall_untraced(exterior_wall_envelope):
            # the outer wall was looked for and not found closed: the outline of whichever rooms were read is not its length
            ext_perim_m, ext_perim_basis = 0.0, "outer_wall_line_not_traced"
        int_wall_run_m = max(0.0, (sum_room_perims_m - ext_perim_m) / 2.0) if ext_perim_basis != "outer_wall_line_not_traced" else 0.0
        total_wall_frame_run_m = ext_perim_m + int_wall_run_m

        # no ceiling height on the plans: an outside wall still runs from this floor's level to the next one's
        outside_h_m = wall_h_m if wall_h_m is not None else floor_to_floor_mm / 1000.0 if floor_to_floor_mm else None
        if outside_h_m is not None and ext_perim_m > 0:
            ext_gross_val = ext_perim_m * outside_h_m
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
        elif re.search(r"\b(?:BATH|BATHROOM|ENS\.?|ENSUITE|LAUNDRY|L'DRY|WC|TOILET|POWDER|WET ROOM)\b", dn, re.IGNORECASE):
            internal_wet_wall_m2 += net_val
        else:
            internal_dry_wall_m2 += net_val

    walls_unread = outer_wall_untraced(exterior_wall_envelope)
    round_the_rooms = outside_wall_round_the_rooms(
        room_polys.values(), [(op, b) for _oid, op, b in door_boxes], scale_m_per_pt, wall_h_m) if walls_unread else {}
    return {
        "schema_version": RESIDENTIAL_MATERIALS_SCHEMA_VERSION,
        "status": "COMPUTED",
        "mm_per_pt": float(mm_per_pt),
        "wall_height_mm": wall_height_mm,
        "floor_measurements": floor_rows,
        "floor_totals_by_finish_m2": floor_totals_by_finish,
        "outdoor_floor_totals_by_finish_m2": outdoor_floor_by_finish,
        "doorway_finish_transitions": doorway_transitions,
        "ceiling_measurements": ceiling_rows,
        "total_ceiling_area_m2": (round(sum(r["measured_ceiling_area_m2"] for r in indoor_ceilings), 4)
                                  if all(r["measured_ceiling_area_m2"] is not None for r in indoor_ceilings) else None),
        "known_ceiling_projection_subtotal_m2": round(sum(r["measured_ceiling_area_m2"] or 0 for r in indoor_ceilings),4),
        "outdoor_ceiling_area_m2": round(sum(r["measured_ceiling_area_m2"] or 0 for r in ceiling_rows if r.get("outdoors")), 4),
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
            "exterior_perimeter_m": round(ext_perim_m, 4) if not walls_unread else None,
            "exterior_perimeter_basis": ext_perim_basis if room_polys else None,
            "internal_wall_frame_run_lm": round(int_wall_run_m, 3) if not walls_unread else None,
            "total_wall_frame_run_lm": round(total_wall_frame_run_m, 3) if not walls_unread else None,
            "external_wall_gross_area_m2": ext_gross_m2,
            "external_wall_opening_deduction_m2": ext_deduct_m2,
            "external_wall_preserved_above_head_m2": ext_above_head_m2,
            "external_wall_net_area_m2": ext_net_m2,
            **({"external_wall_floor_to_floor_mm": float(floor_to_floor_mm)} if ext_net_m2 is not None and wall_h_m is None and floor_to_floor_mm else {}),
            "external_deducted_opening_ids": ext_opening_ids,
            **round_the_rooms,
            "duplicate_deductions_prevented": True,
            "rooms": wall_room_rows,
            "spaces_without_internal_lining": unlined_walls,
        },
    }


OUTSIDE_WALL_BRIDGE_MM = 210.0


def outside_wall_round_the_rooms(rooms: Any, openings: Any, scale_m_per_pt: float, wall_h_m: Optional[float]) -> dict[str, Any]:
    """Outside wall taken round the rooms that were read, for the estimator to check where the drawn outer wall did not close.

    It follows the inside face of the outside wall, so it reads a little short, and it is only ever offered for review.
    """
    reach = OUTSIDE_WALL_BRIDGE_MM / 1000.0 / scale_m_per_pt
    whole = unary_union([r.buffer(reach, join_style=2) for r in rooms]).buffer(-reach, join_style=2)
    parts = [Polygon(g.exterior) for g in getattr(whole, "geoms", [whole]) if g.geom_type == "Polygon" and not g.is_empty]
    if not parts:
        return {}
    outline = unary_union(parts)
    run = sum(g.length for g in parts) * scale_m_per_pt
    edge = outline.boundary.buffer(reach)
    cut = sum(float(op["opening_area_m2"]) for op, b in openings
              if isinstance(op.get("opening_area_m2"), (int, float)) and b.intersects(edge) and not b.within(outline.buffer(-reach / 2.0)))
    return {"review_outside_wall_run_m": round(run, 3),
            "review_outside_wall_net_area_m2": round(max(0.0, run * wall_h_m - cut), 3) if wall_h_m is not None else None,
            "review_outside_wall_opening_deduction_m2": round(cut, 3) if wall_h_m is not None else None}


def outer_wall_untraced(envelope: Any) -> bool:
    """Whether the outer wall line was looked for and did not close. Routes that never look for it are not affected."""
    return isinstance(envelope, Mapping) and bool(envelope.get("status")) and envelope.get("status") != "CANDIDATE"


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


_STORAGE_SUBSPACE_RE = re.compile(
    r"^(?:ROBE|BIR|LIN|BR|LIN\s*/\s*BR|LINEN|BROOM|CUPBOARD|STORE|CL|CPD)$",
    re.IGNORECASE,
)
_WET_ROOM_NAME_RE = re.compile(
    r"\b(?:BATH|BATHROOM|ENS\.?|ENSUITE|LAUNDRY|L'DRY|LDY|WC|TOILET|POWDER|WET ROOM)\b",
    re.IGNORECASE,
)


def _match_detail_page_room_class(page_text: str) -> set[str]:
    upper = page_text.upper()
    tags: set[str] = set()
    if "LAUNDRY" in upper or "L'DRY" in upper or "LDRY" in upper:
        tags.add("laundry")
    if "ENSUITE" in upper or "ENS/" in upper or "ENS." in upper or "ENS " in upper:
        tags.add("ensuite")
    if "BATHROOM" in upper or "BATH" in upper:
        tags.add("bath")
    if re.search(r"\bWC\b|\bTOILET\b", upper):
        tags.add("wc")
    if re.search(r"\bGF\b|\bGRANNY\b", upper):
        tags.add("gf")
    return tags


def extract_figured_rooms_and_elevation_tiling(
    pdf_path: str | Path,
    *,
    floor_plan_page_index: int,
    regions: Sequence[Mapping[str, Any]],
    mm_per_pt: Optional[float],
    ceiling_height_mm: Optional[float] = None,
    is_raster: bool = False,
    openings: Sequence[Mapping[str, Any]] = (),
) -> dict[str, Any]:
    """Reuse proven chain-room, wall-bounded room and elevation wall-tile extractors.

    General across residential plans (zero hardcoded project logic):
      - Raster/chain-dimensioned plans: binds printed clear dimensions (including
        L-shaped wall-bounded rooms) via ``pb_source_chain_bounded_room_shadow``.
      - Vector floor plans & wet-area detail sheets: binds wall-bounded figured
        finished dimensions (single rooms, named room + built-in robe/cupboard
        enclosures, and cross-sheet wet-area detail plans) plus per-face
        elevation wall tiling (including niche & window deductions) via
        ``pb_layered_plan_publication._detail_readings`` and ``faces_left_out``.
    """
    out: dict[str, Any] = {
        "schema_version": RESIDENTIAL_MATERIALS_SCHEMA_VERSION,
        "figured_room_matches": {},
        "elevation_wall_tile_faces": [],
        "raked_pitch_witness_degrees": None,
        "detail_room_count": 0,
        "wall_tile_face_count": 0,
    }
    if not isinstance(mm_per_pt, (int, float)) or not math.isfinite(mm_per_pt) or mm_per_pt <= 0:
        return out

    scale = float(mm_per_pt)
    area_factor = (scale / 1000.0) ** 2
    reg_polys: list[tuple[str, Mapping[str, Any], Polygon]] = []
    for reg in regions:
        rid = str(reg.get("region_id") or "")
        poly = _polygon_from_region(reg)
        if rid and poly is not None:
            reg_polys.append((rid, reg, poly))

    figured_matches: dict[str, dict[str, Any]] = {}
    tile_faces_out: list[dict[str, Any]] = []

    with fitz.open(pdf_path) as doc:
        if not (0 <= floor_plan_page_index < len(doc)):
            return out
        floor_page = doc[floor_plan_page_index]
        floor_words = page_text(floor_page, "words")

        # 1. Chain-bounded rooms (proven on raster & dimension-chain floor plans)
        try:
            from pb_source_chain_bounded_room_shadow import (
                CEILING_TAG_PROFILES,
                STATUS_RESOLVED,
                ceiling_pitch_witnesses,
                resolve_chain_bounded_rooms,
                resolve_independent_printed_floor_rooms,
            )

            section_words = tuple((i, page_text(doc[i], "words")) for i in range(len(doc)))
            raked_witnesses = ceiling_pitch_witnesses(section_words, profile="raked")
            if raked_witnesses:
                out["raked_pitch_witness_degrees"] = float(raked_witnesses[0].degrees)

            if is_raster:
                tagged = resolve_chain_bounded_rooms(floor_page, words=floor_words)
                indep = resolve_independent_printed_floor_rooms(
                    floor_page, words=floor_words, existing_rooms=tagged
                )
                for room in (*tagged, *indep):
                    if room.status != STATUS_RESOLVED or room.area_m2 is None:
                        continue
                    part_boxes = [box(*p) for p in (room.parts or (room.rect_pdf_pts,))]
                    chain_poly = unary_union(part_boxes)
                    if chain_poly.is_empty:
                        continue
                    best_rid: Optional[str] = None
                    best_score = 0.0
                    for rid, _reg, rpoly in reg_polys:
                        inter = rpoly.intersection(chain_poly).area
                        denom = min(rpoly.area, chain_poly.area)
                        score = (inter / denom) if denom > 0 else 0.0
                        if score > best_score:
                            best_score = score
                            best_rid = rid
                    if best_rid is not None and best_score >= 0.55:
                        fig_a = float(room.area_m2)
                        cprof = CEILING_TAG_PROFILES.get(room.tag)
                        figured_matches[best_rid] = {
                            "figured_area_m2": round(fig_a, 4),
                            "dimensions_mm": [round(float(room.width_mm), 1), round(float(room.depth_mm), 1)]
                            if room.width_mm and room.depth_mm else None,
                            "ceiling_profile": cprof,
                            "is_l_shape": bool(room.parts and len(room.parts) > 1),
                            "basis": str(room.reason or "printed_chain_bounded_by_walls"),
                            "source_page": floor_plan_page_index + 1,
                        }
        except Exception:
            pass

        # 2. Wall-bounded figured rooms (same page + cross-sheet wet-area details)
        #    AND independent per-face elevation wall tiling (AG05-AG08, AG10)
        if not is_raster:
            try:
                from pb_layered_plan_publication import _detail_readings, faces_left_out

                detail_rooms, tile_zones, tiled_faces, _unnamed = _detail_readings(
                    doc, ceiling_height_mm=ceiling_height_mm
                )
                out["detail_room_count"] = sum(1 for _, r in detail_rooms if r.area_m2 is not None)

                # 2a. Same-page figured rectangles (single rooms + room with built-in robe/cupboard)
                same_page = [
                    r for pno, r in detail_rooms
                    if pno == floor_plan_page_index + 1 and r.area_m2 is not None
                ]
                # Prefer tighter bounding rectangles first when matching
                same_page.sort(key=lambda r: float(r.area_m2))
                claimed_subs: set[str] = set()
                for d in same_page:
                    rect = box(*d.room_rect_pdf_pts)
                    inside = [
                        (rid, reg, rpoly)
                        for rid, reg, rpoly in reg_polys
                        if rpoly.area > 0 and rpoly.intersection(rect.buffer(1.5)).area / rpoly.area >= 0.85
                    ]
                    if not inside:
                        continue
                    fig_a = float(d.area_m2)
                    if len(inside) == 1:
                        rid, _reg, rpoly = inside[0]
                        if rid in figured_matches or rid in claimed_subs:
                            continue
                        raw_a = rpoly.area * area_factor
                        if raw_a > 0 and abs(fig_a / raw_a - 1.0) <= 0.08:
                            figured_matches[rid] = {
                                "figured_area_m2": round(fig_a, 4),
                                "dimensions_mm": [round(float(d.width_mm), 1), round(float(d.depth_mm), 1)],
                                "basis": "printed_wall_bounded_finished_dimensions",
                                "source_page": floor_plan_page_index + 1,
                            }
                    else:
                        primaries = [
                            (rid, reg, rpoly)
                            for rid, reg, rpoly in inside
                            if not _STORAGE_SUBSPACE_RE.match(str(reg.get("display_name") or "").strip())
                        ]
                        subs = [
                            (rid, reg, rpoly)
                            for rid, reg, rpoly in inside
                            if _STORAGE_SUBSPACE_RE.match(str(reg.get("display_name") or "").strip())
                        ]
                        if len(primaries) == 1 and subs and len(primaries) + len(subs) == len(inside):
                            p_rid, _p_reg, _p_poly = primaries[0]
                            if p_rid in figured_matches or any(s[0] in claimed_subs for s in subs):
                                continue
                            sum_raw = sum(rp.area * area_factor for _, _, rp in inside)
                            if sum_raw > 0 and 0.88 <= (sum_raw / fig_a) <= 1.06:
                                sub_ids = [s[0] for s in subs]
                                figured_matches[p_rid] = {
                                    "figured_area_m2": round(fig_a, 4),
                                    "dimensions_mm": [round(float(d.width_mm), 1), round(float(d.depth_mm), 1)],
                                    "included_subregion_ids": sub_ids,
                                    "basis": "printed_wall_bounded_room_including_builtin_robe_or_cupboard",
                                    "source_page": floor_plan_page_index + 1,
                                }
                                for s_id in sub_ids:
                                    claimed_subs.add(s_id)
                                    figured_matches[s_id] = {
                                        "included_in_parent_region_id": p_rid,
                                        "basis": "included_within_parent_figured_room_rectangle",
                                    }

                # 2b. Cross-sheet wet-area detail room dimensions (e.g., Bathroom / WC / Laundry / GF Ensuite layouts)
                cross_sheet = [
                    (pno, r) for pno, r in detail_rooms
                    if pno != floor_plan_page_index + 1 and r.area_m2 is not None
                ]
                # Precompute candidate wet-area rooms (both standalone and combined with adjacent storage cupboard)
                wet_candidates: list[tuple[str, list[str], tuple[float, float], float, str, float]] = []
                for rid, reg, rpoly in reg_polys:
                    dn = str(reg.get("display_name") or "")
                    if not _WET_ROOM_NAME_RE.search(dn):
                        continue
                    rb = rpoly.bounds
                    w_mm = (rb[2] - rb[0]) * scale
                    h_mm = (rb[3] - rb[1]) * scale
                    sides = (min(w_mm, h_mm), max(w_mm, h_mm))
                    wet_candidates.append((rid, [], sides, rpoly.area * area_factor, dn.upper(), float(rpoly.centroid.x)))
                    # Also check union with any adjacent storage cupboard sharing a wall inside same overall rectangle
                    adj_subs = [
                        (s_rid, s_poly)
                        for s_rid, s_reg, s_poly in reg_polys
                        if s_rid != rid
                        and _STORAGE_SUBSPACE_RE.match(str(s_reg.get("display_name") or "").strip())
                        and s_poly.distance(rpoly) <= max(4.5, 160.0 / scale)
                    ]
                    if adj_subs:
                        u_poly = unary_union([rpoly] + [sp for _, sp in adj_subs])
                        ub = u_poly.bounds
                        uw_mm = (ub[2] - ub[0]) * scale
                        uh_mm = (ub[3] - ub[1]) * scale
                        u_sides = (min(uw_mm, uh_mm), max(uw_mm, uh_mm))
                        wet_candidates.append(
                            (rid, [sr for sr, _ in adj_subs], u_sides, u_poly.area * area_factor, dn.upper(), float(u_poly.centroid.x))
                        )

                used_detail_rids: set[str] = set()
                for pno, d in cross_sheet:
                    page_txt = page_text(doc[pno - 1], "text") or ""
                    dt_tags = _match_detail_page_room_class(page_txt)
                    d_sides = (min(float(d.width_mm), float(d.depth_mm)), max(float(d.width_mm), float(d.depth_mm)))
                    d_area = float(d.area_m2)
                    best_per_rid: dict[str, tuple[float, str, list[str]]] = {}
                    for rid, sub_ids, c_sides, c_area, dn_u, _cx in wet_candidates:
                        if rid in used_detail_rids:
                            continue
                        ds0 = abs(c_sides[0] - d_sides[0])
                        ds1 = abs(c_sides[1] - d_sides[1])
                        if ds0 > max(90.0, 0.06 * d_sides[0]) or ds1 > max(90.0, 0.06 * d_sides[1]):
                            continue
                        if c_area <= 0 or not (0.82 <= c_area / d_area <= 1.08):
                            continue
                        # Soft semantic compatibility boost when detail sheet title matches room type
                        sem_bonus = 0.0
                        if "laundry" in dt_tags and ("LAUNDRY" in dn_u or "L'DRY" in dn_u):
                            sem_bonus = -50.0
                        elif "wc" in dt_tags and "WC" in dn_u:
                            sem_bonus = -50.0
                        elif ("bath" in dt_tags or "ensuite" in dt_tags) and ("BATH" in dn_u or "ENS" in dn_u):
                            sem_bonus = -30.0
                        area_pen = abs(c_area / d_area - 1.0) * 100.0
                        score = ds0 + ds1 + area_pen + sem_bonus
                        prev = best_per_rid.get(rid)
                        if prev is None or score < prev[0]:
                            best_per_rid[rid] = (score, rid, sub_ids)
                    matches_for_d = sorted(best_per_rid.values(), key=lambda item: item[0])
                    if matches_for_d:
                        # Require unambiguous winner across distinct room candidates
                        if len(matches_for_d) == 1 or matches_for_d[0][0] + 10.0 < matches_for_d[1][0]:
                            _, win_rid, win_subs = matches_for_d[0]
                            used_detail_rids.add(win_rid)
                            figured_matches[win_rid] = {
                                "figured_area_m2": round(d_area, 4),
                                "dimensions_mm": [round(float(d.width_mm), 1), round(float(d.depth_mm), 1)],
                                "included_subregion_ids": win_subs,
                                "basis": f"wet_area_detail_sheet_p{pno}_finished_dimensions",
                                "source_page": pno,
                            }
                            for s_id in win_subs:
                                figured_matches[s_id] = {
                                    "included_in_parent_region_id": win_rid,
                                    "basis": f"included_within_detail_sheet_p{pno}_finished_room",
                                }

                # 2c. Per-face elevation wall tiling (skirting, shower returns, rear walls net of niches/windows)
                answered_by_face: set[tuple[int, Any]] = set()
                for n in sorted({pno for pno, _f in tiled_faces}):
                    entries, answered, _unsure = faces_left_out(
                        [z for m, z in tile_zones if m == n],
                        [f for m, f in tiled_faces if m == n],
                    )
                    answered_by_face.update((n, z) for z in answered)
                    for title, boxes, area, height_mm, what in entries:
                        where = [
                            round(min(b[0] for b in boxes), 2),
                            round(min(b[1] for b in boxes), 2),
                            round(max(b[2] for b in boxes), 2),
                            round(max(b[3] for b in boxes), 2),
                        ]
                        tile_faces_out.append({
                            "page_no": n,
                            "title": str(title or f"page {n}"),
                            "kind": "niche_sides" if what == "niche sides" else (str(what) if what else "drawn_tiled_face"),
                            "height_mm": round(float(height_mm), 1) if height_mm else None,
                            "width_mm": None,
                            "deductions_mm": [],
                            "net_area_m2": round(float(area), 4),
                            "bbox_pdf_pts": where,
                            "basis": "drawn_elevation_tiled_face_verified_scale",
                        })
                for n, z in tile_zones:
                    if (n, z) in answered_by_face or z.status != "RESOLVED" or z.area_m2 is None:
                        continue
                    tile_faces_out.append({
                        "page_no": n,
                        "title": str(z.title or f"page {n}"),
                        "kind": str(z.kind),
                        "width_mm": round(float(z.width_mm), 1) if z.width_mm else None,
                        "height_mm": round(float(z.height_mm), 1) if z.height_mm else None,
                        "deductions_mm": [[round(float(d[0]), 1), round(float(d[1]), 1)] for d in (z.deduction_mm or ())],
                        "net_area_m2": round(float(z.area_m2), 4),
                        "bbox_pdf_pts": [round(float(v), 2) for v in z.zone_pdf_pts],
                        "basis": str(z.reason or "printed_elevation_wall_tile_zone_net_of_deductions"),
                    })
            except Exception:
                pass

    out["figured_room_matches"] = figured_matches
    out["elevation_wall_tile_faces"] = tile_faces_out
    out["wall_tile_face_count"] = len(tile_faces_out)
    return out


def classify_dwelling_wings_and_ceiling_planes(
    pdf_path: str | Path,
    *,
    floor_plan_page_index: int,
    regions: Sequence[Mapping[str, Any]],
    ceiling_rows: Sequence[Mapping[str, Any]],
    exterior_receipt: Optional[Mapping[str, Any]] = None,
    baseline: Optional[Mapping[str, Any]] = None,
    mm_per_pt: Optional[float] = None,
    page_words: Sequence[tuple[Any, ...]] = (),
) -> dict[str, Any]:
    """AG09 + AG15: distinguish main-house vs secondary/granny-flat rooms and compute independent ceiling planes.

    Uses locked structural exterior geometry + authenticated ``party_dividers``
    (zero hardcoding) to separate multi-dwelling wings, isolates ``GARAGE`` as
    its own fire-separated ceiling plane, computes continuous truss bottom-chord
    ceiling areas over internal stud walls, and extracts open covered lined
    ceilings (alfresco/porch) via ``pb_native_balanced_area_table``.
    """
    result: dict[str, Any] = {
        "schema_version": RESIDENTIAL_MATERIALS_SCHEMA_VERSION,
        "dwelling_wing_count": 1,
        "room_wings": {},
        "enclosed_ceiling_planes": [],
        "open_lined_ceiling_planes": [],
        "area_table_status": None,
    }
    if not isinstance(mm_per_pt, (int, float)) or not math.isfinite(mm_per_pt) or mm_per_pt <= 0:
        return result

    scale = float(mm_per_pt)
    area_factor = (scale / 1000.0) ** 2

    # 1. Read balanced area table & lined open-space ceiling notes from floor plan
    table_rows = ()
    lined_open_names: frozenset[str] = frozenset()
    open_space_entries: list[dict[str, Any]] = []
    try:
        from pb_layered_plan_publication import lined_ceiling_names, open_space_name, open_spaces
        from pb_native_balanced_area_table import BALANCED, read_balanced_area_table

        with fitz.open(pdf_path) as doc:
            if 0 <= floor_plan_page_index < len(doc):
                page = doc[floor_plan_page_index]
                words = list(page_words) if page_words else list(page_text(page, "words"))
                table = read_balanced_area_table(page, page_no=floor_plan_page_index + 1)
                result["area_table_status"] = table.status
                if table.status == BALANCED:
                    table_rows = table.rows
                lined_open_names = lined_ceiling_names(words)
                room_boxes = [
                    _polygon_from_region(r).bounds
                    for r in regions
                    if _polygon_from_region(r) is not None
                ]
                for row, _finish_word in open_spaces(table_rows, words, room_boxes):
                    norm_name = open_space_name(row.label)
                    if norm_name not in lined_open_names:
                        continue
                    lbl_clean = row.label.removesuffix(" AREA").strip()
                    is_gf = bool(re.match(r"^(?:GF|GRANNY)\b", lbl_clean, re.IGNORECASE))
                    open_space_entries.append({
                        "plane_id": f"open_ceiling:{lbl_clean.lower().replace(' ', '_')}",
                        "label": lbl_clean.title(),
                        "dwelling_wing": "granny_flat" if is_gf else "main_house",
                        "space_kind": norm_name.lower(),
                        "measured_ceiling_area_m2": round(float(row.amount_m2), 4),
                        "basis": f"balanced_area_table_with_lined_ceiling_note:{norm_name}",
                    })
    except Exception:
        pass
    result["open_lined_ceiling_planes"] = open_space_entries

    # 2. Partition building exterior & rooms using locked party wall dividers (AG15)
    party_dividers = list((exterior_receipt or {}).get("party_dividers") or ())
    approved_ext_dict = (baseline or {}).get("approved_exterior") or exterior_receipt or {}
    ext_pts = approved_ext_dict.get("polygon_pdf_pts")
    outer_poly: Optional[Polygon] = None
    if ext_pts and len(ext_pts) >= 3:
        cand = Polygon(ext_pts)
        if not cand.is_valid:
            cand = cand.buffer(0)
        if not cand.is_empty and cand.geom_type == "Polygon":
            outer_poly = cand

    reg_polys: dict[str, tuple[Mapping[str, Any], Polygon]] = {}
    for reg in regions:
        rid = str(reg.get("region_id") or "")
        poly = _polygon_from_region(reg)
        if rid and poly is not None:
            reg_polys[rid] = (reg, poly)

    has_gf_indicators = any(
        re.match(r"^(?:GF|GRANNY)\b", str(e.get("label") or ""), re.IGNORECASE)
        for e in open_space_entries
    ) or any(
        re.search(r"\b(?:GF|GRANNY\s*FLAT)\b", str(w[4]), re.IGNORECASE)
        for w in page_words
        if len(w) >= 5
    )

    wing_polygons: list[tuple[str, Polygon]] = []
    room_wings: dict[str, str] = {}

    if outer_poly is not None and party_dividers:
        # Split outer envelope cleanly along the primary party divider wall
        div = party_dividers[0]
        db = div.get("wall_bounds_pdf_pts")
        orient = str(div.get("orientation") or "vertical").lower()
        if isinstance(db, (list, tuple)) and len(db) == 4:
            ob = outer_poly.bounds
            if orient == "vertical":
                mid_x = 0.5 * (float(db[0]) + float(db[2]))
                part_a = outer_poly.intersection(box(ob[0] - 5.0, ob[1] - 5.0, mid_x, ob[3] + 5.0))
                part_b = outer_poly.intersection(box(mid_x, ob[1] - 5.0, ob[2] + 5.0, ob[3] + 5.0))
            else:
                mid_y = 0.5 * (float(db[1]) + float(db[3]))
                part_a = outer_poly.intersection(box(ob[0] - 5.0, ob[1] - 5.0, ob[2] + 5.0, mid_y))
                part_b = outer_poly.intersection(box(ob[0] - 5.0, mid_y, ob[2] + 5.0, ob[3] + 5.0))

            parts = [p for p in (part_a, part_b) if not p.is_empty and p.area > 0]
            if len(parts) == 2:
                parts.sort(key=lambda p: p.area, reverse=True)
                sec_name = "granny_flat" if has_gf_indicators else "secondary_dwelling"
                wing_polygons = [("main_house", parts[0]), (sec_name, parts[1])]
                result["dwelling_wing_count"] = 2

    if not wing_polygons and outer_poly is not None:
        wing_polygons = [("main_house", outer_poly)]

    # Assign every room to its physical dwelling wing
    for rid, (reg, rpoly) in reg_polys.items():
        if len(wing_polygons) == 1:
            room_wings[rid] = wing_polygons[0][0]
        elif wing_polygons:
            best_w = max(wing_polygons, key=lambda item: rpoly.intersection(item[1]).area)[0]
            room_wings[rid] = best_w
        else:
            room_wings[rid] = "main_house"
    result["room_wings"] = room_wings

    # 3. Compute independent enclosed ceiling planes per dwelling wing + separate GARAGE (AG09)
    enclosed_planes: list[dict[str, Any]] = []
    garage_polys: list[tuple[str, Polygon]] = [
        (rid, rpoly)
        for rid, (reg, rpoly) in reg_polys.items()
        if re.search(r"\bGARAGE\b", str(reg.get("display_name") or ""), re.IGNORECASE)
    ]

    ext_wall_buf_pt = min(4.5, max(1.5, 90.0 / scale))
    garage_outer_union = None
    if garage_polys and outer_poly is not None:
        g_union = unary_union([gp.buffer(ext_wall_buf_pt, join_style=2) for _, gp in garage_polys]).intersection(outer_poly)
        if not g_union.is_empty:
            garage_outer_union = g_union
            g_area_m2 = round(float(g_union.area) * area_factor, 4)
            g_inner_m2 = round(sum(gp.area for _, gp in garage_polys) * area_factor, 4)
            enclosed_planes.append({
                "plane_id": "ceiling_plane:garage",
                "label": "Garage",
                "dwelling_wing": room_wings.get(garage_polys[0][0], "main_house"),
                "plane_kind": "garage",
                "measured_ceiling_area_m2": g_area_m2,
                "inside_face_area_m2": g_inner_m2,
                "member_region_ids": [rid for rid, _ in garage_polys],
                "basis": "structural_garage_ceiling_plane_independent_of_living",
            })

    for wing_id, wpoly in wing_polygons:
        wing_living_poly = wpoly.difference(garage_outer_union) if garage_outer_union is not None else wpoly
        if wing_living_poly.is_empty:
            continue
        wing_rids = [
            rid for rid, w in room_wings.items()
            if w == wing_id and rid not in {g[0] for g in garage_polys}
        ]
        wing_inner_m2 = round(sum(reg_polys[rid][1].area for rid in wing_rids if rid in reg_polys) * area_factor, 4)
        wing_struct_m2 = round(float(wing_living_poly.area) * area_factor, 4)
        enclosed_planes.append({
            "plane_id": f"ceiling_plane:{wing_id}_living",
            "label": "Granny Flat Living" if wing_id == "granny_flat" else ("Main House Living" if len(wing_polygons) > 1 else "Dwelling Living"),
            "dwelling_wing": wing_id,
            "plane_kind": "dwelling_living",
            "measured_ceiling_area_m2": wing_struct_m2,
            "inside_face_area_m2": wing_inner_m2,
            "member_region_ids": wing_rids,
            "member_room_count": len(wing_rids),
            "basis": "continuous_truss_bottom_chord_ceiling_over_internal_partitions_split_by_party_wall",
        })

    result["enclosed_ceiling_planes"] = enclosed_planes
    return result
