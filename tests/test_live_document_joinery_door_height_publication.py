"""Unit tests for authenticated document joinery door-height publication (AG72/AG77)."""
from __future__ import annotations

from types import MappingProxyType

from pb_live_opening_area_quantity_publication import (
    LIVE_OPENING_DOCUMENT_JOINERY_DOOR_HEIGHT_AREA_QUANTITY_AUTHORITY,
    publish_live_opening_area_quantities,
)
from pb_live_physical_opening_void_composition import (
    LiveCanonicalOpeningObject,
    LivePhysicalOpeningVoidComposition,
)
from pb_migration_contracts import EvidenceResolutionStatus


def _opening(**overrides) -> LiveCanonicalOpeningObject:
    base = dict(
        canonical_opening_id="physical_opening_existence_door1",
        physical_opening_id="physical_opening_existence_door1",
        document_id="doc-1",
        revision_id="rev-1",
        source_sha256="a" * 64,
        snapshot_id="snap-1",
        page_id="3",
        viewport_id="view_p3_1",
        representative_observation_id="obs-1",
        semantic_class="physical_opening",
        structural_pattern="jamb_bounded_two_face_interruption",
        source_observation_ids=("obs-1",),
        source_lineage_root_ids=("root-1",),
        source_geometries=((0.0, 0.0, 25.0, 2.5),),
        coordinate_unit="pdf_point",
        u0=None,
        u1=None,
        z0=None,
        z1=None,
        opening_universe_record_id=None,
        vertical_placement_record_id=None,
        schedule_count_explicit=None,
        schedule_row_observation_ids=(),
        tag_observation_id=None,
        host_wall_id="opening_host_binding_group_1",
        host_binding_record_id="host_binding_1",
        host_frame_record_id=None,
        wall_local_frame_id=None,
        opening_void_record_id=None,
        width_record_id=None,
        height_record_id=None,
        scale_record_id=None,
        schedule_binding_record_id=None,
        opening_kind="door",
        type_mark=None,
        schedule_page_id=None,
        schedule_declared_width_mm=None,
        schedule_declared_height_mm=None,
        schedule_declared_count=None,
        schedule_row_dimension_basis=None,
        schedule_row_basis_source=None,
        schedule_row_description=None,
        profile_kind=None,
        width_m=None,
        height_m=None,
        area_m2=1.827,
        area_basis="authenticated_document_joinery_door_height",
        figured_area_record_id="opening_label_dimension_1",
        geometry_complete=False,
        evidence_ids=(
            "obs-1",
            "physical_opening_existence_door1",
            "host_binding_1",
            "opening_label_dimension_1",
            "source_drawn_door_leaf_abc123",
            "document_joinery_head_height_def456",
        ),
        figured_single_axis_mm=870.0,
        document_joinery_head_height_mm=2100.0,
        document_joinery_head_height_record_id="document_joinery_head_height_def456",
    )
    base.update(overrides)
    return LiveCanonicalOpeningObject(**base)


def _comp(*openings: LiveCanonicalOpeningObject) -> LivePhysicalOpeningVoidComposition:
    return LivePhysicalOpeningVoidComposition(
        revision_id="rev-1",
        status=EvidenceResolutionStatus.CORROBORATED,
        reason_codes=("live_physical_opening_void_resolved",),
        traces=(),
        canonical_openings=tuple(openings),
        physical_opening_void_authorities=MappingProxyType({}),
        void_selectors=MappingProxyType({}),
    )


def test_document_joinery_door_height_publishes_firm_area() -> None:
    quantities = publish_live_opening_area_quantities(_comp(_opening()))
    assert len(quantities) == 1
    q = quantities[0]
    assert q.family == "opening_area"
    assert q.value == 1.827
    assert q.authority == LIVE_OPENING_DOCUMENT_JOINERY_DOOR_HEIGHT_AREA_QUANTITY_AUTHORITY
    assert q.metadata["area_basis"] == "authenticated_document_joinery_door_height"
    assert q.metadata["commercial_projection_allowed"] is True
    assert q.metadata["element"] == "Door area"


def test_document_joinery_door_height_rejects_window() -> None:
    quantities = publish_live_opening_area_quantities(
        _comp(_opening(opening_kind="window"))
    )
    assert quantities == ()


def test_document_joinery_door_height_rejects_missing_swing_leaf_witness() -> None:
    quantities = publish_live_opening_area_quantities(
        _comp(
            _opening(
                evidence_ids=(
                    "obs-1",
                    "physical_opening_existence_door1",
                    "host_binding_1",
                    "opening_label_dimension_1",
                    "document_joinery_head_height_def456",
                )
            )
        )
    )
    assert quantities == ()


def test_document_joinery_door_height_rejects_area_product_mismatch() -> None:
    quantities = publish_live_opening_area_quantities(
        _comp(_opening(area_m2=2.0))
    )
    assert quantities == ()


def test_document_joinery_door_height_rejects_unreferenced_head_height_receipt() -> None:
    quantities = publish_live_opening_area_quantities(
        _comp(
            _opening(
                evidence_ids=(
                    "obs-1",
                    "physical_opening_existence_door1",
                    "host_binding_1",
                    "opening_label_dimension_1",
                    "source_drawn_door_leaf_abc123",
                )
            )
        )
    )
    assert quantities == ()
