"""Producer-owned authenticated physical-opening -> host-wall binding authority V3.

This module proves one narrow proposition only: an already source-authenticated
physical opening instance is bound to exactly one host wall band derived from the
complete sealed physical-wall-candidate scope for the same exact source/page.

Host binding consumes the producer-owned physical-wall equivalence result. A
candidate identity is only an address for one wall representation; it is never
promoted into physical-wall sameness or distinctness. Competing representations
for the same geometric host role may collapse only when upstream equivalence
proves SAME_PHYSICAL_WALL. DISTINCT_PHYSICAL_WALLS remain separate. An
AMBIGUOUS_PHYSICAL_EQUIVALENCE affecting a possible host representation blocks
the host proposition rather than being resolved by geometry, confidence,
nearest, first, or lexical choice.

It does not prove opening dimensions, physical void, deductions, wall role,
wall height, wall thickness, net wall area, FIRM/commercial publication or
JobHub data. Ordinary callers never supply walls, candidate lists, completeness
booleans, radii, confidence, raw opening spans, host ids, equivalence claims or
geometry.
"""
from __future__ import annotations

from dataclasses import dataclass
from itertools import pairwise
import math
from types import MappingProxyType
from typing import Mapping, Optional, Sequence

import numpy as np

from pb_migration_contracts import EvidenceResolutionStatus, stable_contract_id
from pb_opening_host_source_candidate_witness import source_candidate_membership_witness_id
from pb_physical_opening_authority import (
    GAP_CORROBORATED_DOOR_JAMB_LEAF,
    GAP_CORROBORATED_WINDOW_JAMB_PAIR,
    JAMB_BOUNDED_TWO_FACE_INTERRUPTION,
    RASTER_CORNER_FRAMED_OPENING_LEG,
    RASTER_DOOR_SWING_WALL_BAND_INTERRUPTION,
    RASTER_FRAMED_WALL_BAND_INTERRUPTION,
    PHYSICAL_OPENING_EXISTS,
    PHYSICAL_OPENING_IDENTITY_RESOLVED,
    PhysicalOpeningAuthority,
    PhysicalOpeningExistenceRecord,
)
from pb_physical_wall_candidate_authority import (
    BOUNDARY_EVALUATION_EVALUATED,
    ExcludedBoundaryPrimitive,
    PhysicalWallCandidateAuthority,
    PhysicalWallCandidateRecord,
    PhysicalWallCandidateScopeResult,
    PhysicalWallCandidateSelector,
    PHYSICAL_WALL_CANDIDATE_VIEWPORT_AUTHORITY_INVALID,
)
from pb_physical_wall_identity import (
    PhysicalEquivalenceClass,
    PhysicalWallEquivalenceResolution,
    resolve_physical_wall_equivalence,
)
from pb_source_coordinate_precision import near_axis, source_coordinate_tolerance
from pb_source_observation_authority import ObservationSelector, SourceObservationRecord
from pb_source_visibility_authority import (
    RASTER_OPENING_PRIMITIVE_RENDER_DPI,
    RASTER_PDF_VISIBLE_SEGMENT,
    RASTER_RENDER_DPI,
    SourceVisibilityAuthority,
)
from pb_wall_room_topology_stage_a import DEFAULT_GAP_SNAP_TOLERANCE_PT


OPENING_HOST_BINDING_SCHEMA_VERSION = "3.5.0"
OPENING_HOST_UNIVERSE_RESOLVED = "opening_host_wall_universe_resolved"
OPENING_HOST_BINDING_RESOLVED = "opening_host_binding_resolved"
OPENING_HOST_BINDING_UNAVAILABLE = "opening_host_binding_unavailable"
HOST_EQUIVALENCE_AMBIGUOUS = "ambiguous_physical_wall_equivalence_for_host"
HOST_EQUIVALENCE_UNAVAILABLE = "physical_wall_equivalence_required_for_host"
HOST_BAND_CENTER_MISMATCH = "authenticated_host_wall_band_not_centered_on_opening"
HOST_LOCAL_BOUNDARY_CLEAN_SCOPE_RESOLVED = (
    "opening_host_local_boundary_clean_scope_resolved"
)
HOST_LOCAL_BOUNDARY_SCOPE_UNAVAILABLE = (
    "opening_host_local_boundary_scope_unavailable"
)
RASTER_WHOLE_WALL_HOST_RESOLVED = "raster_whole_wall_host_resolved"
MULTIPLE_RASTER_WHOLE_WALL_HOSTS = "multiple_authenticated_raster_whole_wall_hosts"
RASTER_SPLIT_CENTERLINE_HOST_RESOLVED = "raster_split_centerline_host_resolved"
MULTIPLE_RASTER_SPLIT_CENTERLINE_HOSTS = (
    "multiple_authenticated_raster_split_centerline_hosts"
)
RASTER_SOURCE_PRIMITIVE_HOST_RESOLVED = "raster_source_primitive_host_resolved"
RASTER_SOURCE_BAND_HOST_RESOLVED = "raster_source_band_host_resolved"
RASTER_CORNER_LEG_HOST_RESOLVED = "raster_corner_leg_host_resolved"
OPENING_LOCAL_SUPPLEMENTAL_SOURCE_BAND_HOST_RESOLVED = (
    "opening_local_supplemental_source_band_host_resolved"
)
OPENING_LOCAL_SUPPLEMENTAL_SHARED_HOST_MEMBER = (
    "opening_local_supplemental_shared_host_member"
)
OPENING_LOCAL_SUPPLEMENTAL_WHOLE_CANDIDATE_ROLE_UNMAPPED = (
    "opening_local_supplemental_whole_candidate_role_unmapped"
)
MULTIPLE_RASTER_SOURCE_PRIMITIVE_HOSTS = (
    "multiple_authenticated_raster_source_primitive_hosts"
)

_UNIVERSE_PRODUCER_SEAL = object()
_UNIVERSE_AUTHORITY_SEAL = object()
_BINDING_PRODUCER_SEAL = object()
_BINDING_AUTHORITY_SEAL = object()
_COORD_TOL = 1e-6
_PARALLEL_TOL = math.sin(math.radians(5.0))
# Same physical source, two producer-owned raster renderings. This is an
# equality allowance only: at most one pixel from each render may separate the
# G17 wall-band center and the W4 whole-wall centerline.
_RASTER_WHOLE_WALL_CENTER_TOL_PT = (
    72.0 / float(RASTER_RENDER_DPI)
    + 72.0 / float(RASTER_OPENING_PRIMITIVE_RENDER_DPI)
)
Point = tuple[float, float]


@dataclass(frozen=True)
class OpeningHostWallUniverseSelector:
    document_id: str
    revision_id: str
    source_sha256: str
    snapshot_id: str
    page_id: str
    decision_scope_id: str

    def __post_init__(self) -> None:
        for name in (
            "document_id", "revision_id", "source_sha256", "snapshot_id",
            "page_id", "decision_scope_id",
        ):
            _require_nonempty(getattr(self, name), name)


@dataclass(frozen=True)
class OpeningHostWallUniverseResult:
    status: EvidenceResolutionStatus
    scope_complete: bool
    records: tuple[PhysicalWallCandidateRecord, ...]
    source_observation_ids: tuple[str, ...]
    document_id: str
    revision_id: str
    source_sha256: str
    snapshot_id: str
    page_id: str
    decision_scope_id: str
    reason_codes: tuple[str, ...]
    equivalence: Optional[PhysicalWallEquivalenceResolution] = None
    proposition: Optional[str] = None
    schema_version: str = OPENING_HOST_BINDING_SCHEMA_VERSION


@dataclass(frozen=True)
class OpeningHostBindingSelector:
    document_id: str
    revision_id: str
    source_sha256: str
    snapshot_id: str
    page_id: str
    decision_scope_id: str
    opening_identity_id: str

    def __post_init__(self) -> None:
        for name in (
            "document_id", "revision_id", "source_sha256", "snapshot_id",
            "page_id", "decision_scope_id", "opening_identity_id",
        ):
            _require_nonempty(getattr(self, name), name)


@dataclass(frozen=True)
class OpeningHostBindingRecord:
    """One opening-scoped host binding, not a global physical-wall identity."""

    record_id: str
    document_id: str
    revision_id: str
    source_sha256: str
    snapshot_id: str
    page_id: str
    decision_scope_id: str
    opening_identity_id: str
    host_wall_id: str
    member_wall_candidate_ids: tuple[str, ...]
    member_candidate_identity_ids: tuple[str, ...]
    member_equivalence_groups: tuple[tuple[str, ...], ...]
    source_observation_ids: tuple[str, ...]
    schema_version: str = OPENING_HOST_BINDING_SCHEMA_VERSION

    @property
    def source_candidate_membership_witness_id(self) -> Optional[str]:
        """Snapshot-independent W4 membership fingerprint, NOT host authority.

        This witness cannot replace host_wall_id, record_id, source receipt,
        member equivalence groups, boundary checks or a sealed quantity.
        """
        return source_candidate_membership_witness_id(
            document_id=self.document_id,
            source_sha256=self.source_sha256,
            page_id=self.page_id,
            opening_identity_id=self.opening_identity_id,
            member_candidate_identity_ids=self.member_candidate_identity_ids,
        )


@dataclass(frozen=True)
class OpeningHostBindingResult:
    status: EvidenceResolutionStatus
    reason_codes: tuple[str, ...]
    record: Optional[OpeningHostBindingRecord] = None
    schema_version: str = OPENING_HOST_BINDING_SCHEMA_VERSION

    @property
    def host_wall_id(self) -> Optional[str]:
        return self.record.host_wall_id if self.record is not None else None


NATIVE_CORNER_JAMB_HOST_CANDIDATE = "native_corner_jamb_host_candidate"
_CORNER_CROSS_MIN_PT = 1.2  # the repository's stroke-pair minimum wall thickness
_CORNER_CROSS_MAX_PT = 14.0  # the repository's painted wall bound


@dataclass(frozen=True)
class NativeCornerJambCandidate:
    """Report only: a door at the end of a wall against one cross wall. Never a host, frame or quantity."""

    status: EvidenceResolutionStatus
    reason_codes: tuple[str, ...]
    present_side: str | None = None
    face_wall_ids: tuple[str, ...] = ()
    cross_wall_ids: tuple[str, ...] = ()


@dataclass(frozen=True)
class _OpeningGeometry:
    origin: Point
    axis: Point
    normal: Point
    length: float
    thickness: float


@dataclass(frozen=True)
class _RoleCandidate:
    offset: float
    record: PhysicalWallCandidateRecord
    candidate_group: tuple[str, ...]


@dataclass(frozen=True)
class _FaceBreak:
    left: _RoleCandidate
    right: _RoleCandidate
    offset: float


@dataclass(frozen=True)
class _HostBand:
    member_ids: tuple[str, ...]
    member_candidate_identity_ids: tuple[str, ...]
    member_equivalence_groups: tuple[tuple[str, ...], ...]
    center_offset: float


@dataclass(frozen=True)
class _HostBandResolution:
    status: EvidenceResolutionStatus
    bands: tuple[_HostBand, ...]
    reason_codes: tuple[str, ...] = ()


@dataclass(frozen=True)
class _LocalHostScope:
    records: tuple[PhysicalWallCandidateRecord, ...]
    equivalence: PhysicalWallEquivalenceResolution
    source_observation_ids: tuple[str, ...]


@dataclass(frozen=True)
class _LocalBoundaryScopeInvariantIndex:
    """Immutable page-scope facts reused by every opening-local host proof."""

    records_by_id: Mapping[str, PhysicalWallCandidateRecord]
    evaluated_ids: frozenset[str]
    tainted_ids: frozenset[str]
    unsafe_ids: frozenset[str]
    unsafe_group_bridge_member_ids: frozenset[str]
    unsafe_equivalence_neighbors: Mapping[
        str,
        tuple[tuple[str, str], ...],
    ]


_BindingKey = tuple[str, str, str, str, str, str, str]


def _require_nonempty(value: object, field_name: str) -> str:
    clean = str(value or "").strip()
    if not clean:
        raise ValueError(f"{field_name} must be a non-empty string")
    return clean


def _blocked_universe(
    selector: OpeningHostWallUniverseSelector,
    *reasons: str,
    status: EvidenceResolutionStatus = EvidenceResolutionStatus.ABSTAINED,
) -> OpeningHostWallUniverseResult:
    return OpeningHostWallUniverseResult(
        status=status,
        scope_complete=False,
        records=(),
        source_observation_ids=(),
        document_id=selector.document_id,
        revision_id=selector.revision_id,
        source_sha256=selector.source_sha256,
        snapshot_id=selector.snapshot_id,
        page_id=selector.page_id,
        decision_scope_id=selector.decision_scope_id,
        reason_codes=tuple(dict.fromkeys(reasons or ("host_wall_universe_unavailable",))),
        equivalence=None,
    )


def _physical_source_scope(record: OpeningHostBindingRecord) -> tuple[str, str, str, str, str]:
    """Exact document/revision/SHA/snapshot/page universe for one host record."""
    return (
        str(record.document_id),
        str(record.revision_id),
        str(record.source_sha256),
        str(record.snapshot_id),
        str(record.page_id),
    )


def _exclusive_mixed_scope_host_results(
    results: Mapping[_BindingKey, OpeningHostBindingResult],
) -> dict[_BindingKey, OpeningHostBindingResult]:
    """Keep mixed-scope hosts only when at least one same-source member is unshared."""
    owners: dict[tuple[str, str, str, str, str, str], set[str]] = {}
    for result in results.values():
        record = result.record
        if (result.status is not EvidenceResolutionStatus.CORROBORATED
                or record is None):
            continue
        opening_id = str(record.opening_identity_id)
        scope = _physical_source_scope(record)
        for member_id in record.member_wall_candidate_ids:
            owners.setdefault((*scope, str(member_id)), set()).add(opening_id)
    exclusive: dict[_BindingKey, OpeningHostBindingResult] = {}
    for key, result in results.items():
        record = result.record
        if (result.status is not EvidenceResolutionStatus.CORROBORATED
                or record is None
                or OPENING_LOCAL_SUPPLEMENTAL_SOURCE_BAND_HOST_RESOLVED
                not in result.reason_codes
                or not record.member_wall_candidate_ids
                or any(
                    len(owners.get((*_physical_source_scope(record), str(member_id)), ())) == 1
                    for member_id in record.member_wall_candidate_ids
                )):
            exclusive[key] = result
            continue
        exclusive[key] = _blocked_binding(
            OPENING_LOCAL_SUPPLEMENTAL_SHARED_HOST_MEMBER,
        )
    return exclusive


def _blocked_binding(
    *reasons: str,
    status: EvidenceResolutionStatus = EvidenceResolutionStatus.ABSTAINED,
) -> OpeningHostBindingResult:
    return OpeningHostBindingResult(
        status=status,
        reason_codes=tuple(dict.fromkeys(reasons or (OPENING_HOST_BINDING_UNAVAILABLE,))),
        record=None,
    )


class OpeningHostWallUniverseProducer:
    """Sealed bridge from complete physical-wall candidate authority."""

    def __init__(
        self,
        physical_wall_candidate_authority: PhysicalWallCandidateAuthority,
        *,
        _seal: object = None,
    ) -> None:
        if _seal is not _UNIVERSE_PRODUCER_SEAL:
            raise TypeError(
                "OpeningHostWallUniverseProducer must be obtained from "
                "from_physical_wall_candidate_authority()"
            )
        if type(physical_wall_candidate_authority) is not PhysicalWallCandidateAuthority:
            raise TypeError("physical_wall_candidate_authority must be producer-owned")
        self._wall_authority = physical_wall_candidate_authority

    @classmethod
    def from_physical_wall_candidate_authority(
        cls,
        physical_wall_candidate_authority: PhysicalWallCandidateAuthority,
    ) -> "OpeningHostWallUniverseProducer":
        if type(physical_wall_candidate_authority) is not PhysicalWallCandidateAuthority:
            raise TypeError("physical_wall_candidate_authority must be producer-owned")
        return cls(
            physical_wall_candidate_authority,
            _seal=_UNIVERSE_PRODUCER_SEAL,
        )

    def authority(self) -> "OpeningHostWallUniverseAuthority":
        return OpeningHostWallUniverseAuthority(
            self._wall_authority,
            _seal=_UNIVERSE_AUTHORITY_SEAL,
        )


class OpeningHostWallUniverseAuthority:
    """Selector-only complete host-wall universe reader."""

    def __init__(
        self,
        physical_wall_candidate_authority: PhysicalWallCandidateAuthority,
        *,
        _seal: object = None,
    ) -> None:
        if _seal is not _UNIVERSE_AUTHORITY_SEAL:
            raise TypeError("OpeningHostWallUniverseAuthority is producer-owned")
        if type(physical_wall_candidate_authority) is not PhysicalWallCandidateAuthority:
            raise TypeError("physical_wall_candidate_authority must be producer-owned")
        self._wall_authority = physical_wall_candidate_authority

    def _resolve_physical_wall_scope(
        self,
        selector: OpeningHostWallUniverseSelector,
    ) -> PhysicalWallCandidateScopeResult:
        """Internal producer-owned wall scope; never exposed as host authority."""
        if not isinstance(selector, OpeningHostWallUniverseSelector):
            raise TypeError("selector must be OpeningHostWallUniverseSelector")
        # A viewport address includes producer-owned boundary fingerprints.
        # Copying only its decision_scope_id into a page-kind selector loses
        # that context. Reuse the exact sealed selector, without interpreting
        # any caller string as a viewport ID or supplying new geometry.
        owned = self._wall_authority.selectors_for_authenticated_viewports(
            document_id=selector.document_id,
            revision_id=selector.revision_id,
            source_sha256=selector.source_sha256,
            snapshot_id=selector.snapshot_id,
            page_id=selector.page_id,
        )
        matches = tuple(
            address for address in owned
            if address.decision_scope_id == selector.decision_scope_id
        )
        if len(matches) == 1:
            return self._wall_authority.resolve_scope(matches[0])
        if len(matches) > 1:
            return PhysicalWallCandidateScopeResult(
                status=EvidenceResolutionStatus.CONFLICT,
                scope_complete=False,
                records=(),
                source_observation_ids=(),
                document_id=selector.document_id,
                revision_id=selector.revision_id,
                source_sha256=selector.source_sha256,
                snapshot_id=selector.snapshot_id,
                page_id=selector.page_id,
                decision_scope_id=selector.decision_scope_id,
                reason_codes=(PHYSICAL_WALL_CANDIDATE_VIEWPORT_AUTHORITY_INVALID,),
            )
        return self._wall_authority.resolve_scope(
            PhysicalWallCandidateSelector(
                document_id=selector.document_id,
                revision_id=selector.revision_id,
                source_sha256=selector.source_sha256,
                snapshot_id=selector.snapshot_id,
                page_id=selector.page_id,
                decision_scope_id=selector.decision_scope_id,
            )
        )

    def resolve_scope(
        self,
        selector: OpeningHostWallUniverseSelector,
    ) -> OpeningHostWallUniverseResult:
        if not isinstance(selector, OpeningHostWallUniverseSelector):
            raise TypeError("selector must be OpeningHostWallUniverseSelector")
        wall_result = self._resolve_physical_wall_scope(selector)
        if (
            wall_result.status is not EvidenceResolutionStatus.CORROBORATED
            or wall_result.scope_complete is not True
            or not tuple(wall_result.records)
        ):
            status = (
                EvidenceResolutionStatus.CONFLICT
                if wall_result.status is EvidenceResolutionStatus.CONFLICT
                else EvidenceResolutionStatus.ABSTAINED
            )
            return _blocked_universe(
                selector,
                "physical_wall_candidate_scope_unavailable",
                *tuple(wall_result.reason_codes),
                status=status,
            )
        if wall_result.equivalence is None:
            return _blocked_universe(selector, HOST_EQUIVALENCE_UNAVAILABLE)
        return OpeningHostWallUniverseResult(
            status=EvidenceResolutionStatus.CORROBORATED,
            scope_complete=True,
            records=tuple(wall_result.records),
            source_observation_ids=tuple(wall_result.source_observation_ids),
            document_id=wall_result.document_id,
            revision_id=wall_result.revision_id,
            source_sha256=wall_result.source_sha256,
            snapshot_id=wall_result.snapshot_id,
            page_id=wall_result.page_id,
            decision_scope_id=wall_result.decision_scope_id,
            reason_codes=(OPENING_HOST_UNIVERSE_RESOLVED,),
            equivalence=wall_result.equivalence,
            proposition=OPENING_HOST_UNIVERSE_RESOLVED,
        )


