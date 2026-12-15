"""Opt-in whole-building ceiling rows of the layered plan publication (owner request, 12 December 2026).

Off by default. When on, the flat ceiling rows of the rooms inside one closed building outline become one row, the sum
of the same room areas; a room named GARAGE keeps its own row; any room not inside exactly one outline keeps every room
on its own row. Every ceiling row then carries the owner's allowance of 10 mm past each wall face (perimeter x 10 mm)."""
from dataclasses import fields, replace
from math import fsum

import pytest

import pb_layered_plan_measurement_shadow as M
from pb_layered_plan_publication import OWNER_CEILING_ALLOWANCE_MM, building_ceiling_rooms, publish_layered_plan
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


def rooms_of(pdf):
    m = M.measure_layered_plan(pdf, 1, door_head_mm=2100.0)
    return {r.names[0]: r for r in m.rooms}


def with_allowance(*rooms):
    return round(fsum(r.area_m2 + r.perimeter_m * OWNER_CEILING_ALLOWANCE_MM / 1000.0 for r in rooms), 3)


def test_each_building_gets_one_row_the_sum_of_its_rooms_plus_the_allowance():
    pdf = sheet()
    off, on, room = publish(pdf), publish(pdf, building_ceiling_totals=True), rooms_of(pdf)
    assert ceilings(on) == [("Building 1 of 2, 2 rooms", with_allowance(room["LIVING"], room["BED"])),
                            ("Building 2 of 2, 1 room", with_allowance(room["STORE"]))]
    # 4000 x 3000 and 3000 x 3000 clear, perimeters 14 m and 12 m; 2800 x 3000, perimeter 11.6 m
    assert ceilings(on, 1) == [("Building 1 of 2, 2 rooms", pytest.approx(21.0 + 26 * 0.01, abs=0.15)),
                               ("Building 2 of 2, 1 room", pytest.approx(8.4 + 11.6 * 0.01, abs=0.1))]
    total = next(q for q in on.quantities if q.family == "ceiling_lining" and q.metadata["location"].startswith("Building 1"))
    assert total.metadata["member_rooms"] == ["BED", "LIVING"] and len(total.metadata["member_room_entity_ids"]) == 2
    assert total.metadata["measured_area_m2"] == round(fsum(dict(ceilings(off))[n] for n in ("BED", "LIVING")), 3)
    assert total.metadata["owner_allowance_mm"] == 10.0
    assert total.metadata["allowance_m2"] == pytest.approx(total.value - total.metadata["measured_area_m2"], abs=0.002)
    assert total.status == "corroborated" and "one closed building outline" in total.metadata["measurement_basis"]
    assert "10 mm past every wall face" in total.metadata["measurement_basis"]
    assert not any("owner_allowance_mm" in q.metadata for q in off.quantities)
    assert on.status == "published" and len(on.customer_rows) == len(on.quantities) == len(on.sealed_run.quantities)
    assert all(row["quantity_status"] == "To review" for row in on.customer_rows)


def test_nothing_but_the_room_ceiling_and_repeated_floor_rows_changes():
    pdf = sheet()
    off, on = publish(pdf), publish(pdf, building_ceiling_totals=True)
    rest = lambda r: sorted((q.quantity_id, q.value) for q in r.quantities if q.family not in ("ceiling_lining", "floor_area"))
    assert rest(on) == rest(off) and on.not_published == off.not_published


def test_a_garage_keeps_its_own_row_and_a_building_of_only_a_garage_adds_none():
    pdf = sheet("GARAGE")
    on = publish(pdf, building_ceiling_totals=True)
    assert [name for name, _v in ceilings(on)] == ["Building 1 of 2, 2 rooms", "GARAGE"]
    garage = rooms_of(pdf)["GARAGE"]
    assert dict(ceilings(on))["GARAGE"] == with_allowance(garage) == pytest.approx(8.4 + 11.6 * 0.01, abs=0.1)
    row = next(q for q in on.quantities if q.family == "ceiling_lining" and q.metadata["location"] == "GARAGE")
    assert row.metadata["measured_area_m2"] == garage.area_m2 and row.metadata["owner_allowance_mm"] == 10.0


