"""Stairs as drawn: risers, treads and the length of the flights, listed on one floor only."""
from __future__ import annotations

import re
from typing import Any, Mapping, Optional, Sequence

_RISERS_RE = re.compile(r"\b(\d{1,2})\s*(?:R|RISERS?)\s*(?:@|AT|\(|X|=)\s*(\d{3})\b", re.IGNORECASE)              # "16R (187 mm)", "11R @ 177"
_GOINGS_RE = re.compile(r"\b(\d{1,2})\s*(?:G|T|GOINGS?|TREADS?)\s*(?:@|AT|\(|X|=)\s*(\d{3})\b", re.IGNORECASE)
_RISERS_ARE_RE = re.compile(r"\bRISERS?\s*=\s*(\d{1,2})\s*(?:@|AT)\s*(\d{3})\b", re.IGNORECASE)
PRINTED_BESIDE_MM = 1200.0
USUAL_RISER_MM = 180


def _lines(words: Sequence[Sequence[Any]]) -> list[tuple[str, float, float]]:
    """Each printed line with its middle. Words with no line number each stand alone."""
    found: dict[Any, list[Sequence[Any]]] = {}
    for i, w in enumerate(words or ()):
        found.setdefault(tuple(w[5:7]) if len(w) >= 7 else i, []).append(w)
    return [(" ".join(str(w[4]) for w in ws), (min(w[0] for w in ws) + max(w[2] for w in ws)) / 2.0, (min(w[1] for w in ws) + max(w[3] for w in ws)) / 2.0)
            for ws in found.values()]


def _away(stair: Mapping[str, Any], x: float, y: float) -> float:
    x0, y0, x1, y1 = stair["bbox_pdf_pts"]
    return max(x0 - x, x - x1, y0 - y, y - y1, 0.0)


def _printed_on(stair: Mapping[str, Any], others: Sequence[Mapping[str, Any]], lines: Sequence[tuple[str, float, float]], mm_per_pt: float | None) -> Optional[tuple[list[tuple[int, int]], list[tuple[int, int]]]]:
    """(risers, goings) printed on this stair, each as (how many, size in mm)."""
    if not mm_per_pt or not stair.get("bbox_pdf_pts"):
        return None
    here = [t for t, x, y in lines if _away(stair, x, y) * mm_per_pt <= PRINTED_BESIDE_MM and all(_away(stair, x, y) <= _away(s, x, y) for s in others)]
    risers = [(int(n), int(h)) for t in here for rx in (_RISERS_RE, _RISERS_ARE_RE) for n, h in rx.findall(t) if 2 <= int(n) <= 25 and 115 <= int(h) <= 200]
    goings = [(int(n), int(g)) for t in here for n, g in _GOINGS_RE.findall(t) if 1 <= int(n) <= 25 and 215 <= int(g) <= 400]
    drawn = sum(stair["tread_lines"])
    return (risers, goings) if risers and drawn - 1 <= sum(n for n, _h in risers) <= max(25, 2 * drawn) else None


def stairs_on_this_floor(stairs: Sequence[Mapping[str, Any]], words: Sequence[Sequence[Any]] = (), mm_per_pt: float | None = None, *,
                         storey: Mapping[str, Any] | None = None) -> Optional[dict[str, Any]]:
    """What the stairs drawn here are made of. One drawn again on the floor above is listed there, where all of it shows; a floor between two others
    keeps the flights it draws, as they are the ones that climb this storey."""
    again, lowest = set((storey or {}).get("stairs_also_above") or ()), not (storey or {}).get("storey_below")
    here = [s for i, s in enumerate(stairs or ()) if s.get("tread_lines") and not (i in again and (lowest or list(s.get("directions") or ()) == ["UP"]))]
    if not here:
        return None
    lines, risers, treads, rail, sizes, going_sizes, from_print = _lines(words), 0, 0, 0.0, set(), set(), 0
    for s in here:
        flights, going = [int(n) for n in s["tread_lines"]], int(s.get("going_mm") or 0)
        printed = _printed_on(s, [o for o in stairs if o is not s and o.get("bbox_pdf_pts")], lines, mm_per_pt)
        if printed:
            up, along = printed
            n = sum(c for c, _h in up)
            t = sum(c for c, _g in along) or max(0, n - max(len(up), len(flights)))
            going = along[0][1] if along else going
            rise = sum(c * h for c, h in up) / n
            sizes |= {h for _c, h in up}
            from_print += 1
        else:
            n, t, rise = sum(flights), sum(max(0, c - 1) for c in flights), USUAL_RISER_MM
        risers, treads, rail = risers + n, treads + t, rail + t * (going * going + rise * rise) ** 0.5 / 1000.0
        going_sizes.add(going)
    return {"stairs": len(here), "flights": sum(len(s["tread_lines"]) for s in here), "risers": risers, "treads": treads, "going_mm": sorted(going_sizes),
            "riser_mm": sorted(sizes), "rail_lm": round(rail, 3), "printed": from_print == len(here), "printed_on": from_print}


__all__ = ["stairs_on_this_floor"]
