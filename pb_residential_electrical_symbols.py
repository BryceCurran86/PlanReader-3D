"""Electrical points counted from the symbols drawn on an electrical plan, each looked up in that sheet's own legend.

The legend shows every symbol beside its name. The same lines are drawn again at each point on the plan, turned or mirrored, and all at one
size for a symbol. A symbol is counted only when its lines are found there; the words printed on the sheet are not counted."""
from __future__ import annotations

import math
import re
from typing import Any, Mapping, Sequence

STEP_PT = 0.45                       # points along each line that have to land on the plan's ink
ON_THE_LINE_PT = 0.3
FOUND = 0.93
SCALES = (0.75, 1.35)
SAME_SCALE = 0.03
DARK = 0.6
JOINED_PT = 1.3
SYMBOL_CELL_PT = 130.0
FEWEST_ROWS = 4
TAKEN_ALREADY = 0.5
DETAILED = 12

_LEGEND_RE = re.compile(r"\b(?:LEGEND|SYMBOLS?|KEY)\b")
_MARK_RE = re.compile(r"^(?!LEGEND$|SYMBOL$|KEY$|ITEM$|TYPE$|\d+V)(?=.*[A-Z])[A-Z0-9][A-Z0-9/]{1,4}$")
_HOT_WATER_RE = re.compile(r"\bHOT\s+WATER\b|\bE?HWS\b", re.IGNORECASE)
_STRIP_RE = re.compile(r"\bSTRIP\b", re.IGNORECASE)
_SHEET_RE = re.compile(r"\b(?:ELECTRICAL|LIGHTING|POWER|GPO|SWITCH(?:ES)?)\b")


def _strokes(drawings: Sequence[Mapping[str, Any]]) -> list[tuple[Any, bool, Any, Any]]:
    """(points along it, straight?, start, end) for each line drawn and for the outline of each dark fill."""
    import numpy as np

    out = []
    for d in drawings:
        kind, fill = d.get("type"), d.get("fill")
        if kind == "f" and (fill is None or min(fill) >= DARK) or kind == "s" and d.get("color") is not None and min(d["color"]) > 0.93:
            continue
        for it in d.get("items") or ():
            if it[0] == "l":
                parts = [[tuple(it[1]), tuple(it[2])]]
            elif it[0] == "c":
                parts = [[tuple(p) for p in it[1:5]]]
            else:
                r = it[1]
                c = [(r[0], r[1]), (r[2], r[1]), (r[2], r[3]), (r[0], r[3])] if it[0] == "re" else [tuple(p) for p in (r.ul, r.ur, r.lr, r.ll)]
                parts = [[c[k], c[(k + 1) % 4]] for k in range(4)]
            for p in parts:
                q = np.array([(float(x), float(y)) for x, y in p])
                long = float(np.hypot(*np.diff(q, axis=0).T).sum())
                if long < 0.3:
                    continue
                t = np.linspace(0.0, 1.0, max(2 if len(q) == 2 else 4, int(long / STEP_PT) + 1))[:, None]
                at = q[0] + (q[1] - q[0]) * t if len(q) == 2 else (
                    (1 - t) ** 3 * q[0] + 3 * t * (1 - t) ** 2 * q[1] + 3 * t * t * (1 - t) * q[2] + t ** 3 * q[3])
                out.append((at, len(q) == 2, q[0], q[-1]))
    return out


def _text_lines(words) -> list[tuple[str, float, float, float, float]]:
    """Words that run on from one another on a line."""
    out: list[list[Any]] = []
    for w in sorted((w for w in words if str(w[4]).strip()), key=lambda w: (round((w[1] + w[3]) / 2.0, 0), w[0])):
        high = w[3] - w[1]
        line = next((o for o in reversed(out[-12:]) if abs((o[2] + o[4]) - (w[1] + w[3])) <= 0.8 * high and -0.5 * high <= w[0] - o[3] <= 0.75 * high), None)
        if line is None:
            out.append([str(w[4]), float(w[0]), float(w[1]), float(w[2]), float(w[3])])
        else:
            line[0] += " " + str(w[4])
            line[2], line[3], line[4] = min(line[2], w[1]), float(w[2]), max(line[4], w[3])
    return [tuple(o) for o in out]


