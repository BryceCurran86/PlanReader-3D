"""Bind authenticated source material finishes to cross-view canonical floors.

This authority composes existing source-owned facts only:

- CrossViewRoomAreaProducer has already proven one physical room, one
  orthogonal figured-dimension system and one explicit metric area.
- SourceMaterialSemanticProducer has already authenticated material schedule
  definitions and drawing occurrences.
- LiveCanonicalFloorSurfaceComposition already owns the deterministic physical
  floor identity derived from the physical room.

A same-sheet finish requires full containment of an authenticated mark in the
native physical floor polygon and its viewport. A separate figured-dimension
sheet retains its existing source correspondence checks. A native label/block
match alone remains diagnostic. Raw codes, nearest marks, cross-sheet
coordinate transfer, project coordinates and benchmark values are never inputs.
"""
from __future__ import annotations

from collections import Counter
from dataclasses import dataclass, replace
import math
from types import MappingProxyType
from typing import Any, Mapping, Optional, Sequence

from shapely.errors import GEOSException
from shapely.geometry import Polygon, box as geometry_box

from pb_cross_view_ceiling_finish_authority import (
    _occurrence_line as _cross_view_occurrence_line,
    _source_bytes as _cross_view_source_bytes,
    _trusted_room_labels_for_pages as _trusted_room_labels_for_pages,
    _viewport_is_authoritative as _cross_viewport_is_authoritative,
)
from pb_cross_view_room_area_authority import (
    CrossViewRoomAreaRecord,
    CrossViewRoomAreaResult,
)
from pb_drawing_evidence_binding import DrawingViewType
from pb_same_view_room_area_authority import (
    SameViewRoomAreaRecord,
    SameViewRoomAreaResult,
)
from pb_geometry_takeoff_model import AuthorityStatus, MeasurementAuthorityType
from pb_live_canonical_floor_surface import (
    LiveCanonicalFloorSurfaceComposition,
    LiveCanonicalFloorSurfaceObject,
)
from pb_migration_contracts import (
    EvidenceResolutionStatus,
    QuantityEvidence,
    stable_contract_id,
)
from pb_source_material_semantic_authority import (
    SourceMaterialDefinitionRecord,
    SourceMaterialDefinitionSelector,
    SourceMaterialOccurrenceRecord,
    SourceMaterialOccurrenceScopeResult,
    SourceMaterialSemanticProducer,
)
from pb_source_visibility_authority import SourceVisibilityProducer
from pb_viewport_segmentation import (
    is_authoritative_derived_viewport,
    is_segment_page_viewports_product,
    segment_page_viewports,
    validate_non_overlapping_viewports,
)


CROSS_VIEW_FLOOR_FINISH_SCHEMA_VERSION = "1.2.0"
CROSS_VIEW_FLOOR_FINISH_RESOLVED = "cross_view_floor_finish_resolved"
CROSS_VIEW_FLOOR_FINISH_PARTIAL = "cross_view_floor_finish_partial"
CROSS_VIEW_FLOOR_FINISH_UNAVAILABLE = "cross_view_floor_finish_unavailable"
CROSS_VIEW_FLOOR_FINISH_CONFLICT = "cross_view_floor_finish_conflict"
CROSS_VIEW_FLOOR_FINISH_LINEAGE_CONFLICT = (
    "cross_view_floor_finish_lineage_conflict"
)
CROSS_VIEW_FLOOR_FINISH_OCCURRENCE_UNAVAILABLE = (
    "cross_view_floor_finish_occurrence_unavailable"
)
CROSS_VIEW_FLOOR_FINISH_DEFINITION_UNAVAILABLE = (
    "cross_view_floor_finish_definition_unavailable"
)
CROSS_VIEW_FLOOR_FINISH_QUANTITY_RESOLVED = (
    "authenticated_cross_view_floor_finish_area"
)

_PRODUCER_SEAL = object()
_RECORD_SEAL = object()

# These are normalized semantic families, not drawing abbreviations/codes.
# Every accepted family must still have an authenticated schedule definition
# explicitly identifying a floor role.
_FLOOR_FINISH_SEMANTICS = frozenset(
    {
        "tile",
        "vinyl",
        "epoxy",
    }
)


def _clean(value: object) -> str:
    return str(value or "").strip()


def _norm(value: object) -> str:
    return " ".join(_clean(value).casefold().split())


def _bbox(
    value: object,
) -> Optional[tuple[float, float, float, float]]:
    if not isinstance(value, (tuple, list)) or len(value) != 4:
        return None
    if any(type(item) not in (int, float) for item in value):
        return None
    try:
        result = tuple(float(item) for item in value)
    except (TypeError, ValueError, OverflowError):
        return None
    if (
        not all(math.isfinite(item) for item in result)
        or result[2] <= result[0]
        or result[3] <= result[1]
    ):
        return None
    return result


def _bbox_fully_inside(
    inner: Sequence[float],
    outer: Sequence[float],
    *,
    tolerance: float = 1e-6,
) -> bool:
    return (
        float(inner[0]) >= float(outer[0]) - tolerance
        and float(inner[1]) >= float(outer[1]) - tolerance
        and float(inner[2]) <= float(outer[2]) + tolerance
        and float(inner[3]) <= float(outer[3]) + tolerance
    )


def _same_sheet_floor_polygon(floor: LiveCanonicalFloorSurfaceObject) -> Polygon | None:
    """Use only a resolved native physical floor, never a dimension-sheet box."""
    if (
        floor.geometry_complete is not True
        or floor.physical_floor_surface_identity_resolved is not True
        or floor.coordinate_space != "source_page_points"
        or not floor.viewport_id
    ):
        return None
    try:
        points = tuple(floor.polygon_pdf_pts)
        if len(points) < 3 or any(
            len(point) != 2 or any(
                type(value) not in (int, float) or not math.isfinite(value)
                for value in point
            )
            for point in points
        ):
            return None
        outline = Polygon(points)
    except (GEOSException, TypeError, ValueError, OverflowError):
        return None
    if outline.is_empty or not outline.is_valid or not math.isfinite(outline.area):
        return None
    return outline if outline.area > 0 else None


def _continuous_parent_finish_candidates(candidates, *, floor, same_sheet, native_floor):
    """Coalesce repeated identical native marks on a single resolved floor.

    This is not a cross-sheet registration or a material-boundary inference.
    Distinct definitions, reused evidence, or incomplete physical ownership
    remain unresolved. Single-mark behaviour is unchanged.
    """
    if len(candidates) <= 1:
        return candidates
    if (not same_sheet or native_floor is None
            or floor.geometry_complete is not True
            or floor.physical_floor_surface_identity_resolved is not True):
        return candidates
    identities = set()
    marks = set()
    evidence = set()
    for occurrence, definition in candidates:
        mark_box = _bbox(occurrence.bbox_pdf_pts)
        if (occurrence.page_id != floor.page_id
                or occurrence.viewport_id != floor.viewport_id
                or mark_box is None
                or not native_floor.covers(geometry_box(*mark_box))
                or not occurrence.record_id or not occurrence.source_evidence_id
                or occurrence.record_id in marks
                or occurrence.source_evidence_id in evidence):
            return candidates
        marks.add(occurrence.record_id)
        evidence.add(occurrence.source_evidence_id)
        identities.add((occurrence.code, occurrence.semantic_finish,
                        definition.record_id))
    if len(identities) != 1:
        return candidates
    return sorted(candidates, key=lambda pair: pair[0].record_id)[:1]


def _definition_is_floor_finish(
    definition: SourceMaterialDefinitionRecord,
) -> bool:
    semantic = _clean(definition.semantic_finish).lower()
    if semantic not in _FLOOR_FINISH_SEMANTICS:
        return False
    text = " ".join(
        _clean(value).lower()
        for value in (
            definition.description,
            definition.substrate,
            definition.finish,
        )
        if _clean(value)
    )
    if not text:
        return False
    # A stale generic "tile" finish semantic does not turn a physical wall
    # tile, floor drain or underfloor/subfloor specification into finished
    # floor covering merely because its original description says "floor".
    import re
    if re.search(
        r"\b(?:under[\s-]*floor|sub[\s-]*floor|"
        r"floor[\s-]*(?:drain|insulation)|wall[\s-]*til(?:e|es|ing))\b",
        text,
    ):
        return False
    # The semantic family is already authenticated upstream. This role gate
    # simply prevents a confirmed wall-tile definition from being applied to a
    # floor because both normalize to the generic semantic "tile".
    return any(
        phrase in text
        for phrase in (
            "floor ",
            "flooring",
            "floor tile",
            "floor finish",
            "floor coating",
        )
    )


def _dimension_box(
    record: CrossViewRoomAreaRecord | SameViewRoomAreaRecord,
) -> Optional[tuple[float, float, float, float]]:
    evidence = record.area_evidence
    if (
        evidence.status is not EvidenceResolutionStatus.CORROBORATED
        or evidence.kind != "explicit_room_area"
        or evidence.method
        not in {
            "authenticated_cross_view_figured_dimensions",
            "authenticated_same_view_figured_dimensions",
        }
    ):
        return None
    metadata = evidence.metadata if isinstance(evidence.metadata, Mapping) else {}
    box = _bbox(metadata.get("source_dimension_box_pdf_pts"))
    if box is None:
        return None
    if _clean(metadata.get("source_dimension_page_id")) != _clean(
        record.source_dimension_page_id
    ):
        return None
    return box


def _area_value(
    record: CrossViewRoomAreaRecord | SameViewRoomAreaRecord,
) -> Optional[float]:
    evidence = record.area_evidence
    if (
        evidence.status is not EvidenceResolutionStatus.CORROBORATED
        or _clean(evidence.unit).lower() not in {"m2", "m²"}
        or type(evidence.normalized_value) not in (int, float)
    ):
        return None
    try:
        value = float(evidence.normalized_value)
    except (TypeError, ValueError, OverflowError):
        return None
    if not math.isfinite(value) or value <= 0.0:
        return None
    return value


def _expected_floor_id(
    *,
    document_id: str,
    physical_room_id: str,
) -> str:
    return stable_contract_id(
        "physical_room_floor_surface",
        {
            "document_id": document_id,
            "physical_room_id": physical_room_id,
            "surface_role": "floor",
        },
        digest_chars=32,
    )


def _matching_floor(
    floors: LiveCanonicalFloorSurfaceComposition,
    area_record: CrossViewRoomAreaRecord | SameViewRoomAreaRecord,
) -> Optional[LiveCanonicalFloorSurfaceObject]:
    expected_id = _expected_floor_id(
        document_id=area_record.area_evidence.document_id,
        physical_room_id=area_record.physical_room_id,
    )
    matches = [
        floor
        for floor in floors.floors
        if (
            floor.source_room_face_record_id
            == area_record.source_room_face_record_id
            and floor.canonical_floor_id == expected_id
            and floor.physical_floor_surface_id == expected_id
        )
    ]
    if len(matches) != 1:
        return None
    floor = matches[0]
    # The floor finish may borrow only the exact corroborated figured-area
    # evidence already attached to this canonical floor. Matching the numeric
    # area and physical room alone must not cross-bind another area claim.
    area_evidence = area_record.area_evidence
    if (
        area_evidence.status is not EvidenceResolutionStatus.CORROBORATED
        or type(area_evidence.evidence_id) is not str
        or not area_evidence.evidence_id
        or area_evidence.evidence_id != area_evidence.evidence_id.strip()
        or not isinstance(floor.evidence_ids, (tuple, list))
        or not floor.evidence_ids
        or any(type(value) is not str or not value or value != value.strip()
               for value in floor.evidence_ids)
        or len(set(floor.evidence_ids)) != len(floor.evidence_ids)
        or area_evidence.evidence_id not in floor.evidence_ids
    ):
        return None
    value = _area_value(area_record)
    if value is None:
        return None
    if type(floor.metric_area_m2) not in (int, float):
        return None
    try:
        floor_value = float(floor.metric_area_m2)
    except (TypeError, ValueError, OverflowError):
        return None
    if (
        not math.isfinite(floor_value)
        or abs(floor_value - value) > 1e-9
        or type(floor.metric_area_quantity_id) is not str
        or not floor.metric_area_quantity_id
        or floor.metric_area_quantity_id != floor.metric_area_quantity_id.strip()
        or _clean(floor.metric_area_authority)
        != MeasurementAuthorityType.DOCUMENTED_DIMENSION.value
    ):
        return None
    metadata = (
        area_record.area_evidence.metadata
        if isinstance(area_record.area_evidence.metadata, Mapping)
        else {}
    )
    if floor.document_id != area_record.area_evidence.document_id:
        return None
    if _clean(metadata.get("source_sha256")).lower() != floor.source_sha256.lower():
        return None
    if _clean(metadata.get("room_revision_id")) != floor.revision_id:
        return None
    return floor


def _matching_parent_floor_for_section_gate(
    floors: LiveCanonicalFloorSurfaceComposition,
    area_record: CrossViewRoomAreaRecord | SameViewRoomAreaRecord,
) -> Optional[LiveCanonicalFloorSurfaceObject]:
    """Unique parent floor by source-room face for section-gate only.

    A finish/functional section figured area is smaller than the parent room
    metric area, so ``_matching_floor`` correctly refuses unique-bind. This
    match must never unique-bind a floor finish.
    """
    face = getattr(area_record, "source_room_face_record_id", None)
    if type(face) is not str or not face or face != face.strip():
        return None
    matches = [
        floor
        for floor in floors.floors
        if floor.source_room_face_record_id == face
    ]
    if len(matches) != 1:
        return None
    floor = matches[0]
    area_evidence = getattr(area_record, "area_evidence", None)
    if (
        area_evidence is None
        or area_evidence.status is not EvidenceResolutionStatus.CORROBORATED
        or _dimension_box(area_record) is None
    ):
        return None
    if floor.document_id != area_evidence.document_id:
        return None
    metadata = (
        area_evidence.metadata
        if isinstance(area_evidence.metadata, Mapping)
        else {}
    )
    if _clean(metadata.get("source_sha256")).lower() != floor.source_sha256.lower():
        return None
    if _clean(metadata.get("room_revision_id")) != floor.revision_id:
        return None
    return floor


def _floor_finish_viewports(
    source: SourceVisibilityProducer,
    *,
    revision_id: str,
) -> Mapping[tuple[str, str], tuple[float, float, float, float]]:
    published = source.published_snapshot_for_revision(revision_id)
    payload = _cross_view_source_bytes(source, revision_id)
    if published is None or payload is None:
        return MappingProxyType({})

    import fitz

    decoded = sorted({int(value) for value in published.coverage.decoded_pages})
    output: dict[tuple[str, str], tuple[float, float, float, float]] = {}
    pdf = fitz.open(stream=payload, filetype="pdf")
    try:
        for page_number in decoded:
            if page_number < 1 or page_number > pdf.page_count:
                continue
            viewports = tuple(
                segment_page_viewports(
                    pdf.load_page(page_number - 1),
                    page_number=page_number,
                )
            )
            if (
                not viewports
                or any(
                    not is_segment_page_viewports_product(viewport)
                    for viewport in viewports
                )
            ):
                continue
            sibling_non_overlapping = validate_non_overlapping_viewports(viewports)
            for viewport in viewports:
                if (
                    viewport.view_type
                    != DrawingViewType.FLOOR_FINISH_PLAN.value
                    or not _cross_viewport_is_authoritative(
                        viewport,
                        sibling_non_overlapping=sibling_non_overlapping,
                    )
                    or viewport.bounding_box is None
                ):
                    continue
                bbox = _bbox(viewport.bounding_box)
                if bbox is not None:
                    output[(str(page_number), _clean(viewport.view_id))] = bbox
    finally:
        pdf.close()
    return MappingProxyType(output)


