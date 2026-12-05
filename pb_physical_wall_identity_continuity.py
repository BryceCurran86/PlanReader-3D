"""Read-only continuity receipts between two pinned W4 wall-candidate runs of ONE source.

When a producer change re-runs W4 on the same document, a wall can come back under a new candidate ID because its
snapped path moved by a fraction of a point. This module says, for each wall whose ID did not survive, whether the
source proves the new wall IS the old one. It never overrides, renames or relabels an ID, and a proven receipt is
identity evidence only: it does not prove that any quantity, signed row or customer receipt is unchanged
(``quantity_parity_proven`` is always False; that needs its own parity check).

A receipt is CORROBORATED only when every proposition holds:

- both runs are pinned to the same document, source SHA-256, revision, snapshot and decision scope;
- the old wall's exact source-primitive lineage belongs to exactly one wall on each side (unique bijection);
- the new ID is not an ID of any wall in the old run;
- viewport, level, representation, interior/exterior role and curvature are unchanged;
- the edge structure is unchanged: the same multiset of per-edge source lineages (no split or join);
- the path has the same number of points, in the same or exactly reversed order, and no point moves further than
  the existing W2 endpoint snap tolerance;
- at each end, the walls meeting it have the same lineages on both sides (connectivity unchanged).

Anything else is ABSTAINED with a reason: empty, ambiguous or duplicated lineage, a split or join, a changed role,
changed connectivity (neighbour multiplicity included), a changed revision or source. A wall whose ID survives while
its content changed is a CONFLICT: an unchanged ID never vouches for changed geometry, role or lineage. Invalid or
empty pins, duplicate wall IDs and a snap tolerance that is non-finite, negative or looser than the existing W2 snap
raise. Host-binding changes are classified separately, from receipts recomputed from the two pinned runs (caller
receipts are only accepted when identical); a host that moves to a wall whose lineage came from a different old wall
(a glazing or face transfer) is never a proven rekey.
"""
from __future__ import annotations

import math
from collections import Counter, defaultdict
from collections.abc import Mapping, Sequence
from dataclasses import dataclass

from pb_migration_contracts import EvidenceResolutionStatus
from pb_wall_room_topology_stage_a import DEFAULT_GAP_SNAP_TOLERANCE_PT

WALL_IDENTITY_CONTINUITY_SCHEMA_VERSION = "pb_physical_wall_identity_continuity_v1"

CONTINUITY_PROVEN = "wall_identity_continuity_proven"
PINNED_SOURCE_CHANGED = "continuity_pinned_source_or_scope_changed"
LINEAGE_ABSENT = "continuity_lineage_absent_in_head"
LINEAGE_NOT_UNIQUE = "continuity_lineage_not_unique"
HEAD_ID_REUSES_BASE_ID = "continuity_head_id_names_another_base_wall"
ROLE_CHANGED = "continuity_wall_role_changed"
SPLIT_OR_JOIN = "continuity_edge_structure_changed"
PATH_TOPOLOGY_CHANGED = "continuity_path_point_count_changed"
DISPLACEMENT_EXCEEDS_SNAP = "continuity_point_displacement_exceeds_snap"
CONNECTIVITY_CHANGED = "continuity_end_connectivity_changed"
LINEAGE_EMPTY = "continuity_lineage_empty"
SAME_ID_CONTENT_CHANGED = "continuity_same_id_content_changed"
SAME_ID_CONNECTIVITY_CHANGED = "continuity_same_id_end_connectivity_changed"

HOST_UNCHANGED = "host_unchanged"
HOST_REKEY_PROVEN = "host_rekey_continuity_proven"
HOST_REKEY_UNPROVEN = "host_rekey_continuity_unproven"
HOST_TRANSFERRED = "host_transferred_to_lineage_of_another_wall"
HOST_REGROUPED = "host_regrouped_same_primitives_unproven"
HOST_GAINED = "host_gained"
HOST_LOST = "host_lost"
HOST_SAME_IDS_UNVERIFIED = "host_same_member_ids_content_or_pin_changed_unproven"


@dataclass(frozen=True)
class W4RunPin:
    """The exact source and scope a W4 run was produced from."""

    document_id: str
    source_sha256: str
    revision_id: str
    snapshot_id: str
    decision_scope_id: str


