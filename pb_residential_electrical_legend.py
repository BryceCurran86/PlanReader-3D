"""Electrical points from the quantities printed in the set's own electrical legend.

A legend with a count column ("Quantity", "No.", "Qty", "Count") is the drafter's own schedule of every point on that sheet: it is read as
it stands, item by item. A legend with no counts gives nothing here."""
from __future__ import annotations

import re
from collections import Counter
from pathlib import Path
from statistics import median
from typing import Any, Sequence

_TITLE_RE = re.compile(r"^(?:ELECTRICAL|LIGHTING)$")
_TABLE_RE = re.compile(r"^(?:LEGEND|SCHEDULE|ANALYSIS)\b")
_COUNT_HEADS = {"QUANTITY", "QTY", "NO", "NO.S", "NOS", "COUNT"}
MOST_OF_ONE_ITEM = 500

# the group each legend item belongs to on the take-off; the first that fits
_GROUPS: tuple[tuple[str, re.Pattern[str]], ...] = tuple((k, re.compile(p)) for k, p in (
    ("smoke_alarm", r"SMOKE|HEAT DETECT"),
    ("exhaust_fan", r"EXHAUST|EXAHUST|MECHANICAL VENT|TASTIC|HEAT[ /-]*LAMP|3[ -]*IN[ -]*(?:1|ONE)|IXL|EXTRACT|RANGE ?HOOD"),
    ("ceiling_fan", r"CEILING FAN|SWEEP FAN|\bFAN\b"),
    ("gpo_power_point", r"\bGPO"),
    ("switch_control", r"SWITCH(?!BOARD|(?:ED)? SOCKET)|DIMMER|SENSOR(?! LIGHT)(?<!LIGHT WITH SENSOR)(?<!LIGHT -SENSOR)(?<!LIGHT - SENSOR)(?<!WITH SENSOR)|ISOLATOR|THERMOSTAT|KEY ?PAD"),
    ("gpo_power_point", r"GPO|POWER ?(?:POINT|OUTLET)|(?:WEATHERPROOF|SINGLE|DOUBLE|DBL|SGL|USB) OUTLET|SOCKET"),
    ("data_tv_nbn", r"\bTV\b|TELEVISION|\bDATA\b|PHONE|\bNBN\b|BROADBAND|FOXTEL|ANTENNA|\bCAT ?\d|INTERNET|INTERCOM|DOOR ?BELL|SPEAKER"),
    ("air_conditioning", r"\bA/?C\b|AIR[ -]*CON|SPLIT SYSTEM|DUCTED (?!VAC)|EVAP|HEATING|COOLING|HEATER"),
    ("spotlight_exterior", r"FLOOD|SPOT|EXTERNAL.*LIGHT|EXTERIOR.*LIGHT|SENSOR LIGHT|GARDEN LIGHT|BOLLARD"),
    ("downlight_led", r"DOWN ?LIGHT|\bLED\b"),
    ("other_light", r"LIGHT|PEND[AE]NT|BATTON|FLUO?RO|FLUORESCENT|BATTEN|OYSTER|\bLAMP\b|LUMINAIRE|STRIP"),
    ("switchboard_meter", r"METER|SWITCH ?BOARD|\bMSB\b|SUB ?BOARD"),
))


# "LED LIGHT / LED ON SENSOR" is a light, whatever turns it on; a flood light or a fan stays what it is
_LIGHT_ON_A_SENSOR_RE = re.compile(r"^(?!.*(?:SWITCH|DIMMER|FLOOD|SPOT|EXTERNAL|EXTERIOR|\bFAN\b|SMOKE|EXHAUST))(?=.*(?:\bLED\b|DOWN ?LIGHT)).*SENSOR")


def group_of(item: str) -> str:
    text = " ".join(item.upper().split())
    if _LIGHT_ON_A_SENSOR_RE.search(text):
        return "downlight_led"
    return next((k for k, p in _GROUPS if p.search(text)), "other_electrical")


