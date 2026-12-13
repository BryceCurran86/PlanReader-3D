"""Producer-owned source-space opening/host whole-wall frame authority.

This module publishes only source-space geometry (PDF points) for an exact G17
physical opening whose unique host binding has already been proved.  Unlike the
superseded opening-local implementation, the frame extent is derived from a
producer-owned connected whole-wall component built from the complete sealed
physical-wall candidate scope and all corroborated same-wall opening bindings.

A local host binding is an authenticated edge between wall-band fragments; it is
not itself global wall identity.  Aligned fragments outside the selected
connected component must be positively DISTINCT from every component member or
publication fails closed.  Geometry, confidence, nearest/first choice, candidate
IDs, or caller-provided completeness never establish physical identity.

This authority does not establish physical scale, metric geometry, opening
height/vertical placement, deduction permission, net wall area, FIRM/commercial
publication, or JobHub data.
"""
from __future__ import annotations

from dataclasses import dataclass
import math
from types import MappingProxyType
from typing import Mapping, Optional

from pb_migration_contracts import EvidenceResolutionStatus, stable_contract_id
import pb_opening_host_binding_authority as host_geometry
from pb_opening_host_binding_authority import (
    OPENING_HOST_BINDING_RESOLVED,
    OpeningHostBindingAuthority,
    OpeningHostBindingSelector,
)
from pb_physical_opening_authority import (
    PHYSICAL_OPENING_EXISTS,
    RASTER_CORNER_FRAMED_OPENING_LEG,
    RASTER_DOOR_SWING_WALL_BAND_INTERRUPTION,
    RASTER_FRAMED_WALL_BAND_INTERRUPTION,
    PhysicalOpeningAuthority,
)
from pb_physical_wall_candidate_authority import (
    BOUNDARY_EVALUATION_EVALUATED,
    PHYSICAL_WALL_CANDIDATE_SCOPE_RESOLVED,
    PhysicalWallCandidateAuthority,
    PhysicalWallCandidateRecord,
    PhysicalWallCandidateSelector,
    repeated_raster_drafting_motif_wall_ids,
)
from pb_physical_wall_identity import PhysicalEquivalenceClass
from pb_source_observation_authority import ObservationSelector
from pb_source_visibility_authority import RASTER_OPENING_PRIMITIVE_RENDER_DPI, SourceVisibilityAuthority
from pb_raster_opening_source_primitives import RASTER_WALL_BAND_END, RASTER_WALL_BAND_FACE
from pb_raster_source_wall_frame_projection import source_edge_axis_projection

OPENING_HOST_FRAME_SCHEMA_VERSION = "1.3.0"
OPENING_HOST_FRAME_RESOLVED = "opening_host_frame_resolved"
OPENING_HOST_FRAME_ALIGNED_MOTIF_FRAGMENTS_SKIPPED = (
    "opening_host_frame_aligned_motif_fragments_skipped"
)
OPENING_HOST_FRAME_OPENING_UNAVAILABLE = "opening_host_frame_opening_unavailable"
OPENING_HOST_FRAME_HOST_UNAVAILABLE = "opening_host_frame_host_unavailable"
OPENING_HOST_FRAME_WALL_UNAVAILABLE = "opening_host_frame_wall_unavailable"
OPENING_HOST_FRAME_WHOLE_WALL_UNPROVEN = "opening_host_frame_whole_wall_unproven"
OPENING_HOST_FRAME_SCOPE_MISMATCH = "opening_host_frame_scope_mismatch"
OPENING_HOST_FRAME_GEOMETRY_UNAVAILABLE = "opening_host_frame_geometry_unavailable"
OPENING_HOST_FRAME_GEOMETRY_INVALID = "opening_host_frame_geometry_invalid"

_PRODUCER_SEAL = object()
_AUTHORITY_SEAL = object()
_Key = tuple[str, str, str, str, str, str, str]
_Point = tuple[float, float]
_Group = tuple[str, ...]
_BandNode = tuple[_Group, ...]
_COORD_TOL = 1e-6


def _require_nonempty(value: object, field_name: str) -> str:
    if type(value) is not str or not value or value != value.strip():
        raise ValueError(f"{field_name} must be a non-empty canonical string")
    return value


def _host_frame_scope_base_ready(wall_scope) -> bool:
    """Corroborated sealed wall scope with equivalence; completeness separate."""
    return (
        wall_scope.status is EvidenceResolutionStatus.CORROBORATED
        and wall_scope.proposition == PHYSICAL_WALL_CANDIDATE_SCOPE_RESOLVED
        and wall_scope.equivalence is not None
    )


def _host_frame_incomplete_scope_boundary_ready(wall_scope) -> bool:
    """Incomplete page/viewport scopes need evaluated boundary evidence first.

    ``scope_complete`` is page-wide: one cropped dangling end marks the whole
    sheet incomplete. Host-frame extent only needs the selected connected
    component to be free of that same boundary cut. The producer-owned
    boundary evaluation already classifies each candidate; without it an
    incomplete scope remains unusable.
    """
    boundary_eval = getattr(wall_scope, "boundary_evaluation", None)
    return (
        boundary_eval is not None
        and boundary_eval.status == BOUNDARY_EVALUATION_EVALUATED
    )


def _host_frame_component_boundary_clean(wall_scope, component_ids) -> bool:
    """Every selected whole-wall member must be evaluated and untainted."""
    if wall_scope.scope_complete:
        return True
    boundary_eval = getattr(wall_scope, "boundary_evaluation", None)
    if (
        boundary_eval is None
        or boundary_eval.status != BOUNDARY_EVALUATION_EVALUATED
        or not component_ids
    ):
        return False
    return all(boundary_eval.is_boundary_clean(wall_id) for wall_id in component_ids)


def _dot(point: _Point, axis: _Point) -> float:
    return point[0] * axis[0] + point[1] * axis[1]


def _cross(left: _Point, right: _Point) -> float:
    return left[0] * right[1] - left[1] * right[0]


def _point_from_basis(u: float, n: float, axis: _Point, normal: _Point) -> _Point:
    return (
        u * axis[0] + n * normal[0],
        u * axis[1] + n * normal[1],
    )


def _cluster_offsets(values: list[float], tolerance: float) -> tuple[float, ...]:
    if not values:
        return ()
    groups: list[list[float]] = []
    for value in sorted(values):
        if not groups or abs(value - groups[-1][-1]) > tolerance:
            groups.append([value])
        else:
            groups[-1].append(value)
    return tuple(sum(group) / len(group) for group in groups)


def _equivalence_group_for(equivalence, wall_id: str) -> _Group | None:
    matches = {tuple(sorted(str(member) for member in group))
               for group in equivalence.equivalence_groups if wall_id in group}
    if len(matches) > 1:
        return None
    return next(iter(matches)) if matches else (str(wall_id),)


def _band_node(side_ids: tuple[str, ...], equivalence) -> _BandNode | None:
    groups = {_equivalence_group_for(equivalence, wall_id) for wall_id in side_ids}
    return None if None in groups else tuple(sorted(groups))


def _node_member_ids(node: _BandNode) -> tuple[str, ...]:
    return tuple(sorted({wall_id for group in node for wall_id in group}))


def _source_equivalence_group_overlap_members(equivalence) -> frozenset[str]:
    """An original physical wall cannot occupy incompatible SAME groups."""
    first_by_member: dict[str, tuple[str, ...]] = {}
    unsafe: set[str] = set()
    for raw_group in getattr(equivalence, "equivalence_groups", ()):
        normalized = tuple(sorted(str(member) for member in raw_group))
        if len(normalized) != len(set(normalized)):
            # Duplicate original wall membership is not a second witness.
            unsafe.update(normalized)
        for member in normalized:
            previous = first_by_member.get(member)
            if previous is not None and previous != normalized:
                unsafe.update(previous)
                unsafe.update(normalized)
            else:
                first_by_member.setdefault(member, normalized)
    return frozenset(unsafe)


def _source_equivalence_group_pair_conflicts(equivalence) -> frozenset[tuple[str, str]]:
    """Exact source SAME group cannot coexist with an issued non-SAME pair."""
    groups_by_member: dict[str, set[int]] = {}
    for index, group in enumerate(getattr(equivalence, "equivalence_groups", ())):
        for member in group:
            groups_by_member.setdefault(str(member), set()).add(index)
    conflicted: set[tuple[str, str]] = set()
    for left, right, raw in equivalence.pair_classifications:
        try:
            issued = PhysicalEquivalenceClass(raw)
        except (TypeError, ValueError):
            # An explicitly malformed original issuer is an unknown source
            # claim, never permission to trust a contrary positive SAME group.
            issued = PhysicalEquivalenceClass.AMBIGUOUS_PHYSICAL_EQUIVALENCE
        if issued is PhysicalEquivalenceClass.SAME_PHYSICAL_WALL:
            continue
        left_id, right_id = str(left), str(right)
        if groups_by_member.get(left_id, set()) & groups_by_member.get(right_id, set()):
            conflicted.add(tuple(sorted((left_id, right_id))))
    return frozenset(conflicted)


def _source_equivalence_group_unsafe_members(equivalence) -> frozenset[str]:
    """Veto the entire original SAME identity when any pair contradicts it."""
    unsafe = set(_source_equivalence_group_overlap_members(equivalence))
    conflicted_pairs = _source_equivalence_group_pair_conflicts(equivalence)
    for raw_group in getattr(equivalence, "equivalence_groups", ()):
        group = {str(member) for member in raw_group}
        if any(left in group and right in group
               for left, right in conflicted_pairs):
            unsafe.update(group)
    return frozenset(unsafe)


def _pair_lookup(equivalence) -> dict[tuple[str, str], PhysicalEquivalenceClass]:
    group_conflicts = _source_equivalence_group_pair_conflicts(equivalence)
    result: dict[tuple[str, str], PhysicalEquivalenceClass] = {}
    for left, right, raw in equivalence.pair_classifications:
        key = tuple(sorted((str(left), str(right))))
        try:
            classification = PhysicalEquivalenceClass(raw)
        except (TypeError, ValueError):
            # Malformed issuer classes are contradictory source evidence, not
            # permission to ignore an observed wall-pair relationship.
            classification = PhysicalEquivalenceClass.AMBIGUOUS_PHYSICAL_EQUIVALENCE
        if key in group_conflicts:
            # A source-issued SAME cluster and a source-issued DISTINCT pair
            # are contradictory W4 physical facts, not exclusion authority.
            classification = PhysicalEquivalenceClass.AMBIGUOUS_PHYSICAL_EQUIVALENCE
        # Conflicting original SAME/DISTINCT/AMBIGUOUS pair receipts must
        # be monotonic: a later repeated record can never erase a conflict
        # already observed for the same physical wall pair. No source-order
        # tie-breaking is a legitimate whole-wall frame authority.
        prior = result.get(key)
        if prior is PhysicalEquivalenceClass.AMBIGUOUS_PHYSICAL_EQUIVALENCE:
            classification = prior
        elif prior is not None and prior is not classification:
            classification = PhysicalEquivalenceClass.AMBIGUOUS_PHYSICAL_EQUIVALENCE
        result[key] = classification
    return result


