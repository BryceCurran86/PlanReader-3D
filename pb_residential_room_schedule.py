"""Rooms numbered on the plan and named in a room schedule, on the same sheet or another one."""
from __future__ import annotations

import re
from functools import lru_cache
from typing import Any, Mapping, Sequence
from pb_page_lettering import page_lettering

_TITLE_RE = re.compile(r"\b(?:ROOM|SPACE)S?\s+(?:SCHEDULE|LEGEND|KEY|LIST|FINISH(?:ES)?\s+SCHEDULE)\b", re.IGNORECASE)
_NUMBER_RE = re.compile(r"(?:(?!SD|GD|FD|D|W)[A-Z]{1,2}[-.]?)?\d{1,3}(?:[.-]\d{1,3})?[A-Z]?")
_WORD_RE = re.compile(r"[A-Z][A-Z'./&-]*\d?", re.IGNORECASE)
_UNITS = {"SF", "SQ", "SQM", "SQFT", "NO", "QTY"}
FEWEST_ROOMS = 3
LEAST_SHARE = 0.4                      # of the schedule, on a plan that uses it


def _rows(words: Sequence[Sequence[Any]]) -> list[list[Sequence[Any]]]:
    out: list[list[Sequence[Any]]] = []
    for w in sorted(words, key=lambda w: ((w[1] + w[3]) / 2.0, w[0])):
        mid, high = (w[1] + w[3]) / 2.0, w[3] - w[1]
        if out and abs(mid - sum((q[1] + q[3]) / 2.0 for q in out[-1]) / len(out[-1])) <= 0.45 * high:
            out[-1].append(w)
        else:
            out.append([w])
    return [sorted(r, key=lambda w: w[0]) for r in out]


def schedule_in(words: Sequence[Sequence[Any]], names_a_room) -> dict[str, str]:
    """{number: name} from a table headed as a room schedule: a number, then beside it a name that is a room's."""
    found: dict[str, str] = {}
    rows = _rows(words)
    for n, row in enumerate(rows):
        title = next((m for m in [_TITLE_RE.search(" ".join(str(w[4]) for w in row))] if m), None)
        if title is None:
            continue
        first = len(" ".join(str(w[4]) for w in row)[:title.start()].split())
        head = row[first:first + len(title.group().split())]
        x0, x1, high = head[0][0], head[-1][2], max(w[3] - w[1] for w in head)
        last, held = head[0][3], {}
        for below in rows[n + 1:]:
            near = [w for w in below if x0 - 16 * high <= w[0] <= x1 + 16 * high]
            if not near:
                continue
            if near[0][1] - last > 5.0 * high:
                break
            for k, w in enumerate(near[:-1]):
                if not _NUMBER_RE.fullmatch(str(w[4])):
                    continue
                name, end = [], w[2]
                for q in near[k + 1:]:
                    tall = q[3] - q[1]
                    if not _WORD_RE.fullmatch(str(q[4])) and not (name and re.fullmatch(r"\d", str(q[4]))) or q[0] - end > (12.0 if not name else 0.8) * tall:
                        break
                    name.append(str(q[4]))
                    end = q[2]
                text = re.sub(r"\s+(?:LEVEL|FLOOR)\s+\d+$", "", " ".join(name).upper())
                if text and text not in _UNITS and names_a_room(text):
                    held.setdefault(str(w[4]).upper(), text)
                    last = near[0][3]
                    break
            else:
                if held and near[0][1] - last > 3.0 * high:
                    break
        if len(held) > len(found):
            found = held
    return found if len(found) >= FEWEST_ROOMS else {}


@lru_cache(maxsize=8)
def schedule_of(path: str, _changed: float) -> tuple[tuple[str, str], ...]:
    """The rooms every schedule of the document agrees on. A number two schedules name differently is one of them on each storey, so it says nothing."""
    import fitz

    from pb_residential_room_cells import names_a_room_in_words
    from pb_shared_native_vector_inventory import page_text

    names: dict[str, str] = {}
    unsure: set[str] = set()
    with fitz.open(path) as doc:
        for page in doc:
            words = page_text(page, "words") or ()
            if page.rotation:                                       # read as the sheet is held
                words = [(*(fitz.Rect(w[:4]) * page.rotation_matrix).normalize(), *w[4:]) for w in words]
            for number, name in schedule_in(words, names_a_room_in_words).items():
                if names.setdefault(number, name) != name:
                    unsure.add(number)
    return tuple(sorted((k, v) for k, v in names.items() if k not in unsure))


def _in_a_line(points: Sequence[tuple[float, float]], reach: float) -> bool:
    (ax, ay), (bx, by) = max(((p, q) for p in points for q in points), key=lambda s: (s[0][0] - s[1][0]) ** 2 + (s[0][1] - s[1][1]) ** 2)
    long = ((ax - bx) ** 2 + (ay - by) ** 2) ** 0.5
    return long <= 0 or all(abs((bx - ax) * (ay - y) - (ax - x) * (by - ay)) / long <= reach for x, y in points)


def numbers_on_the_plan(page: Any, schedule: Mapping[str, str], box: Sequence[float]) -> list[tuple[str, float, float]]:
    """(room name, x, y) where the plan prints each number of the schedule on its own. The numbers of one kind of lettering are read together:
    grid bubbles, which run in a line, and sizes are of another kind."""
    kinds: dict[tuple[Any, ...], dict[str, list[tuple[float, float]]]] = {}
    for block in page_lettering(page).get("blocks") or ():
        for line in block.get("lines") or ():
            spans = [s for s in line.get("spans") or () if str(s.get("text") or "").strip()]
            if len(spans) != 1:
                continue
            text, b = str(spans[0]["text"]).strip().upper(), spans[0]["bbox"]
            x, y = (b[0] + b[2]) / 2.0, (b[1] + b[3]) / 2.0
            if text in schedule and box[0] <= x <= box[2] and box[1] <= y <= box[3]:
                kinds.setdefault((round(float(spans[0]["size"]), 1), spans[0].get("color"), spans[0].get("font")), {}).setdefault(text, []).append((x, y))
    best: list[tuple[str, float, float]] = []
    for of_kind in kinds.values():
        once = [(n, *at[0]) for n, at in of_kind.items() if len(at) == 1]
        if len(once) < max(FEWEST_ROOMS, 0.5 * len(of_kind), LEAST_SHARE * len(schedule)) or _in_a_line([(x, y) for _n, x, y in once], 12.0):
            continue
        if len(once) > len(best):
            best = once
    return [(schedule[n], x, y) for n, x, y in best]


__all__ = ["numbers_on_the_plan", "schedule_in", "schedule_of"]
