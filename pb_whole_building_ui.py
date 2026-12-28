"""The whole building on screen: how the reading is going, what to check first, what changed since the last issue, each room, and one download of everything."""
from __future__ import annotations

import os
import re
import time
from pathlib import Path
from typing import Any, Mapping, Optional

from pb_residential_whole_building import at_company_rates, job_pack, keep_version, marked_up_plans, storeys, takeoff_by_room, versions_kept, what_changed, work_queue

_PAGE = re.compile(r"^Page (\d+): (.+)$")
_STAGES = (("clean source", "Tracing the walls"), ("exterior", "Tracing the walls"), ("wall", "Tracing the walls"), ("opening", "Finding doors and windows"), ("region", "Closing the rooms"))


def _plain(stage: str) -> str:
    return next((said for part, said in _STAGES if part in stage), stage[:1].upper() + stage[1:].replace("_", " "))


class ReadingProgress:
    """A line for each plan being read, and a button that stops the reading. Stopping keeps nothing half done."""

    def __init__(self, st: Any, key: str) -> None:
        self._st, self._pages, self._began = st, {}, time.time()
        self._line, self._table = st.empty(), st.empty()
        if hasattr(st, "button"):
            st.button("Stop reading", key=f"stop_reading_{key}")      # any click ends this run at its next line of progress

    def __call__(self, message: str) -> None:
        found = _PAGE.match(message)
        if found:
            self._pages[int(found[1])] = _plain(found[2])
        took = int(time.time() - self._began)
        now = f"Page {found[1]}: {_plain(found[2])}" if found else message
        self._line.info(f"{now} ({took // 60} min {took % 60} s so far)")
        if self._pages and hasattr(self._table, "dataframe"):
            self._table.dataframe([{"PDF page": n, "Now": what} for n, what in sorted(self._pages.items())], use_container_width=True, hide_index=True)

    def done(self) -> None:
        self._line.empty()
        self._table.empty()


def versions_folder() -> Path:
    return Path(os.environ.get("PLANREADER_DATA_DIR", Path.cwd() / "planreader_data")) / "take_off_versions"


def company_book(st: Any) -> dict[str, Any]:
    """The signed-in company's saved rates, or nothing when nobody is signed in to one."""
    from pb_company_ratebook import company_ratebook_path
    from pb_ordered_review_security import review_scope
    from pb_residential_ratebook_store import load_saved_ratebook

    user = st.session_state.get("planreader_user") if hasattr(st, "session_state") else {}
    scope = review_scope(user or {}, configured_company=os.environ.get("PLANREADER_COMPANY_ID"))
    return load_saved_ratebook(db_path=company_ratebook_path(scope)) if scope else {}


def _changes(st: Any, source: Any, job: str, key: str) -> None:
    kept = versions_kept(versions_folder(), job)
    now = next((v for v in kept if v["digest"] == source.digest), None)
    others = [v for v in kept if v["digest"] != source.digest]
    if now is None or not others:
        return
    with st.expander("What changed since another issue of these plans"):
        names = [f"{v['name'] or 'Plan set'}, read {str(v['read_at'])[:10]}" for v in others]
        pick = st.selectbox("Compare with", range(len(others)), index=len(others) - 1, format_func=lambda n: names[n], key=f"compare_issue_{key}") if hasattr(st, "selectbox") else len(others) - 1
        rows = what_changed(others[pick or 0], now)
        if rows:
            st.dataframe(rows, use_container_width=True, hide_index=True)
        else:
            st.success("Every total is the same.")


