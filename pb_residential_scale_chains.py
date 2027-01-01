"""CL03: the plan's scale checked against its own dimension chains.

Every printed dimension sits over one drawn interval between two ticks or witness lines. The interval is chosen by
position only, never by its length, so printed value / drawn length is independent evidence of the scale.
"""
from __future__ import annotations

import math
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
        # a line a hair lower down but far along the sheet is another line
        if out and abs(out[-1][0] - level) <= 0.1 and lo <= out[-1][2] + 0.3 and hi >= out[-1][1] - 0.3:
            out[-1][1:] = [min(out[-1][1], lo), max(out[-1][2], hi)]
        else:
            out.append([level, lo, hi])
    return [(a, b, c) for a, b, c in out]


def _own_frame(across: Sequence[tuple[float, float, float]], along: Sequence[tuple[float, float, float]], span: tuple[float, float], level: float, height: float) -> tuple | None:
    """The two sides, and the two levels, of a box drawn tightly round a number: a background for the words, not a pair of ticks.

    A box has a top and a bottom edge as well; the ticks at the ends of a short dimension line have neither."""
    edge = lambda at, a, b: any(abs(line[0] - at) <= 0.3 and line[1] <= a + 0.5 and line[2] >= b - 0.5 for line in along)
    near = [line for line in across if line[1] <= level <= line[2] and line[2] - line[1] <= 2.2 * height]
    for left in near:
        if not -0.2 * height <= span[0] - left[0] <= 0.5 * height:
            continue
        for right in near:
            if -0.2 * height <= right[0] - span[1] <= 0.5 * height and abs(left[1] - right[1]) <= 0.1 and abs(left[2] - right[2]) <= 0.1 and edge(left[1], left[0], right[0]) and edge(left[2], left[0], right[0]):
                return left, right, round(left[1], 1), round(left[2], 1)
    return None


FEWEST_SPACED = 6


def with_spaced_thousands(tokens: Iterable[tuple[str, tuple[float, float, float, float]]]) -> list[tuple[str, tuple[float, float, float, float]]]:
    """Sizes written with a space for the thousands ("3 500") as one number, on a sheet that writes six or more of them that way.

    A word reader hands over "3" and "500". They are one size when they stand on one line a space apart; two sizes side by side on a
    chain stand further off, and a wall's thickness (70, 90) is never the thousands of anything that long.
    """
    tokens = [(str(t).strip(), tuple(float(v) for v in b)) for t, b in tokens]
    heads = [(i, t, b) for i, (t, b) in enumerate(tokens) if re.fullmatch(r"[1-9]|[1-3]\d", t)]
    tails = [(i, t, b) for i, (t, b) in enumerate(tokens) if re.fullmatch(r"\d{3}", t)]
    pairs, used = {}, set()
    for i, head, a in heads:
        best = None
        for j, tail, b in tails:
            if j in used:
                continue
            if b[2] - b[0] >= b[3] - b[1]:                             # level: the thousands stand to the left
                high, off, gap = b[3] - b[1], abs((a[1] + a[3]) - (b[1] + b[3])) / 2, b[0] - a[2]
            else:                                                      # turned to read upwards: they stand below
                high, off, gap = b[2] - b[0], abs((a[0] + a[2]) - (b[0] + b[2])) / 2, a[1] - b[3]
            if off <= 0.15 * high and -0.1 * high <= gap <= 0.45 * high and (best is None or gap < best[0]):
                best = (gap, j, tail, b)
        if best is not None:
            _gap, j, tail, b = best
            used.add(j)
            pairs[i] = (j, (head + tail, (min(a[0], b[0]), min(a[1], b[1]), max(a[2], b[2]), max(a[3], b[3]))))
    if len(pairs) < FEWEST_SPACED:
        return tokens
    gone = {j for j, _joined_up in pairs.values()}
    return [pairs[i][1] if i in pairs else token for i, token in enumerate(tokens) if i not in gone]


WIDEST_BREAK = 8.0                     # times the height of the number, which may have a second size under it


