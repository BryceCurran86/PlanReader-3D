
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


def test_plain_area_view_preserves_existing_signed_owner(monkeypatch):
    import pb_registered_floor_finish_scope as scope
    from pb_live_floor_area_quantity_publication import publish_live_floor_area_quantities
    from tests.test_live_floor_area_quantity_publication_integrity import _claim_with, _source_area
    claim = _claim_with(_source_area())
    original = claim.canonical_floors[0]
    recovery = N(original_floor=original)
    monkeypatch.setattr(scope, "floor_finish_scope_view", lambda claim: claim)
    recovered = replace(claim, floor_finish_scope_recoveries=(recovery,))
    assert publish_live_floor_area_quantities(recovered) == publish_live_floor_area_quantities(claim)
    assert scope.plain_floor_recovery_scope_view(recovered).room_area_quantity_evidence == claim.room_area_quantity_evidence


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


def test_in_place_corroborated_finished_face_scope_view_and_ceiling_view(monkeypatch):
    from dataclasses import dataclass
    import pb_registered_floor_finish_scope as scope
    from pb_migration_contracts import QuantityEvidence
    from pb_source_closed_run_export import SourceClosedRunConflictError

    lineage = dict(document_id="doc", revision_id="rev", source_sha256="a"*64,
                   snapshot_id="snap", page_id="1")
    old_room = N(canonical_room_id="room-1", canonical_bounding_wall_ids=(),
                 wall_relationships_complete=False, **lineage)
    old_floor = N(canonical_floor_id="floor-1", room_entity_id="room-1",
                  physical_floor_surface_id="floor-1", physical_floor_surface_identity_resolved=True)
    promoted_room = N(canonical_room_id="room-1", canonical_bounding_wall_ids=("ff-wall",),
                      wall_relationships_complete=True, **lineage)
    promoted_floor = N(canonical_floor_id="floor-1", room_entity_id="room-1",
                       physical_floor_surface_id="floor-1", physical_floor_surface_identity_resolved=True,
                       canonical_bounding_wall_ids=("ff-wall",))
    ff_wall = N(canonical_wall_id="ff-wall", role="internal_finished_wall_face",
                physical_identity_resolved=True, **lineage)
    q = QuantityEvidence(quantity_id="q-1", family="floor_finish_area", semantic_key="floor-1",
                         value=13.27, unit="m2", input_entity_ids=("floor-1",), authority="documented_dimension",
                         status="firm", confidence=1.)
    receipt = N(old_floor_id="floor-1", old_room_id="room-1", original_floor=old_floor,
                original_room=old_room, original_quantity_id="q-1",
                correspondence=N(canonical_floor_id="floor-1", physical_room_id="room-1"),
                claim=N(canonical_floors=(promoted_floor,), canonical_rooms=(promoted_room,),
                        canonical_walls=(ff_wall,), floor_finish_quantity_evidence=(q,)))
    monkeypatch.setattr(scope, "_require_issued_recovery_scopes", lambda scopes: None)
    kwargs = dict(floors=(old_floor,), rooms=(old_room,), walls=(), scopes=(receipt,))
    assert scope.quarantine_registered_floor_finish_boundaries((q,), **kwargs) == (q,)

    @dataclass(frozen=True)
    class Claim:
        canonical_rooms: tuple
        canonical_floors: tuple
        canonical_walls: tuple
        canonical_ceilings: tuple
        floor_finish_quantity_evidence: tuple
        floor_finish_scope_recoveries: tuple
        floor_finish_boundary_owner_conflicts: frozenset = frozenset()

    claim = Claim(
        canonical_rooms=(old_room,),
        canonical_floors=(old_floor,),
        canonical_walls=(),
        canonical_ceilings=(N(room_entity_id="room-1"),),
        floor_finish_quantity_evidence=(q,),
        floor_finish_scope_recoveries=(receipt,),
    )
    cview = scope.ceiling_recovery_scope_view(claim)
    assert cview.canonical_rooms == (promoted_room,)
    assert cview.floor_finish_scope_recoveries == ()

    # Foreign rival room with the same ID must still be rejected.
    rival_room = N(canonical_room_id="room-1", canonical_bounding_wall_ids=(),
                   wall_relationships_complete=False, document_id="foreign")
    rival_claim = replace(claim, canonical_rooms=(rival_room,))
    with pytest.raises(SourceClosedRunConflictError):
        scope.ceiling_recovery_scope_view(rival_claim)


