"""Toilets counted from the pans drawn on the floor plan.

A pan is drawn with one rounded end: a line that turns through about half a circle, 280 to 470 mm across. A basin or floor waste turns the
whole way round, a door swings through a quarter turn at a far larger size, and a bath is wider."""
from __future__ import annotations

import math
import re
from collections import defaultdict
from typing import Any, Mapping, Sequence

ACROSS_MM = (250.0, 480.0)
TURNED_DEG = (135.0, 262.0)
SHORT_MM = 160.0
WAVER_DEG = 12.0
SAME_PAN_MM = 700.0                 # two pans side by side stand further apart than this
CLOSE_BY_MM = 2200.0
SAME_ENDS = 0.025                    # how far the middle of its area lies from the middle of its length, for a shape alike at both ends
LINES_OF_A_FIXTURE = 6
WET_ROOM_RE = re.compile(r"\b(?:W\.?C\.?|TOILET|PDR|PWD|POWDER|BATH|BATHROOM|ENS|ENSUITE|SHR|SHW|SHOWER|WET ROOM)\b", re.IGNORECASE)
OWN_ROOM_RE = re.compile(r"\b(?:W\.?C\.?|TOILET|PDR|PWD|POWDER)\b(?!.*\bHALL\b)", re.IGNORECASE)
LAUNDRY_RE = re.compile(r"^(?!.*\bGARAGE\b).*(?:\bL['’`]?DRY\b|\bLAUND)", re.IGNORECASE)          # a toilet may stand in the open corner of one
UNNAMED_RE = re.compile(r"no name on plan", re.IGNORECASE)
LABEL_RE = re.compile(r"(?:W\.?C\.?|TOILET)", re.IGNORECASE)


FINE_PT, OFF_THE_CURVE_PT = 0.24, 0.18


def _in_longer_steps(items: Sequence[Any]) -> list[Any]:
    """A curve drawn as a run of very fine strokes, which are lost when their ends are matched and waver as they go, in fewer strokes along
    the same curve; every other item as it is."""
    out: list[Any] = []
    run: list[tuple[float, float]] = []

    def close() -> None:
        if len(run) > 1:
            from shapely.geometry import LineString

            # a closed shape is taken in two halves, for its ends are one point
            half = len(run) // 2 if run[0] == run[-1] and len(run) > 4 else len(run) - 1
            for part in (run[:half + 1], run[half:]):
                if len(part) > 1:
                    pts = list(LineString(part).simplify(OFF_THE_CURVE_PT).coords)
                    out.extend(("l", a, b) for a, b in zip(pts, pts[1:]))
        run.clear()

    for it in items:
        fine = it[0] == "l" and math.dist(it[1], it[2]) < FINE_PT
        if run and not (fine and math.dist(it[1], run[-1]) < 0.02):
            close()
        if not fine:
            out.append(it)
            continue
        run.extend([] if run else [(float(it[1][0]), float(it[1][1]))])
        run.append((float(it[2][0]), float(it[2][1])))
    close()
    return out


def _segments(drawings: Sequence[Mapping[str, Any]], mm_per_pt: float) -> list[tuple[tuple[float, float], tuple[float, float]]]:
    out = []
    longest = SHORT_MM / mm_per_pt
    for d in drawings:
        if d.get("type") == "f" and min(d.get("fill") or (0,)) > 0.93:
            continue
        for it in _in_longer_steps(d.get("items") or ()):
            if it[0] == "l":
                a, b = (float(it[1][0]), float(it[1][1])), (float(it[2][0]), float(it[2][1]))
                if 0.02 < math.dist(a, b) <= longest:
                    out.append((a, b))
            elif it[0] == "c":
                p = [(float(q[0]), float(q[1])) for q in it[1:5]]
                if max(math.dist(p[0], q) for q in p) * mm_per_pt > 900.0:
                    continue
                last = p[0]
                for k in range(1, 9):
                    t = k / 8.0
                    w = ((1 - t) ** 3, 3 * t * (1 - t) ** 2, 3 * t * t * (1 - t), t ** 3)
                    q = (sum(c * v[0] for c, v in zip(w, p)), sum(c * v[1] for c, v in zip(w, p)))
                    if math.dist(last, q) > 0.02:
                        out.append((last, q))
                        last = q
    return out


