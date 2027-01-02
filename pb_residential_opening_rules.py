"""Residential opening-boundary rules (AG12) and opening completeness audit (AG13).

Implements Bryce's Dec 17 approved residential measurement rules across all
supported door, window, garage, slider, bifold and open-passage types:
  - The jamb defines the opening boundary.
  - Architraves use the same finishing boundary for takeoff purposes, ignoring
    ordinary 1-2 mm differences unless explicitly specified otherwise.
  - Use the printed nominal door width when authenticated against its
    structural opening.
  - Do not invent frame allowances (0.0 mm invented allowance).
  - Where sidelights, glass panels or additional framing are explicitly shown,
    measure the documented assembly appropriately.
  - Preserve wall area above the authenticated opening head.
  - Do not mistake an unrelated dimension for a door width.
"""
from __future__ import annotations

from collections import Counter
from dataclasses import dataclass
import math
import re
from typing import Any, Mapping, Optional, Sequence

from shapely.geometry import Polygon, box

RESIDENTIAL_OPENING_RULES_SCHEMA_VERSION = "1.0.0"

ARCHITRAVE_TOLERANCE_MM = 2.0
DEFAULT_INVENTED_FRAME_ALLOWANCE_MM = 0.0

_GLAZING_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("obscure_sliding_glass", re.compile(r"\b(?:SGW|ASW|SW)\b.*\bOBS(?:C)?\b|\bOBS(?:C)?\b.*\b(?:SGW|ASW|SW)\b", re.IGNORECASE)),
    ("sliding_glass", re.compile(r"\b(?:SGW|ASW|SW)\b", re.IGNORECASE)),
    ("double_hung", re.compile(r"\b(?:ADH|DHW|DH|DOUBLE\s+HUNG)\b", re.IGNORECASE)),
    ("fixed_glass", re.compile(r"\b(?:FG|FW|FIXED\s+GLASS|AFW)\b", re.IGNORECASE)),
    ("awning", re.compile(r"\b(?:AWN(?:ING)?|AAW|AW)\b", re.IGNORECASE)),
    ("louvre", re.compile(r"\b(?:LOUV(?:RE)?|ALW|LW)\b", re.IGNORECASE)),
    ("obscure", re.compile(r"\bOBS(?:C)?\b", re.IGNORECASE)),
)

_WIN_MM_PAIR_RE = re.compile(
    r"\b(\d,?\d{3}|[3-9]\d{2})\s*[-–xX×]\s*(\d,?\d{3}|[3-9]\d{2})\b",
)
_WIN_COMPACT_PAIR_RE = re.compile(
    r"\b(\d{2})\s*[-–xX×]\s*(\d{2})\s*(ADH|ASW|SGW|AAW|AFW|ALW|FG|AWN|OBS|WIN|SW|FW|DH|AW|LW)\b",
    re.IGNORECASE,
)
_WIN_HHWW_CODE_RE = re.compile(
    r"\b(\d{2})(\d{2})\s+(SW|FW|DH|AW|LW|ASW|ADH|SGW|AFW|AAW|ALW|FG|AWN|OBS|WIN)\b",
    re.IGNORECASE,
)
_WIN_GLAZING_TOKEN_RE = re.compile(r"\b(?:ASW|ADH|SGW|AAW|AFW|ALW|FG|AWN|LOUV|OBS|OBSC|WIN|SW|DH)\b", re.IGNORECASE)
_DOOR_COMPACT_PAIR_RE = re.compile(
    r"\b(\d{2})\s*[-–xX×]\s*(\d{2})\s*[-–]?\s*(ASSD|ASD|SGD|BIFOLD|STACKER|SD)\b",
    re.IGNORECASE,
)
_DOOR_HHWW_CODE_RE = re.compile(
    r"\b(\d{2})(\d{2})\s+(SGD|ASD|ASSD|SECTIONAL|PANEL(?:\s+LIFT)?|ROLLER|BIFOLD|STACKER|SD)\b",
    re.IGNORECASE,
)
DOOR_LEAF_MM = (520, 620, 720, 770, 820, 870, 920, 1020)
_DOOR_SINGLE_WIDTH_RE = re.compile(
    r"^(?:\d,?\d{3}|[5-9]\d{2})(?:\s*(?:CS|CSD|VSD|RSD|ROBE|SLD|DRS|DOOR|EXT|PANEL|LIFT|ROLLER|SQ\s*SET))?$",
    re.IGNORECASE,
)
_DOOR_PAIR_RE = re.compile(
    r"\b(1,?\d{3}|2,?\d{3})\s*[-–xX×]\s*(\d,?\d{3}|[6-9]\d{2})\b",
)
_NON_OPENING_LABEL_RE = re.compile(r"\b(?:NICHE|STEP|FALL|TAP|DP|WM|EHWS|CABINET|SHELF|SINK|FW|TR-H)\b", re.IGNORECASE)