def _source_owned_mark_eligible_for_existing_physical_floor(
    *,
    floor: LiveCanonicalFloorSurfaceObject,
    occurrence: SourceMaterialOccurrenceRecord,
    source_owned_shadow: bool,
    require_registered_receipt: bool = False,
    correspondence_records: Optional[Sequence[Any]] = None,
    dimension_box: Optional[tuple[float, float, float, float]] = None,
) -> bool:
    """Do not reinterpret cross-sheet mark containment as physical equality.

    A new, independently issued cross-sheet structural correspondence receipt
    is needed before this isolated mode could accept p11→p7 finishes.
    Existing same-view/default quantities keep their original authority.
    """
    if type(source_owned_shadow) is not bool:
        raise ValueError("source-owned floor mode must be an explicit boolean")
    if type(require_registered_receipt) is not bool:
        raise ValueError("registered receipt mode must be an explicit boolean")
    if not source_owned_shadow and not require_registered_receipt:
        return True
    if _clean(floor.page_id) == _clean(occurrence.page_id):
        return True
    if not correspondence_records or not isinstance(correspondence_records, (tuple, list)):
        return False

    # Reject ambiguous/duplicate correspondence claims for the same physical identity
    floor_id = _clean(getattr(floor, "canonical_floor_id", ""))
    room_id = _clean(getattr(floor, "room_entity_id", ""))
    face_id = _clean(getattr(floor, "source_room_face_record_id", ""))
    if not floor_id:
        return False

    matching_records = [
        cr for cr in correspondence_records
        if (
            _clean(getattr(cr, "canonical_floor_id", "")) == floor_id
            or (room_id and _clean(getattr(cr, "physical_room_id", "")) == room_id)
            or (face_id and _clean(getattr(cr, "source_room_face_record_id", "")) == face_id)
        )
    ]
    if len(matching_records) != 1:
        return False

    cr = matching_records[0]
    if require_registered_receipt:
        from pb_source_cross_view_floor_correspondence_shadow import (
            SourceCrossViewFloorCorrespondenceRecord,
            get_authenticated_floor_correspondence,
        )
        if type(cr) is not SourceCrossViewFloorCorrespondenceRecord:
            return False
        if get_authenticated_floor_correspondence(cr.snapshot_id, cr.record_id) is not cr:
            return False
        for key in ("document_id", "revision_id", "source_sha256", "snapshot_id"):
            value = getattr(cr, key, None)
            if not value or value != getattr(floor, key, None) or value != getattr(occurrence, key, None):
                return False
        if not room_id or not face_id or cr.physical_room_id != room_id or cr.source_room_face_record_id != face_id:
            return False
        if cr.support_page_id != occurrence.page_id or cr.target_page_id != floor.page_id:
            return False
        if not cr.doorway_transitions or any(
            type(d.threshold_deduction_m2) not in (int, float)
            or d.threshold_deduction_m2 != 0.0
            for d in cr.doorway_transitions
        ):
            return False
        if _bbox(cr.support_dimension_box_pdf_pts) is None or _bbox(getattr(occurrence, "bbox_pdf_pts", None)) is None:
            return False
    if getattr(cr, "status", None) is not EvidenceResolutionStatus.CORROBORATED:
        return False
    if getattr(cr, "commercial_projection_allowed", False) is not True:
        return False
    if getattr(cr, "takeoff_eligible", True) is not True:
        return False
    if getattr(cr, "authority_blockers", None):
        return False
    if getattr(cr, "wall_bounded_on_both_sheets", False) is not True:
        return False
    if getattr(cr, "wall_evidence_identical_on_both_sheets", False) is not True:
        return False
    if _clean(getattr(cr, "canonical_floor_id", "")) != floor_id:
        return False
    if room_id and getattr(cr, "physical_room_id", None) is not None:
        if _clean(getattr(cr, "physical_room_id", "")) != room_id:
            return False
    if face_id and getattr(cr, "source_room_face_record_id", None) is not None:
        if _clean(getattr(cr, "source_room_face_record_id", "")) != face_id:
            return False
    if getattr(cr, "support_page_id", None) is not None:
        if _clean(getattr(cr, "support_page_id", "")) != _clean(getattr(occurrence, "page_id", "")):
            return False
    if getattr(cr, "target_page_id", None) is not None:
        if _clean(getattr(cr, "target_page_id", "")) != _clean(getattr(floor, "page_id", "")):
            return False
    cr_code = getattr(cr, "material_code", None)
    occ_code = _clean(getattr(occurrence, "code", ""))
    if cr_code is not None and _clean(cr_code) != occ_code:
        return False
    codes_in_box = getattr(cr, "finish_codes_in_box", None)
    if codes_in_box is not None and occ_code:
        if dict(codes_in_box) != {occ_code: 1}:
            return False
    supp_box = _bbox(getattr(cr, "support_dimension_box_pdf_pts", None))
    occ_bbox = _bbox(getattr(occurrence, "bbox_pdf_pts", None))
    if supp_box is not None:
        if occ_bbox is not None and not _bbox_fully_inside(occ_bbox, supp_box):
            return False
        if dimension_box is not None:
            if any(abs(float(a) - float(b)) > 0.05 for a, b in zip(dimension_box, supp_box)):
                return False
    wall_eqs = getattr(cr, "cross_sheet_wall_equivalences", ())
    if (
        not isinstance(wall_eqs, (tuple, list))
        or len(wall_eqs) != 4
        or {getattr(w, "side_name", None) for w in wall_eqs} != {"x0", "x1", "y0", "y1"}
        or any(getattr(w, "status", None) is not EvidenceResolutionStatus.CORROBORATED for w in wall_eqs)
    ):
        return False
    doorways = getattr(cr, "doorway_transitions", ())
    if (
        not isinstance(doorways, (tuple, list))
        or not doorways
        or any(
            getattr(d, "status", None) is not EvidenceResolutionStatus.CORROBORATED
            or getattr(d, "threshold_aligned_with_internal_face", False) is not True
            or float(getattr(d, "threshold_deduction_m2", 0.0) or 0.0) != 0.0
            for d in doorways
        )
    ):
        return False
    return True


def _source_owned_floor_finish_viewports(
    producer: SourceMaterialSemanticProducer,
    *,
    published: object,
    permitted_page_ids: Sequence[str],
) -> Mapping[tuple[str, str], tuple[float, float, float, float]]:
    """Consume ONLY the material producer's authentic bounded F07 view products.

    A geometrically plausible box, unsealed viewport, copied provenance,
    overlapping sibling, or foreign page cannot acquire commercial ownership.
    This is source viewport evidence only, not a room/floor equivalence grant.
    """
    allowed = set(permitted_page_ids)
    grouped = {}
    views = producer.published_plan_viewports()
    for view in views:
        if view.view_type != DrawingViewType.FLOOR_FINISH_PLAN.value:
            continue
        page_id = str(view.page_number)
        if (
            page_id not in allowed
            or not is_segment_page_viewports_product(view)
        ):
            return MappingProxyType({})
        provenance = view.provenance or {}
        if any(
            str(provenance.get(key) or "") != str(expected)
            for key, expected in (
                ("document_id", published.revision.document_id),
                ("revision_id", published.revision.revision_id),
                ("source_sha256", published.revision.source_sha256),
                ("snapshot_id", published.snapshot.snapshot_id),
            )
        ):
            return MappingProxyType({})
        grouped.setdefault(page_id, []).append(view)
    if not grouped:
        return MappingProxyType({})
    result = {}
    for page_id, siblings in sorted(grouped.items()):
        if not validate_non_overlapping_viewports(siblings):
            return MappingProxyType({})
        for view in siblings:
            if (
                view.view_type != DrawingViewType.FLOOR_FINISH_PLAN.value
                or not is_authoritative_derived_viewport(view)
                or view.bounding_box is None
            ):
                continue
            key = (page_id, _clean(view.view_id))
            box = _bbox(view.bounding_box)
            if not key[1] or box is None or key in result:
                return MappingProxyType({})
            result[key] = box
    return MappingProxyType(result)


def _occurrences_on_page(
    results: Sequence[SourceMaterialOccurrenceScopeResult],
    *,
    page_id: str,
) -> tuple[SourceMaterialOccurrenceRecord, ...]:
    # A completed viewport/plan scope may repeat the same source-issued
    # observation already returned by another completed scope. Counting the
    # *identical* receipt twice would make one true finish look ambiguous.
    # Conversely, a reused ID with different evidence cannot choose a winner.
    by_id: dict[str, list[SourceMaterialOccurrenceRecord]] = {}
    by_evidence: dict[str, set[str]] = {}
    for result in results:
        if (
            result.status is not EvidenceResolutionStatus.CORROBORATED
            or not result.scope_complete
        ):
            continue
        for record in result.records:
            if (
                type(record) is not SourceMaterialOccurrenceRecord
                or _clean(record.page_id) != _clean(page_id)
                or type(record.record_id) is not str
                or not record.record_id
                or record.record_id != record.record_id.strip()
                or type(record.source_evidence_id) is not str
                or not record.source_evidence_id
                or record.source_evidence_id != record.source_evidence_id.strip()
            ):
                continue
            by_id.setdefault(record.record_id, []).append(record)
            by_evidence.setdefault(record.source_evidence_id, set()).add(
                record.record_id
            )

    # No string label, nominal material area, or approximate bbox can
    # collapse *different* physical observations. Both sides of a conflicting
    # issuer identity are withheld, independently of result iteration order.
    disputed = {
        record_id
        for record_id, rows in by_id.items()
        if any(row != rows[0] for row in rows[1:])
    }
    for owners in by_evidence.values():
        if len(owners) != 1:
            disputed.update(owners)
    return tuple(
        sorted(
            (rows[0] for record_id, rows in by_id.items()
             if record_id not in disputed),
            key=lambda record: (
                record.bbox_pdf_pts,
                record.code,
                record.record_id,
            ),
        )
    )


class _PublicationPageOccurrences:
    """Reuse the unchanged page-local reconciliation within one publication.

    The scope results belong to one already-published material authority.
    Do not share this lookup between revisions, publications or producers.
    Definition, geometry and physical-floor ownership are still checked for
    every candidate by the caller.
    """

    def __init__(self, results: Sequence[SourceMaterialOccurrenceScopeResult]):
        self._results = tuple(results)
        self._pages: dict[str, tuple[SourceMaterialOccurrenceRecord, ...]] = {}

    def for_page(self, page_id: str) -> tuple[SourceMaterialOccurrenceRecord, ...]:
        key = _clean(page_id)
        if key not in self._pages:
            self._pages[key] = _occurrences_on_page(self._results, page_id=key)
        return self._pages[key]


@dataclass(frozen=True)
class CrossViewFloorFinishRecord:
    physical_room_id: str
    source_room_face_record_id: str
    canonical_floor_id: str
    physical_floor_surface_id: str
    source_dimension_page_id: str
    finish_code: str
    semantic_finish: str
    definition_record_id: str
    occurrence_record_id: str
    occurrence_evidence_id: str
    occurrence_bbox_pdf_pts: tuple[float, float, float, float]
    support_snapshot_id: str
    quantity: QuantityEvidence
    schema_version: str = CROSS_VIEW_FLOOR_FINISH_SCHEMA_VERSION
    _seal: object = None

    def __post_init__(self) -> None:
        if self._seal is not _RECORD_SEAL:
            raise TypeError("CrossViewFloorFinishRecord is producer-owned")


