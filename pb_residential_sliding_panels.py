"""Sliding robe doors and stacker doors drawn as panels that pass one another (CL18).

Plans draw these as two or more thin closed panels of one length, each beside the next and overlapping it a little, running
from one side of the opening to the other. Panels alone do not say what they are: a sliding window is drawn much the same.
The name comes from what is printed beside them: a robe, a door tag, or the word itself. Panels with no such word are
returned apart, for the estimator to settle.
"""
from __future__ import annotations

import re
from typing import Any, Mapping, Sequence

PANEL_THICK_MM = (15.0, 60.0)
PANEL_LONG_MM = (350.0, 2600.0)
LAP_MM = (8.0, 320.0)                 # how far one panel passes the next
FRAME_BETWEEN_MM = 110.0              # glass drawn inside a frame: the next glass starts past the two frames, one step to the side
SAME_LENGTH = 0.15
SIDE_BY_SIDE_MM = 30.0
END_TO_JAMB_MM = 90.0
JAMB_MM = (55.0, 400.0)
GLASS_LONG_MM = 700.0
ROBE_REACH_MM = 1000.0
TAG_REACH_MM = 900.0
WORD_REACH_MM = 1700.0                # a note on a leader line stands further off

_ROBE_RE = re.compile(r"^(W[./]?)?ROBES?$|^B\.?I\.?R\.?(/S|S)?$")
_STACKER_RE = re.compile(r"^STACK(ER|ING)?S?$|^SSD$")
_SLIDING_RE = re.compile(r"^SLD$|^SLIDER$|^SLIDING$")
_DOOR_TAG_RE = re.compile(r"^D\s*-?\s*\d{1,3}[A-Z]?$")
_WINDOW_TAG_RE = re.compile(r"^W\s*-?\s*\d{1,3}[A-Z]?$|^SGW$|^SW\d*$")


def _join(spans, gap: float):
    out: list[list[float]] = []
    for lo, hi in sorted(spans):
        if out and lo <= out[-1][1] + gap:
            out[-1][1] = max(out[-1][1], hi)
        else:
            out.append([lo, hi])
    return out


def _panels(segs, mm: float):
    """Closed thin boxes: (axis, level, level, start, end). ``segs`` are (axis, level, lo, hi)."""
    tol = 0.35
    out = []
    for axis in (0, 1):
        levels: list[list] = []
        for ax, level, lo, hi in sorted(segs, key=lambda s: s[1]):
            if ax != axis:
                continue
            if levels and level - levels[-1][0] <= 0.12:
                levels[-1][1].append((lo, hi))
            else:
                levels.append([level, [(lo, hi)]])
        sides = [(level, [s for s in _join(spans, 0.2) if (s[1] - s[0]) * mm >= PANEL_LONG_MM[0]]) for level, spans in levels]
        sides = [s for s in sides if s[1]]
        caps = sorted((level, lo, hi) for ax, level, lo, hi in segs if ax != axis)
        for i, (l1, s1) in enumerate(sides):
            for l2, s2 in sides[i + 1:]:
                if (l2 - l1) * mm > PANEL_THICK_MM[1]:
                    break
                if (l2 - l1) * mm < PANEL_THICK_MM[0]:
                    continue
                for a0, a1 in s1:
                    for b0, b1 in s2:
                        lo, hi = max(a0, b0), min(a1, b1)
                        if (hi - lo) * mm < PANEL_LONG_MM[0]:
                            continue
                        ends = sorted({round(k, 2) for k, c0, c1 in caps if lo - tol <= k <= hi + tol and c0 <= l1 + tol and c1 >= l2 - tol})
                        # the next panel's own end line can cross this one, so a panel may run over a line or two
                        pairs = [(p, q) for n, p in enumerate(ends) for q in ends[n + 1:n + 4]] if len(ends) <= 12 else zip(ends, ends[1:])
                        for p, q in pairs:
                            if PANEL_LONG_MM[0] <= (q - p) * mm <= PANEL_LONG_MM[1]:
                                out.append((axis, l1, l2, p, q))
    return out


def _runs(panels, mm: float):
    """Longest chains of equal panels, each beside the next and lapping past it."""
    def follows(a, b) -> bool:
        long_a, long_b = a[4] - a[3], b[4] - b[3]
        beside = max(b[1] - a[2], a[1] - b[2])             # between the two, negative when they lie over each other
        return (a[0] == b[0] and abs(long_a - long_b) <= SAME_LENGTH * max(long_a, long_b)
                and (LAP_MM[0] <= (a[4] - b[3]) * mm <= min(LAP_MM[1], 0.4 * long_a * mm)
                     or long_a * mm >= GLASS_LONG_MM and 0.0 <= (b[3] - a[4]) * mm <= FRAME_BETWEEN_MM)
                and -0.3 <= beside and beside * mm <= SIDE_BY_SIDE_MM)

    panels = sorted(set(panels), key=lambda r: (r[0], r[3]))
    chains = []
    best: dict[int, list] = {}
    for i in range(len(panels) - 1, -1, -1):
        tails = [best[j] for j in range(i + 1, len(panels)) if follows(panels[i], panels[j])]
        best[i] = [panels[i], *(max(tails, key=len) if tails else [])]
        chains.append(best[i])
    chains = [c for c in chains if len(c) >= 2]
    out: list = []
    for c in sorted(chains, key=lambda c: (-len(c), c[0][3] - c[-1][4])):
        if not any(set(c) & set(k) or _meet(_box(c), _box(k)) for k in out):
            out.append(c)
    return out


