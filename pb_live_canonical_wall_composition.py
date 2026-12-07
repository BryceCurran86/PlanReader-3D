"""Live canonical wall projection before commercial wall quantity publication.

Preserves producer-owned wall identity and plan geometry even when height, role,
gross area, opening-void geometry, or net-wall quantity abstains. Proven whole-
wall host frames and physical-equivalence representatives are reused as resolved
physical wall identities. Still-ambiguous wall candidates remain explicit
candidate canonical objects; they are never silently merged or discarded.
"""
from __future__ import annotations

from collections import Counter, defaultdict
import math
from dataclasses import dataclass, replace
from types import MappingProxyType
from typing import Mapping

from pb_live_external_physical_net_wall_publication import (
    CanonicalWallPlanMember,
    LiveCanonicalWallObject,
)
from pb_live_wall_opening_authority_composition import (
    LiveWallOpeningAuthorityComposition,
)
from pb_migration_contracts import EvidenceResolutionStatus, stable_contract_id
from pb_opening_host_frame_authority import OpeningHostFrameEvidence
from pb_physical_wall_candidate_authority import (
    BOUNDARY_EVALUATION_EVALUATED,
    PhysicalWallCandidateSelector,
)
from pb_source_visibility_authority import SourceVisibilityProducer

LIVE_CANONICAL_WALL_SCHEMA_VERSION = "1.1.0"
LIVE_CANONICAL_WALL_RESOLVED = "live_canonical_wall_composition_resolved"
LIVE_CANONICAL_WALL_PARTIAL = "live_canonical_wall_composition_partial"
LIVE_CANONICAL_WALL_UNAVAILABLE = "live_canonical_wall_composition_unavailable"
LIVE_CANONICAL_WALL_EQUIVALENCE_UNAVAILABLE = (
    "live_canonical_wall_equivalence_unavailable"
)
LIVE_CANONICAL_WALL_IDENTITY_CANDIDATE = (
    "live_canonical_wall_physical_identity_unresolved"
)
LIVE_CANONICAL_WALL_FRAME_CONFLICT = "live_canonical_wall_frame_conflict"
LIVE_CANONICAL_WALL_BOUNDARY_CLEAN_PARTIAL = (
    "live_canonical_wall_boundary_clean_partial"
)
LIVE_CANONICAL_WALL_ID_COLLISION_CANDIDATE = (
    "live_canonical_wall_id_collision_candidate"
)
_COLLISION_CANDIDATE_IDENTITY_STATUS = "candidate_canonical_id_collision_unresolved"


@dataclass(frozen=True)
class LiveCanonicalWallComposition:
    status: EvidenceResolutionStatus
    reason_codes: tuple[str, ...]
    walls: tuple[LiveCanonicalWallObject, ...]
    source_pages: tuple[int, ...]
    unresolved_wall_candidate_ids: tuple[str, ...]
    candidate_to_canonical_wall_id: Mapping[str, str]
    schema_version: str = LIVE_CANONICAL_WALL_SCHEMA_VERSION


def _clean(value: object) -> str:
    return str(value or "").strip()


def _enum_value(value: object) -> str:
    return _clean(getattr(value, "value", value))


def _dedupe(values) -> tuple[str, ...]:
    return tuple(dict.fromkeys(_clean(value) for value in values if _clean(value)))


def _plan_member(record: object) -> CanonicalWallPlanMember:
    wall = record.wall_candidate
    identity = record.physical_identity
    end_nodes = tuple(_clean(value) for value in wall.end_node_ids)
    if len(end_nodes) != 2:
        end_nodes = ("", "")
    return CanonicalWallPlanMember(
        wall_candidate_id=_clean(record.wall_candidate_id),
        physical_identity_id=(
            _clean(identity.physical_identity_id)
            if identity.physical_identity_id
            else None
        ),
        viewport_id=_clean(wall.viewport_id),
        centerline_pts=tuple(
            (float(point[0]), float(point[1])) for point in wall.centerline_pts
        ),
        curve_control_pts=tuple(
            (float(point[0]), float(point[1]))
            for point in (wall.curve_control_pts or ())
        ),
        is_curved=bool(wall.is_curved),
        thickness_m=(
            float(wall.thickness_m) if wall.thickness_m is not None else None
        ),
        length_m=float(wall.length_m) if wall.length_m is not None else None,
        level_id=_clean(wall.level_id) or None,
        end_node_ids=(end_nodes[0], end_nodes[1]),
        junction_types=tuple(_enum_value(value) for value in wall.junction_types),
        source_primitive_ids=tuple(identity.source_primitive_ids),
        supporting_evidence_ids=tuple(wall.supporting_evidence_ids),
    )


