"""Openings on sheets drawn in one plain pen: windows laid over the wall in a colour of their own, and cavity doors half out of their pocket.

Neither breaks the wall the way other offices draw it, so a search for gaps or heavy wall ends finds nothing."""
from __future__ import annotations

import re
from collections import defaultdict
from collections.abc import Iterable, Mapping, Sequence
from typing import Any

from pb_residential_sized_openings import _overlaps, _row

WALL_MM = (60.0, 400.0)
_WINDOW_RE, _SLIDER_RE = re.compile(r"W\s*-?\s*\d{1,3}[A-Z]?", re.IGNORECASE), re.compile(r"(?:SLD|SLD?G?D|SGD|SD)\s*-?\s*\d{1,3}[A-Z]?", re.IGNORECASE)
WIDTH_MM = (300.0, 6500.0)
TAG_OFF_MM = 1200.0
LEAF_MM, LEAF_THICK_MM = (500.0, 1150.0), (18.0, 65.0)
LEAF_OFF_MM = 60.0


def _in_colour(color: Any) -> bool:
    """A colour proper: not black, white or a grey."""
    return bool(color) and len(color) == 3 and max(color) - min(color) >= 0.5


def _straight(drawings: Iterable[Mapping[str, Any]]):
    for d in drawings:
        if _in_colour(d.get("color")) and str(d.get("dashes") or "").strip() in ("", "[] 0"):
            tint = tuple(round(float(c), 1) for c in d["color"])
            for i in d.get("items") or ():
                sides = [(i[1], i[2])] if i[0] == "l" else []
                if i[0] == "qu":
                    q = i[1]
                    sides = [(q.ul, q.ur), (q.ur, q.lr), (q.lr, q.ll), (q.ll, q.ul)]
                elif i[0] == "re":
                    r = i[1]
                    sides = [((r.x0, r.y0), (r.x1, r.y0)), ((r.x0, r.y1), (r.x1, r.y1)), ((r.x0, r.y0), (r.x0, r.y1)), ((r.x1, r.y0), (r.x1, r.y1))]
                for a, b in sides:
                    (x0, y0), (x1, y1) = (float(a[0]), float(a[1])), (float(b[0]), float(b[1]))
                    for k, level, other, lo, hi in ((0, y0, y1, *sorted((x0, x1))), (1, x0, x1, *sorted((y0, y1)))):
                        if abs(level - other) <= 0.1 and hi - lo > 0.3:
                            yield tint, k, level, lo, hi


def _runs_by_axis(segs) -> dict[int, list[tuple[float, float, float]]]:
    out: dict[int, list[tuple[float, float, float]]] = {0: [], 1: []}
    for s in segs:
        _w, k, level, lo, hi = s[:5]
        out[k].append((level, lo, hi))
    return out


def _covered(spans: Iterable[tuple[float, float]], a: float, b: float) -> float:
    total, at = 0.0, a
    for lo, hi in sorted(spans):
        lo, hi = max(lo, at), min(hi, b)
        if hi > lo:
            total, at = total + hi - lo, hi
    return total / (b - a)


