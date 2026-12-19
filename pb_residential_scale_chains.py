"""CL03: the plan's scale checked against its own dimension chains.

Every printed dimension sits over one drawn interval between two ticks or witness lines. The interval is chosen by
position only, never by its length, so printed value / drawn length is independent evidence of the scale.
"""
from __future__ import annotations

import re
from typing import Any, Iterable, Mapping, Sequence

TOLERANCE = 0.005
MIN_CHAINS = 3
MIN_VALUE_MM, MAX_VALUE_MM = 600.0, 40000.0
MIN_LINE_PT = 12.0
_NUMBER = re.compile(r"\d{3,5}|\d{1,2},\d{3}")


def _axis_segments(drawings: Iterable[Mapping[str, Any]]) -> dict[str, list[tuple[float, float, float]]]:
    """Straight lines as (level, from, to): "h" level is y, "v" level is x."""
    out: dict[str, list[tuple[float, float, float]]] = {"h": [], "v": []}
    for path in drawings:
        for item in path.get("items") or ():
            if item[0] != "l":
                continue
            (x0, y0), (x1, y1) = item[1][:2] if isinstance(item[1], tuple) else (item[1].x, item[1].y), \
                item[2][:2] if isinstance(item[2], tuple) else (item[2].x, item[2].y)
            if abs(y0 - y1) <= 0.1 and abs(x0 - x1) > 0.1:
                out["h"].append(((y0 + y1) / 2, min(x0, x1), max(x0, x1)))
            elif abs(x0 - x1) <= 0.1 and abs(y0 - y1) > 0.1:
                out["v"].append(((x0 + x1) / 2, min(y0, y1), max(y0, y1)))
    return out


def _joined(segments: Sequence[tuple[float, float, float]]) -> list[tuple[float, float, float]]:
    """Touching pieces of one drawn line as one line."""
    out: list[list[float]] = []
    for level, lo, hi in sorted((round(a, 1), b, c) for a, b, c in segments):
        if out and abs(out[-1][0] - level) <= 0.1 and lo <= out[-1][2] + 0.3:
            out[-1][2] = max(out[-1][2], hi)
        else:
            out.append([level, lo, hi])
    return [(a, b, c) for a, b, c in out]


def dimension_intervals(tokens: Iterable[tuple[str, tuple[float, float, float, float]]],
                        drawings: Iterable[Mapping[str, Any]]) -> list[dict[str, Any]]:
    """Each printed number with the one drawn interval it is centred on."""
    segments = _axis_segments(drawings)
    lines = {axis: _joined(segments[axis]) for axis in segments}
    found = []
    for text, (x0, y0, x1, y1) in tokens:
        if not _NUMBER.fullmatch(text.strip()):
            continue
        value = float(text.replace(",", ""))
        if not MIN_VALUE_MM <= value <= MAX_VALUE_MM or max(x1 - x0, y1 - y0) < 1.3 * min(x1 - x0, y1 - y0):
            continue
        axis = "h" if x1 - x0 > y1 - y0 else "v"
        centre, level = ((x0 + x1) / 2, (y0 + y1) / 2) if axis == "h" else ((y0 + y1) / 2, (x0 + x1) / 2)
        height = min(x1 - x0, y1 - y0)
        near = sorted((abs(line[0] - level), line) for line in lines[axis]
                      if abs(line[0] - level) <= 1.6 * height and line[1] < centre < line[2] and line[2] - line[1] >= MIN_LINE_PT)
        for _gap, (at, lo, hi) in near[:3]:
            across = lines["v" if axis == "h" else "h"]
            stops = sorted({round(p, 2) for p, a, b in across if a - 0.6 <= at <= b + 0.6 and lo - 1.0 <= p <= hi + 1.0} | {lo, hi})
            left = max((p for p in stops if p < centre - 0.2), default=None)
            right = min((p for p in stops if p > centre + 0.2), default=None)
            if left is None or right is None or right - left < 8.0:
                continue
            if abs((left + right) / 2 - centre) > max(1.5, 0.04 * (right - left)):
                continue   # a number not centred over the interval does not name it
            found.append({"value_mm": value, "axis": axis, "drawn_pt": round(right - left, 3), "level_pt": at,
                          "from_pt": left, "to_pt": right, "mm_per_pt": value / (right - left)})
            break
    return found


