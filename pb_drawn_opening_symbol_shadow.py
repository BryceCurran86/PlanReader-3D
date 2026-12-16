"""Openings drawn as plan symbols at a printed size, found on the page picture itself (shadow evidence; owner approval of
12 December 2026 for the opening-detector review).

Two drawn conventions, read the same way on any plan whose printed ``1:N`` is proven by its own dimension chains
(``pb_source_chain_bounded_room_shadow.chain_scale``):

* **Door width label** (a lone ``870``, or ``870 CSD``; 500 to 1200 mm; never a figure of a dimension chain). The door
  is the one gap in a drawn wall whose length is the printed width (from the leaf to frame to frame, 0.9 to 1.35 times)
  and whose span holds the label: the label's centre lies along the gap and within one door width of the wall, where the
  plan draws a hinged door's swing or a slider's label. Each jamb is a wall at least 1.5 wall thicknesses long (so a
  markup arrow or a frame block in the doorway is not a jamb), and the wall band is a wall's thickness (0.4 to 1.6 times
  the plan's own wall figure). The door leaf must be drawn: a straight line at least 0.8 of the width, either square to
  the wall from a jamb (hinged) or along the wall at the gap (sliding, cavity sliding).
* **Opening code label** (``2124 CRNR STACK``: ``HHWW`` then a word naming the opening; ``HH`` 18 to 30 and ``WW`` 3 to
  60 hundreds of mm). The opening is a drawn frame: two parallel straight lines along the label, no further apart than
  the thickest wall (300 mm), the same length within 3 pt, holding the label's centre along them, within 1000 mm of it, whose length is
  the coded width (0.85 to 1.15 times), and which stop at a wall or a frame at both ends. A corner stacker has no wall
  at the corner, so the wall-gap rule cannot see it; the frame rule can.

A label with no such symbol, or with two (a tie), abstains with every candidate kept. Wall ink is solid paint (black,
or a strongly coloured fill such as a garage wall), with text blanked, opened by half a wall thickness so hatching and
thin lines are not walls. Evidence only: nothing here sets a height, an area or a customer row.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any, Optional, Sequence

STATUS_RESOLVED = "RESOLVED"
STATUS_ABSTAINED = "ABSTAINED"
DOOR = "door"
CODED = "coded_opening"

_DPI = 300
_DOOR_LABEL = re.compile(r"^\d{3,4}$")
_DOOR_MIN_MM, _DOOR_MAX_MM = 500, 1200
_DOOR_KIND_WORDS = frozenset({"CSD", "SGD", "SLIDER", "SLIDING", "CAVITY"})
_CODE = re.compile(r"^(\d{2})(\d{2})$")
_DOOR_CODE_WORDS = frozenset({"STACK", "STACKER", "CRNR", "CORNER", "SGD", "SLIDER", "SLIDING", "BIFOLD", "STACKING"})
_GARAGE_CODE_WORDS = frozenset({"PANEL", "LIFT", "ROLLER", "SECTIONAL", "GARAGE"})
_WINDOW_CODE_WORDS = frozenset({"SGW", "FG", "AWN", "AWNING", "LOUV", "LOUVRE", "FIXED", "WINDOW", "OBS", "OBSC"})
_PASSAGE_CODE_WORDS = frozenset({"OPENING", "PASSAGE", "CASED", "SQUARE", "SQ", "SQ."})
_CODE_WORDS = _DOOR_CODE_WORDS | _GARAGE_CODE_WORDS | _WINDOW_CODE_WORDS | _PASSAGE_CODE_WORDS
_GAP_MIN, _GAP_MAX = 0.9, 1.35            # gap (leaf to frame to frame) over the printed door width
_JAMB_WALLS = 1.5                         # a jamb runs at least this many wall thicknesses along the wall
_BAND_MIN, _BAND_MAX = 0.4, 1.6           # wall band thickness over the plan's wall figure
_LEAF_SHARE = 0.8                         # drawn leaf at least this share of the printed width
_FRAME_MIN, _FRAME_MAX = 0.85, 1.15       # drawn frame length over the coded width
_FRAME_REACH_MM = 1000.0
_FRAME_END_PT = 3.0                       # the two frame lines end together within this
_FRAME_DEPTH_MM = 300.0                   # the two frame lines are no further apart than the thickest wall


@dataclass(frozen=True)
class DrawnOpening:
    kind: str                              # DOOR or CODED
    label: str
    label_box: tuple[float, float, float, float]
    status: str
    reason: str
    width_mm: float
    height_mm: Optional[float] = None      # only a code label prints one
    axis: Optional[str] = None             # "horizontal" or "vertical" wall or frame
    opening_box: Optional[tuple[float, float, float, float]] = None   # page pt: the gap or the frame run
    leaf: Optional[str] = None             # "hinged" / "sliding" for a door
    candidates: tuple[tuple[float, float, float, float], ...] = field(default_factory=tuple)
    closed_leaf_line_pdf_pts: tuple[tuple[float,float], ...] = ()
    closed_leaf_source_evidence: Optional[dict] = None
    opening_category: Optional[str] = None
    ordered_extension: bool = False


def _centre(box) -> tuple[float, float]:
    return (box[0] + box[2]) / 2.0, (box[1] + box[3]) / 2.0


def _runs(row) -> list[tuple[int, int]]:
    import numpy as np

    d = np.diff(np.concatenate(([0], row.astype(np.int8), [0])))
    return list(zip(np.nonzero(d == 1)[0].tolist(), np.nonzero(d == -1)[0].tolist()))


def page_paint(page, words):
    """``(wall mask, dark line mask, pixels per pt)`` at ``_DPI`` with the words blanked."""
    import numpy as np

    import fitz

    k = _DPI / 72.0
    pix = page.get_pixmap(dpi=_DPI, colorspace=fitz.csRGB, alpha=False)
    rgb = np.frombuffer(pix.samples, dtype=np.uint8).reshape(pix.height, pix.width, 3).astype(np.int16)
    for w in words:
        x0, y0, x1, y1 = (int(round(v * k)) for v in w[:4])
        rgb[max(0, y0 - 1):y1 + 2, max(0, x0 - 1):x1 + 2] = 255
    top, low = rgb.max(-1), rgb.min(-1)
    solid = (top < 100) | (top - low >= 100)
    dark = top < 160
    return solid, dark, k


def _wall_mask(solid, wall_px: float):
    from pb_source_chain_bounded_room_shadow import _square

    size = max(3, int(round(wall_px * 0.5)))
    return _square(_square(solid, size, "all"), size, "any")


def _wall_figure_mm(chains) -> Optional[float]:
    """The plan's wall thickness: the most printed chain figure of 300 mm or less (one value, else none)."""
    from collections import Counter

    counts = Counter(seg.value_mm for chain in chains for seg in chain.segments if 0 < seg.value_mm <= 300.0)
    if not counts:
        return None
    ranked = counts.most_common()
    if len(ranked) > 1 and ranked[0][1] == ranked[1][1]:
        return None
    return float(ranked[0][0])


