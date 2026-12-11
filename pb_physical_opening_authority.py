"""G17 physical-opening existence and local instance identity authority.

A positive existence result is available only from producer-proven visible
native PDF geometry. Caller-published structural semantic labels remain useful
for fail-closed diagnostics, but cannot self-certify a physical opening.

Physical-opening identity is deliberately local to one authenticated source
scope. It is resolved only by independently re-proving G17 existence for both
selectors and comparing the producer-owned existence records. Dimensions,
host binding, universe completeness, physical voids, deductions and commercial
publication remain separate downstream authorities.
"""
from __future__ import annotations

import collections
from dataclasses import dataclass, field, replace
import math
from types import MappingProxyType
from typing import Mapping, Optional, Sequence

import cv2
import numpy as np

from pb_migration_contracts import EvidenceAtom, EvidenceResolutionStatus, stable_contract_id
from pb_plan_opening_detection_v171 import (
    Segment as LegacyPlanSegment,
    detect_door_candidates,
    detect_gap_candidates,
    detect_wall_lines,
    detect_window_candidates,
)
from pb_plan_opening_detection_indexed_v172 import (
    detect_door_candidates_indexed,
    detect_gap_candidates_indexed,
)
from pb_source_coordinate_precision import near_axis, source_coordinate_tolerance
from pb_source_observation_authority import (
    NativePageImagePlacement,
    ObservationSelector,
    PRODUCER_INTEGRITY_FAILURE,
    SourceObservationAuthority,
    SourceObservationAuthorityResult,
    SourceObservationRecord,
    _observation_ids_with_derived,
)
from pb_source_visibility_authority import (
    NATIVE_PDF_VISIBLE_SEGMENT,
    RASTER_OPENING_PRIMITIVE_RENDER_DPI,
    RASTER_PDF_VISIBLE_SEGMENT,
    VISIBILITY_RECEIPT_UNAVAILABLE,
    SourceVisibilityAuthority,
)
from pb_raster_opening_source_primitives import (
    BAND_MAX_THICKNESS_PT as RASTER_BAND_MAX_THICKNESS_PT,
    BAND_MIN_ASPECT as RASTER_BAND_MIN_ASPECT,
    BAND_MIN_RUN_PT as RASTER_BAND_MIN_RUN_PT,
    LINE_THRESHOLD as RASTER_LINE_THRESHOLD,
    MASS_THRESHOLD as RASTER_MASS_THRESHOLD,
    POCHE_MIN_PT as RASTER_POCHE_MIN_PT,
    RASTER_LINE_RUN,
    RASTER_THIN_INK_RUN,
    RASTER_WALL_BAND_END,
    RASTER_WALL_BAND_FACE,
)


PHYSICAL_OPENING_EXISTS = "physical_opening_exists"
PHYSICAL_OPENING_EXISTENCE_UNRESOLVED = "physical_opening_existence_unresolved"
PHYSICAL_OPENING_IDENTITY_UNRESOLVED = "physical_opening_identity_unresolved"
PHYSICAL_OPENING_IDENTITIES_DISTINCT = "physical_opening_identities_distinct"
PHYSICAL_OPENING_IDENTITY_SCOPE_MISMATCH = "physical_opening_identity_scope_mismatch"
PHYSICAL_OPENING_IDENTITY_EXISTENCE_REQUIRED = "physical_opening_identity_existence_required"
PHYSICAL_OPENING_IDENTITY_RESOLVED = "physical_opening_identity_resolved"
_PARTITION_RECEIPT_SEAL = object()
PHYSICAL_OPENING_IDENTITY_SHARED_MEMBERS_OVERLAPPING_EXTENT = (
    "physical_opening_identity_shared_members_overlapping_extent"
)
PHYSICAL_OPENING_IDENTITY_SHARED_MEMBERS_PARTITION_UNPROVEN = (
    "physical_opening_identity_shared_members_partition_unproven"
)
PHYSICAL_OPENING_DISPOSITION_OPENING_SUPPORT = "opening_support"
PHYSICAL_OPENING_DISPOSITION_CANDIDATE = "candidate_unresolved"
PHYSICAL_OPENING_DISPOSITION_NO_CANDIDATE = "no_candidate_in_covered_path"
PHYSICAL_OPENING_DISPOSITION_CONFLICT = "conflict"
PHYSICAL_OPENING_DISPOSITION_UNRESOLVED = "unresolved"

AUTHORITATIVE_PHYSICAL_OPENING_SEMANTICS_UNAVAILABLE = (
    "authoritative_physical_opening_semantics_unavailable"
)
AUTHORITATIVE_PHYSICAL_OPENING_IDENTITY_UNAVAILABLE = (
    "authoritative_physical_opening_identity_unavailable"
)
MISSING_PHYSICAL_OPENING_SEMANTIC_CAPABILITY = (
    "independent source-native physical opening instance semantic producer"
)

JAMB_BOUNDED_TWO_FACE_INTERRUPTION = "jamb_bounded_two_face_interruption"
# Seeded whole-opening evidence (see PhysicalOpeningAuthority.seeded_candidate_structures / prove_seeded_existence)
LAYERED_FACES_OF_ONE_GAP = "layered_faces_of_one_gap"
SEEDED_OPENING_INK_UNACCOUNTED = "unaccounted_source_ink_inside_seeded_opening"
SEEDED_WALL_FACE_CONTINUES_INSIDE_GAP = "wall_face_continues_inside_seeded_opening_gap"
SEEDED_COMPETING_LAYER_UNRESOLVED = "seeded_competing_layer_with_wall_face_stub_unresolved"
SEEDED_INK_ROLE_ASSERTED_ONLY_BY_CALLER = "seeded_opening_ink_role_asserted_only_by_caller"
RASTER_FRAMED_WALL_BAND_INTERRUPTION = "raster_framed_wall_band_interruption"
RASTER_DOOR_SWING_WALL_BAND_INTERRUPTION = (
    "raster_door_swing_wall_band_interruption"
)
RASTER_CORNER_FRAMED_OPENING_LEG = "raster_corner_framed_opening_leg"
RASTER_DOOR_SWING_AMBIGUOUS = "raster_door_swing_ambiguous"

# Reviewed raster framed-opening authority constants. These are generic paper
# units / relative geometry tests from the independently validated #1276
# shadow rule; no drawing scale, project identity, coordinate, or expected
# quantity enters them.
_RASTER_END_WINDOW_PT = 1.5
_RASTER_END_COVERAGE = 0.8
_RASTER_CLEAN_GAP_MAX_PARTIAL = 0.15
_RASTER_THICKNESS_OVERLAP = 0.8
_RASTER_THICKNESS_TOLERANCE = 0.35
_RASTER_MIN_OPENING_GAP_PT = 8.0
_RASTER_MIN_GAP_THICKNESS_RATIO = 2.0
_RASTER_LINE_COVERAGE = 0.8
_RASTER_MIN_FRAME_LINES = 2
_RASTER_LINE_ROW_PAD_PT = 0.5
_RASTER_SWING_ARC_RADIUS_TOLERANCE = 0.15
_RASTER_SWING_ARC_MIN_COVERAGE = 0.8
_RASTER_SWING_ARC_SAMPLE_STEP_DEG = 2
_RASTER_SWING_LEAF_MIN_COVERAGE = 0.9
_RASTER_SWING_LEAF_JAMB_PAD_PT = 1.5
GAP_CORROBORATED_DOOR_JAMB_LEAF = "gap_corroborated_door_jamb_leaf"
GAP_CORROBORATED_WINDOW_JAMB_PAIR = "gap_corroborated_window_jamb_pair"
WALL_FACE_INTERRUPTION_KIND = "wall_face_interruption"
OPENING_JAMB_BOUNDARY_KIND = "opening_jamb_boundary"
WEAK_PHYSICAL_OPENING_CANDIDATE_KINDS = frozenset(
    {"opening_swing_arc", "wall_gap_candidate"}
)

STRUCTURAL_OPENING_CANDIDATE = "structural_opening_candidate"
STRUCTURAL_OPENING_EXISTENCE_RESOLVED = "structural_opening_existence_resolved"
AMBIGUOUS_PHYSICAL_OPENING_CANDIDATES = "ambiguous_physical_opening_candidates"
INSUFFICIENT_INDEPENDENT_SOURCE_LINEAGE = "insufficient_independent_source_lineage"
INVALID_STRUCTURAL_GEOMETRY = "invalid_structural_geometry"
SNAPSHOT_OBSERVATION_INTEGRITY_FAILURE = "snapshot_observation_integrity_failure"
VISIBLE_WALL_CONTINUATION_REQUIRED = "visible_wall_continuation_required"
VISIBLE_SOURCE_AUTHORITY_REQUIRED = "visible_source_authority_required"
PHYSICAL_OPENING_CANDIDATE_CLOSURE_UNRESOLVED = "physical_opening_candidate_closure_unresolved"
PHYSICAL_OPENING_CANDIDATE_CLOSURE_RESOLVED = "physical_opening_candidate_closure_resolved"

# Numeric equality only. These are not proximity/search radii and cannot create
# candidate membership between otherwise unrelated primitives.
_COORD_EQ_ABS_TOL = 1e-6
_PARALLEL_REL_TOL = 1e-9
_VIEWPORT_SCOPED_PRODUCER_SEAL = object()
OPENING_CANDIDATE_OUTSIDE_FLOOR_PLAN_SCOPE = "opening_candidate_outside_floor_plan_scope"
OPENING_CANDIDATE_VIEWPORT_SCOPE_UNRESOLVED = "opening_candidate_viewport_scope_unresolved"


def _raster_corner_leg_sibling_scope(record) -> Optional[tuple[str, str, str, str, str]]:
    """Immutable source identity for one corner-leg sibling lookup."""
    scope = (
        str(getattr(record, "document_id", "") or ""),
        str(getattr(record, "revision_id", "") or ""),
        str(getattr(record, "source_sha256", "") or ""),
        str(getattr(record, "snapshot_id", "") or ""),
        str(getattr(record, "page_id", "") or ""),
    )
    if any(not part.strip() for part in scope):
        return None
    return scope


def _raster_corner_leg_existence_record_id(seed, aperture) -> str:
    """Reproduce the existence-record identity used when this leg is issued."""
    return stable_contract_id(
        "physical_opening_existence",
        {
            "document_id": seed.document_id,
            "revision_id": seed.revision_id,
            "source_sha256": seed.source_sha256,
            "page_id": seed.page_id,
            "semantic_class": "opening",
            "gap_box_pt": aperture,
        },
        digest_chars=32,
    )


@dataclass(frozen=True)
class CandidateSemanticOpening:
    """Producer-snapshot-owned candidate, not yet a broader opening identity."""

    candidate_id: str
    source_observation_ids: tuple[str, ...]
    source_lineage_root_ids: tuple[str, ...]
    document_id: str
    revision_id: str
    source_sha256: str
    snapshot_id: str
    page_id: str
    viewport_id: Optional[str]
    structural_pattern: str
    status: EvidenceResolutionStatus
    reason_codes: tuple[str, ...]


@dataclass(frozen=True)
class PhysicalOpeningExistenceRecord:
    """Narrow resolved proposition: one local physical opening exists."""

    record_id: str
    source_observation_ids: tuple[str, ...]
    source_lineage_root_ids: tuple[str, ...]
    document_id: str
    revision_id: str
    source_sha256: str
    snapshot_id: str
    page_id: str
    viewport_id: Optional[str]
    semantic_class: str
    status: EvidenceResolutionStatus
    proposition: str
    structural_pattern: str
    diagnostic_confidence: float
    blocking_reasons: tuple[str, ...]
    structural_reason_codes: tuple[str, ...]
    producer_method: str
    producer_version: str
    producer_generation: int
    aperture_bbox_pt: Optional[tuple[float, float, float, float]] = None


@dataclass(frozen=True)
class PhysicalOpeningExistenceResult:
    """Fail-closed result for the physical-opening existence proposition."""

    status: EvidenceResolutionStatus
    proposition: Optional[str]
    physical_opening_existence: str
    reason_codes: tuple[str, ...]
    source_observation: Optional[SourceObservationAuthorityResult] = None
    candidate: Optional[CandidateSemanticOpening] = None
    existence_record: Optional[PhysicalOpeningExistenceRecord] = None
    missing_upstream_capability: Optional[str] = None
    opposing_evidence_atoms: tuple[EvidenceAtom, ...] = ()


@dataclass(frozen=True)
class PhysicalOpeningDispositionResult:
    """Disposition of one visible observation under covered opening paths.

    no_candidate_in_covered_path is deliberately not a proof that the
    observation can never participate in any opening representation. It means
    only that the producer examined the observation against the currently
    registered structural paths and found no candidate membership.
    """

    status: EvidenceResolutionStatus
    disposition: str
    reason_codes: tuple[str, ...]
    candidate_ids: tuple[str, ...] = ()
    existence_record: Optional[PhysicalOpeningExistenceRecord] = None


@dataclass(frozen=True)
class PhysicalOpeningCandidateClosureResult:
    """Producer-derived closure of opening-like candidates on one source page."""

    status: EvidenceResolutionStatus
    page_id: Optional[str]
    candidate_universe_complete: bool
    raw_candidate_count: int
    resolved_candidate_count: int
    unresolved_candidate_ids: tuple[str, ...]
    unresolved_observation_ids: tuple[str, ...]
    reason_codes: tuple[str, ...]


@dataclass(frozen=True)
class PhysicalOpeningCandidateStructureResult:
    """Read-only view of the candidates discovered on one source-visible page.

    Diagnostic seam.  ``candidates`` are exactly the objects
    ``classify_disposition`` / ``prove_existence`` / ``assess_visible_candidate_closure``
    already use for this page; nothing here is proof that any of them is an
    opening, that two of them are or are not the same opening, or a count.  The
    status is ``CANDIDATE`` when the page was enumerated (never
    ``CORROBORATED``) and ``ABSTAINED`` / ``CONFLICT`` when it could not be.
    """

    status: EvidenceResolutionStatus
    page_id: Optional[str]
    candidates: tuple[CandidateSemanticOpening, ...]
    reason_codes: tuple[str, ...]


@dataclass(frozen=True)
class PhysicalOpeningIdentityResult:
    """Fail-closed result for whether two observations denote one opening."""

    status: EvidenceResolutionStatus
    physical_opening_identity: str
    proven_same: bool
    reason_codes: tuple[str, ...]
    left_source_observation: Optional[SourceObservationAuthorityResult] = None
    right_source_observation: Optional[SourceObservationAuthorityResult] = None
    missing_upstream_capability: Optional[str] = None


@dataclass(frozen=True)
class PhysicalOpeningPartitionReceipt:
    """What the authority proved about two openings that may rest on the same source lines.

    Issued ONLY by ``PhysicalOpeningAuthority.partition_receipt``, which re-proves both existence records from the
    source (a caller cannot build one: the seal is checked). A consumer must not accept a receipt from a caller; it
    asks the authority for the receipt of the two openings it holds selectors for, or has the authority verify one by
    recomputation (``verify_partition_receipt``). The two sides are ordered by existence record id, so the receipt
    does not depend on the order of the selectors. It grants no quantity, count or firm authority."""

    receipt_id: str
    status: EvidenceResolutionStatus
    partition: str            # disjoint | partitioned | same_record | overlapping_extent | unproven | not_applicable
    basis: str                # native_aperture_extents | raster_aperture_box | same_existence_record | ""
    reason_codes: tuple[str, ...]
    left_record_id: str
    right_record_id: str
    document_id: str
    revision_id: str
    source_sha256: str
    snapshot_id: str
    page_id: str
    left_viewport_id: Optional[str]
    right_viewport_id: Optional[str]
    left_source_observation_ids: tuple[str, ...]
    right_source_observation_ids: tuple[str, ...]
    shared_source_observation_ids: tuple[str, ...]
    left_extent: tuple[float, ...]
    right_extent: tuple[float, ...]
    producer_method: str
    producer_version: str
    producer_generation: int
    grants_quantity: bool = False
    grants_firm_authority: bool = False
    _seal: object = field(default=None, repr=False, compare=False)

    def __post_init__(self) -> None:
        if self._seal is not _PARTITION_RECEIPT_SEAL:
            raise TypeError("only the physical opening authority issues partition receipts")
        if self.grants_quantity or self.grants_firm_authority:
            raise ValueError("a partition receipt grants no quantity or firm authority")

    @property
    def is_physically_distinct(self) -> bool:
        """True only for two different openings the source proves apart (no shared members, or a proven partition)."""
        return self.status is EvidenceResolutionStatus.CORROBORATED and self.partition in {"disjoint", "partitioned"}


@dataclass(frozen=True)
class SeededFaceInk:
    """One non-member visible line collinear with a structure's face and overlapping its gap, located by where each
    of its ends lies relative to the two jamb stations: ``beyond`` them (outside the gap), ``at`` one, or ``within``
    the gap. ``start_relation`` and ``end_relation`` follow the structure's own axis; ``extent_class`` is the two
    sorted and joined (at_at, at_beyond, at_within, beyond_beyond, beyond_within, within_within), so it does not
    change when the drawing is rotated or reflected. ``locality`` says whether the line stays within the opening
    (``opening_local``) or runs on past one or both jambs as shared wall face. A description of geometry, not a role."""

    observation_id: str
    face_offset: float
    along_start: float
    along_end: float
    start_relation: str
    end_relation: str
    extent_class: str
    locality: str


@dataclass(frozen=True)
class SeededStructureInventory:
    """One jamb-bounded structure among the named members, survivor or set aside, with the ink on and across it."""

    candidate_id: str
    status: str                                  # survivor | set_aside (interior stub or unreadable frame)
    member_ids: tuple[str, ...]
    shared_member_ids: tuple[str, ...]           # members that another structure found here also rests on
    direction: tuple[float, float]
    normal: tuple[float, float]
    gap_start: float
    gap_end: float
    face_offsets: tuple[float, ...]
    face_ink: tuple[SeededFaceInk, ...]
    interior_ink_ids: tuple[str, ...]            # lines between the faces that are not on a face


@dataclass(frozen=True)
class SeededFaceInkInventory:
    """Every structure the six-line rule finds among the named members, none dropped, with its face ink classified.

    Read-only and unwired. It decides nothing, asserts no role and grants no quantity, count or firm authority."""

    status: EvidenceResolutionStatus
    reason_codes: tuple[str, ...]
    page_id: Optional[str]
    structures: tuple[SeededStructureInventory, ...]
    asserts_role: bool = False
    grants_quantity: bool = False
    grants_firm_authority: bool = False

    def __post_init__(self) -> None:
        if self.asserts_role or self.grants_quantity or self.grants_firm_authority:
            raise ValueError("a face ink inventory asserts no role and grants no quantity or firm authority")


@dataclass(frozen=True)
class _RasterBandPair:
    """One raster wall-band interruption in its horizontal analysis frame."""

    a: tuple[int, int, int, int]
    b: tuple[int, int, int, int]
    gap_x0: int
    gap_x1: int
    row0: int
    row1: int
    thickness_a: int
    thickness_b: int
    reasons: tuple[str, ...]


@dataclass(frozen=True)
class _RasterDoorSwingSolution:
    hinge_end: str
    hinge_x: int
    side: int
    face_y: int
    direction: int
    radius_px: int
    perpendicular_radius_px: int
    arc_coverage: float
    leaf_coverage: float


@dataclass(frozen=True)
class _FaceBreak:
    first: SourceObservationRecord
    second: SourceObservationRecord
    gap_start: float
    gap_end: float
    start_point: tuple[float, float]
    end_point: tuple[float, float]
    direction: tuple[float, float]


def _dedupe_reason_codes(*groups: tuple[str, ...]) -> tuple[str, ...]:
    result: list[str] = []
    for group in groups:
        for reason in group:
            clean = str(reason or "").strip()
            if clean and clean not in result:
                result.append(clean)
    return tuple(result)


def _source_failure_status(*results: SourceObservationAuthorityResult) -> EvidenceResolutionStatus:
    if any(result.status is EvidenceResolutionStatus.CONFLICT for result in results):
        return EvidenceResolutionStatus.CONFLICT
    return EvidenceResolutionStatus.ABSTAINED


def _line_geometry(record: SourceObservationRecord) -> Optional[tuple[float, float, float, float]]:
    if len(record.geometry) != 4:
        return None
    values = tuple(float(value) for value in record.geometry)
    if not all(math.isfinite(value) for value in values):
        return None
    x1, y1, x2, y2 = values
    if math.hypot(x2 - x1, y2 - y1) <= _COORD_EQ_ABS_TOL:
        return None
    return (x1, y1, x2, y2)


def _point_close(left: tuple[float, float], right: tuple[float, float],
                 tolerance: Optional[float] = None) -> bool:
    # ``tolerance`` is set only by the opt-in source precision mode (C14); None keeps the historical test exactly.
    limit = _COORD_EQ_ABS_TOL if tolerance is None else tolerance
    return (
        abs(left[0] - right[0]) <= limit
        and abs(left[1] - right[1]) <= limit
    )


def _segment_matches(
    record: SourceObservationRecord,
    first: tuple[float, float],
    second: tuple[float, float],
    tolerance: Optional[float] = None,
) -> bool:
    line = _line_geometry(record)
    if line is None:
        return False
    if tolerance is not None and near_axis(line, tolerance):
        tolerance = None
    start = (line[0], line[1])
    end = (line[2], line[3])
    return (
        _point_close(start, first, tolerance) and _point_close(end, second, tolerance)
    ) or (
        _point_close(start, second, tolerance) and _point_close(end, first, tolerance)
    )


def _parallel(
    left: tuple[float, float, float, float],
    right: tuple[float, float, float, float],
    tolerance: Optional[float] = None,
) -> bool:
    if tolerance is not None and near_axis(left, tolerance) and near_axis(right, tolerance):
        tolerance = None  # axis-aligned pairs keep the historical test
    ldx, ldy = left[2] - left[0], left[3] - left[1]
    rdx, rdy = right[2] - right[0], right[3] - right[1]
    llen = math.hypot(ldx, ldy)
    rlen = math.hypot(rdx, rdy)
    if llen <= _COORD_EQ_ABS_TOL or rlen <= _COORD_EQ_ABS_TOL:
        return False
    if tolerance is not None:  # endpoint rounding turns into angle error tolerance/length on each line
        return abs(ldx * rdy - ldy * rdx) <= max(_PARALLEL_REL_TOL * llen * rlen, tolerance * (llen + rlen))
    return abs(ldx * rdy - ldy * rdx) <= _PARALLEL_REL_TOL * llen * rlen


def _canonical_direction(line: tuple[float, float, float, float]) -> tuple[float, float]:
    dx, dy = line[2] - line[0], line[3] - line[1]
    length = math.hypot(dx, dy)
    ux, uy = dx / length, dy / length
    if ux < -_COORD_EQ_ABS_TOL or (
        abs(ux) <= _COORD_EQ_ABS_TOL and uy < 0.0
    ):
        ux, uy = -ux, -uy
    return (ux, uy)


def _projection(point: tuple[float, float], direction: tuple[float, float]) -> float:
    return point[0] * direction[0] + point[1] * direction[1]


def _cross(left: tuple[float, float], right: tuple[float, float]) -> float:
    return left[0] * right[1] - left[1] * right[0]


def _collinear(
    left: tuple[float, float, float, float],
    right: tuple[float, float, float, float],
    tolerance: Optional[float] = None,
) -> bool:
    if tolerance is not None and near_axis(left, tolerance) and near_axis(right, tolerance):
        tolerance = None
    if not _parallel(left, right, tolerance):
        return False
    direction = _canonical_direction(left)
    if tolerance is not None:  # both ends of the other line, allowing the first line's own direction error
        length = math.hypot(left[2] - left[0], left[3] - left[1])
        for point in ((right[0], right[1]), (right[2], right[3])):
            delta = (point[0] - left[0], point[1] - left[1])
            if abs(_cross(direction, delta)) > tolerance * (2.0 + 2.0 * math.hypot(*delta) / length):
                return False
        return True
    delta = (right[0] - left[0], right[1] - left[1])
    return abs(_cross(direction, delta)) <= _COORD_EQ_ABS_TOL


def _endpoint_at_projection(
    line: tuple[float, float, float, float],
    direction: tuple[float, float],
    target: float,
) -> Optional[tuple[float, float]]:
    first = (line[0], line[1])
    second = (line[2], line[3])
    if abs(_projection(first, direction) - target) <= _COORD_EQ_ABS_TOL:
        return first
    if abs(_projection(second, direction) - target) <= _COORD_EQ_ABS_TOL:
        return second
    return None


def _candidate_collinear_record_pairs(
    records: tuple[SourceObservationRecord, ...],
    *,
    line_geometries: Optional[
        Sequence[Optional[tuple[float, float, float, float]]]
    ] = None,
    tolerance: Optional[float] = None,
) -> tuple[tuple[int, int], ...]:
    """Return a conservative broad-phase superset of collinear record pairs.

    Exact membership is still decided by _face_break. This index only removes
    pairs that cannot satisfy the existing parallel + collinearity tolerances.
    Pair indexes are returned in the same lexicographic order as the historical
    nested all-pairs loop so downstream break ordering stays deterministic.
    """

    if len(records) < 2:
        return ()

    lines = (
        tuple(line_geometries)
        if line_geometries is not None
        else tuple(_line_geometry(record) for record in records)
    )
    if len(lines) != len(records):
        raise ValueError("line_geometries must align with records")

    indexed: list[tuple[int, float, float, float]] = []
    max_radius = 0.0
    for index, line in enumerate(lines):
        if line is None:
            continue
        direction = _canonical_direction(line)
        angle = math.atan2(direction[1], direction[0]) % math.pi
        offset = _cross(direction, (line[0], line[1]))
        radius = max(
            math.hypot(line[0], line[1]),
            math.hypot(line[2], line[3]),
        )
        max_radius = max(max_radius, radius)
        indexed.append((index, angle, offset, radius))

    if len(indexed) < 2:
        return ()

    max_angle_delta = math.asin(min(1.0, _PARALLEL_REL_TOL))
    if tolerance is not None:  # a wider broad phase only; the exact predicates still decide membership
        max_angle_delta = max(max_angle_delta, 1e-4)
    angle_width = max(max_angle_delta * 4.0, 1e-12)
    angle_bucket_count = max(1, int(math.ceil(math.pi / angle_width)))
    offset_width = max(
        _COORD_EQ_ABS_TOL * 4.0,
        (_COORD_EQ_ABS_TOL + max_radius * max_angle_delta) * 4.0,
    )

    def angle_bin(angle: float) -> int:
        return int(math.floor(angle / angle_width)) % angle_bucket_count

    def offset_bin(offset: float) -> int:
        return math.floor(offset / offset_width)

    buckets: dict[tuple[int, int], list[int]] = {}
    pairs: set[tuple[int, int]] = set()

    for index, angle, offset, _radius in indexed:
        a_bin = angle_bin(angle)
        o_bin = offset_bin(offset)
        candidate_indexes: set[int] = set()
        for da in (-1, 0, 1):
            neighbor_angle = (a_bin + da) % angle_bucket_count
            for do in (-1, 0, 1):
                candidate_indexes.update(
                    buckets.get((neighbor_angle, o_bin + do), ())
                )

        line = lines[index]
        assert line is not None
        for prior in candidate_indexes:
            prior_line = lines[prior]
            assert prior_line is not None
            if _parallel(prior_line, line, tolerance) and _collinear(prior_line, line, tolerance):
                pairs.add((prior, index) if prior < index else (index, prior))

        buckets.setdefault((a_bin, o_bin), []).append(index)

    return tuple(sorted(pairs))

def _face_break(
    first: SourceObservationRecord,
    second: SourceObservationRecord,
    *,
    first_line: Optional[tuple[float, float, float, float]] = None,
    second_line: Optional[tuple[float, float, float, float]] = None,
    tolerance: Optional[float] = None,
) -> Optional[_FaceBreak]:
    if first_line is None:
        first_line = _line_geometry(first)
    if second_line is None:
        second_line = _line_geometry(second)
    if (tolerance is not None and first_line is not None and second_line is not None
            and near_axis(first_line, tolerance) and near_axis(second_line, tolerance)):
        tolerance = None
    if first_line is None or second_line is None or not _collinear(first_line, second_line, tolerance):
        return None
    return _face_break_from_proven_collinear_lines(
        first, second, first_line=first_line, second_line=second_line,
        tolerance=tolerance,
    )


def _face_break_from_proven_collinear_lines(
    first: SourceObservationRecord,
    second: SourceObservationRecord,
    *,
    first_line: tuple[float, float, float, float],
    second_line: tuple[float, float, float, float],
    tolerance: Optional[float] = None,
) -> Optional[_FaceBreak]:
    """Build a break from the exact same ordered, already-proven line pair."""
    if tolerance is not None and near_axis(first_line, tolerance) and near_axis(second_line, tolerance):
        tolerance = None
    direction = _canonical_direction(first_line)
    first_values = sorted(
        (_projection((first_line[0], first_line[1]), direction),
         _projection((first_line[2], first_line[3]), direction))
    )
    second_values = sorted(
        (_projection((second_line[0], second_line[1]), direction),
         _projection((second_line[2], second_line[3]), direction))
    )
    if first_values[0] <= second_values[0]:
        left_record, left_line, left_values = first, first_line, first_values
        right_record, right_line, right_values = second, second_line, second_values
    else:
        left_record, left_line, left_values = second, second_line, second_values
        right_record, right_line, right_values = first, first_line, first_values
    gap_start = left_values[1]
    gap_end = right_values[0]
    if gap_end - gap_start <= (_COORD_EQ_ABS_TOL if tolerance is None else tolerance):
        return None
    start_point = _endpoint_at_projection(left_line, direction, gap_start)
    end_point = _endpoint_at_projection(right_line, direction, gap_end)
    if start_point is None or end_point is None:
        return None
    return _FaceBreak(
        first=left_record,
        second=right_record,
        gap_start=gap_start,
        gap_end=gap_end,
        start_point=start_point,
        end_point=end_point,
        direction=direction,
    )


def _same_gap(left: _FaceBreak, right: _FaceBreak, tolerance: Optional[float] = None) -> bool:
    if tolerance is not None and all(min(abs(a), abs(b)) <= _COORD_EQ_ABS_TOL for a, b in (left.direction, right.direction)):
        tolerance = None
    limit = _COORD_EQ_ABS_TOL if tolerance is None else 4.0 * tolerance  # projections on two slightly different axes
    if abs(left.gap_start - right.gap_start) > limit:
        return False
    if abs(left.gap_end - right.gap_end) > limit:
        return False
    dot = left.direction[0] * right.direction[0] + left.direction[1] * right.direction[1]
    return abs(abs(dot) - 1.0) <= _PARALLEL_REL_TOL


def _distinct_parallel_axes(left: _FaceBreak, right: _FaceBreak) -> bool:
    delta = (
        right.start_point[0] - left.start_point[0],
        right.start_point[1] - left.start_point[1],
    )
    return abs(_cross(left.direction, delta)) > _COORD_EQ_ABS_TOL


def _canonical_line(record: SourceObservationRecord) -> tuple[tuple[float, float], tuple[float, float]]:
    line = _line_geometry(record)
    if line is None:
        return ((0.0, 0.0), (0.0, 0.0))
    first = (round(line[0], 6), round(line[1], 6))
    second = (round(line[2], 6), round(line[3], 6))
    return tuple(sorted((first, second)))  # type: ignore[return-value]



