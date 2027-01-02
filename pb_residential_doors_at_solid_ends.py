"""A door swing hung between two ends of a wall that is filled in, at any angle; and swings left over that are no missed door.

Along the line a leaf shuts on there is solid wall behind the hinge, nothing for the length of the leaf, and solid wall again past the latch.
That holds whatever way the wall runs and however short its stub beside the door is.
"""
from __future__ import annotations

import math
import re
from statistics import median
from typing import Any, Mapping, Sequence

from shapely.geometry import LineString, Point
from shapely.ops import unary_union
from shapely.strtree import STRtree

STEP_MM = 20.0
REACH_MM = 380.0                       # how far either side of the hinge its wall may stand
WALL_MM = (60.0, 360.0)
BEHIND_THE_HINGE_MM = 110.0            # a frame's width, or a little more
PAST_THE_LATCH_MM = 160.0
SHORTEST_END_MM = 60.0
LEAF_MM = (560.0, 1250.0)
GATE_RE = re.compile(r"^(?:GATES?|TURNSTILE)$")
ANGLE_RE = re.compile(r"^\d{1,3}(?:\.\d+)?\s*[\u00b0\u00ba]$")


def _spans(shape: Any, line: LineString) -> list[tuple[float, float]]:
    """Where a line runs through a shape, as lengths along the line."""
    cut = line.intersection(shape)
    found = sorted(tuple(sorted(line.project(Point(p)) for p in (g.coords[0], g.coords[-1]))) for g in getattr(cut, "geoms", [cut])
                   if g.geom_type == "LineString" and not g.is_empty)
    joined: list[list[float]] = []
    for lo, hi in found:
        if joined and lo - joined[-1][1] <= 1e-3:
            joined[-1][1] = max(joined[-1][1], hi)
        else:
            joined.append([lo, hi])
    return [(lo, hi) for lo, hi in joined]


def _gap_shut_by(arc: Any, shut: Sequence[float], solid: Any, mm: float) -> dict[str, float] | None:
    """The gap a leaf shuts, as (from, to) along its line and (from, to) across it, in millimetres from the hinge."""
    leaf = arc.radius_pt * mm
    (cx, cy), r = arc.centre, arc.radius_pt
    ux, uy = (shut[0] - cx) / r, (shut[1] - cy) / r
    back, far = 300.0, leaf + 400.0
    rows: list[tuple[float, float, float]] = []
    for k in range(int(-REACH_MM / STEP_MM), int(REACH_MM / STEP_MM) + 1):
        off = (k + 0.5) * STEP_MM
        at = lambda s, off=off: (cx + (s * ux - off * uy) / mm, cy + (s * uy + off * ux) / mm)
        spans = [(lo * mm - back, hi * mm - back) for lo, hi in _spans(solid, LineString([at(-back), at(far)]))]
        before = [q for q in spans if q[1] <= leaf / 2.0]
        after = [q for q in spans if q[0] >= leaf / 2.0]
        if len(before) + len(after) != len(spans) or not before or not after:
            continue
        a, b = max(before, key=lambda q: q[1]), min(after, key=lambda q: q[0])
        if -BEHIND_THE_HINGE_MM <= a[1] <= 40.0 and -40.0 <= b[0] - leaf <= PAST_THE_LATCH_MM and min(a[1] - a[0], b[1] - b[0]) >= SHORTEST_END_MM:
            rows.append((off, a[1], b[0]))
    runs: list[list[tuple[float, float, float]]] = []
    for row in rows:
        if runs and row[0] - runs[-1][-1][0] <= STEP_MM * 1.5 and abs(row[1] - runs[-1][-1][1]) <= 30.0 and abs(row[2] - runs[-1][-1][2]) <= 30.0:
            runs[-1].append(row)
        else:
            runs.append([row])
    fit = [run for run in runs if WALL_MM[0] <= len(run) * STEP_MM <= WALL_MM[1] and run[0][0] - STEP_MM / 2 - 90.0 <= 0.0 <= run[-1][0] + STEP_MM / 2 + 90.0]
    if len(fit) != 1:
        return None
    run = fit[0]
    return {"lo": median(q[1] for q in run), "hi": median(q[2] for q in run), "near": run[0][0] - STEP_MM / 2, "far": run[-1][0] + STEP_MM / 2}


