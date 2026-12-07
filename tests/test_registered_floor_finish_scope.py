
from dataclasses import replace
from types import SimpleNamespace as N
import fitz
import pytest
from pb_registered_floor_finish_scope import _target_polygon, RegisteredFloorFinishScope

def test_native_label_inside_true_room_not_a_neighbour():
    doc=fitz.open();page=doc.new_page(width=200,height=200)
    page.insert_text((25,35),"OFFICE",fontsize=10)
    page.insert_text((140,140),"OFFICE",fontsize=10)
    payload=doc.tobytes();doc.close()
    proof=N(target_box_pdf_pts=(10,10,100,100),target_page_id="1")
    room=N(polygon_pdf_pts=((20,20),(70,20),(70,40),(20,40)),
           room_label="OFFICE",viewport_id="v")
    assert _target_polygon(proof,room,payload)==((10,10),(100,10),(100,100),(10,100))
    assert _target_polygon(proof,N(**{**vars(room),"polygon_pdf_pts":((110,110),(180,110),(180,160),(110,160))}),payload) is None
    assert _target_polygon(proof,N(**{**vars(room),"room_label":"STORE"}),payload) is None
    assert _target_polygon(proof,N(**{**vars(room),"polygon_pdf_pts":((20,60),(70,60),(70,80),(20,80))}),payload) is None

def test_caller_cannot_issue_recovery_scope():
    with pytest.raises(TypeError):
        RegisteredFloorFinishScope("old","room","q",None,None)


@pytest.mark.parametrize("view_name", ("floor_finish_scope_view", "ceiling_recovery_scope_view"))
def test_forged_scope_is_rejected_before_reading_correspondence(view_name):
    import pb_registered_floor_finish_scope as scope
    from pb_source_closed_run_export import SourceClosedRunConflictError

    class Unissued:
        @property
        def correspondence(self):
            raise AssertionError("unissued source selector read")

    claim=N(floor_finish_scope_recoveries=(Unissued(),),canonical_ceilings=())
    with pytest.raises(SourceClosedRunConflictError,match="unissued floor-finish recovery scope"):
        getattr(scope,view_name)(claim)


@pytest.mark.parametrize("module_name,function_name,message", (
    ("pb_live_floor_finish_area_source_closed_export","build_live_floor_finish_area_source_traces","floor finish source workspace_id"),
    ("pb_live_ceiling_lining_source_closed_export","build_live_ceiling_lining_source_traces","ceiling workspace_id"),
))
def test_source_sealers_authenticate_workspace_before_scope(module_name,function_name,message,monkeypatch):
    import importlib
    from pb_source_closed_run_export import SourceClosedRunConflictError

    class Claim:
        @property
        def floor_finish_scope_recoveries(self):
            raise AssertionError("recovery accessed before workspace authentication")

    module=importlib.import_module(module_name)
    monkeypatch.setattr(module,"LivePhysicalNetWallClaim",Claim)
    with pytest.raises(SourceClosedRunConflictError,match=message):
        getattr(module,function_name)(Claim(),workspace_id=True,project_id="source-test")


def test_ceiling_recovery_preserves_independent_rooms_and_rejects_rival(monkeypatch):
    from dataclasses import dataclass
    import pb_registered_floor_finish_scope as scope
    from pb_source_closed_run_export import SourceClosedRunConflictError

    @dataclass(frozen=True)
    class Claim:
        canonical_rooms: tuple
        canonical_ceilings: tuple
        floor_finish_scope_recoveries: tuple

    old=N(canonical_room_id="old",polygon="old")
    unrelated=N(canonical_room_id="other",polygon="independent")
    recovered=N(canonical_room_id="new",polygon="verified")
    proof=N(old_room_id="old",correspondence=N(physical_room_id="new"))
    # Isolate projection behavior; real receipt authentication is tested
    # independently, and this synthetic view grants no measurement authority.
    monkeypatch.setattr(scope,"_require_issued_recovery_scopes",lambda scopes:None)
    monkeypatch.setattr(scope,"floor_finish_scope_view",
                        lambda claim:replace(claim,canonical_rooms=(unrelated,recovered)))
    claim=Claim((old,unrelated),(N(room_entity_id="new"),),(proof,))
    view=scope.ceiling_recovery_scope_view(claim)
    assert view.canonical_rooms==(unrelated,recovered)
    assert view.floor_finish_scope_recoveries==()
    assert claim.canonical_rooms==(old,unrelated)
    same=replace(claim,canonical_rooms=(old,unrelated,recovered))
    assert scope.ceiling_recovery_scope_view(same).canonical_rooms==(unrelated,recovered)
    separate=replace(claim,canonical_ceilings=(N(room_entity_id="new"),N(room_entity_id="old")))
    assert scope.ceiling_recovery_scope_view(separate).canonical_rooms==(old,unrelated,recovered)
    rival=replace(claim,canonical_rooms=(old,unrelated,N(canonical_room_id="new",polygon="foreign")))
    with pytest.raises(SourceClosedRunConflictError,match="competing recovered ceiling room owner"):
        scope.ceiling_recovery_scope_view(rival)
    independent=replace(claim,canonical_ceilings=(N(room_entity_id="other"),))
    assert scope.ceiling_recovery_scope_view(independent) is independent