def bind_nearest_opening_labels(
    openings: Sequence[Mapping[str, Any]],
    page_words: Sequence[tuple[Any, ...]],
    *,
    mm_per_pt: Optional[float],
) -> list[dict[str, Any]]:
    """Bind printed nearby window/door dimension & glazing labels to unlabelled openings.

    Works generically across Australian residential CAD conventions:
      - Full mm pair: ``1,200 - 1,810 asw``, ``600 - 1,210 asw obs`` (incl. 2-line wraps)
      - Compact code pair: ``18 - 09 adh``, ``12 - 18 asw``
    Requires the parsed width to agree with the drawn geometric opening span so
    unrelated nearby labels (e.g. niches or cabinet widths) are rejected.
    """
    if not page_words or not isinstance(mm_per_pt, (int, float)) or mm_per_pt <= 0:
        return [dict(o) for o in openings]

    lines: dict[tuple[Any, Any], list[tuple[Any, ...]]] = {}
    for w in page_words:
        if len(w) >= 8:
            lines.setdefault((w[5], w[6]), []).append(w)
    line_items: list[tuple[str, Any]] = []
    for ws in lines.values():
        ws = sorted(ws, key=lambda x: x[7])
        txt = " ".join(str(w[4]) for w in ws)
        bb = box(
            min(float(w[0]) for w in ws),
            min(float(w[1]) for w in ws),
            max(float(w[2]) for w in ws),
            max(float(w[3]) for w in ws),
        )
        line_items.append((txt, bb))

    # Collect callout boxes already owned by open-passage / open-frame openings
    # so adjacent hinged or cavity-slider doors can never inherit a nearby
    # open-passage callout (e.g. "2,100 x 1,030" stealing an adjacent "870" door).
    open_frame_callout_boxes: list[Any] = []
    for op in openings:
        if classify_opening_category(op) == "open_passage":
            cb = op.get("source_callout_bounds")
            if isinstance(cb, (list, tuple)) and len(cb) == 4:
                open_frame_callout_boxes.append(box(*cb).buffer(1.5))

    enriched: list[dict[str, Any]] = []
    for op in openings:
        row = dict(op)
        if row.get("label"):
            enriched.append(row)
            continue
        cat = classify_opening_category(row)
        b = row.get("bounds_pdf_pts")
        if not (isinstance(b, (list, tuple)) and len(b) == 4):
            enriched.append(row)
            continue
        wb = box(*b)
        geom_w_mm = max(float(b[2]) - float(b[0]), float(b[3]) - float(b[1])) * float(mm_per_pt)
        max_dist = 22.0 if cat == "window" else 18.0
        near = sorted(
            (
                (wb.distance(bb), txt, bb)
                for txt, bb in line_items
                if wb.distance(bb) <= max_dist
                and (
                    cat == "open_passage"
                    or not any(bb.intersects(ocb) for ocb in open_frame_callout_boxes)
                )
            ),
            key=lambda item: (item[0], item[1]),
        )
        if not near:
            enriched.append(row)
            continue

        # Build candidate strings: individual nearby lines + adjacent 2-line concatenations.
        # For internal hinged/cavity/robe doors, prefer clean single lines over concatenating
        # unrelated nearby callouts (only join when one line is a keyword fragment without digits).
        candidates: list[tuple[float, str]] = [(d, txt) for d, txt, _ in near]
        for i in range(len(near)):
            d1, t1, bb1 = near[i]
            for j in range(len(near)):
                if i == j:
                    continue
                d2, t2, bb2 = near[j]
                if bb1.distance(bb2) <= 12.0:
                    if cat in ("hinged_door", "cavity_slider", "robe_slider") and _DOOR_SINGLE_WIDTH_RE.match(t1.strip()):
                        continue
                    candidates.append((min(d1, d2) + 0.1, f"{t1} {t2}"))

        best: Optional[tuple[float, Optional[float], float, str, Optional[str]]] = None  # (score, h_mm, w_mm, label_txt, upgraded_cat)
        if cat == "window":
            for dist, txt in candidates:
                if "NICHE" in txt.upper():
                    continue
                m_mm = _WIN_MM_PAIR_RE.search(txt)
                if m_mm and _WIN_GLAZING_TOKEN_RE.search(txt):
                    h_val = float(int(m_mm.group(1).replace(",", "")))
                    w_val = float(int(m_mm.group(2).replace(",", "")))
                    if 300.0 <= h_val <= 3000.0 and 300.0 <= w_val <= 6000.0:
                        tol = max(120.0, 0.12 * w_val)
                        if abs(w_val - geom_w_mm) <= tol:
                            score = dist + abs(w_val - geom_w_mm) / 100.0
                            if best is None or score < best[0]:
                                best = (score, h_val, w_val, txt.strip(), None)
                m_cmp = _WIN_COMPACT_PAIR_RE.search(txt)
                if m_cmp:
                    h_val = float(int(m_cmp.group(1)) * 100)
                    w_val = float(int(m_cmp.group(2)) * 100)
                    if 300.0 <= h_val <= 3000.0 and 300.0 <= w_val <= 6000.0:
                        tol = max(120.0, 0.12 * w_val)
                        if abs(w_val - geom_w_mm) <= tol:
                            score = dist + abs(w_val - geom_w_mm) / 100.0
                            if best is None or score < best[0]:
                                best = (score, h_val, w_val, txt.strip(), None)
                m_hhww = _WIN_HHWW_CODE_RE.search(txt)
                if m_hhww:
                    h_val = float(int(m_hhww.group(1)) * 100)
                    w_val = float(int(m_hhww.group(2)) * 100)
                    if 300.0 <= h_val <= 3000.0 and 300.0 <= w_val <= 6000.0:
                        tol = max(120.0, 0.12 * w_val)
                        if abs(w_val - geom_w_mm) <= tol:
                            score = dist + abs(w_val - geom_w_mm) / 100.0
                            if best is None or score < best[0]:
                                best = (score, h_val, w_val, txt.strip(), None)
                # Glazed wall-gap openings can also be sliding/stacker/garage/hinged/cavity doors
                m_dhhww = _DOOR_HHWW_CODE_RE.search(txt)
                if m_dhhww:
                    h_val = float(int(m_dhhww.group(1)) * 100)
                    w_val = float(int(m_dhhww.group(2)) * 100)
                    tok = m_dhhww.group(3).upper()
                    if 1800.0 <= h_val <= 3000.0 and 600.0 <= w_val <= 6500.0:
                        tol = max(160.0, 0.14 * w_val)
                        if abs(w_val - geom_w_mm) <= tol:
                            up_cat = (
                                "garage_door" if any(k in tok for k in ("SECTIONAL", "PANEL", "ROLLER"))
                                else ("stacker" if "ASSD" in tok or "STACKER" in tok else ("bifold" if "BIFOLD" in tok else "sliding_door"))
                            )
                            score = dist + abs(w_val - geom_w_mm) / 100.0
                            if best is None or score < best[0]:
                                best = (score, h_val, w_val, txt.strip(), up_cat)
                elif _DOOR_SINGLE_WIDTH_RE.match(txt.strip()):
                    t_clean = txt.strip()
                    m_num = re.search(r"(\d,?\d{3}|[5-9]\d{2})", t_clean)
                    # glass drawn in the wall is a window: a figure alone makes it a door only when it is a door leaf's width,
                    # as a step, a bench or a setting-out size is printed beside windows too
                    said_a_door = bool(re.search(r"[A-Z]", t_clean, re.IGNORECASE))
                    if m_num and (said_a_door or int(m_num.group(1).replace(",", "")) in DOOR_LEAF_MM):
                        w_val = float(int(m_num.group(1).replace(",", "")))
                        if 520.0 <= w_val <= 1500.0 and abs(w_val - geom_w_mm) <= max(130.0, 0.14 * w_val):
                            u = t_clean.upper()
                            up_cat = (
                                "cavity_slider" if ("CSD" in u or re.search(r"\bCS\b", u))
                                else ("open_passage" if "SQ" in u else "robe_slider" if re.search(r"VSD|RSD|ROBE", u) else "sliding_door" if "SLD" in u else "hinged_door")
                            )
                            score = dist + abs(w_val - geom_w_mm) / 100.0 + 0.5
                            if best is None or score < best[0]:
                                best = (score, None, w_val, t_clean, up_cat)
        else:
            # General door / garage / open-passage label binding
            is_single_width_door = cat in ("hinged_door", "cavity_slider", "robe_slider")
            for dist, txt in candidates:
                t_clean = txt.strip()
                if _NON_OPENING_LABEL_RE.search(t_clean) or _WIN_GLAZING_TOKEN_RE.search(t_clean):
                    continue
                # 1. Compact sliding/stacker door code: "21 - 15 - asd", "21 - 27 - assd"
                m_dcmp = _DOOR_COMPACT_PAIR_RE.search(t_clean)
                if m_dcmp:
                    h_val = float(int(m_dcmp.group(1)) * 100)
                    w_val = float(int(m_dcmp.group(2)) * 100)
                    if 1800.0 <= h_val <= 3000.0 and 600.0 <= w_val <= 6500.0:
                        tol = max(140.0, 0.14 * w_val)
                        if abs(w_val - geom_w_mm) <= tol:
                            score = dist + abs(w_val - geom_w_mm) / 100.0
                            if best is None or score < best[0]:
                                best = (score, h_val, w_val, t_clean, None)
                    continue
                # 1b. Compact 4-digit HHWW door code: "2430 SGD", "2148 SECTIONAL"
                m_dhhww = _DOOR_HHWW_CODE_RE.search(t_clean)
                if m_dhhww:
                    h_val = float(int(m_dhhww.group(1)) * 100)
                    w_val = float(int(m_dhhww.group(2)) * 100)
                    tok = m_dhhww.group(3).upper()
                    if 1800.0 <= h_val <= 3000.0 and 600.0 <= w_val <= 6500.0:
                        tol = max(160.0, 0.14 * w_val)
                        if abs(w_val - geom_w_mm) <= tol:
                            up_cat = (
                                "garage_door" if any(k in tok for k in ("SECTIONAL", "PANEL", "ROLLER"))
                                else ("stacker" if "ASSD" in tok or "STACKER" in tok else ("bifold" if "BIFOLD" in tok else "sliding_door"))
                            )
                            score = dist + abs(w_val - geom_w_mm) / 100.0
                            if best is None or score < best[0]:
                                best = (score, h_val, w_val, t_clean, up_cat)
                    continue
                # 2. Full H x W / H - W pair: "2,100 - 4,800 Panel Lift Door", "2,100 x 1,000"
                #    Do NOT allow a bare "H x W" open-passage callout to overwrite a hinged/cavity/robe door.
                m_dpair = _DOOR_PAIR_RE.search(t_clean)
                if m_dpair and (
                    not is_single_width_door
                    or re.search(r"\b(?:DOOR|HINGED|PANEL|SLID|STACK|BIFOLD|CSD|CS|VSD)\b", t_clean, re.IGNORECASE)
                ):
                    h_val = float(int(m_dpair.group(1).replace(",", "")))
                    w_val = float(int(m_dpair.group(2).replace(",", "")))
                    if 1800.0 <= h_val <= 3000.0 and 600.0 <= w_val <= 6500.0:
                        tol = max(140.0, 0.14 * w_val)
                        if abs(w_val - geom_w_mm) <= tol:
                            score = dist + abs(w_val - geom_w_mm) / 100.0
                            if best is None or score < best[0]:
                                best = (score, h_val, w_val, t_clean, None)
                    continue
                # 3. Single nominal door width: "870", "720", "1,200", "720 cs", "1,800 vsd"
                if _DOOR_SINGLE_WIDTH_RE.match(t_clean):
                    m_num = re.search(r"(\d,?\d{3}|[5-9]\d{2})", t_clean)
                    if m_num:
                        w_val = float(int(m_num.group(1).replace(",", "")))
                        if 520.0 <= w_val <= 5500.0:
                            tol = max(130.0, 0.14 * w_val)
                            if abs(w_val - geom_w_mm) <= tol:
                                penalty = 0.0 if is_single_width_door else 0.5
                                score = dist + abs(w_val - geom_w_mm) / 100.0 + penalty
                                if best is None or score < best[0]:
                                    best = (score, None, w_val, t_clean, None)

        if best is not None:
            _, h_val, w_val, lbl, up_cat = best
            row["label"] = lbl
            if h_val is not None:
                row["height_mm"] = h_val
            row["width_mm"] = w_val
            row["printed_width_mm"] = w_val
            if up_cat is not None:
                row["opening_category"] = up_cat
            elif "ASSD" in lbl.upper() and cat == "sliding_door":
                row["opening_category"] = "stacker"
        enriched.append(row)
    return enriched


