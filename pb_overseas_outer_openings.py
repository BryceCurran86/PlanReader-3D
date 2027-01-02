"""Windows and doors in the outside wall of an overseas plan whose furniture was told for walls with it.

On such a sheet the gaps in the outside wall were never read. The pen that drew the outside wall leaves them plain: its outer face stops and
goes on again in the same line. With glass drawn inside the wall the gap is a window, with a door's swing from its end a door, and with
neither it stays an open gap for review. Every size is the gap as drawn.
"""
from __future__ import annotations

from collections.abc import Mapping, Sequence
from typing import Any

GAP_MM, WALL_MM = (380.0, 5200.0), (60.0, 480.0)
ON_THE_FACE_MM, CORNER_MM = 25.0, 60.0
GLASS_SHARE, BESIDE_SHARE = 0.6, 0.5
PRINTED_GARAGE_DOOR, GARAGE_DOOR_AGAIN_MM = "printed_garage_door_beside_facing_wall_ends", 400.0
BY_ITS_OWN_PEN = "outer_wall_gap_by_its_own_pen"
HINGE_MM, LEAF = 260.0, (0.7, 1.15)


def _merged(pieces: Sequence[tuple[float, float]], join: float) -> list[list[float]]:
    out: list[list[float]] = []
    for lo, hi in sorted(pieces):
        if out and lo <= out[-1][1] + join:
            out[-1][1] = max(out[-1][1], hi)
        else:
            out.append([lo, hi])
    return out


def _gaps(ring: Sequence[Sequence[float]], levels, mm_per_pt: float) -> list[dict[str, Any]]:
    """The gaps in the outer face, with the wall's thickness beside them and the lines drawn inside the wall across them."""
    from shapely.geometry import Point, Polygon

    whole, out = Polygon(ring), []
    near, corner = ON_THE_FACE_MM / mm_per_pt, CORNER_MM / mm_per_pt
    points = [tuple(p[:2]) for p in ring]
    for a, b in zip(points, points[1:] + points[:1]):
        axis = 0 if abs(a[1] - b[1]) <= 0.5 else 1 if abs(a[0] - b[0]) <= 0.5 else None
        if axis is None or max(abs(a[0] - b[0]), abs(a[1] - b[1])) * mm_per_pt < GAP_MM[0]:
            continue
        face, (lo, hi) = (a[1 - axis] + b[1 - axis]) / 2, sorted((a[axis], b[axis]))
        place = lambda along, level: Point(along, level) if axis == 0 else Point(level, along)
        inward = 1 if whole.contains(place((lo + hi) / 2, face + 2 * near)) else -1
        drawn = _merged([(s, e) for ax, level, s, e in levels if ax == axis and abs(level - face) <= near and e > lo and s < hi], 1.0)
        for (_s, left), (right, _e) in zip(drawn, drawn[1:]):
            if not GAP_MM[0] <= (right - left) * mm_per_pt <= GAP_MM[1] or left < lo + corner or right > hi - corner:
                continue
            inside = [(abs(level - face) * mm_per_pt, s, e) for ax, level, s, e in levels if ax == axis and (level - face) * inward > near]
            # the wall's inner face runs beside the gap, on one side of it at least
            beside = [deep for deep, s, e in inside if WALL_MM[0] <= deep <= WALL_MM[1]
                      and max(min(e, left) - s, e - max(s, right)) >= BESIDE_SHARE * min(right - left, 20.0) and not (s < left - 1 and e > right + 1)]
            if not beside:
                continue
            thick = max(set(round(d, 1) for d in beside), key=lambda d: (sum(abs(d - x) < 1 for x in beside), d))
            glass = [(s, e) for deep, s, e in inside if deep < thick - 5.0 and min(e, right) - max(s, left) >= GLASS_SHARE * (right - left) and s > left - 2 and e < right + 2]
            out.append({"axis": axis, "face": face, "inward": inward, "from": left, "to": right, "thick": thick, "glass": len(glass)})
        out += _glass_behind_a_line(out, axis, face, inward, (lo, hi), levels, mm_per_pt)
    return out


def _glass_behind_a_line(found, axis: int, face: float, inward: int, side: tuple[float, float], levels, mm_per_pt: float) -> list[dict[str, Any]]:
    """A window the outer face was drawn straight across: glass at the depth of the other windows of this wall, an end to its frame on both sides."""
    windows = [g for g in found if g["axis"] == axis and g["face"] == face and g["glass"]]
    if not windows:
        return []
    thick, near = windows[0]["thick"], ON_THE_FACE_MM / mm_per_pt
    deep = face + inward * thick / mm_per_pt
    sisters = [((level - face) * inward, s - w["from"], w["to"] - e) for w in windows for ax, level, s, e in levels if ax == axis and s > w["from"] - 2 and e < w["to"] + 2
               and near < (level - face) * inward < thick / mm_per_pt - 1 and e - s >= GLASS_SHARE * (w["to"] - w["from"])]
    ends = [round(level, 1) for ax, level, s, e in levels if ax != axis and min(e, max(face, deep)) - max(s, min(face, deep)) >= 0.5 * abs(deep - face)]
    out: list[dict[str, Any]] = []
    for ax, level, s, e in levels:
        like = [(before, after) for depth, before, after in sisters if ax == axis and abs((level - face) * inward - depth) <= 0.5]
        if not like or not side[0] < s < e < side[1] or not all(any(abs(x - end) <= 0.6 for x in ends) for end in (s, e)):
            continue
        left, right = s - like[0][0], e + like[0][1]           # the frame is as wide as on the other windows of this wall
        if GAP_MM[0] <= (right - left) * mm_per_pt <= GAP_MM[1] and not any(g["from"] < e and g["to"] > s for g in [*windows, *out]):
            out.append({"axis": axis, "face": face, "inward": inward, "from": left, "to": right, "thick": thick, "glass": 1})
    return out