@dataclass(frozen=True)
class WallIdentityContinuityReceipt:
    base_wall_id: str
    head_wall_id: str | None
    status: EvidenceResolutionStatus
    reason_codes: tuple[str, ...]
    source_primitive_ids: tuple[str, ...]
    max_point_displacement_pt: float | None
    reversed_path: bool = False
    quantity_parity_proven: bool = False
    schema_version: str = WALL_IDENTITY_CONTINUITY_SCHEMA_VERSION

    @property
    def proven(self) -> bool:
        return self.status is EvidenceResolutionStatus.CORROBORATED and self.head_wall_id is not None


@dataclass(frozen=True)
class HostBindingContinuity:
    opening_id: str
    base_member_wall_ids: tuple[str, ...]
    head_member_wall_ids: tuple[str, ...]
    classification: str


def _validate_pin(pin) -> None:
    if not isinstance(pin, W4RunPin):
        raise TypeError("a continuity run pin must be a W4RunPin")
    for name in ("document_id", "source_sha256", "revision_id", "snapshot_id", "decision_scope_id"):
        value = getattr(pin, name)
        if not isinstance(value, str) or not value.strip():
            raise ValueError(f"a continuity run pin needs a non-empty {name}")


def _validate_snap(snap_tolerance_pt) -> float:
    if isinstance(snap_tolerance_pt, bool) or not isinstance(snap_tolerance_pt, (int, float)):
        raise TypeError("snap tolerance must be a number")
    value = float(snap_tolerance_pt)
    if not math.isfinite(value) or value < 0 or value > DEFAULT_GAP_SNAP_TOLERANCE_PT:
        raise ValueError("snap tolerance must be finite, non-negative and no larger than the existing W2 snap")
    return value


def _index_records(records: Sequence, side: str) -> dict:
    by_id = {}
    for record in records:
        wall_id = record.wall_candidate_id
        if not isinstance(wall_id, str) or not wall_id:
            raise ValueError(f"{side} run has a wall without a candidate ID")
        if wall_id in by_id:
            raise ValueError(f"{side} run repeats wall candidate ID {wall_id}")
        by_id[wall_id] = record
    return by_id


def _lineage(record) -> tuple[str, ...]:
    return tuple(sorted({str(value) for value in record.physical_identity.source_primitive_ids if str(value)}))


def _edge_lineages(record) -> Counter:
    return Counter(tuple(sorted({str(v) for v in fragment.source_primitive_ids}))
                   for fragment in record.source_edge_fragments)


def _role(record) -> tuple:
    wall = record.wall_candidate
    return (str(wall.viewport_id), wall.level_id, str(getattr(wall.representation, "value", wall.representation)),
            str(getattr(wall.interior_exterior, "value", wall.interior_exterior)), bool(wall.is_curved))


def _points(record) -> tuple[tuple[float, float], ...]:
    return tuple((float(x), float(y)) for x, y in record.wall_candidate.centerline_pts)


def _end_neighbours(records: Sequence) -> dict[str, tuple[tuple, tuple]]:
    """For each wall: the lineages of the OTHER walls meeting each of its two end nodes, with multiplicity."""
    at_node: dict[str, list] = defaultdict(list)
    for record in records:
        for node in record.wall_candidate.end_node_ids:
            at_node[str(node)].append(record)
    out = {}
    for record in records:
        ends = []
        for node in record.wall_candidate.end_node_ids:
            ends.append(tuple(sorted(_lineage(other) for other in at_node[str(node)]
                                     if other.wall_candidate_id != record.wall_candidate_id)))
        out[record.wall_candidate_id] = (ends[0], ends[1]) if len(ends) == 2 else ((), ())
    return out


def _max_displacement(left, right) -> float:
    return max(math.dist(a, b) for a, b in zip(left, right))