def _exact_host_frame_signature(evidence, selector, opening_id):
    """Same whole-wall geometry, independent of the opening-local receipt ID.

    Only already-authenticated producer evidence may be grouped. No coordinate
    rounding, nearby geometry, or overlapping-subset match is permitted.
    """
    if (type(evidence) is not OpeningHostFrameEvidence
            or evidence.selector != selector
            or evidence.opening_identity_id != opening_id
            or selector.opening_identity_id != opening_id
            or not _clean(evidence.record_id)
            or not _clean(evidence.host_binding_record_id)
            or evidence.coordinate_unit != "pdf_point"):
        return None
    lineage = tuple(getattr(selector, name, None) for name in (
        "document_id", "revision_id", "source_sha256", "snapshot_id",
        "page_id", "decision_scope_id",
    ))
    if not all(type(value) is str and value and value == value.strip() for value in lineage):
        return None
    members = evidence.whole_wall_candidate_ids
    if (not members or not all(type(value) is str and value and value == value.strip() for value in members)
            or len(set(members)) != len(members)):
        return None
    vectors = (evidence.origin_pt, evidence.axis_unit, evidence.normal_unit)
    if any(len(vector) != 2 or any(type(v) not in (int, float) or not math.isfinite(v) for v in vector)
           for vector in vectors):
        return None
    length, thickness = evidence.whole_wall_length_pt, evidence.wall_thickness_pt
    if any(type(v) not in (int, float) or not math.isfinite(v) or v <= 0 for v in (length, thickness)):
        return None
    if any(type(v) not in (int, float) or not math.isfinite(v) for v in (evidence.u0_pt, evidence.u1_pt)):
        return None
    if not 0 <= evidence.u0_pt < evidence.u1_pt <= length:
        return None
    axis, normal = vectors[1:]
    if (not math.isclose(math.hypot(*axis),1.,rel_tol=0.,abs_tol=1e-9)
            or not math.isclose(math.hypot(*normal),1.,rel_tol=0.,abs_tol=1e-9)
            or not math.isclose(axis[0]*normal[0]+axis[1]*normal[1],0.,rel_tol=0.,abs_tol=1e-9)):
        return None
    # Canonicalize numeric representation only; never round the geometry.
    return (lineage, tuple(sorted(members)),
            *(tuple(float(v) if v else 0.0 for v in vector) for vector in vectors),
            float(length), float(thickness))