def _merge_small_jamb_seams(runs: list[tuple[int, int]], max_seam_px: int = 2) -> list[tuple[int, int]]:
    """Bridge 1-2px internal raster seams inside a continuous wall jamb run."""
    if not runs:
        return []
    merged = [runs[0]]
    for a, b in runs[1:]:
        pa, pb = merged[-1]
        if a - pb <= max_seam_px:
            merged[-1] = (pa, b)
        else:
            merged.append((a, b))
    return merged


def _has_corner_wall_return(mask, r: int, start: int, end: int, wall_px: float) -> bool:
    """True when a shorter jamb (>= 0.85 * wall_px) meets a perpendicular wall return."""
    if end - start < 0.85 * wall_px:
        return False
    reach = int(round(wall_px * 2.0))
    r0 = max(0, r - reach)
    r1 = min(mask.shape[0], r + reach + 1)
    c0 = max(0, start)
    c1 = min(mask.shape[1], end)
    if c1 <= c0 or r1 <= r0:
        return False
    perp_span = mask[r0:r1, c0:c1].any(axis=1)
    return any(b - a >= 1.5 * wall_px for a, b in _runs(perp_span))


def _door_gaps(mask, k: float, wall_px: float, label_box, width_px: float, *, allow_corner_jamb: bool = False, allow_label_overlap: bool = False):
    """Every wall gap that can hold this label: ``[(axis, gap box pt)]`` (rows of one gap merged)."""
    cx, cy = (v * k for v in _centre(label_box))
    lx0, ly0, lx1, ly1 = (v * k for v in label_box)
    found = []
    for axis in ("horizontal", "vertical"):
        m = mask if axis == "horizontal" else mask.T
        along, across = (cx, cy) if axis == "horizontal" else (cy, cx)
        l_lo, l_hi = (lx0, lx1) if axis == "horizontal" else (ly0, ly1)
        reach_across = max(width_px, 4.0 * wall_px) if allow_label_overlap else width_px
        lo, hi = int(max(0, across - reach_across)), int(min(m.shape[0], across + reach_across + 1))
        s0, s1 = int(max(0, min(along - 1.6 * width_px, l_lo - width_px))), int(min(m.shape[1], max(along + 1.6 * width_px, l_hi + width_px)))
        rows: list[tuple[int, int, int]] = []
        for r in range(lo, hi):
            if allow_corner_jamb:
                raw_runs = _merge_small_jamb_seams([(a + s0, b + s0) for a, b in _runs(m[r, s0:s1])])
                jambs = [
                    (a, b) for a, b in raw_runs
                    if b - a >= _JAMB_WALLS * wall_px or _has_corner_wall_return(m, r, a, b, wall_px)
                ]
            else:
                jambs = [(a + s0, b + s0) for a, b in _runs(m[r, s0:s1]) if b - a >= _JAMB_WALLS * wall_px]
            for (_a, end), (start, _b) in zip(jambs, jambs[1:]):
                if not (_GAP_MIN * width_px <= start - end <= _GAP_MAX * width_px):
                    continue
                center_in = end - 2 <= along <= start + 2
                overlap_in = allow_label_overlap and (l_lo <= start and l_hi >= end)
                if center_in or overlap_in:
                    rows.append((r, end, start))
        groups: list[list[tuple[int, int, int]]] = []
        for row in sorted(rows):
            for g in groups:
                last = g[-1]
                if row[0] - last[0] <= 2 and abs(row[1] - last[1]) <= 3 * k and abs(row[2] - last[2]) <= 3 * k:
                    g.append(row)
                    break
            else:
                groups.append([row])
        merged: list[list[tuple[int, int, int]]] = []      # bands of one gap split by ink inside the wall (a slider)
        for g in sorted(groups, key=lambda g: g[0][0]):
            last = merged[-1] if merged else None
            if (last and g[0][0] - last[-1][0] <= wall_px and abs(min(x[1] for x in g) - min(x[1] for x in last)) <= 3 * k
                    and abs(max(x[2] for x in g) - max(x[2] for x in last)) <= 3 * k):
                last.extend(g)
            else:
                merged.append(list(g))
        for g in merged:
            r0, r1 = g[0][0], g[-1][0]
            thickness = r1 - r0 + 1
            if not (_BAND_MIN * wall_px <= thickness <= _BAND_MAX * wall_px):
                continue
            if abs((r0 + r1) / 2.0 - across) > width_px:
                continue
            end, start = min(x[1] for x in g), max(x[2] for x in g)
            box = (end / k, r0 / k, start / k, (r1 + 1) / k) if axis == "horizontal" else (r0 / k, end / k, (r1 + 1) / k, start / k)
            found.append((axis, tuple(round(v, 2) for v in box)))
    return found