PALEST_WALL = 0.80                # a light grey wall; floors and tiles are paler, and the gap test sees to the rest
NEARLY_SQUARE_DEG = 5.0


def _made_square(arc: Any, shut: Sequence[float]) -> tuple[float, float] | None:
    """Where the leaf would shut along the sheet, when the curve has it a few degrees off."""
    (cx, cy), r = arc.centre, arc.radius_pt
    dx, dy = shut[0] - cx, shut[1] - cy
    if math.degrees(math.atan2(min(abs(dx), abs(dy)), max(abs(dx), abs(dy)))) > NEARLY_SQUARE_DEG:
        return None
    return (cx + math.copysign(r, dx), cy) if abs(dx) > abs(dy) else (cx, cy + math.copysign(r, dy))


def doors_at_solid_ends(drawings: Sequence[Mapping[str, Any]], arcs: Sequence[Any], *, mm_per_pt: float, taken: Sequence[Sequence[float]] = ()) -> list[dict[str, Any]]:
    """Doors for the swings whose leaf shuts a gap between two ends of a filled wall."""
    from pb_residential_wall_segments import _solid_shapes

    arcs = [a for a in arcs if LEAF_MM[0] <= a.radius_pt * mm_per_pt <= LEAF_MM[1]]
    shapes = _solid_shapes(drawings, mm_per_pt, PALEST_WALL) if arcs else []
    if not shapes:
        return []
    tree, out = STRtree(shapes), []
    for arc in arcs:
        near = Point(arc.centre).buffer(arc.radius_pt + 500.0 / mm_per_pt).envelope
        solid = unary_union([shapes[int(i)].intersection(near) for i in tree.query(near)]).buffer(1.5 / mm_per_pt, join_style=2)
        if solid.is_empty:
            continue
        both = ((arc.start, arc.end), (arc.end, arc.start))
        ways = [(s, o, gap) for s, o in both if (gap := _gap_shut_by(arc, s, solid, mm_per_pt))]
        if not ways:                       # a curve drawn a degree or two out of true still shuts along its wall
            ways = [(t, o, gap) for s, o in both if (t := _made_square(arc, s)) and (gap := _gap_shut_by(arc, t, solid, mm_per_pt))]
        if len(ways) != 1:
            continue
        shut, open_, gap = ways[0]
        r, (cx, cy) = arc.radius_pt, arc.centre
        ux, uy = (shut[0] - cx) / r, (shut[1] - cy) / r
        slant = math.degrees(math.atan2(uy, ux)) % 180.0
        square = min(slant, abs(slant - 90.0), 180.0 - slant) <= 1.5
        if square:
            ux, uy = (math.copysign(1.0, ux), 0.0) if abs(ux) > abs(uy) else (0.0, math.copysign(1.0, uy))
        corner = lambda s, d: (cx + (s * ux - d * uy) / mm_per_pt, cy + (s * uy + d * ux) / mm_per_pt)
        four = [corner(gap["lo"], gap["near"]), corner(gap["hi"], gap["near"]), corner(gap["hi"], gap["far"]), corner(gap["lo"], gap["far"])]
        box = [min(p[0] for p in four), min(p[1] for p in four), max(p[0] for p in four), max(p[1] for p in four)]
        if any(min(box[2], t[2]) - max(box[0], t[0]) > 0.3 * min(box[2] - box[0], t[2] - t[0]) and min(box[3], t[3]) - max(box[1], t[1]) > 0.3 * min(box[3] - box[1], t[3] - t[1])
               for t in [*taken, *(o["bounds_pdf_pts"] for o in out)]):
            continue
        wide = round(gap["hi"] - gap["lo"], 1)
        door = {"kind": "swing", "opening_category": "door", "detector": "swing_between_solid_wall_ends", "gap_kind": "swing",
                "axis": "angled" if not square else "horizontal" if abs(ux) > abs(uy) else "vertical",
                "hinge_pdf_pts": [[round(v, 3) for v in arc.centre]], "closed_line_pdf_pts": [[round(v, 3) for v in arc.centre], [round(v, 3) for v in shut]],
                "open_leaf_end_pdf_pts": [[round(v, 3) for v in open_]], "bounds_pdf_pts": [round(v, 3) for v in box],
                "gap_width_mm": wide, "measured_opening_width_mm": wide, "measured_leaf_width_mm": round(r * mm_per_pt, 1), "width_basis": "jamb_to_jamb_drawn_gap",
                "wall_thickness_mm": round(gap["far"] - gap["near"], 1), "printed_width_mm": None, "printed_label": None,
                "width_reconciliation_status": "drawn_leaf_only_no_printed_width", "arc_path_indices": sorted(arc.paths),
                "physical_opening_authenticated": False, "tag_bound": False}
        if not square:
            door.update(corners_pdf_pts=[[round(v, 3) for v in p] for p in four], wall_angle_deg=round(slant, 2))
        out.append(door)
    return out