def prove_wall_identity_continuity(
    base_pin: W4RunPin,
    base_records: Sequence,
    head_pin: W4RunPin,
    head_records: Sequence,
    *,
    snap_tolerance_pt: float = DEFAULT_GAP_SNAP_TOLERANCE_PT,
) -> tuple[WallIdentityContinuityReceipt, ...]:
    """Receipts in base-ID order: one per base wall whose candidate ID is absent from the head run, plus a CONFLICT
    for every wall whose ID survives while its lineage, edges, role, path or end connectivity changed (an ID never
    vouches for changed content). Invalid pins, snap tolerances or duplicate IDs raise instead of returning."""
    _validate_pin(base_pin)
    _validate_pin(head_pin)
    snap_tolerance_pt = _validate_snap(snap_tolerance_pt)
    base_by_id = _index_records(base_records, "base")
    head_by_id = _index_records(head_records, "head")
    head_ids, base_ids = set(head_by_id), set(base_by_id)
    changed = [base_by_id[wall_id] for wall_id in sorted(base_ids - head_ids)]

    def abstain(record, reason, head=None, displacement=None):
        return WallIdentityContinuityReceipt(
            base_wall_id=record.wall_candidate_id, head_wall_id=head, status=EvidenceResolutionStatus.ABSTAINED,
            reason_codes=(reason,), source_primitive_ids=_lineage(record), max_point_displacement_pt=displacement)

    if base_pin != head_pin:
        return tuple(abstain(base_by_id[wall_id], PINNED_SOURCE_CHANGED) for wall_id in sorted(base_ids))

    base_by_lineage: dict[tuple, list] = defaultdict(list)
    head_by_lineage: dict[tuple, list] = defaultdict(list)
    for record in base_records:
        base_by_lineage[_lineage(record)].append(record)
    for record in head_records:
        head_by_lineage[_lineage(record)].append(record)
    base_ends, head_ends = _end_neighbours(base_records), _end_neighbours(head_records)

    receipts = []
    for wall_id in sorted(base_ids & head_ids):
        old, new = base_by_id[wall_id], head_by_id[wall_id]
        reasons = []
        if (_lineage(old) != _lineage(new) or _edge_lineages(old) != _edge_lineages(new) or _role(old) != _role(new)
                or _points(old) != _points(new)):
            reasons.append(SAME_ID_CONTENT_CHANGED)
        if base_ends[wall_id] != head_ends[wall_id]:
            reasons.append(SAME_ID_CONNECTIVITY_CHANGED)
        if reasons:
            receipts.append(WallIdentityContinuityReceipt(
                base_wall_id=wall_id, head_wall_id=wall_id, status=EvidenceResolutionStatus.CONFLICT,
                reason_codes=tuple(reasons), source_primitive_ids=_lineage(old), max_point_displacement_pt=None))
    for record in changed:
        lineage = _lineage(record)
        if not lineage:
            receipts.append(abstain(record, LINEAGE_EMPTY))
            continue
        candidates = head_by_lineage.get(lineage, [])
        if not candidates:
            receipts.append(abstain(record, LINEAGE_ABSENT))
            continue
        if len(candidates) != 1 or len(base_by_lineage[lineage]) != 1:
            receipts.append(abstain(record, LINEAGE_NOT_UNIQUE))
            continue
        head = candidates[0]
        head_id = head.wall_candidate_id
        if head_id in base_ids:
            receipts.append(abstain(record, HEAD_ID_REUSES_BASE_ID, head_id))
            continue
        if _role(record) != _role(head):
            receipts.append(abstain(record, ROLE_CHANGED, head_id))
            continue
        if _edge_lineages(record) != _edge_lineages(head):
            receipts.append(abstain(record, SPLIT_OR_JOIN, head_id))
            continue
        old, new = _points(record), _points(head)
        if len(old) != len(new) or len(old) < 2:
            receipts.append(abstain(record, PATH_TOPOLOGY_CHANGED, head_id))
            continue
        forward, backward = _max_displacement(old, new), _max_displacement(old, tuple(reversed(new)))
        reversed_path = backward < forward
        displacement = min(forward, backward)
        if displacement > snap_tolerance_pt:
            receipts.append(abstain(record, DISPLACEMENT_EXCEEDS_SNAP, head_id, displacement))
            continue
        old_ends = base_ends[record.wall_candidate_id]
        new_ends = head_ends[head_id]
        if reversed_path:
            new_ends = (new_ends[1], new_ends[0])
        if old_ends != new_ends:
            receipts.append(abstain(record, CONNECTIVITY_CHANGED, head_id, displacement))
            continue
        receipts.append(WallIdentityContinuityReceipt(
            base_wall_id=record.wall_candidate_id, head_wall_id=head_id,
            status=EvidenceResolutionStatus.CORROBORATED, reason_codes=(CONTINUITY_PROVEN,),
            source_primitive_ids=lineage, max_point_displacement_pt=displacement, reversed_path=reversed_path))
    return tuple(sorted(receipts, key=lambda receipt: receipt.base_wall_id))