class OpeningHostBindingProducer:
    """Trusted writer that re-proves opening identity and unique host geometry."""

    def __init__(
        self,
        physical_opening_authority: PhysicalOpeningAuthority,
        host_wall_universe_authority: OpeningHostWallUniverseAuthority,
        *,
        supplemental_wall_candidate_authority: Optional[
            PhysicalWallCandidateAuthority
        ] = None,
        source_fragment_roles_shadow: bool = False,
        reconcile_all_source_scopes_shadow: bool = False,
        flank_snap_end_tolerance_shadow: bool = False,
        flank_source_straight_shadow: bool = False,
        native_corner_jamb_shadow: bool = False,
        _seal: object = None,
    ) -> None:
        if _seal is not _BINDING_PRODUCER_SEAL:
            raise TypeError("OpeningHostBindingProducer must be obtained from from_authorities()")
        if type(physical_opening_authority) is not PhysicalOpeningAuthority:
            raise TypeError("physical_opening_authority must be producer-owned")
        if type(physical_opening_authority.source_visibility_authority()) is not SourceVisibilityAuthority:
            raise TypeError(
                "physical_opening_authority must be backed by producer-owned SourceVisibilityAuthority"
            )
        if type(host_wall_universe_authority) is not OpeningHostWallUniverseAuthority:
            raise TypeError("host_wall_universe_authority must be producer-owned")
        if (
            supplemental_wall_candidate_authority is not None
            and type(supplemental_wall_candidate_authority)
            is not PhysicalWallCandidateAuthority
        ):
            raise TypeError(
                "supplemental_wall_candidate_authority must be producer-owned"
            )
        self._opening = physical_opening_authority
        if type(source_fragment_roles_shadow) is not bool:
            raise TypeError("source fragment roles shadow must be an explicit boolean")
        self._source_fragment_roles_shadow = source_fragment_roles_shadow
        if type(reconcile_all_source_scopes_shadow) is not bool:
            raise TypeError("source scope reconciliation shadow must be an explicit boolean")
        self._reconcile_all_source_scopes_shadow = (
            reconcile_all_source_scopes_shadow or source_fragment_roles_shadow)
        if type(flank_snap_end_tolerance_shadow) is not bool:
            raise TypeError("flank snap end tolerance shadow must be an explicit boolean")
        self._flank_snap_end_tolerance_shadow = flank_snap_end_tolerance_shadow
        if type(flank_source_straight_shadow) is not bool:
            raise TypeError("flank source straight shadow must be an explicit boolean")
        self._flank_source_straight_shadow = flank_source_straight_shadow
        if type(native_corner_jamb_shadow) is not bool:
            raise TypeError("native corner jamb shadow must be an explicit boolean")
        # Report only: corner candidates are recorded beside the unchanged binding results.
        self._native_corner_jamb_shadow = native_corner_jamb_shadow
        self._corner_jamb_candidates: dict[str, NativeCornerJambCandidate] = {}
        self._universe = host_wall_universe_authority
        self._supplemental_wall_authority = supplemental_wall_candidate_authority
        self._results: dict[_BindingKey, OpeningHostBindingResult] = {}
        # Only selectors accepted by this producer's physical/host reproof may
        # establish that shared wall members belong to distinct apertures.
        self._opening_selectors: dict[_BindingKey, ObservationSelector] = {}
        self._local_boundary_scope_indexes: dict[
            tuple[str, str, str, str, str, str],
            _LocalBoundaryScopeInvariantIndex,
        ] = {}

    @classmethod
    def from_authorities(
        cls,
        *,
        physical_opening_authority: PhysicalOpeningAuthority,
        host_wall_universe_authority: OpeningHostWallUniverseAuthority,
        supplemental_wall_candidate_authority: Optional[
            PhysicalWallCandidateAuthority
        ] = None,
        source_fragment_roles_shadow: bool = False,
        reconcile_all_source_scopes_shadow: bool = False,
        flank_snap_end_tolerance_shadow: bool = False,
        flank_source_straight_shadow: bool = False,
        native_corner_jamb_shadow: bool = False,
    ) -> "OpeningHostBindingProducer":
        return cls(
            physical_opening_authority,
            host_wall_universe_authority,
            supplemental_wall_candidate_authority=(
                supplemental_wall_candidate_authority
            ),
            source_fragment_roles_shadow=source_fragment_roles_shadow,
            reconcile_all_source_scopes_shadow=reconcile_all_source_scopes_shadow,
            flank_snap_end_tolerance_shadow=flank_snap_end_tolerance_shadow,
            flank_source_straight_shadow=flank_source_straight_shadow,
            native_corner_jamb_shadow=native_corner_jamb_shadow,
            _seal=_BINDING_PRODUCER_SEAL,
        )

    def publish(
        self,
        *,
        opening_left_selector: ObservationSelector,
        opening_right_selector: ObservationSelector,
        host_universe_selector: OpeningHostWallUniverseSelector,
    ) -> OpeningHostBindingResult:
        if not isinstance(opening_left_selector, ObservationSelector):
            raise TypeError("opening_left_selector must be ObservationSelector")
        if not isinstance(opening_right_selector, ObservationSelector):
            raise TypeError("opening_right_selector must be ObservationSelector")
        if not isinstance(host_universe_selector, OpeningHostWallUniverseSelector):
            raise TypeError("host_universe_selector must be OpeningHostWallUniverseSelector")

        left = self._opening.prove_existence(opening_left_selector)
        right = self._opening.prove_existence(opening_right_selector)
        identity = self._opening.compare_identity(
            opening_left_selector,
            opening_right_selector,
        )
        if (
            left.status is not EvidenceResolutionStatus.CORROBORATED
            or right.status is not EvidenceResolutionStatus.CORROBORATED
            or left.proposition != PHYSICAL_OPENING_EXISTS
            or right.proposition != PHYSICAL_OPENING_EXISTS
            or left.existence_record is None
            or right.existence_record is None
            or identity.status is not EvidenceResolutionStatus.CORROBORATED
            or identity.proven_same is not True
            or PHYSICAL_OPENING_IDENTITY_RESOLVED not in identity.reason_codes
            or left.existence_record.record_id != right.existence_record.record_id
        ):
            return _blocked_binding("authenticated_physical_opening_identity_required")

        opening = left.existence_record
        if not _selector_matches_opening(host_universe_selector, opening):
            return _blocked_binding("opening_host_scope_mismatch")

        # The identity and host selector now match the SAME original root.
        # A later blocked W4 reproof must invalidate any prior positive on
        # this exact physical opening; never evict a foreign-source entry.
        key = _binding_key(
            opening.document_id, opening.revision_id,
            opening.source_sha256, opening.snapshot_id, opening.page_id,
            host_universe_selector.decision_scope_id, opening.record_id,
        )

        def _blocked_original_host_reproof(
            *reasons: str,
            status: EvidenceResolutionStatus = EvidenceResolutionStatus.ABSTAINED,
        ) -> OpeningHostBindingResult:
            self._results.pop(key, None)
            self._opening_selectors.pop(key, None)
            return _blocked_binding(*reasons, status=status)

        universe = self._universe.resolve_scope(host_universe_selector)
        host_records: tuple[PhysicalWallCandidateRecord, ...]
        host_equivalence: PhysicalWallEquivalenceResolution
        host_source_observation_ids: tuple[str, ...]
        binding_resolution_reasons: tuple[str, ...] = ()
        geometry: Optional[_OpeningGeometry] = None

        if (
            universe.status is EvidenceResolutionStatus.CORROBORATED
            and universe.scope_complete is True
            and universe.equivalence is not None
        ):
            host_records = tuple(universe.records)
            host_equivalence = universe.equivalence
            host_source_observation_ids = tuple(universe.source_observation_ids)
            scope_wall_records = host_records
            scope_source_observation_ids = host_source_observation_ids
        else:
            geometry = _opening_geometry(self._opening, opening)
            if geometry is None:
                status = (
                    EvidenceResolutionStatus.CONFLICT
                    if universe.status is EvidenceResolutionStatus.CONFLICT
                    else EvidenceResolutionStatus.ABSTAINED
                )
                return _blocked_original_host_reproof(
                    "complete_authenticated_host_wall_universe_required",
                    *universe.reason_codes,
                    "authenticated_opening_geometry_unavailable",
                    status=status,
                )
            wall_result = self._universe._resolve_physical_wall_scope(
                host_universe_selector
            )
            scope_key = (
                str(host_universe_selector.document_id),
                str(host_universe_selector.revision_id),
                str(host_universe_selector.source_sha256),
                str(host_universe_selector.snapshot_id),
                str(host_universe_selector.page_id),
                str(host_universe_selector.decision_scope_id),
            )
            index_cache = getattr(
                self,
                "_local_boundary_scope_indexes",
                None,
            )
            if index_cache is None:
                index_cache = {}
                self._local_boundary_scope_indexes = index_cache
            invariant_index = index_cache.get(scope_key)
            if invariant_index is None:
                invariant_index = _build_local_boundary_scope_invariant_index(
                    wall_result
                )
                if invariant_index is not None:
                    index_cache[scope_key] = invariant_index

            local_scope, local_reasons = _local_boundary_clean_host_scope(
                wall_result,
                geometry,
                include_spanning_raster_candidates=(
                    opening.structural_pattern in RASTER_WALL_BAND_HOST_PATTERNS
                    or opening.structural_pattern == JAMB_BOUNDED_TWO_FACE_INTERRUPTION
                ),
                include_two_face_flank_candidates=(
                    opening.structural_pattern == JAMB_BOUNDED_TWO_FACE_INTERRUPTION
                ),
                invariant_index=invariant_index,
            )
            if local_scope is None:
                status = (
                    EvidenceResolutionStatus.CONFLICT
                    if (
                        universe.status is EvidenceResolutionStatus.CONFLICT
                        or wall_result.status is EvidenceResolutionStatus.CONFLICT
                    )
                    else EvidenceResolutionStatus.ABSTAINED
                )
                return _blocked_original_host_reproof(
                    "complete_authenticated_host_wall_universe_required",
                    *universe.reason_codes,
                    *local_reasons,
                    status=status,
                )
            host_records = local_scope.records
            host_equivalence = local_scope.equivalence
            host_source_observation_ids = local_scope.source_observation_ids
            scope_wall_records = wall_result.records
            scope_source_observation_ids = wall_result.source_observation_ids
            binding_resolution_reasons = local_reasons

        lineage_resolution = _resolve_generic_gap_lineage_host(
            self._opening,
            opening,
            host_records,
            host_equivalence,
        )
        if lineage_resolution is None:
            two_face_lineage_resolution = _resolve_two_face_lineage_host(
                self._opening,
                opening,
                host_records,
                host_equivalence,
            )
            if (
                two_face_lineage_resolution is not None
                and two_face_lineage_resolution.status is EvidenceResolutionStatus.ABSTAINED
                and HOST_TWO_FACE_LINEAGE_UNMAPPED in two_face_lineage_resolution.reason_codes
                and opening.structural_pattern == JAMB_BOUNDED_TWO_FACE_INTERRUPTION
                and host_source_observation_ids
            ):
                if geometry is None:
                    geometry = _opening_geometry(self._opening, opening)
                two_face_lineage_resolution = _resolve_two_face_lineage_host(
                    self._opening,
                    opening,
                    host_records,
                    host_equivalence,
                    geometry=geometry,
                    source_observation_ids=host_source_observation_ids,
                    corner_wall_records=scope_wall_records,
                    corner_source_observation_ids=scope_source_observation_ids,
                )
            # Positive source-lineage authority supersedes the weaker geometry
            # path, and a genuine ownership conflict remains fail-closed.
            # Mere lineage unavailability/unmapped state is an ABSTAIN, not a
            # veto over an already-valid legacy host proof.
            if (
                two_face_lineage_resolution is not None
                and two_face_lineage_resolution.status
                is not EvidenceResolutionStatus.ABSTAINED
            ):
                lineage_resolution = two_face_lineage_resolution
        if lineage_resolution is not None:
            band_resolution = lineage_resolution
        else:
            if geometry is None:
                geometry = _opening_geometry(self._opening, opening)
            if geometry is None:
                return _blocked_original_host_reproof("authenticated_opening_geometry_unavailable")
            band_resolution = _resolve_host_bands(
                host_records,
                geometry,
                host_equivalence,
            )
            if (
                (
                    opening.structural_pattern in RASTER_WALL_BAND_HOST_PATTERNS
                    or opening.structural_pattern == JAMB_BOUNDED_TWO_FACE_INTERRUPTION
                )
                and band_resolution.status is EvidenceResolutionStatus.CORROBORATED
                and not band_resolution.bands
            ):
                band_resolution = _resolve_raster_whole_wall_host(
                    host_records,
                    geometry,
                    host_equivalence,
                )
                if (
                    band_resolution.status is EvidenceResolutionStatus.CORROBORATED
                    and not band_resolution.bands
                ):
                    band_resolution = _resolve_raster_split_centerline_host(
                        host_records,
                        geometry,
                        host_equivalence,
                    )
                    if (
                        band_resolution.status
                        is EvidenceResolutionStatus.CORROBORATED
                        and not band_resolution.bands
                    ):
                        band_resolution = _resolve_raster_source_primitive_host(
                            self._opening,
                            opening,
                            host_records,
                            geometry,
                            host_equivalence,
                            host_source_observation_ids,
                        )
                        if (
                            universe.scope_complete is True
                            and band_resolution.status is EvidenceResolutionStatus.CORROBORATED
                            and not band_resolution.bands
                        ):
                            band_resolution = _resolve_raster_source_band_host(
                                self._opening, opening, host_records, geometry,
                                host_equivalence, host_source_observation_ids,
                            )
                            if (
                                band_resolution.status
                                is EvidenceResolutionStatus.CORROBORATED
                                and not band_resolution.bands
                                and self._supplemental_wall_authority is not None
                            ):
                                supplemental = self._supplemental_wall_authority.resolve_scope(
                                    PhysicalWallCandidateSelector(
                                        document_id=opening.document_id,
                                        revision_id=opening.revision_id,
                                        source_sha256=opening.source_sha256,
                                        snapshot_id=opening.snapshot_id,
                                        page_id=opening.page_id,
                                        decision_scope_id=(
                                            host_universe_selector.decision_scope_id
                                        ),
                                    )
                                )
                                if (
                                    supplemental.status
                                    is EvidenceResolutionStatus.CORROBORATED
                                    and supplemental.scope_complete is False
                                    and supplemental.records
                                    and supplemental.equivalence is not None
                                ):
                                    supplemental_resolution = (
                                        _resolve_raster_source_band_host(
                                            self._opening,
                                            opening,
                                            tuple(supplemental.records),
                                            geometry,
                                            supplemental.equivalence,
                                            tuple(
                                                supplemental.source_observation_ids
                                            ),
                                        )
                                    )
                                    if (
                                        supplemental_resolution.status
                                        is EvidenceResolutionStatus.CORROBORATED
                                        and (not supplemental_resolution.bands
                                             or self._reconcile_all_source_scopes_shadow)
                                    ):
                                        # The canonical wall universe may already
                                        # own one real G17 flank. The opening-local
                                        # source may own only the missing opposite
                                        # flank. Re-evaluate BOTH original W4
                                        # authorities with exact source ancestry;
                                        # their joint wall population is NOT a
                                        # complete page-wide W4 or frame scope.
                                        supplemental_resolution = (
                                            _resolve_opening_local_mixed_scope_source_band(
                                                self._opening, opening, geometry,
                                                host_records,
                                                tuple(supplemental.records),
                                                host_source_observation_ids,
                                                tuple(supplemental.source_observation_ids),
                                                **({"source_fragment_roles_shadow": True}
                                                   if self._source_fragment_roles_shadow else {}),
                                                **({"flank_snap_end_tolerance_shadow": True}
                                                   if self._flank_snap_end_tolerance_shadow else {}),
                                                **({"flank_source_straight_shadow": True}
                                                   if self._flank_source_straight_shadow else {}),
                                            )
                                        )
                                    if (
                                        supplemental_resolution.status
                                        is EvidenceResolutionStatus.CONFLICT
                                    ):
                                        band_resolution = supplemental_resolution
                                    elif (
                                        supplemental_resolution.status
                                        is EvidenceResolutionStatus.CORROBORATED
                                        and supplemental_resolution.bands
                                    ):
                                        band_resolution = _HostBandResolution(
                                            EvidenceResolutionStatus.CORROBORATED,
                                            supplemental_resolution.bands,
                                            (
                                                OPENING_LOCAL_SUPPLEMENTAL_SOURCE_BAND_HOST_RESOLVED,
                                                *supplemental_resolution.reason_codes,
                                            ),
                                        )
                                        host_source_observation_ids = tuple(sorted(
                                            set(host_source_observation_ids)
                                            | set(supplemental.source_observation_ids)
                                        ))
                                        binding_resolution_reasons = (
                                            *binding_resolution_reasons,
                                            OPENING_LOCAL_SUPPLEMENTAL_SOURCE_BAND_HOST_RESOLVED,
                                        )
        if (
            opening.structural_pattern == RASTER_CORNER_FRAMED_OPENING_LEG
            and band_resolution.status is EvidenceResolutionStatus.CORROBORATED
            and not band_resolution.bands
        ):
            if geometry is None:
                geometry = _opening_geometry(self._opening, opening)
            if geometry is not None:
                band_resolution = _resolve_raster_corner_leg_host(
                    self._opening,
                    opening,
                    host_records,
                    geometry,
                    host_equivalence,
                    host_source_observation_ids,
                )
        if band_resolution.status is not EvidenceResolutionStatus.CORROBORATED:
            return _blocked_original_host_reproof(
                *band_resolution.reason_codes,
                status=band_resolution.status,
            )
        bands = band_resolution.bands
        if not bands:
            if self._native_corner_jamb_shadow and opening.structural_pattern not in RASTER_WALL_BAND_HOST_PATTERNS:
                corner_geometry = geometry if geometry is not None else _opening_geometry(self._opening, opening)
                if corner_geometry is not None:
                    self._corner_jamb_candidates[str(opening.record_id)] = resolve_native_corner_jamb_host_candidate(
                        host_records, corner_geometry, host_equivalence)
            return _blocked_original_host_reproof("no_authenticated_host_wall_band", *band_resolution.reason_codes)
        if len(bands) != 1:
            return _blocked_original_host_reproof(
                "multiple_authenticated_host_wall_bands",
                status=EvidenceResolutionStatus.CONFLICT,
            )

        band = bands[0]
        # This identifier is scoped to this exact opening/host proof. It is not
        # a standalone physical-wall identity and never substitutes for the
        # upstream SAME/DISTINCT/AMBIGUOUS equivalence proposition.
        host_wall_id = stable_contract_id(
            "opening_host_binding_group",
            {
                "document_id": opening.document_id,
                "revision_id": opening.revision_id,
                "source_sha256": opening.source_sha256,
                "snapshot_id": opening.snapshot_id,
                "page_id": opening.page_id,
                "opening_identity_id": opening.record_id,
                "member_wall_candidate_ids": band.member_ids,
                "member_candidate_identity_ids": band.member_candidate_identity_ids,
                "member_equivalence_groups": band.member_equivalence_groups,
            },
            digest_chars=32,
        )
        payload = {
            "document_id": opening.document_id,
            "revision_id": opening.revision_id,
            "source_sha256": opening.source_sha256,
            "snapshot_id": opening.snapshot_id,
            "page_id": opening.page_id,
            "decision_scope_id": host_universe_selector.decision_scope_id,
            "opening_identity_id": opening.record_id,
            "host_wall_id": host_wall_id,
            "member_wall_candidate_ids": band.member_ids,
            "member_candidate_identity_ids": band.member_candidate_identity_ids,
            "member_equivalence_groups": band.member_equivalence_groups,
            "source_observation_ids": host_source_observation_ids,
        }
        record = OpeningHostBindingRecord(
            record_id=stable_contract_id("opening_host_binding_v3", payload, digest_chars=32),
            document_id=opening.document_id,
            revision_id=opening.revision_id,
            source_sha256=opening.source_sha256,
            snapshot_id=opening.snapshot_id,
            page_id=opening.page_id,
            decision_scope_id=host_universe_selector.decision_scope_id,
            opening_identity_id=opening.record_id,
            host_wall_id=host_wall_id,
            member_wall_candidate_ids=band.member_ids,
            member_candidate_identity_ids=band.member_candidate_identity_ids,
            member_equivalence_groups=band.member_equivalence_groups,
            source_observation_ids=tuple(host_source_observation_ids),
        )
        result = OpeningHostBindingResult(
            status=EvidenceResolutionStatus.CORROBORATED,
            reason_codes=(
                OPENING_HOST_BINDING_RESOLVED,
                *binding_resolution_reasons,
                *band_resolution.reason_codes,
            ),
            record=record,
        )
        existing = self._results.get(key)
        if existing is not None and existing != result:
            # Reproof returned a contradictory original positive for this
            # exact immutable source/opening selector. A newly issued
            # authority must not retain the earlier host as CORROBORATED.
            self._results.pop(key, None)
            self._opening_selectors.pop(key, None)
            raise RuntimeError("opening host-binding producer equivocation")
        self._results[key] = result
        self._opening_selectors[key] = opening_left_selector
        return result

    def corner_jamb_candidates(self) -> Mapping[str, NativeCornerJambCandidate]:
        """Report-only corner candidates by opening id (empty unless native_corner_jamb_shadow)."""
        return MappingProxyType(dict(self._corner_jamb_candidates))

    def _shared_piers_source_partitioned(self, record, results) -> bool:
        """Reprove every shared-member peer through the physical source owner.

        A middle aperture can legitimately share both solid piers. Neither
        member counts nor different physical IDs prove that; source-owned
        aperture partitions must agree for every peer in the original census.
        """
        from pb_physical_opening_authority import PhysicalOpeningPartitionReceipt

        members = set(record.member_wall_candidate_ids)
        if len(members) != 2 or len(record.member_wall_candidate_ids) != 2:
            return False
        peers = tuple(
            result.record for result in results.values()
            if result.status is EvidenceResolutionStatus.CORROBORATED
            and result.record is not None
            and result.record.opening_identity_id != record.opening_identity_id
            and _physical_source_scope(result.record) == _physical_source_scope(record)
            and not members.isdisjoint(result.record.member_wall_candidate_ids)
        )
        if not peers or members != {
            member for peer in peers for member in peer.member_wall_candidate_ids
            if member in members
        }:
            return False

        def reprove(binding):
            key = _binding_key(
                binding.document_id, binding.revision_id, binding.source_sha256,
                binding.snapshot_id, binding.page_id, binding.decision_scope_id,
                binding.opening_identity_id,
            )
            selector = self._opening_selectors.get(key)
            if selector is None:
                return None
            proof = self._opening.prove_existence(selector)
            opening = proof.existence_record
            if (proof.status is not EvidenceResolutionStatus.CORROBORATED
                    or proof.proposition != PHYSICAL_OPENING_EXISTS
                    or opening is None
                    or opening.record_id != binding.opening_identity_id
                    or any(getattr(opening, field) != getattr(binding, field)
                           for field in ("document_id", "revision_id", "source_sha256",
                                         "snapshot_id", "page_id"))):
                return None
            return selector, opening

        try:
            selected = reprove(record)
            if selected is None:
                return False
            left, opening = selected
            for peer in peers:
                other = reprove(peer)
                if other is None:
                    return False
                right, other_opening = other
                receipt = self._opening.partition_receipt(left, right)
                if (type(receipt) is not PhysicalOpeningPartitionReceipt
                        or not receipt.is_physically_distinct
                        or receipt.grants_quantity or receipt.grants_firm_authority
                        or {receipt.left_record_id, receipt.right_record_id}
                        != {opening.record_id, other_opening.record_id}
                        or any(getattr(receipt, field) != getattr(record, field)
                               for field in ("document_id", "revision_id", "source_sha256",
                                             "snapshot_id", "page_id"))
                        or self._opening.verify_partition_receipt(receipt, left, right) is not True):
                    return False
            return True
        except Exception:
            # A source-reader failure never releases the shared-member veto.
            return False

    def drop_borrowed_mixed_scope_hosts(self) -> None:
        """Demote borrowed mixed-scope hosts, retaining source-proven partitions.

        Default policy keeps the conservative shared-member veto. The existing
        source-fragment opt-in may reprove distinct apertures sharing solid
        piers; it cannot grant a host from caller verdicts or missing source.
        """
        previous = self._results
        exclusive = _exclusive_mixed_scope_host_results(previous)
        if self._source_fragment_roles_shadow:
            for key, result in previous.items():
                if (result.record is not None and exclusive[key].record is None
                        and self._shared_piers_source_partitioned(result.record, previous)):
                    exclusive[key] = result
        self._results = exclusive

    def withhold_published_hosts(self, reasons_by_opening: Mapping[str, Sequence[str]]) -> None:
        """Opt-in demotion only: a published host for a named opening becomes ABSTAINED with those reasons.

        Nothing can be granted, replaced or re-bound here; openings without a published host record are untouched.
        """
        self.drop_borrowed_mixed_scope_hosts()
        self._results = {
            key: (_blocked_binding(*reasons_by_opening[key[-1]])
                  if result.record is not None and key[-1] in reasons_by_opening else result)
            for key, result in self._results.items()
        }

    def published_results(self) -> Mapping[_BindingKey, OpeningHostBindingResult]:
        return MappingProxyType(dict(self._results))

    def authority(self) -> "OpeningHostBindingAuthority":
        self.drop_borrowed_mixed_scope_hosts()
        return OpeningHostBindingAuthority(
            MappingProxyType(dict(self._results)),
            _seal=_BINDING_AUTHORITY_SEAL,
        )


class OpeningHostBindingAuthority:
    """Sealed selector-only positive binding lookup."""

    def __init__(
        self,
        results: Mapping[_BindingKey, OpeningHostBindingResult],
        *,
        _seal: object = None,
    ) -> None:
        if _seal is not _BINDING_AUTHORITY_SEAL:
            raise TypeError("OpeningHostBindingAuthority is producer-owned")
        self._results = MappingProxyType(dict(results))

    def resolve(self, selector: OpeningHostBindingSelector) -> OpeningHostBindingResult:
        if not isinstance(selector, OpeningHostBindingSelector):
            raise TypeError("selector must be OpeningHostBindingSelector")
        result = self._results.get(
            _binding_key(
                selector.document_id,
                selector.revision_id,
                selector.source_sha256,
                selector.snapshot_id,
                selector.page_id,
                selector.decision_scope_id,
                selector.opening_identity_id,
            )
        )
        return result if result is not None else _blocked_binding("host_binding_record_unavailable")


def _binding_key(
    document_id: str,
    revision_id: str,
    source_sha256: str,
    snapshot_id: str,
    page_id: str,
    decision_scope_id: str,
    opening_identity_id: str,
) -> _BindingKey:
    return (
        str(document_id), str(revision_id), str(source_sha256), str(snapshot_id),
        str(page_id), str(decision_scope_id), str(opening_identity_id),
    )


def _selector_matches_opening(
    selector: OpeningHostWallUniverseSelector,
    opening: PhysicalOpeningExistenceRecord,
) -> bool:
    return (
        selector.document_id == opening.document_id
        and selector.revision_id == opening.revision_id
        and selector.source_sha256 == opening.source_sha256
        and selector.snapshot_id == opening.snapshot_id
        and selector.page_id == opening.page_id
    )


def _line(record: SourceObservationRecord) -> Optional[tuple[float, float, float, float]]:
    if len(record.geometry) != 4:
        return None
    try:
        values = tuple(float(value) for value in record.geometry)
    except (TypeError, ValueError):
        return None
    if not all(math.isfinite(value) for value in values):
        return None
    if math.hypot(values[2] - values[0], values[3] - values[1]) <= _COORD_TOL:
        return None
    return values  # type: ignore[return-value]


def _canonical_unit(line: Sequence[float]) -> Optional[Point]:
    dx, dy = float(line[2]) - float(line[0]), float(line[3]) - float(line[1])
    length = math.hypot(dx, dy)
    if length <= _COORD_TOL:
        return None
    ux, uy = dx / length, dy / length
    if ux < -_COORD_TOL or (abs(ux) <= _COORD_TOL and uy < 0.0):
        ux, uy = -ux, -uy
    return (ux, uy)


def _cross(left: Point, right: Point) -> float:
    return left[0] * right[1] - left[1] * right[0]


def _project(point: Point, origin: Point, axis: Point) -> float:
    return (point[0] - origin[0]) * axis[0] + (point[1] - origin[1]) * axis[1]


def _endpoints(line: Sequence[float]) -> tuple[Point, Point]:
    return ((float(line[0]), float(line[1])), (float(line[2]), float(line[3])))


def _parallel(left: Sequence[float], right: Sequence[float], tolerance: Optional[float] = None) -> bool:
    # ``tolerance`` is set only by the opt-in source precision mode (C14); None keeps the historical test exactly.
    lu, ru = _canonical_unit(left), _canonical_unit(right)
    if lu is None or ru is None:
        return False
    limit = _COORD_TOL
    if tolerance is not None:
        shortest = min(math.hypot(line[2] - line[0], line[3] - line[1]) for line in (left, right))
        limit = max(_COORD_TOL, 2.0 * tolerance / shortest)
    return abs(_cross(lu, ru)) <= limit


def _collinear(left: Sequence[float], right: Sequence[float], tolerance: Optional[float] = None) -> bool:
    if not _parallel(left, right, tolerance):
        return False
    axis = _canonical_unit(left)
    assert axis is not None
    first = _endpoints(left)[0]
    if tolerance is None:
        other = _endpoints(right)[0]
        return abs(_cross(axis, (other[0] - first[0], other[1] - first[1]))) <= _COORD_TOL
    length = math.hypot(left[2] - left[0], left[3] - left[1])
    for other in _endpoints(right):
        delta = (other[0] - first[0], other[1] - first[1])
        if abs(_cross(axis, delta)) > tolerance * (2.0 + 2.0 * math.hypot(*delta) / length):
            return False
    return True


def _scalar_interval(line: Sequence[float], axis: Point) -> tuple[float, float]:
    values = [point[0] * axis[0] + point[1] * axis[1] for point in _endpoints(line)]
    return (min(values), max(values))


def _point_at_scalar(line: Sequence[float], axis: Point, target: float) -> Optional[Point]:
    for point in _endpoints(line):
        value = point[0] * axis[0] + point[1] * axis[1]
        if abs(value - target) <= _COORD_TOL:
            return point
    return None


def _point_close(left: Point, right: Point, *, tolerance: float = _COORD_TOL) -> bool:
    return (
        abs(float(left[0]) - float(right[0])) <= tolerance
        and abs(float(left[1]) - float(right[1])) <= tolerance
    )