def doors_drawn_shut(drawings: Sequence[Mapping[str, Any]], arcs: Sequence[Any], *, mm_per_pt: float, taken: Sequence[Sequence[float]] = ()) -> list[dict[str, Any]]:
    """Doors drawn shut in their frame, as a slim closed box as long as the swing, with the leaf's open place and its swing in short dashes."""
    mm, out = mm_per_pt, []
    arcs = [a for a in arcs if LEAF_MM[0] <= a.radius_pt * mm <= LEAF_MM[1]]
    if not arcs:
        return []
    rows: tuple[list[tuple[float, float, float]], ...] = ([], [])        # lines along x, lines along y: (where, from, to)
    for d in drawings:
        if d.get("type") not in ("s", "fs") or d.get("color") is None:
            continue
        for it in d.get("items") or ():
            if it[0] == "l":
                (x0, y0), (x1, y1) = ((float(q[0]), float(q[1])) for q in it[1:3])
                for k, (u0, v0, u1, v1) in enumerate(((y0, x0, y1, x1), (x0, y0, x1, y1))):
                    if abs(u0 - u1) * mm <= 3.0 and abs(v0 - v1) * mm > 3.0:
                        rows[k].append(((u0 + u1) / 2.0, min(v0, v1), max(v0, v1)))
    for arc in arcs:
        r, c = arc.radius_pt, arc.centre
        found = []
        for shut, open_ in ((arc.start, arc.end), (arc.end, arc.start)):
            if not (to := _made_square(arc, shut)) or not (away := _made_square(arc, open_)):
                continue
            k = 0 if abs(to[0] - c[0]) > abs(to[1] - c[1]) else 1           # the line the leaf shuts along
            at, hinge, latch = c[1 - k], c[k], to[k]
            long = [q for q in rows[k] if abs(q[0] - at) * mm <= 320.0 and r * 0.98 <= q[2] - q[1] <= r * 1.35 and min(abs(latch - q[1]), abs(latch - q[2])) * mm <= 120.0]
            leaf = [(p, q) for p in long for q in long if 25.0 <= (q[0] - p[0]) * mm <= 60.0 and abs(p[1] - q[1]) * mm <= 3.0 and abs(p[2] - q[2]) * mm <= 3.0
                    and min(abs(p[0] - at), abs(q[0] - at)) * mm <= 60.0
                    and all(any(abs(e[0] - v) * mm <= 3.0 and abs(e[1] - p[0]) * mm <= 3.0 and abs(e[2] - q[0]) * mm <= 3.0 for e in rows[1 - k]) for v in (p[1], p[2]))]
            lo, hi = sorted((c[1 - k], away[1 - k]))
            along = [q for q in rows[1 - k] if abs(q[0] - hinge) * mm <= 60.0 and q[1] >= lo - 2.0 / mm and q[2] <= hi + 2.0 / mm]
            broken = [q for q in along if (q[2] - q[1]) * mm <= 120.0]
            if leaf and len(broken) >= 8 and len(broken) == len(along):
                found.append((k, shut, open_, long, leaf[0]))
        if len(found) != 1:
            continue
        k, shut, open_, long, (one, two) = found[0]
        b = [0.0] * 4
        b[k], b[k + 2] = min(q[1] for q in long), max(q[2] for q in long)
        b[1 - k], b[3 - k] = min(q[0] for q in long), max(q[0] for q in long)
        if any(min(b[2], t[2]) > max(b[0], t[0]) and min(b[3], t[3]) > max(b[1], t[1]) for t in [*taken, *(o["bounds_pdf_pts"] for o in out)]):
            continue
        wide = round((b[k + 2] - b[k]) * mm, 1)
        out.append({"kind": "swing", "opening_category": "door", "detector": "door_drawn_shut_in_its_frame", "gap_kind": "swing", "axis": "vertical" if k else "horizontal",
                    "hinge_pdf_pts": [[round(v, 3) for v in arc.centre]], "closed_line_pdf_pts": [[round(v, 3) for v in arc.centre], [round(v, 3) for v in shut]],
                    "open_leaf_end_pdf_pts": [[round(v, 3) for v in open_]], "bounds_pdf_pts": [round(v, 3) for v in b],
                    "gap_width_mm": wide, "measured_opening_width_mm": wide, "measured_leaf_width_mm": round((one[2] - one[1]) * mm, 1), "width_basis": "frame_drawn_round_the_shut_leaf",
                    "wall_thickness_mm": round((b[3 - k] - b[1 - k]) * mm, 1), "printed_width_mm": None, "printed_label": None,
                    "width_reconciliation_status": "drawn_leaf_only_no_printed_width", "arc_path_indices": sorted(arc.paths),
                    "physical_opening_authenticated": False, "tag_bound": False})
    return out


