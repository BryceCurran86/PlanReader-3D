"""Live source-owned physical-opening-void composition.

This layer composes existing sealed authorities only. It does not invent width,
height, vertical placement, scale, host geometry, completeness, or commercial
deduction. Every positive void is replayed through PhysicalOpeningVoidProducer
from the exact source-owned opening/host/completeness lineage.
"""
from __future__ import annotations

from dataclasses import dataclass, replace
import math
from types import MappingProxyType
from typing import Mapping, Optional, Sequence

from pb_geometry_takeoff_model import MeasurementRecord
from pb_layered_wall_doorway_room_ring_shadow import _PageRows
from pb_live_wall_opening_authority_composition import (
    LiveWallOpeningAuthorityComposition,
)
from pb_migration_contracts import EvidenceResolutionStatus, stable_contract_id
from pb_opening_height_authority import (
    OpeningHeightProducer,
    OpeningHeightSelector,
)
from pb_opening_kind_authority import (
    OPENING_KIND_CONFLICT,
    resolve_opening_kind,
)
from pb_opening_label_dimension_authority import (
    OpeningLabelDimensionProducer,
)
from pb_opening_elevation_frame_area_authority import (
    OpeningElevationFrameAreaProducer,
    OpeningElevationFrameAreaSelector,
)
from pb_opening_label_semantic_authority import (
    OPENING_LABEL_SEMANTIC_CONFLICT,
    OpeningLabelSemanticProducer,
)
from pb_opening_tag_normalization import normalize_opening_tag
from pb_opening_vertical_placement_authority import (
    OpeningVerticalPlacementProducer,
    OpeningVerticalPlacementSelector,
    ScheduleRowVerticalPlacementProducer,
    ScheduleRowVerticalPlacementSelector,
)
from pb_page_view_class_source_adapter import page_viewport_id
from pb_physical_opening_void_authority import (
    PhysicalOpeningVoidAuthority,
    PhysicalOpeningVoidProducer,
    PhysicalOpeningVoidSelector,
)
from pb_physical_scale_authority import PhysicalScaleProducer, PhysicalScaleSelector
from pb_schedule_opening_instance_binding_authority import (
    _competing_plan_tag_observation_ids,
    ScheduleOpeningInstanceBindingProducer,
)
from pb_schedule_row_height_authority import (
    ScheduleRowHeightProducer,
    ScheduleRowHeightSelector,
)
from pb_source_observation_authority import ObservationSelector
from pb_source_visibility_authority import SourceVisibilityProducer


LIVE_PHYSICAL_OPENING_VOID_SCHEMA_VERSION = "1.2.0"
LIVE_PHYSICAL_OPENING_VOID_RESOLVED = "live_physical_opening_void_composition_resolved"
LIVE_PHYSICAL_OPENING_VOID_PARTIAL = "live_physical_opening_void_composition_partial"
LIVE_PHYSICAL_OPENING_VOID_UNAVAILABLE = "live_physical_opening_void_composition_unavailable"
LIVE_PHYSICAL_OPENING_VOID_UPSTREAM_INCOMPLETE = "live_physical_opening_void_upstream_incomplete"


@dataclass(frozen=True)
class LiveCanonicalOpeningObject:
    """Persistent physical opening identity with optional authenticated geometry."""

    canonical_opening_id: str
    physical_opening_id: str
    document_id: str
    revision_id: str
    source_sha256: str
    snapshot_id: str
    page_id: str
    viewport_id: Optional[str]
    semantic_class: str
    structural_pattern: str
    representative_observation_id: str
    source_observation_ids: tuple[str, ...]
    source_lineage_root_ids: tuple[str, ...]
    source_geometries: tuple[tuple[float, ...], ...]
    host_wall_id: Optional[str]
    host_binding_record_id: Optional[str]
    host_frame_record_id: Optional[str]
    wall_local_frame_id: Optional[str]
    profile_kind: Optional[str]
    coordinate_unit: Optional[str]
    u0: Optional[float]
    u1: Optional[float]
    z0: Optional[float]
    z1: Optional[float]
    width_m: Optional[float]
    height_m: Optional[float]
    area_m2: Optional[float]
    area_basis: Optional[str]
    figured_area_record_id: Optional[str]
    opening_void_record_id: Optional[str]
    opening_universe_record_id: Optional[str]
    width_record_id: Optional[str]
    height_record_id: Optional[str]
    vertical_placement_record_id: Optional[str]
    scale_record_id: Optional[str]
    schedule_binding_record_id: Optional[str]
    opening_kind: Optional[str]
    type_mark: Optional[str]
    schedule_page_id: Optional[str]
    schedule_declared_width_mm: Optional[int]
    schedule_declared_height_mm: Optional[int]
    schedule_declared_count: Optional[int]
    schedule_count_explicit: bool
    schedule_row_observation_ids: tuple[str, ...]
    tag_observation_id: Optional[str]
    evidence_ids: tuple[str, ...]
    geometry_complete: bool
    schedule_row_dimension_basis: str = ""
    schedule_row_basis_source: str = ""
    # Producer-authenticated schedule semantic text. Evidence only: this
    # field does not classify an opening or authorize a grouped quantity.
    schedule_row_description: str = ""
    schema_version: str = LIVE_PHYSICAL_OPENING_VOID_SCHEMA_VERSION
    # Owner-approved second axis for a door with ONE printed figure. These are an
    # owner-supplied ASSUMPTION, not a measurement; they are None for every opening
    # unless the caller passes explicit approval records, and they are never
    # copied into width_m / height_m.
    owner_approved_second_axis_record_id: Optional[str] = None
    owner_approved_width_mm: Optional[float] = None
    owner_approved_height_mm: Optional[float] = None
    # One printed callout figure retained as width input for the owner's
    # external-door estimate. Never copied into width_m / height_m.
    figured_single_axis_mm: Optional[float] = None
    external_wall_role_record_id: Optional[str] = None
    elevation_frame_width_mm: Optional[float] = None
    elevation_frame_height_mm: Optional[float] = None
    local_aperture_frame_record_id: Optional[str] = None
    local_aperture_width_m: Optional[float] = None
    document_joinery_head_height_mm: Optional[float] = None
    document_joinery_head_height_record_id: Optional[str] = None
    local_aperture_height_m: Optional[float] = None
    local_aperture_area_m2: Optional[float] = None
    local_aperture_scale_record_id: Optional[str] = None
    local_aperture_width_record_id: Optional[str] = None
    opening_subtype: Optional[str] = None
    opening_subtype_record_id: Optional[str] = None
    external_glazing_review: Optional[Mapping[str, object]] = None

    def to_dict(self) -> dict:
        result = {
            "canonical_opening_id": self.canonical_opening_id,
            "physical_opening_id": self.physical_opening_id,
            "document_id": self.document_id,
            "revision_id": self.revision_id,
            "source_sha256": self.source_sha256,
            "snapshot_id": self.snapshot_id,
            "page_id": self.page_id,
            "viewport_id": self.viewport_id,
            "semantic_class": self.semantic_class,
            "structural_pattern": self.structural_pattern,
            "representative_observation_id": self.representative_observation_id,
            "source_observation_ids": list(self.source_observation_ids),
            "source_lineage_root_ids": list(self.source_lineage_root_ids),
            "source_geometries": [list(g) for g in self.source_geometries],
            "host_wall_id": self.host_wall_id,
            "host_binding_record_id": self.host_binding_record_id,
            "host_frame_record_id": self.host_frame_record_id,
            "wall_local_frame_id": self.wall_local_frame_id,
            "profile_kind": self.profile_kind,
            "coordinate_unit": self.coordinate_unit,
            "u0": self.u0,
            "u1": self.u1,
            "z0": self.z0,
            "z1": self.z1,
            "width_m": self.width_m,
            "height_m": self.height_m,
            "area_m2": self.area_m2,
            "area_basis": self.area_basis,
            "figured_area_record_id": self.figured_area_record_id,
            "opening_void_record_id": self.opening_void_record_id,
            "opening_universe_record_id": self.opening_universe_record_id,
            "width_record_id": self.width_record_id,
            "height_record_id": self.height_record_id,
            "vertical_placement_record_id": self.vertical_placement_record_id,
            "scale_record_id": self.scale_record_id,
            "schedule_binding_record_id": self.schedule_binding_record_id,
            "opening_kind": self.opening_kind,
            "type_mark": self.type_mark,
            "schedule_page_id": self.schedule_page_id,
            "schedule_declared_width_mm": self.schedule_declared_width_mm,
            "schedule_declared_height_mm": self.schedule_declared_height_mm,
            "schedule_declared_count": self.schedule_declared_count,
            "schedule_count_explicit": self.schedule_count_explicit,
            "schedule_row_observation_ids": list(self.schedule_row_observation_ids),
            "tag_observation_id": self.tag_observation_id,
            "evidence_ids": list(self.evidence_ids),
            "geometry_complete": self.geometry_complete,
            "schedule_row_dimension_basis": self.schedule_row_dimension_basis,
            "schedule_row_basis_source": self.schedule_row_basis_source,
            "schedule_row_description": self.schedule_row_description,
            "schema_version": self.schema_version,
        }
        if self.external_glazing_review is not None:
            result["external_glazing_review"] = dict(self.external_glazing_review)
        if self.owner_approved_second_axis_record_id is not None:
            # Emitted only when set, so every default object serialises exactly as before.
            result.update({
                "owner_approved_second_axis_record_id": self.owner_approved_second_axis_record_id,
                "owner_approved_width_mm": self.owner_approved_width_mm,
                "owner_approved_height_mm": self.owner_approved_height_mm,
            })
        if self.figured_single_axis_mm is not None:
            result["figured_single_axis_mm"] = self.figured_single_axis_mm
        if (
            self.document_joinery_head_height_mm is not None
            and self.document_joinery_head_height_record_id is not None
        ):
            result["document_joinery_head_height_mm"] = (
                self.document_joinery_head_height_mm
            )
            result["document_joinery_head_height_record_id"] = (
                self.document_joinery_head_height_record_id
            )
        if self.external_wall_role_record_id is not None:
            result["external_wall_role_record_id"] = self.external_wall_role_record_id
        if self.elevation_frame_width_mm is not None and self.elevation_frame_height_mm is not None:
            result["elevation_frame_width_mm"] = self.elevation_frame_width_mm
            result["elevation_frame_height_mm"] = self.elevation_frame_height_mm
        if self.local_aperture_frame_record_id is not None:
            result.update(local_aperture_frame_record_id=self.local_aperture_frame_record_id,
                local_aperture_width_m=self.local_aperture_width_m,
                local_aperture_height_m=self.local_aperture_height_m,
                local_aperture_area_m2=self.local_aperture_area_m2,
                local_aperture_scale_record_id=self.local_aperture_scale_record_id,
                local_aperture_width_record_id=self.local_aperture_width_record_id)
        if self.opening_subtype_record_id is not None:
            result.update(
                opening_subtype=self.opening_subtype,
                opening_subtype_record_id=self.opening_subtype_record_id,
            )
        return result