def _head(text: str) -> str:
    return text.strip().upper().strip(".:")


def _lines(words, size: float) -> list[list[Any]]:
    out: list[list[Any]] = []
    for w in sorted(words, key=lambda w: w[2] + w[4]):
        if out and abs((w[2] + w[4]) - (out[-1][0][2] + out[-1][0][4])) <= 0.6 * size:
            out[-1].append(w)
        else:
            out.append([w])
    return out


def printed_quantities(words: Sequence[Sequence[Any]]) -> list[dict[str, Any]]:
    """Each item and its count from the legend tables on one upright sheet."""
    W = [(str(w[4]).strip(), *(float(v) for v in w[:4])) for w in words if str(w[4]).strip()]
    rows: list[dict[str, Any]] = []
    read_as = None      # a sheet has one legend, or one lighting analysis to each part of the house (and may have both)
    done: set[tuple[float, float]] = set()
    for t in W:
        if not _TITLE_RE.match(_head(t[0])):
            continue
        tall = t[4] - t[2]
        named = min((q for q in W if _TABLE_RE.match(_head(q[0])) and 0.0 <= q[1] - t[1] <= 14.0 * tall and abs(q[2] - t[2]) <= 0.6 * tall), key=lambda q: q[1], default=None)
        if named is None:
            continue
        analysis = _head(named[0]).startswith("ANALYSIS")
        if not analysis and read_as:
            continue
        heads = [q for q in W if _head(q[0]) in _COUNT_HEADS and 0.0 < q[2] - t[2] <= 5.0 * tall and -12.0 * tall <= q[1] - t[1] <= 30.0 * tall]
        if analysis:       # these stand side by side, each with its own count column
            heads = sorted((q for q in heads if q[1] >= t[1]), key=lambda q: q[1])[:1]
        if len(heads) != 1:
            continue
        head = heads[0]
        fewest = 1 if analysis else 3
        size = head[4] - head[2]
        mid, reach = (head[1] + head[3]) / 2.0, max(head[3] - head[1], 1.5 * size)
        numbers = sorted((q for q in W if re.fullmatch(r"\d{1,3}", q[0]) and q[2] > head[4] - 0.3 * size and abs((q[1] + q[3]) / 2.0 - mid) <= reach),
                         key=lambda q: q[2])
        if len(numbers) < fewest:
            continue
        # the counts run down one column at a steady step, and stop where the table does
        column = median((q[1] + q[3]) / 2.0 for q in numbers[:5])
        numbers = [q for q in numbers if abs((q[1] + q[3]) / 2.0 - column) <= 1.2 * size]
        if len(numbers) < fewest:
            continue
        step = median([b[2] - a[2] for a, b in zip(numbers, numbers[1:])] or [2.5 * size])
        kept = numbers[:1]
        for q in numbers[1:]:
            if q[2] - kept[-1][2] > 3.2 * step:
                break
            kept.append(q)
        # the item stands on the line of its count, on the side the item heading is
        line_of = lambda q: [w for w in W if w is not q and (not analysis or w[1] >= t[1] - 5.5 * size) and abs((w[2] + w[4]) / 2.0 - (q[2] + q[4]) / 2.0) <= 0.45 * step]
        near_heads = [w for w in W if abs(w[2] - head[2]) <= 0.8 * size and w is not head and abs(w[1] - head[1]) <= 60.0 * size]
        item_heads = [w for w in near_heads if _head(w[0]) in {"ITEM", "NAME", "DESCRIPTION", "TYPE", "LIBRARY", "PART", "FITTING", "LEGEND"}]
        to_the_right = (min(w[1] for w in item_heads) > head[1]) if item_heads else sum(
            1 for q in kept if any(0.0 < w[1] - q[3] <= 30.0 * size and re.search(r"[A-Za-z]{3}", w[0]) for w in line_of(q))) > 0.6 * len(kept) and not any(
            0.0 < q[1] - w[3] <= 40.0 * size and re.search(r"[A-Za-z]{4}", w[0]) for q in kept for w in line_of(q))
        codes = [w for w in near_heads if _head(w[0]) in {"ID", "CODE"}]
        starts: list[float] = []

        def runs_left_of(q):
            """The runs of words on the line of a count, leftwards from it."""
            out = []
            for line in _lines([w for w in line_of(q) if w[3] <= q[1] + 1.0], size):
                run: list[Any] = []
                for w in sorted(line, key=lambda w: -w[3]):
                    if run and run[-1][1] - w[3] > 2.0 * (w[4] - w[2]):
                        out.append(run[::-1])
                        run = []
                    run.append(w)
                out.append(run[::-1])
            return [r for r in out if any(re.search(r"[A-Za-z]{2}", w[0]) for w in r)]

        if not to_the_right:       # the items start down one edge; what stands elsewhere on the line is the plan beside the table
            firsts = [r[0][1] for q in kept for r in runs_left_of(q)]
            at_edge = {x: sum(1 for y in firsts if abs(x - y) <= 0.4 * size) for x in firsts}
            starts = [x for x, n in at_edge.items() if n == max(at_edge.values()) and n >= 0.6 * len(kept)]
        for q in kept:
            words_on = sorted(line_of(q), key=lambda w: (round((w[2] + w[4]) / 2.0 / (0.5 * size)), w[1]))
            if to_the_right:
                texts, edge = [], q[3]
                for w in sorted(words_on, key=lambda w: w[1]):
                    if w[1] >= q[3] - 1.0:
                        if w[1] - edge > 14.0 * size:
                            break
                        texts.append(w)
                        edge = max(edge, w[3])
            else:      # leftwards from the count: the first words met, up to the first wide space
                runs = []
                for line in _lines([w for w in words_on if w[3] <= q[1] + 1.0], size):
                    run: list[Any] = []
                    for w in sorted(line, key=lambda w: -w[3]):
                        if run and run[-1][1] - w[3] > 2.0 * (w[4] - w[2]):
                            break
                        run.append(w)
                    runs.append(run[::-1])
                at = (q[2] + q[4]) / 2.0
                wordy = [r for r in runs if any(re.search(r"[A-Za-z]{2}", w[0]) for w in r)]
                own = min(wordy, key=lambda r: (round(abs((r[0][2] + r[0][4]) / 2.0 - at) / (0.7 * size)), -r[-1][3]), default=[])
                # an item written over two lines starts both at one edge
                on_edge = [r for r in runs_left_of(q) if any(abs(r[0][1] - x) <= 0.5 * size for x in starts)]
                texts = [w for r in on_edge for w in r] if on_edge else [w for r in runs if r is own or own and abs(r[0][1] - own[0][1]) <= 0.5 * size for w in r]
            texts = [w for line in _lines(texts, size) for w in sorted(line, key=lambda w: w[1])]
            texts = [w for w in texts if not (codes and abs(w[1] - codes[0][1]) <= size and re.fullmatch(r"[A-Z0-9]{1,5}", w[0]))]
            item = re.sub(r"^[A-Z]\d(?= [A-Z])", "", " ".join(w[0] for w in texts)).strip(" -.:")
            if (round(q[1], 1), round(q[2], 1)) in done:
                continue
            if re.search(r"[A-Za-z]{2}", item) and not re.match(r"(?i)(?:grand )?total\b", item) and int(q[0]) <= MOST_OF_ONE_ITEM:
                rows.append({"item": item, "count": int(q[0]), "group": group_of(item), "count_bbox": [round(v, 1) for v in q[1:]]})
                done.add((round(q[1], 1), round(q[2], 1)))
                read_as = read_as or not analysis
    return rows