OUTSIDE_RE = re.compile(r"^(?:BALCON(?:Y|IES)|TERRACE|PATIO|DECK|ALFRESCO|VERANDAH?|PORCH|COURTYARD|COURT|COVERED|P\.?O\.?S\.?)$")
DOOR_WIDE_MM, NAME_WITHIN_MM = 2400.0, 3500.0
INSIDE_WALL_MM = 122.0                 # an outside window sits in a thicker wall


def panels_at_solid_ends(panels: Sequence[Mapping[str, Any]], drawings: Sequence[Mapping[str, Any]], words: Sequence[Sequence[Any]], *, mm_per_pt: float) -> list[dict[str, Any]]:
    """Glass panels passing one another from one end of a filled wall to another are an opening, though nothing is printed to name it:
    a sliding door in a thin inside wall, or where they are wide and open to a named outdoor space; else a window."""
    from shapely.geometry import box

    from pb_residential_wall_segments import _solid_shapes

    shapes = _solid_shapes(drawings, mm_per_pt) if panels and mm_per_pt else []
    if not shapes:
        return []
    tree, out = STRtree(shapes), []
    for row in panels:
        b = [float(v) for v in row["bounds_pdf_pts"]]
        k = 0 if b[2] - b[0] >= b[3] - b[1] else 1
        level, deep, past = (b[1 - k] + b[3 - k]) / 2.0, 30.0 / mm_per_pt, 180.0 / mm_per_pt
        strip = lambda lo, hi: box(lo, level - deep, hi, level + deep) if k == 0 else box(level - deep, lo, level + deep, hi)
        ends = [strip(b[k] - past, b[k]), strip(b[k + 2], b[k + 2] + past)]
        solid = lambda q: unary_union([shapes[int(i)].intersection(q) for i in tree.query(q)]).area / q.area
        if any(solid(q) < 0.6 for q in ends) or solid(strip(b[k], b[k + 2])) > 0.2:
            continue
        wide = (b[k + 2] - b[k]) * mm_per_pt
        here = box(*b)
        outside = any(OUTSIDE_RE.match(str(w[4]).strip(" .,()").upper()) and here.distance(Point((w[0] + w[2]) / 2.0, (w[1] + w[3]) / 2.0)) * mm_per_pt <= NAME_WITHIN_MM for w in words)
        door = float(row.get("wall_thickness_mm") or 0.0) <= INSIDE_WALL_MM or wide >= DOOR_WIDE_MM and outside
        out.append({**row, "label": None, "tag_bound": False, "opening_category": "window" if not door else "stacker" if int(row.get("panel_count") or 2) >= 3 else "sliding_door",
                    "evidence_basis": "panels_from_one_solid_wall_end_to_another"})
    return out


def read_from_the_gaps(found: Mapping[str, Any]) -> int:
    """How many openings a reading found by the walls' own gaps: what stands between solid wall ends is found whichever way the sheet is read,
    so it says nothing of which reading saw the walls better."""
    return sum(o.get("detector") not in ("swing_between_solid_wall_ends", "garage_bay_between_solid_wall_ends") and o.get("evidence_basis") != "panels_from_one_solid_wall_end_to_another" for o in found.get("openings") or ())


LIGHT_MM = (200.0, 1300.0)