def _box(chain):
    axis = chain[0][0]
    lo, hi = chain[0][3], chain[-1][4]
    b0, b1 = min(p[1] for p in chain), max(p[2] for p in chain)
    return (lo, b0, hi, b1) if axis == 0 else (b0, lo, b1, hi)


def _meet(a, b) -> bool:
    return min(a[2], b[2]) - max(a[0], b[0]) > 0.1 and min(a[3], b[3]) - max(a[1], b[1]) > 0.1


def sliding_panel_runs(segs, *, mm_per_pt: float, words: Sequence[Sequence[Any]] = ()) -> dict[str, list[dict[str, Any]]]:
    """``named`` rows ready to be openings, and ``unnamed`` ones with what was drawn but nothing printed to say what it is."""
    named: list[dict[str, Any]] = []
    unnamed: list[dict[str, Any]] = []
    if not mm_per_pt or mm_per_pt <= 0:
        return {"named": named, "unnamed": unnamed}
    mm = mm_per_pt
    for chain in _runs(_panels(segs, mm), mm):
        axis = chain[0][0]
        lo, hi = chain[0][3], chain[-1][4]
        b0, b1 = min(p[1] for p in chain), max(p[2] for p in chain)
        thick = b1 - b0

        def jamb(at: float, out: float):
            """The line across the wall the last panel closes on: the nearest one reaching beyond the panels' own band."""
            near = [(abs(k - at), k, c0, c1) for ax, k, c0, c1 in segs if ax != axis and -0.3 <= (k - at) * out <= END_TO_JAMB_MM / mm
                    and (c1 - c0) * mm >= JAMB_MM[0] and min(c1, b1) - max(c0, b0) >= 0.7 * thick]
            past = [n for n in near if n[2] < b0 - 0.3 or n[3] > b1 + 0.3]
            return min(past) if past else max(near) if near else None          # the frame's own end line is not the wall

        left, right = jamb(lo, -1.0), jamb(hi, 1.0)
        if left is None or right is None:
            continue
        p, q = left[1], right[1]
        spans = [(j[2], j[3]) for j in (left, right) if (j[3] - j[2]) * mm <= JAMB_MM[1]]
        w0, w1 = (min(spans, key=lambda s: s[1] - s[0]) if spans else (b0, b1))
        w0, w1 = min(w0, b0), max(w1, b1)
        box = (p, w0, q, w1) if axis == 0 else (w0, p, w1, q)

        def printed(pattern, reach: float, inside: bool = False):
            hits = []
            for w in words or ():
                text = str(w[4]).strip().strip(".,()").upper()
                if not pattern.match(text):
                    continue
                c = ((float(w[0]) + float(w[2])) / 2, (float(w[1]) + float(w[3])) / 2)
                along, off = c[axis], c[1 - axis]
                side = max(b0 - off, off - b1, 0.0) * mm
                past = max(p - along, along - q, 0.0) * mm
                if side <= reach and past <= (0.0 if inside else reach / 3.0):
                    hits.append((side + past, text))
            return min(hits) if hits else None

        robe = printed(_ROBE_RE, ROBE_REACH_MM, inside=True)
        tag, window = printed(_DOOR_TAG_RE, TAG_REACH_MM), printed(_WINDOW_TAG_RE, TAG_REACH_MM)
        stacker = printed(_STACKER_RE, WORD_REACH_MM)
        sliding = printed(_SLIDING_RE, TAG_REACH_MM)
        row = {
            "axis": "horizontal" if axis == 0 else "vertical", "bounds_pdf_pts": [round(v, 3) for v in box],
            "gap_width_mm": round((q - p) * mm, 1), "wall_thickness_mm": round((w1 - w0) * mm, 1),
            "glazing_line_count": 0, "inner_line_intervals_pdf_pts": [], "gap_kind": "sliding_panels",
            "panel_count": len(chain), "label": tag[1] if tag else None, "tag_bound": tag is not None,
            "evidence_basis": "lapping_panels_between_jambs",
        }
        if robe:
            named.append(dict(row, opening_category="robe_slider", named_by=robe[1]))
        elif window and (tag is None or window[0] < tag[0]):
            continue                                        # a sliding window; the window readers own it
        elif stacker or tag or sliding:
            named.append(dict(row, opening_category="stacker" if len(chain) >= 3 or stacker else "sliding_door",
                              named_by=(stacker or tag or sliding)[1]))
        else:
            unnamed.append(row)
    return {"named": named, "unnamed": unnamed}