def _leaf(dark, mask, k: float, axis: str, box, width_px: float) -> Optional[str]:
    """``"hinged"`` (a straight line square to the wall from a jamb), ``"sliding"`` (a straight line along the wall at
    the gap), or None."""
    import numpy as np

    lines = dark & ~mask
    if axis == "vertical":
        lines = lines.T
        x0, y0, x1, y1 = box[1], box[0], box[3], box[2]
    else:
        x0, y0, x1, y1 = box
    a0, a1, b0, b1 = (int(round(v * k)) for v in (x0, x1, y0, y1))
    need = _LEAF_SHARE * width_px
    reach = int(round(width_px * 1.1))
    pad = max(2, int(round(1.5 * k)))
    for jamb in (a0, a1):                    # hinged: a column near a jamb inked for most of the width, either side
        for col in range(max(0, jamb - pad), min(lines.shape[1], jamb + pad + 1)):
            for r0, r1 in ((max(0, b0 - reach), b0 + 1), (b1, min(lines.shape[0], b1 + reach))):
                if any(b - a >= need for a, b in _runs(lines[r0:r1, col])):
                    return "hinged"
    band = int(round((b1 - b0) * 1.0)) + pad
    for row in range(max(0, b0 - band), min(lines.shape[0], b1 + band)):   # sliding: along the wall at the gap
        span = lines[row, max(0, a0 - reach):min(lines.shape[1], a1 + reach)]
        offset = max(0, a0 - reach)
        if any(b - a >= need and (a + offset) <= a1 and (b + offset) >= a0 for a, b in _runs(span)):
            return "sliding"
    return None


