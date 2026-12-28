"""How sure each plan is, what the site used, and one 3D building."""
import json

import pytest

from pb_residential_site_and_accuracy import accuracy_report, against_site, estimated_lines, keep_site_quantities, site_quantities
from pb_residential_services_in_place import part_for, step_between, step_between_walls
from pb_vr_ordered_geometry_exporter import _wall_point, buildings_to_stack


def _page(index=2, **more):
    row = lambda key, status, kind="total", note="": {"key": key, "section": "Floors", "item": key.title(), "quantity": 10.0, "unit": "m²", "status": status, "kind": kind, "note": note, "trades": []}
    schedule = {"rows": [row("floor", "Measured"), row("slab", "Estimate"), row("tiles", "Needs review", note="No height given"), row("part", "Measured", "part")],
                "checks": [{"check": "Rooms add up", "passed": True}, {"check": "Walls add up", "passed": False}]}
    cost = {"lines": [{"rate_key": "fascia", "item": "Fascia", "quantity": 50.0, "unit": "lm", "unit_rate": 20.0, "line_total": 1000.0}], "margin_pct": 0, "gst_pct": 10}
    return {"page_index": index, "status": "CANDIDATE", "regions": [{"display_name": "Unlabelled 1"}], "room_names_without_a_room": ["LINEN"],
            "residential_review": {"unified_nine_trade_takeoff": {"schedule": schedule, "live_trade_costing": cost, "openings": [{"opening_height_mm": None}]}}, **more}


def test_the_accuracy_report_says_what_was_not_read():
    first, missed = accuracy_report({"pages": [_page(), {"page_index": 4, "status": "ABSTAINED", "reason": "no_scale_found"}]})
    assert (first["Lines"], first["Measured"], first["Estimate"], first["Needs review"], first["Totals that add up"]) == (3, 1, 1, 1, "1 of 2")
    for words in ("LINEN", "no height: 1", "no name on the plan: 1", "Does not add up: Walls add up"):
        assert words in first["Could not read"]
    assert "No height given" in first["Held for review"]
    assert missed["PDF page"] == 5 and "no scale found" in missed["Could not read"]


def test_site_quantities_sit_beside_the_estimate_and_are_kept(tmp_path):
    lines = estimated_lines({"pages": [_page()]})
    assert [(x["Item"], x["Estimated"]) for x in lines] == [("Fascia", 50.0)]
    assert against_site(lines, {})[0]["Difference"] is None                 # nobody has counted it
    keep_site_quantities(tmp_path, "job/7", {"fascia": 60.0, "gutters": None})
    assert site_quantities(tmp_path, "job/7") == {"fascia": 60.0}
    row = against_site(lines, site_quantities(tmp_path, "job/7"))[0]
    assert (row["Difference"], row["Difference (%)"], row["Cost of the difference ($)"], row[""]) == (10.0, 20.0, 200.0, "Over the estimate")
    assert site_quantities(tmp_path, "another") == {}


def test_every_line_sent_on_has_a_place_of_its_own():
    import sqlite3

    from pb_ordered_review_schedule import replace_ordered_review_rows
    from pb_takeoff_row_contract import COMMERCIAL_FIELDS

    conn = sqlite3.connect(":memory:")
    conn.execute("CREATE TABLE documents(id INTEGER, workspace_id INTEGER)")
    conn.execute("INSERT INTO documents VALUES(1,1)")
    conn.execute("CREATE TABLE takeoff_rows(id INTEGER PRIMARY KEY, " + ", ".join(COMMERCIAL_FIELDS) + ")")
    cost = {"lines": [{"rate_key": k, "item": k.title(), "quantity": 5.0, "unit_rate": 2.0, "unit": "lm"} for k in ("fascia", "gutters", "architraves")]}
    assert replace_ordered_review_rows(conn, 1, 1, 3, cost, "now") == 3
    assert conn.execute("SELECT COUNT(DISTINCT location || '|' || substrate) FROM takeoff_rows").fetchone() == (3,)
    assert all("trade=" in n for (n,) in conn.execute("SELECT notes FROM takeoff_rows"))


