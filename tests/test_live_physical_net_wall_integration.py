from __future__ import annotations

import inspect
from types import SimpleNamespace

import fitz
import pytest

import pb_live_physical_net_wall_integration as live_integration
from pb_live_physical_net_wall_integration import (
    _uniquely_owned_explicit_area_by_source_face,
    collect_live_physical_net_wall_claim,
)
from pb_migration_contracts import EvidenceResolutionStatus
from tests.test_live_physical_opening_void_composition import _complete_void_pdf


def _source_face(record_id: str, face_id: str):
    return SimpleNamespace(record_id=record_id, face_id=face_id)


def _canonical_room_owner(record_id: str, physical_id: str):
    return SimpleNamespace(
        source_room_face_record_id=record_id,
        physical_room_id=physical_id,
    )


def test_unique_documented_area_claim_maps_to_one_source_owned_face() -> None:
    evidence = object()
    assert _uniquely_owned_explicit_area_by_source_face(
        source_face_records=(_source_face("rec-a", "face-1"),),
        canonical_rooms=(_canonical_room_owner("rec-a", "physical-a"),),
        evidence_by_source_record={"rec-a": evidence},
    ) == {"face-1": evidence}


def test_competing_documented_records_for_same_face_fail_closed() -> None:
    retained = object()
    assert _uniquely_owned_explicit_area_by_source_face(
        source_face_records=(
            _source_face("rec-a", "face-1"),
            _source_face("rec-b", "face-1"),
            _source_face("rec-c", "face-2"),
        ),
        canonical_rooms=(
            _canonical_room_owner("rec-a", "physical-a"),
            _canonical_room_owner("rec-b", "physical-b"),
            _canonical_room_owner("rec-c", "physical-c"),
        ),
        evidence_by_source_record={
            "rec-a": object(),
            "rec-b": object(),
            "rec-c": retained,
        },
    ) == {"face-2": retained}


def test_source_record_with_competing_faces_cannot_mint_area() -> None:
    assert _uniquely_owned_explicit_area_by_source_face(
        source_face_records=(
            _source_face("rec-a", "face-1"),
            _source_face("rec-a", "face-2"),
        ),
        canonical_rooms=(_canonical_room_owner("rec-a", "physical-a"),),
        evidence_by_source_record={"rec-a": object()},
    ) == {}


def test_one_source_record_cannot_have_two_canonical_room_owners() -> None:
    assert _uniquely_owned_explicit_area_by_source_face(
        source_face_records=(_source_face("rec-a", "face-1"),),
        canonical_rooms=(
            _canonical_room_owner("rec-a", "physical-a"),
            _canonical_room_owner("rec-a", "physical-b"),
        ),
        evidence_by_source_record={"rec-a": object()},
    ) == {}


def test_same_physical_room_claiming_two_source_records_cannot_mint_area() -> None:
    # Both source records have different face identities, yet assert one
    # physical room. Never publish two areas for that physical room.
    retained = object()
    assert _uniquely_owned_explicit_area_by_source_face(
        source_face_records=(
            _source_face("rec-a", "face-a"),
            _source_face("rec-b", "face-b"),
            _source_face("rec-c", "face-c"),
        ),
        canonical_rooms=(
            _canonical_room_owner("rec-a", "physical-shared"),
            _canonical_room_owner("rec-b", "physical-shared"),
            _canonical_room_owner("rec-c", "physical-independent"),
        ),
        evidence_by_source_record={
            "rec-a": object(),
            "rec-b": object(),
            "rec-c": retained,
        },
    ) == {"face-c": retained}