def test_plain_area_view_reissues_independently_authenticated_owner(monkeypatch):
    import pb_registered_floor_finish_scope as scope
    import pb_cross_view_room_area_authority as authority
    from pb_migration_contracts import EvidenceResolutionStatus as Status
    from tests.test_live_floor_area_quantity_publication_integrity import _claim_with, _source_area
    claim = _claim_with(_source_area())
    old = claim.canonical_floors[0]
    original_room = N(source_room_face_record_id=old.source_room_face_record_id)
    room = N(canonical_room_id="new-room", physical_room_id="new-room", document_id=old.document_id,
             revision_id=old.revision_id, source_sha256=old.source_sha256, snapshot_id=old.snapshot_id,
             page_id=old.page_id, viewport_id=old.viewport_id, source_room_face_record_id="new-face",
             wall_relationships_complete=True)
    floor = replace(old, canonical_floor_id="new-floor", physical_floor_surface_id="new-floor",
                    room_entity_id="new-room", source_room_face_record_id="new-face",
                    metric_area_quantity_id="new-area", evidence_ids=("new-evidence",),
                    canonical_bounding_wall_ids=("wall",))
    ev = N(evidence_id="new-evidence", status=Status.CORROBORATED, kind="explicit_room_area",
           normalized_value=old.metric_area_m2, document_id=room.document_id, page_id=room.page_id,
           viewport_id=room.viewport_id, confidence=1., reason_codes=(),
           metadata={"source_sha256":room.source_sha256,"room_revision_id":room.revision_id,
                     "room_snapshot_id":room.snapshot_id,"figured_dimension_ids":("x","y")})
    record=N(area_evidence=ev, horizontal_dimension_id="x", vertical_dimension_id="y",
             physical_room_id=room.physical_room_id, source_room_face_record_id=room.source_room_face_record_id)
    recovery=N(original_floor=old, original_room=original_room, old_floor_id=old.canonical_floor_id,
               old_room_id=old.room_entity_id, area_record=record,
               claim=N(canonical_rooms=(room,),canonical_floors=(floor,)))
    monkeypatch.setattr(authority,"get_authenticated_room_area_record",lambda *args:record)
    monkeypatch.setattr(scope,"floor_finish_scope_view",lambda claim:replace(claim,canonical_rooms=(room,),canonical_floors=(floor,)))
    recovered=replace(claim,floor_finish_scope_recoveries=(recovery,))
    view=scope.plain_floor_recovery_scope_view(recovered)
    assert view.canonical_floors==(floor,)
    assert [q.quantity_id for q in view.room_area_quantity_evidence]==["new-area"]
    assert view.room_area_quantity_evidence[0].value==old.metric_area_m2


def test_plain_area_view_rejects_unissued_scope():
    from pb_registered_floor_finish_scope import plain_floor_recovery_scope_view
    from pb_source_closed_run_export import SourceClosedRunConflictError
    with pytest.raises(SourceClosedRunConflictError, match="unissued floor-finish recovery scope"):
        plain_floor_recovery_scope_view(N(floor_finish_scope_recoveries=(N(),)))


def test_final_boundary_guard_uses_recovered_inventory(monkeypatch):
    import pb_registered_floor_finish_scope as scope
    from pb_migration_contracts import QuantityEvidence
    from pb_live_canonical_floor_surface import quarantine_unverified_floor_finish_boundaries
    lineage = dict(document_id="doc", revision_id="rev", source_sha256="a"*64,
                   snapshot_id="snap", page_id="1")
    old_room = N(canonical_room_id="old-room")
    old_floor = N(canonical_floor_id="old-floor")
    new_room = N(canonical_room_id="new-room", canonical_bounding_wall_ids=("new-wall",),
                 wall_relationships_complete=True, **lineage)
    new_floor = N(canonical_floor_id="new-floor", room_entity_id="new-room",
                  physical_floor_surface_id="new-floor", physical_floor_surface_identity_resolved=True)
    new_wall = N(canonical_wall_id="new-wall", role="internal_finished_wall_face",
                 physical_identity_resolved=True, **lineage)
    q = QuantityEvidence(quantity_id="new-q", family="floor_finish_area", semantic_key="new",
                         value=10., unit="m2", input_entity_ids=("new-floor",), authority="documented_dimension",
                         status="firm", confidence=1.)
    receipt = N(old_floor_id="old-floor", old_room_id="old-room", original_floor=old_floor,
                original_room=old_room, original_quantity_id=None,
                claim=N(canonical_floors=(new_floor,), canonical_rooms=(new_room,),
                        canonical_walls=(new_wall,), floor_finish_quantity_evidence=(q,)))
    monkeypatch.setattr(scope, "_require_issued_recovery_scopes", lambda scopes: None)
    assert quarantine_unverified_floor_finish_boundaries((q,), floors=(old_floor,),
        rooms=(old_room,), walls_by_id={})[0].abstained
    kwargs = dict(floors=(old_floor,), rooms=(old_room,), walls=(), scopes=(receipt,))
    assert scope.quarantine_registered_floor_finish_boundaries((q,), **kwargs) == (q,)
    blocked = scope.quarantine_registered_floor_finish_boundaries((q,), **kwargs,
        ambiguous_wall_ids=frozenset({"new-wall"}))
    assert blocked[0].abstained and blocked[0].value is None