@dataclass(frozen=True)
class CrossViewFloorFinishResult:
    status: EvidenceResolutionStatus
    reason_codes: tuple[str, ...]
    records: tuple[CrossViewFloorFinishRecord, ...]
    unresolved_canonical_floor_ids: tuple[str, ...]
    schema_version: str = CROSS_VIEW_FLOOR_FINISH_SCHEMA_VERSION
    open_plan_section_handoffs: tuple[Mapping[str, Any], ...] = ()

    @property
    def quantities(self) -> tuple[QuantityEvidence, ...]:
        # External quantity consumers must observe the same unambiguous
        # canonical floor identity gate as records_by_floor_id. A duplicate
        # floor finish cannot reach takeoff through this convenience property.
        return tuple(
            record.quantity for record in self.records_by_floor_id.values()
        )

    @property
    def records_by_floor_id(self) -> Mapping[str, CrossViewFloorFinishRecord]:
        # A reconstructed ABSTAINED/CONFLICT result cannot emit signed floor
        # quantities merely by carrying stale prior-run records.
        if self.status not in (
            EvidenceResolutionStatus.CORROBORATED,
            EvidenceResolutionStatus.CANDIDATE,
        ):
            return MappingProxyType({})
        # Consumers may receive a reconstructed result dataclass instead of
        # the producer's already-quarantined records. Reapply BOTH the native
        # material-mark ownership gate and the physical room/surface gate here:
        # two independently keyed floors cannot reuse one source occurrence,
        # source face, physical room, or physical floor. Never elect by order.
        # Reconstructed/public containers are not issuer receipts. A rogue
        # entry cannot be silently filtered, leaving a valid-looking sibling
        # that might share the contested original physical source identity.
        if any(type(record) is not CrossViewFloorFinishRecord
               for record in self.records):
            return MappingProxyType({})
        sealed = self.records
        if any(type(record.quantity) is not QuantityEvidence
               for record in sealed):
            return MappingProxyType({})
        # A typed dataclass can be reconstructed with unhashable/malformed
        # source owner fields. Validate before Counter or set construction:
        # bad source observations must abstain, not crash customer projection.
        source_owner_fields = (
            "canonical_floor_id", "physical_floor_surface_id",
            "physical_room_id", "source_room_face_record_id",
            "occurrence_record_id", "occurrence_evidence_id",
        )
        if any(
            type(getattr(record, field)) is not str
            or not getattr(record, field)
            or getattr(record, field) != getattr(record, field).strip()
            for record in sealed for field in source_owner_fields
        ):
            return MappingProxyType({})
        if any(
            not isinstance(record.quantity.evidence_ids, (tuple, list))
            or any(type(eid) is not str or not eid or eid != eid.strip()
                   for eid in record.quantity.evidence_ids)
            for record in sealed
        ):
            return MappingProxyType({})
        survivors, _ = _quarantine_reused_floor_finish_occurrences(sealed)
        source_fields = (
            "canonical_floor_id",
            "physical_floor_surface_id",
            "physical_room_id",
            "source_room_face_record_id",
        )
        # Count ALL submitted records, including those that the lower-level
        # gate rejected for a malformed floor ID. Otherwise a caller could
        # rekey one rival as invalid and let its contested sibling survive.
        duplicates = {
            field: Counter(getattr(record, field, None) for record in sealed)
            for field in source_fields + (
                "occurrence_record_id", "occurrence_evidence_id",
            )
        }
        quantity_ids = Counter(
            getattr(record.quantity, "quantity_id", None)
            for record in sealed
        )
        # Count an occurrence mark carried as *secondary* evidence on a
        # different floor too. A rekeyed record cannot conceal reuse by
        # changing just its primary occurrence_evidence_id.
        primary_original_marks = {
            record.occurrence_evidence_id for record in sealed
            if type(record.occurrence_evidence_id) is str
            and record.occurrence_evidence_id
        }
        source_mark_references = Counter(
            source_id
            for record in sealed
            if type(record.quantity) is QuantityEvidence
            for source_id in set(record.quantity.evidence_ids)
            if source_id in primary_original_marks
        )
        def unique_owner(record: CrossViewFloorFinishRecord) -> bool:
            if (
                type(record.quantity) is not QuantityEvidence
                or record.quantity.family != "floor_finish_area"
                or record.quantity.status != AuthorityStatus.FIRM.value
                or record.quantity.authority !=
                   MeasurementAuthorityType.DOCUMENTED_DIMENSION.value
                or record.quantity.abstained
                or record.quantity.unit not in ("m2", "m²")
                or record.quantity.input_entity_ids != (record.canonical_floor_id,)
                or type(record.quantity.quantity_id) is not str
                or not record.quantity.quantity_id
                or quantity_ids[record.quantity.quantity_id] != 1
                or source_mark_references[record.occurrence_evidence_id] != 1
                or any(
                    source_id != record.occurrence_evidence_id
                    and source_id in primary_original_marks
                    for source_id in record.quantity.evidence_ids
                )
            ):
                return False
            # An independently rekeyed result cannot keep the ORIGINAL
            # measurement's internal provenance on its new floor. Even when
            # its top-level input ID is altered, the signed quantity metadata
            # must still name the same source face and exact material mark.
            metadata = record.quantity.metadata
            if not isinstance(metadata, Mapping):
                return False
            owner_fields = {
                "canonical_floor_id": record.canonical_floor_id,
                "physical_floor_surface_id": record.physical_floor_surface_id,
                "source_room_face_record_id": record.source_room_face_record_id,
                "source_dimension_page_id": record.source_dimension_page_id,
                "finish_occurrence_record_id": record.occurrence_record_id,
                "finish_occurrence_evidence_id": record.occurrence_evidence_id,
                "finish_definition_record_id": record.definition_record_id,
                "finish_code": record.finish_code,
                "support_snapshot_id": record.support_snapshot_id,
            }
            if (
                metadata.get("inclusion_status") != "INCLUSION"
                or any(metadata.get(key) != expected
                    for key, expected in owner_fields.items())
                or record.occurrence_evidence_id not in record.quantity.evidence_ids
            ):
                return False
            return all(
                type(getattr(record, field, None)) is str
                and bool(getattr(record, field))
                and getattr(record, field) == getattr(record, field).strip()
                and duplicates[field][getattr(record, field)] == 1
                for field in duplicates
            )
        return MappingProxyType({
            record.canonical_floor_id: record
            for record in survivors if unique_owner(record)
        })


def _unique_documented_area_owner_receipts(
    same_view: Sequence[SameViewRoomAreaRecord],
    cross_view: Sequence[CrossViewRoomAreaRecord],
) -> tuple[
    dict[str, CrossViewRoomAreaRecord | SameViewRoomAreaRecord],
    tuple[str, ...],
]:
    """Select only unambiguous source-room areas, preserving producer priority.

    One cross-view documented measurement legitimately supersedes one or more
    supplementary same-view candidates. But two entries from the SAME
    authority claiming one physical source-room face cannot silently overwrite
    each other or mint a floor finish from insertion order.
    """
    def valid(value: object) -> bool:
        return isinstance(value, str) and bool(value) and value == value.strip()

    def grouped(rows):
        out = {}
        for record in rows:
            source_id = getattr(record, "source_room_face_record_id", None)
            if valid(source_id):
                out.setdefault(source_id, []).append(record)
        return out

    supplementary = grouped(same_view)
    authoritative = grouped(cross_view)
    selected = {}
    disputed = set()
    for source_id in sorted(set(supplementary) | set(authoritative)):
        high = authoritative.get(source_id, ())
        low = supplementary.get(source_id, ())
        if len(high) > 1:
            disputed.add(source_id)
        elif high:
            # An independent single source-proven cross-view measurement
            # retains priority over possibly duplicated supplements.
            selected[source_id] = high[0]
        elif len(low) > 1:
            disputed.add(source_id)
        elif low:
            selected[source_id] = low[0]

    # A producer-owned figured area receipt cannot independently authenticate
    # the metric finish quantity of two different physical source rooms.
    # Quarantine both owners rather than choosing first/last or copying area.
    evidence_owners = {}
    for source_id, record in tuple(selected.items()):
        evidence_id = getattr(
            getattr(record, "area_evidence", None), "evidence_id", None
        )
        if not valid(evidence_id):
            disputed.add(source_id)
            del selected[source_id]
            continue
        evidence_owners.setdefault(evidence_id, set()).add(source_id)
    for source_ids in evidence_owners.values():
        if len(source_ids) > 1:
            disputed.update(source_ids)
            for source_id in source_ids:
                selected.pop(source_id, None)

    # Exact source room-label observation and producer receipt identities
    # likewise cannot be owned by two independently quantified room floors.
    # No string/name/geometry similarity is involved in this check.
    for field in ("source_label_observation_ids", "source_label_receipt_ids"):
        receipt_owners = {}
        for source_id, record in tuple(selected.items()):
            raw = getattr(record, field, ()) or ()
            if not isinstance(raw, (tuple, list)):
                disputed.add(source_id)
                continue
            ids = tuple(raw)
            if (
                any(not valid(receipt) for receipt in ids)
                or len(ids) != len(set(ids))
            ):
                disputed.add(source_id)
                continue
            for receipt in ids:
                receipt_owners.setdefault(receipt, set()).add(source_id)
        for source_ids in receipt_owners.values():
            if len(source_ids) > 1:
                disputed.update(source_ids)
    # Different physical source faces must NOT claim the same original room.
    # A duplicated physical_room_id with distinct source-room face receipts
    # cannot be resolved by insertion order or a finish/material code. Retain
    # unrelated physically unique room measurements unchanged.
    physical_owners = {}
    for source_id, record in selected.items():
        physical_room_id = getattr(record, "physical_room_id", None)
        if not valid(physical_room_id):
            disputed.add(source_id)
            continue
        physical_owners.setdefault(physical_room_id, set()).add(source_id)
    for owners in physical_owners.values():
        if len(owners) > 1:
            disputed.update(owners)
    for source_id in disputed:
        selected.pop(source_id, None)
    return selected, tuple(sorted(disputed))


def _quarantine_reused_floor_finish_occurrences(
    records: Sequence[CrossViewFloorFinishRecord],
) -> tuple[tuple[CrossViewFloorFinishRecord, ...], tuple[str, ...]]:
    """Withhold contested original material marks before any FIRM quantity.

    A producer occurrence ID and its original text/ink evidence ID are
    independent owner identities. Two rekeyed occurrence IDs cannot turn ONE
    original mark into finishes on two distinct physical floor surfaces.
    Keep unrelated measured floors when the source evidence is genuinely
    independent; never select the first or last competing record.
    """
    occurrence_owners: dict[str, set[tuple[str, str]]] = {}
    original_mark_owners: dict[str, set[tuple[str, str]]] = {}
    invalid_floor_ids: set[str] = set()

    def valid(value: object) -> bool:
        return (
            type(value) is str
            and bool(value)
            and value == value.strip()
        )

    for record in records:
        floor_id = record.canonical_floor_id
        physical_id = record.physical_floor_surface_id
        occurrence_id = record.occurrence_record_id
        original_mark_id = record.occurrence_evidence_id
        if (
            not valid(floor_id)
            or not valid(physical_id)
            or not valid(occurrence_id)
            or not valid(original_mark_id)
        ):
            if valid(floor_id):
                invalid_floor_ids.add(floor_id)
            continue
        physical_owner = (floor_id, physical_id)
        occurrence_owners.setdefault(occurrence_id, set()).add(physical_owner)
        original_mark_owners.setdefault(original_mark_id, set()).add(
            physical_owner
        )
        metadata = record.quantity.metadata
        for mark in metadata.get("shared_parent_finish_mark_ids", ()):
            if valid(mark):
                occurrence_owners.setdefault(mark, set()).add(physical_owner)
        for mark in metadata.get("shared_parent_finish_evidence_ids", ()):
            if valid(mark):
                original_mark_owners.setdefault(mark, set()).add(physical_owner)


    disputed_occurrences = {
        original_id
        for original_id, owners in occurrence_owners.items()
        if len(owners) > 1
    }
    disputed_original_marks = {
        original_id
        for original_id, owners in original_mark_owners.items()
        if len(owners) > 1
    }
    def shared_marks_disputed(record):
        metadata = record.quantity.metadata
        return (any(mark in disputed_occurrences for mark in
                    metadata.get("shared_parent_finish_mark_ids", ()))
                or any(mark in disputed_original_marks for mark in
                       metadata.get("shared_parent_finish_evidence_ids", ())))

    surviving = tuple(
        record
        for record in records
        if (
            valid(record.canonical_floor_id)
            and valid(record.physical_floor_surface_id)
            and valid(record.occurrence_record_id)
            and valid(record.occurrence_evidence_id)
            and record.canonical_floor_id not in invalid_floor_ids
            and record.occurrence_record_id not in disputed_occurrences
            and record.occurrence_evidence_id not in disputed_original_marks
            and not shared_marks_disputed(record)
        )
    )
    unresolved = tuple(sorted({
        record.canonical_floor_id
        for record in records
        if (
            valid(record.canonical_floor_id)
            and (
                record.canonical_floor_id in invalid_floor_ids
                or not valid(record.physical_floor_surface_id)
                or not valid(record.occurrence_record_id)
                or not valid(record.occurrence_evidence_id)
                or record.occurrence_record_id in disputed_occurrences
                or record.occurrence_evidence_id in disputed_original_marks
                or shared_marks_disputed(record)
            )
        )
    }))
    return surviving, unresolved

