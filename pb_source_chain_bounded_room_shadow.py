"""Rooms sized by the plan's own dimension chains, bounded by drawn walls (shadow, evidence only).

Some plans are drawn as a picture of the linework with the text on top (the walls exist only as pixels), so no vector
wall can be measured. Their printed dimension chains still say how wide each room is. This module reads

* **chains**: printed figures on one text line direction and one row, each centred on its own segment. Consecutive
  figures belong to one chain when their centres stand exactly as far apart as half their two values at the sheet's
  scale (2 % or 0.8 pt). The chain is then placed on the sheet by its own figures, so every segment has a position.
* **the scale**: of the ``1:N`` / ``1 : N`` values printed on the page, the one at which the chains agree; a page
  where none, or more than one, makes at least ``_MIN_LINKS`` links abstains. A title block is not trusted alone.
* **walls**: the page rendered as pixels, text blanked, drawn ink thickened just enough to close a hollow (outline)
  wall, then everything thinner than most of the thinnest wall in the chains removed.
* **a room**: for each room tag (``[RAKED CEILING]``, ``[FLAT CEILING]``, possibly broken over two lines) a clear
  segment of a horizontal chain and one of a vertical chain whose extents hold the tag, each with a wall-thickness
  segment on both sides. The rectangle they span must have drawn wall (within two wall thicknesses) behind at least
  three of its sides, for at least half of each; a fourth side with less wall must carry a printed opening label (a door size such as ``870``, or
  ``PANEL LIFT``, ``STACK``, ``CSD``...) in its band, so it is a doorway and not an open corridor end; every run of a
  side longer than 300 mm with no wall behind it must have such a label across it within 1000 mm (a NICHE label: a recess in a wall that goes on) (else the room goes on
  past the rectangle, as an L-shaped room does); and no wall may cross more than half of its inside. Several rectangles that pass for one tag abstain.

The area is the product of the two printed values: the drawing chooses, the printed figures supply the value. A raked
ceiling also needs one roof pitch: the pitch figure printed over a section's ``Raked ceiling`` note; sections that give
different pitches abstain. No room names, coordinates, pages or expected values are used. Evidence only.
"""
from __future__ import annotations

import math
import re
from dataclasses import dataclass, field, replace
from decimal import Decimal
from typing import Any, Iterable, Optional, Sequence

STATUS_RESOLVED = "RESOLVED"
STATUS_ABSTAINED = "ABSTAINED"

_FIGURE = re.compile(r"^\d{2,5}$")
_SCALE_WORDS = re.compile(r"^1:(\d{1,4})$")
_PITCH = re.compile(r"^(\d{1,2}(?:\.\d{1,2})?)°$|^(\d{1,2}(?:\.\d{1,2})?)�$")
_LINK_TOL = 0.02
_LINK_MIN_PT = 0.8
_MIN_LINKS = 4
_WALL_MAX_MM = 300.0
_ROOM_MIN_MM = 800.0
_SIDE_SHARE = 0.5
_DIVIDER_SHARE = 0.5
_GAP_MAX_MM = 300.0          # a longer run with no wall behind it must be a labelled opening, else the room goes on
_LABEL_REACH_MM = 1000.0
_DPI = 300
CEILING_TAG_PROFILES = {"[RAKED CEILING]": "raked", "[PITCHED CEILING]": "pitched",
                        "[FLAT CEILING]": "flat"}
_TAGS = tuple(CEILING_TAG_PROFILES)
_OPENING_LABEL = re.compile(r"^(\d{3,4}|PANEL|LIFT|STACK|STACKER|CSD|SGD|SLIDER|ROLLER|NICHE)$")

Rect = tuple[float, float, float, float]


@dataclass(frozen=True)
class Segment:
    value_mm: float
    lo: float
    hi: float
    row: float
    word_box: Rect


@dataclass(frozen=True)
class Chain:
    horizontal: bool
    row: float
    segments: tuple[Segment, ...]


@dataclass(frozen=True)
class ChainRoom:
    status: str
    reason: str
    tag: str
    tag_box: Rect
    rect_pdf_pts: Optional[Rect] = None
    width_mm: Optional[float] = None
    depth_mm: Optional[float] = None
    area_m2: Optional[Decimal] = None
    names: tuple[str, ...] = ()
    figure_boxes: tuple[Rect, ...] = ()
    alternatives: tuple[tuple[float, ...], ...] = field(default=())
    wall_pt: Optional[float] = None
    parts: tuple[Rect, ...] = ()        # an L-shaped room: its two printed rectangles (rect_pdf_pts is their bounding box)
    source_area_annotation_boxes: tuple[Rect, ...] = ()


def _inside(room: "ChainRoom", x: float, y: float) -> bool:
    for x0, y0, x1, y1 in room.parts or (room.rect_pdf_pts,):
        if x0 <= x <= x1 and y0 <= y <= y1:
            return True
    return False


def _centre(w) -> tuple[float, float]:
    return (w[0] + w[2]) / 2.0, (w[1] + w[3]) / 2.0


def word_directions(text_dict: dict, words: Sequence[Sequence[Any]]) -> list[Optional[tuple[float, float]]]:
    """The text line direction of each word, found by the line box that holds its centre; ``None`` when not unique."""
    lines = [(tuple(line["bbox"]), tuple(round(v, 3) for v in line["dir"]))
             for block in text_dict.get("blocks", ()) for line in block.get("lines", ())]
    out = []
    for w in words:
        cx, cy = _centre(w)
        dirs = {d for b, d in lines if b[0] - 0.5 <= cx <= b[2] + 0.5 and b[1] - 0.5 <= cy <= b[3] + 0.5}
        out.append(dirs.pop() if len(dirs) == 1 else None)
    return out


def _linked(a: float, b: float, gap_pt: float, pt_per_mm: float) -> bool:
    expected = (a + b) / 2.0 * pt_per_mm
    return abs(gap_pt - expected) <= max(_LINK_MIN_PT, _LINK_TOL * expected)


def dimension_chains(words, directions, pt_per_mm: float) -> list[Chain]:
    """Chains of printed figures, horizontal and vertical, placed on the sheet by their own figures."""
    out: list[Chain] = []
    for horizontal in (True, False):
        figures = [w for w, d in zip(words, directions) if d is not None and _FIGURE.match(str(w[4]))
                   and (abs(d[0]) > 0.9 if horizontal else abs(d[1]) > 0.9)]
        rows: list[tuple[float, list]] = []
        for w in sorted(figures, key=lambda w: (_centre(w)[1] if horizontal else _centre(w)[0])):
            key = _centre(w)[1] if horizontal else _centre(w)[0]
            if rows and abs(rows[-1][0] - key) <= 1.5:
                rows[-1][1].append(w)
            else:
                rows.append((key, [w]))
        for key, members in rows:
            along = (lambda w: _centre(w)[0]) if horizontal else (lambda w: _centre(w)[1])
            members.sort(key=along)
            run = [members[0]]
            for w in [*members[1:], None]:
                if w is not None and _linked(float(run[-1][4]), float(w[4]), along(w) - along(run[-1]), pt_per_mm):
                    run.append(w)
                    continue
                if len(run) >= 2:
                    # place the chain: each figure's centre less half its own length, averaged over the run
                    starts, total = [], 0.0
                    for v in run:
                        starts.append(along(v) - (total + float(v[4]) / 2.0) * pt_per_mm)
                        total += float(v[4])
                    start = sum(starts) / len(starts)
                    segs, pos = [], start
                    for v in run:
                        end = pos + float(v[4]) * pt_per_mm
                        segs.append(Segment(float(v[4]), pos, end, key, tuple(float(c) for c in v[:4])))
                        pos = end
                    out.append(Chain(horizontal, key, tuple(segs)))
                run = [w] if w is not None else []
    return out