def _physical_opening_geometry_identity(
    candidate: CandidateSemanticOpening,
    records: Sequence[SourceObservationRecord],
    records_by_observation_id: Mapping[str, SourceObservationRecord] | None = None,
) -> tuple[tuple[tuple[float, float], tuple[float, float]], ...]:
    """Return the producer-independent physical geometry key for one opening.

    Evidence/snapshot identifiers remain provenance, not physical identity.
    Positive physical-opening candidates are supported by source-visible line
    geometry; every declared support observation must therefore resolve to one
    finite line before a stable physical identity can be published.

    ``records_by_observation_id`` is an optional lookup over exactly ``records``
    in which every ``str(observation_id)`` occurs once (see
    PhysicalOpeningAuthority._visible_records_by_observation_id). It selects the
    same support records as scanning ``records`` without walking the whole
    snapshot once per candidate.
    """

    support_ids = {str(value) for value in candidate.source_observation_ids}
    if records_by_observation_id is None:
        support_records = tuple(
            record
            for record in records
            if str(record.observation_id) in support_ids
        )
    else:
        support_records = tuple(
            records_by_observation_id[support_id]
            for support_id in support_ids
            if support_id in records_by_observation_id
        )
    if {str(record.observation_id) for record in support_records} != support_ids:
        return ()
    geometry = tuple(
        sorted({_canonical_line(record) for record in support_records})
    )
    if (
        not geometry
        or any(
            first == second == (0.0, 0.0)
            for first, second in geometry
        )
    ):
        return ()
    return geometry


_FRAME_TOL = 1e-5


@dataclass(frozen=True)
class _StructureFrame:
    """A jamb-bounded two-face structure in its own axes: along the faces, across them."""

    direction: tuple[float, float]
    normal: tuple[float, float]
    gap_start: float
    gap_end: float
    face_offsets: tuple[float, ...]
    face_line_ids: tuple[tuple[str, ...], ...]      # the face lines on each offset, same order as face_offsets


def _unit_direction(line: tuple[float, float, float, float]) -> tuple[float, float]:
    dx, dy = line[2] - line[0], line[3] - line[1]
    length = math.hypot(dx, dy)
    return (dx / length, dy / length)


def _clusters(values: Sequence[float], tolerance: float) -> list[float]:
    found: list[float] = []
    for value in sorted(values):
        if not found or value - found[-1] > tolerance:
            found.append(value)
    return found


def _structure_frame(
    observation_ids: Sequence[str],
    records_by_id: Mapping[str, SourceObservationRecord],
) -> Optional[_StructureFrame]:
    """Axes, gap and face offsets of the lines of one or more jamb-bounded two-face structures.

    The larger orientation class is the faces and the other the jambs; the jambs must be perpendicular to the faces
    and sit at exactly two stations, which are the gap. Anything else has no frame."""
    lines: list[tuple[str, tuple[float, float, float, float]]] = []
    for observation_id in observation_ids:
        record = records_by_id.get(str(observation_id))
        line = _line_geometry(record) if record is not None else None
        if line is None:
            return None
        lines.append((str(observation_id), line))
    if len(lines) < 6:
        return None
    base = _unit_direction(lines[0][1])
    parallel = [i for i, line in lines if abs(_cross(base, _unit_direction(line))) <= _COORD_EQ_ABS_TOL]
    other = [i for i, _ in lines if i not in set(parallel)]
    if len(parallel) == len(other):
        return None
    face_ids, jamb_ids = (parallel, other) if len(parallel) > len(other) else (other, parallel)
    by_line = dict(lines)
    d = _unit_direction(by_line[face_ids[0]])
    if d[0] < 0 or (d[0] == 0 and d[1] < 0):
        d = (-d[0], -d[1])
    n = (-d[1], d[0])
    if any(abs(_cross(d, _unit_direction(by_line[i]))) <= _COORD_EQ_ABS_TOL or
           abs(d[0] * _unit_direction(by_line[i])[0] + d[1] * _unit_direction(by_line[i])[1]) > _COORD_EQ_ABS_TOL
           for i in jamb_ids):
        return None
    if any(abs(_cross(d, _unit_direction(by_line[i]))) > _COORD_EQ_ABS_TOL for i in face_ids):
        return None
    stations = _clusters(
        [_projection(((by_line[i][0] + by_line[i][2]) / 2.0, (by_line[i][1] + by_line[i][3]) / 2.0), d) for i in jamb_ids],
        _FRAME_TOL)
    face_offset_of = {
        i: _projection(((by_line[i][0] + by_line[i][2]) / 2.0, (by_line[i][1] + by_line[i][3]) / 2.0), n) for i in face_ids}
    offsets = _clusters(list(face_offset_of.values()), _FRAME_TOL)
    if len(stations) != 2 or len(offsets) < 2:
        return None
    on_offset = tuple(
        tuple(sorted(i for i, value in face_offset_of.items() if abs(value - offset) <= _FRAME_TOL)) for offset in offsets)
    return _StructureFrame(d, n, stations[0], stations[1], tuple(offsets), on_offset)


def _in_axes_of(
    frame: _StructureFrame,
    other: _StructureFrame,
) -> Optional[tuple[tuple[float, float], tuple[tuple[float, tuple[str, ...]], ...]]]:
    """``other``'s gap stations and (face offset, face lines) along ``frame``'s axes, or None when not parallel."""
    if abs(_cross(frame.direction, other.direction)) > _COORD_EQ_ABS_TOL:
        return None
    sign = 1.0 if frame.direction[0] * other.direction[0] + frame.direction[1] * other.direction[1] > 0.0 else -1.0
    stations = tuple(sorted(sign * value for value in (other.gap_start, other.gap_end)))
    faces = tuple(sorted(
        (sign * offset, ids) for offset, ids in zip(other.face_offsets, other.face_line_ids)))
    return (stations[0], stations[1]), faces


def _shared_host_face(first: _StructureFrame, second: _StructureFrame) -> Optional[float]:
    """The offset of the ONE wall face two jamb-bounded structures verifiably share, or None.

    A shared jamb, a shared cap or any overlap of observation ids is not enough. Both structures must have the same
    two jamb stations and two face offsets each; exactly one offset is common to both, the face lines on it are the
    very same lines in both, and the two structures lie on opposite sides of it (so they are stacked layers of one wall
    and not two readings of the depth of the same wall)."""
    aligned = _in_axes_of(first, second)
    if aligned is None:
        return None
    stations, faces = aligned
    if (abs(first.gap_start - stations[0]) > _FRAME_TOL or abs(first.gap_end - stations[1]) > _FRAME_TOL
            or len(first.face_offsets) != 2 or len(faces) != 2):
        return None
    common = [(i, j) for i, offset in enumerate(first.face_offsets) for j, (other, _) in enumerate(faces)
              if abs(offset - other) <= _FRAME_TOL]
    if len(common) != 1:
        return None
    i, j = common[0]
    if not first.face_line_ids[i] or first.face_line_ids[i] != faces[j][1]:
        return None
    if (first.face_offsets[1 - i] - first.face_offsets[i]) * (faces[1 - j][0] - faces[j][0]) >= 0.0:
        return None
    return first.face_offsets[i]


def _is_stack_of_layers(group: Sequence[CandidateSemanticOpening], frames: Mapping[str, _StructureFrame]) -> bool:
    """True when the structures, ordered across the wall, each rest on the face the next one starts from."""
    ordered = sorted(group, key=lambda c: c.candidate_id)
    reference = frames[ordered[0].candidate_id]
    spans = []
    for candidate in ordered:
        aligned = _in_axes_of(reference, frames[candidate.candidate_id])
        if aligned is None or len(aligned[1]) != 2:
            return False
        spans.append((aligned[1][0][0], aligned[1][1][0], candidate))
    spans.sort(key=lambda span: (span[0], span[1], span[2].candidate_id))
    for (_, high, lower), (low, _, upper) in zip(spans, spans[1:]):
        if (abs(high - low) > _FRAME_TOL
                or _shared_host_face(frames[lower.candidate_id], frames[upper.candidate_id]) is None):
            return False
    return True


def _same_source(first: CandidateSemanticOpening, second: CandidateSemanticOpening) -> bool:
    return all(getattr(first, name) == getattr(second, name) for name in (
        "document_id", "revision_id", "source_sha256", "snapshot_id", "page_id", "viewport_id", "structural_pattern"))


def _merge_layered_structures(
    candidates: Sequence[CandidateSemanticOpening],
    records_by_id: Mapping[str, SourceObservationRecord],
) -> tuple[CandidateSemanticOpening, ...]:
    """One opening per stack of jamb-bounded structures that verifiably share a wall face across one gap.

    A wall drawn in layers (masonry, lining, return) gives one six-line structure per pair of adjacent layers, all
    with the same two jambs' stations. Two such structures are layers of ONE opening only when they come from the same
    document, revision, snapshot, page and viewport, have the same gap and share one host face (the same face lines at
    the same offset) with the structures on opposite sides of it (``_shared_host_face``). Sharing a jamb, a cap or any
    other observation does not merge anything. The structures connected this way must also form a clean stack across
    the wall (each starts where the previous one ends); a connected set that is not one, such as two readings of
    the depth on the same side of a shared face bridged by a third, is NOT merged, so its structures stay as rivals
    for the caller to see as a conflict. Structures that share nothing, and structures whose frame cannot be read,
    are left apart."""
    frames = {c.candidate_id: _structure_frame(c.source_observation_ids, records_by_id) for c in candidates}
    parent = {c.candidate_id: c.candidate_id for c in candidates}

    def root(key: str) -> str:
        while parent[key] != key:
            parent[key] = parent[parent[key]]
            key = parent[key]
        return key

    ordered = sorted(candidates, key=lambda c: c.candidate_id)
    for index, first in enumerate(ordered):
        a = frames[first.candidate_id]
        if a is None:
            continue
        for second in ordered[index + 1:]:
            b = frames[second.candidate_id]
            if b is None or not _same_source(first, second) or _shared_host_face(a, b) is None:
                continue
            parent[root(first.candidate_id)] = root(second.candidate_id)
    groups: dict[str, list[CandidateSemanticOpening]] = {}
    for candidate in ordered:
        groups.setdefault(root(candidate.candidate_id), []).append(candidate)
    merged: list[CandidateSemanticOpening] = []
    for group in groups.values():
        if len(group) == 1 or not _is_stack_of_layers(group, frames):
            merged.extend(group)
            continue
        ids = tuple(sorted({i for c in group for i in c.source_observation_ids}))
        roots = tuple(sorted({i for c in group for i in c.source_lineage_root_ids}))
        merged.append(replace(
            group[0],
            candidate_id=stable_contract_id("layered_physical_opening_candidate", {"members": ids}, digest_chars=32),
            source_observation_ids=ids,
            source_lineage_root_ids=roots,
            reason_codes=_dedupe_reason_codes(
                tuple(code for c in group for code in c.reason_codes), (LAYERED_FACES_OF_ONE_GAP,)),
        ))
    return tuple(sorted(merged, key=lambda c: c.candidate_id))


def _seeded_rival_layer_atoms(
    observation: SourceObservationRecord,
    rivals: Sequence[tuple[CandidateSemanticOpening, Sequence[str]]],
) -> tuple[EvidenceAtom, ...]:
    """One typed opposing atom per structure the seeded proof set aside because of a wall-face stub.

    A set-aside structure is a competing reading of the same opening, not a disproved one: no producer authenticates
    whether the stub is wall or window-frame linework, so the atom says the role is unresolved. It carries the
    structure's lines and the stub lines, and is a CANDIDATE that only opposes; it closes nothing."""
    from pb_wall_room_topology_typed_negative_evidence import KIND_UNKNOWN, POLARITY_OPPOSING

    atoms = []
    for structure, stub_ids in sorted(rivals, key=lambda row: row[0].candidate_id):
        metadata = dict(
            revision_id=observation.revision_id, source_sha256=observation.source_sha256,
            snapshot_id=observation.snapshot_id, polarity=POLARITY_OPPOSING,
            rival_candidate_id=structure.candidate_id,
            source_observation_ids=tuple(sorted(structure.source_observation_ids)),
            opposing_observation_ids=tuple(sorted(str(i) for i in stub_ids)),
            role_status="unresolved_no_producer_authenticated_role")
        atoms.append(EvidenceAtom(
            evidence_id=stable_contract_id("seeded_competing_layer_stub", metadata, digest_chars=32),
            document_id=observation.document_id, page_id=str(observation.page_id), kind=KIND_UNKNOWN,
            method="seeded_existence_interior_stub_rule", status=EvidenceResolutionStatus.CANDIDATE,
            reason_codes=(SEEDED_COMPETING_LAYER_UNRESOLVED,), metadata=metadata))
    return tuple(atoms)


class _PageInkIndex:
    """One page's records with the lookups every existence proof on that page repeats.

    It answers nothing itself: ``near`` only drops visible lines that are provably outside a frame's gap or wall band
    (by a whole point, against tolerances of thousandths), and the exact scalar checks still decide on the rest."""

    _SLACK_PT = 1.0

    def __init__(self, records: Sequence[SourceObservationRecord], page_id: object):
        self.records = [record for record in records if record.page_id == page_id]
        self.by_id = {str(record.observation_id): record for record in self.records}
        self.findings: dict[tuple[str, ...], tuple[float, float] | None] = {}
        self._visible: list[SourceObservationRecord] = []
        self._lines = None

    def near(self, frame: _StructureFrame) -> Sequence[SourceObservationRecord]:
        import numpy as np

        if self._lines is None:
            lines = []
            for record in self.records:
                if record.observation_kind not in {NATIVE_PDF_VISIBLE_SEGMENT, RASTER_PDF_VISIBLE_SEGMENT}:
                    continue
                line = _line_geometry(record)
                if line is not None:
                    self._visible.append(record)
                    lines.append(line)
            self._lines = np.asarray(lines, dtype=float).reshape(len(lines), 4)
        x1, y1, x2, y2 = self._lines.T
        kept = np.ones(len(self._visible), dtype=bool)
        for axis, low, high in (
                (frame.direction, frame.gap_start, frame.gap_end),
                (frame.normal, min(frame.face_offsets), max(frame.face_offsets))):
            first, second = x1 * axis[0] + y1 * axis[1], x2 * axis[0] + y2 * axis[1]
            kept &= (np.maximum(first, second) >= low - self._SLACK_PT) & (
                np.minimum(first, second) <= high + self._SLACK_PT)
        return [self._visible[i] for i in np.flatnonzero(kept)]


def _seeded_ink_checks(
    frame: _StructureFrame,
    member_ids: frozenset,
    accounted_ids: frozenset,
    records: Sequence[SourceObservationRecord],
) -> tuple[tuple[str, ...], tuple[str, ...], tuple[str, ...]]:
    """Visible lines the restricted universe never saw: (face stubs inside the gap, unaccounted interior ink, face
    ink that continues into the gap).

    A stub is the six-line enumerator's own negative evidence, applied with its own definition: a line collinear with
    one of the structure's faces that lies strictly INSIDE the gap (both ends clear of the two jamb stations) proves the
    two face pieces are not adjacent boundaries. Face ink that is not a stub but still overlaps the gap (anchored at a
    jamb, running jamb to jamb, or several segments that together do) is wall face continuing across the opening: the
    enumerator keeps such a line as a possible cap for the annotation checks, but an existence proof for a named
    opening cannot, so it is its own negative and, unlike interior ink, no naming by the caller excuses it. Any other
    visible line that overlaps the gap and lies strictly between the outermost faces must be named by the caller. That
    includes a line running ACROSS the aperture (a post, a mullion, a full-thickness pier): it has no length along the
    wall, but it is inside the gap when its position along the wall lies strictly between the jamb stations and its
    depth overlaps the wall band. A line on a jamb station (a return), or outside the gap or the band, is not."""
    low, high = frame.gap_start + _FRAME_TOL, frame.gap_end - _FRAME_TOL
    inner_low, inner_high = min(frame.face_offsets) + _FRAME_TOL, max(frame.face_offsets) - _FRAME_TOL
    stubs: list[str] = []
    unaccounted: list[str] = []
    continuing: list[str] = []
    for record in records:
        observation_id = str(record.observation_id)
        if observation_id in member_ids or record.observation_kind not in {
                NATIVE_PDF_VISIBLE_SEGMENT, RASTER_PDF_VISIBLE_SEGMENT}:
            continue
        line = _line_geometry(record)
        if line is None:
            continue
        a = sorted((_projection((line[0], line[1]), frame.direction), _projection((line[2], line[3]), frame.direction)))
        if not (a[1] > low and a[0] < high):
            continue
        offsets = (_projection((line[0], line[1]), frame.normal), _projection((line[2], line[3]), frame.normal))
        if (abs(_cross(frame.direction, _unit_direction(line))) <= _COORD_EQ_ABS_TOL
                and abs(offsets[0] - offsets[1]) <= _FRAME_TOL
                and any(abs(offsets[0] - face) <= _FRAME_TOL for face in frame.face_offsets)):
            # a line lying ON a face must overlap the gap by a positive length to be face ink in it
            if not min(a[1], high) - max(a[0], low) > _FRAME_TOL:
                continue
            if a[0] > frame.gap_start + _COORD_EQ_ABS_TOL and a[1] < frame.gap_end - _COORD_EQ_ABS_TOL:
                stubs.append(observation_id)
            else:
                continuing.append(observation_id)
            continue
        if max(offsets) > inner_low and min(offsets) < inner_high and observation_id not in accounted_ids:
            unaccounted.append(observation_id)
    return tuple(sorted(stubs)), tuple(sorted(unaccounted)), tuple(sorted(continuing))


MICRO_GAP_SHORTER_THAN_WALL = "opening_gap_shorter_than_host_wall_thickness"
MICRO_GAP_WALL_FACE_CROSSES = "opening_gap_crossed_by_continuing_wall_face"
OWNER_EXCLUDED_GREEN_INK_OPENING = "opening_drawn_entirely_in_owner_excluded_green_ink"


def _owner_excluded_green_ink(color) -> bool:
    from pb_layered_wall_doorway_room_ring_shadow import _owner_excluded_green_ink as owner_green
    return owner_green(None if color is None else tuple(color))
_MICRO_GAP_INK_SLACK = 0.25  # of the wall thickness, so it is the same share at any drawing scale


def _micro_gap_without_opening_ink(
    frame: _StructureFrame,
    member_ids: frozenset,
    records: Sequence[SourceObservationRecord],
    *,
    page_index: Optional[_PageInkIndex] = None,
    require_face_crossing: bool = False,
) -> tuple[float, float] | None:
    """(gap, wall thickness) when a jamb-bounded gap is shorter than the wall it interrupts and nothing is drawn only
    inside it (MAX 7245213898).

    The thickness is measured from the wall's own face lines, never from the gap, so the test is a ratio that does not
    depend on the drawing scale. Ink confined to the aperture (glazing, a leaf, a mullion) is opening evidence and keeps
    it; wall ink running past the jambs is not. Nothing is removed: the caller abstains and keeps the candidate.

    With ``require_face_crossing`` the gap must also carry positive non-opening evidence: a visible line on one of the
    structure's own faces overlaps the gap (wall face continuing across it, or a face stub inside it). A clear gap with
    no face ink across it is kept, however narrow, because nothing on the source says the wall is unbroken there."""
    gap = frame.gap_end - frame.gap_start
    thickness = max(frame.face_offsets) - min(frame.face_offsets)
    if not gap < thickness - _FRAME_TOL:
        return None
    stubs, interior, continuing = _seeded_ink_checks(
        frame, member_ids, frozenset(), records if page_index is None else page_index.near(frame))
    by_id = ({str(record.observation_id): record for record in records} if page_index is None
             else page_index.by_id)
    if require_face_crossing and not _face_ink_spans_gap(frame, (*stubs, *continuing), by_id):
        return None
    slack = _MICRO_GAP_INK_SLACK * thickness
    for observation_id in interior:
        line = _line_geometry(by_id[observation_id])
        start, end = sorted((_projection((line[0], line[1]), frame.direction),
                             _projection((line[2], line[3]), frame.direction)))
        if start >= frame.gap_start - slack and end <= frame.gap_end + slack:
            return None
    return gap, thickness


def _face_ink_spans_gap(
    frame: _StructureFrame,
    observation_ids: Sequence[str],
    by_id: Mapping[str, SourceObservationRecord],
) -> bool:
    """Whether the face ink on ONE of the structure's faces covers the whole gap, jamb to jamb.

    A fragment that only reaches part way into the gap (a frame line, a stop, a hatch end) is not the wall drawn across
    it; only an unbroken face, alone or as touching collinear pieces, is positive non-opening evidence."""
    by_face: dict[int, list[tuple[float, float]]] = {}
    for observation_id in observation_ids:
        line = _line_geometry(by_id[observation_id])
        if line is None:
            continue
        offset = 0.5 * (_projection((line[0], line[1]), frame.normal) + _projection((line[2], line[3]), frame.normal))
        faces = [index for index, face in enumerate(frame.face_offsets) if abs(offset - face) <= _FRAME_TOL]
        if not faces:
            continue
        by_face.setdefault(faces[0], []).append(tuple(sorted((_projection((line[0], line[1]), frame.direction),
                                                               _projection((line[2], line[3]), frame.direction)))))
    for intervals in by_face.values():
        reach = frame.gap_start + _FRAME_TOL
        for start, end in sorted(intervals):
            if start > reach:
                break
            reach = max(reach, end)
        if reach >= frame.gap_end - _FRAME_TOL:
            return True
    return False


def _aperture_corners(frame: _StructureFrame) -> list[tuple[float, float]]:
    d, n = frame.direction, frame.normal
    low, high = min(frame.face_offsets), max(frame.face_offsets)
    return [(a * d[0] + b * n[0], a * d[1] + b * n[1]) for a in (frame.gap_start, frame.gap_end) for b in (low, high)]


def _apertures_overlap(first: _StructureFrame, second: _StructureFrame) -> bool:
    """Whether two jamb-bounded apertures describe the same stretch of wall.

    In the same wall direction they overlap when their gaps overlap along the wall AND their depth bands overlap or
    abut (layers of one gap abut): two gaps at different depths, or consecutive gaps along one wall, do not. In
    different directions they overlap when the oriented rectangles overlap in area."""
    aligned = _in_axes_of(first, second)
    if aligned is not None:
        (start, end), faces = aligned
        along = min(first.gap_end, end) - max(first.gap_start, start)
        depth = min(max(first.face_offsets), faces[-1][0]) - max(min(first.face_offsets), faces[0][0])
        return along > _FRAME_TOL and depth >= -_FRAME_TOL
    first_corners, second_corners = _aperture_corners(first), _aperture_corners(second)
    for axis in (first.direction, first.normal, second.direction, second.normal):
        a = [_projection(point, axis) for point in first_corners]
        b = [_projection(point, axis) for point in second_corners]
        if min(max(a), max(b)) - max(min(a), min(b)) <= _FRAME_TOL:
            return False
    return True


def _source_member_partition_detail(
    left_ids: Sequence[str],
    right_ids: Sequence[str],
    records_by_id: Mapping[str, SourceObservationRecord],
    *,
    left_box: Optional[Sequence[float]] = None,
    right_box: Optional[Sequence[float]] = None,
) -> tuple[str, str, tuple[float, ...], tuple[float, ...]]:
    """(verdict, basis, left extent, right extent) behind ``_source_member_partition``.

    The physical extents of the two apertures decide; shared observations only refine. Two apertures that overlap
    describe the same stretch of wall whether or not they share a single source line (the same wall read twice from
    different lines), so they are ``overlapping_extent``, neither the same nor distinct. Extents that cannot be read
    from the source (a record with neither a source-measured aperture box nor a readable jamb-bounded frame, or a box
    on one side only) are ``unproven``. Apertures that are apart are ``disjoint`` when they share no observation, and
    ``partitioned`` when they share wall support: every shared line must be a wall face piece outside both gaps
    (support between two windows in one wall); a shared jamb or cap, or a shared line that enters a gap, is
    ``unproven``. A record that carries its own source-measured aperture box (the raster framed path) is compared by
    that box. The extents returned are (along start, along end, depth low, depth high) in the left structure's axes,
    left first, or the boxes; they are empty for oriented rectangles in different directions. Different record ids
    alone prove neither identity nor distinctness."""
    shared = set(map(str, left_ids)) & set(map(str, right_ids))
    if left_box is not None or right_box is not None:
        if left_box is None or right_box is None or len(left_box) != 4 or len(right_box) != 4:
            return "unproven", "raster_aperture_box", (), ()
        extents = (tuple(float(v) for v in left_box), tuple(float(v) for v in right_box))
        overlap_x = min(left_box[2], right_box[2]) - max(left_box[0], right_box[0])
        overlap_y = min(left_box[3], right_box[3]) - max(left_box[1], right_box[1])
        if overlap_x > _FRAME_TOL and overlap_y > _FRAME_TOL:
            return "overlapping_extent", "raster_aperture_box", extents[0], extents[1]
        return ("partitioned" if shared else "disjoint"), "raster_aperture_box", extents[0], extents[1]
    first = _structure_frame(tuple(map(str, left_ids)), records_by_id)
    second = _structure_frame(tuple(map(str, right_ids)), records_by_id)
    if first is None or second is None:
        return "unproven", "native_aperture_extents", (), ()
    aligned = _in_axes_of(first, second)
    extents: tuple[tuple[float, ...], tuple[float, ...]] = ((), ())
    if aligned is not None:
        extents = (
            (first.gap_start, first.gap_end, min(first.face_offsets), max(first.face_offsets)),
            (aligned[0][0], aligned[0][1], aligned[1][0][0], aligned[1][-1][0]))
    if _apertures_overlap(first, second):
        return "overlapping_extent", "native_aperture_extents", extents[0], extents[1]
    if not shared:
        return "disjoint", "native_aperture_extents", extents[0], extents[1]
    if aligned is None:
        return "unproven", "native_aperture_extents", extents[0], extents[1]
    gaps = ((first.gap_start, first.gap_end), aligned[0])
    for member in sorted(shared):
        record = records_by_id.get(member)
        line = _line_geometry(record) if record is not None else None
        if line is None or abs(_cross(first.direction, _unit_direction(line))) > _COORD_EQ_ABS_TOL:
            return "unproven", "native_aperture_extents", extents[0], extents[1]
        span = sorted((_projection((line[0], line[1]), first.direction), _projection((line[2], line[3]), first.direction)))
        if any(min(span[1], high) - max(span[0], low) > _FRAME_TOL for low, high in gaps):
            return "unproven", "native_aperture_extents", extents[0], extents[1]
    return "partitioned", "native_aperture_extents", extents[0], extents[1]


def _source_member_partition(
    left_ids: Sequence[str],
    right_ids: Sequence[str],
    records_by_id: Mapping[str, SourceObservationRecord],
    *,
    left_box: Optional[Sequence[float]] = None,
    right_box: Optional[Sequence[float]] = None,
) -> str:
    """Whether two openings that rest on some of the same source lines are physically apart (see the detail function)."""
    return _source_member_partition_detail(
        left_ids, right_ids, records_by_id, left_box=left_box, right_box=right_box)[0]


def _face_ink_inventory(
    frame: _StructureFrame,
    member_ids: frozenset,
    records_by_id: Mapping[str, SourceObservationRecord],
    records: Sequence[SourceObservationRecord],
) -> tuple[tuple[SeededFaceInk, ...], tuple[str, ...]]:
    """(face ink located relative to the gap, interior ink ids) for one structure.

    The set of lines is exactly the one ``_seeded_ink_checks`` returns as stubs and continuing face ink (and its
    interior ink), so the veto and the inventory cannot disagree about what is there."""
    stubs, interior, continuing = _seeded_ink_checks(frame, member_ids, frozenset(), records)
    eq = _COORD_EQ_ABS_TOL
    ink = []
    for observation_id in sorted(set(stubs) | set(continuing)):
        line = _line_geometry(records_by_id[observation_id])
        along = sorted((_projection((line[0], line[1]), frame.direction), _projection((line[2], line[3]), frame.direction)))
        start, end = along
        start_relation = "beyond" if start < frame.gap_start - eq else ("at" if start <= frame.gap_start + eq else "within")
        end_relation = "beyond" if end > frame.gap_end + eq else ("at" if end >= frame.gap_end - eq else "within")
        beyond = (start_relation, end_relation).count("beyond")
        locality = ("opening_local", "extends_past_one_jamb", "extends_past_both_jambs")[beyond]
        ink.append(SeededFaceInk(
            observation_id=observation_id, face_offset=_projection((line[0], line[1]), frame.normal),
            along_start=start, along_end=end, start_relation=start_relation, end_relation=end_relation,
            extent_class="_".join(sorted((start_relation, end_relation))), locality=locality))
    return tuple(ink), tuple(interior)


def _raster_px(value_pt: float, dpi: int, *, minimum: int = 1) -> int:
    return max(int(minimum), int(round(float(value_pt) * float(dpi) / 72.0)))


def _raster_aperture_boxes_overlap(
    left: Sequence[float],
    right: Sequence[float],
) -> bool:
    return (
        min(left[2], right[2]) - max(left[0], right[0]) > _COORD_EQ_ABS_TOL
        and min(left[3], right[3]) - max(left[1], right[1]) > _COORD_EQ_ABS_TOL
    )


def _raster_odd(value: int) -> int:
    value = int(value)
    return value if value % 2 == 1 else value + 1


def _raster_pt(value_px: float, dpi: int) -> float:
    return round(float(value_px) * 72.0 / float(dpi), 6)


def _raster_box_pt(
    box_px: Sequence[float],
    dpi: int,
) -> tuple[float, float, float, float]:
    values = tuple(float(value) for value in box_px)
    if len(values) != 4:
        raise ValueError("raster box must contain four coordinates")
    return (
        _raster_pt(values[0], dpi),
        _raster_pt(values[1], dpi),
        _raster_pt(values[2] + 1.0, dpi),
        _raster_pt(values[3] + 1.0, dpi),
    )


def _raster_geometry_pt(
    geometry_px: Sequence[float],
    dpi: int,
) -> tuple[float, float, float, float]:
    values = tuple(_raster_pt(value, dpi) for value in geometry_px)
    if len(values) != 4:
        raise ValueError("raster geometry must contain four coordinates")
    return values  # type: ignore[return-value]


def _raster_to_page_box(
    box: tuple[int, int, int, int],
    axis: str,
) -> tuple[int, int, int, int]:
    if axis == "horizontal":
        return box
    return (box[1], box[0], box[3], box[2])


def _raster_axis_registration_scales(
    axis: str,
    registration_scale: tuple[float, float],
) -> tuple[float, float]:
    sx, sy = (float(value) for value in registration_scale)
    if (
        not math.isfinite(sx)
        or not math.isfinite(sy)
        or sx <= 0.0
        or sy <= 0.0
    ):
        raise ValueError("registration_scale must contain positive finite values")
    if axis == "horizontal":
        return sx, sy
    if axis == "vertical":
        return sy, sx
    raise ValueError("axis must be horizontal or vertical")


def _raster_scaled_px(
    value_pt: float,
    dpi: int,
    scale: float,
    *,
    minimum: int = 1,
) -> int:
    if not math.isfinite(float(scale)) or float(scale) <= 0.0:
        raise ValueError("registration scale must be positive and finite")
    return max(
        int(minimum),
        int(round(float(value_pt) * float(dpi) / 72.0 * float(scale))),
    )


def _raster_band_boxes(
    thick: np.ndarray,
    *,
    dpi: int,
    axis: str,
    registration_scale: tuple[float, float] = (1.0, 1.0),
) -> tuple[tuple[int, int, int, int], ...]:
    """Return reviewed solid wall-band pieces in page pixel coordinates."""

    work = thick if axis == "horizontal" else np.ascontiguousarray(thick.T)
    along_scale, cross_scale = _raster_axis_registration_scales(
        axis,
        registration_scale,
    )
    run = _raster_odd(
        _raster_scaled_px(RASTER_BAND_MIN_RUN_PT, dpi, along_scale)
    )
    kernel = cv2.getStructuringElement(cv2.MORPH_RECT, (run, 1))
    band = cv2.morphologyEx(work, cv2.MORPH_OPEN, kernel)
    count, _labels, stats, _centroids = cv2.connectedComponentsWithStats(
        band,
        connectivity=8,
    )
    solid = _raster_scaled_px(RASTER_POCHE_MIN_PT, dpi, cross_scale)
    tmax = _raster_scaled_px(
        RASTER_BAND_MAX_THICKNESS_PT,
        dpi,
        cross_scale,
    )
    boxes: list[tuple[int, int, int, int]] = []
    for index in range(1, int(count)):
        x = int(stats[index, cv2.CC_STAT_LEFT])
        y = int(stats[index, cv2.CC_STAT_TOP])
        width = int(stats[index, cv2.CC_STAT_WIDTH])
        height = int(stats[index, cv2.CC_STAT_HEIGHT])
        if (
            height < solid
            or height > tmax
            or (width / along_scale)
            < RASTER_BAND_MIN_ASPECT * (height / cross_scale)
        ):
            continue
        analysis_box = (x, y, x + width - 1, y + height - 1)
        boxes.append(_raster_to_page_box(analysis_box, axis))
    return tuple(sorted(set(boxes)))


