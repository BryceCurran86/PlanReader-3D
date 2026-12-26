"""Floor levels printed in the rooms of a plan: which rooms stand lower than the rest of the house, and by how much."""
from __future__ import annotations

import math
import re
from collections.abc import Mapping, Sequence
from typing import Any

from shapely.geometry import LineString, Point, Polygon, box

_LEVEL_RE = re.compile(r"^(?:S?FFL|F\.F\.L\.?|SSL|RL|R\.L\.?)\s*[:=]?\s*\+?\s*(\d{1,3}[.,]\d{2,3}|\d{4,6})$", re.IGNORECASE)
_NAME_RE = re.compile(r"^(?:S?FFL|F\.F\.L\.?|SSL|RL|R\.L\.?)\s*[:=]?$", re.IGNORECASE)
_GARAGE_RE = re.compile(r"GARAGE|CARPORT|WORKSHOP", re.IGNORECASE)
LEAST_STEP_M, MOST_STEP_M = 0.03, 1.5      # less is a fall or a finish, more is another storey
SHORTEST_PIECE_M = 0.4


def printed_levels(words: Sequence[Sequence[Any]]) -> list[tuple[float, float, float]]:
    """(level in metres, x, y) of every floor level printed on the sheet."""
    out = []
    rows = [(float(w[0]), float(w[1]), float(w[2]), float(w[3]), str(w[4]).strip()) for w in words or () if len(w) >= 5]
    for x0, y0, x1, y1, text in rows:
        if _NAME_RE.match(text):
            high = y1 - y0
            beside = [r for r in rows if 0 <= r[0] - x1 <= 2.0 * high and abs((r[1] + r[3]) / 2 - (y0 + y1) / 2) <= 0.5 * high]
            if not beside:
                continue
            follows = min(beside)
            text, x1 = f"{text} {follows[4]}", follows[2]
        if m := _LEVEL_RE.match(text):
            number = m.group(1).replace(",", ".")
            out.append((float(number) if "." in number else float(number) / 1000.0, (x0 + x1) / 2, (y0 + y1) / 2))
    return out


def room_floor_drops(regions: Sequence[Mapping[str, Any]], openings: Sequence[Mapping[str, Any]], words: Sequence[Sequence[Any]], *, mm_per_pt: float) -> dict[str, float]:
    """How far each indoor room's floor is below the highest one, in metres. Empty unless the plan prints two levels indoors.

    A room with no level of its own has that of the rooms its doorways open into. A garage gives its level to no other room.
    """
    from pb_residential_wall_envelope import _all_outdoors

    rooms = {}
    for r in regions or ():
        pts, name = r.get("polygon_pdf_pts") or (), str(r.get("display_name") or "")
        if len(pts) >= 3 and r.get("role") in (None, "named_region") and not _all_outdoors(name):
            rooms[str(r.get("region_id"))] = (Polygon(pts).buffer(0), name)
    found: dict[str, set[float]] = {}
    for level, x, y in printed_levels(words):
        for rid, (shape, _name) in rooms.items():
            if shape.contains(Point(x, y)):
                found.setdefault(rid, set()).add(level)
    if any(len(v) > 1 for v in found.values()):
        return {}                                             # one room, two levels: where the step runs is not known
    level = {rid: next(iter(v)) for rid, v in found.items()}
    if len(level) < 2 or not LEAST_STEP_M <= max(level.values()) - min(level.values()) <= MOST_STEP_M:
        return {}
    reach = 250.0 / mm_per_pt
    beside: dict[str, set[str]] = {rid: set() for rid in rooms}
    for o in openings or ():
        b = o.get("bounds_pdf_pts")
        if b and len(b) == 4 and str(o.get("opening_category") or "") != "window":
            across = box(b[0], b[1] - reach, b[2], b[3] + reach) if b[2] - b[0] >= b[3] - b[1] else box(b[0] - reach, b[1], b[2] + reach, b[3])
            here = [rid for rid, (shape, _n) in rooms.items() if shape.intersection(across).area > 0]
            for one in here:
                beside[one].update(x for x in here if x != one)
    edge = [rid for rid in level if not _GARAGE_RE.search(rooms[rid][1])]
    while edge:
        reached: dict[str, set[float]] = {}
        for rid in edge:
            for other in beside[rid]:
                if other not in level:
                    reached.setdefault(other, set()).add(level[rid])
        for rid, levels in reached.items():
            level[rid] = max(levels)
        edge = [rid for rid in reached if not _GARAGE_RE.search(rooms[rid][1])]
    top = max(level.values())
    return {rid: round(top - v, 3) for rid, v in level.items() if top - v >= LEAST_STEP_M}