def _broken_for_its_number(lines: Sequence[tuple[float, float, float]], along: tuple[float, float], across: tuple[float, float],
                           height: float) -> list[tuple[float, tuple[float, float, float], float]]:
    """Dimension lines that stop either side of their number, as they are drawn in North America: both halves as the one line they are,
    and the middle of the break. The number reads along the line, or across it."""
    level, out = (across[0] + across[1]) / 2, []
    reads_along = along[1] - along[0] > across[1] - across[0]
    beside = [line for line in lines if (abs(line[0] - level) <= 1.6 * height if reads_along else across[0] <= line[0] <= across[1])]
    for before in beside:
        for after in beside:
            gap = after[1] - before[2]
            if (abs(before[0] - after[0]) <= 0.1 and before[2] <= along[0] + 1.0 and after[1] >= along[1] - 1.0 and 0.0 < gap <= WIDEST_BREAK * height
                    and after[2] - before[1] - gap >= MIN_LINE_PT / 2):
                out.append((abs(before[0] - level), (before[0], before[1], after[2]), (before[2] + after[1]) / 2))
    return sorted(out)


def dimension_intervals(tokens: Iterable[tuple[str, tuple[float, float, float, float]]],
                        drawings: Iterable[Mapping[str, Any]]) -> list[dict[str, Any]]:
    """Each printed number with the one drawn interval it is centred on."""
    from pb_imperial_sheets import reading_feet

    in_feet = reading_feet()
    segments = _axis_segments(drawings)
    lines = {axis: _joined(segments[axis]) for axis in segments}
    found = []
    for text, (x0, y0, x1, y1) in with_spaced_thousands(tokens):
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
        rows = [(line, axis, centre) for _gap, line in near[:3]]
        if not rows and in_feet:
            boxes = {"h": ((x0, x1), (y0, y1)), "v": ((y0, y1), (x0, x1))}
            rows = [(line, way, middle) for way in (axis, "v" if axis == "h" else "h")
                    for _gap, line, middle in _broken_for_its_number(lines[way], *boxes[way], height)[:3]]
        for (at, lo, hi), axis, centre in rows:
            across = lines["v" if axis == "h" else "h"]
            frame = _own_frame(across, lines[axis], (x0, x1) if axis == "h" else (y0, y1), level, height)
            if frame and at in (frame[2], frame[3]):
                continue                                               # the edge of the box the number stands in
            across = [line for line in across if line not in frame[:2]] if frame else across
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
    return _out_to_the_arrow_points(found)


FEWEST_WITH_ARROWS, ARROWS_PT = 12, (3.0, 30.0)