def test_unmeasured_competing_source_record_still_quarantines_room() -> None:
    # A source record lacking explicit area remains an independent assertion
    # about physical identity; it cannot make the other claimant authoritative.
    retained = object()
    assert _uniquely_owned_explicit_area_by_source_face(
        source_face_records=(
            _source_face("rec-a", "face-a"),
            _source_face("rec-b", "face-b"),
            _source_face("rec-c", "face-c"),
        ),
        canonical_rooms=(
            _canonical_room_owner("rec-a", "physical-shared"),
            _canonical_room_owner("rec-b", "physical-shared"),
            _canonical_room_owner("rec-c", "physical-independent"),
        ),
        evidence_by_source_record={"rec-a": object(), "rec-c": retained},
    ) == {"face-c": retained}


def test_unmeasured_source_record_contesting_same_face_quarantines_area() -> None:
    # The face authority owns *both* source records, even if only one
    # canonical room and one documented measurement were published.
    independent = object()
    assert _uniquely_owned_explicit_area_by_source_face(
        source_face_records=(
            _source_face("rec-a", "face-shared"),
            _source_face("rec-b", "face-shared"),
            _source_face("rec-c", "face-independent"),
        ),
        canonical_rooms=(
            _canonical_room_owner("rec-a", "physical-a"),
            _canonical_room_owner("rec-c", "physical-c"),
        ),
        evidence_by_source_record={"rec-a": object(), "rec-c": independent},
    ) == {"face-independent": independent}


def test_source_record_replay_does_not_create_face_conflict() -> None:
    evidence = object()
    assert _uniquely_owned_explicit_area_by_source_face(
        source_face_records=(
            _source_face("rec-a", "face-a"),
            _source_face("rec-a", "face-a"),
        ),
        canonical_rooms=(_canonical_room_owner("rec-a", "physical-a"),),
        evidence_by_source_record={"rec-a": evidence},
    ) == {"face-a": evidence}


def test_competing_room_identity_is_independent_of_input_replay_order() -> None:
    records=(
        _source_face("rec-a", "face-a"),
        _source_face("rec-b", "face-b"),
    )
    room_owners=(
        _canonical_room_owner("rec-a", "physical-shared"),
        _canonical_room_owner("rec-b", "physical-shared"),
    )
    evidence={"rec-a": object(), "rec-b": object()}
    for record_order in (records, records[::-1]):
        for room_order in (room_owners, room_owners[::-1]):
            assert _uniquely_owned_explicit_area_by_source_face(
                source_face_records=record_order,
                canonical_rooms=room_order,
                evidence_by_source_record=evidence,
            ) == {}


def test_exact_source_face_record_replay_is_idempotent() -> None:
    evidence = object()
    assert _uniquely_owned_explicit_area_by_source_face(
        source_face_records=(
            _source_face("rec-a", "face-1"),
            _source_face("rec-a", "face-1"),
        ),
        canonical_rooms=(_canonical_room_owner("rec-a", "physical-a"),),
        evidence_by_source_record={"rec-a": evidence},
    ) == {"face-1": evidence}


def test_live_physical_net_wall_runs_real_source_chain_and_fails_closed_without_height(
    tmp_path,
) -> None:
    path = tmp_path / "physical-net-wall.pdf"
    path.write_bytes(_complete_void_pdf())

    result = collect_live_physical_net_wall_claim(path, pages=(0,))

    # This fixture deliberately has no independent wall-height authority.
    # The live seam must execute the source-owned chain without manufacturing
    # a default-height gross/net wall quantity.
    assert result.status in {
        EvidenceResolutionStatus.ABSTAINED,
        EvidenceResolutionStatus.CONFLICT,
    }
    assert result.quantity_m2 is None
    assert result.quantity_id is None

    # Semantic wall identity/geometry must survive independently from later
    # height/gross/net-wall quantity authority.
    assert result.canonical_wall_status is EvidenceResolutionStatus.CORROBORATED
    assert result.canonical_walls
    assert all(wall.geometry_complete for wall in result.canonical_walls)
    assert any(
        wall.physical_identity_resolved
        and wall.identity_status == "physical_resolved_by_opening_host_frame"
        for wall in result.canonical_walls
    )
    assert all(
        wall.metric_geometry_complete is False
        for wall in result.canonical_walls
    )

    assert result.canonical_openings
    assert all(
        opening.canonical_opening_id == opening.physical_opening_id
        for opening in result.canonical_openings
    )
    assert result.external_wall_ids == ()


