"""The scale of a plan that prints none: taken from its doors until somebody gives one real length.

A hinged door is nearly always 720 to 920 mm wide, so the quarter circles that draw the swings say roughly how big the plan is. That is good enough to
trace the rooms with and never good enough to measure from: the scale stays unconfirmed, and every length and area is held, until the estimator says how
wide the house is.
"""
from __future__ import annotations

from contextlib import contextmanager
from contextvars import ContextVar
from statistics import median
from typing import Any, Iterator, Mapping, Optional, Sequence

MM_PER_PT_FULL_SIZE = 25.4 / 72.0
USUAL_DOOR_MM = 820.0
LIKELY_RATIOS = (20, 25, 33, 50, 75, 100, 125, 150, 200, 250)
DRAWN_AT = (50, 75, 100, 125, 200)               # what house plans are drawn at on paper of a true size
ALIKE = 1.16                                     # 720 to 820 to 920: one size either side of the usual door
NEAR_A_DRAWN_RATIO = 0.13
FEWEST_DOORS = 2
MM_PER_PT_LIMITS = (2.0, 180.0)                  # 1:6 to 1:500

_GIVEN: ContextVar[Mapping[int, float]] = ContextVar("scales_given_by_the_estimator", default={})


@contextmanager
def scales_given(by_page: Optional[Mapping[int, float]]) -> Iterator[Mapping[int, float]]:
    """Millimetres to a point on each sheet, worked out from a length the estimator gave, used only where the sheet confirms none."""
    clean = {int(k): float(v) for k, v in (by_page or {}).items() if MM_PER_PT_LIMITS[0] <= float(v) <= MM_PER_PT_LIMITS[1]}
    token = _GIVEN.set(clean)
    try:
        yield clean
    finally:
        _GIVEN.reset(token)


def scale_given(page_index: int) -> Optional[float]:
    from pb_residential_plan_corrections import sheet_of

    return _GIVEN.get().get(sheet_of(int(page_index)))


def scale_from_the_doors(drawings: Sequence[Mapping[str, Any]], *, true_paper: bool) -> Optional[dict[str, Any]]:
    """A working scale from the door swings, or None when too few are drawn. On paper of a true size it is the nearest scale plans are drawn at."""
    from pb_residential_swing_door_arcs import find_swing_arcs

    found: list[tuple[float, float, float]] = []
    for ratio in LIKELY_RATIOS:
        for arc in find_swing_arcs(drawings, MM_PER_PT_FULL_SIZE * ratio):
            x, y = arc.centre
            if not any(abs(x - a) + abs(y - b) < 0.2 * arc.radius_pt and abs(r / arc.radius_pt - 1.0) < 0.1 for a, b, r in found):
                found.append((x, y, arc.radius_pt))
    radii = sorted(r for _x, _y, r in found)
    groups = [[r for r in radii if 1.0 / ALIKE <= r / middle <= ALIKE] for middle in radii]
    best = max(groups, key=len, default=[])
    if len(best) < FEWEST_DOORS:
        return None
    mm_per_pt = USUAL_DOOR_MM / median(best)
    if true_paper:
        near = min(DRAWN_AT, key=lambda n: abs(mm_per_pt / (MM_PER_PT_FULL_SIZE * n) - 1.0))
        if abs(mm_per_pt / (MM_PER_PT_FULL_SIZE * near) - 1.0) <= NEAR_A_DRAWN_RATIO:
            mm_per_pt = MM_PER_PT_FULL_SIZE * near
    return {"mm_per_pt": round(mm_per_pt, 6), "printed_scale_ratio": None, "basis": "usual_door_width", "doors": len(best)}


def sized_by_its_doors(page: Mapping[str, Any]) -> bool:
    return (page.get("scale_set_by_dimensions") or {}).get("basis") == "usual_door_width"


def sheets_to_leave_out(pages: Sequence[Mapping[str, Any]]) -> set[int]:
    """Plans sized only by their doors in a set whose other plans have a scale: the small plans of a brochure or a cover, the same house over again."""
    read = [p for p in pages if p.get("status") == "CANDIDATE" and p.get("regions")]
    return {int(p["page_index"]) for p in read if sized_by_its_doors(p)} if any(not sized_by_its_doors(p) for p in read) else set()


def width_on_the_sheet_pt(page: Mapping[str, Any]) -> Optional[float]:
    """How far the traced house reaches across its sheet, in points."""
    ring = (page.get("exterior_wall_envelope") or {}).get("outer_ring_pdf_pts") or ()
    across = [float(p[0]) for p in ring] or [float(p[0]) for r in page.get("regions") or () if r.get("role") == "named_region" for p in r.get("polygon_pdf_pts") or ()]
    return max(across) - min(across) if len(across) >= 3 else None


__all__ = ["scale_from_the_doors", "scale_given", "scales_given", "sheets_to_leave_out", "sized_by_its_doors", "width_on_the_sheet_pt"]