def _out_to_the_arrow_points(found: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Dimension lines that stop at the back of their arrowheads, taken out to the points.

    Every one of them is then short by the same amount, whatever it measures. That shows only when most of the sizes, in both
    directions, agree on one scale and one shortfall, and no scale alone suits half of them.
    """
    if len(found) < FEWEST_WITH_ARROWS:
        return found
    allowed = lambda value: max(TOLERANCE * value, 12.0)
    if any(2 * sum(abs(i["drawn_pt"] * j["mm_per_pt"] - i["value_mm"]) <= allowed(i["value_mm"]) for i in found) >= len(found) for j in found):
        return found
    rows = sorted(found, key=lambda i: i["value_mm"])
    best: tuple[int, float, float] = (0, 0.0, 0.0)
    for low in rows[:len(rows) // 2]:
        for high in rows[len(rows) // 2:]:
            if high["value_mm"] < 2.0 * low["value_mm"] or high["drawn_pt"] <= low["drawn_pt"]:
                continue
            scale = (high["value_mm"] - low["value_mm"]) / (high["drawn_pt"] - low["drawn_pt"])
            short = low["value_mm"] / scale - low["drawn_pt"]
            if ARROWS_PT[0] <= short <= ARROWS_PT[1]:
                hits = sum(abs((i["drawn_pt"] + short) * scale - i["value_mm"]) <= allowed(i["value_mm"]) for i in rows)
                best = max(best, (hits, scale, short))
    hits, scale, short = best
    fits = lambda i: abs((i["drawn_pt"] + short) * scale - i["value_mm"]) <= allowed(i["value_mm"])
    if hits < FEWEST_WITH_ARROWS or 3 * hits < 2 * len(found) or {i["axis"] for i in found if fits(i)} != {"h", "v"}:
        return found
    kept = [i for i in found if fits(i)]                       # the best line through all of them, not just through the two that found it
    mean_pt, mean_mm = math.fsum(i["drawn_pt"] for i in kept) / len(kept), math.fsum(i["value_mm"] for i in kept) / len(kept)
    scale = (math.fsum((i["drawn_pt"] - mean_pt) * (i["value_mm"] - mean_mm) for i in kept) / math.fsum((i["drawn_pt"] - mean_pt) ** 2 for i in kept))
    short = mean_mm / scale - mean_pt
    return [dict(i, drawn_pt=round(i["drawn_pt"] + short, 3), from_pt=i["from_pt"] - short / 2.0, to_pt=i["to_pt"] + short / 2.0,
                 mm_per_pt=i["value_mm"] / (i["drawn_pt"] + short)) if fits(i) else i for i in found]


def _largest_agreement_groups(intervals: Sequence[Mapping[str, Any]], *, minimum_sample_mm: float = 0.0) -> list[list[Mapping[str, Any]]]:
    groups = set()
    for sample in intervals:
        if sample["value_mm"] < minimum_sample_mm:
            continue
        scale = sample["mm_per_pt"]
        groups.add(tuple(index for index, interval in enumerate(intervals)
                         if abs(interval["drawn_pt"] * scale - interval["value_mm"])
                         <= max(TOLERANCE * interval["value_mm"], 5.0)))
    if not groups:
        return []
    largest = max(map(len, groups))
    largest_groups = [group for group in groups if len(group) == largest]
    if len(largest_groups) > 1:
        union = sorted({index for group in largest_groups for index in group})
        scale = (math.fsum(intervals[index]["value_mm"] for index in union)
                 / math.fsum(intervals[index]["drawn_pt"] for index in union))
        if all(abs(intervals[index]["drawn_pt"] * scale - intervals[index]["value_mm"])
               <= max(TOLERANCE * intervals[index]["value_mm"], 5.0) for index in union):
            return [[intervals[index] for index in union]]
        scales = [math.fsum(intervals[index]["value_mm"] for index in group)
                  / math.fsum(intervals[index]["drawn_pt"] for index in group)
                  for group in largest_groups]
        if max(scales) / min(scales) - 1.0 <= TOLERANCE:
            centre = math.fsum(scales) / len(scales)
            compatible = [interval for interval in intervals
                          if abs(interval["drawn_pt"] * centre - interval["value_mm"])
                          <= max(TOLERANCE * interval["value_mm"], 5.0)]
            if compatible:
                scale = (math.fsum(interval["value_mm"] for interval in compatible)
                         / math.fsum(interval["drawn_pt"] for interval in compatible))
                if all(abs(interval["drawn_pt"] * scale - interval["value_mm"])
                       <= max(TOLERANCE * interval["value_mm"], 5.0) for interval in compatible):
                    return [compatible]
    return [[intervals[index] for index in group] for group in largest_groups]


def check_scale_against_chains(tokens: Iterable[tuple[str, tuple[float, float, float, float]]],
                               drawings: Iterable[Mapping[str, Any]], mm_per_pt: float) -> dict[str, Any]:
    """Whether at least three drawn chains, across both directions, agree with the scale in use within 0.5%."""
    intervals = _distinct(dimension_intervals(tokens, drawings))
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
    groups = _largest_agreement_groups(intervals)
    used = chains(ours)
    # measured on every plausible interval, not only the agreeing ones, so a small scale error is not hidden
    long = [i for i in intervals if i["value_mm"] >= 2000.0 and abs(i["mm_per_pt"] / mm_per_pt - 1.0) <= 0.03]
    measured = sum(i["value_mm"] for i in long) / sum(i["drawn_pt"] for i in long) if long else None
    result.update(scale_in_use_mm_per_pt=round(mm_per_pt, 6), agreeing_intervals=len(ours), agreeing_chains=used,
                  measured_mm_per_pt=round(measured, 5) if measured else None,
                  relative_error=round(measured / mm_per_pt - 1.0, 5) if measured else None,
                  disagreeing=[{k: round(v, 2) if isinstance(v, float) else v for k, v in i.items()} for i in intervals if i not in ours][:20])
    plausible = [group for group in groups if sum(chains(group).values()) >= MIN_CHAINS
                 and min(chains(group).values()) >= 1]
    if len(plausible) > 1:
        return {**result, "status": "UNVERIFIED", "reason": "conflicting_dimension_chain_scales"}
    rival = plausible[0] if plausible else (groups[0] if len(groups) == 1 else [])
    if sum(used.values()) >= MIN_CHAINS and min(used.values()) >= 1 and 2 * len(ours) > len(intervals):
        return {**result, "status": "VERIFIED", "reason": None}
    if len(rival) > len(ours) and sum(chains(rival).values()) >= MIN_CHAINS:
        other = sorted(i["mm_per_pt"] for i in rival)[len(rival) // 2]
        return {**result, "status": "MISMATCH", "reason": "drawn_chains_agree_on_another_scale",
                "chains_scale_mm_per_pt": round(other, 5), "chains_scale_error": round(other / mm_per_pt - 1.0, 5)}
    return {**result, "status": "UNVERIFIED", "reason": "fewer_than_three_agreeing_chains_in_both_directions"}


MIN_INTERVALS_TO_SET_SCALE = 10
MIN_INTERVALS_AT_A_FEET_SCALE = 5
FEET_SCALES = (24, 32, 48, 64, 96, 128, 192)       # 1/2", 3/8", 1/4", 3/16", 1/8", 3/32" and 1/16" to the foot
FEET_SCALE_TOLERANCE = 0.002


def scale_from_chains(tokens: Iterable[tuple[str, tuple[float, float, float, float]]],
                      drawings: Iterable[Mapping[str, Any]]) -> dict[str, Any] | None:
    """The scale the plan's own printed sizes agree on, or None.

    An A2 sheet saved at A3 still prints "1:75". Written dimensions govern, so ten or more of them, in both directions,
    on three or more chains and making up more than half of all those measured, can suggest a review scale. Five are enough
    when they come out at one of the scales drawn in feet (1/4" to the foot is 1:48): a small house has no more.
    """
    intervals = _distinct(dimension_intervals(tokens, drawings))
    from pb_imperial_sheets import reading_feet

    if len(intervals) < (MIN_INTERVALS_AT_A_FEET_SCALE if reading_feet() else MIN_INTERVALS_TO_SET_SCALE):
        return None

    groups = _largest_agreement_groups(intervals, minimum_sample_mm=1500.0)
    if len(groups) != 1:
        return None
    best = groups[0]
    levels = {axis: {round(i["level_pt"]) for i in best if i["axis"] == axis} for axis in ("h", "v")}
    mm_per_pt = math.fsum(i["value_mm"] for i in best) / math.fsum(i["drawn_pt"] for i in best)
    in_feet = reading_feet() and any(abs(mm_per_pt / (25.4 / 72.0 * ratio) - 1.0) <= FEET_SCALE_TOLERANCE for ratio in FEET_SCALES)
    if (len(best) < (MIN_INTERVALS_AT_A_FEET_SCALE if in_feet else MIN_INTERVALS_TO_SET_SCALE) or 2 * len(best) <= len(intervals) or not all(levels.values())
            or sum(map(len, levels.values())) < MIN_CHAINS):
        return None
    return {"mm_per_pt": mm_per_pt,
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


MIN_SIZES_TO_CONFIRM = 4
LONG_SIZE_MM = 3000.0
MIN_ROOMS_TO_SET_SCALE = 3
ROOM_SIZE_TOLERANCE = 0.06
_ROOM_SIZE_RE = re.compile(r"(\d{1,2}\.\d{1,2}|\d{4,5})\s*(?:m|mm)?\s*[xX\u00d7]\s*(\d{1,2}\.\d{1,2}|\d{4,5})\s*(?:m|mm)?(?![\d.])")


def dimensions_confirm(mm_per_pt: float, tokens: Iterable[tuple[str, tuple[float, float, float, float]]], drawings: Iterable[Mapping[str, Any]]) -> bool:
    """Whether the sizes printed on the plan's own dimension lines come out right at this scale.

    Four different sizes, two of them long, and twice as many as agree on any other scale. Window sizes printed beside a
    dimension line agree on nothing, so they neither help nor count against it.
    """
    intervals = [i for i in _distinct(dimension_intervals(tokens, drawings)) if i["drawn_pt"] > 0]

    def sizes_right(scale: float) -> set[float]:
        return {i["value_mm"] for i in intervals if abs(i["drawn_pt"] * scale - i["value_mm"]) <= max(TOLERANCE * i["value_mm"], 5.0)}

    right = sizes_right(mm_per_pt)
    if len(right) < MIN_SIZES_TO_CONFIRM or sum(v >= LONG_SIZE_MM for v in right) < 2:
        return False
    rival = max((len(sizes_right(i["mm_per_pt"])) for i in intervals if abs(i["mm_per_pt"] / mm_per_pt - 1.0) > 0.03), default=0)
    return len(right) >= 2 * rival


def scale_from_room_sizes(words: Iterable[Any], regions: Iterable[Mapping[str, Any]], printed_mm_per_pt: Iterable[float] = ()) -> dict[str, Any] | None:
    """The scale at which rooms measure the size printed in them ("BED 1 4.1 x 4.2"), when three or more agree.

    Two rooms are enough where they come out at a scale that is also printed on the sheet (``printed_mm_per_pt``).
    """
    words = [(*(float(v) for v in w[:4]), str(w[4])) for w in words]
    long = [w for w in words if len(w[4]) >= 4]
    if 2 * sum(w[3] - w[1] > w[2] - w[0] for w in long) > len(long):        # a sheet filed on its side
        words = [(w[1], w[0], w[3], w[2], w[4]) for w in words]
        regions = [dict(r, polygon_pdf_pts=[(q[1], q[0]) for q in r.get("polygon_pdf_pts") or ()]) for r in regions]
    rows: dict[int, list[tuple[float, float, float, str]]] = {}
    for w in words:
        x0, y0, x1, y1 = w[:4]
        rows.setdefault(round((y0 + y1) / 6.0), []).append((x0, x1, (y0 + y1) / 2, str(w[4])))
    sizes = []
    for row in rows.values():
        row.sort()
        text, at = "", []
        for x0, x1, y, t in row:
            if at and x0 - at[-1][1] > 12.0:
                text, at = text + " | ", at + [(x0, x0, y)] * 3
            text, at = text + t + " ", at + [(x0, x1, y)] * (len(t) + 1)
        for m in _ROOM_SIZE_RE.finditer(text):
            a, b = (float(v) * (1000.0 if "." in v else 1.0) for v in m.groups())
            if 800.0 <= min(a, b) and max(a, b) <= 15000.0:
                spot = (a, b, (at[m.start()][0] + at[m.end() - 1][1]) / 2, at[m.start()][2])
                if not any({a, b} == {q[0], q[1]} and abs(q[2] - spot[2]) + abs(q[3] - spot[3]) <= 16.0 for q in sizes):     # read twice
                    sizes.append(spot)
    found: list[float] = []
    for r in regions:
        pts = r.get("polygon_pdf_pts") or ()
        if len(pts) < 4:
            continue
        xs, ys = [float(q[0]) for q in pts], [float(q[1]) for q in pts]
        x0, y0, x1, y1 = min(xs), min(ys), max(xs), max(ys)
        area = abs(sum(a[0] * b[1] - b[0] * a[1] for a, b in zip(pts, [*pts[1:], pts[0]]))) / 2
        inside = [s for s in sizes if x0 <= s[2] <= x1 and y0 <= s[3] <= y1]
        if not inside or area < 0.75 * (x1 - x0) * (y1 - y0):
            continue                    # only a plain four-sided room has one width and one length
        fits = []
        for a, b, _x, _y in inside:
            one, two = min(((p / (x1 - x0), q / (y1 - y0)) for p, q in ((a, b), (b, a))), key=lambda w: abs(w[0] / w[1] - 1.0))
            if abs(one / two - 1.0) <= 2 * ROOM_SIZE_TOLERANCE:
                fits.append((one + two) / 2)
        if len(fits) == 1:
            found.append(fits[0])
    for printed in sorted(set(printed_mm_per_pt)):
        agree = [v for v in found if abs(v / printed - 1.0) <= ROOM_SIZE_TOLERANCE]
        if len(agree) >= 2 and 3 * len(agree) >= 2 * len(found):
            return {"mm_per_pt": float(printed), "rooms_agreeing": len(agree), "rooms_with_a_size": len(found)}
    if len(found) < MIN_ROOMS_TO_SET_SCALE:
        return None
    middle = sorted(found)[len(found) // 2]
    agree = [v for v in found if abs(v / middle - 1.0) <= ROOM_SIZE_TOLERANCE]
    if len(agree) < MIN_ROOMS_TO_SET_SCALE or 3 * len(agree) < 2 * len(found):
        return None
    return {"mm_per_pt": sum(agree) / len(agree), "rooms_agreeing": len(agree), "rooms_with_a_size": len(found)}


def areas_confirm_scale(regions: Iterable[Mapping[str, Any]], printed: Iterable[Mapping[str, Any]], mm_per_pt: float) -> bool:
    """Whether three or more rooms measure the area printed in them, and most of those with one do."""
    drawn = {}
    for r in regions:
        pts = r.get("polygon_pdf_pts") or ()
        if len(pts) >= 3:
            drawn[str(r.get("region_id"))] = abs(sum(a[0] * b[1] - b[0] * a[1] for a, b in zip(pts, [*pts[1:], pts[0]]))) / 2 * (mm_per_pt / 1000.0) ** 2
    pairs = [(drawn[str(p.get("region_id"))], float(p["area_m2"])) for p in printed if str(p.get("region_id")) in drawn and p.get("area_m2")]
    right = [1 for a, b in pairs if abs(a / b - 1.0) <= 2 * ROOM_SIZE_TOLERANCE]
    return len(right) >= MIN_ROOMS_TO_SET_SCALE and 2 * len(right) >= len(pairs)


PAPER_PT = {"A0": (2383.94, 3370.39), "A1": (1683.78, 2383.94), "A2": (1190.55, 1683.78), "A3": (841.89, 1190.55), "A4": (595.28, 841.89)}
_SCALE_AT_PAPER_RE = re.compile(r"\b1\s*:\s*(\d{2,3})\b\W{0,4}(?:@|\bAT\b|\bON\b)\W{0,3}(A[0-4])\b", re.IGNORECASE)
_PAPER_NAMED_RE = re.compile(r"\b(?:PAPER|SHEET|PAGE)\s+SIZE\W{0,4}(?:ISO\s+)?(A[0-4])\b", re.IGNORECASE)


def paper_confirms_scale(text: str, page_size: tuple[float, float], mm_per_pt: float) -> bool:
    """Whether the sheet names the paper its scale is for and is that paper: "1:100 @ A3", or "Scale: 1:100" with "Paper size: A3".

    A plan saved on other paper than it was drawn for is what puts a printed scale out."""
    plain = " ".join(str(text or "").split())
    ratio = float(mm_per_pt) * 72.0 / 25.4
    paper = {p.upper() for n, p in _SCALE_AT_PAPER_RE.findall(plain) if abs(int(n) / ratio - 1.0) <= 0.005}
    if not paper:
        sizes = {p.upper() for p in _PAPER_NAMED_RE.findall(plain)}
        scales = {int(n) for n in re.findall(r"\b1\s*:\s*(\d{2,3})\b", plain)}
        paper = sizes if len(sizes) == 1 and len(scales) == 1 and abs(scales.pop() / ratio - 1.0) <= 0.005 else set()
    sides = tuple(sorted(float(v) for v in page_size))
    return len(paper) == 1 and all(abs(a / b - 1.0) <= 0.005 for a, b in zip(sides, PAPER_PT[paper.pop()]))


def doors_confirm_scale(openings: Iterable[Mapping[str, Any]]) -> bool:
    """Whether the doors drawn on the plan are the width doors are made.

    A sheet saved at the next paper size draws an 820 door 580 or 1160 wide, so four ordinary doors, or three at exactly the sizes
    doors are made in, rule that out.
    """
    widths = sorted(float(o["measured_leaf_width_mm"]) for o in openings if o.get("detector") == "drawn_swing_arc" and o.get("measured_leaf_width_mm"))
    made = [w for w in widths if any(abs(w - size) <= 8.0 for size in (620.0, 720.0, 770.0, 820.0, 870.0, 920.0))]
    if len(made) >= 3 and 2 * len(made) > len(widths):
        return True
    ordinary = [w for w in widths if 680.0 <= w <= 940.0]
    return len(ordinary) >= 4 and 2 * len(ordinary) > len(widths) and 700.0 <= widths[len(widths) // 2] <= 930.0