def test_live_physical_net_wall_rejects_empty_or_out_of_range_page_scope(
    tmp_path,
) -> None:
    path = tmp_path / "physical-net-wall.pdf"
    path.write_bytes(_complete_void_pdf())

    with pytest.raises(ValueError):
        collect_live_physical_net_wall_claim(path, pages=())

    with pytest.raises(ValueError):
        collect_live_physical_net_wall_claim(path, pages=(999,))


def test_live_physical_net_wall_accepts_no_quantity_truth_inputs() -> None:
    parameters = set(
        inspect.signature(collect_live_physical_net_wall_claim).parameters
    )
    forbidden = {
        "wall_id",
        "wall_ids",
        "external_wall_ids",
        "gross_area_m2",
        "net_area_m2",
        "opening_area_m2",
        "opening_count",
        "quantity",
        "trade_scope_id",
        "deduction_rule",
        "expected",
        "benchmark",
    }
    assert not (parameters & forbidden)



def test_live_chain_reuses_one_source_owned_physical_scale_producer(
    tmp_path,
    monkeypatch,
) -> None:
    from pb_physical_scale_authority import PhysicalScaleProducer

    path = tmp_path / "physical-net-wall-scale-reuse.pdf"
    path.write_bytes(_complete_void_pdf())

    original_init = PhysicalScaleProducer.__init__
    construction_count = 0

    def counted_init(self, *args, **kwargs):
        nonlocal construction_count
        construction_count += 1
        return original_init(self, *args, **kwargs)

    monkeypatch.setattr(PhysicalScaleProducer, "__init__", counted_init)

    result = collect_live_physical_net_wall_claim(path, pages=(0,))

    assert construction_count == 1
    assert result.canonical_walls
    assert result.canonical_openings


def _two_room_cross_view_area_pdf() -> bytes:
    doc = fitz.open()
    try:
        plan = doc.new_page(width=300.0, height=200.0)
        for first, second in (
            ((50.0, 50.0), (250.0, 50.0)),
            ((250.0, 50.0), (250.0, 150.0)),
            ((250.0, 150.0), (50.0, 150.0)),
            ((50.0, 150.0), (50.0, 50.0)),
            ((150.0, 50.0), (150.0, 150.0)),
        ):
            plan.draw_line(
                fitz.Point(*first),
                fitz.Point(*second),
                color=(0, 0, 0),
                width=1.0,
            )
        plan.insert_text((78.0, 100.0), "OFFICE", fontsize=9.0)
        plan.insert_text((178.0, 100.0), "STUDY", fontsize=9.0)

        detail = doc.new_page(width=400.0, height=300.0)
        detail.insert_text((150.0, 150.0), "OFFICE", fontsize=10.0)
        detail.draw_line((100.0, 80.0), (250.0, 80.0), color=(0, 0, 0), width=1.0)
        detail.draw_line((100.0, 68.0), (100.0, 92.0), color=(0, 0, 0), width=1.0)
        detail.draw_line((250.0, 68.0), (250.0, 92.0), color=(0, 0, 0), width=1.0)
        detail.insert_text((164.0, 77.0), "3600", fontsize=9.0)

        # The vertical dimension shares a real source witness junction with
        # the horizontal dimension at (250, 80). Hardened cross-view area
        # authority requires this positive topology; a merely nearby pair
        # must remain fail-closed.
        detail.draw_line((280.0, 80.0), (280.0, 180.0), color=(0, 0, 0), width=1.0)
        detail.draw_line((250.0, 80.0), (292.0, 80.0), color=(0, 0, 0), width=1.0)
        detail.draw_line((268.0, 180.0), (292.0, 180.0), color=(0, 0, 0), width=1.0)
        detail.insert_text((277.0, 147.0), "2400", fontsize=9.0, rotate=90)
        return doc.tobytes()
    finally:
        doc.close()