def test_recover_consumes_open_plan_section_without_unique_bind_or_firm(monkeypatch):
    from pb_cross_view_floor_finish_authority import enrich_live_canonical_floor_finishes
    from pb_cross_view_floor_finish_authority import CrossViewFloorFinishResult
    from pb_live_canonical_floor_surface import LiveCanonicalFloorSurfaceComposition
    from pb_migration_contracts import EvidenceResolutionStatus
    from pb_registered_floor_finish_scope import recover_registered_floor_finish_scopes
    from pb_source_floor_finish_correspondence_registrar import (
        SourceFloorFinishCorrespondenceRecords,
    )

    monkeypatch.setattr(
        "pb_source_cross_view_floor_correspondence_shadow.resolve_registered_cross_sheet_floor_correspondences",
        lambda **kwargs: (),
    )
    handoff = {
        "canonical_floor_id": "floor-parent",
        "proposed_room_label": "WORK ZONE",
        "issue_section_quantity_from_corroborated_figured_area": True,
        "area_record_normalized_m2": 12.5,
        "measurement_authorized": False,
        "commercial_publishable": False,
        "mint_unique_mark_correspondence": False,
        "plan_sheet_mm_dimension_tokens": (
            {"text": "4500", "bbox": (10.0, 26.0, 28.0, 34.0), "page_index": 0},
        ),
        "same_native_block_dimension_tokens": (
            {
                "text": "4500",
                "bbox": (10.0, 26.0, 28.0, 34.0),
                "page_index": 0,
                "section_labels": ["WORK ZONE"],
            },
        ),
    }
    floors = LiveCanonicalFloorSurfaceComposition(
        status=EvidenceResolutionStatus.CANDIDATE,
        reason_codes=("test",),
        floors=(),
        source_pages=(1,),
    )
    finishes = CrossViewFloorFinishResult(
        status=EvidenceResolutionStatus.ABSTAINED,
        reason_codes=("test",),
        records=(),
        unresolved_canonical_floor_ids=("floor-parent",),
        open_plan_section_handoffs=(handoff,),
    )
    floors = enrich_live_canonical_floor_finishes(floors, finishes)
    diagnostics = []
    scopes = recover_registered_floor_finish_scopes(
        source=N(),
        rooms=N(rooms=()),
        floors=floors,
        room_areas=N(records=()),
        correspondences=(),
        quantities=(),
        diagnostics=diagnostics,
    )
    assert scopes == ()
    assert "open_plan_section_consumed" in diagnostics
    assert "open_plan_section_hatch_quantity_abstained" in diagnostics
    recoveries = getattr(floors, "open_plan_section_recoveries", ())
    assert len(recoveries) == 1
    assert recoveries[0]["issue_section_quantity_from_corroborated_figured_area"] is True
    assert recoveries[0]["scope_kind"] == "open_plan_section"
    assert recoveries[0]["mint_unique_mark_correspondence"] is False
    assert recoveries[0]["measurement_authorized"] is False
    assert recoveries[0]["commercial_publishable"] is False
    assert recoveries[0]["scale_authority"] is False
    assert recoveries[0]["same_block_tokens_are_not_section_area"] is True
    assert recoveries[0]["same_native_block_dimension_tokens"][0]["text"] == "4500"
    assert recoveries[0]["plan_sheet_mm_dimension_tokens"][0]["text"] == "4500"
    empty_records = SourceFloorFinishCorrespondenceRecords((), (handoff,))
    assert len(empty_records) == 0
    diagnostics2 = []
    recover_registered_floor_finish_scopes(
        source=N(),
        rooms=N(rooms=()),
        floors=LiveCanonicalFloorSurfaceComposition(
            status=EvidenceResolutionStatus.CANDIDATE,
            reason_codes=("test",),
            floors=(),
            source_pages=(1,),
        ),
        room_areas=N(records=()),
        correspondences=empty_records,
        quantities=(),
        diagnostics=diagnostics2,
    )
    assert "open_plan_section_consumed" in diagnostics2


