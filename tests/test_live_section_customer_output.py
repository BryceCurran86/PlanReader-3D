from dataclasses import replace
from types import SimpleNamespace as NS
import pytest
import pb_live_section_customer_output as module
from pb_geometry_takeoff_model import MeasurementAuthorityType
from pb_source_closed_run_export import SourceClosedRunConflictError
from test_commercial_section_quantity import parent,binding
from test_section_source_closed_export import seal

def setup(monkeypatch, *, ceiling=False):
    p=parent("ceiling_area" if ceiling else "floor_area")
    p=replace(p,authority=MeasurementAuthorityType.DOCUMENTED_DIMENSION.value,
              metadata={**p.metadata,"figured_dimension_ids":("dim1","dim2")})
    b=binding(family="ceiling_lining" if ceiling else "floor_finish_area")
    result=seal(monkeypatch,(b,),p=p)
    monkeypatch.setattr(module,"seal_live_ceiling_sections" if ceiling else "seal_live_floor_sections",
                        lambda **kw:result)
    claim=NS(section_source_runtime=object(),
        canonical_floors=() if ceiling else (NS(canonical_floor_id="floor"),),
        canonical_ceilings=(NS(canonical_ceiling_id="ceiling"),) if ceiling else ())
    return claim

@pytest.mark.parametrize("ceiling",[False,True])
def test_actual_customer_verification(monkeypatch,ceiling):
    claim=setup(monkeypatch,ceiling=ceiling)
    sealed,rows,diagnostics=module.project_live_section_customer_output(
        claim=claim,workspace_id=1,project_id="test")
    assert not diagnostics and len(rows)==len(sealed.quantities)==1
    row=rows[0]
    assert row["quantity"]==8
    assert row["quantity_status"]=="To review"
    assert row["finish_system"]=="tile"
    assert row["element"]==("Ceiling lining area (FT1)" if ceiling else "Floor finish area (FT1)")

def test_competing_section_occurrence_rejected(monkeypatch):
    claim=setup(monkeypatch)
    claim.canonical_floors+=(NS(canonical_floor_id="another"),)
    run,rows,diagnostics=module.project_live_section_customer_output(
        claim=claim,workspace_id=1,project_id="test")
    assert run is None and not rows
    assert {entity for entity,reason in diagnostics if "competing sealed section" in reason} == {"floor","another"}

def test_no_runtime_source_no_publication():
    sealed,rows,diagnostics=module.project_live_section_customer_output(
        claim=NS(),workspace_id=1,project_id="test")
    assert sealed is None and not rows and diagnostics

def test_family_selection_excludes_ceiling(monkeypatch):
    claim=setup(monkeypatch,ceiling=True)
    sealed,rows,diagnostics=module.project_live_section_customer_output(
        claim=claim,workspace_id=1,project_id="test",families=("floor_finish_area",))
    assert sealed is None and not rows and not diagnostics


def test_select_exact_original_geometry_snapshot(monkeypatch):
    claim=setup(monkeypatch)
    parent=claim.canonical_floors[0]
    parent.snapshot_id="geometry"
    parent.revision_id="r"
    parent.source_sha256="a"*64
    parent.document_id="d"
    def source(snapshot):
        return NS(published_snapshot_for_revision=lambda revision:NS(
            snapshot=NS(snapshot_id=snapshot),
            revision=NS(source_sha256="a"*64,document_id="d")) if revision=="r" else None)
    claim.section_source_runtime=source("semantic")
    claim.section_geometry_source_runtime=source("geometry")
    original=module.seal_live_floor_sections
    def exporter(**kw):
        assert kw["source"] is claim.section_geometry_source_runtime
        return original(**kw)
    monkeypatch.setattr(module,"seal_live_floor_sections",exporter)
    _,rows,diagnostics=module.project_live_section_customer_output(
        claim=claim,workspace_id=1,project_id="test")
    assert len(rows)==1 and not diagnostics
    claim.section_geometry_source_runtime=source("another")
    run,rows,diagnostics=module.project_live_section_customer_output(
        claim=claim,workspace_id=1,project_id="test")
    assert run is None and not rows and diagnostics
    claim.section_source_runtime=source("geometry")
    claim.section_geometry_source_runtime=source("geometry")
    run,rows,diagnostics=module.project_live_section_customer_output(
        claim=claim,workspace_id=1,project_id="test")
    assert run is None and not rows and diagnostics

