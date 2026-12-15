"""Default-off chain-room customer rows: switch plumbing, unchanged default, and the publisher's own guards."""
from __future__ import annotations

import inspect

import pytest

import pb_chain_room_publication as publication
from pb_migration_contracts import EvidenceResolutionStatus


def _row(page, location, family="floor_area"):
    return {"commercial_projection_provenance": {"quantity": {
        "family": family, "metadata": {"page_no": page, "location": location}}}}


def test_general_page_is_the_one_page_of_the_runs_floor_rows():
    page, names = publication._general_page([_row(7, "Office"), _row(7, "COLD ROOM"), _row(9, "x", "ceiling_lining")])
    assert page == 7 and names == {"OFFICE", "COLD ROOM"}


def test_floor_rows_on_several_pages_or_none_give_no_general_page():
    assert publication._general_page([_row(7, "A"), _row(8, "B")])[0] is None
    assert publication._general_page([])[0] is None


def test_without_a_general_page_nothing_is_published():
    result = publication.publish_chain_rooms(b"%PDF-1.4", project_id="p", workspace_id=1, existing_rows=())
    assert result.status == "abstained" and result.reason == "run_has_no_single_floor_plan_page"
    assert result.quantities == () and result.customer_rows == ()


def test_rooms_already_published_are_left_to_their_rows(monkeypatch):
    class Record:
        status = EvidenceResolutionStatus.CANDIDATE
        reason_code = "registered_room_chain_run_width_and_depth"
        width_mm, depth_mm = 2536.0, 3570.0
        rectangle_area_m2 = 9.05352
        outline_area_m2 = 9.0
        width_dimension_ids, depth_dimension_ids = ("w",), ("d",)
        record_id = "r"
        sheet_translation_pt = (0.0, 0.0)

        def __init__(self, name):
            self.room_name = name
            self.general_ring_bbox = (0.0, 0.0, 10.0, 10.0)

    import pb_labelled_chain_room_dimension_shadow as shadow
    monkeypatch.setattr(publication, "_finish_sheet_pages", lambda *a: (10,))
    monkeypatch.setattr(shadow, "measure_registered_sheet", lambda *a, **k: (Record("OFFICE"),))
    rows = [_row(7, "Office"), _row(7, "Office", "wall_net_area")]
    result = publication.publish_chain_rooms(b"x", project_id="p", workspace_id=1, existing_rows=rows)
    assert result.status == "abstained" and result.reason == "every_measured_room_is_already_published"


def test_wall_rows_count_only_their_own_family():
    rows = [_row(7, "Office"), _row(7, "PWD", "wall_net_area")]
    assert publication._locations(rows, "wall_net_area") == {"PWD"}
    assert publication._locations(rows, "floor_area") == {"OFFICE"}


def test_handoff_issues_chain_rooms_by_default_and_runners_only_forward_requests():
    from tools import gpt3_owner_all_source_role_handoff as roles
    from tools import run_frozen120_owner_benchmark as bench
    from tools import run_source_closed_project_handoff as handoff

    # owner approved switching the chain-room rows on (12 Dec 2026)
    for function in (handoff.generate_project_handoff, handoff._generate_project_handoff_locked):
        assert inspect.signature(function).parameters["chain_room_areas"].default is True
    # Omission resolves to ON for fresh extraction, explicit OFF is preserved,
    # and saved-run scoring must not reinterpret an extraction mode.
    assert inspect.signature(roles.produce_all_source_roles).parameters["chain_room_areas"].default is None
    assert inspect.signature(bench._produce_project).parameters["chain_room_areas"].default is True
    assert inspect.signature(bench.run_benchmark).parameters["chain_room_areas"].default is None


def test_handoff_cli_switch_is_on_unless_turned_off():
    from tools import run_source_closed_project_handoff as handoff

    base = ["--pdf", "x.pdf", "--project-id", "p", "--output-dir", "o"]
    assert handoff._parser().parse_args(base).chain_room_areas is True
    assert handoff._parser().parse_args(base + ["--chain-room-areas"]).chain_room_areas is True
    assert handoff._parser().parse_args(base + ["--no-chain-room-areas"]).chain_room_areas is False


def test_all_roles_runner_forwards_the_switch_as_a_requested_control():
    from tools import gpt3_owner_all_source_role_handoff as roles

    with pytest.raises(ValueError, match="chain_room_areas must be a boolean or None"):
        roles.produce_all_source_roles(project_id="p", source_dir=".", output_dir=".", chain_room_areas="yes")


