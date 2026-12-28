"""Alteration plans that draw the old house in grey and the new walls in black, at the same line weight.

The grey counts as wall ink only when it is drawn as heavily as the black walls and makes a long run of lines side by side, a wall's thickness
apart. The sheet is then handed on with that grey turned black, so every later step reads old and new walls alike."""
from __future__ import annotations

from typing import Any, Optional, Sequence

BLACKEST, PALEST = 0.22, 0.62
LEAST_HEAVY_PT = 0.45
LEAST_GREY_WALL_M, LEAST_BLACK_WALL_M = 20.0, 15.0


def _tone(d: Any) -> Optional[float]:
    """The shade of a neutral line, 0 black to 1 white."""
    c = d.get("color")
    if not isinstance(c, (list, tuple)) or len(c) < 3 or max(c[:3]) - min(c[:3]) > 0.04:
        return None
    return round(max(float(v) for v in c[:3]), 2)


def _solid(d: Any) -> bool:
    return str(d.get("dashes") or "").strip() in ("", "[] 0")


def _wall_run_m(drawings: Sequence[Any], mm_per_pt: float) -> float:
    from pb_residential_wall_strip_outline import MOST_LINES, _lines, wall_strips

    lines = _lines(drawings, mm_per_pt)
    if len(lines) > MOST_LINES:
        return 0.0
    from shapely.ops import unary_union

    strips = wall_strips(lines, mm_per_pt)
    if not strips:
        return 0.0
    return unary_union([s[0] for s in strips]).area / (sum(s[2] * s[3] for s in strips) / sum(s[3] for s in strips)) * mm_per_pt / 1000.0


def grey_wall_tone(drawings: Sequence[Any], mm_per_pt: float) -> Optional[float]:
    """The grey the old walls are drawn in, or None."""
    black: dict[float, list[Any]] = {}
    grey: dict[float, list[Any]] = {}
    for d in drawings or ():
        tone, width = _tone(d), float(d.get("width") or 0.0)
        if tone is None or width < LEAST_HEAVY_PT or not _solid(d):
            continue
        if tone <= BLACKEST:
            black.setdefault(round(width, 2), []).append(d)
        elif tone <= PALEST:
            grey.setdefault(tone, []).append(d)
    if not grey or not black:
        return None
    for weight in sorted(black, reverse=True):
        if _wall_run_m([d for w, ds in black.items() if w >= weight for d in ds], mm_per_pt) < LEAST_BLACK_WALL_M:
            continue
        found = {tone: _wall_run_m([d for d in ds if float(d.get("width") or 0.0) >= weight - 0.06], mm_per_pt) for tone, ds in grey.items()}
        tone, run = max(found.items(), key=lambda p: p[1])
        return tone if run >= LEAST_GREY_WALL_M else None
    return None


def old_walls_in_black(drawings: Sequence[Any], mm_per_pt: float) -> list[Any]:
    """The same drawing with the old house's grey lines in black. Unchanged where no grey draws walls."""
    tone = grey_wall_tone(drawings, mm_per_pt)
    if tone is None:
        return drawings if isinstance(drawings, list) else list(drawings)
    return [{**d, "color": (0.0, 0.0, 0.0)} if _tone(d) == tone and _solid(d) else d for d in drawings]


__all__ = ["grey_wall_tone", "old_walls_in_black"]
