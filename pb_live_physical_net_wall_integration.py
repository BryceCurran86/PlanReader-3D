"""Live source-owned physical external net-wall integration.

This is the extractor-facing composition seam for perimeter walling. It ingests
immutable PDF bytes through SourceVisibilityProducer, replays the complete
wall/opening authority chain, composes gross whole-wall geometry plus source-owned
whole-wall roles, and publishes physical external net wall area.

No caller-supplied wall ids, areas, counts, expected quantities, benchmark truth,
or trade deduction policy enters the numeric path.
"""
from __future__ import annotations

from dataclasses import dataclass, field, replace
import hashlib
import math
from pathlib import Path
from types import MappingProxyType
from typing import Any, Mapping, Optional, Sequence

import fitz

from pb_canonical_building import CanonicalSpace
from pb_canonical_source_trace_runtime import (
    CanonicalSourceTracePage,
    trace_canonical_source_pages,
)
from pb_live_canonical_space_bridge import compose_live_canonical_spaces
from pb_live_canonical_floor_surface import (
    LiveCanonicalFloorSurfaceObject,
    compose_live_canonical_floor_surfaces,
    enrich_live_canonical_floor_metric_areas,
    quarantine_unverified_floor_finish_boundaries,
    ambiguous_canonical_wall_owner_ids,
)
from pb_live_canonical_room_composition import (
    LiveCanonicalRoomObject,
    compose_live_canonical_rooms,
)
from pb_live_floor_area_scale_provenance import (
    LiveFloorScaleSourceReceipt,
    source_owned_floor_scale_receipt,
)
from pb_live_ceiling_lining_integration import LiveCanonicalCeilingSurfaceObject
from pb_live_canonical_wall_composition import compose_live_canonical_walls
from pb_live_external_physical_net_wall_publication import (
    LiveCanonicalWallObject,
    LiveExternalPhysicalNetWallPublication,
    compose_live_external_physical_net_wall_publication,
)
from pb_live_gross_wall_geometry_composition import compose_live_gross_wall_geometry
from pb_live_physical_opening_void_composition import (
    LiveCanonicalOpeningObject,
    compose_live_physical_opening_voids,
)
from pb_live_opening_area_quantity_publication import (
    publish_live_opening_area_quantities,
)
from pb_live_opening_external_door_height_estimate_publication import (
    apply_live_external_door_height_estimates,
)
from pb_live_opening_count_quantity_publication import (
    publish_live_authenticated_opening_count_quantities,
)
from pb_live_wall_opening_authority_composition import (
    compose_live_wall_opening_authority,
)
from pb_live_whole_wall_role_composition import compose_live_whole_wall_roles
from pb_cross_view_floor_finish_authority import (
    CrossViewFloorFinishProducer,
    enrich_live_canonical_floor_finishes,
)
from pb_cross_view_ceiling_finish_authority import CrossViewCeilingFinishProducer
from pb_cross_view_ceiling_quantity_authority import (
    publish_cross_view_ceiling_quantities,
)
from pb_cross_view_room_area_authority import CrossViewRoomAreaProducer
from pb_same_view_room_area_authority import SameViewRoomAreaProducer
from pb_drawing_evidence_binding import DrawingViewType
from pb_migration_contracts import (
    DocumentEvidence,
    EvidenceResolutionStatus,
    QuantityEvidence,
    ViewportEvidence,
    ViewportResolutionStatus,
    stable_contract_id,
)
from pb_migration_provider_envelope import ProviderContext
from pb_physical_scale_authority import (
    PHYSICAL_SCALE_VIEWPORT_REQUIRED,
    PHYSICAL_SCALE_VIEWPORT_UNAVAILABLE,
    PhysicalScaleProducer,
    PhysicalScaleSelector,
)
from pb_physical_scale_calibration_bridge import build_physical_scale_calibration
from pb_physical_wall_candidate_authority import PhysicalWallCandidateProducer
from pb_source_run_workers import active_workers
from pb_source_room_area_bridge import build_source_room_area_bridge
from pb_source_room_face_authority import SourceRoomFaceSelector
from pb_source_visibility_authority import SourceVisibilityProducer
from pb_viewport_segmentation import (
    is_authoritative_derived_viewport,
    segment_source_page_viewports,
)


LIVE_PHYSICAL_NET_WALL_INTEGRATION_SCHEMA_VERSION = "1.4.0"
# Native-source evidence identities are versioned independently of the
# orchestration/claim envelope. Adding a candidate-only trace parent does
# not change the source decoder or independently authenticated host proof.
LIVE_PHYSICAL_NET_WALL_SOURCE_PRODUCER_VERSION = "1.3.0"
LIVE_PHYSICAL_NET_WALL_INTEGRATION_RESOLVED = (
    "live_physical_net_wall_integration_resolved"
)
LIVE_PHYSICAL_NET_WALL_INTEGRATION_UNAVAILABLE = (
    "live_physical_net_wall_integration_unavailable"
)


@dataclass(frozen=True)
class LivePhysicalNetWallClaim:
    status: EvidenceResolutionStatus
    reason_codes: tuple[str, ...]
    quantity_m2: Optional[float]
    source_pages: tuple[int, ...]
    canonical_walls: tuple[LiveCanonicalWallObject, ...]
    canonical_wall_status: EvidenceResolutionStatus
    canonical_wall_reason_codes: tuple[str, ...]
    canonical_wall_source_pages: tuple[int, ...]
    unresolved_wall_candidate_ids: tuple[str, ...]
    canonical_openings: tuple[LiveCanonicalOpeningObject, ...]
    canonical_rooms: tuple[LiveCanonicalRoomObject, ...]
    canonical_floors: tuple[LiveCanonicalFloorSurfaceObject, ...]
    canonical_floor_status: EvidenceResolutionStatus
    canonical_floor_reason_codes: tuple[str, ...]
    canonical_floor_source_pages: tuple[int, ...]
    canonical_room_status: EvidenceResolutionStatus
    canonical_room_reason_codes: tuple[str, ...]
    canonical_room_source_pages: tuple[int, ...]
    external_wall_ids: tuple[str, ...]
    evidence_ids: tuple[str, ...]
    quantity_id: Optional[str]
    confidence: float
    publication: LiveExternalPhysicalNetWallPublication
    canonical_spaces: tuple[CanonicalSpace, ...] = ()
    canonical_ceilings: tuple[LiveCanonicalCeilingSurfaceObject, ...] = ()
    # Always produced BEFORE physical/metric composition from the exact source.
    # Candidate topology is a required parent receipt, never billable geometry.
    canonical_source_traces: tuple[CanonicalSourceTracePage, ...] = ()
    # Deprecated compatibility field. Production no longer invokes the
    # supplementary footprint-first diagnostic as a tracing entry point.
    footprint_first_traces: tuple[Any, ...] = ()
    canonical_space_status: EvidenceResolutionStatus = EvidenceResolutionStatus.ABSTAINED
    canonical_space_reason_codes: tuple[str, ...] = ()
    opening_quantity_evidence: tuple[QuantityEvidence, ...] = ()
    # The complete independently re-proved canonical source inventory (including
    # unsupported/ABSTAINED siblings). Shadow witness for downstream preflight;
    # it is NOT a published opening, measured quantity, or count.
    opening_area_replay_source_inventory: tuple[LiveCanonicalOpeningObject, ...] = ()
    # Non-serializable, in-process original-source authority proof. Only the
    # recovery producer can issue it; caller-created/serialized claims have
    # None and cannot acquire mixed-snapshot sealing permission.
    opening_area_replay_source_proof: object = None
    opening_count_quantity_evidence: tuple[QuantityEvidence, ...] = ()
    opening_dimension_quantity_evidence: tuple[QuantityEvidence, ...] = ()
    room_area_quantity_evidence: tuple[QuantityEvidence, ...] = ()
    floor_finish_quantity_evidence: tuple[QuantityEvidence, ...] = ()
    ceiling_lining_quantity_evidence: tuple[QuantityEvidence, ...] = ()
    # Diagnostic only (the opt-in finished-face gate): per ring face, which source fact the original does or
    # does not state about the wall face the ring follows. Never a quantity, scale or authority.
    layered_finished_face_receipts: tuple[Any, ...] = ()
    # Diagnostic only: per statement page, how many words each text authority proved (counts and refusal
    # codes, never text), so a receipt without a statement says why.
    layered_finished_face_statement_diagnostics: tuple[Any, ...] = ()
    # Source-authenticated same-view measurement first-gate receipts; a separate
    # cross-view or scaled authority may independently resolve the room area.
    same_view_room_area_first_failure_codes: tuple[tuple[str, str], ...] = ()
    # The support-sheet producer independently owns exact cross-view failures.
    cross_view_room_area_first_failure_codes: tuple[tuple[str, str], ...] = ()
    # Source-owned physical-scale failures are independent of documented area.
    # Each entry owns an exact physical-room ID and the scale producer's reasons.
    physical_scale_first_failure_codes: tuple[tuple[str, tuple[str, ...]], ...] = ()
    correspondence_resolution_status: str = "correspondence_not_attempted"
    surface_pipeline_diagnostics: Mapping[str, Any] = MappingProxyType({})
    schema_version: str = LIVE_PHYSICAL_NET_WALL_INTEGRATION_SCHEMA_VERSION
    source_owned_floor_scale_receipts: tuple[LiveFloorScaleSourceReceipt, ...] = ()
    # Preserve competing source owners before the canonical-ID map collapses them.
    floor_finish_boundary_owner_conflicts: frozenset[str] = frozenset()
    # Producer-issued, family-local source geometry recovery. Plain floor
    # evidence remains independent; never alias the old internal-pocket walls.
    floor_finish_scope_recoveries: tuple[Any, ...] = ()
    # Runtime-only producer references for independent section recovery.
    # Not serialized as geometry, source evidence or customer permission.
    section_source_runtime: Any = field(default=None, repr=False, compare=False)
    section_geometry_source_runtime: Any = field(default=None, repr=False, compare=False)
    section_metric_runtime: tuple[Any, ...] = field(default=(), repr=False, compare=False)
    mixed_wall_finish_batches: tuple[Any, ...] = field(default=(), repr=False, compare=False)
    # Runtime-only derived geometry, never an original-source quantity seal.
    dimension_corrected_geometry_receipts: tuple[Any, ...] = field(default=(), repr=False, compare=False)
    mixed_wall_finish_batches: tuple[Any, ...] = field(default=(), repr=False, compare=False)


def release_live_section_runtime(claim):
    """Drop optional heavyweight original producers without touching any signed quantities.

    Also tolerate caller test doubles and non-section claims unchanged.
    """
    if type(claim) is not LivePhysicalNetWallClaim:
        return claim
    if (claim.section_source_runtime is None
            and claim.section_geometry_source_runtime is None
            and not claim.section_metric_runtime and not claim.mixed_wall_finish_batches):
        return claim
    from dataclasses import replace
    return replace(claim, section_source_runtime=None,
                   section_geometry_source_runtime=None, section_metric_runtime=(), mixed_wall_finish_batches=())


def _selected_page_indices(
    page_count: int,
    pages: Optional[Sequence[int]],
) -> tuple[int, ...]:
    if pages is None:
        return tuple(range(page_count))
    # Preserve the complete original requested page universe: never silently
    # drop invalid/foreign sheets before floor, ceiling or opening issuance.
    # One-shot iterators and bool-as-int pages are not typed source selectors.
    if type(pages) not in (tuple, list) or not pages:
        raise ValueError("pages must be a nonempty native PDF page sequence")
    if any(
        type(page) is not int or page < 0 or page >= page_count
        for page in pages
    ):
        raise ValueError("pages must contain only in-range native PDF indices")
    return tuple(sorted(set(pages)))


