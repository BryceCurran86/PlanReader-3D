"""What a person has to look at in a job, as a short list: one entry to each cause, never one to each line.

The signals behind it are left as they are: the export and publish checks still read every one of them, and a measured row still needs the
estimator's approval before it is priced or sent. This only decides what is worth a person's time.
"""
from __future__ import annotations

import re
from typing import Any, Mapping, Sequence

from pb_ordered_review_schedule import LEGACY_REFERENCE

_COUNTED_RE = re.compile(r"electrical|plumbing|fixture", re.IGNORECASE)
_LEVELS_RE = re.compile(r"^Counted for levels [\d, ]+, which this one plan is drawn for$")
MOST_ENTRIES = 5


def _check(row: Mapping[str, Any]) -> str:
    """What the reading asks to have checked on a measured row; empty when it asks nothing."""
    said = str(row.get("notes") or "").split("rate_key=")[0]
    return ". ".join(t for t in (p.strip(" .|") for p in re.split(r"\.\s+(?=[A-Z0-9])", said)) if t and not _LEVELS_RE.match(t))


def review_list(signals: Sequence[Any], rows: Sequence[Mapping[str, Any]], hand_measured_pages: Sequence[int] = ()) -> dict[str, Any]:
    """``entries`` to look at (five at most) and ``ready``, the measured rows with nothing to check. Every signal is in one or the other, or
    in ``set_aside`` when the measured take-off does not use it."""
    from pb_residential_review_questions import CHOICES, COUNTS, HEIGHTS, PLAN, STOREYS, TITLES, WHAT_TO_DO, topics_of

    by_id = {int(r["id"]): r for r in rows if str(r.get("id") or "").isdigit()}
    measured = {i for i, r in by_id.items() if str(r.get("source_reference") or "").startswith(LEGACY_REFERENCE + " ")}
    topics: dict[str, list[Any]] = {t: [] for t in (HEIGHTS, PLAN, STOREYS, CHOICES, COUNTS)}
    reasons: dict[str, dict[str, list[str]]] = {t: {} for t in topics}      # what is asked -> the items it is asked of
    others: dict[tuple[str, str], list[Any]] = {}
    ready, aside = [], []
    for s in signals:
        if s.source_family == "takeoff" and s.takeoff_row_id in measured:
            row = by_id[s.takeoff_row_id]
            note = _check(row)
            if not note:
                ready.append(s)
                continue
            counted = bool(_COUNTED_RE.search(str(row.get("element") or "")))
            choice = re.search(r"choose the finish|not printed on the plan|Quantity requires review", note)
            topic = COUNTS if counted else topics_of({"section": "", "note": note}, {})[0]
            topic = CHOICES if topic == PLAN and choice else topic
            topics[topic].append(s)
            items = reasons[topic].setdefault("the quantity is not settled" if note == "Quantity requires review" else note, [])
            if str(row.get("element") or "") not in items:
                items.append(str(row.get("element") or ""))
        elif s.source_family == "scale" and measured and s.page_id is not None and s.page_id not in set(hand_measured_pages):
            aside.append(s)       # the measured take-off proves its own scale from the printed sizes; this page's is only for measuring by hand
        else:
            others.setdefault((s.source_family, s.category), []).append(s)
    entries = [{"title": TITLES[t], "what_to_do": WHAT_TO_DO[t], "reasons": [f"{', '.join(items)}: {note}" for note, items in reasons[t].items()], "signals": found, "target": "drawing"} for t, found in topics.items() if found]
    names = {"scale": ("Set the scale of the drawings you measured by hand", "Open each drawing in Plan Mapper and set its scale."),
             "register": ("Check the notes in the drawing register", "Open the register and name or close what is still open."),
             "takeoff": ("Check the take-off lines not measured from the plan", "Open each line, enter its quantity and status, or take it out.")}
    for (family, _category), found in others.items():
        title, todo = names.get(family, ("Check the 3D model", "Open the model and check it."))
        same = next((e for e in entries if e["title"] == title), None)
        if same:
            same["signals"] += found
        else:
            entries.append({"title": title, "what_to_do": todo, "reasons": [], "signals": list(found), "target": found[0].navigation_target})
    for e in entries:
        e["reasons"] = e["reasons"] or sorted({str(s.title) for s in e["signals"]})
        e["blocks"] = any(s.severity == "BLOCKER" for s in e["signals"])
    entries.sort(key=lambda e: not e["blocks"])
    while len(entries) > MOST_ENTRIES:          # the last two are looked at together
        last = entries.pop()
        entries[-1] = {**entries[-1], "title": f"{entries[-1]['title']}. {last['title']}", "what_to_do": f"{entries[-1]['what_to_do']} {last['what_to_do']}",
                       "reasons": entries[-1]["reasons"] + last["reasons"], "signals": entries[-1]["signals"] + last["signals"], "blocks": entries[-1]["blocks"] or last["blocks"]}
    return {"entries": entries, "ready": ready, "set_aside": aside}


def workspace_review_list(app: Any, workspace_id: int, signals: Sequence[Any]) -> dict[str, Any]:
    from pb_commercial_review_v161 import _query

    rows = _query(app, "SELECT * FROM takeoff_rows WHERE workspace_id=? ORDER BY id", (int(workspace_id),))
    pages: set[int] = set()
    for table in ("measurement_lines", "mapped_zones"):
        try:
            found = (app.lquery if callable(getattr(app, "lquery", None)) else lambda q, p: _query(app, q, p))(
                f"SELECT DISTINCT page_id FROM {table} WHERE workspace_id=?", (int(workspace_id),))
            pages |= {int(dict(r)["page_id"]) for r in found if dict(r).get("page_id") is not None}
        except Exception:       # with no record of what was measured by hand, every page still asks for its scale
            pages |= {s.page_id for s in signals if s.source_family == "scale" and s.page_id is not None}
    return review_list(signals, rows, sorted(pages))


def render_review_list(st: Any, found: Mapping[str, Any]) -> None:
    entries, ready = found["entries"], found["ready"]
    st.subheader(f"{len(entries)} to look at" if entries else "Nothing to look at")
    for n, e in enumerate(entries):
        with st.container(border=True):
            st.markdown(f"**{n + 1}. {e['title']}**")
            st.write(e["what_to_do"])
            for text in e["reasons"][:6]:
                st.caption(f"- {text}")
            if len(e["reasons"]) > 6:
                st.caption(f"and {len(e['reasons']) - 6} more")
            target = next((s for s in e["signals"] if s.navigation_target), None)
            where = {"drawing": "Open Plan Mapper", "takeoff": "Open the take-off", "register": "Open the register", "model": "Open the model"}
            if e["target"] in where and st.button(where[e["target"]], key=f"review_list_open_{n}"):
                st.session_state["_pb_nav_target"] = e["target"]
                payload = dict(getattr(target, "navigation_payload", None) or {})
                st.session_state["_pb_nav_payload"] = payload if e["target"] != "drawing" or "page_id" in payload else {"workspace_id": payload.get("workspace_id")}
                st.rerun()
    if ready:
        st.success(f"{len(ready)} take-off lines were measured with nothing to check. They still need your approval before they go into a quote.")
    if found["set_aside"]:
        st.caption(f"{len(found['set_aside'])} drawings have no scale set for measuring by hand. The measured take-off does not use it: it takes the scale from the printed sizes. "
                   "Sending a job out still asks for these.")