def _window_jamb_pair_geometry(
    records: Sequence[SourceObservationRecord],
) -> Optional[_OpeningGeometry]:
    """Recover two-face opening geometry from an authenticated gap + two jambs.

    The GAP_CORROBORATED_WINDOW_JAMB_PAIR producer path contributes exactly
    two collinear wall-continuation segments and two source-drawn jamb
    segments. This helper accepts only the topology already proven by that
    pattern: one unique positive gap, one jamb attached to each gap endpoint,
    parallel jambs, and matching opposite endpoints. It never infers geometry
    from proximity, labels, dimensions, or expected widths.
    """

    if len(records) != 4:
        return None
    lines = tuple(_line(record) for record in records)
    if any(line is None for line in lines):
        return None
    concrete = tuple(line for line in lines if line is not None)

    gap_candidates: list[
        tuple[int, int, Point, Point, Point]
    ] = []
    for first_index, first in enumerate(concrete):
        for second_index in range(first_index + 1, len(concrete)):
            second = concrete[second_index]
            if not _collinear(first, second):
                continue
            axis = _canonical_unit(first)
            if axis is None:
                continue
            first_iv = _scalar_interval(first, axis)
            second_iv = _scalar_interval(second, axis)
            if first_iv[0] <= second_iv[0]:
                left, left_iv, right, right_iv = first, first_iv, second, second_iv
            else:
                left, left_iv, right, right_iv = second, second_iv, first, first_iv
            if right_iv[0] - left_iv[1] <= _COORD_TOL:
                continue
            start = _point_at_scalar(left, axis, left_iv[1])
            end = _point_at_scalar(right, axis, right_iv[0])
            if start is None or end is None:
                continue
            gap_candidates.append(
                (first_index, second_index, axis, start, end)
            )

    if len(gap_candidates) != 1:
        return None
    first_index, second_index, axis, start, end = gap_candidates[0]
    jamb_indexes = tuple(
        index
        for index in range(len(concrete))
        if index not in {first_index, second_index}
    )
    if len(jamb_indexes) != 2:
        return None

    gap_length = math.hypot(end[0] - start[0], end[1] - start[1])
    if gap_length <= _COORD_TOL:
        return None
    normal = (-axis[1], axis[0])

    attached: dict[str, tuple[Point, Point]] = {}
    for index in jamb_indexes:
        jamb = concrete[index]
        jamb_axis = _canonical_unit(jamb)
        if jamb_axis is None or abs(jamb_axis[0] * axis[0] + jamb_axis[1] * axis[1]) > _PARALLEL_TOL:
            return None
        jamb_points = _endpoints(jamb)
        matches: list[tuple[str, Point, Point]] = []
        for name, gap_point in (("start", start), ("end", end)):
            for endpoint_index, endpoint in enumerate(jamb_points):
                if _point_close(endpoint, gap_point):
                    matches.append(
                        (name, gap_point, jamb_points[1 - endpoint_index])
                    )
        if len(matches) != 1:
            return None
        name, gap_point, opposite = matches[0]
        if name in attached:
            return None
        attached[name] = (gap_point, opposite)

    if set(attached) != {"start", "end"}:
        return None
    start_face, start_opposite = attached["start"]
    end_face, end_opposite = attached["end"]

    start_offset = (
        (start_opposite[0] - start_face[0]) * normal[0]
        + (start_opposite[1] - start_face[1]) * normal[1]
    )
    end_offset = (
        (end_opposite[0] - end_face[0]) * normal[0]
        + (end_opposite[1] - end_face[1]) * normal[1]
    )
    if (
        abs(start_offset) <= _COORD_TOL
        or abs(end_offset) <= _COORD_TOL
        or start_offset * end_offset <= 0.0
    ):
        return None
    thickness = (abs(start_offset) + abs(end_offset)) / 2.0
    thickness_tol = max(_COORD_TOL, thickness * 0.05)
    if abs(abs(start_offset) - abs(end_offset)) > thickness_tol:
        return None

    opposite_axis = (
        end_opposite[0] - start_opposite[0],
        end_opposite[1] - start_opposite[1],
    )
    opposite_length = math.hypot(*opposite_axis)
    if opposite_length <= _COORD_TOL:
        return None
    opposite_unit = (
        opposite_axis[0] / opposite_length,
        opposite_axis[1] / opposite_length,
    )
    if abs(_cross(axis, opposite_unit)) > _PARALLEL_TOL:
        return None
    if abs(opposite_length - gap_length) > max(_COORD_TOL, gap_length * 0.02):
        return None

    origin = (
        (start_face[0] + start_opposite[0]) / 2.0,
        (start_face[1] + start_opposite[1]) / 2.0,
    )
    end_mid = (
        (end_face[0] + end_opposite[0]) / 2.0,
        (end_face[1] + end_opposite[1]) / 2.0,
    )
    direction = (end_mid[0] - origin[0], end_mid[1] - origin[1])
    length = math.hypot(*direction)
    if length <= _COORD_TOL:
        return None
    resolved_axis = (direction[0] / length, direction[1] / length)
    resolved_normal = (-resolved_axis[1], resolved_axis[0])
    return _OpeningGeometry(
        origin=origin,
        axis=resolved_axis,
        normal=resolved_normal,
        length=length,
        thickness=thickness,
    )



GENERIC_GAP_HOST_PATTERNS = frozenset(
    {
        GAP_CORROBORATED_DOOR_JAMB_LEAF,
        GAP_CORROBORATED_WINDOW_JAMB_PAIR,
    }
)
RASTER_WALL_BAND_HOST_PATTERNS = frozenset(
    {
        RASTER_FRAMED_WALL_BAND_INTERRUPTION,
        RASTER_DOOR_SWING_WALL_BAND_INTERRUPTION,
        RASTER_CORNER_FRAMED_OPENING_LEG,
    }
)
HOST_GAP_LINEAGE_UNAVAILABLE = "opening_gap_wall_lineage_unavailable"
HOST_GAP_LINEAGE_UNMAPPED = "opening_gap_wall_lineage_unmapped"
HOST_GAP_LINEAGE_AMBIGUOUS = "opening_gap_wall_lineage_ambiguous"


def _raw_source_primitive_id(record: SourceObservationRecord) -> Optional[str]:
    """Return the source primitive id in the exact W4 lineage namespace.

    Native visible observations use ``visible:segment:<raw>`` while the
    native segment handed to Stage A / W4 retains the bare source id. Raster
    observations use ``visible:raster_segment:<raw>`` while W4 deliberately
    retains ``raster_segment:<raw>``. Mirror those producer translations
    exactly; unknown visible namespaces remain unmapped.
    """
    ref = str(getattr(record, "source_primitive_ref", "") or "")
    native_prefix = "visible:segment:"
    raster_prefix = "visible:raster_segment:"
    if ref.startswith(native_prefix):
        raw_id = ref[len(native_prefix):].strip()
        return raw_id or None
    if ref.startswith(raster_prefix):
        raw_id = ref[len("visible:"):].strip()
        return raw_id or None
    return None


def _unique_gap_source_records(
    records: Sequence[SourceObservationRecord],
) -> Optional[tuple[SourceObservationRecord, SourceObservationRecord]]:
    """Find exactly one positive collinear interruption among source records."""
    candidates: list[tuple[SourceObservationRecord, SourceObservationRecord]] = []
    for index, first_record in enumerate(records):
        first = _line(first_record)
        if first is None:
            return None
        for second_record in records[index + 1:]:
            second = _line(second_record)
            if second is None or not _collinear(first, second):
                continue
            axis = _canonical_unit(first)
            if axis is None:
                continue
            first_iv = _scalar_interval(first, axis)
            second_iv = _scalar_interval(second, axis)
            if first_iv[0] <= second_iv[0]:
                left_iv, right_iv = first_iv, second_iv
            else:
                left_iv, right_iv = second_iv, first_iv
            if right_iv[0] - left_iv[1] > _COORD_TOL:
                candidates.append((first_record, second_record))
    if len(candidates) != 1:
        return None
    return candidates[0]


def _resolve_gap_lineage_host_from_records(
    opening_records: Sequence[SourceObservationRecord],
    wall_records: Sequence[PhysicalWallCandidateRecord],
    equivalence: PhysicalWallEquivalenceResolution,
) -> _HostBandResolution:
    """Bind a generic gap opening to wall candidates by immutable source lineage.

    The G17 generic door/window patterns have already proved that two visible
    source wall primitives form the interrupted wall run.  This resolver does
    not use nearest-wall geometry.  It maps those exact primitives through W4
    lineage, requires one unambiguous upstream equivalence group per side, and
    retains both structural roles in the opening-scoped host group.
    """

    gap_pair = _unique_gap_source_records(opening_records)
    if gap_pair is None:
        return _HostBandResolution(
            EvidenceResolutionStatus.ABSTAINED,
            (),
            (HOST_GAP_LINEAGE_UNAVAILABLE,),
        )
    raw_ids = tuple(_raw_source_primitive_id(record) for record in gap_pair)
    if any(raw_id is None for raw_id in raw_ids):
        return _HostBandResolution(
            EvidenceResolutionStatus.ABSTAINED,
            (),
            (HOST_GAP_LINEAGE_UNAVAILABLE,),
        )
    left_raw, right_raw = raw_ids  # type: ignore[misc]
    if left_raw == right_raw:
        return _HostBandResolution(
            EvidenceResolutionStatus.ABSTAINED,
            (),
            (HOST_GAP_LINEAGE_UNAVAILABLE,),
        )

    unsafe_ids = _unsafe_original_lineage_group_members(equivalence)
    group_lookup = _equivalence_group_lookup(equivalence)
    pair_lookup = _pair_lookup(equivalence)
    role_members: list[_RoleCandidate] = []
    for raw_id in (left_raw, right_raw):
        owners = tuple(
            record
            for record in wall_records
            if record.physical_identity.usable
            and raw_id in set(record.physical_identity.source_primitive_ids)
        )
        if not owners:
            return _HostBandResolution(
                EvidenceResolutionStatus.ABSTAINED,
                (),
                (HOST_GAP_LINEAGE_UNMAPPED,),
            )
        if any(record.wall_candidate_id in unsafe_ids for record in owners):
            return _HostBandResolution(
                EvidenceResolutionStatus.CONFLICT,
                (),
                (HOST_GAP_LINEAGE_AMBIGUOUS, HOST_EQUIVALENCE_AMBIGUOUS),
            )
        if len(owners) > 1:
            for idx, o1 in enumerate(owners):
                for o2 in owners[idx + 1 :]:
                    k = tuple(sorted((o1.wall_candidate_id, o2.wall_candidate_id)))
                    cls = pair_lookup.get(k)
                    if cls is PhysicalEquivalenceClass.AMBIGUOUS_PHYSICAL_EQUIVALENCE:
                        return _HostBandResolution(
                            EvidenceResolutionStatus.CONFLICT,
                            (),
                            (HOST_GAP_LINEAGE_AMBIGUOUS, HOST_EQUIVALENCE_AMBIGUOUS),
                        )

        by_group: dict[tuple[str, ...], list[PhysicalWallCandidateRecord]] = {}
        for record in owners:
            group = _equivalence_group_for(
                equivalence,
                record.wall_candidate_id,
                group_lookup=group_lookup,
            )
            by_group.setdefault(group, []).append(record)
        if len(by_group) != 1:
            return _HostBandResolution(
                EvidenceResolutionStatus.CONFLICT,
                (),
                (HOST_GAP_LINEAGE_AMBIGUOUS,),
            )
        group, members = next(iter(by_group.items()))
        chosen = sorted(members, key=lambda record: record.wall_candidate_id)[0]
        role_members.append(
            _RoleCandidate(
                offset=0.0,
                record=chosen,
                candidate_group=group,
            )
        )

    member_ids = tuple(
        sorted({member.record.wall_candidate_id for member in role_members})
    )
    identity_ids = tuple(
        sorted(
            {
                str(member.record.physical_identity.candidate_identity_id)
                for member in role_members
                if member.record.physical_identity.candidate_identity_id
            }
        )
    )
    if not member_ids or not identity_ids:
        return _HostBandResolution(
            EvidenceResolutionStatus.ABSTAINED,
            (),
            (HOST_GAP_LINEAGE_UNMAPPED,),
        )
    groups = tuple(
        sorted({tuple(sorted(member.candidate_group)) for member in role_members})
    )
    return _HostBandResolution(
        EvidenceResolutionStatus.CORROBORATED,
        (
            _HostBand(
                member_ids=member_ids,
                member_candidate_identity_ids=identity_ids,
                member_equivalence_groups=groups,
                center_offset=0.0,
            ),
        ),
        (),
    )



TWO_FACE_SOURCE_LINEAGE_HOST_RESOLVED = "two_face_source_lineage_host_resolved"
HOST_TWO_FACE_LINEAGE_UNAVAILABLE = "opening_two_face_wall_lineage_unavailable"
HOST_TWO_FACE_LINEAGE_UNMAPPED = "opening_two_face_wall_lineage_unmapped"
HOST_TWO_FACE_LINEAGE_AMBIGUOUS = "opening_two_face_wall_lineage_ambiguous"


def _positive_gap_source_pairs(
    records: Sequence[SourceObservationRecord],
) -> tuple[
    tuple[
        SourceObservationRecord,
        SourceObservationRecord,
        Point,
        float,
        float,
    ],
    ...,
]:
    """Return positive collinear source interruptions carried by one opening.

    This is a topology read over already-authenticated opening support. It does
    not search for nearby walls, widen tolerances, or infer a host.
    """
    pairs: list[
        tuple[
            SourceObservationRecord,
            SourceObservationRecord,
            Point,
            float,
            float,
        ]
    ] = []
    for index, first_record in enumerate(records):
        first = _line(first_record)
        if first is None:
            return ()
        for second_record in records[index + 1 :]:
            second = _line(second_record)
            if second is None or not _collinear(first, second):
                continue
            axis = _canonical_unit(first)
            if axis is None:
                continue
            first_iv = _scalar_interval(first, axis)
            second_iv = _scalar_interval(second, axis)
            if first_iv[0] <= second_iv[0]:
                left_record, left_iv = first_record, first_iv
                right_record, right_iv = second_record, second_iv
            else:
                left_record, left_iv = second_record, second_iv
                right_record, right_iv = first_record, first_iv
            if right_iv[0] - left_iv[1] <= _COORD_TOL:
                continue
            pairs.append(
                (
                    left_record,
                    right_record,
                    axis,
                    float(left_iv[1]),
                    float(right_iv[0]),
                )
            )
    return tuple(pairs)


def _resolve_two_face_lineage_host_from_records(
    opening_records: Sequence[SourceObservationRecord],
    wall_records: Sequence[PhysicalWallCandidateRecord],
    equivalence: PhysicalWallEquivalenceResolution,
) -> _HostBandResolution:
    """Bind a proven two-face interruption through exact source-wall lineage.

    JAMB_BOUNDED_TWO_FACE_INTERRUPTION already proves two parallel wall-face
    interruptions at one aperture plus two source-drawn jambs. Host authority
    therefore does not need nearest-wall geometry: the four interrupted source
    wall primitives can be mapped directly through W4 physical-wall identity.

    Every role must map to one unambiguous upstream equivalence group. Missing
    lineage abstains; ambiguous or multi-group ownership conflicts.
    """
    pairs = _positive_gap_source_pairs(opening_records)
    if len(pairs) != 2:
        return _HostBandResolution(
            EvidenceResolutionStatus.ABSTAINED,
            (),
            (HOST_TWO_FACE_LINEAGE_UNAVAILABLE,),
        )

    first, second = pairs
    first_axis, second_axis = first[2], second[2]
    if (
        abs(
            abs(
                first_axis[0] * second_axis[0]
                + first_axis[1] * second_axis[1]
            )
            - 1.0
        )
        > _COORD_TOL
        or abs(first[3] - second[3]) > _COORD_TOL
        or abs(first[4] - second[4]) > _COORD_TOL
    ):
        return _HostBandResolution(
            EvidenceResolutionStatus.ABSTAINED,
            (),
            (HOST_TWO_FACE_LINEAGE_UNAVAILABLE,),
        )

    face_records = (first[0], first[1], second[0], second[1])
    if len({record.observation_id for record in face_records}) != 4:
        return _HostBandResolution(
            EvidenceResolutionStatus.ABSTAINED,
            (),
            (HOST_TWO_FACE_LINEAGE_UNAVAILABLE,),
        )

    raw_ids = tuple(_raw_source_primitive_id(record) for record in face_records)
    if (
        any(raw_id is None for raw_id in raw_ids)
        or len(set(raw_ids)) != 4
    ):
        return _HostBandResolution(
            EvidenceResolutionStatus.ABSTAINED,
            (),
            (HOST_TWO_FACE_LINEAGE_UNAVAILABLE,),
        )

    unsafe_ids = _unsafe_original_lineage_group_members(equivalence)
    group_lookup = _equivalence_group_lookup(equivalence)
    pair_lookup = _pair_lookup(equivalence)
    role_members: list[_RoleCandidate] = []

    for raw_id in raw_ids:
        assert raw_id is not None
        owners = tuple(
            record
            for record in wall_records
            if record.physical_identity.usable
            and raw_id in set(record.physical_identity.source_primitive_ids)
        )
        if not owners:
            return _HostBandResolution(
                EvidenceResolutionStatus.ABSTAINED,
                (),
                (HOST_TWO_FACE_LINEAGE_UNMAPPED,),
            )
        if any(record.wall_candidate_id in unsafe_ids for record in owners):
            return _HostBandResolution(
                EvidenceResolutionStatus.CONFLICT,
                (),
                (
                    HOST_TWO_FACE_LINEAGE_AMBIGUOUS,
                    HOST_EQUIVALENCE_AMBIGUOUS,
                ),
            )
        if len(owners) > 1:
            for idx, o1 in enumerate(owners):
                for o2 in owners[idx + 1 :]:
                    k = tuple(sorted((o1.wall_candidate_id, o2.wall_candidate_id)))
                    cls = pair_lookup.get(k)
                    if cls is PhysicalEquivalenceClass.AMBIGUOUS_PHYSICAL_EQUIVALENCE:
                        return _HostBandResolution(
                            EvidenceResolutionStatus.CONFLICT,
                            (),
                            (
                                HOST_TWO_FACE_LINEAGE_AMBIGUOUS,
                                HOST_EQUIVALENCE_AMBIGUOUS,
                            ),
                        )

        by_group: dict[
            tuple[str, ...], list[PhysicalWallCandidateRecord]
        ] = {}
        for record in owners:
            group = _equivalence_group_for(
                equivalence,
                record.wall_candidate_id,
                group_lookup=group_lookup,
            )
            by_group.setdefault(group, []).append(record)
        if len(by_group) != 1:
            return _HostBandResolution(
                EvidenceResolutionStatus.CONFLICT,
                (),
                (HOST_TWO_FACE_LINEAGE_AMBIGUOUS,),
            )
        group, members = next(iter(by_group.items()))
        chosen = sorted(
            members, key=lambda record: record.wall_candidate_id
        )[0]
        role_members.append(
            _RoleCandidate(
                offset=0.0,
                record=chosen,
                candidate_group=group,
            )
        )

    member_ids = tuple(
        sorted({member.record.wall_candidate_id for member in role_members})
    )
    identity_ids = tuple(
        sorted(
            {
                str(member.record.physical_identity.candidate_identity_id)
                for member in role_members
                if member.record.physical_identity.candidate_identity_id
            }
        )
    )
    groups = tuple(
        sorted(
            {
                tuple(sorted(member.candidate_group))
                for member in role_members
            }
        )
    )
    if len(member_ids) < 2 or not identity_ids or not groups:
        return _HostBandResolution(
            EvidenceResolutionStatus.ABSTAINED,
            (),
            (HOST_TWO_FACE_LINEAGE_UNMAPPED,),
        )

    return _HostBandResolution(
        EvidenceResolutionStatus.CORROBORATED,
        (
            _HostBand(
                member_ids=member_ids,
                member_candidate_identity_ids=identity_ids,
                member_equivalence_groups=groups,
                center_offset=0.0,
            ),
        ),
        (TWO_FACE_SOURCE_LINEAGE_HOST_RESOLVED,),
    )


def _authenticated_native_source_lines(
    authority: PhysicalOpeningAuthority,
    opening: PhysicalOpeningExistenceRecord,
    source_observation_ids: Sequence[str],
) -> dict[str, tuple[float, float, float, float]]:
    """Return exact producer-authenticated native lines keyed by raw primitive."""

    visibility = authority.source_visibility_authority()
    if type(visibility) is not SourceVisibilityAuthority:
        return {}
    cache = getattr(authority, "_authenticated_native_source_lines_cache", None)
    if cache is None:
        cache = {}
        authority._authenticated_native_source_lines_cache = cache
    page_key = (
        opening.document_id,
        opening.revision_id,
        opening.source_sha256,
        opening.snapshot_id,
        str(opening.page_id),
    )
    memo = cache.get(page_key)
    if memo is None:
        memo = {}
        cache[page_key] = memo
    # Every opening of one page asks for the same observations; each was authenticated once above.
    asked = (page_key, tuple(str(observation_id) for observation_id in source_observation_ids))
    held = getattr(authority, "_authenticated_native_source_lines_held", None)
    if held is not None and held[0] == asked:
        return held[1]

    lines: dict[str, tuple[float, float, float, float]] = _AuthenticatedSourceLines()
    conflicted: set[str] = set()
    for observation_id in source_observation_ids:
        obs_id_str = str(observation_id)
        if obs_id_str in memo:
            pair = memo[obs_id_str]
            if pair is not None:
                primitive_id, line = pair
                prior = lines.get(primitive_id)
                if prior is not None and prior != line:
                    conflicted.add(primitive_id)
                else:
                    lines[primitive_id] = line
            continue
        result = visibility.resolve_visible(
            ObservationSelector(
                document_id=opening.document_id,
                revision_id=opening.revision_id,
                source_sha256=opening.source_sha256,
                snapshot_id=opening.snapshot_id,
                observation_id=obs_id_str,
            )
        )
        observation = result.observation
        if (
            result.status is not EvidenceResolutionStatus.CORROBORATED
            or observation is None
            or str(observation.page_id) != str(opening.page_id)
        ):
            memo[obs_id_str] = None
            continue
        primitive_id = _raw_source_primitive_id(observation)
        line = _line(observation)
        if not primitive_id or line is None:
            memo[obs_id_str] = None
            continue
        memo[obs_id_str] = (primitive_id, line)
        prior = lines.get(primitive_id)
        if prior is not None and prior != line:
            conflicted.add(primitive_id)
            continue
        lines[primitive_id] = line
    for primitive_id in conflicted:
        lines.pop(primitive_id, None)
    authority._authenticated_native_source_lines_held = (asked, lines)
    return lines


