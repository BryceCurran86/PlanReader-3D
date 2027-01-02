"""Sheets drawn in feet and inches, put into millimetres so the one plan reading can measure them.

American plans, and many Canadian ones, print 1/4" = 1'-0" and 12'-6 1/2" where the reading looks for 1:50 and 3823. Nothing here measures
anything: each printed size is written again in millimetres in the same place on a temporary copy, and every line of the drawing stays as it
was. A sheet that is not plainly in feet and inches is never touched, so a metric set is read from its own file.
"""
from __future__ import annotations

import math
import re
from collections.abc import Iterable, Mapping, Sequence
from contextlib import contextmanager
from contextvars import ContextVar
from fractions import Fraction
from typing import Any, Optional

MM_PER_INCH = 25.4
LONGEST_LABEL = 44                     # lettering longer than this is a sentence, and a sentence keeps its own units
FEWEST_CALLOUTS = 3                    # 3068 beside one door may be anything; beside three it is how the sheet gives its sizes
LEAST_SLIDER_HEIGHT_MM = 1800.0
FEWEST_SIZES = 8                       # feet-and-inches sizes on a sheet that prints no scale in feet
IMPERIAL_SCALES = (12, 16, 24, 32, 48, 64, 96, 128, 192, 120, 240, 360, 480, 600)
_MARKS = str.maketrans({"\u2019": "'", "\u2018": "'", "\u2032": "'", "\u00b4": "'", "\u201d": '"', "\u201c": '"', "\u2033": '"', "\u2013": "-",
                        "\u2014": "-", "\u2212": "-", "\u00a0": " ", "\u2044": "/", "\u00d7": "x"})
_ONE_SIGN = {"\u00bd": "1/2", "\u00bc": "1/4", "\u00be": "3/4", "\u215b": "1/8", "\u215c": "3/8", "\u215d": "5/8", "\u215e": "7/8"}
_FRACTION = r"(?:1/2|[13]/4|[1357]/8|(?:1[135]|[13579])/16)"
# "10 1/2", and "101/2" where the drafting program closed the gap
_INCHES = rf"(?:\d{{1,2}}(?:[ -]{{0,2}}{_FRACTION})|{_FRACTION}|\d{{1,2}})"
# the degree sign keeps a surveyor's bearing (12°34'50") from being a length
_FEET_RE = re.compile(rf"(?<![\d./\u00b0'])(?<!\u00b0 )(\d{{1,3}}) ?'(?!')(?: ?-? ?({_INCHES}) ?(?:\"|''))?(?![\d\"'])")
_INCHES_RE = re.compile(rf"(?<![\d./'\u00b0-])({_INCHES}) ?\"(?![\d\"])")
_SCALE_RE = re.compile(rf"(?<![\d./])({_INCHES})\s*(?:\"|'')\s*[=:]\s*(\d{{1,3}})\s*'(?:\s*-?\s*0{{1,2}}\s*(?:\"|''))?(?![\d/])")
_METRIC_SCALE_RE = re.compile(r"(?<![\d:])1\s*:\s*(?:20|25|50|75|100|125|150|200|250|500)\b(?!\s*:\s*\d)")
_METRIC_BESIDE_RE = re.compile(r"\s*[\[(]\s*(\d{2,5})(?:\s*mm)?\s*[\])]", re.IGNORECASE)
# a roof slope: 10/12, 10" / 12", 8:12 or 6 IN 12; the run is always 12 in American drawing
_SLOPE_RE = re.compile(rf"(?<![\d./:'-])(\d{{1,2}}(?:\.\d)?(?: ?{_FRACTION})?)\s*\"?\s*(?:/|:|\bIN\b)\s*12(?:\s*\"|(?![\d./:'-]))", re.IGNORECASE)
_SQUARE_FEET_RE = re.compile(r"(?<![\d.,])(\d{1,3}(?:,\d{3})+|\d{1,6})(\.\d{1,2})?\s*(?:SQ\.?\s*F(?:EE)?T\.?|S\.F\.|SQ\.?\s*FT|SF|FT\u00b2|FT2)(?![A-Z])", re.IGNORECASE)
_DECIMAL_FEET_RE = re.compile(r"(?<![\d.,])(\d{1,3}(?:\.\d{1,3})?)\s*(?:FT\.?|FEET)(?![A-Z\u00b2\d])|(?<![\d.,])(\d{1,3}\.\d{1,3})'(?!['\d])", re.IGNORECASE)
_FEET_LEFT_OPEN_RE = re.compile(r"(\d{1,3}) ?' ?-? ?(\d{1,4})")          # feet and inches with no inch mark after them
_UNDER_RE = re.compile(r"(2|4|8|16) ?\"")
_A_NAME_RE = re.compile(r"[A-Za-z][A-Za-z .,:&/()'-]{1,30}")         # words with no number in them
MM2_PER_SQUARE_FOOT = 304.8 * 304.8
# 3068 is a door 3'-0" wide and 6'-8" high; 2040 DH a window 2'-0" by 4'-0"
_CALLOUT_RE = re.compile(r"(?<![\d.,'/-])(1\d|[1-9])([02468])([1-9])([02468])(?![\d.,'/\"]|-\d)(\s*(?:DH|SH|FX|FIX(?:ED)?|CSMT|CS|AWN?|SL|SLDR?|SGD|HS|TR|PKT|BF|BI-?FOLD|OHD|O\.H\.D\.?)\b)?", re.IGNORECASE)