def _coded_frames(dark, mask, k: float, wall_px: float, label_box, axis: str, width_px: float, reach_px: float,
                  depth_px: float):
    """Every drawn frame run that can carry this code label: ``[frame box pt]``."""
    lines = dark & ~mask
    m, wall = (lines, mask) if axis == "horizontal" else (lines.T, mask.T)
    cx, cy = (v * k for v in _centre(label_box))
    along, across = (cx, cy) if axis == "horizontal" else (cy, cx)
    lo, hi = int(max(0, across - reach_px)), int(min(m.shape[0], across + reach_px + 1))
    s0, s1 = int(max(0, along - 2.0 * width_px)), int(min(m.shape[1], along + 2.0 * width_px))
    runs_by_row = {}
    for r in range(lo, hi):
        runs_by_row[r] = [(a + s0, b + s0) for a, b in _runs(m[r, s0:s1])
                          if _FRAME_MIN * width_px <= b - a <= _FRAME_MAX * width_px and a + s0 <= along <= b + s0]
    tol = _FRAME_END_PT * k
    found = set()
    for r, runs in runs_by_row.items():
        for a, b in runs:
            for r2 in range(r + 2, min(hi, r + int(round(depth_px)) + 1)):
                if any(abs(a2 - a) <= tol and abs(b2 - b) <= tol for a2, b2 in runs_by_row.get(r2, ())):
                    if _frame_ends_closed(m, wall, a, b, r, r2, wall_px):
                        box = ((a / k, r / k, b / k, (r2 + 1) / k) if axis == "horizontal"
                               else (r / k, a / k, (r2 + 1) / k, b / k))
                        found.add(tuple(round(v, 1) for v in box))
                    break
    merged: list[tuple[float, ...]] = []
    for box in sorted(found):
        if not any(abs(box[i] - other[i]) <= _FRAME_END_PT for other in merged for i in range(4)):
            merged.append(box)
    return merged


def _frame_ends_closed(lines, wall, a: int, b: int, r0: int, r1: int, wall_px: float) -> bool:
    """Both ends of a frame run meet a wall or a frame square to it (a corner)."""
    reach = int(round(wall_px * 1.5))
    for end in (a, b - 1):
        cols = slice(max(0, end - reach), min(lines.shape[1], end + reach + 1))
        rows = slice(max(0, r0 - reach), min(lines.shape[0], r1 + reach + 1))
        if wall[rows, cols].any():
            continue
        col_band = lines[:, max(0, end - 2):end + 3]
        perp = col_band.any(axis=1)
        if any(e - s >= 2 * wall_px and s <= r1 + reach and e >= r0 - reach for s, e in _runs(perp)):
            continue
        return False
    return True