def _resolve_two_face_reveal_stub_flank_lineage_host_from_records(
    opening_records: Sequence[SourceObservationRecord],
    wall_records: Sequence[PhysicalWallCandidateRecord],
    opening: Optional[_OpeningGeometry],
    equivalence: PhysicalWallEquivalenceResolution,
    source_lines_by_primitive: Mapping[str, Sequence[float]],
    *,
    require_stepped_reveal_stub: bool = False,
) -> _HostBandResolution:
    """Bind a two-face interruption whose opening support carries reveal stubs.

    CAD window blocks often draw short wall-face reveal stubs between the
    window jambs and the outer flanking wall faces. W4 filters sub-point reveal
    stubs while retaining the exact flanking wall-face source primitives at the
    reveal stubs' outer endpoints. Every flanking role must map to one
    unambiguous upstream equivalence group and locally reach the reveal stub.
    """
    if opening is None or not source_lines_by_primitive:
        return _HostBandResolution(
            EvidenceResolutionStatus.ABSTAINED,
            (),
            (HOST_TWO_FACE_LINEAGE_UNMAPPED,),
        )
    stub_data = [
        data
        for record in opening_records
        if (line := _line(record)) is not None
        and (data := _source_line_axis_data(line, opening)) is not None
    ]
    left_stubs = [
        data
        for data in stub_data
        if -DEFAULT_GAP_SNAP_TOLERANCE_PT - _COORD_TOL <= data[0] < -_COORD_TOL
        and abs(data[1]) <= 1e-3
    ]
    right_stubs = [
        data
        for data in stub_data
        if abs(data[0] - opening.length) <= 1e-3
        and (
            opening.length + _COORD_TOL
            < data[1]
            <= opening.length + DEFAULT_GAP_SNAP_TOLERANCE_PT + _COORD_TOL
        )
    ]
    if len(left_stubs) != 2 or len(right_stubs) != 2:
        return _HostBandResolution(
            EvidenceResolutionStatus.ABSTAINED,
            (),
            (HOST_TWO_FACE_LINEAGE_UNMAPPED,),
        )
    if (
        abs(left_stubs[0][0] - left_stubs[1][0]) > 1e-3
        or abs(right_stubs[0][1] - right_stubs[1][1]) > 1e-3
    ):
        return _HostBandResolution(
            EvidenceResolutionStatus.ABSTAINED,
            (),
            (HOST_TWO_FACE_LINEAGE_UNMAPPED,),
        )
    left_outer = (left_stubs[0][0] + left_stubs[1][0]) / 2.0
    right_outer = (right_stubs[0][1] + right_stubs[1][1]) / 2.0
    left_edge = left_outer
    right_edge = right_outer

    def _collect_flank_pids(l_edge: float, r_edge: float, end_tol: float = 0.25) -> dict[tuple[str, str], set[str]]:
        collected: dict[tuple[str, str], set[str]] = {
            ("left", "neg"): set(),
            ("left", "pos"): set(),
            ("right", "neg"): set(),
            ("right", "pos"): set(),
        }
        for pid, line in _source_lines_beside_opening(source_lines_by_primitive, opening):
            data = _source_line_axis_data(line, opening)
            if data is None:
                continue
            p_lo, p_hi, offset = data
            if abs(offset) > opening.thickness + 0.5 or abs(offset) <= 0.1:
                continue
            sign = "neg" if offset < 0.0 else "pos"
            if p_lo < l_edge - 0.5 and abs(p_hi - l_edge) <= end_tol:
                collected[("left", sign)].add(str(pid))
            if p_hi > r_edge + 0.5 and abs(p_lo - r_edge) <= end_tol:
                collected[("right", sign)].add(str(pid))
        return collected

    roles_pids = _collect_flank_pids(left_edge, right_edge)
    if any(not pids for pids in roles_pids.values()):
        return _HostBandResolution(
            EvidenceResolutionStatus.ABSTAINED,
            (),
            (HOST_TWO_FACE_LINEAGE_UNMAPPED,),
        )

    # CAD door/window frames sometimes draw a short collinear jamb-reveal block
    # (1-3 pt) between the opening reveal stub and the main W4 wall face. When
    # both faces on one side map only to unowned short segments ending at the
    # same stepped coordinate, step one collinear link to the flanking W4 wall.
    owned_pids = {
        str(pid)
        for record in wall_records
        if record.physical_identity.usable
        for pid in record.physical_identity.source_primitive_ids
    }
    max_step_pt = max(3.5, opening.thickness * 1.25)
    stepped_any = False
    for side in ("left", "right"):
        neg_pids = roles_pids[(side, "neg")]
        pos_pids = roles_pids[(side, "pos")]
        if (neg_pids & owned_pids) and (pos_pids & owned_pids):
            continue
        cur_edge = left_edge if side == "left" else right_edge
        step_ends: list[float] = []
        valid_step = True
        for pids in (neg_pids, pos_pids):
            ends = []
            for pid in pids:
                line = source_lines_by_primitive.get(pid)
                data = _source_line_axis_data(line, opening) if line is not None else None
                if data is None:
                    continue
                p_lo, p_hi, _off = data
                seg_len = p_hi - p_lo
                if 0.5 <= seg_len <= max_step_pt:
                    ends.append(p_lo if side == "left" else p_hi)
            if not ends or (max(ends) - min(ends)) > 0.25:
                valid_step = False
                break
            step_ends.append((min(ends) + max(ends)) / 2.0)
        if valid_step and len(step_ends) == 2 and abs(step_ends[0] - step_ends[1]) <= 0.25:
            stepped = (step_ends[0] + step_ends[1]) / 2.0
            if side == "left":
                left_edge = stepped
            else:
                right_edge = stepped
            stepped_pids = _collect_flank_pids(left_edge, right_edge, end_tol=0.4)
            if stepped_pids[(side, "neg")] and stepped_pids[(side, "pos")]:
                roles_pids[(side, "neg")] = stepped_pids[(side, "neg")]
                roles_pids[(side, "pos")] = stepped_pids[(side, "pos")]
                stepped_any = True

    if require_stepped_reveal_stub and not stepped_any:
        return _HostBandResolution(
            EvidenceResolutionStatus.ABSTAINED,
            (),
            (HOST_TWO_FACE_LINEAGE_UNMAPPED,),
        )

    local_wall_records = tuple(
        record
        for record in wall_records
        if _candidate_locally_participates_in_two_face_band(record, opening)
        or (
            stepped_any
            and any(
                str(pid) in roles_pids[key]
                for key in roles_pids
                for pid in record.physical_identity.source_primitive_ids
            )
        )
    )
    if not local_wall_records:
        return _HostBandResolution(
            EvidenceResolutionStatus.ABSTAINED,
            (),
            (HOST_TWO_FACE_LINEAGE_UNMAPPED,),
        )
    audit = equivalence.candidate_pair_audit
    local_equivalence = resolve_physical_wall_equivalence(
        tuple(record.physical_identity for record in local_wall_records),
        points_per_mm=None if audit is None else audit.verified_points_per_mm,
    )
    unsafe_ids = _unsafe_original_lineage_group_members(local_equivalence)
    group_lookup = _equivalence_group_lookup(local_equivalence)
    pair_lookup = _pair_lookup(local_equivalence)
    role_members: list[_RoleCandidate] = []
    snap_tol = DEFAULT_GAP_SNAP_TOLERANCE_PT + _COORD_TOL

    for (side, sign), pids in sorted(roles_pids.items()):
        edge = left_edge if side == "left" else right_edge
        raw_owners: list[tuple[frozenset[str], PhysicalWallCandidateRecord]] = []
        for record in local_wall_records:
            identity = record.physical_identity
            wall = record.wall_candidate
            if (
                not identity.usable
                or not identity.candidate_identity_id
                or wall.is_curved
                or "non_simple_chain_topology_fallback_ordering" in wall.reason_codes
            ):
                continue
            overlap = frozenset(pids & set(identity.source_primitive_ids))
            if not overlap:
                continue
            points = wall.centerline_pts
            locally_owned = False
            for start, end in zip(points, points[1:]):
                al0 = _project(start, opening.origin, opening.axis)
                al1 = _project(end, opening.origin, opening.axis)
                of0 = _project(start, opening.origin, opening.normal)
                of1 = _project(end, opening.origin, opening.normal)
                s_lo, s_hi = min(al0, al1), max(al0, al1)
                if s_hi - s_lo <= abs(of1 - of0) or abs(of1 - of0) > snap_tol:
                    continue
                s_off = (of0 + of1) / 2.0
                if abs(s_off) > opening.thickness + snap_tol:
                    continue
                if (
                    side == "left"
                    and s_lo < edge - 0.5
                    and (abs(s_hi - edge) <= snap_tol or s_hi >= right_outer - 0.5)
                ):
                    locally_owned = True
                    break
                if (
                    side == "right"
                    and s_hi > edge + 0.5
                    and (abs(s_lo - edge) <= snap_tol or s_lo <= left_outer + 0.5)
                ):
                    locally_owned = True
                    break
            if locally_owned:
                raw_owners.append((overlap, record))

        owners = tuple(
            record
            for overlap, record in raw_owners
            if not any(other_overlap > overlap for other_overlap, _ in raw_owners)
        )
        if not owners:
            return _HostBandResolution(
                EvidenceResolutionStatus.ABSTAINED,
                (),
                (HOST_TWO_FACE_LINEAGE_UNMAPPED,),
            )
        if any(record.wall_candidate_id in unsafe_ids for record in owners):
            return _HostBandResolution(
                EvidenceResolutionStatus.CONFLICT,
                (),
                (
                    HOST_TWO_FACE_LINEAGE_AMBIGUOUS,
                    HOST_EQUIVALENCE_AMBIGUOUS,
                ),
            )
        if len(owners) > 1:
            for idx, o1 in enumerate(owners):
                for o2 in owners[idx + 1 :]:
                    k = tuple(sorted((o1.wall_candidate_id, o2.wall_candidate_id)))
                    cls = pair_lookup.get(k)
                    if cls is PhysicalEquivalenceClass.AMBIGUOUS_PHYSICAL_EQUIVALENCE:
                        return _HostBandResolution(
                            EvidenceResolutionStatus.CONFLICT,
                            (),
                            (
                                HOST_TWO_FACE_LINEAGE_AMBIGUOUS,
                                HOST_EQUIVALENCE_AMBIGUOUS,
                            ),
                        )
        by_group: dict[
            tuple[str, ...], list[PhysicalWallCandidateRecord]
        ] = {}
        for record in owners:
            group = _equivalence_group_for(
                local_equivalence,
                record.wall_candidate_id,
                group_lookup=group_lookup,
            )
            by_group.setdefault(group, []).append(record)
        if len(by_group) != 1:
            return _HostBandResolution(
                EvidenceResolutionStatus.CONFLICT,
                (),
                (HOST_TWO_FACE_LINEAGE_AMBIGUOUS,),
            )
        group, members = next(iter(by_group.items()))
        chosen = sorted(
            members, key=lambda record: record.wall_candidate_id
        )[0]
        role_members.append(
            _RoleCandidate(
                offset=0.0,
                record=chosen,
                candidate_group=group,
            )
        )

    member_ids = tuple(
        sorted({member.record.wall_candidate_id for member in role_members})
    )
    identity_ids = tuple(
        sorted(
            {
                str(member.record.physical_identity.candidate_identity_id)
                for member in role_members
                if member.record.physical_identity.candidate_identity_id
            }
        )
    )
    groups = tuple(
        sorted(
            {
                tuple(sorted(member.candidate_group))
                for member in role_members
            }
        )
    )
    if len(member_ids) < 2 or not identity_ids or not groups:
        return _HostBandResolution(
            EvidenceResolutionStatus.ABSTAINED,
            (),
            (HOST_TWO_FACE_LINEAGE_UNMAPPED,),
        )

    return _HostBandResolution(
        EvidenceResolutionStatus.CORROBORATED,
        (
            _HostBand(
                member_ids=member_ids,
                member_candidate_identity_ids=identity_ids,
                member_equivalence_groups=groups,
                center_offset=0.0,
            ),
        ),
        (TWO_FACE_SOURCE_LINEAGE_HOST_RESOLVED,),
    )


def _resolve_two_face_mitred_corner_return_lineage_host_from_records(
    opening_records: Sequence[SourceObservationRecord],
    wall_records: Sequence[PhysicalWallCandidateRecord],
    opening: Optional[_OpeningGeometry],
    equivalence: PhysicalWallEquivalenceResolution,
    source_lines_by_primitive: Mapping[str, Sequence[float]],
) -> _HostBandResolution:
    """Bind a two-face interruption terminated on one side by a 90° mitred corner return.

    When an opening sits near a 90° wall corner, one side's two interrupted wall-face
    primitives map directly to W4 wall candidates while the opposite side carries short
    wall-return faces (differing in length by the wall thickness) that meet the two
    perpendicular corner-wall faces at their exact outer corner vertices. Every role
    must resolve to one unambiguous local W4 equivalence group; anything else abstains
    or fails closed on ambiguity.
    """
    abstain = _HostBandResolution(
        EvidenceResolutionStatus.ABSTAINED,
        (),
        (HOST_TWO_FACE_LINEAGE_UNMAPPED,),
    )
    if opening is None or not source_lines_by_primitive:
        return abstain
    pairs = _positive_gap_source_pairs(opening_records)
    if len(pairs) != 2:
        return abstain
    face_records = (pairs[0][0], pairs[0][1], pairs[1][0], pairs[1][1])
    if len({record.observation_id for record in face_records}) != 4:
        return abstain
    raw_ids = tuple(_raw_source_primitive_id(record) for record in face_records)
    if any(raw_id is None for raw_id in raw_ids) or len(set(raw_ids)) != 4:
        return abstain

    by_side_sign: dict[tuple[str, str], tuple[str, tuple[float, float, float, float], tuple[float, float, float]]] = {}
    for record, raw_id in zip(face_records, raw_ids):
        assert raw_id is not None
        line = _line(record)
        if line is None:
            return abstain
        data = _source_line_axis_data(line, opening)
        if data is None:
            return abstain
        lo, hi, offset = data
        if abs(offset) <= 0.1:
            return abstain
        sign = "neg" if offset < 0.0 else "pos"
        if lo < -_COORD_TOL and abs(hi) <= 1e-3:
            side = "left"
        elif abs(lo - opening.length) <= 1e-3 and hi > opening.length + _COORD_TOL:
            side = "right"
        else:
            return abstain
        key = (side, sign)
        if key in by_side_sign:
            return abstain
        by_side_sign[key] = (str(raw_id), line, data)

    if len(by_side_sign) != 4:
        return abstain
    thickness_tol = max(0.5, opening.thickness * 0.15)
    for side in ("left", "right"):
        sep = abs(by_side_sign[(side, "pos")][2][2] - by_side_sign[(side, "neg")][2][2])
        if abs(sep - opening.thickness) > thickness_tol:
            return abstain

    def _direct_owners(pid: str) -> tuple[PhysicalWallCandidateRecord, ...]:
        return tuple(
            record
            for record in wall_records
            if record.physical_identity.usable
            and record.physical_identity.candidate_identity_id
            and not record.wall_candidate.is_curved
            and "non_simple_chain_topology_fallback_ordering" not in record.wall_candidate.reason_codes
            and pid in record.physical_identity.source_primitive_ids
        )

    direct_by_key = {
        key: _direct_owners(entry[0])
        for key, entry in by_side_sign.items()
    }
    left_mapped = bool(direct_by_key[("left", "neg")]) and bool(direct_by_key[("left", "pos")])
    right_mapped = bool(direct_by_key[("right", "neg")]) and bool(direct_by_key[("right", "pos")])
    if left_mapped == right_mapped:
        return abstain
    mapped_side = "left" if left_mapped else "right"
    corner_side = "right" if mapped_side == "left" else "left"
    if direct_by_key[(corner_side, "neg")] and direct_by_key[(corner_side, "pos")]:
        return abstain

    max_return_pt = max(12.0, opening.thickness * 4.0)
    corner_endpoints: dict[str, tuple[float, float, float, float]] = {}
    for sign in ("neg", "pos"):
        _pid, line, (lo, hi, offset) = by_side_sign[(corner_side, sign)]
        ret_len = (0.0 - lo) if corner_side == "left" else (hi - opening.length)
        if ret_len <= _COORD_TOL or ret_len > max_return_pt:
            return abstain
        target_along = lo if corner_side == "left" else hi
        p0 = (line[0], line[1])
        p1 = (line[2], line[3])
        a0 = _project(p0, opening.origin, opening.axis)
        a1 = _project(p1, opening.origin, opening.axis)
        outer_pt = p0 if abs(a0 - target_along) <= abs(a1 - target_along) else p1
        corner_endpoints[sign] = (outer_pt[0], outer_pt[1], ret_len, offset)

    neg_x, neg_y, neg_len, neg_off = corner_endpoints["neg"]
    pos_x, pos_y, pos_len, pos_off = corner_endpoints["pos"]
    if abs(abs(neg_len - pos_len) - opening.thickness) > thickness_tol:
        return abstain
    if neg_len > pos_len:
        outer_sign, inner_sign = "neg", "pos"
        turn_sign = 1.0 if pos_off > neg_off else -1.0
    else:
        outer_sign, inner_sign = "pos", "neg"
        turn_sign = 1.0 if neg_off > pos_off else -1.0

    endpoint_tol = 0.25
    min_cross_len = max(opening.thickness, 2.0)
    corner_pids: dict[str, set[str]] = {outer_sign: set(), inner_sign: set()}
    for sign in (outer_sign, inner_sign):
        vx, vy, _rlen, _off = corner_endpoints[sign]
        for pid, line in source_lines_by_primitive.items():
            x0, y0, x1, y1 = float(line[0]), float(line[1]), float(line[2]), float(line[3])
            dx, dy = x1 - x0, y1 - y0
            seg_len = math.hypot(dx, dy)
            if seg_len < min_cross_len:
                continue
            axis_dot = abs((dx * opening.axis[0] + dy * opening.axis[1]) / seg_len)
            if axis_dot > 0.05:
                continue
            d0 = math.hypot(x0 - vx, y0 - vy)
            d1 = math.hypot(x1 - vx, y1 - vy)
            if min(d0, d1) > endpoint_tol:
                continue
            far_x, far_y = (x1, y1) if d0 <= d1 else (x0, y0)
            turn_proj = (far_x - vx) * opening.normal[0] + (far_y - vy) * opening.normal[1]
            if turn_proj * turn_sign >= min_cross_len * 0.9:
                corner_pids[sign].add(str(pid))

    if not corner_pids[outer_sign] or not corner_pids[inner_sign]:
        return abstain

    role_owner_lists: dict[tuple[str, str], tuple[PhysicalWallCandidateRecord, ...]] = {
        (mapped_side, "neg"): direct_by_key[(mapped_side, "neg")],
        (mapped_side, "pos"): direct_by_key[(mapped_side, "pos")],
    }
    for sign in (outer_sign, inner_sign):
        pids = corner_pids[sign]
        raw_owners = [
            (frozenset(pids & set(record.physical_identity.source_primitive_ids)), record)
            for record in wall_records
            if record.physical_identity.usable
            and record.physical_identity.candidate_identity_id
            and not record.wall_candidate.is_curved
            and "non_simple_chain_topology_fallback_ordering" not in record.wall_candidate.reason_codes
            and bool(pids & set(record.physical_identity.source_primitive_ids))
        ]
        owners = tuple(
            record
            for overlap, record in raw_owners
            if not any(other_overlap > overlap for other_overlap, _ in raw_owners)
        )
        if not owners:
            return abstain
        role_owner_lists[(corner_side, sign)] = owners

    local_records_by_id: dict[str, PhysicalWallCandidateRecord] = {}
    for owners in role_owner_lists.values():
        for record in owners:
            local_records_by_id[record.wall_candidate_id] = record
    local_wall_records = tuple(
        local_records_by_id[wall_id] for wall_id in sorted(local_records_by_id)
    )
    audit = equivalence.candidate_pair_audit
    local_equivalence = resolve_physical_wall_equivalence(
        tuple(record.physical_identity for record in local_wall_records),
        points_per_mm=None if audit is None else audit.verified_points_per_mm,
    )
    unsafe_ids = _unsafe_original_lineage_group_members(local_equivalence)
    group_lookup = _equivalence_group_lookup(local_equivalence)
    pair_lookup = _pair_lookup(local_equivalence)

    role_members: list[_RoleCandidate] = []
    for _role_key, owners in sorted(role_owner_lists.items()):
        if any(record.wall_candidate_id in unsafe_ids for record in owners):
            return _HostBandResolution(
                EvidenceResolutionStatus.CONFLICT,
                (),
                (
                    HOST_TWO_FACE_LINEAGE_AMBIGUOUS,
                    HOST_EQUIVALENCE_AMBIGUOUS,
                ),
            )
        if len(owners) > 1:
            for idx, o1 in enumerate(owners):
                for o2 in owners[idx + 1 :]:
                    k = tuple(sorted((o1.wall_candidate_id, o2.wall_candidate_id)))
                    if pair_lookup.get(k) is PhysicalEquivalenceClass.AMBIGUOUS_PHYSICAL_EQUIVALENCE:
                        return _HostBandResolution(
                            EvidenceResolutionStatus.CONFLICT,
                            (),
                            (
                                HOST_TWO_FACE_LINEAGE_AMBIGUOUS,
                                HOST_EQUIVALENCE_AMBIGUOUS,
                            ),
                        )
        by_group: dict[tuple[str, ...], list[PhysicalWallCandidateRecord]] = {}
        for record in owners:
            group = _equivalence_group_for(
                local_equivalence,
                record.wall_candidate_id,
                group_lookup=group_lookup,
            )
            by_group.setdefault(group, []).append(record)
        if len(by_group) != 1:
            return _HostBandResolution(
                EvidenceResolutionStatus.CONFLICT,
                (),
                (HOST_TWO_FACE_LINEAGE_AMBIGUOUS,),
            )
        group, members = next(iter(by_group.items()))
        chosen = sorted(members, key=lambda record: record.wall_candidate_id)[0]
        role_members.append(
            _RoleCandidate(
                offset=0.0,
                record=chosen,
                candidate_group=group,
            )
        )

    member_ids = tuple(
        sorted({member.record.wall_candidate_id for member in role_members})
    )
    identity_ids = tuple(
        sorted(
            {
                str(member.record.physical_identity.candidate_identity_id)
                for member in role_members
                if member.record.physical_identity.candidate_identity_id
            }
        )
    )
    groups = tuple(
        sorted(
            {
                tuple(sorted(member.candidate_group))
                for member in role_members
            }
        )
    )
    if len(member_ids) < 3 or len(groups) < 3 or not identity_ids:
        return abstain

    return _HostBandResolution(
        EvidenceResolutionStatus.CORROBORATED,
        (
            _HostBand(
                member_ids=member_ids,
                member_candidate_identity_ids=identity_ids,
                member_equivalence_groups=groups,
                center_offset=0.0,
            ),
        ),
        (TWO_FACE_SOURCE_LINEAGE_HOST_RESOLVED,),
    )


def _resolve_two_face_recessed_corner_return_lineage_host_from_records(
    opening_records: Sequence[SourceObservationRecord],
    wall_records: Sequence[PhysicalWallCandidateRecord],
    opening: Optional[_OpeningGeometry],
    equivalence: PhysicalWallEquivalenceResolution,
    source_lines_by_primitive: Mapping[str, Sequence[float]],
) -> _HostBandResolution:
    """Bind a recessed two-face doorway flanked on BOTH sides by 90-degree mitred corner returns.

    In recessed entries/alcoves, both opening jambs carry symmetric short reveal
    stubs that continue into short wall-return faces (whose outer and inner
    lengths differ by the wall thickness) turning in the same inward direction
    to meet two perpendicular corner-return W4 wall faces on each side. Every
    role must resolve to one unambiguous local W4 equivalence group; anything
    else abstains or fails closed on ambiguity.
    """
    abstain = _HostBandResolution(
        EvidenceResolutionStatus.ABSTAINED,
        (),
        (HOST_TWO_FACE_LINEAGE_UNMAPPED,),
    )
    if opening is None or not source_lines_by_primitive:
        return abstain
    stub_data = [
        data
        for record in opening_records
        if (line := _line(record)) is not None
        and (data := _source_line_axis_data(line, opening)) is not None
    ]
    left_stubs = [
        data
        for data in stub_data
        if -DEFAULT_GAP_SNAP_TOLERANCE_PT - _COORD_TOL <= data[0] < -_COORD_TOL
        and abs(data[1]) <= 1e-3
    ]
    right_stubs = [
        data
        for data in stub_data
        if abs(data[0] - opening.length) <= 1e-3
        and (
            opening.length + _COORD_TOL
            < data[1]
            <= opening.length + DEFAULT_GAP_SNAP_TOLERANCE_PT + _COORD_TOL
        )
    ]
    if len(left_stubs) != 2 or len(right_stubs) != 2:
        return abstain
    if (
        abs(left_stubs[0][0] - left_stubs[1][0]) > 1e-3
        or abs(right_stubs[0][1] - right_stubs[1][1]) > 1e-3
    ):
        return abstain
    left_outer = (left_stubs[0][0] + left_stubs[1][0]) / 2.0
    right_outer = (right_stubs[0][1] + right_stubs[1][1]) / 2.0

    thickness_tol = max(0.5, opening.thickness * 0.15)
    max_return_pt = max(12.0, opening.thickness * 4.0)
    side_returns: dict[tuple[str, str], list[tuple[float, float, float, float]]] = {
        ("left", "neg"): [],
        ("left", "pos"): [],
        ("right", "neg"): [],
        ("right", "pos"): [],
    }
    for _pid, line in _source_lines_beside_opening(source_lines_by_primitive, opening):
        data = _source_line_axis_data(line, opening)
        if data is None:
            continue
        p_lo, p_hi, offset = data
        if abs(offset) > opening.thickness + 0.5 or abs(offset) <= 0.1:
            continue
        seg_len = p_hi - p_lo
        if seg_len < 0.5 or seg_len > max_return_pt:
            continue
        sign = "neg" if offset < 0.0 else "pos"
        if p_lo < left_outer - 0.5 and abs(p_hi - left_outer) <= 0.25:
            p0, p1 = (float(line[0]), float(line[1])), (float(line[2]), float(line[3]))
            a0 = _project(p0, opening.origin, opening.axis)
            a1 = _project(p1, opening.origin, opening.axis)
            vx, vy = p0 if abs(a0 - p_lo) <= abs(a1 - p_lo) else p1
            side_returns[("left", sign)].append((vx, vy, left_outer - p_lo, offset))
        if p_hi > right_outer + 0.5 and abs(p_lo - right_outer) <= 0.25:
            p0, p1 = (float(line[0]), float(line[1])), (float(line[2]), float(line[3]))
            a0 = _project(p0, opening.origin, opening.axis)
            a1 = _project(p1, opening.origin, opening.axis)
            vx, vy = p0 if abs(a0 - p_hi) <= abs(a1 - p_hi) else p1
            side_returns[("right", sign)].append((vx, vy, p_hi - right_outer, offset))

    if any(not items for items in side_returns.values()):
        return abstain

    corner_specs: dict[tuple[str, str], tuple[float, float, float]] = {}
    turn_signs: set[float] = set()
    for side in ("left", "right"):
        neg_pick = max(side_returns[(side, "neg")], key=lambda item: item[2])
        pos_pick = max(side_returns[(side, "pos")], key=lambda item: item[2])
        if abs(abs(neg_pick[2] - pos_pick[2]) - opening.thickness) > thickness_tol:
            return abstain
        if abs(abs(pos_pick[3] - neg_pick[3]) - opening.thickness) > thickness_tol:
            return abstain
        if neg_pick[2] > pos_pick[2]:
            turn_sign = 1.0 if pos_pick[3] > neg_pick[3] else -1.0
        else:
            turn_sign = 1.0 if neg_pick[3] > pos_pick[3] else -1.0
        turn_signs.add(turn_sign)
        corner_specs[(side, "neg")] = (neg_pick[0], neg_pick[1], turn_sign)
        corner_specs[(side, "pos")] = (pos_pick[0], pos_pick[1], turn_sign)

    if len(turn_signs) != 1:
        return abstain

    endpoint_tol = 0.5
    min_cross_len = max(opening.thickness, 2.0)
    role_owner_lists: dict[tuple[str, str], tuple[PhysicalWallCandidateRecord, ...]] = {}
    for role_key, (vx, vy, turn_sign) in sorted(corner_specs.items()):
        pids: set[str] = set()
        for pid, line in source_lines_by_primitive.items():
            x0, y0, x1, y1 = float(line[0]), float(line[1]), float(line[2]), float(line[3])
            dx, dy = x1 - x0, y1 - y0
            seg_len = math.hypot(dx, dy)
            if seg_len < min_cross_len:
                continue
            axis_dot = abs((dx * opening.axis[0] + dy * opening.axis[1]) / seg_len)
            if axis_dot > 0.05:
                continue
            d0 = math.hypot(x0 - vx, y0 - vy)
            d1 = math.hypot(x1 - vx, y1 - vy)
            if min(d0, d1) > endpoint_tol:
                continue
            far_x, far_y = (x1, y1) if d0 <= d1 else (x0, y0)
            turn_proj = (far_x - vx) * opening.normal[0] + (far_y - vy) * opening.normal[1]
            if turn_proj * turn_sign >= min_cross_len * 0.9:
                pids.add(str(pid))
        if not pids:
            return abstain
        raw_owners = [
            (frozenset(pids & set(record.physical_identity.source_primitive_ids)), record)
            for record in wall_records
            if record.physical_identity.usable
            and record.physical_identity.candidate_identity_id
            and not record.wall_candidate.is_curved
            and "non_simple_chain_topology_fallback_ordering" not in record.wall_candidate.reason_codes
            and bool(pids & set(record.physical_identity.source_primitive_ids))
        ]
        owners = tuple(
            record
            for overlap, record in raw_owners
            if not any(other_overlap > overlap for other_overlap, _ in raw_owners)
        )
        if not owners:
            return abstain
        role_owner_lists[role_key] = owners

    local_records_by_id: dict[str, PhysicalWallCandidateRecord] = {}
    for owners in role_owner_lists.values():
        for record in owners:
            local_records_by_id[record.wall_candidate_id] = record
    local_wall_records = tuple(
        local_records_by_id[wall_id] for wall_id in sorted(local_records_by_id)
    )
    audit = equivalence.candidate_pair_audit
    local_equivalence = resolve_physical_wall_equivalence(
        tuple(record.physical_identity for record in local_wall_records),
        points_per_mm=None if audit is None else audit.verified_points_per_mm,
    )
    unsafe_ids = _unsafe_original_lineage_group_members(local_equivalence)
    group_lookup = _equivalence_group_lookup(local_equivalence)
    pair_lookup = _pair_lookup(local_equivalence)

    role_members: list[_RoleCandidate] = []
    for _role_key, owners in sorted(role_owner_lists.items()):
        if any(record.wall_candidate_id in unsafe_ids for record in owners):
            return _HostBandResolution(
                EvidenceResolutionStatus.CONFLICT,
                (),
                (HOST_TWO_FACE_LINEAGE_AMBIGUOUS, HOST_EQUIVALENCE_AMBIGUOUS),
            )
        if len(owners) > 1:
            for idx, o1 in enumerate(owners):
                for o2 in owners[idx + 1 :]:
                    k = tuple(sorted((o1.wall_candidate_id, o2.wall_candidate_id)))
                    if pair_lookup.get(k) is PhysicalEquivalenceClass.AMBIGUOUS_PHYSICAL_EQUIVALENCE:
                        return _HostBandResolution(
                            EvidenceResolutionStatus.CONFLICT,
                            (),
                            (HOST_TWO_FACE_LINEAGE_AMBIGUOUS, HOST_EQUIVALENCE_AMBIGUOUS),
                        )
        by_group: dict[tuple[str, ...], list[PhysicalWallCandidateRecord]] = {}
        for record in owners:
            group = _equivalence_group_for(
                local_equivalence,
                record.wall_candidate_id,
                group_lookup=group_lookup,
            )
            by_group.setdefault(group, []).append(record)
        if len(by_group) != 1:
            return _HostBandResolution(
                EvidenceResolutionStatus.CONFLICT,
                (),
                (HOST_TWO_FACE_LINEAGE_AMBIGUOUS,),
            )
        group, members = next(iter(by_group.items()))
        chosen = sorted(members, key=lambda record: record.wall_candidate_id)[0]
        role_members.append(
            _RoleCandidate(offset=0.0, record=chosen, candidate_group=group)
        )

    member_ids = tuple(sorted({m.record.wall_candidate_id for m in role_members}))
    identity_ids = tuple(
        sorted(
            {
                str(m.record.physical_identity.candidate_identity_id)
                for m in role_members
                if m.record.physical_identity.candidate_identity_id
            }
        )
    )
    groups = tuple(sorted({tuple(sorted(m.candidate_group)) for m in role_members}))
    if len(member_ids) < 4 or len(groups) < 4 or not identity_ids:
        return abstain

    return _HostBandResolution(
        EvidenceResolutionStatus.CORROBORATED,
        (
            _HostBand(
                member_ids=member_ids,
                member_candidate_identity_ids=identity_ids,
                member_equivalence_groups=groups,
                center_offset=0.0,
            ),
        ),
        (TWO_FACE_SOURCE_LINEAGE_HOST_RESOLVED,),
    )