def check_scale_against_chains(tokens: Iterable[tuple[str, tuple[float, float, float, float]]],
                               drawings: Iterable[Mapping[str, Any]], mm_per_pt: float) -> dict[str, Any]:
    """Whether at least three drawn chains, across both directions, agree with the scale in use within 0.5%."""
    intervals = dimension_intervals(tokens, drawings)
    result: dict[str, Any] = {"method": "printed_value_over_drawn_tick_interval", "tolerance": TOLERANCE,
                              "minimum_chains": MIN_CHAINS, "intervals_measured": len(intervals)}

    def agreeing(scale: float) -> list[dict[str, Any]]:
        # a printed size is rounded to 5 or 10 mm, so short intervals get that much on top
        return [i for i in intervals if abs(i["drawn_pt"] * scale - i["value_mm"]) <= max(TOLERANCE * i["value_mm"], 5.0)]

    def chains(rows: Sequence[Mapping[str, Any]]) -> dict[str, int]:
        return {axis: len({round(r["level_pt"], 0) for r in rows if r["axis"] == axis}) for axis in ("h", "v")}

    if not intervals:
        return {**result, "status": "UNAVAILABLE", "reason": "no_printed_dimension_over_a_drawn_interval"}
    ours = agreeing(mm_per_pt)
    rival = max((agreeing(i["mm_per_pt"]) for i in intervals), key=len)
    used = chains(ours)
    # measured on every plausible interval, not only the agreeing ones, so a small scale error is not hidden
    long = [i for i in intervals if i["value_mm"] >= 2000.0 and abs(i["mm_per_pt"] / mm_per_pt - 1.0) <= 0.03]
    measured = sum(i["value_mm"] for i in long) / sum(i["drawn_pt"] for i in long) if long else None
    result.update(scale_in_use_mm_per_pt=round(mm_per_pt, 6), agreeing_intervals=len(ours), agreeing_chains=used,
                  measured_mm_per_pt=round(measured, 5) if measured else None,
                  relative_error=round(measured / mm_per_pt - 1.0, 5) if measured else None,
                  disagreeing=[{k: round(v, 2) if isinstance(v, float) else v for k, v in i.items()} for i in intervals if i not in ours][:20])
    if sum(used.values()) >= MIN_CHAINS and min(used.values()) >= 1 and 2 * len(ours) >= len(intervals):
        return {**result, "status": "VERIFIED", "reason": None}
    if len(rival) > len(ours) and sum(chains(rival).values()) >= MIN_CHAINS:
        other = sorted(i["mm_per_pt"] for i in rival)[len(rival) // 2]
        return {**result, "status": "MISMATCH", "reason": "drawn_chains_agree_on_another_scale",
                "chains_scale_mm_per_pt": round(other, 5), "chains_scale_error": round(other / mm_per_pt - 1.0, 5)}
    return {**result, "status": "UNVERIFIED", "reason": "fewer_than_three_agreeing_chains_in_both_directions"}


MIN_INTERVALS_TO_SET_SCALE = 10


def scale_from_chains(tokens: Iterable[tuple[str, tuple[float, float, float, float]]],
                      drawings: Iterable[Mapping[str, Any]]) -> dict[str, Any] | None:
    """The scale the plan's own printed sizes agree on, or None.

    An A2 sheet saved at A3 still prints "1:75". Written dimensions govern, so ten or more of them, in both directions,
    on three or more chains and making up at least half of all those measured, fix the scale the sheet really has.
    """
    intervals = _distinct(dimension_intervals(tokens, drawings))
    if len(intervals) < MIN_INTERVALS_TO_SET_SCALE:
        return None

    def agreeing(scale: float) -> list[dict[str, Any]]:
        return [i for i in intervals if abs(i["drawn_pt"] * scale - i["value_mm"]) <= max(TOLERANCE * i["value_mm"], 5.0)]

    best = max((agreeing(i["mm_per_pt"]) for i in intervals if i["value_mm"] >= 1500.0), key=len, default=[])
    levels = {axis: {round(i["level_pt"]) for i in best if i["axis"] == axis} for axis in ("h", "v")}
    if (len(best) < MIN_INTERVALS_TO_SET_SCALE or 2 * len(best) < len(intervals) or not all(levels.values())
            or sum(map(len, levels.values())) < MIN_CHAINS):
        return None
    return {"mm_per_pt": sum(i["value_mm"] for i in best) / sum(i["drawn_pt"] for i in best),
            "agreeing_intervals": len(best), "intervals_measured": len(intervals),
            "basis": "printed_sizes_over_drawn_intervals"}


CHAIN_TOLERANCE_MM = 2.0
JOIN_PT = 0.15             # 5 mm at 1:100: a run that starts 10 mm further in (a thicker wall) is another length
MAX_UNPRINTED_SHARE = 0.2
MAX_PLAUSIBLE_ERROR = 0.2
MAX_LISTED = 40
_SMALL_NUMBER = re.compile(r"\d{2,3}")


def _distinct(intervals: Iterable[Mapping[str, Any]]) -> list[dict[str, Any]]:
    out: dict[tuple, dict[str, Any]] = {}
    for i in intervals:
        out.setdefault((i["axis"], round(i["level_pt"], 1), round(i["from_pt"], 1), round(i["to_pt"], 1), i["value_mm"]), dict(i))
    return list(out.values())


def _small_sizes(tokens: Iterable[tuple[str, tuple[float, float, float, float]]]) -> list[tuple[float, float, float]]:
    return [(float(text), (b[0] + b[2]) / 2, (b[1] + b[3]) / 2) for text, b in ((t.strip(), b) for t, b in tokens)
            if _SMALL_NUMBER.fullmatch(text) and 40.0 <= float(text) < MIN_VALUE_MM]


def _fill_gap(axis: str, level: float, lo: float, hi: float, stops: Sequence[float], small: Sequence[tuple[float, float, float]],
              mm_per_pt: float) -> list[float] | None:
    """Printed small sizes (wall thicknesses) for a gap between two larger ones, tick by tick; None if any is missing."""
    edges = [lo] + [s for s in stops if lo + JOIN_PT < s < hi - JOIN_PT] + [hi]
    for parts in ([(lo, hi)], list(zip(edges, edges[1:]))):
        got = []
        for a, b in parts:
            drawn, middle = (b - a) * mm_per_pt, (a + b) / 2
            near = [(abs(along - middle), value) for value, along, off in
                    ((v, x, y) if axis == "h" else (v, y, x) for v, x, y in small)
                    if abs(value - drawn) <= 5.0 and abs(off - level) <= 16.0 and abs(along - middle) <= 22.0]
            if not near:
                break
            got.append(min(near)[1])
        else:
            return got
    return None


def reconcile_sub_chains(tokens: Iterable[tuple[str, tuple[float, float, float, float]]],
                         drawings: Iterable[Mapping[str, Any]], mm_per_pt: float) -> dict[str, Any]:
    """CL12: each overall size against the run of sizes drawn over exactly the same length on a parallel line.

    The printed numbers are added as printed. Runs that leave part of the overall without a printed size are listed as
    gaps, never filled from the drawing.
    """
    tokens, drawings = list(tokens), list(drawings)
    rows = [i for i in _distinct(dimension_intervals(tokens, drawings))
            if abs(i["mm_per_pt"] / mm_per_pt - 1.0) <= MAX_PLAUSIBLE_ERROR]
    small = _small_sizes(tokens)
    segments = _axis_segments(drawings)
    closed, broken, gaps = [], [], []
    seen: set[tuple] = set()
    for whole in rows:
        axis, lo, hi = whole["axis"], whole["from_pt"], whole["to_pt"]
        for level in sorted({i["level_pt"] for i in rows if i["axis"] == axis and abs(i["level_pt"] - whole["level_pt"]) > 1.0}):
            run = sorted((i for i in rows if i["axis"] == axis and i["level_pt"] == level
                          and i["from_pt"] >= lo - JOIN_PT and i["to_pt"] <= hi + JOIN_PT), key=lambda i: i["from_pt"])
            if len(run) < 2 or any(b["from_pt"] < a["to_pt"] - JOIN_PT for a, b in zip(run, run[1:])):
                continue
            stops = sorted({p for p, a, b in segments["v" if axis == "h" else "h"] if a - 0.6 <= level <= b + 0.6})
            sizes, missing, at = [], 0.0, lo
            for piece in [*run, {"from_pt": hi, "to_pt": hi, "value_mm": None}]:
                if piece["from_pt"] - at > JOIN_PT:
                    filled = _fill_gap(axis, level, at, piece["from_pt"], stops, small, mm_per_pt)
                    if filled is None:
                        missing += (piece["from_pt"] - at) * mm_per_pt
                    else:
                        sizes += filled
                if piece["value_mm"] is not None:
                    sizes.append(piece["value_mm"])
                at = piece["to_pt"]
            row = {"axis": axis, "overall_mm": whole["value_mm"], "sizes_mm": sizes, "level_pt": round(level, 1),
                   "from_pt": round(lo, 1), "to_pt": round(hi, 1)}
            key = (axis, row["level_pt"], row["from_pt"], row["to_pt"], whole["value_mm"])
            if key in seen:   # the same overall is often printed on several lines
                continue
            seen.add(key)
            if missing > MAX_UNPRINTED_SHARE * whole["value_mm"]:
                continue      # a few sizes inside a long overall are not its sub-chain
            if missing:
                gaps.append({**row, "unprinted_mm": round(missing, 0)})
                continue
            error = sum(sizes) - whole["value_mm"]
            (closed if abs(error) <= CHAIN_TOLERANCE_MM else broken).append({**row, "difference_mm": round(error, 1)})
    return {"tolerance_mm": CHAIN_TOLERANCE_MM, "closed_count": len(closed), "open_count": len(broken), "gap_count": len(gaps),
            "closed": closed[:MAX_LISTED], "open": broken[:MAX_LISTED], "gaps": gaps[:MAX_LISTED],
            "status": "UNAVAILABLE" if not closed and not broken else "DISAGREES" if broken else "RECONCILED"}