def test_a_room_not_inside_exactly_one_building_keeps_every_room_on_its_own_row(monkeypatch):
    real = M.measure_layered_plan
    for unsure in ((0, 0, -1), (0, 0)):
        monkeypatch.setattr(M, "measure_layered_plan", lambda *a, unsure=unsure, **k: replace(real(*a, **k), room_buildings=unsure))
        pdf = sheet()
        on, room = publish(pdf, building_ceiling_totals=True), rooms_of(pdf)
        assert ceilings(on) == [(n, with_allowance(room[n])) for n in ("BED", "LIVING", "STORE")]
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
    hidden = {"room_buildings", "room_rings_pdf_pts", "building_rings_pdf_pts", "ceiling_height_witnesses"}
    assert set(m.to_dict()) == {f.name for f in fields(m)} - hidden | {"totals"}
    before = m.room_buildings
    assert set(building_ceiling_rooms(m).values()) == {0, 1} and m.room_buildings == before


def test_two_buildings_keep_independent_geometry_height_and_allowance_receipts():
    from hashlib import sha256
    from shapely.geometry import Polygon
    from pb_migration_contracts import stable_contract_id

    pdf = sheet()
    result = publish(pdf, building_ceiling_totals=True)
    ceilings = [q for q in result.quantities if q.family == "ceiling_lining"]
    assert len(ceilings) == 2
    outlines, members = [], set()
    for q in ceilings:
        proof = q.metadata["source_layered_ceiling_scope"]
        pid = q.metadata["source_layered_ceiling_scope_id"]
        assert pid == stable_contract_id("layered_ceiling_source_scope", proof, digest_chars=32)
        assert pid in q.evidence_ids
        assert proof["source_sha256"] == sha256(pdf).hexdigest()
        assert proof["source_page"] == "1" and proof["scale_witness_ids"]
        assert proof["source_height_witnesses"]
        assert all(w["source_page"] == "2" and w["height_mm"] == 2700
                   and w["figure_word"] and w["ceiling_words"] and w["floor_words"]
                   for w in proof["source_height_witnesses"])
        polygon = lambda rings: Polygon(rings[0], rings[1:])
        outline = polygon(proof["outline_rings_pdf_pts"])
        outlines.append(outline)
        ids = {m["room_entity_id"] for m in proof["members"]}
        assert ids == set(q.metadata["member_room_entity_ids"]) and not members & ids
        members.update(ids)
        assert all(outline.covers(polygon(m["wall_face_rings_pdf_pts"])) for m in proof["members"])
        assert all(m["allowance_m2"] == pytest.approx(m["perimeter_m"] * 0.01)
                   for m in proof["members"])
        assert q.value == pytest.approx(fsum(m["measured_area_m2"] + m["allowance_m2"]
                                             for m in proof["members"]), abs=0.00051)
    assert outlines[0].intersection(outlines[1]).area == 0


def test_building_membership_requires_the_whole_room_not_its_centre():
    from shapely.geometry import box
    room = box(0, 0, 10, 10)
    assert M._unique_building_membership(room, (box(-1, -1, 11, 11),)) == 0
    assert M._unique_building_membership(room, (box(0, 0, 6, 10),)) == -1
    assert M._unique_building_membership(room, (box(-1, -1, 11, 11), box(9, 0, 12, 10))) == -1
    measured = M.measure_layered_plan(sheet(), 1, door_head_mm=2100.0)
    assert building_ceiling_rooms(replace(measured, room_buildings=tuple(1 - b for b in measured.room_buildings))) == {}
    assert building_ceiling_rooms(replace(measured, room_rings_pdf_pts=())) == {}
    # Correct indices cannot authenticate a metric from another room.
    changed = replace(measured.rooms[0], perimeter_m=measured.rooms[0].perimeter_m + 1)
    assert building_ceiling_rooms(replace(measured, rooms=(changed, *measured.rooms[1:]))) == {}


