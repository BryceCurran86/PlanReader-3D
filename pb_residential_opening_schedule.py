"""What a printed window or door schedule says of each tag besides its size: how it opens, its glass, its leaf, its fire rating.

An entry's words are those in its own band of the table, across for a table with one entry to a line and down for one with an entry to a column.
Only words that name a type are kept, so a column in the wrong order or a note beside the table says nothing.
"""
from __future__ import annotations

import re
from functools import lru_cache
from statistics import median
from typing import Any, Mapping, Sequence

TAG_RE = re.compile(r"-?(?:U\d+-)?((?:GF|FF|G|F|I|E|S|EX)?-?(?:W|D|WD|DR|SD|DT|WT|RD)[-.]?\d{1,3}[A-Z]?)")
_BARE_RE = re.compile(r"\d{1,2}[A-Z]?")
_HEAD_WORDS = {"NUMBER", "NO", "NO.", "MARK", "ID", "CODE", "TAG"}
_TITLE_RE = re.compile(r"\b(WINDOW|DOOR)S?\s+(?:(?:&|AND)\s+(?:WINDOW|DOOR)S?\s+)?(?:SCHEDULE|LIST)\b")

_OPENS = (("louvre", r"\bLOU?VRES?\b"), ("double hung", r"\bDOUBLE[- ]?HUNG\b|\bDH\b"), ("awning", r"\bAWNINGS?\b|\bAW\b"), ("casement", r"\bCASEMENT\b|\bCW\b"),
          ("bi-fold", r"\bBI-?\s?FOLD\w*\b"), ("stacker", r"\bSTACK(?:ER|ING)\b"), ("cavity slider", r"\bCAVITY\b"), ("sliding", r"\bSLID(?:ING|ER)\b|\bSW\b|\bSGW\b|\bSGD\b|\bSD\b"),
          ("roller", r"\bROLLER\s+(?:DOOR|SHUTTER)\b"), ("sectional", r"\bSECTIONAL\b|\bPANEL\s?LIFT\b"), ("pivot", r"\bPIVOT\b"),
          ("fixed", r"\bFIXED\b|\bFW\b"), ("hinged", r"\bHINGED?\b|\bSWING(?:ING)?\b"))
_GLASS = (("obscure", r"\bOBSCURED?\b|\bOPAQUE\b|\bFROST(?:ED)?\b|\bOBS\b|\bTRANSLUCENT\b"), ("clear", r"\bCLEAR\b"))
_BUILD = (("double glazed", r"\bDOUBLE[- ]?GLAZ(?:ED|ING)\b|\bDG\b|\bIGU\b"), ("single glazed", r"\bSINGLE\s+(?:CLEAR|GLAZ\w+)\b"),
          ("low-e", r"\bLOW[- ]?E\b"), ("laminated", r"\bLAMINATED\b"), ("toughened", r"\bTOUGHENED\b|\bTEMPERED\b"))
_LEAF = (("solid core", r"\bSOLID\s+CORE\b"), ("hollow core", r"\bHOLLOW\s+CORE\b"), ("glazed", r"\bGLAZED\b(?!\s+EXTERNAL)|\bGLASS\s+DOOR\b"),
         ("timber", r"\bTIMBER\b|\bWOOD\b"), ("aluminium", r"\bALUMINIUM\b"), ("steel", r"\bSTEEL\b(?!\s*;)"))
_FIRE_RE = re.compile(r"\bFRL\s*[:=]?\s*((?:-|\d{1,3})\s?/\s?\d{2,3}\s?/\s?\d{2,3})|(?<![\w/])(-/\d{2,3}/\d{2,3})\b|\bFD\s?(30|60|90|120)\b|\b(\d{2,3})\s?MIN\w*\s+FIRE", re.IGNORECASE)
FEWEST_ENTRIES = 3


def tag_key(text: Any) -> str:
    """W1, W01 and W-01 are one tag."""
    m = re.fullmatch(r"([A-Z]+)0*(\d+[A-Z]?)", re.sub(r"[^A-Z0-9]", "", str(text or "").upper()))
    return m.group(1) + m.group(2) if m else ""