def _unique_authenticated_containing_floor_plan_viewport(
    *,
    source: SourceVisibilityProducer,
    scope_rooms: Sequence[LiveCanonicalRoomObject],
    page_id: str,
    snapshot_id: str,
) -> Optional[tuple[str, tuple[float, float, float, float]]]:
    """Return one producer-owned floor-plan viewport that owns the whole room scope.

    Page-scoped room faces can be valid even when viewport segmentation was not
    needed to mint them. Downstream surface families, however, require exact
    viewport identity. Reuse that identity only when the existing authenticated
    viewport authority proves exactly one floor-plan viewport whose bounds
    contain every polygon in this room scope. Zero or multiple owners remain
    unresolved.
    """
    if not scope_rooms:
        return None
    first = scope_rooms[0]
    viewport_wall_producer = (
        PhysicalWallCandidateProducer.from_authenticated_viewports(
            source,
            page_ids=(str(page_id),),
        )
    )
    viewport_wall_authority = viewport_wall_producer.authority()
    selectors = viewport_wall_authority.selectors_for_authenticated_viewports(
        document_id=first.document_id,
        revision_id=first.revision_id,
        source_sha256=first.source_sha256,
        snapshot_id=str(snapshot_id),
        page_id=str(page_id),
        view_type=DrawingViewType.FLOOR_PLAN.value,
    )
    containing: dict[str, tuple[float, float, float, float]] = {}
    for viewport_selector in selectors:
        scope = viewport_wall_authority.resolve_scope(viewport_selector)
        bbox = getattr(scope, "viewport_bbox", None)
        viewport_id = getattr(scope, "viewport_id", None)
        if (
            scope.status is not EvidenceResolutionStatus.CORROBORATED
            or not viewport_id
            or bbox is None
        ):
            continue
        try:
            x0, y0, x1, y1 = tuple(float(value) for value in bbox)
        except (TypeError, ValueError):
            continue
        if x1 <= x0 or y1 <= y0:
            continue
        if all(
            all(
                x0 <= float(point[0]) <= x1
                and y0 <= float(point[1]) <= y1
                for point in room.polygon_pdf_pts
            )
            for room in scope_rooms
        ):
            containing[str(viewport_id)] = (x0, y0, x1, y1)
    if len(containing) == 1:
        return next(iter(containing.items()))
    if selectors:
        # An existing original authenticated W4 drawing view disagrees
        # with this room scope. A second reader may not override it.
        return None

    # F.07 now proves physical FLOOR_PLAN drawing regions from original
    # producer-native text and source geometry even when page-only F.07 is
    # UNAVAILABLE. Read from the SAME source revision and room snapshot,
    # never from another independent diagnostic producer or copied view ID.
    published = source.published_snapshot_for_revision(first.revision_id)
    if (
        published is None
        or published.revision.document_id != first.document_id
        or published.revision.source_sha256 != first.source_sha256
        or published.snapshot.snapshot_id != snapshot_id
    ):
        return None
    source_views = segment_source_page_viewports(
        source,
        revision_id=first.revision_id,
        page_id=str(page_id),
        physical_plan_view_shadow=True,
    )
    signed_plan_views = [
        view for view in source_views
        if view.view_type == DrawingViewType.FLOOR_PLAN.value
        and is_authoritative_derived_viewport(view)
    ]
    # No first/last-choice selection in a competing drawing-view universe.
    if len(signed_plan_views) != 1:
        return None
    view = signed_plan_views[0]
    bbox = view.bounding_box
    provenance = view.provenance or {}
    if (
        type(view.view_id) is not str or not view.view_id
        or type(bbox) not in (tuple, list) or len(bbox) != 4
        or any(type(v) not in (int, float) for v in bbox)
        or any(not math.isfinite(float(v)) for v in bbox)
        or bbox[2] <= bbox[0] or bbox[3] <= bbox[1]
        or any(
            provenance.get(key) != value for key, value in (
                ("document_id", first.document_id),
                ("revision_id", first.revision_id),
                ("source_sha256", first.source_sha256),
                ("snapshot_id", snapshot_id),
            )
        )
        or source.published_snapshot_for_revision(first.revision_id) != published
    ):
        return None
    x0, y0, x1, y1 = tuple(float(v) for v in bbox)
    for room in scope_rooms:
        if (
            room.document_id != first.document_id
            or room.revision_id != first.revision_id
            or room.source_sha256 != first.source_sha256
            or room.snapshot_id != snapshot_id
            or room.page_id != page_id
            # A physical room that already owns another viewport is a
            # competing source address, not a candidate for rebinding.
            or room.viewport_id not in (None, view.view_id)
            or type(room.polygon_pdf_pts) not in (tuple, list)
            or len(room.polygon_pdf_pts) < 3
        ):
            return None
        for point in room.polygon_pdf_pts:
            if (
                type(point) not in (tuple, list) or len(point) != 2
                or any(type(v) not in (int, float) for v in point)
                or any(not math.isfinite(float(v)) for v in point)
                or not (x0 <= float(point[0]) <= x1
                        and y0 <= float(point[1]) <= y1)
            ):
                return None
    # Drawing region admission is NOT room/scale/finish measurement.
    # The existing PhysicalScaleProducer must find a real native graphic
    # bar in this exact viewport; without it the result remains ABSTAIN.
    return view.view_id, (x0, y0, x1, y1)


def _retain_reference_room_areas(same_view, cross_view):
    """A supplemental recovery cannot consume an existing cross-view owner."""
    if same_view is None or cross_view is None or not cross_view.records:
        return same_view
    from dataclasses import replace
    owners={(r.source_dimension_page_id,d) for r in cross_view.records
            for d in (r.horizontal_dimension_id,r.vertical_dimension_id)}
    faces={r.source_room_face_record_id for r in cross_view.records}
    excluded={r.physical_room_id for r in same_view.records
              if r.area_evidence.metadata.get("reference_dimension_recovery") is True
              and (r.source_room_face_record_id in faces or any((r.source_dimension_page_id,d) in owners
                     for d in (r.horizontal_dimension_id,r.vertical_dimension_id)))}
    if not excluded:
        return same_view
    kept=tuple(r for r in same_view.records if r.physical_room_id not in excluded)
    failures=dict(same_view.unresolved_first_failure_codes)
    failures.update({r:"reference_recovery_existing_cross_view_owner" for r in excluded})
    from pb_same_view_room_area_authority import SAME_VIEW_ROOM_AREA_PARTIAL, SAME_VIEW_ROOM_AREA_UNAVAILABLE
    return replace(same_view,records=kept,
        status=EvidenceResolutionStatus.CANDIDATE if kept else EvidenceResolutionStatus.ABSTAINED,
        reason_codes=(SAME_VIEW_ROOM_AREA_PARTIAL if kept else SAME_VIEW_ROOM_AREA_UNAVAILABLE,),
        unresolved_physical_room_ids=tuple(sorted(set(same_view.unresolved_physical_room_ids)|excluded)),
        unresolved_first_failure_codes=tuple(sorted(failures.items())))


def _merge_documented_room_area_evidence(
    *,
    same_view_by_record: dict[str, object],
    cross_view_by_record: dict[str, object],
) -> dict[str, object]:
    """Layer same-view room areas as fallback without regressing proven output.

    Cross-view figured-dimension authority predates same-view support and is
    independently source-owned. A newly-added same-view candidate must never
    erase an already-corroborated cross-view room area merely because the two
    producers selected different dimension annotations. Same-view evidence is
    therefore additive only for source-room records that have no cross-view
    record. This preserves fail-closed behavior inside each producer while
    preventing a supplemental authority from destroying valid existing output.
    """
    merged = {
        str(record_id): evidence
        for record_id, evidence in same_view_by_record.items()
        if evidence is not None
    }
    for record_id, evidence in cross_view_by_record.items():
        if evidence is not None:
            merged[str(record_id)] = evidence
    return {
        record_id: merged[record_id]
        for record_id in sorted(merged)
    }


def _uniquely_owned_explicit_area_by_source_face(
    *,
    source_face_records: Sequence[object],
    canonical_rooms: Sequence[LiveCanonicalRoomObject],
    evidence_by_source_record: Mapping[str, object],
) -> dict[str, object]:
    """Resolve figured area only through unique record, room and face ownership.

    SourceRoomFaceAuthority may expose several source records in one page scope.
    A direct {face_id: evidence} comprehension would silently select the last
    record if several documented source records mapped to the same physical
    face. A duplicated source record with competing face IDs or canonical room
    owners is equally ambiguous. Quarantine these claims rather than picking
    a stable-but-unproven winner. Identical source-record replays are harmless.
    """
    face_ids_by_record: dict[str, set[str]] = {}
    records_by_face: dict[str, set[str]] = {}
    for record in source_face_records:
        record_id = str(record.record_id or "").strip()
        face_id = str(record.face_id or "").strip()
        if record_id and face_id:
            face_ids_by_record.setdefault(record_id, set()).add(face_id)
            records_by_face.setdefault(face_id, set()).add(record_id)

    rooms_by_record: dict[str, list[str]] = {}
    records_by_physical_room: dict[str, set[str]] = {}
    for room in canonical_rooms:
        record_id = str(room.source_room_face_record_id or "").strip()
        physical_id = str(room.physical_room_id or "").strip()
        if record_id and physical_id:
            # Competing face records for one physical room must invalidate
            # every claimant, including a record without figured-area evidence.
            # Do not let a unique face lookup conceal this identity conflict.
            records_by_physical_room.setdefault(physical_id, set()).add(
                record_id
            )
            if record_id in evidence_by_source_record:
                rooms_by_record.setdefault(record_id, []).append(physical_id)
    conflicting_physical_rooms = {
        physical_id
        for physical_id, record_ids in records_by_physical_room.items()
        if len(record_ids) != 1
    }

    claims_by_face: dict[str, list[tuple[str, object]]] = {}
    for record_id, owners in sorted(rooms_by_record.items()):
        if (
            len(owners) != 1
            or owners[0] in conflicting_physical_rooms
            or len(face_ids_by_record.get(record_id, ())) != 1
        ):
            continue
        face_id = next(iter(face_ids_by_record[record_id]))
        # Another native source-room-face record contests this physical face
        # even if it has no metric-area receipt or canonical room owner.
        if len(records_by_face.get(face_id, ())) != 1:
            continue
        evidence = evidence_by_source_record[record_id]
        if evidence is not None:
            claims_by_face.setdefault(face_id, []).append((record_id, evidence))

    return {
        face_id: claims[0][1]
        for face_id, claims in sorted(claims_by_face.items())
        if len(claims) == 1
    }


def _recover_finished_face_links_before_quarantine(
    rooms, floors, walls, *, candidate_map, unresolved, ambiguous,
):
    """Reuse existing finished-face owner resolution before commercial veto.

    The section exporter already uses Cursor's parent wall resolver. Recover
    only its exact source-ID mapping here, before the ordinary finish issuer
    irreversibly abstains. No polygon-edge fallback, source geometry changes,
    or restoration of a contested link; metric and material gates stay intact.
    """
    from collections import Counter
    from pb_cursor_raster_source_recognition_runtime import (
        _CursorParentWallInventory, _cursor_map_parent_bounding_wall_ids,
        cursor_recover_authenticated_parent_bounding_walls,
    )
    inventory = _CursorParentWallInventory(walls, unresolved, candidate_map)
    if inventory.walls_by_id is None:
        return rooms, floors
    room_counts = Counter(r.canonical_room_id for r in rooms.rooms)
    physical_counts = Counter(r.physical_room_id for r in rooms.rooms)
    face_counts = Counter(r.source_room_face_record_id for r in rooms.rooms)
    floor_counts = Counter(f.room_entity_id for f in floors.floors)
    floor_by_room = {f.room_entity_id: f for f in floors.floors}
    updated_rooms, updated_floors = {}, {}
    lineage = ("document_id", "revision_id", "source_sha256", "snapshot_id",
               "page_id", "viewport_id", "source_room_face_record_id")
    for room in rooms.rooms:
        rid = room.canonical_room_id
        floor = floor_by_room.get(rid)
        if (room.wall_relationships_complete or room.canonical_bounding_wall_ids
                or not room.geometry_complete or not room.bounding_wall_ids
                or not rid or not room.physical_room_id or not room.source_room_face_record_id
                or room_counts[rid] != 1 or physical_counts[room.physical_room_id] != 1
                or face_counts[room.source_room_face_record_id] != 1
                or floor_counts[rid] != 1 or floor is None or not floor.geometry_complete
                or floor.canonical_bounding_wall_ids
                or tuple(floor.bounding_wall_ids) != tuple(room.bounding_wall_ids)
                or floor.polygon_pdf_pts != room.polygon_pdf_pts
                or any(getattr(floor, k) != getattr(room, k) for k in lineage)):
            continue
        mapped = _cursor_map_parent_bounding_wall_ids(
            room.bounding_wall_ids, inventory.walls_by_id,
            inventory.candidate_map, unresolved,
        )
        if not mapped or set(mapped) & set(ambiguous):
            continue
        expected = dict(zip(room.bounding_wall_ids, mapped))
        if any(expected.get(raw) != canonical for raw, canonical in room.partial_boundary_wall_links):
            continue
        receipt = cursor_recover_authenticated_parent_bounding_walls(
            room, walls, candidate_to_canonical=candidate_map,
            unresolved_wall_candidate_ids=unresolved, _inventory=inventory,
        )
        if (not receipt.get("recovered")
                or receipt.get("wall_relationships_complete") is not True
                or receipt.get("floor_finish_boundary_wall_failure") is not None
                or tuple(receipt.get("canonical_bounding_wall_ids", ())) != mapped):
            continue
        updated_rooms[rid] = replace(room, canonical_bounding_wall_ids=mapped,
                                     wall_relationships_complete=True)
        updated_floors[rid] = replace(floor, canonical_bounding_wall_ids=mapped)
    if not updated_rooms:
        return rooms, floors
    return (
        replace(rooms, rooms=tuple(updated_rooms.get(r.canonical_room_id, r) for r in rooms.rooms)),
        replace(floors, floors=tuple(updated_floors.get(f.room_entity_id, f) for f in floors.floors)),
    )