def test_explicit_raked_tag_is_not_issued_as_flat_building_coverage(monkeypatch):
    import pb_layered_plan_publication as publication
    from test_layered_plan_publication import confirmed
    pdf = sheet()
    confirmed(monkeypatch)
    monkeypatch.setattr(publication, "_explicit_raked_rooms",
                        lambda plan, words, shapes: {id(r) for r in plan.rooms if r.where == "LIVING"})
    on = publish(pdf, building_ceiling_totals=True)
    assert {name for name, _ in ceilings(on)} == {"BED", "STORE"}
    assert any("raked ceiling" in n["reason"] for n in on.not_published)
    assert publication.publish_whole_project(pdf, project_id="p", workspace_id=1,
                                             building_ceiling_totals=True).reason == "explicit_raked_scope_requires_independent_issuer"


def test_owner_allowance_cannot_be_applied_to_unknown_perimeter():
    from pb_layered_plan_publication import ceiling_allowance_from_perimeter_m
    assert ceiling_allowance_from_perimeter_m(20) == pytest.approx(0.2)
    for value in (0, -1, float("nan"), float("inf")):
        with pytest.raises(ValueError):
            ceiling_allowance_from_perimeter_m(value)


def test_scoped_workspace_ceiling_reuses_one_plan_and_the_same_sealed_issuer(tmp_path, monkeypatch):
    from hashlib import sha256
    import pb_layered_plan_publication as P
    from pb_source_floor_plan_page_scope import (
        FLOOR_PLAN, NOT_FLOOR_PLAN, SourceFloorPlanPageDecision, SourceFloorPlanPageScope,
    )
    from test_layered_plan_publication import confirmed

    pdf = sheet()
    path = tmp_path / "plan.pdf"
    path.write_bytes(pdf)
    confirmed(monkeypatch)
    expected = tuple(r for r in publish(pdf, building_ceiling_totals=True).customer_rows
                     if r["quantity_family"] == "ceiling_lining")
    floor = SourceFloorPlanPageDecision(0, FLOOR_PLAN, "bound", view_types=("floor_plan",), sheet_role="floor_plan")
    section = SourceFloorPlanPageDecision(1, NOT_FLOOR_PLAN, "bound", view_types=("section",), sheet_role="section")
    scope = SourceFloorPlanPageScope((floor, section), (0, 1), (0,), (1,))
    args = dict(source_sha256=sha256(pdf).hexdigest(), source_scope=scope, selected_page_indices=(0, 1),
                project_id="p", workspace_id=1)
    original = M.measure_layered_plan
    calls = []

    def measured(*a, **kw):
        calls.append(a[1])
        return original(*a, **kw)

    monkeypatch.setattr(M, "measure_layered_plan", measured)
    monkeypatch.setattr(P, "_detail_readings", lambda *_: pytest.fail("ceiling-only route read unrelated details"))
    recovered = P.project_scoped_layered_ceiling_rows(path, **args)
    assert recovered == expected and len(recovered) == 2
    assert calls == [1]
    assert P.project_scoped_layered_ceiling_rows(path, **{**args, "source_sha256": "b" * 64}) == ()
    mixed = replace(scope, decisions=(replace(floor, view_types=("floor_plan", "elevation")), section))
    assert P.project_scoped_layered_ceiling_rows(path, **{**args, "source_scope": mixed}) == ()
    wrong_height = replace(scope, decisions=(floor, replace(section, sheet_role="detail", view_types=("detail",))))
    assert P.project_scoped_layered_ceiling_rows(path, **{**args, "source_scope": wrong_height}) == ()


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