def _host_frame_maps(
    composition: LiveWallOpeningAuthorityComposition,
) -> tuple[
    dict[str, str],
    dict[str, set[str]],
    dict[str, set[str]],
    dict[str, set[str]],
    set[str],
    set[str],
]:
    member_to_frame: dict[str, str] = {}
    members_by_frame: dict[str, set[str]] = {}
    opening_ids_by_frame: dict[str, set[str]] = {}
    record_ids_by_frame: dict[str, set[str]] = {}
    conflicted_members: set[str] = set()
    shared_frames: set[str] = set()
    authority = composition.opening_host_frame_authority
    by_frame = defaultdict(list)
    for opening_id, selector in composition.host_frame_selectors.items():
        result = authority.resolve(selector)
        evidence = result.evidence
        if (
            result.status is not EvidenceResolutionStatus.CORROBORATED
            or evidence is None
            or not _clean(evidence.whole_wall_frame_id)
        ):
            continue
        frame_id = _clean(evidence.whole_wall_frame_id)
        by_frame[frame_id].append((opening_id, evidence, _exact_host_frame_signature(evidence, selector, opening_id)))

    # The raster host frame receipt includes the opening ID. Several distinct
    # receipts can therefore establish precisely the same physical wall frame.
    # Group only identical complete whole-wall signatures. Different geometry,
    # incomplete signatures and overlapping-but-distinct members stay contested.
    by_signature = defaultdict(list)
    for frame_id, records in by_frame.items():
        signatures = {signature for _, _, signature in records}
        if len(signatures) == 1 and None not in signatures:
            by_signature[next(iter(signatures))].append(frame_id)
        elif len(signatures) > 1:
            conflicted_members.update(_clean(member) for _, evidence, _ in records
                                      for member in evidence.whole_wall_candidate_ids if _clean(member))
    canonical_by_frame = {}
    for signature, frame_ids in by_signature.items():
        if len(frame_ids) < 2:
            continue
        shared_id = stable_contract_id("live_shared_opening_host_wall_v1", signature, digest_chars=32)
        shared_frames.add(shared_id)
        canonical_by_frame.update((frame_id, shared_id) for frame_id in frame_ids)
    for raw_frame, records in sorted(by_frame.items()):
        frame_id = canonical_by_frame.get(raw_frame, raw_frame)
        for opening_id, evidence, _ in records:
            opening_ids_by_frame.setdefault(frame_id, set()).add(_clean(opening_id))
            record_ids_by_frame.setdefault(frame_id, set()).add(_clean(evidence.record_id))
            frame_members = members_by_frame.setdefault(frame_id, set())
            for member_id in evidence.whole_wall_candidate_ids:
                member_id = _clean(member_id)
                if not member_id:
                    continue
                frame_members.add(member_id)
                prior = member_to_frame.get(member_id)
                if prior is not None and prior != frame_id:
                    conflicted_members.add(member_id)
                else:
                    member_to_frame[member_id] = frame_id

    return (
        member_to_frame,
        members_by_frame,
        opening_ids_by_frame,
        record_ids_by_frame,
        conflicted_members,
        shared_frames,
    )


def _make_wall(
    *,
    canonical_wall_id: str,
    records: tuple[object, ...],
    scope: object,
    frame_id: str | None,
    opening_ids_by_frame: Mapping[str, set[str]],
    frame_record_ids: Mapping[str, set[str]],
    physical_identity_resolved: bool,
    identity_status: str,
) -> LiveCanonicalWallObject:
    plan_members = tuple(_plan_member(record) for record in records)
    evidence_ids = _dedupe(
        [
            *(
                evidence_id
                for member in plan_members
                for evidence_id in member.supporting_evidence_ids
            ),
            *(
                frame_record_ids.get(frame_id, set())
                if frame_id is not None
                else ()
            ),
        ]
    )
    return LiveCanonicalWallObject(
        canonical_wall_id=canonical_wall_id,
        physical_wall_id=canonical_wall_id if physical_identity_resolved else None,
        document_id=scope.document_id,
        revision_id=scope.revision_id,
        source_sha256=scope.source_sha256,
        snapshot_id=scope.snapshot_id,
        page_id=scope.page_id,
        decision_scope_id=scope.decision_scope_id,
        # Shared canonical ownership is not a single opening-local frame
        # receipt. Keep each original frame in evidence_ids and do not
        # manufacture a billable local frame address.
        wall_local_frame_id=(None if identity_status == "physical_resolved_by_equivalent_opening_host_frames" else frame_id),
        role=None,
        coordinate_unit="source_page_points",
        length_m=None,
        height_m=None,
        gross_area_m2=None,
        net_area_m2=None,
        gross_polygon_wkb_hex=None,
        net_polygon_wkb_hex=None,
        member_wall_candidate_ids=tuple(
            _clean(record.wall_candidate_id) for record in records
        ),
        plan_members=plan_members,
        level_ids=_dedupe(
            member.level_id for member in plan_members if member.level_id
        ),
        opening_identity_ids=tuple(
            sorted(opening_ids_by_frame.get(frame_id, set()))
            if frame_id is not None
            else ()
        ),
        opening_voids=(),
        gross_geometry_record_id=None,
        whole_wall_role_record_id=None,
        evidence_ids=evidence_ids,
        identity_status=identity_status,
        physical_identity_resolved=physical_identity_resolved,
    )


def _candidate_membership_is_sound(
    wall: LiveCanonicalWallObject, member_owners: Mapping[str, int]
) -> bool:
    """A candidate wall may be re-keyed only with an exclusive, source-matching lineage."""

    members = tuple(wall.member_wall_candidate_ids)
    if not members or any(not _clean(member_id) for member_id in members):
        return False
    if tuple(member.wall_candidate_id for member in wall.plan_members) != members:
        return False
    return all(member_owners[member_id] == 1 for member_id in members)