def test_benchmark_runner_refuses_the_switch_when_only_rescoring(tmp_path):
    from tools import run_frozen120_owner_benchmark as bench

    for mode in (True, False):
        with pytest.raises(ValueError, match="chain_room_areas requires fresh extraction"):
            bench.run_benchmark(source_dir=tmp_path, identity_map_dir=tmp_path, output_dir=tmp_path,
                                saved_run_dir=tmp_path, timeout_min=1, chain_room_areas=mode)


def test_benchmark_checkpoint_context_names_both_effective_modes(tmp_path):
    from tools import run_frozen120_owner_benchmark as bench

    off = bench._checkpoint_context("app", tmp_path, (), False, False, False)
    assert off["chain_room_areas"] is False and off["layered_building_ceiling_totals"] is False
    assert off["publication_controls_schema"] == 2
    assert bench._checkpoint_context("app", tmp_path, (), False)["chain_room_areas"] is True
    assert bench._checkpoint_context("app", tmp_path, (), False, False, True)["chain_room_areas"] is True


def test_a_room_that_is_not_its_chains_rectangle_gets_no_area_rows(monkeypatch):
    from types import SimpleNamespace

    class Record:
        status = EvidenceResolutionStatus.CANDIDATE
        reason_code = "registered_room_chain_run_width_and_depth"
        width_mm, depth_mm = 1700.0, 3100.0
        rectangle_area_m2 = 5.27
        outline_area_m2 = 4.28
        width_dimension_ids, depth_dimension_ids = ("w",), ("d",)
        record_id = "r"
        sheet_translation_pt = (0.0, 0.0)
        room_name = "LAUNDRY"
        general_ring_bbox = (0.0, 0.0, 10.0, 10.0)

    import pb_labelled_chain_room_dimension_shadow as shadow
    monkeypatch.setattr(publication, "_finish_sheet_pages", lambda *a: (10,))
    monkeypatch.setattr(shadow, "measure_registered_sheet", lambda *a, **k: (Record(),))
    monkeypatch.setattr(publication, "_floor_finish_codes", lambda *a: ())
    import pb_source_rcp_ceiling_correspondence_registrar as rcp
    monkeypatch.setattr(rcp, "rcp_set_evidence", lambda *a: None)
    face = SimpleNamespace(general_ring_bbox=(0.0, 0.0, 10.0, 10.0), reason_code="room_not_the_rectangle_of_its_chains",
                           room_name="LAUNDRY", status=EvidenceResolutionStatus.ABSTAINED, unresolved_closure_ids=())
    monkeypatch.setattr(publication, "_wall_face_evidence", lambda *a: ([], {}, (), (face,)))
    result = publication.publish_chain_rooms(b"x", project_id="p", workspace_id=1, existing_rows=[_row(7, "Office")])
    assert result.status == "abstained"
    assert {"item": "LAUNDRY", "reason": "room_not_the_rectangle_of_its_chains"} in result.not_published

def test_existing_floor_owner_requires_exact_source_plane_and_unique_location():
    row = {"quantity_family":"floor_area", "source_sha256":"a"*64,
           "source_page":"7","source_bbox":(0,0,10,10),"quantity_id":"q",
           "canonical_entity_ids":("floor",),
           "commercial_projection_provenance":{"quantity":{
               "quantity_id":"q","family":"floor_area","abstained":False,
               "blocking_reasons":(),"input_entity_ids":("floor",),
               "metadata":{"location":"Office"}}}}
    args = ("a"*64,7,"OFFICE",(0,0,10,10))
    assert publication._owned_floor_matches((row,), *args)
    assert not publication._owned_floor_matches((row,row), *args)
    assert not publication._owned_floor_matches((dict(row,source_page="8"),), *args)
    assert not publication._owned_floor_matches((dict(row,source_bbox=(0,0,5,10)),), *args)