def test_the_all_roles_runner_forwards_both_effective_modes(tmp_path, monkeypatch):
    from test_gpt3_owner_all_source_role_handoff import _fake_sources, module

    project, root, _docs = _fake_sources(tmp_path, monkeypatch)
    for on in (False, True):
        calls = []
        monkeypatch.setattr(module, "run_logged", lambda command, *a, calls=calls, **k: (calls.append(command), (1, "failed", {}))[1])
        result = module.produce_all_source_roles(project_id=project, source_dir=root, output_dir=tmp_path / f"replay{on}",
                                                 layered_building_ceiling_totals=on)
        assert len(calls) == 2 and all(("--layered-building-ceiling-totals" in c) is on for c in calls)
        assert all(("--no-layered-building-ceiling-totals" in c) is (not on) for c in calls)
        assert result["layered_building_ceiling_totals"] is on
        assert result.get("requested_source_controls", {}).get("layered_building_ceiling_totals", False) is on
    calls=[]
    monkeypatch.setattr(module,"run_logged",lambda command,*a,**k:(calls.append(command),(1,"failed",{}))[1])
    result=module.produce_all_source_roles(project_id=project,source_dir=root,output_dir=tmp_path/"default")
    assert result["layered_building_ceiling_totals"] is True
    assert all("--layered-building-ceiling-totals" in cmd for cmd in calls)
    with pytest.raises(ValueError, match="layered_building_ceiling_totals"):
        module.produce_all_source_roles(project_id=module.PROJECTS[0], source_dir=tmp_path,
                                        output_dir=tmp_path / "not-created", layered_building_ceiling_totals=1)
    assert not (tmp_path / "not-created").exists()


@pytest.mark.parametrize("enabled", (False, True))
def test_the_benchmark_runner_forwards_both_effective_modes(tmp_path, monkeypatch, enabled):
    from tools import gpt3_owner_all_source_role_handoff as handoff
    from tools import run_frozen120_owner_benchmark as runner

    seen = []
    monkeypatch.setattr(handoff, "produce_all_source_roles", lambda **kwargs: (seen.append(kwargs), {"status": "COMPLETE"})[1])
    runner._produce_project("synthetic", tmp_path, tmp_path / "out", 20,
                            layered_building_ceiling_totals=enabled, chain_room_areas=enabled)
    assert seen[0]["layered_building_ceiling_totals"] is enabled
    assert seen[0]["chain_room_areas"] is enabled
    maps = tmp_path / "maps"
    maps.mkdir()
    context = runner._checkpoint_context("app", maps, (), False, enabled, enabled)
    assert context["publication_controls_schema"] == 2
    assert context["layered_building_ceiling_totals"] is enabled and context["chain_room_areas"] is enabled
    assert (context == runner._checkpoint_context("app", maps, (), False)) is enabled


@pytest.mark.parametrize("mode", ("--check-only", "--saved-run-dir"))
def test_the_benchmark_runner_switch_needs_fresh_extraction(mode, tmp_path):
    from tools import run_frozen120_owner_benchmark as runner

    args = [mode] if mode == "--check-only" else [mode, str(tmp_path)]
    with pytest.raises(SystemExit) as exc:
        runner.main(["--layered-building-ceiling-totals", *args])
    assert exc.value.code == 2
    with pytest.raises(ValueError, match="layered_building_ceiling_totals"):
        runner.run_benchmark(source_dir=tmp_path, identity_map_dir=tmp_path, output_dir=tmp_path / "x", timeout_min=1,
                             layered_building_ceiling_totals=1)
    with pytest.raises(ValueError, match="fresh extraction"):
        runner.run_benchmark(source_dir=tmp_path, identity_map_dir=tmp_path, output_dir=tmp_path / "x", timeout_min=1,
                             saved_run_dir=tmp_path, layered_building_ceiling_totals=True)


# ---- one row per measured surface, and open spaces whose ceiling the plan says is lined (B122/B124, 12 December 2026)

from pb_layered_plan_publication import lined_ceiling_names, open_space_name  # noqa: E402


def porch_sheet(note="PORCH CEILING LINED WITH FC SHEET", porch_area="3.00", shift=(100, 100)):
    """The two-room sheet with an open porch below it, an area table that balances, and (optionally) a ceiling note."""
    import fitz

    names = (*NAMES, ("PORCH", 2000, 4300), ("TILES", 2000, 4700))
    with fitz.open(stream=plan(labels=[*LABELS, *ROOMS], names=names, shift=shift), filetype="pdf") as doc:
        page = doc[0]
        x, y = 560 + shift[0] - 100, 560 + shift[1] - 100
        total = 21.0 + float(porch_area)
        for i, line in enumerate(("LIVING AREA: 21.00m2", f"PORCH AREA: {porch_area}m2", f"TOTAL FLOOR AREA: {total:.2f}m2")):
            page.insert_text((x, y + 12 * i), line, fontsize=8)
        if note:
            page.insert_text((x, y - 60), note, fontsize=6)
        return doc.tobytes()