@pytest.mark.parametrize("ceiling", [False, True])
def test_geometry_only_runtime_reaches_live_app_gate(monkeypatch, ceiling):
    import ast
    from pathlib import Path
    claim = setup(monkeypatch, ceiling=ceiling)
    claim.section_geometry_source_runtime = claim.section_source_runtime
    claim.section_source_runtime = None
    tree = ast.parse(Path("pb_auto_geometry_v1219.py").read_text(encoding="utf-8"))
    gates = [node for node in ast.walk(tree) if isinstance(node, ast.If)
             and any(isinstance(call, ast.Call) and isinstance(call.func, ast.Name)
                     and call.func.id == "project_live_section_customer_output"
                     for stmt in node.body for call in ast.walk(stmt))]
    assert len(gates) == 2
    for gate in gates:
        predicate = compile(ast.Expression(gate.test), "<app section gate>", "eval")
        assert eval(predicate, {"claim": claim, "projected": []})
        assert not eval(predicate, {"claim": NS(), "projected": []})
    sealed, rows, diagnostics = module.project_live_section_customer_output(
        claim=claim, workspace_id=1, project_id="test")
    assert sealed is not None and len(rows)==1 and not diagnostics


@pytest.mark.parametrize("ceiling", [False, True])
def test_section_family_admission_preserves_sealed_identity_and_rejects_overlap(monkeypatch, ceiling):
    claim=setup(monkeypatch,ceiling=ceiling)
    run,rows,_=module.project_live_section_customer_output(claim=claim,workspace_id=1,project_id="test")
    family=rows[0]["quantity_family"]
    q,subset,accepted=module.admitted_section_family(run,rows,(),family=family)
    assert len(q)==len(subset.quantities)==len(accepted)==1
    assert q[0].quantity_id==subset.quantities[0].quantity_id
    assert accepted==rows
    assert module.admitted_section_family(run,rows,rows,family=family)==((),None,())
    old=dict(rows[0],quantity_id="other")
    assert module.admitted_section_family(run,rows,(old,),family=family)==((),None,())
    disjoint=dict(old,source_bbox=[1000,1000,1100,1100],canonical_entity_ids=[],commercial_projection_provenance={})
    assert module.admitted_section_family(run,rows,(disjoint,),family=family)[2]==rows


def test_commercial_exporter_recovers_parent_bounding_walls_before_seal(monkeypatch):
    import inspect
    from types import SimpleNamespace as NS
    claim=setup(monkeypatch)
    src=inspect.getsource(module.project_live_section_customer_output)
    assert "cursor_apply_authenticated_parent_bounding_walls_to_claim" in src
    room=NS(
        canonical_room_id="floor",
        bounding_wall_ids=("raw-a",),
        canonical_bounding_wall_ids=(),
        wall_relationships_complete=False,
        document_id="doc",
        revision_id="rev",
        source_sha256="a"*64,
        snapshot_id="snap",
        page_id="1",
    )
    wall=NS(
        canonical_wall_id="cw1",
        member_wall_candidate_ids=("raw-a",),
        role="internal_finished_wall_face",
        physical_identity_resolved=True,
        document_id="doc",
        revision_id="rev",
        source_sha256="a"*64,
        snapshot_id="snap",
        page_id="1",
        plan_members=(),
    )
    claim.canonical_rooms=(room,)
    claim.canonical_walls=(wall,)
    claim.canonical_floors=(NS(canonical_floor_id="floor", room_entity_id="floor",
                               bounding_wall_ids=(), canonical_bounding_wall_ids=()),)
    seen=[]
    original=module.seal_live_floor_sections
    def exporter(**kw):
        seen.append(kw["claim"].canonical_rooms[0].canonical_bounding_wall_ids)
        return original(**kw)
    monkeypatch.setattr(module,"seal_live_floor_sections",exporter)
    module.project_live_section_customer_output(claim=claim,workspace_id=1,project_id="test")
    assert seen and seen[0]==("cw1",)
    assert room.wall_relationships_complete is True