def _room_area_with_semantic_only_page_pdf() -> bytes:
    doc = fitz.open(
        stream=_two_room_cross_view_area_pdf(),
        filetype="pdf",
    )
    try:
        semantic = doc.new_page(width=300.0, height=220.0)
        semantic.insert_text((70.0, 80.0), "REFLECTED CEILING PLAN", fontsize=10.0)
        semantic.insert_text((70.0, 110.0), "OFFICE GRID", fontsize=9.0)
        return doc.tobytes()
    finally:
        doc.close()


def test_surface_semantic_pages_use_isolated_source_without_expanding_topology(
    tmp_path,
    monkeypatch,
) -> None:
    path = tmp_path / "cross-view-room-area-with-semantic.pdf"
    path.write_bytes(_room_area_with_semantic_only_page_pdf())
    seen = {}
    original_release = live_integration.SourceVisibilityProducer.release_transient_geometry_caches
    def observe_release(source):
        store = source._producer._store
        before = tuple(source._published_by_revision.values())
        original_release(source)
        assert tuple(source._published_by_revision.values()) == before
        assert not source._physical_wall_page_segments_cache
        assert not store.visible_page_index
        seen["geometry_cache_released"] = True
    monkeypatch.setattr(live_integration.SourceVisibilityProducer,
                        "release_transient_geometry_caches", observe_release)

    class _FloorProducer:
        @classmethod
        def from_source(
            cls,
            *,
            source,
            room_areas,
            floors,
            same_view_room_areas=None,
            correspondence_records=(),
        ):
            seen["correspondence_records"] = tuple(correspondence_records or ())
            revision_id = (
                room_areas.records[0].area_evidence.metadata["room_revision_id"]
                if room_areas is not None and room_areas.records
                else same_view_room_areas.records[0].area_evidence.metadata[
                    "room_revision_id"
                ]
            )
            published = source.published_snapshot_for_revision(revision_id)
            assert published is not None
            seen["floor_decoded_pages"] = tuple(published.coverage.decoded_pages)
            seen["floor_semantic_snapshot_id"] = published.snapshot.snapshot_id
            return cls()

        def publish(self):
            return SimpleNamespace(quantities=())

    class _CeilingProducer:
        @classmethod
        def from_source(cls, *, source, rooms):
            revision_id = rooms.rooms[0].revision_id
            published = source.published_snapshot_for_revision(revision_id)
            assert published is not None
            seen["decoded_pages"] = tuple(published.coverage.decoded_pages)
            seen["semantic_snapshot_id"] = published.snapshot.snapshot_id
            seen["room_snapshot_id"] = rooms.rooms[0].snapshot_id
            return cls()

        def publish(self):
            return SimpleNamespace(records=())

    monkeypatch.setattr(
        live_integration,
        "CrossViewFloorFinishProducer",
        _FloorProducer,
    )
    monkeypatch.setattr(
        live_integration,
        "enrich_live_canonical_floor_finishes",
        lambda floors, _finishes: floors,
    )
    monkeypatch.setattr(
        live_integration,
        "CrossViewCeilingFinishProducer",
        _CeilingProducer,
    )

    result = live_integration.collect_live_physical_net_wall_claim(
        path,
        pages=(0,),
        topology_pages=(0,),
        room_area_support_pages=(1,),
        surface_semantic_pages=(2,),
    )

    assert seen["geometry_cache_released"] is True
    assert seen["decoded_pages"] == (1, 2, 3)
    assert seen["floor_decoded_pages"] == (1, 2, 3)
    assert isinstance(seen["correspondence_records"], tuple)
    # Both semantic consumers retain source-plan and dimension support evidence.
    # Topology remains scoped to page 1, as asserted below.
    assert (
        seen["floor_semantic_snapshot_id"]
        == seen["semantic_snapshot_id"]
    )
    assert seen["semantic_snapshot_id"] != seen["room_snapshot_id"]
    assert result.canonical_room_source_pages == (1,)
    assert all(room.page_id == "1" for room in result.canonical_rooms)
    assert all(floor.page_id == "1" for floor in result.canonical_floors)
    assert any(
        quantity.value == 8.64
        for quantity in result.room_area_quantity_evidence
        if not quantity.abstained
    )