def surface_rows(result, family):
    return sorted((q.metadata["location"], q.value) for q in result.quantities if q.family == family)


def test_lined_ceiling_notes_name_the_space_on_their_own_line():
    words = lambda *lines: [(0, 0, 1, 1, w, b, 0, i) for b, line in enumerate(lines) for i, w in enumerate(line.split())]
    assert lined_ceiling_names(words("ALFRESCO CEILING LINED WITH PLASTER", "PORCH CEILING LINED")) == {"ALFRESCO", "PORCH"}
    # look-alikes: no space named, ceiling not lined, the words on different lines
    assert lined_ceiling_names(words("CEILING LINED WITH FC", "PORCH CEILING NOT LINED", "DECK CEILING", "LINED")) == set()
    # word order inside a line comes from the word number, not from list order
    assert lined_ceiling_names(list(reversed(words("PORCH CEILING LINED")))) == {"PORCH"}
    assert open_space_name("GF PORCH AREA") == "PORCH" and open_space_name("ALFRESCO AREA:".rstrip(":")) == "ALFRESCO"
    assert open_space_name("AREA") == ""


def test_an_open_space_gets_a_ceiling_row_only_when_the_plan_says_its_ceiling_is_lined(monkeypatch):
    from test_layered_plan_publication import confirmed

    confirmed(monkeypatch)
    lined, unlined = porch_sheet(), porch_sheet(note=None)
    off, on, bare = publish(lined), publish(lined, building_ceiling_totals=True), publish(unlined, building_ceiling_totals=True)
    assert ("Porch", 3.0) in surface_rows(on, "floor_finish_area")
    assert [r for r in surface_rows(on, "ceiling_lining") if r[0] == "Porch"] == [("Porch", 3.0)]
    porch = next(q for q in on.quantities if q.family == "ceiling_lining" and q.metadata["location"] == "Porch")
    assert porch.authority == "figured_dimension" and "PORCH CEILING LINED" in porch.metadata["measurement_basis"]
    assert all(r[0] != "Porch" for r in surface_rows(off, "ceiling_lining"))           # off: unchanged
    assert all(r[0] != "Porch" for r in surface_rows(bare, "ceiling_lining"))          # no note: no row, and it says why
    assert any(n["item"] == "Porch: ceiling" for n in bare.not_published)


def test_a_room_floor_is_issued_once_when_its_finish_row_carries_the_same_measurement():
    pdf = sheet()
    off, on = publish(pdf), publish(pdf, building_ceiling_totals=True)
    finished = {q.metadata["floor_area_entity_id"]: q.value for q in on.quantities
                if q.family == "floor_finish_area" and "floor_area_entity_id" in q.metadata}
    assert finished                                                                     # the synthetic rooms are finished
    off_floor = {q.input_entity_ids[0]: q.value for q in off.quantities if q.family == "floor_area"}
    on_floor = {q.input_entity_ids[0]: q.value for q in on.quantities if q.family == "floor_area"}
    assert set(on_floor) == set(off_floor) - set(finished)
    assert all(off_floor[e] == v for e, v in finished.items())                          # same measurement, once
    # every other row (openings, wall faces, finishes) keeps its id and value
    keep = lambda r: sorted((q.quantity_id, q.value) for q in r.quantities if q.family not in ("ceiling_lining", "floor_area"))
    assert keep(on) == keep(off)


def test_the_porch_ceiling_moves_with_the_drawing_and_replays_with_the_same_id(monkeypatch):
    from test_layered_plan_publication import confirmed

    confirmed(monkeypatch)
    rows = lambda pdf: [(q.metadata["location"], q.value) for q in publish(pdf, building_ceiling_totals=True).quantities
                        if q.family == "ceiling_lining" and q.metadata["location"] == "Porch"]
    ids = lambda pdf: [q.quantity_id for q in publish(pdf, building_ceiling_totals=True).quantities
                       if q.family == "ceiling_lining" and q.metadata["location"] == "Porch"]
    here, moved = porch_sheet(), porch_sheet(shift=(160, 130))
    assert rows(here) == rows(moved) == [("Porch", 3.0)]
    assert ids(here) == ids(here)