def _swings_into(gap, swings, mm_per_pt: float) -> bool:
    wide = (gap["to"] - gap["from"]) * mm_per_pt
    for hinge, leaf in swings:
        along, off = hinge[gap["axis"]], abs(hinge[1 - gap["axis"]] - gap["face"]) * mm_per_pt
        if (off <= gap["thick"] + HINGE_MM and min(abs(along - gap["from"]), abs(along - gap["to"])) * mm_per_pt <= HINGE_MM
                and LEAF[0] * wide <= leaf * mm_per_pt <= LEAF[1] * wide):
            return True
    return False


def openings_in_the_outer_wall(openings: Sequence[Mapping[str, Any]], drawings, envelope: Mapping[str, Any], *, mm_per_pt: float, region_of_interest=None) -> list:
    """``openings`` and the ones in the outside wall that were not read. Australian plans, and sheets read by their own wall lines, are untouched."""
    from shapely.geometry import box

    from pb_overseas_outside_wall import _levels
    from pb_overseas_rooms import _applies, _own_pen

    out = list(openings or ())
    if not _applies(mm_per_pt) or envelope.get("status") != "CANDIDATE" or not envelope.get("outer_ring_pdf_pts"):
        return out
    lines = _own_pen(drawings, envelope, region_of_interest, mm_per_pt)
    if lines is None:
        return out
    read = [box(*o["bounds_pdf_pts"]).buffer(1.0) for o in out if len(o.get("bounds_pdf_pts") or ()) == 4]
    swings = door_swings(drawings, mm_per_pt)
    for ring in (envelope["outer_ring_pdf_pts"], *(envelope.get("other_outer_rings_pdf_pts") or ())):
        for gap in _gaps(ring, _levels(lines), mm_per_pt):
            deep = gap["face"] + gap["inward"] * gap["thick"] / mm_per_pt
            x = (gap["from"], min(gap["face"], deep), gap["to"], max(gap["face"], deep))
            bounds = x if gap["axis"] == 0 else (x[1], x[0], x[3], x[2])
            if any(r.intersection(box(*bounds)).area > 0.3 * box(*bounds).area for r in read):
                continue
            wide = round((gap["to"] - gap["from"]) * mm_per_pt, 1)
            if gap["glass"]:
                kind, category, said = "wall_gap_glazed", "window", "glazed"
            elif _swings_into(gap, swings, mm_per_pt):
                kind, category, said = "swing", "door", "open"
            else:
                kind, category, said = "wall_gap_open", "open_passage", "open"
            out.append({"axis": "horizontal" if gap["axis"] == 0 else "vertical", "bounds_pdf_pts": [round(v, 2) for v in bounds], "gap_width_mm": wide,
                        "wall_thickness_mm": gap["thick"], "glazing_line_count": gap["glass"], "gap_kind": said, "kind": kind, "opening_category": category,
                        "detector": BY_ITS_OWN_PEN, "label": None, "measured_opening_width_mm": wide, "width_basis": "jamb_to_jamb_drawn_gap",
                        "physical_opening_authenticated": False, "tag_bound": False, "opening_id": f"outer-wall-opening-{len(out) + 1:03d}"})
    return out


def garage_doors_once(openings: Sequence[Mapping[str, Any]], *, mm_per_pt: float) -> list:
    """Where the plan prints the garage doors beside their gaps, those are the doors: not both again as one, nor one more drawn raised."""
    from pb_overseas_rooms import _applies

    out = list(openings or ())
    printed = [o for o in out if o.get("evidence_basis") == PRINTED_GARAGE_DOOR and len(o.get("bounds_pdf_pts") or ()) == 4]
    if not printed or not _applies(mm_per_pt):
        return out
    near = GARAGE_DOOR_AGAIN_MM / mm_per_pt

    def again(o) -> bool:
        if o.get("opening_category") != "garage_door" or o.get("evidence_basis") == PRINTED_GARAGE_DOOR:
            return False
        if o.get("evidence_basis") == "raised_door_drawn_in_the_garage":
            return True
        b = o["bounds_pdf_pts"]
        return any(min(b[k + 2], p["bounds_pdf_pts"][k + 2]) - max(b[k], p["bounds_pdf_pts"][k]) >= -near for p in printed
                   for k in ((0,) if p.get("axis") == "vertical" else (1,)) if p.get("axis") == o.get("axis")
                   and min(b[3 - k], p["bounds_pdf_pts"][3 - k]) - max(b[1 - k], p["bounds_pdf_pts"][1 - k]) > 0)

    return [o for o in out if not again(o)]


def door_swings(drawings, mm_per_pt: float) -> list[tuple[tuple[float, float], float]]:
    """(hinge, leaf) of each quarter circle a door's width across."""
    from pb_residential_swing_door_arcs import find_swing_arcs

    return [((float(a.centre[0]), float(a.centre[1])), float(a.radius_pt)) for a in find_swing_arcs(drawings, mm_per_pt)]


__all__ = ["garage_doors_once", "openings_in_the_outer_wall"]
