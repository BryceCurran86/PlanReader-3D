"""Stairs as drawn: risers, treads and the length of the flights, listed on one floor only."""
from __future__ import annotations

import re
from typing import Any, Mapping, Optional, Sequence

_RISERS_RE = re.compile(r"\b(\d{1,2})\s*(?:R|RISERS?)\s*(?:@|AT|\(|X|=)\s*(\d{3})\b", re.IGNORECASE)              # "16R (187 mm)", "11R @ 177"
_GOINGS_RE = re.compile(r"\b(\d{1,2})\s*(?:G|T|GOINGS?|TREADS?)\s*(?:@|AT|\(|X|=)\s*(\d{3})\b", re.IGNORECASE)
_RISERS_ARE_RE = re.compile(r"\bRISERS?\s*=\s*(\d{1,2})\s*(?:@|AT)\s*(\d{3})\b", re.IGNORECASE)
PRINTED_BESIDE_MM = 1200.0
USUAL_RISER_MM = 180
STOREY_MM = (2100.0, 4500.0)
SAME_STAIR_MM = 1000.0                 # each plan shows its own part of a stair, up to the break line
_LEVEL_RE = re.compile(r"\+?(\d{1,4})[.,](\d{2,3})")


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


def with_printed_sizes(stairs: Sequence[Mapping[str, Any]], words: Sequence[Sequence[Any]], mm_per_pt: float | None) -> list[dict[str, Any]]:
    """The stairs with the risers and goings printed beside each on its own sheet (``printed_sizes``)."""
    lines, out = _lines(words), [dict(s) for s in stairs or ()]
    for s in out:
        if s.get("tread_lines") and (said := _printed_on(s, [o for o in out if o is not s and o.get("bbox_pdf_pts")], lines, mm_per_pt)):
            s["printed_sizes"] = [[list(v) for v in part] for part in said]
    return out


def _floor_levels(lines: Sequence[tuple[str, float, float]]) -> list[tuple[float, float, float]]:
    """Finished floor levels printed on the sheet, in mm, with where each is printed."""
    return [(int(m[1]) * 1000.0 + int(m[2].ljust(3, "0")), x, y) for t, x, y in lines
            for m in [_LEVEL_RE.fullmatch(t.strip())] if m and any(re.search(r"\bFFL\b", o, re.IGNORECASE) and abs(ox - x) <= 25 and abs(oy - y) <= 14 for o, ox, oy in lines)]


def drawn_on_two_floors(stairs: Sequence[Mapping[str, Any]], words: Sequence[Sequence[Any]], mm_per_pt: float | None) -> set[int]:
    """Stairs of a lower floor that the plan of the floor above, on the same sheet, draws again. Two stairs alike, each nearest a printed floor level
    and those levels a storey apart, show how far apart the two plans sit; whatever else lines up at that distance is one stair too."""
    levels = _floor_levels(_lines(words)) if mm_per_pt else []
    boxed = [(i, s["bbox_pdf_pts"], list(s.get("tread_lines") or ())) for i, s in enumerate(stairs or ()) if s.get("bbox_pdf_pts") and s.get("tread_lines")]
    if len(levels) < 2 or len(boxed) < 2:
        return set()

    def level(box: Sequence[float]) -> float:
        return min(levels, key=lambda v: (v[1] - (box[0] + box[2]) / 2.0) ** 2 + (v[2] - (box[1] + box[3]) / 2.0) ** 2)[0]

    def size(box: Sequence[float]) -> tuple[float, float]:
        return box[2] - box[0], box[3] - box[1]

    for i, a, na in boxed:
        for j, b, nb in boxed:
            alike = i != j and na == nb and all(abs(p - q) <= 0.03 * max(p, q) for p, q in zip(size(a), size(b)))
            if not alike or not STOREY_MM[0] <= level(b) - level(a) <= STOREY_MM[1]:
                continue
            dx, dy, near = b[0] - a[0], b[1] - a[1], SAME_STAIR_MM / mm_per_pt
            again = {i}
            for k, c, _n in boxed:
                for m, e, _o in boxed:
                    if k == m or k in (i, j) or m in (i, j) or not STOREY_MM[0] <= level(e) - level(c) <= STOREY_MM[1]:
                        continue
                    gaps = [max(e[q] - (c[q + 2] + d), (c[q] + d) - e[q + 2]) for q, d in ((0, dx), (1, dy))]
                    if min(gaps) < -0.8 * min(min(size(c)), min(size(e))) and max(gaps) <= near:      # in line, and the parts shown meet
                        again.add(k)
            return again
    return set()


def stairs_on_this_floor(stairs: Sequence[Mapping[str, Any]], words: Sequence[Sequence[Any]] = (), mm_per_pt: float | None = None, *,
                         storey: Mapping[str, Any] | None = None) -> Optional[dict[str, Any]]:
    """What the stairs drawn here are made of. One drawn again on the floor above is listed there, where all of it shows; a floor between two others
    keeps the flights it draws, as they are the ones that climb this storey."""
    again, lowest = set((storey or {}).get("stairs_also_above") or ()), not (storey or {}).get("storey_below")
    twice = drawn_on_two_floors(stairs, words, mm_per_pt)
    below = (storey or {}).get("stair_sizes_below") or {}
    here = [dict(s, printed_sizes=s.get("printed_sizes") or below.get(i)) for i, s in enumerate(stairs or ()) if s.get("tread_lines") and i not in twice and not (i in again and (lowest or list(s.get("directions") or ()) == ["UP"]))]
    if not here:
        return None
    lines, risers, treads, rail, sizes, going_sizes, from_print = _lines(words), 0, 0, 0.0, set(), set(), 0
    for s in here:
        flights, going = [int(n) for n in s["tread_lines"]], int(s.get("going_mm") or 0)
        printed = _printed_on(s, [o for o in stairs if o.get("bbox_pdf_pts") and o["bbox_pdf_pts"] != s.get("bbox_pdf_pts")], lines, mm_per_pt) or s["printed_sizes"]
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
            "riser_mm": sorted(sizes), "rail_lm": round(rail, 3), "printed": from_print == len(here), "printed_on": from_print, "drawn_on_two_floors": len(twice)}


__all__ = ["drawn_on_two_floors", "stairs_on_this_floor", "with_printed_sizes"]