def _localize_candidate_id_collisions(
    walls: list[LiveCanonicalWallObject],
    mapping: Mapping[str, str],
) -> tuple[list[LiveCanonicalWallObject], dict[str, str], bool]:
    """Keep colliding *candidate* walls instead of discarding the whole page.

    Two candidate canonical objects can legitimately carry one canonical id: the
    boundary-clean branch keys a wall by ``candidate_identity_id`` and
    deliberately ignores physical equivalence, so duplicate-geometry edges over
    the same source primitives share an id. Failing the entire composition for
    that discards every unrelated wall as well.

    Only groups made exclusively of unresolved candidate walls are localized.
    Every member of such a group is re-keyed from its own unique member candidate
    ids (no member keeps the shared id, so no "first wins" tie-break), stays an
    unresolved candidate with ``physical_identity_resolved=False`` and a distinct
    identity status, and is never merged, dropped or promoted. A collision that
    involves any physically resolved wall is left untouched for the global
    fail-closed guard. So is any colliding wall whose member lineage is not
    sound (empty, repeated within the wall, shared with another wall, or not
    matching its plan members): such a mapping must never be silently published.
    """

    positions: dict[str, list[int]] = {}
    for index, wall in enumerate(walls):
        positions.setdefault(wall.canonical_wall_id, []).append(index)
    colliding = {
        canonical_id: indexes
        for canonical_id, indexes in positions.items()
        if len(indexes) > 1
    }
    if not colliding:
        return walls, dict(mapping), False
    member_owners = Counter(
        member_id for wall in walls for member_id in wall.member_wall_candidate_ids
    )
    for indexes in colliding.values():
        if any(walls[index].physical_identity_resolved for index in indexes):
            return walls, dict(mapping), False
        if not all(
            _candidate_membership_is_sound(walls[index], member_owners)
            for index in indexes
        ):
            return walls, dict(mapping), False

    rekeyed = list(walls)
    remap = dict(mapping)
    for canonical_id, indexes in colliding.items():
        for index in indexes:
            wall = walls[index]
            member_ids = tuple(sorted(wall.member_wall_candidate_ids))
            new_id = stable_contract_id(
                "live_canonical_wall_id_collision_candidate",
                {
                    "canonical_wall_id": canonical_id,
                    "page_id": wall.page_id,
                    "decision_scope_id": wall.decision_scope_id,
                    "member_wall_candidate_ids": list(member_ids),
                },
            )
            rekeyed[index] = replace(
                wall,
                canonical_wall_id=new_id,
                identity_status=_COLLISION_CANDIDATE_IDENTITY_STATUS,
            )
            for member_id in member_ids:
                remap[member_id] = new_id
    return rekeyed, remap, True


def _recover_boundary_clean_representatives(scope, clean_ids, conflicted_members, member_to_frame):
    """Retain only independently resolved, exclusively owned W4 representatives.

    Scope incompleteness remains explicit. Neither local boundary cleanliness
    nor a candidate identity alone authorizes physical equivalence or a role.
    """
    from pb_w4_room_face_owner_map import w4_scope_owner_map, STATUS_OWNER_MAP
    equivalence = scope.equivalence
    if equivalence is None or equivalence.scope_viewport_id != scope.decision_scope_id:
        return ()
    owners = w4_scope_owner_map(scope)
    if owners.status != STATUS_OWNER_MAP:
        return ()
    records = {r.wall_candidate_id: r for r in scope.records}
    if len(records) != len(scope.records):
        return ()
    blocked = set(equivalence.abstained_wall_ids) | set(equivalence.ambiguous_wall_ids)
    blocked |= set(conflicted_members) | set(member_to_frame)
    groups = tuple(frozenset(g) for g in equivalence.equivalence_groups)
    recovered = []
    for representative in equivalence.representative_wall_ids:
        # Only singleton physical representatives are admitted here. Shared
        # primitives or multi-member equivalence require the full scope proof.
        if (representative not in clean_ids or representative in blocked
                or any(representative in g and len(g) != 1 for g in groups)
                or equivalence.blockers_for(representative)):
            continue
        record = records.get(representative)
        if record is None:
            continue
        identity = record.physical_identity
        if (not identity.usable or identity.wall_candidate_id != representative
                or identity.viewport_id != scope.decision_scope_id
                or not identity.source_primitive_ids
                or any(owners.wall_owner_of.get(p) != (representative,)
                       for p in identity.source_primitive_ids)):
            continue
        recovered.append(representative)
    return tuple(sorted(set(recovered)))


