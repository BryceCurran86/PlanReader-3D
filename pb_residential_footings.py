"""Pad, pier and strip footings: how many, how big, and the concrete in them.

A size counts only where the set prints it: in a footing schedule, in a note that gives a mark its size, or in the structural legend beside the
symbol drawn at each pier. How many comes from the schedule's own quantity, else from the marks or symbols on the plan. A depth that is not
printed is never made up, so such a footing is counted and has no volume."""
from __future__ import annotations

import math
import re
from collections import Counter
from functools import lru_cache
from typing import Any, Mapping, Optional, Sequence

_HEAD_RE = re.compile(r"\b(?:FOOTING|PAD|PIER|PILE)S?(?:\s+(?:FOOTING|PIER))?S?\s+SCHEDULE\b", re.IGNORECASE)
_ANY_HEAD_RE = re.compile(r"\b(?:SCHEDULE|DETAILS?|NOTES?|SUMMARY|SET\s?OUT|LEGEND)\b", re.IGNORECASE)
_MARK_RE = re.compile(r"^(?:PF|SF|BP|CP|PP|MP|FP|F|P)\d{1,2}[A-Z]?$")
_NOTE_RE = re.compile(r"^((?:PF|SF|BP|CP|PP|MP|FP|F|P)\d{1,2}[A-Z]?)\s*[-\u2013:=]\s*(.*\b(?:PIERS?|PADS?|FOOTINGS?|STUMPS?|PILES?)\b.*)$", re.IGNORECASE)
_COUNT_HEAD_RE = re.compile(r"^(?:QTY|QUANTITY|NO|NO\.?\s?OFF|NUMBER|COUNT)\.?$", re.IGNORECASE)
_KIND_RE = re.compile(r"\b(PIER|PAD|STRIP|STUMP|PILE)S?\b", re.IGNORECASE)
_ROUND = "\u00d8\u00f8\u2300\u2205\u03a6\u03c6"
_X = r"\s*(?:MM)?\s*[xX\u00d7]\s*"
_N = r"(\d{1,2}[ ,]?\d{3}|\d{3})"
_ROUND_RE = re.compile(rf"(?:[{_ROUND}]\s*{_N}|{_N}\s*(?:MM)?\s*(?:[{_ROUND}]|DIA(?:METER|\.)?(?![A-Z])))", re.IGNORECASE)
_DEEP_RE = re.compile(rf"{_N}\s*(?:MM)?\s*(?:MIN\.?\s*)?(?:DEEP|DP\b|D\b)|\bDEPTH\s*(?:OF|[:=])?\s*(?:MIN\.?\s*)?{_N}", re.IGNORECASE)
_THREE_RE = re.compile(rf"(?<![\d.]){_N}\s*(?:MM)?\s*(?:SQ\.?|W(?:IDE)?|L(?:ONG)?)?{_X}{_N}\s*(?:MM)?\s*(?:W(?:IDE)?|L(?:ONG)?)?{_X}{_N}(?!\d)", re.IGNORECASE)
_TWO_RE = re.compile(rf"(?<![\d.]){_N}\s*(?:MM)?\s*(W(?:IDE)?|SQ(?:UARE|\.)?)?{_X}{_N}\s*(?:MM)?\s*(DEEP|DP|D)?\b", re.IGNORECASE)
_PIER_RE = re.compile(r"\b(PIER|STUMP|PILE)S?\b", re.IGNORECASE)
_SHEET_RE = re.compile(r"\b(?:FOOTINGS?|SLAB|PIERS?|FOUNDATION)\b[^\n]{0,24}\b(?:PLAN|LAYOUT)\b", re.IGNORECASE)
MOST_MM, LEAST_MM, MOST_DEEP_MM = 4000.0, 150.0, 12000.0
ROW_PT, ROW_REACH_PT = 4.0, 320.0
SYMBOL_REACH_PT = 60.0


def _mm(text: str) -> float:
    return float(re.sub(r"[ ,]", "", text))