def chain_scale(words, directions) -> Optional[int]:
    """The printed ``1:N`` at which the page's figures form chains; ``None`` unless exactly one such N."""
    lines: dict[tuple, list] = {}
    for w in words:
        lines.setdefault((w[5], w[6]), []).append(w)
    printed = set()
    for line in lines.values():
        text = "".join(str(w[4]) for w in sorted(line, key=lambda w: w[7])).replace(" ", "")
        printed.update(int(m) for m in re.findall(r"(?<!\d)1:(\d{1,4})(?!\d)", text))
    working = []
    for n in sorted(printed):
        links = sum(len(c.segments) - 1 for c in dimension_chains(words, directions, 72.0 / 25.4 / n))
        if links >= _MIN_LINKS:
            working.append(n)
    return working[0] if len(working) == 1 else None


def wall_mask(page, words, wall_mm: float, pt_per_mm: float, *, finish_hatch_rect=None):
    """Pixels of drawn walls at ``_DPI``: text blanked, hollow walls closed, ink thinner than a wall removed."""
    import numpy as np

    import fitz

    k = _DPI / 72.0
    pix = page.get_pixmap(dpi=_DPI, colorspace=fitz.csGRAY)
    gray = np.frombuffer(pix.samples, dtype=np.uint8).reshape(pix.height, pix.width).copy()
    for w in words:
        x0, y0, x1, y1 = (int(round(v * k)) for v in w[:4])
        gray[max(0, y0 - 1):y1 + 2, max(0, x0 - 1):x1 + 2] = 255
    wall_px = wall_mm * pt_per_mm * k
    if finish_hatch_rect is not None:
        if not _remove_periodic_light_finish_hatch(gray, k, finish_hatch_rect, wall_px):
            return None, k
    ink = gray < 200
    close = max(3, int(round(wall_px * 1.3)))
    closed = _square(_square(ink, close, "any"), close, "all")
    size = max(3, int(round(wall_px * 0.6)))
    return _square(_square(closed, size, "all"), size, "any"), k


def _remove_periodic_light_finish_hatch(gray, k, rect, wall_px):
    """Remove only narrow repeated light ink inside a corroborated finish region.

    Detect the actual regularly spaced lines before morphology turns them
    into wall-width strokes. Keep all dark ink, every boundary outside the
    candidate rectangle, and any nonperiodic or wide light marks.
    """
    import numpy as np
    x0,y0,x1,y1=(int(round(v*k)) for v in rect)
    margin=max(2,int(round(wall_px)))
    x0=max(0,x0+margin); y0=max(0,y0+margin)
    x1=min(gray.shape[1],x1-margin); y1=min(gray.shape[0],y1-margin)
    if x1-x0<10 or y1-y0<10:
        return False
    sample=gray[y0:y1,x0:x1]
    accepted=[]
    for transpose in (False,True):
        a=sample.T if transpose else sample
        light=(a>=100)&(a<200)
        rows=np.flatnonzero(light.mean(axis=1)>=.45)
        if len(rows)<5:
            continue
        groups=np.split(rows,np.where(np.diff(rows)>1)[0]+1)
        if len(groups)<5 or any(len(g)>max(1,int(wall_px*.35)) for g in groups):
            continue
        centres=np.array([float(g.mean()) for g in groups])
        gaps=np.diff(centres)
        pitch=float(np.median(gaps))
        if pitch<max(3.,wall_px*.8) or np.any(abs(gaps-pitch)>max(1.1,pitch*.12)):
            continue
        accepted.append((transpose,groups))
    if not accepted:
        return False
    for transpose,groups in accepted:
        a=sample.T if transpose else sample
        for g in groups:
            sub=a[g,:]
            sub[(sub>=100)&(sub<200)]=255
            a[g,:]=sub
    return True


def _printed_room_area(words, rect):
    """Unique original area annotation, with an explicit square-metre unit."""
    x0,y0,x1,y1=rect
    lines={}
    for w in words:
        if x0<w[0]<w[2]<x1 and y0<w[1]<w[3]<y1:
            lines.setdefault((w[5],w[6]),[]).append(w)
    values=[]
    for line in lines.values():
        line=sorted(line,key=lambda w:w[7])
        text=" ".join(str(w[4]) for w in line)
        match=re.fullmatch(r"(\d+(?:\.\d+)?)\s*m(?:²|2|�)",text,re.IGNORECASE)
        if match:
            v=Decimal(match.group(1))
            if v>0:
                values.append((v,tuple(w[:4] for w in line)))
    return values[0] if len(values)==1 else None


def _recover_hatched_rectangle(page,words,tags,own_box,chains,cx,cy,wall_mm,pt_per_mm,band,*,allow_terminal_figures=False):
    """An unresolved room may be corroborated by a native printed area.

    The area annotation never supplies dimensions or substitutes for walls.
    Retry only one exact printed dimension pair, retaining the old gap,
    opening and divider requirements on the selectively cleaned source.
    """
    candidates={}
    def figures(horizontal,at):
        if not allow_terminal_figures:
            return _clear_segments(chains,horizontal,at)
        # A dimension chain can break at a robe, opening or text gap.
        # Only the independent printed area and ALL four actual wall
        # bands can corroborate its terminal figure as a room boundary.
        return [s for c in chains if c.horizontal==horizontal for s in c.segments
                if s.lo<=at<=s.hi and s.value_mm>=_ROOM_MIN_MM]
    for w in figures(True,cx):
        for d in figures(False,cy):
            rect=(w.lo,d.lo,w.hi,d.hi)
            if any(b is not own_box and rect[0]<(b[0]+b[2])/2<rect[2]
                   and rect[1]<(b[1]+b[3])/2<rect[3] for _,b in tags):
                continue
            area=Decimal(str(w.value_mm))*Decimal(str(d.value_mm))/Decimal(1_000_000)
            printed=_printed_room_area(words,rect)
            if printed is None or area.quantize(Decimal("0.01"))!=printed[0].quantize(Decimal("0.01")):
                continue
            probe=ChainRoom(STATUS_RESOLVED,"", "",own_box,rect,w.value_mm,d.value_mm,area)
            if len(room_finish_words(words,probe))!=1:
                continue
            candidates.setdefault((w.value_mm,d.value_mm),[]).append((rect,w,d,printed))
    if len(candidates)!=1:
        return None
    variants=next(iter(candidates.values()))
    # Different rails can print the same dimensions. Only one physical
    # rectangle is acceptable; equivalent source placements may differ by
    # representation noise, not a real wall displacement.
    reference=variants[0][0]
    if any(max(abs(a-b) for a,b in zip(reference,v[0]))>.25 for v in variants):
        return None
    rect,w,d,printed=variants[0]
    cleaned,k=wall_mask(page,words,wall_mm,pt_per_mm,finish_hatch_rect=rect)
    if cleaned is None:
        return None
    sides={s:_covered(cleaned,k,rect,s,band) for s in "LRTB"}
    open_sides=[s for s,c in sides.items() if c<_SIDE_SHARE]
    gaps=[g for s in "LRTB" for g in _gaps(cleaned,k,rect,s,band)
          if g[1]-g[0]>_GAP_MAX_MM*pt_per_mm
          and not _labelled_gap(words,rect,s,g,_LABEL_REACH_MM*pt_per_mm)]
    if (len(open_sides)>1 or any(not _doorway(words,rect,s,band) for s in open_sides)
            or gaps or _divided(cleaned,k,rect,wall_mm*pt_per_mm*2)):
        return None
    return rect,w,d,printed


