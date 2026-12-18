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