def size_of(says: str) -> Optional[dict[str, Any]]:
    """The shape a footing's size is printed in, in millimetres. ``deep`` is None when no depth is given."""
    text = " ".join(says.split())
    deep = next((_mm(m.group(1) or m.group(2)) for m in _DEEP_RE.finditer(text)), None)
    if m := _ROUND_RE.search(text):
        wide = _mm(m.group(1) or m.group(2))
        if deep is None and (n := re.match(rf"{_X}{_N}(?!\d)", text[m.end():])):
            deep = _mm(n.group(1))
        got = {"shape": "round", "wide": wide, "long": None, "deep": deep}
    elif m := _THREE_RE.search(text):
        got = {"shape": "pad", "wide": _mm(m.group(1)), "long": _mm(m.group(2)), "deep": _mm(m.group(3))}
    elif m := _TWO_RE.search(text):
        one, two, last = _mm(m.group(1)), _mm(m.group(3)), m.group(4)
        if (m.group(2) or "").upper().startswith("SQ"):
            got = {"shape": "pad", "wide": one, "long": one, "deep": two}
        elif re.search(r"\bSTRIP\b", text, re.IGNORECASE) or (m.group(2) or "").upper().startswith("W") and last:
            got = {"shape": "strip", "wide": one, "long": None, "deep": two}
        elif last:                                   # "1200 x 400 DEEP" could be a strip or a square pad
            return None
        else:
            got = {"shape": "pad", "wide": one, "long": two, "deep": deep}
    else:
        return None
    if not LEAST_MM <= got["wide"] <= MOST_MM or got["long"] and not LEAST_MM <= got["long"] <= MOST_MM or got["deep"] and not 100.0 <= got["deep"] <= MOST_DEEP_MM:
        return None
    return got


def volume_of(size: Mapping[str, Any]) -> Optional[float]:
    """Cubic metres in one footing, or None for a strip or a footing with no printed depth."""
    if not size.get("deep") or size["shape"] == "strip":
        return None
    face = math.pi / 4.0 * size["wide"] ** 2 if size["shape"] == "round" else size["wide"] * size["long"]
    return face * size["deep"] / 1e9


def said_as(size: Mapping[str, Any]) -> str:
    face = f"{size['wide']:,.0f} mm round" if size["shape"] == "round" else f"{size['wide']:,.0f} mm wide" if size["shape"] == "strip" else f"{size['wide']:,.0f} x {size['long']:,.0f} mm"
    return face + (f", {size['deep']:,.0f} mm deep" if size.get("deep") else "")


def _schedules(rows: Sequence[tuple[str, tuple[float, ...]]], page: int) -> list[dict[str, Any]]:
    """Each marked row below the heading of a footing schedule."""
    out: list[dict[str, Any]] = []
    for said, head in rows:
        if not _HEAD_RE.search(said) or len(said) > 60:
            continue
        under = [(t, b) for t, b in rows if b[1] > head[1] + 1.0]
        high = head[3] - head[1]
        # the next heading at this table's place ends it
        ends = min((b[1] for t, b in under if _ANY_HEAD_RE.search(t) and len(t) <= 60 and b[0] < head[2] and b[2] > head[0] and b[1] > head[3]), default=math.inf)
        counts = next((b for t, b in under if _COUNT_HEAD_RE.match(t.strip()) and b[1] < min(ends, head[3] + 6.0 * high) and abs(b[0] - head[0]) < ROW_REACH_PT), None)
        for t, b in under:
            first = t.split(" ")[0].strip(".:")
            if not _MARK_RE.match(first) or b[1] >= ends or not head[0] - ROW_REACH_PT <= b[0] <= head[2] + 40.0 or any(r["mark"] == first for r in out):
                continue
            level = (b[1] + b[3]) / 2.0
            row = sorted(((q, c) for q, c in rows if abs((c[1] + c[3]) / 2.0 - level) <= ROW_PT and abs(c[0] - b[0]) <= ROW_REACH_PT), key=lambda r: r[1][0])
            says = " ".join([t[len(first):]] + [q for q, c in row if c[0] > b[2] - 1.0])
            size = size_of(says)
            if size is None:
                continue
            printed = None
            if counts:
                mid = (counts[0] + counts[2]) / 2.0
                near = [q.strip() for q, c in row if re.fullmatch(r"\d{1,3}", q.strip()) and abs((c[0] + c[2]) / 2.0 - mid) <= max(12.0, counts[2] - counts[0])]
                printed = int(near[0]) if len(near) == 1 and int(near[0]) else None
            kind = _KIND_RE.search(f"{said} {says}")
            out.append({"mark": first, "size": size, "count": printed, "basis": "printed" if printed else None, "kind": kind.group(1).lower() if kind else "footing", "page": page})
    return out