_PURE_NUMERIC_LABEL_RE = re.compile(r"^\d{3,4}$")


ROOM_TO_OPENING_MM = 130.0
_INDOOR_ROOM_RE = re.compile(r"\b(?:LIVING|KITCHEN|MEALS|DINING|FAMILY|ENTRY)\b(?!\s+COURT)", re.IGNORECASE)


def room_is_at_opening(poly: Polygon, opening_box: Any, mm_per_pt: Optional[float]) -> bool:
    """True when the opening is in one of this room's walls.

    Room outlines may stop short of the drawn wall face, so the room is looked for up to 130 mm out from either face of
    the opening. It has to run along at least half the opening: a room round the corner does not.
    """
    if poly.boundary.intersects(opening_box.buffer(1.5)):
        return True
    if not mm_per_pt or mm_per_pt <= 0:
        return False
    x0, y0, x1, y1 = opening_box.bounds
    reach = ROOM_TO_OPENING_MM / float(mm_per_pt)
    along_x = (x1 - x0) >= (y1 - y0)
    for a, b in ((-reach, 0.0), (0.0, reach)):
        side = box(x0, y0 + a, x1, y0) if along_x and a else box(x0, y1, x1, y1 + b) if along_x else (
            box(x0 + a, y0, x0, y1) if a else box(x1, y0, x1 + b, y1))
        seen = poly.intersection(side)
        if seen.is_empty:
            continue
        sx0, sy0, sx1, sy1 = seen.bounds
        if (sx1 - sx0 if along_x else sy1 - sy0) >= 0.5 * (x1 - x0 if along_x else y1 - y0):
            return True
    return False