def _first(kinds: Sequence[tuple[str, str]], text: str) -> str | None:
    return next((name for name, pattern in kinds if re.search(pattern, text)), None)


def what_it_says(text: str) -> dict[str, Any]:
    """The kinds named in the words of one entry."""
    t = " ".join(str(text).upper().split())
    out: dict[str, Any] = {"opens": _first(_OPENS, t), "glass": _first(_GLASS, t), "leaf": _first(_LEAF, t),
                           "glazing": ", ".join(name for name, p in _BUILD if re.search(p, t)) or None}
    fire = _FIRE_RE.search(t)
    if fire:
        out["fire_rating"] = re.sub(r"\s+", "", next(g for g in fire.groups() if g))
    if re.search(r"\bFLY\s?SCREENS?\b", t) and not re.search(r"\bNO\s+FLY\s?SCREENS?\b", t):
        out["flyscreen"] = True
    return {k: v for k, v in out.items() if v}


def _of_a_window(tag: str, said: dict[str, Any]) -> dict[str, Any]:
    """A window has a frame where a door has a leaf."""
    if re.match(r"[A-Z]*W\d", tag) and not tag.startswith("WD") and "leaf" in said:
        leaf = said.pop("leaf")
        if leaf in ("timber", "aluminium", "steel"):
            said["frame"] = leaf
    return said


def entries_on(words: Sequence[Sequence[Any]], *, headed: bool = False) -> dict[str, dict[str, Any]]:
    """{tag: what it says} from every table of tags on a sheet, whose words are given as the sheet is read."""
    toks = [(str(w[4]).strip().upper(), *map(float, w[:4])) for w in words if str(w[4]).strip()]
    tags = [(tag_key(m.group(1)), t) for t in toks if (m := TAG_RE.fullmatch(t[0])) and tag_key(m.group(1))]
    lines: dict[int, list[Any]] = {}
    for t in toks:
        lines.setdefault(round(t[2] / 3.0), []).append(t)
    # numbers under a heading, on a table titled for one kind
    for head in (t for t in toks if t[0] in _HEAD_WORDS):
        above = " ".join(t[0] for t in sorted((t for t in toks if 0 < head[2] - t[2] <= 60.0 and head[1] - 60.0 <= t[1] <= head[1] + 260.0), key=lambda t: (round(t[2]), t[1])))
        m = _TITLE_RE.search(above)
        if m:
            numbers = [(tag_key(m.group(1)[0] + t[0]), t) for t in toks if _BARE_RE.fullmatch(t[0]) and abs((t[1] + t[3]) - (head[1] + head[3])) <= 24.0 and 0 < t[2] - head[2] <= 500.0]
            tags += numbers if len(numbers) >= FEWEST_ENTRIES else []
    found: dict[str, dict[str, Any]] = {}
    unsure: set[str] = set()

    def say(tag: str, band: Sequence[Any]) -> None:
        said = _of_a_window(tag, what_it_says(" ".join(t[0] for t in sorted(band, key=lambda t: (round(t[2]), t[1])))))
        if found.setdefault(tag, said) != said:
            unsure.add(tag)

    def together(at: int) -> list[list[Any]]:
        groups: list[list[Any]] = []
        for tag in sorted(tags, key=lambda g: g[1][at]):
            if groups and abs(groups[-1][-1][1][at] - tag[1][at]) <= 3.0:
                groups[-1].append(tag)
            else:
                groups.append([tag])
        return [g for g in groups if len({t for t, _w in g}) >= FEWEST_ENTRIES]

    table_words = {"HEIGHT", "WIDTH", "TYPE", "GLASS", "GLAZING", "FRAME", "FINISH", "SIZE", "NOTES", "LOCATION", "HARDWARE", "REMARKS", "DESCRIPTION", "SURFACES", "QTY", "COUNT", "LEAF", "OPERATION", "COMMENTS", "MARKER", "VIEW"}
    for group in together(1):                                       # one below another: each has the line it stands on
        group = sorted(group, key=lambda g: g[1][2])
        steps = [b[1][2] - a[1][2] for a, b in zip(group, group[1:]) if b[1][2] - a[1][2] > 2.0]
        if not steps:
            continue
        step, x = median(steps), group[0][1][1]
        heads = {t[0] for t in toks if 0 < group[0][1][2] - t[2] <= max(60.0, 1.5 * step) and x - 40.0 <= t[1] <= x + 700.0} & table_words
        if len(heads) < 2 and not headed:
            continue
        for tag, w in group:
            mid = (w[2] + w[4]) / 2.0
            near = [abs((g[1][2] + g[1][4]) / 2.0 - mid) for g in group if g[1] is not w and abs((g[1][2] + g[1][4]) / 2.0 - mid) > 2.0]
            half = min(min(near, default=step), step) / 2.0
            others = [g[1][1] for g in tags if g[1][1] > w[1] + 60.0 and abs(g[1][2] - w[2]) <= 3.0 and g[0] != tag]
            say(tag, [t for t in toks if abs((t[2] + t[4]) / 2.0 - mid) < half and w[1] - 1.0 <= t[1] < min(others, default=1e9)])
    for group in together(2):                                       # side by side: each has the column it heads
        group = sorted(group, key=lambda g: g[1][1])
        centres = [(g[1][1] + g[1][3]) / 2.0 for g in group]
        step = median([b - a for a, b in zip(centres, centres[1:])] or [0.0])
        y = group[0][1][2]
        heads = [t for t in toks if t[0] in table_words and t[1] < group[0][1][1] and 0 < t[2] - y <= 400.0]
        if step < 25.0 or len({t[0] for t in heads}) < 2:
            continue
        below = [g[1][2] for g in tags if g[1][2] > y + 15.0 and g[1][1] <= group[-1][1][3]]
        end = min([*below, max(t[4] for t in heads) + 12.0])
        for (tag, _w), c in zip(group, centres):
            say(tag, [t for t in toks if y - 2.0 <= t[2] < end and abs((t[1] + t[3]) / 2.0 - c) < step / 2.0])
    return {t: v for t, v in found.items() if t not in unsure}