def _noted(rows: Sequence[tuple[str, tuple[float, ...]]], page: int) -> list[dict[str, Any]]:
    """Marks given their size in a note, such as "P1 - 450 DIA BORED PIER 1200 DEEP"."""
    out = []
    for t, _b in rows:
        if (m := _NOTE_RE.match(t.strip())) and len(t) <= 120 and (size := size_of(m.group(2))) and size["shape"] != "strip":
            out.append({"mark": m.group(1).upper(), "size": size, "count": None, "basis": None, "kind": _KIND_RE.search(m.group(2)).group(1).lower() if _KIND_RE.search(m.group(2)) else "footing", "page": page})
    return out


def _marks_on(rows: Sequence[tuple[str, tuple[float, ...]]], marks: set[str]) -> Counter[str]:
    """How often each mark stands on its own on a sheet."""
    seen: Counter[str] = Counter()
    for t, _b in rows:
        parts = re.split(r"[ ,/+&()]+", t.strip())
        if len(parts) <= 3 and len(t) <= 20 and not _NOTE_RE.match(t.strip()):
            seen.update(p for p in parts if p in marks)
    return seen


def _legend(rows: Sequence[tuple[str, tuple[float, ...]]]) -> list[tuple[str, tuple[float, float, float, float]]]:
    """Each note of a structural legend, lines under each other read as one, with the space to its left where its symbol is drawn."""
    out: list[tuple[str, tuple[float, float, float, float]]] = []
    for said, head in rows:
        if said.strip(" :").upper() != "LEGEND":
            continue
        high = head[3] - head[1]
        under = sorted((r for r in rows if r[1][1] >= head[3] - 1.0 and abs(r[1][0] - head[0]) <= 160.0 and re.search(r"[A-Za-z]{3}", r[0])), key=lambda r: r[1][1])
        firsts = [round(b[0]) for t, b in under if re.search(r"\b(?:PIERS?|STUMPS?|PILES?)\b", t, re.IGNORECASE)]
        if not firsts:
            continue
        x = Counter(firsts).most_common(1)[0][0]
        column, notes = [r for r in under if abs(r[1][0] - x) <= 2.5], []
        for t, b in column:
            if notes and b[1] - notes[-1][1][3] <= 0.2 * high:
                last = notes[-1]
                notes[-1] = (f"{last[0]} {t}", (min(last[1][0], b[0]), last[1][1], max(last[1][2], b[2]), b[3]))
            else:
                notes.append((t, tuple(b)))
        for t, b in notes:
            left = max([x - SYMBOL_REACH_PT] + [c[2] + 1.0 for _q, c in rows if c[2] < x - 8.0 and c[3] > b[1] and c[1] < b[3]])
            out.append((t, (left, b[1] - 3.0, x - 0.8, b[3] + 3.0)))
    return out


def _paths(drawings: Sequence[Mapping[str, Any]], turn: Any = None) -> list[tuple[list[tuple[float, float]], bool]]:
    """Each dark path as the points along it, and whether it is filled dark."""
    out = []
    for d in drawings:
        fill, pen = d.get("fill"), d.get("color")
        dark_fill = d.get("type") in ("f", "fs") and fill is not None and max(fill) < 0.5
        if not dark_fill and (d.get("type") == "f" or pen is None or min(pen) > 0.9):
            continue
        pts: list[tuple[float, float]] = []
        for it in d.get("items") or ():
            if it[0] == "l":
                new = [(it[1].x, it[1].y), (it[2].x, it[2].y)]
            elif it[0] == "c":
                a, b, c, e = it[1:5]
                new = [tuple((1 - u) ** 3 * p + 3 * (1 - u) ** 2 * u * q + 3 * (1 - u) * u * u * r + u ** 3 * t for p, q, r, t in ((a.x, b.x, c.x, e.x), (a.y, b.y, c.y, e.y))) for u in (0.0, 0.2, 0.4, 0.6, 0.8, 1.0)]
            else:
                pts = []
                break
            pts += new[1:] if pts and math.dist(pts[-1], new[0]) < 0.05 else new
        if len(pts) >= 3:
            if turn is not None:
                pts = [(x * turn.a + y * turn.c + turn.e, x * turn.b + y * turn.d + turn.f) for x, y in pts]
            out.append((pts, dark_fill))
    return out