def _valid_aperture_geometry(geometry) -> bool:
    try:
        if any(len(getattr(geometry, key)) != 2 for key in ("origin", "axis", "normal")):
            return False
        values = (*geometry.origin, *geometry.axis, *geometry.normal,
                  geometry.length, geometry.thickness)
        return (all(isinstance(v, (int, float)) and not isinstance(v, bool)
                    and math.isfinite(v) for v in values)
                and geometry.length > 0.0 and geometry.thickness > 0.0
                and math.isclose(math.hypot(*geometry.axis), 1.0, rel_tol=1e-9, abs_tol=1e-9)
                and math.isclose(math.hypot(*geometry.normal), 1.0, rel_tol=1e-9, abs_tol=1e-9)
                and abs(_dot(geometry.axis, geometry.normal)) <= 1e-9)
    except (AttributeError, TypeError, ValueError, OverflowError):
        return False


@dataclass(frozen=True)
class OpeningHostFrameSelector:
    document_id: str
    revision_id: str
    source_sha256: str
    snapshot_id: str
    page_id: str
    decision_scope_id: str
    opening_identity_id: str

    def __post_init__(self) -> None:
        for name in (
            "document_id",
            "revision_id",
            "source_sha256",
            "snapshot_id",
            "page_id",
            "decision_scope_id",
            "opening_identity_id",
        ):
            _require_nonempty(getattr(self, name), name)

    @property
    def key(self) -> _Key:
        return (
            self.document_id,
            self.revision_id,
            self.source_sha256,
            self.snapshot_id,
            self.page_id,
            self.decision_scope_id,
            self.opening_identity_id,
        )


@dataclass(frozen=True)
class OpeningHostFrameEvidence:
    selector: OpeningHostFrameSelector
    record_id: str
    opening_identity_id: str
    host_binding_record_id: str
    host_wall_id: str
    whole_wall_frame_id: str | None
    whole_wall_candidate_ids: tuple[str, ...]
    source_observation_ids: tuple[str, ...]
    origin_pt: tuple[float, float]
    axis_unit: tuple[float, float]
    normal_unit: tuple[float, float]
    u0_pt: float
    u1_pt: float
    wall_thickness_pt: float
    whole_wall_length_pt: float | None = None
    coordinate_unit: str = "pdf_point"
    schema_version: str = OPENING_HOST_FRAME_SCHEMA_VERSION


@dataclass(frozen=True)
class OpeningHostFrameResult:
    status: EvidenceResolutionStatus
    reason_codes: tuple[str, ...]
    evidence: OpeningHostFrameEvidence | None = None
    schema_version: str = OPENING_HOST_FRAME_SCHEMA_VERSION


@dataclass(frozen=True)
class _ScopeBinding:
    opening: object
    geometry: object
    binding: object
    left_node: _BandNode
    right_node: _BandNode


@dataclass(frozen=True)
class _WholeWallFrame:
    origin: _Point
    axis: _Point
    normal: _Point
    u0: float
    u1: float
    wall_thickness: float
    whole_wall_length: float
    frame_id: str
    candidate_ids: tuple[str, ...]
    source_observation_ids: tuple[str, ...]
    skipped_motif_wall_ids: tuple[str, ...] = ()
    skipped_native_overlay_wall_ids: tuple[str, ...] = ()


def _blocked(
    status: EvidenceResolutionStatus,
    *reasons: str,
) -> OpeningHostFrameResult:
    clean = tuple(dict.fromkeys(str(reason) for reason in reasons if str(reason)))
    return OpeningHostFrameResult(
        status=status,
        reason_codes=clean or ("opening_host_frame_unavailable",),
        evidence=None,
    )


class OpeningHostFrameAuthority:
    """Sealed selector-only lookup for published source-space host frames."""

    def __init__(
        self,
        results: Mapping[_Key, OpeningHostFrameResult],
        *,
        _seal: object = None,
    ) -> None:
        if _seal is not _AUTHORITY_SEAL:
            raise ValueError("OpeningHostFrameAuthority is producer-owned")
        self._results = MappingProxyType(dict(results))

    def resolve(self, selector: OpeningHostFrameSelector) -> OpeningHostFrameResult:
        if type(selector) is not OpeningHostFrameSelector:
            raise TypeError("selector must be OpeningHostFrameSelector")
        result = self._results.get(selector.key)
        if result is not None:
            return result
        return _blocked(
            EvidenceResolutionStatus.ABSTAINED,
            "opening_host_frame_record_unavailable",
        )