def _another_item(above: str, line: str) -> bool:
    """The line names something else of another trade group, close under the item above it: not that item's name carried on."""
    from pb_residential_electrical_legend import group_of

    known = {group_of(above), group_of(line)}
    said = [set(re.findall(r"[A-Z]{3,}", t.upper())) for t in (above, line)]
    return line[:1].isupper() and len(known) == 2 and "other_electrical" not in known and not said[0] & said[1]


def _rows_of(column, starts_another) -> list[list[Any]]:
    rows: list[list[Any]] = []
    for ln in column:                                                         # a name carried on to a second line
        if rows and ln[2] - rows[-1][4] < 0.55 * (ln[4] - ln[2]) and not starts_another(rows[-1][0], ln[0]):
            rows[-1] = [rows[-1][0] + " " + ln[0], rows[-1][1], rows[-1][2], max(rows[-1][3], ln[3]), ln[4]]
        else:
            rows.append(list(ln))
    return rows


def legend_rows(words) -> list[tuple[str, tuple[float, float, float, float]]]:
    """Each item the legend names, with the space beside it where its symbol is drawn."""
    from pb_residential_electrical_legend import group_of

    lines = _text_lines(words)
    text = " ".join(t[0].upper() for t in lines)
    if not _LEGEND_RE.search(text) or not _SHEET_RE.search(text):
        return []
    columns: list[list[Any]] = []
    for ln in sorted(lines, key=lambda t: (t[2], t[1])):
        if len(re.findall(r"[A-Za-z]{2,}", ln[0])) < 1:
            continue
        col = next((c for c in columns if abs(c[0][1] - ln[1]) <= 1.5 and 0.7 <= (ln[4] - ln[2]) / (c[0][4] - c[0][2]) <= 1.4 and ln[2] - c[-1][4] < 60.0), None)
        if col is None:
            columns.append([ln])
        else:
            col.append(ln)
    out = []
    for col in columns:
        rows = _rows_of(col, lambda above, line: False)
        known = [r for r in rows if group_of(r[0]) != "other_electrical" and len(r[0].split()) <= 16]
        if len(known) < FEWEST_ROWS or len(known) < 0.4 * len(rows):
            continue
        rows = _rows_of(col, _another_item)
        x = min(r[1] for r in rows)
        for i, r in enumerate(rows):
            mid = (r[2] + r[4]) / 2.0
            above = (mid + (rows[i - 1][2] + rows[i - 1][4]) / 2.0) / 2.0 if i else mid - 22.0
            below = (mid + (rows[i + 1][2] + rows[i + 1][4]) / 2.0) / 2.0 if i + 1 < len(rows) else mid + 22.0
            before = [t[3] for t in lines if t[3] < x - 25.0 and t[4] > above and t[2] < below and x - t[3] < SYMBOL_CELL_PT and len(re.findall(r"[A-Za-z]{3,}", t[0])) >= 2]
            out.append((" ".join(r[0].split()), (max([x - SYMBOL_CELL_PT, *before]), max(above, mid - 45.0), x - 0.8, min(below, mid + 45.0))))
    return out


def _joined(strokes) -> list[list[Any]]:
    import numpy as np

    groups: list[list[Any]] = []
    for q in strokes:
        near = [g for g in groups if any(np.min(np.hypot(*(q[0][:, None] - o[0][None]).reshape(-1, 2).T)) < JOINED_PT for o in g)]
        groups = [g for g in groups if not any(g is n for n in near)] + [[q] + [o for n in near for o in n]]
    return groups


def _length(strokes) -> int:
    return sum(len(q[0]) for q in strokes)