def plain(text: str) -> str:
    """The same words with one kind of foot mark, inch mark and fraction."""
    text = text.translate(_MARKS)
    for sign, spelled in _ONE_SIGN.items():
        text = re.sub(rf"(?<=\d) ?{sign}", " " + spelled, text).replace(sign, spelled)
    return text


def inches(text: Optional[str]) -> float:
    m = re.fullmatch(rf"(?:(\d{{1,2}})[ -]{{0,2}})?({_FRACTION})|(\d{{1,2}})", (text or "").strip())
    return float(sum(Fraction(p) for p in m.groups() if p)) if m else 0.0


def length_mm(text: str) -> Optional[float]:
    """Millimetres of one printed size, or None when it is not a size in feet or inches."""
    said = plain(text).strip()
    if m := _FEET_RE.fullmatch(said):
        odd = inches(m.group(2))
        return (int(m.group(1)) * 12 + odd) * MM_PER_INCH if odd < 12 else None
    m = _INCHES_RE.fullmatch(said)
    return inches(m.group(1)) * MM_PER_INCH if m else None


def scale_ratio(text: str) -> Optional[int]:
    """The N of 1:N for a scale printed as 1/4" = 1'-0"."""
    m = _SCALE_RE.search(plain(text))
    drawn = inches(m.group(1)) if m else 0.0
    return round(int(m.group(2)) * 12 / drawn) if drawn and int(m.group(2)) else None


def _is_a_callout(text: str) -> bool:
    # two windows side by side have their sizes on one line: "2646 SH 2646 SH"
    return bool(re.fullmatch(r"[^\w\[]*(?:\(\d\)\s*)?(?:" + _CALLOUT_RE.pattern + r"\W*){1,3}", plain(text).strip(), re.IGNORECASE))