def _chains(segments) -> list[list[tuple[float, float]]]:
    """Lines that run on from one another, end to end."""
    key = lambda p: (round(p[0] / 0.12), round(p[1] / 0.12))
    ends: dict[tuple[int, int], list[int]] = defaultdict(list)
    seen, kept = set(), []
    for a, b in segments:
        k = tuple(sorted((key(a), key(b))))
        if k[0] == k[1] or k in seen:
            continue
        seen.add(k)
        kept.append((a, b))
    for i, (a, b) in enumerate(kept):
        ends[key(a)].append(i)
        ends[key(b)].append(i)
    used, out = set(), []

    def onward(i: int, at):
        run = []
        while True:
            a, b = kept[i]
            far = b if key(a) == key(at) else a
            run.append(far)
            near = [j for j in ends[key(far)] if j != i and j not in used]
            if not near:
                return run
            way = math.atan2(far[1] - at[1], far[0] - at[0])

            def bend(j):
                c, d = kept[j]
                to = d if key(c) == key(far) else c
                return abs((math.atan2(to[1] - far[1], to[0] - far[0]) - way + math.pi) % (2 * math.pi) - math.pi)

            j = min(near, key=bend)
            if bend(j) > math.radians(62.0):
                return run
            used.add(j)
            at, i = far, j

    for i, (a, b) in enumerate(kept):
        if i in used:
            continue
        used.add(i)
        out.append(onward(i, b)[::-1] + onward(i, a))
    return out


def _rounded_ends(chain, mm_per_pt: float, waver: float = 0.5) -> list[tuple[float, float]]:
    """Middle of each part of a chain that turns one way through about half a circle at the size of a pan."""
    pts = [p for i, p in enumerate(chain) if not i or math.dist(p, chain[i - 1]) > 0.02]
    if len(pts) < 6:
        return []
    ways = [math.atan2(b[1] - a[1], b[0] - a[0]) for a, b in zip(pts, pts[1:])]
    turns = [math.degrees((b - a + math.pi) % (2 * math.pi) - math.pi) for a, b in zip(ways, ways[1:])]
    out, i = [], 0
    while i < len(turns):
        if abs(turns[i]) < 0.5:
            i += 1
            continue
        side, total, j, straight, steps, last = turns[i] > 0, 0.0, i, 0.0, 0, i
        # a curve saved as short strokes wavers a little either way as it goes round
        while j < len(turns) and (abs(turns[j]) < waver or (turns[j] > 0) == side):
            straight = straight + math.dist(pts[j], pts[j + 1]) if abs(turns[j]) < 0.5 else 0.0
            if straight * mm_per_pt > 90.0:
                break
            if abs(turns[j]) >= 0.5:
                total, steps, last = total + (turns[j] if side else -turns[j]), steps + 1, j
            j += 1
        run = pts[i:last + 3]
        if TURNED_DEG[0] <= total <= TURNED_DEG[1] and steps >= 5 and max(abs(t) for t in turns[i:last + 1]) <= 62.0:
            wide = max(math.dist(p, q) for p in run for q in run) * mm_per_pt
            if ACROSS_MM[0] <= wide <= ACROSS_MM[1]:
                out.append((sum(p[0] for p in run) / len(run), sum(p[1] for p in run) / len(run)))
        i = max(j, i + 1)
    # a basin with rounded corners is the same at both its ends; a pan is narrower at one of them
    if out and math.dist(pts[0], pts[-1]) * mm_per_pt <= 60.0:
        from shapely.geometry import Polygon

        shape = Polygon(pts).buffer(0)
        middle = shape.minimum_rotated_rectangle.centroid
        if shape.centroid.distance(middle) <= SAME_ENDS * math.sqrt(shape.area):
            return []
        out = out[:1]
    return out


PAN_WIDE_MM, PAN_LONG_MM = (330.0, 450.0), (420.0, 580.0)
PAN_TURN_DEG, PAN_BACK_SHARE = (186.0, 245.0), (0.45, 0.85)


def _whole_pan(chain, mm_per_pt: float) -> list[tuple[float, float]]:
    """The middle of a pan drawn in one line from its cistern round the front and back: the line draws in again towards the cistern, which
    the end of a bath or the back of a basin does not."""
    pts = [p for i, p in enumerate(chain) if not i or math.dist(p, chain[i - 1]) > 0.02]
    if len(pts) < 10:
        return []
    ways = [math.atan2(b[1] - a[1], b[0] - a[0]) for a, b in zip(pts, pts[1:])]
    turns = [math.degrees((b - a + math.pi) % (2 * math.pi) - math.pi) for a, b in zip(ways, ways[1:])]
    if not PAN_TURN_DEG[0] <= abs(sum(turns)) <= PAN_TURN_DEG[1] or max(abs(t) for t in turns) > 62.0:
        return []
    from shapely.geometry import MultiPoint

    box = MultiPoint(pts).minimum_rotated_rectangle
    if box.geom_type != "Polygon":
        return []
    a, b, c = list(box.exterior.coords)[:3]
    wide, long = sorted((math.dist(a, b) * mm_per_pt, math.dist(b, c) * mm_per_pt))
    back = math.dist(pts[0], pts[-1]) * mm_per_pt
    if not (PAN_WIDE_MM[0] <= wide <= PAN_WIDE_MM[1] and PAN_LONG_MM[0] <= long <= PAN_LONG_MM[1] and PAN_BACK_SHARE[0] * wide <= back <= PAN_BACK_SHARE[1] * wide):
        return []
    return [(box.centroid.x, box.centroid.y)]