def test_cross_view_room_area_reaches_same_canonical_floor_without_scale(
    tmp_path,
) -> None:
    path = tmp_path / "cross-view-room-area.pdf"
    path.write_bytes(_two_room_cross_view_area_pdf())
    result = collect_live_physical_net_wall_claim(
        path,
        pages=(0,),
        room_area_support_pages=(1,),
    )

    assert len(result.canonical_rooms) == 2
    assert {room.room_label for room in result.canonical_rooms} == {
        "OFFICE",
        "STUDY",
    }
    assert len(result.canonical_floors) == 2

    # An authenticated cross-view OFFICE measurement must not erase the
    # independent same-view authority's first-failure provenance.
    first_failures = dict(result.same_view_room_area_first_failure_codes)
    assert set(first_failures) == {
        room.physical_room_id for room in result.canonical_rooms
    }
    assert set(first_failures.values()) == {
        "same_view_dimension_orientation_pair_unavailable"
    }
    assert result.same_view_room_area_first_failure_codes == tuple(
        sorted(result.same_view_room_area_first_failure_codes)
    )

    scale_gates = dict(result.physical_scale_first_failure_codes)
    assert set(scale_gates) == {
        room.physical_room_id for room in result.canonical_rooms
    }
    assert all(reason_codes for reason_codes in scale_gates.values())
    assert result.physical_scale_first_failure_codes == tuple(
        sorted(result.physical_scale_first_failure_codes)
    )
    # The independent cross-view documented dimension for OFFICE still
    # publishes FIRM, even though the physical-scale producer abstains.
    assert any(
        quantity.value == 8.64 and not quantity.abstained
        for quantity in result.room_area_quantity_evidence
    )

    resolved_floors = [
        floor for floor in result.canonical_floors
        if floor.metric_area_m2 is not None
    ]
    assert len(resolved_floors) == 1
    resolved_floor = resolved_floors[0]
    office_room = next(
        room for room in result.canonical_rooms
        if room.room_label == "OFFICE"
    )
    assert resolved_floor.room_entity_id == office_room.physical_room_id
    # A resolved documented OFFICE quantity remains independent of STUDY's
    # missing cross-view support label, with both results owned by source rooms.
    study_room = next(
        room for room in result.canonical_rooms if room.room_label == "STUDY"
    )
    cross_failures = dict(result.cross_view_room_area_first_failure_codes)
    assert cross_failures == {
        study_room.physical_room_id: "cross_view_trusted_support_label_unavailable"
    }
    assert office_room.physical_room_id not in cross_failures
    assert result.cross_view_room_area_first_failure_codes == tuple(
        sorted(result.cross_view_room_area_first_failure_codes)
    )
    assert resolved_floor.metric_area_m2 == 8.64
    assert resolved_floor.metric_area_quantity_id
    assert resolved_floor.metric_area_authority
    assert resolved_floor.commercial_quantity_authority is False
    assert resolved_floor.finish_descriptor is None

    firm_room_areas = [
        quantity for quantity in result.room_area_quantity_evidence
        if not quantity.abstained
    ]
    assert len(firm_room_areas) == 1
    assert firm_room_areas[0].value == 8.64
    assert firm_room_areas[0].formula == "authoritative_explicit_area"