def _raster_analysis_box(
    page_box: tuple[int, int, int, int],
    axis: str,
) -> tuple[int, int, int, int]:
    if axis == "horizontal":
        return page_box
    return (page_box[1], page_box[0], page_box[3], page_box[2])


def _raster_end_interval(
    work_thick: np.ndarray,
    piece_box: tuple[int, int, int, int],
    *,
    at_high_end: bool,
    window: int,
) -> Optional[tuple[int, int]]:
    x0, y0, x1, y1 = piece_box
    if at_high_end:
        xs = max(x1 - window + 1, 0), x1 + 1
    else:
        xs = x0, min(x0 + window, work_thick.shape[1])
    sub = work_thick[y0 : y1 + 1, xs[0] : xs[1]]
    if sub.size == 0:
        return None
    coverage = sub.mean(axis=1)
    rows = np.where(coverage >= _RASTER_END_COVERAGE)[0]
    if rows.size == 0:
        return None
    return y0 + int(rows.min()), y0 + int(rows.max())


def _raster_pair_flanks(
    work_thick: np.ndarray,
    boxes: Sequence[tuple[int, int, int, int]],
    *,
    dpi: int,
    along_scale: float = 1.0,
    cross_scale: float = 1.0,
) -> tuple[_RasterBandPair, ...]:
    """Retain every owner of the first source-occupied continuation column.

    Source row occupancy proves adjacency, but an arbitrary bounding-box hit
    cannot prove ownership. Multiple owner envelopes remain explicit ambiguous
    hypotheses; input order must never choose which one becomes an opening.
    """

    window = _raster_scaled_px(_RASTER_END_WINDOW_PT, dpi, along_scale)
    min_gap_floor = _raster_scaled_px(
        _RASTER_MIN_OPENING_GAP_PT,
        dpi,
        along_scale,
    )
    width = work_thick.shape[1]
    boxes = tuple(sorted(tuple(int(value) for value in box) for box in boxes))
    box_array = np.asarray(tuple(boxes), dtype=np.int64).reshape(-1, 4)
    pairs: list[_RasterBandPair] = []
    for a in boxes:
        rows = _raster_end_interval(
            work_thick,
            a,
            at_high_end=True,
            window=window,
        )
        if rows is None:
            continue
        r0, r1 = rows
        start = a[2] + 1
        if start >= width:
            continue
        profile = work_thick[r0 : r1 + 1, :].mean(axis=0)
        tail = profile[start:]
        solid_hits = np.where(tail >= _RASTER_END_COVERAGE)[0]
        partial_hits = np.where(tail > _RASTER_CLEAN_GAP_MAX_PARTIAL)[0]
        if solid_hits.size == 0:
            continue
        position = start + int(solid_hits[0])
        hit = np.where(
            (box_array[:, 0] <= position)
            & (position <= box_array[:, 2])
            & ~((box_array[:, 3] < r0) | (box_array[:, 1] > r1))
        )[0]
        if hit.size == 0:
            continue
        for partner_index in hit:
            partner = tuple(int(value) for value in box_array[int(partner_index)])
            reasons: list[str] = []
            if hit.size > 1:
                reasons.append("raster_continuation_owner_ambiguous")
            if partial_hits.size and start + int(partial_hits[0]) < position:
                reasons.append("raster_gap_not_clean")

            b_rows = _raster_end_interval(
                work_thick, partner, at_high_end=False, window=window)
            if b_rows is None:
                continue
            c0, c1 = max(r0, b_rows[0]), min(r1, b_rows[1])
            thickness_a = r1 - r0 + 1
            thickness_b = b_rows[1] - b_rows[0] + 1
            if (
                c1 < c0
                or (c1 - c0 + 1)
                < _RASTER_THICKNESS_OVERLAP * min(thickness_a, thickness_b)
                or abs(thickness_a - thickness_b)
                > _RASTER_THICKNESS_TOLERANCE * max(thickness_a, thickness_b)
            ):
                reasons.append("raster_flanks_not_collinear_bands")

            gap_x0 = a[2] + 1
            gap_x1 = position - 1
            gap = gap_x1 - gap_x0 + 1
            thickness = max(min(thickness_a, thickness_b), 1)
            relative_gap_floor = int(math.ceil(
                _RASTER_MIN_GAP_THICKNESS_RATIO * float(thickness)
                * float(along_scale) / float(cross_scale)))
            if gap < max(min_gap_floor, relative_gap_floor):
                reasons.append("raster_gap_too_small")
            if gap < 1:
                continue
            pairs.append(_RasterBandPair(
                a=a, b=partner, gap_x0=gap_x0, gap_x1=gap_x1,
                row0=c0 if c1 >= c0 else r0, row1=c1 if c1 >= c0 else r1,
                thickness_a=thickness_a, thickness_b=thickness_b,
                reasons=tuple(dict.fromkeys(reasons))))
    return tuple(pairs)


def _raster_frame_line_groups(
    line_mask: np.ndarray,
    pair: _RasterBandPair,
    *,
    dpi: int,
    cross_scale: float = 1.0,
) -> tuple[tuple[int, int], ...]:
    pad = _raster_scaled_px(
        _RASTER_LINE_ROW_PAD_PT,
        dpi,
        cross_scale,
        minimum=1,
    )
    r0 = max(pair.row0 - pad, 0)
    r1 = min(pair.row1 + pad, line_mask.shape[0] - 1)
    region = line_mask[r0 : r1 + 1, pair.gap_x0 : pair.gap_x1 + 1]
    if region.size == 0:
        return ()
    covered = region.mean(axis=1) >= _RASTER_LINE_COVERAGE
    groups: list[tuple[int, int]] = []
    start: Optional[int] = None
    for index, flag in enumerate(covered.tolist() + [False]):
        if flag and start is None:
            start = index
        elif not flag and start is not None:
            groups.append((r0 + start, r0 + index - 1))
            start = None
    if len(groups) < _RASTER_MIN_FRAME_LINES:
        return ()
    return tuple(groups)


def _raster_wall_face_continues(
    line_mask: np.ndarray,
    pair: _RasterBandPair,
    *, paired_original_faces_shadow: bool = False,
) -> bool:
    if type(paired_original_faces_shadow) is not bool:
        raise ValueError("paired original faces shadow must be explicit boolean")
    rows = (pair.row0, pair.row1)
    if (paired_original_faces_shadow and pair.a[1] == pair.b[1]
            and pair.a[3] == pair.b[3]
            and pair.a[1] <= pair.row0 <= pair.row1 <= pair.a[3]
            and (pair.thickness_a == pair.a[3]-pair.a[1]+1
                 or pair.thickness_b == pair.b[3]-pair.b[1]+1)):
        # Endpoint occupancy may narrow the common interior by a source pixel.
        # Only exactly matching ORIGINAL band bounds can supply their shared
        # outer faces, with at least one whole source endpoint interval intact.
        # Two narrowed ends may be real shoulders/recesses; keep their negative.
        rows = (pair.a[1], pair.a[3])
    for row in rows:
        if (
            0 <= row < line_mask.shape[0]
            and float(
                line_mask[row, pair.gap_x0 : pair.gap_x1 + 1].mean()
            )
            >= _RASTER_LINE_COVERAGE
        ):
            return True
    return False