SET_BACK_MM = 150.0


def _place_on_outer_wall(row: dict[str, Any], outer_wall: Any, regions, mm_per_pt: float) -> None:
    """Outside or inside wall by the traced outer wall line, not by how many named rooms were found beside the opening."""
    from pb_residential_wall_envelope import OUTDOOR_SPACE_RE

    opening = box(*row["bounds_pdf_pts"])
    away = outer_wall.boundary.distance(opening) * mm_per_pt
    outside = away <= 60.0
    if not outside and away <= SET_BACK_MM and row.get("opening_category") in ("window", "sliding_door", "stacker"):
        # glass set back in a thick wall is in the outer wall when the open air is on one side of it
        from pb_residential_opening_heights import _outward_side

        homes = list(getattr(outer_wall, "geoms", [outer_wall]))
        outside = _outward_side(tuple(row["bounds_pdf_pts"]), min(homes, key=lambda h: h.distance(opening)), mm_per_pt) is not None
    for reg in regions:
        name = str(reg.get("display_name") or "")
        if not outside and OUTDOOR_SPACE_RE.search(name) and not _INDOOR_ROOM_RE.search(name) and len(reg.get("polygon_pdf_pts") or ()) >= 3:
            outside = room_is_at_opening(Polygon(reg["polygon_pdf_pts"]).buffer(0), opening, mm_per_pt)
    rooms = list(row.get("adjacent_room_ids") or ())
    if str(row.get("opening_category") or "") == "robe_slider":        # a robe is inside even when it backs onto the outer wall
        outside = False
    if outside:
        row["wall_location"] = "external"
        if row.get("facade_orientation") == "internal":
            row["facade_orientation"] = "unresolved"
        if len(rooms) == 2:
            row["host_wall_id"] = f"wall-host:{'|'.join(sorted(rooms))}|EXTERIOR"
    elif outer_wall.contains(opening.centroid) and str(row.get("opening_category") or "") != "window":   # a window may face a court that was not traced
        row["wall_location"] = row["facade_orientation"] = "internal"
        if len(rooms) == 1:
            row["host_wall_id"] = f"wall-host:{rooms[0]}|UNNAMED_SPACE"


_PLAIN_DOOR_TAG_RE = re.compile(r"D\s*-?\s*\d{1,3}[A-Z]?")


def bind_opening_wall_hosts(
    openings: Sequence[Mapping[str, Any]],
    regions: Sequence[Mapping[str, Any]],
    *,
    mm_per_pt: Optional[float] = None,
    exterior_wall_envelope: Mapping[str, Any] | None = None,
) -> list[dict[str, Any]]:
    """Bind each opening to its physical wall host (internal partition vs exterior wall)
    and adjacent closed rooms using simple, direct polygon boundary contact.
    """
    from pb_residential_wall_envelope import outline_shape
    outer_wall = outline_shape(exterior_wall_envelope)
    if outer_wall is not None and outer_wall.geom_type != "Polygon" and not (exterior_wall_envelope or {}).get("other_outer_rings_pdf_pts"):
        outer_wall = None
    if not regions:
        return [dict(o) for o in openings]

    room_polys: list[tuple[str, str, Polygon]] = []
    for reg in regions:
        pts = reg.get("polygon_pdf_pts")
        if not pts or len(pts) < 3:
            continue
        holes = reg.get("interior_hole_rings_pdf_pts") or ()
        poly = Polygon(pts, holes)
        if not poly.is_valid:
            poly = poly.buffer(0)
        if poly.is_empty or poly.geom_type != "Polygon":
            continue
        rid = str(reg.get("region_id") or "")
        name = str(reg.get("display_name") or rid)
        # Skip tiny unclassified noise polygons when determining room hosts
        if str(reg.get("role") or "") == "unclassified_enclosed_region":
            continue
        room_polys.append((rid, name, poly))

    buf_pt = 3.5
    if isinstance(mm_per_pt, (int, float)) and mm_per_pt > 0:
        buf_pt = min(6.0, max(2.5, 130.0 / float(mm_per_pt)))

    env_bounds = None
    if room_polys:
        env_bounds = (
            min(p.bounds[0] for _, _, p in room_polys),
            min(p.bounds[1] for _, _, p in room_polys),
            max(p.bounds[2] for _, _, p in room_polys),
            max(p.bounds[3] for _, _, p in room_polys),
        )

    hosted: list[dict[str, Any]] = []
    for op in openings:
        row = dict(op)
        b = row.get("bounds_pdf_pts")
        if not (isinstance(b, (list, tuple)) and len(b) == 4):
            hosted.append(row)
            continue
        cx = round(0.5 * (float(b[0]) + float(b[2])), 2)
        cy = round(0.5 * (float(b[1]) + float(b[3])), 2)
        row["centroid_pdf_pts"] = [cx, cy]
        obox = box(*b).buffer(buf_pt)
        touching: list[tuple[float, str, str]] = []
        for rid, name, poly in room_polys:
            inter = poly.boundary.intersection(obox)
            if not inter.is_empty:
                touching.append((float(inter.length), rid, name))
        touching.sort(key=lambda t: (-t[0], t[1]))
        top = touching[:2]
        adj_ids = [t[1] for t in top]
        adj_names = [t[2] for t in top]
        if len(adj_ids) == 2:
            a, b_id = sorted(adj_ids)
            row["host_wall_id"] = f"wall-host:{a}|{b_id}"
            row["wall_location"] = "internal"
            row["facade_orientation"] = "internal"
            row["adjacent_room_ids"] = adj_ids
            row["adjacent_room_names"] = adj_names
            row["host_wall_bound"] = True
        elif len(adj_ids) == 1:
            row["host_wall_id"] = f"wall-host:{adj_ids[0]}|EXTERIOR"
            row["wall_location"] = "external"
            wide = _width_found(row, mm_per_pt)
            if row.get("opening_category") == "open_passage" and "GARAGE" in adj_names[0].upper() and 2100.0 <= wide <= 6500.0:
                row.update(opening_category="garage_door", named_by="GARAGE")      # the way in for the car, whatever kind of door is fitted
            row["adjacent_room_ids"] = adj_ids
            row["adjacent_room_names"] = adj_names
            row["host_wall_bound"] = True
            # AG12: determine physical facade orientation relative to adjacent room & envelope
            is_horiz = (float(b[2]) - float(b[0])) >= (float(b[3]) - float(b[1]))
            room_poly_0 = next((p for rid, _, p in room_polys if rid == adj_ids[0]), None)
            if room_poly_0 is not None:
                rc = room_poly_0.centroid
                if is_horiz:
                    row["facade_orientation"] = "north_top" if cy < rc.y else "south_bottom"
                else:
                    row["facade_orientation"] = "west_left" if cx < rc.x else "east_right"
            elif env_bounds is not None:
                ecx = 0.5 * (env_bounds[0] + env_bounds[2])
                ecy = 0.5 * (env_bounds[1] + env_bounds[3])
                if is_horiz:
                    row["facade_orientation"] = "north_top" if cy < ecy else "south_bottom"
                else:
                    row["facade_orientation"] = "west_left" if cx < ecx else "east_right"
        else:
            row.setdefault("adjacent_room_ids", [])
            row.setdefault("adjacent_room_names", [])
            row["host_wall_bound"] = False
            row.setdefault("facade_orientation", "unresolved")
        if row.get("opening_category") == "open_passage" and _PLAIN_DOOR_TAG_RE.fullmatch(str(row.get("label") or "").strip().upper()):
            # the plan names it a door and draws no leaf: a wide one slides
            wide = float(row.get("width_mm") or row.get("measured_opening_width_mm") or 0.0)
            row["opening_category"] = "sliding_door" if wide >= 1500.0 else "door"
        if outer_wall is not None and mm_per_pt:
            _place_on_outer_wall(row, outer_wall, regions, float(mm_per_pt))
        hosted.append(row)
    _the_way_in_to_a_garage(hosted, mm_per_pt)
    return hosted


