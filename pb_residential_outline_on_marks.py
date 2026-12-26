"""Whether a traced outside wall stops where the plan's own dimension marks say the building stops.

A printed size runs between two marks. An outline is on the marks along one direction when one printed size, or a run of
sizes end to end on one dimension line, starts at one of its outer faces and finishes at the other. The marks are only
held against the outline: they never move it.
"""
from __future__ import annotations

from typing import Any, Iterable, Mapping, Sequence

ON_THE_MARK_MM = 60.0
SAME_LINE_PT = 1.0
SAME_MARK_PT = 1.0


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