class CrossViewFloorFinishProducer:
    def __init__(
        self,
        *,
        source: SourceVisibilityProducer,
        room_areas: Optional[CrossViewRoomAreaResult],
        floors: LiveCanonicalFloorSurfaceComposition,
        same_view_room_areas: Optional[SameViewRoomAreaResult] = None,
        correspondence_records: Optional[Sequence[Any]] = None,
        require_registered_cross_sheet: bool = False,
        _physical_plan_page_ids: tuple[str, ...] = (),
        _seal: object = None,
    ) -> None:
        if _seal is not _PRODUCER_SEAL:
            raise TypeError(
                "CrossViewFloorFinishProducer must be obtained from from_source()"
            )
        if type(source) is not SourceVisibilityProducer:
            raise TypeError("source must be exact SourceVisibilityProducer")
        if room_areas is not None and type(room_areas) is not CrossViewRoomAreaResult:
            raise TypeError("room_areas must be CrossViewRoomAreaResult or None")
        if (
            same_view_room_areas is not None
            and type(same_view_room_areas) is not SameViewRoomAreaResult
        ):
            raise TypeError(
                "same_view_room_areas must be SameViewRoomAreaResult or None"
            )
        if room_areas is None and same_view_room_areas is None:
            raise ValueError("at least one documented room-area result is required")
        if type(floors) is not LiveCanonicalFloorSurfaceComposition:
            raise TypeError(
                "floors must be LiveCanonicalFloorSurfaceComposition"
            )
        self._source = source
        self._room_areas = room_areas
        self._same_view_room_areas = same_view_room_areas
        self._floors = floors
        self._correspondence_records = tuple(correspondence_records or ())
        if type(require_registered_cross_sheet) is not bool:
            raise ValueError("registered cross-sheet mode must be an explicit boolean")
        self._require_registered_cross_sheet = require_registered_cross_sheet
        self._physical_plan_page_ids = _physical_plan_page_ids

    @classmethod
    def from_source(
        cls,
        *,
        source: SourceVisibilityProducer,
        room_areas: Optional[CrossViewRoomAreaResult],
        floors: LiveCanonicalFloorSurfaceComposition,
        same_view_room_areas: Optional[SameViewRoomAreaResult] = None,
        correspondence_records: Optional[Sequence[Any]] = None,
        page_ids: Optional[Sequence[str]] = None,
        require_registered_cross_sheet: bool = False,
    ) -> "CrossViewFloorFinishProducer":
        return cls(
            source=source,
            room_areas=room_areas,
            floors=floors,
            same_view_room_areas=same_view_room_areas,
            correspondence_records=correspondence_records,
            require_registered_cross_sheet=require_registered_cross_sheet,
            _physical_plan_page_ids=tuple(sorted(set(page_ids), key=int)) if page_ids else (),
            _seal=_PRODUCER_SEAL,
        )

    @classmethod
    def for_source_owned_plan_view_shadow(
        cls,
        *,
        source: SourceVisibilityProducer,
        room_areas: Optional[CrossViewRoomAreaResult],
        floors: LiveCanonicalFloorSurfaceComposition,
        page_ids: Sequence[str],
        same_view_room_areas: Optional[SameViewRoomAreaResult] = None,
        correspondence_records: Optional[Sequence[Any]] = None,
    ) -> "CrossViewFloorFinishProducer":
        """Explicit consumer of source-owned plan products; commercial default untouched."""
        if (
            not isinstance(page_ids, (tuple, list))
            or not page_ids
            or any(
                type(page) is not str or not page.isdecimal()
                or int(page) <= 0 or str(int(page)) != page
                for page in page_ids
            )
        ):
            raise ValueError("page_ids must be nonempty canonical page IDs")
        return cls(
            source=source,
            room_areas=room_areas,
            floors=floors,
            same_view_room_areas=same_view_room_areas,
            correspondence_records=correspondence_records,
            _physical_plan_page_ids=tuple(sorted(set(page_ids), key=int)),
            _seal=_PRODUCER_SEAL,
        )

    def publish(self, *, material_session=None) -> CrossViewFloorFinishResult:
        # Same-view documented area is supplemental. Preserve established
        # cross-view authority for a source room when both producers resolve,
        # exactly as the live room-area bridge does.
        area_by_source_room, disputed_area_source_ids = (
            _unique_documented_area_owner_receipts(
                self._same_view_room_areas.records
                if self._same_view_room_areas is not None else (),
                self._room_areas.records
                if self._room_areas is not None else (),
            )
        )
        area_records = tuple(
            area_by_source_room[key]
            for key in sorted(area_by_source_room)
        )
        disputed_area_records = tuple(
            record
            for record in (
                *(self._room_areas.records if self._room_areas is not None else ()),
                *(
                    self._same_view_room_areas.records
                    if self._same_view_room_areas is not None
                    else ()
                ),
            )
            if getattr(record, "source_room_face_record_id", None)
            in disputed_area_source_ids
        )
        unresolved_disputed_area_floors = {
            floor.canonical_floor_id
            for floor in self._floors.floors
            if floor.source_room_face_record_id in disputed_area_source_ids
        }
        if not area_records and not disputed_area_records:
            return CrossViewFloorFinishResult(
                status=EvidenceResolutionStatus.ABSTAINED,
                reason_codes=(CROSS_VIEW_FLOOR_FINISH_UNAVAILABLE,),
                records=(),
                unresolved_canonical_floor_ids=tuple(sorted(
                    unresolved_disputed_area_floors
                )),
            )

        document_ids: set[str] = set()
        revision_ids: set[str] = set()
        source_hashes: set[str] = set()
        for record in area_records or disputed_area_records:
            metadata = (
                record.area_evidence.metadata
                if isinstance(record.area_evidence.metadata, Mapping)
                else {}
            )
            document_id = _clean(record.area_evidence.document_id)
            revision = _clean(metadata.get("room_revision_id"))
            source_hash = _clean(metadata.get("source_sha256")).lower()
            if document_id:
                document_ids.add(document_id)
            if revision:
                revision_ids.add(revision)
            if source_hash:
                source_hashes.add(source_hash)
        if (
            len(document_ids) != 1
            or len(revision_ids) != 1
            or len(source_hashes) != 1
        ):
            return CrossViewFloorFinishResult(
                status=EvidenceResolutionStatus.CONFLICT,
                reason_codes=(CROSS_VIEW_FLOOR_FINISH_LINEAGE_CONFLICT,),
                records=(),
                unresolved_canonical_floor_ids=tuple(
                    sorted(
                        floor.canonical_floor_id
                        for floor in self._floors.floors
                    )
                ),
            )

        document_id = next(iter(document_ids))
        revision_id = next(iter(revision_ids))
        published = self._source.published_snapshot_for_revision(revision_id)
        if (
            published is None
            or published.revision.document_id != document_id
            or published.revision.revision_id != revision_id
            or published.revision.source_sha256.lower() != next(iter(source_hashes))
        ):
            return CrossViewFloorFinishResult(
                status=EvidenceResolutionStatus.CONFLICT,
                reason_codes=(CROSS_VIEW_FLOOR_FINISH_LINEAGE_CONFLICT,),
                records=(),
                unresolved_canonical_floor_ids=tuple(
                    sorted(
                        floor.canonical_floor_id
                        for floor in self._floors.floors
                    )
                ),
            )

        if material_session is not None and not self._physical_plan_page_ids:
            from pb_section_material_session import SectionMaterialSession
            if type(material_session) is not SectionMaterialSession:
                raise TypeError("original material session required")
            material_producer = material_session.producer_for(
                self._source, revision_id, published.snapshot.snapshot_id)
        else:
            material_producer = (
                SourceMaterialSemanticProducer.for_physical_plan_view_shadow(
                    self._source, page_ids=self._physical_plan_page_ids
                )
                if self._physical_plan_page_ids else
                SourceMaterialSemanticProducer.from_source_visibility_producer(
                    self._source
                )
            )
        material_authority = material_producer.publish(revision_id)
        occurrence_results = material_producer.published_occurrence_results()
        cursor_foreign_page_ids = getattr(
            material_producer, "_cursor_foreign_page_ids", ()
        )
        cursor_schedule_negatives = getattr(
            material_producer, "_cursor_schedule_or_legend_negatives", ()
        )
        if cursor_foreign_page_ids or cursor_schedule_negatives:
            try:
                from pb_cursor_raster_source_recognition_runtime import (
                    cursor_filter_material_occurrence_results,
                )
                occurrence_results = cursor_filter_material_occurrence_results(
                    occurrence_results,
                    foreign_page_ids=cursor_foreign_page_ids,
                    schedule_or_legend_negatives=cursor_schedule_negatives,
                )
            except ImportError:
                pass
        page_occurrences = _PublicationPageOccurrences(occurrence_results)

        records: list[CrossViewFloorFinishRecord] = []
        unresolved: set[str] = set(unresolved_disputed_area_floors)
        open_plan_section_handoffs: list[dict[str, Any]] = []
        conflict = bool(disputed_area_source_ids)

        # Cross-view fallback: a floor-finish plan may carry the room label and
        # finish code separately from the figured-dimension view that measured
        # the room. Bind only through exact native source ownership: one unique
        # documented-room label, one authenticated FLOOR_FINISH_PLAN viewport,
        # and one material occurrence in the exact same native block.
        by_label: dict[
            str,
            list[CrossViewRoomAreaRecord | SameViewRoomAreaRecord],
        ] = {}
        for area_record in area_records:
            label = _norm(area_record.room_label)
            if label:
                by_label.setdefault(label, []).append(area_record)
        unique_area_by_label = {
            label: rows[0]
            for label, rows in by_label.items()
            if len(rows) == 1
        }

        cross_view_candidates: dict[
            str,
            list[
                tuple[
                    SourceMaterialOccurrenceRecord,
                    SourceMaterialDefinitionRecord,
                    object,
                    object,
                ]
            ],
        ] = {}
        floor_finish_viewports = (
            _source_owned_floor_finish_viewports(
                material_producer,
                published=published,
                permitted_page_ids=self._physical_plan_page_ids,
            )
            if self._physical_plan_page_ids else
            _floor_finish_viewports(
                self._source, revision_id=revision_id,
            )
        )
        if floor_finish_viewports and unique_area_by_label:
            support_page_ids = tuple(
                sorted({page_id for page_id, _viewport_id in floor_finish_viewports})
            )
            trusted_labels = _trusted_room_labels_for_pages(
                self._source,
                revision_id=revision_id,
                page_ids=support_page_ids,
                candidate_labels=tuple(unique_area_by_label),
            )
            label_lines_by_view: dict[tuple[str, str], list[tuple[object, str]]] = {}
            for (page_id, viewport_id), viewport_bbox in floor_finish_viewports.items():
                for line in trusted_labels.get(page_id, ()):
                    label = _norm(line.text)
                    if (
                        label not in unique_area_by_label
                        or not _bbox_fully_inside(line.bbox, viewport_bbox)
                    ):
                        continue
                    label_lines_by_view.setdefault(
                        (page_id, viewport_id),
                        [],
                    ).append((line, label))

            for result in occurrence_results:
                if (
                    result.status is not EvidenceResolutionStatus.CORROBORATED
                    or not result.scope_complete
                ):
                    continue
                for occurrence in result.records:
                    key = (
                        _clean(occurrence.page_id),
                        _clean(occurrence.viewport_id),
                    )
                    viewport_bbox = floor_finish_viewports.get(key)
                    if (
                        viewport_bbox is None
                        or occurrence.semantic_finish not in _FLOOR_FINISH_SEMANTICS
                        or not _bbox_fully_inside(
                            occurrence.bbox_pdf_pts,
                            viewport_bbox,
                        )
                    ):
                        continue
                    definition_result = material_authority.resolve_definition(
                        SourceMaterialDefinitionSelector(
                            document_id=occurrence.document_id,
                            revision_id=occurrence.revision_id,
                            source_sha256=occurrence.source_sha256,
                            snapshot_id=occurrence.snapshot_id,
                            code=occurrence.code,
                        )
                    )
                    definition = definition_result.record
                    if (
                        definition_result.status
                        is not EvidenceResolutionStatus.CORROBORATED
                        or definition is None
                        or occurrence.snapshot_id != published.snapshot.snapshot_id
                        or definition.snapshot_id != published.snapshot.snapshot_id
                        or definition.record_id != occurrence.definition_record_id
                        or definition.semantic_finish != occurrence.semantic_finish
                        or not _definition_is_floor_finish(definition)
                    ):
                        continue
                    occurrence_line = _cross_view_occurrence_line(
                        self._source,
                        revision_id=revision_id,
                        occurrence=occurrence,
                    )
                    if occurrence_line is None:
                        continue
                    same_block_labels = [
                        (line, label)
                        for line, label in label_lines_by_view.get(key, ())
                        if (
                            line.source_partition_id
                            == occurrence_line.source_partition_id
                            and line.block_no == occurrence_line.block_no
                        )
                    ]
                    labels = {label for _line, label in same_block_labels}
                    if len(labels) != 1:
                        if len(labels) > 1:
                            conflict = True
                        continue
                    label = next(iter(labels))
                    matching_label_lines = [
                        line
                        for line, candidate_label in same_block_labels
                        if candidate_label == label
                    ]
                    if len(matching_label_lines) != 1:
                        conflict = True
                        continue
                    area_record = unique_area_by_label[label]
                    cross_view_candidates.setdefault(
                        area_record.physical_room_id,
                        [],
                    ).append(
                        (
                            occurrence,
                            definition,
                            occurrence_line,
                            matching_label_lines[0],
                        )
                    )

        def candidates_on_page(
            page_id: str,
            dimension_box: Sequence[float],
            *,
            native_floor: Polygon | None,
            viewport_id: str | None,
        ) -> list[tuple[SourceMaterialOccurrenceRecord, SourceMaterialDefinitionRecord]]:
            candidates: list[
                tuple[
                    SourceMaterialOccurrenceRecord,
                    SourceMaterialDefinitionRecord,
                ]
            ] = []
            for occurrence in page_occurrences.for_page(
                page_id,
            ):
                if occurrence.semantic_finish not in _FLOOR_FINISH_SEMANTICS:
                    continue
                mark_box = _bbox(occurrence.bbox_pdf_pts)
                if mark_box is None:
                    continue
                if native_floor is not None:
                    if (
                        occurrence.viewport_id != viewport_id
                        or not native_floor.covers(geometry_box(*mark_box))
                    ):
                        continue
                elif not _bbox_fully_inside(mark_box, dimension_box):
                    continue
                definition_result = material_authority.resolve_definition(
                    SourceMaterialDefinitionSelector(
                        document_id=occurrence.document_id,
                        revision_id=occurrence.revision_id,
                        source_sha256=occurrence.source_sha256,
                        snapshot_id=occurrence.snapshot_id,
                        code=occurrence.code,
                    )
                )
                definition = definition_result.record
                if (
                    definition_result.status
                    is not EvidenceResolutionStatus.CORROBORATED
                    or definition is None
                    or occurrence.snapshot_id != published.snapshot.snapshot_id
                    or definition.snapshot_id != published.snapshot.snapshot_id
                    or definition.record_id != occurrence.definition_record_id
                    or definition.semantic_finish != occurrence.semantic_finish
                    or not _definition_is_floor_finish(definition)
                ):
                    continue
                candidates.append((occurrence, definition))

            return candidates

        bind_work: list[tuple[Any, bool]] = [
            (record, True) for record in area_records
        ]
        seen_area_ids = {id(record) for record in area_records}
        for record in disputed_area_records:
            if id(record) not in seen_area_ids:
                bind_work.append((record, False))
                seen_area_ids.add(id(record))

        for area_record, allow_unique_bind in bind_work:
            floor = _matching_floor(self._floors, area_record)
            if floor is None:
                floor = _matching_parent_floor_for_section_gate(
                    self._floors, area_record,
                )
                allow_unique_bind = False
                if floor is None:
                    expected = _expected_floor_id(
                        document_id=area_record.area_evidence.document_id,
                        physical_room_id=area_record.physical_room_id,
                    )
                    unresolved.add(expected)
                    continue
            box = _dimension_box(area_record)
            if box is None:
                unresolved.add(floor.canonical_floor_id)
                continue

            dimension_page = area_record.source_dimension_page_id
            same_sheet = floor.page_id == dimension_page
            native_floor = _same_sheet_floor_polygon(floor) if same_sheet else None
            if same_sheet and native_floor is None:
                unresolved.add(floor.canonical_floor_id)
                continue
            candidates = candidates_on_page(
                dimension_page, box, native_floor=native_floor, viewport_id=floor.viewport_id,
            )
            if not candidates and not same_sheet:
                native_floor = _same_sheet_floor_polygon(floor)
                if native_floor is not None:
                    # Companion coordinates cannot be interpreted on the floor plan.
                    metadata = area_record.area_evidence.metadata
                    target_box = box
                    if metadata.get("registered_dimension_target_page_id") is not None:
                        target_box = (_bbox(metadata.get("registered_dimension_target_box_pdf_pts"))
                                      if metadata.get("registered_dimension_target_page_id") == floor.page_id else None)
                    if target_box is not None:
                        candidates = candidates_on_page(
                            floor.page_id, target_box, native_floor=native_floor, viewport_id=floor.viewport_id,
                        )

            all_parent_candidates = tuple(candidates)
            candidates = _continuous_parent_finish_candidates(
                candidates, floor=floor, same_sheet=same_sheet,
                native_floor=native_floor)
            repeated_parent_marks = (
                all_parent_candidates if len(all_parent_candidates) > 1
                and len(candidates) == 1 else ()
            )
            binding_mode = "dimension_box"
            support_source_partition_id = ""
            support_block_no = None
            proposed_label = _clean(area_record.room_label)
            parent_shared_labels = tuple(
                sorted(
                    {
                        _clean(other.room_label)
                        for other in area_records
                        if _clean(other.room_label)
                        and (
                            other.physical_room_id == area_record.physical_room_id
                            or other.source_room_face_record_id == area_record.source_room_face_record_id
                        )
                    }
                )
            )
            matched_corr = next(
                (
                    cr
                    for cr in (self._correspondence_records or ())
                    if getattr(cr, "canonical_floor_id", None) == floor.canonical_floor_id
                ),
                None,
            )
            corr_target_box = getattr(matched_corr, "target_box_pdf_pts", None)
            parent_inter_area = None
            parent_total_area = None
            box_inter_area = None
            box_total_area = None
            if (
                not same_sheet
                and corr_target_box is not None
                and len(corr_target_box) == 4
                and native_floor is not None
                and native_floor.is_valid
                and native_floor.area > 0
            ):
                tgt_poly = geometry_box(*corr_target_box)
                if tgt_poly.area > 0:
                    parent_inter_area = native_floor.intersection(tgt_poly.buffer(4.0)).area
                    parent_total_area = native_floor.area
                    box_inter_area = native_floor.intersection(tgt_poly).area
                    box_total_area = tgt_poly.area
            open_plan_section_names = (
                parent_shared_labels
                if len(parent_shared_labels) > 1
                or (
                    parent_inter_area is not None
                    and parent_total_area
                    and (parent_inter_area / parent_total_area) < 0.95
                )
                else ()
            )
            mark_page_ids: list[str] = []
            for pid in (dimension_page, _clean(getattr(floor, "page_id", None))):
                token = _clean(pid)
                if token and token not in mark_page_ids:
                    mark_page_ids.append(token)
            all_page_marks = tuple(
                {
                    "code": occ_item.code,
                    "x": 0.5 * (mark_box[0] + mark_box[2]),
                    "y": 0.5 * (mark_box[1] + mark_box[3]),
                    "page_id": occ_item.page_id,
                }
                for pid in mark_page_ids
                for occ_item in page_occurrences.for_page(pid)
                for mark_box in (_bbox(occ_item.bbox_pdf_pts),)
                if mark_box is not None
            )
            try:
                from pb_cursor_raster_source_recognition_runtime import (
                    cursor_corroborated_figured_area_section_handoff,
                    cursor_extra_codes_for_finish_scope_packet,
                    cursor_finish_scope_packet_from_extractor,
                    cursor_finish_scope_packet_from_pdf_bytes,
                    cursor_finish_scope_packet_from_source,
                    cursor_merge_plan_sheet_finish_marks,
                    cursor_section_not_room_bind_gate,
                    cursor_stamp_source_extra_codes,
                )
            except ImportError:
                cursor_corroborated_figured_area_section_handoff = None
                cursor_extra_codes_for_finish_scope_packet = None
                cursor_finish_scope_packet_from_extractor = None
                cursor_finish_scope_packet_from_pdf_bytes = None
                cursor_finish_scope_packet_from_source = None
                cursor_merge_plan_sheet_finish_marks = None
                cursor_section_not_room_bind_gate = None
                cursor_stamp_source_extra_codes = None
            if cursor_section_not_room_bind_gate is not None:
                occ_codes = (
                    cursor_extra_codes_for_finish_scope_packet(
                        self._source, all_page_marks
                    )
                    if cursor_extra_codes_for_finish_scope_packet is not None
                    else tuple(
                        sorted(
                            {
                                str(row.get("code") or "").strip().upper()
                                for row in all_page_marks
                                if str(row.get("code") or "").strip()
                            }
                        )
                    )
                )
                if cursor_stamp_source_extra_codes is not None:
                    cursor_stamp_source_extra_codes(
                        self._source, extra_codes=occ_codes
                    )
                if cursor_finish_scope_packet_from_source is not None:
                    pkt = cursor_finish_scope_packet_from_source(
                        self._source,
                        source_bytes=_cross_view_source_bytes(
                            self._source, floor.revision_id,
                        ),
                        extra_codes=occ_codes or None,
                    )
                else:
                    extractor = getattr(self._source, "_extractor", None) or getattr(
                        getattr(self._source, "_producer", None), "_extractor", None
                    )
                    pkt = (
                        cursor_finish_scope_packet_from_extractor(extractor)
                        if extractor is not None and cursor_finish_scope_packet_from_extractor is not None
                        else {}
                    )
                    if (
                        (not isinstance(pkt, Mapping) or not pkt.get("label_rows"))
                        and cursor_finish_scope_packet_from_pdf_bytes is not None
                    ):
                        pkt = cursor_finish_scope_packet_from_pdf_bytes(
                            _cross_view_source_bytes(
                                self._source, floor.revision_id,
                            ),
                            extra_codes=occ_codes or None,
                        )
                if not isinstance(pkt, Mapping):
                    pkt = {}
                merged_marks = (
                    cursor_merge_plan_sheet_finish_marks(
                        pkt.get("plan_sheet_finish_marks"),
                        all_page_marks,
                    )
                    if cursor_merge_plan_sheet_finish_marks is not None
                    else (pkt.get("plan_sheet_finish_marks") or all_page_marks)
                )
                gate = cursor_section_not_room_bind_gate(
                    proposed_room_label=proposed_label,
                    section_label_tokens=open_plan_section_names,
                    title_strip_label_tokens=pkt.get("title_strip_room_names") or (),
                    marks=merged_marks,
                    box=box,
                    candidate_count=len(candidates),
                    parent_intersection_area=parent_inter_area,
                    parent_area=parent_total_area,
                    box_intersection_area=box_inter_area,
                    box_area=box_total_area,
                    wall_bounded_polygon_pdf_pts=floor.polygon_pdf_pts,
                    target_box_pdf_pts=corr_target_box,
                    label_rows=pkt.get("label_rows") or (),
                    parent_page_id=getattr(floor, "page_id", None),
                    hatch_tick_regions=pkt.get("hatch_tick_regions") or (),
                    white_background_fill_receipts=pkt.get(
                        "white_background_fill_receipts"
                    )
                    or (),
                    plan_sheet_mm_dimension_tokens=pkt.get(
                        "plan_sheet_mm_dimension_tokens"
                    )
                    or (),
                    same_native_block_dimension_tokens=pkt.get(
                        "same_native_block_dimension_tokens"
                    )
                    or (),
                    false_internal_wall_assumption_faces=pkt.get(
                        "false_internal_wall_assumption_faces"
                    )
                    or (),
                    section_transition_gaps_pdf_pts=pkt.get(
                        "section_transition_gaps_pdf_pts"
                    )
                    or (),
                    label_parent_box_pages=pkt.get("label_parent_box_pages") or (),
                    same_native_block_label_code_pairs=pkt.get(
                        "same_native_block_label_code_pairs"
                    )
                    or (),
                    annotation_thin_runs_pdf_pts=pkt.get(
                        "annotation_thin_runs_pdf_pts"
                    )
                    or (),
                    overlapping_raster_tile_faces_pdf_pts=pkt.get(
                        "overlapping_raster_tile_faces_pdf_pts"
                    )
                    or (),
                    native_vector_overlay_pdf_pts=pkt.get(
                        "native_vector_overlay_pdf_pts"
                    )
                    or (),
                    raster_vector_registration_receipts=pkt.get(
                        "raster_vector_registration_receipts"
                    )
                    or (),
                    internal_raster_wall_segments_pdf_pts=pkt.get(
                        "internal_raster_wall_segments_pdf_pts"
                    )
                    or (),
                    raster_t_junctions_pdf_pts=pkt.get(
                        "raster_t_junctions_pdf_pts"
                    )
                    or (),
                    raster_corner_junctions_pdf_pts=pkt.get(
                        "raster_corner_junctions_pdf_pts"
                    )
                    or (),
                    raster_thickness_steps_pt=pkt.get(
                        "raster_thickness_steps_pt"
                    )
                    or (),
                    double_line_vs_drafting_faces_pdf_pts=pkt.get(
                        "double_line_vs_drafting_faces_pdf_pts"
                    )
                    or (),
                    isolated_raster_piers_pdf_pts=pkt.get(
                        "isolated_raster_piers_pdf_pts"
                    )
                    or (),
                    angled_raster_boundaries_pdf_pts=pkt.get(
                        "angled_raster_boundaries_pdf_pts"
                    )
                    or (),
                    competing_raster_perimeter_clusters=pkt.get(
                        "competing_raster_perimeter_clusters"
                    )
                    or (),
                    raster_coverage_discontinuities_pdf_pts=pkt.get(
                        "raster_coverage_discontinuities_pdf_pts"
                    )
                    or (),
                    unresolved_raster_wall_segment_receipts=pkt.get(
                        "unresolved_raster_wall_segment_receipts"
                    )
                    or (),
                    raster_doorway_interruptions_pdf_pts=pkt.get(
                        "raster_doorway_interruptions_pdf_pts"
                    )
                    or (),
                    raster_window_frame_linework_pdf_pts=pkt.get(
                        "raster_window_frame_linework_pdf_pts"
                    )
                    or (),
                    raster_door_leaf_or_swing_pdf_pts=pkt.get(
                        "raster_door_leaf_or_swing_pdf_pts"
                    )
                    or (),
                    raster_slider_tracks_pdf_pts=pkt.get(
                        "raster_slider_tracks_pdf_pts"
                    )
                    or (),
                    raster_damaged_ink_pdf_pts=pkt.get(
                        "raster_damaged_ink_pdf_pts"
                    )
                    or (),
                    raster_shared_pier_adjacent_openings_pdf_pts=pkt.get(
                        "raster_shared_pier_adjacent_openings_pdf_pts"
                    )
                    or (),
                    raster_topology_only_doorway_closures_pdf_pts=pkt.get(
                        "raster_topology_only_doorway_closures_pdf_pts"
                    )
                    or (),
                    raster_room_perimeter_gaps_pdf_pts=pkt.get(
                        "raster_room_perimeter_gaps_pdf_pts"
                    )
                    or (),
                    raster_styles_retained=pkt.get("raster_styles_retained") or (),
                    section_registration_handoffs=pkt.get(
                        "section_registration_handoffs"
                    )
                    or (),
                    max_inside_face_candidates=pkt.get(
                        "max_inside_face_candidates"
                    )
                    or (),
                    raster_wall_band_faces_pdf_pts=pkt.get(
                        "raster_wall_band_faces_pdf_pts"
                    )
                    or (),
                    wall_vs_annotation_receipts=pkt.get(
                        "wall_vs_annotation_receipts"
                    )
                    or (),
                    raster_short_returns_pdf_pts=pkt.get(
                        "raster_short_returns_pdf_pts"
                    )
                    or (),
                    raster_interrupted_faces_pdf_pts=pkt.get(
                        "raster_interrupted_faces_pdf_pts"
                    )
                    or (),
                    raster_genuine_wall_gaps_pdf_pts=pkt.get(
                        "raster_genuine_wall_gaps_pdf_pts"
                    )
                    or (),
                    raster_budget_receipts=pkt.get("raster_budget_receipts")
                    or (),
                    protected_quantity_retention_receipts=pkt.get(
                        "protected_quantity_retention_receipts"
                    )
                    or (),
                    raster_max_handoff_receipts=pkt.get(
                        "raster_max_handoff_receipts"
                    )
                    or (),
                    raster_colour_receipts=pkt.get("raster_colour_receipts")
                    or (),
                    raster_snap_receipts=pkt.get("raster_snap_receipts") or (),
                    raster_non_wall_loop_receipts=pkt.get(
                        "raster_non_wall_loop_receipts"
                    )
                    or (),
                    raster_one_hop_receipts=pkt.get("raster_one_hop_receipts")
                    or (),
                    raster_ranking_receipts=pkt.get("raster_ranking_receipts")
                    or (),
                    raster_opening_host_receipts=pkt.get(
                        "raster_opening_host_receipts"
                    )
                    or (),
                    raster_assumed_receipts=pkt.get("raster_assumed_receipts")
                    or (),
                    raster_title_block_scale_receipts=pkt.get(
                        "raster_title_block_scale_receipts"
                    )
                    or (),
                    raster_competing_scale_receipts=pkt.get(
                        "raster_competing_scale_receipts"
                    )
                    or (),
                    raster_hosted_opening_receipts=pkt.get(
                        "raster_hosted_opening_receipts"
                    )
                    or (),
                    raster_canonical_translation_receipts=pkt.get(
                        "raster_canonical_translation_receipts"
                    )
                    or (),
                    raster_gold_receipts=pkt.get("raster_gold_receipts") or (),
                    raster_tie_break_receipts=pkt.get(
                        "raster_tie_break_receipts"
                    )
                    or (),
                    raster_wall_candidate_status_receipts=pkt.get(
                        "raster_wall_candidate_status_receipts"
                    )
                    or (),
                    raster_filename_receipts=pkt.get(
                        "raster_filename_receipts"
                    )
                    or (),
                    raster_detection_receipts=pkt.get(
                        "raster_detection_receipts"
                    )
                    or (),
                    raster_ai_output_receipts=pkt.get(
                        "raster_ai_output_receipts"
                    )
                    or (),
                    raster_abstain_receipts=pkt.get(
                        "raster_abstain_receipts"
                    )
                    or (),
                    raster_room_face_receipts=pkt.get(
                        "raster_room_face_receipts"
                    )
                    or (),
                    raster_shadow_topology_receipts=pkt.get(
                        "raster_shadow_topology_receipts"
                    )
                    or (),
                    raster_second_vocabulary_receipts=pkt.get(
                        "raster_second_vocabulary_receipts"
                    )
                    or (),
                    raster_retained_candidate_receipts=pkt.get(
                        "raster_retained_candidate_receipts"
                    )
                    or (),
                    raster_second_schema_receipts=pkt.get(
                        "raster_second_schema_receipts"
                    )
                    or (),
                    raster_evidence_contract_receipts=pkt.get(
                        "raster_evidence_contract_receipts"
                    )
                    or (),
                    raster_second_graph_receipts=pkt.get(
                        "raster_second_graph_receipts"
                    )
                    or (),
                    raster_source_identity_receipts=pkt.get(
                        "raster_source_identity_receipts"
                    )
                    or (),
                    raster_wall_over_opening_receipts=pkt.get(
                        "raster_wall_over_opening_receipts"
                    )
                    or (),
                    raster_primitive_provenance_receipts=pkt.get(
                        "raster_primitive_provenance_receipts"
                    )
                    or (),
                    raster_endpoint_id_receipts=pkt.get(
                        "raster_endpoint_id_receipts"
                    )
                    or (),
                    raster_negative_retention_receipts=pkt.get(
                        "raster_negative_retention_receipts"
                    )
                    or (),
                    raster_proximity_bind_receipts=pkt.get(
                        "raster_proximity_bind_receipts"
                    )
                    or (),
                    raster_typical_default_receipts=pkt.get(
                        "raster_typical_default_receipts"
                    )
                    or (),
                    raster_gap_arc_tag_receipts=pkt.get(
                        "raster_gap_arc_tag_receipts"
                    )
                    or (),
                    raster_threshold_tune_receipts=pkt.get(
                        "raster_threshold_tune_receipts"
                    )
                    or (),
                    raster_commercial_row_receipts=pkt.get(
                        "raster_commercial_row_receipts"
                    )
                    or (),
                    raster_live_prediction_receipts=pkt.get(
                        "raster_live_prediction_receipts"
                    )
                    or (),
                    raster_furniture_loop_receipts=pkt.get(
                        "raster_furniture_loop_receipts"
                    )
                    or (),
                    raster_extract_pdf_receipts=pkt.get(
                        "raster_extract_pdf_receipts"
                    )
                    or (),
                    raster_table_role_receipts=pkt.get(
                        "raster_table_role_receipts"
                    )
                    or (),
                    raster_grid_role_receipts=pkt.get(
                        "raster_grid_role_receipts"
                    )
                    or (),
                    raster_glazing_role_receipts=pkt.get(
                        "raster_glazing_role_receipts"
                    )
                    or (),
                    raster_gap_width_receipts=pkt.get(
                        "raster_gap_width_receipts"
                    )
                    or (),
                    raster_dimension_role_receipts=pkt.get(
                        "raster_dimension_role_receipts"
                    )
                    or (),
                    raster_hatch_tick_receipts=pkt.get(
                        "raster_hatch_tick_receipts"
                    )
                    or (),
                    raster_count_area_default_receipts=pkt.get(
                        "raster_count_area_default_receipts"
                    )
                    or (),
                    raster_one_number_callout_receipts=pkt.get(
                        "raster_one_number_callout_receipts"
                    )
                    or (),
                    raster_user_approved_height_receipts=pkt.get(
                        "raster_user_approved_height_receipts"
                    )
                    or (),
                    raster_signed_output_receipts=pkt.get(
                        "raster_signed_output_receipts"
                    )
                    or (),
                    raster_truth_separation_receipts=pkt.get(
                        "raster_truth_separation_receipts"
                    )
                    or (),
                    raster_unnamed_default_height_receipts=pkt.get(
                        "raster_unnamed_default_height_receipts"
                    )
                    or (),
                    raster_scorer_tolerance_receipts=pkt.get(
                        "raster_scorer_tolerance_receipts"
                    )
                    or (),
                    raster_development_score_receipts=pkt.get(
                        "raster_development_score_receipts"
                    )
                    or (),
                    raster_benchmark_mapping_receipts=pkt.get(
                        "raster_benchmark_mapping_receipts"
                    )
                    or (),
                    raster_shared_segment_receipts=pkt.get(
                        "raster_shared_segment_receipts"
                    )
                    or (),
                    raster_length_discard_receipts=pkt.get(
                        "raster_length_discard_receipts"
                    )
                    or (),
                    raster_owned_height_receipts=pkt.get(
                        "raster_owned_height_receipts"
                    )
                    or (),
                    raster_one_sided_host_receipts=pkt.get(
                        "raster_one_sided_host_receipts"
                    )
                    or (),
                    raster_orientation_conflict_receipts=pkt.get(
                        "raster_orientation_conflict_receipts"
                    )
                    or (),
                    raster_missing_jamb_receipts=pkt.get(
                        "raster_missing_jamb_receipts"
                    )
                    or (),
                    raster_invalid_centerline_receipts=pkt.get(
                        "raster_invalid_centerline_receipts"
                    )
                    or (),
                    raster_identity_mismatch_receipts=pkt.get(
                        "raster_identity_mismatch_receipts"
                    )
                    or (),
                    raster_measurement_input_abstain_receipts=pkt.get(
                        "raster_measurement_input_abstain_receipts"
                    )
                    or (),
                    raster_physical_existence_atom_receipts=pkt.get(
                        "raster_physical_existence_atom_receipts"
                    )
                    or (),
                    raster_tiny_loop_receipts=pkt.get(
                        "raster_tiny_loop_receipts"
                    )
                    or (),
                    raster_unsafe_viewport_receipts=pkt.get(
                        "raster_unsafe_viewport_receipts"
                    )
                    or (),
                    raster_junction_review_receipts=pkt.get(
                        "raster_junction_review_receipts"
                    )
                    or (),
                    raster_dashed_layer_receipts=pkt.get(
                        "raster_dashed_layer_receipts"
                    )
                    or (),
                    raster_scale_binding_receipts=pkt.get(
                        "raster_scale_binding_receipts"
                    )
                    or (),
                    raster_dangling_end_receipts=pkt.get(
                        "raster_dangling_end_receipts"
                    )
                    or (),
                    raster_stale_conflict_receipts=pkt.get(
                        "raster_stale_conflict_receipts"
                    )
                    or (),
                    raster_typical_door_width_receipts=pkt.get(
                        "raster_typical_door_width_receipts"
                    )
                    or (),
                    raster_generic_figured_dimension_receipts=pkt.get(
                        "raster_generic_figured_dimension_receipts"
                    )
                    or (),
                    raster_l_corner_endpoint_receipts=pkt.get(
                        "raster_l_corner_endpoint_receipts"
                    )
                    or (),
                    raster_two_wall_host_receipts=pkt.get(
                        "raster_two_wall_host_receipts"
                    )
                    or (),
                    raster_graphic_scale_bar_receipts=pkt.get(
                        "raster_graphic_scale_bar_receipts"
                    )
                    or (),
                    raster_cid_decoded_label_receipts=pkt.get(
                        "raster_cid_decoded_label_receipts"
                    )
                    or (),
                    raster_derived_viewport_receipts=pkt.get(
                        "raster_derived_viewport_receipts"
                    )
                    or (),
                    raster_non_representative_wall_receipts=pkt.get(
                        "raster_non_representative_wall_receipts"
                    )
                    or (),
                    raster_entity_status_disagreement_receipts=pkt.get(
                        "raster_entity_status_disagreement_receipts"
                    )
                    or (),
                    raster_shadow_graph_receipts=pkt.get(
                        "raster_shadow_graph_receipts"
                    )
                    or (),
                    raster_rejected_crossing_receipts=pkt.get(
                        "raster_rejected_crossing_receipts"
                    )
                    or (),
                    raster_unresolved_junction_receipts=pkt.get(
                        "raster_unresolved_junction_receipts"
                    )
                    or (),
                    raster_default_ceiling_height_receipts=pkt.get(
                        "raster_default_ceiling_height_receipts"
                    )
                    or (),
                    raster_jobhub_blocked_row_receipts=pkt.get(
                        "raster_jobhub_blocked_row_receipts"
                    )
                    or (),
                    raster_text_frame_receipts=pkt.get(
                        "raster_text_frame_receipts"
                    )
                    or (),
                    raster_cross_project_authority_receipts=pkt.get(
                        "raster_cross_project_authority_receipts"
                    )
                    or (),
                    raster_stale_signed_receipts=pkt.get(
                        "raster_stale_signed_receipts"
                    )
                    or (),
                    raster_silent_identity_conflict_receipts=pkt.get(
                        "raster_silent_identity_conflict_receipts"
                    )
                    or (),
                    raster_partial_opening_universe_receipts=pkt.get(
                        "raster_partial_opening_universe_receipts"
                    )
                    or (),
                    raster_commit_receipt_bypass_receipts=pkt.get(
                        "raster_commit_receipt_bypass_receipts"
                    )
                    or (),
                    raster_duplicated_nested_json_receipts=pkt.get(
                        "raster_duplicated_nested_json_receipts"
                    )
                    or (),
                    raster_hosted_opening_wall_binding_receipts=pkt.get(
                        "raster_hosted_opening_wall_binding_receipts"
                    )
                    or (),
                    raster_ranking_corroborated_receipts=pkt.get(
                        "raster_ranking_corroborated_receipts"
                    )
                    or (),
                    raster_default_two_point_eight_receipts=pkt.get(
                        "raster_default_two_point_eight_receipts"
                    )
                    or (),
                    raster_w10_takeoff_eligible_receipts=pkt.get(
                        "raster_w10_takeoff_eligible_receipts"
                    )
                    or (),
                    raster_unproven_opening_kind_receipts=pkt.get(
                        "raster_unproven_opening_kind_receipts"
                    )
                    or (),
                    raster_unpublished_source_room_face_receipts=pkt.get(
                        "raster_unpublished_source_room_face_receipts"
                    )
                    or (),
                    raster_missing_host_receipts=pkt.get(
                        "raster_missing_host_receipts"
                    )
                    or (),
                    raster_unproven_frame_receipts=pkt.get(
                        "raster_unproven_frame_receipts"
                    )
                    or (),
                    raster_elevation_frame_area_receipts=pkt.get(
                        "raster_elevation_frame_area_receipts"
                    )
                    or (),
                    raster_diagnostic_substage_receipts=pkt.get(
                        "raster_diagnostic_substage_receipts"
                    )
                    or (),
                    raster_unpublished_room_outline_receipts=pkt.get(
                        "raster_unpublished_room_outline_receipts"
                    )
                    or (),
                    raster_assumed_external_door_height_receipts=pkt.get(
                        "raster_assumed_external_door_height_receipts"
                    )
                    or (),
                    raster_candidate_topology_receipts=pkt.get(
                        "raster_candidate_topology_receipts"
                    )
                    or (),
                    raster_unpublished_finish_definition_receipts=pkt.get(
                        "raster_unpublished_finish_definition_receipts"
                    )
                    or (),
                    raster_incomplete_schedule_receipts=pkt.get(
                        "raster_incomplete_schedule_receipts"
                    )
                    or (),
                    raster_undocumented_raked_pitch_receipts=pkt.get(
                        "raster_undocumented_raked_pitch_receipts"
                    )
                    or (),
                    raster_ceiling_without_independent_frame_receipts=pkt.get(
                        "raster_ceiling_without_independent_frame_receipts"
                    )
                    or (),
                    raster_fill_without_void_receipts=pkt.get(
                        "raster_fill_without_void_receipts"
                    )
                    or (),
                    raster_schedule_type_without_opening_receipts=pkt.get(
                        "raster_schedule_type_without_opening_receipts"
                    )
                    or (),
                    raster_competing_cross_sheet_registration_receipts=pkt.get(
                        "raster_competing_cross_sheet_registration_receipts"
                    )
                    or (),
                    raster_unordered_width_height_receipts=pkt.get(
                        "raster_unordered_width_height_receipts"
                    )
                    or (),
                    raster_plain_floor_area_receipts=pkt.get(
                        "raster_plain_floor_area_receipts"
                    )
                    or (),
                    raster_w5_floor_area_receipts=pkt.get(
                        "raster_w5_floor_area_receipts"
                    )
                    or (),
                    raster_figured_area_receipts=pkt.get(
                        "raster_figured_area_receipts"
                    )
                    or (),
                    raster_w10_deduction_authority_receipts=pkt.get(
                        "raster_w10_deduction_authority_receipts"
                    )
                    or (),
                    raster_w9_topology_receipts=pkt.get(
                        "raster_w9_topology_receipts"
                    )
                    or (),
                    raster_w4_length_receipts=pkt.get(
                        "raster_w4_length_receipts"
                    )
                    or (),
                    raster_w4_thickness_receipts=pkt.get(
                        "raster_w4_thickness_receipts"
                    )
                    or (),
                    raster_finish_under_wall_receipts=pkt.get(
                        "raster_finish_under_wall_receipts"
                    )
                    or (),
                    raster_w10_height_receipts=pkt.get(
                        "raster_w10_height_receipts"
                    )
                    or (),
                    raster_w10_openings_receipts=pkt.get(
                        "raster_w10_openings_receipts"
                    )
                    or (),
                    raster_multiple_snapshot_receipts=pkt.get(
                        "raster_multiple_snapshot_receipts"
                    )
                    or (),
                    raster_w7_host_receipts=pkt.get(
                        "raster_w7_host_receipts"
                    )
                    or (),
                    raster_duplicate_wall_id_receipts=pkt.get(
                        "raster_duplicate_wall_id_receipts"
                    )
                    or (),
                    raster_overlapping_source_segment_receipts=pkt.get(
                        "raster_overlapping_source_segment_receipts"
                    )
                    or (),
                    raster_bare_viewport_level_receipts=pkt.get(
                        "raster_bare_viewport_level_receipts"
                    )
                    or (),
                    raster_physical_identities_receipts=pkt.get(
                        "raster_physical_identities_receipts"
                    )
                    or (),
                    raster_legacy_default_receipts=pkt.get(
                        "raster_legacy_default_receipts"
                    )
                    or (),
                    raster_scale_binding_universe_receipts=pkt.get(
                        "raster_scale_binding_universe_receipts"
                    )
                    or (),
                    raster_default_collector_receipts=pkt.get(
                        "raster_default_collector_receipts"
                    )
                    or (),
                    raster_historical_body_receipts=pkt.get(
                        "raster_historical_body_receipts"
                    )
                    or (),
                    raster_published_count_receipts=pkt.get(
                        "raster_published_count_receipts"
                    )
                    or (),
                    raster_append_only_area_receipts=pkt.get(
                        "raster_append_only_area_receipts"
                    )
                    or (),
                    raster_non_floor_plan_page_receipts=pkt.get(
                        "raster_non_floor_plan_page_receipts"
                    )
                    or (),
                    raster_published_net_wall_receipts=pkt.get(
                        "raster_published_net_wall_receipts"
                    )
                    or (),
                    raster_shadow_hosted_span_receipts=pkt.get(
                        "raster_shadow_hosted_span_receipts"
                    )
                    or (),
                    raster_unsupported_opening_area_receipts=pkt.get(
                        "raster_unsupported_opening_area_receipts"
                    )
                    or (),
                    raster_hosted_evidence_found_receipts=pkt.get(
                        "raster_hosted_evidence_found_receipts"
                    )
                    or (),
                    raster_hosted_evidence_abstained_receipts=pkt.get(
                        "raster_hosted_evidence_abstained_receipts"
                    )
                    or (),
                    raster_opening_provenance_shadow_receipts=pkt.get(
                        "raster_opening_provenance_shadow_receipts"
                    )
                    or (),
                    raster_opening_deduction_readiness_receipts=pkt.get(
                        "raster_opening_deduction_readiness_receipts"
                    )
                    or (),
                    raster_unwired_wall_net_area_receipts=pkt.get(
                        "raster_unwired_wall_net_area_receipts"
                    )
                    or (),
                    raster_schedule_tag_deduction_receipts=pkt.get(
                        "raster_schedule_tag_deduction_receipts"
                    )
                    or (),
                    raster_w7_hatch_span_unreconciled_receipts=pkt.get(
                        "raster_w7_hatch_span_unreconciled_receipts"
                    )
                    or (),
                    raster_width_without_scale_receipts=pkt.get(
                        "raster_width_without_scale_receipts"
                    )
                    or (),
                    raster_fill_hits_zero_receipts=pkt.get(
                        "raster_fill_hits_zero_receipts"
                    )
                    or (),
                    raster_new_shadow_opening_count_receipts=pkt.get(
                        "raster_new_shadow_opening_count_receipts"
                    )
                    or (),
                    raster_candidate_multi_receipts=pkt.get(
                        "raster_candidate_multi_receipts"
                    )
                    or (),
                    raster_pt_band_pair_receipts=pkt.get(
                        "raster_pt_band_pair_receipts"
                    )
                    or (),
                    raster_gold_free_shadow_receipts=pkt.get(
                        "raster_gold_free_shadow_receipts"
                    )
                    or (),
                    raster_canonical_wall_openings_receipts=pkt.get(
                        "raster_canonical_wall_openings_receipts"
                    )
                    or (),
                    raster_canonical_opening_takeoff_receipts=pkt.get(
                        "raster_canonical_opening_takeoff_receipts"
                    )
                    or (),
                    raster_gold_join_evaluator_receipts=pkt.get(
                        "raster_gold_join_evaluator_receipts"
                    )
                    or (),
                    raster_unsealed_shadow_bundle_receipts=pkt.get(
                        "raster_unsealed_shadow_bundle_receipts"
                    )
                    or (),
                    raster_abstained_takeoff_row_receipts=pkt.get(
                        "raster_abstained_takeoff_row_receipts"
                    )
                    or (),
                    raster_compare_shadow_quantities_receipts=pkt.get(
                        "raster_compare_shadow_quantities_receipts"
                    )
                    or (),
                    raster_migration_extract_pipeline_receipts=pkt.get(
                        "raster_migration_extract_pipeline_receipts"
                    )
                    or (),
                    raster_opening_count_migration_gate_receipts=pkt.get(
                        "raster_opening_count_migration_gate_receipts"
                    )
                    or (),
                    raster_later_boundary_receipts=pkt.get(
                        "raster_later_boundary_receipts"
                    )
                    or (),
                    raster_unreviewed_ai_row_receipts=pkt.get(
                        "raster_unreviewed_ai_row_receipts"
                    )
                    or (),
                    raster_frozen_provider_output_receipts=pkt.get(
                        "raster_frozen_provider_output_receipts"
                    )
                    or (),
                    raster_eligibility_decision_receipts=pkt.get(
                        "raster_eligibility_decision_receipts"
                    )
                    or (),
                    raster_extract_after_seal_receipts=pkt.get(
                        "raster_extract_after_seal_receipts"
                    )
                    or (),
                    raster_legacy_envelope_receipts=pkt.get(
                        "raster_legacy_envelope_receipts"
                    )
                    or (),
                    raster_room_face_takeoff_receipts=pkt.get(
                        "raster_room_face_takeoff_receipts"
                    )
                    or (),
                    raster_analyse_pdf_page_receipts=pkt.get(
                        "raster_analyse_pdf_page_receipts"
                    )
                    or (),
                    raster_ghost_retention_receipts=pkt.get(
                        "raster_ghost_retention_receipts"
                    )
                    or (),
                    raster_page_unit_receipts=pkt.get(
                        "raster_page_unit_receipts"
                    )
                    or (),
                    raster_provisional_authority_receipts=pkt.get(
                        "raster_provisional_authority_receipts"
                    )
                    or (),
                    raster_dropped_graphic_state_receipts=pkt.get(
                        "raster_dropped_graphic_state_receipts"
                    )
                    or (),
                    raster_ambiguous_room_label_receipts=pkt.get(
                        "raster_ambiguous_room_label_receipts"
                    )
                    or (),
                    raster_two_texts_in_room_receipts=pkt.get(
                        "raster_two_texts_in_room_receipts"
                    )
                    or (),
                    raster_w10_review_state_receipts=pkt.get(
                        "raster_w10_review_state_receipts"
                    )
                    or (),
                    raster_three_room_wall_receipts=pkt.get(
                        "raster_three_room_wall_receipts"
                    )
                    or (),
                    raster_diagnostic_harness_receipts=pkt.get(
                        "raster_diagnostic_harness_receipts"
                    )
                    or (),
                    raster_entity_evidence_receipts=pkt.get(
                        "raster_entity_evidence_receipts"
                    )
                    or (),
                    raster_w2_page_point_receipts=pkt.get(
                        "raster_w2_page_point_receipts"
                    )
                    or (),
                    raster_empty_id_receipts=pkt.get(
                        "raster_empty_id_receipts"
                    )
                    or (),
                    raster_stable_contract_receipts=pkt.get(
                        "raster_stable_contract_receipts"
                    )
                    or (),
                    raster_viewport_bbox_receipts=pkt.get(
                        "raster_viewport_bbox_receipts"
                    )
                    or (),
                    raster_allow_derived_receipts=pkt.get(
                        "raster_allow_derived_receipts"
                    )
                    or (),
                    raster_w9_reconciliation_receipts=pkt.get(
                        "raster_w9_reconciliation_receipts"
                    )
                    or (),
                    raster_w4_double_line_receipts=pkt.get(
                        "raster_w4_double_line_receipts"
                    )
                    or (),
                    raster_unused_room_label_receipts=pkt.get(
                        "raster_unused_room_label_receipts"
                    )
                    or (),
                    raster_fill_hatch_unavailable_receipts=pkt.get(
                        "raster_fill_hatch_unavailable_receipts"
                    )
                    or (),
                    raster_w5_empty_label_receipts=pkt.get(
                        "raster_w5_empty_label_receipts"
                    )
                    or (),
                    raster_diagnostic_payload_receipts=pkt.get(
                        "raster_diagnostic_payload_receipts"
                    )
                    or (),
                    raster_w4_metres_null_receipts=pkt.get(
                        "raster_w4_metres_null_receipts"
                    )
                    or (),
                    raster_w4_representation_receipts=pkt.get(
                        "raster_w4_representation_receipts"
                    )
                    or (),
                    raster_w4_interior_exterior_receipts=pkt.get(
                        "raster_w4_interior_exterior_receipts"
                    )
                    or (),
                    raster_w7_hosted_unreachable_receipts=pkt.get(
                        "raster_w7_hosted_unreachable_receipts"
                    )
                    or (),
                    raster_w5_duplicate_polygon_receipts=pkt.get(
                        "raster_w5_duplicate_polygon_receipts"
                    )
                    or (),
                    raster_w4_continues_as_receipts=pkt.get(
                        "raster_w4_continues_as_receipts"
                    )
                    or (),
                    raster_w6_interior_exterior_receipts=pkt.get(
                        "raster_w6_interior_exterior_receipts"
                    )
                    or (),
                    raster_w4_status_candidate_receipts=pkt.get(
                        "raster_w4_status_candidate_receipts"
                    )
                    or (),
                    raster_w5_page_pts2_receipts=pkt.get(
                        "raster_w5_page_pts2_receipts"
                    )
                    or (),
                    raster_diagnostic_canonical_json_receipts=pkt.get(
                        "raster_diagnostic_canonical_json_receipts"
                    )
                    or (),
                    raster_w8_attach_labels_receipts=pkt.get(
                        "raster_w8_attach_labels_receipts"
                    )
                    or (),
                    raster_w4_non_simple_chain_receipts=pkt.get(
                        "raster_w4_non_simple_chain_receipts"
                    )
                    or (),
                    raster_w5_unbounded_exterior_receipts=pkt.get(
                        "raster_w5_unbounded_exterior_receipts"
                    )
                    or (),
                    raster_w4_chain_blocked_receipts=pkt.get(
                        "raster_w4_chain_blocked_receipts"
                    )
                    or (),
                    raster_w10_id_reuse_receipts=pkt.get(
                        "raster_w10_id_reuse_receipts"
                    )
                    or (),
                    raster_w4_thickness_provisional_receipts=pkt.get(
                        "raster_w4_thickness_provisional_receipts"
                    )
                    or (),
                    raster_w10_floor_area_receipts=pkt.get(
                        "raster_w10_floor_area_receipts"
                    )
                    or (),
                    raster_w10_wall_height_receipts=pkt.get(
                        "raster_w10_wall_height_receipts"
                    )
                    or (),
                    raster_w10_room_height_receipts=pkt.get(
                        "raster_w10_room_height_receipts"
                    )
                    or (),
                    raster_w10_unresolved_endpoints_receipts=pkt.get(
                        "raster_w10_unresolved_endpoints_receipts"
                    )
                    or (),
                    raster_w10_canonical_opening_receipts=pkt.get(
                        "raster_w10_canonical_opening_receipts"
                    )
                    or (),
                    raster_w10_building_receipts=pkt.get(
                        "raster_w10_building_receipts"
                    )
                    or (),
                    raster_w10_level_elevation_receipts=pkt.get(
                        "raster_w10_level_elevation_receipts"
                    )
                    or (),
                    raster_w10_room_number_receipts=pkt.get(
                        "raster_w10_room_number_receipts"
                    )
                    or (),
                    raster_w10_quantity_evidence_receipts=pkt.get(
                        "raster_w10_quantity_evidence_receipts"
                    )
                    or (),
                    raster_w10_level_index_receipts=pkt.get(
                        "raster_w10_level_index_receipts"
                    )
                    or (),
                    raster_w10_canonical_floor_receipts=pkt.get(
                        "raster_w10_canonical_floor_receipts"
                    )
                    or (),
                    raster_w10_canonical_ceiling_receipts=pkt.get(
                        "raster_w10_canonical_ceiling_receipts"
                    )
                    or (),
                    raster_w10_canonical_roof_receipts=pkt.get(
                        "raster_w10_canonical_roof_receipts"
                    )
                    or (),
                    raster_w10_finish_surfaces_receipts=pkt.get(
                        "raster_w10_finish_surfaces_receipts"
                    )
                    or (),
                    raster_w10_space_name_receipts=pkt.get(
                        "raster_w10_space_name_receipts"
                    )
                    or (),
                    raster_w10_canonical_soffit_receipts=pkt.get(
                        "raster_w10_canonical_soffit_receipts"
                    )
                    or (),
                    raster_w10_canonical_column_receipts=pkt.get(
                        "raster_w10_canonical_column_receipts"
                    )
                    or (),
                    raster_w10_live_extraction_receipts=pkt.get(
                        "raster_w10_live_extraction_receipts"
                    )
                    or (),
                    raster_w10_canonical_balcony_receipts=pkt.get(
                        "raster_w10_canonical_balcony_receipts"
                    )
                    or (),
                    raster_w10_canonical_parapet_receipts=pkt.get(
                        "raster_w10_canonical_parapet_receipts"
                    )
                    or (),
                    raster_w10_interior_exterior_receipts=pkt.get(
                        "raster_w10_interior_exterior_receipts"
                    )
                    or (),
                    raster_w10_canonical_balustrade_receipts=pkt.get(
                        "raster_w10_canonical_balustrade_receipts"
                    )
                    or (),
                    raster_w10_canonical_screen_receipts=pkt.get(
                        "raster_w10_canonical_screen_receipts"
                    )
                    or (),
                    raster_w10_ambiguous_host_receipts=pkt.get(
                        "raster_w10_ambiguous_host_receipts"
                    )
                    or (),
                    raster_w10_level_review_receipts=pkt.get(
                        "raster_w10_level_review_receipts"
                    )
                    or (),
                    raster_w10_host_ids_receipts=pkt.get(
                        "raster_w10_host_ids_receipts"
                    )
                    or (),
                    raster_w10_w8_receipts=pkt.get(
                        "raster_w10_w8_receipts"
                    )
                    or (),
                )
                if isinstance(gate, Mapping) and gate.get("skip_unique_bind"):
                    if cursor_corroborated_figured_area_section_handoff is not None:
                        section = cursor_corroborated_figured_area_section_handoff(
                            gate=gate,
                        )
                        if (
                            isinstance(section, Mapping)
                            and section.get(
                                "issue_section_quantity_from_corroborated_figured_area"
                            )
                        ):
                            open_plan_section_handoffs.append(
                                {
                                    "canonical_floor_id": floor.canonical_floor_id,
                                    "proposed_room_label": proposed_label,
                                    **dict(section),
                                    "area_record_normalized_m2": _area_value(area_record),
                                    "measurement_authorized": False,
                                    "commercial_publishable": False,
                                }
                            )
                    unresolved.add(floor.canonical_floor_id)
                    continue
            elif open_plan_section_names and proposed_label in open_plan_section_names:
                unresolved.add(floor.canonical_floor_id)
                continue
            if not allow_unique_bind:
                unresolved.add(floor.canonical_floor_id)
                continue
            if len(candidates) > 1:
                unresolved.add(floor.canonical_floor_id)
                conflict = True
                continue
            if len(candidates) != 1:
                owned = cross_view_candidates.get(area_record.physical_room_id, ())
                unresolved.add(floor.canonical_floor_id)
                if len(owned) > 1:
                    conflict = True
                continue
            occurrence, definition = candidates[0]
            if native_floor is not None and (
                occurrence.page_id != dimension_page
                or not _bbox_fully_inside(occurrence.bbox_pdf_pts, box)
                or any(not _bbox_fully_inside(mark.bbox_pdf_pts, box)
                       for mark, _ in repeated_parent_marks)
            ):
                binding_mode = "finished_floor_polygon"
            if not _source_owned_mark_eligible_for_existing_physical_floor(
                floor=floor,
                occurrence=occurrence,
                source_owned_shadow=bool(self._physical_plan_page_ids),
                require_registered_receipt=self._require_registered_cross_sheet,
                correspondence_records=self._correspondence_records,
                dimension_box=box,
            ):
                unresolved.add(floor.canonical_floor_id)
                continue
            area_value = _area_value(area_record)
            if area_value is None:
                unresolved.add(floor.canonical_floor_id)
                continue
            area_metadata = (
                area_record.area_evidence.metadata
                if isinstance(area_record.area_evidence.metadata, Mapping)
                else {}
            )
            figured_dimension_ids = tuple(
                sorted(
                    {
                        _clean(value)
                        for value in (
                            area_metadata.get("figured_dimension_ids") or ()
                        )
                        if _clean(value)
                    }
                )
            )
            if len(figured_dimension_ids) != 2:
                unresolved.add(floor.canonical_floor_id)
                continue

            evidence_ids = tuple(
                dict.fromkeys(
                    (
                        *(
                            _clean(value)
                            for value in floor.evidence_ids
                            if _clean(value)
                        ),
                        area_record.area_evidence.evidence_id,
                        occurrence.source_evidence_id,
                        *(mark.source_evidence_id for mark, _ in repeated_parent_marks),
                        *definition.source_definition_ids,
                    )
                )
            )
            quantity_payload = {
                "family": "floor_finish_area",
                "canonical_floor_id": floor.canonical_floor_id,
                "area_evidence_id": area_record.area_evidence.evidence_id,
                "finish_occurrence_record_id": occurrence.record_id,
                "finish_definition_record_id": definition.record_id,
                "value_m2": round(area_value, 6),
            }
            quantity = QuantityEvidence(
                quantity_id=stable_contract_id(
                    "qty_floor_finish_area",
                    quantity_payload,
                    digest_chars=32,
                ),
                family="floor_finish_area",
                semantic_key=(
                    f"floor_finish_area:{floor.canonical_floor_id}:"
                    f"{occurrence.code}:{occurrence.semantic_finish}"
                ),
                value=round(area_value, 6),
                unit="m2",
                input_entity_ids=(floor.canonical_floor_id,),
                formula="authenticated_cross_view_room_area_with_source_finish",
                formula_version=CROSS_VIEW_FLOOR_FINISH_SCHEMA_VERSION,
                evidence_ids=evidence_ids,
                authority=MeasurementAuthorityType.DOCUMENTED_DIMENSION.value,
                status=AuthorityStatus.FIRM.value,
                confidence=1.0,
                abstained=False,
                reason_codes=(CROSS_VIEW_FLOOR_FINISH_QUANTITY_RESOLVED,),
                metadata={
                    "source_sha256": floor.source_sha256,
                    "revision_id": floor.revision_id,
                    "page_no": floor.page_id,
                    "viewport_id": floor.viewport_id,
                    "source_dimension_page_id": area_record.source_dimension_page_id,
                    "room_label": area_record.room_label,
                    "figured_dimension_ids": list(figured_dimension_ids),
                    "canonical_floor_id": floor.canonical_floor_id,
                    "physical_floor_surface_id": floor.physical_floor_surface_id,
                    "source_room_face_record_id": floor.source_room_face_record_id,
                    "finish_code": occurrence.code,
                    "semantic_finish": occurrence.semantic_finish,
                    "support_snapshot_id": published.snapshot.snapshot_id,
                    "support_page_id": occurrence.page_id,
                    "support_viewport_id": occurrence.viewport_id,
                    "support_source_partition_id": support_source_partition_id,
                    "support_block_no": support_block_no,
                    "finish_binding_mode": binding_mode,
                    "finish_definition_record_id": definition.record_id,
                    "finish_occurrence_record_id": occurrence.record_id,
                    "finish_occurrence_evidence_id": occurrence.source_evidence_id,
                    **({"shared_parent_finish_mark_ids": sorted(
                            mark.record_id for mark, _ in repeated_parent_marks),
                        "shared_parent_finish_evidence_ids": sorted(
                            mark.source_evidence_id for mark, _ in repeated_parent_marks)}
                       if repeated_parent_marks else {}),
                    "finish_occurrence_bbox_pdf_pts": list(
                        occurrence.bbox_pdf_pts
                    ),
                    "section": "Internal",
                    "element": "Floor finish area",
                    "location": area_record.room_label,
                    "substrate": "Other",
                    "finish_system": occurrence.semantic_finish,
                    "inclusion_status": "INCLUSION",
                    "row_role": "floor_area",
                },
            )
            records.append(
                CrossViewFloorFinishRecord(
                    physical_room_id=area_record.physical_room_id,
                    source_room_face_record_id=area_record.source_room_face_record_id,
                    canonical_floor_id=floor.canonical_floor_id,
                    physical_floor_surface_id=floor.physical_floor_surface_id,
                    source_dimension_page_id=area_record.source_dimension_page_id,
                    finish_code=occurrence.code,
                    semantic_finish=occurrence.semantic_finish,
                    definition_record_id=definition.record_id,
                    occurrence_record_id=occurrence.record_id,
                    occurrence_evidence_id=occurrence.source_evidence_id,
                    occurrence_bbox_pdf_pts=occurrence.bbox_pdf_pts,
                    support_snapshot_id=published.snapshot.snapshot_id,
                    quantity=quantity,
                    _seal=_RECORD_SEAL,
                )
            )

        # The per-floor candidate gate also needs its inverse: one exact
        # material occurrence is not a valid owner for multiple physical
        # floor identities. Never publish either contested commercial row.
        unique_records, disputed_floor_ids = (
            _quarantine_reused_floor_finish_occurrences(records)
        )
        if disputed_floor_ids:
            unresolved.update(disputed_floor_ids)
            conflict = True
        records = list(unique_records)
        records.sort(key=lambda record: record.canonical_floor_id)
        unresolved_ids = tuple(sorted(unresolved))
        if records and not unresolved_ids:
            status = EvidenceResolutionStatus.CORROBORATED
            reasons = (CROSS_VIEW_FLOOR_FINISH_RESOLVED,)
        elif records:
            status = EvidenceResolutionStatus.CANDIDATE
            reasons = (CROSS_VIEW_FLOOR_FINISH_PARTIAL,)
        elif conflict:
            status = EvidenceResolutionStatus.CONFLICT
            reasons = (CROSS_VIEW_FLOOR_FINISH_CONFLICT,)
        else:
            status = EvidenceResolutionStatus.ABSTAINED
            reasons = (
                CROSS_VIEW_FLOOR_FINISH_OCCURRENCE_UNAVAILABLE,
                CROSS_VIEW_FLOOR_FINISH_DEFINITION_UNAVAILABLE,
            )
        result = CrossViewFloorFinishResult(
            status=status,
            reason_codes=reasons,
            records=tuple(records),
            unresolved_canonical_floor_ids=unresolved_ids,
            open_plan_section_handoffs=tuple(open_plan_section_handoffs),
        )
        try:
            from pb_cursor_raster_source_recognition_runtime import (
                cursor_attach_cu30_canonical_handoff,
                cursor_cu30_canonical_handoff_from_carrier,
                cursor_extra_codes_from_source,
                cursor_stamp_source_extra_codes,
            )
        except ImportError:
            return result
        codes = cursor_extra_codes_from_source(self._source)
        cursor_stamp_source_extra_codes(
            result, extra_codes=codes.get("extra_codes"),
        )
        return (
            cursor_attach_cu30_canonical_handoff(
                result,
                cursor_cu30_canonical_handoff_from_carrier(self._source),
            )
            or result
        )