def test_parent_wall_recovery_is_reused_once_per_export_session(monkeypatch):
    import pb_cursor_raster_source_recognition_runtime as runtime
    from pb_section_material_session import SectionMaterialSession
    original = runtime.cursor_apply_authenticated_parent_bounding_walls_to_claim
    calls = []
    def recover(claim):
        calls.append(claim)
        return original(claim)
    claim = NS()
    other = NS()
    with SectionMaterialSession() as session:
        assert session.prepare_parent_walls(claim, recover) is claim
        assert session.prepare_parent_walls(claim, recover) is claim
        assert session.prepare_parent_walls(other, recover) is other
    with SectionMaterialSession() as session:
        assert session.prepare_parent_walls(claim, recover) is claim
    assert len(calls) == 3


def test_parent_wall_inventory_index_built_once_for_multiple_rooms(monkeypatch):
    import pb_cursor_raster_source_recognition_runtime as runtime
    original = runtime._cursor_walls_by_canonical_id
    calls = []
    def index(walls):
        calls.append(walls)
        return original(walls)
    monkeypatch.setattr(runtime, "_cursor_walls_by_canonical_id", index)
    claim = NS(canonical_rooms=tuple(NS(canonical_room_id=str(i)) for i in range(30)),
               canonical_walls=(NS(canonical_wall_id="w"),), canonical_floors=())
    runtime.cursor_apply_authenticated_parent_bounding_walls_to_claim(claim)
    assert len(calls) == 1


def test_floor_export_consumes_the_same_authenticated_scope_it_enumerates(monkeypatch):
    import pb_registered_floor_finish_scope as scopes
    claim = setup(monkeypatch)
    claim.floor_finish_scope_recoveries = (object(),)
    recovered = NS(**vars(claim))
    recovered.floor_finish_scope_recoveries = ()
    calls = []
    def scope_view(value):
        calls.append(value)
        return recovered
    monkeypatch.setattr(scopes, "plain_floor_recovery_scope_view", scope_view)
    original = module.seal_live_floor_sections
    def export(**kwargs):
        assert kwargs["claim"] is recovered
        return original(**kwargs)
    monkeypatch.setattr(module, "seal_live_floor_sections", export)
    _, rows, _ = module.project_live_section_customer_output(claim=claim, workspace_id=1, project_id="test")
    assert rows and len(calls) == 1


def test_additional_mark_reserves_disjoint_existing_customer_row(monkeypatch):
    claim=setup(monkeypatch)
    run,rows,_=module.project_live_section_customer_output(claim=claim,workspace_id=1,project_id="test")
    old=dict(rows[0],quantity_id="other",source_bbox=[1000,1000,1100,1100],
             canonical_entity_ids=[],commercial_projection_provenance={"quantity":{"metadata":{
                 "additional_finish_mark_pairs":[["occ-a","obs-other"]]}}})
    assert module.admit_nonoverlapping_section_rows(run,rows,(old,))==()