def doors_beside_their_side_window(openings: Sequence[Mapping[str, Any]], arcs: Sequence[Any], drawings: Sequence[Mapping[str, Any]], *, mm_per_pt: float) -> list[dict[str, Any]]:
    """An open gap with a door hung at one end of it, a post drawn across the wall at the door's latch and glass along the rest, is a door and the window beside it."""
    mm, out = float(mm_per_pt), []
    lines = None
    for o in openings:
        b = [float(v) for v in o.get("bounds_pdf_pts") or ()]
        if o.get("opening_category") != "open_passage" or len(b) != 4 or o.get("axis") not in ("horizontal", "vertical"):
            out.append(dict(o))
            continue
        k = 0 if o["axis"] == "horizontal" else 1                  # the way the gap runs
        lo, hi, near, far = b[k], b[k + 2], b[1 - k], b[3 - k]
        fits = []
        for a in arcs:
            r, c = a.radius_pt, a.centre
            if not LEAF_MM[0] <= r * mm <= LEAF_MM[1] or not near - 60.0 / mm <= c[1 - k] <= far + 60.0 / mm or not LIGHT_MM[0] <= (hi - lo - r) * mm <= LIGHT_MM[1]:
                continue
            for shut, leaf in ((a.start, a.end), (a.end, a.start)):
                if abs(shut[1 - k] - c[1 - k]) > 0.08 * r:
                    continue
                if min(abs(c[k] - lo), abs(c[k] - hi)) * mm <= 90.0 and lo < shut[k] < hi:
                    fits.append((a, shut, leaf))
        if len(fits) != 1:
            out.append(dict(o))
            continue
        a, shut, leaf = fits[0]
        if lines is None:
            lines = [(tuple(map(float, it[1])), tuple(map(float, it[2]))) for d in drawings for it in d.get("items") or () if it[0] == "l"]
        at, low = shut[k], a.centre[k] > shut[k]                   # low: the window is at the gap's lower end
        rest = (lo, at) if low else (at, hi)
        posts = [p[k] for p, q in lines if abs(p[k] - q[k]) * mm <= 3.0 and abs(p[k] - at) * mm <= 60.0
                 and min(max(p[1 - k], q[1 - k]), far) - max(min(p[1 - k], q[1 - k]), near) >= 0.8 * (far - near)]
        glass = any(abs(p[1 - k] - q[1 - k]) * mm <= 3.0 and near + 20.0 / mm <= p[1 - k] <= far - 20.0 / mm
                    and min(max(p[k], q[k]), rest[1]) - max(min(p[k], q[k]), rest[0]) >= 0.55 * (rest[1] - rest[0]) for p, q in lines)
        if not posts or not glass:
            out.append(dict(o))
            continue
        def piece(s0: float, s1: float, **more: Any) -> dict[str, Any]:
            box = [s0, near, s1, far] if k == 0 else [near, s0, far, s1]
            wide = round((s1 - s0) * mm, 1)
            return {**{key: v for key, v in o.items() if key != "inner_line_intervals_pdf_pts"}, "bounds_pdf_pts": [round(v, 3) for v in box], "gap_width_mm": wide, "measured_opening_width_mm": wide,
                    "evidence_basis": "a_door_and_its_side_window_in_one_gap", **more}

        post = min(posts) if low else max(posts)
        r3 = lambda p: [round(float(v), 3) for v in p]
        out.append(piece(*((at, hi) if low else (lo, at)), kind="swing", gap_kind="swing", opening_category="door", hinge_pdf_pts=[r3(a.centre)],
                         closed_line_pdf_pts=[r3(a.centre), r3(shut)], open_leaf_end_pdf_pts=[r3(leaf)], measured_leaf_width_mm=round(a.radius_pt * mm, 1), arc_path_indices=sorted(a.paths)))
        out.append(piece(*((lo, post) if low else (post, hi)), kind="wall_gap_glazed", gap_kind="glazed", opening_category="window"))
    return out


def _on_the_arc(c: Sequence[float], ends: Sequence[Sequence[float]], share: float, r: float) -> Point:
    a0, a1 = (math.atan2(e[1] - c[1], e[0] - c[0]) for e in ends)
    at = a0 + ((a1 - a0 + math.pi) % (2 * math.pi) - math.pi) * share
    return Point(c[0] + r * math.cos(at), c[1] + r * math.sin(at))