def classify_host_binding_continuity(
    base_pin: W4RunPin,
    base_hosts: Mapping[str, Sequence[str] | None],
    base_records: Sequence,
    head_pin: W4RunPin,
    head_hosts: Mapping[str, Sequence[str] | None],
    head_records: Sequence,
    *,
    receipts: Sequence[WallIdentityContinuityReceipt] | None = None,
    snap_tolerance_pt: float = DEFAULT_GAP_SNAP_TOLERANCE_PT,
) -> tuple[HostBindingContinuity, ...]:
    """Classify every opening's host change between the runs, in opening-ID order.

    A host is the set of member wall candidates bound to the opening (``None`` or empty: unhosted). The receipts are
    always recomputed here from the two pinned runs; caller-supplied receipts are only accepted when they equal the
    recomputed ones. A change is a proven rekey only when every old member maps, unchanged (with unchanged content)
    or through a CORROBORATED receipt, onto exactly the new member set. A host that GAINS a primitive which, in the
    old run, belonged only to walls outside the old member set took ink from another wall (a glazing or face
    transfer): that is a transfer, never a rekey. A host over exactly the same primitives regrouped into different
    walls is reported as regrouped, and stays unproven. A host member missing from its run raises."""
    verified = prove_wall_identity_continuity(base_pin, base_records, head_pin, head_records,
                                              snap_tolerance_pt=snap_tolerance_pt)
    if receipts is not None and tuple(receipts) != verified:
        raise ValueError("caller-supplied continuity receipts do not match the pinned runs")
    proven = {r.base_wall_id: r.head_wall_id for r in verified if r.proven}
    content_changed = {r.base_wall_id for r in verified
                       if {SAME_ID_CONTENT_CHANGED, SAME_ID_CONNECTIVITY_CHANGED} & set(r.reason_codes)}
    pins_equal = base_pin == head_pin
    head_ids = {r.wall_candidate_id for r in head_records}
    base_lineage = {r.wall_candidate_id: set(_lineage(r)) for r in base_records}
    head_lineage = {r.wall_candidate_id: set(_lineage(r)) for r in head_records}
    for side, hosts, known in (("base", base_hosts, base_lineage), ("head", head_hosts, head_lineage)):
        for opening_id, members in hosts.items():
            missing = [wall for wall in members or () if wall not in known]
            if missing:
                raise ValueError(f"{side} host of {opening_id} names walls absent from its run: {missing}")
    owner: dict[str, set[str]] = defaultdict(set)
    for wall_id, lineage in base_lineage.items():
        for primitive in lineage:
            owner[primitive].add(wall_id)
    out = []
    for opening_id in sorted(set(base_hosts) | set(head_hosts)):
        old = tuple(sorted(base_hosts.get(opening_id) or ()))
        new = tuple(sorted(head_hosts.get(opening_id) or ()))
        if not old and not new:
            kind = HOST_UNCHANGED
        elif old == new:
            kind = HOST_UNCHANGED if pins_equal and not content_changed & set(old) else HOST_SAME_IDS_UNVERIFIED
        elif not old and new:
            kind = HOST_GAINED
        elif not new:
            kind = HOST_LOST
        else:
            mapped = [wall if wall in head_ids and wall not in content_changed and pins_equal else proven.get(wall)
                      for wall in old]
            if None not in mapped and len(set(mapped)) == len(mapped) and set(mapped) == set(new):
                kind = HOST_REKEY_PROVEN
            else:
                old_parts = sorted(tuple(sorted(base_lineage.get(wall, ()))) for wall in old)
                new_parts = sorted(tuple(sorted(head_lineage.get(wall, ()))) for wall in new)
                old_ink = {p for part in old_parts for p in part}
                new_ink = {p for part in new_parts for p in part}
                if any(owner[p] and not owner[p] & set(old) for p in new_ink - old_ink):
                    kind = HOST_TRANSFERRED
                elif new_ink == old_ink and old_parts != new_parts:
                    kind = HOST_REGROUPED
                else:
                    kind = HOST_REKEY_UNPROVEN
        out.append(HostBindingContinuity(opening_id, old, new, kind))
    return tuple(out)