def _resolve_two_face_lineage_host(
    authority: PhysicalOpeningAuthority,
    opening: PhysicalOpeningExistenceRecord,
    wall_records: Sequence[PhysicalWallCandidateRecord],
    equivalence: PhysicalWallEquivalenceResolution,
    *,
    geometry: Optional[_OpeningGeometry] = None,
    source_observation_ids: Sequence[str] = (),
    corner_wall_records: Optional[Sequence[PhysicalWallCandidateRecord]] = None,
    corner_source_observation_ids: Sequence[str] = (),
) -> Optional[_HostBandResolution]:
    if opening.structural_pattern != JAMB_BOUNDED_TWO_FACE_INTERRUPTION:
        return None
    visibility = authority.source_visibility_authority()
    if type(visibility) is not SourceVisibilityAuthority:
        return _HostBandResolution(
            EvidenceResolutionStatus.ABSTAINED,
            (),
            (HOST_TWO_FACE_LINEAGE_UNAVAILABLE,),
        )

    observations: list[SourceObservationRecord] = []
    for observation_id in opening.source_observation_ids:
        result = visibility.resolve_visible(
            ObservationSelector(
                document_id=opening.document_id,
                revision_id=opening.revision_id,
                source_sha256=opening.source_sha256,
                snapshot_id=opening.snapshot_id,
                observation_id=observation_id,
            )
        )
        if (
            result.status is not EvidenceResolutionStatus.CORROBORATED
            or result.observation is None
        ):
            return _HostBandResolution(
                EvidenceResolutionStatus.ABSTAINED,
                (),
                (HOST_TWO_FACE_LINEAGE_UNAVAILABLE,),
            )
        observations.append(result.observation)

    direct = _resolve_two_face_lineage_host_from_records(
        observations,
        wall_records,
        equivalence,
    )
    if (
        direct.status is not EvidenceResolutionStatus.ABSTAINED
        or HOST_TWO_FACE_LINEAGE_UNMAPPED not in direct.reason_codes
        or not source_observation_ids
    ):
        return direct
    native_lines = _authenticated_native_source_lines(
        authority,
        opening,
        source_observation_ids,
    )
    reveal_stub = _resolve_two_face_reveal_stub_flank_lineage_host_from_records(
        observations,
        wall_records,
        geometry,
        equivalence,
        native_lines,
    )
    if (
        reveal_stub.status is not EvidenceResolutionStatus.ABSTAINED
        or HOST_TWO_FACE_LINEAGE_UNMAPPED not in reveal_stub.reason_codes
    ):
        return reveal_stub
    corner_obs_ids = corner_source_observation_ids or source_observation_ids
    corner_native_lines = (
        native_lines
        if corner_obs_ids is source_observation_ids
        else _authenticated_native_source_lines(
            authority,
            opening,
            corner_obs_ids,
        )
    )
    scope_records = corner_wall_records if corner_wall_records is not None else wall_records
    if scope_records is not wall_records:
        stepped_reveal_stub = _resolve_two_face_reveal_stub_flank_lineage_host_from_records(
            observations,
            scope_records,
            geometry,
            equivalence,
            corner_native_lines,
            require_stepped_reveal_stub=True,
        )
        if (
            stepped_reveal_stub.status is not EvidenceResolutionStatus.ABSTAINED
            or HOST_TWO_FACE_LINEAGE_UNMAPPED not in stepped_reveal_stub.reason_codes
        ):
            return stepped_reveal_stub
    mitred = _resolve_two_face_mitred_corner_return_lineage_host_from_records(
        observations,
        scope_records,
        geometry,
        equivalence,
        corner_native_lines,
    )
    if (
        mitred.status is not EvidenceResolutionStatus.ABSTAINED
        or HOST_TWO_FACE_LINEAGE_UNMAPPED not in mitred.reason_codes
    ):
        return mitred
    return _resolve_two_face_recessed_corner_return_lineage_host_from_records(
        observations,
        scope_records,
        geometry,
        equivalence,
        corner_native_lines,
    )


def _resolve_generic_gap_lineage_host(
    authority: PhysicalOpeningAuthority,
    opening: PhysicalOpeningExistenceRecord,
    wall_records: Sequence[PhysicalWallCandidateRecord],
    equivalence: PhysicalWallEquivalenceResolution,
) -> Optional[_HostBandResolution]:
    if opening.structural_pattern not in GENERIC_GAP_HOST_PATTERNS:
        return None
    visibility = authority.source_visibility_authority()
    if type(visibility) is not SourceVisibilityAuthority:
        return _HostBandResolution(
            EvidenceResolutionStatus.ABSTAINED,
            (),
            (HOST_GAP_LINEAGE_UNAVAILABLE,),
        )
    observations: list[SourceObservationRecord] = []
    for observation_id in opening.source_observation_ids:
        result = visibility.resolve_visible(
            ObservationSelector(
                document_id=opening.document_id,
                revision_id=opening.revision_id,
                source_sha256=opening.source_sha256,
                snapshot_id=opening.snapshot_id,
                observation_id=observation_id,
            )
        )
        if (
            result.status is not EvidenceResolutionStatus.CORROBORATED
            or result.observation is None
        ):
            return _HostBandResolution(
                EvidenceResolutionStatus.ABSTAINED,
                (),
                (HOST_GAP_LINEAGE_UNAVAILABLE,),
            )
        observations.append(result.observation)
    return _resolve_gap_lineage_host_from_records(
        observations,
        wall_records,
        equivalence,
    )


def _opening_geometry(
    authority: PhysicalOpeningAuthority,
    opening: PhysicalOpeningExistenceRecord,
) -> Optional[_OpeningGeometry]:
    if opening.structural_pattern in RASTER_WALL_BAND_HOST_PATTERNS:
        bbox = opening.aperture_bbox_pt
        if bbox is None or len(bbox) != 4:
            return None
        try:
            x0, y0, x1, y1 = (float(value) for value in bbox)
        except (TypeError, ValueError):
            return None
        if not all(math.isfinite(value) for value in (x0, y0, x1, y1)):
            return None
        width = x1 - x0
        height = y1 - y0
        if width <= _COORD_TOL or height <= _COORD_TOL:
            return None

        # G17 proves framed raster openings only when the aperture span is at
        # least twice the local wall thickness. Recheck that invariant here so
        # the sealed bbox can recover orientation without nearest-wall or
        # caller-supplied geometry.
        if width > height + _COORD_TOL:
            if width + _COORD_TOL < 2.0 * height:
                return None
            return _OpeningGeometry(
                origin=(x0, (y0 + y1) / 2.0),
                axis=(1.0, 0.0),
                normal=(0.0, 1.0),
                length=width,
                thickness=height,
            )
        if height > width + _COORD_TOL:
            if height + _COORD_TOL < 2.0 * width:
                return None
            return _OpeningGeometry(
                origin=((x0 + x1) / 2.0, y0),
                axis=(0.0, 1.0),
                normal=(-1.0, 0.0),
                length=height,
                thickness=width,
            )
        return None

    visibility = authority.source_visibility_authority()
    if type(visibility) is not SourceVisibilityAuthority:
        return None
    records: list[SourceObservationRecord] = []
    for observation_id in opening.source_observation_ids:
        result = visibility.resolve_visible(
            ObservationSelector(
                document_id=opening.document_id,
                revision_id=opening.revision_id,
                source_sha256=opening.source_sha256,
                snapshot_id=opening.snapshot_id,
                observation_id=observation_id,
            )
        )
        if (
            result.status is not EvidenceResolutionStatus.CORROBORATED
            or result.observation is None
        ):
            return None
        records.append(result.observation)
    if opening.structural_pattern == GAP_CORROBORATED_WINDOW_JAMB_PAIR:
        return _window_jamb_pair_geometry(records)
    if len(records) != 6:
        return None

    precise = getattr(authority, "_angled_opening_precision_shadow", False) is True
    tolerance = (source_coordinate_tolerance([line for line in map(_line, records) if line is not None], floor=_COORD_TOL)
                 if precise else None)
    if tolerance is not None and all(line is not None and near_axis(line, tolerance) for line in map(_line, records)):
        tolerance = None  # axis-aligned openings keep the historical geometry
    gap_limit = _COORD_TOL if tolerance is None else 4.0 * tolerance

    breaks: list[tuple[Point, Point, Point]] = []
    for index, first_record in enumerate(records):
        first = _line(first_record)
        if first is None:
            return None
        for second_record in records[index + 1 :]:
            second = _line(second_record)
            if second is None or not _collinear(first, second, tolerance):
                continue
            axis = _canonical_unit(first)
            assert axis is not None
            first_iv = _scalar_interval(first, axis)
            second_iv = _scalar_interval(second, axis)
            if first_iv[0] <= second_iv[0]:
                left, left_iv, right, right_iv = first, first_iv, second, second_iv
            else:
                left, left_iv, right, right_iv = second, second_iv, first, first_iv
            if right_iv[0] - left_iv[1] <= gap_limit:
                continue
            start = _point_at_scalar(left, axis, left_iv[1])
            end = _point_at_scalar(right, axis, right_iv[0])
            if start is not None and end is not None:
                breaks.append((axis, start, end))

    candidates: list[_OpeningGeometry] = []
    for index, (axis, start_a, end_a) in enumerate(breaks):
        for axis_b, start_b, end_b in breaks[index + 1 :]:
            if abs(abs(axis[0] * axis_b[0] + axis[1] * axis_b[1]) - 1.0) > _COORD_TOL:
                continue
            a0 = start_a[0] * axis[0] + start_a[1] * axis[1]
            a1 = end_a[0] * axis[0] + end_a[1] * axis[1]
            b0 = start_b[0] * axis[0] + start_b[1] * axis[1]
            b1 = end_b[0] * axis[0] + end_b[1] * axis[1]
            if abs(a0 - b0) > gap_limit or abs(a1 - b1) > gap_limit:
                continue
            normal = (-axis[1], axis[0])
            thickness = abs(
                (start_b[0] - start_a[0]) * normal[0]
                + (start_b[1] - start_a[1]) * normal[1]
            )
            if thickness <= _COORD_TOL:
                continue
            start_mid = (
                (start_a[0] + start_b[0]) / 2.0,
                (start_a[1] + start_b[1]) / 2.0,
            )
            end_mid = (
                (end_a[0] + end_b[0]) / 2.0,
                (end_a[1] + end_b[1]) / 2.0,
            )
            length = math.hypot(end_mid[0] - start_mid[0], end_mid[1] - start_mid[1])
            if length <= _COORD_TOL:
                continue
            candidates.append(
                _OpeningGeometry(
                    origin=start_mid,
                    axis=axis,
                    normal=normal,
                    length=length,
                    thickness=thickness,
                )
            )
    if len(candidates) != 1:
        return None
    return candidates[0]


def _candidate_axis_data(
    record: PhysicalWallCandidateRecord,
    opening: _OpeningGeometry,
) -> Optional[tuple[float, float, float]]:
    wall = record.wall_candidate
    if wall.is_curved or len(wall.centerline_pts) < 2:
        return None
    if "non_simple_chain_topology_fallback_ordering" in wall.reason_codes:
        return None
    points = tuple((float(x), float(y)) for x, y in wall.centerline_pts)
    if any(not (math.isfinite(x) and math.isfinite(y)) for x, y in points):
        return None
    line = (points[0][0], points[0][1], points[-1][0], points[-1][1])
    unit = _canonical_unit(line)
    if unit is None or abs(_cross(unit, opening.axis)) > _PARALLEL_TOL:
        return None
    for start, end in zip(points, points[1:]):
        segment_unit = _canonical_unit((start[0], start[1], end[0], end[1]))
        if segment_unit is None or abs(_cross(segment_unit, opening.axis)) > _PARALLEL_TOL:
            return None
    along = tuple(_project(point, opening.origin, opening.axis) for point in points)
    offsets = tuple(_project(point, opening.origin, opening.normal) for point in points)
    if max(offsets) - min(offsets) > DEFAULT_GAP_SNAP_TOLERANCE_PT:
        return None
    return (min(along), max(along), sum(offsets) / len(offsets))


def _host_roles_from_axis_data(
    data: Optional[tuple[float, float, float]],
    opening: _OpeningGeometry,
    *,
    end_tolerance: float | None = None,
) -> tuple[str, ...]:
    if data is None:
        return ()
    along_min, along_max, offset = data
    proximity_limit = max(24.0, opening.thickness * 3.0)
    if abs(offset) > proximity_limit:
        return ()
    edge_tol = max(0.5, min(2.0, opening.length * 0.02))
    # A caller may allow the wall END more slack; the extension beyond the opening keeps the edge tolerance.
    end_tol = edge_tol if end_tolerance is None else max(edge_tol, end_tolerance)
    roles: list[str] = []
    if along_min < -edge_tol and abs(along_max) <= end_tol:
        roles.append("left")
    if (
        along_max > opening.length + edge_tol
        and abs(along_min - opening.length) <= end_tol
    ):
        roles.append("right")
    return tuple(roles)


def _source_straight_axis_data(
    record: PhysicalWallCandidateRecord,
    opening: _OpeningGeometry,
    source_lines: Mapping[str, Sequence[float]],
) -> tuple[float, float, float] | None:
    """Axis data for a wall that leans only by snap jogs around ONE authenticated straight source line.

    The wall must come from that single source line, run one way along it within its length, and keep every point
    within the endpoint snap tolerance of it. The offset is the source line's, the extent the wall's."""
    wall = record.wall_candidate
    primitive_ids = tuple(record.physical_identity.source_primitive_ids)
    if (wall.is_curved or len(primitive_ids) != 1 or len(wall.centerline_pts) < 2
            or "non_simple_chain_topology_fallback_ordering" in wall.reason_codes):
        return None
    line = source_lines.get(str(primitive_ids[0]))
    data = None if line is None else _source_line_axis_data(line, opening)
    if data is None:
        return None
    lo, hi, offset = data
    along = [_project(point, opening.origin, opening.axis) for point in wall.centerline_pts]
    cross = [_project(point, opening.origin, opening.normal) for point in wall.centerline_pts]
    snap = DEFAULT_GAP_SNAP_TOLERANCE_PT + _COORD_TOL
    steps = [b - a for a, b in pairwise(along)]
    if (min(steps) < -_COORD_TOL and max(steps) > _COORD_TOL
            or any(abs(c - offset) > snap for c in cross) or lo > min(along) + snap or hi < max(along) - snap):
        return None
    return (min(along), max(along), offset)


def _cross_axis_data(
    record: PhysicalWallCandidateRecord,
    opening: _OpeningGeometry,
) -> tuple[float, float, float] | None:
    """(position along the opening axis, from, to across it) of a straight wall crossing the axis."""
    wall = record.wall_candidate
    if (wall.is_curved or len(wall.centerline_pts) < 2
            or "non_simple_chain_topology_fallback_ordering" in wall.reason_codes):
        return None
    points = tuple((float(x), float(y)) for x, y in wall.centerline_pts)
    along = [_project(point, opening.origin, opening.axis) for point in points]
    across = [_project(point, opening.origin, opening.normal) for point in points]
    if max(along) - min(along) > DEFAULT_GAP_SNAP_TOLERANCE_PT:
        return None
    for start, end in pairwise(points):
        unit = _canonical_unit((*start, *end))
        if unit is None or abs(_cross(unit, opening.normal)) > _PARALLEL_TOL:
            return None
    return sum(along) / len(along), min(across), max(across)


def resolve_native_corner_jamb_host_candidate(
    records: Sequence[PhysicalWallCandidateRecord],
    opening: _OpeningGeometry,
    equivalence: PhysicalWallEquivalenceResolution,
) -> NativeCornerJambCandidate:
    """A door at a corner (MAX 7244721804), from source-owned wall candidates only, report only.

    Exactly one side has host faces, and they are one face pair at the opening thickness. The other jamb is closed by
    exactly one cross wall, a near face on the jamb and a far face a wall's width beyond it, both spanning the whole
    opening band. No wall runs through the aperture, no second wall crosses it, and the faces use their own source
    primitives. Anything else abstains. A gap shorter than the wall is thick is a drawing break, not a doorway."""
    def abstain(*reasons: str) -> NativeCornerJambCandidate:
        return NativeCornerJambCandidate(EvidenceResolutionStatus.ABSTAINED, reasons)

    snap = DEFAULT_GAP_SNAP_TOLERANCE_PT + _COORD_TOL
    edge_tol = max(0.5, min(2.0, opening.length * 0.02))
    axis_tol = max(0.5, opening.thickness * 0.05)
    thickness_tol = max(0.75, opening.thickness * 0.15)
    if opening.length < opening.thickness:
        return abstain("corner_gap_shorter_than_wall_thickness")
    raw: dict[str, list[tuple[float, PhysicalWallCandidateRecord]]] = {"left": [], "right": []}
    for record in records:
        data = _candidate_axis_data(record, opening)
        for role in _host_roles_from_axis_data(data, opening):
            raw[role].append((data[2], record))
    if bool(raw["left"]) == bool(raw["right"]):
        return abstain("corner_needs_wall_faces_on_exactly_one_side")
    side = "left" if raw["left"] else "right"
    status, faces, reasons = _normalize_role_candidates(raw[side], equivalence, axis_tol)
    if status is not EvidenceResolutionStatus.CORROBORATED:
        return abstain(*reasons)
    pairs = [(a, b) for index, a in enumerate(faces) for b in faces[index + 1:]
             if abs(abs(b.offset - a.offset) - opening.thickness) <= thickness_tol
             and abs((a.offset + b.offset) / 2.0) <= max(snap, thickness_tol)]
    if len(pairs) != 1:
        return abstain("corner_face_pair_not_unique")
    pair = pairs[0]
    low, high = sorted(face.offset for face in pair)
    edge, outward = (opening.length, 1.0) if side == "left" else (0.0, -1.0)
    near: list[tuple[float, PhysicalWallCandidateRecord]] = []
    far: list[tuple[float, PhysicalWallCandidateRecord]] = []
    for record in records:
        data = _candidate_axis_data(record, opening)
        if data is not None:
            along_min, along_max, offset = data
            if along_max > snap and along_min < opening.length - snap and low - snap <= offset <= high + snap:
                return abstain("corner_aperture_crossed_by_wall")
            continue
        cross = _cross_axis_data(record, opening)
        if cross is None:
            continue
        position, across_min, across_max = cross
        spans = across_min <= low + snap and across_max >= high - snap
        beyond = (position - edge) * outward
        if -(opening.length - snap) < beyond < -snap and across_min < high - snap and across_max > low + snap:
            return abstain("corner_second_wall_crosses_aperture")
        if not spans:
            continue
        if abs(beyond) <= edge_tol:
            near.append((beyond, record))
        elif max(edge_tol, _CORNER_CROSS_MIN_PT) <= beyond <= _CORNER_CROSS_MAX_PT:
            far.append((beyond, record))
    cross_faces = []
    for group in (near, far):
        status, normalized, reasons = _normalize_role_candidates(group, equivalence, axis_tol)
        if status is not EvidenceResolutionStatus.CORROBORATED:
            return abstain(*reasons)
        if len(normalized) != 1:
            return abstain("corner_cross_wall_not_unique")
        cross_faces.append(normalized[0])
    members = [face.record for face in pair] + [face.record for face in cross_faces]
    if len({record.wall_candidate_id for record in members}) != 4:
        return abstain("corner_faces_not_distinct")
    primitives = [set(record.physical_identity.source_primitive_ids) for record in members]
    if any(not ids for ids in primitives) or any(
            primitives[i] & primitives[j] for i in range(4) for j in range(i + 1, 4)):
        return abstain("corner_faces_share_or_lack_source_primitives")
    return NativeCornerJambCandidate(
        EvidenceResolutionStatus.CANDIDATE,
        (NATIVE_CORNER_JAMB_HOST_CANDIDATE,),
        present_side=side,
        face_wall_ids=tuple(sorted(record.wall_candidate_id for record in members[:2])),
        cross_wall_ids=tuple(sorted(record.wall_candidate_id for record in members[2:])),
    )


def _candidate_host_roles(
    record: PhysicalWallCandidateRecord,
    opening: _OpeningGeometry,
    *,
    end_tolerance: float | None = None,
) -> tuple[str, ...]:
    return _host_roles_from_axis_data(
        _candidate_axis_data(record, opening),
        opening,
        end_tolerance=end_tolerance,
    )


def _excluded_boundary_primitive_axis_data(
    primitive: ExcludedBoundaryPrimitive,
    opening: _OpeningGeometry,
) -> Optional[tuple[float, float, float]]:
    try:
        first = (float(primitive.x1), float(primitive.y1))
        second = (float(primitive.x2), float(primitive.y2))
    except (TypeError, ValueError):
        return None
    if not all(math.isfinite(value) for point in (first, second) for value in point):
        return None
    unit = _canonical_unit((first[0], first[1], second[0], second[1]))
    if unit is None or abs(_cross(unit, opening.axis)) > _PARALLEL_TOL:
        return None
    along = (
        _project(first, opening.origin, opening.axis),
        _project(second, opening.origin, opening.axis),
    )
    offsets = (
        _project(first, opening.origin, opening.normal),
        _project(second, opening.origin, opening.normal),
    )
    if abs(offsets[1] - offsets[0]) > DEFAULT_GAP_SNAP_TOLERANCE_PT:
        return None
    return (min(along), max(along), sum(offsets) / 2.0)


def _axis_data_locally_spans_opening(
    data: Optional[tuple[float, float, float]],
    opening: _OpeningGeometry,
    *,
    edge_tol: float,
) -> bool:
    if data is None:
        return False
    along_min, along_max, offset = data
    cross_limit = (
        opening.thickness / 2.0
        + _RASTER_WHOLE_WALL_CENTER_TOL_PT
        + _COORD_TOL
    )
    return (
        along_min <= edge_tol
        and along_max >= opening.length - edge_tol
        and abs(offset) <= cross_limit
    )


def _raster_whole_wall_axis_data_is_role(
    data: Optional[tuple[float, float, float]],
    opening: _OpeningGeometry,
) -> bool:
    if data is None:
        return False
    along_min, along_max, offset = data
    edge_tol = max(0.5, min(2.0, opening.length * 0.02))
    # This shortcut requires the W4 centerline to equal the G17 band center.
    # A candidate elsewhere inside a thick wall band is a different claim.
    cross_limit = _RASTER_WHOLE_WALL_CENTER_TOL_PT + _COORD_TOL
    return (
        along_min < -edge_tol
        and along_max > opening.length + edge_tol
        and abs(offset) <= cross_limit
    )


def _excluded_boundary_primitive_host_roles(
    primitive: ExcludedBoundaryPrimitive,
    opening: _OpeningGeometry,
    *,
    include_spanning_raster_candidates: bool = False,
) -> tuple[str, ...]:
    data = _excluded_boundary_primitive_axis_data(primitive, opening)
    roles = list(_host_roles_from_axis_data(data, opening))
    if include_spanning_raster_candidates:
        edge_tol = max(0.5, min(2.0, opening.length * 0.02))
        if _raster_whole_wall_axis_data_is_role(data, opening):
            roles.append("raster_whole")
        elif _axis_data_locally_spans_opening(
            data,
            opening,
            edge_tol=edge_tol,
        ):
            # Conservative counterpart of the source-primitive local-span
            # fallback. An excluded structural primitive cannot be allowed to
            # occupy the same aperture band merely because it never became W4.
            roles.append("raster_span")
    return tuple(dict.fromkeys(roles))