def _width_found(row: Mapping[str, Any], mm_per_pt: Optional[float]) -> float:
    """An opening's width as read, or else as drawn."""
    b = row.get("bounds_pdf_pts") or (0.0, 0.0, 0.0, 0.0)
    return float(row.get("width_mm") or row.get("measured_opening_width_mm") or max(float(b[2]) - float(b[0]), float(b[3]) - float(b[1])) * float(mm_per_pt or 0.0))


def _the_way_in_to_a_garage(hosted: list[dict[str, Any]], mm_per_pt: Optional[float] = None) -> None:
    """A garage no door was found for, with an opening a car fits through in its outside wall, and no window tag on it: that is its door."""
    alone = [r for r in hosted if len(r.get("adjacent_room_names") or ()) == 1 and "GARAGE" in str(r["adjacent_room_names"][0]).upper()]
    with_a_door = {r["adjacent_room_ids"][0] for r in alone if r.get("opening_category") == "garage_door"}
    for r in alone:
        wide = _width_found(r, mm_per_pt)
        if (r["adjacent_room_ids"][0] not in with_a_door and r.get("opening_category") in ("window", "door") and 2400.0 <= wide <= 6500.0
                and not re.match(r"[GFUL]?W", str(r.get("label") or "").strip().upper())):
            r.update(opening_category="garage_door", named_by="GARAGE")


_LIFT_OFF_HINGE_RE = re.compile(r"\bLIFT[\s-]?OFF\s+HINGES?\b|\bLOH\b", re.IGNORECASE)


def detect_lift_off_hinge_annotations(page_words: Sequence[tuple[Any, ...]]) -> list[dict[str, Any]]:
    """AG34: detect lift-off hinge hardware annotations from original page text."""
    if not page_words:
        return []
    lines: dict[tuple[Any, Any], list[tuple[Any, ...]]] = {}
    for w in page_words:
        if len(w) >= 8:
            lines.setdefault((w[5], w[6]), []).append(w)
    hits: list[dict[str, Any]] = []
    for ws in lines.values():
        ws = sorted(ws, key=lambda x: x[7])
        txt = " ".join(str(w[4]) for w in ws)
        if _LIFT_OFF_HINGE_RE.search(txt):
            hits.append({
                "hardware_type": "lift_off_hinges",
                "source_text": txt,
                "bbox_pdf_pts": [
                    round(min(float(w[0]) for w in ws), 2),
                    round(min(float(w[1]) for w in ws), 2),
                    round(max(float(w[2]) for w in ws), 2),
                    round(max(float(w[3]) for w in ws), 2),
                ],
                "scope": "general_note_local_callout_takes_precedence",
            })
    return hits


def classify_opening_category(row: Mapping[str, Any]) -> str:
    """Normalise an opening row from either native-vector or raster pipeline."""
    explicit = row.get("opening_category")
    if explicit:
        return str(explicit)
    label = str(row.get("label") or "").upper()
    kind = str(row.get("kind") or "").lower()
    if "CSD" in label or "CAVITY" in label or kind == "cavity":
        return "cavity_slider"
    if "PANEL" in label or "ROLLER" in label or "SECTIONAL" in label or kind == "garage":
        return "garage_door"
    if "BIFOLD" in label:
        return "bifold"
    if ("CRNR" in label or "CORNER" in label) and "STACK" in label:
        return "corner_stacker"
    if "STACK" in label:
        return "stacker"
    if "SQ" in label or "SQUARE" in label or "OPENING" in label or kind == "open_frame":
        return "open_passage"
    if any(tok in label for tok in ("SGW", "FG", "AWN", "LOUV", "WINDOW")) or kind == "window":
        return "window"
    if kind in ("robe_slider", "robe_slider_threshold"):
        return "robe_slider"
    if kind in ("hinged", "swing"):
        return "hinged_door"
    if kind == "sliding":
        return "sliding_door"
    return kind or "unclassified_opening"


def infer_glazing_type(label: Optional[str]) -> Optional[str]:
    if not label:
        return None
    for name, pat in _GLAZING_PATTERNS:
        if pat.search(label):
            return name
    return None