def _whole_circle(c: Sequence[float], ends: Sequence[Sequence[float]], r: float, strokes: Any, tree: Any) -> bool:
    """Whether the curve carries on round its centre past both ends: a pot plant, a round table, a light. No door does."""
    a0, a1 = (math.atan2(e[1] - c[1], e[0] - c[0]) for e in ends)
    turn = (a1 - a0 + math.pi) % (2 * math.pi) - math.pi
    rest = math.copysign(2 * math.pi, turn) - turn
    at = [Point(c[0] + r * math.cos(a1 + rest * k / 13.0), c[1] + r * math.sin(a1 + rest * k / 13.0)) for k in range(1, 13)]
    return sum(any(strokes[int(i)].distance(p) <= 0.05 * r for i in tree.query(p.buffer(0.05 * r))) for p in at) >= 9


def swings_accounted_for(abstained: Sequence[Mapping[str, Any]], openings: Sequence[Mapping[str, Any]], drawings: Sequence[Mapping[str, Any]],
                         words: Sequence[Sequence[Any]], mm_per_pt: float) -> list[dict[str, Any]]:
    """The swings left over, with those told apart that are no missed door: one at an opening already read, a wall's own rounded corner, a gate, an angle's mark."""
    from pb_residential_swing_door_arcs import path_chains as curves_drawn
    from pb_residential_wall_segments import _solid_shapes

    if not mm_per_pt or not abstained:
        return [dict(x) for x in abstained]
    shapes = _solid_shapes(drawings, mm_per_pt)
    tree = STRtree(shapes) if shapes else None
    strokes = [LineString(pts) for _i, pts in curves_drawn(drawings) if len(pts) > 1]
    circles = STRtree(strokes) if strokes else None
    said = [(str(w[4]).strip().upper(), ((float(w[0]) + float(w[2])) / 2.0, (float(w[1]) + float(w[3])) / 2.0)) for w in words]
    # a gap with nothing read in it has not had its door read
    boxes = [[float(v) for v in o["bounds_pdf_pts"]] for o in openings if o.get("bounds_pdf_pts") and o.get("axis") != "angled" and o.get("opening_category") != "open_passage"]

    def why(x: Mapping[str, Any]) -> str | None:
        c, ends = x["centre_pdf_pts"], x.get("swing_ends_pdf_pts")
        if not ends:
            return None
        r = math.dist(c, ends[0])
        for b in boxes:
            k = 0 if b[2] - b[0] >= b[3] - b[1] else 1
            if max(b[1 - k] - c[1 - k], c[1 - k] - b[3 - k]) * mm_per_pt > 90.0:
                continue
            if min(c[k] - b[k], b[k + 2] - c[k]) * mm_per_pt >= 150.0:
                return "opening_already_read"                       # drawn on the middle of it
            for e in ends:
                lo, hi = sorted((c[k], e[k]))
                if abs(e[1 - k] - c[1 - k]) <= 0.1 * r and min(hi, b[k + 2]) - max(lo, b[k]) >= 0.8 * r:
                    return "opening_already_read"
        if tree is not None:
            for way in (1.0, -1.0):
                at = [_on_the_arc(c, ends, s, r + way * 45.0 / mm_per_pt) for s in (0.2, 0.35, 0.5, 0.65, 0.8)]
                if sum(any(shapes[int(i)].contains(p) for i in tree.query(p)) for p in at) >= 4:
                    return "curve_of_a_wall"
        if circles is not None and _whole_circle(c, ends, r, strokes, circles):
            return "a_whole_circle"
        mid = _on_the_arc(c, ends, 0.5, 0.6 * r)
        for t, at in said:
            if GATE_RE.match(t) and math.dist(at, (mid.x, mid.y)) <= 1.1 * r:
                return "gate"
            if ANGLE_RE.match(t) and math.dist(at, c) <= 1.3 * r:
                return "mark_of_an_angle"
        return None

    return [dict(x, reason=found) if x.get("reason") in ("no_unique_wall_gap_for_closed_leaf", "closed_direction_ambiguous", "wall_gap_wider_than_leaf_without_drawn_sidelight")
            and (found := why(x)) else dict(x) for x in abstained]


NOT_MISSED = ("opening_already_read", "curve_of_a_wall", "gate", "mark_of_an_angle", "a_whole_circle")

__all__ = ["NOT_MISSED", "doors_at_solid_ends", "doors_beside_their_side_window", "panels_at_solid_ends", "swings_accounted_for"]