def _collect_live_physical_net_wall_claim(
    pdf_path: Path | str,
    *,
    pages: Optional[Sequence[int]] = None,
    topology_pages: Optional[Sequence[int]] = None,
    room_area_support_pages: Optional[Sequence[int]] = None,
    surface_semantic_pages: Optional[Sequence[int]] = None,
    include_surface_finishes: bool = True,
    retain_section_runtime: bool = False,
    source_native_finish_text_shadow: bool = False,
    source_glyph_ledger_text_trust: bool = False,
    single_width_uniform_page_door_height_shadow: bool = False,
    layered_doorway_room_rings: bool = False,
    layered_sliding_leaf_closure: bool = False,
    layered_partition_witness: bool = False,
    layered_finished_face_gate: bool = False,
    layered_finished_face_statement_pages: Optional[Sequence[int]] = None,
    layered_dark_painted_wall_source: bool = False,
    layered_wall_end_stroke_closures: bool = False,
    layered_wall_mounted_symbol_exclusion: bool = False,
    layered_door_jamb_returns: bool = False,
    viewport_wall_identity_links: bool = False,
    cross_sheet_registered_only: bool = False,
    floor_grid_cell_veto_shadow: bool = False,
    automatic_doorway_room_recovery: bool = False,
    stage_checkpoint=None,
) -> LivePhysicalNetWallClaim:
    """Run the complete source-owned physical external wall chain for one PDF.

    ``pages`` is the decoded geometry/evidence universe. ``topology_pages``
    defaults to all selected pages and, when supplied, must be a non-empty subset
    whose linework may mint walls, openings, rooms and canonical objects.
    ``surface_semantic_pages`` is an optional independent source-only semantic
    scope for material/floor-finish/RCP binding. Those pages are never added to
    wall/opening topology or room-area support authority.

    ``source_native_finish_text_shadow`` is an explicit, default-False opt-in
    to the already-merged original-PDF source-byte -> ToUnicode -> symbol-GID
    chain and raw no-active-clip proof in the text-integrity authority. It
    only reaches the source producers; it grants no quantity, host or finish.
    The proof needs the optional fontTools dependency and abstains without it.
    """

    def mark_stage(name):
        if stage_checkpoint is not None:
            stage_checkpoint(name)

    if type(cross_sheet_registered_only) is not bool:
        raise ValueError("cross-sheet registered only must be an explicit boolean")
    if type(single_width_uniform_page_door_height_shadow) is not bool:
        raise ValueError("single width uniform page door height shadow must be an explicit boolean")
    if type(retain_section_runtime) is not bool:
        raise ValueError("section runtime retention requires explicit boolean")
    if type(include_surface_finishes) is not bool:
        raise ValueError("include_surface_finishes requires explicit boolean")
    if type(source_native_finish_text_shadow) is not bool:
        raise ValueError("native finish text shadow must be an explicit boolean")
    if type(source_glyph_ledger_text_trust) is not bool:
        raise ValueError("glyph ledger text trust must be an explicit boolean")
    if type(layered_doorway_room_rings) is not bool:
        raise ValueError("layered doorway room rings must be an explicit boolean")
    if type(layered_sliding_leaf_closure) is not bool:
        raise ValueError("layered sliding leaf closure must be an explicit boolean")
    if layered_sliding_leaf_closure and not layered_doorway_room_rings:
        raise ValueError("layered sliding leaf closure needs layered doorway room rings")
    if type(layered_partition_witness) is not bool:
        raise ValueError("layered partition witness must be an explicit boolean")
    if layered_partition_witness and not layered_sliding_leaf_closure:
        raise ValueError("layered partition witness needs layered sliding leaf closure")
    if type(layered_finished_face_gate) is not bool:
        raise ValueError("layered finished face gate must be an explicit boolean")
    if layered_finished_face_gate and not layered_doorway_room_rings:
        raise ValueError("layered finished face gate needs layered doorway room rings")
    if layered_finished_face_statement_pages is not None and not layered_finished_face_gate:
        raise ValueError("layered finished face statement pages need the finished face gate")
    if type(layered_dark_painted_wall_source) is not bool:
        raise ValueError("layered dark painted wall source must be an explicit boolean")
    if layered_dark_painted_wall_source and not (
        layered_doorway_room_rings and layered_finished_face_gate
    ):
        raise ValueError(
            "layered dark painted wall source needs layered doorway room rings"
            " and the finished face gate"
        )
    if type(layered_door_jamb_returns) is not bool:
        raise ValueError("layered_door_jamb_returns must be an explicit boolean")
    if layered_door_jamb_returns and not layered_dark_painted_wall_source:
        raise ValueError("layered_door_jamb_returns requires layered_dark_painted_wall_source")
    if type(layered_wall_mounted_symbol_exclusion) is not bool:
        raise ValueError("layered_wall_mounted_symbol_exclusion must be an explicit boolean")
    if layered_wall_mounted_symbol_exclusion and not layered_dark_painted_wall_source:
        raise ValueError("layered_wall_mounted_symbol_exclusion requires layered_dark_painted_wall_source")
    if type(layered_wall_end_stroke_closures) is not bool:
        raise ValueError("layered wall end stroke closures must be an explicit boolean")
    if type(viewport_wall_identity_links) is not bool:
        raise ValueError("viewport wall identity links must be an explicit boolean")
    if layered_wall_end_stroke_closures and not layered_dark_painted_wall_source:
        raise ValueError(
            "layered wall end stroke closures need layered dark painted wall source"
        )
    if type(automatic_doorway_room_recovery) is not bool:
        raise ValueError("automatic doorway recovery requires explicit boolean")
    if type(floor_grid_cell_veto_shadow) is not bool:
        raise ValueError("floor grid cell veto shadow must be an explicit boolean")
    native_text_kwargs = {
        **({"source_native_finish_text_shadow": True}
           if source_native_finish_text_shadow else {}),
        **({"source_glyph_ledger_text_trust": True}
           if source_glyph_ledger_text_trust else {}),
    }
    path = Path(pdf_path)
    payload = path.read_bytes()
    source_sha = hashlib.sha256(payload).hexdigest()
    document_id = f"live-source:{source_sha[:32]}"

    doc = fitz.open(stream=payload, filetype="pdf")
    try:
        page_count = int(doc.page_count)
        selected = _selected_page_indices(page_count, pages)
        if topology_pages is None:
            topology_selected = selected
        else:
            topology_selected = _selected_page_indices(
                page_count, topology_pages
            )
            if not set(topology_selected) <= set(selected):
                raise ValueError("topology_pages must be a subset of pages")
        if room_area_support_pages is None:
            room_area_support_selected: tuple[int, ...] = ()
        else:
            room_area_support_selected = _selected_page_indices(
                page_count,
                room_area_support_pages,
            )
        if surface_semantic_pages is None:
            surface_semantic_selected: tuple[int, ...] = ()
        else:
            surface_semantic_selected = _selected_page_indices(
                page_count,
                surface_semantic_pages,
            )
        decoded_selected = tuple(
            sorted(set(selected) | set(room_area_support_selected))
        )
        page_extents = {
            str(index + 1): (
                float(doc[index].rect.width),
                float(doc[index].rect.height),
            )
            for index in topology_selected
        }
    finally:
        doc.close()

    # Owner mandatory order: the actual canonical source-native tracer runs
    # before any independent physical/metric authority ingests the document.
    # Its stable wall/opening/room ids become the parent lineage receipt for
    # this claim. Candidate geometry cannot grant a quantity or customer row.
    canonical_source_traces = (
        trace_canonical_source_pages(
            path,
            topology_selected,
            expected_source_sha256=source_sha,
            include_preview_png=False,
        )
        if topology_selected
        else ()
    )
    if tuple(trace.page_index for trace in canonical_source_traces) != tuple(
        topology_selected
    ):
        raise ValueError("canonical source trace topology page mismatch")

    # Retain the historical performance checkpoint label; the attached
    # receipt now proves this stage is the canonical source trace.
    mark_stage("footprint_trace")
    selected_page_ids = tuple(str(index + 1) for index in selected)
    decoded_page_ids = tuple(str(index + 1) for index in decoded_selected)
    topology_page_ids = tuple(
        str(index + 1) for index in topology_selected
    )
    evidence_page_ids = tuple(
        page_id
        for page_id in selected_page_ids
        if page_id not in topology_page_ids
    )
    source = SourceVisibilityProducer(
        producer_method="live-physical-net-wall",
        producer_version=LIVE_PHYSICAL_NET_WALL_SOURCE_PRODUCER_VERSION,
        **native_text_kwargs,
    )
    from contextlib import nullcontext
    from pb_floor_grid_cell_veto_shadow import capture_floor_grid_evidence, bind_grid_source
    with (capture_floor_grid_evidence(payload, topology_selected)
          if floor_grid_cell_veto_shadow else nullcontext(None)) as captured_grid:
        with (bind_grid_source(payload) if floor_grid_cell_veto_shadow else nullcontext()):
            published = source.ingest_native_pdf_bytes(
                document_id=document_id,
                source_bytes=payload,
                source_locator="memory://live-physical-net-wall-source.pdf",
                page_ids=decoded_page_ids,
            )

    mark_stage("native_source_ingestion")
    try:
        wall_opening = compose_live_wall_opening_authority(
            source_visibility_producer=source,
            revision_id=published.revision.revision_id,
            page_ids=topology_page_ids,
            evidence_page_ids=evidence_page_ids,
            canonical_source_trace_models={
                str(trace.page_index + 1): trace.model
                for trace in canonical_source_traces
            },
            micro_gap_opening_opposition_shadow=True,
            **({"stage_checkpoint": stage_checkpoint} if stage_checkpoint is not None else {}),
        )
    except Exception as exc:
        from pb_live_wall_opening_authority_composition import (
            LiveWallOpeningScopeComplexityExceeded,
        )

        if not isinstance(exc, LiveWallOpeningScopeComplexityExceeded):
            raise
        reason = str(exc) or LIVE_PHYSICAL_NET_WALL_INTEGRATION_UNAVAILABLE
        publication = LiveExternalPhysicalNetWallPublication(
            revision_id=published.revision.revision_id,
            status=EvidenceResolutionStatus.ABSTAINED,
            reason_codes=(reason,),
            quantity_evidence=None,
            canonical_walls=(),
            external_wall_ids=(),
            gross_geometry_record_ids=(),
            whole_wall_role_record_ids=(),
            physical_void_record_ids=(),
            opening_universe_record_ids=(),
        )
        return LivePhysicalNetWallClaim(
            status=EvidenceResolutionStatus.ABSTAINED,
            reason_codes=(
                LIVE_PHYSICAL_NET_WALL_INTEGRATION_UNAVAILABLE,
                reason,
            ),
            quantity_m2=None,
            source_pages=(),
            canonical_walls=(),
            canonical_wall_status=EvidenceResolutionStatus.ABSTAINED,
            canonical_wall_reason_codes=(reason,),
            canonical_wall_source_pages=(),
            unresolved_wall_candidate_ids=(),
            canonical_openings=(),
            canonical_rooms=(),
            canonical_floors=(),
            canonical_floor_status=EvidenceResolutionStatus.ABSTAINED,
            canonical_floor_reason_codes=(reason,),
            canonical_floor_source_pages=(),
            canonical_room_status=EvidenceResolutionStatus.ABSTAINED,
            canonical_room_reason_codes=(reason,),
            canonical_room_source_pages=(),
            external_wall_ids=(),
            evidence_ids=(),
            quantity_id=None,
            confidence=0.0,
            publication=publication,
            canonical_source_traces=canonical_source_traces,
            correspondence_resolution_status="correspondence_not_attempted",
            surface_pipeline_diagnostics=MappingProxyType({}),
        )
    mark_stage("wall_opening_authority")
    canonical_wall_core = compose_live_canonical_walls(
        source_visibility_producer=source,
        wall_opening_composition=wall_opening,
    )
    mark_stage("canonical_wall_composition")
    canonical_rooms = compose_live_canonical_rooms(
        source_visibility_producer=source,
        wall_opening_composition=wall_opening,
        canonical_wall_ids_by_candidate=(
            canonical_wall_core.candidate_to_canonical_wall_id
        ),
        unresolved_wall_candidate_ids=(
            canonical_wall_core.unresolved_wall_candidate_ids
        ),
        **({"layered_doorway_room_rings": True}
           if layered_doorway_room_rings else {}),
        **({"layered_sliding_leaf_closure": True}
           if layered_sliding_leaf_closure else {}),
        **({"layered_partition_witness": True}
           if layered_partition_witness else {}),
        **({"layered_finished_face_gate": True}
           if layered_finished_face_gate else {}),
        **({"layered_dark_painted_wall_source": True}
           if layered_dark_painted_wall_source else {}),
        **({"layered_wall_end_stroke_closures": True}
           if layered_wall_end_stroke_closures else {}),
        **({"layered_wall_mounted_symbol_exclusion": True}
           if layered_wall_mounted_symbol_exclusion else {}),
        **({"layered_door_jamb_returns": True}
           if layered_door_jamb_returns else {}),
        **({"viewport_wall_identity_links": True}
           if viewport_wall_identity_links else {}),
        **({"automatic_doorway_room_recovery": True}
           if automatic_doorway_room_recovery else {}),
    )
    mark_stage("canonical_room_composition")
    floor_grid_withheld: tuple = ()
    if floor_grid_cell_veto_shadow:
        from pb_floor_grid_cell_veto_shadow import veto_floor_grid_cell_rooms
        canonical_rooms, floor_grid_withheld = veto_floor_grid_cell_rooms(canonical_rooms, payload, captured=captured_grid)
    mark_stage("floor_grid_veto")
    floor_grid_record_ids = frozenset(record["source_room_face_record_id"] for record in floor_grid_withheld)
    canonical_space_core = compose_live_canonical_spaces(canonical_rooms)
    canonical_floors = compose_live_canonical_floor_surfaces(
        canonical_rooms
    )

    mark_stage("canonical_space_floor_composition")
    room_area_quantity_evidence: list[QuantityEvidence] = []
    floor_finish_quantity_evidence: list[QuantityEvidence] = []
    floor_finish_scope_recoveries = ()
    floor_finish_scope_diagnostics = []
    ceiling_lining_quantity_evidence: list[QuantityEvidence] = []
    canonical_ceiling_objects: list[LiveCanonicalCeilingSurfaceObject] = []
    room_area_bridges = []
    finished_face_receipts: list[Any] = []
    finished_face_statements: Optional[tuple[Any, ...]] = None
    finished_face_statement_diagnostics: tuple[Any, ...] = ()
    physical_scale_failures_by_room: dict[str, tuple[str, ...]] = {}
    source_owned_floor_scale_receipts: list[LiveFloorScaleSourceReceipt] = []
    same_view_area = None
    cross_view_area = None
    dimension_geometry_receipts = []
    dimension_geometry_status = []
    if canonical_rooms.rooms:
        same_view_area = SameViewRoomAreaProducer.from_source(
            source=source,
            rooms=canonical_rooms,
        ).publish(
            # Distinct physical rooms can repeat a native label. Reuse the
            # existing one-to-one observation owner and dimension gates.
            repeated_label_source_ownership_shadow=True,
            canonical_source_traces=canonical_source_traces,
            **({"layered_ring_box_selection_shadow": True}
               if layered_doorway_room_rings or automatic_doorway_room_recovery else {}),
        )
        same_view_by_record = dict(
            same_view_area.evidence_by_source_room_face_record_id
        )

        cross_view_by_record = {}
        if room_area_support_selected:
            cross_view_area = CrossViewRoomAreaProducer.from_source(
                source=source,
                rooms=canonical_rooms,
            ).publish()
            if cross_view_area.records:
                cross_view_by_record = dict(
                    cross_view_area.evidence_by_source_room_face_record_id
                )

        same_view_area = _retain_reference_room_areas(same_view_area, cross_view_area)
        same_view_by_record = dict(same_view_area.evidence_by_source_room_face_record_id)
        evidence_by_record = _merge_documented_room_area_evidence(
            same_view_by_record=same_view_by_record,
            cross_view_by_record=cross_view_by_record,
        )

        scale_producer = PhysicalScaleProducer.from_source_visibility_producer(
            source
        )
        rooms_by_scope: dict[
            tuple[str, str, str], list[LiveCanonicalRoomObject]
        ] = {}
        for room in canonical_rooms.rooms:
            rooms_by_scope.setdefault(
                (
                    str(room.page_id),
                    str(room.snapshot_id),
                    str(room.decision_scope_id),
                ),
                [],
            ).append(room)

        for (page_id, snapshot_id, decision_scope_id), scope_rooms in sorted(
            rooms_by_scope.items()
        ):
            try:
                page_no = int(page_id)
            except (TypeError, ValueError):
                continue
            extent = page_extents.get(page_id)
            if extent is None:
                continue

            room_binding = canonical_rooms.room_face_authority_binding_for(
                scope_rooms[0]
            )
            if room_binding is None or any(
                canonical_rooms.room_face_authority_binding_for(room)
                is not room_binding
                for room in scope_rooms[1:]
            ):
                continue
            room_face_authority = room_binding.authority

            selector = SourceRoomFaceSelector(
                document_id=scope_rooms[0].document_id,
                revision_id=scope_rooms[0].revision_id,
                source_sha256=scope_rooms[0].source_sha256,
                snapshot_id=snapshot_id,
                page_id=page_id,
                decision_scope_id=decision_scope_id,
            )
            room_scope = room_face_authority.resolve_scope(selector)
            if (
                room_scope.status is not EvidenceResolutionStatus.CORROBORATED
                or not room_scope.records
            ):
                continue

            gated_record_ids: frozenset[str] = frozenset()
            finished_polygons: dict[str, tuple[tuple[float, float], ...]] = {}
            finished_metric_by_record = {}
            if layered_finished_face_gate or automatic_doorway_room_recovery:
                from pb_layered_wall_doorway_room_face_scope_shadow import (
                    RING_FINISHED_FACE_REQUIRED_PREFIX,
                )

                gated_record_ids = frozenset(
                    record.record_id for record in room_scope.records
                    if f"{RING_FINISHED_FACE_REQUIRED_PREFIX}{record.record_id}"
                    in room_scope.reason_codes
                )
            explicit_by_face_id = _uniquely_owned_explicit_area_by_source_face(
                source_face_records=room_scope.records,
                canonical_rooms=scope_rooms,
                evidence_by_source_record=(
                    {
                        record_id: evidence
                        for record_id, evidence in evidence_by_record.items()
                        if record_id not in gated_record_ids
                    } if gated_record_ids else evidence_by_record
                ),
            )

            containing_viewport = None
            if (
                room_binding.viewport_id is not None
                and room_binding.viewport_bbox is not None
            ):
                viewport_id = str(room_binding.viewport_id)
                viewport_bbox = tuple(
                    float(value) for value in room_binding.viewport_bbox
                )
                viewport_status = ViewportResolutionStatus.RESOLVED
                viewport_reason_codes = (
                    "producer_owned_room_face_viewport_scope",
                )
                scale_viewport_id = viewport_id
            else:
                containing_viewport = (
                    _unique_authenticated_containing_floor_plan_viewport(
                        source=source,
                        scope_rooms=scope_rooms,
                        page_id=page_id,
                        snapshot_id=snapshot_id,
                    )
                )
                if containing_viewport is not None:
                    viewport_id, viewport_bbox = containing_viewport
                    viewport_status = ViewportResolutionStatus.RESOLVED
                    viewport_reason_codes = (
                        "producer_owned_authenticated_floor_plan_viewport",
                    )
                    scale_viewport_id = viewport_id
                else:
                    viewport_id = stable_contract_id(
                        "room_area_page_scope",
                        {
                            "document_id": scope_rooms[0].document_id,
                            "page_id": page_id,
                            "decision_scope_id": decision_scope_id,
                        },
                        digest_chars=24,
                    )
                    viewport_bbox = (0.0, 0.0, extent[0], extent[1])
                    viewport_status = ViewportResolutionStatus.DERIVED
                    viewport_reason_codes = (
                        "producer_owned_full_page_room_area_scope",
                    )
                    viewport_view_type = DrawingViewType.FLOOR_PLAN.value
                    scale_viewport_id = None

            viewport = ViewportEvidence(
                viewport_id=viewport_id,
                document_id=scope_rooms[0].document_id,
                page_id=page_id,
                bbox=viewport_bbox,
                view_type=DrawingViewType.FLOOR_PLAN.value,
                status=viewport_status,
                evidence_ids=(),
                confidence=1.0,
                reason_codes=viewport_reason_codes,
            )
            context = ProviderContext(
                run_id=stable_contract_id(
                    "live_room_area_run",
                    {
                        "document_id": scope_rooms[0].document_id,
                        "revision_id": scope_rooms[0].revision_id,
                        "snapshot_id": snapshot_id,
                        "page_id": page_id,
                        "decision_scope_id": decision_scope_id,
                    },
                ),
                workspace_id="live-extractor",
                project_id="live-extractor",
                document_id=scope_rooms[0].document_id,
                source_sha256=scope_rooms[0].source_sha256,
                revision_id=scope_rooms[0].revision_id,
                current_revision_id=scope_rooms[0].revision_id,
                selected_pages=(page_no - 1,),
                owned_viewport_ids=(viewport_id,),
                evidence_snapshot_id=snapshot_id,
                owned_page_numbers=(page_no,),
                viewport_page_ownership=((viewport_id, page_no),),
            )
            document = DocumentEvidence(
                document_id=scope_rooms[0].document_id,
                source_sha256=scope_rooms[0].source_sha256,
                page_count=page_count,
                evidence_ids=(),
                producer="live-physical-net-wall",
                producer_version=LIVE_PHYSICAL_NET_WALL_SOURCE_PRODUCER_VERSION,
            )

            scale_calibration = None
            scale_bridge = None
            scale_bridge_reasons: tuple[str, ...] = ()
            scale_selector = PhysicalScaleSelector(
                document_id=scope_rooms[0].document_id,
                revision_id=scope_rooms[0].revision_id,
                source_sha256=scope_rooms[0].source_sha256,
                snapshot_id=snapshot_id,
                page_id=page_id,
                viewport_id=scale_viewport_id,
            )
            scale_result = scale_producer.publish_scope(scale_selector)
            selected_scale_selector = scale_selector

            # Page-wide room geometry may coexist with one authenticated
            # drawing viewport. PhysicalScaleAuthority correctly refuses a
            # page-wide calibration in that case. Bridge only through the
            # existing producer-owned floor-plan viewport universe when there
            # is exactly one corroborated viewport whose bbox fully contains
            # every room polygon in this exact room scope.
            if (
                scale_viewport_id is None
                and scale_result.reason_codes == (
                    PHYSICAL_SCALE_VIEWPORT_REQUIRED,
                )
            ):
                # The exact source, room polygon set, page and snapshot were
                # already checked for this room scope above. Reuse that
                # producer-owned result (including an explicit None) rather
                # than rebuilding the whole viewport/wall authority twice.
                if containing_viewport is not None:
                    resolved_viewport_id, resolved_viewport_bbox = (
                        containing_viewport
                    )
                    selected_scale_selector = PhysicalScaleSelector(
                        document_id=scope_rooms[0].document_id,
                        revision_id=scope_rooms[0].revision_id,
                        source_sha256=scope_rooms[0].source_sha256,
                        snapshot_id=snapshot_id,
                        page_id=page_id,
                        viewport_id=resolved_viewport_id,
                    )
                    scale_result = scale_producer.publish_scope(
                        selected_scale_selector
                    )
                    if (
                        scale_result.status
                        is EvidenceResolutionStatus.CORROBORATED
                    ):
                        viewport = ViewportEvidence(
                            viewport_id=resolved_viewport_id,
                            document_id=scope_rooms[0].document_id,
                            page_id=page_id,
                            bbox=resolved_viewport_bbox,
                            view_type=DrawingViewType.FLOOR_PLAN.value,
                            status=ViewportResolutionStatus.RESOLVED,
                            evidence_ids=(),
                            confidence=1.0,
                            reason_codes=(
                                "producer_owned_authenticated_floor_plan_viewport",
                            ),
                        )
                        context = ProviderContext(
                            run_id=stable_contract_id(
                                "live_room_area_run",
                                {
                                    "document_id": scope_rooms[0].document_id,
                                    "revision_id": scope_rooms[0].revision_id,
                                    "snapshot_id": snapshot_id,
                                    "page_id": page_id,
                                    "decision_scope_id": decision_scope_id,
                                    "viewport_id": resolved_viewport_id,
                                },
                            ),
                            workspace_id="live-extractor",
                            project_id="live-extractor",
                            document_id=scope_rooms[0].document_id,
                            source_sha256=scope_rooms[0].source_sha256,
                            revision_id=scope_rooms[0].revision_id,
                            current_revision_id=scope_rooms[0].revision_id,
                            selected_pages=(page_no - 1,),
                            owned_viewport_ids=(resolved_viewport_id,),
                            evidence_snapshot_id=snapshot_id,
                            owned_page_numbers=(page_no,),
                            viewport_page_ownership=(
                                (resolved_viewport_id, page_no),
                            ),
                        )

            if scale_result.reason_codes == (
                PHYSICAL_SCALE_VIEWPORT_UNAVAILABLE,
            ):
                page_scale_selector = PhysicalScaleSelector(
                    document_id=scope_rooms[0].document_id,
                    revision_id=scope_rooms[0].revision_id,
                    source_sha256=scope_rooms[0].source_sha256,
                    snapshot_id=snapshot_id,
                    page_id=page_id,
                    viewport_id=None,
                )
                scale_result = scale_producer.publish_scope(page_scale_selector)
                selected_scale_selector = page_scale_selector

            if scale_result.status is EvidenceResolutionStatus.CORROBORATED:
                scale_bridge = build_physical_scale_calibration(
                    physical_scale_authority=scale_producer.authority(),
                    selector=selected_scale_selector,
                    context=context,
                    viewport=viewport,
                    page_no=page_no,
                )
                scale_bridge_reasons = tuple(scale_bridge.reason_codes)
                if (
                    scale_bridge.status is EvidenceResolutionStatus.CORROBORATED
                    and scale_bridge.calibration is not None
                ):
                    scale_calibration = scale_bridge.calibration

            # Run the new receipt producer only where the existing scale and
            # room scope have already independently resolved. Keep original
            # source quantities intact until corrected consumers are proven.
            if (scale_calibration is not None
                    and selected_scale_selector.viewport_id is None
                    and decision_scope_id == f"wall-source:page-{page_id}"):
                try:
                    from pb_dimension_corrected_geometry_authority import issue_corrected_geometry
                    from pb_physical_wall_candidate_authority import PhysicalWallCandidateSelector
                    from pb_opening_universe_completeness_authority import OpeningUniverseSelector
                    scope = (scope_rooms[0].document_id, scope_rooms[0].revision_id,
                             scope_rooms[0].source_sha256, snapshot_id, page_id, decision_scope_id)
                    universe_authority = wall_opening.opening_universe_completeness_authorities.get(page_id)
                    if universe_authority is not None:
                        receipt = issue_corrected_geometry(
                            source, wall_opening.physical_wall_candidate_authority,
                            scale_producer.authority(), PhysicalWallCandidateSelector(*scope),
                            room_face_authority, wall_opening.opening_host_frame_authority,
                            opening_selectors=tuple(s for s in wall_opening.host_frame_selectors.values()
                                                    if s.page_id == page_id and s.decision_scope_id == decision_scope_id),
                            opening_universe_authority=universe_authority,
                            opening_universe_selector=OpeningUniverseSelector(*scope[:4],scope[5]),
                            physical_opening_authority=wall_opening.physical_opening_authority,
                        )
                        if receipt is not None:
                            dimension_geometry_receipts.append(receipt)
                        dimension_geometry_status.append((page_id, "issued" if receipt else "abstained"))
                    else:
                        dimension_geometry_status.append((page_id, "opening_universe_unavailable"))
                except Exception as exc:
                    dimension_geometry_status.append((page_id, "error:" + type(exc).__name__))

            if scale_calibration is None:
                # A documented figured area can resolve without physical
                # scale, so preserve this as an independent failure receipt.
                failure_reasons = (
                    scale_bridge_reasons
                    or tuple(scale_result.reason_codes)
                    or ("physical_scale_calibration_unavailable",)
                )
                for room in scope_rooms:
                    physical_id = str(room.physical_room_id or "").strip()
                    if not physical_id:
                        continue
                    prior = physical_scale_failures_by_room.get(physical_id)
                    if prior is not None and prior != failure_reasons:
                        physical_scale_failures_by_room[physical_id] = (
                            "physical_scale_conflicting_room_scope_receipts",
                        )
                    else:
                        physical_scale_failures_by_room[physical_id] = failure_reasons

            if gated_record_ids:
                if finished_face_statements is None:
                    finished_face_statements, finished_face_statement_diagnostics = _collect_finished_face_statements(
                        native_text_kwargs=native_text_kwargs,
                        payload=payload,
                        document_id=document_id,
                        published=published,
                        statement_pages=layered_finished_face_statement_pages,
                    )
                gated_records = tuple(
                    record for record in room_scope.records
                    if record.record_id in gated_record_ids
                )
                from pb_layered_wall_doorway_room_face_scope_shadow import (
                    ring_face_bounding_box,
                    unique_figured_box_mm_per_pt,
                )
                from pb_cross_view_room_area_authority import _trusted_native_dimensions_for_page

                figured_dimensions = _trusted_native_dimensions_for_page(
                    source,
                    revision_id=str(scope_rooms[0].revision_id),
                    page_id=str(page_id),
                    candidate_lines=(),
                    view_type=DrawingViewType.FLOOR_PLAN.value,
                )
                classify_mm_per_pt = _finished_face_mm_per_pt(scale_calibration)
                if classify_mm_per_pt is None:
                    for record in gated_records:
                        classify_mm_per_pt = unique_figured_box_mm_per_pt(
                            ring_face_bounding_box(record), figured_dimensions,
                            face_polygon=record.polygon_pdf_pts,
                        )
                        if classify_mm_per_pt is not None:
                            break
                receipts = _finished_face_receipts(
                    records=gated_records,
                    payload=payload,
                    page_no=page_no,
                    statements=finished_face_statements,
                    scale_calibration=scale_calibration,
                    room_is_wet_area=False,
                    mm_per_pt=classify_mm_per_pt,
                )
                finished_face_receipts.extend(receipts)
                from pb_layered_wall_face_identity_shadow import (
                    VERDICT_RESOLVED,
                    apply_lined_finished_face_polygon,
                )

                scale_mm_per_pt = classify_mm_per_pt
                for record, receipt in zip(
                    sorted(gated_records, key=lambda item: item.record_id), receipts,
                ):
                    if receipt.verdict != VERDICT_RESOLVED:
                        continue
                    apply_mm_per_pt = unique_figured_box_mm_per_pt(
                        ring_face_bounding_box(record), figured_dimensions,
                        face_polygon=record.polygon_pdf_pts,
                    )
                    if apply_mm_per_pt is None:
                        apply_mm_per_pt = scale_mm_per_pt
                    if apply_mm_per_pt is None:
                        continue
                    polygon = apply_lined_finished_face_polygon(
                        record.polygon_pdf_pts, receipt.lined_edge_offsets_mm, apply_mm_per_pt,
                    )
                    if polygon is not None:
                        finished_polygons[record.record_id] = polygon
                if finished_polygons:
                    recovered = SameViewRoomAreaProducer.from_source(
                        source=source, rooms=canonical_rooms,
                    ).publish(
                        layered_ring_box_selection_shadow=True,
                        repeated_label_source_ownership_shadow=True,
                        canonical_source_traces=canonical_source_traces,
                        finished_face_polygons_by_source_record_id=finished_polygons,
                    )
                    recovered = _retain_reference_room_areas(recovered, cross_view_area)
                    finished_metric_by_record = dict(recovered.evidence_by_source_room_face_record_id)
                    same_view_by_record.update(finished_metric_by_record)
                    same_view_area = recovered
                    evidence_by_record = _merge_documented_room_area_evidence(
                        same_view_by_record=same_view_by_record,
                        cross_view_by_record=cross_view_by_record,
                    )
                    gated_record_ids = gated_record_ids - frozenset(finished_polygons)
                    explicit_by_face_id = _uniquely_owned_explicit_area_by_source_face(
                        source_face_records=room_scope.records,
                        canonical_rooms=scope_rooms,
                        evidence_by_source_record=(
                            {
                                record_id: evidence
                                for record_id, evidence in evidence_by_record.items()
                                if record_id not in gated_record_ids
                            } if gated_record_ids else evidence_by_record
                        ),
                    )

            # Require the exact recovered finished-polygon metric, not merely
            # a resolved geometric lining receipt. An ordinary cross-view box
            # may still win the historical merge; it cannot unlock this gate.
            established_finished_face_ids = tuple(
                record.face_id for record in room_scope.records
                if record.record_id in finished_polygons
                and record.record_id in finished_metric_by_record
                and explicit_by_face_id.get(record.face_id) is finished_metric_by_record[record.record_id]
                and finished_metric_by_record[record.record_id].metadata.get("face_polygon_area") is True
            )

            if not explicit_by_face_id and scale_calibration is None:
                continue

            floor_grid_faces = tuple(
                record.face_id for record in room_scope.records
                if record.record_id in floor_grid_record_ids)
            bridge = build_source_room_area_bridge(
                **({"withheld_room_refs": floor_grid_faces} if floor_grid_faces else {}),
                room_face_authority=room_face_authority,
                selector=selector,
                context=context,
                document=document,
                viewport=viewport,
                page_no=page_no,
                scale_calibration=scale_calibration,
                explicit_area_evidence_by_room_id=(
                    explicit_by_face_id if explicit_by_face_id else None
                ),
                **({"established_finished_face_ids": established_finished_face_ids}
                   if established_finished_face_ids else {}),
            )
            room_area_bridges.append(bridge)
            canonical_floors = enrich_live_canonical_floor_metric_areas(
                canonical_floors,
                bridge,
            )
            # Retain the original scale producer lookup once per scope.
            # Match exact floor owners and quantity IDs, never nearby ink.
            if scale_bridge is not None and scale_calibration is not None:
                scope_face_ids = {record.record_id for record in room_scope.records}
                original_scale_authority = scale_producer.authority()
                quantities_by_id = {}
                duplicate_ids = set()
                for source_quantity in bridge.quantities:
                    qid = source_quantity.quantity_id
                    if qid in quantities_by_id:
                        duplicate_ids.add(qid)
                    quantities_by_id[qid] = source_quantity
                for floor in canonical_floors.floors:
                    if floor.source_room_face_record_id not in scope_face_ids:
                        continue
                    qid = floor.metric_area_quantity_id
                    source_quantity = quantities_by_id.get(qid)
                    if source_quantity is None or qid in duplicate_ids:
                        continue
                    receipt = source_owned_floor_scale_receipt(
                        floor=floor, quantity=source_quantity, bridge=scale_bridge,
                        scale_authority=original_scale_authority,
                    )
                    if receipt is not None:
                        source_owned_floor_scale_receipts.append(receipt)
            room_area_quantity_evidence.extend(bridge.quantities)

    # Surface finish semantics may live on schedules/RCP/support sheets that
    # are intentionally excluded from the expensive geometry claim. Decode one
    # independent semantic snapshot only after documented room-area authority
    # exists, and share it across floor-finish and ceiling semantic consumers.
    has_documented_surface_area = bool(
        (same_view_area is not None and same_view_area.records)
        or (cross_view_area is not None and cross_view_area.records)
        or room_area_bridges
    )
    if active_workers() is not None:
        active_workers().rooms_measured(tuple(room_area_quantity_evidence))
    mark_stage("room_area_authority")
    surface_semantic_source = source

    def release_surface_working_data(*producers):
        import gc
        for producer in dict.fromkeys(producers):
            producer.release_transient_geometry_caches()
        gc.collect()

    # The full-page path also enters surface processing with W4 and room
    # caches resident. Release reconstructible data before either path.
    if has_documented_surface_area:
        release_surface_working_data(source)
        mark_stage("surface_geometry_cache_release")
    if has_documented_surface_area and surface_semantic_selected:
        surface_semantic_page_ids = tuple(
            str(index + 1) for index in surface_semantic_selected
        )
        if not set(surface_semantic_page_ids).issubset(set(decoded_page_ids)):
            # Keep authenticated source records, but release reconstructible
            # geometry before the independent semantic snapshot raises peak RAM.
            surface_semantic_source = SourceVisibilityProducer(
                producer_method="live-surface-semantic",
                producer_version=LIVE_PHYSICAL_NET_WALL_SOURCE_PRODUCER_VERSION,
                **native_text_kwargs,
            )
            semantic_published = surface_semantic_source.ingest_native_pdf_bytes(
                document_id=document_id,
                source_bytes=payload,
                source_locator="memory://live-surface-semantic-source.pdf",
                page_ids=tuple(sorted(set(decoded_page_ids) | set(surface_semantic_page_ids), key=int)),
            )
            if (
                semantic_published.revision.document_id
                != published.revision.document_id
                or semantic_published.revision.revision_id
                != published.revision.revision_id
                or semantic_published.revision.source_sha256
                != published.revision.source_sha256
            ):
                raise ValueError(
                    "surface semantic source revision does not match geometry source"
                )
            mark_stage("surface_semantic_ingestion")

    # Floor-finish authority is a downstream consumer of already-authenticated
    # documented room areas. It must not remeasure or infer a finish.
    correspondence_status = "correspondence_not_attempted"
    correspondence_records = ()
    floor_finishes = None
    ceiling_finishes = None
    # The ordinary floor and RCP producers consume the same default original
    # material publication. Share it only when both consumers are eligible.
    finish_material_session = None
    if (include_surface_finishes and room_area_bridges and
            ((same_view_area is not None and same_view_area.records)
             or (cross_view_area is not None and cross_view_area.records))):
        from pb_section_material_session import SectionMaterialSession
        finish_material_session = SectionMaterialSession()


    support_pids = tuple(
        str(index + 1) for index in room_area_support_selected
    ) if room_area_support_selected else (
        tuple(str(index + 1) for index in surface_semantic_selected)
        if surface_semantic_selected else None
    )

    if (
        (same_view_area is not None and same_view_area.records)
        or (cross_view_area is not None and cross_view_area.records)
    ):
        if cross_view_area is not None and cross_view_area.records:
            try:
                from pb_source_cross_view_floor_correspondence_shadow import (
                    resolve_cross_sheet_floor_correspondence_for_claim,
                    enrich_cross_sheet_floor_with_documented_area,
                )
                correspondence_records = resolve_cross_sheet_floor_correspondence_for_claim(
                    source=surface_semantic_source,
                    cross_view_area=cross_view_area,
                    canonical_floors=canonical_floors,
                    **({"registered_only": True} if cross_sheet_registered_only else {}),
                )
                if correspondence_records:
                    correspondence_status = "correspondence_resolved"
                    canonical_floors = enrich_cross_sheet_floor_with_documented_area(
                        floors=canonical_floors,
                        room_areas=cross_view_area,
                        correspondence_records=correspondence_records,
                    )
                else:
                    correspondence_status = "correspondence_empty"
            except Exception:
                correspondence_records = ()
                correspondence_status = "correspondence_exception"

        floor_kwargs = {
            "source": surface_semantic_source,
            "room_areas": cross_view_area,
            "same_view_room_areas": same_view_area,
            "floors": canonical_floors,
            "correspondence_records": correspondence_records,
        }
        if cross_sheet_registered_only:
            floor_kwargs["require_registered_cross_sheet"] = True
        if support_pids:
            import inspect
            sig = inspect.signature(CrossViewFloorFinishProducer.from_source)
            if "page_ids" in sig.parameters or any(p.kind == inspect.Parameter.VAR_KEYWORD for p in sig.parameters.values()):
                floor_kwargs["page_ids"] = support_pids
        mark_stage("surface_floor_correspondence")
        if include_surface_finishes:
            floor_producer = CrossViewFloorFinishProducer.from_source(**floor_kwargs)
            import inspect
            floor_finishes = floor_producer.publish(**(
                {"material_session": finish_material_session}
                if finish_material_session is not None
                and "material_session" in inspect.signature(floor_producer.publish).parameters
                else {}))
            del floor_producer
            canonical_floors = enrich_live_canonical_floor_finishes(
                canonical_floors,
                floor_finishes,
            )
            floor_finish_quantity_evidence.extend(floor_finishes.quantities)
            if correspondence_records and cross_view_area is not None:
                from pb_registered_floor_finish_scope import recover_registered_floor_finish_scopes
                floor_finish_scope_recoveries = recover_registered_floor_finish_scopes(
                    source=source,rooms=canonical_rooms,floors=canonical_floors,
                    room_areas=cross_view_area,correspondences=correspondence_records,
                    quantities=floor_finishes.quantities,diagnostics=floor_finish_scope_diagnostics)
                if floor_finish_scope_recoveries:
                    superseded={scope.original_quantity_id for scope in floor_finish_scope_recoveries}
                    floor_finish_quantity_evidence=[
                        q for q in floor_finish_quantity_evidence if q.quantity_id not in superseded]
                    floor_finish_quantity_evidence.extend(
                        q for scope in floor_finish_scope_recoveries
                        for q in scope.claim.floor_finish_quantity_evidence)
                try:
                    from collections.abc import Mapping
                    from pb_cursor_raster_source_recognition_runtime import (
                        cursor_open_plan_section_consume_from_claim,
                        cursor_open_plan_section_handoffs_from_carrier,
                    )
                except ImportError:
                    cursor_open_plan_section_consume_from_claim = None
                if cursor_open_plan_section_consume_from_claim is not None:
                    for row in cursor_open_plan_section_handoffs_from_carrier(
                        canonical_floors
                    ):
                        if not isinstance(row, Mapping):
                            continue
                        consumed = cursor_open_plan_section_consume_from_claim(
                            canonical_floors,
                            canonical_floor_id=row.get("canonical_floor_id"),
                            proposed_room_label=row.get("proposed_room_label"),
                            corroborated_figured_area_m2=row.get(
                                "area_record_normalized_m2"
                            ),
                        )
                        if consumed.get("commercial_publishable") or consumed.get(
                            "measurement_authorized"
                        ):
                            continue

    if include_surface_finishes and has_documented_surface_area:
        mark_stage("surface_floor_finishes")
        release_surface_working_data(source, surface_semantic_source)
        mark_stage("surface_floor_cache_release")

    if include_surface_finishes and room_area_bridges:
        ceiling_producer = CrossViewCeilingFinishProducer.from_source(
            source=surface_semantic_source,
            rooms=canonical_rooms,
        )
        import inspect
        ceiling_finishes = ceiling_producer.publish(**(
            {"material_session": finish_material_session}
            if finish_material_session is not None
            and "material_session" in inspect.signature(ceiling_producer.publish).parameters
            else {}))
        del ceiling_producer
        if finish_material_session is not None:
            finish_material_session.clear()
        if ceiling_finishes.records:
            ceiling_quantities = publish_cross_view_ceiling_quantities(
                rooms=canonical_rooms,
                room_area_bridges=tuple(room_area_bridges),
                finishes=ceiling_finishes,
            )
            canonical_ceiling_objects.extend(
                ceiling_quantities.canonical_ceilings
            )
            ceiling_lining_quantity_evidence.extend(
                ceiling_quantities.quantities
            )

    if include_surface_finishes and floor_finish_scope_recoveries:
        from pb_registered_floor_finish_scope import recover_registered_scope_ceilings
        recovered_ceilings,recovered_ceiling_quantities=recover_registered_scope_ceilings(
            scopes=floor_finish_scope_recoveries,source=source,
            existing_ceilings=canonical_ceiling_objects,
            existing_quantities=ceiling_lining_quantity_evidence,
            diagnostics=floor_finish_scope_diagnostics)
        canonical_ceiling_objects.extend(recovered_ceilings)
        ceiling_lining_quantity_evidence.extend(recovered_ceiling_quantities)

    if include_surface_finishes and cross_view_area is not None and canonical_rooms.rooms:
        from pb_registered_floor_finish_scope import recover_registered_room_ceilings
        room_ceilings, room_ceiling_quantities = recover_registered_room_ceilings(
            rooms=canonical_rooms,
            floors=canonical_floors,
            room_areas=cross_view_area,
            source=source,
            existing_ceilings=canonical_ceiling_objects,
            existing_quantities=ceiling_lining_quantity_evidence,
            diagnostics=floor_finish_scope_diagnostics,
        )
        canonical_ceiling_objects.extend(room_ceilings)
        ceiling_lining_quantity_evidence.extend(room_ceiling_quantities)

    # Native PDF green cross-hatching is original source evidence, not a wall.
    # Apply only to independently resolved physical floor rings. The ordinary
    # finish becomes ABSTAINED before any customer projector can reissue it.
    # Special finishes require independent original source/schedule authority.
    green_hatch_witnesses = ()
    if (include_surface_finishes and canonical_floors.floors and
            (floor_finish_quantity_evidence or ceiling_lining_quantity_evidence)):
        from pb_source_green_hatch_room_exclusion import (
            collect_native_green_hatch_exclusions,
            quarantine_ordinary_hatched_floor_quantities,
        )
        green_hatch_witnesses = collect_native_green_hatch_exclusions(
            payload, canonical_floors.floors,
        )
        floor_finish_quantity_evidence = list(
            quarantine_ordinary_hatched_floor_quantities(
                tuple(floor_finish_quantity_evidence), green_hatch_witnesses,
            )
        )
        if ceiling_lining_quantity_evidence and canonical_ceiling_objects and green_hatch_witnesses:
            from pb_source_green_hatch_room_exclusion import (
                quarantine_ordinary_hatched_ceiling_quantities,
            )
            ceiling_lining_quantity_evidence = list(
                quarantine_ordinary_hatched_ceiling_quantities(
                    tuple(ceiling_lining_quantity_evidence),
                    tuple(canonical_ceiling_objects), canonical_floors.floors,
                    green_hatch_witnesses,
                )
            )

    from pb_dimension_corrected_quantity_recalculation import recalculate_receipt_rooms
    dimension_room_metric_reviews = []
    for receipt in dimension_geometry_receipts:
        try:
            dimension_room_metric_reviews.append({
                "receipt_id": receipt.record_id,
                "room_metrics": recalculate_receipt_rooms(receipt),
                "commercial_projection_allowed": False,
            })
        except (ValueError, TypeError) as exc:
            dimension_geometry_status.append((receipt.scope[4], "metric_error:" + type(exc).__name__))
    surface_pipeline_diagnostics = {
        "dimension_corrected_room_metric_reviews": tuple(dimension_room_metric_reviews),
        "dimension_corrected_geometry_receipt_status": tuple(dimension_geometry_status),
        "dimension_corrected_geometry_receipt_ids": tuple(r.record_id for r in dimension_geometry_receipts),
        **({"floor_grid_cell_veto": floor_grid_withheld} if floor_grid_cell_veto_shadow else {}),
        "source_green_hatched_physical_rooms_count": len(green_hatch_witnesses),
        "ordinary_hatched_ceiling_excluded_quantity_ids": tuple(
            q.quantity_id for q in ceiling_lining_quantity_evidence
            if q.abstained and
            "source_green_hatched_physical_room_ordinary_ceiling_excluded"
            in q.blocking_reasons
        ),
        "ordinary_hatched_floor_excluded_quantity_ids": tuple(
            q.quantity_id for q in floor_finish_quantity_evidence
            if q.abstained and
            "source_green_hatched_physical_room_ordinary_finish_excluded"
            in q.blocking_reasons
        ),
        "same_view_area_records_count": (
            len(same_view_area.records)
            if same_view_area is not None and same_view_area.records
            else 0
        ),
        "cross_view_area_records_count": (
            len(cross_view_area.records)
            if cross_view_area is not None and cross_view_area.records
            else 0
        ),
        "room_area_bridges_count": len(room_area_bridges),
        "correspondence_status": correspondence_status,
        "correspondence_records_count": len(correspondence_records),
        "registered_floor_finish_scope_diagnostics": tuple(floor_finish_scope_diagnostics),
        "recovered_registered_floor_finish_scopes": tuple({
            "previous_floor_id":scope.old_floor_id,
            "source_floor_id":scope.correspondence.canonical_floor_id,
            "source_boundary_receipt":scope.correspondence.record_id,
            "plain_floor_trace_requires_independent_reissue":True,
        } for scope in floor_finish_scope_recoveries),
        "floor_finish_records_count": (
            len(getattr(floor_finishes, "records", ()))
            if floor_finishes is not None
            else 0
        ),
        "ceiling_finish_records_count": (
            len(getattr(ceiling_finishes, "records", ()))
            if ceiling_finishes is not None
            else 0
        ),
        "ceiling_firm_quantities_count": (
            sum(
                1
                for q in ceiling_lining_quantity_evidence
                if not q.abstained and str(q.status).lower() in ("firm", "corroborated")
            )
        ),
        "ceiling_abstain_quantities_count": (
            sum(1 for q in ceiling_lining_quantity_evidence if q.abstained)
        ),
    }

    if include_surface_finishes and has_documented_surface_area:
        mark_stage("surface_ceiling_finishes")
        release_surface_working_data(source, surface_semantic_source)
        mark_stage("surface_ceiling_cache_release")

    physical_void = compose_live_physical_opening_voids(
        single_width_uniform_page_door_height_shadow=single_width_uniform_page_door_height_shadow,
        source_visibility_producer=source,
        wall_opening_composition=wall_opening,
    )
    mark_stage("opening_void_authority")
    # Original measured frame/physical axes only. Area-only figured products
    # are not inverted to invent widths or heights. Remains independent of
    # the signed m² opening-area family and customer permission.
    opening_dimension_quantity_evidence = (
        physical_void.physical_opening_dimension_quantities
    )
    opening_count_quantity_evidence = (
        publish_live_authenticated_opening_count_quantities(
            source_visibility_producer=source,
            wall_opening_composition=wall_opening,
        )
    )
    mark_stage("opening_count_authority")
    gross = compose_live_gross_wall_geometry(
        source_visibility_producer=source,
        wall_opening_composition=wall_opening,
        physical_void_composition=physical_void,
    )
    mark_stage("gross_wall_authority")
    roles = compose_live_whole_wall_roles(
        gross_wall_composition=gross,
    )
    mark_stage("surface_authority")
    publication = compose_live_external_physical_net_wall_publication(
        wall_opening_composition=wall_opening,
        physical_void_composition=physical_void,
        gross_wall_composition=gross,
        whole_wall_role_composition=roles,
        **({"retain_finish_geometry":True} if retain_section_runtime and include_surface_finishes else {}),
    )
    mixed_wall_finish_batches=()
    if retain_section_runtime and include_surface_finishes:
        try:
            from pb_live_registered_wall_finish_composition import collect_live_registered_wall_finish_batches
            mixed_wall_finish_batches, finish_diagnostics = collect_live_registered_wall_finish_batches(
                source=source,gross=gross,publication=publication)
            surface_pipeline_diagnostics["registered_wall_finish_diagnostics"]=finish_diagnostics
            surface_pipeline_diagnostics["registered_wall_finish_batch_count"]=len(mixed_wall_finish_batches)
        except Exception as exc:
            surface_pipeline_diagnostics["registered_wall_finish_diagnostics"]=(
                "registered_wall_finish_composition_failed:"+type(exc).__name__,)
        mark_stage("registered_wall_finish_sections")
    # Owner 2100 mm estimate needs EXTERNAL whole-wall identity, which exists
    # only after roles. Figured two-axis areas are unchanged.
    physical_void = apply_live_external_door_height_estimates(
        composition=physical_void,
        whole_wall_role_composition=roles,
    )
    from pb_live_external_glazing_review import apply_live_external_glazing_review
    physical_void = apply_live_external_glazing_review(physical_void, roles)
    opening_quantity_evidence = publish_live_opening_area_quantities(
        physical_void
    )

    floor_finish_boundary_owner_conflicts = ambiguous_canonical_wall_owner_ids((
        canonical_wall_core.walls, publication.canonical_walls,
    ))
    canonical_walls_by_id = {
        wall.canonical_wall_id: wall for wall in canonical_wall_core.walls
    }
    for wall in publication.canonical_walls:
        canonical_walls_by_id[wall.canonical_wall_id] = wall
    canonical_walls = tuple(
        canonical_walls_by_id[wall_id]
        for wall_id in sorted(canonical_walls_by_id)
    )
    from pb_dimension_corrected_quantity_recalculation import corrected_room_wall_faces
    corrected_wall_face_reviews = []
    for receipt in dimension_geometry_receipts:
        try:
            corrected_wall_face_reviews.extend(corrected_room_wall_faces(receipt, canonical_walls))
        except (TypeError, ValueError) as exc:
            dimension_geometry_status.append((receipt.scope[4], "wall_metric_error:" + type(exc).__name__))
    surface_pipeline_diagnostics["dimension_corrected_wall_face_reviews"] = tuple(corrected_wall_face_reviews)
    surface_pipeline_diagnostics["dimension_corrected_geometry_receipt_status"] = tuple(dimension_geometry_status)
    # Restore existing exact finished-face links before the original floor
    # finish guard, not only when the later section exporter is entered.
    canonical_rooms, canonical_floors = _recover_finished_face_links_before_quarantine(
        canonical_rooms, canonical_floors, canonical_walls,
        candidate_map=canonical_wall_core.candidate_to_canonical_wall_id,
        unresolved=canonical_wall_core.unresolved_wall_candidate_ids,
        ambiguous=floor_finish_boundary_owner_conflicts,
    )
    if floor_finish_scope_recoveries:
        from pb_registered_floor_finish_scope import quarantine_registered_floor_finish_boundaries
        final_floor_finish_quantities = quarantine_registered_floor_finish_boundaries(
            floor_finish_quantity_evidence, floors=canonical_floors.floors,
            rooms=canonical_rooms.rooms, walls=canonical_walls,
            scopes=floor_finish_scope_recoveries,
            ambiguous_wall_ids=floor_finish_boundary_owner_conflicts)
    else:
        final_floor_finish_quantities = quarantine_unverified_floor_finish_boundaries(
            floor_finish_quantity_evidence,
            floors=canonical_floors.floors,
            rooms=canonical_rooms.rooms,
            walls_by_id=canonical_walls_by_id,
            ambiguous_wall_ids=ambiguous_canonical_wall_owner_ids((
                canonical_wall_core.walls,
                publication.canonical_walls,
            )),
        )
    surface_pipeline_diagnostics.update({
        "floor_finish_firm_quantities_count": sum(
            1 for q in final_floor_finish_quantities
            if not q.abstained and str(q.status).lower() in ("firm", "corroborated")
        ),
        "floor_finish_abstain_quantities_count": sum(
            1 for q in final_floor_finish_quantities if q.abstained
        ),
    })

    evidence = publication.quantity_evidence
    if (
        publication.status is EvidenceResolutionStatus.CORROBORATED
        and evidence is not None
        and evidence.value is not None
        and not evidence.abstained
        and evidence.status == "corroborated"
    ):
        source_pages = tuple(
            sorted(
                {
                    int(gross.gross_selectors[wall_id].page_id)
                    for wall_id in publication.external_wall_ids
                    if wall_id in gross.gross_selectors
                    and str(gross.gross_selectors[wall_id].page_id).isdigit()
                }
            )
        )
        return LivePhysicalNetWallClaim(
            status=EvidenceResolutionStatus.CORROBORATED,
            reason_codes=(
                LIVE_PHYSICAL_NET_WALL_INTEGRATION_RESOLVED,
                *publication.reason_codes,
                *(("correspondence_exception",) if correspondence_status == "correspondence_exception" else ()),
            ),
            quantity_m2=float(evidence.value),
            source_pages=source_pages,
            canonical_walls=canonical_walls,
            canonical_wall_status=canonical_wall_core.status,
            canonical_wall_reason_codes=canonical_wall_core.reason_codes,
            canonical_wall_source_pages=canonical_wall_core.source_pages,
            unresolved_wall_candidate_ids=(
                canonical_wall_core.unresolved_wall_candidate_ids
            ),
            canonical_openings=physical_void.canonical_openings,
            canonical_rooms=canonical_rooms.rooms,
            canonical_floors=canonical_floors.floors,
            canonical_floor_status=canonical_floors.status,
            canonical_floor_reason_codes=canonical_floors.reason_codes,
            canonical_floor_source_pages=canonical_floors.source_pages,
            canonical_room_status=canonical_rooms.status,
            canonical_room_reason_codes=canonical_rooms.reason_codes,
            canonical_room_source_pages=canonical_rooms.source_pages,
            external_wall_ids=publication.external_wall_ids,
            evidence_ids=tuple(evidence.evidence_ids),
            quantity_id=evidence.quantity_id,
            confidence=float(evidence.confidence),
            publication=publication,
            canonical_source_traces=canonical_source_traces,
            canonical_spaces=canonical_space_core.spaces,
            canonical_ceilings=tuple(canonical_ceiling_objects),
            canonical_space_status=canonical_space_core.status,
            canonical_space_reason_codes=canonical_space_core.reason_codes,
            opening_quantity_evidence=opening_quantity_evidence,
            opening_count_quantity_evidence=opening_count_quantity_evidence,
            opening_dimension_quantity_evidence=opening_dimension_quantity_evidence,
            room_area_quantity_evidence=tuple(room_area_quantity_evidence),
            floor_finish_quantity_evidence=final_floor_finish_quantities,
            floor_finish_boundary_owner_conflicts=floor_finish_boundary_owner_conflicts,
            floor_finish_scope_recoveries=floor_finish_scope_recoveries,
            section_source_runtime=surface_semantic_source if retain_section_runtime else None,
            section_geometry_source_runtime=source if retain_section_runtime else None,
            mixed_wall_finish_batches=mixed_wall_finish_batches,
            section_metric_runtime=(tuple(x for x in (same_view_area, cross_view_area) if x is not None) if retain_section_runtime else ()),
            ceiling_lining_quantity_evidence=tuple(
                ceiling_lining_quantity_evidence
            ),
            same_view_room_area_first_failure_codes=(
                same_view_area.unresolved_first_failure_codes
                if same_view_area is not None else ()
            ),
            cross_view_room_area_first_failure_codes=(
                cross_view_area.unresolved_first_failure_codes
                if cross_view_area is not None else ()
            ),
            physical_scale_first_failure_codes=tuple(sorted(
                physical_scale_failures_by_room.items()
            )),
            source_owned_floor_scale_receipts=tuple(source_owned_floor_scale_receipts),
            layered_finished_face_receipts=tuple(finished_face_receipts),
            layered_finished_face_statement_diagnostics=finished_face_statement_diagnostics,
            correspondence_resolution_status=correspondence_status,
            dimension_corrected_geometry_receipts=tuple(dimension_geometry_receipts),
            surface_pipeline_diagnostics=MappingProxyType(surface_pipeline_diagnostics),
        )

    mark_stage("physical_publication")
    return LivePhysicalNetWallClaim(
        status=publication.status,
        reason_codes=(
            LIVE_PHYSICAL_NET_WALL_INTEGRATION_UNAVAILABLE,
            *publication.reason_codes,
            *(("correspondence_exception",) if correspondence_status == "correspondence_exception" else ()),
        ),
        quantity_m2=None,
        source_pages=(),
        canonical_walls=canonical_walls,
        canonical_wall_status=canonical_wall_core.status,
        canonical_wall_reason_codes=canonical_wall_core.reason_codes,
        canonical_wall_source_pages=canonical_wall_core.source_pages,
        unresolved_wall_candidate_ids=(
            canonical_wall_core.unresolved_wall_candidate_ids
        ),
        canonical_openings=physical_void.canonical_openings,
        canonical_rooms=canonical_rooms.rooms,
        canonical_floors=canonical_floors.floors,
        canonical_floor_status=canonical_floors.status,
        canonical_floor_reason_codes=canonical_floors.reason_codes,
        canonical_floor_source_pages=canonical_floors.source_pages,
        canonical_room_status=canonical_rooms.status,
        canonical_room_reason_codes=canonical_rooms.reason_codes,
        canonical_room_source_pages=canonical_rooms.source_pages,
        external_wall_ids=(),
        evidence_ids=(),
        quantity_id=None,
        confidence=0.0,
        publication=publication,
        canonical_source_traces=canonical_source_traces,
        canonical_spaces=canonical_space_core.spaces,
        canonical_ceilings=tuple(canonical_ceiling_objects),
        canonical_space_status=canonical_space_core.status,
        canonical_space_reason_codes=canonical_space_core.reason_codes,
        opening_quantity_evidence=opening_quantity_evidence,
        opening_count_quantity_evidence=opening_count_quantity_evidence,
        opening_dimension_quantity_evidence=opening_dimension_quantity_evidence,
        room_area_quantity_evidence=tuple(room_area_quantity_evidence),
        floor_finish_quantity_evidence=final_floor_finish_quantities,
        floor_finish_boundary_owner_conflicts=floor_finish_boundary_owner_conflicts,
        floor_finish_scope_recoveries=floor_finish_scope_recoveries,
        section_source_runtime=surface_semantic_source if retain_section_runtime else None,
        section_geometry_source_runtime=source if retain_section_runtime else None,
            mixed_wall_finish_batches=mixed_wall_finish_batches,
        section_metric_runtime=(tuple(x for x in (same_view_area, cross_view_area) if x is not None) if retain_section_runtime else ()),
        ceiling_lining_quantity_evidence=tuple(
            ceiling_lining_quantity_evidence
        ),
        same_view_room_area_first_failure_codes=(
            same_view_area.unresolved_first_failure_codes
            if same_view_area is not None else ()
        ),
        cross_view_room_area_first_failure_codes=(
            cross_view_area.unresolved_first_failure_codes
            if cross_view_area is not None else ()
        ),
        physical_scale_first_failure_codes=tuple(sorted(
            physical_scale_failures_by_room.items()
        )),
        source_owned_floor_scale_receipts=tuple(source_owned_floor_scale_receipts),
        layered_finished_face_receipts=tuple(finished_face_receipts),
        layered_finished_face_statement_diagnostics=finished_face_statement_diagnostics,
        correspondence_resolution_status=correspondence_status,
        dimension_corrected_geometry_receipts=tuple(dimension_geometry_receipts),
        surface_pipeline_diagnostics=MappingProxyType(surface_pipeline_diagnostics),
    )