def render_whole_building(st: Any, source: Any, report: Mapping[str, Any], *, job: str, name: str, key: str, project_meta: Optional[Mapping[str, Any]] = None) -> None:
    if not hasattr(st, "expander") or not any(True for _ in storeys(report)):
        return
    keep_version(versions_folder(), job, report, source.digest, name)
    book = company_book(st)
    priced = at_company_rates(report, book)
    queue = work_queue(priced)
    with st.expander(f"What to check first ({len(queue)})", expanded=bool(queue)):
        if queue:
            st.caption("The dearest lines come first, so the time you spend here protects the most money.")
            st.dataframe(queue, use_container_width=True, hide_index=True)
        else:
            st.success("Nothing is waiting on a check.")
    _changes(st, source, job, key)
    with st.expander("Take-off by room"):
        for page, _schedule, levels in storeys(report):
            st.caption(f"PDF page {page['page_index'] + 1}" + (f", one plan drawn for {levels} levels" if levels > 1 else ""))
            st.dataframe(takeoff_by_room(page), use_container_width=True, hide_index=True)
    if not hasattr(st, "download_button") or not hasattr(st, "button"):
        return
    st.write("**Take it with you**")
    st.caption("One download with the client quote, a price request for each trade, supplier orders in packs, the marked-up plans, the take-off by trade and by room, and what to check first.")
    ready = f"job_pack_{key}_{source.digest}"
    if st.button("Prepare the job pack", key=f"make_{ready}"):
        with st.spinner("Putting the job pack together..."):
            pdf = source.path.read_bytes()
            st.session_state[ready] = {"pack": job_pack(pdf, priced, project_meta=project_meta or {"project_name": name}, company_profile=book), "plans": marked_up_plans(pdf, report), "report": id(report)}
    made = st.session_state.get(ready)
    if made:
        st.download_button("Download the job pack (ZIP)", made["pack"], file_name="job_pack.zip", mime="application/zip", key=f"get_{ready}")
        st.download_button("Download the marked-up plans (PDF)", made["plans"], file_name="marked_up_plans.pdf", mime="application/pdf", key=f"get_plans_{ready}")


def render_room_edit(st: Any, page: Mapping[str, Any], *, scale: float, key: str) -> Optional[list[dict[str, Any]]]:
    """Rename, join or split a room without drawing it. Gives the new rooms once the button is pressed."""
    from pb_residential_plan_corrections import room_edit

    rooms = [r for r in page.get("regions") or () if len(r.get("polygon_pdf_pts") or ()) >= 3]
    if not rooms or not all(hasattr(st, k) for k in ("expander", "selectbox", "multiselect", "slider", "text_input", "button")):
        return None
    called = {str(r["region_id"]): f"{r.get('display_name') or 'Room'} ({float(r.get('area_m2') or 0):.1f} m\u00b2)" for r in rooms}
    ids = list(called)
    with st.expander("Rename, join or split a room"):
        what = st.selectbox("What to do", ["Rename a room", "Join rooms", "Split a room"], key=f"room_what_{key}")
        across, share, other = True, 0.5, ""
        if what == "Join rooms":
            picked = st.multiselect("Rooms to join", ids, format_func=called.get, key=f"room_join_{key}")
        else:
            picked = [st.selectbox("Room", ids, format_func=called.get, key=f"room_pick_{key}")]
        name = st.text_input("New name", key=f"room_name_{key}")
        if what == "Split a room":
            across = st.selectbox("The new wall runs", ["Across the plan", "Up the plan"], key=f"room_way_{key}") == "Across the plan"
            share = st.slider("How far down or across the room (%)", 5, 95, 50, key=f"room_share_{key}") / 100.0
            other = st.text_input("Name of the other part", key=f"room_other_{key}")
        if not st.button("Change this room and measure again", key=f"room_do_{key}"):
            return None
        try:
            return room_edit(page["regions"], {"R": "rename", "J": "join", "S": "split"}[what[0]], [str(p) for p in picked], scale, name=str(name or ""), other_name=str(other or ""), across=across, share=share)
        except ValueError as exc:
            st.error(str(exc))
            return None


__all__ = ["ReadingProgress", "company_book", "render_whole_building", "render_room_edit", "versions_folder"]