def _candidate_is_definitely_orientation_incompatible(
    record: PhysicalWallCandidateRecord,
    opening: _OpeningGeometry,
) -> bool:
    """Positive proof that one source wall path cannot be this straight host band.

    This predicate is intentionally narrower than _candidate_axis_data(). It
    returns True only when the producer-owned centerline is otherwise
    trustworthy/evaluable and its orientation is positively incompatible with
    the sealed opening axis. Curved, non-simple, degenerate, non-finite, or
    otherwise incomplete geometry remains unknown and must stay fail-closed.
    """

    wall = record.wall_candidate
    if (
        wall.is_curved
        or len(wall.centerline_pts) < 2
        or "non_simple_chain_topology_fallback_ordering" in wall.reason_codes
    ):
        return False

    points = tuple((float(x), float(y)) for x, y in wall.centerline_pts)
    if any(
        not (math.isfinite(x) and math.isfinite(y))
        for x, y in points
    ):
        return False

    line_unit = _canonical_unit(
        (points[0][0], points[0][1], points[-1][0], points[-1][1])
    )
    segment_units = tuple(
        _canonical_unit((start[0], start[1], end[0], end[1]))
        for start, end in zip(points, points[1:])
    )
    if line_unit is None or any(unit is None for unit in segment_units):
        return False

    return (
        abs(_cross(line_unit, opening.axis)) > _PARALLEL_TOL
        or any(
            abs(_cross(unit, opening.axis)) > _PARALLEL_TOL
            for unit in segment_units
            if unit is not None
        )
    )


def _candidate_could_affect_opening_local_band(
    record: PhysicalWallCandidateRecord,
    opening: _OpeningGeometry,
) -> Optional[bool]:
    """Whether one evaluable wall path can participate in this opening's band.

    This is not a wall-identity classifier. It narrows only the opening-local
    contamination proposition after global equivalence has conservatively kept
    an independent-provenance pair AMBIGUOUS because physical scale is absent.

    A locally relevant representation must be parallel to the sealed opening,
    overlap/touch the aperture run, and lie inside the wall band already proved
    by the opening's own jamb geometry. Non-evaluable geometry returns None so
    callers remain fail-closed.
    """

    data = _candidate_axis_data(record, opening)
    if data is None:
        # Orientation mismatch is not missing information: for an otherwise
        # trustworthy straight-chain representation it positively proves that
        # this wall cannot participate in the opening's source-proven straight
        # host band. All other non-evaluable geometry remains unknown.
        if _candidate_is_definitely_orientation_incompatible(record, opening):
            return False
        return None
    along_min, along_max, offset = data
    edge_tol = max(0.5, min(2.0, opening.length * 0.02))
    cross_limit = (
        opening.thickness / 2.0
        + DEFAULT_GAP_SNAP_TOLERANCE_PT
        + _COORD_TOL
    )
    return (
        along_min <= opening.length + edge_tol
        and along_max >= -edge_tol
        and abs(offset) <= cross_limit
    )


def _identities_share_opening_local_ambiguity_evidence(
    left: PhysicalWallCandidateRecord,
    right: PhysicalWallCandidateRecord,
) -> bool:
    """Positive immutable evidence that remote ambiguity must still propagate."""

    left_identity = left.physical_identity
    right_identity = right.physical_identity
    left_sources = {
        str(value)
        for value in left_identity.source_primitive_ids
        if str(value).strip()
    }
    right_sources = {
        str(value)
        for value in right_identity.source_primitive_ids
        if str(value).strip()
    }
    if left_sources & right_sources:
        return True

    left_candidate_identity = str(
        left_identity.candidate_identity_id or ""
    ).strip()
    right_candidate_identity = str(
        right_identity.candidate_identity_id or ""
    ).strip()
    if (
        left_candidate_identity
        and left_candidate_identity == right_candidate_identity
    ):
        return True

    return (
        left_identity.path_fingerprint is not None
        and left_identity.path_fingerprint
        == right_identity.path_fingerprint
    )


def _build_local_boundary_scope_invariant_index(
    wall_result: PhysicalWallCandidateScopeResult,
) -> Optional[_LocalBoundaryScopeInvariantIndex]:
    """Index immutable boundary/equivalence facts once for one sealed wall scope."""

    evaluation = wall_result.boundary_evaluation
    equivalence = wall_result.equivalence
    if (
        evaluation is None
        or evaluation.status != BOUNDARY_EVALUATION_EVALUATED
        or equivalence is None
    ):
        return None

    records_by_id = {
        str(record.wall_candidate_id): record for record in wall_result.records
    }
    evaluated_ids = frozenset(
        str(value) for value in evaluation.evaluated_wall_candidate_ids
    )
    tainted_ids = frozenset(
        str(value) for value in evaluation.boundary_tainted_wall_candidate_ids
    )
    clean_ids = evaluated_ids - tainted_ids
    unsafe_ids = frozenset(set(records_by_id) - set(clean_ids))

    unsafe_group_bridge_member_ids: set[str] = set()
    for group in equivalence.equivalence_groups:
        members = {str(value) for value in group}
        if members & unsafe_ids:
            unsafe_group_bridge_member_ids.update(members)

    unsafe_equivalence_neighbors: dict[str, list[tuple[str, str]]] = {}
    same_value = PhysicalEquivalenceClass.SAME_PHYSICAL_WALL.value
    ambiguous_value = (
        PhysicalEquivalenceClass.AMBIGUOUS_PHYSICAL_EQUIVALENCE.value
    )
    for left, right, raw_classification in equivalence.pair_classifications:
        classification = str(raw_classification)
        if classification not in {same_value, ambiguous_value}:
            continue
        left_id = str(left)
        right_id = str(right)
        if left_id in unsafe_ids:
            unsafe_equivalence_neighbors.setdefault(right_id, []).append(
                (left_id, classification)
            )
        if right_id in unsafe_ids:
            unsafe_equivalence_neighbors.setdefault(left_id, []).append(
                (right_id, classification)
            )

    return _LocalBoundaryScopeInvariantIndex(
        records_by_id=MappingProxyType(dict(records_by_id)),
        evaluated_ids=evaluated_ids,
        tainted_ids=tainted_ids,
        unsafe_ids=unsafe_ids,
        unsafe_group_bridge_member_ids=frozenset(
            unsafe_group_bridge_member_ids
        ),
        unsafe_equivalence_neighbors=MappingProxyType(
            {
                wall_id: tuple(rows)
                for wall_id, rows in unsafe_equivalence_neighbors.items()
            }
        ),
    )


def _candidate_locally_participates_in_two_face_band(
    record: PhysicalWallCandidateRecord,
    opening: _OpeningGeometry,
) -> bool:
    identity = record.physical_identity
    wall = record.wall_candidate
    if (
        not identity.usable
        or not identity.candidate_identity_id
        or not any(str(v).strip() for v in identity.source_primitive_ids)
        or wall.is_curved
        or len(wall.centerline_pts) < 2
        or "non_simple_chain_topology_fallback_ordering" in wall.reason_codes
    ):
        return False
    points = wall.centerline_pts
    line = (points[0][0], points[0][1], points[-1][0], points[-1][1])
    unit = _canonical_unit(line)
    if unit is None or abs(_cross(unit, opening.axis)) > _PARALLEL_TOL:
        return False
    snap_tol = DEFAULT_GAP_SNAP_TOLERANCE_PT + _COORD_TOL
    of0 = _project(points[0], opening.origin, opening.normal)
    if abs(of0) > opening.thickness + snap_tol + 5.0:
        return False
    for start, end in zip(points, points[1:]):
        al0 = _project(start, opening.origin, opening.axis)
        al1 = _project(end, opening.origin, opening.axis)
        of0 = _project(start, opening.origin, opening.normal)
        of1 = _project(end, opening.origin, opening.normal)
        s_lo, s_hi = min(al0, al1), max(al0, al1)
        if s_hi - s_lo <= abs(of1 - of0) or abs(of1 - of0) > snap_tol:
            continue
        s_off = (of0 + of1) / 2.0
        if abs(s_off) > opening.thickness + snap_tol:
            continue
        if s_lo < -0.5 and (abs(s_hi) <= snap_tol or s_hi >= opening.length - 0.5):
            return True
        if s_hi > opening.length + 0.5 and (
            abs(s_lo - opening.length) <= snap_tol or s_lo <= 0.5
        ):
            return True
    return False


def _local_boundary_clean_host_scope(
    wall_result: PhysicalWallCandidateScopeResult,
    opening: _OpeningGeometry,
    *,
    include_spanning_raster_candidates: bool = False,
    include_two_face_flank_candidates: bool = False,
    invariant_index: Optional[_LocalBoundaryScopeInvariantIndex] = None,
) -> tuple[Optional[_LocalHostScope], tuple[str, ...]]:
    """Prove one opening's host search locally closed without promoting global scope.

    The ordinary local universe is the exact left/right host-role population.
    Raster-framed openings additionally keep every candidate that can enter
    either sealed raster fallback: the exact whole-wall role used by
    _resolve_raster_whole_wall_host, or a usable source-lineaged candidate whose
    own local chain spans the aperture for source-primitive resolution. This is
    candidate-universe preservation, not nearest-wall inference.

    Page-wide wall equivalence intentionally keeps unscaled independent
    parallel paths AMBIGUOUS because their physical separation is unknown.
    For this narrower proposition, such ambiguity propagates unsafe boundary
    evidence only when positive immutable identity evidence links the pair or
    the unsafe geometry can actually participate in the source-proven opening
    wall band. Positive SAME always blocks.
    """
    if (
        wall_result.status is not EvidenceResolutionStatus.CORROBORATED
        or wall_result.scope_complete is True
        or not wall_result.records
        or wall_result.equivalence is None
        or wall_result.boundary_evaluation is None
        or wall_result.boundary_evaluation.status != BOUNDARY_EVALUATION_EVALUATED
    ):
        return None, (HOST_LOCAL_BOUNDARY_SCOPE_UNAVAILABLE,)

    evaluation = wall_result.boundary_evaluation
    index = invariant_index or _build_local_boundary_scope_invariant_index(
        wall_result
    )
    if index is None:
        return None, (HOST_LOCAL_BOUNDARY_SCOPE_UNAVAILABLE,)
    records_by_id = index.records_by_id
    edge_tol = max(0.5, min(2.0, opening.length * 0.02))
    relevant_ids = {
        wall_id
        for wall_id, record in records_by_id.items()
        if (
            _candidate_host_roles(record, opening)
            or (
                include_spanning_raster_candidates
                and (
                    _raster_whole_wall_role_data(record, opening) is not None
                    or (
                        record.physical_identity.usable
                        and bool(record.physical_identity.candidate_identity_id)
                        and bool(
                            tuple(
                                value
                                for value in record.physical_identity.source_primitive_ids
                                if str(value).strip()
                            )
                        )
                        and _candidate_locally_owns_opening_span(
                            record,
                            opening,
                            edge_tol=edge_tol,
                        )
                    )
                )
            )
            or (
                include_two_face_flank_candidates
                and _candidate_locally_participates_in_two_face_band(
                    record,
                    opening,
                )
            )
        )
    }
    if not relevant_ids:
        return None, (
            HOST_LOCAL_BOUNDARY_SCOPE_UNAVAILABLE,
            "no_local_host_wall_candidates",
        )

    evaluated_ids = index.evaluated_ids
    tainted_ids = index.tainted_ids
    unevaluated_relevant = relevant_ids - evaluated_ids
    tainted_relevant = relevant_ids & tainted_ids
    if unevaluated_relevant:
        return None, (
            HOST_LOCAL_BOUNDARY_SCOPE_UNAVAILABLE,
            "host_relevant_wall_boundary_unevaluated",
        )
    if tainted_relevant:
        return None, (
            HOST_LOCAL_BOUNDARY_SCOPE_UNAVAILABLE,
            "host_relevant_wall_boundary_tainted",
        )

    if any(
        _excluded_boundary_primitive_host_roles(
            primitive,
            opening,
            include_spanning_raster_candidates=include_spanning_raster_candidates,
        )
        for primitive in evaluation.excluded_boundary_primitives
    ):
        return None, (
            HOST_LOCAL_BOUNDARY_SCOPE_UNAVAILABLE,
            "host_relevant_excluded_boundary_primitive",
        )

    equivalence = wall_result.equivalence
    unsafe_ids = index.unsafe_ids

    if relevant_ids & index.unsafe_group_bridge_member_ids:
        return None, (
            HOST_LOCAL_BOUNDARY_SCOPE_UNAVAILABLE,
            "host_equivalence_bridges_unsafe_boundary_evidence",
        )

    # The global equivalence ledger is immutable for this wall scope. Inspect
    # only SAME/AMBIGUOUS neighbours that are already proven unsafe instead of
    # rescanning every pair classification for every physical opening.
    for relevant_id in sorted(relevant_ids):
        relevant_record = records_by_id.get(relevant_id)
        if relevant_record is None:
            return None, (
                HOST_LOCAL_BOUNDARY_SCOPE_UNAVAILABLE,
                "host_equivalence_bridges_unsafe_boundary_evidence",
            )
        for unsafe_id, classification in index.unsafe_equivalence_neighbors.get(
            relevant_id, ()
        ):
            unsafe_record = records_by_id.get(unsafe_id)
            if unsafe_record is None:
                return None, (
                    HOST_LOCAL_BOUNDARY_SCOPE_UNAVAILABLE,
                    "host_equivalence_bridges_unsafe_boundary_evidence",
                )

            # Positive SAME remains globally authoritative and always carries
            # unsafe boundary evidence into the opening-local proposition.
            if classification == PhysicalEquivalenceClass.SAME_PHYSICAL_WALL.value:
                return None, (
                    HOST_LOCAL_BOUNDARY_SCOPE_UNAVAILABLE,
                    "host_equivalence_bridges_unsafe_boundary_evidence",
                )

            # Global AMBIGUOUS remains fail-closed when immutable identity links
            # the pair or the unsafe geometry can occupy this opening's band.
            if _identities_share_opening_local_ambiguity_evidence(
                relevant_record,
                unsafe_record,
            ):
                return None, (
                    HOST_LOCAL_BOUNDARY_SCOPE_UNAVAILABLE,
                    "host_equivalence_bridges_unsafe_boundary_evidence",
                )
            local_effect = _candidate_could_affect_opening_local_band(
                unsafe_record,
                opening,
            )
            if local_effect is not False:
                return None, (
                    HOST_LOCAL_BOUNDARY_SCOPE_UNAVAILABLE,
                    "host_equivalence_bridges_unsafe_boundary_evidence",
                )

    local_records = tuple(
        records_by_id[wall_id] for wall_id in sorted(relevant_ids)
    )
    audit = equivalence.candidate_pair_audit
    filtered_equivalence = resolve_physical_wall_equivalence(
        tuple(record.physical_identity for record in local_records),
        points_per_mm=None if audit is None else audit.verified_points_per_mm,
    )
    return (
        _LocalHostScope(
            records=local_records,
            equivalence=filtered_equivalence,
            source_observation_ids=tuple(wall_result.source_observation_ids),
        ),
        (HOST_LOCAL_BOUNDARY_CLEAN_SCOPE_RESOLVED,),
    )


def _source_same_group_distinct_pair_conflicts(
    equivalence: PhysicalWallEquivalenceResolution,
) -> frozenset[tuple[str, str]]:
    """Non-SAME original pair cannot override source SAME group membership."""
    groups_by_member: dict[str, set[int]] = {}
    for group_index, group in enumerate(equivalence.equivalence_groups):
        for wall_id in group:
            groups_by_member.setdefault(str(wall_id), set()).add(group_index)
    if not groups_by_member:
        return frozenset()
    result: set[tuple[str, str]] = set()
    for left, right, raw in equivalence.pair_classifications:
        # Only a pair inside one SAME group can conflict, so membership is
        # checked before the (far costlier) class conversion.
        a, b = str(left), str(right)
        left_groups = groups_by_member.get(a)
        if left_groups is None:
            continue
        right_groups = groups_by_member.get(b)
        if right_groups is None or left_groups.isdisjoint(right_groups):
            continue
        try:
            classification = PhysicalEquivalenceClass(raw)
        except (TypeError, ValueError):
            # Bad original class is an explicit, contradictory source
            # receipt, never permission to trust an issued SAME group.
            classification = PhysicalEquivalenceClass.AMBIGUOUS_PHYSICAL_EQUIVALENCE
        if classification is not PhysicalEquivalenceClass.SAME_PHYSICAL_WALL:
            result.add(tuple(sorted((a, b))))
    return frozenset(result)


def _pair_lookup(
    equivalence: PhysicalWallEquivalenceResolution,
) -> dict[tuple[str, str], PhysicalEquivalenceClass]:
    group_conflicts = _source_same_group_distinct_pair_conflicts(equivalence)
    result: dict[tuple[str, str], PhysicalEquivalenceClass] = {}
    for left, right, raw in equivalence.pair_classifications:
        key = tuple(sorted((str(left), str(right))))
        try:
            classification = PhysicalEquivalenceClass(raw)
        except (TypeError, ValueError):
            # A malformed issued relationship is source conflict, not
            # permission to pretend the producer never issued the pair.
            classification = PhysicalEquivalenceClass.AMBIGUOUS_PHYSICAL_EQUIVALENCE
        if key in group_conflicts:
            # One original issuer cannot simultaneously say SAME and DISTINCT.
            classification = PhysicalEquivalenceClass.AMBIGUOUS_PHYSICAL_EQUIVALENCE
        prior = result.get(key)
        if (prior is PhysicalEquivalenceClass.AMBIGUOUS_PHYSICAL_EQUIVALENCE
                or (prior is not None and prior is not classification)):
            # Never re-enable SAME or DISTINCT by replaying a later
            # positive record after an original contradictory receipt.
            classification = PhysicalEquivalenceClass.AMBIGUOUS_PHYSICAL_EQUIVALENCE
        result[key] = classification
    return result


def _inconsistent_source_group_members(
    equivalence: PhysicalWallEquivalenceResolution,
) -> frozenset[str]:
    """Original W4 groups must partition their members, not choose first."""
    first_group_by_member: dict[str, tuple[str, ...]] = {}
    unsafe_members: set[str] = set()
    for raw_group in equivalence.equivalence_groups:
        group = tuple(sorted(str(member) for member in raw_group))
        for member in group:
            prior = first_group_by_member.get(member)
            if prior is not None and prior != group:
                unsafe_members.update(prior)
                unsafe_members.update(group)
            else:
                first_group_by_member.setdefault(member, group)
    return frozenset(unsafe_members)


def _unsafe_original_lineage_group_members(
    equivalence: PhysicalWallEquivalenceResolution,
) -> frozenset[str]:
    """Physical source W4 contradictions cannot be resolved by first owner."""
    rejected = set(_inconsistent_source_group_members(equivalence))
    conflicting_pairs = _source_same_group_distinct_pair_conflicts(equivalence)
    # Index conflicting neighbours once; do not scan the full conflict
    # ledger for each unrelated SAME group.
    neighbors: dict[str, set[str]] = {}
    for left, right in conflicting_pairs:
        neighbors.setdefault(left, set()).add(right)
    for raw_group in equivalence.equivalence_groups:
        group = {str(member) for member in raw_group}
        if any(not neighbors[left].isdisjoint(group)
               for left in group if left in neighbors):
            # The SAME assertion is one whole-wall identity. Once any two
            # members disagree, a third member cannot inherit that identity.
            rejected.update(group)
    return frozenset(rejected)


def _equivalence_group_lookup(
    equivalence: PhysicalWallEquivalenceResolution,
) -> dict[str, tuple[str, ...]]:
    result: dict[str, tuple[str, ...]] = {}
    for group in equivalence.equivalence_groups:
        normalized = tuple(sorted(str(member) for member in group))
        for member in normalized:
            result.setdefault(member, normalized)
    return result


def _equivalence_group_for(
    equivalence: PhysicalWallEquivalenceResolution,
    wall_id: str,
    *,
    group_lookup: Optional[Mapping[str, tuple[str, ...]]] = None,
) -> tuple[str, ...]:
    if group_lookup is not None:
        return group_lookup.get(wall_id, (wall_id,))
    for group in equivalence.equivalence_groups:
        if wall_id in group:
            return tuple(sorted(str(member) for member in group))
    return (wall_id,)


def _clusters_by_offset(
    candidates: Sequence[tuple[float, PhysicalWallCandidateRecord]],
    axis_tol: float,
) -> tuple[tuple[tuple[float, PhysicalWallCandidateRecord], ...], ...]:
    ordered = sorted(candidates, key=lambda item: (item[0], item[1].wall_candidate_id))
    clusters: list[list[tuple[float, PhysicalWallCandidateRecord]]] = []
    for item in ordered:
        if not clusters or abs(item[0] - clusters[-1][0][0]) > axis_tol:
            clusters.append([item])
        else:
            clusters[-1].append(item)
    return tuple(tuple(cluster) for cluster in clusters)


def _normalize_role_candidates(
    candidates: Sequence[tuple[float, PhysicalWallCandidateRecord]],
    equivalence: PhysicalWallEquivalenceResolution,
    axis_tol: float,
    *,
    pair_lookup: Optional[Mapping[tuple[str, str], PhysicalEquivalenceClass]] = None,
    group_lookup: Optional[Mapping[str, tuple[str, ...]]] = None,
) -> tuple[EvidenceResolutionStatus, tuple[_RoleCandidate, ...], tuple[str, ...]]:
    """Normalize alternatives competing for one geometric host role.

    A producer-owned SAME group may legitimately span *different* structural
    roles (for example the two authenticated faces of one physical wall band).
    The global group therefore travels with each role member; it is not a
    command to delete every non-global representative from host geometry.

    Within one offset cluster, pairwise upstream equivalence still controls
    authority: AMBIGUOUS blocks, DISTINCT stays separate, and only members of
    the same positively proven SAME group may be reduced to one deterministic
    local representation. Geometry never establishes sameness by itself.
    """
    if not candidates:
        return EvidenceResolutionStatus.CORROBORATED, (), ()
    pair_lookup = _pair_lookup(equivalence) if pair_lookup is None else pair_lookup
    group_lookup = (
        _equivalence_group_lookup(equivalence)
        if group_lookup is None
        else group_lookup
    )
    unsafe_group_members = _unsafe_original_lineage_group_members(equivalence)
    if any(
        str(record.wall_candidate_id) in unsafe_group_members
        for _offset, record in candidates
    ):
        # Contradicted SAME groups and overlapping original partitions are
        # unsafe in every role, even when only one sibling is locally present
        # or a caller-provided cached lookup selects a different member.
        return (
            EvidenceResolutionStatus.CONFLICT,
            (),
            (HOST_EQUIVALENCE_AMBIGUOUS,),
        )
    normalized: list[_RoleCandidate] = []

    for cluster in _clusters_by_offset(candidates, axis_tol):
        if len(cluster) > 1:
            for index, (_left_offset, left) in enumerate(cluster):
                for _right_offset, right in cluster[index + 1 :]:
                    key = tuple(sorted((left.wall_candidate_id, right.wall_candidate_id)))
                    classification = pair_lookup.get(key)
                    if classification is None:
                        return (
                            EvidenceResolutionStatus.ABSTAINED,
                            (),
                            (HOST_EQUIVALENCE_UNAVAILABLE,),
                        )
                    if classification is PhysicalEquivalenceClass.AMBIGUOUS_PHYSICAL_EQUIVALENCE:
                        return (
                            EvidenceResolutionStatus.CONFLICT,
                            (),
                            (HOST_EQUIVALENCE_AMBIGUOUS,),
                        )
                    left_group = _equivalence_group_for(
                        equivalence, left.wall_candidate_id,
                        group_lookup=group_lookup,
                    )
                    right_group = _equivalence_group_for(
                        equivalence, right.wall_candidate_id,
                        group_lookup=group_lookup,
                    )
                    if (left.wall_candidate_id != right.wall_candidate_id
                            and left_group == right_group
                            and classification is not PhysicalEquivalenceClass.SAME_PHYSICAL_WALL):
                        # Even a supplied pair lookup cannot collapse an
                        # explicitly DISTINCT same-group wall pair to one host.
                        return (
                            EvidenceResolutionStatus.CONFLICT,
                            (),
                            (HOST_EQUIVALENCE_AMBIGUOUS,),
                        )

        by_group: dict[tuple[str, ...], list[tuple[float, PhysicalWallCandidateRecord]]] = {}
        for offset, record in cluster:
            group = _equivalence_group_for(
                equivalence,
                record.wall_candidate_id,
                group_lookup=group_lookup,
            )
            by_group.setdefault(group, []).append((offset, record))

        for group, members in sorted(by_group.items()):
            # If a SAME group spans other structural roles, only the member(s)
            # present in this local role cluster are eligible for its geometry.
            # When several proven-SAME representations compete in the same role,
            # choose a deterministic local representation only after that SAME
            # proof exists; this is not an identity heuristic.
            offset, record = sorted(
                members,
                key=lambda item: (item[0], item[1].wall_candidate_id),
            )[0]
            normalized.append(
                _RoleCandidate(offset=offset, record=record, candidate_group=group)
            )

    normalized.sort(key=lambda item: (item.offset, item.record.wall_candidate_id))
    return EvidenceResolutionStatus.CORROBORATED, tuple(normalized), ()


def _raster_whole_wall_role_data(
    record: PhysicalWallCandidateRecord,
    opening: _OpeningGeometry,
) -> Optional[tuple[float, float, float]]:
    """Return the exact raw role accepted by the sealed whole-wall resolver.

    Keeping local-scope admission and final host resolution on one predicate
    prevents a valid whole-wall representation from being discarded before the
    resolver can evaluate equivalence. This establishes role eligibility only;
    boundary cleanliness and physical equivalence are still proved separately.
    """

    data = _candidate_axis_data(record, opening)
    return data if _raster_whole_wall_axis_data_is_role(data, opening) else None