def in_millimetres(text: str, *, callouts: bool = True) -> str:
    """One label of a sheet in feet and inches with every scale and size in it written the metric way. Sentences are left alone."""
    said = plain(text)

    def scale(m: re.Match) -> str:
        drawn = inches(m.group(1))
        return f"1:{round(int(m.group(2)) * 12 / drawn)}" if drawn and int(m.group(2)) else m.group(0)

    def callout(m: re.Match) -> str:
        alone = not m.group(5)
        if alone and 1990 <= int(m.group(0)) <= 2035:
            return m.group(0)                                                                  # a year
        wide, high = ((int(a) * 12 + int(b)) * MM_PER_INCH for a, b in (m.group(1, 2), m.group(3, 4)))
        if "SGD" in (m.group(5) or "").upper() and high < LEAST_SLIDER_HEIGHT_MM:
            return m.group(0)                                                                  # nobody walks through it: not a size in feet
        return f"{wide:.0f}x{high:.0f}{m.group(5) or ''}"

    def slope(m: re.Match) -> str:
        rise = sum(float(Fraction(p)) for p in re.split(r" +", re.sub(rf"(?<=\d)(?={_FRACTION}$)", " ", m.group(1))) if p)
        return f"{math.degrees(math.atan2(rise, 12.0)):.2f}\u00b0" if 0 < rise <= 24 else m.group(0)

    def area(m: re.Match) -> str:
        return f"{float(m.group(1).replace(',', '') + (m.group(2) or '')) * MM2_PER_SQUARE_FOOT / 1e6:.2f} m\u00b2"

    said = _SQUARE_FEET_RE.sub(area, _SCALE_RE.sub(scale, said))
    if re.search(r"[A-Z]{3}", said) is None or re.search(r"\b(?:PITCH|SLOPE|ROOF)\b", said, re.IGNORECASE):
        said = _SLOPE_RE.sub(slope, said)
    if len(said.strip()) > LONGEST_LABEL:
        return said
    if callouts and _is_a_callout(said):
        return _CALLOUT_RE.sub(callout, said)
    said = _DECIMAL_FEET_RE.sub(lambda m: f"{float(m.group(1) or m.group(2)) * 12 * MM_PER_INCH:.0f}", said)
    # where the metric size is printed beside it, that is the size
    out, at = [], 0
    for m in sorted([*_FEET_RE.finditer(said), *_INCHES_RE.finditer(said)], key=lambda m: m.start()):
        if m.start() < at or (mm := length_mm(m.group(0))) is None:
            continue
        beside = _METRIC_BESIDE_RE.match(said, m.end())
        if beside and abs(float(beside.group(1)) - mm) <= max(7.0, 0.01 * mm):
            out += [said[at:m.start()], beside.group(1)]
            at = beside.end()
        else:
            out += [said[at:m.start()], f"{mm:.0f}"]
            at = m.end()
    return "".join([*out, said[at:]])


def _raised(line: Mapping[str, Any]) -> int:
    """How many characters at the end of a line stand higher than those it starts with: the top number of a fraction."""
    chars = [c for span in line["spans"] for c in span["chars"]]
    while chars and chars[-1]["c"].isspace():
        chars.pop()
    if len(chars) < 2:
        return 0
    dx, dy = line["dir"]
    size = max(span["size"] for span in line["spans"])

    def up(c: Mapping[str, Any]) -> float:          # how far above the first character's baseline, whichever way the line reads
        return (c["origin"][0] - chars[0]["origin"][0]) * dy - (c["origin"][1] - chars[0]["origin"][1]) * dx

    n = 0
    while n < len(chars) - 1 and chars[-1 - n]["c"].isdigit() and up(chars[-1 - n]) > 0.15 * size:
        n += 1
    return n


def _fraction_split(inch_digits: str, raised: int, below: int) -> Optional[tuple[int, int]]:
    """"71" over 2 is 7 1/2. Where the height of the digits does not say, only when there is one way to read it."""
    def fits(a: str, b: str) -> bool:
        return bool(a and b) and int(a) < 12 and a == str(int(a)) and b == str(int(b)) and int(b) % 2 == 1 and int(b) < below

    cuts = [len(inch_digits) - raised] if raised else list(range(1, len(inch_digits)))
    ways = [(int(inch_digits[:k]), int(inch_digits[k:])) for k in cuts if fits(inch_digits[:k], inch_digits[k:])]
    return ways[0] if len(ways) == 1 else None


