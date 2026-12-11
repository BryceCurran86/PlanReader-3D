"""Opt-in whole-building ceiling rows of the layered plan publication (owner request, 12 December 2026).

Off by default. When on, the flat ceiling rows of the rooms inside one closed building outline become one row, the sum
of the same room areas; a room named GARAGE keeps its own row; any room not inside exactly one outline keeps every room
on its own row."""
from dataclasses import fields, replace
from math import fsum

import pytest

import pb_layered_plan_measurement_shadow as M
from pb_layered_plan_publication import building_ceiling_rooms, publish_layered_plan
from test_layered_plan_measurement_shadow import EXTERNAL, LABELS, NAMES, T, plan
from test_layered_plan_publication import ROOMS

# a second, separate building 1.8 m to the right of the two-room plan: 2800 x 3000 clear
SHED = [(9000, 0, 12000, T), (9000, 3100, 12000, 3200), (9000, 0, 9100, 3200), (11900, 0, 12000, 3200)]


def sheet(shed="STORE", walls=(), **change):
    names = (*NAMES, (shed, 10500, 1500)) if shed else NAMES
    return plan(walls=[*(walls or EXTERNAL), *SHED], labels=[*LABELS, *ROOMS], names=names, **change)


def publish(pdf, **on):
    return publish_layered_plan(pdf, 1, project_id="p", workspace_id=1, door_head_mm=2100.0, **on)


def ceilings(result, digits=3):
    return sorted((q.metadata["location"], round(q.value, digits)) for q in result.quantities if q.family == "ceiling_lining")


def test_off_by_default_every_room_keeps_its_own_ceiling_row():
    pdf = sheet()
    default, off = publish(pdf), publish(pdf, building_ceiling_totals=False)
    assert default.sealed_run == off.sealed_run and default.customer_rows == off.customer_rows
    assert [name for name, _v in ceilings(default)] == ["BED", "LIVING", "STORE"]


def test_each_building_gets_one_row_the_sum_of_its_rooms():
    pdf = sheet()
    off, on = publish(pdf), publish(pdf, building_ceiling_totals=True)
    room = dict(ceilings(off))
    assert ceilings(on) == [("Building 1 of 2, 2 rooms", round(fsum((room["LIVING"], room["BED"])), 3)),
                            ("Building 2 of 2, 1 room", room["STORE"])]
    assert ceilings(on, 1) == [("Building 1 of 2, 2 rooms", pytest.approx(21.0, abs=0.1)),
                               ("Building 2 of 2, 1 room", pytest.approx(8.4, abs=0.1))]
    total = next(q for q in on.quantities if q.family == "ceiling_lining" and q.metadata["location"].startswith("Building 1"))
    assert total.metadata["member_rooms"] == ["BED", "LIVING"] and len(total.metadata["member_room_entity_ids"]) == 2
    assert total.status == "corroborated" and "one closed building outline" in total.metadata["measurement_basis"]
    assert on.status == "published" and len(on.customer_rows) == len(on.quantities) == len(on.sealed_run.quantities)
    assert all(row["quantity_status"] == "To review" for row in on.customer_rows)


def test_nothing_but_the_room_ceiling_rows_changes():
    pdf = sheet()
    off, on = publish(pdf), publish(pdf, building_ceiling_totals=True)
    rest = lambda r: sorted((q.quantity_id, q.value) for q in r.quantities if q.family != "ceiling_lining")
    assert rest(on) == rest(off) and on.not_published == off.not_published


def test_a_garage_keeps_its_own_row_and_a_building_of_only_a_garage_adds_none():
    on = publish(sheet("GARAGE"), building_ceiling_totals=True)
    assert [name for name, _v in ceilings(on)] == ["Building 1 of 2, 2 rooms", "GARAGE"]
    assert dict(ceilings(on))["GARAGE"] == pytest.approx(8.4, abs=0.1)


def test_a_room_not_inside_exactly_one_building_keeps_every_room_on_its_own_row(monkeypatch):
    real = M.measure_layered_plan
    for unsure in ((0, 0, -1), (0, 0)):
        monkeypatch.setattr(M, "measure_layered_plan", lambda *a, unsure=unsure, **k: replace(real(*a, **k), room_buildings=unsure))
        on = publish(sheet(), building_ceiling_totals=True)
        assert [name for name, _v in ceilings(on)] == ["BED", "LIVING", "STORE"]
        assert any(n["item"] == "whole-building ceilings" for n in on.not_published)


def test_a_free_standing_pier_or_ink_on_other_layers_is_no_building():
    base = ceilings(publish(sheet(), building_ceiling_totals=True))
    pier = [*EXTERNAL, (13000, 0, 13300, 300)]
    assert ceilings(publish(sheet(walls=pier), building_ceiling_totals=True)) == base
    furniture = (("A-FURN", (500, 500, 1500, 1200)), ("A-FURN", (9500, 500, 10500, 1500)))
    assert ceilings(publish(sheet(extra=furniture), building_ceiling_totals=True)) == base