@dataclass(frozen=True)
class OpeningBoundaryMeasurement:
    opening_id: str
    opening_category: str
    label: Optional[str]
    boundary_reference: str
    architrave_boundary_reference: str
    architrave_tolerance_mm: float
    invented_frame_allowance_mm: float
    printed_width_mm: Optional[float]
    documented_sidelight_width_mm: float
    takeoff_width_mm: Optional[float]
    geometric_width_mm: Optional[float]
    printed_vs_geometric_delta_mm: Optional[float]
    opening_height_mm: Optional[float]
    head_height_mm: Optional[float]
    sill_height_mm: Optional[float]
    wall_height_mm: Optional[float]
    wall_above_head_height_mm: Optional[float]
    opening_area_m2: Optional[float]
    wall_above_head_area_m2: Optional[float]
    glazing_type: Optional[str]
    swing_direction: Optional[str]
    host_authenticated: bool
    bounds_pdf_pts: Optional[tuple[float, float, float, float]]
    width_reconciliation_status: str = "UNRESOLVED"
    leaf_width_mm: Optional[float] = None
    clear_opening_width_mm: Optional[float] = None
    assembly_width_mm: Optional[float] = None
    host_wall_id: Optional[str] = None
    wall_location: Optional[str] = None
    adjacent_room_ids: tuple[str, ...] = ()
    adjacent_room_names: tuple[str, ...] = ()
    centroid_pdf_pts: Optional[tuple[float, float]] = None
    facade_orientation: Optional[str] = None
    physical_location_key: Optional[str] = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "opening_id": self.opening_id,
            "opening_category": self.opening_category,
            "label": self.label,
            "boundary_reference": self.boundary_reference,
            "architrave_boundary_reference": self.architrave_boundary_reference,
            "architrave_tolerance_mm": self.architrave_tolerance_mm,
            "invented_frame_allowance_mm": self.invented_frame_allowance_mm,
            "printed_width_mm": self.printed_width_mm,
            "documented_sidelight_width_mm": self.documented_sidelight_width_mm,
            "takeoff_width_mm": self.takeoff_width_mm,
            "geometric_width_mm": self.geometric_width_mm,
            "printed_vs_geometric_delta_mm": self.printed_vs_geometric_delta_mm,
            "opening_height_mm": self.opening_height_mm,
            "head_height_mm": self.head_height_mm,
            "sill_height_mm": self.sill_height_mm,
            "wall_height_mm": self.wall_height_mm,
            "wall_above_head_height_mm": self.wall_above_head_height_mm,
            "opening_area_m2": self.opening_area_m2,
            "wall_above_head_area_m2": self.wall_above_head_area_m2,
            "glazing_type": self.glazing_type,
            "swing_direction": self.swing_direction,
            "host_authenticated": self.host_authenticated,
            "host_wall_id": self.host_wall_id,
            "wall_location": self.wall_location,
            "adjacent_room_ids": list(self.adjacent_room_ids),
            "adjacent_room_names": list(self.adjacent_room_names),
            "centroid_pdf_pts": list(self.centroid_pdf_pts) if self.centroid_pdf_pts else None,
            "facade_orientation": self.facade_orientation,
            "physical_location_key": self.physical_location_key,
            "bounds_pdf_pts": list(self.bounds_pdf_pts) if self.bounds_pdf_pts else None,
            "width_reconciliation_status": self.width_reconciliation_status,
            "leaf_width_mm": self.leaf_width_mm,
            "clear_opening_width_mm": self.clear_opening_width_mm,
            "assembly_width_mm": self.assembly_width_mm,
        }