def compose_live_canonical_walls(
    *,
    source_visibility_producer: SourceVisibilityProducer,
    wall_opening_composition: LiveWallOpeningAuthorityComposition,
) -> LiveCanonicalWallComposition:
    """Preserve resolved and candidate wall objects from producer-owned scopes."""

    if type(source_visibility_producer) is not SourceVisibilityProducer:
        raise TypeError("source_visibility_producer must be producer-owned")
    if type(wall_opening_composition) is not LiveWallOpeningAuthorityComposition:
        raise TypeError(
            "wall_opening_composition must be live producer-owned composition"
        )

    published = source_visibility_producer.published_snapshot_for_revision(
        wall_opening_composition.revision_id
    )
    if published is None:
        return LiveCanonicalWallComposition(
            status=EvidenceResolutionStatus.ABSTAINED,
            reason_codes=(LIVE_CANONICAL_WALL_UNAVAILABLE,),
            walls=(),
            source_pages=(),
            unresolved_wall_candidate_ids=(),
            candidate_to_canonical_wall_id=MappingProxyType({}),
        )

    authority = wall_opening_composition.physical_wall_candidate_authority
    (
        member_to_frame,
        members_by_frame,
        opening_ids_by_frame,
        frame_record_ids,
        conflicted_members,
        shared_frames,
    ) = _host_frame_maps(wall_opening_composition)

    walls: list[LiveCanonicalWallObject] = []
    mapping: dict[str, str] = {}
    unresolved: set[str] = set(conflicted_members)
    reasons: list[str] = []
    source_pages: set[int] = set()
    all_pages_resolved = True

    for page_id in wall_opening_composition.page_ids:
        selector = PhysicalWallCandidateSelector(
            document_id=published.revision.document_id,
            revision_id=published.revision.revision_id,
            source_sha256=published.revision.source_sha256,
            snapshot_id=published.snapshot.snapshot_id,
            page_id=page_id,
            decision_scope_id=f"wall-source:page-{page_id}",
        )
        scope = authority.resolve_scope(selector)

        # An incomplete scope may still carry producer-owned per-candidate
        # boundary evaluation. Preserve only independently boundary-clean wall
        # candidates as candidate canonical objects. This does not promote the
        # scope to complete, does not use incomplete equivalence/host-frame
        # relationships, and never publishes tainted candidates.
        if (
            scope.status is EvidenceResolutionStatus.CORROBORATED
            and not scope.scope_complete
            and scope.records
            and scope.boundary_evaluation is not None
            and scope.boundary_evaluation.status == BOUNDARY_EVALUATION_EVALUATED
        ):
            evaluated_ids = set(
                _clean(value)
                for value in scope.boundary_evaluation.evaluated_wall_candidate_ids
                if _clean(value)
            )
            tainted_ids = set(
                _clean(value)
                for value in scope.boundary_evaluation.boundary_tainted_wall_candidate_ids
                if _clean(value)
            )
            records_by_id = {
                _clean(record.wall_candidate_id): record for record in scope.records
            }
            clean_ids = tuple(
                sorted((evaluated_ids - tainted_ids) & set(records_by_id))
            )
            if clean_ids:
                if str(page_id).isdigit():
                    source_pages.add(int(page_id))
                all_pages_resolved = False
                reasons.extend(scope.reason_codes)
                reasons.append(LIVE_CANONICAL_WALL_BOUNDARY_CLEAN_PARTIAL)

                # Boundary cleanliness alone never resolves an identity.
                # Retain independently proven singleton representatives;
                # tainted and competing candidates remain unresolved.
                unresolved.update(records_by_id)
                recovered = set(_recover_boundary_clean_representatives(
                    scope, set(clean_ids), conflicted_members, member_to_frame))
                for member_id in clean_ids:
                    record = records_by_id[member_id]
                    if member_id in recovered:
                        walls.append(_make_wall(
                            canonical_wall_id=member_id, records=(record,),
                            scope=scope, frame_id=None,
                            opening_ids_by_frame=opening_ids_by_frame,
                            frame_record_ids=frame_record_ids,
                            physical_identity_resolved=True,
                            identity_status="physical_resolved_by_boundary_clean_equivalence",
                        ))
                        mapping[member_id] = member_id
                        unresolved.discard(member_id)
                        continue
                    identity = record.physical_identity
                    canonical_id = (
                        _clean(identity.candidate_identity_id)
                        if identity.candidate_identity_id
                        else member_id
                    )
                    walls.append(
                        _make_wall(
                            canonical_wall_id=canonical_id,
                            records=(record,),
                            scope=scope,
                            frame_id=None,
                            opening_ids_by_frame=opening_ids_by_frame,
                            frame_record_ids=frame_record_ids,
                            physical_identity_resolved=False,
                            identity_status=(
                                "candidate_boundary_clean_scope_incomplete"
                            ),
                        )
                    )
                    mapping[member_id] = canonical_id
                continue

        if (
            scope.status is not EvidenceResolutionStatus.CORROBORATED
            or not scope.scope_complete
            or not scope.records
        ):
            all_pages_resolved = False
            reasons.extend(scope.reason_codes)
            unresolved.update(
                _clean(record.wall_candidate_id) for record in scope.records
            )
            continue

        if str(page_id).isdigit():
            source_pages.add(int(page_id))
        records_by_id = {
            _clean(record.wall_candidate_id): record for record in scope.records
        }
        page_member_ids = set(records_by_id)
        covered: set[str] = set()

        # A sealed whole-wall opening-host frame is independent positive proof
        # that its member candidates belong to one physical wall.
        page_frame_ids = sorted(
            {
                member_to_frame[member_id]
                for member_id in page_member_ids
                if member_id in member_to_frame
            }
        )
        for frame_id in page_frame_ids:
            claimed_members = set(members_by_frame.get(frame_id, set()))
            if (
                not claimed_members
                or not claimed_members.issubset(page_member_ids)
                or claimed_members & conflicted_members
            ):
                unresolved.update(claimed_members & page_member_ids)
                reasons.append(LIVE_CANONICAL_WALL_FRAME_CONFLICT)
                all_pages_resolved = False
                continue
            member_ids = tuple(sorted(claimed_members))
            wall = _make_wall(
                canonical_wall_id=frame_id,
                records=tuple(records_by_id[item] for item in member_ids),
                scope=scope,
                frame_id=frame_id,
                opening_ids_by_frame=opening_ids_by_frame,
                frame_record_ids=frame_record_ids,
                physical_identity_resolved=True,
                identity_status=("physical_resolved_by_equivalent_opening_host_frames"
                                 if frame_id in shared_frames else "physical_resolved_by_opening_host_frame"),
            )
            walls.append(wall)
            for member_id in member_ids:
                mapping[member_id] = frame_id
            covered.update(member_ids)

        equivalence = scope.equivalence
        if equivalence is None:
            reasons.append(LIVE_CANONICAL_WALL_EQUIVALENCE_UNAVAILABLE)
            all_pages_resolved = False
        else:
            groups = tuple(
                frozenset(
                    _clean(member) for member in group if _clean(member)
                )
                for group in equivalence.equivalence_groups
                if group
            )
            for representative_id in equivalence.representative_wall_ids:
                representative_id = _clean(representative_id)
                wall_class = next(
                    (group for group in groups if representative_id in group),
                    frozenset((representative_id,)),
                )
                member_ids = tuple(sorted(wall_class))
                already = set(member_ids) & covered
                if already:
                    if set(member_ids).issubset(covered):
                        continue
                    unresolved.update(member_ids)
                    reasons.append(LIVE_CANONICAL_WALL_FRAME_CONFLICT)
                    all_pages_resolved = False
                    continue
                if not set(member_ids).issubset(page_member_ids):
                    unresolved.update(member_ids)
                    reasons.append(LIVE_CANONICAL_WALL_FRAME_CONFLICT)
                    all_pages_resolved = False
                    continue
                wall = _make_wall(
                    canonical_wall_id=representative_id,
                    records=tuple(records_by_id[item] for item in member_ids),
                    scope=scope,
                    frame_id=None,
                    opening_ids_by_frame=opening_ids_by_frame,
                    frame_record_ids=frame_record_ids,
                    physical_identity_resolved=True,
                    identity_status="physical_resolved_by_equivalence",
                )
                walls.append(wall)
                for member_id in member_ids:
                    mapping[member_id] = representative_id
                covered.update(member_ids)

        # Preserve remaining authenticated candidates without pretending their
        # physical equivalence has resolved.
        remaining = tuple(sorted(page_member_ids - covered))
        if remaining:
            all_pages_resolved = False
            reasons.append(LIVE_CANONICAL_WALL_IDENTITY_CANDIDATE)
        for member_id in remaining:
            record = records_by_id[member_id]
            identity = record.physical_identity
            canonical_id = (
                _clean(identity.candidate_identity_id)
                if identity.candidate_identity_id
                else member_id
            )
            wall = _make_wall(
                canonical_wall_id=canonical_id,
                records=(record,),
                scope=scope,
                frame_id=None,
                opening_ids_by_frame=opening_ids_by_frame,
                frame_record_ids=frame_record_ids,
                physical_identity_resolved=False,
                identity_status="candidate_physical_equivalence_unresolved",
            )
            walls.append(wall)
            mapping[member_id] = canonical_id
            unresolved.add(member_id)

    # Colliding unresolved candidates are retained under member-derived ids;
    # anything else (for example a collision with a physically resolved wall)
    # still fails closed below.
    walls, mapping, localized = _localize_candidate_id_collisions(walls, mapping)
    if localized:
        # Members are already in ``unresolved``: only unresolved candidate walls
        # are ever localized, and every candidate path above marks its members.
        reasons.append(LIVE_CANONICAL_WALL_ID_COLLISION_CANDIDATE)
        all_pages_resolved = False

    # Fail closed on accidental canonical-id collisions.
    ids = [wall.canonical_wall_id for wall in walls]
    if len(ids) != len(set(ids)):
        return LiveCanonicalWallComposition(
            status=EvidenceResolutionStatus.CONFLICT,
            reason_codes=(LIVE_CANONICAL_WALL_FRAME_CONFLICT,),
            walls=(),
            source_pages=tuple(sorted(source_pages)),
            unresolved_wall_candidate_ids=tuple(sorted(unresolved)),
            candidate_to_canonical_wall_id=MappingProxyType({}),
        )

    walls.sort(key=lambda wall: (wall.page_id, wall.canonical_wall_id))
    unresolved_tuple = tuple(sorted(value for value in unresolved if value))
    if walls and all_pages_resolved and not unresolved_tuple:
        status = EvidenceResolutionStatus.CORROBORATED
        reason_codes = (LIVE_CANONICAL_WALL_RESOLVED,)
    elif walls:
        status = EvidenceResolutionStatus.CANDIDATE
        reason_codes = (LIVE_CANONICAL_WALL_PARTIAL, *_dedupe(reasons))
    else:
        status = EvidenceResolutionStatus.ABSTAINED
        reason_codes = (LIVE_CANONICAL_WALL_UNAVAILABLE, *_dedupe(reasons))

    return LiveCanonicalWallComposition(
        status=status,
        reason_codes=reason_codes,
        walls=tuple(walls),
        source_pages=tuple(sorted(source_pages)),
        unresolved_wall_candidate_ids=unresolved_tuple,
        candidate_to_canonical_wall_id=MappingProxyType(dict(mapping)),
    )


__all__ = [
    "LIVE_CANONICAL_WALL_BOUNDARY_CLEAN_PARTIAL",
    "LIVE_CANONICAL_WALL_EQUIVALENCE_UNAVAILABLE",
    "LIVE_CANONICAL_WALL_FRAME_CONFLICT",
    "LIVE_CANONICAL_WALL_IDENTITY_CANDIDATE",
    "LIVE_CANONICAL_WALL_ID_COLLISION_CANDIDATE",
    "LIVE_CANONICAL_WALL_PARTIAL",
    "LIVE_CANONICAL_WALL_RESOLVED",
    "LIVE_CANONICAL_WALL_SCHEMA_VERSION",
    "LIVE_CANONICAL_WALL_UNAVAILABLE",
    "LiveCanonicalWallComposition",
    "compose_live_canonical_walls",
]