def _closed_leaf_source(dark, mask, k, axis, gap):
    """Reuse the physical opening authority's unique quarter-swing solution.

    The original resolved jamb band supplies the search bounds, not a guessed
    centre line. A unique observed hinge-side face must have both a quarter
    arc and a drawn radial leaf. Sliders and ambiguous arcs remain unresolved.
    """
    from pb_physical_opening_authority import _RasterBandPair, _raster_door_swing_solutions
    from pb_migration_contracts import stable_contract_id
    x0,y0,x1,y1=gap
    a,b,c,d=(x0,y0,x1,y1) if axis=="horizontal" else (y0,x0,y1,x1)
    lo,hi,r0,r1=(int(round(v*k)) for v in (a,c,b,d))
    # gap boxes have an exclusive upper coordinate; the physical swing
    # producer uses inclusive source pixel indices.
    hi-=1;r1-=1
    if hi<=lo or r1<=r0:
        return (),None
    pair=_RasterBandPair((0,0,0,0),(0,0,0,0),lo,hi,r0,r1,
                         r1-r0+1,r1-r0+1,("drawn_source_gap",))
    thin=dark & ~mask
    if axis=="vertical":
        thin=thin.T
    solutions=_raster_door_swing_solutions(thin,pair,dpi=_DPI,
        perpendicular_scale_ratio=1.)
    if len(solutions)!=1:
        return (),None
    sol=solutions[0]
    across=sol.face_y/k
    # The closed leaf runs from the hinge-side jamb to the opposite
    # jamb on that exact original face. It is not the open leaf tip.
    line=((a,across),(c,across)) if axis=="horizontal" else ((across,a),(across,c))
    proof={"axis":axis,"aperture_bbox_pdf_pts":gap,"closed_leaf_line_pdf_pts":line,
           "hinge_end":sol.hinge_end,"hinge_pixel":sol.hinge_x,
           "face_pixel":sol.face_y,"radius_px":sol.radius_px,
           "arc_coverage":sol.arc_coverage,"leaf_coverage":sol.leaf_coverage,
           "raster_dpi":_DPI}
    return line,proof


def _closed_cavity_leaf_source(dark, mask, k, axis, gap, width_px, mm_per_px):
    """A partial cavity-slider leaf with paired rails, visible cap and pocket.

    Resolve the travel centre from the original two panel edges, not from
    the wall centre or a single threshold stroke. Require continuous rail
    evidence into the independently drawn cavity and an unambiguous open
    slot between the rails. An isolated track or double line is insufficient.
    """
    import math
    import numpy as np
    if not math.isfinite(mm_per_px) or mm_per_px<=0:
        return (),None
    if axis=="vertical":
        dark,mask=dark.T,mask.T
    x0,y0,x1,y1=gap
    a,b,c,d=(x0,y0,x1,y1) if axis=="horizontal" else (y0,x0,y1,x1)
    lo,hi,r0,r1=(int(round(v*k)) for v in (a,c,b,d))
    if hi-lo<12 or r1-r0<3:
        return (),None
    span=hi-lo
    if not .9*width_px<=span<=1.35*width_px:
        return (),None
    margin=max(2,int(round(span*.05)))
    extension=max(4,int(round(span*.20)))
    if lo-extension<0 or hi+extension>=dark.shape[1] or r0<0 or r1>=dark.shape[0]:
        return (),None
    # Standardize pocket on the high end. Only a partial leaf whose
    # inner tip is capped and whose two lines continue into the pocket
    # can identify the closed panel travel axis.
    hits=[]
    for reverse in (False,True):
        raw=dark if not reverse else dark[:,::-1]
        wall=mask if not reverse else mask[:,::-1]
        start,end=(lo,hi) if not reverse else (dark.shape[1]-hi,dark.shape[1]-lo)
        thin=raw & ~wall
        rails=[]
        for row in range(r0,r1):
            for aa,bb in _runs(thin[row,start:end+margin]):
                x,z=aa+start,bb+start
                if .25*span<=z-x<=.85*span and abs(z-end)<=margin and x>start+margin:
                    if raw[row,x:end+extension].mean()>=.92:
                        rails.append((row,x,z))
        # Collapse thick strokes, but never merge distinct parallel rails.
        groups=[]
        for rail in rails:
            if groups and rail[0]==groups[-1][-1][0]+1 and abs(rail[1]-groups[-1][-1][1])<=2:
                groups[-1].append(rail)
            else:
                groups.append([rail])
        for i,g in enumerate(groups):
            u=g[-1][0]
            for h in groups[i+1:]:
                v=h[0][0]
                thick=(v-u)*mm_per_px
                if not 20<=thick<=80 or v-u<3:
                    continue
                tip1=round(sum(q[1] for q in g)/len(g));tip2=round(sum(q[1] for q in h)/len(h))
                if abs(tip1-tip2)>2:
                    continue
                tip=min(tip1,tip2)
                if not any(raw[u:v+1,x].mean()>=.70 for x in range(max(start,tip-2),tip+3)):
                    continue
                slot=raw[u+1:v,tip+3:end+extension]
                # A white pocket slot, bounded by the original rail ink,
                # must persist across the frame into the wall.
                if slot.size==0 or slot.mean()>.25:
                    continue
                if raw[max(r0,u-3):u,end+2:end+extension].mean()<.65 or raw[v+1:min(r1,v+4),end+2:end+extension].mean()<.65:
                    continue
                across=(u+v)/2/k
                line=((a,across),(c,across)) if axis=="horizontal" else ((across,a),(across,c))
                proof={"axis":axis,"aperture_bbox_pdf_pts":gap,"closed_leaf_line_pdf_pts":line,
                       "pocket_end":"low" if reverse else "high","leaf_edge_rows_px":(u,v),
                       "exposed_tip_px":dark.shape[1]-1-tip if reverse else tip,
                       "leaf_thickness_mm":thick,"pocket_continuation_px":extension,"raster_dpi":_DPI,
                       "source_kind":"paired_capped_cavity_leaf_and_pocket"}
                hits.append((line,proof))
    return hits[0] if len(hits)==1 else ((),None)