def enrich_live_canonical_floor_finishes(
    floors: LiveCanonicalFloorSurfaceComposition,
    finishes: CrossViewFloorFinishResult,
) -> LiveCanonicalFloorSurfaceComposition:
    """Attach resolved finish semantics/evidence to the same canonical floors."""

    if type(floors) is not LiveCanonicalFloorSurfaceComposition:
        raise TypeError("floors must be LiveCanonicalFloorSurfaceComposition")
    if type(finishes) is not CrossViewFloorFinishResult:
        raise TypeError("finishes must be CrossViewFloorFinishResult")

    def _with_section_handoffs(composition):
        # Live copies ``finishes.quantities`` and drops result-level handoffs.
        # The enriched floors object is still forwarded to recover; sidecar
        # them here without minting QuantityEvidence or FIRM.
        try:
            from pb_cursor_raster_source_recognition_runtime import (
                cursor_attach_cu30_canonical_handoff,
                cursor_attach_open_plan_section_handoffs,
                cursor_cu30_canonical_handoff_from_carrier,
                cursor_extra_codes_from_source,
                cursor_stamp_source_extra_codes,
            )
        except ImportError:
            return composition
        attached = (
            cursor_attach_open_plan_section_handoffs(
                composition,
                getattr(finishes, "open_plan_section_handoffs", ()),
            )
            or composition
        )
        cu30 = cursor_cu30_canonical_handoff_from_carrier(finishes)
        if not cu30.get("sidecars"):
            cu30 = cursor_cu30_canonical_handoff_from_carrier(floors)
        cursor_attach_cu30_canonical_handoff(attached, cu30)
        codes = cursor_extra_codes_from_source(finishes)
        if not codes.get("extra_codes"):
            codes = cursor_extra_codes_from_source(floors)
        extra = codes.get("extra_codes")
        cursor_stamp_source_extra_codes(attached, extra_codes=extra)
        for floor in getattr(attached, "floors", ()) or ():
            cursor_attach_cu30_canonical_handoff(floor, cu30)
            cursor_stamp_source_extra_codes(floor, extra_codes=extra)
        return attached

    # The public result may have been reconstructed from individually valid
    # producer records with rekeyed physical owners. Enrichment must consume
    # the same cross-room-quarantined view as downstream QuantityEvidence, not
    # the raw tuple which can contain aliases of one source material mark.
    eligible = finishes.records_by_floor_id
    by_floor: dict[str, list[CrossViewFloorFinishRecord]] = {
        floor_id: [record] for floor_id, record in eligible.items()
    }
    enriched: list[LiveCanonicalFloorSurfaceObject] = []
    conflict = len(eligible) != len(finishes.records)
    resolved = 0
    for floor in floors.floors:
        matches = by_floor.get(floor.canonical_floor_id, ())
        if len(matches) > 1:
            conflict = True
            enriched.append(floor)
            continue
        if not matches:
            enriched.append(floor)
            continue
        record = matches[0]
        # Canonical floor ID agreement is necessary, not sufficient. Every
        # producer-owned floor finish must retain exactly the same physical
        # source room, floor surface and QuantityEvidence input ancestry.
        physical_room_id = getattr(record, "physical_room_id", None)
        quantity_inputs = getattr(
            getattr(record, "quantity", None), "input_entity_ids", None
        )
        if (
            not isinstance(physical_room_id, str) or not physical_room_id
            or physical_room_id != physical_room_id.strip()
            or record.physical_floor_surface_id != floor.physical_floor_surface_id
            or record.source_room_face_record_id != floor.source_room_face_record_id
            or _expected_floor_id(
                document_id=floor.document_id,
                physical_room_id=physical_room_id,
            ) != floor.canonical_floor_id
            or quantity_inputs != (floor.canonical_floor_id,)
        ):
            conflict = True
            enriched.append(floor)
            continue
        if floor.finish_descriptor not in (None, "", record.semantic_finish):
            conflict = True
            enriched.append(floor)
            continue
        enriched.append(
            replace(
                floor,
                finish_descriptor=record.semantic_finish,
                evidence_ids=tuple(
                    dict.fromkeys(
                        (
                            *floor.evidence_ids,
                            *record.quantity.evidence_ids,
                        )
                    )
                ),
                # A finish-specific firm QuantityEvidence now exists, but the
                # canonical surface itself still does not bypass commercial
                # review/signoff gates.
                commercial_quantity_authority=False,
            )
        )
        resolved += 1

    if conflict:
        return _with_section_handoffs(
            LiveCanonicalFloorSurfaceComposition(
                status=EvidenceResolutionStatus.CONFLICT,
                reason_codes=(CROSS_VIEW_FLOOR_FINISH_CONFLICT,),
                floors=tuple(enriched),
                source_pages=floors.source_pages,
            )
        )
    if resolved == len(floors.floors) and resolved:
        return _with_section_handoffs(
            LiveCanonicalFloorSurfaceComposition(
                status=floors.status,
                reason_codes=(
                    *floors.reason_codes,
                    CROSS_VIEW_FLOOR_FINISH_RESOLVED,
                ),
                floors=tuple(enriched),
                source_pages=floors.source_pages,
            )
        )
    if resolved:
        return _with_section_handoffs(
            LiveCanonicalFloorSurfaceComposition(
                status=EvidenceResolutionStatus.CANDIDATE,
                reason_codes=(
                    *floors.reason_codes,
                    CROSS_VIEW_FLOOR_FINISH_PARTIAL,
                ),
                floors=tuple(enriched),
                source_pages=floors.source_pages,
            )
        )
    return _with_section_handoffs(floors)