def _local_aperture_recovery_allowed(*, host_frame_record_id, area_m2,
                                     width_m, height_m, width_record_id,
                                     height_record_id, scale_record_id,
                                     opening_void_record_id,
                                     figured_area_record_id) -> bool:
    """Fill a missing width without rewriting any existing axis or area.

    A host frame, independently measured height, or scale receipt is not a
    width receipt. Their presence must not block a source-owned local width.
    Complete/issued openings and partial width receipts remain immutable.
    """
    if any(value is not None for value in (
        area_m2, width_m, width_record_id, opening_void_record_id,
        figured_area_record_id,
    )):
        return False
    if height_m is not None:
        if (type(height_m) not in (int, float) or not math.isfinite(height_m)
                or height_m <= 0 or not height_record_id):
            return False
    elif height_record_id is not None:
        return False
    return True


@dataclass(frozen=True)
class LivePhysicalOpeningVoidTrace:
    opening_identity_id: str
    representative_observation_id: str
    page_id: str
    decision_scope_id: str
    width_status: EvidenceResolutionStatus
    width_reason_codes: tuple[str, ...]
    width_record_id: Optional[str]
    schedule_binding_status: EvidenceResolutionStatus
    schedule_binding_reason_codes: tuple[str, ...]
    schedule_binding_record_id: Optional[str]
    height_status: EvidenceResolutionStatus
    height_reason_codes: tuple[str, ...]
    height_record_id: Optional[str]
    vertical_status: EvidenceResolutionStatus
    vertical_reason_codes: tuple[str, ...]
    vertical_record_id: Optional[str]
    scale_status: EvidenceResolutionStatus
    scale_reason_codes: tuple[str, ...]
    scale_record_id: Optional[str]
    void_status: EvidenceResolutionStatus
    void_reason_codes: tuple[str, ...]
    void_record_id: Optional[str]


@dataclass(frozen=True)
class LivePhysicalOpeningVoidComposition:
    revision_id: str
    status: EvidenceResolutionStatus
    reason_codes: tuple[str, ...]
    traces: tuple[LivePhysicalOpeningVoidTrace, ...]
    physical_opening_void_authorities: Mapping[str, PhysicalOpeningVoidAuthority]
    void_selectors: Mapping[str, PhysicalOpeningVoidSelector]
    canonical_openings: tuple[LiveCanonicalOpeningObject, ...] = ()
    schema_version: str = LIVE_PHYSICAL_OPENING_VOID_SCHEMA_VERSION
    glazing_review_inputs: tuple = ()

    @property
    def physical_opening_dimension_quantities(self):
        """Source-owned measured widths and heights, never inferred from area."""
        from pb_live_opening_metric_dimensions_quantity_publication import (
            publish_live_opening_dimension_quantities,
        )
        return publish_live_opening_dimension_quantities(self)


def _reason_tuple(values) -> tuple[str, ...]:
    # Set-like inputs (e.g. PhysicalOpeningVoidResult.reason_codes is a frozenset)
    # have no stable iteration order: it follows PYTHONHASHSEED.  Sort them so the
    # same source serialises the same reason codes in every process; ordered inputs
    # keep their (already deterministic) order.
    if isinstance(values, (set, frozenset)):
        values = sorted(str(value) for value in values)
    return tuple(dict.fromkeys(str(value) for value in values if str(value)))


def _canonical_provenance_ids(values) -> tuple[str, ...]:
    """Deterministic set-like provenance union for one canonical object."""
    return tuple(
        sorted(
            {
                str(value).strip()
                for value in values
                if value is not None and str(value).strip()
            }
        )
    )


def _figured_single_axis_mm(figured_label_evidence) -> Optional[float]:
    """Retain a one-figure printed callout as a width input, never as area."""
    if figured_label_evidence is None:
        return None
    values = getattr(figured_label_evidence, "dimension_values_mm", None)
    if not isinstance(values, (tuple, list)) or len(values) != 1:
        return None
    value = values[0]
    if type(value) not in (int, float):
        return None
    width_mm = float(value)
    if not math.isfinite(width_mm) or width_mm <= 0.0:
        return None
    return width_mm


def _canonical_opening_area(
    *,
    width_m: Optional[float],
    height_m: Optional[float],
    figured_label_evidence,
    elevation_frame_record=None,
    schedule_record=None,
    geometry_complete: bool = True,
) -> tuple[Optional[float], Optional[str], Optional[str]]:
    """Resolve customer-facing opening area without inventing axis order.

    Existing fully-resolved width+height geometry remains authoritative when the
    physical opening geometry is complete. Otherwise an explicitly based outer-
    frame schedule may provide gross frame area. Failing that, a corroborated
    unordered two-axis figured label may provide only its order-invariant
    product. None of these paths back-fills width_m or height_m.
    """

    figured_record_id = (
        str(figured_label_evidence.evidence_id)
        if figured_label_evidence is not None
        else None
    )

    if geometry_complete and width_m is not None and height_m is not None:
        return (
            float(width_m) * float(height_m),
            "resolved_opening_geometry",
            figured_record_id,
        )

    if elevation_frame_record is not None:
        try:
            elevation_area_m2 = float(elevation_frame_record.area_m2)
        except (TypeError, ValueError, OverflowError):
            elevation_area_m2 = 0.0
        if math.isfinite(elevation_area_m2) and elevation_area_m2 > 0.0:
            return (
                elevation_area_m2,
                "authenticated_elevation_frame",
                str(elevation_frame_record.record_id),
            )

    if (
        schedule_record is not None
        and str(
            getattr(schedule_record, "schedule_row_dimension_basis", "") or ""
        ).strip().lower() == "frame"
        and getattr(schedule_record, "schedule_row_width_mm", None) is not None
        and getattr(schedule_record, "schedule_row_height_mm", None) is not None
    ):
        try:
            frame_width_mm = float(schedule_record.schedule_row_width_mm)
            frame_height_mm = float(schedule_record.schedule_row_height_mm)
        except (TypeError, ValueError, OverflowError):
            frame_width_mm = 0.0
            frame_height_mm = 0.0
        if (
            math.isfinite(frame_width_mm)
            and math.isfinite(frame_height_mm)
            and frame_width_mm > 0.0
            and frame_height_mm > 0.0
        ):
            return (
                (frame_width_mm / 1000.0) * (frame_height_mm / 1000.0),
                "authenticated_frame_schedule",
                None,
            )

    if (
        figured_label_evidence is not None
        and getattr(figured_label_evidence, "area_m2", None) is not None
        and getattr(figured_label_evidence, "axis_order_resolved", None) is False
    ):
        value = float(figured_label_evidence.area_m2)
        if math.isfinite(value) and value > 0.0:
            return (
                value,
                str(
                    getattr(
                        figured_label_evidence,
                        "basis",
                        "figured_opening_label",
                    )
                ),
                figured_record_id,
            )

    return None, None, figured_record_id


