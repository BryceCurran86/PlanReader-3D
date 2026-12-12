"""Layout-neutral reader for a printed area table that proves itself by its own total.

A builder's area table ("GARAGE AREA: 36.40m2 ... TOTAL FLOOR AREA: 297.50m2") carries its own completeness proof:
the rows above the TOTAL row add up to it exactly. This reader uses that proof and nothing else: no heading text, no
page position, no room name, no project, no expected value.

A table is admitted only when, on one page:

* every row is horizontal native text with visible paint (text render type 0, opacity 1);
* the rows are the unbroken run directly above the one TOTAL row, sharing its label left edge;
* there are at least two rows with distinct labels; and
* ALL of those rows, never a chosen subset, add up to the printed total to the cent.

A TOTAL row with such a run above it that does not balance is reported as a conflict, and two balanced tables on one
page are ambiguous: both abstain. The values are what the document declares. They are not a measured room, a net floor,
a floor finish or a ceiling lining area.
"""
from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass
from decimal import Decimal
import re

ABSENT = "absent"
BALANCED = "balanced"
CONFLICT = "conflict"

_AMOUNT_WITH_UNIT = re.compile(r"^(?P<amount>[0-9]{1,6}\.[0-9]{1,2})(?:m²|m2)$", re.I)
_AMOUNT = re.compile(r"^[0-9]{1,6}\.[0-9]{1,2}$")
_UNIT = re.compile(r"^(?:m²|m2|sqm)$", re.I)
_LABEL = re.compile(r"^[A-Z][A-Z0-9 /&().-]{1,79}$")
_LEFT_EDGE_TOL_PT = 1.5          # one typeset column starts at one x
_MAX_TILT_SINE = 0.0087  # half a degree: CAD exports type "horizontal" text a fraction of a degree off; rows stay apart
_MAX_PITCH_IN_LINE_HEIGHTS = 2.5  # a taller gap is the end of the table, not a row


@dataclass(frozen=True)
class AreaTableRow:
    label: str
    amount_m2: Decimal
    word_ids: tuple[str, ...]


@dataclass(frozen=True)
class AreaTableReading:
    status: str
    rows: tuple[AreaTableRow, ...] = ()
    total_m2: Decimal | None = None
    total_word_ids: tuple[str, ...] = ()


@dataclass(frozen=True)
class _Row:
    label: str
    amount: Decimal
    x0: float
    y: float
    height: float
    words: tuple


def _word_id(page_no: int, word) -> str:
    return f"p{page_no}:b{int(word[5])}:l{int(word[6])}:w{int(word[7])}"


def _painted_text(page):
    """Glyph centres that really put ink on the page, with their characters."""
    painted = []
    for trace in page.get_texttrace():
        visible = trace.get("type") == 0 and trace.get("opacity") == 1.0
        direction = trace.get("dir", (1.0, 0.0))
        for glyph in trace.get("chars", ()):
            box = glyph[3]
            painted.append(((box[0] + box[2]) / 2, (box[1] + box[3]) / 2, glyph[0], visible, direction))
    return painted


def _word_is_painted(word, painted) -> bool:
    inside = [
        (x, char, visible, direction) for x, y, char, visible, direction in painted
        if word[0] - 0.5 <= x <= word[2] + 0.5 and word[1] - 0.5 <= y <= word[3] + 0.5
    ]
    if not inside or not all(visible for _x, _char, visible, _direction in inside):
        return False
    if any(direction[0] <= 0.0 or abs(direction[1]) > _MAX_TILT_SINE for *_rest, direction in inside):
        return False
    try:
        text = "".join(chr(char) for _x, char, _visible, _direction in sorted(inside, key=lambda item: item[0]))
    except (TypeError, ValueError, OverflowError):
        return False
    return "".join(text.split()).casefold() == word[4].casefold()


def _rows(page) -> list[_Row]:
    words = [word for word in page.get_text("words") if len(word) >= 8 and word[2] > word[0] and word[3] > word[1]]
    if not any(_AMOUNT_WITH_UNIT.match(word[4]) or _AMOUNT.match(word[4]) for word in words):
        return []
    rows = []
    for word in words:
        height = word[3] - word[1]
        centre = (word[1] + word[3]) / 2
        line = sorted(
            (other for other in words
             if abs((other[1] + other[3]) / 2 - centre) <= 0.3 * height and 0.5 <= (other[3] - other[1]) / height <= 2.0),
            key=lambda other: other[0])
        at = next(index for index, other in enumerate(line) if other is word)
        match = _AMOUNT_WITH_UNIT.match(word[4])
        used = [word]
        if match is None:
            follower = line[at + 1] if at + 1 < len(line) else None
            if (not _AMOUNT.match(word[4]) or follower is None or not _UNIT.match(follower[4])
                    or follower[0] - word[2] > height):
                continue
            used.append(follower)
        amount = Decimal(match["amount"] if match else word[4])
        label = []
        for other in reversed(line[:at]):
            if label and label[0][0] - other[2] > height:
                break
            label.insert(0, other)
        text = " ".join(other[4] for other in label).strip().rstrip(":").strip().upper()
        if not label or _LABEL.match(text) is None:
            continue
        rows.append(_Row(text, amount, label[0][0], centre, height, tuple((*label, *used))))
    return rows


def read_balanced_area_table(page, page_no: int) -> AreaTableReading:
    """The one self-proving area table on ``page``; ``ABSENT`` when there is none, ``CONFLICT`` when it is disputed."""
    rows = _rows(page)
    totals = [row for row in rows if row.label.split()[0] == "TOTAL"]
    if not totals:
        return AreaTableReading(ABSENT)
    by_edge = defaultdict(list)
    for row in rows:
        for total in totals:
            if row is not total and row not in totals and abs(row.x0 - total.x0) <= _LEFT_EDGE_TOL_PT and row.y < total.y:
                by_edge[id(total)].append(row)
    tables = []
    for total in totals:
        run, below = [], total
        for row in sorted(by_edge[id(total)], key=lambda item: -item.y):
            if below.y - row.y > _MAX_PITCH_IN_LINE_HEIGHTS * max(row.height, below.height):
                break
            run.insert(0, row)
            below = row
        if len(run) >= 2:
            tables.append((run, total))
    if not tables:
        return AreaTableReading(ABSENT)
    if len(tables) != 1:
        return AreaTableReading(CONFLICT)
    run, total = tables[0]
    if len({row.label for row in run}) != len(run) or sum((row.amount for row in run), Decimal(0)) != total.amount:
        return AreaTableReading(CONFLICT)
    painted = _painted_text(page)
    if not all(_word_is_painted(word, painted) for row in (*run, total) for word in row.words):
        return AreaTableReading(CONFLICT)
    return AreaTableReading(
        BALANCED,
        tuple(AreaTableRow(row.label, row.amount, tuple(_word_id(page_no, word) for word in row.words)) for row in run),
        total.amount,
        tuple(_word_id(page_no, word) for word in total.words),
    )


__all__ = ["ABSENT", "BALANCED", "CONFLICT", "AreaTableReading", "AreaTableRow", "read_balanced_area_table"]