def measure_opening_with_jamb_rule(
    row: Mapping[str, Any],
    *,
    mm_per_pt: Optional[float] = None,
    default_head_height_mm: Optional[float] = None,
    wall_height_mm: Optional[float] = None,
    architrave_override_mm: Optional[float] = None,
) -> OpeningBoundaryMeasurement:
    """Apply Bryce's jamb/architrave residential opening-boundary rule."""
    opening_id = str(row.get("opening_id") or "opening-unknown")
    category = classify_opening_category(row)
    label = row.get("label")
    bounds_raw = row.get("bounds_pdf_pts")
    bounds = (
        tuple(float(v) for v in bounds_raw)
        if isinstance(bounds_raw, (list, tuple)) and len(bounds_raw) == 4
        else None
    )

    printed_width = row.get("printed_width_mm")
    if printed_width is None:
        printed_width = row.get("width_mm")
    printed_width_mm = float(printed_width) if isinstance(printed_width, (int, float)) and math.isfinite(printed_width) and printed_width > 0 else None

    # Only fall back to geometric span for openings without a printed nominal width
    # (e.g. native-vector unlabelled windows/robe sliders where bounds are drawn).
    geom_width_mm: Optional[float] = None
    if bounds is not None and mm_per_pt is not None and mm_per_pt > 0:
        span_pt = max(bounds[2] - bounds[0], bounds[3] - bounds[1])
        if span_pt > 0:
            geom_width_mm = round(span_pt * mm_per_pt, 1)

    sidelight_raw = row.get("documented_sidelight_width_mm")
    sidelight_mm = float(sidelight_raw) if isinstance(sidelight_raw, (int, float)) and sidelight_raw > 0 else 0.0

    # Rule: use printed nominal width when authenticated; zero invented allowance.
    base_width_mm = printed_width_mm if printed_width_mm is not None else geom_width_mm
    takeoff_width_mm = round(base_width_mm + sidelight_mm, 1) if base_width_mm is not None else None

    # Explicit height on opening always takes precedence over default head height.
    explicit_h = row.get("height_mm")
    opening_height_mm = float(explicit_h) if isinstance(explicit_h, (int, float)) and explicit_h > 0 else None

    explicit_head = row.get("head_height_mm")
    head_height_mm = (
        float(explicit_head)
        if isinstance(explicit_head, (int, float)) and explicit_head > 0
        else (
            opening_height_mm
            if (opening_height_mm is not None and category != "window")
            else (float(default_head_height_mm) if isinstance(default_head_height_mm, (int, float)) and default_head_height_mm > 0 else None)
        )
    )
    if opening_height_mm is None and head_height_mm is not None and category != "window":
        opening_height_mm = head_height_mm

    explicit_sill = row.get("sill_height_mm")
    if isinstance(explicit_sill, (int, float)) and explicit_sill >= 0:
        sill_height_mm: Optional[float] = float(explicit_sill)
    elif category == "window" and head_height_mm is not None and opening_height_mm is not None:
        sill_height_mm = round(max(0.0, head_height_mm - opening_height_mm), 1)
    elif category != "window":
        sill_height_mm = 0.0
    else:
        sill_height_mm = None

    wall_h = float(wall_height_mm) if isinstance(wall_height_mm, (int, float)) and wall_height_mm > 0 else None
    wall_above_head_mm: Optional[float] = None
    if wall_h is not None and head_height_mm is not None:
        wall_above_head_mm = round(max(0.0, wall_h - head_height_mm), 1)

    opening_area_m2: Optional[float] = None
    if takeoff_width_mm is not None and opening_height_mm is not None:
        opening_area_m2 = round((takeoff_width_mm / 1000.0) * (opening_height_mm / 1000.0), 4)

    wall_above_head_area_m2: Optional[float] = None
    if takeoff_width_mm is not None and wall_above_head_mm is not None:
        wall_above_head_area_m2 = round((takeoff_width_mm / 1000.0) * (wall_above_head_mm / 1000.0), 4)

    swing_dir: Optional[str] = None
    closed_ev = row.get("closed_leaf_source_evidence")
    if isinstance(closed_ev, Mapping):
        if closed_ev.get("hinge_end") or closed_ev.get("swing_side"):
            swing_dir = f"hinge:{closed_ev.get('hinge_end', 'unknown')}|swing:{closed_ev.get('swing_side', 'unknown')}"
        elif closed_ev.get("pocket_end"):
            swing_dir = f"pocket:{closed_ev.get('pocket_end')}"

    architrave_ref = "explicit_architrave_override" if architrave_override_mm is not None else "jamb"
    architrave_tol = float(architrave_override_mm) if architrave_override_mm is not None else ARCHITRAVE_TOLERANCE_MM

    delta_mm = (
        round(geom_width_mm - takeoff_width_mm, 1)
        if geom_width_mm is not None and takeoff_width_mm is not None
        else None
    )
    if printed_width_mm is not None and geom_width_mm is not None and delta_mm is not None:
        tol_mm = max(65.0, 0.08 * takeoff_width_mm) if takeoff_width_mm else 65.0
        rough_tol_mm = max(100.0, 0.12 * takeoff_width_mm) if takeoff_width_mm else 100.0
        if abs(delta_mm) <= tol_mm:
            recon_status = "RECONCILED"
        elif category in ("hinged_door", "cavity_slider", "sliding_door") and 0 < delta_mm <= rough_tol_mm:
            recon_status = "RECONCILED_ROUGH_OPENING"
        else:
            recon_status = "DISCREPANCY_REVIEW"
    elif printed_width_mm is not None:
        recon_status = "PRINTED_ONLY"
    elif geom_width_mm is not None:
        recon_status = "GEOMETRIC_ONLY"
    else:
        recon_status = "UNRESOLVED"

    leaf_w = row.get("leaf_width_mm")
    leaf_width_mm = float(leaf_w) if isinstance(leaf_w, (int, float)) and leaf_w > 0 else (
        printed_width_mm if category in ("hinged_door", "cavity_slider") else None
    )
    clear_w = row.get("clear_opening_width_mm")
    clear_opening_width_mm = float(clear_w) if isinstance(clear_w, (int, float)) and clear_w > 0 else None
    assembly_width_mm = takeoff_width_mm if (sidelight_mm > 0 or category in ("stacker", "corner_stacker", "bifold", "sliding_door", "garage_door")) else None

    return OpeningBoundaryMeasurement(
        opening_id=opening_id,
        opening_category=category,
        label=str(label) if label is not None else None,
        boundary_reference="jamb",
        architrave_boundary_reference=architrave_ref,
        architrave_tolerance_mm=architrave_tol,
        invented_frame_allowance_mm=DEFAULT_INVENTED_FRAME_ALLOWANCE_MM,
        printed_width_mm=printed_width_mm,
        documented_sidelight_width_mm=sidelight_mm,
        takeoff_width_mm=takeoff_width_mm,
        geometric_width_mm=geom_width_mm,
        printed_vs_geometric_delta_mm=delta_mm,
        opening_height_mm=opening_height_mm,
        head_height_mm=head_height_mm,
        sill_height_mm=sill_height_mm,
        wall_height_mm=wall_h,
        wall_above_head_height_mm=wall_above_head_mm,
        opening_area_m2=opening_area_m2,
        wall_above_head_area_m2=wall_above_head_area_m2,
        glazing_type=infer_glazing_type(label) if category in ("window", "sliding_door", "stacker", "corner_stacker", "bifold") else None,
        swing_direction=swing_dir,
        host_authenticated=bool(bounds is not None and row.get("physical_opening_authenticated") is True),
        bounds_pdf_pts=bounds,
        width_reconciliation_status=recon_status,
        leaf_width_mm=leaf_width_mm,
        clear_opening_width_mm=clear_opening_width_mm,
        assembly_width_mm=assembly_width_mm,
        host_wall_id=str(row["host_wall_id"]) if row.get("host_wall_id") else None,
        wall_location=str(row["wall_location"]) if row.get("wall_location") else None,
        adjacent_room_ids=tuple(str(x) for x in (row.get("adjacent_room_ids") or ())),
        adjacent_room_names=tuple(str(x) for x in (row.get("adjacent_room_names") or ())),
        centroid_pdf_pts=(
            (round(0.5 * (bounds[0] + bounds[2]), 2), round(0.5 * (bounds[1] + bounds[3]), 2))
            if bounds is not None else None
        ),
        facade_orientation=str(row["facade_orientation"]) if row.get("facade_orientation") else None,
        physical_location_key=(
            f"{category}:{int(round(takeoff_width_mm or 0))}x{int(round(opening_height_mm or 0))}:"
            f"{row.get('wall_location') or 'unknown'}:{row.get('facade_orientation') or 'unknown'}:"
            f"{'+'.join(str(x) for x in (row.get('adjacent_room_names') or ()))}@"
            f"{round(0.5 * (bounds[0] + bounds[2]), 1)},{round(0.5 * (bounds[1] + bounds[3]), 1)}"
            if bounds is not None else None
        ),
    )


SAME_ENDS_MM, SAME_WALL_MM, BOARDS_APART_MM = 60.0, 110.0, 300.0