def electrical_legend_quantities(pdf_path: str | Path) -> list[dict[str, Any]]:
    """The printed legend of each electrical sheet in the set: {"page_index", "rows"}. A sheet printed twice counts once."""
    import fitz

    from pb_residential_opening_heights import _upright
    from pb_shared_native_vector_inventory import shared_native_words

    found: list[dict[str, Any]] = []
    with fitz.open(pdf_path) as doc:
        for i, page in enumerate(doc):
            words = shared_native_words(page)
            if not any(_TITLE_RE.match(_head(str(w[4]))) for w in words):
                continue
            tokens = _upright(page, [(str(w[4]), tuple(float(v) for v in w[:4])) for w in words])
            rows = printed_quantities([(*b, t) for t, b in tokens])
            if len(rows) >= 3:
                found.append({"page_index": i, "rows": rows})
    return found


def totals_by_group(rows: Sequence[dict[str, Any]]) -> dict[str, int]:
    out: Counter[str] = Counter()
    for r in rows:
        out[r["group"]] += r["count"]
    return dict(out)


_LEVEL_RE = re.compile(r"\b(?:GROUND|FIRST|SECOND|UPPER|LOWER|BASEMENT|LEVEL \d|GF|FF|[12]F)\b")
_HOUSE_RE = re.compile(r"\b(?:TYPE|UNIT|DWELLING|HOUSE|TOWNHOUSE|LOT|DESIGN)\s*([A-Z0-9]{1,3})\b")