def compose_live_physical_opening_voids(
    *,
    source_visibility_producer: SourceVisibilityProducer,
    wall_opening_composition: LiveWallOpeningAuthorityComposition,
    bifold_descriptor_shadow: bool = False,
    owner_approved_second_axis: Sequence[MeasurementRecord] = (),
    single_width_uniform_page_door_height_shadow: bool = False,
    rotated_native_schedule_shadow: bool = False,
) -> LivePhysicalOpeningVoidComposition:
    """Compose the exact sealed prerequisite chain for every proven opening.

    ``owner_approved_second_axis`` is an explicit, default-empty input: owner
    ``USER_APPROVED`` height records for doors that print exactly one figure.
    It never overrides another area basis and never fills width_m/height_m.
    """
    if type(bifold_descriptor_shadow) is not bool:
        raise ValueError("bifold descriptor shadow must be explicit boolean")
    if not isinstance(owner_approved_second_axis, (list, tuple)) or any(
        type(item) is not MeasurementRecord for item in owner_approved_second_axis
    ):
        raise TypeError(
            "owner_approved_second_axis must be a list or tuple of MeasurementRecord"
        )
    if type(single_width_uniform_page_door_height_shadow) is not bool:
        raise ValueError("single width uniform page door height shadow must be explicit boolean")
    if single_width_uniform_page_door_height_shadow:
        raise ValueError("target-owned source or approved door height is required; page-wide inference is unsupported")
    if type(rotated_native_schedule_shadow) is not bool:
        raise TypeError("rotated_native_schedule_shadow must be bool")
    if type(source_visibility_producer) is not SourceVisibilityProducer:
        raise TypeError("source_visibility_producer must be producer-owned")
    if type(wall_opening_composition) is not LiveWallOpeningAuthorityComposition:
        raise TypeError(
            "wall_opening_composition must be LiveWallOpeningAuthorityComposition"
        )

    published = source_visibility_producer.published_snapshot_for_revision(
        wall_opening_composition.revision_id
    )
    if published is None:
        return LivePhysicalOpeningVoidComposition(
            revision_id=wall_opening_composition.revision_id,
            status=EvidenceResolutionStatus.ABSTAINED,
            reason_codes=(LIVE_PHYSICAL_OPENING_VOID_UNAVAILABLE,),
            traces=(),
            canonical_openings=(),
            physical_opening_void_authorities=MappingProxyType({}),
            void_selectors=MappingProxyType({}),
        )

    semantic_record = wall_opening_composition.semantic_enumeration_result.record
    if semantic_record is None:
        return LivePhysicalOpeningVoidComposition(
            revision_id=wall_opening_composition.revision_id,
            status=EvidenceResolutionStatus.ABSTAINED,
            reason_codes=(
                LIVE_PHYSICAL_OPENING_VOID_UNAVAILABLE,
                *wall_opening_composition.semantic_enumeration_result.reason_codes,
            ),
            traces=(),
            canonical_openings=(),
            physical_opening_void_authorities=MappingProxyType({}),
            void_selectors=MappingProxyType({}),
        )

    physical = wall_opening_composition.physical_opening_authority
    expected_opening_ids = tuple(semantic_record.physical_opening_record_ids)
    opening_selectors: dict[str, ObservationSelector] = {}
    opening_pages: dict[str, str] = {}
    representative_by_opening: dict[str, str] = {}
    existence_by_opening = {}
    for observation_id in semantic_record.representative_observation_ids:
        selector = ObservationSelector(
            document_id=published.revision.document_id,
            revision_id=published.revision.revision_id,
            source_sha256=published.revision.source_sha256,
            snapshot_id=published.snapshot.snapshot_id,
            observation_id=observation_id,
        )
        existence = physical.prove_existence(selector)
        record = existence.existence_record
        if record is None:
            continue
        opening_selectors[record.record_id] = selector
        opening_pages[record.record_id] = str(record.page_id)
        representative_by_opening[record.record_id] = observation_id
        existence_by_opening[record.record_id] = existence

    if not opening_selectors:
        return LivePhysicalOpeningVoidComposition(
            revision_id=wall_opening_composition.revision_id,
            status=EvidenceResolutionStatus.ABSTAINED,
            reason_codes=(LIVE_PHYSICAL_OPENING_VOID_UNAVAILABLE,),
            traces=(),
            canonical_openings=(),
            physical_opening_void_authorities=MappingProxyType({}),
            void_selectors=MappingProxyType({}),
        )

    schedule_binding_producer = (
        ScheduleOpeningInstanceBindingProducer.from_source_visibility_producer(
            source_visibility_producer,
            rotated_native_schedule_shadow=rotated_native_schedule_shadow,
        )
    )
    schedule_results = {}
    with schedule_binding_producer.reusing_page_text():
        for opening_id, opening_selector in opening_selectors.items():
            binding_selector = wall_opening_composition.binding_selectors.get(opening_id)
            if binding_selector is None:
                continue
            schedule_results[opening_id] = schedule_binding_producer.publish_scope(
                opening_selector=opening_selector,
                decision_scope_id=binding_selector.decision_scope_id,
            )
    schedule_binding_authority = schedule_binding_producer.authority()
    competing_elevation_tags = schedule_binding_authority.shared_tag_observation_ids()

    row_height_producer = ScheduleRowHeightProducer.from_source_visibility_producer(
        source_visibility_producer
    )
    row_vertical_producer = (
        ScheduleRowVerticalPlacementProducer.from_source_visibility_producer(
            source_visibility_producer
        )
    )
    from pb_schedule_row_page_reuse import reusing_schedule_page_rows
    with reusing_schedule_page_rows():
        for result in schedule_results.values():
            record = result.record
            if (
                result.status is not EvidenceResolutionStatus.CORROBORATED
                or record is None
            ):
                continue
            row_height_producer.publish_scope(
                ScheduleRowHeightSelector(
                    document_id=record.document_id,
                    revision_id=record.revision_id,
                    source_sha256=record.source_sha256,
                    snapshot_id=record.snapshot_id,
                    schedule_page_id=record.schedule_page_id,
                    schedule_row_observation_ids=record.schedule_row_observation_ids,
                )
            )
            row_vertical_producer.publish_scope(
                ScheduleRowVerticalPlacementSelector(
                    document_id=record.document_id,
                    revision_id=record.revision_id,
                    source_sha256=record.source_sha256,
                    snapshot_id=record.snapshot_id,
                    schedule_page_id=record.schedule_page_id,
                    schedule_row_observation_ids=record.schedule_row_observation_ids,
                )
            )

    height_producer = OpeningHeightProducer.from_authorities(
        source_visibility_producer,
        schedule_binding_authority,
        row_height_producer.authority(),
    )
    vertical_producer = OpeningVerticalPlacementProducer.from_authorities(
        binding_authority=schedule_binding_authority,
        row_vertical_placement_authority=row_vertical_producer.authority(),
    )
    height_results = {}
    vertical_results = {}
    for opening_id in opening_selectors:
        binding_selector = wall_opening_composition.binding_selectors.get(opening_id)
        if binding_selector is None:
            continue
        height_selector = OpeningHeightSelector(
            document_id=published.revision.document_id,
            revision_id=published.revision.revision_id,
            source_sha256=published.revision.source_sha256,
            snapshot_id=published.snapshot.snapshot_id,
            decision_scope_id=binding_selector.decision_scope_id,
            opening_record_id=opening_id,
        )
        vertical_selector = OpeningVerticalPlacementSelector(
            document_id=published.revision.document_id,
            revision_id=published.revision.revision_id,
            source_sha256=published.revision.source_sha256,
            snapshot_id=published.snapshot.snapshot_id,
            decision_scope_id=binding_selector.decision_scope_id,
            opening_record_id=opening_id,
        )
        height_results[opening_id] = height_producer.publish_scope(height_selector)
        vertical_results[opening_id] = vertical_producer.publish_scope(vertical_selector)

    scale_producer = source_visibility_producer.physical_scale_producer()
    scale_results = {}
    for opening_id, existence in existence_by_opening.items():
        page_id = opening_pages[opening_id]
        source_result = existence.source_observation
        source_observation = (
            getattr(source_result, "observation", None)
            if source_result is not None
            else None
        )
        record = existence.existence_record
        viewport_id = (
            getattr(source_observation, "viewport_id", None)
            or getattr(record, "viewport_id", None)
        )
        scale_results[opening_id] = scale_producer.publish_scope(
            PhysicalScaleSelector(
                document_id=published.revision.document_id,
                revision_id=published.revision.revision_id,
                source_sha256=published.revision.source_sha256,
                snapshot_id=published.snapshot.snapshot_id,
                page_id=page_id,
                viewport_id=viewport_id,
            )
        )

    dimension_authority = source_visibility_producer.opening_dimension_authority()
    label_dimension_producer = (
        OpeningLabelDimensionProducer.from_source_visibility_producer(
            source_visibility_producer,
            **({"bifold_descriptor_shadow": True} if bifold_descriptor_shadow else {})
        )
    )
    label_dimension_results = {
        opening_id: label_dimension_producer.publish_scope(opening_selector)
        for opening_id, opening_selector in opening_selectors.items()
    }
    label_semantic_producer = (
        OpeningLabelSemanticProducer.from_source_visibility_producer(
            source_visibility_producer,
            **({"bifold_descriptor_shadow": True} if bifold_descriptor_shadow else {})
        )
    )
    label_semantic_results = {
        opening_id: label_semantic_producer.publish_scope(opening_selector)
        for opening_id, opening_selector in opening_selectors.items()
    }
    elevation_frame_area_authority = (
        OpeningElevationFrameAreaProducer.from_source_visibility_producer(
            source_visibility_producer
        ).authority()
    )
    height_authority = height_producer.authority()
    vertical_authority = vertical_producer.authority()
    scale_authority = scale_producer.authority()

    void_producers: dict[str, PhysicalOpeningVoidProducer] = {}
    void_authorities: dict[str, PhysicalOpeningVoidAuthority] = {}
    for page_id in wall_opening_composition.page_ids:
        universe_authority = (
            wall_opening_composition.opening_universe_completeness_authorities.get(
                page_id
            )
        )
        if universe_authority is None:
            continue
        producer = PhysicalOpeningVoidProducer.from_authorities(
            physical_opening_authority=physical,
            opening_universe_authority=universe_authority,
            host_binding_authority=wall_opening_composition.opening_host_binding_authority,
            host_frame_authority=wall_opening_composition.opening_host_frame_authority,
            opening_dimension_authority=dimension_authority,
            opening_height_authority=height_authority,
            vertical_placement_authority=vertical_authority,
            physical_scale_authority=scale_authority,
        )
        void_producers[page_id] = producer

    traces: list[LivePhysicalOpeningVoidTrace] = []
    canonical_openings: list[LiveCanonicalOpeningObject] = []
    glazing_review_inputs = []
    kind_conflict_opening_ids: set[str] = set()
    void_selectors: dict[str, PhysicalOpeningVoidSelector] = {}
    binding_by_opening = {
        str(trace.opening_identity_id): trace
        for trace in wall_opening_composition.opening_bindings
        if trace.opening_identity_id
    }
    frame_by_opening = {
        str(trace.opening_identity_id): trace
        for trace in wall_opening_composition.host_frames
        if trace.opening_identity_id
    }
    local_scale_cache = {}
    all_opening_selectors_tuple = tuple(opening_selectors.values())
    local_frame_cache = {}
    local_peers_cache = None
    local_page_drawings_cache = {}
    local_trusted_words_cache = {}
    for opening_id, opening_selector in opening_selectors.items():
        page_id = opening_pages[opening_id]
        binding_selector = wall_opening_composition.binding_selectors.get(opening_id)
        producer = void_producers.get(page_id)
        if binding_selector is None or producer is None:
            continue

        width = dimension_authority.resolve_width(opening_selector)
        figured_label = label_dimension_results.get(opening_id)
        figured_label_evidence = getattr(figured_label, "evidence", None)
        semantic_label = label_semantic_results.get(opening_id)
        semantic_label_evidence = getattr(semantic_label, "evidence", None)
        schedule = schedule_results.get(opening_id)
        height = height_results.get(opening_id)
        vertical = vertical_results.get(opening_id)
        scale = scale_results.get(opening_id)

        selector = PhysicalOpeningVoidSelector(
            document_id=published.revision.document_id,
            revision_id=published.revision.revision_id,
            source_sha256=published.revision.source_sha256,
            snapshot_id=published.snapshot.snapshot_id,
            page_id=page_id,
            decision_scope_id=binding_selector.decision_scope_id,
            opening_identity_id=opening_id,
        )
        void_selectors[opening_id] = selector
        void = producer.publish(
            opening_selector=opening_selector,
            selector=selector,
        )

        width_record_id = getattr(width, "dimension_record_id", None)
        schedule_record = getattr(schedule, "record", None)
        normalized_schedule_tag = (
            normalize_opening_tag(schedule_record.tag_mark)
            if schedule_record is not None
            else None
        )
        normalized_plan_tag = normalize_opening_tag(
            getattr(schedule, "authenticated_tag_mark", None)
        )
        plan_tag_kind = (
            "window"
            if normalized_plan_tag is not None
            and normalized_plan_tag.trade_type == "windows"
            else (
                "door"
                if normalized_plan_tag is not None
                and normalized_plan_tag.trade_type == "doors"
                else None
            )
        )
        schedule_trade_type = None
        opening_kind = None
        type_mark = None
        schedule_page_id = None
        schedule_declared_width_mm = None
        schedule_declared_height_mm = None
        schedule_declared_count = None
        schedule_count_explicit = False
        schedule_row_dimension_basis = ""
        schedule_row_basis_source = ""
        schedule_row_description = ""
        schedule_row_observation_ids: tuple[str, ...] = ()
        tag_observation_id = (
            str(getattr(schedule, "authenticated_tag_observation_id", "") or "")
            or None
        )
        if normalized_plan_tag is not None:
            type_mark = normalized_plan_tag.tag
        if schedule_record is not None and normalized_schedule_tag is not None:
            schedule_trade_type = normalized_schedule_tag.trade_type
            type_mark = normalized_schedule_tag.tag
            schedule_page_id = str(schedule_record.schedule_page_id)
            schedule_declared_width_mm = schedule_record.schedule_row_width_mm
            schedule_declared_height_mm = schedule_record.schedule_row_height_mm
            schedule_declared_count = schedule_record.schedule_row_count
            schedule_count_explicit = bool(
                schedule_record.schedule_row_count_explicit
            )
            schedule_row_dimension_basis = str(
                schedule_record.schedule_row_dimension_basis or ""
            )
            schedule_row_basis_source = str(
                schedule_record.schedule_row_basis_source or ""
            )
            schedule_row_description = str(
                schedule_record.schedule_row_description or ""
            )
            schedule_row_observation_ids = tuple(
                schedule_record.schedule_row_observation_ids
            )
            tag_observation_id = (
                str(schedule_record.tag_observation_id)
                if schedule_record.tag_observation_id
                else tag_observation_id
            )
        height_evidence = getattr(height, "evidence", None)
        vertical_evidence = getattr(vertical, "evidence", None)
        scale_evidence = getattr(scale, "evidence", None)
        height_record_id = (
            stable_contract_id(
                "opening_height_evidence",
                height_evidence,
                digest_chars=32,
            )
            if height_evidence is not None
            else None
        )
        vertical_record_id = (
            stable_contract_id(
                "opening_vertical_placement_evidence",
                vertical_evidence,
                digest_chars=32,
            )
            if vertical_evidence is not None
            else None
        )
        existence_record = existence_by_opening[opening_id].existence_record
        semantic_label_kind = (
            getattr(semantic_label_evidence, "semantic_kind", None)
            if semantic_label_evidence is not None
            else (
                getattr(figured_label_evidence, "semantic_kind", None)
                if figured_label_evidence is not None
                else None
            )
        )
        label_kind_values = tuple(
            value
            for value in (plan_tag_kind, semantic_label_kind)
            if value in {"door", "window"}
        )
        label_kind_conflict = len(set(label_kind_values)) > 1
        combined_label_kind = (
            label_kind_values[0]
            if label_kind_values and not label_kind_conflict
            else None
        )
        kind_resolution = resolve_opening_kind(
            structural_pattern=(
                existence_record.structural_pattern
                if existence_record is not None
                else None
            ),
            schedule_trade_type=schedule_trade_type,
            label_kind=combined_label_kind,
        )
        opening_kind = kind_resolution.opening_kind
        elevation_frame_record = None
        # A reused observation is a contested plan instance, even if the
        # elevation type itself has a fully authenticated frame. Keep the
        # independent physical-void and schedule paths unchanged.
        if (type_mark and opening_kind in {"door", "window"}
                and tag_observation_id
                and tag_observation_id == tag_observation_id.strip()
                and tag_observation_id not in competing_elevation_tags):
            elevation_frame_result = elevation_frame_area_authority.resolve(
                OpeningElevationFrameAreaSelector(
                    document_id=published.revision.document_id,
                    revision_id=published.revision.revision_id,
                    source_sha256=published.revision.source_sha256,
                    snapshot_id=published.snapshot.snapshot_id,
                    type_mark=type_mark,
                )
            )
            candidate_frame_record = elevation_frame_result.record
            if (
                elevation_frame_result.status is EvidenceResolutionStatus.CORROBORATED
                and candidate_frame_record is not None
                and candidate_frame_record.opening_kind == opening_kind
            ):
                elevation_frame_record = candidate_frame_record
        if (
            label_kind_conflict
            or OPENING_KIND_CONFLICT in kind_resolution.reason_codes
            or OPENING_LABEL_SEMANTIC_CONFLICT
            in tuple(getattr(semantic_label, "reason_codes", ()))
        ):
            kind_conflict_opening_ids.add(opening_id)
            opening_kind = None
        void_record = void.record
        binding_trace = binding_by_opening.get(opening_id)
        frame_trace = frame_by_opening.get(opening_id)

        source_geometries: list[tuple[float, ...]] = []
        existence_result = existence_by_opening[opening_id]
        source_result = getattr(existence_result, "source_observation", None)
        representative_observation = (
            getattr(source_result, "observation", None)
            if source_result is not None
            else None
        )
        if (
            representative_observation is not None
            and getattr(representative_observation, "geometry", None)
        ):
            source_geometries.append(
                tuple(
                    float(value)
                    for value in representative_observation.geometry
                )
            )

        host_wall_id = None
        host_binding_record_id = None
        host_frame_record_id = None
        if (
            binding_trace is not None
            and binding_trace.status is EvidenceResolutionStatus.CORROBORATED
            and binding_trace.host_wall_id
        ):
            host_wall_id = str(binding_trace.host_wall_id)
            host_binding_record_id = binding_trace.record_id
        if (
            frame_trace is not None
            and frame_trace.status is EvidenceResolutionStatus.CORROBORATED
            and frame_trace.host_wall_id
        ):
            host_wall_id = str(frame_trace.host_wall_id)
            host_frame_record_id = frame_trace.record_id

        if void_record is not None:
            host_wall_id = str(void_record.host_wall_id)
            host_binding_record_id = str(void_record.host_binding_record_id)

        width_m = None
        if (
            width.status is EvidenceResolutionStatus.CORROBORATED
            and getattr(width, "value_mm", None) is not None
        ):
            width_m = float(width.value_mm) / 1000.0
        height_m = None
        if (
            height is not None
            and height.status is EvidenceResolutionStatus.CORROBORATED
            and height_evidence is not None
        ):
            height_m = float(height_evidence.height_mm) / 1000.0

        u0 = float(void_record.u0) if void_record is not None else None
        u1 = float(void_record.u1) if void_record is not None else None
        z0 = float(void_record.z0) if void_record is not None else None
        z1 = float(void_record.z1) if void_record is not None else None
        if void_record is not None:
            width_m = u1 - u0
            height_m = z1 - z0
        area_m2, area_basis, figured_area_record_id = _canonical_opening_area(
            width_m=width_m,
            height_m=height_m,
            figured_label_evidence=figured_label_evidence,
            elevation_frame_record=elevation_frame_record,
            schedule_record=schedule_record,
            geometry_complete=void_record is not None,
        )
        owner_approval_id = None
        owner_width_mm = None
        owner_height_mm = None
        if (
            owner_approved_second_axis
            and area_m2 is None
            and existence_record is not None
            and opening_kind == "door"
            and figured_label is not None
        ):
            from pb_door_height_owner_gate_shadow import (
                assess_owner_approved_door_area_shadow,
            )

            owner_review = assess_owner_approved_door_area_shadow(
                existence_record=existence_record,
                label_result=figured_label,
                approvals=owner_approved_second_axis,
            )
            if owner_review["first_remaining_gate"] == "owner_approved_door_area_review_only":
                area_m2 = owner_review["area_m2"]
                area_basis = "owner_approved_second_axis"
                owner_approval_id = owner_review["approval_id"]
                owner_width_mm = owner_review["width_mm"]
                owner_height_mm = owner_review["height_mm"]

        local_frame = None
        local_axes = (None, None, None)
        local_scale_id = None
        local_width_id = None
        local_kind = None
        if existence_record is not None and _local_aperture_recovery_allowed(
                host_frame_record_id=host_frame_record_id, area_m2=area_m2,
                width_m=width_m, height_m=height_m,
                width_record_id=width_record_id, height_record_id=height_record_id,
                scale_record_id=(scale_evidence.record_id
                                 if scale_evidence is not None else None),
                opening_void_record_id=(void_record.record_id
                                        if void_record is not None else None),
                figured_area_record_id=figured_area_record_id):
            from pb_local_aperture_frame_authority import prove_local_aperture_frame, local_metric_axes, local_figured_width_mm
            if opening_id not in local_frame_cache:
                local_frame_cache[opening_id] = prove_local_aperture_frame(physical, opening_selector, all_opening_selectors_tuple)
            local_frame = local_frame_cache[opening_id]
            figured_width = local_figured_width_mm(figured_label, opening_id, opening_kind) if local_frame else None
            if local_frame is not None and (figured_width is None or opening_kind is None) and opening_kind in (None, "door") and (figured_label.status is not EvidenceResolutionStatus.CONFLICT or (existence_record.structural_pattern == "raster_door_swing_wall_band_interruption" and all("ambiguous" in str(reason).lower() for reason in figured_label.reason_codes))):
                from pb_local_aperture_frame_authority import local_swing_width, raster_local_swing_width
                from pb_source_swing_callout_geometry import SwingFiguredWidthCallout
                import fitz
                import re
                scope = PhysicalScaleSelector(existence_record.document_id, existence_record.revision_id,
                    existence_record.source_sha256, existence_record.snapshot_id, page_id, existence_record.viewport_id)
                inputs = scale_producer._revision_inputs(scope)
                if inputs is not None:
                    drawings_key = (existence_record.revision_id, str(page_id))
                    if drawings_key not in local_page_drawings_cache:
                        with fitz.open(stream=inputs[1], filetype="pdf") as pdf:
                            local_page_drawings_cache[drawings_key] = _PageRows(pdf[int(page_id)-1].get_drawings())
                    drawings = local_page_drawings_cache[drawings_key]
                    callouts = []
                    for line in label_dimension_producer._trusted_text_lines_for_opening(existence_record):
                        if re.fullmatch(r"[0-9]{3,4}", line.text.strip()) and all(label_dimension_producer._authenticate_word_observation(existence_record, oid) for oid in line.observation_ids):
                            callouts.append(SwingFiguredWidthCallout(stable_contract_id("source_swing_width_text", {"ids":line.observation_ids},digest_chars=32),float(line.text),line.bbox))
                    if local_peers_cache is None:
                        peers_built = []
                        for peer_id, sel in opening_selectors.items():
                            if peer_id not in local_frame_cache:
                                local_frame_cache[peer_id] = prove_local_aperture_frame(physical, sel, all_opening_selectors_tuple)
                            f = local_frame_cache[peer_id]
                            if f is not None:
                                peers_built.append(f)
                        local_peers_cache = peers_built
                    peers = local_peers_cache
                    swing = local_swing_width(local_frame,peers,drawings,callouts)
                    if swing is None:
                        swing = raster_local_swing_width(local_frame, existence_record, source_visibility_producer, callouts)
                    if swing is not None and (figured_width is None or math.isclose(figured_width, swing[0], abs_tol=0.01)):
                        figured_width, local_width_id, _ = swing
                        opening_kind = "door"
            if local_frame is not None and opening_kind is None:
                from pb_local_aperture_frame_authority import local_slider_words, local_title_ratio, local_slider_geometry, local_robe_slider_kind
                selector = PhysicalScaleSelector(existence_record.document_id, existence_record.revision_id, existence_record.source_sha256, existence_record.snapshot_id, page_id, existence_record.viewport_id)
                inputs = scale_producer._revision_inputs(selector)
                if inputs is not None:
                    if selector.key not in local_trusted_words_cache:
                        local_trusted_words_cache[selector.key] = scale_producer._trusted_words(selector, inputs[0])
                    words = local_trusted_words_cache[selector.key]
                    slider = local_slider_words(local_frame, words)
                    import fitz
                    drawings_key = (existence_record.revision_id, str(page_id))
                    if drawings_key not in local_page_drawings_cache:
                        with fitz.open(stream=inputs[1], filetype="pdf") as pdf:
                            local_page_drawings_cache[drawings_key] = _PageRows(pdf[int(page_id)-1].get_drawings())
                    drawings = local_page_drawings_cache[drawings_key]
                    slider_paths = local_slider_geometry(local_frame, drawings)
                    local_kind = local_robe_slider_kind(local_frame, words, drawings)
                    if slider is not None or slider_paths is not None:
                        opening_kind = "door"
                        if figured_width is None and existence_record.viewport_id in (None, f"page:{page_id}"):
                            title = local_title_ratio(words)
                            if selector.key not in local_scale_cache:
                                local_scale_cache[selector.key] = scale_producer.local_dimension_scale(selector)
                            corroborated = local_scale_cache[selector.key]
                            from pb_physical_scale_authority import verified_local_dimension_scale
                            verified = verified_local_dimension_scale(corroborated, selector)
                            if verified is not None:
                                mm_per_point, local_scale_id = verified
                                local_axes = local_metric_axes(local_frame, mm_per_point=mm_per_point, height_mm=height_m*1000 if height_m is not None else None)
                            elif title is not None:
                                from pb_page_scale_calibration_authority import POINTS_PER_METRE_AT_1_1
                                local_axes = local_metric_axes(local_frame, mm_per_point=title[0]*1000/POINTS_PER_METRE_AT_1_1)
                                local_scale_id = stable_contract_id("local_declared_scale_provisional", {"selector":selector.key,"ratio":title[0],"source_ids":title[1],"slider_ids":slider.observation_ids if slider is not None else slider_paths},digest_chars=32)
            if local_axes[0] is not None:
                pass
            elif local_frame is not None and figured_width is not None:
                local_width_id = local_width_id or figured_label_evidence.evidence_id
                local_axes = (figured_width / 1000, height_m, figured_width / 1000 * height_m if height_m is not None else None)
            elif local_frame is not None and schedule_record is not None and schedule_row_dimension_basis == "frame" and type(schedule_declared_width_mm) in (int,float) and math.isfinite(schedule_declared_width_mm) and schedule_declared_width_mm > 0:
                local_width_id = schedule_record.record_id
                local_axes = (schedule_declared_width_mm / 1000, height_m, schedule_declared_width_mm / 1000 * height_m if height_m is not None else None)
            elif local_frame is not None and scale is not None and scale.status is EvidenceResolutionStatus.CORROBORATED and scale_evidence is not None:
                local_axes = local_metric_axes(local_frame, mm_per_point=scale_evidence.mm_per_point,
                    height_mm=height_m * 1000 if height_m is not None else None)
                local_scale_id = scale_evidence.record_id
            elif local_frame is not None and scale is not None and scale.status is EvidenceResolutionStatus.ABSTAINED:
                local_selector = PhysicalScaleSelector(existence_record.document_id,
                    existence_record.revision_id, existence_record.source_sha256,
                    existence_record.snapshot_id, page_id, existence_record.viewport_id)
                if local_selector.key not in local_scale_cache:
                    local_scale_cache[local_selector.key] = scale_producer.local_dimension_scale(local_selector)
                recovered = local_scale_cache[local_selector.key]
                from pb_physical_scale_authority import verified_local_dimension_scale
                verified = verified_local_dimension_scale(recovered, local_selector)
                if verified is not None:
                    mm_per_point, local_scale_id = verified
                    local_axes = local_metric_axes(local_frame, mm_per_point=mm_per_point,
                        height_mm=height_m * 1000 if height_m is not None else None)
        elif (
            existence_record is not None
            and area_m2 is None
            and opening_kind is None
            and _figured_single_axis_mm(figured_label_evidence) is not None
            and figured_label.status is EvidenceResolutionStatus.CORROBORATED
            and figured_area_record_id is not None
        ):
            # Single-axis figured-width openings still need local swing/slider
            # door classification without rewriting their existing width receipt.
            from pb_local_aperture_frame_authority import (
                prove_local_aperture_frame,
                local_swing_width,
                raster_local_swing_width,
                local_slider_words,
                local_slider_geometry,
                local_robe_slider_kind,
                LocalOpeningKindEvidence,
                local_figured_width_mm,
            )
            from pb_source_swing_callout_geometry import SwingFiguredWidthCallout
            import fitz
            import re

            if opening_id not in local_frame_cache:
                local_frame_cache[opening_id] = prove_local_aperture_frame(
                    physical, opening_selector, all_opening_selectors_tuple
                )
            kind_frame = local_frame_cache[opening_id]
            figured_width_mm = local_figured_width_mm(figured_label, opening_id, None)
            if kind_frame is not None and figured_width_mm is not None:
                scope = PhysicalScaleSelector(
                    existence_record.document_id,
                    existence_record.revision_id,
                    existence_record.source_sha256,
                    existence_record.snapshot_id,
                    page_id,
                    existence_record.viewport_id,
                )
                inputs = scale_producer._revision_inputs(scope)
                if inputs is not None:
                    drawings_key = (existence_record.revision_id, str(page_id))
                    if drawings_key not in local_page_drawings_cache:
                        with fitz.open(stream=inputs[1], filetype="pdf") as pdf:
                            local_page_drawings_cache[drawings_key] = pdf[int(page_id) - 1].get_drawings()
                    drawings = local_page_drawings_cache[drawings_key]
                    callouts = []
                    for line in label_dimension_producer._trusted_text_lines_for_opening(existence_record):
                        if re.fullmatch(r"[0-9]{3,4}", line.text.strip()) and all(
                            label_dimension_producer._authenticate_word_observation(existence_record, oid)
                            for oid in line.observation_ids
                        ):
                            callouts.append(
                                SwingFiguredWidthCallout(
                                    stable_contract_id(
                                        "source_swing_width_text",
                                        {"ids": line.observation_ids},
                                        digest_chars=32,
                                    ),
                                    float(line.text),
                                    line.bbox,
                                )
                            )
                    if local_peers_cache is None:
                        peers_built = []
                        for peer_id, sel in opening_selectors.items():
                            if peer_id not in local_frame_cache:
                                local_frame_cache[peer_id] = prove_local_aperture_frame(
                                    physical, sel, all_opening_selectors_tuple
                                )
                            f = local_frame_cache[peer_id]
                            if f is not None:
                                peers_built.append(f)
                        local_peers_cache = peers_built
                    swing = local_swing_width(kind_frame, local_peers_cache, drawings, callouts)
                    if swing is None:
                        swing = raster_local_swing_width(
                            kind_frame, existence_record, source_visibility_producer, callouts
                        )
                    if swing is not None and math.isclose(
                        float(figured_width_mm), float(swing[0]), rel_tol=0.0, abs_tol=0.01
                    ):
                        local_frame = kind_frame
                        # Retain the original figured width; this is a second
                        # source witness for door kind, not a replacement axis.
                        local_width_id = swing[1]
                        opening_kind = "door"
                    elif swing is None:
                        if scope.key not in local_trusted_words_cache:
                            local_trusted_words_cache[scope.key] = scale_producer._trusted_words(
                                scope, inputs[0]
                            )
                        words = local_trusted_words_cache[scope.key]
                        slider = local_slider_words(kind_frame, words)
                        slider_paths = local_slider_geometry(kind_frame, drawings)
                        local_kind = local_robe_slider_kind(kind_frame, words, drawings)
                        if slider is not None or slider_paths is not None or local_kind is not None:
                            opening_kind = "door"
                            local_frame = kind_frame
                            if local_kind is None:
                                text_ids = tuple(slider.observation_ids) if slider is not None else ()
                                path_ids = tuple(slider_paths or ())
                                local_kind = LocalOpeningKindEvidence(
                                    stable_contract_id(
                                        "local_opening_kind",
                                        {"opening_id": opening_id, "kind": "sliding_door",
                                         "text_ids": text_ids, "path_ids": path_ids},
                                        digest_chars=32,
                                    ),
                                    opening_id, "sliding_door", text_ids, path_ids,
                                )
        if (existence_record is not None and opening_kind == "window"
                and host_frame_record_id and scale is not None
                and scale.status is EvidenceResolutionStatus.CORROBORATED
                and scale_evidence is not None):
            from pb_opening_host_frame_authority import OpeningHostFrameSelector
            from pb_live_external_glazing_review import collect_glazing_review_inputs
            frame_selector = OpeningHostFrameSelector(
                document_id=existence_record.document_id,
                revision_id=existence_record.revision_id,
                source_sha256=existence_record.source_sha256,
                snapshot_id=existence_record.snapshot_id,
                page_id=page_id, decision_scope_id=binding_selector.decision_scope_id,
                opening_identity_id=opening_id,
            )
            frame_result = wall_opening_composition.opening_host_frame_authority.resolve(frame_selector)
            inputs = collect_glazing_review_inputs(
                existence=existence_record, frame_result=frame_result,
                scale=scale_evidence, schedule=schedule_record,
                elevation=elevation_frame_record, mark=type_mark,
                host_wall_id=host_wall_id, host_frame_id=host_frame_record_id,
                viewport_id=existence_record.viewport_id or page_viewport_id(page_id),
                tag_unique=bool(tag_observation_id and tag_observation_id not in competing_elevation_tags),
            )
            if inputs is not None:
                glazing_review_inputs.append(inputs)
        if existence_record is not None:
            evidence_ids = _canonical_provenance_ids(
                (
                    existence_record.record_id,
                    *existence_record.source_observation_ids,
                    *existence_record.source_lineage_root_ids,
                    host_binding_record_id,
                    host_frame_record_id,
                    width_record_id,
                    height_record_id,
                    vertical_record_id,
                    (
                        scale_evidence.record_id
                        if scale_evidence is not None
                        else None
                    ),
                    (
                        schedule_record.record_id
                        if schedule_record is not None
                        else None
                    ),
                    tag_observation_id,
                    *schedule_row_observation_ids,
                    figured_area_record_id,
                    owner_approval_id,
                    (
                        stable_contract_id(
                            "source_raster_door_swing",
                            {
                                "existence_record_id": existence_record.record_id,
                                "structural_pattern": existence_record.structural_pattern,
                                "source_observation_ids": existence_record.source_observation_ids,
                            },
                            digest_chars=24,
                        )
                        if getattr(existence_record, "structural_pattern", None)
                        == "raster_door_swing_wall_band_interruption"
                        else None
                    ),
                    local_frame.record_id if local_frame is not None else None,
                    local_scale_id,
                    local_width_id,
                    local_kind.record_id if local_kind is not None else None,
                    *(
                        local_kind.source_text_observation_ids
                        if local_kind is not None
                        else ()
                    ),
                    *(
                        elevation_frame_record.source_observation_ids
                        if elevation_frame_record is not None
                        else ()
                    ),
                    *(
                        figured_label_evidence.source_text_observation_ids
                        if figured_label_evidence is not None
                        else ()
                    ),
                    *(
                        semantic_label_evidence.source_text_observation_ids
                        if semantic_label_evidence is not None
                        else ()
                    ),
                    *(
                        semantic_label_evidence.legend_observation_ids
                        if semantic_label_evidence is not None
                        else ()
                    ),
                    (
                        void_record.record_id
                        if void_record is not None
                        else None
                    ),
                )
            )
            canonical_openings.append(
                LiveCanonicalOpeningObject(
                    canonical_opening_id=existence_record.record_id,
                    physical_opening_id=existence_record.record_id,
                    document_id=existence_record.document_id,
                    revision_id=existence_record.revision_id,
                    source_sha256=existence_record.source_sha256,
                    snapshot_id=existence_record.snapshot_id,
                    page_id=existence_record.page_id,
                    viewport_id=(
                        str(existence_record.viewport_id)
                        if existence_record.viewport_id is not None
                        else page_viewport_id(existence_record.page_id)
                    ),
                    semantic_class=existence_record.semantic_class,
                    structural_pattern=existence_record.structural_pattern,
                    representative_observation_id=representative_by_opening[opening_id],
                    source_observation_ids=tuple(
                        existence_record.source_observation_ids
                    ),
                    source_lineage_root_ids=tuple(
                        existence_record.source_lineage_root_ids
                    ),
                    source_geometries=tuple(source_geometries),
                    host_wall_id=host_wall_id,
                    host_binding_record_id=host_binding_record_id,
                    host_frame_record_id=host_frame_record_id,
                    wall_local_frame_id=(
                        str(void_record.wall_local_frame_id)
                        if void_record is not None
                        else (
                            str(frame_trace.whole_wall_frame_id)
                            if (
                                frame_trace is not None
                                and frame_trace.status
                                is EvidenceResolutionStatus.CORROBORATED
                                and frame_trace.whole_wall_frame_id
                            )
                            else None
                        )
                    ),
                    profile_kind=(
                        str(void_record.profile_kind)
                        if void_record is not None
                        else None
                    ),
                    coordinate_unit=(
                        str(void_record.coordinate_unit)
                        if void_record is not None
                        else None
                    ),
                    u0=u0,
                    u1=u1,
                    z0=z0,
                    z1=z1,
                    width_m=width_m,
                    height_m=height_m,
                    area_m2=area_m2,
                    area_basis=area_basis,
                    figured_area_record_id=figured_area_record_id,
                    opening_void_record_id=(
                        str(void_record.record_id)
                        if void_record is not None
                        else None
                    ),
                    opening_universe_record_id=(
                        str(void_record.opening_universe_record_id)
                        if void_record is not None
                        else None
                    ),
                    width_record_id=width_record_id,
                    height_record_id=height_record_id,
                    vertical_placement_record_id=vertical_record_id,
                    scale_record_id=(
                        str(scale_evidence.record_id)
                        if scale_evidence is not None
                        else None
                    ),
                    schedule_binding_record_id=(
                        str(schedule_record.record_id)
                        if schedule_record is not None
                        else None
                    ),
                    opening_kind=opening_kind,
                    type_mark=type_mark,
                    schedule_page_id=schedule_page_id,
                    schedule_declared_width_mm=schedule_declared_width_mm,
                    schedule_declared_height_mm=schedule_declared_height_mm,
                    schedule_declared_count=schedule_declared_count,
                    schedule_count_explicit=schedule_count_explicit,
                    schedule_row_observation_ids=schedule_row_observation_ids,
                    tag_observation_id=tag_observation_id,
                    evidence_ids=evidence_ids,
                    geometry_complete=void_record is not None,
                    local_aperture_frame_record_id=local_frame.record_id if local_frame else None,
                    local_aperture_width_m=local_axes[0],
                    local_aperture_height_m=local_axes[1],
                    local_aperture_area_m2=local_axes[2],
                    local_aperture_scale_record_id=local_scale_id,
                    local_aperture_width_record_id=local_width_id or local_scale_id,
                    opening_subtype=local_kind.opening_subtype if local_kind else None,
                    opening_subtype_record_id=local_kind.record_id if local_kind else None,
                    schedule_row_dimension_basis=schedule_row_dimension_basis,
                    schedule_row_basis_source=schedule_row_basis_source,
                    schedule_row_description=schedule_row_description,
                    elevation_frame_width_mm=(elevation_frame_record.axis_x_mm
                        if area_basis == "authenticated_elevation_frame" and elevation_frame_record is not None else None),
                    elevation_frame_height_mm=(elevation_frame_record.axis_y_mm
                        if area_basis == "authenticated_elevation_frame" and elevation_frame_record is not None else None),
                owner_approved_second_axis_record_id=owner_approval_id,
                owner_approved_width_mm=owner_width_mm,
                owner_approved_height_mm=owner_height_mm,
                figured_single_axis_mm=_figured_single_axis_mm(
                    figured_label_evidence
                ),
            )
            )

        traces.append(
            LivePhysicalOpeningVoidTrace(
                opening_identity_id=opening_id,
                representative_observation_id=representative_by_opening[opening_id],
                page_id=page_id,
                decision_scope_id=binding_selector.decision_scope_id,
                width_status=width.status,
                width_reason_codes=_reason_tuple(width.reason_codes),
                width_record_id=width_record_id,
                schedule_binding_status=(
                    schedule.status
                    if schedule is not None
                    else EvidenceResolutionStatus.ABSTAINED
                ),
                schedule_binding_reason_codes=_reason_tuple(
                    getattr(schedule, "reason_codes", ("schedule_binding_unavailable",))
                ),
                schedule_binding_record_id=(
                    schedule_record.record_id if schedule_record is not None else None
                ),
                height_status=(
                    height.status
                    if height is not None
                    else EvidenceResolutionStatus.ABSTAINED
                ),
                height_reason_codes=_reason_tuple(
                    getattr(height, "reason_codes", ("opening_height_unavailable",))
                ),
                height_record_id=height_record_id,
                vertical_status=(
                    vertical.status
                    if vertical is not None
                    else EvidenceResolutionStatus.ABSTAINED
                ),
                vertical_reason_codes=_reason_tuple(
                    getattr(
                        vertical,
                        "reason_codes",
                        ("opening_vertical_placement_unavailable",),
                    )
                ),
                vertical_record_id=vertical_record_id,
                scale_status=(
                    scale.status
                    if scale is not None
                    else EvidenceResolutionStatus.ABSTAINED
                ),
                scale_reason_codes=_reason_tuple(
                    getattr(scale, "reason_codes", ("physical_scale_unavailable",))
                ),
                scale_record_id=(
                    scale_evidence.record_id if scale_evidence is not None else None
                ),
                void_status=void.status,
                void_reason_codes=_reason_tuple(void.reason_codes),
                void_record_id=void.record.record_id if void.record is not None else None,
            )
        )

    for page_id, producer in void_producers.items():
        void_authorities[page_id] = producer.authority()

    traced_opening_ids = {trace.opening_identity_id for trace in traces}
    expected_opening_id_set = set(expected_opening_ids)
    upstream_complete = (
        bool(expected_opening_id_set)
        and set(opening_selectors) == expected_opening_id_set
        and traced_opening_ids == expected_opening_id_set
    )
    has_conflict = bool(kind_conflict_opening_ids) or any(
        trace.void_status is EvidenceResolutionStatus.CONFLICT for trace in traces
    )
    all_resolved = upstream_complete and all(
        trace.void_status is EvidenceResolutionStatus.CORROBORATED
        and trace.void_record_id is not None
        for trace in traces
    )
    if all_resolved:
        status = EvidenceResolutionStatus.CORROBORATED
        reasons = (LIVE_PHYSICAL_OPENING_VOID_RESOLVED,)
    elif has_conflict:
        status = EvidenceResolutionStatus.CONFLICT
        reasons = (
            LIVE_PHYSICAL_OPENING_VOID_PARTIAL,
            *(
                (OPENING_KIND_CONFLICT,)
                if kind_conflict_opening_ids
                else ()
            ),
            *(reason for trace in traces for reason in trace.void_reason_codes),
        )
    else:
        status = EvidenceResolutionStatus.ABSTAINED
        reasons = (
            LIVE_PHYSICAL_OPENING_VOID_PARTIAL,
            *(
                (LIVE_PHYSICAL_OPENING_VOID_UPSTREAM_INCOMPLETE,)
                if not upstream_complete
                else ()
            ),
            *(reason for trace in traces for reason in trace.void_reason_codes),
        )

    composition = LivePhysicalOpeningVoidComposition(
        revision_id=wall_opening_composition.revision_id,
        status=status,
        reason_codes=_reason_tuple(reasons),
        traces=tuple(traces),
        canonical_openings=tuple(canonical_openings),
        glazing_review_inputs=tuple(glazing_review_inputs),
        physical_opening_void_authorities=MappingProxyType(dict(void_authorities)),
        void_selectors=MappingProxyType(dict(void_selectors)),
    )
    return _apply_source_swing_and_document_joinery_door_heights(
        composition,
        source_visibility_producer=source_visibility_producer,
        scale_producer=scale_producer,
    )