class _Plan:
    def __init__(self, strokes):
        import numpy as np
        from scipy.spatial import cKDTree

        self.tree = cKDTree(np.vstack([q[0] for q in strokes]))
        self.strokes = strokes
        self.middles = cKDTree(np.array([q[0].mean(0) for q in strokes]))
        self.ends = {}
        for straight in (True, False):
            of = [q for q in strokes if q[1] is straight]
            a, b = np.array([q[2] for q in of]).reshape(-1, 2), np.array([q[3] for q in of]).reshape(-1, 2)
            self.ends[straight] = (a, b, np.hypot(*(b - a).T))

    def places(self, symbol) -> list[dict[str, Any]] | None:
        """Where all of the symbol's lines are drawn on the plan, at the one size most of them share."""
        import numpy as np

        pts = np.vstack([q[0] for q in symbol])
        chord = lambda q: float(np.hypot(*(q[3] - q[2])))
        alike = lambda q: int(((self.ends[q[1]][2] >= SCALES[0] * chord(q)) & (self.ends[q[1]][2] <= SCALES[1] * chord(q))).sum())
        # start from a long straight line of it, the one the plan has fewest of
        among = [q for q in symbol if q[1]] or symbol
        widest = max(chord(q) for q in among)
        anchor = min([q for q in among if chord(q) >= 0.7 * widest], key=lambda q: (alike(q), -chord(q)))
        from_a, to_b, longs = self.ends[anchor[1]]
        long = float(np.hypot(*(anchor[3] - anchor[2])))
        i = np.where((longs >= SCALES[0] * long) & (longs <= SCALES[1] * long))[0]
        if not len(i):
            return []
        start, end = np.r_[from_a[i], to_b[i]], np.r_[to_b[i], from_a[i]]
        s0, turn = start[:, 0] + 1j * start[:, 1], (end - start)[:, 0] + 1j * (end - start)[:, 1]
        found = []
        for mirrored in (1.0, -1.0):
            rel = (pts - anchor[2]) * np.array([1.0, mirrored])
            z = rel[:, 0] + 1j * rel[:, 1]
            u = (anchor[3] - anchor[2]) * np.array([1.0, mirrored])
            r = turn / (u[0] + 1j * u[1])
            pick = np.unique(np.r_[int(np.argmax(abs(z))), np.linspace(0, len(z) - 1, 9).astype(int)])
            w = s0[:, None] + r[:, None] * z[pick][None]
            off, _ = self.tree.query(np.stack([w.real, w.imag], -1), distance_upper_bound=0.4)
            for k in np.where((off < ON_THE_LINE_PT + 0.05).mean(1) >= 0.85)[0]:
                w = s0[k] + r[k] * z
                at = np.stack([w.real, w.imag], -1)
                off, _ = self.tree.query(at, distance_upper_bound=0.4)
                share = float((off < ON_THE_LINE_PT).mean())
                if share >= FOUND:
                    found.append({"at": at.mean(0), "share": share, "points": at, "scale": float(abs(r[k]))})
        found.sort(key=lambda f: -f["share"])
        kept: list[dict[str, Any]] = []
        for f in found:
            if all(float(np.hypot(*(f["at"] - k["at"]))) > 1.5 for k in kept):
                kept.append(f)
        if not kept:
            return []
        size = max((k["scale"] for k in kept), key=lambda v: (sum(abs(k["scale"] / v - 1.0) < SAME_SCALE for k in kept), -abs(v - 1.0)))
        same = sum(abs(k["scale"] / size - 1.0) < SAME_SCALE for k in kept)
        if abs(size - 1.0) > SAME_SCALE and (len(symbol) < DETAILED or abs(size - 1.0) > 0.12 and same < 3):
            return None                                                      # a few lines at some other size are found in any building
        ring = not any(q[1] for q in symbol)
        return [k for k in kept if abs(k["scale"] / size - 1.0) < SAME_SCALE and not (ring and self._holds_more(k["points"]))]

    def _holds_more(self, points) -> bool:
        """Something else is drawn inside it: the symbol of another item that has this one's outline."""
        import numpy as np
        from scipy.spatial import cKDTree

        middle = (points.max(0) + points.min(0)) / 2.0
        reach = float(np.ptp(points, axis=0).max()) / 2.0
        own = cKDTree(points)
        extra = 0.0
        for k in self.middles.query_ball_point(middle, 0.7 * reach):
            q = self.strokes[k][0]
            if float(np.hypot(*(q - middle).T).max()) <= 0.8 * reach:
                extra += float((own.query(q)[0] > 0.45).mean()) * len(q) * STEP_PT
        return extra > max(1.5, 0.5 * reach)


