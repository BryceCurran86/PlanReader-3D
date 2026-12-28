"""The held rows of a whole plan set as a few questions, each settling every row that waits on the same thing.

A question is about one cause, not one row: the heights the plans leave out, what is drawn wrong, how the floors stand on each other, and what was
only counted from labels. An answer is kept with the quantities it was given for: when a later reading changes one of those, that row asks again.
"""
from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any, Mapping, Sequence

from pb_residential_takeoff_schedule import CONFIRMED, REVIEW

MOST_QUESTIONS = 5
HEIGHTS, PLAN, STOREYS, CHOICES, COUNTS = TOPICS = ("heights", "plan", "storeys", "choices", "counts")
TITLES = {
    HEIGHTS: "Enter the heights the plans leave out", PLAN: "Check the plan and fix what is drawn wrong",
    STOREYS: "Check the roof and slab are counted once", CHOICES: "Check the finishes the plans do not settle",
    COUNTS: "Check the electrical and plumbing counts",
}
WHAT_TO_DO = {
    HEIGHTS: "Type them in below. The wall areas are then worked out again.",
    PLAN: "Look at the coloured plan. Move the outside wall, or add, move or delete a window, door or room, then measure again. If it is already right, say so.",
    STOREYS: "Look at the roof and slab rows on each floor. If they are right, say so.",
    CHOICES: "Look at these rows. If they are right, say so. Where wall tiles are missing, enter how high you tile wet rooms; it is kept for every plan that does not say.",
    COUNTS: "These were counted from the plan. Type in any the app could not count, or say so if they are right.",
}
_CAUSES = (
    (HEIGHTS, re.compile(r"no height on the plans|No wall height is printed|wall height are both known")),
    (STOREYS, re.compile(r"how they stand on each other|floor above reaches")),
    (CHOICES, re.compile(r"per drawings|per spec|says nothing about wall tiles|wall tiles but not how far|does not say whether it has timber skirting|Printed as a note")),
)
# what each reason leaves once the ones above are taken out: anything here is something to look at on the plan
_ON_THE_PLAN = re.compile(
    r"in no room|in two rooms|leaves out part|not traced|did not close|not read as a room|were read|No doors were read|confirms its scale|no name on the plan"
    r"|have no size yet|Read as one room|doors opening into it|prints a floor area|inside face|Only part of the stair|floor was not read|not measured|Not measured"
    r"|not settled|could be measured|no closed edge|both known|Not in the floor total")


def _schedule(page: Mapping[str, Any]) -> Mapping[str, Any]:
    return ((page.get("residential_review") or {}).get("unified_nine_trade_takeoff") or {}).get("schedule") or {}


def _place(page: Mapping[str, Any]) -> str:
    plan = (page.get("plan_on_sheet") or {}).get("number")
    return f"{page['page_index']}" + (f".{plan}" if plan else "")


def topics_of(row: Mapping[str, Any], rows: Mapping[str, Mapping[str, Any]], storeys_may_overlap: bool = False) -> list[str]:
    """Everything a held row waits on. A part with nothing of its own to say waits on what its total waits on."""
    if row["section"] == "Electrical and plumbing":
        return [COUNTS]
    note = str(row.get("note") or "")
    found = [topic for topic, said in _CAUSES if said.search(note)]
    if _ON_THE_PLAN.search(note):
        found.append(PLAN)
    if storeys_may_overlap and row["section"] in ("Roof", "Slab") and STOREYS not in found:
        found.append(STOREYS)
    whole = rows.get(row.get("of") or "")
    if whole is not None and whole["status"] == REVIEW:
        found += [t for t in topics_of(whole, rows, storeys_may_overlap) if t not in found]
    return found or [PLAN]


def _reasons(rows: Sequence[Mapping[str, Any]], topic: str) -> list[str]:
    """The sentences of the notes that belong to one topic, each once."""
    said: list[str] = []
    others = [rx for t, rx in _CAUSES if t != topic]
    mine = dict(_CAUSES).get(topic) or _ON_THE_PLAN
    for r in rows:
        for text in re.split(r"(?<=[a-z0-9²)])\.\s+(?=[A-Z0-9])", str(r.get("note") or "")):
            text = text.strip(" .")
            if text and mine.search(text) and not (topic == PLAN and any(rx.search(text) for rx in others)) and text not in said:
                said.append(text)
    return said