def _collect_finished_face_statements(
    *, native_text_kwargs, payload, document_id, published, statement_pages,
) -> tuple[tuple[Any, ...], tuple[Any, ...]]:
    """(authenticated internal-wall build-up statements, counts-only diagnostics) of the pages named."""
    if not statement_pages:
        return (), ()
    from pb_wall_build_up_statement_shadow import collect_wall_build_up_statements_with_diagnostics

    page_ids = tuple(str(int(index) + 1) for index in statement_pages)
    statement_source = SourceVisibilityProducer(
        producer_method="live-wall-build-up-statement",
        producer_version=LIVE_PHYSICAL_NET_WALL_SOURCE_PRODUCER_VERSION,
        **native_text_kwargs,
    )
    statement_published = statement_source.ingest_native_pdf_bytes(
        document_id=document_id,
        source_bytes=payload,
        source_locator="memory://live-wall-build-up-source.pdf",
        page_ids=page_ids,
    )
    if (
        statement_published.revision.document_id != published.revision.document_id
        or statement_published.revision.revision_id != published.revision.revision_id
        or statement_published.revision.source_sha256 != published.revision.source_sha256
    ):
        return (), ()
    return collect_wall_build_up_statements_with_diagnostics(
        statement_source, revision_id=statement_published.revision.revision_id, page_ids=page_ids,
    )