def _dark_inside(paths: Sequence[tuple[list[tuple[float, float]], bool]], at: tuple[float, float], radius: float) -> float:
    """The share of a ring filled dark."""
    from shapely.geometry import MultiPoint
    from shapely.ops import unary_union

    solid = [MultiPoint(pts).convex_hull for pts, dark in paths if dark and all(math.dist(p, at) <= 1.12 * radius for p in pts)]
    return unary_union(solid).area / (math.pi * radius ** 2) if solid else 0.0


def _rings(paths: Sequence[tuple[list[tuple[float, float]], bool]], radius: float) -> list[tuple[float, float]]:
    """Centres of the circles of this size, drawn whole or in dashes."""
    votes: list[tuple[float, float]] = []
    arcs = []
    for pts, dark in paths:
        if dark:
            continue
        # a whole circle in one path is taken a third at a time
        step = max(2, len(pts) // 3) if math.dist(pts[0], pts[-1]) < 0.3 * radius else len(pts) - 1
        for k in range(0, len(pts) - 1, step):
            arc = pts[k:k + step + 1]
            (ax, ay), (bx, by) = arc[0], arc[-1]
            chord = math.hypot(bx - ax, by - ay)
            if len(arc) < 3 or not 0.25 * radius <= chord <= 1.99 * radius:
                continue
            ux, uy = (bx - ax) / chord, (by - ay) / chord
            off = [(p[0] - ax) * -uy + (p[1] - ay) * ux for p in arc]
            bulge = max(off, key=abs)
            want = radius - math.sqrt(max(0.0, radius ** 2 - chord ** 2 / 4.0))
            if abs(abs(bulge) - want) > 0.3 + 0.1 * want or abs(bulge) < 0.08:
                continue
            away = math.sqrt(max(0.0, radius ** 2 - chord ** 2 / 4.0)) * (-1.0 if bulge > 0 else 1.0)
            votes.append(((ax + bx) / 2.0 - uy * away, (ay + by) / 2.0 + ux * away))
            arcs.append(arc)
    reach = max(0.9, 0.15 * radius)
    left, out = set(range(len(votes))), []
    while left:
        k = max(left, key=lambda i: sum(math.dist(votes[i], votes[j]) <= reach for j in left))
        near = [j for j in left if math.dist(votes[k], votes[j]) <= reach]
        left -= set(near)
        at = (sum(votes[j][0] for j in near) / len(near), sum(votes[j][1] for j in near) / len(near))
        sides = set()
        for j in near:
            for p, q in zip(arcs[j], arcs[j][1:]):
                for u in (0.0, 0.25, 0.5, 0.75, 1.0):
                    x, y = p[0] + u * (q[0] - p[0]) - at[0], p[1] + u * (q[1] - p[1]) - at[1]
                    if abs(math.hypot(x, y) - radius) <= max(0.6, 0.08 * radius):
                        sides.add(int(math.degrees(math.atan2(y, x)) % 360.0 // 15))
        if len(sides) >= 11:                                        # of 24: a door swing is a quarter of one
            out.append(at)
    return out


def piers_by_symbol(page: Any, rows: Sequence[tuple[str, tuple[float, ...]]]) -> list[dict[str, Any]]:
    """Piers counted from the round symbol the structural legend shows for them: a ring as big, as dark inside as the legend's own."""
    if not _SHEET_RE.search(" ".join(t for t, _b in rows)):
        return []
    legend = _legend(rows)
    if not any(_PIER_RE.search(t) for t, _b in legend):
        return []
    from pb_shared_native_vector_inventory import shared_native_drawings

    paths = _paths(shared_native_drawings(page), page.rotation_matrix if page.rotation else None)
    shown = []
    for name, box in legend:
        own = [q for q in paths if all(box[0] <= x <= box[2] and box[1] <= y <= box[3] for x, y in q[0])]
        if not own:
            continue
        xs, ys = [x for q in own for x, _y in q[0]], [y for q in own for _x, y in q[0]]
        wide, high = max(xs) - min(xs), max(ys) - min(ys)
        radius, at = (wide + high) / 4.0, ((max(xs) + min(xs)) / 2.0, (max(ys) + min(ys)) / 2.0)
        if radius < 2.5 or abs(wide - high) > 0.12 * max(wide, high) or not any(math.dist(c, at) < 0.3 * radius for c in _rings(own, radius)):
            continue
        shown.append({"name": name, "radius": radius, "dark": _dark_inside(own, at, radius), "box": box, "count": 0})
    if not any(_PIER_RE.search(s["name"]) for s in shown):
        return []
    for k, one in enumerate(shown):
        for two in shown[k + 1:]:
            if abs(one["radius"] - two["radius"]) <= 0.08 * one["radius"] and abs(one["dark"] - two["dark"]) < 0.06:
                one["same"] = two["same"] = True                    # only what is not ink tells these two apart
    plan = [q for q in paths if not any(b[0] <= q[0][0][0] <= b[2] and b[1] <= q[0][0][1] <= b[3] for _t, b in legend)]
    done: list[tuple[float, float]] = []
    for size in sorted({round(s["radius"], 1) for s in shown}, reverse=True):
        for at in _rings(plan, size):
            if any(math.dist(at, c) < 0.5 * size for c in done):
                continue
            done.append(at)
            dark = _dark_inside(plan, at, size)
            best = min((s for s in shown if abs(s["radius"] - size) <= 0.08 * size), key=lambda s: abs(s["dark"] - dark))
            if abs(best["dark"] - dark) <= max(0.04, 0.3 * best["dark"]):
                best["count"] += 1
    sizes = {_mm(m.group(1) or m.group(2)) for t, _b in rows for m in _ROUND_RE.finditer(t)}
    sizes = {d for d in sizes if 250.0 <= d <= 1200.0}
    out = []
    for s in shown:
        if not s["count"] or s.get("same") or not (kind := _PIER_RE.search(s["name"])):
            continue
        own = _ROUND_RE.search(s["name"])
        wide = _mm(own.group(1) or own.group(2)) if own else next(iter(sizes)) if len(sizes) == 1 else None
        deep = next((_mm(m.group(1) or m.group(2)) for m in _DEEP_RE.finditer(s["name"])), None)
        out.append({"mark": "", "name": s["name"], "size": {"shape": "round", "wide": wide, "long": None, "deep": deep} if wide else None, "count": s["count"], "basis": "symbols",
                    "kind": kind.group(1).lower(), "page": page.number + 1, "least": bool(re.search(r"\bMIN", s["name"], re.IGNORECASE))})
    return out


def _upright(page: Any) -> list[tuple[str, tuple[float, float, float, float]]]:
    """The lines of a sheet where they stand as it is read, whichever way round the file stores it."""
    import fitz

    from pb_residential_structure import _lines

    rows = _lines(page)
    return [(t, tuple(fitz.Rect(b) * page.rotation_matrix)) for t, b in rows] if page.rotation else rows


def footings_said(doc: Any) -> list[dict[str, Any]]:
    """Every footing the set gives a size or a symbol for, once each."""
    from pb_shared_native_vector_inventory import page_text

    found: dict[str, dict[str, Any]] = {}
    drawn: list[dict[str, Any]] = []
    for page in doc:
        text = " ".join((page_text(page, "text") or "").split())
        if not re.search(r"\b(?:FOOTING|PAD|PIER|PILE|STUMP)S?\b", text, re.IGNORECASE):
            continue
        rows = _upright(page)
        for one in _schedules(rows, page.number + 1) + _noted(rows, page.number + 1):
            kept = found.get(one["mark"])
            if kept is None:
                found[one["mark"]] = one
            elif kept["size"] != one["size"]:                       # one mark, two sizes: two buildings, or an old sheet
                kept["size"] = {**kept["size"], "deep": None} if (kept["size"]["shape"], kept["size"]["wide"]) == (one["size"]["shape"], one["size"]["wide"]) and None in (kept["size"]["deep"], one["size"]["deep"]) else None
        if not drawn:                                               # the same plan is often drawn again for another trade
            drawn = piers_by_symbol(page, rows)
    found = {k: v for k, v in found.items() if v["size"]}
    need = {k for k, v in found.items() if v["count"] is None}
    if need:
        most: Counter[str] = Counter()
        for page in doc:                                            # the sheet with most of them is the plan; others show the same ones again
            if any(k in (page_text(page, "text") or "") for k in need):
                for k, n in _marks_on(_upright(page), need).items():
                    most[k] = max(most[k], n)
        for k in need:
            found[k].update(count=most[k] or None, basis="marks" if most[k] else None)
    return sorted(found.values(), key=lambda f: f["mark"]) + ([] if found else drawn)


def add_footing_rows(add: Any, said: Sequence[Mapping[str, Any]], *, outside_lm: Optional[float], estimate: str, measured: str) -> None:
    how = {"printed": "The number printed in the footing schedule", "marks": "One for each mark on the plan", "symbols": "One for each pier symbol on the plan, matched with the legend"}
    whole, parts, short, sure = 0.0, [], [], True
    strips = [f for f in said if f["size"] and f["size"]["shape"] == "strip"]
    for k, f in enumerate(said):
        size = f["size"]
        if size and size["shape"] == "strip":
            if len(strips) == 1 and outside_lm and size["deep"]:
                add("site.footing.strip", "Footings", f"Strip footing, {said_as(size)}", outside_lm, "lm", ("Concreting",), status=estimate, note=f"Round the outside walls only, sized on PDF page {f['page']}. Strips under inside walls are on the engineer's plan")
                whole, sure = whole + outside_lm * size["wide"] * size["deep"] / 1e6, False
                parts.append("strip")
            continue
        if not f["count"]:
            continue
        name = " ".join(q for q in (f["mark"], f["kind"] if f["kind"] != "footing" else "footing") if q)
        add(f"site.footing.{(f['mark'] or f'symbol{k + 1}').lower()}", "Footings", f"{name[:1].upper()}{name[1:]}{', ' + said_as(size) if size else ''}", f["count"], "No.", ("Concreting",),
            status=measured if f["basis"] == "printed" else estimate,
            note=f"{how[f['basis']]} on PDF page {f['page']}" + (f". Legend: {f['name'][:90]}" if f.get("name") else "") + ("" if size and size["deep"] else ". Its depth is not printed, so it has no concrete volume" if size else ". Its size was not read, so it has no concrete volume"))
        one = volume_of(size) if size else None
        if one is None:
            short.append(f["mark"] or "some piers")
            continue
        whole += one * f["count"]
        parts.append(f["mark"] or "piers")
        sure = sure and f["basis"] == "printed"
    if whole:
        least = " Piers are at the least depth printed; the ground may need more." if any(f.get("least") for f in said) else ""
        left = f" Not in it, for want of a printed depth: {', '.join(dict.fromkeys(short))}." if short else ""
        add("site.footing.concrete", "Footings", "Concrete in footings, before waste", round(whole, 3), "m\u00b3", ("Concreting",), status=measured if sure and not short else estimate,
            note=f"Number times printed size for {', '.join(dict.fromkeys(parts))}.{least}{left}")


@lru_cache(maxsize=32)
def footings_listed(path: str, digest: str) -> tuple[dict[str, Any], ...]:
    """The footings of a set with no floor plan to hang them on, as lines to show. ``digest`` keeps a changed file from being shown from memory."""
    import fitz

    out: list[dict[str, Any]] = []

    def add(_key: str, _section: str, item: str, quantity: float, unit: str, _trades: Any, *, status: str, note: str) -> None:
        out.append({"Item": item, "Quantity": round(float(quantity), 2), "Unit": unit, "Status": status, "Where it came from": note})

    with fitz.open(path) as doc:
        add_footing_rows(add, footings_said(doc), outside_lm=None, estimate="Estimate", measured="Measured")
    return tuple(out)


__all__ = ["footings_listed", "size_of", "volume_of", "said_as", "footings_said", "piers_by_symbol", "add_footing_rows"]