def _resolve_raster_whole_wall_host(
    records: Sequence[PhysicalWallCandidateRecord],
    opening: _OpeningGeometry,
    equivalence: PhysicalWallEquivalenceResolution,
) -> _HostBandResolution:
    """Resolve a uniquely centered W4 wall that spans a G17 raster aperture.

    W4 may assemble one continuous wall candidate through an opening instead of
    splitting each wall face at the jambs. G17 has already proved that the
    raster wall band contains a real physical opening. This path therefore asks
    only whether the complete W4 wall universe contains exactly one
    equivalence-safe straight wall representation that spans both aperture
    edges and is centered on the G17 wall band within cross-render pixel
    equality. It never selects a nearest wall.
    """

    centered: list[tuple[float, PhysicalWallCandidateRecord]] = []
    for record in records:
        data = _raster_whole_wall_role_data(record, opening)
        if data is None:
            continue
        _along_min, _along_max, offset = data
        centered.append((offset, record))

    if not centered:
        return _HostBandResolution(
            status=EvidenceResolutionStatus.CORROBORATED,
            bands=(),
        )

    status, normalized, reasons = _normalize_role_candidates(
        centered,
        equivalence,
        _RASTER_WHOLE_WALL_CENTER_TOL_PT,
    )
    if status is not EvidenceResolutionStatus.CORROBORATED:
        return _HostBandResolution(
            status=status,
            bands=(),
            reason_codes=reasons,
        )
    if len(normalized) != 1:
        return _HostBandResolution(
            status=EvidenceResolutionStatus.CONFLICT,
            bands=(),
            reason_codes=(MULTIPLE_RASTER_WHOLE_WALL_HOSTS,),
        )

    role = normalized[0]
    record = role.record
    candidate_identity_id = str(
        record.physical_identity.candidate_identity_id or ""
    ).strip()
    if not candidate_identity_id:
        return _HostBandResolution(
            status=EvidenceResolutionStatus.ABSTAINED,
            bands=(),
            reason_codes=(HOST_EQUIVALENCE_UNAVAILABLE,),
        )

    band = _HostBand(
        member_ids=(str(record.wall_candidate_id),),
        member_candidate_identity_ids=(candidate_identity_id,),
        member_equivalence_groups=(tuple(role.candidate_group),),
        center_offset=float(role.offset),
    )
    return _HostBandResolution(
        status=EvidenceResolutionStatus.CORROBORATED,
        bands=(band,),
        reason_codes=(RASTER_WHOLE_WALL_HOST_RESOLVED,),
    )


def _resolve_raster_split_centerline_host(
    records: Sequence[PhysicalWallCandidateRecord],
    opening: _OpeningGeometry,
    equivalence: PhysicalWallEquivalenceResolution,
) -> _HostBandResolution:
    """Resolve one raster wall centerline split by the proven aperture.

    W4 can preserve one authenticated raster source segment as separate left
    and right physical-wall candidates around an opening. This fallback is
    intentionally narrower than geometric proximity:
    - both fragments must terminate at opposite aperture edges;
    - each must lie on the sealed G17 wall-band center within the existing
      cross-render pixel equality allowance;
    - both must carry usable physical identities;
    - both must share at least one *exact* source primitive id;
    - role ambiguity/equivalence remains fail-closed;
    - multiple valid fragment pairs conflict instead of ranking.
    """

    edge_tol = max(0.5, min(2.0, opening.length * 0.02))
    left_raw: list[tuple[float, PhysicalWallCandidateRecord]] = []
    right_raw: list[tuple[float, PhysicalWallCandidateRecord]] = []
    for record in records:
        data = _candidate_axis_data(record, opening)
        if data is None:
            continue
        along_min, along_max, offset = data
        if abs(offset) > _RASTER_WHOLE_WALL_CENTER_TOL_PT + _COORD_TOL:
            continue
        if along_min < -edge_tol and abs(along_max) <= edge_tol:
            left_raw.append((offset, record))
        if (
            along_max > opening.length + edge_tol
            and abs(along_min - opening.length) <= edge_tol
        ):
            right_raw.append((offset, record))

    if not left_raw or not right_raw:
        return _HostBandResolution(
            status=EvidenceResolutionStatus.CORROBORATED,
            bands=(),
        )

    pair_lookup = _pair_lookup(equivalence)
    group_lookup = _equivalence_group_lookup(equivalence)
    left_status, left_candidates, left_reasons = _normalize_role_candidates(
        left_raw,
        equivalence,
        _RASTER_WHOLE_WALL_CENTER_TOL_PT,
        pair_lookup=pair_lookup,
        group_lookup=group_lookup,
    )
    if left_status is not EvidenceResolutionStatus.CORROBORATED:
        return _HostBandResolution(left_status, (), left_reasons)
    right_status, right_candidates, right_reasons = _normalize_role_candidates(
        right_raw,
        equivalence,
        _RASTER_WHOLE_WALL_CENTER_TOL_PT,
        pair_lookup=pair_lookup,
        group_lookup=group_lookup,
    )
    if right_status is not EvidenceResolutionStatus.CORROBORATED:
        return _HostBandResolution(right_status, (), right_reasons)

    bands: list[_HostBand] = []
    for left in left_candidates:
        left_identity = left.record.physical_identity
        if not left_identity.usable or not left_identity.candidate_identity_id:
            continue
        left_sources = {
            str(value)
            for value in left_identity.source_primitive_ids
            if str(value).strip()
        }
        if not left_sources:
            continue
        for right in right_candidates:
            if (
                abs(right.offset - left.offset)
                > _RASTER_WHOLE_WALL_CENTER_TOL_PT + _COORD_TOL
            ):
                continue
            center_offset = (left.offset + right.offset) / 2.0
            if (
                abs(center_offset)
                > _RASTER_WHOLE_WALL_CENTER_TOL_PT + _COORD_TOL
            ):
                continue

            right_identity = right.record.physical_identity
            if not right_identity.usable or not right_identity.candidate_identity_id:
                continue
            right_sources = {
                str(value)
                for value in right_identity.source_primitive_ids
                if str(value).strip()
            }
            if not (left_sources & right_sources):
                continue

            member_ids = tuple(sorted(
                (
                    str(left.record.wall_candidate_id),
                    str(right.record.wall_candidate_id),
                )
            ))
            if len(set(member_ids)) != 2:
                continue
            candidate_identity_ids = tuple(sorted(
                (
                    str(left_identity.candidate_identity_id),
                    str(right_identity.candidate_identity_id),
                )
            ))
            groups = tuple(sorted(
                {
                    tuple(sorted(left.candidate_group)),
                    tuple(sorted(right.candidate_group)),
                }
            ))
            bands.append(_HostBand(
                member_ids=member_ids,
                member_candidate_identity_ids=candidate_identity_ids,
                member_equivalence_groups=groups,
                center_offset=float(center_offset),
            ))

    unique: dict[
        tuple[tuple[str, ...], tuple[tuple[str, ...], ...]], _HostBand
    ] = {}
    for band in bands:
        unique.setdefault(
            (band.member_ids, band.member_equivalence_groups),
            band,
        )
    resolved = tuple(sorted(
        unique.values(),
        key=lambda item: (item.member_ids, item.member_equivalence_groups),
    ))
    if not resolved:
        return _HostBandResolution(
            status=EvidenceResolutionStatus.CORROBORATED,
            bands=(),
        )
    if len(resolved) != 1:
        return _HostBandResolution(
            status=EvidenceResolutionStatus.CONFLICT,
            bands=(),
            reason_codes=(MULTIPLE_RASTER_SPLIT_CENTERLINE_HOSTS,),
        )
    return _HostBandResolution(
        status=EvidenceResolutionStatus.CORROBORATED,
        bands=resolved,
        reason_codes=(RASTER_SPLIT_CENTERLINE_HOST_RESOLVED,),
    )


class _AuthenticatedSourceLines(dict):
    """The authenticated lines of one page by raw primitive, with their unit vectors measured once for all openings."""

    __slots__ = ("table",)


def _source_line_table(lines: Mapping[str, Sequence[float]]):
    rows = []
    for pid, line in lines.items():
        unit = _canonical_unit(line)
        if unit is not None:
            first, second = _endpoints(line)
            rows.append((pid, line, (*first, *second, *unit)))
    return tuple((pid, line) for pid, line, _row in rows), np.array(
        [row for _pid, _line_, row in rows], dtype=float
    ).reshape(-1, 6)


def _source_lines_beside_opening(
    lines: Mapping[str, Sequence[float]],
    opening: "_OpeningGeometry",
) -> tuple[tuple[str, Sequence[float]], ...]:
    """The lines parallel to the opening and within its wall band, in their own order.

    A faster first pass only: it keeps everything ``_source_line_axis_data`` and the callers' half-point thickness
    allowance could accept, and they still decide each line.
    """
    if type(lines) is _AuthenticatedSourceLines:
        table = getattr(lines, "table", None)
        if table is None:
            table = lines.table = _source_line_table(lines)
    else:
        table = _source_line_table(lines)
    rows, values = table
    (ox, oy), (ax, ay), (nx, ny) = opening.origin, opening.axis, opening.normal
    first = (values[:, 0] - ox) * nx + (values[:, 1] - oy) * ny
    second = (values[:, 2] - ox) * nx + (values[:, 3] - oy) * ny
    keep = (
        (np.abs(values[:, 4] * ay - values[:, 5] * ax) <= _PARALLEL_TOL + 1e-9)
        & (np.abs(first + second) / 2.0 <= opening.thickness + 0.5 + 1e-6)
    )
    return tuple(rows[index] for index in np.flatnonzero(keep))


def _source_line_axis_data(
    line: Sequence[float],
    opening: _OpeningGeometry,
) -> Optional[tuple[float, float, float]]:
    unit = _canonical_unit(line)
    if unit is None or abs(_cross(unit, opening.axis)) > _PARALLEL_TOL:
        return None
    points = _endpoints(line)
    along = tuple(_project(point, opening.origin, opening.axis) for point in points)
    offsets = tuple(_project(point, opening.origin, opening.normal) for point in points)
    if max(offsets) - min(offsets) > _RASTER_WHOLE_WALL_CENTER_TOL_PT:
        return None
    return (min(along), max(along), sum(offsets) / len(offsets))


def _candidate_locally_owns_opening_span(
    record: PhysicalWallCandidateRecord,
    opening: _OpeningGeometry,
    *,
    edge_tol: float,
) -> bool:
    """Require one local W4 chain segment to own the aperture's axis span.

    A long raw raster primitive may be split into several disconnected W4
    candidates while every fragment retains the same immutable source primitive
    id. Source-primitive lineage therefore proves common source ownership, but
    not which fragment owns this local opening.

    This predicate is topology/locality evidence, not nearest-wall ranking. One
    consecutive candidate segment must:
    - be locally parallel to the sealed aperture axis;
    - cover both aperture edges (within the existing edge equality allowance);
    - remain inside the physical wall-band thickness plus the existing
      cross-render pixel-equality allowance.

    Remote fragments of the same long source primitive cannot satisfy the local
    span requirement.
    """

    wall = record.wall_candidate
    if wall.is_curved or len(wall.centerline_pts) < 2:
        return False
    points = tuple((float(x), float(y)) for x, y in wall.centerline_pts)
    if any(not (math.isfinite(x) and math.isfinite(y)) for x, y in points):
        return False

    cross_limit = (
        opening.thickness / 2.0
        + _RASTER_WHOLE_WALL_CENTER_TOL_PT
        + _COORD_TOL
    )
    for start, end in zip(points, points[1:]):
        segment = (start[0], start[1], end[0], end[1])
        unit = _canonical_unit(segment)
        if unit is None or abs(_cross(unit, opening.axis)) > _PARALLEL_TOL:
            continue
        along = (
            _project(start, opening.origin, opening.axis),
            _project(end, opening.origin, opening.axis),
        )
        if min(along) > edge_tol or max(along) < opening.length - edge_tol:
            continue
        offsets = (
            _project(start, opening.origin, opening.normal),
            _project(end, opening.origin, opening.normal),
        )
        if max(abs(value) for value in offsets) > cross_limit:
            continue
        return True
    return False


def _resolve_raster_source_primitive_host_from_lines(
    records: Sequence[PhysicalWallCandidateRecord],
    opening: _OpeningGeometry,
    equivalence: PhysicalWallEquivalenceResolution,
    source_lines_by_primitive: Mapping[str, Sequence[float]],
) -> _HostBandResolution:
    """Recover a W4 host from its own exact straight raster source primitive.

    W4 can legitimately assemble a straight raster wall primitive together
    with adjacent slightly turning segments. The assembled candidate then
    ceases to be a straight host representation even though its immutable
    physical identity still carries the exact producer-owned straight source
    primitive through the G17 aperture.

    This fallback never uses nearest-wall proximity. A candidate is eligible
    only when one of its own authenticated raster source primitives:
    - is parallel to the sealed G17 aperture axis;
    - spans beyond both aperture edges;
    - lies on the G17 wall-band center within the existing cross-render
      pixel-equality allowance;
    - is carried by a W4 candidate whose own local chain segment spans this
      aperture inside the proven wall band; and
    - belongs to a usable, equivalence-safe W4 physical identity.
    """

    edge_tol = max(0.5, min(2.0, opening.length * 0.02))
    candidates: list[tuple[float, PhysicalWallCandidateRecord]] = []
    for record in records:
        identity = record.physical_identity
        if not identity.usable or not identity.candidate_identity_id:
            continue
        if not _candidate_locally_owns_opening_span(
            record,
            opening,
            edge_tol=edge_tol,
        ):
            continue
        offsets: list[float] = []
        for primitive_id in identity.source_primitive_ids:
            line = source_lines_by_primitive.get(str(primitive_id))
            if line is None:
                continue
            data = _source_line_axis_data(line, opening)
            if data is None:
                continue
            along_min, along_max, offset = data
            if (
                along_min >= -edge_tol
                or along_max <= opening.length + edge_tol
                or abs(offset) > _RASTER_WHOLE_WALL_CENTER_TOL_PT + _COORD_TOL
            ):
                continue
            offsets.append(float(offset))
        if not offsets:
            continue
        if max(offsets) - min(offsets) > _RASTER_WHOLE_WALL_CENTER_TOL_PT:
            continue
        candidates.append((sum(offsets) / len(offsets), record))

    if not candidates:
        return _HostBandResolution(
            status=EvidenceResolutionStatus.CORROBORATED,
            bands=(),
        )

    status, normalized, reasons = _normalize_role_candidates(
        candidates,
        equivalence,
        _RASTER_WHOLE_WALL_CENTER_TOL_PT,
    )
    if status is not EvidenceResolutionStatus.CORROBORATED:
        return _HostBandResolution(status, (), reasons)
    if len(normalized) != 1:
        return _HostBandResolution(
            EvidenceResolutionStatus.CONFLICT,
            (),
            (MULTIPLE_RASTER_SOURCE_PRIMITIVE_HOSTS,),
        )

    role = normalized[0]
    identity_id = str(
        role.record.physical_identity.candidate_identity_id or ""
    ).strip()
    if not identity_id:
        return _HostBandResolution(
            EvidenceResolutionStatus.ABSTAINED,
            (),
            (HOST_EQUIVALENCE_UNAVAILABLE,),
        )
    return _HostBandResolution(
        EvidenceResolutionStatus.CORROBORATED,
        (
            _HostBand(
                member_ids=(str(role.record.wall_candidate_id),),
                member_candidate_identity_ids=(identity_id,),
                member_equivalence_groups=(tuple(role.candidate_group),),
                center_offset=float(role.offset),
            ),
        ),
        (RASTER_SOURCE_PRIMITIVE_HOST_RESOLVED,),
    )


def _authenticated_raster_source_lines(
    authority: PhysicalOpeningAuthority,
    opening: PhysicalOpeningExistenceRecord,
    source_observation_ids: Sequence[str],
) -> dict[str, tuple[float, float, float, float]]:
    """Return exact producer-authenticated raster lines keyed by raw primitive."""

    visibility = authority.source_visibility_authority()
    if type(visibility) is not SourceVisibilityAuthority:
        return {}
    raster_ids = visibility.raster_visible_observation_ids_for_page(
        opening.snapshot_id, str(opening.page_id))
    if not raster_ids:
        return {}
    lines: dict[str, tuple[float, float, float, float]] = {}
    conflicted: set[str] = set()
    for observation_id in source_observation_ids:
        if str(observation_id) not in raster_ids:
            continue
        result = visibility.resolve_visible(
            ObservationSelector(
                document_id=opening.document_id,
                revision_id=opening.revision_id,
                source_sha256=opening.source_sha256,
                snapshot_id=opening.snapshot_id,
                observation_id=str(observation_id),
            )
        )
        observation = result.observation
        if (
            result.status is not EvidenceResolutionStatus.CORROBORATED
            or observation is None
            or observation.observation_kind != RASTER_PDF_VISIBLE_SEGMENT
            or str(observation.page_id) != str(opening.page_id)
        ):
            continue
        primitive_ref = str(observation.source_primitive_ref or "")
        if not primitive_ref.startswith("visible:"):
            continue
        primitive_id = primitive_ref[len("visible:") :]
        line = _line(observation)
        if not primitive_id or line is None:
            continue
        prior = lines.get(primitive_id)
        if prior is not None and prior != line:
            conflicted.add(primitive_id)
            continue
        lines[primitive_id] = line
    for primitive_id in conflicted:
        lines.pop(primitive_id, None)
    return lines


def _resolve_raster_source_primitive_host(
    authority: PhysicalOpeningAuthority,
    opening_record: PhysicalOpeningExistenceRecord,
    records: Sequence[PhysicalWallCandidateRecord],
    opening: _OpeningGeometry,
    equivalence: PhysicalWallEquivalenceResolution,
    source_observation_ids: Sequence[str],
) -> _HostBandResolution:
    return _resolve_raster_source_primitive_host_from_lines(
        records,
        opening,
        equivalence,
        _authenticated_raster_source_lines(
            authority,
            opening_record,
            source_observation_ids,
        ),
    )


def _raster_source_band_flanks(support, opening):
    """Read face/end closure only; the caller must authenticate every receipt.

    A physical aperture bbox describes the gap. It need not have the same
    cross-band bounds as the independently observed solid wall faces.
    This helper grants no host, equivalence or whole-wall authority.
    """
    faces = [r for r in support if r.observation_kind == "raster_wall_band_face"]
    ends = [r for r in support if r.observation_kind == "raster_wall_band_end"]
    if len(faces) != 4 or len(ends) != 2:
        return None
    by_interval: dict[tuple[float, float], list[float]] = {}
    for face in faces:
        line = _line(face)
        data = None if line is None else _source_line_axis_data(line, opening)
        if data is None:
            return None
        lo, hi, offset = data
        by_interval.setdefault((lo, hi), []).append(offset)
    if len(by_interval) != 2 or any(len(v) != 2 for v in by_interval.values()):
        return None

    flanks: dict[str, tuple[float, float, float, float, float]] = {}
    pixel_tol = _RASTER_WHOLE_WALL_CENTER_TOL_PT + _COORD_TOL
    for (lo, hi), offsets in by_interval.items():
        cross_lo, cross_hi = sorted(offsets)
        if cross_hi - cross_lo <= _COORD_TOL:
            return None
        if cross_lo > pixel_tol or cross_hi < -pixel_tol:
            return None
        if lo < -pixel_tol and abs(hi) <= pixel_tol:
            role, edge = "left", hi
        elif hi > opening.length + pixel_tol and abs(lo - opening.length) <= pixel_tol:
            role, edge = "right", lo
        else:
            return None
        matching_ends = []
        for end in ends:
            line = _line(end)
            if line is None:
                return None
            points = _endpoints(line)
            along = tuple(_project(p, opening.origin, opening.axis) for p in points)
            cross = sorted(_project(p, opening.origin, opening.normal) for p in points)
            if (all(abs(v - edge) <= _COORD_TOL for v in along)
                    and abs(cross[0] - cross_lo) <= _COORD_TOL
                    and abs(cross[1] - cross_hi) <= _COORD_TOL):
                matching_ends.append(end)
        if len(matching_ends) != 1 or role in flanks:
            return None
        flanks[role] = (lo, hi, cross_lo, cross_hi, edge)
    if set(flanks) != {"left", "right"}:
        return None

    return flanks


def _resolve_raster_source_band_host_from_records(
    support: Sequence[SourceObservationRecord],
    records: Sequence[PhysicalWallCandidateRecord],
    opening: _OpeningGeometry,
    equivalence: PhysicalWallEquivalenceResolution,
    source_lines_by_primitive: Mapping[str, Sequence[float]],
) -> _HostBandResolution:
    """Map both producer-proven solid flanks to their local W4 source owners.

    Separate raster primitives on opposite sides of a real interruption need
    not share a primitive id. The positive relationship here is membership of
    each exact source primitive and its own W4 chain in G17's sealed solid
    flank, including its authenticated end. No global wall identity is inferred.
    """
    empty = _HostBandResolution(EvidenceResolutionStatus.CORROBORATED, ())
    flanks = _raster_source_band_flanks(support, opening)
    if flanks is None:
        return empty
    pixel_tol = _RASTER_WHOLE_WALL_CENTER_TOL_PT + _COORD_TOL
    snap_tol = DEFAULT_GAP_SNAP_TOLERANCE_PT + _COORD_TOL

    selected: list[_RoleCandidate] = []
    for role in ("left", "right"):
        lo, hi, cross_lo, cross_hi, edge = flanks[role]
        owners: list[tuple[float, PhysicalWallCandidateRecord]] = []
        source_members = 0
        for record in records:
            identity = record.physical_identity
            wall = record.wall_candidate
            if (not identity.usable or not identity.candidate_identity_id or wall.is_curved
                    or "non_simple_chain_topology_fallback_ordering" in wall.reason_codes):
                continue
            for primitive_id in identity.source_primitive_ids:
                line = source_lines_by_primitive.get(str(primitive_id))
                data = None if line is None else _source_line_axis_data(line, opening)
                if data is None:
                    continue
                p_lo, p_hi, offset = data
                endpoint = p_hi if role == "left" else p_lo
                if (abs(endpoint - edge) > snap_tol
                        or offset < cross_lo - pixel_tol or offset > cross_hi + pixel_tol
                        or min(p_hi, hi) - max(p_lo, lo) <= pixel_tol):
                    continue
                source_members += 1
                # Exact primitive ancestry alone does not select a remote W4
                # fragment of a longer source line. Its own chain must reach
                # this authenticated flank end inside the same source band.
                locally_owned = False
                points = wall.centerline_pts
                for start, end in zip(points, points[1:]):
                    local = _source_line_axis_data((*start, *end), opening)
                    if local is None:
                        continue
                    s_lo, s_hi, s_offset = local
                    s_edge = s_hi if role == "left" else s_lo
                    if (abs(s_edge - edge) <= snap_tol
                            and cross_lo - snap_tol <= s_offset <= cross_hi + snap_tol
                            and min(s_hi, p_hi, hi) - max(s_lo, p_lo, lo) > pixel_tol):
                        locally_owned = True
                        break
                if not locally_owned:
                    # A snapped short return may have no exactly parallel
                    # centreline segment. Reuse the single-source straight
                    # chain proof: monotone, bounded by its authenticated
                    # primitive, and within the existing snap tolerance.
                    straight = _source_straight_axis_data(record, opening, source_lines_by_primitive)
                    if straight is not None:
                        s_lo, s_hi, s_offset = straight
                        s_edge = s_hi if role == "left" else s_lo
                        locally_owned = (
                            abs(s_edge - edge) <= snap_tol
                            and cross_lo - pixel_tol <= s_offset <= cross_hi + pixel_tol
                            and min(s_hi, p_hi, hi) - max(s_lo, p_lo, lo) > pixel_tol
                        )
                if locally_owned:
                    # The primitive witnesses membership, not the wall centre.
                    # Use the sealed flank's two faces so reordering equivalent
                    # source aliases cannot change this physical band offset.
                    owners.append(((cross_lo + cross_hi) / 2.0, record))
                    break
        if not owners:
            # This proposition proves two solid flanks. A perpendicular W4
            # candidate cannot replace the missing source owner of either one.
            reason = (
                f"raster_source_band_{role}_local_wall_owner_unmapped"
                if source_members else f"raster_source_band_{role}_source_primitive_unmapped"
            )
            return _HostBandResolution(EvidenceResolutionStatus.CORROBORATED, (), (reason,))
        status, normalized, reasons = _normalize_role_candidates(
            owners, equivalence, cross_hi - cross_lo + 2.0 * pixel_tol,
        )
        if status is not EvidenceResolutionStatus.CORROBORATED:
            return _HostBandResolution(status, (), reasons)
        if len(normalized) != 1:
            return _HostBandResolution(
                EvidenceResolutionStatus.CONFLICT, (),
                ("multiple_authenticated_raster_source_band_hosts",),
            )
        selected.append(normalized[0])
    ids = tuple(sorted({item.record.wall_candidate_id for item in selected}))
    if len(ids) != 2:
        return empty
    return _HostBandResolution(
        EvidenceResolutionStatus.CORROBORATED,
        (_HostBand(
            member_ids=ids,
            member_candidate_identity_ids=tuple(sorted(
                item.record.physical_identity.candidate_identity_id for item in selected
            )),
            member_equivalence_groups=tuple(sorted({item.candidate_group for item in selected})),
            center_offset=sum(item.offset for item in selected) / float(len(selected)),
        ),),
        (RASTER_SOURCE_BAND_HOST_RESOLVED,),
    )