def _apply_source_swing_and_document_joinery_door_heights(
    composition: LivePhysicalOpeningVoidComposition,
    *,
    source_visibility_producer: SourceVisibilityProducer,
    scale_producer: PhysicalScaleProducer,
) -> LivePhysicalOpeningVoidComposition:
    """Apply source-drawn door swing hosts/kinds and document joinery head heights.

    1. Unique cubic quarter-swing / radial leaf witnesses bind unhosted hinged
       doors (never overwriting an existing host) and classify hosted hinged
       doors with ``opening_kind = "door"`` and a ``source_drawn_door_leaf_*``
       evidence receipt.
    2. When ``DocumentJoineryHeadHeightProducer`` corroborates a single
       document-wide AFL joinery head height (e.g. ``JOINERY HEIGHTS TO BE
       2100 AFL U.N.O.``), any hosted personnel hinged door that carries both
       a ``source_drawn_door_leaf_*`` floor-level swing witness and a
       corroborated printed single-axis width (with no conflicting schedule or
       height exception) receives an authenticated door area.
    """
    if not composition.canonical_openings:
        return composition
    first = composition.canonical_openings[0]
    scope = PhysicalScaleSelector(
        first.document_id,
        first.revision_id,
        first.source_sha256,
        first.snapshot_id,
        first.page_id,
        first.viewport_id,
    )
    inputs = scale_producer._revision_inputs(scope)
    if inputs is not None:
        _published, pdf_bytes = inputs
        if pdf_bytes:
            import fitz
            from pb_source_quarter_swing_opening_kind_shadow import (
                apply_source_quarter_swing_opening_kinds,
            )

            page_ids = sorted(
                {str(o.page_id) for o in composition.canonical_openings if str(o.page_id).isdigit()},
                key=int,
            )
            drawings_by_page_id: dict[str, list[dict[str, object]]] = {}
            try:
                with fitz.open(stream=pdf_bytes, filetype="pdf") as pdf_doc:
                    for page_id in page_ids:
                        idx = int(page_id) - 1
                        if 0 <= idx < len(pdf_doc):
                            drawings_by_page_id[page_id] = pdf_doc[idx].get_drawings()
            except Exception:
                drawings_by_page_id = {}
            if drawings_by_page_id:
                composition = apply_source_quarter_swing_opening_kinds(
                    composition,
                    drawings_by_page_id=drawings_by_page_id,
                )

    from pb_document_joinery_head_height_authority import (
        DocumentJoineryHeadHeightProducer,
    )
    from pb_live_opening_external_door_height_estimate_publication import (
        _HEIGHT_EXCEPTION_NOTE_RE,
        _blocked_non_personnel_door,
    )

    joinery_res = DocumentJoineryHeadHeightProducer.from_source_visibility_producer(
        source_visibility_producer
    ).publish_revision(composition.revision_id)
    if (
        joinery_res.status is not EvidenceResolutionStatus.CORROBORATED
        or joinery_res.evidence is None
        or joinery_res.evidence.datum != "AFL"
        or not math.isfinite(float(joinery_res.evidence.head_height_mm))
        or float(joinery_res.evidence.head_height_mm) <= 0.0
    ):
        return composition

    head_mm = float(joinery_res.evidence.head_height_mm)
    head_record_id = str(joinery_res.evidence.evidence_id).strip()
    if not head_record_id:
        return composition

    updated_openings: list[LiveCanonicalOpeningObject] = []
    changed = False
    for opening in composition.canonical_openings:
        width_mm = opening.figured_single_axis_mm
        label_record_id = str(opening.figured_area_record_id or "").strip()
        if (
            width_mm is None
            and not label_record_id
            and type(opening.local_aperture_width_m) in (int, float)
            and math.isfinite(float(opening.local_aperture_width_m))
            and float(opening.local_aperture_width_m) > 0.0
            and str(opening.local_aperture_width_record_id or "").strip().startswith(
                "source_swing_width_text_"
            )
        ):
            width_mm = round(float(opening.local_aperture_width_m) * 1000.0, 3)
            label_record_id = str(opening.local_aperture_width_record_id).strip()
        has_swing_leaf = any(
            str(eid).startswith((
                "source_drawn_door_leaf_",
                "source_swing_",
                "source_raster_door_swing_",
                "local_opening_kind_",
            ))
            for eid in opening.evidence_ids
        )
        exception_blob = " ".join(
            str(value or "").strip()
            for value in (
                opening.schedule_row_description,
                opening.type_mark,
                opening.profile_kind,
            )
            if value
        )
        if (
            opening.area_m2 is None
            and not opening.area_basis
            and opening.height_m is None
            and not opening.height_record_id
            and opening.elevation_frame_height_mm is None
            and opening.schedule_declared_height_mm is None
            and str(opening.opening_kind or "").strip().lower() == "door"
            and has_swing_leaf
            and str(opening.opening_subtype or "").strip().lower() not in {
                "sliding_door", "robe_slider", "cavity_slider", "stacker_door",
            }
            and str(opening.host_wall_id or "").strip()
            and (
                str(opening.host_binding_record_id or "").strip()
                or str(opening.host_frame_record_id or "").strip()
            )
            and type(width_mm) in (int, float)
            and math.isfinite(float(width_mm))
            and float(width_mm) > 0.0
            and label_record_id
            and label_record_id in opening.evidence_ids
            and not _blocked_non_personnel_door(opening)
            and not _HEIGHT_EXCEPTION_NOTE_RE.search(exception_blob)
            and (
                opening.schedule_declared_width_mm is None
                or (
                    type(opening.schedule_declared_width_mm) in (int, float)
                    and math.isclose(
                        float(opening.schedule_declared_width_mm),
                        float(width_mm),
                        rel_tol=0.0,
                        abs_tol=1e-6,
                    )
                )
            )
            and (
                opening.width_m is None
                or (
                    type(opening.width_m) in (int, float)
                    and math.isclose(
                        float(opening.width_m) * 1000.0,
                        float(width_mm),
                        rel_tol=0.0,
                        abs_tol=1e-6,
                    )
                )
            )
        ):
            area_m2 = round(float(width_mm) * head_mm / 1_000_000.0, 6)
            if math.isfinite(area_m2) and area_m2 > 0.0:
                updated_openings.append(
                    replace(
                        opening,
                        area_m2=area_m2,
                        area_basis="authenticated_document_joinery_door_height",
                        document_joinery_head_height_mm=head_mm,
                        document_joinery_head_height_record_id=head_record_id,
                        evidence_ids=_canonical_provenance_ids(
                            (*opening.evidence_ids, head_record_id)
                        ),
                    )
                )
                changed = True
                continue
        updated_openings.append(opening)

    if not changed:
        return composition
    return replace(composition, canonical_openings=tuple(updated_openings))


__all__ = [
    "LIVE_PHYSICAL_OPENING_VOID_PARTIAL",
    "LIVE_PHYSICAL_OPENING_VOID_RESOLVED",
    "LIVE_PHYSICAL_OPENING_VOID_SCHEMA_VERSION",
    "LIVE_PHYSICAL_OPENING_VOID_UNAVAILABLE",
    "LIVE_PHYSICAL_OPENING_VOID_UPSTREAM_INCOMPLETE",
    "LiveCanonicalOpeningObject",
    "LivePhysicalOpeningVoidComposition",
    "LivePhysicalOpeningVoidTrace",
    "compose_live_physical_opening_voids",
]