def test_room_area_support_pages_do_not_expand_topology_scope(
    tmp_path,
) -> None:
    path = tmp_path / "cross-view-room-area-scope.pdf"
    path.write_bytes(_two_room_cross_view_area_pdf())
    result = collect_live_physical_net_wall_claim(
        path,
        pages=(0,),
        topology_pages=(0,),
        room_area_support_pages=(1,),
    )

    assert result.canonical_room_source_pages == (1,)
    assert all(room.page_id == "1" for room in result.canonical_rooms)
    assert all(floor.page_id == "1" for floor in result.canonical_floors)


def test_scale_viewport_fallback_reuses_checked_ownership_scope(
    tmp_path, monkeypatch,
) -> None:
    """A missing authenticated viewport is checked once per room scope.

    Returning viewport-required from the physical scale gate exercises the
    fallback without manufacturing a calibration or a floor-plan viewport.
    """
    from dataclasses import replace
    from pb_physical_scale_authority import (
        PhysicalScaleProducer,
        PHYSICAL_SCALE_VIEWPORT_REQUIRED,
    )

    pdf = tmp_path / "cross-view-room-area-viewport-reuse.pdf"
    pdf.write_bytes(_two_room_cross_view_area_pdf())

    lookup_calls = []
    scale_fallbacks = []
    real_publish = PhysicalScaleProducer.publish_scope

    def missing_unique_viewport(*, source, scope_rooms, page_id, snapshot_id):
        lookup_calls.append((page_id, snapshot_id, tuple(
            room.physical_room_id for room in scope_rooms
        )))
        return None

    def require_viewport_scale(self, selector):
        result = real_publish(self, selector)
        if selector.viewport_id is None:
            scale_fallbacks.append(selector.page_id)
            return replace(
                result,
                status=EvidenceResolutionStatus.ABSTAINED,
                reason_codes=(PHYSICAL_SCALE_VIEWPORT_REQUIRED,),
                evidence=None,
            )
        return result

    monkeypatch.setattr(
        live_integration,
        "_unique_authenticated_containing_floor_plan_viewport",
        missing_unique_viewport,
    )
    monkeypatch.setattr(
        PhysicalScaleProducer, "publish_scope", require_viewport_scale,
    )
    result = collect_live_physical_net_wall_claim(
        pdf, pages=(0,), room_area_support_pages=(1,),
    )

    assert scale_fallbacks, "fixture must exercise viewport-required fallback"
    assert len(lookup_calls) == 1
    assert len({call[:2] for call in lookup_calls}) == len(lookup_calls)
    assert len(result.canonical_rooms) == 2
    # This performance change must not erase source-owned figured area.
    assert any(
        quantity.value == 8.64 and not quantity.abstained
        for quantity in result.room_area_quantity_evidence
    )


def test_physical_stage_checkpoint_is_observational(tmp_path):
    path = tmp_path / "profile-source.pdf"
    path.write_bytes(_complete_void_pdf())
    stages = []
    baseline = collect_live_physical_net_wall_claim(path, pages=(0,))
    profiled = collect_live_physical_net_wall_claim(path, pages=(0,), stage_checkpoint=stages.append)
    assert stages == [
        "footprint_trace", "native_source_ingestion",
        "wall_raster_opening_capture", "wall_ordinary_w4", "wall_supplemental_w4",
        "wall_semantic_inventory", "wall_host_binding", "wall_host_frames",
        "wall_opening_authority",
        "canonical_wall_composition", "canonical_room_composition", "floor_grid_veto",
        "canonical_space_floor_composition", "room_area_authority",
        "opening_void_authority", "opening_count_authority", "gross_wall_authority",
        "surface_authority", "physical_publication",
    ]
    assert profiled.quantity_m2 == baseline.quantity_m2
    assert profiled.canonical_rooms == baseline.canonical_rooms
    assert profiled.canonical_walls == baseline.canonical_walls
    assert profiled.evidence_ids == baseline.evidence_ids