def test_the_handoff_switch_is_on_by_default_and_the_no_form_turns_it_off():
    """Owner, 13 December 2026: default on once GPT MAX has verified; ``--no-layered-building-ceiling-totals`` is off."""
    import inspect

    from tools import run_source_closed_project_handoff as handoff

    base = ["--pdf", "x.pdf", "--project-id", "p", "--output-dir", "out"]
    assert handoff._parser().parse_args(base).layered_building_ceiling_totals is True
    assert handoff._parser().parse_args(base + ["--no-layered-building-ceiling-totals"]).layered_building_ceiling_totals is False
    for fn in (handoff.generate_project_handoff, handoff._generate_project_handoff_locked):
        assert inspect.signature(fn).parameters["layered_building_ceiling_totals"].default is True


def test_detail_finish_replaces_only_its_paired_room_frame_floor(monkeypatch):
    from types import SimpleNamespace
    import pb_layered_plan_publication as publication
    pdf = sheet()
    measured = M.measure_layered_plan(pdf, 1, door_head_mm=2100.0)
    target, = [r for r in measured.rooms if r.floor_finish == "TILES"]
    mm = measured.scale.mm_per_point
    w = (target.box[2] - target.box[0])*mm - 20
    h = (target.box[3] - target.box[1])*mm - 20
    detail = SimpleNamespace(status="RESOLVED", floor_finish="TILES", width_mm=w,
                             depth_mm=h, area_m2=w*h/1e6, room_rect_pdf_pts=(100,100,200,200))
    monkeypatch.setattr(publication, "_detail_readings", lambda *a: ([(2,detail)], [], [], []))
    # Source trace page must be part of the PDF. The actual room measurement
    # still comes from the unchanged first page; the focused test supplies
    # the independently resolved detail-reader output.
    import fitz
    with fitz.open(stream=pdf,filetype="pdf") as doc:
        doc.new_page()
        pdf=doc.tobytes()
    legacy = publish(pdf, building_ceiling_totals=False)
    corrected = publish(pdf, building_ceiling_totals=True)
    assert any(q.family=="floor_finish_area" and q.metadata["location"]==target.where
               and q.metadata["source_page"]=="2" for q in corrected.quantities)
    assert not any(q.family=="floor_area" and q.metadata["location"]==target.where
                   for q in corrected.quantities)
    assert any(q.family=="floor_area" and q.metadata["location"]=="STORE" for q in corrected.quantities)
    assert any(q.family=="floor_area" and q.metadata["location"]==target.where for q in legacy.quantities)
    assert {q.quantity_id for q in legacy.quantities if q.family=="floor_finish_area"} == {
        q.quantity_id for q in corrected.quantities if q.family=="floor_finish_area"}
    # Ambiguous detail ownership cannot suppress either frame on its own.
    monkeypatch.setattr(publication, "_detail_readings", lambda *a: ([(2,detail),(2,detail)], [], [], []))
    ambiguous=publish(pdf, building_ceiling_totals=True)
    assert not any(q.family=="floor_finish_area" and q.metadata["source_page"]=="2" for q in ambiguous.quantities)
    assert any(q.family=="floor_finish_area" and q.metadata["location"]==target.where
               for q in ambiguous.quantities)


def test_explicit_pitched_tag_excluded_from_flat_building_scope():
    from types import SimpleNamespace
    from shapely.geometry import box
    from pb_layered_plan_publication import _explicit_raked_rooms
    a,b=SimpleNamespace(),SimpleNamespace()
    plan=SimpleNamespace(rooms=(a,b))
    words=[(3,3,8,4,"[PITCHED",1,0,0),(8,3,10,4,"CEILING]",1,0,1)]
    assert _explicit_raked_rooms(plan,words,(box(0,0,12,12),box(20,20,40,40)))=={id(a)}