def _raster_solid_gap_opposition(mass: np.ndarray, pair: _RasterBandPair) -> bool:
    """Reject a gap only when original dark ink fills a substantial wall core.

    Morphological opening can erase narrow returns or thin solid links. Read
    the original mass mask instead, excluding outer faces and jamb margins.
    Two glazing tracks, a transverse jamb or a local crossing cannot suffice.
    """
    y0, y1 = pair.row0, pair.row1
    x0, x1 = pair.gap_x0, pair.gap_x1
    h, w = y1-y0+1, x1-x0+1
    if h < 5 or w < 5 or y0 < 0 or x0 < 0 or y1 >= mass.shape[0] or x1 >= mass.shape[1]:
        return False
    pad = max(1, h//8)
    # Require a contiguous thick core across the entire interval, not merely
    # a high aggregate ink density from separate glazing/frame tracks.
    region = mass[y0+pad:y1-pad+1, x0:x1+1]
    if not region.size:
        return False
    rows = region.mean(axis=1) >= 0.95
    minimum = max(3, math.ceil(h*0.6))
    run = 0
    for covered in rows:
        run = run+1 if covered else 0
        if run >= minimum:
            return True
    return False


def _raster_double_continuous_face_gap(
    line_mask: np.ndarray,
    pair: _RasterBandPair,
) -> bool:
    """Find two independently painted wall faces spanning an alleged opening.

    Two painted traces across a gap are negative evidence for a bare
    door-swing fallback, NOT independently proved solid-wall continuity.
    The same 2D ink can represent paired window glazing/frame lines, or
    lintel/overhead wall above a real opening. This source negative MUST NOT
    veto independently source-supported framed candidates. It never proves
    a canonical W4 host, opening kind or commercial area.
    """
    if pair.row1 - pair.row0 < 4:
        return False
    low = max(pair.row0, 0)
    high = min(pair.row1, line_mask.shape[0] - 1)
    if high - low < 4 or pair.gap_x0 < 0 or pair.gap_x1 >= line_mask.shape[1]:
        return False
    gap = line_mask[:, pair.gap_x0:pair.gap_x1 + 1]
    if gap.size == 0:
        return False
    quarter = max(1, (high - low) // 4)
    upper = range(low, low + quarter + 1)
    lower = range(high - quarter, high + 1)
    def covered(row: int) -> bool:
        return float(gap[row].mean()) >= _RASTER_LINE_COVERAGE
    return any(covered(row) for row in upper) and any(
        covered(row) for row in lower)


def _raster_hairline_mask(
    line_mask: np.ndarray,
    thick: np.ndarray,
) -> np.ndarray:
    """Source ink that is neither solid wall poche nor touching it."""

    halo = cv2.dilate(thick, np.ones((3, 3), np.uint8))
    return (line_mask & (halo == 0)).astype(np.uint8)


def _raster_swing_perpendicular_scale_ratio(
    gap_box_pt: tuple[float, float, float, float],
    axis: str,
    placements: Sequence[NativePageImagePlacement],
    *,
    tiled_gap_shadow: bool = False,
) -> Optional[float]:
    """Return the producer-proved affine scale ratio for one raster gap.

    A source-image circle may render as an ellipse when the PDF placement uses
    different X/Y scales. The ratio is derived only from the exact embedded
    image's intrinsic pixels and source-page placement. Competing transforms
    fail closed.
    """

    if type(tiled_gap_shadow) is not bool:
        raise TypeError("tiled gap capture requires an explicit boolean")
    x0, y0, x1, y1 = (float(value) for value in gap_box_pt)
    matches: list[float] = []
    tol = 1e-6
    for placement in placements:
        bx0, by0, bx1, by1 = placement.bbox_pt
        if not (
            bx0 - tol <= x0
            and x1 <= bx1 + tol
            and by0 - tol <= y0
            and y1 <= by1 + tol
        ):
            continue
        sx = (bx1 - bx0) / float(placement.pixel_width)
        sy = (by1 - by0) / float(placement.pixel_height)
        if (
            not math.isfinite(sx)
            or not math.isfinite(sy)
            or sx <= 0.0
            or sy <= 0.0
        ):
            continue
        ratio = sy / sx if axis == "horizontal" else sx / sy
        if math.isfinite(ratio) and ratio > 0.0:
            matches.append(float(ratio))
    if not matches:
        if not tiled_gap_shadow:
            return None
        # An overlapping image cannot witness pixels outside its placement.
        # Prove the entire aperture is covered by compatible source tiles.
        clipped = []
        tile_transforms = []
        for placement in placements:
            bx0, by0, bx1, by1 = placement.bbox_pt
            if (
                max(x0, bx0) >= min(x1, bx1) - tol
                or max(y0, by0) >= min(y1, by1) - tol
            ):
                continue
            sx = (bx1 - bx0) / float(placement.pixel_width)
            sy = (by1 - by0) / float(placement.pixel_height)
            if (
                not math.isfinite(sx)
                or not math.isfinite(sy)
                or sx <= 0.0
                or sy <= 0.0
            ):
                continue
            ratio = sy / sx if axis == "horizontal" else sx / sy
            if math.isfinite(ratio) and ratio > 0.0:
                matches.append(float(ratio))
                clipped.append((max(x0, bx0), max(y0, by0), min(x1, bx1), min(y1, by1)))
                tile_transforms.append((sx, sy, bx0, by0))
        if not matches:
            return None
        # Equal anisotropy ratios do not prove one coherent source-pixel
        # registration: an image with 2 pt/pixel and one with 1 pt/pixel
        # can both have a ratio of 1. A joined raster must agree in BOTH
        # absolute pixel scales and be on the same integer pixel grid.
        # This extra gate applies only to explicit tiled-gap shadow capture.
        ref_sx, ref_sy, ref_x, ref_y = tile_transforms[0]
        for sx, sy, bx0, by0 in tile_transforms[1:]:
            if not (math.isclose(sx, ref_sx, rel_tol=1e-6, abs_tol=1e-9)
                    and math.isclose(sy, ref_sy, rel_tol=1e-6, abs_tol=1e-9)):
                return None
            for delta in ((bx0 - ref_x) / ref_sx, (by0 - ref_y) / ref_sy):
                if not math.isfinite(delta) or not math.isclose(
                        delta, round(delta), rel_tol=0.0, abs_tol=1e-6):
                    return None
        cuts = sorted({x0, x1, *(v for box in clipped for v in (box[0], box[2]))})
        for left, right in zip(cuts, cuts[1:]):
            if right - left <= tol:
                continue
            intervals = sorted((box[1], box[3]) for box in clipped
                               if box[0] <= left + tol and box[2] >= right - tol)
            covered = y0
            for bottom, top in intervals:
                if bottom > covered + tol:
                    return None
                covered = max(covered, top)
            if covered < y1 - tol:
                return None
        first = matches[0]
        if any(
            not math.isclose(value, first, rel_tol=1e-6, abs_tol=1e-9)
            for value in matches[1:]
        ):
            return None
        return first
    first = matches[0]
    if any(
        not math.isclose(value, first, rel_tol=1e-6, abs_tol=1e-9)
        for value in matches[1:]
    ):
        return None
    return first


def _raster_swing_arc_coverage(
    thin_mask: np.ndarray,
    center: tuple[float, float],
    radius: float,
    perpendicular_radius: float,
    *,
    side: int,
    direction: int,
) -> float:
    """Reviewed quarter-arc coverage over producer-owned raster evidence."""

    height, width = thin_mask.shape
    hits = 0
    total = 0
    cx, cy = center
    for degrees in range(0, 91, _RASTER_SWING_ARC_SAMPLE_STEP_DEG):
        theta = math.radians(degrees)
        x = cx + direction * radius * math.cos(theta)
        y = cy + side * perpendicular_radius * math.sin(theta)
        xi, yi = int(round(x)), int(round(y))
        total += 1
        if (
            1 <= xi < width - 1
            and 1 <= yi < height - 1
            and thin_mask[yi - 1 : yi + 2, xi - 1 : xi + 2].any()
        ):
            hits += 1
    return hits / total if total else 0.0


def _raster_door_swing_solutions(
    thin_mask: np.ndarray,
    pair: _RasterBandPair,
    *,
    dpi: int,
    perpendicular_scale_ratio: float,
    along_scale: float = 1.0,
) -> tuple[_RasterDoorSwingSolution, ...]:
    """Return every reviewed leaf + quarter-arc configuration for one clean gap.

    Multiple valid configurations are intentionally retained so G17 can report
    ambiguity instead of selecting a nearest/first hinge.
    """

    gap = pair.gap_x1 - pair.gap_x0 + 1
    pad = _raster_scaled_px(
        _RASTER_SWING_LEAF_JAMB_PAD_PT,
        dpi,
        along_scale,
    )
    found: list[_RasterDoorSwingSolution] = []
    for hinge_end, hinge_x, direction in (
        ("low", pair.gap_x0, 1),
        ("high", pair.gap_x1, -1),
    ):
        for side, face_y in ((-1, pair.row0), (1, pair.row1)):
            best: Optional[tuple[float, int, int]] = None
            low_radius = max(
                int(math.ceil(
                    gap * (1.0 - _RASTER_SWING_ARC_RADIUS_TOLERANCE)
                )),
                2,
            )
            high_radius = int(math.floor(
                gap * (1.0 + _RASTER_SWING_ARC_RADIUS_TOLERANCE)
            ))
            for radius in range(low_radius, high_radius + 1):
                perpendicular_radius = max(
                    int(round(float(radius) * perpendicular_scale_ratio)),
                    2,
                )
                coverage = _raster_swing_arc_coverage(
                    thin_mask,
                    (float(hinge_x), float(face_y)),
                    float(radius),
                    float(perpendicular_radius),
                    side=side,
                    direction=direction,
                )
                if best is None or coverage > best[0]:
                    best = (coverage, radius, perpendicular_radius)
            if best is None or best[0] < _RASTER_SWING_ARC_MIN_COVERAGE:
                continue

            coverage, radius, perpendicular_radius = best
            leaf_x0 = hinge_x - pad
            leaf_x1 = hinge_x + pad
            if side == -1:
                rows = slice(
                    max(face_y - perpendicular_radius, 0),
                    face_y,
                )
            else:
                rows = slice(
                    face_y + 1,
                    min(
                        face_y + 1 + perpendicular_radius,
                        thin_mask.shape[0],
                    ),
                )
            strip = thin_mask[
                rows,
                max(leaf_x0, 0) : min(leaf_x1 + 1, thin_mask.shape[1]),
            ]
            if strip.size == 0:
                continue
            leaf_coverage = float(strip.any(axis=1).mean())
            if leaf_coverage < _RASTER_SWING_LEAF_MIN_COVERAGE:
                continue
            found.append(_RasterDoorSwingSolution(
                hinge_end=hinge_end,
                hinge_x=int(hinge_x),
                side=int(side),
                face_y=int(face_y),
                direction=int(direction),
                radius_px=int(radius),
                perpendicular_radius_px=int(perpendicular_radius),
                arc_coverage=float(coverage),
                leaf_coverage=float(leaf_coverage),
            ))
    return tuple(found)


def _raster_gap_box_page_px(
    pair: _RasterBandPair,
    axis: str,
) -> tuple[int, int, int, int]:
    return _raster_to_page_box(
        (pair.gap_x0, pair.row0, pair.gap_x1, pair.row1),
        axis,
    )


class PhysicalOpeningAuthority:
    """Read-only authority over source-proven opening existence and local identity."""

    def __init__(
        self,
        source_observation_authority: SourceObservationAuthority | SourceVisibilityAuthority,
        *,
        _source_visibility_producer=None,
        _source_visibility_producer_seal: object = None,
        _raster_paired_outer_faces_shadow_override: Optional[bool] = None,
    ) -> None:
        if type(source_observation_authority) is SourceObservationAuthority:
            self._source_observation_authority: Optional[SourceObservationAuthority] = (
                source_observation_authority
            )
            self._source_visibility_authority: Optional[SourceVisibilityAuthority] = None
        elif type(source_observation_authority) is SourceVisibilityAuthority:
            self._source_observation_authority = None
            self._source_visibility_authority = source_observation_authority
        else:
            raise TypeError(
                "source_observation_authority must be the concrete producer-owned "
                "SourceObservationAuthority or SourceVisibilityAuthority reader"
            )
        if (
            _source_visibility_producer is not None
            and _source_visibility_producer_seal is not _VIEWPORT_SCOPED_PRODUCER_SEAL
        ):
            raise TypeError(
                "viewport-scoped physical opening authority must be obtained from "
                "PhysicalOpeningAuthority.from_source_visibility_producer()"
            )
        self._source_visibility_producer = _source_visibility_producer
        self._raster_source_policy_at_creation = getattr(
            _source_visibility_producer, "_raster_paired_outer_faces_shadow", False)
        self._raster_double_face_negative_shadow = getattr(
            _source_visibility_producer, "_raster_double_face_negative_shadow", False)
        self._raster_corner_framed_opening_shadow = getattr(
            _source_visibility_producer, "_raster_corner_framed_opening_shadow", False)
        self._angled_opening_precision_shadow = getattr(
            _source_visibility_producer, "_angled_opening_precision_shadow", False) is True
        self._crossing_wall_negative_shadow = getattr(
            _source_visibility_producer, "_crossing_wall_negative_shadow", False) is True
        if _raster_paired_outer_faces_shadow_override is not None and type(_raster_paired_outer_faces_shadow_override) is not bool:
            raise ValueError("raster paired outer faces override must be explicit boolean")
        self._raster_paired_outer_faces_shadow = (self._raster_source_policy_at_creation
            if _raster_paired_outer_faces_shadow_override is None else _raster_paired_outer_faces_shadow_override)
        self._raster_outer_face_comparison_cache: dict[tuple, tuple[dict, ...]] = {}
        # One complete, immutable viewport classification per raster page
        # candidate universe. Every use still revalidates current source bytes.
        self._raster_viewport_candidate_cache: dict[tuple, tuple] = {}
        self._visible_viewport_scope_cache: dict[
            tuple[str, str, str, str, str],
            tuple[
                tuple[CandidateSemanticOpening, ...],
                dict[str, object],
                tuple[str, ...],
            ],
        ] = {}
        self._visible_candidate_cache: dict[
            tuple[str, str, str, str, str],
            tuple[CandidateSemanticOpening, ...],
        ] = {}
        self._visible_candidate_membership_cache: dict[
            tuple[str, str, str, str, str],
            dict[str, tuple[CandidateSemanticOpening, ...]],
        ] = {}
        # Observability ONLY: exact producer-owned raw candidate -> original
        # visible source observation membership. Never a count or wall host.
        self._native_raw_candidate_support_cache: dict[
            tuple[str, str, str, str, str],
            tuple[tuple[str, str, tuple[str, ...]], ...],
        ] = {}
        # Observability ONLY: candidates whose every support was contested, so the
        # closure lists them neither as proven nor as unresolved. Never authority.
        self._native_contested_candidate_cache: dict[
            tuple[str, str, str, str, str],
            tuple[tuple[str, str, tuple[str, ...]], ...],
        ] = {}
        self._visible_viewport_candidate_membership_cache: dict[
            tuple[str, str, str, str, str],
            dict[str, tuple[CandidateSemanticOpening, ...]],
        ] = {}
        self._visible_existence_cache: dict[
            tuple[str, str, str, str, str],
            PhysicalOpeningExistenceResult,
        ] = {}
        # Default off (MAX 7245213898): micro-gap discrimination of jamb-bounded candidates.
        self._micro_gap_opposition_shadow = False
        self._micro_gap_findings: dict[str, tuple[float, float]] = {}
        # Lookups over one exact cached records tuple, each bound to that tuple object by identity.
        self._page_ink_index_cache: dict[object, tuple[tuple[SourceObservationRecord, ...], _PageInkIndex]] = {}
        self._pairwise_record_index: Optional[
            tuple[tuple[SourceObservationRecord, ...], dict[str, SourceObservationRecord]]] = None
        self._visible_disposition_cache: dict[
            tuple[str, str, str, str, str],
            PhysicalOpeningDispositionResult,
        ] = {}
        # Visibility resolution is immutable for one exact source snapshot.
        # Snapshot materialization below already resolves every observation;
        # retain those exact authority results so per-observation proofs do not
        # re-run the same source/receipt validation thousands of times.
        self._wall_source_opening_page_proof_cache: dict[
            tuple[str, str, str, str, str, str],
            tuple[PhysicalOpeningExistenceRecord, ...],
        ] = {}
        self._visible_source_result_cache: dict[
            tuple[str, str, str, str, str],
            SourceObservationAuthorityResult,
        ] = {}
        self._visible_snapshot_cache: dict[
            tuple[str, str, str, str],
            tuple[
                tuple[SourceObservationRecord, ...],
                tuple[SourceObservationAuthorityResult, ...],
            ],
        ] = {}
        # Lookup over the exact cached records tuple above (bound to that tuple
        # by identity), so per-candidate geometry identity does not rescan the
        # whole snapshot. None when an observation id repeats: callers scan.
        self._visible_snapshot_record_index_cache: dict[
            tuple[str, str, str, str],
            tuple[
                tuple[SourceObservationRecord, ...],
                dict[str, SourceObservationRecord] | None,
            ],
        ] = {}
        self._raster_primitive_snapshot_cache: dict[
            tuple[str, str, str, str],
            tuple[
                tuple[SourceObservationRecord, ...],
                tuple[SourceObservationAuthorityResult, ...],
            ],
        ] = {}
        # Reuse raster inventory only while original source producer inputs remain identical.
        self._raster_primitive_snapshot_inputs: dict[tuple, tuple] = {}
        self._raster_framed_candidate_cache: dict[
            tuple[str, str, str, str, str],
            tuple[CandidateSemanticOpening, ...],
        ] = {}
        # Candidate closure must see incomplete wall-band gaps too. Positive
        # framed/swing nomination alone cannot establish the competitor universe.
        self._raster_gap_candidate_audit_cache: dict[
            tuple[str, str, str, str, str],
            tuple[tuple[str, frozenset[str], tuple[float, ...]], ...],
        ] = {}
        # Diagnostic-only first failing source predicate per raw raster-gap ID.
        # Multiple exact-source alternatives remain explicit, never first-wins.
        # Nothing consumes this cache to publish opening, host, count or area.
        self._raster_gap_first_gate_shadow_cache: dict[
            tuple[str, str, str, str, str],
            tuple[tuple[str, tuple[str, ...]], ...],
        ] = {}
        self._raster_gap_audit_incomplete: set[tuple[str, str, str, str, str]] = set()
        self._raster_candidate_gap_box_cache: dict[
            str, tuple[float, float, float, float]
        ] = {}
        self._raster_corner_leg_sibling_aperture_cache: dict[
            tuple[tuple[str, str, str, str, str], str],
            tuple[float, float, float, float],
        ] = {}
        self._raster_swing_ambiguous_support_cache: dict[
            tuple[str, str, str, str, str], frozenset[str]
        ] = {}
        self._raster_existence_cache: dict[
            tuple[str, str, str, str, str],
            PhysicalOpeningExistenceResult,
        ] = {}

    def _invalidate_snapshot_caches_after_failed_source_batch(
        self, snapshot_id: str
    ) -> None:
        """Do not preserve poisoned negative proofs after an integrity failure.

        A native dimension batch can fail on EXIT, after scalar G17 candidate
        discovery has cached ABSTAIN and snapshot records. Clearing only
        positive existence/page records leaves stale negative cached witnesses
        even if the original immutable source is subsequently restored.
        Invalidate *all* source-dependent caches for this exact snapshot.
        No result is promoted by this cleanup; the next reader must re-prove.
        """
        keys_at_snapshot = (
            "_visible_viewport_scope_cache",
            "_visible_candidate_cache",
            "_visible_candidate_membership_cache",
            "_native_raw_candidate_support_cache",
            "_native_contested_candidate_cache",
            "_visible_viewport_candidate_membership_cache",
            "_visible_existence_cache",
            "_visible_disposition_cache",
            "_wall_source_opening_page_proof_cache",
            "_visible_source_result_cache",
            "_visible_snapshot_cache",
            "_visible_snapshot_record_index_cache",
            "_raster_primitive_snapshot_cache",
            "_raster_primitive_snapshot_inputs",
            "_raster_framed_candidate_cache",
            "_raster_gap_candidate_audit_cache",
            "_raster_gap_first_gate_shadow_cache",
            "_raster_swing_ambiguous_support_cache",
            "_raster_existence_cache",
            "_raster_outer_face_comparison_cache",
            "_raster_viewport_candidate_cache",
        )
        for name in keys_at_snapshot:
            cache = getattr(self, name)
            for key in tuple(cache):
                if isinstance(key, tuple) and len(key) > 3 and key[3] == snapshot_id:
                    cache.pop(key, None)
        self._raster_gap_audit_incomplete = {
            key for key in self._raster_gap_audit_incomplete
            if len(key) <= 3 or key[3] != snapshot_id
        }
        # This auxiliary memo is keyed by opaque candidate id, not snapshot:
        # clearing it is safer than retaining boxes derived from corrupted
        # source. It cannot create physical opening evidence.
        self._raster_candidate_gap_box_cache.clear()
        self._raster_corner_leg_sibling_aperture_cache.clear()
        self._page_ink_index_cache.clear()
        self._pairwise_record_index = None

    @classmethod
    def from_source_visibility_producer(cls, source_visibility_producer, *, raster_paired_outer_faces_shadow: Optional[bool] = None):
        """Build the live viewport-scoped authority from its producer-owned source root."""
        from pb_source_visibility_authority import SourceVisibilityProducer

        if type(source_visibility_producer) is not SourceVisibilityProducer:
            raise TypeError("source_visibility_producer must be the concrete producer-owned SourceVisibilityProducer")
        return cls(
            source_visibility_producer.authority(),
            _source_visibility_producer=source_visibility_producer,
            _source_visibility_producer_seal=_VIEWPORT_SCOPED_PRODUCER_SEAL,
            _raster_paired_outer_faces_shadow_override=raster_paired_outer_faces_shadow,
        )

    def source_visibility_authority(self) -> Optional[SourceVisibilityAuthority]:
        """Return the producer-owned visibility reader when this authority is visibility-backed.

        Raw diagnostic mode deliberately returns ``None``. Downstream authorities
        that require source-visible geometry can therefore fail closed without
        reaching through this class's private storage.
        """
        return self._source_visibility_authority

    def raster_corner_leg_sibling_aperture(
        self,
        opening: PhysicalOpeningExistenceRecord,
    ) -> Optional[tuple[float, float, float, float]]:
        """Return the other leg's sealed aperture for one corner nomination.

        Owner rule: a CRNR STACK compact code names both meeting leaves.
        Pairing is keyed by immutable source scope plus the nominated existence
        record. It is not host, quantity, nearest-label or cross-page fallback.
        """
        if opening.structural_pattern != RASTER_CORNER_FRAMED_OPENING_LEG:
            return None
        if not str(opening.record_id or "").strip():
            return None
        scope = _raster_corner_leg_sibling_scope(opening)
        if scope is None:
            return None
        sibling = self._raster_corner_leg_sibling_aperture_cache.get(
            (scope, opening.record_id)
        )
        if sibling is None:
            return None
        own = opening.aperture_bbox_pt
        if own is not None and len(own) == 4:
            own_key = tuple(round(float(value), 6) for value in own)
            if sibling == own_key:
                return None
        return sibling

    def native_unstroked_fill_evidence(
        self, selector: ObservationSelector, *, source_primitive_ids: Sequence[str]
    ) -> tuple[EvidenceAtom, ...]:
        """Reauthenticate complete native paint-role support for frame opposition."""
        if self._source_visibility_producer is None or not source_primitive_ids:
            return ()
        required = frozenset(source_primitive_ids)
        if any(str(i).startswith('raster_segment:') for i in required):
            return ()
        published = self._source_visibility_producer.published_snapshot_for_revision(selector.revision_id)
        if (published is None or published.snapshot.snapshot_id != selector.snapshot_id
                or published.revision.document_id != selector.document_id
                or published.revision.source_sha256 != selector.source_sha256):
            raise RuntimeError('producer_integrity_failure')
        rows = self._source_visibility_producer.authority().authenticated_visible_observations(published)
        addressed = tuple((r.source_primitive_ref.removeprefix('visible:segment:'), i)
            for i,r in rows if r.source_primitive_ref.removeprefix('visible:segment:') in required)
        if {primitive for primitive,_ in addressed} != required:
            return ()
        ids = tuple(sorted({i for _,i in addressed}))
        return self._source_visibility_producer.native_unstroked_fill_evidence(
            replace(selector, observation_id=ids[0]), support_observation_ids=ids)

    def native_dimension_annotation_evidence(
        self, selector: ObservationSelector, *, source_primitive_ids: Sequence[str]
    ) -> tuple[EvidenceAtom, ...]:
        """Prove the complete native component role, without measuring text."""
        if self._source_visibility_producer is None or not source_primitive_ids:
            return ()
        required = frozenset(source_primitive_ids)
        if any(str(i).startswith('raster_segment:') for i in required):
            return ()
        published = self._source_visibility_producer.published_snapshot_for_revision(selector.revision_id)
        if (published is None or published.snapshot.snapshot_id != selector.snapshot_id
                or published.revision.document_id != selector.document_id
                or published.revision.source_sha256 != selector.source_sha256):
            raise RuntimeError('producer_integrity_failure')
        rows = self._source_visibility_producer.authority().authenticated_visible_observations(published)
        addressed = tuple((r.source_primitive_ref.removeprefix('visible:segment:'), i)
            for i, r in rows if r.source_primitive_ref.removeprefix('visible:segment:') in required)
        if {primitive for primitive, _ in addressed} != required:
            return ()
        ids = tuple(sorted({i for _, i in addressed}))
        return self._source_visibility_producer.native_dimension_cap_evidence(
            replace(selector, observation_id=ids[0]), opening_support_ids=ids)

    @staticmethod
    def capabilities() -> dict[str, bool]:
        return {
            "physical_opening_existence": True,
            "physical_opening_identity": True,
            "opening_universe_complete": False,
            "opening_dimensions": False,
            "host_identity": False,
            "host_binding": False,
            "physical_void": False,
            "net_wall_area": False,
        }

    def _raw_snapshot_records(
        self,
        seed: SourceObservationAuthorityResult,
    ) -> tuple[tuple[SourceObservationRecord, ...], tuple[SourceObservationAuthorityResult, ...]]:
        source = self._source_observation_authority
        if source is None or seed.snapshot is None or seed.source_revision is None:
            return (), ()
        records: list[SourceObservationRecord] = []
        failures: list[SourceObservationAuthorityResult] = []
        for observation_id in seed.snapshot.observation_ids:
            result = source.resolve(
                ObservationSelector(
                    document_id=seed.snapshot.document_id,
                    revision_id=seed.snapshot.revision_id,
                    source_sha256=seed.snapshot.source_sha256,
                    snapshot_id=seed.snapshot.snapshot_id,
                    observation_id=observation_id,
                )
            )
            if result.status is EvidenceResolutionStatus.CORROBORATED and result.observation:
                records.append(result.observation)
            else:
                failures.append(result)
        return tuple(records), tuple(failures)

    @staticmethod
    def _visible_selector_cache_key(
        selector: ObservationSelector,
    ) -> tuple[str, str, str, str, str]:
        return (
            str(selector.document_id),
            str(selector.revision_id),
            str(selector.source_sha256),
            str(selector.snapshot_id),
            str(selector.observation_id),
        )

    def _resolve_visible_cached(
        self,
        selector: ObservationSelector,
    ) -> SourceObservationAuthorityResult:
        visibility = self._source_visibility_authority
        if visibility is None:
            raise RuntimeError(VISIBLE_SOURCE_AUTHORITY_REQUIRED)
        key = self._visible_selector_cache_key(selector)
        cached = self._visible_source_result_cache.get(key)
        if cached is not None:
            return cached
        result = visibility.resolve_visible(selector)
        self._visible_source_result_cache[key] = result
        return result

    def _visible_snapshot_records(
        self,
        seed: SourceObservationAuthorityResult,
    ) -> tuple[tuple[SourceObservationRecord, ...], tuple[SourceObservationAuthorityResult, ...]]:
        visibility = self._source_visibility_authority
        if visibility is None or seed.snapshot is None or seed.source_revision is None:
            return (), ()
        page_id = (
            seed.observation.page_id if seed.observation is not None else None
        )
        cache_key = (
            seed.snapshot.document_id,
            seed.snapshot.revision_id,
            seed.snapshot.source_sha256,
            seed.snapshot.snapshot_id,
            page_id,
        )
        cached = self._visible_snapshot_cache.get(cache_key)
        if cached is not None:
            return cached
        records: list[SourceObservationRecord] = []
        failures: list[SourceObservationAuthorityResult] = []

        # Reuse the producer's fail-closed batch authenticator for this exact
        # immutable visible snapshot. Preserve historical snapshot ordering and
        # defensive copies; any batch integrity failure falls back to the
        # existing scalar visibility path unchanged.
        batch_rows = None
        producer = self._source_visibility_producer
        if producer is not None:
            active = producer._native_dimension_proof_batch
            if (
                active is not None
                and active.get("published") is not None
                and active["published"].snapshot.snapshot_id
                == seed.snapshot.snapshot_id
                and (
                    page_id is None
                    or str(active.get("page_id")) == str(page_id)
                )
            ):
                batch_rows = active["rows"]
            else:
                published = producer.published_snapshot_for_revision(
                    seed.snapshot.revision_id
                )
                if (
                    published is not None
                    and published.snapshot.snapshot_id == seed.snapshot.snapshot_id
                ):
                    try:
                        batch_rows = visibility.authenticated_visible_observations(
                            published,
                            bind_page_id=None if page_id is None else str(page_id),
                        )
                    except RuntimeError:
                        batch_rows = None
        if batch_rows is not None:
            by_id = {
                str(observation_id): record
                for observation_id, record in batch_rows
            }
            ordered_ids = _observation_ids_with_derived(
                tuple(seed.snapshot.observation_ids),
                tuple(by_id),
            )
            records.extend(
                replace(by_id[observation_id])
                for observation_id in ordered_ids
                if observation_id in by_id
                and (
                    page_id is None
                    or by_id[observation_id].page_id == page_id
                )
            )
        else:
            visible_observation_ids = visibility.visible_observation_ids_for_snapshot(
                seed.snapshot.snapshot_id
            )
            ordered_ids = _observation_ids_with_derived(
                tuple(seed.snapshot.observation_ids),
                tuple(visible_observation_ids),
            )
            for observation_id in ordered_ids:
                # Non-visible source observations historically resolve to
                # VISIBILITY_RECEIPT_UNAVAILABLE and are intentionally ignored.
                if observation_id not in visible_observation_ids:
                    continue
                result = self._resolve_visible_cached(
                    ObservationSelector(
                        document_id=seed.snapshot.document_id,
                        revision_id=seed.snapshot.revision_id,
                        source_sha256=seed.snapshot.source_sha256,
                        snapshot_id=seed.snapshot.snapshot_id,
                        observation_id=observation_id,
                    )
                )
                if (
                    result.status is EvidenceResolutionStatus.CORROBORATED
                    and result.observation
                ):
                    if (
                        page_id is None
                        or result.observation.page_id == page_id
                    ):
                        records.append(result.observation)
                elif result.status is EvidenceResolutionStatus.CONFLICT:
                    failures.append(result)
                elif VISIBILITY_RECEIPT_UNAVAILABLE not in result.reason_codes:
                    failures.append(result)
        resolved = (tuple(records), tuple(failures))
        self._visible_snapshot_cache[cache_key] = resolved
        return resolved

    def enable_micro_gap_opposition_shadow(self) -> None:
        """Opt in before any proof: abstain jamb-bounded gaps shorter than their wall and without opening ink."""
        if self._micro_gap_opposition_shadow:
            return  # a producer is composed more than once; the policy is already in force
        if self._visible_existence_cache:
            raise RuntimeError("micro-gap discrimination must be enabled before any existence proof")
        self._micro_gap_opposition_shadow = True

    def micro_gap_findings(self) -> Mapping[str, tuple[float, float]]:
        """(gap, wall thickness) in page points of each abstained candidate, by candidate id."""
        return MappingProxyType(dict(self._micro_gap_findings))

    def _page_ink_index(self, records: tuple[SourceObservationRecord, ...], page_id: object) -> _PageInkIndex:
        """The index of one page of exactly ``records``; bound to that tuple object, so a replaced snapshot cache
        can never serve a stale one."""
        cached = self._page_ink_index_cache.get(page_id)
        if cached is None or cached[0] is not records:
            cached = (records, _PageInkIndex(records, page_id))
            self._page_ink_index_cache[page_id] = cached
        return cached[1]

    def _last_record_by_observation_id(
        self, records: tuple[SourceObservationRecord, ...],
    ) -> Mapping[str, SourceObservationRecord]:
        """``{observation id: record}`` over exactly ``records`` (the last record wins), built once per tuple object."""
        cached = self._pairwise_record_index
        if cached is None or cached[0] is not records:
            cached = (records, {str(record.observation_id): record for record in records})
            self._pairwise_record_index = cached
        return cached[1]

    def _visible_records_by_observation_id(
        self,
        seed: SourceObservationAuthorityResult,
        records: tuple[SourceObservationRecord, ...],
    ) -> dict[str, SourceObservationRecord] | None:
        """Lookup over exactly ``records``, or None if an observation id repeats.

        The index is bound to the records tuple object it was built from, so a
        replaced or invalidated snapshot cache can never serve a stale lookup.
        """
        snapshot = seed.snapshot
        if snapshot is None:
            return None
        cache_key = (
            snapshot.document_id,
            snapshot.revision_id,
            snapshot.source_sha256,
            snapshot.snapshot_id,
        )
        cached = self._visible_snapshot_record_index_cache.get(cache_key)
        if cached is not None and cached[0] is records:
            return cached[1]
        index: dict[str, SourceObservationRecord] | None = {}
        for record in records:
            observation_id = str(record.observation_id)
            if observation_id in index:
                index = None
                break
            index[observation_id] = record
        self._visible_snapshot_record_index_cache[cache_key] = (records, index)
        return index

    @staticmethod
    def _same_raster_inventory_inputs(first, second) -> bool:
        if first is None or second is None:
            return False
        if not all(a is b for a, b in zip(first[:-1], second[:-1])):
            return False
        before, after = first[-1], second[-1]
        if type(before) is int or type(after) is int:
            # A counted receipt table: unchanged exactly when nothing was written through it.
            return type(before) is type(after) and before == after
        return len(before) == len(after) and all(a is b for a, b in zip(before, after))

    def _raster_inventory_inputs(self, published) -> tuple | None:
        """Immutable source-object token, never a caller-supplied proof.

        Snapshot-chain tables discard their flat view on ANY write, including
        a parent/fingerprint replacement outside the selected opening/page.
        The receipt table is independent: the producer's table counts its
        writes, and any other mapping has every published entry compared, so a
        page with thousands of primitives is not re-walked on every proof.
        A diagnostic replacement with an ordinary mapping cannot use this fast
        path and is reauthenticated through the existing scalar source reader.
        """
        producer = self._source_visibility_producer
        if producer is None:
            return None
        if producer.published_snapshot_for_revision(published.revision.revision_id) is not published:
            return None
        store = producer._producer._store
        snapshot_id = published.snapshot.snapshot_id
        observations = getattr(store.observations, "ensure_flat", None)
        fingerprints = getattr(store.record_fingerprints, "ensure_flat", None)
        if observations is None or fingerprints is None:
            return None
        rows, hashes = observations(snapshot_id), fingerprints(snapshot_id)
        if rows is None or hashes is None:
            return None
        ids = published.raster_opening_primitive_observation_ids
        receipts = producer._raster_opening_primitive_receipts
        changes = getattr(receipts, "changes", None)
        return (
            published, ids,
            store.revisions.get(published.revision.revision_id),
            store.snapshots.get(snapshot_id),
            store.source_bytes_by_revision.get(published.revision.revision_id),
            rows, hashes, receipts,
            changes if type(changes) is int
            else tuple(receipts.get((snapshot_id, oid)) for oid in ids),
        )

    def _raster_primitive_snapshot_records(
        self,
        seed: SourceObservationAuthorityResult,
    ) -> tuple[
        tuple[SourceObservationRecord, ...],
        tuple[SourceObservationAuthorityResult, ...],
    ]:
        producer = self._source_visibility_producer
        visibility = self._source_visibility_authority
        if (
            producer is None
            or visibility is None
            or seed.snapshot is None
            or seed.source_revision is None
        ):
            return (), ()
        key = (
            str(seed.snapshot.document_id),
            str(seed.snapshot.revision_id),
            str(seed.snapshot.source_sha256),
            str(seed.snapshot.snapshot_id),
        )
        published = producer.published_snapshot_for_revision(
            seed.snapshot.revision_id
        )
        if (
            published is None
            or published.snapshot.snapshot_id != seed.snapshot.snapshot_id
        ):
            self._invalidate_snapshot_caches_after_failed_source_batch(key[3])
            return (), ()

        inputs = self._raster_inventory_inputs(published)
        cached = self._raster_primitive_snapshot_cache.get(key)
        if cached is not None:
            if self._same_raster_inventory_inputs(
                inputs, self._raster_primitive_snapshot_inputs.get(key),
            ):
                return cached
            # Clear both positive and negative discovery/closure caches. A
            # restored receipt must be independently proved, not inherit a
            # stale negative recorded during a temporary integrity failure.
            self._invalidate_snapshot_caches_after_failed_source_batch(key[3])

        records: list[SourceObservationRecord] = []
        failures: list[SourceObservationAuthorityResult] = []
        for observation_id in published.raster_opening_primitive_observation_ids:
            result = visibility.resolve_raster_opening_primitive(
                ObservationSelector(
                    document_id=seed.snapshot.document_id,
                    revision_id=seed.snapshot.revision_id,
                    source_sha256=seed.snapshot.source_sha256,
                    snapshot_id=seed.snapshot.snapshot_id,
                    observation_id=observation_id,
                )
            )
            if (
                result.status is EvidenceResolutionStatus.CORROBORATED
                and result.observation is not None
            ):
                records.append(result.observation)
            else:
                failures.append(result)
        resolved = (tuple(records), tuple(failures))
        after = self._raster_inventory_inputs(published)
        # An absent pre-read token followed by a tracked post-read token is
        # itself a changed source transaction. Do not bless the inventory
        # merely because the original table was restored during enumeration.
        if (inputs is None) != (after is None) or (
            inputs is not None
            and not self._same_raster_inventory_inputs(inputs, after)
        ):
            self._invalidate_snapshot_caches_after_failed_source_batch(key[3])
            return (), (visibility._conflict(PRODUCER_INTEGRITY_FAILURE),)
        self._raster_primitive_snapshot_cache[key] = resolved
        if after is not None:
            self._raster_primitive_snapshot_inputs[key] = after
        return resolved

    def _raster_framed_candidates_for(
        self,
        seed: SourceObservationRecord,
        records: tuple[SourceObservationRecord, ...],
    ) -> tuple[CandidateSemanticOpening, ...]:
        if (self._source_visibility_producer is not None
                and (self._raster_source_policy_at_creation != getattr(
                    self._source_visibility_producer, "_raster_paired_outer_faces_shadow", False)
                    or self._raster_double_face_negative_shadow != getattr(
                        self._source_visibility_producer, "_raster_double_face_negative_shadow", False)
                    or self._raster_corner_framed_opening_shadow != getattr(
                        self._source_visibility_producer, "_raster_corner_framed_opening_shadow", False))):
            raise RuntimeError("original raster source policy changed after authority creation")
        cache_key = self._visible_page_candidate_key(seed)
        cached = self._raster_framed_candidate_cache.get(cache_key)
        if cached is not None:
            return cached
        producer = self._source_visibility_producer
        if producer is None:
            return ()

        try:
            png_bytes, _page_parent, native_frame, dpi = (
                producer.render_raster_opening_source_page(
                    seed.revision_id,
                    seed.page_id,
                )
            )
        except Exception:
            self._raster_framed_candidate_cache[cache_key] = ()
            return ()
        if int(getattr(native_frame, "rotation", 0) or 0) != 0:
            self._raster_framed_candidate_cache[cache_key] = ()
            return ()
        try:
            image_placements = producer.raster_opening_image_placements(
                seed.revision_id,
                seed.page_id,
            )
            registration_scale = producer.raster_opening_registration_scale(
                seed.revision_id,
                seed.page_id,
            )
        except Exception:
            image_placements = ()
            registration_scale = None
        # A single/consistent embedded-image transform may normalize morphology
        # for source-space quarter-turn invariance. Mixed tiled transforms never
        # suppress the page: fall back to the already-validated page-coordinate
        # detector and keep local placement evidence for swing arc registration.
        if registration_scale is None:
            registration_scale = (1.0, 1.0)

        encoded = np.frombuffer(png_bytes, dtype=np.uint8)
        gray = cv2.imdecode(encoded, cv2.IMREAD_GRAYSCALE)
        if gray is None or gray.ndim != 2 or gray.size == 0:
            self._raster_framed_candidate_cache[cache_key] = ()
            return ()
        mass = (gray < RASTER_MASS_THRESHOLD).astype(np.uint8)
        line_mask = (gray < RASTER_LINE_THRESHOLD).astype(np.uint8)
        scale_x, scale_y = registration_scale
        solid_x = _raster_odd(
            _raster_scaled_px(RASTER_POCHE_MIN_PT, dpi, scale_x)
        )
        solid_y = _raster_odd(
            _raster_scaled_px(RASTER_POCHE_MIN_PT, dpi, scale_y)
        )
        thick = cv2.morphologyEx(
            mass,
            cv2.MORPH_OPEN,
            cv2.getStructuringElement(
                cv2.MORPH_RECT,
                (solid_x, solid_y),
            ),
        )
        thin_mask = _raster_hairline_mask(line_mask, thick)

        scoped = tuple(
            record
            for record in records
            if record.document_id == seed.document_id
            and record.revision_id == seed.revision_id
            and record.source_sha256 == seed.source_sha256
            and record.snapshot_id == seed.snapshot_id
            and record.page_id == seed.page_id
            and record.viewport_id is None
        )
        # Identical pixels do not prove two source observations are the same
        # physical primitive. Keep all owned candidates, never overwrite one
        # observation with the last row visited in a source snapshot.
        by_kind_geometry: dict[
            tuple[str, tuple[float, float, float, float]],
            list[SourceObservationRecord],
        ] = {}
        line_runs: list[SourceObservationRecord] = []
        thin_runs: list[SourceObservationRecord] = []
        for record in scoped:
            geometry = tuple(round(float(value), 6) for value in record.geometry)
            if len(geometry) != 4:
                continue
            by_kind_geometry.setdefault((record.observation_kind, geometry), []).append(record)
            if record.observation_kind == RASTER_LINE_RUN:
                line_runs.append(record)
            if record.observation_kind == RASTER_THIN_INK_RUN:
                thin_runs.append(record)

        def primitive_record(
            kind: str,
            geometry_px: Sequence[float],
        ) -> Optional[SourceObservationRecord]:
            geometry_pt = tuple(
                round(value, 6)
                for value in _raster_geometry_pt(geometry_px, dpi)
            )
            owners = by_kind_geometry.get((kind, geometry_pt), ())
            if len(owners) != 1:
                if owners:
                    # Source row ancestry is ambiguous, not a valid opening
                    # whose primitive identity can be selected by input order.
                    self._raster_gap_audit_incomplete.add(cache_key)
                return None
            return owners[0]

        def band_support(
            page_box: tuple[int, int, int, int],
            axis: str,
            *,
            high_end: bool,
        ) -> tuple[SourceObservationRecord, ...]:
            x0, y0, x1, y1 = page_box
            if axis == "horizontal":
                faces_px = (
                    (x0, y0, x1, y0),
                    (x0, y1, x1, y1),
                )
                end_px = (
                    (x1, y0, x1, y1)
                    if high_end
                    else (x0, y0, x0, y1)
                )
            else:
                faces_px = (
                    (x0, y0, x0, y1),
                    (x1, y0, x1, y1),
                )
                end_px = (
                    (x0, y1, x1, y1)
                    if high_end
                    else (x0, y0, x1, y0)
                )
            rows = [
                primitive_record(RASTER_WALL_BAND_FACE, geometry)
                for geometry in faces_px
            ]
            rows.append(primitive_record(RASTER_WALL_BAND_END, end_px))
            if any(row is None for row in rows):
                return ()
            return tuple(row for row in rows if row is not None)

        def frame_support(
            pair: _RasterBandPair,
            axis: str,
            groups: tuple[tuple[int, int], ...],
        ) -> tuple[SourceObservationRecord, ...]:
            gap_length = pair.gap_x1 - pair.gap_x0 + 1
            selected: dict[str, SourceObservationRecord] = {}
            for group_start, group_end in groups:
                matched_group = False
                for record in line_runs:
                    line = tuple(
                        float(value) * float(dpi) / 72.0
                        for value in record.geometry
                    )
                    if axis == "horizontal":
                        if abs(line[1] - line[3]) > 0.51:
                            continue
                        row = (line[1] + line[3]) / 2.0
                        if row < group_start - 0.51 or row > group_end + 0.51:
                            continue
                        run_start, run_end = sorted((line[0], line[2]))
                    else:
                        if abs(line[0] - line[2]) > 0.51:
                            continue
                        row = (line[0] + line[2]) / 2.0
                        if row < group_start - 0.51 or row > group_end + 0.51:
                            continue
                        run_start, run_end = sorted((line[1], line[3]))
                    overlap = max(
                        0.0,
                        min(run_end, float(pair.gap_x1))
                        - max(run_start, float(pair.gap_x0))
                        + 1.0,
                    )
                    if overlap / float(gap_length) + 1e-12 < _RASTER_LINE_COVERAGE:
                        continue
                    selected[record.observation_id] = record
                    matched_group = True
                if not matched_group:
                    return ()
            return tuple(
                selected[observation_id]
                for observation_id in sorted(selected)
            )

        def swing_leaf_support(
            solution: _RasterDoorSwingSolution,
            axis: str,
            along_scale: float,
        ) -> tuple[SourceObservationRecord, ...]:
            pad = _raster_scaled_px(
                _RASTER_SWING_LEAF_JAMB_PAD_PT,
                dpi,
                along_scale,
            )
            expected_start = (
                solution.face_y - solution.perpendicular_radius_px
                if solution.side == -1
                else solution.face_y + 1
            )
            expected_end = (
                solution.face_y - 1
                if solution.side == -1
                else solution.face_y + solution.perpendicular_radius_px
            )
            expected_start, expected_end = sorted(
                (float(expected_start), float(expected_end))
            )
            expected_length = max(expected_end - expected_start + 1.0, 1.0)
            matched: dict[str, SourceObservationRecord] = {}
            matched_geometry: dict[str, tuple[float, float, float]] = {}
            for record in thin_runs:
                line = tuple(
                    float(value) * float(dpi) / 72.0
                    for value in record.geometry
                )
                if axis == "vertical":
                    line = (line[1], line[0], line[3], line[2])
                if abs(line[0] - line[2]) > 0.51:
                    continue
                leaf_x = (line[0] + line[2]) / 2.0
                if abs(leaf_x - float(solution.hinge_x)) > float(pad) + 0.51:
                    continue
                run_start, run_end = sorted((line[1], line[3]))
                overlap = max(
                    0.0,
                    min(run_end, expected_end)
                    - max(run_start, expected_start)
                    + 1.0,
                )
                if (
                    overlap / expected_length + 1e-12
                    < _RASTER_SWING_LEAF_MIN_COVERAGE
                ):
                    continue
                if solution.side == -1:
                    if abs(run_end - float(solution.face_y)) > float(pad) + 1.0:
                        continue
                else:
                    if abs(run_start - float(solution.face_y)) > float(pad) + 1.0:
                        continue
                matched[record.observation_id] = record
                matched_geometry[record.observation_id] = (
                    float(leaf_x),
                    float(run_start),
                    float(run_end),
                )

            if not matched:
                return ()

            # Raster antialiasing / line thickness can legitimately publish one
            # physical door leaf as two or more parallel thin-run primitives.
            # Preserve every source record as provenance, but accept them as one
            # leaf bundle only when they are spatially compact at the already
            # authenticated hinge and mutually overlap for the same full leaf.
            # Separated or non-overlapping multiple candidates remain fail-closed.
            if len(matched) > 1:
                geometries = tuple(
                    matched_geometry[observation_id]
                    for observation_id in sorted(matched_geometry)
                )
                leaf_positions = tuple(item[0] for item in geometries)
                if max(leaf_positions) - min(leaf_positions) > float(pad):
                    return ()

                common_start = max(item[1] for item in geometries)
                common_end = min(item[2] for item in geometries)
                common_overlap = max(common_end - common_start + 1.0, 0.0)
                shortest_run = min(
                    max(item[2] - item[1] + 1.0, 1.0)
                    for item in geometries
                )
                if (
                    common_overlap / shortest_run + 1e-12
                    < _RASTER_SWING_LEAF_MIN_COVERAGE
                ):
                    return ()

            return tuple(
                matched[observation_id]
                for observation_id in sorted(matched)
            )

        discovered: dict[str, dict[str, SourceObservationRecord]] = {}
        candidate_patterns: dict[str, str] = {}
        ambiguous_support_ids: set[str] = set()
        framed_gap_boxes: set[tuple[float, float, float, float]] = set()
        gap_audit: dict[str, tuple[str, frozenset[str], tuple[float, ...]]] = {}
        source_first_gates: dict[str, set[str]] = {}
        def review_gate(gap_id: str, gate: str) -> None:
            # A raw gap can have multiple equally owned band alternatives.
            # Preserve their typed outcomes, without electing input order.
            source_first_gates.setdefault(gap_id, set()).add(gate)
        face_comparisons = []
        for axis in ("horizontal", "vertical"):
            along_scale, cross_scale = _raster_axis_registration_scales(
                axis,
                registration_scale,
            )
            page_boxes = _raster_band_boxes(
                thick,
                dpi=dpi,
                axis=axis,
                registration_scale=registration_scale,
            )
            analysis_boxes = tuple(
                _raster_analysis_box(box, axis)
                for box in page_boxes
            )
            work_thick = (
                thick
                if axis == "horizontal"
                else np.ascontiguousarray(thick.T)
            )
            work_line = (
                line_mask
                if axis == "horizontal"
                else np.ascontiguousarray(line_mask.T)
            )
            work_thin = (
                thin_mask
                if axis == "horizontal"
                else np.ascontiguousarray(thin_mask.T)
            )
            for pair in _raster_pair_flanks(
                work_thick,
                analysis_boxes,
                dpi=dpi,
                along_scale=along_scale,
                cross_scale=cross_scale,
            ):
                page_a = _raster_to_page_box(pair.a, axis)
                page_b = _raster_to_page_box(pair.b, axis)
                support_a = band_support(page_a, axis, high_end=True)
                support_b = band_support(page_b, axis, high_end=False)
                if not support_a or not support_b:
                    self._raster_gap_audit_incomplete.add(cache_key)
                    continue

                gap_box_px = _raster_gap_box_page_px(pair, axis)
                gap_box_pt = tuple(
                    round(value, 6)
                    for value in _raster_box_pt(gap_box_px, dpi)
                )
                gap_support = frozenset(
                    record.observation_id for record in (*support_a, *support_b)
                )
                gap_id = stable_contract_id("physical_opening_raw_candidate", {
                    "document_id": seed.document_id,
                    "revision_id": seed.revision_id,
                    "source_sha256": seed.source_sha256,
                    "snapshot_id": seed.snapshot_id,
                    "page_id": seed.page_id,
                    "pattern": "raster_wall_band_gap_candidate",
                    "gap_box_pt": gap_box_pt,
                    "source_observation_ids": tuple(sorted(gap_support)),
                }, digest_chars=32)
                gap_audit[gap_id] = (gap_id, gap_support, gap_box_pt)
                if pair.reasons:
                    review_gate(gap_id, str(pair.reasons[0]))
                    continue

                work_mass = mass if axis == "horizontal" else mass.T
                if _raster_solid_gap_opposition(work_mass, pair):
                    review_gate(gap_id, "raster_original_solid_wall_core_continues")
                    continue

                groups = _raster_frame_line_groups(
                    work_line,
                    pair,
                    dpi=dpi,
                    cross_scale=cross_scale,
                )
                legacy_face_continues = (
                    bool(groups)
                    and _raster_wall_face_continues(work_line, pair)
                )
                face_continues = legacy_face_continues
                if self._raster_paired_outer_faces_shadow and groups:
                    face_continues = _raster_wall_face_continues(work_line, pair,
                        paired_original_faces_shadow=True)
                    face_comparisons.append(dict(raw_candidate_id=gap_id,
                        original_gap_box_pt=gap_box_pt, original_source_observation_ids=tuple(sorted(gap_support)),
                        source_band_a=pair.a,source_band_b=pair.b,
                        common_endpoint_rows=(pair.row0,pair.row1),frame_line_groups=groups,
                        original_common_row_continuity=legacy_face_continues,
                        paired_original_outer_face_continuity=face_continues))
                # In the ordinary original producer, two inset ink tracks
                # can be WINDOW FRAME or overhead-wall/lintel evidence; the
                # heuristic double-track check cannot erase an independently
                # authenticated framed source candidate. The original exact
                # endpoint-face veto still applies to that ordinary producer.
                #
                # The paired-outer-faces SHADOW explicitly changes which
                # endpoint rows count as physical wall opposition. It must
                # never mint an opening that was negative under the ordinary
                # source policy solely by reinterpreting internal paired
                # tracks. Keep the double-track veto for shadow-only frames.
                # Both policies retain this guard against bare swing fallback.
                opposing_wall_faces = _raster_double_continuous_face_gap(
                    work_line, pair,
                ) if self._raster_double_face_negative_shadow else False
                frames = (
                    frame_support(pair, axis, groups)
                    if (
                        groups
                        and not face_continues
                        and not (
                            self._raster_paired_outer_faces_shadow
                            and opposing_wall_faces
                        )
                    )
                    else ()
                )
                if opposing_wall_faces:
                    review_gate(gap_id, "raster_double_face_negative_shadow")
                elif face_continues:
                    review_gate(gap_id, "raster_wall_face_ink_continues")
                elif not groups:
                    review_gate(gap_id, "raster_frame_line_groups_unavailable")
                if frames:
                    support = (*support_a, *support_b, *frames)
                    support_by_id = {
                        record.observation_id: record for record in support
                    }
                    if len(support_by_id) >= 8:
                        payload = {
                            "document_id": seed.document_id,
                            "revision_id": seed.revision_id,
                            "source_sha256": seed.source_sha256,
                            "page_id": seed.page_id,
                            "structural_pattern":
                                RASTER_FRAMED_WALL_BAND_INTERRUPTION,
                            "gap_box_pt": gap_box_pt,
                        }
                        candidate_id = stable_contract_id(
                            "physical_opening_candidate",
                            payload,
                            digest_chars=32,
                        )
                        evidence = discovered.setdefault(candidate_id, {})
                        evidence.update(support_by_id)
                        candidate_patterns[candidate_id] = (
                            RASTER_FRAMED_WALL_BAND_INTERRUPTION
                        )
                        self._raster_candidate_gap_box_cache[candidate_id] = gap_box_pt
                        framed_gap_boxes.add(gap_box_pt)
                        review_gate(gap_id, "framed_source_candidate")
                        continue
                    review_gate(gap_id, "raster_frame_parent_support_incomplete")

                # Do not let the door-swing fallback override separately
                # authenticated continuous wall-face ink. This guard applies
                # equally to framed and swing nomination paths.
                if face_continues or opposing_wall_faces:
                    continue

                swing_scale_ratio = _raster_swing_perpendicular_scale_ratio(
                    gap_box_pt,
                    axis,
                    image_placements,
                )
                if swing_scale_ratio is None:
                    review_gate(gap_id, "raster_source_image_affine_unavailable")
                    continue
                solutions = _raster_door_swing_solutions(
                    work_thin,
                    pair,
                    dpi=dpi,
                    perpendicular_scale_ratio=swing_scale_ratio,
                    along_scale=along_scale,
                )
                if len(solutions) > 1:
                    review_gate(gap_id, "raster_swing_source_alternatives_ambiguous")
                    ambiguous_support_ids.update(
                        record.observation_id
                        for record in (*support_a, *support_b)
                    )
                    continue
                if len(solutions) != 1 or gap_box_pt in framed_gap_boxes:
                    review_gate(gap_id, "raster_unique_swing_source_unavailable")
                    continue
                leaf = swing_leaf_support(
                    solutions[0],
                    axis,
                    along_scale,
                )
                if not leaf:
                    review_gate(gap_id, "raster_door_leaf_source_unavailable")
                    continue
                support = (*support_a, *support_b, *leaf)
                support_by_id = {
                    record.observation_id: record for record in support
                }
                if len(support_by_id) < 7:
                    review_gate(gap_id, "raster_swing_parent_support_incomplete")
                    continue
                payload = {
                    "document_id": seed.document_id,
                    "revision_id": seed.revision_id,
                    "source_sha256": seed.source_sha256,
                    "page_id": seed.page_id,
                    "structural_pattern":
                        RASTER_DOOR_SWING_WALL_BAND_INTERRUPTION,
                    "gap_box_pt": gap_box_pt,
                }
                candidate_id = stable_contract_id(
                    "physical_opening_candidate",
                    payload,
                    digest_chars=32,
                )
                evidence = discovered.setdefault(candidate_id, {})
                evidence.update(support_by_id)
                candidate_patterns[candidate_id] = (
                    RASTER_DOOR_SWING_WALL_BAND_INTERRUPTION
                )
                self._raster_candidate_gap_box_cache[candidate_id] = gap_box_pt
                review_gate(gap_id, "swing_source_candidate")

        for candidate_id in tuple(sorted(discovered)):
            if (
                candidate_patterns.get(candidate_id)
                == RASTER_DOOR_SWING_WALL_BAND_INTERRUPTION
                and self._raster_candidate_gap_box_cache.get(candidate_id)
                in framed_gap_boxes
            ):
                discovered.pop(candidate_id, None)
                candidate_patterns.pop(candidate_id, None)
                self._raster_candidate_gap_box_cache.pop(candidate_id, None)

        if self._raster_corner_framed_opening_shadow:
            self._register_raster_corner_leg_candidates(
                seed,
                scoped,
                discovered,
                candidate_patterns,
                framed_gap_boxes,
                gap_audit,
            )

        candidates: list[CandidateSemanticOpening] = []
        for candidate_id in sorted(discovered):
            support = tuple(
                discovered[candidate_id][observation_id]
                for observation_id in sorted(discovered[candidate_id])
            )
            candidates.append(CandidateSemanticOpening(
                candidate_id=candidate_id,
                source_observation_ids=tuple(
                    record.observation_id for record in support
                ),
                source_lineage_root_ids=tuple(
                    sorted(
                        {
                            parent
                            for record in support
                            for parent in record.derivation_parent_ids
                        }
                    )
                ),
                document_id=seed.document_id,
                revision_id=seed.revision_id,
                source_sha256=seed.source_sha256,
                snapshot_id=seed.snapshot_id,
                page_id=seed.page_id,
                viewport_id=None,
                structural_pattern=candidate_patterns[candidate_id],
                status=EvidenceResolutionStatus.CANDIDATE,
                reason_codes=(
                    candidate_patterns[candidate_id],
                    VISIBLE_WALL_CONTINUATION_REQUIRED,
                ),
            ))

        result = tuple(candidates)
        self._raster_gap_candidate_audit_cache[cache_key] = tuple(
            gap_audit[key] for key in sorted(gap_audit)
        )
        self._raster_gap_first_gate_shadow_cache[cache_key] = tuple(
            (gap_id, tuple(sorted(gates)))
            for gap_id, gates in sorted(source_first_gates.items())
        )
        self._raster_swing_ambiguous_support_cache[cache_key] = frozenset(
            ambiguous_support_ids
        )
        self._raster_framed_candidate_cache[cache_key] = result
        self._raster_outer_face_comparison_cache[cache_key] = tuple(face_comparisons)
        return result

    def _register_raster_corner_leg_candidates(
        self,
        seed: SourceObservationRecord,
        records: tuple[SourceObservationRecord, ...],
        discovered: dict[str, dict[str, SourceObservationRecord]],
        candidate_patterns: dict[str, str],
        framed_gap_boxes: set[tuple[float, float, float, float]],
        gap_audit: dict[str, tuple[str, frozenset[str], tuple[float, float, float, float]]],
    ) -> None:
        """Opt-in: one physical-opening candidate per CANDIDATE corner leg.

        Default-off. Does not invent an opening from an abstained nomination,
        a collinear framed gap, or a leg whose support is already owned.
        """
        producer = self._source_visibility_producer
        if producer is None:
            return
        from pb_raster_corner_framed_opening_shadow import (
            detect_raster_corner_framed_openings_shadow,
        )

        result = detect_raster_corner_framed_openings_shadow(
            producer, revision_id=seed.revision_id, page_id=seed.page_id)
        by_id = {record.observation_id: record for record in records}
        for nomination in result.candidates:
            nominated_apertures: list[tuple[str, tuple[float, float, float, float]]] = []
            for leg in (nomination.horizontal_leg, nomination.vertical_leg):
                support_ids = leg.support_observation_ids()
                aperture = tuple(round(float(value), 6) for value in leg.aperture_bbox_pt())
                support = {
                    observation_id: by_id[observation_id]
                    for observation_id in support_ids
                    if observation_id in by_id
                }
                if len(support) != len(support_ids) or len(support) < 5:
                    continue
                if any(_raster_aperture_boxes_overlap(aperture, other) for other in framed_gap_boxes):
                    continue
                payload = {
                    "document_id": seed.document_id,
                    "revision_id": seed.revision_id,
                    "source_sha256": seed.source_sha256,
                    "page_id": seed.page_id,
                    "structural_pattern": RASTER_CORNER_FRAMED_OPENING_LEG,
                    "gap_box_pt": aperture,
                }
                candidate_id = stable_contract_id(
                    "physical_opening_candidate", payload, digest_chars=32)
                discovered.setdefault(candidate_id, {}).update(support)
                candidate_patterns[candidate_id] = RASTER_CORNER_FRAMED_OPENING_LEG
                self._raster_candidate_gap_box_cache[candidate_id] = aperture
                nominated_apertures.append(
                    (_raster_corner_leg_existence_record_id(seed, aperture), aperture)
                )
                gap_id = stable_contract_id("physical_opening_raw_candidate", {
                    "document_id": seed.document_id,
                    "revision_id": seed.revision_id,
                    "source_sha256": seed.source_sha256,
                    "snapshot_id": seed.snapshot_id,
                    "page_id": seed.page_id,
                    "pattern": "raster_corner_framed_opening_leg",
                    "gap_box_pt": aperture,
                    "source_observation_ids": tuple(sorted(support_ids)),
                }, digest_chars=32)
                gap_audit[gap_id] = (gap_id, frozenset(support_ids), aperture)
            if len(nominated_apertures) == 2:
                scope = _raster_corner_leg_sibling_scope(seed)
                if scope is None:
                    continue
                (left_id, left), (right_id, right) = nominated_apertures
                self._raster_corner_leg_sibling_aperture_cache[(scope, left_id)] = right
                self._raster_corner_leg_sibling_aperture_cache[(scope, right_id)] = left

    def _viewport_scoped_raster_candidates_for(
        self,
        seed: SourceObservationRecord,
        records: tuple[SourceObservationRecord, ...],
        candidates: tuple[CandidateSemanticOpening, ...],
    ) -> tuple[CandidateSemanticOpening, ...]:
        producer = self._source_visibility_producer
        if producer is None or not candidates:
            return candidates
        from pb_physical_opening_viewport_scope_authority import (
            classify_opening_candidate_viewport_scopes,
            _producer_source_bytes,
        )
        key = (seed.document_id, seed.revision_id, seed.source_sha256,
               seed.snapshot_id, seed.page_id)
        published = producer.published_snapshot_for_revision(seed.revision_id)
        if (published is None
                or published.snapshot.snapshot_id != seed.snapshot_id
                or published.revision.source_sha256 != seed.source_sha256
                or _producer_source_bytes(producer, seed.revision_id, seed.source_sha256) is None):
            self._raster_viewport_candidate_cache.pop(key, None)
            return ()
        cached = self._raster_viewport_candidate_cache.get(key)
        if cached is not None and cached[:2] == (records, candidates):
            scope_result = cached[2]
        else:
            scope_result = classify_opening_candidate_viewport_scopes(
                source_visibility_producer=producer,
                revision_id=seed.revision_id,
                page_id=seed.page_id,
                snapshot_id=seed.snapshot_id,
                candidates=candidates,
                records=records,
            )
            if len(self._raster_viewport_candidate_cache) >= 8:
                self._raster_viewport_candidate_cache.pop(next(iter(self._raster_viewport_candidate_cache)))
            self._raster_viewport_candidate_cache[key] = (records, candidates, scope_result)
        if scope_result.status is not EvidenceResolutionStatus.CORROBORATED:
            return ()
        if not tuple(scope_result.authenticated_viewports):
            return candidates

        decisions = dict(scope_result.decisions)
        promoted: list[CandidateSemanticOpening] = []
        for candidate in candidates:
            decision = decisions.get(candidate.candidate_id)
            if decision is None or not bool(getattr(decision, "promotable", False)):
                continue
            viewport_id = str(getattr(decision, "viewport_id", "") or "").strip()
            if viewport_id:
                promoted.append(replace(candidate, viewport_id=viewport_id))
        return tuple(promoted)

    def _prove_raster_framed_existence(
        self,
        selector: ObservationSelector,
        source_result: SourceObservationAuthorityResult,
    ) -> PhysicalOpeningExistenceResult:
        cache_key = self._visible_selector_cache_key(selector)

        def cache(
            result: PhysicalOpeningExistenceResult,
        ) -> PhysicalOpeningExistenceResult:
            self._raster_existence_cache[cache_key] = result
            return result

        if (
            source_result.status is not EvidenceResolutionStatus.CORROBORATED
            or source_result.observation is None
            or source_result.snapshot is None
        ):
            return cache(PhysicalOpeningExistenceResult(
                status=_source_failure_status(source_result),
                proposition=None,
                physical_opening_existence=PHYSICAL_OPENING_EXISTENCE_UNRESOLVED,
                reason_codes=_dedupe_reason_codes(source_result.reason_codes),
                source_observation=source_result,
            ))

        records, failures = self._raster_primitive_snapshot_records(source_result)
        if failures:
            # An interrupted read may have no reusable source-inventory token.
            # Do not persist its negative proof beyond restoration of source.
            return PhysicalOpeningExistenceResult(
                status=_source_failure_status(*failures),
                proposition=None,
                physical_opening_existence=PHYSICAL_OPENING_EXISTENCE_UNRESOLVED,
                reason_codes=_dedupe_reason_codes(
                    (SNAPSHOT_OBSERVATION_INTEGRITY_FAILURE,),
                    *tuple(item.reason_codes for item in failures),
                ),
                source_observation=source_result,
            )

        # Inventory freshness precedes a cached physical proposition. Checking
        # only this selector misses damage to a different supporting primitive
        # or an off-page competitor in the same original source universe.
        cached = self._raster_existence_cache.get(cache_key)
        if cached is not None:
            return cached

        observation = source_result.observation
        raw_candidates = self._raster_framed_candidates_for(observation, records)
        candidates = self._viewport_scoped_raster_candidates_for(
            observation,
            records,
            raw_candidates,
        )
        containing = tuple(
            candidate
            for candidate in candidates
            if observation.observation_id in candidate.source_observation_ids
        )
        if len(containing) > 1:
            return cache(PhysicalOpeningExistenceResult(
                status=EvidenceResolutionStatus.CONFLICT,
                proposition=None,
                physical_opening_existence=PHYSICAL_OPENING_EXISTENCE_UNRESOLVED,
                reason_codes=(AMBIGUOUS_PHYSICAL_OPENING_CANDIDATES,),
                source_observation=source_result,
            ))
        if len(containing) != 1:
            page_cache_key = self._visible_page_candidate_key(observation)
            ambiguous_support = self._raster_swing_ambiguous_support_cache.get(
                page_cache_key,
                frozenset(),
            )
            if observation.observation_id in ambiguous_support:
                return cache(PhysicalOpeningExistenceResult(
                    status=EvidenceResolutionStatus.CONFLICT,
                    proposition=None,
                    physical_opening_existence=PHYSICAL_OPENING_EXISTENCE_UNRESOLVED,
                    reason_codes=(RASTER_DOOR_SWING_AMBIGUOUS,),
                    source_observation=source_result,
                ))
            return cache(PhysicalOpeningExistenceResult(
                status=EvidenceResolutionStatus.ABSTAINED,
                proposition=None,
                physical_opening_existence=PHYSICAL_OPENING_EXISTENCE_UNRESOLVED,
                reason_codes=(VISIBLE_WALL_CONTINUATION_REQUIRED,),
                source_observation=source_result,
            ))

        candidate = containing[0]
        gap_box = self._raster_candidate_gap_box_cache.get(candidate.candidate_id)
        if gap_box is None:
            return cache(PhysicalOpeningExistenceResult(
                status=EvidenceResolutionStatus.ABSTAINED,
                proposition=None,
                physical_opening_existence=PHYSICAL_OPENING_EXISTENCE_UNRESOLVED,
                reason_codes=(INVALID_STRUCTURAL_GEOMETRY,),
                source_observation=source_result,
                candidate=candidate,
            ))

        # Unequal overlapping apertures cannot establish distinct physical
        # openings merely by hashing different detector extents. Keep both
        # hypotheses; exact equal apertures retain the existing stable identity.
        for other in candidates:
            other_box = self._raster_candidate_gap_box_cache.get(other.candidate_id)
            if other_box is None or other_box == gap_box:
                continue
            if (min(gap_box[2], other_box[2]) - max(gap_box[0], other_box[0]) > _COORD_EQ_ABS_TOL
                    and min(gap_box[3], other_box[3]) - max(gap_box[1], other_box[1]) > _COORD_EQ_ABS_TOL):
                return cache(PhysicalOpeningExistenceResult(
                    status=EvidenceResolutionStatus.CONFLICT,
                    proposition=None,
                    physical_opening_existence=PHYSICAL_OPENING_EXISTENCE_UNRESOLVED,
                    reason_codes=(AMBIGUOUS_PHYSICAL_OPENING_CANDIDATES,),
                    source_observation=source_result,
                    candidate=candidate,
                ))

        record_payload = {
            "document_id": candidate.document_id,
            "revision_id": candidate.revision_id,
            "source_sha256": candidate.source_sha256,
            "page_id": candidate.page_id,
            "semantic_class": "opening",
            "gap_box_pt": gap_box,
        }
        existence = PhysicalOpeningExistenceRecord(
            record_id=stable_contract_id(
                "physical_opening_existence",
                record_payload,
                digest_chars=32,
            ),
            source_observation_ids=candidate.source_observation_ids,
            source_lineage_root_ids=candidate.source_lineage_root_ids,
            document_id=candidate.document_id,
            revision_id=candidate.revision_id,
            source_sha256=candidate.source_sha256,
            snapshot_id=candidate.snapshot_id,
            page_id=candidate.page_id,
            viewport_id=candidate.viewport_id,
            semantic_class="opening",
            status=EvidenceResolutionStatus.CORROBORATED,
            proposition=PHYSICAL_OPENING_EXISTS,
            structural_pattern=candidate.structural_pattern,
            diagnostic_confidence=1.0,
            blocking_reasons=(),
            structural_reason_codes=(
                STRUCTURAL_OPENING_EXISTENCE_RESOLVED,
                candidate.structural_pattern,
            ),
            producer_method=source_result.snapshot.producer_method,
            producer_version=source_result.snapshot.producer_version,
            producer_generation=source_result.snapshot.producer_generation,
            aperture_bbox_pt=gap_box,
        )
        return cache(PhysicalOpeningExistenceResult(
            status=EvidenceResolutionStatus.CORROBORATED,
            proposition=PHYSICAL_OPENING_EXISTS,
            physical_opening_existence=PHYSICAL_OPENING_EXISTS,
            reason_codes=(
                STRUCTURAL_OPENING_EXISTENCE_RESOLVED,
                candidate.structural_pattern,
            ),
            source_observation=source_result,
            candidate=candidate,
            existence_record=existence,
        ))

    @staticmethod
    def _raw_structural_candidates(
        seed: SourceObservationRecord,
        records: tuple[SourceObservationRecord, ...],
    ) -> tuple[CandidateSemanticOpening, ...]:
        scoped = tuple(
            record
            for record in records
            if record.document_id == seed.document_id
            and record.revision_id == seed.revision_id
            and record.source_sha256 == seed.source_sha256
            and record.snapshot_id == seed.snapshot_id
            and record.page_id == seed.page_id
            and record.viewport_id == seed.viewport_id
        )
        faces = tuple(
            record for record in scoped
            if record.observation_kind == WALL_FACE_INTERRUPTION_KIND
            and _line_geometry(record) is not None
        )
        jambs = tuple(
            record for record in scoped
            if record.observation_kind == OPENING_JAMB_BOUNDARY_KIND
            and _line_geometry(record) is not None
        )
        # Spatial midpoint index for jambs: any jamb matching (a, b) within
        # _COORD_EQ_ABS_TOL has its midpoint within _COORD_EQ_ABS_TOL of the
        # (a, b) midpoint, so the 3x3 cell neighborhood is 100% exact.
        jamb_cell = max(1.0, float(_COORD_EQ_ABS_TOL) * 100.0)
        inv_jamb_cell = 1.0 / jamb_cell
        jamb_grid: dict[tuple[int, int], list[SourceObservationRecord]] = {}
        for j_rec in jambs:
            j_line = _line_geometry(j_rec)
            if j_line is None:
                continue
            mx = 0.5 * (j_line[0] + j_line[2])
            my = 0.5 * (j_line[1] + j_line[3])
            jamb_grid.setdefault((math.floor(mx * inv_jamb_cell), math.floor(my * inv_jamb_cell)), []).append(j_rec)

        def _matching_jambs(pt_a: tuple[float, float], pt_b: tuple[float, float]) -> tuple[SourceObservationRecord, ...]:
            if not jamb_grid:
                return ()
            cx = math.floor(0.5 * (pt_a[0] + pt_b[0]) * inv_jamb_cell)
            cy = math.floor(0.5 * (pt_a[1] + pt_b[1]) * inv_jamb_cell)
            out: list[SourceObservationRecord] = []
            for dx in (-1, 0, 1):
                for dy in (-1, 0, 1):
                    bucket = jamb_grid.get((cx + dx, cy + dy))
                    if bucket:
                        for j_rec in bucket:
                            if _segment_matches(j_rec, pt_a, pt_b):
                                out.append(j_rec)
            return tuple(out)

        discovered: dict[tuple[object, ...], tuple[set[str], set[str]]] = {}
        face_lines = tuple((face, _line_geometry(face)) for face in faces)
        for index, (first_face, first_line) in enumerate(face_lines):
            if first_line is None:
                continue
            for second_face, second_line in face_lines[index + 1:]:
                if second_line is None or not _parallel(first_line, second_line):
                    continue
                orientations = (
                    ((first_line[0], first_line[1]), (second_line[0], second_line[1]),
                     (first_line[2], first_line[3]), (second_line[2], second_line[3])),
                    ((first_line[0], first_line[1]), (second_line[2], second_line[3]),
                     (first_line[2], first_line[3]), (second_line[0], second_line[1])),
                )
                for first_a, first_b, second_a, second_b in orientations:
                    left_jambs = _matching_jambs(first_a, first_b)
                    if not left_jambs:
                        continue
                    right_jambs = _matching_jambs(second_a, second_b)
                    if not right_jambs:
                        continue
                    for left_jamb in left_jambs:
                        for right_jamb in right_jambs:
                            support = (first_face, second_face, left_jamb, right_jamb)
                            if len({item.observation_id for item in support}) != 4:
                                continue
                            geometry_key = tuple(sorted(_canonical_line(item) for item in support))
                            roots = {
                                parent
                                for item in support
                                for parent in item.derivation_parent_ids
                            }
                            key = (seed.document_id, seed.revision_id, seed.source_sha256,
                                   seed.snapshot_id, seed.page_id, seed.viewport_id, geometry_key)
                            if key in discovered:
                                discovered[key][0].update(item.observation_id for item in support)
                                discovered[key][1].update(roots)
                            else:
                                discovered[key] = (
                                    {item.observation_id for item in support}, set(roots)
                                )
        result: list[CandidateSemanticOpening] = []
        for key in sorted(discovered, key=repr):
            observation_ids, root_ids = discovered[key]
            payload = {
                "document_id": seed.document_id,
                "revision_id": seed.revision_id,
                "source_sha256": seed.source_sha256,
                "snapshot_id": seed.snapshot_id,
                "page_id": seed.page_id,
                "viewport_id": seed.viewport_id,
                "structural_pattern": JAMB_BOUNDED_TWO_FACE_INTERRUPTION,
                "source_observation_ids": tuple(sorted(observation_ids)),
                "source_lineage_root_ids": tuple(sorted(root_ids)),
            }
            result.append(CandidateSemanticOpening(
                candidate_id=stable_contract_id("physical_opening_candidate", payload, digest_chars=32),
                source_observation_ids=tuple(sorted(observation_ids)),
                source_lineage_root_ids=tuple(sorted(root_ids)),
                document_id=seed.document_id,
                revision_id=seed.revision_id,
                source_sha256=seed.source_sha256,
                snapshot_id=seed.snapshot_id,
                page_id=seed.page_id,
                viewport_id=seed.viewport_id,
                structural_pattern=JAMB_BOUNDED_TWO_FACE_INTERRUPTION,
                status=EvidenceResolutionStatus.CANDIDATE,
                reason_codes=(STRUCTURAL_OPENING_CANDIDATE, VISIBLE_SOURCE_AUTHORITY_REQUIRED),
            ))
        return tuple(result)

    @staticmethod
    def _visible_structural_candidates(
        seed: SourceObservationRecord,
        records: tuple[SourceObservationRecord, ...],
        precision: bool = False,
        crossing_wall_negative: bool = False,
    ) -> tuple[CandidateSemanticOpening, ...]:
        """Discover exact structural openings without quadratic rescans of breaks.

        This is an equivalence-preserving index only. Candidate membership is
        still decided by the original exact predicates for same-gap, distinct
        parallel axes, segment matching, lineage and final geometry dedupe.
        """
        scoped_records: list[SourceObservationRecord] = []
        scoped_lines: list[tuple[float, float, float, float]] = []
        for record in records:
            if (
                record.observation_kind not in {
                    NATIVE_PDF_VISIBLE_SEGMENT,
                    RASTER_PDF_VISIBLE_SEGMENT,
                }
                or record.document_id != seed.document_id
                or record.revision_id != seed.revision_id
                or record.source_sha256 != seed.source_sha256
                or record.snapshot_id != seed.snapshot_id
                or record.page_id != seed.page_id
                or record.viewport_id is not None
            ):
                continue
            line = _line_geometry(record)
            if line is None:
                continue
            scoped_records.append(record)
            scoped_lines.append(line)
        # The final structural candidate map is keyed by canonical six-line
        # geometry and historically overwrites duplicate support with the last
        # source observation for identical geometry. Dense CAD/raster overlays
        # can contain thousands of observations of the exact same line, which
        # otherwise multiply the intermediate face-break universe without
        # changing the final candidate set. Apply that existing deterministic
        # overwrite rule before the all-break search. The generic correlated
        # door/window path is intentionally untouched because its candidate
        # identity is not geometry-keyed in the same way.
        last_by_geometry: dict[
            tuple[tuple[float, float], tuple[float, float]],
            tuple[int, SourceObservationRecord, tuple[float, float, float, float]],
        ] = {}
        for index, (record, line) in enumerate(zip(scoped_records, scoped_lines)):
            first = (round(line[0], 6), round(line[1], 6))
            second = (round(line[2], 6), round(line[3], 6))
            geometry_key = tuple(sorted((first, second)))
            last_by_geometry[geometry_key] = (index, record, line)

        collapsed = sorted(last_by_geometry.values(), key=lambda row: row[0])
        scoped = tuple(row[1] for row in collapsed)
        cached_lines = tuple(row[2] for row in collapsed)
        tolerance = (source_coordinate_tolerance(cached_lines, floor=_COORD_EQ_ABS_TOL) if precision else None)
        edge = _COORD_EQ_ABS_TOL if tolerance is None else tolerance
        precise = {} if tolerance is None else {"tolerance": tolerance}  # off: exactly the historical calls
        collinear_pairs = _candidate_collinear_record_pairs(
            scoped, line_geometries=cached_lines, **precise
        )
        collinear_neighbors: dict[int, set[int]] = {}
        for first_index, second_index in collinear_pairs:
            collinear_neighbors.setdefault(first_index, set()).add(second_index)
            collinear_neighbors.setdefault(second_index, set()).add(first_index)

        breaks: list[_FaceBreak] = []
        for first_index, second_index in collinear_pairs:
            found = _face_break_from_proven_collinear_lines(
                scoped[first_index],
                scoped[second_index],
                first_line=cached_lines[first_index],
                second_line=cached_lines[second_index],
                **precise,
            )
            if found is None:
                continue

            # Positive collinear wall continuation inside a proposed gap means
            # these two segments are not adjacent face boundaries. Historically
            # all-pairs discovery could jump across an intervening solid wall
            # stub and mint a false spanning opening. Only a source-visible gap
            # with no intervening collinear coverage may become a face break.
            continuation = False
            for other_index in (
                collinear_neighbors.get(first_index, set())
                | collinear_neighbors.get(second_index, set())
            ):
                if other_index in {first_index, second_index}:
                    continue
                other = cached_lines[other_index]
                values = sorted(
                    (
                        _projection((other[0], other[1]), found.direction),
                        _projection((other[2], other[3]), found.direction),
                    )
                )
                overlap = min(values[1], found.gap_end) - max(
                    values[0], found.gap_start
                )
                # A boundary-anchored cap is not independent proof of
                # physical wall continuation: native dimension ticks and jamb
                # decoration may start at either gap endpoint. Preserve that
                # structural hypothesis for the producer-owned annotation
                # opposition/integrity checks (which can only ABSTAIN).
                # A positive source-visible stub strictly INSIDE the proposed
                # gap does prove these are not adjacent wall faces.
                limit = _COORD_EQ_ABS_TOL if min(map(abs, found.direction)) <= _COORD_EQ_ABS_TOL else edge
                interior_stub = (
                    values[0] > found.gap_start + limit
                    and values[1] < found.gap_end - limit
                )
                if interior_stub and overlap > limit:
                    continuation = True
                    break
            if not continuation:
                breaks.append(found)

        if not breaks:
            return ()

        # Every discovered support tuple reuses the same immutable source
        # observations. Canonicalising six lines for every candidate pairing
        # repeatedly rebuilt identical geometry hundreds of thousands of times
        # on dense CAD pages. Cache the exact legacy canonical representation
        # once per observation for this page.
        canonical_line_by_observation_id = {
            record.observation_id: _canonical_line(record)
            for record in scoped
        }

        coord_tol = _COORD_EQ_ABS_TOL if tolerance is None else 4.0 * tolerance
        max_same_angle = math.acos(max(-1.0, 1.0 - _PARALLEL_REL_TOL))
        angle_width = max(max_same_angle * 2.0, 1e-12)
        angle_bucket_count = max(1, int(math.ceil(math.pi / angle_width)))

        def coord_bin(value: float) -> int:
            return math.floor(float(value) / coord_tol)

        def point_bin(point: tuple[float, float]) -> tuple[int, int]:
            return (coord_bin(point[0]), coord_bin(point[1]))

        def angle_bin(direction: tuple[float, float]) -> int:
            angle = math.atan2(direction[1], direction[0]) % math.pi
            return int(math.floor(angle / angle_width)) % angle_bucket_count

        endpoint_point_index: dict[
            tuple[int, int], list[SourceObservationRecord]
        ] = {}
        scoped_position = {
            record.observation_id: index for index, record in enumerate(scoped)
        }
        for index, record in enumerate(scoped):
            line = cached_lines[index]
            a = point_bin((line[0], line[1]))
            b = point_bin((line[2], line[3]))
            endpoint_point_index.setdefault(a, []).append(record)
            if b != a:
                endpoint_point_index.setdefault(b, []).append(record)

        segment_match_cache: dict[
            tuple[tuple[float, float], tuple[float, float]],
            tuple[SourceObservationRecord, ...],
        ] = {}

        def continues_outward(jamb: SourceObservationRecord) -> bool:
            """Collinear source carries on from BOTH ends of this jamb, away from the wall, for at least the jamb's own
            length (C12, opt-in). Pieces chain end to end, so splitting the line changes nothing; short lining or
            architrave ticks beyond a face stop short of that."""
            line = _line_geometry(jamb)
            ends = ((line[0], line[1]), (line[2], line[3]))
            thickness = math.dist(*ends)
            limit = _COORD_EQ_ABS_TOL if tolerance is None else tolerance
            if thickness <= limit:
                return False
            for here, other_end in (ends, ends[::-1]):
                unit = ((here[0] - other_end[0]) / thickness, (here[1] - other_end[1]) / thickness)
                reach, frontier, seen = 0.0, [here], {jamb.observation_id}
                while frontier and reach + limit < thickness:
                    point = frontier.pop()
                    first_bin = point_bin(point)
                    neighbours = {item.observation_id: item for dx in (-1, 0, 1) for dy in (-1, 0, 1)
                                  for item in endpoint_point_index.get((first_bin[0] + dx, first_bin[1] + dy), ())}
                    for item in neighbours.values():
                        if item.observation_id in seen or not _collinear(line, _line_geometry(item), tolerance):
                            continue
                        x0, y0, x1, y1 = _line_geometry(item)
                        for start, far in (((x0, y0), (x1, y1)), ((x1, y1), (x0, y0))):
                            if _point_close(start, point, tolerance):
                                seen.add(item.observation_id)
                                frontier.append(far)
                                reach = max(reach, (far[0] - here[0]) * unit[0] + (far[1] - here[1]) * unit[1])
                if reach + limit < thickness:
                    return False
            return True

        def indexed_segment_matches(
            first: tuple[float, float],
            second: tuple[float, float],
        ) -> tuple[SourceObservationRecord, ...]:
            key = (first, second)
            cached = segment_match_cache.get(key)
            if cached is not None:
                return cached
            first_bin = point_bin(first)
            candidates: dict[str, SourceObservationRecord] = {}
            for fdx in (-1, 0, 1):
                for fdy in (-1, 0, 1):
                    fb = (first_bin[0] + fdx, first_bin[1] + fdy)
                    for record in endpoint_point_index.get(fb, ()):
                        candidates[record.observation_id] = record
            result = tuple(
                record
                for record in sorted(
                    candidates.values(),
                    key=lambda item: scoped_position[item.observation_id],
                )
                if _segment_matches(record, first, second, **precise)
            )
            segment_match_cache[key] = result
            return result

        break_index: dict[tuple[int, int, int], list[int]] = {}
        discovered: dict[
            tuple[object, ...], tuple[SourceObservationRecord, ...]
        ] = {}

        for second_index, second_break in enumerate(breaks):
            gs = coord_bin(second_break.gap_start)
            ge = coord_bin(second_break.gap_end)
            ga = angle_bin(second_break.direction)

            # Each prior break is stored in exactly one (gap-start, gap-end,
            # angle) bin, and the 27 neighbor keys below are distinct. A set
            # therefore performs duplicate tracking that can never remove an
            # item. Extend a list instead, then preserve the historical sorted
            # first-index evaluation order exactly.
            prior_indexes: list[int] = []
            for ds in (-1, 0, 1):
                for de in (-1, 0, 1):
                    for da in (-1, 0, 1):
                        ak = (ga + da) % angle_bucket_count
                        prior_indexes.extend(
                            break_index.get((gs + ds, ge + de, ak), ())
                        )

            for first_index in sorted(prior_indexes):
                first_break = breaks[first_index]
                if not _same_gap(first_break, second_break, **precise):
                    continue
                if not _distinct_parallel_axes(first_break, second_break):
                    continue

                left_jambs = indexed_segment_matches(
                    first_break.start_point,
                    second_break.start_point,
                )
                right_jambs = indexed_segment_matches(
                    first_break.end_point,
                    second_break.end_point,
                )
                for left_jamb in left_jambs:
                    for right_jamb in right_jambs:
                        support = (
                            first_break.first,
                            first_break.second,
                            second_break.first,
                            second_break.second,
                            left_jamb,
                            right_jamb,
                        )
                        if len({item.observation_id for item in support}) != 6:
                            continue
                        parent_ids: list[str] = []
                        lineage_ok = True
                        for item in support:
                            if len(item.derivation_parent_ids) != 1:
                                lineage_ok = False
                                break
                            parent_ids.append(item.derivation_parent_ids[0])
                        if not lineage_ok or len(set(parent_ids)) != 6:
                            continue
                        # Both "jambs" carrying on past both faces are a wall passing through (C12, opt-in removal).
                        if crossing_wall_negative and continues_outward(left_jamb) and continues_outward(right_jamb):
                            continue
                        geometry_key = tuple(
                            sorted(
                                canonical_line_by_observation_id[
                                    item.observation_id
                                ]
                                for item in support
                            )
                        )
                        key = (
                            seed.document_id,
                            seed.revision_id,
                            seed.source_sha256,
                            seed.snapshot_id,
                            seed.page_id,
                            geometry_key,
                        )
                        discovered[key] = support

            break_index.setdefault((gs, ge, ga), []).append(second_index)

        candidates: list[CandidateSemanticOpening] = []
        for key in sorted(discovered, key=repr):
            support = discovered[key]
            observation_ids = tuple(
                sorted(item.observation_id for item in support)
            )
            root_ids = tuple(
                sorted(item.derivation_parent_ids[0] for item in support)
            )
            payload = {
                "document_id": seed.document_id,
                "revision_id": seed.revision_id,
                "source_sha256": seed.source_sha256,
                "snapshot_id": seed.snapshot_id,
                "page_id": seed.page_id,
                "viewport_id": None,
                "structural_pattern": JAMB_BOUNDED_TWO_FACE_INTERRUPTION,
                "source_observation_ids": observation_ids,
                "source_lineage_root_ids": root_ids,
            }
            candidates.append(
                CandidateSemanticOpening(
                    candidate_id=stable_contract_id(
                        "physical_opening_candidate",
                        payload,
                        digest_chars=32,
                    ),
                    source_observation_ids=observation_ids,
                    source_lineage_root_ids=root_ids,
                    document_id=seed.document_id,
                    revision_id=seed.revision_id,
                    source_sha256=seed.source_sha256,
                    snapshot_id=seed.snapshot_id,
                    page_id=seed.page_id,
                    viewport_id=None,
                    structural_pattern=JAMB_BOUNDED_TWO_FACE_INTERRUPTION,
                    status=EvidenceResolutionStatus.CANDIDATE,
                    reason_codes=(
                        JAMB_BOUNDED_TWO_FACE_INTERRUPTION,
                        VISIBLE_WALL_CONTINUATION_REQUIRED,
                    ),
                )
            )
        return tuple(candidates)

    @staticmethod
    def _visible_generic_correlated_candidates(
        seed: SourceObservationRecord,
        records: tuple[SourceObservationRecord, ...],
    ) -> tuple[CandidateSemanticOpening, ...]:
        """Discover additional source-visible opening paths via existing generic detectors.

        Door/window candidates are promoted only when independently corroborated
        by a wall discontinuity on the same producer-owned wall segment.
        """
        scoped_records = tuple(
            record
            for record in records
            if record.observation_kind in {
                NATIVE_PDF_VISIBLE_SEGMENT,
                RASTER_PDF_VISIBLE_SEGMENT,
            }
            and record.document_id == seed.document_id
            and record.revision_id == seed.revision_id
            and record.source_sha256 == seed.source_sha256
            and record.snapshot_id == seed.snapshot_id
            and record.page_id == seed.page_id
            and record.viewport_id is None
            and _line_geometry(record) is not None
        )
        if not scoped_records:
            return ()

        segments: list[LegacyPlanSegment] = []
        record_by_index: dict[int, SourceObservationRecord] = {}
        for index, record in enumerate(scoped_records):
            line = _line_geometry(record)
            assert line is not None
            segments.append(
                LegacyPlanSegment(
                    x1=line[0], y1=line[1], x2=line[2], y2=line[3],
                    drawing_index=index,
                )
            )
            record_by_index[index] = record

        walls = detect_wall_lines(segments)
        if not walls:
            return ()
        doors = detect_door_candidates_indexed(
            segments, walls, (), page_no=int(seed.page_id)
        )
        gaps = detect_gap_candidates_indexed(
            segments, walls, (), page_no=int(seed.page_id)
        )

        # Generic opening corroboration historically rescanned every source
        # segment twice for every wall gap to find endpoint-touching jambs.
        # Build a conservative endpoint broad phase once. A segment is only
        # admitted to the exact predicate below when one of its endpoints lies
        # in the queried point's 3x3 coordinate-bin neighborhood; _touches()
        # still owns final membership at the existing 1e-6 tolerance.
        endpoint_cell = _COORD_EQ_ABS_TOL

        def endpoint_bin(point: tuple[float, float]) -> tuple[int, int]:
            return (
                math.floor(float(point[0]) / endpoint_cell),
                math.floor(float(point[1]) / endpoint_cell),
            )

        endpoint_segment_index: dict[tuple[int, int], list[int]] = {}
        for segment_index, segment in enumerate(segments):
            for point in (
                (float(segment.x1), float(segment.y1)),
                (float(segment.x2), float(segment.y2)),
            ):
                endpoint_segment_index.setdefault(endpoint_bin(point), []).append(
                    segment_index
                )

        def _touches(
            segment: LegacyPlanSegment,
            point: tuple[float, float],
        ) -> bool:
            return min(
                math.hypot(segment.x1 - point[0], segment.y1 - point[1]),
                math.hypot(segment.x2 - point[0], segment.y2 - point[1]),
            ) <= _COORD_EQ_ABS_TOL

        def endpoint_touching_segments(
            point: tuple[float, float],
        ) -> tuple[LegacyPlanSegment, ...]:
            bx, by = endpoint_bin(point)
            indexes: set[int] = set()
            for dx in (-1, 0, 1):
                for dy in (-1, 0, 1):
                    indexes.update(
                        endpoint_segment_index.get((bx + dx, by + dy), ())
                    )
            return tuple(
                segments[index]
                for index in sorted(indexes)
                if _touches(segments[index], point)
            )

        door_indexes_by_wall_identity: dict[int, list[int]] = {}
        for door_index, door in enumerate(doors):
            if door.wall_segment is None:
                continue
            door_indexes_by_wall_identity.setdefault(
                id(door.wall_segment), []
            ).append(door_index)

        def record_for(segment: LegacyPlanSegment | None) -> Optional[SourceObservationRecord]:
            if segment is None:
                return None
            return record_by_index.get(int(segment.drawing_index))

        def midpoint(segment: LegacyPlanSegment) -> tuple[float, float]:
            return ((segment.x1 + segment.x2) / 2.0, (segment.y1 + segment.y2) / 2.0)

        def gap_center(gap) -> Optional[tuple[float, float]]:
            if gap.centroid_x is None or gap.centroid_y is None:
                return None
            return (float(gap.centroid_x), float(gap.centroid_y))

        def support_candidate(
            *,
            support_records: tuple[SourceObservationRecord, ...],
            structural_pattern: str,
        ) -> Optional[CandidateSemanticOpening]:
            unique = {record.observation_id: record for record in support_records}
            if len(unique) < 3:
                return None
            support = tuple(unique[key] for key in sorted(unique))
            parent_ids: list[str] = []
            for item in support:
                if len(item.derivation_parent_ids) != 1:
                    return None
                parent_ids.append(item.derivation_parent_ids[0])
            if len(set(parent_ids)) != len(parent_ids):
                return None
            observation_ids = tuple(item.observation_id for item in support)
            root_ids = tuple(sorted(parent_ids))
            payload = {
                "document_id": seed.document_id,
                "revision_id": seed.revision_id,
                "source_sha256": seed.source_sha256,
                "snapshot_id": seed.snapshot_id,
                "page_id": seed.page_id,
                "viewport_id": None,
                "structural_pattern": structural_pattern,
                "source_observation_ids": observation_ids,
                "source_lineage_root_ids": root_ids,
            }
            return CandidateSemanticOpening(
                candidate_id=stable_contract_id(
                    "physical_opening_candidate", payload, digest_chars=32
                ),
                source_observation_ids=observation_ids,
                source_lineage_root_ids=root_ids,
                document_id=seed.document_id,
                revision_id=seed.revision_id,
                source_sha256=seed.source_sha256,
                snapshot_id=seed.snapshot_id,
                page_id=seed.page_id,
                viewport_id=None,
                structural_pattern=structural_pattern,
                status=EvidenceResolutionStatus.CANDIDATE,
                reason_codes=(
                    structural_pattern,
                    VISIBLE_WALL_CONTINUATION_REQUIRED,
                ),
            )

        found: dict[str, CandidateSemanticOpening] = {}
        for gap in gaps:
            if not gap.wall_segments:
                continue
            gap_wall_a, gap_wall_b = gap.wall_segments
            gap_wall_records = (
                record_for(gap_wall_a),
                record_for(gap_wall_b),
            )
            if any(record is None for record in gap_wall_records):
                continue
            center = gap_center(gap)
            if center is None:
                continue

            gap_width = min(
                math.hypot(ax - bx, ay - by)
                for ax, ay in (
                    (gap_wall_a.x1, gap_wall_a.y1),
                    (gap_wall_a.x2, gap_wall_a.y2),
                )
                for bx, by in (
                    (gap_wall_b.x1, gap_wall_b.y1),
                    (gap_wall_b.x2, gap_wall_b.y2),
                )
            )

            # Resolve the stronger two-jamb representation directly from
            # the wall discontinuity endpoints. The legacy window detector
            # assumes both jambs are near one continuous wall segment, which
            # is incompatible with a real gap where each jamb belongs to the
            # opposite side of the interruption.
            paired_window_jamb_ids: set[str] = set()

            endpoints_a = (
                (float(gap_wall_a.x1), float(gap_wall_a.y1)),
                (float(gap_wall_a.x2), float(gap_wall_a.y2)),
            )
            endpoints_b = (
                (float(gap_wall_b.x1), float(gap_wall_b.y1)),
                (float(gap_wall_b.x2), float(gap_wall_b.y2)),
            )
            gap_endpoint_a, gap_endpoint_b = min(
                (
                    (point_a, point_b)
                    for point_a in endpoints_a
                    for point_b in endpoints_b
                ),
                key=lambda pair: math.hypot(
                    pair[0][0] - pair[1][0],
                    pair[0][1] - pair[1][1],
                ),
            )

            def _parallel_segments(
                first: LegacyPlanSegment,
                second: LegacyPlanSegment,
            ) -> bool:
                delta = abs(first.angle_deg - second.angle_deg) % 180.0
                return min(delta, 180.0 - delta) <= 5.0

            def _perpendicular_to_wall(segment: LegacyPlanSegment) -> bool:
                delta = abs(segment.angle_deg - gap_wall_a.angle_deg) % 180.0
                return abs(delta - 90.0) <= 15.0

            left_jambs = tuple(
                segment
                for segment in endpoint_touching_segments(gap_endpoint_a)
                if segment is not gap_wall_a
                and segment is not gap_wall_b
                and _perpendicular_to_wall(segment)
            )
            right_jambs = tuple(
                segment
                for segment in endpoint_touching_segments(gap_endpoint_b)
                if segment is not gap_wall_a
                and segment is not gap_wall_b
                and _perpendicular_to_wall(segment)
            )
            for first in left_jambs:
                for second in right_jambs:
                    if first is second or not _parallel_segments(first, second):
                        continue
                    first_record = record_for(first)
                    second_record = record_for(second)
                    if first_record is None or second_record is None:
                        continue
                    candidate = support_candidate(
                        support_records=(
                            gap_wall_records[0], gap_wall_records[1],
                            first_record, second_record,
                        ),  # type: ignore[arg-type]
                        structural_pattern=GAP_CORROBORATED_WINDOW_JAMB_PAIR,
                    )
                    if candidate is not None:
                        found[candidate.candidate_id] = candidate
                        paired_window_jamb_ids.update(
                            (
                                first_record.observation_id,
                                second_record.observation_id,
                            )
                        )

            candidate_door_indexes = sorted(
                {
                    *door_indexes_by_wall_identity.get(id(gap_wall_a), ()),
                    *door_indexes_by_wall_identity.get(id(gap_wall_b), ()),
                }
            )
            for door_index in candidate_door_indexes:
                door = doors[door_index]
                if door.wall_segment not in gap.wall_segments or door.jamb_segment is None:
                    continue
                door_center = midpoint(door.jamb_segment)
                if math.hypot(
                    door_center[0] - center[0], door_center[1] - center[1]
                ) > max(float(door.jamb_segment.length), gap_width):
                    continue
                jamb_record = record_for(door.jamb_segment)
                if jamb_record is None:
                    continue
                if jamb_record.observation_id in paired_window_jamb_ids:
                    continue
                candidate = support_candidate(
                    support_records=(
                        gap_wall_records[0], gap_wall_records[1], jamb_record
                    ),  # type: ignore[arg-type]
                    structural_pattern=GAP_CORROBORATED_DOOR_JAMB_LEAF,
                )
                if candidate is not None:
                    found[candidate.candidate_id] = candidate

        return tuple(found[key] for key in sorted(found))

    @classmethod
    def _visible_all_structural_candidates(
        cls,
        seed: SourceObservationRecord,
        records: tuple[SourceObservationRecord, ...],
        precision: bool = False,
        crossing_wall_negative: bool = False,
    ) -> tuple[CandidateSemanticOpening, ...]:
        options = {**({"precision": True} if precision else {}),
                   **({"crossing_wall_negative": True} if crossing_wall_negative else {})}
        strong = cls._visible_structural_candidates(seed, records, **options)
        generic = cls._visible_generic_correlated_candidates(seed, records)
        # Source-positive pages can contain no generic or no strong candidates.
        # Do not construct a support index when there is nothing to compare;
        # retain exact stable ID-collision overwrite and ordering semantics.
        if not strong or not generic:
            by_id = {item.candidate_id: item for item in (*strong, *generic)}
            return tuple(by_id[key] for key in sorted(by_id))

        strong_supports = tuple(
            frozenset(item.source_observation_ids) for item in strong
        )
        strong_by_observation: dict[str, list[frozenset[str]]] = {}
        for support in strong_supports:
            for observation_id in support:
                strong_by_observation.setdefault(observation_id, []).append(support)

        retained = []
        for item in generic:
            support = frozenset(item.source_observation_ids)
            if not support:
                # The empty set is a subset of any strong support, even an
                # empty one; with no strong candidates it must be retained.
                covered = bool(strong_supports)
            else:
                owners = min(
                    (
                        strong_by_observation.get(observation_id, ())
                        for observation_id in support
                    ),
                    key=len,
                )
                covered = any(support <= owner for owner in owners)
            if not covered:
                retained.append(item)
        by_id = {item.candidate_id: item for item in (*strong, *retained)}
        return tuple(by_id[key] for key in sorted(by_id))

    @staticmethod
    def _visible_page_candidate_key(
        seed: SourceObservationRecord,
    ) -> tuple[str, str, str, str, str]:
        return (
            seed.document_id,
            seed.revision_id,
            seed.source_sha256,
            seed.snapshot_id,
            seed.page_id,
        )

    @staticmethod
    def _candidate_membership_index(
        candidates: tuple[CandidateSemanticOpening, ...],
    ) -> dict[str, tuple[CandidateSemanticOpening, ...]]:
        membership: dict[str, list[CandidateSemanticOpening]] = {}
        for candidate in candidates:
            for observation_id in candidate.source_observation_ids:
                membership.setdefault(str(observation_id), []).append(candidate)
        return {
            observation_id: tuple(rows)
            for observation_id, rows in membership.items()
        }

    def _candidate_memberships_for_returned_candidates(
        self,
        seed: SourceObservationRecord,
        raw_candidates: tuple[CandidateSemanticOpening, ...],
        scoped_candidates: tuple[CandidateSemanticOpening, ...],
    ) -> tuple[
        dict[str, tuple[CandidateSemanticOpening, ...]],
        dict[str, tuple[CandidateSemanticOpening, ...]],
    ]:
        """Use cached indexes only when they match the returned candidate tuples.

        Normal producer execution returns the exact memoized tuples, so this is
        an O(1) lookup. Tests and future provider overrides may replace
        candidate discovery after a page cache already exists; in that case the
        returned tuple is authoritative and its membership index is rebuilt
        without changing candidate semantics.
        """

        key = self._visible_page_candidate_key(seed)
        cached_raw = self._visible_candidate_cache.get(key)
        if raw_candidates is cached_raw:
            raw_membership = self._visible_candidate_membership_cache.get(key, {})
        else:
            raw_membership = self._candidate_membership_index(raw_candidates)

        if scoped_candidates is raw_candidates or (
            self._source_visibility_producer is None
            and scoped_candidates == raw_candidates
        ):
            scoped_membership = raw_membership
        else:
            cached_scope = self._visible_viewport_scope_cache.get(key)
            cached_scoped = cached_scope[0] if cached_scope is not None else None
            if scoped_candidates is cached_scoped:
                scoped_membership = (
                    self._visible_viewport_candidate_membership_cache.get(key, {})
                )
            else:
                scoped_membership = self._candidate_membership_index(
                    scoped_candidates
                )
        return raw_membership, scoped_membership

    def _structural_detector_options(self) -> dict[str, bool]:
        """Only the options that are on, so a default detector call is exactly the historical one."""
        return {**({"precision": True} if self._angled_opening_precision_shadow else {}),
                **({"crossing_wall_negative": True} if self._crossing_wall_negative_shadow else {})}

    def _visible_candidates_for(
        self,
        seed: SourceObservationRecord,
        records: tuple[SourceObservationRecord, ...],
    ) -> tuple[CandidateSemanticOpening, ...]:
        """Memoize deterministic multi-path candidate discovery per source page."""

        key = self._visible_page_candidate_key(seed)
        cached = self._visible_candidate_cache.get(key)
        if cached is not None:
            return cached
        candidates = self._visible_all_structural_candidates(seed, records, **self._structural_detector_options())
        self._visible_candidate_cache[key] = candidates
        self._visible_candidate_membership_cache[key] = (
            self._candidate_membership_index(candidates)
        )
        return candidates

    def _viewport_scoped_visible_candidates_for(
        self,
        seed: SourceObservationRecord,
        records: tuple[SourceObservationRecord, ...],
    ) -> tuple[
        tuple[CandidateSemanticOpening, ...],
        dict[str, object],
        tuple[str, ...],
    ]:
        """Return only candidates positively owned by one authenticated floor-plan viewport.

        Raw page-wide candidate discovery remains available for diagnostics.
        This promotion gate is enabled only for authorities constructed from the
        producer-owned SourceVisibilityProducer.
        """
        candidates = self._visible_candidates_for(seed, records)
        key = self._visible_page_candidate_key(seed)
        if self._source_visibility_producer is None:
            self._visible_viewport_candidate_membership_cache[key] = (
                self._visible_candidate_membership_cache.get(key, {})
            )
            return candidates, {}, ()

        cached = self._visible_viewport_scope_cache.get(key)
        if cached is not None:
            return cached

        from pb_physical_opening_viewport_scope_authority import (
            classify_opening_candidate_viewport_scopes,
        )

        scope_result = classify_opening_candidate_viewport_scopes(
            source_visibility_producer=self._source_visibility_producer,
            revision_id=seed.revision_id,
            page_id=seed.page_id,
            snapshot_id=seed.snapshot_id,
            candidates=candidates,
            records=records,
        )
        decisions = dict(scope_result.decisions)
        if scope_result.status is not EvidenceResolutionStatus.CORROBORATED:
            result = ((), decisions, tuple(scope_result.reason_codes))
            self._visible_viewport_scope_cache[key] = result
            self._visible_viewport_candidate_membership_cache[key] = {}
            return result

        if not tuple(scope_result.authenticated_viewports):
            result = (candidates, decisions, tuple(scope_result.reason_codes))
            self._visible_viewport_scope_cache[key] = result
            self._visible_viewport_candidate_membership_cache[key] = (
                self._visible_candidate_membership_cache.get(key, {})
            )
            return result

        promoted: list[CandidateSemanticOpening] = []
        for candidate in candidates:
            decision = decisions.get(candidate.candidate_id)
            if decision is None or not bool(getattr(decision, "promotable", False)):
                continue
            viewport_id = str(getattr(decision, "viewport_id", "") or "").strip()
            if not viewport_id:
                continue
            if candidate.viewport_id is not None and str(candidate.viewport_id) != viewport_id:
                continue
            promoted.append(replace(candidate, viewport_id=viewport_id))

        promoted_tuple = tuple(promoted)
        result = (
            promoted_tuple,
            decisions,
            tuple(scope_result.reason_codes),
        )
        self._visible_viewport_scope_cache[key] = result
        self._visible_viewport_candidate_membership_cache[key] = (
            self._candidate_membership_index(promoted_tuple)
        )
        return result

    @staticmethod
    def _scope_reason_codes_for(
        raw_containing: Sequence[CandidateSemanticOpening],
        decisions: dict[str, object],
        fallback: tuple[str, ...],
    ) -> tuple[str, ...]:
        scopes = tuple(
            sorted(
                {
                    str(getattr(decisions.get(candidate.candidate_id), "scope", "") or "")
                    for candidate in raw_containing
                    if decisions.get(candidate.candidate_id) is not None
                }
                - {""}
            )
        )
        if scopes:
            return _dedupe_reason_codes(
                (OPENING_CANDIDATE_VIEWPORT_SCOPE_UNRESOLVED,),
                scopes,
                fallback,
            )
        return _dedupe_reason_codes(
            (OPENING_CANDIDATE_VIEWPORT_SCOPE_UNRESOLVED,),
            fallback,
        )

    def assess_visible_candidate_closure(
        self,
        selector: ObservationSelector,
    ) -> PhysicalOpeningCandidateClosureResult:
        """Assess whether all producer-detected opening-like candidates are resolved.

        This is page-local and source-owned. It does not claim that arbitrary
        geometry can never encode an opening; it proves only that every
        candidate emitted by the registered visible-geometry path family on
        this exact page is either subsumed by a proven physical opening or
        remains explicit unresolved evidence.
        """
        if not isinstance(selector, ObservationSelector):
            raise TypeError("selector must be ObservationSelector")
        if self._source_visibility_authority is None:
            return PhysicalOpeningCandidateClosureResult(
                status=EvidenceResolutionStatus.ABSTAINED,
                page_id=None,
                candidate_universe_complete=False,
                raw_candidate_count=0,
                resolved_candidate_count=0,
                unresolved_candidate_ids=(),
                unresolved_observation_ids=(),
                reason_codes=(VISIBLE_SOURCE_AUTHORITY_REQUIRED,),
            )

        visibility = self._source_visibility_authority
        source_result = self._resolve_visible_cached(selector)
        if (
            source_result.status is not EvidenceResolutionStatus.CORROBORATED
            or source_result.observation is None
        ):
            return PhysicalOpeningCandidateClosureResult(
                status=_source_failure_status(source_result),
                page_id=None,
                candidate_universe_complete=False,
                raw_candidate_count=0,
                resolved_candidate_count=0,
                unresolved_candidate_ids=(),
                unresolved_observation_ids=(),
                reason_codes=_dedupe_reason_codes(source_result.reason_codes),
            )

        records, failures = self._visible_snapshot_records(source_result)
        if failures:
            return PhysicalOpeningCandidateClosureResult(
                status=_source_failure_status(*failures),
                page_id=str(source_result.observation.page_id),
                candidate_universe_complete=False,
                raw_candidate_count=0,
                resolved_candidate_count=0,
                unresolved_candidate_ids=(),
                unresolved_observation_ids=(),
                reason_codes=_dedupe_reason_codes(
                    (SNAPSHOT_OBSERVATION_INTEGRITY_FAILURE,),
                    *tuple(result.reason_codes for result in failures),
                ),
            )

        seed = source_result.observation
        scoped_records = tuple(
            record
            for record in records
            if record.observation_kind in {
                NATIVE_PDF_VISIBLE_SEGMENT,
                RASTER_PDF_VISIBLE_SEGMENT,
            }
            and record.document_id == seed.document_id
            and record.revision_id == seed.revision_id
            and record.source_sha256 == seed.source_sha256
            and record.snapshot_id == seed.snapshot_id
            and record.page_id == seed.page_id
            and record.viewport_id is None
            and _line_geometry(record) is not None
        )

        segments: list[LegacyPlanSegment] = []
        record_by_index: dict[int, SourceObservationRecord] = {}
        for index, record in enumerate(scoped_records):
            line = _line_geometry(record)
            assert line is not None
            segments.append(
                LegacyPlanSegment(
                    x1=line[0], y1=line[1], x2=line[2], y2=line[3],
                    drawing_index=index,
                )
            )
            record_by_index[index] = record

        walls = detect_wall_lines(segments) if segments else ()
        # Use the already parity-tested conservative broad-phase indexes,
        # rather than repeating every wall x every segment / wall pair scan.
        # The legacy detectors remain the semantic oracle and all downstream
        # candidate closure, source ownership and completeness gates apply.
        doors = detect_door_candidates_indexed(
            segments, walls, (), page_no=int(seed.page_id)
        ) if walls else ()
        windows = detect_window_candidates(
            segments, walls, (), page_no=int(seed.page_id)
        ) if walls else ()
        gaps = detect_gap_candidates_indexed(
            segments, walls, (), page_no=int(seed.page_id)
        ) if walls else ()

        def record_for(segment: LegacyPlanSegment | None) -> Optional[SourceObservationRecord]:
            if segment is None:
                return None
            return record_by_index.get(int(segment.drawing_index))

        raw_candidates: dict[str, frozenset[str]] = {}
        raw_patterns: dict[str, str] = {}

        def add_raw(pattern: str, support_records: tuple[Optional[SourceObservationRecord], ...]) -> None:
            if any(record is None for record in support_records):
                return
            ids = tuple(
                sorted({record.observation_id for record in support_records if record is not None})
            )
            if len(ids) < 2:
                return
            candidate_id = stable_contract_id(
                "physical_opening_raw_candidate",
                {
                    "document_id": seed.document_id,
                    "revision_id": seed.revision_id,
                    "source_sha256": seed.source_sha256,
                    "snapshot_id": seed.snapshot_id,
                    "page_id": seed.page_id,
                    "pattern": pattern,
                    "source_observation_ids": ids,
                },
                digest_chars=32,
            )
            raw_candidates[candidate_id] = frozenset(ids)
            raw_patterns[candidate_id] = pattern

        for gap in gaps:
            if gap.wall_segments:
                add_raw(
                    "wall_gap_candidate",
                    (record_for(gap.wall_segments[0]), record_for(gap.wall_segments[1])),
                )

        for door in doors:
            add_raw(
                "door_jamb_leaf_candidate",
                (record_for(door.wall_segment), record_for(door.jamb_segment)),
            )

        for window in windows:
            if len(window.parallel_segments) == 2:
                add_raw(
                    "window_jamb_pair_candidate",
                    (
                        record_for(window.wall_segment),
                        record_for(window.parallel_segments[0]),
                        record_for(window.parallel_segments[1]),
                    ),
                )

        proven = self._visible_candidates_for(seed, records)
        promotable, viewport_decisions, viewport_reasons = (
            self._viewport_scoped_visible_candidates_for(seed, records)
        )
        # Structural membership is not existence authority. A selected source
        # hypothesis opposed by complete annotation evidence remains unresolved
        # in closure; retain its raw support instead of silently discarding it.
        proven_supports = []
        contested: list[tuple[str, str, tuple[str, ...]]] = []
        for candidate in promotable:
            support = frozenset(candidate.source_observation_ids)
            listed = False
            for observation_id in candidate.source_observation_ids:
                existence = self.prove_existence(
                    replace(selector, observation_id=observation_id)
                )
                if (
                    existence.status is EvidenceResolutionStatus.CORROBORATED
                    and existence.existence_record is not None
                    and frozenset(existence.existence_record.source_observation_ids)
                    == support
                ):
                    proven_supports.append(support)
                    listed = True
                    break
                if (
                    existence.candidate is not None
                    and existence.candidate.candidate_id == candidate.candidate_id
                ):
                    raw_candidates[candidate.candidate_id] = support
                    raw_patterns[candidate.candidate_id] = candidate.structural_pattern
                    listed = True
            if not listed:
                contested.append((candidate.candidate_id, candidate.structural_pattern, tuple(sorted(support))))
        typed_non_plan_supports = tuple(
            frozenset(candidate.source_observation_ids)
            for candidate in proven
            if str(
                getattr(viewport_decisions.get(candidate.candidate_id), "scope", "")
                or ""
            )
            == "in_authenticated_non_plan_viewport"
        )

        unresolved_ids: list[str] = []
        unresolved_observation_ids: set[str] = set()
        resolved_count = 0
        for candidate_id, support in raw_candidates.items():
            if any(support <= proven_support for proven_support in proven_supports):
                resolved_count += 1
            elif any(support <= non_plan for non_plan in typed_non_plan_supports):
                # Authenticated non-plan viewport ownership is a typed negative
                # for floor-plan opening promotion. It disposes this covered
                # candidate path without asserting universal non-existence.
                resolved_count += 1
            else:
                unresolved_ids.append(candidate_id)
                unresolved_observation_ids.update(support)

        # A diagnostic may subsequently reauthenticate this grouping without
        # re-running a different detector. This does not make incomplete raw
        # candidates physically real, resolved or countable.
        self._native_contested_candidate_cache[self._visible_page_candidate_key(seed)] = tuple(sorted(set(contested)))
        self._native_raw_candidate_support_cache[
            self._visible_page_candidate_key(seed)
        ] = tuple(sorted(
            (candidate_id, raw_patterns[candidate_id], tuple(sorted(support)))
            for candidate_id, support in raw_candidates.items()
        ))
        complete = not unresolved_ids
        return PhysicalOpeningCandidateClosureResult(
            status=EvidenceResolutionStatus.CORROBORATED,
            page_id=str(seed.page_id),
            candidate_universe_complete=complete,
            raw_candidate_count=len(raw_candidates),
            resolved_candidate_count=resolved_count,
            unresolved_candidate_ids=tuple(sorted(unresolved_ids)),
            unresolved_observation_ids=tuple(sorted(unresolved_observation_ids)),
            reason_codes=(
                (PHYSICAL_OPENING_CANDIDATE_CLOSURE_RESOLVED,)
                if complete
                else (PHYSICAL_OPENING_CANDIDATE_CLOSURE_UNRESOLVED,)
            ),
        )

    def assess_raster_candidate_closure(
        self, selector: ObservationSelector,
    ) -> PhysicalOpeningCandidateClosureResult:
        """Audit every registered raster wall-band gap, including weak gaps.

        Complete receipt coverage is checked afresh before cached geometry is
        consumed. A gap closes only when its exact aperture and every source
        support are subsumed by an independently re-proven, viewport-owned
        physical opening. Bare gaps, rejected/ambiguous candidates, failed
        render paths and an empty detector result cannot establish completeness.
        This proves the registered candidate family, not universal nonexistence.
        """
        if not isinstance(selector, ObservationSelector):
            raise TypeError("selector must be ObservationSelector")
        visibility = self._source_visibility_authority
        producer = self._source_visibility_producer

        def blocked(status, *reasons, page_id=None):
            return PhysicalOpeningCandidateClosureResult(
                status=status, page_id=page_id, candidate_universe_complete=False,
                raw_candidate_count=0, resolved_candidate_count=0,
                unresolved_candidate_ids=(), unresolved_observation_ids=(),
                reason_codes=_dedupe_reason_codes(tuple(reasons)),
            )

        if visibility is None or producer is None:
            return blocked(EvidenceResolutionStatus.ABSTAINED,
                           VISIBLE_SOURCE_AUTHORITY_REQUIRED)
        seed_result = visibility.resolve_raster_opening_primitive(selector)
        if (seed_result.status is not EvidenceResolutionStatus.CORROBORATED
                or seed_result.observation is None):
            return blocked(_source_failure_status(seed_result), *seed_result.reason_codes)
        seed = seed_result.observation
        published = producer.published_snapshot_for_revision(selector.revision_id)
        if published is None or published.snapshot.snapshot_id != selector.snapshot_id:
            return blocked(EvidenceResolutionStatus.ABSTAINED,
                           SNAPSHOT_OBSERVATION_INTEGRITY_FAILURE, page_id=seed.page_id)
        ids = visibility.raster_opening_primitive_observation_ids_for_snapshot(
            selector.snapshot_id)
        if ids != frozenset(published.raster_opening_primitive_observation_ids):
            return blocked(EvidenceResolutionStatus.CONFLICT,
                           SNAPSHOT_OBSERVATION_INTEGRITY_FAILURE, page_id=seed.page_id)
        records = []
        for observation_id in sorted(ids):
            result = visibility.resolve_raster_opening_primitive(
                replace(selector, observation_id=observation_id))
            if (result.status is not EvidenceResolutionStatus.CORROBORATED
                    or result.observation is None):
                return blocked(_source_failure_status(result),
                               SNAPSHOT_OBSERVATION_INTEGRITY_FAILURE,
                               *result.reason_codes, page_id=seed.page_id)
            records.append(result.observation)
        # Rendering rechecks immutable source bytes and the current page parent,
        # including when candidate geometry was cached by earlier existence calls.
        try:
            producer.render_raster_opening_source_page(seed.revision_id, seed.page_id)
        except Exception:
            return blocked(EvidenceResolutionStatus.ABSTAINED,
                           SNAPSHOT_OBSERVATION_INTEGRITY_FAILURE, page_id=seed.page_id)
        raw = self._raster_framed_candidates_for(seed, tuple(records))
        scoped = self._viewport_scoped_raster_candidates_for(seed, tuple(records), raw)
        proven = []
        for candidate in scoped:
            support = frozenset(candidate.source_observation_ids)
            for observation_id in candidate.source_observation_ids:
                existence = self.prove_existence(replace(selector, observation_id=observation_id))
                if (existence.status is EvidenceResolutionStatus.CORROBORATED
                        and existence.existence_record is not None
                        and existence.candidate is not None
                        and existence.candidate.candidate_id == candidate.candidate_id
                        and frozenset(existence.existence_record.source_observation_ids) == support):
                    proven.append((support, existence.existence_record.aperture_bbox_pt))
                    break
        key = self._visible_page_candidate_key(seed)
        gaps = self._raster_gap_candidate_audit_cache.get(key)
        unresolved = []
        unresolved_support = set(self._raster_swing_ambiguous_support_cache.get(key, ()))
        resolved_count = 0
        for gap_id, support, aperture in gaps or ():
            if any(support <= owner_support and aperture == owner_aperture
                   for owner_support, owner_aperture in proven):
                resolved_count += 1
            else:
                unresolved.append(gap_id)
                unresolved_support.update(support)
        complete = bool(gaps) and not (
            unresolved or unresolved_support or key in self._raster_gap_audit_incomplete)
        return PhysicalOpeningCandidateClosureResult(
            status=EvidenceResolutionStatus.CORROBORATED, page_id=str(seed.page_id),
            candidate_universe_complete=complete, raw_candidate_count=len(gaps or ()),
            resolved_candidate_count=resolved_count,
            unresolved_candidate_ids=tuple(sorted(unresolved)),
            unresolved_observation_ids=tuple(sorted(unresolved_support)),
            reason_codes=((PHYSICAL_OPENING_CANDIDATE_CLOSURE_RESOLVED,)
                          if complete else (PHYSICAL_OPENING_CANDIDATE_CLOSURE_UNRESOLVED,)),
        )


    def audited_unresolved_source_candidate_groups(
        self,
        selector: ObservationSelector,
        *,
        family: str,
    ) -> tuple[dict[str, object], ...]:
        """Read-only exact raw candidate → source membership, NEVER authority.

        Requires fresh corroborated closure on this original PDF snapshot;
        uses its *actual* native detection groups or raster gap-audit groups.
        Each candidate gets its individual source observation set, and each
        raster gap retains the detector-owned physical aperture bounding box.
        It does not promote any hypothesis, modify IDs, prove page-universe
        completeness, assign wall hosts or publish opening counts.
        """
        if not isinstance(selector, ObservationSelector):
            raise TypeError("selector must be ObservationSelector")
        if family not in ("native", "raster"):
            raise ValueError("candidate source group family must be native or raster")
        if family == "native":
            closure = self.assess_visible_candidate_closure(selector)
            source = self._resolve_visible_cached(selector)
        else:
            closure = self.assess_raster_candidate_closure(selector)
            if self._source_visibility_authority is None:
                raise RuntimeError("candidate source group visibility unavailable")
            source = self._source_visibility_authority.resolve_raster_opening_primitive(selector)
        if (closure.status is not EvidenceResolutionStatus.CORROBORATED
                or source.status is not EvidenceResolutionStatus.CORROBORATED
                or source.observation is None):
            raise RuntimeError("candidate source group original scope unavailable")
        key = self._visible_page_candidate_key(source.observation)
        requested = frozenset(closure.unresolved_candidate_ids)
        if family == "native":
            groups = self._native_raw_candidate_support_cache.get(key)
            if groups is None:
                raise RuntimeError("native candidate source membership unavailable")
            items = tuple(
                (candidate_id, observation_ids, None, pattern)
                for candidate_id, pattern, observation_ids in groups
                if candidate_id in requested
            )
        else:
            groups = self._raster_gap_candidate_audit_cache.get(key)
            if groups is None:
                raise RuntimeError("raster gap source membership unavailable")
            items = tuple(
                (candidate_id, tuple(sorted(source_ids)), tuple(aperture), "raster_gap_candidate")
                for candidate_id, source_ids, aperture in groups
                if candidate_id in requested
            )
        # Any dropped group or duplicated physical address is an audit failure.
        # Do not mistake the remaining union for a candidate-wise proof.
        identifiers = [item[0] for item in items]
        if len(identifiers) != len(set(identifiers)) or set(identifiers) != requested:
            raise RuntimeError("raw candidate group-to-source mapping incomplete")
        union = {source_id for _, ids, _, _ in items for source_id in ids}
        if not union.issubset(set(closure.unresolved_observation_ids)):
            raise RuntimeError("raw candidate source outside authenticated closure")
        return tuple(
            dict(
                candidate_id=candidate_id,
                source_observation_ids=list(source_ids),
                aperture_bbox_pt=list(aperture) if aperture is not None else None,
                candidate_status="unresolved_source_only",
                structural_pattern=pattern,
            )
            for candidate_id, source_ids, aperture, pattern in sorted(items)
        )

    def visible_contested_candidate_groups(
        self, selector: ObservationSelector,
    ) -> tuple[dict[str, object], ...]:
        """Report only: candidates the closure lists nowhere because every support is contested.

        Retention, never authority: no existence, host, count or ID changes, and
        the closure result itself is untouched.
        """
        if not isinstance(selector, ObservationSelector):
            raise TypeError("selector must be ObservationSelector")
        closure = self.assess_visible_candidate_closure(selector)
        source = self._resolve_visible_cached(selector)
        if (closure.status is not EvidenceResolutionStatus.CORROBORATED
                or source.status is not EvidenceResolutionStatus.CORROBORATED
                or source.observation is None):
            raise RuntimeError("contested candidate original scope unavailable")
        groups = self._native_contested_candidate_cache.get(self._visible_page_candidate_key(source.observation))
        if groups is None:
            raise RuntimeError("contested candidate membership unavailable")
        return tuple(
            dict(candidate_id=candidate_id, source_observation_ids=list(observation_ids),
                 candidate_status="contested_every_support", structural_pattern=pattern)
            for candidate_id, pattern, observation_ids in groups
        )

    @staticmethod
    def _single_raw_candidate(
        observation: SourceObservationRecord,
    ) -> CandidateSemanticOpening:
        roots = tuple(sorted(observation.derivation_parent_ids))
        payload = {
            "document_id": observation.document_id,
            "revision_id": observation.revision_id,
            "source_sha256": observation.source_sha256,
            "snapshot_id": observation.snapshot_id,
            "page_id": observation.page_id,
            "viewport_id": observation.viewport_id,
            "source_observation_ids": (observation.observation_id,),
            "source_lineage_root_ids": roots,
            "structural_pattern": STRUCTURAL_OPENING_CANDIDATE,
        }
        reasons = (STRUCTURAL_OPENING_CANDIDATE, VISIBLE_SOURCE_AUTHORITY_REQUIRED)
        if observation.observation_kind in {WALL_FACE_INTERRUPTION_KIND, OPENING_JAMB_BOUNDARY_KIND} \
                and _line_geometry(observation) is None:
            reasons = _dedupe_reason_codes(reasons, (INVALID_STRUCTURAL_GEOMETRY,))
        return CandidateSemanticOpening(
            candidate_id=stable_contract_id("physical_opening_candidate", payload, digest_chars=32),
            source_observation_ids=(observation.observation_id,),
            source_lineage_root_ids=roots,
            document_id=observation.document_id,
            revision_id=observation.revision_id,
            source_sha256=observation.source_sha256,
            snapshot_id=observation.snapshot_id,
            page_id=observation.page_id,
            viewport_id=observation.viewport_id,
            structural_pattern=STRUCTURAL_OPENING_CANDIDATE,
            status=EvidenceResolutionStatus.CANDIDATE,
            reason_codes=reasons,
        )

    def visible_candidate_structures(
        self,
        selector: ObservationSelector,
    ) -> PhysicalOpeningCandidateStructureResult:
        """Return the page's discovered candidates with their member observations.

        Read-only diagnostic accessor.  It follows the same source-visibility and
        snapshot-integrity gates as ``classify_disposition`` and returns the same
        memoized page candidates that method inspects; it decides nothing and
        changes no other result.  The selector only names the page (and the
        authenticated snapshot) whose candidates are wanted.
        """

        if not isinstance(selector, ObservationSelector):
            raise TypeError("selector must be ObservationSelector")
        if self._source_visibility_authority is None:
            return PhysicalOpeningCandidateStructureResult(
                status=EvidenceResolutionStatus.ABSTAINED,
                page_id=None,
                candidates=(),
                reason_codes=(VISIBLE_SOURCE_AUTHORITY_REQUIRED,),
            )

        visibility = self._source_visibility_authority
        source_result = self._resolve_visible_cached(selector)
        if (
            source_result.status is not EvidenceResolutionStatus.CORROBORATED
            or source_result.observation is None
        ):
            return PhysicalOpeningCandidateStructureResult(
                status=_source_failure_status(source_result),
                page_id=None,
                candidates=(),
                reason_codes=_dedupe_reason_codes(source_result.reason_codes),
            )

        records, failures = self._visible_snapshot_records(source_result)
        if failures:
            return PhysicalOpeningCandidateStructureResult(
                status=_source_failure_status(*failures),
                page_id=str(source_result.observation.page_id),
                candidates=(),
                reason_codes=_dedupe_reason_codes(
                    (SNAPSHOT_OBSERVATION_INTEGRITY_FAILURE,),
                    *tuple(result.reason_codes for result in failures),
                ),
            )

        observation = source_result.observation
        return PhysicalOpeningCandidateStructureResult(
            status=EvidenceResolutionStatus.CANDIDATE,
            page_id=str(observation.page_id),
            candidates=self._visible_candidates_for(observation, records),
            reason_codes=(STRUCTURAL_OPENING_CANDIDATE,),
        )

    def _seeded_universe(self, selector: ObservationSelector, member_observation_ids: Sequence[str]):
        """(failure result or None, source result, page records, records by id, restricted records)."""

        if not isinstance(selector, ObservationSelector):
            raise TypeError("selector must be ObservationSelector")
        if isinstance(member_observation_ids, (str, bytes)):
            raise TypeError("member_observation_ids must be a sequence of observation ids")
        if self._source_visibility_authority is None:
            return (
                PhysicalOpeningCandidateStructureResult(
                    status=EvidenceResolutionStatus.ABSTAINED, page_id=None, candidates=(),
                    reason_codes=(VISIBLE_SOURCE_AUTHORITY_REQUIRED,)),
                None, (), {}, (),
            )
        source_result = self._resolve_visible_cached(selector)
        if (
            source_result.status is not EvidenceResolutionStatus.CORROBORATED
            or source_result.observation is None
        ):
            return (
                PhysicalOpeningCandidateStructureResult(
                    status=_source_failure_status(source_result), page_id=None, candidates=(),
                    reason_codes=_dedupe_reason_codes(source_result.reason_codes)),
                source_result, (), {}, (),
            )
        records, failures = self._visible_snapshot_records(source_result)
        page_id = str(source_result.observation.page_id)
        if failures:
            return (
                PhysicalOpeningCandidateStructureResult(
                    status=_source_failure_status(*failures), page_id=page_id, candidates=(),
                    reason_codes=_dedupe_reason_codes(
                        (SNAPSHOT_OBSERVATION_INTEGRITY_FAILURE,),
                        *tuple(result.reason_codes for result in failures))),
                source_result, (), {}, (),
            )
        wanted = {str(value) for value in member_observation_ids}
        by_id = {str(record.observation_id): record for record in records}
        if (
            not wanted
            or str(source_result.observation.observation_id) not in wanted
            or any(value not in by_id for value in wanted)
        ):
            return (
                PhysicalOpeningCandidateStructureResult(
                    status=EvidenceResolutionStatus.ABSTAINED, page_id=page_id, candidates=(),
                    reason_codes=(SNAPSHOT_OBSERVATION_INTEGRITY_FAILURE,)),
                source_result, records, by_id, (),
            )
        return None, source_result, records, by_id, tuple(by_id[value] for value in sorted(wanted))

    def seeded_candidate_structures(
        self,
        selector: ObservationSelector,
        member_observation_ids: Sequence[str],
    ) -> PhysicalOpeningCandidateStructureResult:
        """The structures the existing six-line enumerator finds among ONLY the named observations.

        Read-only diagnostic accessor for a structure proposed by another authority (the observations it says make
        up one whole opening). It runs the same exact predicates as page discovery on a universe restricted to
        those observations, so whether they form a jamb-bounded two-face interruption is decided by this
        authority's own rules and not by the proposer; structures that are layers of one gap (same source, the same
        jamb stations, and one verified shared host face with the structures on its opposite sides) are returned as
        ONE candidate carrying ``layered_faces_of_one_gap``, and any connected set that is not a clean stack is left
        as rivals. It is deliberately weaker than ``prove_existence``: it never returns
        CORROBORATED, issues no existence record, uses and writes none of the per-page candidate memos, and does not
        look at the evidence it was told to leave out, so the caller must account for that evidence itself (or use
        ``prove_seeded_existence``, which does). Every named observation must be a visible observation of the
        selector's authenticated snapshot and page, and the selector's own observation must be one of them;
        anything else abstains.
        """

        failure, source_result, _records, by_id, restricted = self._seeded_universe(selector, member_observation_ids)
        if failure is not None:
            return failure
        found = self._visible_structural_candidates(source_result.observation, restricted, **self._structural_detector_options())
        return PhysicalOpeningCandidateStructureResult(
            status=EvidenceResolutionStatus.CANDIDATE,
            page_id=str(source_result.observation.page_id),
            candidates=_merge_layered_structures(found, by_id),
            reason_codes=(STRUCTURAL_OPENING_CANDIDATE,),
        )

    def seeded_face_ink_inventory(
        self,
        selector: ObservationSelector,
        member_observation_ids: Sequence[str],
    ) -> SeededFaceInkInventory:
        """Every jamb-bounded structure among the named members, none dropped, with the ink on and across its faces.

        Source-owned and read-only: it applies this authority's own six-line rule to the named members and then reads
        the full visible inventory of the selector's authenticated snapshot and page for the lines the restriction
        left out. For each structure (a set-aside one, carrying an interior stub, is kept and marked) it lists every
        non-member visible line collinear with one of its faces that overlaps its gap, classified by where it starts
        and ends relative to the jamb stations (``opening_local`` against ``extends_past_one_jamb`` /
        ``extends_past_both_jambs``, i.e. shared wall face), the lines between the faces that are not on a face, and
        the members shared with another structure. It decides nothing, asserts no role and uses and writes none of
        the per-page memos."""

        failure, source_result, records, by_id, restricted = self._seeded_universe(selector, member_observation_ids)
        if failure is not None:
            return SeededFaceInkInventory(
                status=failure.status, reason_codes=tuple(failure.reason_codes), page_id=failure.page_id, structures=())
        found = self._visible_structural_candidates(source_result.observation, restricted, **self._structural_detector_options())
        used = collections.Counter(i for structure in found for i in set(structure.source_observation_ids))
        structures = []
        for structure in sorted(found, key=lambda c: c.candidate_id):
            frame = _structure_frame(structure.source_observation_ids, by_id)
            members = tuple(sorted(structure.source_observation_ids))
            shared = tuple(i for i in members if used[i] > 1)
            if frame is None:
                structures.append(SeededStructureInventory(
                    candidate_id=structure.candidate_id, status="set_aside", member_ids=members, shared_member_ids=shared,
                    direction=(0.0, 0.0), normal=(0.0, 0.0), gap_start=0.0, gap_end=0.0, face_offsets=(),
                    face_ink=(), interior_ink_ids=()))
                continue
            face_ink, interior = _face_ink_inventory(frame, frozenset(members), by_id, records)
            structures.append(SeededStructureInventory(
                candidate_id=structure.candidate_id,
                status="set_aside" if any(i.extent_class == "within_within" for i in face_ink) else "survivor",
                member_ids=members, shared_member_ids=shared, direction=frame.direction, normal=frame.normal,
                gap_start=frame.gap_start, gap_end=frame.gap_end, face_offsets=frame.face_offsets,
                face_ink=face_ink, interior_ink_ids=interior))
        return SeededFaceInkInventory(
            status=EvidenceResolutionStatus.CANDIDATE, reason_codes=(STRUCTURAL_OPENING_CANDIDATE,),
            page_id=str(source_result.observation.page_id), structures=tuple(structures))

    def prove_seeded_existence(
        self,
        selector: ObservationSelector,
        member_observation_ids: Sequence[str],
        accounted_observation_ids: Sequence[str] = (),
    ) -> PhysicalOpeningExistenceResult:
        """PROPOSAL, UNWIRED: existence of ONE opening whose members another authority named.

        Applies this authority's own rules to the named members (``seeded_candidate_structures``: the six-line
        predicates, layered faces of one gap merged) and then to everything the restricted universe left out:
        a structure with a face stub strictly inside its gap is dropped before layers are merged (the six-line
        enumerator's own negative evidence, with its own definition of a stub), and any other visible line inside
        the gap and between the outermost faces makes the proof abstain: unnamed, it is unaccounted ink, and named in
        ``accounted_observation_ids`` it is still only a caller's assertion about its role, which cannot grant it
        (``seeded_opening_ink_role_asserted_only_by_caller``); a producer-authenticated role is required and does not
        exist yet. Wall-face ink that continues into the gap (anchored at a jamb, jamb to jamb, or in several segments)
        is refused on any face of the opening, outer or shared. A structure set aside because of a face stub is a
        competing reading, not a disproved one: it is returned as a typed opposing atom
        (``opposing_evidence_atoms``, role unresolved) and the proof cannot certify a unique opening beside it.
        Viewport scope, annotation opposition and geometry identity are the ones ``prove_existence`` applies; a plain
        opening yields the identical existence record unless it has such ink, which this proof alone refuses. No memo is read or written. Nothing in the repository calls this method: wiring it to a
        consumer, and whether a caller may name members at all (the producer-owned authority is designed so that
        callers cannot inject candidate sets), is the separate authority-promotion decision."""

        if (self._source_visibility_producer is not None and (
                self._raster_source_policy_at_creation != getattr(
                    self._source_visibility_producer, "_raster_paired_outer_faces_shadow", False)
                or self._raster_double_face_negative_shadow != getattr(
                    self._source_visibility_producer, "_raster_double_face_negative_shadow", False)
                or self._raster_corner_framed_opening_shadow != getattr(
                    self._source_visibility_producer, "_raster_corner_framed_opening_shadow", False))):
            raise RuntimeError("original raster source policy changed after authority creation")
        if isinstance(accounted_observation_ids, (str, bytes)):
            raise TypeError("accounted_observation_ids must be a sequence of observation ids")

        def unresolved(source, reasons, **extra):
            return PhysicalOpeningExistenceResult(
                status=extra.pop("status", EvidenceResolutionStatus.ABSTAINED), proposition=None,
                physical_opening_existence=PHYSICAL_OPENING_EXISTENCE_UNRESOLVED,
                reason_codes=_dedupe_reason_codes(tuple(reasons)), source_observation=source,
                missing_upstream_capability=MISSING_PHYSICAL_OPENING_SEMANTIC_CAPABILITY, **extra)

        failure, source_result, records, by_id, restricted = self._seeded_universe(selector, member_observation_ids)
        if failure is not None:
            return unresolved(source_result, failure.reason_codes, status=failure.status)
        accounted = frozenset(str(value) for value in accounted_observation_ids)
        if any(value not in by_id for value in accounted):
            return unresolved(source_result, (SNAPSHOT_OBSERVATION_INTEGRITY_FAILURE,))
        observation = source_result.observation
        found = self._visible_structural_candidates(observation, restricted, **self._structural_detector_options())
        survivors = []
        rivals = []
        for structure in found:
            own_frame = _structure_frame(structure.source_observation_ids, by_id)
            own_stubs = (_seeded_ink_checks(own_frame, frozenset(structure.source_observation_ids), frozenset(), records)[0]
                         if own_frame is not None else ())
            if own_frame is not None and not own_stubs:
                survivors.append(structure)
            else:
                rivals.append((structure, own_stubs))
        rival_atoms = _seeded_rival_layer_atoms(observation, rivals)

        def refuse(reasons, **extra):
            # a set-aside structure is a plausible competing reading of the same opening: it stays in the answer
            codes = tuple(reasons) + ((SEEDED_COMPETING_LAYER_UNRESOLVED,) if rivals and survivors else ())
            return unresolved(source_result, codes, opposing_evidence_atoms=rival_atoms, **extra)

        if found and not survivors:
            return refuse((SEEDED_WALL_FACE_CONTINUES_INSIDE_GAP,))
        structures = _merge_layered_structures(tuple(survivors), by_id)
        if len(structures) > 1:
            return refuse((AMBIGUOUS_PHYSICAL_OPENING_CANDIDATES,), status=EvidenceResolutionStatus.CONFLICT)
        containing = [c for c in structures if observation.observation_id in c.source_observation_ids]
        if len(containing) != 1:
            return refuse((VISIBLE_WALL_CONTINUATION_REQUIRED,))
        candidate = containing[0]
        frame = _structure_frame(candidate.source_observation_ids, by_id)
        if frame is None:
            return refuse((INVALID_STRUCTURAL_GEOMETRY,), candidate=candidate)
        stubs, interior, continuing = _seeded_ink_checks(
            frame, frozenset(candidate.source_observation_ids), frozenset(), records)
        if stubs or continuing:
            return refuse((SEEDED_WALL_FACE_CONTINUES_INSIDE_GAP,), candidate=candidate)
        if any(i not in accounted for i in interior):
            return refuse((SEEDED_OPENING_INK_UNACCOUNTED,), candidate=candidate)
        if interior:
            # the caller's naming only says which lines it knows about; it cannot make them glazing
            return refuse((SEEDED_INK_ROLE_ASSERTED_ONLY_BY_CALLER,), candidate=candidate)
        if rivals:
            return refuse((), candidate=candidate)
        if self._source_visibility_producer is not None:
            from pb_physical_opening_viewport_scope_authority import (
                classify_opening_candidate_viewport_scopes,
            )

            scope = classify_opening_candidate_viewport_scopes(
                source_visibility_producer=self._source_visibility_producer, revision_id=observation.revision_id,
                page_id=observation.page_id, snapshot_id=observation.snapshot_id, candidates=(candidate,),
                records=records)
            decisions = dict(scope.decisions)
            if scope.status is not EvidenceResolutionStatus.CORROBORATED:
                return unresolved(source_result, tuple(scope.reason_codes), candidate=candidate)
            if tuple(scope.authenticated_viewports):
                decision = decisions.get(candidate.candidate_id)
                viewport_id = str(getattr(decision, "viewport_id", "") or "").strip()
                if (decision is None or not bool(getattr(decision, "promotable", False)) or not viewport_id
                        or (candidate.viewport_id is not None and str(candidate.viewport_id) != viewport_id)):
                    return unresolved(source_result, tuple(scope.reason_codes), candidate=candidate)
                candidate = replace(candidate, viewport_id=viewport_id)
        if (self._source_visibility_producer is not None
                and candidate.structural_pattern == JAMB_BOUNDED_TWO_FACE_INTERRUPTION):
            opposition_reason = "native_dimension_annotation_opposes_opening"
            try:
                opposing = self._source_visibility_producer.native_dimension_cap_evidence(
                    selector, opening_support_ids=candidate.source_observation_ids)
                if not opposing:
                    opposing = self._source_visibility_producer.native_unstroked_fill_evidence(
                        selector, support_observation_ids=candidate.source_observation_ids)
                    opposition_reason = "native_unstroked_fill_boundary_opposes_opening"
            except RuntimeError:
                return unresolved(source_result, ("opening_annotation_source_integrity_unproven",), candidate=candidate)
            if opposing:
                return unresolved(source_result, (opposition_reason,), candidate=candidate,
                                  opposing_evidence_atoms=opposing)
        physical_geometry = _physical_opening_geometry_identity(
            candidate, records, self._visible_records_by_observation_id(source_result, records))
        if not physical_geometry:
            return PhysicalOpeningExistenceResult(
                status=EvidenceResolutionStatus.ABSTAINED, proposition=None,
                physical_opening_existence=PHYSICAL_OPENING_EXISTENCE_UNRESOLVED,
                reason_codes=(PHYSICAL_OPENING_IDENTITY_UNRESOLVED,), source_observation=source_result,
                candidate=candidate, missing_upstream_capability=AUTHORITATIVE_PHYSICAL_OPENING_IDENTITY_UNAVAILABLE)
        record_payload = {
            "document_id": candidate.document_id, "revision_id": candidate.revision_id,
            "source_sha256": candidate.source_sha256, "page_id": candidate.page_id,
            "semantic_class": "opening", "source_geometry": physical_geometry,
        }
        structural_codes = (STRUCTURAL_OPENING_EXISTENCE_RESOLVED,) + (
            (LAYERED_FACES_OF_ONE_GAP,) if LAYERED_FACES_OF_ONE_GAP in candidate.reason_codes else ())
        existence = PhysicalOpeningExistenceRecord(
            record_id=stable_contract_id("physical_opening_existence", record_payload, digest_chars=32),
            source_observation_ids=candidate.source_observation_ids,
            source_lineage_root_ids=candidate.source_lineage_root_ids,
            document_id=candidate.document_id, revision_id=candidate.revision_id, source_sha256=candidate.source_sha256,
            snapshot_id=candidate.snapshot_id, page_id=candidate.page_id, viewport_id=candidate.viewport_id,
            semantic_class="opening", status=EvidenceResolutionStatus.CORROBORATED, proposition=PHYSICAL_OPENING_EXISTS,
            structural_pattern=candidate.structural_pattern, diagnostic_confidence=1.0, blocking_reasons=(),
            structural_reason_codes=structural_codes, producer_method=source_result.snapshot.producer_method,
            producer_version=source_result.snapshot.producer_version,
            producer_generation=source_result.snapshot.producer_generation,
        )
        return PhysicalOpeningExistenceResult(
            status=EvidenceResolutionStatus.CORROBORATED, proposition=PHYSICAL_OPENING_EXISTS,
            physical_opening_existence=PHYSICAL_OPENING_EXISTS, reason_codes=structural_codes,
            source_observation=source_result, candidate=candidate, existence_record=existence)

    def classify_disposition(
        self,
        selector: ObservationSelector,
    ) -> PhysicalOpeningDispositionResult:
        """Classify one source-visible observation under covered structural paths."""

        if not isinstance(selector, ObservationSelector):
            raise TypeError("selector must be ObservationSelector")
        if self._source_visibility_authority is None:
            return PhysicalOpeningDispositionResult(
                status=EvidenceResolutionStatus.ABSTAINED,
                disposition=PHYSICAL_OPENING_DISPOSITION_UNRESOLVED,
                reason_codes=(VISIBLE_SOURCE_AUTHORITY_REQUIRED,),
            )

        visibility = self._source_visibility_authority
        primitive_result = visibility.resolve_raster_opening_primitive(selector)
        if (
            primitive_result.status is EvidenceResolutionStatus.CORROBORATED
            and primitive_result.observation is not None
        ):
            existence = self._prove_raster_framed_existence(
                selector,
                primitive_result,
            )
            candidate_ids = (
                ()
                if existence.candidate is None
                else (existence.candidate.candidate_id,)
            )
            if (
                existence.status is EvidenceResolutionStatus.CORROBORATED
                and existence.existence_record is not None
            ):
                return PhysicalOpeningDispositionResult(
                    status=EvidenceResolutionStatus.CORROBORATED,
                    disposition=PHYSICAL_OPENING_DISPOSITION_OPENING_SUPPORT,
                    reason_codes=existence.reason_codes,
                    candidate_ids=candidate_ids,
                    existence_record=existence.existence_record,
                )
            if existence.status is EvidenceResolutionStatus.CONFLICT:
                return PhysicalOpeningDispositionResult(
                    status=EvidenceResolutionStatus.CONFLICT,
                    disposition=PHYSICAL_OPENING_DISPOSITION_CONFLICT,
                    reason_codes=existence.reason_codes,
                    candidate_ids=candidate_ids,
                )
            return PhysicalOpeningDispositionResult(
                status=(
                    EvidenceResolutionStatus.CANDIDATE
                    if existence.candidate is not None
                    else EvidenceResolutionStatus.ABSTAINED
                ),
                disposition=(
                    PHYSICAL_OPENING_DISPOSITION_CANDIDATE
                    if existence.candidate is not None
                    else PHYSICAL_OPENING_DISPOSITION_UNRESOLVED
                ),
                reason_codes=existence.reason_codes,
                candidate_ids=candidate_ids,
            )
        if VISIBILITY_RECEIPT_UNAVAILABLE not in primitive_result.reason_codes:
            status = _source_failure_status(primitive_result)
            return PhysicalOpeningDispositionResult(
                status=status,
                disposition=(
                    PHYSICAL_OPENING_DISPOSITION_CONFLICT
                    if status is EvidenceResolutionStatus.CONFLICT
                    else PHYSICAL_OPENING_DISPOSITION_UNRESOLVED
                ),
                reason_codes=_dedupe_reason_codes(primitive_result.reason_codes),
            )

        visible_cache_key = (
            str(selector.document_id),
            str(selector.revision_id),
            str(selector.source_sha256),
            str(selector.snapshot_id),
            str(selector.observation_id),
        )
        cached_disposition = self._visible_disposition_cache.get(visible_cache_key)
        if cached_disposition is not None:
            return cached_disposition

        def cache_visible(
            result: PhysicalOpeningDispositionResult,
        ) -> PhysicalOpeningDispositionResult:
            self._visible_disposition_cache[visible_cache_key] = result
            return result

        source_result = self._resolve_visible_cached(selector)
        if (
            source_result.status is not EvidenceResolutionStatus.CORROBORATED
            or source_result.observation is None
        ):
            return cache_visible(PhysicalOpeningDispositionResult(
                status=_source_failure_status(source_result),
                disposition=(
                    PHYSICAL_OPENING_DISPOSITION_CONFLICT
                    if source_result.status is EvidenceResolutionStatus.CONFLICT
                    else PHYSICAL_OPENING_DISPOSITION_UNRESOLVED
                ),
                reason_codes=_dedupe_reason_codes(source_result.reason_codes),
            ))

        records, failures = self._visible_snapshot_records(source_result)
        if failures:
            status = _source_failure_status(*failures)
            return cache_visible(PhysicalOpeningDispositionResult(
                status=status,
                disposition=(
                    PHYSICAL_OPENING_DISPOSITION_CONFLICT
                    if status is EvidenceResolutionStatus.CONFLICT
                    else PHYSICAL_OPENING_DISPOSITION_UNRESOLVED
                ),
                reason_codes=_dedupe_reason_codes(
                    (SNAPSHOT_OBSERVATION_INTEGRITY_FAILURE,),
                    *tuple(result.reason_codes for result in failures),
                ),
            ))

        observation = source_result.observation
        raw_candidates = self._visible_candidates_for(observation, records)
        candidates, viewport_decisions, viewport_reasons = (
            self._viewport_scoped_visible_candidates_for(observation, records)
        )
        raw_membership, scoped_membership = (
            self._candidate_memberships_for_returned_candidates(
                observation,
                raw_candidates,
                candidates,
            )
        )
        raw_containing = raw_membership.get(observation.observation_id, ())
        containing = scoped_membership.get(observation.observation_id, ())

        if self._source_visibility_producer is not None and raw_containing and not containing:
            raw_scopes = {
                str(getattr(viewport_decisions.get(candidate.candidate_id), "scope", "") or "")
                for candidate in raw_containing
            }
            if raw_scopes and raw_scopes <= {"in_authenticated_non_plan_viewport"}:
                return cache_visible(PhysicalOpeningDispositionResult(
                    status=EvidenceResolutionStatus.CORROBORATED,
                    disposition=PHYSICAL_OPENING_DISPOSITION_NO_CANDIDATE,
                    reason_codes=_dedupe_reason_codes(
                        (OPENING_CANDIDATE_OUTSIDE_FLOOR_PLAN_SCOPE,),
                        tuple(sorted(raw_scopes)),
                        viewport_reasons,
                    ),
                ))
            return cache_visible(PhysicalOpeningDispositionResult(
                status=EvidenceResolutionStatus.ABSTAINED,
                disposition=PHYSICAL_OPENING_DISPOSITION_UNRESOLVED,
                reason_codes=self._scope_reason_codes_for(
                    raw_containing, viewport_decisions, viewport_reasons
                ),
                candidate_ids=tuple(sorted(candidate.candidate_id for candidate in raw_containing)),
            ))

        if len(containing) > 1:
            return cache_visible(PhysicalOpeningDispositionResult(
                status=EvidenceResolutionStatus.CONFLICT,
                disposition=PHYSICAL_OPENING_DISPOSITION_CONFLICT,
                reason_codes=(AMBIGUOUS_PHYSICAL_OPENING_CANDIDATES,),
                candidate_ids=tuple(
                    sorted(candidate.candidate_id for candidate in containing)
                ),
            ))
        if len(containing) == 1:
            existence = self.prove_existence(selector)
            if (
                existence.status is EvidenceResolutionStatus.CORROBORATED
                and existence.existence_record is not None
            ):
                return cache_visible(PhysicalOpeningDispositionResult(
                    status=EvidenceResolutionStatus.CORROBORATED,
                    disposition=PHYSICAL_OPENING_DISPOSITION_OPENING_SUPPORT,
                    reason_codes=existence.reason_codes,
                    candidate_ids=(containing[0].candidate_id,),
                    existence_record=existence.existence_record,
                ))
            return cache_visible(PhysicalOpeningDispositionResult(
                status=EvidenceResolutionStatus.CANDIDATE,
                disposition=PHYSICAL_OPENING_DISPOSITION_CANDIDATE,
                reason_codes=containing[0].reason_codes,
                candidate_ids=(containing[0].candidate_id,),
            ))

        return cache_visible(PhysicalOpeningDispositionResult(
            status=EvidenceResolutionStatus.CORROBORATED,
            disposition=PHYSICAL_OPENING_DISPOSITION_NO_CANDIDATE,
            reason_codes=(VISIBLE_WALL_CONTINUATION_REQUIRED,),
        ))

    def prove_existence(self, selector: ObservationSelector) -> PhysicalOpeningExistenceResult:
        if (self._source_visibility_producer is not None and (
                self._raster_source_policy_at_creation != getattr(
                    self._source_visibility_producer, "_raster_paired_outer_faces_shadow", False)
                or self._raster_double_face_negative_shadow != getattr(
                    self._source_visibility_producer, "_raster_double_face_negative_shadow", False)
                or self._raster_corner_framed_opening_shadow != getattr(
                    self._source_visibility_producer, "_raster_corner_framed_opening_shadow", False))):
            raise RuntimeError("original raster source policy changed after authority creation")
        if not isinstance(selector, ObservationSelector):
            raise TypeError("selector must be ObservationSelector")

        if self._source_visibility_authority is None:
            source = self._source_observation_authority
            assert source is not None
            source_result = source.resolve(selector)
            if source_result.status is not EvidenceResolutionStatus.CORROBORATED or source_result.observation is None:
                return PhysicalOpeningExistenceResult(
                    status=_source_failure_status(source_result), proposition=None,
                    physical_opening_existence=PHYSICAL_OPENING_EXISTENCE_UNRESOLVED,
                    reason_codes=_dedupe_reason_codes(source_result.reason_codes),
                    source_observation=source_result,
                    missing_upstream_capability=MISSING_PHYSICAL_OPENING_SEMANTIC_CAPABILITY,
                )
            records, failures = self._raw_snapshot_records(source_result)
            if failures:
                return PhysicalOpeningExistenceResult(
                    status=_source_failure_status(*failures), proposition=None,
                    physical_opening_existence=PHYSICAL_OPENING_EXISTENCE_UNRESOLVED,
                    reason_codes=_dedupe_reason_codes(
                        (SNAPSHOT_OBSERVATION_INTEGRITY_FAILURE,),
                        *tuple(result.reason_codes for result in failures),
                    ), source_observation=source_result,
                )
            observation = source_result.observation
            candidates = self._raw_structural_candidates(observation, records)
            containing = tuple(
                candidate for candidate in candidates
                if observation.observation_id in candidate.source_observation_ids
            )
            if len(containing) > 1:
                return PhysicalOpeningExistenceResult(
                    status=EvidenceResolutionStatus.CONFLICT, proposition=None,
                    physical_opening_existence=PHYSICAL_OPENING_EXISTENCE_UNRESOLVED,
                    reason_codes=(AMBIGUOUS_PHYSICAL_OPENING_CANDIDATES,),
                    source_observation=source_result,
                )
            if observation.observation_kind in {
                WALL_FACE_INTERRUPTION_KIND, OPENING_JAMB_BOUNDARY_KIND,
                *WEAK_PHYSICAL_OPENING_CANDIDATE_KINDS,
            }:
                candidate = containing[0] if containing else self._single_raw_candidate(observation)
                return PhysicalOpeningExistenceResult(
                    status=EvidenceResolutionStatus.CANDIDATE, proposition=None,
                    physical_opening_existence=PHYSICAL_OPENING_EXISTENCE_UNRESOLVED,
                    reason_codes=candidate.reason_codes,
                    source_observation=source_result, candidate=candidate,
                    missing_upstream_capability=MISSING_PHYSICAL_OPENING_SEMANTIC_CAPABILITY,
                )
            return PhysicalOpeningExistenceResult(
                status=EvidenceResolutionStatus.ABSTAINED, proposition=None,
                physical_opening_existence=PHYSICAL_OPENING_EXISTENCE_UNRESOLVED,
                reason_codes=(AUTHORITATIVE_PHYSICAL_OPENING_SEMANTICS_UNAVAILABLE,),
                source_observation=source_result,
                missing_upstream_capability=MISSING_PHYSICAL_OPENING_SEMANTIC_CAPABILITY,
            )

        visibility = self._source_visibility_authority
        primitive_result = visibility.resolve_raster_opening_primitive(selector)
        if (
            primitive_result.status is EvidenceResolutionStatus.CORROBORATED
            and primitive_result.observation is not None
        ):
            return self._prove_raster_framed_existence(
                selector,
                primitive_result,
            )
        if VISIBILITY_RECEIPT_UNAVAILABLE not in primitive_result.reason_codes:
            return PhysicalOpeningExistenceResult(
                status=_source_failure_status(primitive_result),
                proposition=None,
                physical_opening_existence=PHYSICAL_OPENING_EXISTENCE_UNRESOLVED,
                reason_codes=_dedupe_reason_codes(primitive_result.reason_codes),
                source_observation=primitive_result,
            )

        visible_cache_key = (
            str(selector.document_id),
            str(selector.revision_id),
            str(selector.source_sha256),
            str(selector.snapshot_id),
            str(selector.observation_id),
        )
        cached_existence = self._visible_existence_cache.get(visible_cache_key)
        if cached_existence is not None:
            return cached_existence

        def cache_visible(result: PhysicalOpeningExistenceResult) -> PhysicalOpeningExistenceResult:
            self._visible_existence_cache[visible_cache_key] = result
            return result

        source_result = self._resolve_visible_cached(selector)
        if source_result.status is not EvidenceResolutionStatus.CORROBORATED or source_result.observation is None:
            return cache_visible(PhysicalOpeningExistenceResult(
                status=_source_failure_status(source_result), proposition=None,
                physical_opening_existence=PHYSICAL_OPENING_EXISTENCE_UNRESOLVED,
                reason_codes=_dedupe_reason_codes(source_result.reason_codes),
                source_observation=source_result,
                missing_upstream_capability=MISSING_PHYSICAL_OPENING_SEMANTIC_CAPABILITY,
            ))
        records, failures = self._visible_snapshot_records(source_result)
        if failures:
            return cache_visible(PhysicalOpeningExistenceResult(
                status=_source_failure_status(*failures), proposition=None,
                physical_opening_existence=PHYSICAL_OPENING_EXISTENCE_UNRESOLVED,
                reason_codes=_dedupe_reason_codes(
                    (SNAPSHOT_OBSERVATION_INTEGRITY_FAILURE,),
                    *tuple(result.reason_codes for result in failures),
                ), source_observation=source_result,
            ))
        observation = source_result.observation
        raw_candidates = self._visible_candidates_for(observation, records)
        candidates, viewport_decisions, viewport_reasons = (
            self._viewport_scoped_visible_candidates_for(observation, records)
        )
        raw_membership, scoped_membership = (
            self._candidate_memberships_for_returned_candidates(
                observation,
                raw_candidates,
                candidates,
            )
        )
        raw_containing = raw_membership.get(observation.observation_id, ())
        containing = scoped_membership.get(observation.observation_id, ())
        if self._source_visibility_producer is not None and raw_containing and not containing:
            return cache_visible(PhysicalOpeningExistenceResult(
                status=EvidenceResolutionStatus.ABSTAINED,
                proposition=None,
                physical_opening_existence=PHYSICAL_OPENING_EXISTENCE_UNRESOLVED,
                reason_codes=self._scope_reason_codes_for(
                    raw_containing, viewport_decisions, viewport_reasons
                ),
                source_observation=source_result,
                missing_upstream_capability=MISSING_PHYSICAL_OPENING_SEMANTIC_CAPABILITY,
            ))
        if len(containing) > 1:
            return cache_visible(PhysicalOpeningExistenceResult(
                status=EvidenceResolutionStatus.CONFLICT, proposition=None,
                physical_opening_existence=PHYSICAL_OPENING_EXISTENCE_UNRESOLVED,
                reason_codes=(AMBIGUOUS_PHYSICAL_OPENING_CANDIDATES,),
                source_observation=source_result,
            ))
        if len(containing) != 1 or source_result.snapshot is None:
            return cache_visible(PhysicalOpeningExistenceResult(
                status=EvidenceResolutionStatus.ABSTAINED, proposition=None,
                physical_opening_existence=PHYSICAL_OPENING_EXISTENCE_UNRESOLVED,
                reason_codes=(VISIBLE_WALL_CONTINUATION_REQUIRED,),
                source_observation=source_result,
                missing_upstream_capability=MISSING_PHYSICAL_OPENING_SEMANTIC_CAPABILITY,
            ))

        candidate = containing[0]
        if (self._source_visibility_producer is not None
                and candidate.structural_pattern == JAMB_BOUNDED_TWO_FACE_INTERRUPTION):
            opposition_reason = "native_dimension_annotation_opposes_opening"
            try:
                opposing = self._source_visibility_producer.native_dimension_cap_evidence(
                    selector, opening_support_ids=candidate.source_observation_ids)
                if not opposing:
                    opposing = self._source_visibility_producer.native_unstroked_fill_evidence(
                        selector, support_observation_ids=candidate.source_observation_ids)
                    opposition_reason = 'native_unstroked_fill_boundary_opposes_opening'
            except RuntimeError:
                return cache_visible(PhysicalOpeningExistenceResult(
                    status=EvidenceResolutionStatus.ABSTAINED, proposition=None,
                    physical_opening_existence=PHYSICAL_OPENING_EXISTENCE_UNRESOLVED,
                    reason_codes=('opening_annotation_source_integrity_unproven',),
                    source_observation=source_result, candidate=candidate))
            if opposing:
                # Retain the complete hypothesis and its exact opposing source
                # evidence. Annotation opposition is not non-existence proof
                # and does not dispose the raw universe for count authority.
                return cache_visible(PhysicalOpeningExistenceResult(
                    status=EvidenceResolutionStatus.ABSTAINED, proposition=None,
                    physical_opening_existence=PHYSICAL_OPENING_EXISTENCE_UNRESOLVED,
                    reason_codes=(opposition_reason,),
                    source_observation=source_result, candidate=candidate,
                    opposing_evidence_atoms=opposing))
        if self._source_visibility_producer is not None:
            # Owner rule: anything drawn in the owner-excluded green ink (aisle, equipment, cold-room and joinery
            # detail) is outside the work. A candidate every one of whose own support lines is that ink is such
            # detail, never a building opening; one black line among them keeps today's behaviour.
            try:
                support = tuple(sorted({str(i) for i in candidate.source_observation_ids}))
                facts = (self._source_visibility_producer.native_paint_facts(selector, observation_ids=support)
                         if selector.observation_id in support else ())
            except RuntimeError:
                return cache_visible(PhysicalOpeningExistenceResult(
                    status=EvidenceResolutionStatus.ABSTAINED, proposition=None,
                    physical_opening_existence=PHYSICAL_OPENING_EXISTENCE_UNRESOLVED,
                    reason_codes=('opening_paint_source_integrity_unproven',),
                    source_observation=source_result, candidate=candidate))
            if (facts and len(facts) == len(support)
                    and all(_owner_excluded_green_ink(fact.stroke_color) for fact in facts)):
                return cache_visible(PhysicalOpeningExistenceResult(
                    status=EvidenceResolutionStatus.ABSTAINED, proposition=None,
                    physical_opening_existence=PHYSICAL_OPENING_EXISTENCE_UNRESOLVED,
                    reason_codes=(OWNER_EXCLUDED_GREEN_INK_OPENING,),
                    source_observation=source_result, candidate=candidate))
        if candidate.structural_pattern == JAMB_BOUNDED_TWO_FACE_INTERRUPTION:
            # Production: a gap shorter than its wall, with no aperture ink and the wall's own face drawn across it,
            # is a drafting break, not an opening. The broader shadow option (MAX 7245213898) also abstains clear
            # gaps with no face ink across them; production keeps those as candidates.
            broad = self._micro_gap_opposition_shadow
            page_index = self._page_ink_index(records, observation.page_id)
            # Every line of one candidate asks the same question of the same page.
            if candidate.source_observation_ids not in page_index.findings:
                frame = _structure_frame(candidate.source_observation_ids, page_index.by_id)
                page_index.findings[candidate.source_observation_ids] = (
                    None if frame is None else _micro_gap_without_opening_ink(
                        frame, frozenset(candidate.source_observation_ids), page_index.records,
                        page_index=page_index, require_face_crossing=not broad))
            finding = page_index.findings[candidate.source_observation_ids]
            if finding is not None:
                self._micro_gap_findings[candidate.candidate_id] = finding
                # The hypothesis is retained as a candidate; nothing is deleted and no closure is invented.
                return cache_visible(PhysicalOpeningExistenceResult(
                    status=EvidenceResolutionStatus.ABSTAINED, proposition=None,
                    physical_opening_existence=PHYSICAL_OPENING_EXISTENCE_UNRESOLVED,
                    reason_codes=((MICRO_GAP_SHORTER_THAN_WALL,) if broad
                                  else (MICRO_GAP_SHORTER_THAN_WALL, MICRO_GAP_WALL_FACE_CROSSES)),
                    source_observation=source_result, candidate=candidate))
        physical_geometry = _physical_opening_geometry_identity(
            candidate,
            records,
            self._visible_records_by_observation_id(source_result, records),
        )
        if not physical_geometry:
            return cache_visible(PhysicalOpeningExistenceResult(
                status=EvidenceResolutionStatus.ABSTAINED,
                proposition=None,
                physical_opening_existence=PHYSICAL_OPENING_EXISTENCE_UNRESOLVED,
                reason_codes=(PHYSICAL_OPENING_IDENTITY_UNRESOLVED,),
                source_observation=source_result,
                candidate=candidate,
                missing_upstream_capability=AUTHORITATIVE_PHYSICAL_OPENING_IDENTITY_UNAVAILABLE,
            ))
        # Physical identity is source geometry, not evidence implementation.
        # snapshot_id, observation ids, lineage ids and producer version remain
        # on the record below as provenance and integrity evidence, but cannot
        # rename unchanged physical geometry across producer revisions.
        record_payload = {
            "document_id": candidate.document_id,
            "revision_id": candidate.revision_id,
            "source_sha256": candidate.source_sha256,
            "page_id": candidate.page_id,
            "semantic_class": "opening",
            "source_geometry": physical_geometry,
        }
        existence = PhysicalOpeningExistenceRecord(
            record_id=stable_contract_id("physical_opening_existence", record_payload, digest_chars=32),
            source_observation_ids=candidate.source_observation_ids,
            source_lineage_root_ids=candidate.source_lineage_root_ids,
            document_id=candidate.document_id,
            revision_id=candidate.revision_id,
            source_sha256=candidate.source_sha256,
            snapshot_id=candidate.snapshot_id,
            page_id=candidate.page_id,
            viewport_id=candidate.viewport_id,
            semantic_class="opening",
            status=EvidenceResolutionStatus.CORROBORATED,
            proposition=PHYSICAL_OPENING_EXISTS,
            structural_pattern=candidate.structural_pattern,
            diagnostic_confidence=1.0,
            blocking_reasons=(),
            structural_reason_codes=(STRUCTURAL_OPENING_EXISTENCE_RESOLVED,),
            producer_method=source_result.snapshot.producer_method,
            producer_version=source_result.snapshot.producer_version,
            producer_generation=source_result.snapshot.producer_generation,
        )
        return cache_visible(PhysicalOpeningExistenceResult(
            status=EvidenceResolutionStatus.CORROBORATED,
            proposition=PHYSICAL_OPENING_EXISTS,
            physical_opening_existence=PHYSICAL_OPENING_EXISTS,
            reason_codes=(STRUCTURAL_OPENING_EXISTENCE_RESOLVED,),
            source_observation=source_result,
            candidate=candidate,
            existence_record=existence,
        ))

    @staticmethod
    def _identity_scope(record: PhysicalOpeningExistenceRecord) -> tuple[str, str, str, str, str]:
        return (
            record.document_id,
            record.revision_id,
            record.source_sha256,
            record.snapshot_id,
            record.page_id,
        )

    def compare_identity(
        self,
        left_selector: ObservationSelector,
        right_selector: ObservationSelector,
    ) -> PhysicalOpeningIdentityResult:
        """Compare two selectors using independently re-proven G17 existence only.

        Two records with different ids are DISTINCT only when the source proves their apertures apart
        (``_source_member_partition``): separate extents, and, if they share lines, wall support outside both gaps.
        Apertures that overlap are a CONFLICT whether or not the records share a single observation, and extents
        that cannot be read, or shared lines that are not provably wall support between separate gaps, are
        ABSTAINED: different record ids or different source observations alone are not distinctness."""
        return self._pairwise_identity(left_selector, right_selector)[0]

    def partition_receipt(
        self,
        left_selector: ObservationSelector,
        right_selector: ObservationSelector,
    ) -> PhysicalOpeningPartitionReceipt:
        """The producer-owned, re-proven pairwise partition receipt for two selectors (see its class docstring).

        Re-proves both existence records through this authority, so a caller's ids certify nothing. The result is
        canonical in the order of the selectors. Where existence or scope is not proven the receipt says
        ``not_applicable`` and carries no record or member ids."""
        result, details = self._pairwise_identity(left_selector, right_selector)
        if details is None:
            payload = dict(
                status=result.status, partition="not_applicable", basis="", reason_codes=tuple(result.reason_codes),
                left_record_id="", right_record_id="", document_id="", revision_id="", source_sha256="",
                snapshot_id="", page_id="", left_viewport_id=None, right_viewport_id=None,
                left_source_observation_ids=(), right_source_observation_ids=(), shared_source_observation_ids=(),
                left_extent=(), right_extent=(), producer_method="", producer_version="", producer_generation=0)
        else:
            left, right = details["left_record"], details["right_record"]
            payload = dict(
                status=result.status, partition=details["partition"], basis=details["basis"],
                reason_codes=tuple(result.reason_codes),
                left_record_id=left.record_id, right_record_id=right.record_id, document_id=left.document_id,
                revision_id=left.revision_id, source_sha256=left.source_sha256, snapshot_id=left.snapshot_id,
                page_id=left.page_id, left_viewport_id=left.viewport_id, right_viewport_id=right.viewport_id,
                left_source_observation_ids=tuple(sorted(left.source_observation_ids)),
                right_source_observation_ids=tuple(sorted(right.source_observation_ids)),
                shared_source_observation_ids=tuple(sorted(
                    set(left.source_observation_ids) & set(right.source_observation_ids))),
                left_extent=tuple(details["left_extent"]), right_extent=tuple(details["right_extent"]),
                producer_method=left.producer_method, producer_version=left.producer_version,
                producer_generation=left.producer_generation)
        identity = {key: (value.value if isinstance(value, EvidenceResolutionStatus) else value)
                    for key, value in payload.items()}
        return PhysicalOpeningPartitionReceipt(
            receipt_id=stable_contract_id("physical_opening_partition_receipt", identity, digest_chars=32),
            _seal=_PARTITION_RECEIPT_SEAL, **payload)

    def verify_partition_receipt(
        self,
        receipt: object,
        left_selector: ObservationSelector,
        right_selector: ObservationSelector,
    ) -> bool:
        """True only if this authority, re-proving the two openings now, issues exactly this receipt."""
        return (isinstance(receipt, PhysicalOpeningPartitionReceipt)
                and receipt == self.partition_receipt(left_selector, right_selector))

    def _pairwise_identity(
        self,
        left_selector: ObservationSelector,
        right_selector: ObservationSelector,
    ) -> tuple[PhysicalOpeningIdentityResult, Optional[dict]]:
        """The identity verdict for two selectors and, when both existence records are proven in one scope, the facts
        it rests on (the two records in record-id order, the partition verdict, its basis and the compared extents)."""
        if not isinstance(left_selector, ObservationSelector):
            raise TypeError("left_selector must be ObservationSelector")
        if not isinstance(right_selector, ObservationSelector):
            raise TypeError("right_selector must be ObservationSelector")

        left_existence = self.prove_existence(left_selector)
        right_existence = self.prove_existence(right_selector)
        left_source = left_existence.source_observation
        right_source = right_existence.source_observation

        if (
            left_existence.status is not EvidenceResolutionStatus.CORROBORATED
            or right_existence.status is not EvidenceResolutionStatus.CORROBORATED
            or left_existence.existence_record is None
            or right_existence.existence_record is None
            or left_existence.proposition != PHYSICAL_OPENING_EXISTS
            or right_existence.proposition != PHYSICAL_OPENING_EXISTS
        ):
            status = (
                EvidenceResolutionStatus.CONFLICT
                if (
                    left_existence.status is EvidenceResolutionStatus.CONFLICT
                    or right_existence.status is EvidenceResolutionStatus.CONFLICT
                )
                else EvidenceResolutionStatus.ABSTAINED
            )
            return PhysicalOpeningIdentityResult(
                status=status,
                physical_opening_identity=PHYSICAL_OPENING_IDENTITY_UNRESOLVED,
                proven_same=False,
                reason_codes=_dedupe_reason_codes(
                    (PHYSICAL_OPENING_IDENTITY_EXISTENCE_REQUIRED,),
                    left_existence.reason_codes,
                    right_existence.reason_codes,
                ),
                left_source_observation=left_source,
                right_source_observation=right_source,
                missing_upstream_capability=MISSING_PHYSICAL_OPENING_SEMANTIC_CAPABILITY,
            ), None

        left_record = left_existence.existence_record
        right_record = right_existence.existence_record
        if self._identity_scope(left_record) != self._identity_scope(right_record):
            return PhysicalOpeningIdentityResult(
                status=EvidenceResolutionStatus.ABSTAINED,
                physical_opening_identity=PHYSICAL_OPENING_IDENTITY_UNRESOLVED,
                proven_same=False,
                reason_codes=(PHYSICAL_OPENING_IDENTITY_SCOPE_MISMATCH,),
                left_source_observation=left_source,
                right_source_observation=right_source,
                missing_upstream_capability=(
                    "independent cross-scope physical opening equivalence authority"
                ),
            ), None

        first, second = sorted((left_record, right_record), key=lambda record: record.record_id)
        if left_record.record_id == right_record.record_id:
            return PhysicalOpeningIdentityResult(
                status=EvidenceResolutionStatus.CORROBORATED,
                physical_opening_identity=left_record.record_id,
                proven_same=True,
                reason_codes=(PHYSICAL_OPENING_IDENTITY_RESOLVED,),
                left_source_observation=left_source,
                right_source_observation=right_source,
            ), dict(partition="same_record", basis="same_existence_record", left_record=first, right_record=second,
                    left_extent=(), right_extent=())

        # Different record ids (or different source observations) do not make two openings distinct: the same wall can
        # be read twice from different lines, adjacent openings share the wall support between them, and layers of
        # one gap share a face and an extent. Only the physical extents and a partition proven from the source
        # separate them.
        boxes = (first.aperture_bbox_pt, second.aperture_bbox_pt)
        by_id: dict[str, SourceObservationRecord] = {}
        if all(box is None for box in boxes):
            records, failures = self._visible_snapshot_records(left_source)
            if not failures:
                by_id = self._last_record_by_observation_id(records)
        partition, basis, left_extent, right_extent = _source_member_partition_detail(
            first.source_observation_ids, second.source_observation_ids, by_id,
            left_box=boxes[0], right_box=boxes[1])
        details = dict(partition=partition, basis=basis, left_record=first, right_record=second,
                       left_extent=left_extent, right_extent=right_extent)
        if partition in {"overlapping_extent", "unproven"}:
            overlapping = partition == "overlapping_extent"
            return PhysicalOpeningIdentityResult(
                status=EvidenceResolutionStatus.CONFLICT if overlapping else EvidenceResolutionStatus.ABSTAINED,
                physical_opening_identity=PHYSICAL_OPENING_IDENTITY_UNRESOLVED,
                proven_same=False,
                reason_codes=(
                    PHYSICAL_OPENING_IDENTITY_SHARED_MEMBERS_OVERLAPPING_EXTENT if overlapping
                    else PHYSICAL_OPENING_IDENTITY_SHARED_MEMBERS_PARTITION_UNPROVEN,),
                left_source_observation=left_source,
                right_source_observation=right_source,
                missing_upstream_capability=(
                    "source-owned physical partition of openings that share exact source members"),
            ), details

        return PhysicalOpeningIdentityResult(
            status=EvidenceResolutionStatus.CORROBORATED,
            physical_opening_identity=PHYSICAL_OPENING_IDENTITIES_DISTINCT,
            proven_same=False,
            reason_codes=(PHYSICAL_OPENING_IDENTITY_RESOLVED,),
            left_source_observation=left_source,
            right_source_observation=right_source,
        ), details


__all__ = [
    "AMBIGUOUS_PHYSICAL_OPENING_CANDIDATES",
    "AUTHORITATIVE_PHYSICAL_OPENING_IDENTITY_UNAVAILABLE",
    "AUTHORITATIVE_PHYSICAL_OPENING_SEMANTICS_UNAVAILABLE",
    "CandidateSemanticOpening",
    "INSUFFICIENT_INDEPENDENT_SOURCE_LINEAGE",
    "INVALID_STRUCTURAL_GEOMETRY",
    "JAMB_BOUNDED_TWO_FACE_INTERRUPTION",
    "LAYERED_FACES_OF_ONE_GAP",
    "SEEDED_OPENING_INK_UNACCOUNTED",
    "SEEDED_WALL_FACE_CONTINUES_INSIDE_GAP",
    "SEEDED_COMPETING_LAYER_UNRESOLVED",
    "SEEDED_INK_ROLE_ASSERTED_ONLY_BY_CALLER",
    "MISSING_PHYSICAL_OPENING_SEMANTIC_CAPABILITY",
    "OPENING_JAMB_BOUNDARY_KIND",
    "PHYSICAL_OPENING_EXISTS",
    "PHYSICAL_OPENING_CANDIDATE_CLOSURE_RESOLVED",
    "PHYSICAL_OPENING_CANDIDATE_CLOSURE_UNRESOLVED",
    "PHYSICAL_OPENING_EXISTENCE_UNRESOLVED",
    "PHYSICAL_OPENING_IDENTITIES_DISTINCT",
    "PHYSICAL_OPENING_IDENTITY_EXISTENCE_REQUIRED",
    "PHYSICAL_OPENING_IDENTITY_RESOLVED",
    "PHYSICAL_OPENING_IDENTITY_SHARED_MEMBERS_OVERLAPPING_EXTENT",
    "PHYSICAL_OPENING_IDENTITY_SHARED_MEMBERS_PARTITION_UNPROVEN",
    "PhysicalOpeningPartitionReceipt",
    "SeededFaceInk",
    "SeededFaceInkInventory",
    "SeededStructureInventory",
    "PHYSICAL_OPENING_IDENTITY_SCOPE_MISMATCH",
    "PHYSICAL_OPENING_IDENTITY_UNRESOLVED",
    "PhysicalOpeningAuthority",
    "PhysicalOpeningCandidateClosureResult",
    "PhysicalOpeningCandidateStructureResult",
    "PhysicalOpeningExistenceRecord",
    "PhysicalOpeningExistenceResult",
    "PhysicalOpeningIdentityResult",
    "SNAPSHOT_OBSERVATION_INTEGRITY_FAILURE",
    "STRUCTURAL_OPENING_CANDIDATE",
    "STRUCTURAL_OPENING_EXISTENCE_RESOLVED",
    "VISIBLE_SOURCE_AUTHORITY_REQUIRED",
    "VISIBLE_WALL_CONTINUATION_REQUIRED",
    "WALL_FACE_INTERRUPTION_KIND",
    "WEAK_PHYSICAL_OPENING_CANDIDATE_KINDS",
]
