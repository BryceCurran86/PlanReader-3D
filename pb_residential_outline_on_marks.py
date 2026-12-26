"""Whether a traced outside wall stops where the plan's own dimension marks say the building stops.

A printed size runs between two marks. An outline is on the marks along one direction when one printed size, or a run of
sizes end to end on one dimension line, starts at one of its outer faces and finishes at the other. The marks are only
held against the outline: they never move it.
"""
from __future__ import annotations

from collections.abc import Callable, Iterable, Mapping, Sequence
from typing import Any

ON_THE_MARK_MM = 60.0
SAME_LINE_PT = 1.0
SAME_MARK_PT = 1.0
SCALE_AGREES = 0.05


def _runs(sizes: Sequence[Mapping[str, Any]], axis: str) -> dict[float, list[tuple[float, float]]]:
    lines: dict[float, list[tuple[float, float]]] = {}
    for s in sizes:
        if s["axis"] != axis:
            continue
        level = next((at for at in lines if abs(at - s["level_pt"]) <= SAME_LINE_PT), float(s["level_pt"]))
        lines.setdefault(level, []).append((float(s["from_pt"]), float(s["to_pt"])))
    return lines


def _runs_between(pieces: Iterable[tuple[float, float]], lo: float, hi: float, reach: float) -> bool:
    """Whether sizes printed end to end carry from one place to the other."""
    pieces = sorted(set(pieces))
    reached = [b for a, b in pieces if abs(a - lo) <= reach]
    seen: set[float] = set()
    while reached:
        at = reached.pop()
        if abs(at - hi) <= reach:
            return True
        if at in seen:
            continue
        seen.add(at)
        reached += [b for a, b in pieces if abs(a - at) <= SAME_MARK_PT and b > at]
    return False


def outline_on_the_marks(ring: Sequence[Sequence[float]] | None, sizes: Sequence[Mapping[str, Any]], *, mm_per_pt: float) -> dict[str, bool]:
    """Per direction, across ("h") and up ("v") the sheet: whether printed sizes run from outer face to outer face."""
    if not ring or len(ring) < 3 or not mm_per_pt:
        return {"h": False, "v": False}
    reach = ON_THE_MARK_MM / mm_per_pt
    out = {}
    for axis, k in (("h", 0), ("v", 1)):
        lo, hi = min(float(p[k]) for p in ring), max(float(p[k]) for p in ring)
        out[axis] = any(_runs_between(pieces, lo, hi, reach) for pieces in _runs(sizes, axis).values())
    return out


ROOM_INSIDE = 0.9


def outside_wall_by_the_marks(
    with_rooms: Mapping[str, Any], trace_alone: Callable[[], Mapping[str, Any]], regions: Sequence[Mapping[str, Any]],
    sizes: Iterable[Mapping[str, Any]], *, mm_per_pt: float,
) -> tuple[dict[str, Any], list[Mapping[str, Any]]]:
    """The outside wall the printed sizes prove, and the rooms inside it.

    The wall traced with the rooms as evidence stays while it is on the marks both ways. When it is not, the wall traced on
    its own, before any room, takes its place if that one is on the marks both ways and leaves no named indoor room outside:
    a tank or pad drawn against the house was read as a room and pulled the line round it.
    """
    from shapely.geometry import Polygon

    from pb_residential_wall_envelope import (
        OUTDOOR_SPACE_RE,
        outline_shape,
        outline_without_decks,
    )

    kept = dict(with_rooms)
    sizes = [s for s in sizes if abs(s["mm_per_pt"] / mm_per_pt - 1.0) <= SCALE_AGREES]
    if not sizes:
        return kept, list(regions)
    marks = lambda e: {"h": False, "v": False} if e.get("other_outer_rings_pdf_pts") else outline_on_the_marks(e.get("outer_ring_pdf_pts"), sizes, mm_per_pt=mm_per_pt)
    now = marks(kept)
    kept["on_dimension_marks"] = now
    if all(now.values()) or kept.get("other_outer_rings_pdf_pts"):
        return kept, list(regions)
    alone = dict(trace_alone())
    if alone.get("status") != "CANDIDATE":
        return kept, list(regions)
    alone = dict(outline_without_decks(alone, regions, mm_per_pt=mm_per_pt))
    house, proved = outline_shape(alone), marks(alone)
    if house is None or not all(proved.values()):
        return kept, list(regions)
    inside = []
    for r in regions:
        shape = Polygon(r["polygon_pdf_pts"]).buffer(0) if len(r.get("polygon_pdf_pts") or ()) >= 3 else None
        outdoors = bool(OUTDOOR_SPACE_RE.search(str(r.get("display_name") or "")))
        if shape is None or shape.is_empty or outdoors or shape.intersection(house).area >= ROOM_INSIDE * shape.area:
            inside.append(r)
        elif r.get("role") == "named_region":
            return kept, list(regions)
    return dict(alone, on_dimension_marks=proved, traced_before_the_rooms=True), inside