@lru_cache(maxsize=8)
def _sheets(path: str, _changed: float) -> tuple[tuple[int, dict[str, dict[str, Any]], frozenset[str]], ...]:
    """(sheet, its entries, the home it is titled for) for every sheet with a schedule."""
    import fitz

    from pb_residential_opening_heights import _home_of_the_sheet
    from pb_shared_native_vector_inventory import page_text

    out = []
    with fitz.open(path) as doc:
        for i, page in enumerate(doc):
            words = page_text(page, "words") or ()
            said = {str(w[4]).upper().strip(":.") for w in words}
            if not said & {"SCHEDULE", "SCHEDULES", "LIST"} or not said & {"WINDOW", "WINDOWS", "DOOR", "DOORS", "GLAZING", "OPENING"}:
                continue
            if page.rotation:
                words = [(*(fitz.Rect(w[:4]) * page.rotation_matrix).normalize(), *w[4:]) for w in words]
            entries = entries_on(words)
            if len(entries) >= FEWEST_ENTRIES:
                out.append((i, entries, frozenset(_home_of_the_sheet(page, ""))))
    return tuple(out)


@lru_cache(maxsize=64)
def _home_of_the_plan(path: str, _changed: float, page_index: int) -> frozenset[str]:
    import fitz

    from pb_residential_opening_heights import _home_of_the_sheet

    with fitz.open(path) as doc:
        return frozenset(_home_of_the_sheet(doc[page_index], "", "FLOOR PLAN"))