BOXED_WITHIN_MM, FAR_SIDE_MM, SIDE_DRAWN = 130.0, 450.0, 0.6
PAN_IN_A_LAUNDRY_MM = 320.0          # the D of "L'DRY" lettered in lines has a rounded end too, but is smaller


def _in_a_box(chain, lines, mm_per_pt: float) -> bool:
    """Whether a line runs close along three sides of a shape and the fourth is not far: a tub's bowl sits in its cabinet, a pan stands free on
    the floor. The rounded end that was followed is one end of the bowl, so the far side of the cabinet is a bowl's length away."""
    lo, hi = [min(p[k] for p in chain) for k in (0, 1)], [max(p[k] for p in chain) for k in (0, 1)]
    slack = 2.0 / mm_per_pt

    def drawn(across: int, edge: float, outward: int, reach: float) -> bool:
        along = 1 - across
        return any(abs(a[across] - b[across]) * mm_per_pt < 5.0 and -slack <= (a[across] - edge) * outward <= reach / mm_per_pt
                   and min(max(a[along], b[along]), hi[along]) - max(min(a[along], b[along]), lo[along]) >= SIDE_DRAWN * (hi[along] - lo[along]) for a, b in lines)

    sides = [(k, edge, way) for k in (0, 1) for edge, way in ((lo[k], -1), (hi[k], 1))]
    return sum(drawn(*s, BOXED_WITHIN_MM) for s in sides) >= 3 and all(drawn(*s, FAR_SIDE_MM) for s in sides)


def _straight_lines(drawings: Sequence[Mapping[str, Any]]) -> list[tuple[tuple[float, float], tuple[float, float]]]:
    out = []
    for d in drawings:
        for it in d.get("items") or ():
            if it[0] == "l":
                out.append(((float(it[1][0]), float(it[1][1])), (float(it[2][0]), float(it[2][1]))))
            elif it[0] in ("re", "qu"):
                r = it[1]
                c = [(float(r[0]), float(r[1])), (float(r[2]), float(r[1])), (float(r[2]), float(r[3])), (float(r[0]), float(r[3]))] if it[0] == "re" else [
                    (float(q[0]), float(q[1])) for q in (r[0], r[1], r[3], r[2])]
                out += list(zip(c, c[1:] + c[:1]))
    return out