def find_drawn_openings(page, *, words=None, text_dict=None, residential_extensions=False) -> tuple[DrawnOpening, ...]:
    """Every door width label and opening code label on the page, each resolved to its one drawn symbol or abstained."""
    from pb_source_chain_bounded_room_shadow import chain_scale, dimension_chains, word_directions

    words = list(words if words is not None else page.get_text("words"))
    directions = word_directions(text_dict if text_dict is not None else page.get_text("dict"), words)
    n = chain_scale(words, directions)
    if n is None:
        return ()
    pt_per_mm = 72.0 / 25.4 / n
    chains = dimension_chains(words, directions, pt_per_mm)
    wall_mm = _wall_figure_mm(chains)
    if wall_mm is None:
        return ()
    figures = {tuple(round(v, 2) for v in seg.word_box) for chain in chains for seg in chain.segments}
    lines: dict[tuple, list] = {}
    for w in words:
        lines.setdefault((w[5], w[6]), []).append(w)
    door_labels, code_labels = [], []
    for line in lines.values():
        line = sorted(line, key=lambda w: w[7])
        texts = [str(w[4]).upper() for w in line]
        for i, w in enumerate(line):
            t = texts[i]
            rest = set(texts[:i] + texts[i + 1:])
            if (_DOOR_LABEL.match(t) and _DOOR_MIN_MM <= int(t) <= _DOOR_MAX_MM and rest <= _DOOR_KIND_WORDS
                    and tuple(round(v, 2) for v in w[:4]) not in figures):
                door_labels.append((w, " ".join(texts)))
            code = _CODE.match(t)
            if code and rest & (_CODE_WORDS if residential_extensions else _DOOR_CODE_WORDS) and tuple(round(v, 2) for v in w[:4]) not in figures:
                hh, ww = int(code.group(1)), int(code.group(2))
                is_window_code = residential_extensions and bool(rest & _WINDOW_CODE_WORDS)
                min_hh = 3 if is_window_code else 18
                if min_hh <= hh <= 30 and 3 <= ww <= 60:
                    code_labels.append((w, " ".join(texts), line, directions[words.index(w)] if w in words else None))
    if not door_labels and not code_labels:
        return ()
    solid, dark, k = page_paint(page, words)
    wall_px = wall_mm * pt_per_mm * k
    mask = _wall_mask(solid, wall_px)
    out = []
    for w, text in door_labels:
        width_mm = float(int(str(w[4])))
        width_px = width_mm * pt_per_mm * k
        box = tuple(float(v) for v in w[:4])
        gaps = _door_gaps(mask, k, wall_px, box, width_px, allow_corner_jamb=False)
        drawn = [(axis, gap, _leaf(dark, mask, k, axis, gap, width_px)) for axis, gap in gaps]
        drawn = [d for d in drawn if d[2] is not None]
        extension=False
        if not drawn and residential_extensions:
            corner_gaps = _door_gaps(mask, k, wall_px, box, width_px, allow_corner_jamb=True)
            corner_drawn = [(axis, gap, _leaf(dark, mask, k, axis, gap, width_px)) for axis, gap in corner_gaps]
            corner_drawn = [d for d in corner_drawn if d[2] is not None]
            if corner_drawn:
                gaps, drawn = corner_gaps, corner_drawn
                extension=True
        if len(drawn) == 1:
            axis, gap, leaf = drawn[0]
            if leaf=="hinged":
                closed_line,closed_proof=_closed_leaf_source(dark,mask,k,axis,gap)
                cat="hinged_door"
            elif set(text.split()) & {"CSD","CAVITY"}:
                closed_line,closed_proof=_closed_cavity_leaf_source(
                    dark,mask,k,axis,gap,width_px,1/(pt_per_mm*k))
                cat="cavity_slider"
            else:
                closed_line,closed_proof=(),None
                cat="sliding_door"
            out.append(DrawnOpening(DOOR, text, box, STATUS_RESOLVED, "one_drawn_door_gap_of_the_printed_width",
                                    width_mm, axis=axis, opening_box=gap, leaf=leaf, candidates=(gap,),
                                    closed_leaf_line_pdf_pts=closed_line,closed_leaf_source_evidence=closed_proof,
                                    opening_category=cat if residential_extensions else None, ordered_extension=extension))
        else:
            reason = "no_drawn_door_gap_of_the_printed_width" if not drawn else "several_drawn_door_gaps_tie"
            out.append(DrawnOpening(DOOR, text, box, STATUS_ABSTAINED, reason, width_mm,
                                    candidates=tuple(g for _a, g, _l in drawn) or tuple(g for _a, g in gaps)))
    for w, text, line, direction in code_labels:
        code = _CODE.match(str(w[4]))
        height_mm, width_mm = int(code.group(1)) * 100.0, int(code.group(2)) * 100.0
        x0 = min(v[0] for v in line); y0 = min(v[1] for v in line)
        x1 = max(v[2] for v in line); y1 = max(v[3] for v in line)
        label_box = (float(x0), float(y0), float(x1), float(y1))
        axis = "vertical" if direction is not None and abs(direction[1]) > abs(direction[0]) else "horizontal"
        toks = set(text.upper().split())
        if toks & _WINDOW_CODE_WORDS:
            cat = "window"
        elif toks & _GARAGE_CODE_WORDS:
            cat = "garage_door"
        elif toks & _PASSAGE_CODE_WORDS:
            cat = "open_passage"
        elif toks & {"BIFOLD"}:
            cat = "bifold"
        elif (toks & {"CRNR", "CORNER"}) and (toks & {"STACK", "STACKER", "STACKING"}):
            cat = "corner_stacker"
        elif toks & {"STACK", "STACKER", "STACKING"}:
            cat = "stacker"
        else:
            cat = "sliding_door"
        frames = _coded_frames(dark, mask, k, wall_px, label_box, axis, width_mm * pt_per_mm * k,
                               _FRAME_REACH_MM * pt_per_mm * k, _FRAME_DEPTH_MM * pt_per_mm * k)
        # The historical code vocabulary remains the default for signed/publication callers.
        extension=not bool(toks & _DOOR_CODE_WORDS) or not (18 <= int(str(w[4])[:2]) <= 30)
        if residential_extensions and not frames and cat in ("open_passage", "garage_door", "window"):
            # Open passages and some exterior openings (including narrow windows
            # whose multi-word label is wider than the opening itself) are drawn
            # as clean wall gaps without a double-line frame.
            gap_matches = [
                g for ax, g in _door_gaps(
                    mask, k, wall_px, label_box, width_mm * pt_per_mm * k,
                    allow_label_overlap=(cat == "window"),
                )
                if ax == axis
            ]
            if len(gap_matches) == 1:
                frames = gap_matches
                extension=True
        if len(frames) == 1:
            out.append(DrawnOpening(CODED, text, label_box, STATUS_RESOLVED, "one_drawn_frame_of_the_coded_width",
                                    width_mm, height_mm, axis=axis, opening_box=frames[0], candidates=tuple(frames),
                                    opening_category=cat if residential_extensions else None, ordered_extension=extension if residential_extensions else False))
        else:
            reason = "no_drawn_frame_of_the_coded_width" if not frames else "several_drawn_frames_tie"
            out.append(DrawnOpening(CODED, text, label_box, STATUS_ABSTAINED, reason, width_mm, height_mm,
                                    axis=axis, candidates=tuple(frames), opening_category=cat if residential_extensions else None, ordered_extension=extension if residential_extensions else False))
    return tuple(out)


__all__ = ["CODED", "DOOR", "DrawnOpening", "STATUS_ABSTAINED", "STATUS_RESOLVED", "find_drawn_openings", "page_paint"]