def _tells_itself_apart(symbol) -> bool:
    """Lines enough, and not only a plain box or cross, to be known from the building drawn round it."""
    import numpy as np

    curved = [q for q in symbol if not q[1]]
    if curved:
        return len(symbol) >= 3
    if len(symbol) < 3:
        return False
    ways = [math.degrees(math.atan2(*(q[3] - q[2])[::-1])) % 90.0 for q in symbol]
    askew = [q for q, a in zip(symbol, ways) if min(abs(a - ways[0]), 90.0 - abs(a - ways[0])) > 4.0]
    return len(askew) >= 1 or len(symbol) >= 7 and float(np.ptp([float(np.hypot(*(q[3] - q[2]))) for q in symbol])) > 0.3


def _same_drawing(one, two) -> bool:
    """The two symbols cannot be told from one another by their lines."""
    import numpy as np
    from scipy.spatial import cKDTree

    a, b = (np.vstack([q[0] for q in g]) for g in (one, two))
    a, b = (p - (p.max(0) + p.min(0)) / 2.0 for p in (a, b))
    size = float(np.ptp(a, axis=0).max()) / max(float(np.ptp(b, axis=0).max()), 1e-6)
    if not 0.9 <= size <= 1.1:
        return False
    return min(float((cKDTree(b).query(a)[0] < 0.35).mean()), float((cKDTree(a).query(b)[0] < 0.35).mean())) >= 0.85


def _marks_a_section(points, words) -> bool:
    """A sheet number stands in the middle of it under a letter: the mark of a section or elevation, whose lines a symbol can share."""
    (x0, y0), (x1, y1) = points.min(0), points.max(0)
    within = [w for w in words if x0 - 1.0 <= (w[0] + w[2]) / 2.0 <= x1 + 1.0 and y0 - (y1 - y0) <= (w[1] + w[3]) / 2.0 <= y1 + (y1 - y0)]
    sheet = [w for w in within if re.fullmatch(r"[A-Z]{0,3}[-.]?\d{1,4}[A-Z]?", str(w[4]).strip()) and re.search(r"\d", str(w[4]))]
    letter = [w for w in within if re.fullmatch(r"[A-Z]{1,2}", str(w[4]).strip())]
    return any(abs((a[0] + a[2]) - (b[0] + b[2])) <= (b[2] - b[0]) + (a[2] - a[0]) and 0.5 * (a[3] - a[1]) <= abs((a[1] + a[3]) - (b[1] + b[3])) / 2.0 <= 1.6 * (a[3] - a[1])
               for a in letter for b in sheet)