@pytest.mark.parametrize("change", [dict(shift=(300, 250)), dict(scale=2.0), dict(scale=0.5), dict(flip=True), dict(reverse=True)])
def test_moving_turning_scaling_or_reordering_the_drawing_keeps_the_same_rows(change):
    base = publish(sheet(), building_ceiling_totals=True)
    other = publish(sheet(**change), building_ceiling_totals=True)
    assert [n for n, _v in ceilings(other)] == [n for n, _v in ceilings(base)]
    assert [v for _n, v in ceilings(other, 1)] == pytest.approx([v for _n, v in ceilings(base, 1)], abs=0.1)


def test_splitting_a_wall_into_pieces_changes_nothing():
    split = [(0, 0, 400, T), (400, 0, 1000, T), *EXTERNAL[1:]]
    assert ceilings(publish(sheet(walls=split), building_ceiling_totals=True)) == ceilings(
        publish(sheet(), building_ceiling_totals=True))


def test_replay_gives_the_same_ids_and_a_building_id_comes_from_its_rooms():
    ids = lambda r: sorted(q.quantity_id for q in r.quantities if q.family == "ceiling_lining")
    pdf = sheet()                                          # each new sheet has its own document id, so build it once
    first, second = (publish(pdf, building_ceiling_totals=True) for _ in range(2))
    assert first.sealed_run == second.sealed_run and first.customer_rows == second.customer_rows
    assert ids(first) == ids(second)
    # the building's id is made from the file, the page and its own rooms, never from where it falls in a list
    from hashlib import sha256

    from pb_migration_contracts import stable_contract_id
    for q in first.quantities:
        if q.family == "ceiling_lining" and "member_room_entity_ids" in q.metadata:
            assert q.input_entity_ids == (stable_contract_id("layered_plan_building_ceiling", {
                "source": sha256(pdf).hexdigest(), "page": 1, "rooms": sorted(q.metadata["member_room_entity_ids"])},
                digest_chars=32),)


def test_the_measurement_records_buildings_without_changing_its_review_output():
    m = M.measure_layered_plan(sheet(), 1, door_head_mm=2100.0)
    by_name = {r.names: b for r, b in zip(m.rooms, m.room_buildings)}
    assert by_name == {("LIVING",): 0, ("BED",): 0, ("STORE",): 1} and len(m.enclosed_m2) == 2
    assert set(m.to_dict()) == {f.name for f in fields(m)} - {"room_buildings"} | {"totals"}
    before = m.room_buildings
    assert set(building_ceiling_rooms(m).values()) == {0, 1} and m.room_buildings == before


def test_the_handoff_passes_the_switch_only_when_asked(tmp_path, monkeypatch):
    import pb_layered_plan_publication as P
    from tools.run_source_closed_project_handoff import _adopt_layered_plan_publication

    seen = []

    def fake(payload, **kwargs):
        seen.append(kwargs)
        return P.LayeredPlanPublication("abstained", "no_page_measures")

    monkeypatch.setattr(P, "publish_whole_project", fake)
    source = tmp_path / "plan.pdf"
    source.write_bytes(b"%PDF-1.4 fake")
    import hashlib
    sha = hashlib.sha256(source.read_bytes()).hexdigest()
    for on in (False, True):
        summary = {}
        assert _adopt_layered_plan_publication(
            summary, pdf_path=source, output_dir=tmp_path / "out", project_id="p", workspace_id=1, source_sha256=sha,
            family_runs=(), combined=None, customer_rows=(), building_ceiling_totals=on) is None
        assert summary["layered_plan_publication"].get("building_ceiling_totals", False) is on
    assert seen == [dict(project_id="p", workspace_id=1), dict(project_id="p", workspace_id=1, building_ceiling_totals=True)]


def test_the_all_roles_runner_forwards_the_switch_only_when_asked(tmp_path, monkeypatch):
    from test_gpt3_owner_all_source_role_handoff import _fake_sources, module

    project, root, _docs = _fake_sources(tmp_path, monkeypatch)
    for on in (False, True):
        calls = []
        monkeypatch.setattr(module, "run_logged", lambda command, *a, calls=calls, **k: (calls.append(command), (1, "failed", {}))[1])
        result = module.produce_all_source_roles(project_id=project, source_dir=root, output_dir=tmp_path / f"replay{on}",
                                                 **({"layered_building_ceiling_totals": True} if on else {}))
        assert len(calls) == 2 and all(("--layered-building-ceiling-totals" in c) is on for c in calls)
        assert result.get("requested_source_controls", {}).get("layered_building_ceiling_totals", False) is on
    with pytest.raises(ValueError, match="layered_building_ceiling_totals"):
        module.produce_all_source_roles(project_id=module.PROJECTS[0], source_dir=tmp_path,
                                        output_dir=tmp_path / "not-created", layered_building_ceiling_totals=1)
    assert not (tmp_path / "not-created").exists()