@pytest.mark.parametrize("reverse", [False, True])
def test_competing_parents_do_not_erase_disjoint_floor_or_ceiling(monkeypatch,reverse):
    from test_commercial_section_quantity import rect
    from test_section_source_closed_export import trace
    from pb_customer_output_verification import verify_sealed_customer_output
    def batch(key, *, ceiling=False, offset=0):
        p=parent("ceiling_area" if ceiling else "floor_area")
        p=replace(p,quantity_id="parent-"+key,input_entity_ids=("surface-"+key,),
                  authority=MeasurementAuthorityType.DOCUMENTED_DIMENSION.value,
                  metadata={**p.metadata,"figured_dimension_ids": ("dim1","dim2")})
        b=replace(binding(key,(offset,0,offset+4,10),
                          "ceiling_lining" if ceiling else "floor_finish_area"),
                  parent_quantity_id=p.quantity_id)
        return seal(monkeypatch,(b,),p=p,ring=rect(offset,0,offset+10,10),
                    parent_trace=replace(trace(p),source_bbox=(offset,0,offset+10,10)))
    # A and B have overlapping same-family geometry. C is independent.
    # A ceiling in A's plane is a separate family, not a conflicting floor.
    batches={"a":batch("a"),"b":batch("b"),"c":batch("c",offset=20),
             "ceiling":batch("ceiling",ceiling=True)}
    monkeypatch.setattr(module,"seal_live_floor_sections",lambda floor_id,**kw:batches[floor_id])
    monkeypatch.setattr(module,"seal_live_ceiling_sections",lambda ceiling_id,**kw:batches[ceiling_id])
    ids=("c","b","a") if reverse else ("a","b","c")
    claim=NS(section_source_runtime=object(),
             canonical_floors=tuple(NS(canonical_floor_id=k) for k in ids),
             canonical_ceilings=(NS(canonical_ceiling_id="ceiling"),))
    run,rows,diagnostics=module.project_live_section_customer_output(
        claim=claim,workspace_id=1,project_id="test")
    assert run is not None
    assert {r["quantity_id"] for r in rows}=={
        batches[k][0][0].quantity_id for k in ("c","ceiling")}
    assert {entity for entity,reason in diagnostics if "competing sealed section" in reason}=={"a","b"}
    assert verify_sealed_customer_output(run,rows).customer_row_count==2


def test_no_section_quantity_records_explicit_diagnostic(monkeypatch):
    claim=setup(monkeypatch)
    empty=seal(monkeypatch,())
    monkeypatch.setattr(module,"seal_live_floor_sections",lambda **kw:empty)
    run,rows,diagnostics=module.project_live_section_customer_output(
        claim=claim,workspace_id=1,project_id="test")
    assert run is None and not rows
    assert diagnostics==(("floor","no authenticated bounded section quantities"),)