def symbols_on_the_plan(drawings: Sequence[Mapping[str, Any]], words: Sequence[Sequence[Any]]) -> list[dict[str, Any]]:
    """Each legend item with how many times its symbol is drawn on the plan; ``count`` is None where the symbol cannot be told apart."""
    import numpy as np
    from scipy.spatial import cKDTree

    from pb_residential_electrical_legend import group_of

    rows = legend_rows(words)
    if not rows:
        return []
    strokes = _strokes(drawings)
    boxes = [b for _t, b in rows]
    in_legend = lambda q: any(b[0] - 2.0 <= q[0][:, 0].mean() <= b[2] + 2.0 and b[1] - 1.0 <= q[0][:, 1].mean() <= b[3] + 1.0 for b in boxes)
    plan = [q for q in strokes if not in_legend(q)]
    if not any(q[1] for q in plan):
        return []

    # the same upright or level line in three rows or more is the table's
    repeated: dict[tuple, set[int]] = {}
    span = lambda q: ("level", *sorted((round(float(q[2][0])), round(float(q[3][0]))))) if abs(q[3][1] - q[2][1]) < 0.1 else ("upright", round(float(q[2][0])))
    for q in strokes:
        if q[1] and min(abs(q[3] - q[2])) < 0.1 and max(abs(q[3] - q[2])) >= 12.0:
            for n, b in enumerate(boxes):
                if b[0] <= q[0][:, 0].mean() <= b[2] and b[1] <= q[0][:, 1].mean() <= b[3]:
                    repeated.setdefault(span(q), set()).add(n)

    def rules_the_table(q, b) -> bool:
        """A line of the legend's own table, along the edge of a row or between its columns."""
        if not q[1]:
            return False
        across, down = abs(q[3] - q[2])
        if min(across, down) < 0.1 and max(across, down) >= 12.0 and len(repeated.get(span(q), ())) >= 3:
            return True
        high = b[3] - b[1]
        edge = min(abs(float(q[2][1]) - b[1]), abs(float(q[2][1]) - b[3]))
        return down < 0.1 and (across > 45.0 or across > 9.0 and edge < 0.3 * high) or across < 0.1 and down > 0.7 * high
    look = _Plan(plan)
    items, symbols = [], []
    for n, (name, b) in enumerate(rows):
        inside = [q for q in strokes if q[0][:, 0].min() > b[0] and q[0][:, 0].max() < b[2] and q[0][:, 1].min() > b[1] and q[0][:, 1].max() < b[3]
                  and not rules_the_table(q, b)]
        groups = sorted(_joined(inside), key=_length, reverse=True)
        groups = [g for g in groups if _length(g) >= 0.45 * _length(groups[0])][:3]
        told = [g for g in groups if _tells_itself_apart(g)]
        # a light strip is bought by its length: the pieces it is drawn in are no points
        items.append({"item": name, "count": 0 if told and len(told) == len(groups) and not _STRIP_RE.search(name) else None, "points_pdf_pts": [], "scale": None})
        symbols += [(n, g) for g in told]
    for k, (n, g) in enumerate(symbols):                                   # one drawing for two trades' items: only the letters beside it say which
        for m, h in symbols[k + 1:]:
            if group_of(items[n]["item"]) != group_of(items[m]["item"]) and _same_drawing(g, h):
                items[n]["count"] = items[m]["count"] = None
    taken: list[tuple[Any, Any]] = []
    for n, g in sorted(symbols, key=lambda s: -_length(s[1])):             # a double power point has a single one's lines in it: the fuller symbol first
        places = look.places(g)
        if places is None:
            items[n]["count"] = None
            continue
        for f in places:
            reach = float(np.ptp(f["points"], axis=0).max()) + 2.0
            if _marks_a_section(f["points"], words):
                continue
            if any(float(np.hypot(*(f["at"] - at))) <= reach and float((tree.query(f["points"])[0] < 0.35).mean()) > TAKEN_ALREADY for at, tree in taken):
                continue
            taken.append((f["at"], cKDTree(f["points"])))
            if items[n]["count"] is None:
                continue
            items[n]["count"] += 1
            items[n]["scale"] = round(f["scale"], 3)
            items[n]["points_pdf_pts"].append([round(float(v), 1) for v in f["at"]])
    _count_by_their_letters(items, rows, words)
    return items