def build_green_exclusion_epoxy_linkage_consumer_shadow(
    *,
    rooms: Sequence[object],
    green_witnesses: Sequence[object],
    label_observations: Sequence[object],
    finish_legend_definitions: Sequence[object] = (),
):
    """Live fail-closed consumer bridge to pb_source_green_exclusion_epoxy_linkage_shadow.

    Emits typed diagnostic linkage only; never grants firm quantity or customer authority.
    """
    from pb_source_green_exclusion_epoxy_linkage_shadow import (
        link_green_exclusions_and_epoxy_labels,
    )

    report = link_green_exclusions_and_epoxy_labels(
        rooms=rooms,
        green_witnesses=green_witnesses,
        label_observations=label_observations,
        finish_legend_definitions=finish_legend_definitions,
    )
    if (
        getattr(report, "commercial_quantity_authority", False) is not False
        or getattr(report, "commercial_authority_granted", False) is not False
        or getattr(report, "commercial_quantity_allowed", False) is not False
        or getattr(report, "customer_write_allowed", False) is not False
        or getattr(report, "specialty_authority_granted", False) is not False
    ):
        raise RuntimeError("green-exclusion/epoxy shadow consumer must never grant commercial authority")
    return report


def build_room_legend_linkage_consumer_shadow(
    *,
    legend_rows: Sequence[object],
    room_faces: Sequence[object],
    number_callouts: Sequence[object],
):
    """Live fail-closed consumer bridge to pb_source_room_legend_linkage_shadow.

    Parses legend rows and emits typed room-legend linkage only; never grants firm quantity authority.
    """
    from pb_source_room_legend_linkage_shadow import (
        link_room_legend_to_physical_rooms,
        parse_room_legend_rows,
    )

    legend_result = parse_room_legend_rows(legend_rows)
    report = link_room_legend_to_physical_rooms(
        legend_result=legend_result,
        room_faces=room_faces,
        number_callouts=number_callouts,
    )
    if (
        getattr(report, "commercial_quantity_authority", False) is not False
        or getattr(report, "commercial_authority_granted", False) is not False
        or getattr(report, "floor_area_authority_granted", False) is not False
    ):
        raise RuntimeError("room-legend shadow consumer must never grant commercial authority")
    return report