def walls_down_to_their_floors(walls: Sequence[Mapping[str, Any]], rooms: Sequence[tuple[Polygon, float]]) -> list[dict[str, Any]]:
    """Every wall with a lower floor on all its indoor sides taken down to it; one that passes from one floor to another is parted there.

    ``rooms`` are the indoor rooms, set out as the walls are, each with how far its floor is below the main one.
    """
    out: list[dict[str, Any]] = []
    for wall in walls:
        a, b = wall["start"], wall["end"]
        length = math.dist(a, b)
        line = LineString([a, b])
        half = float((wall.get("assembly") or {}).get("thicknessMm") or 100.0) / 2000.0
        close = [(p, d) for p, d in rooms if p.distance(line) <= half + 0.3]
        if length < 0.05 or not any(d for _p, d in close):
            out.append(dict(wall))
            continue
        outside = (wall.get("assembly") or {}).get("sourceRole") == "exterior"
        ux, uz = (b[0] - a[0]) / length, (b[1] - a[1]) / length

        def drop_at(t: float) -> float | None:
            sides = []
            for s in (-1, 1):
                for off in (0.05, 0.15, 0.28):
                    at = Point(a[0] + ux * t - uz * s * (half + off), a[1] + uz * t + ux * s * (half + off))
                    here = [d for p, d in close if p.contains(at)]
                    if here:
                        sides.append(min(here))
                        break
            if len(sides) == 1 and not outside:
                return 0.0                                    # what is on the other side was not read: it stays up
            return min(sides) if sides else None

        n = max(1, int(length / 0.05))
        runs: list[list[Any]] = []                             # [from, to, drop]
        for k in range(n):
            d = drop_at((k + 0.5) * length / n)
            if runs and (d is None or d == runs[-1][2]):
                runs[-1][1] = (k + 1) * length / n
            elif runs and runs[-1][2] is None:
                runs[-1][1:] = [(k + 1) * length / n, d]
            else:
                runs.append([k * length / n, (k + 1) * length / n, d])
        while len(runs) > 1 and (short := next((i for i, r in enumerate(runs) if r[1] - r[0] < SHORTEST_PIECE_M), None)) is not None:
            into = short - 1 if short else 1
            runs[into][0], runs[into][1] = min(runs[into][0], runs[short][0]), max(runs[into][1], runs[short][1])
            runs.pop(short)
        openings = list(wall.get("openings") or ())
        cuts = [0.0]
        for before, after in zip(runs, runs[1:]):
            at = after[0]
            for o in openings:                                  # never through an opening: it goes with the side most of it is on
                lo, hi = float(o["offsetM"]), float(o["offsetM"]) + float(o["widthM"])
                if lo - 0.05 < at < hi + 0.05:
                    at = hi + 0.05 if at - lo > hi - at else lo - 0.05
            cuts.append(min(length, max(cuts[-1], at)))
        cuts.append(length)
        h0, h1 = float(wall["heightM"]), float(wall.get("endHeightM") or wall["heightM"])
        pieces = [(lo, hi, r[2] or 0.0) for lo, hi, r in zip(cuts, cuts[1:], runs) if hi - lo > 0.05]
        for k, (lo, hi, drop) in enumerate(pieces):
            piece = dict(wall)
            if len(pieces) > 1:
                at = lambda t: [round(a[0] + ux * t, 3), round(a[1] + uz * t, 3)]
                piece.update(start=list(a) if k == 0 else at(lo), end=list(b) if k == len(pieces) - 1 else at(hi),
                             openings=[dict(o, offsetM=round(float(o["offsetM"]) - lo, 3)) for o in openings
                                       if lo <= float(o["offsetM"]) + float(o["widthM"]) / 2.0 < hi])
                if k:
                    piece["proposalId"] = f"{wall['proposalId']}-step{k}"
            top = [h0 + (h1 - h0) * t / length for t in (lo, hi)]
            piece["heightM"] = round(top[0] + drop, 3)
            if wall.get("endHeightM") is not None:
                piece["endHeightM"] = round(top[1] + drop, 3)
            if drop:
                piece["floorDropM"] = drop
            out.append(piece)
    return out