def _runs_on(word, words) -> bool:
    """Another word follows or precedes it on its own line, level or turned: it is part of a note."""
    x0, y0, x1, y1 = (float(v) for v in word[:4])
    size = min(x1 - x0, y1 - y0)
    for w in words:
        if tuple(w[:5]) == tuple(word[:5]) or not re.search(r"[A-Za-z]{2}", str(w[4])):
            continue
        a0, b0, a1, b1 = (float(v) for v in w[:4])
        if not 0.7 <= min(a1 - a0, b1 - b0) / max(size, 0.1) <= 1.4:
            continue
        level = min(y1, b1) - max(y0, b0) >= 0.7 * size and max(a0 - x1, x0 - a1) <= 0.6 * size and x1 - x0 >= y1 - y0
        turned = min(x1, a1) - max(x0, a0) >= 0.7 * size and max(b0 - y1, y0 - b1) <= 0.6 * size and y1 - y0 > x1 - x0
        if level or turned:
            return True
    return False


def _count_by_their_letters(items, rows, words) -> None:
    """A symbol its lines cannot tell apart is counted by the letters printed with it (WL, A/C), where the legend prints one such mark.

    Only a mark standing by itself on the plan counts: not one in the legend, nor a word of a note."""
    from pb_residential_electrical_legend import group_of

    marks: dict[str, list[int]] = {}
    for n, (_name, b) in enumerate(rows):
        inside = {str(w[4]).strip().upper() for w in words if b[0] <= w[0] and w[2] <= b[2] and b[1] <= (w[1] + w[3]) / 2.0 <= b[3]}
        if items[n]["count"] is None and len(inside) == 1 and _MARK_RE.match(mark := next(iter(inside))):
            marks.setdefault(mark, []).append(n)
    lines = _text_lines(words)
    named = [next((t for t in lines if name.startswith(" ".join(t[0].split())) and b[1] <= (t[2] + t[4]) / 2.0 <= b[3] and 0.0 <= t[1] - b[2] <= 3.0), None) for name, b in rows]
    x0, y0 = min(b[0] for _n, b in rows), min(b[1] for _n, b in rows)
    x1, y1 = max([b[2] for _n, b in rows] + [t[3] for t in named if t]), max(b[3] for _n, b in rows)
    for mark, of in marks.items():
        if len({group_of(items[n]["item"]) for n in of}) > 1:
            continue
        at = [((w[0] + w[2]) / 2.0, (w[1] + w[3]) / 2.0) for w in words if str(w[4]).strip().upper() == mark and not _runs_on(w, words)]
        at = [p for p in at if not (x0 <= p[0] <= x1 and y0 <= p[1] <= y1)]
        for k, n in enumerate(of):                                         # two kinds of one group under one mark: counted once between them
            items[n].update(count=0 if k else len(at), points_pdf_pts=[] if k else [[round(v, 1) for v in p] for p in at], by_letters=mark)


def points_by_group(items: Sequence[Mapping[str, Any]]) -> dict[str, dict[str, Any]]:
    """The items of each trade group together, as look-alikes in a legend often differ only by a letter printed beside them.

    ``settled`` is False where one of the group's symbols could not be told apart, or none of them was found.
    A mark the legend prints and the plan never does is settled at none."""
    from pb_residential_electrical_legend import group_of

    out: dict[str, dict[str, Any]] = {}
    for it in items:
        if _HOT_WATER_RE.search(it["item"]):
            continue                                                         # listed with the plumbing
        g = out.setdefault(group_of(it["item"]), {"count": 0, "settled": True, "not_told": [], "by_letters": True})
        g["by_letters"] = g["by_letters"] and bool(it.get("by_letters"))
        if it["count"] is None:
            g["settled"] = False
            g["not_told"].append(it["item"])
        else:
            g["count"] += it["count"]
    for g in out.values():
        g["settled"] = g["settled"] and (g["count"] > 0 or g["by_letters"])
    return out


__all__ = ["legend_rows", "points_by_group", "symbols_on_the_plan"]