def coloured_boxes_over_walls(drawings: Sequence[Mapping[str, Any]], segs, words: Sequence[Sequence[Any]], *, mm_per_pt: float) -> list[dict[str, Any]]:
    """A box in a colour of its own whose long sides take in both faces of a wall that runs on through it, with a window's or slider's tag beside it."""
    pt, faces = 1.0 / mm_per_pt, _runs_by_axis(segs)
    tags = [(str(w[4]).strip().upper().replace(" ", ""), (float(w[0]) + float(w[2])) / 2, (float(w[1]) + float(w[3])) / 2) for w in words]
    tags = [t for t in dict.fromkeys(tags) if _WINDOW_RE.fullmatch(t[0]) or _SLIDER_RE.fullmatch(t[0])]
    if not tags:
        return []
    alike: dict[tuple, list[tuple[float, float, float]]] = defaultdict(list)
    for tint, k, level, lo, hi in _straight(drawings):
        if WIDTH_MM[0] * pt <= hi - lo <= WIDTH_MM[1] * pt:
            alike[(tint, k, round(lo), round(hi))].append((level, lo, hi))
    found = []
    for (_tint, k, _a, _b), sides in alike.items():
        sides = sorted(set(sides))
        for (m, p, q), (n, _p, _q) in zip(sides, sides[1:]):
            if not WALL_MM[0] * pt <= n - m <= WALL_MM[1] * pt:
                continue
            inside: dict[float, list[tuple[float, float]]] = defaultdict(list)
            for level, lo, hi in faces[k]:
                if m - 0.2 <= level <= n + 0.2:
                    inside[round(level, 1)].append((lo, hi))
            walls = sorted(level for level, spans in inside.items() if _covered(spans, p, q) >= 0.9)
            if len(walls) < 2 or not WALL_MM[0] * pt <= walls[-1] - walls[0]:
                continue
            near = []
            for text, x, y in tags:
                here, off = (x, y) if k == 0 else (y, x)
                away = max(m - off, off - n, 0.0)
                if p <= here <= q and away <= TAG_OFF_MM * pt:
                    near.append((away, text))
            if near:
                found.append((min(near), k, p, q, walls[0], walls[-1]))
    out, used = [], set()
    for (_away, text), k, p, q, m, n in sorted(found):
        if text in used:
            continue
        row = _row(k, p, q, m, n, mm_per_pt=mm_per_pt, glazing_line_count=0, gap_kind="glazed", label=text, tag_bound=True, named_by=text, width_mm=round((q - p) * mm_per_pt, 1),
                   opening_category="window" if _WINDOW_RE.fullmatch(text) else "sliding_door", evidence_basis="tagged_box_in_its_own_colour_over_the_wall")
        if not _overlaps(row["bounds_pdf_pts"], [o["bounds_pdf_pts"] for o in out]):
            used.add(text)
            out.append(row)
    return out


def cavity_doors_half_open(segs, _words: Any = (), *, mm_per_pt: float) -> list[dict[str, Any]]:
    """A door leaf half out of its pocket: the pocket's end is drawn across the leaf, and the jamb it shuts against stands the leaf's own length away."""
    pt, runs = 1.0 / mm_per_pt, _runs_by_axis(segs)
    out: list[dict[str, Any]] = []
    for k in (0, 1):
        across = [s for s in runs[1 - k] if WALL_MM[0] * pt <= s[2] - s[1] <= WALL_MM[1] * pt]
        same: dict[tuple[int, int], list[tuple[float, float, float]]] = defaultdict(list)
        for s in runs[k]:
            if LEAF_MM[0] * pt <= s[2] - s[1] <= LEAF_MM[1] * pt:
                same[(round(s[1]), round(s[2]))].append(s)
        for sides in same.values():
            sides = sorted(set(sides))
            for (l1, a, b), (l2, _a, _b) in zip(sides, sides[1:]):
                if not LEAF_THICK_MM[0] * pt <= l2 - l1 <= LEAF_THICK_MM[1] * pt:
                    continue
                jambs = [j for j in across if j[1] < l1 and j[2] > l2]
                length = b - a
                best = None
                for lip, lo, hi in jambs:
                    if not a + 0.2 * length <= lip <= b - 0.2 * length:
                        continue
                    for way in (-1.0, 1.0):                       # the side the leaf has come out on
                        shut = min((j[0] for j in jambs if abs((j[0] - lip) * way - length) <= LEAF_OFF_MM * pt), key=lambda v: abs(abs(v - lip) - length), default=None)
                        if shut is None:
                            continue
                        into = sorted((lip, lip - way * 0.9 * length))
                        beside: dict[float, list[tuple[float, float]]] = defaultdict(list)
                        for level, g, h in runs[k]:
                            if lo - 0.5 <= level <= hi + 0.5 and not l1 - 0.1 <= level <= l2 + 0.1:
                                beside[round(level, 1)].append((g, h))
                        p, q = sorted((lip, shut))
                        pocket = [v for v, spans in beside.items() if _covered(spans, *into) >= 0.7]
                        below, above = [v for v in pocket if v < l1], [v for v in pocket if v > l2]
                        if not below or not above or any(_covered(spans, p, q) > 0.3 for spans in beside.values()):
                            continue
                        m, n = max(below), min(above)
                        if WALL_MM[0] * pt <= n - m + 0.1:
                            best = (p, q, m, n)
                if best is None:
                    continue
                row = _row(k, *best[:2], *best[2:], mm_per_pt=mm_per_pt, glazing_line_count=0, gap_kind="cavity_slider", label=None, tag_bound=False, named_by=None,
                           opening_category="cavity_slider", evidence_basis="leaf_half_out_of_its_pocket")
                if not _overlaps(row["bounds_pdf_pts"], [o["bounds_pdf_pts"] for o in out]):
                    out.append(row)
    return out