def build_room_finish_rcp_handoff_consumer_shadow(
    *,
    rooms: Sequence[object],
    legend_rows: Sequence[object] = (),
    room_faces: Sequence[object] = (),
    room_number_bubbles: Sequence[object] = (),
    exclusion_room_candidates: Sequence[object] = (),
    green_hatch_witnesses: Sequence[object] = (),
    floor_finish_label_observations: Sequence[object] = (),
    finish_legend_definitions: Sequence[object] = (),
    rcp_zones: Sequence[object] = (),
    rcp_bubbles: Sequence[object] = (),
    rcp_zone_label_by_id: Optional[dict[str, str]] = None,
):
    """Live fail-closed consumer bridge to pb_source_room_finish_rcp_handoff_shadow.

    Assembles a typed non-authoritative handoff packet across green-exclusion/epoxy,
    room-legend, and RCP bubble reports without promoting any shadow to firm authority.
    """
    from pb_source_room_finish_rcp_handoff_shadow import (
        assemble_room_finish_rcp_handoff_shadow,
    )

    packet = assemble_room_finish_rcp_handoff_shadow(
        rooms=rooms,
        legend_rows=legend_rows,
        room_faces=room_faces,
        room_number_bubbles=room_number_bubbles,
        exclusion_room_candidates=exclusion_room_candidates,
        green_hatch_witnesses=green_hatch_witnesses,
        floor_finish_label_observations=floor_finish_label_observations,
        finish_legend_definitions=finish_legend_definitions,
        rcp_zones=rcp_zones,
        rcp_bubbles=rcp_bubbles,
        rcp_zone_label_by_id=rcp_zone_label_by_id,
    )
    if (
        getattr(packet, "commercial_quantity_authority", False) is not False
        or getattr(packet, "commercial_authority_granted", False) is not False
        or getattr(packet, "shadow_only", True) is not True
    ):
        raise RuntimeError("room-finish/RCP handoff consumer must never grant commercial authority")
    return packet


__all__ = [
    "CROSS_VIEW_FLOOR_FINISH_CONFLICT",
    "CROSS_VIEW_FLOOR_FINISH_DEFINITION_UNAVAILABLE",
    "CROSS_VIEW_FLOOR_FINISH_LINEAGE_CONFLICT",
    "CROSS_VIEW_FLOOR_FINISH_OCCURRENCE_UNAVAILABLE",
    "CROSS_VIEW_FLOOR_FINISH_PARTIAL",
    "CROSS_VIEW_FLOOR_FINISH_QUANTITY_RESOLVED",
    "CROSS_VIEW_FLOOR_FINISH_RESOLVED",
    "CROSS_VIEW_FLOOR_FINISH_SCHEMA_VERSION",
    "CROSS_VIEW_FLOOR_FINISH_UNAVAILABLE",
    "CrossViewFloorFinishProducer",
    "CrossViewFloorFinishRecord",
    "CrossViewFloorFinishResult",
    "build_green_exclusion_epoxy_linkage_consumer_shadow",
    "build_room_finish_rcp_handoff_consumer_shadow",
    "build_room_legend_linkage_consumer_shadow",
    "enrich_live_canonical_floor_finishes",
]