def _sheets_for(path: Any, page_index: int, plans: Sequence[int]) -> list[tuple[int, dict[str, dict[str, Any]]]]:
    """The schedules for one plan: its own sheet's table first, none printed on another plan, and none titled for another home."""
    from pathlib import Path

    changed = Path(path).stat().st_mtime
    home = _home_of_the_plan(str(path), changed, page_index)
    # a plan that only prints its tags has no table of its own
    sheets = [(i, rows) for i, rows, of in _sheets(str(path), changed) if (i not in set(plans) or i == page_index and sum(map(bool, rows.values())) >= FEWEST_ENTRIES) and not (home and of and home != of)]
    if any(i == page_index for i, _rows in sheets):
        sheets = [s for s in sheets if s[0] == page_index]
    return sheets


@lru_cache(maxsize=8)
def _tags_printed(path: str, _changed: float, plans: tuple[int, ...]) -> tuple[str, ...]:
    import fitz

    from pb_shared_native_vector_inventory import shared_native_words

    with fitz.open(path) as doc:
        return tuple({str(w[4]).strip().upper() for i in plans for w in shared_native_words(doc[i]) if TAG_RE.fullmatch(str(w[4]).strip().upper())})


def listed_tags(path: Any, page_index: int, plans: Sequence[int]) -> tuple[list[str], list[str]]:
    """The tags this plan's schedules list, and the tags printed on any floor plan of the set."""
    from pathlib import Path

    return ([t for _i, rows in _sheets_for(path, page_index, plans) for t in rows], list(_tags_printed(str(path), Path(path).stat().st_mtime, tuple(plans))))


def schedule_for(path: Any, page_index: int, plans: Sequence[int] = ()) -> dict[str, dict[str, Any]]:
    """{tag: {..., schedule_page}} for one plan. Tables that disagree on a tag say nothing of it."""
    sheets = _sheets_for(path, page_index, plans)
    out: dict[str, dict[str, Any]] = {}
    unsure: set[str] = set()
    for i, rows in sheets:
        for tag, said in rows.items():
            held = out.setdefault(tag, {**said, "schedule_page": i + 1})
            if {k: v for k, v in held.items() if k != "schedule_page"} != said:
                unsure.add(tag)
    return {t: v for t, v in out.items() if t not in unsure and len(v) > 1}


def drawn_types(rows: Mapping[str, Mapping[str, Any]], tokens: Sequence[tuple[str, Sequence[float]]]) -> dict[str, dict[str, Any]]:
    """{tag: how it opens} from a schedule that draws each window and door, by what is lettered inside its frame: AW, CW, SD, FG."""
    out: dict[str, dict[str, Any]] = {}
    for tag, row in rows.items():
        f = row.get("frame_pdf_pts")
        if not f or not TAG_RE.fullmatch(tag):
            continue
        inside = " ".join(str(t).upper() for t, b in tokens if f[0] <= (b[0] + b[2]) / 2.0 <= f[2] and f[1] <= (b[1] + b[3]) / 2.0 <= f[3])
        said = {k: v for k, v in what_it_says(inside).items() if k in ("opens", "glass", "fire_rating")}
        fixed = bool(re.search(r"\bFG\b|\bFIXED\s+GLASS\b", inside))
        if tag_key(tag).lstrip("GFIESX-").startswith("W"):
            if fixed:
                said.setdefault("opens", "fixed")
        elif fixed and "LEAF" not in inside:
            said["leaf"] = "glazed"
        if said:
            out[tag_key(tag)] = said
    return out


def say_on_openings(openings: Sequence[dict[str, Any]], schedule: Mapping[str, Mapping[str, Any]], tags: Mapping[str, Any] | None = None) -> int:
    """Put what the schedule says of its tag on each opening. ``tags`` gives the tag of an opening with none beside it. How many it named."""
    named = 0
    for o in openings:
        entry = next((schedule[k] for part in re.split(r"[\s/,]+", str(o.get("label") or (tags or {}).get(str(o.get("opening_id"))) or "").upper()) if (k := tag_key(part)) in schedule), None)
        if entry:
            o["schedule"] = dict(entry)
            named += 1
    return named


__all__ = ["drawn_types", "entries_on", "say_on_openings", "listed_tags", "schedule_for", "tag_key", "what_it_says"]
