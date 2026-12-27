"""The review page is a short list of causes. The checks behind an export are left as they were."""
import sqlite3

from pb_commercial_export_preflight_v163 import derive_export_preflight
from pb_commercial_review_list import workspace_review_list
from pb_commercial_review_v161 import collect_commercial_review_signals
from pb_ordered_review_schedule import replace_ordered_review_rows
from pb_takeoff_authority_v164 import takeoff_row_publishability
from pb_takeoff_row_contract import COMMERCIAL_FIELDS

LINES = [("Internal walls", ""), ("Doors", ""), ("Roof sheeting", ""), ("External cladding", "3 openings have no height on the plans (4 m wide in total)"),
         ("Wet wall painting", "The plan says nothing about wall tiles, so none are taken out"), ("Tiling", "full height tiles per drawings"),
         ("Electrical fixtures", "Counted from labels on the plan"), ("Skirting", "Counted for levels 1, 2, which this one plan is drawn for")]


def job(register_status="Reviewed", lines=LINES):
    c = sqlite3.connect(":memory:")
    c.row_factory = sqlite3.Row
    c.execute("CREATE TABLE documents(id INTEGER PRIMARY KEY, workspace_id INT)")
    c.execute("INSERT INTO documents VALUES(1,1)")
    c.execute("CREATE TABLE workspaces(id INTEGER PRIMARY KEY, job_no TEXT, job_name TEXT, jobhub_job_id INT)")
    c.execute("INSERT INTO workspaces VALUES(1,'1','House',7)")
    c.execute("CREATE TABLE takeoff_rows(id INTEGER PRIMARY KEY, " + ",".join(COMMERCIAL_FIELDS) + ")")
    c.execute("CREATE TABLE register_items(id INTEGER PRIMARY KEY, workspace_id INT, register_name TEXT, title TEXT, status TEXT)")
    c.execute("INSERT INTO register_items VALUES(1,1,'drawing_register','FLOOR PLAN',?)", (register_status,))
    c.execute("CREATE TABLE measurement_lines(id INTEGER PRIMARY KEY, workspace_id INT, page_id INT)")
    c.execute("CREATE TABLE mapped_zones(id INTEGER PRIMARY KEY, workspace_id INT, page_id INT)")
    replace_ordered_review_rows(c, 1, 1, 3, {"lines": [{"item": i, "quantity": 5, "unit": "m2", "unit_rate": 1, "rate_key": f"k{n}", "check_first": note}
                                                       for n, (i, note) in enumerate(lines)]}, "now")
    return c


def listed(c):
    signals = collect_commercial_review_signals(c, {"id": 1}).signals
    return signals, workspace_review_list(c, 1, signals)


def test_measured_lines_wait_only_for_approval_and_the_rest_are_grouped_by_cause():
    signals, found = listed(job())
    assert len([s for s in signals if s.source_family == "takeoff"]) == 8, "nothing is taken from the checks behind the list"
    assert [len(e["signals"]) for e in found["entries"]] == [1, 2, 1] and len(found["ready"]) == 4


def test_never_more_than_five_and_nothing_is_lost():
    c = job("To classify", LINES + [("Floor", "Hall is in no room"), ("Roof", "The floor above reaches 20 m² past this one")])
    c.execute("INSERT INTO takeoff_rows(id,workspace_id,element,quantity,quantity_status,source_reference) VALUES(99,1,'Old line',NULL,'To measure','typed')")
    signals, found = listed(c)
    assert len(found["entries"]) == 5 and found["entries"][0]["blocks"], "what stops the job comes first"
    everything = [s for e in found["entries"] for s in e["signals"]] + found["ready"] + found["set_aside"]
    assert sorted(s.signal_id for s in everything) == sorted(s.signal_id for s in signals)


def test_a_sheet_the_app_has_named_is_not_a_question_but_an_unnamed_one_is():
    assert not [s for s in listed(job())[0] if s.source_family == "register"]
    assert [s for s in listed(job("To classify"))[0] if s.source_family == "register"]


def test_measured_lines_still_need_approval_before_they_can_be_priced_or_sent():
    c = job()
    assert all(takeoff_row_publishability(dict(r)) == (False, "ORDERED_REVIEW_ONLY") for r in c.execute("SELECT * FROM takeoff_rows"))
    assert derive_export_preflight(c, 1).final_publish_state == "BLOCKED"