def _window(a, n: int, axis: int, mode: str):
    """Any ("any") or every ("all") pixel of an ``n``-long run along ``axis``; outside the image counts as no ink.

    Dilation windows start ``(n - 1) // 2`` before the pixel and erosion windows ``n // 2`` before it, which is
    ``scipy.ndimage``'s binary closing and opening with an ``n`` x ``n`` square, pixel for pixel.
    """
    import numpy as np

    a = np.moveaxis(a, axis, 0)
    length = a.shape[0]
    sums = np.zeros((length + 1,) + a.shape[1:], dtype=np.int64)
    np.cumsum(a, axis=0, out=sums[1:])
    start = np.arange(length) - ((n - 1) // 2 if mode == "any" else n // 2)
    inked = sums[np.clip(start + n, 0, length)] - sums[np.clip(start, 0, length)]
    return np.moveaxis(inked > 0 if mode == "any" else inked == n, 0, axis)


def _square(a, n: int, mode: str):
    """Dilate ("any") or erode ("all") a mask with an ``n`` x ``n`` square, one axis at a time."""
    return _window(_window(a, n, 0, mode), n, 1, mode)


def _side(mask, k, rect: Rect, side: str, depth_pt: float):
    """Wall ink in the band just outside one side of ``rect``, one flag per pixel along the side."""
    x0, y0, x1, y1 = (v * k for v in rect)
    d = max(2, int(round(depth_pt * k)))
    if side in ("L", "R"):
        xs = (int(x0) - d, int(x0)) if side == "L" else (int(math.ceil(x1)), int(math.ceil(x1)) + d)
        band = mask[int(y0):int(math.ceil(y1)), max(0, xs[0]):xs[1]]
        return band.any(axis=1) if band.size else None
    ys = (int(y0) - d, int(y0)) if side == "T" else (int(math.ceil(y1)), int(math.ceil(y1)) + d)
    band = mask[max(0, ys[0]):ys[1], int(x0):int(math.ceil(x1))]
    return band.any(axis=0) if band.size else None


def _covered(mask, k, rect: Rect, side: str, depth_pt: float) -> float:
    """Share of one side of ``rect`` with wall ink in the band just outside it."""
    flags = _side(mask, k, rect, side, depth_pt)
    return float(flags.mean()) if flags is not None else 0.0


def _gaps(mask, k, rect: Rect, side: str, depth_pt: float) -> list[tuple[float, float]]:
    """Runs along one side with no wall behind them, in pt along the side."""
    flags = _side(mask, k, rect, side, depth_pt)
    if flags is None:
        return []
    start = rect[1] if side in ("L", "R") else rect[0]
    out, run = [], None
    for i, f in enumerate([*flags.tolist(), True]):
        if not f and run is None:
            run = i
        elif f and run is not None:
            out.append((start + run / k, start + i / k))
            run = None
    return out


def _labelled_gap(words, rect: Rect, side: str, gap: tuple[float, float], reach_pt: float) -> bool:
    """A printed opening label stands across ``gap`` within ``reach_pt`` of that side's face."""
    face = {"L": rect[0], "R": rect[2], "T": rect[1], "B": rect[3]}[side]
    for w in words:
        if not _OPENING_LABEL.match(str(w[4]).upper()):
            continue
        cx, cy = _centre(w)
        along, across = (cy, cx) if side in ("L", "R") else (cx, cy)
        if gap[0] <= along <= gap[1] and abs(across - face) <= reach_pt:
            return True
    return False


def _divided(mask, k, rect: Rect, margin_pt: float) -> bool:
    """A wall crossing more than half of the inside of ``rect`` (away from its own sides) divides it."""
    x0, y0, x1, y1 = (int(round(v * k)) for v in rect)
    m = max(2, int(round(margin_pt * k)))
    inside = mask[y0 + m:y1 - m, x0 + m:x1 - m]
    if inside.size == 0:
        return False
    return bool(inside.mean(axis=0).max() > _DIVIDER_SHARE or inside.mean(axis=1).max() > _DIVIDER_SHARE)


def _doorway(words, rect: Rect, side: str, band_pt: float) -> bool:
    """A printed opening label stands in the band of one side of ``rect`` (inside or just outside it)."""
    x0, y0, x1, y1 = rect
    for w in words:
        if not _OPENING_LABEL.match(str(w[4]).upper()):
            continue
        cx, cy = _centre(w)
        if side in ("L", "R"):
            face = x0 if side == "L" else x1
            if abs(cx - face) <= band_pt and y0 <= cy <= y1:
                return True
        else:
            face = y0 if side == "T" else y1
            if abs(cy - face) <= band_pt and x0 <= cx <= x1:
                return True
    return False


def _clear_segments(chains: Sequence[Chain], horizontal: bool, at: float) -> list[Segment]:
    out = []
    for c in chains:
        if c.horizontal != horizontal:
            continue
        for i, s in enumerate(c.segments):
            if (s.lo <= at <= s.hi and s.value_mm >= _ROOM_MIN_MM and 0 < i < len(c.segments) - 1
                    and c.segments[i - 1].value_mm <= _WALL_MAX_MM and c.segments[i + 1].value_mm <= _WALL_MAX_MM):
                out.append(s)
    return out


def _chain_neighbours(chains: Sequence[Chain], seg: Segment):
    """The chain holding ``seg`` and its index there."""
    for c in chains:
        for i, x in enumerate(c.segments):
            if x is seg:
                return c, i
    return None, None


def _all_clear_segments(chains: Sequence[Chain], horizontal: bool) -> list[Segment]:
    return [s for c in chains if c.horizontal == horizontal for i, s in enumerate(c.segments)
            if s.value_mm >= _ROOM_MIN_MM and 0 < i < len(c.segments) - 1
            and c.segments[i - 1].value_mm <= _WALL_MAX_MM and c.segments[i + 1].value_mm <= _WALL_MAX_MM]


def _l_shaped_fits(mask, k, chains, words, tags, own_box, cx, cy, band, pt_per_mm, wall_mm) -> dict:
    """Owner ruling, 13 December 2026: a room drawn as an L is the whole L.

    The room's own printed rectangle (clear chain figures over its tag) plus one bay off one of its sides. The bay's
    width is a clear printed figure on a chain parallel to that side, lying within the side and ending at one of its
    ends; its depth is the wall figure plus the next clear figure after the room's own on the room's own perpendicular
    chain. Every outer edge of the L is wall (or a labelled doorway, at most one open edge, as for a rectangle); the
    join is open; neither part is divided; no other room tag stands in the bay. Returns every L that fits."""
    tol = wall_mm * pt_per_mm
    fits = {}
    for w in _clear_segments(chains, True, cx):
        for d in _clear_segments(chains, False, cy):
            r1 = (w.lo, d.lo, w.hi, d.hi)
            for side in "LRTB":
                across = side in "TB"                     # the bay's width runs along x for a top/bottom bay
                lo, hi = (w.lo, w.hi) if across else (d.lo, d.hi)
                own = d if across else w                  # the figure whose chain gives the bay's depth
                chain, i = _chain_neighbours(chains, own)
                if chain is None:
                    continue
                step = 1 if side in "BR" else -1
                j = i + 2 * step
                if not 0 <= j < len(chain.segments):
                    continue
                gap, deep = chain.segments[i + step], chain.segments[j]
                if gap.value_mm > _WALL_MAX_MM or deep.value_mm < _ROOM_MIN_MM:
                    continue
                for b in _all_clear_segments(chains, across):
                    if not (b.lo >= lo - tol and b.hi <= hi + tol and (abs(b.lo - lo) <= tol or abs(b.hi - hi) <= tol)
                            and b.value_mm < (w if across else d).value_mm - _ROOM_MIN_MM / 2):
                        continue
                    near, far = (own.hi, deep.hi) if step > 0 else (deep.lo, own.lo)
                    bay = (b.lo, near, b.hi, far) if across else (near, b.lo, far, b.hi)
                    inner = {"B": "T", "T": "B", "R": "L", "L": "R"}[side]
                    if _covered(mask, k, bay, inner, band) >= _SIDE_SHARE:
                        continue                          # a wall closes the join: a separate room, not an L
                    rest = ((b.hi, r1[1], r1[2], r1[3]) if abs(b.lo - lo) <= tol else (r1[0], r1[1], b.lo, r1[3])) \
                        if across else ((r1[0], b.hi, r1[2], r1[3]) if abs(b.lo - lo) <= tol else (r1[0], r1[1], r1[2], b.lo))
                    edges = [(r1, s) for s in "LRTB" if s != side] + [(rest, side)] + \
                            [(bay, s) for s in "LRTB" if s != inner]
                    if any(t is not own_box and bay[0] <= (t[0] + t[2]) / 2 <= bay[2] and bay[1] <= (t[1] + t[3]) / 2 <= bay[3]
                           for _tag, t in tags):
                        continue                          # another room's tag stands in the bay
                    open_edges = [(r, s) for r, s in edges if _covered(mask, k, r, s, band) < _SIDE_SHARE]
                    unexplained = [g for r, s in edges for g in _gaps(mask, k, r, s, band)
                                   if g[1] - g[0] > _GAP_MAX_MM * pt_per_mm
                                   and not _labelled_gap(words, r, s, g, _LABEL_REACH_MM * pt_per_mm)]
                    if (len(open_edges) <= 1 and all(_doorway(words, r, s, band) for r, s in open_edges) and not unexplained
                            and not _divided(mask, k, r1, wall_mm * pt_per_mm * 2)
                            and not _divided(mask, k, bay, wall_mm * pt_per_mm * 2)):
                        depth_mm = gap.value_mm + deep.value_mm
                        # Two sets of equal printed sizes can describe different
                        # bays. Only co-located parts are the same candidate.
                        # Keep the actual gap AND deep figures used in the
                        # second part's calculation, not just its width.
                        key = (w.value_mm, d.value_mm, side, b.value_mm, depth_mm, r1, bay)
                        boxes = (w.word_box, d.word_box, b.word_box, gap.word_box, deep.word_box)
                        fits[key] = tuple(sorted(set((*fits.get(key, ()), *boxes))))
    return fits


def room_tags(words) -> list[tuple[str, Rect]]:
    """Room tags: ``[RAKED CEILING]`` / ``[FLAT CEILING]`` on one line, or its two halves stacked one over the other."""
    lines: dict[tuple, list] = {}
    for w in words:
        lines.setdefault((w[5], w[6]), []).append(w)
    texts = []
    for line in lines.values():
        line = sorted(line, key=lambda w: w[7])
        box = (min(w[0] for w in line), min(w[1] for w in line), max(w[2] for w in line), max(w[3] for w in line))
        texts.append((" ".join(str(w[4]) for w in line).upper(), box))
    out = [(t, b) for t, b in texts if t in _TAGS]
    heads = [(t, b) for t, b in texts if t in ("[RAKED", "[PITCHED", "[FLAT")]
    tails = [b for t, b in texts if t == "CEILING]"]
    for t, b in heads:
        below = [c for c in tails if 0 <= c[1] - b[3] <= (b[3] - b[1]) and min(b[2], c[2]) - max(b[0], c[0]) > 0]
        if len(below) == 1:
            c = below[0]
            out.append((f"{t} CEILING]", (min(b[0], c[0]), b[1], max(b[2], c[2]), c[3])))
    return sorted(out, key=lambda tb: (tb[1][1], tb[1][0]))


@dataclass(frozen=True)
class RakedPitchWitness:
    page_index: int
    degrees: float
    note_words: tuple
    pitch_word: tuple


def ceiling_pitch_witnesses(section_pages, *, profile):
    """Retain the actual source note and angle, not merely a numeric pitch.

    Each input is (zero-based source page index, original native words).
    Competing angles over any note, or different angles across notes,
    invalidate the shared pitch. Never use unrelated roof-angle text.
    """
    if profile not in ("raked", "pitched"):
        raise ValueError("explicit sloped ceiling profile required")
    found = []
    for page_index, words in section_pages:
        words = tuple(words)
        lines: dict[tuple, list] = {}
        for w in words:
            lines.setdefault((w[5], w[6]), []).append(w)
        for line in lines.values():
            line = sorted(line, key=lambda w: w[7])
            text = [str(w[4]).upper() for w in line]
            if len(text) < 2 or text[0] != profile.upper() or not text[1].startswith("CEILING"):
                continue
            x0, x1, top = min(w[0] for w in line), max(w[2] for w in line), min(w[1] for w in line)
            over = []
            for w in words:
                m = _PITCH.match(str(w[4]))
                if m and w[3] <= top and min(x1, w[2]) - max(x0, w[0]) > 0:
                    angle = float(m.group(1) or m.group(2))
                    if not math.isfinite(angle) or not 0 < angle < 90:
                        return ()
                    over.append((angle, tuple(w)))
            if len({a for a, _ in over}) > 1:
                return ()
            for angle, word in over:
                found.append(RakedPitchWitness(page_index, angle, tuple(tuple(w) for w in line), word))
    if len({w.degrees for w in found}) != 1:
        return ()
    return tuple(sorted(set(found), key=lambda w: (w.page_index, w.note_words, w.pitch_word)))


def raked_pitch_witnesses(section_pages):
    """Historical raked-only path: never substitute a pitched/roof note."""
    return ceiling_pitch_witnesses(section_pages, profile="raked")


def raked_pitch_degrees(section_pages_words: Iterable[Sequence[Sequence[Any]]]) -> Optional[float]:
    """Compatibility numeric view of the source-owned section witnesses."""
    witnesses = raked_pitch_witnesses(enumerate(section_pages_words))
    return witnesses[0].degrees if witnesses else None


def resolve_chain_bounded_rooms(page, *, words=None, text_dict=None) -> tuple[ChainRoom, ...]:
    """Rooms of the tagged spaces of one plan page. Empty when the page has no tag or no proven scale."""
    words = list(words if words is not None else page.get_text("words"))
    tags = room_tags(words)
    if not tags:
        return ()
    directions = word_directions(text_dict if text_dict is not None else page.get_text("dict"), words)
    scale = chain_scale(words, directions)
    if scale is None:
        return tuple(ChainRoom(STATUS_ABSTAINED, "no_single_scale_makes_the_chains", t, b) for t, b in tags)
    pt_per_mm = 72.0 / 25.4 / scale
    chains = dimension_chains(words, directions, pt_per_mm)
    walls = [s.value_mm for c in chains for i, s in enumerate(c.segments) if s.value_mm <= _WALL_MAX_MM
             and any(n.value_mm >= _ROOM_MIN_MM for n in c.segments[max(0, i - 1):i + 2])]
    if not walls:
        return tuple(ChainRoom(STATUS_ABSTAINED, "no_wall_thickness_in_the_chains", t, b) for t, b in tags)
    wall_mm = min(walls)
    mask, k = wall_mask(page, words, wall_mm, pt_per_mm)
    band = 2.0 * wall_mm * pt_per_mm
    out = []
    for tag, box in tags:
        cx, cy = (box[0] + box[2]) / 2.0, (box[1] + box[3]) / 2.0
        fits = {}
        for w in _clear_segments(chains, True, cx):
            for d in _clear_segments(chains, False, cy):
                rect = (w.lo, d.lo, w.hi, d.hi)
                sides = {s: _covered(mask, k, rect, s, band) for s in "LRTB"}
                open_sides = [s for s, c in sides.items() if c < _SIDE_SHARE]
                unexplained = [g for s in "LRTB" for g in _gaps(mask, k, rect, s, band)
                               if g[1] - g[0] > _GAP_MAX_MM * pt_per_mm
                               and not _labelled_gap(words, rect, s, g, _LABEL_REACH_MM * pt_per_mm)]
                if (len(open_sides) <= 1 and all(_doorway(words, rect, s, band) for s in open_sides) and not unexplained
                        and not _divided(mask, k, rect, wall_mm * pt_per_mm * 2)):
                    fits.setdefault((w.value_mm, d.value_mm), (rect, w, d))
        if not fits:
            ls = _l_shaped_fits(mask, k, chains, words, tags, box, cx, cy, band, pt_per_mm, wall_mm)
            if len(ls) > 1:
                out.append(ChainRoom(STATUS_ABSTAINED, "several_chain_l_shapes_fit", tag, box,
                                     alternatives=tuple(sorted((a, b, c, e, *primary, *bay)
                                                               for a, b, _s, c, e, primary, bay in ls))))
                continue
            if not ls:
                recovered=_recover_hatched_rectangle(page,words,tags,box,chains,cx,cy,wall_mm,pt_per_mm,band)
                if recovered is not None:
                    rect,w,d,printed=recovered
                    area=(Decimal(str(w.value_mm))*Decimal(str(d.value_mm))/Decimal(1_000_000)).quantize(Decimal("0.0001"))
                    room=ChainRoom(STATUS_RESOLVED,"printed_chain_rectangle_with_corroborated_finish_hatch_removed",
                        tag,box,rect,w.value_mm,d.value_mm,area,(),
                        (w.word_box,d.word_box),wall_pt=wall_mm*pt_per_mm,
                        source_area_annotation_boxes=printed[1])
                    names=_room_names(words,box,room)
                    out.append(replace(room,names=_exact_numbered_room_name(words,room,names)))
                    continue
                out.append(ChainRoom(STATUS_ABSTAINED, "no_chain_rectangle_is_bounded_by_walls", tag, box))
                continue
            (wv, dv, side, bv, ev, r1, bay), figure_boxes = next(iter(ls.items()))
            bound = (min(r1[0], bay[0]), min(r1[1], bay[1]), max(r1[2], bay[2]), max(r1[3], bay[3]))
            width, depth = (wv, dv + ev) if side in "TB" else (wv + ev, dv)
            area = ((Decimal(str(wv)) * Decimal(str(dv)) + Decimal(str(bv)) * Decimal(str(ev))) / Decimal(1_000_000)
                    ).quantize(Decimal("0.0001"))
            room = ChainRoom(STATUS_RESOLVED, "printed_chain_l_shape_bounded_by_walls", tag, box, bound, width, depth,
                             area, (), figure_boxes, wall_pt=wall_mm * pt_per_mm, parts=(r1, bay))
            out.append(replace(room, names=_room_names(words, box, room)))
            continue
        if len(fits) > 1:
            out.append(ChainRoom(STATUS_ABSTAINED, "several_chain_rectangles_fit", tag, box, alternatives=tuple(sorted(fits))))
            continue
        (wv, dv), (rect, w, d) = next(iter(fits.items()))
        area = (Decimal(str(wv)) * Decimal(str(dv)) / Decimal(1_000_000)).quantize(Decimal("0.0001"))
        room = ChainRoom(STATUS_RESOLVED, "printed_chain_rectangle_bounded_by_walls", tag, box, rect, wv, dv, area,
                         (), (w.word_box, d.word_box), wall_pt=wall_mm * pt_per_mm)
        out.append(replace(room, names=_room_names(words, box, room)))
    return tuple(out)


def resolve_independent_printed_floor_rooms(page,*,words,existing_rooms):
    """Recover floors with an original named room, finish and area annotation.

    No ceiling profile is implied. The ordinary chain geometry, source
    wall/gap checks and selectively cleaned finish hatch all remain required.
    The printed area is independent corroboration, never the issued value.
    """
    from shapely.geometry import box as polygon_box
    lines={}
    for w in words:
        lines.setdefault((w[5],w[6]),[]).append(w)
    records=[]
    for line in lines.values():
        line=sorted(line,key=lambda w:w[7])
        bounds=(min(w[0] for w in line),min(w[1] for w in line),
                max(w[2] for w in line),max(w[3] for w in line))
        records.append((" ".join(str(w[4]).upper() for w in line),bounds))
    # Distinct room-name / finish / area lines, vertically adjacent and
    # aligned. A schedule row or isolated area figure is not a room.
    def above(a,b):
        h=max(a[3]-a[1],b[3]-b[1])
        # Native font bounding boxes can overlap by a fraction of a
        # point although the two original baselines are separate.
        return (a[1]<b[1] and a[3]<b[3] and -.05*h<=b[1]-a[3]<=h and
                min(a[2],b[2])-max(a[0],b[0])>0)
    anchors=[]
    for text,area_box in records:
        if not re.fullmatch(r"\d+(?:\.\d+)?\s*M(?:²|2|�)",text,re.IGNORECASE):
            continue
        finishes=[(f,b) for f,b in records if f in FLOOR_FINISH_WORDS and above(b,area_box)]
        if len(finishes)!=1:
            continue
        finish,finish_box=finishes[0]
        names=[(n,b) for n,b in records if re.fullmatch(r"[A-Z][A-Z'.]+(?:\s+[A-Z0-9]+){0,3}",n)
               and n not in FLOOR_FINISH_WORDS and above(b,finish_box)]
        if len(names)!=1:
            continue
        name,name_box=names[0]
        anchors.append((name,name_box,area_box,finish))
    if not anchors:
        return ()
    directions=word_directions(page.get_text("dict"),words)
    scale=chain_scale(words,directions)
    if scale is None:
        return ()
    pt_per_mm=72.0/25.4/scale
    chains=dimension_chains(words,directions,pt_per_mm)
    walls=[s.value_mm for c in chains for i,s in enumerate(c.segments) if s.value_mm<=_WALL_MAX_MM
           and any(n.value_mm>=_ROOM_MIN_MM for n in c.segments[max(0,i-1):i+2])]
    if not walls:
        return ()
    wall_mm=min(walls)
    tags=room_tags(words)
    occupied=[polygon_box(*part) for room in existing_rooms if room.status==STATUS_RESOLVED
              for part in (room.parts or (room.rect_pdf_pts,))]
    out=[]
    for name,name_box,area_box,finish in anchors:
        cx,cy=(area_box[0]+area_box[2])/2,(area_box[1]+area_box[3])/2
        # Do not take another finish or profile tag's existing room.
        if any(p.covers(polygon_box(*area_box)) for p in occupied):
            continue
        other_tags=tags+[("AREA",b) for n,nb,b,f in anchors if b is not area_box]
        recovered=_recover_hatched_rectangle(page,words,other_tags,area_box,chains,cx,cy,
            wall_mm,pt_per_mm,2*wall_mm*pt_per_mm,allow_terminal_figures=True)
        if recovered is None:
            continue
        rect,w,d,printed=recovered
        shape=polygon_box(*rect)
        if (not shape.contains(polygon_box(*name_box))
                or any(shape.intersection(p).area>1e-9 for p in occupied)):
            continue
        area=(Decimal(str(w.value_mm))*Decimal(str(d.value_mm))/Decimal(1_000_000)).quantize(Decimal("0.0001"))
        room=ChainRoom(STATUS_RESOLVED,"independent_printed_room_area_and_wall_bounded_finish",
            "[FLOOR ONLY]",name_box,rect,w.value_mm,d.value_mm,area,(name,),
            (w.word_box,d.word_box),wall_pt=wall_mm*pt_per_mm,
            source_area_annotation_boxes=printed[1])
        if room_finish_words(words,room)!=(finish,):
            continue
        occupied.append(shape)
        out.append(room)
    return tuple(out)


def _exact_numbered_room_name(words,room,names):
    """Retain an actual numbered room label, not just its first word."""
    if len(names)!=1:
        return names
    lines={}
    for w in words:
        if _inside(room,*_centre(w)):
            lines.setdefault((w[5],w[6]),[]).append(w)
    matches=[]
    for line in lines.values():
        line=sorted(line,key=lambda w:w[7])
        if (len(line)==2 and str(line[0][4]).upper()==names[0]
                and re.fullmatch(r"\d{1,3}[A-Z]?",str(line[1][4]).upper())
                and abs(line[0][1]-line[1][1])<=.25):
            matches.append(" ".join(str(w[4]).upper() for w in line))
    return (matches[0],) if len(matches)==1 else names


def _room_names(words, box: Rect, room: ChainRoom) -> tuple[str, ...]:
    line_height = min(x[3] - x[1] for x in words if box[0] <= _centre(x)[0] <= box[2] and box[1] <= _centre(x)[1] <= box[3])
    return tuple(str(x[4]).upper().rstrip(".") for x in words
                 if _inside(room, *_centre(x))
                 and re.fullmatch(r"[A-Z][A-Z'.]+", str(x[4])) and (x[2] - x[0]) > (x[3] - x[1])
                 and (x[3] - x[1]) >= line_height * 1.4)


FLOOR_FINISH_WORDS = frozenset({"VINYL", "TILES", "TILE", "CONCRETE", "EPOXY", "CARPET", "TIMBER", "LAMINATE"})
_NEIGHBOUR_MAX_M2 = 40.0                             # a fill larger than this has left the room it entered


def _label_words(words) -> list:
    """Floor finish words that stand on a text line of their own (a word inside a note is not a label)."""
    size: dict = {}
    for w in words:
        size[(w[5], w[6])] = size.get((w[5], w[6]), 0) + 1
    return [w for w in words if size[(w[5], w[6])] == 1 and str(w[4]).strip(".,:").upper() in FLOOR_FINISH_WORDS]


def room_finish_words(words, room: ChainRoom) -> tuple[str, ...]:
    """The floor finish labels printed inside the room's rectangle, sorted."""
    return tuple(sorted({str(w[4]).strip(".,:").upper() for w in _label_words(words) if _inside(room, *_centre(w))}))


@dataclass(frozen=True)
class FinishGridWitness:
    pitch_pt: float
    angle_degrees: int
    offsets: tuple[tuple[float, ...], tuple[float, ...]]
    sample_box: Rect


@dataclass(frozen=True)
class FinishGridConflict:
    """Competing original lattices; not equivalent to observing no hatch."""
    witnesses: tuple[FinishGridWitness, ...]


def _finish_grid_witness(page, words, bounds, pt_per_mm, *, anchor=None):
    """Repeated light perpendicular source lines, not a semantic guess from a room name.

    Read only bounded original rasterized ink. Mask native text and dark wall/fixture
    strokes, require at least three evenly spaced lines on each axis, and reject
    competing grids. A witness alone does not establish a material.
    """
    import fitz
    import cv2
    import numpy as np
    if not math.isfinite(pt_per_mm) or pt_per_mm <= 0:
        return None
    clip = fitz.Rect(bounds) & page.rect
    if clip.is_empty or clip.width < 12 or clip.height < 12 or clip.get_area() > 40000:
        return None
    k = 4.0
    pix = page.get_pixmap(matrix=fitz.Matrix(k,k), clip=clip, colorspace=fitz.csGRAY)
    gray = np.frombuffer(pix.samples,np.uint8).reshape(pix.height,pix.width).copy()
    h,w=gray.shape
    bg=cv2.morphologyEx(gray,cv2.MORPH_CLOSE,np.ones((7,7),np.uint8))
    diff=bg.astype(np.int16)-gray
    ink=((gray>=110)&(diff>=9)&(diff<=135)&
         (cv2.dilate((gray<85).astype(np.uint8),np.ones((3,3),np.uint8))==0)).astype(np.uint8)*255
    for word in words:
        a,b,c,d=(round(float(v)*k) for v in word[:4])
        a-=pix.x;c-=pix.x;b-=pix.y;d-=pix.y
        if c>0 and d>0 and a<w and b<h:
            ink[max(0,b-1):min(h,d+2),max(0,a-1):min(w,c+2)]=0
    lines=cv2.HoughLinesP(ink,1,np.pi/180,threshold=12,minLineLength=18,maxLineGap=8)
    if lines is None:
        return None
    min_pitch=max(5.,150*pt_per_mm);max_pitch=min(40.,1200*pt_per_mm)
    def runs(deg):
        theta=math.radians(deg);nx,ny=-math.sin(theta),math.cos(theta)
        groups=[]
        for x1,y1,x2,y2 in lines.reshape(-1,4):
            dx,dy=float(x2-x1),float(y2-y1)
            angle=math.degrees(math.atan2(dy,dx))%180
            if min(abs(angle-deg),180-abs(angle-deg))>2 or math.hypot(dx,dy)/k<7:
                continue
            off=(nx*(x1+x2)+ny*(y1+y2))/(2*k)
            groups.append((off,math.hypot(dx,dy)/k))
        merged=[]
        for off,length in sorted(groups):
            if merged and off-merged[-1][0]<=.85:
                merged[-1][1]=max(merged[-1][1],length)
            else:
                merged.append([off,length])
        out=[]
        for i,(a,_) in enumerate(merged):
            for j in range(i+1,len(merged)):
                b=merged[j][0];pitch=b-a
                if not min_pitch<=pitch<=max_pitch:
                    continue
                tol=max(.8,pitch*.065)
                seq=[(a,merged[i][1]),(b,merged[j][1])]
                for pos,length in merged[j+1:]:
                    n=round((pos-a)/pitch)
                    if n>=2 and abs(pos-(a+n*pitch))<=tol:
                        if n<=round((seq[-1][0]-a)/pitch):
                            continue
                        seq.append((pos,length))
                if len(seq)<3 or not any(abs(y[0]-x[0]-pitch)<=tol for x,y in zip(seq[1:],seq[2:])):
                    continue
                # Long, repeated support, not three tiny disconnected glyph strokes.
                if sum(length for _,length in seq)<max(28.,min(clip.width,clip.height)*.7):
                    continue
                if anchor is not None:
                    ax,ay=anchor;offset=nx*(ax-pix.x/k)+ny*(ay-pix.y/k)
                    if not seq[0][0]-tol<=offset<=seq[-1][0]+tol:
                        continue
                out.append((pitch,tuple(v for v,_ in seq),sum(l for _,l in seq)))
        return out
    winners=[]
    for angle in (0,45):
        for p,a,sa in runs(angle):
            for q,b,sb in runs(angle+90):
                if abs(p-q)<=max(.9,.08*max(p,q)):
                    winners.append((len(a)+len(b),sa+sb,(p+q)/2,angle,a,b))
    if not winners:
        return None
    winners.sort(reverse=True)
    pitch,angle=winners[0][2:4]
    # A materially different lattice with comparable support is ambiguous.
    competing = [other for other in winners[1:] if
                 (other[3]!=angle or abs(other[2]-pitch)>max(1.,pitch*.1))
                 and other[0]>=winners[0][0] and other[1]>=winners[0][1]*.85]

    def witness(candidate):
        _,_,p,deg,x,y = candidate
        return FinishGridWitness(float(p), deg, (tuple(map(float,x)), tuple(map(float,y))), tuple(clip))

    if competing:
        return FinishGridConflict(tuple(dict.fromkeys(witness(candidate) for candidate in (winners[0], *competing))))
    return witness(winners[0])


def room_pattern_finish(page, words, room):
    """Match a room's native drawn grid to a printed finish on the same sheet.

    The large part of an L must match a labelled grid in spacing. Every added
    part must independently display a square grid (rotated or smaller tile sizes
    allowed); missing or competing material evidence abstains. No name lookup.
    """
    if room.status!=STATUS_RESOLVED or not room.rect_pdf_pts or not room.width_mm:
        return None
    pt=(room.rect_pdf_pts[2]-room.rect_pdf_pts[0])/room.width_mm
    parts=sorted(room.parts or (room.rect_pdf_pts,),key=lambda b:(b[2]-b[0])*(b[3]-b[1]),reverse=True)
    witnesses=[]
    has_conflict = False
    for a,b,c,d in parts:
        inset=min(room.wall_pt/2 if room.wall_pt else 1.,1.5)
        witness=_finish_grid_witness(page,words,(a+inset,b+inset,c-inset,d-inset),pt)
        if isinstance(witness, FinishGridConflict):
            witnesses.extend(witness.witnesses)
            has_conflict = True
        elif witness is not None:
            witnesses.append(witness)
    # Inspect all original parts, even if the largest has no grid witness.
    # Partial hatch evidence is a material conflict, not permission to inherit
    # a neighbouring finish. The existing explicit-label and fully proved
    # grid rules remain unchanged; no missing part is filled synthetically.
    if has_conflict:
        return ("", tuple(witnesses), ())
    if not witnesses:
        return None
    if len(witnesses)!=len(parts):
        return ("",tuple(witnesses),())
    primary=witnesses[0]
    matches=[]
    secondary_matches=[]
    ambiguous_references=[]
    labels=_label_words(words)

    def same_period(a, b):
        return abs(a.pitch_pt-b.pitch_pt)<=max(.9,b.pitch_pt*.08)

    for word in labels:
        x,y=_centre(word)
        if _inside(room,x,y):
            continue
        # Bounded neighbourhood centred on the printed mark. A different finish
        # mark anywhere in this sample invalidates the reference.
        radius=min(55.,max(24.,primary.pitch_pt*2.8))
        bounds=(x-radius,y-radius,x+radius,y+radius)
        code=str(word[4]).strip(".,:").upper()
        if any(other is not word and bounds[0]<=_centre(other)[0]<=bounds[2]
               and bounds[1]<=_centre(other)[1]<=bounds[3]
               and str(other[4]).strip(".,:").upper()!=code for other in labels):
            continue
        ref=_finish_grid_witness(page,words,bounds,pt,anchor=(x,y))
        label_box = tuple(float(v) for v in word[:4])
        if isinstance(ref, FinishGridConflict):
            ambiguous_references.extend((code,label_box,candidate) for candidate in ref.witnesses
                                        if any(same_period(candidate, w) for w in witnesses))
        elif ref:
            if same_period(ref, primary):
                matches.append((code,label_box,ref))
            if any(same_period(ref, w) for w in witnesses[1:]):
                secondary_matches.append((code,label_box,ref))
    codes={code for code,_,_ in matches}
    if len(codes)!=1 or len(matches)<2:
        return ("",tuple(witnesses),tuple((*matches,*secondary_matches,*ambiguous_references)))
    code = next(iter(codes))
    # A smaller/rotated bay may share the primary finish, but don't ignore
    # an independently labelled different material compatible with its grid.
    # A competing plausible reference from an ambiguous lattice also vetoes
    # transfer of a material identity.
    if any(other != code for other,_,_ in (*secondary_matches,*ambiguous_references)):
        return ("",tuple(witnesses),tuple((*matches,*secondary_matches,*ambiguous_references)))
    # Two independently located printed marks, not duplicates of one label.
    if not any(math.dist(_centre(a[1]),_centre(b[1]))>2*radius
               for i,a in enumerate(matches) for b in matches[i+1:]):
        return ("",tuple(witnesses),tuple(matches))
    return (code,tuple(witnesses),tuple(matches))


def doorway_neighbour_finish_words(page, words, room: ChainRoom) -> tuple[tuple[str, tuple[str, ...]], ...]:
    """For each labelled doorway of a resolved room: the floor finish labels of the space it opens into.

    The space is the paper reachable from just outside the doorway without crossing the plan's own linework (walls,
    door leaves and swings included; text blanked). A fill larger than ``_NEIGHBOUR_MAX_M2`` has leaked out of the room
    and is reported as ``("leaked", ())``. A doorway is an opening label within ``_LABEL_REACH_MM`` of one face (the
    face it is nearest; a label as near two faces is skipped); a figure of a dimension chain is never a doorway. Evidence only: no measurement and no authority."""
    import numpy as np

    import fitz

    k = _DPI / 72.0
    pix = page.get_pixmap(dpi=_DPI, colorspace=fitz.csGRAY)
    gray = np.frombuffer(pix.samples, dtype=np.uint8).reshape(pix.height, pix.width).copy()
    for w in words:
        a, b, c, d = (int(round(v * k)) for v in w[:4])
        gray[max(0, b - 1):d + 2, max(0, a - 1):c + 2] = 255
    ink = gray < 200
    height, width = ink.shape
    x0, y0, x1, y1 = room.rect_pdf_pts
    pt_per_mm = (x1 - x0) / room.width_mm               # the room's own printed width at its drawn width
    cap = int(_NEIGHBOUR_MAX_M2 * 1e6 * (pt_per_mm * k) ** 2)
    reach = _LABEL_REACH_MM * pt_per_mm
    labels = _label_words(words)
    directions = word_directions(page.get_text("dict"), words)
    figures = {tuple(round(v, 2) for v in seg.word_box) for chain in dimension_chains(words, directions, pt_per_mm)
               for seg in chain.segments}
    out = []
    for w in words:
        label = str(w[4]).upper()
        # A recess can explain a wall gap but never leads to an adjacent room.
        # A zero-prefixed opening code is not a literal printed door width.
        if (label == "NICHE" or (label.isdigit() and label.startswith("0"))
                or not _OPENING_LABEL.fullmatch(label) or tuple(round(v, 2) for v in w[:4]) in figures):
            continue                                      # a figure of a dimension chain is not a door label
        cx, cy = _centre(w)
        near = sorted((abs((cx if side in "LR" else cy) - face), side, face, along)
                      for side, face, along, lo, hi in (("L", x0, cy, y0, y1), ("R", x1, cy, y0, y1),
                                                        ("T", y0, cx, x0, x1), ("B", y1, cx, x0, x1))
                      if lo <= along <= hi)
        if not near or near[0][0] > reach or (len(near) > 1 and near[1][0] == near[0][0]):
            continue                                      # the label stands by one face of this room, or by none
        for _distance, side, face, along in near[:1]:
            lo, hi = (y0, y1) if side in "LR" else (x0, x1)
            outward = -1.0 if side in "LT" else 1.0
            found, closed, seeds = set(), 0, set()
            for shift in (0.0, -0.25, 0.25, -0.5, 0.5):
                at_along = along + shift * reach
                if not lo <= at_along <= hi:
                    continue
                for steps in (3, 5, 8, 12):         # all within the label reach of the face
                    at = face + outward * steps * room.wall_pt
                    px, py = (at, at_along) if side in "LR" else (at_along, at)
                    ix, iy = int(px * k), int(py * k)
                    if 0 <= iy < height and 0 <= ix < width and not ink[iy, ix] and (iy, ix) not in seeds:
                        seeds.add((iy, ix))
                        region = _closed_region(ink, (iy, ix), cap)
                        if region is None:
                            continue                # this seed leaks out; another may not
                        closed += 1
                        seeds.update(zip(*np.nonzero(region)))
                        found.update(str(f[4]).strip(".,:").upper() for f in labels
                                     if region[min(int(_centre(f)[1] * k), height - 1), min(int(_centre(f)[0] * k), width - 1)])
            out.append((side, tuple(sorted(found))) if closed else ("leaked", ()))
    return tuple(out)


def _closed_region(ink, seed, cap: int):
    """The paper reachable from ``seed`` without crossing ink, or ``None`` past ``cap`` pixels."""
    from collections import deque

    import numpy as np

    height, width = ink.shape
    seen = np.zeros_like(ink)
    seen[seed] = True
    queue, count = deque([seed]), 0
    while queue:
        y, x = queue.popleft()
        count += 1
        if count > cap:
            return None
        for ny, nx in ((y + 1, x), (y - 1, x), (y, x + 1), (y, x - 1)):
            if 0 <= ny < height and 0 <= nx < width and not seen[ny, nx] and not ink[ny, nx]:
                seen[ny, nx] = True
                queue.append((ny, nx))
    return seen


def raked_area_m2(plan_area_m2: Decimal, pitch_degrees: float) -> Decimal:
    """The area of a ceiling raked at the roof pitch over a plan area."""
    return (plan_area_m2 / Decimal(str(math.cos(math.radians(pitch_degrees))))).quantize(Decimal("0.001"))