AT_THE_JAMB_MM, GLASS_BESIDE_MM = 15.0, 200.0


def doorways_in_a_glass_frame(segs, arcs, *, mm_per_pt: float, glass: Sequence[Sequence[float]], taken: Sequence[Sequence[float]] = ()) -> list[dict[str, Any]]:
    """The doorway of a door hung in a frame of glass, where both faces of the frame are drawn straight past it.

    A short line crosses the frame at the hinge and another where the shut leaf ends, and only one way of shutting the leaf has both.
    ``glass``: the windows read. One stands in the same frame right beside the door: without it this is a swing against a solid wall."""
    pt, runs = 1.0 / mm_per_pt, _runs_by_axis(segs)
    near = AT_THE_JAMB_MM * pt
    out: list[dict[str, Any]] = []
    for arc in arcs:
        ways = []
        for shut in (arc.start, arc.end):
            k = 0 if abs(shut[0] - arc.centre[0]) >= abs(shut[1] - arc.centre[1]) else 1
            face, (p, q) = float(arc.centre[1 - k]), sorted((float(arc.centre[k]), float(shut[k])))
            if abs(shut[1 - k] - face) > near:
                continue
            at = [[s for s in runs[1 - k] if abs(s[0] - end) <= near and WALL_MM[0] * pt <= s[2] - s[1] <= WALL_MM[1] * pt and min(abs(s[1] - face), abs(s[2] - face)) <= near]
                  for end in (p, q)]
            bands = {(round(a[1], 1), round(a[2], 1)) for a in at[0] for b in at[1] if abs(a[1] - b[1]) <= near and abs(a[2] - b[2]) <= near}
            bands = {(m, n) for m, n in bands if all(_covered([(lo, hi) for level, lo, hi in runs[k] if abs(level - v) <= near], p, q) >= 0.9 for v in (m, n))}
            ways += [(k, p, q, m, n) for m, n in bands if any(
                min(g[3 - k], n) - max(g[1 - k], m) >= 0.5 * (n - m) and min(abs(g[k + 2] - p), abs(g[k] - q)) <= GLASS_BESIDE_MM * pt for g in glass)]
        if len(ways) != 1:
            continue
        k, p, q, m, n = ways[0]
        row = _row(k, p, q, m, n, mm_per_pt=mm_per_pt, glazing_line_count=0, gap_kind="open", label=None, tag_bound=False, named_by=None,
                   opening_category="open_passage", evidence_basis="jambs_across_a_glass_frame_at_both_ends_of_the_shut_leaf")
        if not _overlaps(row["bounds_pdf_pts"], [*taken, *(o["bounds_pdf_pts"] for o in out)]):
            out.append(row)
    return out


__all__ = ["cavity_doors_half_open", "coloured_boxes_over_walls", "doorways_in_a_glass_frame"]