def _cross_render_flank_equivalence(
    authority, opening_record, opening, records, equivalence, source_ids, source_lines,
):
    """Resolve only exact, common-source painted flank aliases in a local scope.

    This producer-only alternate policy never edits ordinary W4 equivalence.
    Distinct relations, group contradictions, different source spans, missing
    receipts, partial chains and a single changed pixel remain blockers.
    """
    from collections import Counter
    import hashlib
    from pb_source_visibility_authority import (
        SourceVisibilityProducer, RASTER_VISIBLE_SEGMENT_IDENTITY_VERSION,
    )
    from pb_raster_unchanged_band_segments import (
        ORIGINAL_G17_EXACT_ONE_END_IDENTITY_VERSION,
        cross_render_lines_share_exact_painted_span,
    )
    from pb_physical_wall_candidate_authority import _apply_trusted_relation_overrides
    producer = getattr(authority, '_source_visibility_producer', None)
    if type(producer) is not SourceVisibilityProducer or not producer._exact_g17_nomination_shadow:
        return equivalence
    visibility=authority.source_visibility_authority()
    if type(visibility) is not SourceVisibilityAuthority:
        return equivalence
    by_id={r.wall_candidate_id:r for r in records}
    if len(by_id)!=len(records):
        return equivalence
    unsafe=_unsafe_original_lineage_group_members(equivalence)
    grouped={wid for group in equivalence.equivalence_groups for wid in group}
    counts=Counter(str(p) for r in records for p in r.physical_identity.source_primitive_ids)
    pair_counts=Counter(tuple(sorted((a,b))) for a,b,_ in equivalence.pair_classifications)
    candidates=[]
    for left,right,relation in equivalence.pair_classifications:
        if (relation!=PhysicalEquivalenceClass.AMBIGUOUS_PHYSICAL_EQUIVALENCE.value
                or pair_counts[tuple(sorted((left,right)))]!=1
                or {left,right}&(unsafe|grouped)):
            continue
        pair=[by_id.get(left),by_id.get(right)]
        if any(r is None or not r.physical_identity.usable or r.wall_candidate.is_curved
               or len(r.physical_identity.source_primitive_ids)!=1 for r in pair):
            continue
        if (pair[0].physical_identity.viewport_id!=pair[1].physical_identity.viewport_id
                or pair[0].physical_identity.level_id!=pair[1].physical_identity.level_id):
            continue
        ids=[str(r.physical_identity.source_primitive_ids[0]) for r in pair]
        if any(counts[p]!=1 or p not in source_lines for p in ids):
            continue
        parts=[p.split(':') for p in ids]
        if any(len(p)<4 or p[0]!='raster_segment' for p in parts):
            continue
        kinds=[p[2] for p in parts]
        if set(kinds)!={RASTER_VISIBLE_SEGMENT_IDENTITY_VERSION,ORIGINAL_G17_EXACT_ONE_END_IDENTITY_VERSION}:
            continue
        fine=kinds.index(ORIGINAL_G17_EXACT_ONE_END_IDENTITY_VERSION)
        # Complete unsnapped fragment coverage of the single original line.
        # A subfragment or snapped chain extending beyond its parent is not
        # an equivalent full-source span.
        good=True
        for r,p in zip(pair,ids):
            raw=_source_line_axis_data(source_lines[p],opening)
            path=_source_straight_axis_data(r,opening,source_lines)
            if raw is None or path is None or any(abs(a-b)>_COORD_TOL for a,b in zip(raw[:2],path[:2])):
                good=False;break
            fragments=[]
            for fragment in r.source_edge_fragments:
                data=_source_line_axis_data(fragment.geometry,opening)
                if tuple(fragment.source_primitive_ids)!=(p,) or data is None or abs(data[2]-raw[2])>_COORD_TOL:
                    good=False;break
                fragments.append(data[:2])
            cursor=raw[0]
            for lo,hi in sorted(fragments):
                if lo<raw[0]-_COORD_TOL or hi>raw[1]+_COORD_TOL or lo>cursor+_COORD_TOL:
                    good=False;break
                cursor=max(cursor,hi)
            if not fragments or abs(cursor-raw[1])>_COORD_TOL:
                good=False
            if not good:break
        if good:
            candidates.append((tuple(sorted((left,right))),ids[fine],ids[1-fine]))
    if not candidates:
        return equivalence
    # Authenticate the actual G17 face/end receipts before considering a
    # shared strip. The high-resolution line must span its entire solid flank.
    support=[]
    for oid in opening_record.source_observation_ids:
        result=visibility.resolve_raster_opening_primitive(ObservationSelector(
            document_id=opening_record.document_id,revision_id=opening_record.revision_id,
            source_sha256=opening_record.source_sha256,snapshot_id=opening_record.snapshot_id,
            observation_id=oid))
        if result.status is not EvidenceResolutionStatus.CORROBORATED or result.observation is None:
            return equivalence
        support.append(result.observation)
    flanks=_raster_source_band_flanks(support,opening)
    if flanks is None:
        return equivalence
    try:
        image,full=producer._original_g17_render_pair_shadow(
            document_id=opening_record.document_id,revision_id=opening_record.revision_id,
            source_sha256=opening_record.source_sha256,snapshot_id=opening_record.snapshot_id,
            page_id=str(opening_record.page_id),dpi=RASTER_OPENING_PRIMITIVE_RENDER_DPI)
    except (ValueError,RuntimeError):
        return equivalence
    if image[1]!=full[1] or image[2]!=full[2] or image[2].rotation!=0:
        return equivalence
    image_sha=hashlib.sha256(image[0]).hexdigest();full_sha=hashlib.sha256(full[0]).hexdigest()
    # The high-DPI source ID encodes the original image and full render
    # hashes. Authenticated raw source IDs, not caller coordinates, own spans.
    overrides={}
    for pair,fine,coarse in candidates:
        parts=fine.split(':')
        if len(parts)!=5 or parts[1]!=image_sha or parts[3]!=full_sha:
            continue
        a=_source_line_axis_data(source_lines[fine],opening)
        b=_source_line_axis_data(source_lines[coarse],opening)
        if a is None or b is None:
            continue
        if not any(abs(a[0]-lo)<=_COORD_TOL and abs(a[1]-hi)<=_COORD_TOL
                   and cross_lo<a[2]<cross_hi and cross_lo<b[2]<cross_hi
                   for lo,hi,cross_lo,cross_hi,_ in flanks.values()):
            continue
        if cross_render_lines_share_exact_painted_span(source_lines[fine],source_lines[coarse],
                image[0],full[0],dpi=RASTER_OPENING_PRIMITIVE_RENDER_DPI,ordinary_dpi=RASTER_RENDER_DPI):
            overrides[pair]=PhysicalEquivalenceClass.SAME_PHYSICAL_WALL
    return _apply_trusted_relation_overrides(tuple(r.physical_identity for r in records),
        equivalence,overrides)


def _resolve_opening_local_mixed_scope_source_band(
    authority: PhysicalOpeningAuthority,
    opening_record: PhysicalOpeningExistenceRecord,
    opening: _OpeningGeometry,
    ordinary_records: Sequence[PhysicalWallCandidateRecord],
    supplemental_records: Sequence[PhysicalWallCandidateRecord],
    ordinary_source_observation_ids: Sequence[str],
    supplemental_source_observation_ids: Sequence[str],
    *, source_fragment_roles_shadow: bool = False,
    flank_snap_end_tolerance_shadow: bool = False,
    flank_source_straight_shadow: bool = False,
) -> _HostBandResolution:
    """Recover opposite G17 flanks across two source-authenticated W4 scopes.

    The supplemental W4 universe is deliberately incomplete: a genuine
    opening may have its old left/right solid flank already represented by
    canonical W4 and only its *missing* opposite flank in the supplemental
    source set. Require both original producer authorities, recompute physical
    equivalence for EVERY locally eligible wall across scopes, then apply the
    unchanged exact source-primitive/face/end/chain resolver. No consumer input,
    nearest-wall rule, global W4 mutation, completeness claim or frame grant.
    """
    if type(source_fragment_roles_shadow) is not bool:
        raise TypeError("source fragment roles shadow must be an explicit boolean")
    if type(flank_snap_end_tolerance_shadow) is not bool:
        raise TypeError("flank snap end tolerance shadow must be an explicit boolean")
    # Default off. The raster flank resolver below accepts a flank end within the endpoint snap tolerance; with this
    # option the whole-wall role pre-filter and re-check accept the same end distance.
    role_options = ({"end_tolerance": DEFAULT_GAP_SNAP_TOLERANCE_PT + _COORD_TOL}
                    if flank_snap_end_tolerance_shadow else {})
    if type(flank_source_straight_shadow) is not bool:
        raise TypeError("flank source straight shadow must be an explicit boolean")
    # Default off. A chain jogged by endpoint snapping keeps its roles when its one authenticated source line is straight.
    source_lines = (_authenticated_raster_source_lines(
        authority, opening_record, tuple(sorted(set(ordinary_source_observation_ids)
                                                | set(supplemental_source_observation_ids))))
        if flank_source_straight_shadow else {})

    def whole_roles(record: PhysicalWallCandidateRecord) -> tuple[str, ...]:
        found = _candidate_host_roles(record, opening, **role_options)
        if found or not flank_source_straight_shadow:
            return found
        return _host_roles_from_axis_data(
            _source_straight_axis_data(record, opening, source_lines), opening, **role_options)

    selected: dict[str, PhysicalWallCandidateRecord] = {}
    supplemental_ids: set[str] = set()
    candidate_owner: dict[str, str] = {}
    for supplement, records in ((False, ordinary_records), (True, supplemental_records)):
        for record in records:
            roles = whole_roles(record)
            if not roles and source_fragment_roles_shadow:
                # Nominate local chain fragments without flattening the whole
                # candidate. The unchanged resolver below still requires exact
                # primitive ancestry, G17 face/end closure and local ownership.
                points = record.wall_candidate.centerline_pts
                roles = tuple(role for start, end in zip(points, points[1:])
                    for role in _host_roles_from_axis_data(
                        _source_line_axis_data((*start, *end), opening), opening, **role_options))
            if not roles:
                continue
            wall_id = str(record.wall_candidate_id)
            # One opening-local proposition cannot count the same W4 address
            # twice merely because it is visible through both source scopes.
            # Supplemental participation must be a distinct source-owned wall
            # candidate, never an alias of a canonical member.
            if wall_id in selected:
                return _HostBandResolution(
                    EvidenceResolutionStatus.CONFLICT, (),
                    ("opening_local_supplemental_wall_identity_collision",),
                )
            candidate_id = str(
                record.physical_identity.candidate_identity_id or ""
            ).strip()
            prior_wall_id = candidate_owner.get(candidate_id)
            if not candidate_id or prior_wall_id is not None:
                return _HostBandResolution(
                    EvidenceResolutionStatus.CONFLICT, (),
                    ("opening_local_supplemental_candidate_identity_collision",),
                )
            candidate_owner[candidate_id] = wall_id
            selected[wall_id] = record
            if supplement:
                supplemental_ids.add(wall_id)
    if not supplemental_ids or len(selected) < 1:
        return _HostBandResolution(EvidenceResolutionStatus.CORROBORATED, ())
    # No silent filtering of an ambiguous local W4 identity.  Producer-owned
    # physical-equivalence compares all role-eligible identities in this
    # opening-local scope, including canonical vs supplemental competitors.
    local = tuple(selected[wall_id] for wall_id in sorted(selected))
    equivalence = resolve_physical_wall_equivalence(
        tuple(record.physical_identity for record in local),
    )
    if flank_source_straight_shadow:
        equivalence = _cross_render_flank_equivalence(
            authority, opening_record, opening, local, equivalence,
            tuple(sorted(set(ordinary_source_observation_ids)|set(supplemental_source_observation_ids))),
            source_lines,
        )
    resolution = _resolve_raster_source_band_host(
        authority, opening_record, local, opening, equivalence,
        tuple(sorted(set(ordinary_source_observation_ids)
                     | set(supplemental_source_observation_ids))),
    )
    if (resolution.status is EvidenceResolutionStatus.CORROBORATED
            and resolution.bands
            and not any(set(band.member_ids) & supplemental_ids
                        for band in resolution.bands)):
        return _HostBandResolution(
            EvidenceResolutionStatus.ABSTAINED, (),
            ("opening_local_supplemental_source_not_used",),
        )
    if (resolution.status is EvidenceResolutionStatus.CORROBORATED
            and resolution.bands):
        member_ids = {member_id for band in resolution.bands for member_id in band.member_ids}
        by_id = {str(record.wall_candidate_id): record for record in local}
        for member_id in member_ids:
            record = by_id.get(str(member_id))
            if record is None or not whole_roles(record):
                return _HostBandResolution(
                    EvidenceResolutionStatus.CORROBORATED, (),
                    (OPENING_LOCAL_SUPPLEMENTAL_WHOLE_CANDIDATE_ROLE_UNMAPPED,),
                )
    return resolution


def _resolve_raster_source_band_host(
    authority: PhysicalOpeningAuthority,
    opening_record: PhysicalOpeningExistenceRecord,
    records: Sequence[PhysicalWallCandidateRecord],
    opening: _OpeningGeometry,
    equivalence: PhysicalWallEquivalenceResolution,
    source_observation_ids: Sequence[str],
) -> _HostBandResolution:
    visibility = authority.source_visibility_authority()
    support = []
    for observation_id in opening_record.source_observation_ids:
        result = visibility.resolve_raster_opening_primitive(ObservationSelector(
            document_id=opening_record.document_id, revision_id=opening_record.revision_id,
            source_sha256=opening_record.source_sha256, snapshot_id=opening_record.snapshot_id,
            observation_id=observation_id,
        ))
        if result.status is not EvidenceResolutionStatus.CORROBORATED or result.observation is None:
            return _HostBandResolution(EvidenceResolutionStatus.ABSTAINED, (),
                ("raster_source_band_support_unavailable",))
        support.append(result.observation)
    return _resolve_raster_source_band_host_from_records(
        support, records, opening, equivalence,
        _authenticated_raster_source_lines(authority, opening_record, source_observation_ids),
    )


def _raster_corner_leg_flank(support, opening):
    """One terminating solid flank: two faces and the jamb end that owns them."""
    faces = [record for record in support if record.observation_kind == "raster_wall_band_face"]
    ends = [record for record in support if record.observation_kind == "raster_wall_band_end"]
    if len(faces) != 2 or len(ends) != 1:
        return None
    by_interval: dict[tuple[float, float], list[float]] = {}
    for face in faces:
        line = _line(face)
        data = None if line is None else _source_line_axis_data(line, opening)
        if data is None:
            return None
        lo, hi, offset = data
        by_interval.setdefault((lo, hi), []).append(offset)
    if len(by_interval) != 1:
        return None
    (lo, hi), offsets = next(iter(by_interval.items()))
    if len(offsets) != 2:
        return None
    cross_lo, cross_hi = sorted(offsets)
    if cross_hi - cross_lo <= _COORD_TOL:
        return None
    pixel_tol = _RASTER_WHOLE_WALL_CENTER_TOL_PT + _COORD_TOL
    if lo < -pixel_tol and abs(hi) <= pixel_tol:
        role, edge = "left", hi
    elif hi > opening.length + pixel_tol and abs(lo - opening.length) <= pixel_tol:
        role, edge = "right", lo
    else:
        return None
    end_line = _line(ends[0])
    if end_line is None:
        return None
    points = _endpoints(end_line)
    along = tuple(_project(point, opening.origin, opening.axis) for point in points)
    cross = sorted(_project(point, opening.origin, opening.normal) for point in points)
    if (not all(abs(value - edge) <= _COORD_TOL for value in along)
            or abs(cross[0] - cross_lo) > _COORD_TOL
            or abs(cross[1] - cross_hi) > _COORD_TOL):
        return None
    return role, lo, hi, cross_lo, cross_hi, edge


def _resolve_raster_corner_leg_host_from_records(
    support: Sequence[SourceObservationRecord],
    records: Sequence[PhysicalWallCandidateRecord],
    opening: _OpeningGeometry,
    equivalence: PhysicalWallEquivalenceResolution,
    source_lines_by_primitive: Mapping[str, Sequence[float]],
) -> _HostBandResolution:
    """Map the single terminating jamb flank to its unique local W4 owner."""
    empty = _HostBandResolution(EvidenceResolutionStatus.CORROBORATED, ())
    flank = _raster_corner_leg_flank(support, opening)
    if flank is None:
        return empty
    role, lo, hi, cross_lo, cross_hi, edge = flank
    pixel_tol = _RASTER_WHOLE_WALL_CENTER_TOL_PT + _COORD_TOL
    snap_tol = DEFAULT_GAP_SNAP_TOLERANCE_PT + _COORD_TOL
    owners: list[tuple[float, PhysicalWallCandidateRecord]] = []
    source_members = 0
    for record in records:
        identity = record.physical_identity
        wall = record.wall_candidate
        if (not identity.usable or not identity.candidate_identity_id or wall.is_curved
                or "non_simple_chain_topology_fallback_ordering" in wall.reason_codes):
            continue
        for primitive_id in identity.source_primitive_ids:
            line = source_lines_by_primitive.get(str(primitive_id))
            data = None if line is None else _source_line_axis_data(line, opening)
            if data is None:
                continue
            p_lo, p_hi, offset = data
            endpoint = p_hi if role == "left" else p_lo
            if (abs(endpoint - edge) > snap_tol
                    or offset < cross_lo - pixel_tol or offset > cross_hi + pixel_tol
                    or min(p_hi, hi) - max(p_lo, lo) <= pixel_tol):
                continue
            source_members += 1
            locally_owned = False
            points = wall.centerline_pts
            for start, end in zip(points, points[1:]):
                local = _source_line_axis_data((*start, *end), opening)
                if local is None:
                    continue
                s_lo, s_hi, s_offset = local
                s_edge = s_hi if role == "left" else s_lo
                if (abs(s_edge - edge) <= snap_tol
                        and cross_lo - snap_tol <= s_offset <= cross_hi + snap_tol
                        and min(s_hi, p_hi, hi) - max(s_lo, p_lo, lo) > pixel_tol):
                    locally_owned = True
                    break
            if locally_owned:
                owners.append(((cross_lo + cross_hi) / 2.0, record))
                break
    if not owners:
        reason = (
            f"raster_corner_leg_{role}_local_wall_owner_unmapped"
            if source_members else f"raster_corner_leg_{role}_source_primitive_unmapped"
        )
        return _HostBandResolution(EvidenceResolutionStatus.CORROBORATED, (), (reason,))
    status, normalized, reasons = _normalize_role_candidates(
        owners, equivalence, cross_hi - cross_lo + 2.0 * pixel_tol,
    )
    if status is not EvidenceResolutionStatus.CORROBORATED:
        return _HostBandResolution(status, (), reasons)
    if len(normalized) != 1:
        return _HostBandResolution(
            EvidenceResolutionStatus.CONFLICT, (),
            ("multiple_authenticated_raster_corner_leg_hosts",),
        )
    role_owner = normalized[0]
    identity_id = str(role_owner.record.physical_identity.candidate_identity_id or "").strip()
    if not identity_id:
        return _HostBandResolution(
            EvidenceResolutionStatus.ABSTAINED, (), (HOST_EQUIVALENCE_UNAVAILABLE,))
    return _HostBandResolution(
        EvidenceResolutionStatus.CORROBORATED,
        (_HostBand(
            member_ids=(str(role_owner.record.wall_candidate_id),),
            member_candidate_identity_ids=(identity_id,),
            member_equivalence_groups=(tuple(role_owner.candidate_group),),
            center_offset=float(role_owner.offset),
        ),),
        (RASTER_CORNER_LEG_HOST_RESOLVED,),
    )


def _resolve_raster_corner_leg_host(
    authority: PhysicalOpeningAuthority,
    opening_record: PhysicalOpeningExistenceRecord,
    records: Sequence[PhysicalWallCandidateRecord],
    opening: _OpeningGeometry,
    equivalence: PhysicalWallEquivalenceResolution,
    source_observation_ids: Sequence[str],
) -> _HostBandResolution:
    visibility = authority.source_visibility_authority()
    if type(visibility) is not SourceVisibilityAuthority:
        return _HostBandResolution(EvidenceResolutionStatus.CORROBORATED, ())
    support = []
    for observation_id in opening_record.source_observation_ids:
        result = visibility.resolve_raster_opening_primitive(ObservationSelector(
            document_id=opening_record.document_id, revision_id=opening_record.revision_id,
            source_sha256=opening_record.source_sha256, snapshot_id=opening_record.snapshot_id,
            observation_id=observation_id,
        ))
        if result.status is not EvidenceResolutionStatus.CORROBORATED or result.observation is None:
            return _HostBandResolution(
                EvidenceResolutionStatus.ABSTAINED, (),
                ("raster_corner_leg_support_unavailable",),
            )
        support.append(result.observation)
    return _resolve_raster_corner_leg_host_from_records(
        support, records, opening, equivalence,
        _authenticated_raster_source_lines(authority, opening_record, source_observation_ids),
    )


def _resolve_host_bands(
    records: Sequence[PhysicalWallCandidateRecord],
    opening: _OpeningGeometry,
    equivalence: PhysicalWallEquivalenceResolution,
) -> _HostBandResolution:
    left_raw: list[tuple[float, PhysicalWallCandidateRecord]] = []
    right_raw: list[tuple[float, PhysicalWallCandidateRecord]] = []

    for record in records:
        data = _candidate_axis_data(record, opening)
        if data is None:
            continue
        _along_min, _along_max, offset = data
        roles = _host_roles_from_axis_data(data, opening)
        if "left" in roles:
            left_raw.append((offset, record))
        if "right" in roles:
            right_raw.append((offset, record))

    if not left_raw and not right_raw:
        return _HostBandResolution(EvidenceResolutionStatus.CORROBORATED, (), ())
    pair_lookup = _pair_lookup(equivalence)
    group_lookup = _equivalence_group_lookup(equivalence)

    relevant_wall_ids = {
        record.wall_candidate_id for _offset, record in (*left_raw, *right_raw)
    }
    ambiguous_relevant_ids = relevant_wall_ids & set(equivalence.ambiguous_wall_ids)
    if ambiguous_relevant_ids:
        explained_ambiguous_wall_ids = {
            wall_id
            for pair, classification in pair_lookup.items()
            if classification
            is PhysicalEquivalenceClass.AMBIGUOUS_PHYSICAL_EQUIVALENCE
            for wall_id in pair
        }
        if not ambiguous_relevant_ids <= explained_ambiguous_wall_ids:
            return _HostBandResolution(
                EvidenceResolutionStatus.CONFLICT,
                (),
                (HOST_EQUIVALENCE_AMBIGUOUS,),
            )

    axis_tol = max(0.5, opening.thickness * 0.05)
    left_status, left_candidates, left_reasons = _normalize_role_candidates(
        left_raw,
        equivalence,
        axis_tol,
        pair_lookup=pair_lookup,
        group_lookup=group_lookup,
    )
    if left_status is not EvidenceResolutionStatus.CORROBORATED:
        return _HostBandResolution(left_status, (), left_reasons)
    right_status, right_candidates, right_reasons = _normalize_role_candidates(
        right_raw,
        equivalence,
        axis_tol,
        pair_lookup=pair_lookup,
        group_lookup=group_lookup,
    )
    if right_status is not EvidenceResolutionStatus.CORROBORATED:
        return _HostBandResolution(right_status, (), right_reasons)

    face_breaks: list[_FaceBreak] = []
    for left in left_candidates:
        matches = [right for right in right_candidates if abs(right.offset - left.offset) <= axis_tol]
        for right in matches:
            face_breaks.append(_FaceBreak(left=left, right=right, offset=left.offset))

    bands: list[_HostBand] = []
    thickness_tol = max(0.75, opening.thickness * 0.15)
    proximity_limit = max(24.0, opening.thickness * 3.0)
    for index, first in enumerate(face_breaks):
        for second in face_breaks[index + 1 :]:
            separation = abs(second.offset - first.offset)
            if abs(separation - opening.thickness) > thickness_tol:
                continue
            center_offset = (first.offset + second.offset) / 2.0
            if abs(center_offset) > proximity_limit:
                continue

            role_members = (first.left, first.right, second.left, second.right)
            member_ids = tuple(sorted(member.record.wall_candidate_id for member in role_members))
            if len(set(member_ids)) != 4:
                continue

            candidate_identity_ids: list[str] = []
            groups: list[tuple[str, ...]] = []
            valid = True
            for member in role_members:
                identity = member.record.physical_identity
                if not identity.usable or not identity.candidate_identity_id:
                    valid = False
                    break
                candidate_identity_ids.append(str(identity.candidate_identity_id))
                groups.append(tuple(sorted(member.candidate_group)))
            if not valid:
                continue

            bands.append(
                _HostBand(
                    member_ids=member_ids,
                    member_candidate_identity_ids=tuple(sorted(candidate_identity_ids)),
                    member_equivalence_groups=tuple(sorted(set(groups))),
                    center_offset=center_offset,
                )
            )

    unique: dict[
        tuple[tuple[str, ...], tuple[tuple[str, ...], ...]], _HostBand
    ] = {}
    for band in bands:
        key = (band.member_ids, band.member_equivalence_groups)
        unique.setdefault(key, band)
    resolved = tuple(sorted(unique.values(), key=lambda item: (item.member_ids, item.member_equivalence_groups)))
    if len(resolved) == 1:
        center_tol = max(DEFAULT_GAP_SNAP_TOLERANCE_PT, thickness_tol)
        if abs(resolved[0].center_offset) > center_tol:
            return _HostBandResolution(
                EvidenceResolutionStatus.ABSTAINED,
                (),
                (HOST_BAND_CENTER_MISMATCH,),
            )
    return _HostBandResolution(EvidenceResolutionStatus.CORROBORATED, resolved, ())


def _host_bands(
    records: Sequence[PhysicalWallCandidateRecord],
    opening: _OpeningGeometry,
    equivalence: PhysicalWallEquivalenceResolution,
) -> tuple[_HostBand, ...]:
    """Compatibility facade for focused tests; authority uses _resolve_host_bands."""
    result = _resolve_host_bands(records, opening, equivalence)
    return result.bands if result.status is EvidenceResolutionStatus.CORROBORATED else ()


__all__ = [
    "OPENING_HOST_BINDING_SCHEMA_VERSION",
    "NativeCornerJambCandidate",
    "OpeningHostBindingAuthority",
    "OpeningHostBindingProducer",
    "OpeningHostBindingRecord",
    "OpeningHostBindingResult",
    "OpeningHostBindingSelector",
    "OpeningHostWallUniverseAuthority",
    "OpeningHostWallUniverseProducer",
    "OpeningHostWallUniverseResult",
    "OpeningHostWallUniverseSelector",
    "resolve_native_corner_jamb_host_candidate",
]