def _finished_face_mm_per_pt(scale_calibration) -> Optional[float]:
    if scale_calibration is not None and scale_calibration.is_usable_for_firm_measurement():
        return 1000.0 / float(scale_calibration.px_per_m)
    return None


def _finished_face_receipts(
    *, records, payload, page_no, statements, scale_calibration,
    room_is_wet_area: Optional[bool] = False,
    mm_per_pt: Optional[float] = None,
) -> tuple[Any, ...]:
    """Diagnostic face identity of each gated ring face; the page scale comes only from the existing authority."""
    from pb_layered_wall_face_identity_shadow import (
        classify_record_face_identity,
        wall_face_source_support,
    )

    if mm_per_pt is None:
        mm_per_pt = _finished_face_mm_per_pt(scale_calibration)
    with fitz.open(stream=payload, filetype="pdf") as document:
        facts, fill_polygons, stroke_pairs, path_layers, unfilled_paths = wall_face_source_support(
            document[page_no - 1].get_drawings(),
        )
    return tuple(
        classify_record_face_identity(
            record, strip_facts=facts, statements=statements, mm_per_pt=mm_per_pt,
            room_is_wet_area=room_is_wet_area, fill_polygons=fill_polygons,
            stroke_pairs_by_path=stroke_pairs, path_layers=path_layers,
            unfilled_paths=unfilled_paths,
        )
        for record in sorted(records, key=lambda item: item.record_id)
    )