def drawn_toilets(drawings: Sequence[Mapping[str, Any]], regions: Sequence[Mapping[str, Any]], *, mm_per_pt: float,
                  words: Sequence[Sequence[Any]] = (), page: Any = None) -> dict[str, Any]:
    """The toilets of the rooms: each pan drawn, and where none was read, one to a room that is a toilet or prints WC at its fixture.

    With ``page``, a wet room with no fixture lines drawn in it at all is part of a picture, and its pan is looked for there.
    ``settled`` is True when a pan was read in every toilet room. ``doubtful_rooms`` are bathrooms where neither a pan nor a label was found
    although nothing shows that the plan marks the toilets of its bathrooms at all."""
    from shapely.geometry import Point, Polygon

    rooms = [(str(r.get("display_name") or ""), Polygon(r["polygon_pdf_pts"]).buffer(60.0 / mm_per_pt)) for r in regions or ()
             if len(r.get("polygon_pdf_pts") or ()) >= 3]
    may_hold_one = lambda n: WET_ROOM_RE.search(n) or UNNAMED_RE.search(n) or LAUNDRY_RE.search(n)
    wet = [p for n, p in rooms if may_hold_one(n)]
    # a tag's own bubble has the tag in it; the only word printed in a pan is what it is
    printed = [w for w in words or () if re.search(r"\w", str(w[4])) and min(w[2] - w[0], w[3] - w[1]) * mm_per_pt < 450.0 and not OWN_ROOM_RE.search(str(w[4]))]
    if not wet:
        return {"count": 0, "rooms": [], "points_pdf_pts": [], "settled": False, "doubtful_rooms": []}
    x0, y0 = min(p.bounds[0] for p in wet), min(p.bounds[1] for p in wet)
    x1, y1 = max(p.bounds[2] for p in wet), max(p.bounds[3] for p in wet)
    near = [d for d in drawings if (r := d.get("rect")) is not None and r[0] <= x1 and r[2] >= x0 and r[1] <= y1 and r[3] >= y0]
    tag = 150.0 / mm_per_pt
    found: list[dict[str, Any]] = []
    straight = _straight_lines(near) if any(LAUNDRY_RE.search(n) for n, _ in rooms) else []
    for chain in _chains(_segments(near, mm_per_pt)):
        for x, y in [*_rounded_ends(chain, mm_per_pt), *_rounded_ends(chain, mm_per_pt, WAVER_DEG), *_whole_pan(chain, mm_per_pt)]:
            room = min(((p.area, n) for n, p in rooms if p.contains(Point(x, y))), default=None)
            if room is None or not may_hold_one(room[1]) or any(
                    float(w[0]) - tag <= x <= float(w[2]) + tag and float(w[1]) - tag / 2 <= y <= float(w[3]) + tag / 2 for w in printed) or any(math.dist((x, y), f["at"]) * mm_per_pt <= SAME_PAN_MM for f in found):
                continue
            if LAUNDRY_RE.search(room[1]) and not WET_ROOM_RE.search(room[1]) and (
                    max(max(p[k] for p in chain) - min(p[k] for p in chain) for k in (0, 1)) * mm_per_pt < PAN_IN_A_LAUNDRY_MM or _in_a_box(chain, straight, mm_per_pt)):
                continue
            found.append({"at": (x, y), "room": room[1]})
    for n, p in rooms:          # a laundry has one toilet if any: several such shapes are the grain of a bench top
        if LAUNDRY_RE.search(n) and not WET_ROOM_RE.search(n) and len(inside := [f for f in found if f["room"] == n and p.contains(Point(*f["at"]))]) > 1:
            found = [f for f in found if f not in inside]
    if page is not None:
        from pb_residential_pictured_toilets import pictured_pans

        lines = [Point((a[0] + b[0]) / 2.0, (a[1] + b[1]) / 2.0) for a, b in _segments(near, mm_per_pt)]
        for name, p in rooms:
            if WET_ROOM_RE.search(name) and sum(p.contains(q) for q in lines) < LINES_OF_A_FIXTURE:
                found += [{"at": at, "room": name} for at in pictured_pans(page, p, mm_per_pt=mm_per_pt)
                          if all(math.dist(at, f["at"]) * mm_per_pt > SAME_PAN_MM for f in found)]
    # with no pan read: a room that is itself a toilet has one, and so has a bathroom that prints WC beside its name
    drawn = len(found)
    has = lambda p: any(p.contains(Point(*f["at"])) for f in found)
    labels = [((float(w[0]) + float(w[2])) / 2.0, (float(w[1]) + float(w[3])) / 2.0) for w in words or () if LABEL_RE.fullmatch(str(w[4]).strip(" .,:'"))]
    bathroom = lambda n: re.search(r"BATH|\bENS", n, re.IGNORECASE) and not re.search(r"\bHALL\b", n, re.IGNORECASE)
    own_room = OWN_ROOM_RE.search
    own = [p for n, p in rooms if own_room(n)]
    # a bathroom drawn with no toilet is believed where the toilet stands in a room of its own and this plan's pans or labels are being read
    marked = bool(own) and bool(found) and (all(has(p) for p in own) or any(bathroom(f["room"]) for f in found))
    own_missed = False
    for n, p in sorted(rooms, key=lambda r: r[1].area):
        if not WET_ROOM_RE.search(n) or re.search(r"\bHALL\b", n, re.IGNORECASE) or has(p):
            continue
        at = next((q for q in labels if p.contains(Point(*q))), None)
        by_name = OWN_ROOM_RE.search(n)
        if at is None and not by_name:
            continue
        own_missed = True
        marked = marked or bool(own and bathroom(n))
        c = p.representative_point()
        found.append({"at": at or (c.x, c.y), "room": n})
    doubtful = [] if marked else [n for n, p in rooms if bathroom(n) and not has(p)]
    # a second pan beside the first in one room may be a basin or a bidet, or two toilets read as one room: a person looks
    crowded = []
    for n, p in rooms:
        inside = [f["at"] for f in found if p.contains(Point(*f["at"]))]
        if any(math.dist(a, b) * mm_per_pt <= CLOSE_BY_MM for k, a in enumerate(inside) for b in inside[k + 1:]):
            crowded.append(n)
            if bathroom(n) and not own_room(n):              # one bathroom, one toilet, until somebody says otherwise
                first = next(f for f in found if p.contains(Point(*f["at"])))
                found = [f for f in found if f is first or not p.contains(Point(*f["at"]))]
    return {"count": len(found), "drawn": drawn, "rooms": [f["room"] for f in found], "points_pdf_pts": [[round(v, 1) for v in f["at"]] for f in found],
            "settled": bool(found) and not own_missed and not doubtful and not crowded, "doubtful_rooms": doubtful, "crowded_rooms": crowded}