class OpeningHostFrameProducer:
    """Trusted writer that re-proves a shared whole-wall source-space frame."""

    def __init__(
        self,
        physical_opening_authority: PhysicalOpeningAuthority,
        host_binding_authority: OpeningHostBindingAuthority,
        physical_wall_candidate_authority: PhysicalWallCandidateAuthority,
        *,
        supplemental_wall_candidate_authority: Optional[
            PhysicalWallCandidateAuthority
        ] = None,
        raster_split_frame_shadow: bool = False,
        source_fragment_roles_shadow: bool = False,
        flank_snap_end_tolerance_shadow: bool = False,
        flank_source_straight_shadow: bool = False,
        raster_structural_rival_shadow: bool = False,
        _seal: object = None,
    ) -> None:
        if _seal is not _PRODUCER_SEAL:
            raise TypeError("OpeningHostFrameProducer must be obtained from from_authorities()")
        if type(physical_opening_authority) is not PhysicalOpeningAuthority:
            raise TypeError("physical_opening_authority must be producer-owned")
        if type(physical_opening_authority.source_visibility_authority()) is not SourceVisibilityAuthority:
            raise TypeError("physical_opening_authority must be visibility-backed")
        if type(host_binding_authority) is not OpeningHostBindingAuthority:
            raise TypeError("host_binding_authority must be producer-owned")
        if type(physical_wall_candidate_authority) is not PhysicalWallCandidateAuthority:
            raise TypeError("physical_wall_candidate_authority must be producer-owned")
        if (
            supplemental_wall_candidate_authority is not None
            and type(supplemental_wall_candidate_authority) is not PhysicalWallCandidateAuthority
        ):
            raise TypeError("supplemental_wall_candidate_authority must be producer-owned")
        if type(raster_split_frame_shadow) is not bool:
            raise TypeError("raster_split_frame_shadow must be a bool")
        if type(source_fragment_roles_shadow) is not bool:
            raise TypeError("source_fragment_roles_shadow must be a bool")
        if type(raster_structural_rival_shadow) is not bool:
            raise TypeError("raster_structural_rival_shadow must be a bool")
        for policy_name, policy_value in (
            ("flank_snap_end_tolerance_shadow", flank_snap_end_tolerance_shadow),
            ("flank_source_straight_shadow", flank_source_straight_shadow),
        ):
            if type(policy_value) is not bool:
                raise TypeError(f"{policy_name} must be a bool")
        if (flank_snap_end_tolerance_shadow or flank_source_straight_shadow) and supplemental_wall_candidate_authority is None:
            raise ValueError("flank recovery requires a supplemental source authority")
        if source_fragment_roles_shadow and supplemental_wall_candidate_authority is None:
            raise ValueError("source fragment roles require a supplemental source authority")
        self._opening = physical_opening_authority
        self._host = host_binding_authority
        self._walls = physical_wall_candidate_authority
        self._supplemental_walls = supplemental_wall_candidate_authority
        # Opt-in diagnostic ONLY: never enabled in the default composition.
        self._raster_split_frame_shadow = raster_split_frame_shadow
        self._source_fragment_roles_shadow = source_fragment_roles_shadow
        self._flank_snap_end_tolerance_shadow = flank_snap_end_tolerance_shadow
        self._flank_source_straight_shadow = flank_source_straight_shadow
        # Report only: off-centre fragments proven to be solid wall ink. No decision ever reads this.
        self._raster_structural_rival_shadow = raster_structural_rival_shadow
        self._structural_rival_records: dict[tuple[str, str, str], dict] = {}
        self._results: dict[_Key, OpeningHostFrameResult] = {}
        # Proven representative selectors for this exact canonical frame.
        # Keep witnesses separate: shared-wall source_observation_ids may
        # also include a real sibling opening and cannot authorize revocation.
        self._accepted_opening_selectors: dict[_Key, set[ObservationSelector]] = {}

    @classmethod
    def from_authorities(
        cls,
        *,
        physical_opening_authority: PhysicalOpeningAuthority,
        host_binding_authority: OpeningHostBindingAuthority,
        physical_wall_candidate_authority: PhysicalWallCandidateAuthority,
        supplemental_wall_candidate_authority: Optional[
            PhysicalWallCandidateAuthority
        ] = None,
        raster_split_frame_shadow: bool = False,
        source_fragment_roles_shadow: bool = False,
        flank_snap_end_tolerance_shadow: bool = False,
        flank_source_straight_shadow: bool = False,
        raster_structural_rival_shadow: bool = False,
    ) -> "OpeningHostFrameProducer":
        return cls(
            physical_opening_authority,
            host_binding_authority,
            physical_wall_candidate_authority,
            supplemental_wall_candidate_authority=supplemental_wall_candidate_authority,
            raster_split_frame_shadow=raster_split_frame_shadow,
            source_fragment_roles_shadow=source_fragment_roles_shadow,
            flank_snap_end_tolerance_shadow=flank_snap_end_tolerance_shadow,
            flank_source_straight_shadow=flank_source_straight_shadow,
            raster_structural_rival_shadow=raster_structural_rival_shadow,
            _seal=_PRODUCER_SEAL,
        )

    def structural_rival_shadow(self) -> tuple[Mapping[str, object], ...]:
        """What the report-only structural rival proof would add; empty unless it was switched on."""
        return tuple(MappingProxyType(dict(self._structural_rival_records[key]))
                     for key in sorted(self._structural_rival_records))

    def _raster_wall_band_boxes(self, selector) -> tuple[tuple[bool, float, float, float, float], ...]:
        """The page's solid wall bands, (horizontal, along_lo, along_hi, across_lo, across_hi), from authenticated receipts.

        A band is two ``raster_wall_band_face`` receipts of one extent joined by its two ``raster_wall_band_end`` receipts.
        """
        visibility = self._opening.source_visibility_authority()
        faces: set[tuple[float, float, float, float]] = set()
        ends: set[tuple[float, float, float, float]] = set()
        for observation_id in sorted(visibility.raster_opening_primitive_observation_ids_for_snapshot(selector.snapshot_id)):
            result = visibility.resolve_raster_opening_primitive(ObservationSelector(
                document_id=selector.document_id, revision_id=selector.revision_id,
                source_sha256=selector.source_sha256, snapshot_id=selector.snapshot_id, observation_id=observation_id))
            observation = result.observation
            if (result.status is not EvidenceResolutionStatus.CORROBORATED or observation is None
                    or observation.page_id != selector.page_id):
                continue
            line = host_geometry._line(observation)
            if line is not None and observation.observation_kind == RASTER_WALL_BAND_FACE:
                faces.add(line)
            elif line is not None and observation.observation_kind == RASTER_WALL_BAND_END:
                ends.add(line)
        bands = []
        for horizontal in (True, False):
            along, across = (0, 1) if horizontal else (1, 0)
            extents: dict[tuple[float, float], list[float]] = {}
            for face in faces:
                if face[across] == face[across + 2] and face[along] != face[along + 2]:
                    extents.setdefault((face[along], face[along + 2]), []).append(face[across])
            for (lo, hi), positions in extents.items():
                positions.sort()
                for index, low in enumerate(positions):
                    for high in positions[index + 1:]:
                        joined = [(x, low, x, high) if horizontal else (low, x, high, x) for x in (lo, hi)]
                        if all(end in ends for end in joined):
                            bands.append((horizontal, lo, hi, low, high))
        return tuple(sorted(bands))

    @staticmethod
    def _structural_rival_proof(record, geometry, bands) -> Optional[tuple[float, float]]:
        """(offset, band thickness) for the first segment beyond the centre tolerance but inside the host body that lies, over
        its whole length, in one solid band as thick as the host (the module's thickness tolerance); else None."""
        axis_x, axis_y = abs(float(geometry.axis[0])), abs(float(geometry.axis[1]))
        if min(axis_x, axis_y) > _COORD_TOL:
            return None
        horizontal = axis_y <= _COORD_TOL
        along, across = (0, 1) if horizontal else (1, 0)
        pixel = 72.0 / RASTER_OPENING_PRIMITIVE_RENDER_DPI
        allowance = host_geometry._RASTER_WHOLE_WALL_CENTER_TOL_PT + _COORD_TOL
        thickness = float(geometry.thickness)
        thickness_tol = max(0.75, thickness * 0.15)
        points = record.wall_candidate.centerline_pts
        for start, end in zip(points, points[1:]):
            data = host_geometry._source_line_axis_data((*start, *end), geometry)
            if data is None or not allowance < abs(data[2]) <= thickness / 2.0 + pixel:
                continue
            lo, hi = sorted((float(start[along]), float(end[along])))
            position = (float(start[across]) + float(end[across])) / 2.0
            for band_horizontal, a0, a1, c0, c1 in bands:
                if (band_horizontal == horizontal and a0 - pixel <= lo and hi <= a1 + pixel
                        and c0 - pixel <= position <= c1 + pixel and abs((c1 - c0) - thickness) <= thickness_tol):
                    return round(data[2], 4), round(c1 - c0, 4)
        return None

    def _note_structural_rival(self, binding, wall_id, record, geometry, bands, component_ids, pair_lookup, motif_ids):
        proof = self._structural_rival_proof(record, geometry, bands)
        if proof is None:
            return
        pairs = [(member, pair_lookup.get(tuple(sorted((wall_id, member))))) for member in component_ids]
        self._structural_rival_records[(str(binding.page_id), str(binding.record_id), str(wall_id))] = {
            "page_id": str(binding.page_id), "host_binding_id": str(binding.record_id), "wall_candidate_id": str(wall_id),
            "offset_pt": proof[0], "band_thickness_pt": proof[1],
            # whether the frame would need DISTINCT proof it does not have, by the live rival rule
            "would_abstain": any(
                kind is not PhysicalEquivalenceClass.DISTINCT_PHYSICAL_WALLS
                and not (kind is None and wall_id in motif_ids and member not in motif_ids)
                for member, kind in pairs),
        }

    def _scope_records_by_id(self, wall_scope, selector) -> dict[str, PhysicalWallCandidateRecord]:
        fields = ("document_id", "revision_id", "source_sha256", "snapshot_id", "page_id", "decision_scope_id")
        if any(getattr(wall_scope, name, None) != getattr(selector, name) for name in fields):
            return {}
        records_by_id = {}
        for record in wall_scope.records:
            key = str(record.wall_candidate_id)
            if key in records_by_id and records_by_id[key] != record:
                return {}
            records_by_id[key] = record
        supp_walls = getattr(self, "_supplemental_walls", None)
        if supp_walls is not None:
            supp_selector = PhysicalWallCandidateSelector(
                document_id=selector.document_id,
                revision_id=selector.revision_id,
                source_sha256=selector.source_sha256,
                snapshot_id=selector.snapshot_id,
                page_id=selector.page_id,
                decision_scope_id=selector.decision_scope_id,
            )
            supp_scope = supp_walls.resolve_scope(supp_selector)
            if (supp_scope.status is EvidenceResolutionStatus.CORROBORATED
                    and supp_scope.proposition == PHYSICAL_WALL_CANDIDATE_SCOPE_RESOLVED
                    and supp_scope.scope_complete is False
                    and supp_scope.equivalence is not None
                    and all(getattr(supp_scope, name) == getattr(selector, name) for name in fields)):
                for r in supp_scope.records:
                    existing = records_by_id.get(str(r.wall_candidate_id))
                    if existing is not None and existing != r:
                        return {}
                    records_by_id.setdefault(str(r.wall_candidate_id), r)
            else:
                return {}
        return records_by_id

    @staticmethod
    def _binding_nodes(binding, geometry, records_by_id, equivalence) -> tuple[_BandNode, _BandNode] | None:
        member_ids = tuple(str(wall_id) for wall_id in binding.member_wall_candidate_ids)
        if len(member_ids) != 4 or len(set(member_ids)) != 4:
            return None
        edge_tol = max(0.5, min(2.0, float(geometry.length) * 0.02))
        left: list[str] = []
        right: list[str] = []
        for wall_id in member_ids:
            record = records_by_id.get(wall_id)
            if record is None:
                return None
            data = host_geometry._candidate_axis_data(record, geometry)
            if data is None:
                return None
            along_min, along_max, _offset = data
            if along_min < -edge_tol and abs(along_max) <= edge_tol:
                left.append(wall_id)
            if along_max > float(geometry.length) + edge_tol and abs(
                along_min - float(geometry.length)
            ) <= edge_tol:
                right.append(wall_id)
        if len(left) != 2 or len(right) != 2:
            return None
        left_node = _band_node(tuple(sorted(left)), equivalence)
        right_node = _band_node(tuple(sorted(right)), equivalence)
        if not left_node or not right_node or left_node == right_node:
            return None
        return left_node, right_node

    def _raster_source_projection(self, *, record, opening, geometry, wall_scope):
        """Authenticate all source ancestors before deriving a local interval."""
        lines = host_geometry._authenticated_raster_source_lines(
            self._opening, opening, wall_scope.source_observation_ids)
        projection = source_edge_axis_projection(record, geometry, lines)
        if projection is None:
            return None
        required = set(record.physical_identity.source_primitive_ids)
        ownership: dict[str, set[str]] = {primitive_id: set() for primitive_id in required}
        visibility = self._opening.source_visibility_authority()
        for observation_id in wall_scope.source_observation_ids:
            result = visibility.resolve_visible(ObservationSelector(
                document_id=opening.document_id, revision_id=opening.revision_id,
                source_sha256=opening.source_sha256, snapshot_id=opening.snapshot_id,
                observation_id=observation_id))
            observation = result.observation
            if result.status is not EvidenceResolutionStatus.CORROBORATED or observation is None:
                continue
            primitive_id = str(observation.source_primitive_ref or "").removeprefix("visible:")
            if (primitive_id in required and observation.page_id == opening.page_id
                    and host_geometry._line(observation) == lines[primitive_id]):
                ownership[primitive_id].add(observation_id)
        if any(not ids for ids in ownership.values()):
            return None
        return projection, tuple(sorted({oid for ids in ownership.values() for oid in ids}))

    def _raster_binding_nodes(self, *, opening, binding, geometry, wall_scope):
        """Re-prove each two-member edge before putting it in the frame graph."""
        if opening.structural_pattern not in host_geometry.RASTER_WALL_BAND_HOST_PATTERNS:
            return None
        proof = host_geometry._resolve_raster_source_band_host(
            self._opening, opening, wall_scope.records, geometry,
            wall_scope.equivalence, wall_scope.source_observation_ids,
        )
        # The source-owner reason codes belong to the PRODUCER'S
        # OpeningHostBindingResult, never to its immutable binding record.
        # Re-resolve the exact original selector rather than trusting caller
        # metadata or weakening a source-band CONFLICT/ABSTAIN.
        alternate_source_proven = False
        if (
            self._raster_split_frame_shadow
            and proof.status is EvidenceResolutionStatus.CORROBORATED
            and not proof.bands
        ):
            selector = OpeningHostBindingSelector(
                document_id=binding.document_id,
                revision_id=binding.revision_id,
                source_sha256=binding.source_sha256,
                snapshot_id=binding.snapshot_id,
                page_id=binding.page_id,
                decision_scope_id=binding.decision_scope_id,
                opening_identity_id=binding.opening_identity_id,
            )
            bound = self._host.resolve(selector)
            alternate_source_proven = (
                bound.status is EvidenceResolutionStatus.CORROBORATED
                and bound.record is not None
                and bound.record.record_id == binding.record_id
                and tuple(bound.record.member_wall_candidate_ids)
                    == tuple(binding.member_wall_candidate_ids)
                and host_geometry.RASTER_SPLIT_CENTERLINE_HOST_RESOLVED
                    in bound.reason_codes
            )
        if alternate_source_proven:
            alternative = host_geometry._resolve_raster_split_centerline_host(
                wall_scope.records, geometry, wall_scope.equivalence,
            )
            if (alternative.status is EvidenceResolutionStatus.CORROBORATED
                    and len(alternative.bands) == 1):
                proof = alternative
        if (
            proof.status is EvidenceResolutionStatus.CORROBORATED
            and not proof.bands
            and self._supplemental_walls is not None
        ):
            selector = PhysicalWallCandidateSelector(
                document_id=binding.document_id,
                revision_id=binding.revision_id,
                source_sha256=binding.source_sha256,
                snapshot_id=binding.snapshot_id,
                page_id=binding.page_id,
                decision_scope_id=binding.decision_scope_id,
            )
            supplemental = self._supplemental_walls.resolve_scope(selector)
            if (
                supplemental.status is EvidenceResolutionStatus.CORROBORATED
                and supplemental.proposition == PHYSICAL_WALL_CANDIDATE_SCOPE_RESOLVED
                and supplemental.scope_complete is False
                and supplemental.equivalence is not None
                and all(getattr(supplemental, field, None) == getattr(binding, field)
                    for field in ("document_id", "revision_id", "source_sha256",
                        "snapshot_id", "page_id", "decision_scope_id"))
            ):
                mixed = host_geometry._resolve_opening_local_mixed_scope_source_band(
                    self._opening,
                    opening,
                    geometry,
                    wall_scope.records,
                    supplemental.records,
                    wall_scope.source_observation_ids,
                    supplemental.source_observation_ids,
                    source_fragment_roles_shadow=self._source_fragment_roles_shadow,
                    flank_snap_end_tolerance_shadow=self._flank_snap_end_tolerance_shadow,
                    flank_source_straight_shadow=self._flank_source_straight_shadow,
                )
                if (
                    mixed.status is EvidenceResolutionStatus.CORROBORATED
                    and len(mixed.bands) == 1
                ):
                    proof = mixed
        if (
            proof.status is not EvidenceResolutionStatus.CORROBORATED
            or len(proof.bands) != 1
            or tuple(sorted(binding.member_wall_candidate_ids)) != proof.bands[0].member_ids
        ):
            return None
        records = self._scope_records_by_id(wall_scope, binding)
        sides: dict[str, str] = {}
        tolerance = host_geometry.DEFAULT_GAP_SNAP_TOLERANCE_PT + _COORD_TOL
        for wall_id in proof.bands[0].member_ids:
            rec = records.get(wall_id)
            if rec is None:
                return None
            data = host_geometry._candidate_axis_data(rec, geometry)
            if data is None:
                source = self._raster_source_projection(record=rec,
                    opening=opening, geometry=geometry, wall_scope=wall_scope)
                if source is None:
                    return None
                data, _observation_ids = source
            lo, hi, _offset = data
            if lo < -tolerance and abs(hi) <= tolerance:
                role = "left"
            elif hi > geometry.length + tolerance and abs(lo - geometry.length) <= tolerance:
                role = "right"
            else:
                return None
            if role in sides:
                return None
            sides[role] = wall_id
        if set(sides) != {"left", "right"}:
            return None
        nodes = tuple(_band_node((sides[role],), wall_scope.equivalence) for role in ("left", "right"))
        return nodes if all(nodes) and nodes[0] != nodes[1] else None

    def _scope_bindings(
        self, *, wall_scope, selected_binding, selected_geometry,
        selected_opening=None, failure_reasons=None,
    ):
        def fail(reason):
            if failure_reasons is not None:
                failure_reasons.append(reason)
            return None

        equivalence = wall_scope.equivalence
        if equivalence is None:
            return fail("opening_host_frame_equivalence_unavailable")
        records_by_id = self._scope_records_by_id(wall_scope, selected_binding)
        center_tol = max(0.75, float(selected_geometry.thickness) * 0.15)
        thickness_tol = max(0.75, float(selected_geometry.thickness) * 0.15)
        discovered: dict[str, object] = {}

        observation_ids = set(wall_scope.source_observation_ids)
        raster_scope = (
            selected_opening is not None
            and selected_opening.structural_pattern in host_geometry.RASTER_WALL_BAND_HOST_PATTERNS
        )
        if raster_scope:
            visibility = self._opening.source_visibility_authority()
            for observation_id in visibility.raster_opening_primitive_observation_ids_for_snapshot(
                selected_binding.snapshot_id
            ):
                receipt = visibility.resolve_raster_opening_primitive(ObservationSelector(
                    document_id=selected_binding.document_id,
                    revision_id=selected_binding.revision_id,
                    source_sha256=selected_binding.source_sha256,
                    snapshot_id=selected_binding.snapshot_id,
                    observation_id=observation_id,
                ))
                if receipt.status is not EvidenceResolutionStatus.CORROBORATED or receipt.observation is None:
                    return fail("opening_host_frame_raster_scope_integrity_unproven")
                if receipt.observation.page_id == selected_binding.page_id:
                    observation_ids.add(observation_id)

        for observation_id in sorted(observation_ids):
            selector = ObservationSelector(
                document_id=selected_binding.document_id,
                revision_id=selected_binding.revision_id,
                source_sha256=selected_binding.source_sha256,
                snapshot_id=selected_binding.snapshot_id,
                observation_id=observation_id,
            )
            result = self._opening.prove_existence(selector)
            opening = result.existence_record
            if (
                result.status is EvidenceResolutionStatus.CORROBORATED
                and result.proposition == PHYSICAL_OPENING_EXISTS
                and opening is not None
                and opening.page_id == selected_binding.page_id
            ):
                discovered.setdefault(opening.record_id, opening)

        contexts: list[_ScopeBinding] = []
        selected_seen = False
        for opening in discovered.values():
            geometry = host_geometry._opening_geometry(self._opening, opening)
            if geometry is None:
                continue
            axis = (float(geometry.axis[0]), float(geometry.axis[1]))
            selected_axis = (
                float(selected_geometry.axis[0]),
                float(selected_geometry.axis[1]),
            )
            if abs(_cross(axis, selected_axis)) > _COORD_TOL:
                continue
            delta = (
                float(geometry.origin[0]) - float(selected_geometry.origin[0]),
                float(geometry.origin[1]) - float(selected_geometry.origin[1]),
            )
            selected_normal = (
                float(selected_geometry.normal[0]),
                float(selected_geometry.normal[1]),
            )
            if abs(_dot(delta, selected_normal)) > center_tol:
                continue
            if not math.isclose(
                float(geometry.thickness),
                float(selected_geometry.thickness),
                rel_tol=1e-6,
                abs_tol=thickness_tol,
            ):
                continue

            binding_selector = OpeningHostBindingSelector(
                document_id=selected_binding.document_id,
                revision_id=selected_binding.revision_id,
                source_sha256=selected_binding.source_sha256,
                snapshot_id=selected_binding.snapshot_id,
                page_id=selected_binding.page_id,
                decision_scope_id=selected_binding.decision_scope_id,
                opening_identity_id=opening.record_id,
            )
            binding_result = self._host.resolve(binding_selector)
            if (
                binding_result.status is not EvidenceResolutionStatus.CORROBORATED
                or binding_result.record is None
                or OPENING_HOST_BINDING_RESOLVED not in binding_result.reason_codes
            ):
                # Whole-wall frames are built from corroborated same-wall host
                # bindings only. An aligned physical opening that still lacks a
                # host is not a frame-graph edge and must not poison unrelated
                # hosted openings on the same centreline.
                continue
            candidate_binding = binding_result.record
            nodes = self._binding_nodes(
                candidate_binding,
                geometry,
                records_by_id,
                equivalence,
            )
            if nodes is None and raster_scope and len(candidate_binding.member_wall_candidate_ids) == 2:
                nodes = self._raster_binding_nodes(
                    opening=opening, binding=candidate_binding,
                    geometry=geometry, wall_scope=wall_scope,
                )
            if nodes is None:
                if candidate_binding.record_id == selected_binding.record_id:
                    return fail("opening_host_frame_connected_edge_unproven")
                # Another hosted opening on this centreline that cannot form
                # left/right nodes is omitted from the graph; it does not
                # retract the selected opening's own corroborated host edge.
                continue
            left_node, right_node = nodes
            contexts.append(
                _ScopeBinding(
                    opening=opening,
                    geometry=geometry,
                    binding=candidate_binding,
                    left_node=left_node,
                    right_node=right_node,
                )
            )
            if candidate_binding.record_id == selected_binding.record_id:
                selected_seen = True

        if not selected_seen:
            return fail("opening_host_frame_selected_opening_not_discovered")
        return tuple(contexts)

    def _raster_component_source_face_profiles(self, contexts, normal):
        """Independently authenticate each solid flank in the selected frame basis."""
        from pb_raster_frame_flank_evidence import flank_profiles
        profiles = []
        visibility = self._opening.source_visibility_authority()
        for context in contexts:
            opening = context.opening
            support = []
            for observation_id in opening.source_observation_ids:
                result = visibility.resolve_raster_opening_primitive(ObservationSelector(
                    document_id=opening.document_id,
                    revision_id=opening.revision_id,
                    source_sha256=opening.source_sha256,
                    snapshot_id=opening.snapshot_id,
                    observation_id=observation_id,
                ))
                observation = result.observation
                if (result.status is not EvidenceResolutionStatus.CORROBORATED
                        or observation is None
                        or observation.page_id != opening.page_id):
                    return ()
                support.append(observation)
            flanks = host_geometry._raster_source_band_flanks(support, context.geometry)
            local = flank_profiles(flanks, context.geometry, normal) if flanks is not None else ()
            if not local:
                return ()
            profiles.extend((opening.record_id, *item) for item in local)
        return tuple(sorted(profiles))

    def _raster_component_source_faces(self, contexts, normal):
        """A rectangular whole-wall frame requires one exact constant band."""
        profiles = self._raster_component_source_face_profiles(contexts, normal)
        faces = {profile[4] for profile in profiles}
        return next(iter(faces)) if len(faces) == 1 else None

    def _remote_native_overlay_opposition(self, *, record, opening, geometry,
            wall_scope, host_interval, half_band):
        """Prove an unrecorded remote rival is a native-only chromatic overlay.

        This opt-in raster-frame test never declares a physical wall DISTINCT.
        Require a single completely owned native stroke, an authenticated tiled
        raster source, and no continuous neutral structural run in its original
        image strip. A mixed/vector source or ambiguous paint remains a rival.
        """
        from pb_raster_frame_flank_evidence import remote_overlay_without_aligned_paint
        from pb_source_visibility_authority import SourceVisibilityProducer
        from pb_new_source_modality_router import classify_source_page_modality
        from shapely.geometry import box
        from shapely.ops import unary_union
        import fitz
        source = getattr(self._opening, "_source_visibility_producer", None)
        if type(source) is not SourceVisibilityProducer or not source._exact_g17_nomination_shadow:
            return ()
        identity = record.physical_identity
        ids = tuple(identity.source_primitive_ids)
        if (not identity.usable or record.wall_candidate.is_curved or len(ids) != 1
                or str(ids[0]).startswith("raster_segment:")):
            return ()
        fragments = record.source_edge_fragments
        if not fragments or set(f.edge_id for f in fragments) != set(identity.edge_ids):
            return ()
        if any(tuple(f.source_primitive_ids) != ids for f in fragments):
            return ()
        visibility = self._opening.source_visibility_authority()
        observations = []
        store = source._producer._store
        expected_ref = "visible:segment:" + str(ids[0])
        for oid in wall_scope.source_observation_ids:
            # Raw records are addressing hints only. Authenticate the named
            # candidate below; never infer an exclusion from a lookup miss.
            key = (opening.snapshot_id, oid)
            hint = store.observations.get(key)
            if hint is None:
                # Native visibility can be a lazy alias of a stored segment.
                # Follow the producer's receipt for addressing, not proof.
                parent_id = visibility._visibility_receipts.get(key)
                parent = store.observations.get((opening.snapshot_id, parent_id)) if parent_id else None
                if parent is None or "visible:" + str(parent.source_primitive_ref) != expected_ref:
                    continue
            elif hint.source_primitive_ref != expected_ref:
                continue
            selector = ObservationSelector(opening.document_id, opening.revision_id,
                opening.source_sha256, opening.snapshot_id, oid)
            result = visibility.resolve_visible(selector)
            obs = result.observation
            if (result.status is EvidenceResolutionStatus.CORROBORATED and obs is not None
                    and obs.page_id == opening.page_id
                    and obs.source_primitive_ref == "visible:segment:" + str(ids[0])):
                observations.append(selector)
        if len(observations) != 1:
            return ()
        selector = observations[0]
        facts = source.native_paint_facts(selector, observation_ids=(selector.observation_id,))
        if len(facts) != 1:
            return ()
        fact = facts[0]
        color = fact.stroke_color
        if (fact.source_primitive_id != ids[0] or fact.paint_type != "s"
                or fact.fill is not None or fact.stroke_opacity != 1.0
                or color is None or len(color) != 3 or max(color)-min(color) < .5):
            return ()
        line = fact.geometry
        data = host_geometry._source_line_axis_data(line, geometry)
        if data is None:
            return ()
        offset = data[2]
        intervals = []
        for fragment in fragments:
            piece = host_geometry._source_line_axis_data(fragment.geometry, geometry)
            if (piece is None or abs(piece[2]-offset) > _COORD_TOL
                    or piece[0] < data[0]-_COORD_TOL or piece[1] > data[1]+_COORD_TOL):
                return ()
            intervals.append(piece[:2])
        cursor=data[0]
        for lo,hi in sorted(intervals):
            if lo > cursor+_COORD_TOL:
                return ()
            cursor=max(cursor,hi)
        if abs(cursor-data[1]) > _COORD_TOL:
            return ()
        payload=source._producer._store.source_bytes_by_revision.get(opening.revision_id)
        if not payload or not source._producer._store.source_bytes_match_revision(
                opening.revision_id,payload,opening.source_sha256):
            return ()
        with fitz.open(stream=payload,filetype="pdf") as pdf:
            page=pdf[int(opening.page_id)-1]
            modality=classify_source_page_modality(page)
            if modality.route != "tiled_raster_underlay" or page.rotation != 0:
                return ()
            tiles=[box(*row["bbox"]) for row in page.get_image_info(xrefs=True)
                   if row.get("xref") in modality.raster_unique_xrefs]
            if not tiles:
                return ()
            x0,y0,x1,y1=line
            margin=half_band+72.0/RASTER_OPENING_PRIMITIVE_RENDER_DPI
            if not unary_union(tiles).covers(box(min(x0,x1)-margin,min(y0,y1)-margin,
                                               max(x0,x1)+margin,max(y0,y1)+margin)):
                return ()
        image,full=source._original_g17_render_pair_shadow(
            document_id=opening.document_id,revision_id=opening.revision_id,
            source_sha256=opening.source_sha256,snapshot_id=opening.snapshot_id,
            page_id=str(opening.page_id),dpi=RASTER_OPENING_PRIMITIVE_RENDER_DPI)
        if image[1]!=full[1] or image[2]!=full[2] or image[2].rotation!=0:
            return ()
        if not remote_overlay_without_aligned_paint(line,image[0],
                dpi=RASTER_OPENING_PRIMITIVE_RENDER_DPI,host_interval=host_interval,
                axis=geometry.axis,normal=geometry.normal,half_band=half_band):
            return ()
        return (selector.observation_id,)

    @staticmethod
    def _selected_component(contexts: tuple[_ScopeBinding, ...], selected_binding):
        adjacency: dict[_BandNode, set[_BandNode]] = {}
        selected_nodes: tuple[_BandNode, _BandNode] | None = None
        edges = {}
        bindings = {}
        for context in contexts:
            left_node, right_node = context.left_node, context.right_node
            if not left_node or not right_node or left_node == right_node:
                return None
            edge = tuple(sorted((left_node, right_node)))
            prior = edges.get(edge)
            prior_binding = bindings.get(context.binding.record_id)
            if ((prior is not None and prior != context)
                    or (prior_binding is not None and prior_binding != context)):
                return None
            edges[edge] = context
            bindings[context.binding.record_id] = context
            adjacency.setdefault(left_node, set()).add(right_node)
            adjacency.setdefault(right_node, set()).add(left_node)
            if context.binding.record_id == selected_binding.record_id:
                selected_nodes = (left_node, right_node)
        if selected_nodes is None:
            return None

        component: set[_BandNode] = set()
        pending = [selected_nodes[0]]
        while pending:
            node = pending.pop()
            if node in component:
                continue
            component.add(node)
            pending.extend(adjacency.get(node, ()))
        if selected_nodes[1] not in component:
            return None
        if any(len(adjacency.get(node, ())) > 2 for node in component):
            return None
        if len(component) > 1:
            endpoints = [node for node in component if len(adjacency.get(node, ())) == 1]
            if len(endpoints) != 2:
                return None
        return frozenset(component)

    @staticmethod
    def _record_projection(record, axis: _Point, normal: _Point, *, strict_collinearity_shadow=False):
        if type(strict_collinearity_shadow) is not bool:
            raise TypeError("strict frame projection requires an explicit boolean")
        wall = record.wall_candidate
        if wall.is_curved or len(wall.centerline_pts) < 2:
            return None
        points = tuple((float(x), float(y)) for x, y in wall.centerline_pts)
        if any(not (math.isfinite(x) and math.isfinite(y)) for x, y in points):
            return None
        projected_u = tuple(_dot(point, axis) for point in points)
        projected_n = tuple(_dot(point, normal) for point in points)
        # Ordered extents are insufficient: a monotone bent chain cannot be
        # flattened to its mean offset. Raster snap drift needs source reproof.
        if strict_collinearity_shadow and max(projected_n) - min(projected_n) > _COORD_TOL:
            return None
        differences = tuple(b - a for a, b in zip(projected_u, projected_u[1:]))
        # One wall frame requires an ordered run. Extents alone can conceal
        # retraced segments or repeated vertices; reversing a valid run is OK.
        if not (all(delta > _COORD_TOL for delta in differences)
                or all(delta < -_COORD_TOL for delta in differences)):
            return None
        if max(projected_u) - min(projected_u) <= _COORD_TOL:
            return None
        return min(projected_u), max(projected_u), sum(projected_n) / len(projected_n)

    def _raster_whole_wall_frame(
        self,
        *,
        binding,
        opening,
        geometry,
    ) -> _WholeWallFrame | None:
        """Build one source-space frame from a re-proven raster whole-wall host."""

        if (
            opening.structural_pattern
            not in {
                RASTER_CORNER_FRAMED_OPENING_LEG,
                RASTER_FRAMED_WALL_BAND_INTERRUPTION,
                RASTER_DOOR_SWING_WALL_BAND_INTERRUPTION,
            }
            or len(tuple(binding.member_wall_candidate_ids)) != 1
        ):
            return None

        wall_scope = self._walls.resolve_scope(
            PhysicalWallCandidateSelector(
                document_id=binding.document_id,
                revision_id=binding.revision_id,
                source_sha256=binding.source_sha256,
                snapshot_id=binding.snapshot_id,
                page_id=binding.page_id,
                decision_scope_id=binding.decision_scope_id,
            )
        )
        if (
            not _host_frame_scope_base_ready(wall_scope)
            or (
                not wall_scope.scope_complete
                and not _host_frame_incomplete_scope_boundary_ready(wall_scope)
            )
            # Query success is not a substitute for returned source identity.
            # This single-wall raster path must enforce the same six keys as
            # the shared connected-wall frame source reader.
            or any(
                getattr(wall_scope, name, None) != getattr(binding, name)
                for name in (
                    "document_id", "revision_id", "source_sha256",
                    "snapshot_id", "page_id", "decision_scope_id",
                )
            )
        ):
            return None
        single_wall_ids = tuple(
            str(wall_id) for wall_id in binding.member_wall_candidate_ids
        )
        if not _host_frame_component_boundary_clean(wall_scope, single_wall_ids):
            return None

        # A complete W4 wall scope cannot grant an opening frame from an
        # input-order-selected duplicate candidate. The shared multi-wall
        # path already checks this invariant; raster single-member hosts must
        # use the same source-owned identity discipline before projection.
        records_by_id = {}
        for candidate in wall_scope.records:
            wall_key = str(candidate.wall_candidate_id)
            previous = records_by_id.get(wall_key)
            if previous is not None and previous != candidate:
                return None
            records_by_id[wall_key] = candidate

        if any(
            member_id in _source_equivalence_group_overlap_members(
                wall_scope.equivalence
            )
            for member_id in binding.member_wall_candidate_ids
        ):
            # Live W4 can disagree with an older host-binding receipt.
            return None

        if any(
            member_id in _source_equivalence_group_unsafe_members(
                wall_scope.equivalence
            )
            for member_id in binding.member_wall_candidate_ids
        ):
            # Single-member shortcut must not bypass the physical W4
            # SAME-group-vs-DISTINCT-pair contradiction veto enforced on the
            # connected-frame path.
            return None

        host_resolution = host_geometry._resolve_raster_whole_wall_host(
            wall_scope.records,
            geometry,
            wall_scope.equivalence,
        )
        single_member_host = (
            host_resolution.status is EvidenceResolutionStatus.CORROBORATED
            and len(host_resolution.bands) == 1
            # The wall address alone is not its physical identity. Reprove
            # the exact W4 candidate identity and equivalence membership that
            # the opening-host binding originally authenticated.
            and tuple(host_resolution.bands[0].member_ids)
            == tuple(binding.member_wall_candidate_ids)
            and tuple(host_resolution.bands[0].member_candidate_identity_ids)
            == tuple(binding.member_candidate_identity_ids)
            and tuple(host_resolution.bands[0].member_equivalence_groups)
            == tuple(binding.member_equivalence_groups)
        )
        if not single_member_host:
            return None

        wall_id = str(binding.member_wall_candidate_ids[0])
        record = records_by_id.get(wall_id)
        if record is None:
            return None

        axis = (float(geometry.axis[0]), float(geometry.axis[1]))
        normal = (float(geometry.normal[0]), float(geometry.normal[1]))
        projection = self._record_projection(record, axis, normal)
        if projection is None:
            return None
        host_min_u, host_max_u, center_n = projection
        # Whole-wall reproof, not the opening extent or local binding, owns
        # the limits. Expanding to contain the opening makes containment tautological.
        host_length = host_max_u - host_min_u
        if host_length <= _COORD_TOL:
            return None

        origin = _point_from_basis(host_min_u, center_n, axis, normal)
        u0 = _dot((geometry.origin[0] - origin[0], geometry.origin[1] - origin[1]), axis)
        end = (geometry.origin[0] + axis[0] * geometry.length,
               geometry.origin[1] + axis[1] * geometry.length)
        u1 = _dot((end[0] - origin[0], end[1] - origin[1]), axis)
        if abs(u0) <= _COORD_TOL:
            u0 = 0.0
        if abs(u1 - host_length) <= _COORD_TOL:
            u1 = host_length
        if (
            u0 < -_COORD_TOL
            or u1 - u0 <= _COORD_TOL
            or u1 > host_length + _COORD_TOL
        ):
            return None

        wall_thickness = float(geometry.thickness)
        if not math.isfinite(wall_thickness) or wall_thickness <= _COORD_TOL:
            return None

        frame_payload = {
            "document_id": binding.document_id,
            "revision_id": binding.revision_id,
            "source_sha256": binding.source_sha256,
            "snapshot_id": binding.snapshot_id,
            "page_id": binding.page_id,
            "decision_scope_id": binding.decision_scope_id,
            "opening_identity_id": opening.record_id,
            "host_binding_record_id": binding.record_id,
            "whole_wall_candidate_ids": (wall_id,),
            "origin_pt": tuple(round(float(value), 9) for value in origin),
            "axis_unit": tuple(round(float(value), 12) for value in axis),
            "normal_unit": tuple(round(float(value), 12) for value in normal),
            "wall_thickness_pt": round(wall_thickness, 9),
            "whole_wall_length_pt": round(float(host_length), 9),
        }
        frame_id = stable_contract_id(
            "opening_host_raster_whole_wall_frame_v1",
            frame_payload,
            digest_chars=32,
        )
        return _WholeWallFrame(
            origin=origin,
            axis=axis,
            normal=normal,
            u0=float(u0),
            u1=float(u1),
            wall_thickness=wall_thickness,
            whole_wall_length=float(host_length),
            frame_id=frame_id,
            candidate_ids=(wall_id,),
            source_observation_ids=tuple(
                sorted(str(value) for value in opening.source_observation_ids)
            ),
        )


    def _shared_host_frame(self, *, binding, geometry, opening=None, failure_reasons=None) -> _WholeWallFrame | None:
        def fail(reason):
            if failure_reasons is not None:
                failure_reasons.append(reason)
            return None

        wall_scope = self._walls.resolve_scope(
            PhysicalWallCandidateSelector(
                document_id=binding.document_id,
                revision_id=binding.revision_id,
                source_sha256=binding.source_sha256,
                snapshot_id=binding.snapshot_id,
                page_id=binding.page_id,
                decision_scope_id=binding.decision_scope_id,
            )
        )
        if not _host_frame_scope_base_ready(wall_scope):
            return fail("opening_host_frame_complete_wall_scope_unavailable")
        if (
            not wall_scope.scope_complete
            and not _host_frame_incomplete_scope_boundary_ready(wall_scope)
        ):
            return fail("opening_host_frame_complete_wall_scope_unavailable")

        records_by_id = self._scope_records_by_id(wall_scope, binding)
        contexts = self._scope_bindings(
            wall_scope=wall_scope,
            selected_binding=binding,
            selected_geometry=geometry,
            selected_opening=opening,
            failure_reasons=failure_reasons,
        )
        if not contexts:
            return None
        component = self._selected_component(contexts, binding)
        if not component:
            return fail("opening_host_frame_connected_path_unproven")

        component_contexts = tuple(
            context for context in contexts
            if context.left_node in component and context.right_node in component
        )
        raster_component = (
            opening is not None
            and opening.structural_pattern in host_geometry.RASTER_WALL_BAND_HOST_PATTERNS
            and all(
                context.opening.structural_pattern in host_geometry.RASTER_WALL_BAND_HOST_PATTERNS
                and len(context.binding.member_wall_candidate_ids) == 2
                for context in component_contexts
            )
        )

        component_ids = tuple(
            sorted(
                {
                    wall_id
                    for node in component
                    for wall_id in _node_member_ids(node)
                }
            )
        )
        if not component_ids or any(wall_id not in records_by_id for wall_id in component_ids):
            return None
        if not _host_frame_component_boundary_clean(wall_scope, component_ids):
            # Unrelated cropped walls may incomplete the page scope; a selected
            # component that itself touches the crop still cannot publish.
            return fail("opening_host_frame_complete_wall_scope_unavailable")
        if any(
            wall_id in _source_equivalence_group_overlap_members(
                wall_scope.equivalence
            )
            for wall_id in component_ids
        ):
            # No W4 host/frame from a non-partitioned source wall scope,
            # including a cached host that predates this contradiction.
            return fail("opening_host_frame_whole_wall_unproven")

        if any(
            wall_id in _source_equivalence_group_unsafe_members(
                wall_scope.equivalence
            )
            for wall_id in component_ids
        ):
            # This contradiction touches the selected physical frame itself.
            # Do not let a grouped rival enter as SAME or be excluded as DISTINCT.
            return fail("opening_host_frame_equivalence_group_pair_conflict")

        axis = (float(geometry.axis[0]), float(geometry.axis[1]))
        normal = (float(geometry.normal[0]), float(geometry.normal[1]))
        face_tol = max(0.5, float(geometry.thickness) * 0.05)
        axis_values: list[float] = []
        component_offsets: list[float] = []
        projection_observation_ids: set[str] = set()
        for wall_id in component_ids:
            if raster_component and host_geometry._candidate_axis_data(records_by_id[wall_id], geometry) is None:
                source = self._raster_source_projection(record=records_by_id[wall_id],
                    opening=opening, geometry=geometry, wall_scope=wall_scope)
                if source is None:
                    return fail("opening_host_frame_raster_component_geometry_unproven")
                data, observation_ids = source
                projection_observation_ids.update(observation_ids)
                projection = (data[0] + _dot(geometry.origin, axis),
                    data[1] + _dot(geometry.origin, axis),
                    data[2] + _dot(geometry.origin, normal))
            else:
                projection = self._record_projection(records_by_id[wall_id], axis, normal,
                    strict_collinearity_shadow=self._raster_split_frame_shadow)
                if projection is None and raster_component:
                    source = self._raster_source_projection(record=records_by_id[wall_id],
                        opening=opening, geometry=geometry, wall_scope=wall_scope)
                    if source is not None:
                        data, observation_ids = source
                        projection_observation_ids.update(observation_ids)
                        projection = (data[0] + _dot(geometry.origin, axis),
                                      data[1] + _dot(geometry.origin, axis),
                                      data[2] + _dot(geometry.origin, normal))
                    elif host_geometry._candidate_axis_data(records_by_id[wall_id], geometry) is not None:
                        unrelaxed = self._record_projection(records_by_id[wall_id], axis, normal,
                            strict_collinearity_shadow=False)
                        if unrelaxed is not None:
                            lines = host_geometry._authenticated_raster_source_lines(
                                self._opening, opening, wall_scope.source_observation_ids)
                            req = set(records_by_id[wall_id].physical_identity.source_primitive_ids)
                            if req and all(p in lines for p in req):
                                ownership: dict[str, set[str]] = {p: set() for p in req}
                                visibility = self._opening.source_visibility_authority()
                                for observation_id in wall_scope.source_observation_ids:
                                    result = visibility.resolve_visible(ObservationSelector(
                                        document_id=opening.document_id, revision_id=opening.revision_id,
                                        source_sha256=opening.source_sha256, snapshot_id=opening.snapshot_id,
                                        observation_id=observation_id))
                                    obs = result.observation
                                    if result.status is not EvidenceResolutionStatus.CORROBORATED or obs is None:
                                        continue
                                    primitive_id = str(obs.source_primitive_ref or "").removeprefix("visible:")
                                    if (primitive_id in req and obs.page_id == opening.page_id
                                            and host_geometry._line(obs) == lines[primitive_id]):
                                        ownership[primitive_id].add(observation_id)
                                if all(ids for ids in ownership.values()):
                                    projection = unrelaxed
                                    projection_observation_ids.update(
                                        oid for ids in ownership.values() for oid in ids
                                    )
            if projection is None:
                return None
            u_min, u_max, offset = projection
            axis_values.extend((u_min, u_max))
            component_offsets.append(offset)

        if raster_component:
            center_n = _dot(geometry.origin, normal)
            if self._source_fragment_roles_shadow:
                face_offsets = self._raster_component_source_faces(component_contexts, normal)
                if face_offsets is None:
                    # Preserve independent local flank faces for a piecewise
                    # wall consumer. A scalar whole-wall frame must abstain.
                    if failure_reasons is not None:
                        for oid,role,lo,hi,faces,edge in self._raster_component_source_face_profiles(component_contexts,normal):
                            failure_reasons.append(
                                f"opening_host_frame_source_flank_band:{oid}:{role}:{lo:.9f}:{hi:.9f}:{faces[0]:.9f}:{faces[1]:.9f}:{edge:.9f}")
                    return fail("opening_host_frame_raster_source_faces_inconsistent")
                wall_thickness = face_offsets[1] - face_offsets[0]
            elif any(
                abs(_dot(context.geometry.origin, normal) - center_n) > _COORD_TOL
                or abs(context.geometry.thickness - geometry.thickness) > _COORD_TOL
                for context in component_contexts
            ):
                return fail("opening_host_frame_raster_band_geometry_inconsistent")
            else:
                wall_thickness = float(geometry.thickness)
                face_offsets = (center_n - wall_thickness / 2.0, center_n + wall_thickness / 2.0)
        else:
            face_offsets = _cluster_offsets(component_offsets, face_tol)
            if len(face_offsets) != 2:
                return fail("opening_host_frame_two_face_geometry_unproven")
            wall_thickness = abs(face_offsets[1] - face_offsets[0])
        if wall_thickness <= _COORD_TOL or not math.isclose(
            wall_thickness,
            float(geometry.thickness),
            rel_tol=1e-6,
            abs_tol=max(_COORD_TOL, face_tol),
        ):
            return None

        pair_lookup = _pair_lookup(wall_scope.equivalence)
        component_set = set(component_ids)
        motif_ids = frozenset()
        if self._raster_split_frame_shadow and raster_component:
            motif_ids = repeated_raster_drafting_motif_wall_ids(wall_scope.records)
        skipped_motif_wall_ids: list[str] = []
        skipped_native_overlay_wall_ids: list[str] = []
        unproven_pairs: set[tuple[str, str]] = set()
        structural_bands = None  # read only when the report-only structural rival proof is on
        for record in wall_scope.records:
            wall_id = record.wall_candidate_id
            if wall_id in component_set:
                continue
            if raster_component:
                # Raster W4 fragments are centerlines, not wall faces. Retain
                # every local aligned segment in the sealed solid band, even
                # if the rest of a bent/curved candidate averages far away.
                allowance = host_geometry._RASTER_WHOLE_WALL_CENTER_TOL_PT + _COORD_TOL
                points = record.wall_candidate.centerline_pts
                excluded = not any(
                    data is not None and abs(data[2]) <= allowance
                    for data in (
                        host_geometry._source_line_axis_data((*start, *end), geometry)
                        for start, end in zip(points, points[1:])
                    )
                )
            else:
                projection = self._record_projection(record, axis, normal)
                if projection is None:
                    continue
                _u_min, _u_max, offset = projection
                excluded = min(abs(offset - face) for face in face_offsets) > face_tol
            if excluded:
                if raster_component and self._raster_structural_rival_shadow:
                    try:  # report only: it must never change or stop the live decision
                        if structural_bands is None:
                            structural_bands = self._raster_wall_band_boxes(binding)
                        self._note_structural_rival(binding, wall_id, record, geometry, structural_bands, component_ids,
                                                    pair_lookup, motif_ids)
                    except Exception as exc:  # noqa: BLE001
                        self._structural_rival_records[(str(binding.page_id), str(binding.record_id), "shadow_error")] = {
                            "page_id": str(binding.page_id), "host_binding_id": str(binding.record_id),
                            "shadow_error": type(exc).__name__,
                        }
                continue
            # In an explicitly enabled raster recovery scope, an unrecorded
            # remote native-only overlay can be opposed by original source
            # evidence. Never override a recorded SAME or AMBIGUOUS relation.
            if (raster_component and self._source_fragment_roles_shadow
                    and all(pair_lookup.get(tuple(sorted((wall_id,member_id)))) in
                        (None,PhysicalEquivalenceClass.DISTINCT_PHYSICAL_WALLS)
                        for member_id in component_ids)
                    and not any(wall_id in group for group in wall_scope.equivalence.equivalence_groups)):
                proof=self._remote_native_overlay_opposition(record=record,opening=opening,
                    geometry=geometry,wall_scope=wall_scope,
                    host_interval=(min(axis_values),max(axis_values)),half_band=wall_thickness/2)
                if proof:
                    projection_observation_ids.update(proof)
                    skipped_native_overlay_wall_ids.append(wall_id)
                    continue
            # This is an aligned candidate on one of the selected wall faces.
            # It may be excluded only by positive DISTINCT proof against every
            # authenticated component member.  Missing/SAME/AMBIGUOUS evidence
            # means whole-wall extent is not proven complete.
            for member_id in component_ids:
                classification = pair_lookup.get(tuple(sorted((wall_id, member_id))))
                if classification is PhysicalEquivalenceClass.DISTINCT_PHYSICAL_WALLS:
                    continue
                # Opt-in shadow only. Raster-visible dimension ticks share no
                # path_index, so they survive W2 as W4 walls. The existing
                # drafting-motif census positively identifies a repeated
                # orthogonal family; identity has already refused SAME-wall
                # candidacy (no stored relation). A unique aligned fragment
                # still fails closed.
                if (
                    wall_id in motif_ids
                    and member_id not in motif_ids
                    and classification is None
                ):
                    skipped_motif_wall_ids.append(wall_id)
                    continue
                if self._source_fragment_roles_shadow:
                    # Keep all unresolved source competitors reviewable. This
                    # is diagnostic addressing, never DISTINCT or exclusion.
                    unproven_pairs.add((str(wall_id), str(member_id)))
                    continue
                return fail("opening_host_frame_aligned_fragment_distinctness_unproven")

        if unproven_pairs:
            if failure_reasons is not None:
                failure_reasons.extend(
                    f"opening_host_frame_unproven_wall_pair:{wall_id}:{member_id}"
                    for wall_id, member_id in sorted(unproven_pairs)
                )
            return fail("opening_host_frame_aligned_fragment_distinctness_unproven")

        host_min_u = min(axis_values)
        host_max_u = max(axis_values)
        host_length = host_max_u - host_min_u
        if host_length <= _COORD_TOL:
            return None
        center_n = (face_offsets[0] + face_offsets[1]) / 2.0
        origin = _point_from_basis(host_min_u, center_n, axis, normal)

        opening_start = (float(geometry.origin[0]), float(geometry.origin[1]))
        opening_end = (
            opening_start[0] + axis[0] * float(geometry.length),
            opening_start[1] + axis[1] * float(geometry.length),
        )
        u0 = _dot(
            (opening_start[0] - origin[0], opening_start[1] - origin[1]),
            axis,
        )
        u1 = _dot(
            (opening_end[0] - origin[0], opening_end[1] - origin[1]),
            axis,
        )
        if (
            u0 < -_COORD_TOL
            or u1 - u0 <= _COORD_TOL
            or u1 > host_length + _COORD_TOL
        ):
            return None
        if abs(u0) <= _COORD_TOL:
            u0 = 0.0
        if abs(u1 - host_length) <= _COORD_TOL:
            u1 = host_length

        source_observation_ids = tuple(
            sorted(
                projection_observation_ids | {
                    observation_id
                    for context in component_contexts
                    for observation_id in context.opening.source_observation_ids
                }
            )
        )
        # Skipped motif wall ids are decision provenance only. They must
        # not enter this payload: opening_host_whole_wall_frame_v1 and
        # opening_host_frame_v2 stay identical to the frame that would
        # publish if those leftovers were never in wall_scope.
        frame_payload = {
            "document_id": binding.document_id,
            "revision_id": binding.revision_id,
            "source_sha256": binding.source_sha256,
            "snapshot_id": binding.snapshot_id,
            "page_id": binding.page_id,
            "decision_scope_id": binding.decision_scope_id,
            "component_nodes": tuple(sorted(component)),
            "origin_pt": tuple(round(float(value), 9) for value in origin),
            "axis_unit": tuple(round(float(value), 12) for value in axis),
            "normal_unit": tuple(round(float(value), 12) for value in normal),
            "wall_thickness_pt": round(float(wall_thickness), 9),
        }
        frame_id = stable_contract_id(
            "opening_host_whole_wall_frame_v1",
            frame_payload,
            digest_chars=32,
        )
        return _WholeWallFrame(
            origin=origin,
            axis=axis,
            normal=normal,
            u0=float(u0),
            u1=float(u1),
            wall_thickness=float(wall_thickness),
            whole_wall_length=float(host_length),
            frame_id=frame_id,
            candidate_ids=component_ids,
            source_observation_ids=source_observation_ids,
            skipped_motif_wall_ids=tuple(sorted(dict.fromkeys(skipped_motif_wall_ids))),
            skipped_native_overlay_wall_ids=tuple(sorted(set(skipped_native_overlay_wall_ids))),
        )

    def publish(
        self,
        *,
        opening_selector: ObservationSelector,
        host_binding_selector: OpeningHostBindingSelector,
    ) -> OpeningHostFrameResult:
        if type(opening_selector) is not ObservationSelector:
            raise TypeError("opening_selector must be ObservationSelector")
        if type(host_binding_selector) is not OpeningHostBindingSelector:
            raise TypeError("host_binding_selector must be OpeningHostBindingSelector")

        # Selector-scoped reproof. A previously positive frame cannot remain
        # in a newly issued authority after the original source or host fails.
        frame_selector = OpeningHostFrameSelector(
            document_id=host_binding_selector.document_id,
            revision_id=host_binding_selector.revision_id,
            source_sha256=host_binding_selector.source_sha256,
            snapshot_id=host_binding_selector.snapshot_id,
            page_id=host_binding_selector.page_id,
            decision_scope_id=host_binding_selector.decision_scope_id,
            opening_identity_id=host_binding_selector.opening_identity_id,
        )

        # An arbitrary wrong caller observation must not revoke a valid frame
        # for a different canonical opening. Trust source-owned opening
        # identity only after the exact selector root and record ID re-prove.
        validated_opening_identity = False

        def fail_closed(status, *reasons):
            # A failed reproof of a previously accepted original observation
            # must revoke its own cached frame, even if prove_existence now
            # abstains before returning an opening record. A foreign sibling
            # caller can never revoke this exact selector's former positive.
            previously_accepted = opening_selector in self._accepted_opening_selectors.get(
                frame_selector.key, ()
            )
            if validated_opening_identity or previously_accepted:
                self._results.pop(frame_selector.key, None)
            return _blocked(status, *reasons)

        opening_result = self._opening.prove_existence(opening_selector)
        if (
            opening_result.status is not EvidenceResolutionStatus.CORROBORATED
            or opening_result.proposition != PHYSICAL_OPENING_EXISTS
            or opening_result.existence_record is None
        ):
            return fail_closed(
                opening_result.status
                if opening_result.status in {
                    EvidenceResolutionStatus.ABSTAINED,
                    EvidenceResolutionStatus.CONFLICT,
                }
                else EvidenceResolutionStatus.ABSTAINED,
                OPENING_HOST_FRAME_OPENING_UNAVAILABLE,
                *opening_result.reason_codes,
            )
        opening = opening_result.existence_record
        validated_opening_identity = (
            opening.document_id == host_binding_selector.document_id
            and opening.revision_id == host_binding_selector.revision_id
            and opening.source_sha256 == host_binding_selector.source_sha256
            and opening.snapshot_id == host_binding_selector.snapshot_id
            and opening.page_id == host_binding_selector.page_id
            and opening.record_id == host_binding_selector.opening_identity_id
        )

        host_result = self._host.resolve(host_binding_selector)
        if (
            host_result.status is not EvidenceResolutionStatus.CORROBORATED
            or host_result.record is None
            or OPENING_HOST_BINDING_RESOLVED not in host_result.reason_codes
        ):
            return fail_closed(
                host_result.status
                if host_result.status in {
                    EvidenceResolutionStatus.ABSTAINED,
                    EvidenceResolutionStatus.CONFLICT,
                }
                else EvidenceResolutionStatus.ABSTAINED,
                OPENING_HOST_FRAME_HOST_UNAVAILABLE,
                *host_result.reason_codes,
            )
        binding = host_result.record

        lineage_matches = (
            opening.document_id == binding.document_id == host_binding_selector.document_id
            and opening.revision_id == binding.revision_id == host_binding_selector.revision_id
            and opening.source_sha256 == binding.source_sha256 == host_binding_selector.source_sha256
            and opening.snapshot_id == binding.snapshot_id == host_binding_selector.snapshot_id
            and opening.page_id == binding.page_id == host_binding_selector.page_id
            and opening.record_id == binding.opening_identity_id
            == host_binding_selector.opening_identity_id
            and binding.decision_scope_id == host_binding_selector.decision_scope_id
        )
        if not lineage_matches:
            return fail_closed(
                EvidenceResolutionStatus.CONFLICT,
                OPENING_HOST_FRAME_SCOPE_MISMATCH,
            )

        geometry = host_geometry._opening_geometry(self._opening, opening)
        if geometry is None:
            return fail_closed(
                EvidenceResolutionStatus.ABSTAINED,
                OPENING_HOST_FRAME_GEOMETRY_UNAVAILABLE,
            )
        if not _valid_aperture_geometry(geometry):
            return fail_closed(
                EvidenceResolutionStatus.CONFLICT,
                OPENING_HOST_FRAME_GEOMETRY_INVALID,
            )

        frame = self._raster_whole_wall_frame(
            binding=binding,
            opening=opening,
            geometry=geometry,
        )
        frame_failure_reasons: list[str] = []
        if frame is None:
            frame = self._shared_host_frame(
                binding=binding, geometry=geometry, opening=opening,
                failure_reasons=frame_failure_reasons,
            )
        if frame is None:
            return fail_closed(
                EvidenceResolutionStatus.ABSTAINED,
                OPENING_HOST_FRAME_WHOLE_WALL_UNPROVEN,
                OPENING_HOST_FRAME_WALL_UNAVAILABLE,
                *frame_failure_reasons,
            )

        selector = frame_selector
        payload = {
            "selector": selector.key,
            "host_binding_record_id": binding.record_id,
            "host_wall_id": binding.host_wall_id,
            "whole_wall_frame_id": frame.frame_id,
            "whole_wall_candidate_ids": frame.candidate_ids,
            "source_observation_ids": frame.source_observation_ids,
            "origin_pt": tuple(round(float(value), 9) for value in frame.origin),
            "axis_unit": tuple(round(float(value), 12) for value in frame.axis),
            "normal_unit": tuple(round(float(value), 12) for value in frame.normal),
            "u0_pt": round(float(frame.u0), 9),
            "u1_pt": round(float(frame.u1), 9),
            "wall_thickness_pt": round(float(frame.wall_thickness), 9),
            "whole_wall_length_pt": round(float(frame.whole_wall_length), 9),
            "coordinate_unit": "pdf_point",
        }
        evidence = OpeningHostFrameEvidence(
            selector=selector,
            record_id=stable_contract_id("opening_host_frame_v2", payload, digest_chars=32),
            opening_identity_id=binding.opening_identity_id,
            host_binding_record_id=binding.record_id,
            host_wall_id=binding.host_wall_id,
            whole_wall_frame_id=frame.frame_id,
            whole_wall_candidate_ids=frame.candidate_ids,
            source_observation_ids=frame.source_observation_ids,
            origin_pt=(float(frame.origin[0]), float(frame.origin[1])),
            axis_unit=(float(frame.axis[0]), float(frame.axis[1])),
            normal_unit=(float(frame.normal[0]), float(frame.normal[1])),
            u0_pt=float(frame.u0),
            u1_pt=float(frame.u1),
            wall_thickness_pt=float(frame.wall_thickness),
            whole_wall_length_pt=float(frame.whole_wall_length),
        )
        reason_codes = (OPENING_HOST_FRAME_RESOLVED,)
        if frame.skipped_motif_wall_ids:
            reason_codes = (
                OPENING_HOST_FRAME_RESOLVED,
                OPENING_HOST_FRAME_ALIGNED_MOTIF_FRAGMENTS_SKIPPED,
                *(
                    f"{OPENING_HOST_FRAME_ALIGNED_MOTIF_FRAGMENTS_SKIPPED}:{wall_id}"
                    for wall_id in frame.skipped_motif_wall_ids
                ),
            )
        if frame.skipped_native_overlay_wall_ids:
            reason_codes=(*reason_codes,*(f"opening_host_frame_original_native_overlay_opposed:{wid}"
                for wid in frame.skipped_native_overlay_wall_ids))
        result = OpeningHostFrameResult(
            status=EvidenceResolutionStatus.CORROBORATED,
            reason_codes=reason_codes,
            evidence=evidence,
        )
        existing = self._results.get(selector.key)
        if existing is not None and existing != result:
            # A contradictory new positive on one immutable selector makes
            # the previously issued cached positive unsafe for any newly
            # acquired authority. Retain the error but revoke its old proof.
            self._results.pop(selector.key, None)
            self._accepted_opening_selectors.pop(selector.key, None)
            raise RuntimeError("opening host-frame producer equivocation")
        self._results[selector.key] = result
        # Only producer-verified successful publication can add a witness.
        self._accepted_opening_selectors.setdefault(selector.key, set()).add(
            opening_selector
        )
        return result

    def authority(self) -> OpeningHostFrameAuthority:
        return OpeningHostFrameAuthority(
            MappingProxyType(dict(self._results)),
            _seal=_AUTHORITY_SEAL,
        )

    def local_source_frame_shadow(self, *, opening_selector, host_binding_selector,
            supplemental_wall_candidate_authority=None, source_fragment_roles_shadow=False):
        """Recover the owned aperture axes while withholding whole-wall authority.

        Supplemental source fragments may prove the aperture's local axes even
        when complete whole-wall extent is unavailable. Return CANDIDATE only,
        with no whole-wall length, and NEVER store it in the positive frame
        authority. Existing void, scale and publication consumers cannot use it.
        """
        if type(opening_selector) is not ObservationSelector or type(host_binding_selector) is not OpeningHostBindingSelector:
            raise TypeError("exact producer source/frame selectors required")
        if type(source_fragment_roles_shadow) is not bool:
            raise TypeError("source fragment roles shadow must be an explicit boolean")
        if supplemental_wall_candidate_authority is not None and type(
                supplemental_wall_candidate_authority) is not PhysicalWallCandidateAuthority:
            raise TypeError("supplemental wall authority must be producer-owned")
        physical = self._opening.prove_existence(opening_selector)
        opening = physical.existence_record
        bound = self._host.resolve(host_binding_selector)
        binding = bound.record
        if (physical.status is not EvidenceResolutionStatus.CORROBORATED or opening is None
                or physical.proposition != PHYSICAL_OPENING_EXISTS
                or bound.status is not EvidenceResolutionStatus.CORROBORATED or binding is None
                or OPENING_HOST_BINDING_RESOLVED not in bound.reason_codes):
            return _blocked(EvidenceResolutionStatus.ABSTAINED,
                            OPENING_HOST_FRAME_HOST_UNAVAILABLE)
        if (opening.record_id != binding.opening_identity_id
                or binding.opening_identity_id != host_binding_selector.opening_identity_id
                or binding.decision_scope_id != host_binding_selector.decision_scope_id
                or any(getattr(opening, field) != getattr(opening_selector, field) for field in (
                    "document_id", "revision_id", "source_sha256", "snapshot_id"))
                or any(getattr(binding, field) != getattr(host_binding_selector, field) for field in (
                    "document_id", "revision_id", "source_sha256", "snapshot_id", "page_id"))
                or any(getattr(opening, field) != getattr(binding, field) for field in (
                    "document_id", "revision_id", "source_sha256", "snapshot_id", "page_id"))):
            return _blocked(EvidenceResolutionStatus.CONFLICT, OPENING_HOST_FRAME_SCOPE_MISMATCH)
        geometry = host_geometry._opening_geometry(self._opening, opening)
        if geometry is None or len(binding.member_wall_candidate_ids) != 2:
            return _blocked(EvidenceResolutionStatus.ABSTAINED,
                            OPENING_HOST_FRAME_GEOMETRY_UNAVAILABLE)
        selector = PhysicalWallCandidateSelector(
            document_id=binding.document_id, revision_id=binding.revision_id,
            source_sha256=binding.source_sha256, snapshot_id=binding.snapshot_id,
            page_id=binding.page_id, decision_scope_id=binding.decision_scope_id)
        ordinary = self._walls.resolve_scope(selector)
        if (
            not _host_frame_scope_base_ready(ordinary)
            or (
                not ordinary.scope_complete
                and not _host_frame_incomplete_scope_boundary_ready(ordinary)
            )
        ):
            return _blocked(EvidenceResolutionStatus.ABSTAINED,
                            "opening_host_frame_complete_wall_scope_unavailable")
        if (
            not ordinary.scope_complete
            and not _host_frame_component_boundary_clean(
                ordinary, tuple(str(w) for w in binding.member_wall_candidate_ids)
            )
        ):
            return _blocked(EvidenceResolutionStatus.ABSTAINED,
                            "opening_host_frame_complete_wall_scope_unavailable")
        proof = host_geometry._resolve_raster_source_band_host(self._opening, opening,
            ordinary.records, geometry, ordinary.equivalence, ordinary.source_observation_ids)
        if (proof.status is EvidenceResolutionStatus.CORROBORATED and not proof.bands
                and supplemental_wall_candidate_authority is not None):
            supplemental = supplemental_wall_candidate_authority.resolve_scope(selector)
            if (supplemental.status is EvidenceResolutionStatus.CORROBORATED
                    and supplemental.scope_complete is False and supplemental.equivalence is not None):
                proof = host_geometry._resolve_opening_local_mixed_scope_source_band(
                    self._opening, opening, geometry, ordinary.records, supplemental.records,
                    ordinary.source_observation_ids, supplemental.source_observation_ids,
                    source_fragment_roles_shadow=source_fragment_roles_shadow,
                    flank_snap_end_tolerance_shadow=self._flank_snap_end_tolerance_shadow,
                    flank_source_straight_shadow=self._flank_source_straight_shadow)
        if (proof.status is not EvidenceResolutionStatus.CORROBORATED or len(proof.bands) != 1
                or proof.bands[0].member_ids != tuple(sorted(binding.member_wall_candidate_ids))):
            return _blocked(EvidenceResolutionStatus.ABSTAINED,
                            "opening_local_source_frame_membership_unproven", *proof.reason_codes)
        if not _valid_aperture_geometry(geometry):
            return _blocked(EvidenceResolutionStatus.CONFLICT, OPENING_HOST_FRAME_GEOMETRY_INVALID)
        frame_selector = OpeningHostFrameSelector(binding.document_id, binding.revision_id,
            binding.source_sha256, binding.snapshot_id, binding.page_id,
            binding.decision_scope_id, binding.opening_identity_id)
        frame_id = stable_contract_id("opening_local_source_frame_shadow", {
            "selector": frame_selector.key, "binding": binding.record_id,
            "origin":geometry.origin, "axis":geometry.axis, "normal":geometry.normal,
            "length":geometry.length, "thickness":geometry.thickness,
            "members":proof.bands[0].member_ids}, digest_chars=32)
        evidence = OpeningHostFrameEvidence(
            selector=frame_selector, record_id=frame_id,
            opening_identity_id=binding.opening_identity_id,
            host_binding_record_id=binding.record_id, host_wall_id=binding.host_wall_id,
            whole_wall_frame_id=None,
            whole_wall_candidate_ids=proof.bands[0].member_ids,
            source_observation_ids=tuple(sorted(opening.source_observation_ids)),
            origin_pt=geometry.origin, axis_unit=geometry.axis, normal_unit=geometry.normal,
            u0_pt=0.0, u1_pt=geometry.length, wall_thickness_pt=geometry.thickness,
            whole_wall_length_pt=None)
        return OpeningHostFrameResult(status=EvidenceResolutionStatus.CANDIDATE,
            reason_codes=("opening_local_source_frame_shadow",
                          OPENING_HOST_FRAME_WHOLE_WALL_UNPROVEN), evidence=evidence)


__all__ = [
    "OPENING_HOST_FRAME_GEOMETRY_INVALID",
    "OPENING_HOST_FRAME_GEOMETRY_UNAVAILABLE",
    "OPENING_HOST_FRAME_HOST_UNAVAILABLE",
    "OPENING_HOST_FRAME_OPENING_UNAVAILABLE",
    "OPENING_HOST_FRAME_RESOLVED",
    "OPENING_HOST_FRAME_ALIGNED_MOTIF_FRAGMENTS_SKIPPED",
    "OPENING_HOST_FRAME_SCHEMA_VERSION",
    "OPENING_HOST_FRAME_SCOPE_MISMATCH",
    "OPENING_HOST_FRAME_WALL_UNAVAILABLE",
    "OPENING_HOST_FRAME_WHOLE_WALL_UNPROVEN",
    "OpeningHostFrameAuthority",
    "OpeningHostFrameEvidence",
    "OpeningHostFrameProducer",
    "OpeningHostFrameResult",
    "OpeningHostFrameSelector",
]
