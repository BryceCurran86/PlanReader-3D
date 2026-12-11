"""Owner-approved customer rows from a measured layered plan: sealed, verified, once each, and nothing filled in."""
import json
from pathlib import Path

import fitz
import pytest

from pb_layered_plan_publication import band_is_drawn, pair_detail_rooms, publish_layered_plan
from test_layered_plan_measurement_shadow import LABELS, plan

ROOMS = [("VINYL", 1500, 1900, 0), ("TILES", 5500, 1900, 0)]


def publish(**change):
    args = {"labels": [*LABELS, *ROOMS], **change}
    head = args.pop("head", 2100.0)
    return publish_layered_plan(plan(**args), 1, project_id="p", workspace_id=1, door_head_mm=head)


def rows(result, family):
    return sorted((q.metadata["location"].split(" (")[0], round(q.value, 2)) for q in result.quantities if q.family == family)


def test_every_family_is_sealed_and_verified_once():
    r = publish()
    assert r.status == "published" and len(r.customer_rows) == len(r.quantities) == len(r.sealed_run.quantities)
    assert rows(r, "opening_count") == [("1,200 - 1,510 asw", 1), ("1,200 - 1,810 asw", 1), ("600 - 1,210 asw", 1), ("870", 1)]
    assert rows(r, "opening_width") == [("1,200 - 1,510 asw", 1.51), ("1,200 - 1,810 asw", 1.81), ("600 - 1,210 asw", 1.21), ("870", 0.87)]
    assert rows(r, "opening_area") == [("1,200 - 1,510 asw", 1.81), ("1,200 - 1,810 asw", 2.17), ("600 - 1,210 asw", 0.73), ("870", 1.83)]
    for family in ("floor_area", "ceiling_lining"):
        assert [n for n, _v in rows(r, family)] == ["BED", "LIVING"]
        assert [v for _n, v in rows(r, family)] == pytest.approx([9.0, 12.0], abs=0.06)
    assert len(rows(r, "wall_net_area")) == 2
    assert {q.metadata["semantic_finish"] for q in r.quantities if q.family == "floor_finish_area"} == {"VINYL", "TILED"}
    assert all(row["quantity_status"] == "To review" for row in r.customer_rows)
    assert all(q.status == "corroborated" for q in r.quantities)           # never self-declared firm
    assert all("wall bodies" in q.metadata["measurement_basis"] for q in r.quantities if q.family == "floor_area")


def test_replay_is_identical():
    pdf = plan(labels=[*LABELS, *ROOMS])
    first, second = (publish_layered_plan(pdf, 1, project_id="p", workspace_id=1, door_head_mm=2100.0) for _ in range(2))
    assert first.sealed_run == second.sealed_run and first.customer_rows == second.customer_rows


def test_a_missing_height_is_listed_not_filled_in():
    r = publish(head=None)
    assert ("870", 1) in rows(r, "opening_count") and all(n != "870" for n, _v in rows(r, "opening_area"))
    assert rows(r, "wall_net_area") == []
    assert {"opening 870: height, area", "BED: net wall faces", "LIVING: net wall faces"} <= {m["item"] for m in r.not_published}


def test_no_agreed_ceiling_height_means_no_ceiling_or_wall_rows():
    r = publish(heights=((2700,), (2400,)))
    assert rows(r, "ceiling_lining") == rows(r, "wall_net_area") == [] and len(rows(r, "floor_area")) == 2


def test_an_unmeasured_plan_publishes_nothing():
    r = publish(layers=(None, None))
    assert r.status == "abstained" and r.quantities == () and r.sealed_run is None and r.customer_rows == ()


def test_a_room_open_to_another_finish_gets_no_finish_row():
    r = publish(door=False)
    assert rows(r, "floor_finish_area") == []
    assert any("two finishes" in m["reason"] for m in r.not_published)


def test_detail_rooms_are_matched_by_both_sides_or_not_at_all():
    plan_sides = [(1580, 1130), (1880, 980), (2820, 1900)]
    assert pair_detail_rooms(plan_sides, [(2750, 1880), (1560, 1110)]) == {0: 2, 1: 0}
    assert pair_detail_rooms(plan_sides, [(1110, 1560), (1600, 1110)]) == {}       # turned, or larger than its frame
    assert pair_detail_rooms([(1580, 1130), (1600, 1150)], [(1560, 1110)]) == {}   # two rooms fit
    assert pair_detail_rooms([(1580, 1130)], [(1560, 1110), (1550, 1100)]) == {}


def test_an_unlabelled_floor_takes_the_finish_its_pattern_proves():
    grid = {"LIVING": ("grid", 300), "BED": ("grid", 300)}
    r = publish(labels=[*LABELS, ("TILES", 1500, 1900, 0)], floors=grid)
    assert [n for n, _v in rows(r, "floor_finish_area")] == ["BED", "LIVING"]
    assert any("finish read from the floor pattern" in q.metadata["measurement_basis"] for q in r.quantities)
    for other in (("lines", 300), ("grid", 150), None):
        r = publish(labels=[*LABELS, ("TILES", 1500, 1900, 0)], floors={**grid, "BED": other})
        assert [n for n, _v in rows(r, "floor_finish_area")] == ["LIVING"]
        assert any("matches no labelled room" in m["reason"] for m in r.not_published)


def test_a_finish_printed_outside_the_rooms_is_listed():
    r = publish(labels=[*LABELS, ("TILES", 1500, 4500, 0)])
    assert rows(r, "floor_finish_area") == [] and any("outside every enclosed room (tiles)" in m["item"] for m in r.not_published)


def test_a_concrete_floor_is_published():
    r = publish(labels=[*LABELS, ("CONCRETE", 1500, 1900, 0)])
    assert [q.metadata["finish_code"] for q in r.quantities if q.family == "floor_finish_area"] == ["CONCRETE"]


def test_a_skirting_behind_a_door_is_not_a_full_skirting():
    def lines(*spans):
        return [{"color": (0, 0, 0), "items": [("l", fitz.Point(a, 10), fitz.Point(b, 10)) for a, b in spans]}]

    zone = (0, 10, 100, 15)
    assert band_is_drawn(zone, lines((0, 60), (60, 100))) and band_is_drawn(zone, lines((0, 60), (40, 100)))
    assert not band_is_drawn(zone, lines((0, 40), (70, 100))) and not band_is_drawn(zone, [])


def test_files_are_written_and_nothing_live_calls_the_publisher(tmp_path):
    from tools.publish_layered_plan import write_publication

    summary = write_publication(publish(), tmp_path, "p")
    assert summary["customer_rows_verified"] and summary["customer_row_count"] == len(
        json.loads((tmp_path / "verified_customer_rows.json").read_text(encoding="utf8")))
    assert len((tmp_path / "customer_list.csv").read_text(encoding="utf-8-sig").splitlines()) == summary["customer_row_count"] + 1
    name = "pb_layered_plan_publication"
    users = [p.name for d in (Path("."), Path("tools")) for p in d.glob("*.py") if p.stem != name and name in p.read_text(encoding="utf8", errors="ignore")]
    assert sorted(users) == ["audit_no_job_specific_shared_rules.py", "publish_layered_plan.py"]