def test_rectangular_physical_wall_gross_and_net_references_preserve_legacy_net():
    from types import SimpleNamespace
    from tests.test_chain_room_wall_face_shadow import room, ring, door, run
    r=room();r.width_dimension_ids=("w",);r.depth_dimension_ids=("d",)
    d=door();d.gap_mm=d.width_mm
    from dataclasses import replace
    def with_height(face):
        return replace(face,height_source_receipt={"source_sha256":"s",
            "source_plan_page":"1","rcp_page":"2","chain_record_id":r.record_id,
            "ceiling_height_mm":face.height_mm,"room_polygon_pdf_pts":((0,0),(1,0),(1,1),(0,1))})
    face=with_height(run([r],[ring()],[d])[0])
    # Verify the existing issuer seam emits exact, non-billable gross and net
    # reference identities only when the physical-review lane is requested.
    def project(reference, source_face=face):
        rows=[];missing=[]
        publication._issue_wall_faces(([r],{r.record_id:1},[d],[source_face]),1,set(),
            lambda family,entity,value,**meta:rows.append((family,entity,value,meta)),missing,
            entity_of=lambda _: "room",physical_reference_only=reference)
        return rows,missing
    regular,missing=project(False)
    assert not missing
    assert [r[0] for r in regular]==["wall_net_area"]
    rows,missing=project(True)
    assert not missing
    assert [(r[0],r[2]) for r in rows]==[("wall_gross_area",face.gross_area_m2),("wall_net_area",face.net_area_m2)]
    assert all(r[3]["inclusion_status"]=="EXCLUSION" and r[3]["row_role"]=="reference_only"
               and r[3]["commercial_finish_permission"] is False for r in rows)
    assert rows[1][1:3]==regular[0][1:3]
    assert rows[0][3]["source_rcp_height_evidence"]["rcp_page"]=="2"
    assert rows[0][3]["additional_evidence_ids"]==(rows[0][3]["source_rcp_height_evidence_id"],)
    unresolved=with_height(run([r],[ring(("c1","c2"))],[d])[0])
    gross_only,blockers=project(True,unresolved)
    assert [(q[0],q[2]) for q in gross_only]==[("wall_gross_area",face.gross_area_m2)]
    assert blockers and unresolved.net_area_m2 is None
    assert not project(False,unresolved)[0]
    assert not project(True,replace(unresolved,height_source_receipt=None))[0]


def test_registered_wall_review_uses_source_scope_without_a_commercial_floor_row(tmp_path,monkeypatch):
    import hashlib
    import fitz
    from pb_drawing_evidence_binding import DrawingViewType
    from pb_source_floor_plan_page_scope import SourceFloorPlanPageScope,SourceFloorPlanPageDecision,FLOOR_PLAN,NOT_FLOOR_PLAN
    from pb_chain_room_wall_face_shadow import measure_wall_faces
    from tests.test_chain_room_wall_face_shadow import room,ring,door,BOX
    from pb_labelled_chain_room_dimension_shadow import measure_registered_sheet
    import pb_labelled_chain_room_dimension_shadow as labels
    import pb_source_rcp_ceiling_correspondence_registrar as rcp
    path=tmp_path/"three-views.pdf"
    with fitz.open() as doc:
        for _ in range(3):doc.new_page()
        doc.save(path)
    digest=hashlib.sha256(path.read_bytes()).hexdigest()
    def make_scope(selected):
        decisions=(
            SourceFloorPlanPageDecision(0,FLOOR_PLAN,"fixture",view_types=("floor_plan",),sheet_role="floor_plan"),
            SourceFloorPlanPageDecision(1,NOT_FLOOR_PLAN,"fixture",title="Floor Finishes & Partitions Plan",
                sheet_role="other_drawing",viewport_types=("legend","schedule")),
            SourceFloorPlanPageDecision(2,NOT_FLOOR_PLAN,"fixture",sheet_role=DrawingViewType.REFLECTED_CEILING_PLAN.value),
        )
        return SourceFloorPlanPageScope(tuple(d for d in decisions if d.page_index in selected),selected,(0,),tuple(v for v in selected if v))
    r=room();r.width_dimension_ids=("w",);r.depth_dimension_ids=("d",)
    d=door();d.gap_mm=d.width_mm
    proof={"source_sha256":digest,"source_plan_page":"1","rcp_page":"3",
           "chain_record_id":r.record_id,"ceiling_height_mm":2400.}
    face,=measure_wall_faces([r],[ring()],[d],{r.record_id:2400.},
                 source_sha256=digest,ceiling_height_receipts={r.record_id:proof})
    monkeypatch.setattr(publication,"_finish_sheet_pages",lambda *_:())
    monkeypatch.setattr(labels,"measure_registered_sheet",lambda *a,**kw:(r,))
    monkeypatch.setattr(rcp,"rcp_set_evidence",lambda *_:None)
    monkeypatch.setattr(publication,"_wall_face_evidence",lambda *_:([r],{r.record_id:1},[d],[face]))
    references=[]
    kwargs=dict(source_sha256=digest,project_id="p",workspace_id=1,existing_rows=(),wall_review_sink=references)
    out=publication.project_scoped_registered_chain_ceilings(path,source_scope=make_scope((0,1,2)),
                selected_page_indices=(0,1,2),**kwargs)
    assert not out
    assert {row["quantity_family"] for row in references}=={"wall_gross_area","wall_net_area"}
    assert all(row["inclusion_status"]=="EXCLUSION" and row["row_role"]=="reference_only"
               and row["source_sha256"]==digest for row in references)
    assert {row["quantity"] for row in references}=={face.gross_area_m2,face.net_area_m2}
    references.clear()
    assert publication.project_scoped_registered_chain_ceilings(path,source_scope=make_scope((0,1)),
                selected_page_indices=(0,1),**kwargs)==()
    assert not references