def review_questions(report: Mapping[str, Any]) -> list[dict[str, Any]]:
    """At most five questions for the whole set, in the order that settles most first."""
    held: dict[str, list[tuple[str, int, Mapping[str, Any]]]] = {t: [] for t in TOPICS}
    for page in report.get("pages") or ():
        if page.get("already_drawn_on"):
            continue
        schedule = _schedule(page)
        rows = {r["key"]: r for r in schedule.get("rows") or ()}
        for r in rows.values():
            if r["status"] == REVIEW:
                for topic in topics_of(r, rows, bool(schedule.get("storeys_may_overlap"))):
                    held[topic].append((_place(page), page["page_index"], r))
    out = []
    for topic in TOPICS:
        if not held[topic]:
            continue
        pages = sorted({i for _p, i, _r in held[topic]})
        out.append({
            "topic": topic, "title": TITLES[topic], "what_to_do": WHAT_TO_DO[topic], "pages": pages,
            "reasons": [{"page_index": i, "text": text} for i in pages for text in _reasons([r for _p, n, r in held[topic] if n == i], topic)],
            "rows": [{"place": place, "page_index": i, "key": r["key"], "item": r["item"], "quantity": r["quantity"], "unit": r["unit"]} for place, i, r in held[topic]],
        })
    assert len(out) <= MOST_QUESTIONS
    return out


def answer_to(question: Mapping[str, Any]) -> dict[str, Any]:
    """What is kept when the estimator says the rows behind a question are right: each row with the quantity they looked at."""
    return {f"{r['place']}|{r['key']}": r["quantity"] for r in question["rows"] if r["quantity"] is not None}


def with_answers(report: dict[str, Any], answers: Mapping[str, Mapping[str, Any]]) -> dict[str, Any]:
    """Mark the rows the estimator has settled. A row waiting on two things is settled when both are; one with no quantity never is."""
    if not answers:
        return report
    for page in report.get("pages") or ():
        schedule = _schedule(page)
        rows = {r["key"]: r for r in schedule.get("rows") or ()}
        place, both = _place(page), bool(schedule.get("storeys_may_overlap"))
        wanted = {key: topics_of(r, rows, both) for key, r in rows.items() if r["status"] == REVIEW and r["quantity"] is not None}
        settled = [key for key, topics in wanted.items()
                   if all(f"{place}|{key}" in (answers.get(t) or {}) and answers[t][f"{place}|{key}"] == rows[key]["quantity"] for t in topics)]
        for key in settled:
            rows[key]["status"] = CONFIRMED
        if settled:
            schedule["rows_needing_review"] = sum(r["status"] == REVIEW for r in rows.values())
            _clear_the_costs(page, [rows[k] for k in settled], rows)
    return report


def _clear_the_costs(page: Mapping[str, Any], settled: Sequence[Mapping[str, Any]], rows: Mapping[str, Mapping[str, Any]]) -> None:
    """A price line stops asking to be checked for the reason the estimator has settled."""
    still = {str(r.get("note") or "Quantity requires review") for r in rows.values() if r["status"] == REVIEW}
    gone = sorted({str(r.get("note") or "Quantity requires review") for r in settled} - still, key=len, reverse=True)
    review = page.get("residential_review") or {}
    for costing in ((review.get("unified_nine_trade_takeoff") or {}).get("live_trade_costing"), review.get("live_trade_costing")):
        for line in (costing or {}).get("lines") or ():
            said = str(line.get("check_first") or "")
            for text in gone:
                said = said.replace(text, "")
            said = re.sub(r"^(?:[. ])+|(?:[. ])+$", "", re.sub(r"(?:\. ){2,}", ". ", said))
            if said:
                line["check_first"] = said
            else:
                line.pop("check_first", None)


def _file(folder: Path, digest: str) -> Path:
    if not re.fullmatch(r"[0-9a-f]{64}", digest):
        raise ValueError("Unknown drawing.")
    return Path(folder) / f"{digest}.answers.json"


def saved_answers(folder: Path, digest: str) -> dict[str, dict[str, Any]]:
    try:
        read = json.loads(_file(folder, digest).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return {t: v for t, v in read.items() if t in TOPICS and isinstance(v, dict)} if isinstance(read, dict) else {}


def save_answer(folder: Path, digest: str, topic: str, answer: Mapping[str, Any]) -> None:
    path = _file(folder, digest)
    path.parent.mkdir(parents=True, exist_ok=True)
    part = path.with_suffix(".part")
    part.write_text(json.dumps({**saved_answers(folder, digest), topic: {**(saved_answers(folder, digest).get(topic) or {}), **answer}}, allow_nan=False), encoding="utf-8")
    part.replace(path)


__all__ = ["MOST_QUESTIONS", "answer_to", "review_questions", "save_answer", "saved_answers", "topics_of", "with_answers"]