@pytest.mark.parametrize("case,expected", [
    ("separate", True), ("overlap", False), ("touch", False),
    ("missing", False), ("ambiguous", False), ("stale", False),
    ("wrong_mark", False), ("footprint_only", False), ("wrong_support", False),
])
def test_registered_ceiling_cross_sheet_admission(monkeypatch, case, expected):
    from shapely.geometry import box
    from pb_migration_contracts import EvidenceResolutionStatus
    import pb_source_cross_view_floor_correspondence_shadow as registry

    rec = registry.SourceCrossViewCeilingCorrespondenceRecord(
        record_id="receipt", canonical_ceiling_id="ceiling-old",
        physical_room_id="room", canonical_room_id="canonical-room",
        source_room_face_record_id="face", support_page_id="2",
        support_viewport_id="source_rcp_page:2", target_page_id="1",
        target_viewport_id="plan", support_dimension_box_pdf_pts=(0, 0, 10, 10),
        target_box_pdf_pts=(20, 20, 30, 30),
        registration_translation_pdf_pts=(-20, -20),
        finish_code="GRID", semantic_finish="grid", ceiling_height_mm=2700,
        area_m2=9.0, figured_dimension_ids=("horizontal", "vertical"),
        status=EvidenceResolutionStatus.CORROBORATED,
        reason_codes=("source_rcp_ceiling_correspondence_resolved", "figure_source:axis"),
        authority_blockers=(), commercial_projection_allowed=True, takeoff_eligible=True,
        definition_record_id="definition", occurrence_record_id="occurrence",
        occurrence_evidence_id="observation", document_id="doc", revision_id="revision",
        source_sha256="a"*64, snapshot_id="snapshot")
    meta = dict(snapshot_id="snapshot", canonical_ceiling_id="ceiling-old",
        support_page_id="2", support_viewport_id="source_rcp_page:2",
        physical_room_id="room", canonical_room_id="canonical-room",
        source_room_face_record_id="face", finish_occurrence_record_id="occurrence",
        finish_occurrence_evidence_id="observation", finish_definition_record_id="definition",
        finish_code="GRID")
    old = dict(quantity_id="old", document_id="doc", revision_id="revision",
        source_sha256="a"*64, source_page="1", viewport_id="plan",
        source_bbox=(20,20,30,30), canonical_entity_ids=("ceiling-old",), quantity=9.0,
        commercial_projection_provenance={"quantity":dict(quantity_id="old",
            family="ceiling_lining", status="firm", abstained=False, blocking_reasons=(),
            evidence_ids=("observation",), input_entity_ids=("ceiling-old",),
            value=9.0, metadata=meta)})
    incoming = dict(document_id="doc", revision_id="revision",
                    source_sha256="a"*64, source_page="2")
    shape = box(12, 0, 20, 10)
    if case == "overlap":
        shape = box(9, 0, 20, 10)
    elif case == "touch":
        shape = box(10, 0, 20, 10)
    elif case == "stale":
        incoming["revision_id"] = "foreign"
    elif case == "wrong_mark":
        meta["finish_occurrence_record_id"] = "different"
    elif case == "footprint_only":
        rec = replace(rec, reason_codes=(*rec.reason_codes, "ceiling_follows_authenticated_floor_footprint"))
    elif case == "wrong_support":
        incoming["source_page"] = "3"
    receipts = {} if case == "missing" else {("snapshot", "receipt"): rec}
    if case == "ambiguous":
        receipts[("snapshot", "rival")] = replace(rec, record_id="rival")
    monkeypatch.setattr(registry, "_REGISTERED_CEILING_CORRESPONDENCES_BY_SNAPSHOT", receipts)
    assert module._registered_rcp_disjoint(old, incoming, shape) is expected


def test_cross_sheet_section_with_same_exact_floor_parent_is_not_a_second_finish(monkeypatch):
    claim=setup(monkeypatch)
    run,rows,_=module.project_live_section_customer_output(
        claim=claim,workspace_id=1,project_id="test")
    row,=rows
    meta=row["commercial_projection_provenance"]["quantity"]["metadata"]
    old=dict(row,quantity_id="other-section",source_page="2",
             canonical_entity_ids=["other-section"],source_bbox=[100,100,200,200],
             commercial_projection_provenance={"quantity":{"metadata":{
                 "parent_surface_id":meta["parent_surface_id"]}}})
    assert module.admit_nonoverlapping_section_rows(run,rows,(old,))==()
    # Distinct independently owned parents on different sheets retain
    # existing floor admission behaviour.
    old["commercial_projection_provenance"]["quantity"]["metadata"]["parent_surface_id"]="other-parent"
    assert module.admit_nonoverlapping_section_rows(run,rows,(old,))==rows


def test_grouped_partial_finish_coverage_is_explicit_without_altering_sealed_rows(monkeypatch):
    claim=setup(monkeypatch)
    original_run,original_rows,_=module.project_live_section_customer_output(
        claim=claim,workspace_id=1,project_id="test")
    claim.canonical_floors[0].section_labels=("A","B")
    run,rows,diagnostics=module.project_live_section_customer_output(
        claim=claim,workspace_id=1,project_id="test")
    assert run is not None and rows==original_rows
    assert run.quantities==original_run.quantities
    assert ("floor","grouped finish coverage incomplete") in diagnostics
