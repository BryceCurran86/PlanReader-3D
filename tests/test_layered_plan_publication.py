"""Owner-approved customer rows from a measured layered plan: sealed, verified, once each, and nothing filled in."""
from dataclasses import replace
import json
from pathlib import Path

import fitz
import pytest

import pb_layered_plan_measurement_shadow as M
from pb_layered_plan_publication import (
    _measure_pages,
    band_is_drawn,
    pair_detail_rooms,
    publish_layered_plan,
    publish_whole_project,
)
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


def test_files_are_written_and_only_the_approved_handoff_tool_and_review_route_publish(tmp_path):
    from tools.publish_layered_plan import write_publication

    summary = write_publication(publish(), tmp_path, "p")
    assert summary["customer_rows_verified"] and summary["customer_row_count"] == len(
        json.loads((tmp_path / "verified_customer_rows.json").read_text(encoding="utf8")))
    assert len((tmp_path / "customer_list.csv").read_text(encoding="utf-8-sig").splitlines()) == summary["customer_row_count"] + 1
    name = "pb_layered_plan_publication"
    users = [p.name for d in (Path("."), Path("tools")) for p in d.glob("*.py") if p.stem != name and name in p.read_text(encoding="utf8", errors="ignore")]
    assert sorted(users) == ["audit_no_job_specific_shared_rules.py", "pb_auto_geometry_v1219.py",
                            "pb_chain_room_ceiling_publication.py",
                            "pb_drawn_opening_publication.py",
                            "publish_layered_plan.py", "run_source_closed_project_handoff.py"]


# ---- the normal whole-project run

def whole(pdf, **more):
    return publish_whole_project(pdf, project_id="p", workspace_id=1, **more)


def confirmed(monkeypatch, agrees=True, unmatched=()):
    """The synthetic sheet prints no area table, so say what one would have said."""
    real = M._measure_layered_plan_document

    def measured(*args, **kwargs):
        m = real(*args, **kwargs)
        return m if m.status != "measured" else replace(m, printed_area_checks=({"agrees": agrees},), unmatched_labels=unmatched)

    monkeypatch.setattr(M, "_measure_layered_plan_document", measured)


def test_a_whole_project_is_only_published_when_the_drawing_confirms_itself(monkeypatch):
    pdf = plan(labels=[*LABELS, *ROOMS])
    assert whole(pdf).reason == "no_printed_area_agrees"
    confirmed(monkeypatch)
    assert whole(pdf).status == "published"
    confirmed(monkeypatch, unmatched=("900",))
    assert whole(pdf).reason == "printed_opening_sizes_not_all_placed"
    with fitz.open(stream=pdf, filetype="pdf") as doc, fitz.open(stream=pdf, filetype="pdf") as copy:
        doc.insert_pdf(copy, from_page=0, to_page=0)
        twice = doc.tobytes()
    assert whole(twice).reason == "several_pages_measure"
    assert whole(plan(layers=(None, None))).reason == "no_page_measures"


def test_whole_document_page_scan_opens_the_pdf_once(monkeypatch):
    import fitz

    pdf = plan(labels=[*LABELS, *ROOMS])
    with fitz.open(stream=pdf, filetype="pdf") as doc:
        doc.fullcopy_page(0)
        pdf = doc.tobytes()
    expected = tuple(
        measurement
        for page_no in range(1, 4)
        if (measurement := M.measure_layered_plan(pdf, page_no)).status == "measured"
    )
    assert len(expected) == 2
    real_open = fitz.open
    open_count = 0
    height_scan_count = 0
    real_height_scan = M.printed_ceiling_height_witnesses

    def counted_open(*args, **kwargs):
        nonlocal open_count
        open_count += 1
        return real_open(*args, **kwargs)

    def counted_height_scan(doc):
        nonlocal height_scan_count
        height_scan_count += 1
        return real_height_scan(doc)

    monkeypatch.setattr(fitz, "open", counted_open)
    monkeypatch.setattr(M, "printed_ceiling_height_witnesses", counted_height_scan)
    assert _measure_pages(pdf) == expected
    assert open_count == 1
    assert height_scan_count == 1


def test_whole_document_page_scan_skips_height_scan_without_named_wall_bodies(monkeypatch):
    pdf = plan(layers=(None, None))
    height_scan_count = 0
    real_height_scan = M.printed_ceiling_height_witnesses

    def counted_height_scan(doc):
        nonlocal height_scan_count
        height_scan_count += 1
        return real_height_scan(doc)

    monkeypatch.setattr(M, "printed_ceiling_height_witnesses", counted_height_scan)
    assert _measure_pages(pdf) == ()
    assert height_scan_count == 0