def collect_live_physical_net_wall_claim(
    pdf_path: Path | str,
    *,
    pages: Optional[Sequence[int]] = None,
    topology_pages: Optional[Sequence[int]] = None,
    room_area_support_pages: Optional[Sequence[int]] = None,
    surface_semantic_pages: Optional[Sequence[int]] = None,
    include_surface_finishes: bool = True,
    retain_section_runtime: bool = False,
    recover_additional_opening_areas: bool = False,
    recover_supported_opening_areas: bool = False,
    source_native_finish_text_shadow: bool = False,
    source_glyph_ledger_text_trust: bool = False,
    single_width_uniform_page_door_height_shadow: bool = False,
    layered_doorway_room_rings: bool = False,
    layered_sliding_leaf_closure: bool = False,
    layered_partition_witness: bool = False,
    layered_finished_face_gate: bool = False,
    layered_finished_face_statement_pages: Optional[Sequence[int]] = None,
    layered_dark_painted_wall_source: bool = False,
    layered_wall_end_stroke_closures: bool = False,
    layered_wall_mounted_symbol_exclusion: bool = False,
    layered_door_jamb_returns: bool = False,
    viewport_wall_identity_links: bool = True,
    cross_sheet_registered_only: bool = False,
    floor_grid_cell_veto_shadow: bool = True,
    automatic_doorway_room_recovery: bool = True,
    stage_checkpoint=None,
) -> LivePhysicalNetWallClaim:
    """Collect the original claim, optionally appending source-reproved areas.

    The existing source-evidenced floor-grid cell veto is enabled by default.
    Explicit False retains the historical diagnostic room inventory.

    Recovery is explicit and single-topology-page only. Existing measured
    objects and their quantity/customer receipts are never reissued.
    Application recovery additionally leaves multi-page topology and already
    published count/net-wall scopes unchanged: their reproof is separate.
    """
    if type(recover_additional_opening_areas) is not bool:
        raise ValueError("opening area recovery must be an explicit boolean")
    if type(recover_supported_opening_areas) is not bool:
        raise ValueError("supported opening area recovery must be an explicit boolean")
    if recover_additional_opening_areas and recover_supported_opening_areas:
        raise ValueError("choose one opening area recovery policy")
    if type(cross_sheet_registered_only) is not bool:
        raise ValueError("cross-sheet registered only must be an explicit boolean")
    if type(single_width_uniform_page_door_height_shadow) is not bool:
        raise ValueError("single width uniform page door height shadow must be an explicit boolean")
    if type(retain_section_runtime) is not bool:
        raise ValueError("section runtime retention requires explicit boolean")
    if type(include_surface_finishes) is not bool:
        raise ValueError("include_surface_finishes requires explicit boolean")
    if type(source_native_finish_text_shadow) is not bool:
        raise ValueError("native finish text shadow must be an explicit boolean")
    if type(source_glyph_ledger_text_trust) is not bool:
        raise ValueError("glyph ledger text trust must be an explicit boolean")
    if type(layered_doorway_room_rings) is not bool:
        raise ValueError("layered doorway room rings must be an explicit boolean")
    if type(layered_sliding_leaf_closure) is not bool:
        raise ValueError("layered sliding leaf closure must be an explicit boolean")
    if layered_sliding_leaf_closure and not layered_doorway_room_rings:
        raise ValueError("layered sliding leaf closure needs layered doorway room rings")
    if type(layered_partition_witness) is not bool:
        raise ValueError("layered partition witness must be an explicit boolean")
    if layered_partition_witness and not layered_sliding_leaf_closure:
        raise ValueError("layered partition witness needs layered sliding leaf closure")
    if type(layered_finished_face_gate) is not bool:
        raise ValueError("layered finished face gate must be an explicit boolean")
    if layered_finished_face_gate and not layered_doorway_room_rings:
        raise ValueError("layered finished face gate needs layered doorway room rings")
    if layered_finished_face_statement_pages is not None and not layered_finished_face_gate:
        raise ValueError("layered finished face statement pages need the finished face gate")
    if type(layered_dark_painted_wall_source) is not bool:
        raise ValueError("layered dark painted wall source must be an explicit boolean")
    if layered_dark_painted_wall_source and not (
        layered_doorway_room_rings and layered_finished_face_gate
    ):
        raise ValueError(
            "layered dark painted wall source needs layered doorway room rings"
            " and the finished face gate"
        )
    if type(layered_door_jamb_returns) is not bool:
        raise ValueError("layered_door_jamb_returns must be an explicit boolean")
    if layered_door_jamb_returns and not layered_dark_painted_wall_source:
        raise ValueError("layered_door_jamb_returns requires layered_dark_painted_wall_source")
    if type(layered_wall_mounted_symbol_exclusion) is not bool:
        raise ValueError("layered_wall_mounted_symbol_exclusion must be an explicit boolean")
    if layered_wall_mounted_symbol_exclusion and not layered_dark_painted_wall_source:
        raise ValueError("layered_wall_mounted_symbol_exclusion requires layered_dark_painted_wall_source")
    if type(layered_wall_end_stroke_closures) is not bool:
        raise ValueError("layered wall end stroke closures must be an explicit boolean")
    if type(viewport_wall_identity_links) is not bool:
        raise ValueError("viewport wall identity links must be an explicit boolean")
    if layered_wall_end_stroke_closures and not layered_dark_painted_wall_source:
        raise ValueError(
            "layered wall end stroke closures need layered dark painted wall source"
        )
    if type(automatic_doorway_room_recovery) is not bool:
        raise ValueError("automatic doorway recovery requires explicit boolean")
    if type(floor_grid_cell_veto_shadow) is not bool:
        raise ValueError("floor grid cell veto shadow must be an explicit boolean")
    recovery_page_id = None
    if recover_additional_opening_areas or recover_supported_opening_areas:
        with fitz.open(pdf_path) as doc:
            for scope in (pages, topology_pages):
                if scope is not None and (
                    not isinstance(scope, (tuple, list))
                    or any(type(index) is not int or index < 0 or index >= doc.page_count
                           for index in scope)
                    or len(set(scope)) != len(scope)
                ):
                    raise ValueError("opening recovery needs exact nonduplicate source page indices")
            selected = _selected_page_indices(doc.page_count, pages)
            topology = (_selected_page_indices(doc.page_count, topology_pages)
                        if topology_pages is not None else selected)
        if len(topology) != 1 or not set(topology) <= set(selected):
            if recover_additional_opening_areas:
                raise ValueError("opening area recovery requires one selected topology page")
        else:
            recovery_page_id = str(topology[0] + 1)
    replay_arguments = dict(
        page_id=recovery_page_id, producer_version=LIVE_PHYSICAL_NET_WALL_SOURCE_PRODUCER_VERSION,
        single_width_uniform_page_door_height_shadow=single_width_uniform_page_door_height_shadow,
    )
    if recovery_page_id is not None and stage_checkpoint is not None and active_workers() is not None:
        run_checkpoint = stage_checkpoint

        def stage_checkpoint(name):
            run_checkpoint(name)
            if name == "wall_opening_authority":
                # The page readers are done. The replay needs only the PDF, so it is read beside the rest of the run.
                from pb_live_append_only_opening_area_composition import (
                    OPENING_REPLAY_APART, OPENING_REPLAY_NEEDS_KB,
                )

                active_workers().start_apart(
                    OPENING_REPLAY_APART, needs_kb=OPENING_REPLAY_NEEDS_KB, **replay_arguments)
    claim = _collect_live_physical_net_wall_claim(
        pdf_path, pages=pages, topology_pages=topology_pages,
        room_area_support_pages=room_area_support_pages,
        surface_semantic_pages=surface_semantic_pages,
        include_surface_finishes=include_surface_finishes,
        **({"stage_checkpoint": stage_checkpoint} if stage_checkpoint is not None else {}),
        **({"retain_section_runtime": True} if retain_section_runtime else {}),
        single_width_uniform_page_door_height_shadow=single_width_uniform_page_door_height_shadow,
        **({"source_native_finish_text_shadow": True}
           if source_native_finish_text_shadow else {}),
        **({"source_glyph_ledger_text_trust": True}
           if source_glyph_ledger_text_trust else {}),
        **({"layered_doorway_room_rings": True}
           if layered_doorway_room_rings else {}),
        **({"layered_sliding_leaf_closure": True}
           if layered_sliding_leaf_closure else {}),
        **({"layered_partition_witness": True}
           if layered_partition_witness else {}),
        **({"layered_finished_face_gate": True}
           if layered_finished_face_gate else {}),
        **({"layered_finished_face_statement_pages": layered_finished_face_statement_pages}
           if layered_finished_face_statement_pages is not None else {}),
        **({"layered_dark_painted_wall_source": True}
           if layered_dark_painted_wall_source else {}),
        **({"layered_wall_end_stroke_closures": True}
           if layered_wall_end_stroke_closures else {}),
        **({"layered_wall_mounted_symbol_exclusion": True}
           if layered_wall_mounted_symbol_exclusion else {}),
        **({"layered_door_jamb_returns": True}
           if layered_door_jamb_returns else {}),
        **({"viewport_wall_identity_links": True}
           if viewport_wall_identity_links else {}),
        **({"automatic_doorway_room_recovery": True}
           if automatic_doorway_room_recovery else {}),
        **({"cross_sheet_registered_only": True}
           if cross_sheet_registered_only else {}),
        **({"floor_grid_cell_veto_shadow": True}
           if floor_grid_cell_veto_shadow else {}),
    )
    if recovery_page_id is None:
        return claim
    if recover_supported_opening_areas and (
        claim.opening_count_quantity_evidence or claim.quantity_m2 is not None
    ):
        # The area replayer cannot retain independent count/net-wall totals
        # while enriching their opening universe. Do not attempt that replay
        # in the application or discard its already authenticated baseline.
        return claim
    if recover_supported_opening_areas:
        from pb_source_floor_plan_page_scope import source_floor_plan_topology_scope

        # Caller page selection is not a source-owned floor-plan role. Reuse
        # the existing original-source classifier before enabling recovery.
        try:
            scope = source_floor_plan_topology_scope(pdf_path, topology)
        except Exception:
            return claim
        if tuple(getattr(scope, "floor_plan_page_indices", ())) != tuple(topology):
            return claim
    from pb_live_append_only_opening_area_composition import recover_source_opening_areas
    return recover_source_opening_areas(
        claim, Path(pdf_path).read_bytes(), **replay_arguments,
        **({"page_local_source_path": pdf_path} if (
            len(selected) > 1
            or bool(room_area_support_pages)
            or source_native_finish_text_shadow
            or source_glyph_ledger_text_trust
        ) else {}),
    )


__all__ = [
    "LIVE_PHYSICAL_NET_WALL_INTEGRATION_RESOLVED",
    "LIVE_PHYSICAL_NET_WALL_INTEGRATION_SCHEMA_VERSION",
    "LIVE_PHYSICAL_NET_WALL_SOURCE_PRODUCER_VERSION",
    "LIVE_PHYSICAL_NET_WALL_INTEGRATION_UNAVAILABLE",
    "LivePhysicalNetWallClaim",
    "collect_live_physical_net_wall_claim",
]