_ELECTRICAL_TITLE_RE = re.compile(r"\bELECTRICAL\b.*\b(?:PLAN|LAYOUT)\b", re.IGNORECASE)
_FLOOR_TITLE_RE = re.compile(r"\bFLOOR\b.*\bPLAN\b", re.IGNORECASE)
_NOT_A_TITLE_RE = re.compile(r"\b(?:LEGEND|REFER|SEE|NOTES?|INDICATED)\b", re.IGNORECASE)


def _whose(lines: Sequence[str], title: re.Pattern[str], other: re.Pattern[str] | None = None) -> tuple[str | None, str | None] | None:
    """The one storey and the one home a sheet's own title names, either of them alone, or None when it names neither or more than one."""
    from pb_residential_storey_footprints import _HOME_RE, _STOREY_RE

    storeys, homes = set(), set()
    for line in lines:
        text = " ".join(str(line).split())
        if len(text) > 60 or not title.search(text) or _NOT_A_TITLE_RE.search(text) or other is not None and other.search(text):
            continue
        storeys |= {m.upper() for m in _STOREY_RE.findall(text)}
        homes |= {" ".join(m.upper().split()) for m in _HOME_RE.findall(text)}
    if len(storeys) > 1 or len(homes) > 1 or not storeys | homes:
        return None
    return next(iter(storeys), None), next(iter(homes), None)


def sheets_of_this_plan(sheet_lines: dict[int, Sequence[str]], plan_lines: Sequence[str]) -> list[int]:
    """Of several electrical sheets, each titled for its own storey or home, the one titled for this floor plan. All of them unless that is plain."""
    pages = sorted(sheet_lines)
    whose = [_whose(sheet_lines[i], _ELECTRICAL_TITLE_RE) for i in pages]
    mine = _whose(plan_lines, _FLOOR_TITLE_RE, _ELECTRICAL_TITLE_RE)
    if len(pages) < 2 or mine is None or None in whose or len(set(whose)) != len(whose):
        return pages
    fits = [i for i, its in zip(pages, whose) if any(a and a == b for a, b in zip(its, mine)) and not any(a and b and a != b for a, b in zip(its, mine))]
    return fits if len(fits) == 1 else pages


def one_building_of_sheets(sheets: Sequence[Any], pages: Sequence[int]) -> bool:
    """True when the legends add up to one job: a single list, or one list to each level of the same building."""
    if len(pages) <= 1:
        return True
    titles = {int(s["page_index"]): str(s.get("title") or "").upper() for s in sheets or () if isinstance(s.get("page_index"), int)}
    levels = [tuple(_LEVEL_RE.findall(titles.get(p, ""))) for p in pages]
    houses = {tuple(_HOUSE_RE.findall(titles.get(p, ""))) for p in pages}
    return all(levels) and len(set(levels)) == len(pages) and len(houses) == 1