def drawn_again(openings: Sequence[Mapping[str, Any]], mm_per_pt: Optional[float]) -> dict[str, tuple[str, str]]:
    """{opening_id: (the one it repeats, why)}: one opening read from two pairs of its lines, or the boards of a deck read as windows."""
    if not mm_per_pt or mm_per_pt <= 0:
        return {}
    rows = []
    for o in openings:
        b = o.get("bounds_pdf_pts")
        if o.get("stacked_with") or not isinstance(b, (list, tuple)) or len(b) != 4:
            continue
        b = [float(v) * mm_per_pt for v in b]
        k = 0 if b[2] - b[0] >= b[3] - b[1] else 1
        rows.append((str(o.get("opening_id")), k, b, bool(str(o.get("label") or "").strip()), classify_opening_category(o)))

    def apart(a, b) -> float | None:
        if a[1] != b[1] or abs(a[2][a[1]] - b[2][a[1]]) > SAME_ENDS_MM or abs(a[2][a[1] + 2] - b[2][a[1] + 2]) > SAME_ENDS_MM:
            return None
        return max(a[2][1 - a[1]] - b[2][3 - a[1]], b[2][1 - a[1]] - a[2][3 - a[1]], 0.0)

    out: dict[str, tuple[str, str]] = {}
    done: set[str] = set()
    for first in rows:
        if first[0] in done:
            continue
        row = [first]
        while more := [q for q in rows if q not in row and any((d := apart(q, r)) is not None and d <= BOARDS_APART_MM for r in row)]:
            row += more
        done |= {q[0] for q in row}
        across = max(q[2][3 - q[1]] for q in row) - min(q[2][1 - q[1]] for q in row)
        if len(row) >= 3 and across > 2.0 * BOARDS_APART_MM:
            out.update({q[0]: (first[0], "boards_or_hatching_not_openings") for q in row if not q[3] and q[4] == "window"})
    left = [q for q in rows if q[0] not in out]
    for n, a in enumerate(left):
        for b in left[n + 1:]:
            if a[0] in out or b[0] in out or (d := apart(a, b)) is None or d > SAME_WALL_MM or (a[4] == "window") != (b[4] == "window") or a[3] and b[3]:
                continue
            keep, again = (b, a) if b[3] and not a[3] else (a, b)
            out[again[0]] = (keep[0], "the_same_opening_read_from_other_lines")
    return out


def build_opening_completeness_audit(
    openings: Sequence[Mapping[str, Any]],
    rejected_openings: Sequence[Mapping[str, Any]] = (),
    *,
    mm_per_pt: Optional[float] = None,
    default_head_height_mm: Optional[float] = None,
    wall_height_mm: Optional[float] = None,
    page_words: Sequence[tuple[Any, ...]] = (),
    regions: Sequence[Mapping[str, Any]] = (),
    exterior_wall_envelope: Mapping[str, Any] | None = None,
) -> dict[str, Any]:
    """AG12 + AG13: apply jamb rules, bind wall hosts, deduplicate overlaps, and audit completeness."""
    openings = bind_nearest_opening_labels(openings, page_words, mm_per_pt=mm_per_pt)
    if regions:
        openings = bind_opening_wall_hosts(openings, regions, mm_per_pt=mm_per_pt, exterior_wall_envelope=exterior_wall_envelope)
    measured: list[OpeningBoundaryMeasurement] = []
    duplicate_suppressed: list[dict[str, Any]] = []
    seen_boxes: list[tuple[str, Any]] = []

    repeats = drawn_again(openings, mm_per_pt)
    for row in openings:
        m = measure_opening_with_jamb_rule(
            row,
            mm_per_pt=mm_per_pt,
            default_head_height_mm=default_head_height_mm,
            wall_height_mm=wall_height_mm,
        )
        if str(row.get("opening_id")) in repeats:
            of, why = repeats[str(row.get("opening_id"))]
            duplicate_suppressed.append({"opening_id": m.opening_id, "label": m.label, "duplicate_of": of, "reason": why})
            continue
        # Prevent spatial double counting of identical opening boxes.
        # A window the elevation draws over or under another shares its place on the plan and is not the same window.
        if m.bounds_pdf_pts is not None and not row.get("stacked_with"):
            geom = box(*m.bounds_pdf_pts)
            dup_of = None
            for prev_id, prev_geom in seen_boxes:
                inter = geom.intersection(prev_geom).area
                min_area = min(geom.area, prev_geom.area)
                if min_area > 0 and inter / min_area >= 0.70:
                    dup_of = prev_id
                    break
            if dup_of is not None:
                duplicate_suppressed.append(
                    {
                        "opening_id": m.opening_id,
                        "label": m.label,
                        "duplicate_of": dup_of,
                        "reason": "spatial_overlap_deduplicated",
                    }
                )
                continue
            seen_boxes.append((m.opening_id, geom))
        measured.append(m)

    counts = Counter(m.opening_category for m in measured)
    recon_counts = Counter(m.width_reconciliation_status for m in measured)
    hardware_notes = detect_lift_off_hinge_annotations(page_words)
    rejected_list: list[dict[str, Any]] = []
    genuine_rejected_count = 0
    for r in rejected_openings:
        entry = dict(r)
        lbl = str(entry.get("label") or "").strip()
        reason = str(entry.get("reason") or "")
        has_drawn_candidates = bool(entry.get("candidates"))
        if (
            reason == "no_drawn_door_gap_of_the_printed_width"
            and not has_drawn_candidates
            and not entry.get("opening_category")
            and _PURE_NUMERIC_LABEL_RE.match(lbl)
        ):
            entry["classification"] = "non_opening_numeric_annotation"
        else:
            entry["classification"] = "rejected_opening_candidate"
            genuine_rejected_count += 1
        rejected_list.append(entry)

    hosted_count = sum(1 for m in measured if m.host_wall_id is not None)
    external_count = sum(1 for m in measured if m.wall_location == "external")
    internal_count = sum(1 for m in measured if m.wall_location == "internal")
    return {
        "schema_version": RESIDENTIAL_OPENING_RULES_SCHEMA_VERSION,
        "boundary_rule": "jamb_defines_opening_boundary_architrave_matches_zero_invented_allowance",
        "admitted_count": len(measured),
        "host_bound_count": hosted_count,
        "external_opening_count": external_count,
        "internal_opening_count": internal_count,
        "rejected_count": len(rejected_list),
        "genuine_rejected_opening_count": genuine_rejected_count,
        "duplicate_suppressed_count": len(duplicate_suppressed),
        "double_counting_prevented": True,
        "review_only": True, "quantity_authorized": False, "commercial_publishable": False,
        "counts_by_category": dict(sorted(counts.items())),
        "width_reconciliation_counts": dict(sorted(recon_counts.items())),
        "hardware_annotations": hardware_notes,
        "openings": [m.to_dict() for m in measured],
        "rejected_candidates": rejected_list,
        "duplicate_suppressed": duplicate_suppressed,
    }