def _with_stacked_fractions(lines: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Drawing programs set 8'-7 1/2" with its fraction stacked, and it is kept in the file in pieces: 8'-71 and 2", or 8'-7 and 1 and 2"."""
    def near(a: Mapping[str, Any], b: Mapping[str, Any]) -> bool:
        (x0, y0, x1, y1), (u0, v0, u1, v1), reach = a["bbox"], b["bbox"], 0.5 * a["size"]
        return abs(a["dir"][0] - b["dir"][0]) < 0.01 and u0 <= x1 + reach and u1 >= x0 - reach and v0 <= y1 + reach and v1 >= y0 - reach

    out, n = [], 0
    while n < len(lines):
        line, taken = lines[n], 1
        start = _FEET_LEFT_OPEN_RE.fullmatch(plain(line["text"]).strip())
        rest = [plain(x["text"]).strip() for x in lines[n + 1:n + 3]]
        found: Optional[tuple[int, int, int]] = None
        if start and rest and (m := _UNDER_RE.fullmatch(rest[0])) and near(line, lines[n + 1]):
            if split := _fraction_split(start.group(2), line["raised"], int(m.group(1))):
                found, taken = (*split, int(m.group(1))), 2
        elif start and len(rest) == 2 and rest[0].isdigit() and int(start.group(2)) < 12 and (m := _UNDER_RE.fullmatch(rest[1])) and near(line, lines[n + 1]) and near(line, lines[n + 2]):
            if int(rest[0]) % 2 and int(rest[0]) < int(m.group(1)):
                found, taken = (int(start.group(2)), int(rest[0]), int(m.group(1))), 3
        if start and found:
            boxes = [x["bbox"] for x in lines[n:n + taken]]
            line = {**line, "text": f"{start.group(1)}'-{found[0]} {found[1]}/{found[2]}\"",
                    "bbox": (min(b[0] for b in boxes), min(b[1] for b in boxes), max(b[2] for b in boxes), max(b[3] for b in boxes))}
        out.append(line)
        n += taken
    return out


def _lines(page: Any) -> list[dict[str, Any]]:
    """Each run of lettering with its words, its place, its height and which way it reads."""
    import fitz

    out = []
    for block in page.get_text("rawdict", flags=fitz.TEXTFLAGS_DICT & ~fitz.TEXT_PRESERVE_IMAGES).get("blocks", ()):
        for line in block.get("lines", ()):
            text = "".join(c["c"] for s in line["spans"] for c in s["chars"])
            if text.strip():
                out.append({"text": text, "bbox": tuple(line["bbox"]), "dir": tuple(line["dir"]), "size": max(s["size"] for s in line["spans"]),
                            "raised": _raised(line) if "'" in text or "\u2019" in text or "\u2032" in text else 0})
    return _with_stacked_fractions(out)


def _metric_printed_below(lines: list[dict[str, Any]]) -> dict[int, str]:
    """On a sheet in both, [2640] under 8'-8" is that size in millimetres: the size takes it and the bracket goes."""
    out: dict[int, str] = {}
    for size, below in zip(lines, lines[1:]):
        mm, m = length_mm(size["text"]), _METRIC_BESIDE_RE.fullmatch(plain(below["text"]))
        if mm is not None and m and abs(float(m.group(1)) - mm) <= max(7.0, 0.01 * mm):
            out[id(size)], out[id(below)] = m.group(1), ""
    return out


def drawn_in_feet(texts: Iterable[str]) -> bool:
    """Whether a sheet is in feet and inches: it prints such a scale, or plenty of such sizes and no metric scale."""
    said = [plain(t) for t in texts]
    if any(_SCALE_RE.search(t) for t in said):
        return True
    if any(_METRIC_SCALE_RE.search(t) for t in said):
        return False
    return sum(1 for t in said if "-" in t and _FEET_RE.fullmatch(t.strip()) and length_mm(t) is not None) >= FEWEST_SIZES


def _write(page: Any, line: dict[str, Any], text: str) -> None:
    """``text`` where ``line`` stood: centred on it, read the same way, no longer than it was."""
    import fitz

    font = fitz.Font("helv")
    dx, dy = line["dir"]
    x0, y0, x1, y1 = line["bbox"]
    level = abs(dx) >= abs(dy)
    room, high = (x1 - x0, y1 - y0) if level else (y1 - y0, x1 - x0)
    size = min(line["size"], max(room, 2.0) / max(font.text_length(text, 1.0), 1e-6) * 1.15)
    long = font.text_length(text, size)
    cx, cy = (x0 + x1) / 2, (y0 + y1) / 2
    # the baseline runs a third of a letter below the middle, whichever way the words are turned
    start = fitz.Point(cx - dx * long / 2 - dy * size * 0.35, cy - dy * long / 2 + dx * size * 0.35)
    page.insert_text(start, text, fontname="helv", fontsize=size, morph=(start, fitz.Matrix(dx, -dy, dy, dx, 0, 0)))


def _rewrite(page: Any, lines: list[dict[str, Any]], again: list[tuple[dict[str, Any], str]]) -> None:
    """Each line of ``again`` in its new words. New lettering goes to the end of the page, so the name printed just before a size goes with it:
    "PATIO" is still followed by its area for whoever reads the page in order."""
    import fitz

    new = {id(line): said for line, said in again}
    for name, size in zip(lines, lines[1:]):
        said = name["text"].strip()
        if id(size) in new and id(name) not in new and _A_NAME_RE.fullmatch(said) and abs(name["dir"][0] - size["dir"][0]) < 0.01:
            new[id(name)] = said
    moved = [line for line in lines if id(line) in new]
    for line in moved:
        x0, y0, x1, y1 = line["bbox"]
        in_x, in_y = 0.12 * (x1 - x0) if abs(line["dir"][1]) > 0.5 else 0.0, 0.25 * (y1 - y0) if abs(line["dir"][0]) > 0.5 else 0.0
        page.add_redact_annot(fitz.Rect(x0 + in_x, y0 + in_y, x1 - in_x, y1 - in_y), fill=False, cross_out=False)
    page.apply_redactions(images=fitz.PDF_REDACT_IMAGE_NONE, graphics=fitz.PDF_REDACT_LINE_ART_NONE)
    for line in moved:
        if new[id(line)]:
            _write(page, line, new[id(line)])


def _is_a_room(text: str) -> bool:
    from pb_residential_ingestion_suite import _OUTLINED_ROOM_RE

    return bool(_OUTLINED_ROOM_RE.fullmatch(text))


def sheets_in_millimetres(payload: bytes, country: Optional[str] = None) -> tuple[bytes, dict[int, dict[str, Any]]]:
    """The document with the sizes on each feet-and-inches sheet written in millimetres, and how many on each. Other sheets are untouched.

    The room names of a set in feet, or of ``country`` where that is known, are written as the reading knows them; ``room_names`` says
    what the plan calls each.
    """
    import fitz

    from pb_overseas_drawn_titles import floor_plan_by_its_drawn_title
    from pb_overseas_room_names import kind_of_room, known_name, meaning_one_thing
    from pb_plan_drawn_twice_on_a_sheet import sizes_onto_the_named_plan

    changed: dict[int, dict[str, int]] = {}
    told: list[tuple[str, str]] = []
    with fitz.open(stream=payload, filetype="pdf") as doc:
        sheets = {page.number: _lines(page) for page in doc}
        in_feet = {n for n, lines in sheets.items() if drawn_in_feet(line["text"] for line in lines)}
        words_of = country if country in ("US", "CA", "GB", "NZ") else "US" if in_feet else None
        for page in doc if in_feet or words_of else ():
            lines = sheets[page.number]
            # the other sheets of the set are in feet too, unless they print a metric scale
            metric = not in_feet or page.number not in in_feet and any(_METRIC_SCALE_RE.search(plain(line["text"])) for line in lines)
            names = {id(line): now for line in lines if (now := known_name(line["text"], words_of))}
            callouts = page.number in in_feet and sum(_is_a_callout(line["text"]) for line in lines) >= FEWEST_CALLOUTS
            again = [(line, new) for line in lines if (new := names.get(id(line)) or (
                plain(line["text"]) if metric else in_millimetres(line["text"], callouts=callouts))) != plain(line["text"])]
            if page.number in in_feet and (both := _metric_printed_below(lines)):
                again = [(line, new) for line, new in again if id(line) not in both] + [(line, both[id(line)]) for line in lines if id(line) in both]
            if not again:
                continue
            _rewrite(page, lines, again)
            changed[page.number] = {"sizes_written_in_mm": len(again) - len(names)}
            if names:
                told += [(names[id(line)], line["text"]) for line in lines if id(line) in names]
                changed[page.number]["room_names"] = {names[id(line)]: " ".join(line["text"].split()).upper() for line, _new in again if id(line) in names}
            if page.number in in_feet and sizes_onto_the_named_plan(page, _lines(page), _is_a_room, _write):
                changed[page.number]["plan_drawn_twice"] = True
            elif page.number in in_feet and floor_plan_by_its_drawn_title(page, _lines(page), _is_a_room, _rewrite):
                changed[page.number]["titles_drawn_as_lines"] = True
        own_word = meaning_one_thing(told, (line["text"] for lines in sheets.values() for line in lines)) if told else set()
        for c in changed.values():
            if "room_names" in c and not (kept := {known: said for known, said in c["room_names"].items() if kind_of_room(known) in own_word}):
                del c["room_names"]
            elif "room_names" in c:
                c["room_names"] = kept
        return (doc.tobytes(garbage=3, deflate=True), changed) if changed else (payload, changed)


_IN_FEET: ContextVar[bool] = ContextVar("reading_a_set_drawn_in_feet", default=False)


@contextmanager
def set_drawn_in_feet():
    """While a set with feet-and-inches sheets is read: its usual scales are 1:48 and 1:96, not 1:50 and 1:100."""
    token = _IN_FEET.set(True)
    try:
        yield
    finally:
        _IN_FEET.reset(token)


_COUNTRY: ContextVar[Optional[str]] = ContextVar("country_of_the_plans", default=None)


@contextmanager
def plans_from(country: Optional[str]):
    """While the plans of a job in ``country`` are read, for the room names used there."""
    token = _COUNTRY.set(country)
    try:
        yield
    finally:
        _COUNTRY.reset(token)


def country_of_the_plans() -> Optional[str]:
    return _COUNTRY.get()


def reading_feet() -> bool:
    return _IN_FEET.get()


def usual_scales(metric: Sequence[int]) -> tuple[int, ...]:
    """The scales a drawing may be at: the metric ones, or for a set drawn in feet the ones an American scale rule has."""
    return tuple(sorted(IMPERIAL_SCALES)) if _IN_FEET.get() else tuple(metric)


class ScalePattern:
    """A pattern for printed scales that also knows the American ones, and looks for them only while a set drawn in feet is read."""

    def __init__(self, before: str, metric: str, after: str, flags: int = 0) -> None:
        self._metric = re.compile(f"{before}({metric}){after}", flags)
        self._feet = re.compile(f"{before}({'|'.join(str(n) for n in sorted(IMPERIAL_SCALES, reverse=True))}){after}", flags)

    def _now(self) -> re.Pattern:
        return self._feet if _IN_FEET.get() else self._metric

    def search(self, text: str, *at: int) -> Optional[re.Match]:
        return self._now().search(text, *at)

    def match(self, text: str, *at: int) -> Optional[re.Match]:
        return self._now().match(text, *at)

    def fullmatch(self, text: str, *at: int) -> Optional[re.Match]:
        return self._now().fullmatch(text, *at)

    def finditer(self, text: str) -> Iterable[re.Match]:
        return self._now().finditer(text)

    def findall(self, text: str) -> list[Any]:
        return self._now().findall(text)


def feet_and_inches(mm: float, nearest: int = 16) -> str:
    """A length for a customer who works in feet: 3823 is 12'-6 1/2"."""
    parts = round(abs(mm) / MM_PER_INCH * nearest)
    feet, left = divmod(parts, 12 * nearest)
    whole, over = divmod(left, nearest)
    odd = Fraction(over, nearest)
    said = f"{whole} {odd}" if odd and (whole or feet) else str(odd) if odd else str(whole)
    sign = "-" if mm < 0 and parts else ""
    return f"{sign}{feet}'-{said}\"" if feet else f'{sign}{said}"'


__all__ = ["ScalePattern", "drawn_in_feet", "feet_and_inches", "in_millimetres", "length_mm", "plans_from", "reading_feet", "scale_ratio", "set_drawn_in_feet",
           "sheets_in_millimetres", "usual_scales"]