def test_two_sheets_are_laid_over_each_other_only_where_they_agree():
    words = [(100.0 * i, 40.0 * i, 100.0 * i + 30, 40.0 * i + 8, w) for i, w in enumerate(("KITCHEN", "BATH", "GARAGE", "LAUNDRY", "PORCH"))]
    moved = [(x0 + 20, y0 - 10, x1 + 20, y1 - 10, w) for x0, y0, x1, y1, w in words]
    assert step_between(words, moved) == pytest.approx((-20, 10))
    assert step_between(words[:3], moved[:3]) is None

    from fitz import Point as P

    def walls(dx, dy):
        return [{"items": [("l", P(x + dx, y + dy), P(x + dx + long, y + dy)), ("l", P(x + dx, y + dy), P(x + dx, y + dy + long))]}
                for x, y, long in ((0, 0, 33.3), (50, 12, 41.7), (90, 70, 57.1), (20, 130, 64.9), (140, 30, 71.3), (10, 60, 83.9), (75, 5, 95.7))]

    assert step_between_walls(walls(0, 0), walls(15, -40), (0, 0, 250, 250)) == pytest.approx((-15, 40), abs=0.6)
    assert step_between_walls(walls(0, 0), [{"items": []}], (0, 0, 250, 250)) is None


def test_a_point_goes_on_the_nearest_wall_beside_a_door_not_in_it():
    wall = {"proposalId": "w", "start": [0, 0], "end": [4, 0], "heightM": 2.4, "openings": [{"offsetM": 1.0, "widthM": 0.9, "sillHeightM": 0, "heightM": 2.1}]}
    at = _wall_point([wall], 1.2, 0.2, 0.3)
    assert at["anchor"]["offsetM"] == pytest.approx(0.9) and at["normal"][2] == 1 and at["point"][1] == 0.3
    assert _wall_point([wall], 3.0, -0.2, 0.3)["normal"][2] == -1
    assert _wall_point([wall], 3.0, 2.0, 0.3) is None                       # nothing near enough to hold it


def test_a_printed_height_beats_the_usual_one():
    assert part_for("WALL MOUNTED LIGHT LOCATED 2.4m FROM F.F.L", "other_light")[3] == 2400.0
    assert part_for("GPO SGL/DBL", "gpo_power_point")[3] == 300.0
    assert part_for("METER BOX", "switchboard_meter") is None


def test_only_storeys_known_to_stand_over_each_other_make_a_building():
    at = lambda level, building="": {"storey_standing": {"level": level, "building": building, "shift_to_lowest_pts": [0, 0]}}
    pages = [_page(3, **at(1)), _page(2, **at(0)), _page(5), _page(6, **at(0, "B")), {**_page(7, **at(1, "B")), "already_drawn_on": {"page_index": 3}}]
    assert [[p["page_index"] for p in b] for b in buildings_to_stack({"pages": pages})] == [[2, 3]]


def test_framing_by_wall_adds_up_to_the_take_off():
    from pb_residential_whole_building import framing_by_wall

    row = lambda key, item, q, unit, note="": {"key": key, "item": item, "quantity": q, "unit": unit, "note": note}
    rows = [row("frame.outer", "Outside walls", 30.0, "lm"), row("frame.inner", "Inside walls", 20.0, "lm"), row("plates", "Plates", 150.0, "lm"), row("studs", "Studs", 101.0, "No."),
            row("bricks", "Bricks", 1001.0, "No."), *(row(f"outer_wall.{s}", s, m2, "m²", f"{lm:g} m of wall") for s, m2, lm in (("top", 20.0, 10.0), ("right", 7.0, 5.0), ("bottom", 25.0, 10.0), ("left", 9.0, 5.0)))]
    takeoff = {"schedule": {"rows": rows}, "complete_trades": {"bracing_and_steel": {"stud_spacing_by_wall_mm": {"external": 450, "internal": 600}}}}
    out = framing_by_wall({"residential_review": {"unified_nine_trade_takeoff": takeoff}})
    assert len(out) == 5
    for column, whole in (("Wall plates (lm)", 150.0), ("Studs (No.)", 101), ("Bricks (No.)", 1001)):
        assert sum(r[column] for r in out) == pytest.approx(whole)
    assert out[-1]["Bricks (No.)"] == 0 and out[0]["Studs (No.)"] > out[-1]["Studs (No.)"] / 2
    assert framing_by_wall({"residential_review": {"unified_nine_trade_takeoff": {"schedule": {"rows": rows[:3]}}}}) == []