def handoff_run(tmp_path, monkeypatch, pdf, claim, **more):
    import hashlib

    from tools import run_source_closed_project_handoff as handoff
    from tests.test_live_ceiling_area_quantity_publication import _result as ceilings

    source = tmp_path / "plan.pdf"
    source.write_bytes(pdf)
    sha = hashlib.sha256(pdf).hexdigest()
    monkeypatch.setattr(handoff, "_source_page_scopes", lambda *_: ((0,), (), 1))
    monkeypatch.setattr(handoff, "_sha256", lambda *_: sha if claim is None else "a" * 64)
    monkeypatch.setattr(handoff, "collect_live_physical_net_wall_claim", lambda *_a, **_k: claim or floorless_claim())
    monkeypatch.setattr(handoff, "collect_live_ceiling_lining_claims",
                        lambda *_a, **_k: replace(ceilings(), canonical_ceilings=(), quantity_evidence=(), claims=()))
    monkeypatch.setattr(handoff, "publish_live_ceiling_area_quantities", lambda *_: ())
    return handoff.generate_project_handoff(pdf_path=source, project_id="p", workspace_id=1, output_dir=tmp_path / "out", **more)


def floorless_claim():
    from tests.test_gpt1_floor_original_room_ring_source_seal import _claim

    return replace(_claim(), floor_finish_quantity_evidence=(), room_area_quantity_evidence=(), canonical_rooms=(), canonical_floors=())


def test_a_normal_run_publishes_the_confirmed_plan(tmp_path, monkeypatch):
    from pb_customer_output_verification import verify_sealed_customer_output
    from pb_source_closed_run_export import sealed_source_closed_run_from_dict

    confirmed(monkeypatch)
    for totals in (False, True):        # True is the default since 13 December 2026
        out = tmp_path / str(totals)
        out.mkdir()
        summary = handoff_run(out, monkeypatch, plan(labels=[*LABELS, *ROOMS]), None,
                              layered_building_ceiling_totals=totals)
        assert summary["layered_plan_publication"]["adopted"] and summary["status"] == "sealed" and summary["customer_rows_verified"]
        rows = json.loads(Path(summary["customer_rows_file"]).read_text(encoding="utf8"))
        sealed = sealed_source_closed_run_from_dict(json.loads(Path(summary["combined_run_file"]).read_text(encoding="utf8")))
        assert verify_sealed_customer_output(sealed, rows).customer_row_count == len(rows) == summary["verified_customer_row_count"]
        families = {r["quantity_family"] for r in rows}
        assert families >= {"ceiling_lining", "opening_count", "opening_width"}
        # switch off: a floor area row per room; on: the room's floor is carried by its finish or ceiling row (B122)
        assert ("floor_area" in families) is (not totals) or "floor_finish_area" in families
        # this sheet has no door height note, so its net walls are listed as missing, not filled in; with the switch on
        # the floor area family itself is empty because each room's floor is carried by its finish or ceiling row
        assert summary["unemitted_families"] == (["floor_area", "wall_net_area"] if totals and "floor_area" not in families
                                                 else ["wall_net_area"])
        assert not summary["benchmark_score_granted"]


@pytest.mark.parametrize("case", ["switched_off", "not_confirmed", "not_layered"])
def test_every_other_drawing_keeps_its_own_result(tmp_path, monkeypatch, case):
    if case != "not_confirmed":
        confirmed(monkeypatch)
    pdf = plan(labels=[*LABELS, *ROOMS], **({"layers": (None, None)} if case == "not_layered" else {}))
    summary = handoff_run(tmp_path, monkeypatch, pdf, None, **({"layered_plan_publication": False} if case == "switched_off" else {}))
    assert summary["status"] != "sealed" and not summary.get("layered_plan_publication", {}).get("adopted")
    assert not (tmp_path / "out" / "superseded_by_layered_plan").exists()


def adopt(tmp_path, pdf, family_runs, combined, rows):
    import hashlib

    from tools.run_source_closed_project_handoff import _adopt_layered_plan_publication

    source = tmp_path / "plan.pdf"
    source.write_bytes(pdf)
    summary = {}
    return summary, _adopt_layered_plan_publication(
        summary, pdf_path=source, output_dir=tmp_path / "out", project_id="p", workspace_id=1,
        source_sha256=hashlib.sha256(pdf).hexdigest(), family_runs=family_runs, combined=combined, customer_rows=rows)


def test_the_replaced_result_is_kept_whole_and_no_family_is_lost(tmp_path, monkeypatch):
    confirmed(monkeypatch)
    pdf = plan(labels=[*LABELS, *ROOMS])
    old = whole(pdf)
    summary, adopted = adopt(tmp_path, pdf, list(old.family_runs), old.sealed_run, old.customer_rows)
    kept = tmp_path / "out" / "superseded_by_layered_plan"
    assert adopted and json.loads((kept / "p.json").read_text(encoding="utf8")) == json.loads(old.sealed_run.to_json())
    assert len(json.loads((kept / "customer_rows.json").read_text(encoding="utf8"))) == len(old.customer_rows)
    summary, adopted = adopt(tmp_path, pdf, [*old.family_runs, ("roof_area", None)], old.sealed_run, old.customer_rows)
    assert adopted is None and summary["layered_plan_publication"]["reason"].endswith("roof_area")