def test_recoveries_survive_on_floor_objects_live_copies(monkeypatch):
    from pb_cursor_raster_source_recognition_runtime import (
        cursor_extra_codes_from_source,
        cursor_open_plan_section_recoveries_from_floors,
        cursor_stamp_source_extra_codes,
    )
    from pb_registered_floor_finish_scope import recover_registered_floor_finish_scopes
    from pb_source_floor_finish_correspondence_registrar import (
        SourceFloorFinishCorrespondenceRecords,
    )

    monkeypatch.setattr(
        "pb_source_cross_view_floor_correspondence_shadow.resolve_registered_cross_sheet_floor_correspondences",
        lambda **kwargs: (),
    )
    handoff = {
        "canonical_floor_id": "floor-parent",
        "proposed_room_label": "WORK ZONE",
        "issue_section_quantity_from_corroborated_figured_area": True,
        "area_record_normalized_m2": 12.5,
        "measurement_authorized": False,
        "commercial_publishable": False,
        "mint_unique_mark_correspondence": False,
    }
    parent = N(canonical_floor_id="floor-parent")
    other = N(canonical_floor_id="floor-other")
    floors = N(floors=(parent, other))
    recover_registered_floor_finish_scopes(
        source=N(),
        rooms=N(rooms=()),
        floors=floors,
        room_areas=N(records=()),
        correspondences=SourceFloorFinishCorrespondenceRecords((), (handoff,)),
        quantities=(),
        diagnostics=[],
    )
    claim_floors = floors.floors
    found = cursor_open_plan_section_recoveries_from_floors(claim_floors)
    assert len(found) == 1
    assert found[0]["proposed_room_label"] == "WORK ZONE"
    assert found[0]["measurement_authorized"] is False
    assert found[0]["mint_unique_mark_correspondence"] is False
    assert getattr(parent, "open_plan_section_recoveries")
    assert not getattr(other, "open_plan_section_recoveries", ())
    src = N()
    stamped = cursor_stamp_source_extra_codes(
        src,
        extra_codes=("ZZQ",),
        definitions={"FT9": [{"code": "FT9", "status": "corroborated"}]},
    )
    assert stamped["stamped"] is True
    assert stamped["measurement_authorized"] is False
    assert "ZZQ" in src.cursor_extra_codes
    assert "FT9" in src.cursor_extra_codes
    assert "ZZQ" in cursor_extra_codes_from_source(src)["extra_codes"]


def test_recover_open_plan_siblings_require_label_and_abstain_when_tied(monkeypatch):
    from pb_live_canonical_floor_surface import LiveCanonicalFloorSurfaceComposition
    from pb_migration_contracts import EvidenceResolutionStatus
    from pb_registered_floor_finish_scope import recover_registered_floor_finish_scopes
    from pb_source_floor_finish_correspondence_registrar import (
        SourceFloorFinishCorrespondenceRecords,
    )

    monkeypatch.setattr(
        "pb_source_cross_view_floor_correspondence_shadow.resolve_registered_cross_sheet_floor_correspondences",
        lambda **kwargs: (),
    )
    rows = (
        {
            "canonical_floor_id": "floor-parent",
            "proposed_room_label": "WORK ZONE",
            "issue_section_quantity_from_corroborated_figured_area": True,
            "area_record_normalized_m2": 12.5,
            "measurement_authorized": False,
            "commercial_publishable": False,
        },
        {
            "canonical_floor_id": "floor-parent",
            "proposed_room_label": "WASH ZONE",
            "issue_section_quantity_from_corroborated_figured_area": True,
            "area_record_normalized_m2": 8.0,
            "measurement_authorized": False,
            "commercial_publishable": False,
        },
    )
    records = SourceFloorFinishCorrespondenceRecords((), rows)
    diagnostics = []
    floors = LiveCanonicalFloorSurfaceComposition(
        status=EvidenceResolutionStatus.CANDIDATE,
        reason_codes=("test",),
        floors=(),
        source_pages=(1,),
    )
    recover_registered_floor_finish_scopes(
        source=N(),
        rooms=N(rooms=()),
        floors=floors,
        room_areas=N(records=()),
        correspondences=records,
        quantities=(),
        diagnostics=diagnostics,
    )
    assert diagnostics.count("open_plan_section_consumed") == 2
    unlabeled = SourceFloorFinishCorrespondenceRecords(
        (),
        (
            {
                "canonical_floor_id": "floor-parent",
                "issue_section_quantity_from_corroborated_figured_area": True,
                "area_record_normalized_m2": 12.5,
            },
            {
                "canonical_floor_id": "floor-parent",
                "issue_section_quantity_from_corroborated_figured_area": True,
                "area_record_normalized_m2": 8.0,
            },
        ),
    )
    diagnostics3 = []
    recover_registered_floor_finish_scopes(
        source=N(),
        rooms=N(rooms=()),
        floors=LiveCanonicalFloorSurfaceComposition(
            status=EvidenceResolutionStatus.CANDIDATE,
            reason_codes=("test",),
            floors=(),
            source_pages=(1,),
        ),
        room_areas=N(records=()),
        correspondences=unlabeled,
        quantities=(),
        diagnostics=diagnostics3,
    )
    assert "open_plan_section_consumed" not in diagnostics3
    assert "open_plan_section_label_or_floor_unproven" in diagnostics3
