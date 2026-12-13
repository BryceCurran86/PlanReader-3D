"""Append newly re-proven opening areas without reissuing previous receipts.

This composes existing canonical/quantity contracts. It does not relax an
issuer, resolve a scale, import an archive, or assign benchmark identities.
Each retained object keeps its own real source snapshot; no snapshot alias is
created between the two internally replayed original-source producers.
"""
from __future__ import annotations

from dataclasses import replace
import gc
from hashlib import sha256
import math
from time import perf_counter

from pb_live_opening_area_quantity_publication import (
    _opening_quantity, publish_live_opening_area_quantities,
)
from pb_live_physical_opening_void_composition import (
    LiveCanonicalOpeningObject, compose_live_physical_opening_voids,
)
from pb_live_wall_opening_authority_composition import compose_live_wall_opening_authority
from pb_migration_contracts import EvidenceResolutionStatus, QuantityEvidence
from pb_source_closed_run_export import SourceClosedRunConflictError
from pb_source_observation_authority import ObservationSelector
from pb_source_visibility_authority import SourceVisibilityProducer


def _indexed(rows, field, required_type):
    result = {}
    for row in rows:
        if type(row) is not required_type:
            raise TypeError("typed original opening source inventory required")
        key = getattr(row, field)
        if type(key) is not str or not key or key != key.strip() or key in result:
            raise SourceClosedRunConflictError("duplicate or invalid opening source identity")
        result[key] = row
    return result


def _physical_core(opening):
    return tuple(getattr(opening, field) for field in (
        "canonical_opening_id", "physical_opening_id", "document_id",
        "revision_id", "source_sha256", "page_id", "viewport_id",
        "semantic_class", "structural_pattern", "source_geometries",
    ))


def _measurement_core(quantity):
    return (
        *(getattr(quantity, field) for field in (
            "quantity_id", "family", "semantic_key", "value", "unit",
            "input_entity_ids", "formula", "formula_version", "authority",
            "status", "confidence", "abstained", "blocking_reasons",
        )),
        *(quantity.metadata.get(field) for field in (
            "document_id", "revision_id", "source_sha256", "page_no",
            "viewport_id", "physical_opening_id", "canonical_opening_id",
            "opening_kind", "area_basis",
        )),
    )


def _source_owned_metric_voids_overlap(left, right):
    """A negative only: two complete voids cannot occupy the same wall-local patch.

    Incomplete or differently scoped coordinates establish nothing. This is
    not an assertion of physical DISTINCT for disjoint figures, or a substitute
    for the physical-opening producer's opening-local versus wall-face proof.
    """
    if (
        left.geometry_complete is not True
        or right.geometry_complete is not True
        or not left.wall_local_frame_id
        or left.wall_local_frame_id != right.wall_local_frame_id
        or left.coordinate_unit != "metre"
        or right.coordinate_unit != "metre"
        or left.profile_kind != "rectangular_rough_opening"
        or right.profile_kind != "rectangular_rough_opening"
    ):
        return False
    intervals = tuple(
        (getattr(obj, a), getattr(obj, b))
        for obj in (left, right)
        for a, b in (("u0", "u1"), ("z0", "z1"))
    )
    if any(
        type(lo) not in (int, float) or type(hi) not in (int, float)
        or not math.isfinite(lo) or not math.isfinite(hi) or hi <= lo
        for lo, hi in intervals
    ):
        return False
    (lu0, lu1), (lz0, lz1), (ru0, ru1), (rz0, rz1) = intervals
    return (
        min(lu1, ru1) > max(lu0, ru0)
        and min(lz1, rz1) > max(lz0, rz0)
    )


def _canonical_source_proof(authority, opening):
    """An independently reissued physical record for this exact canonical source."""
    from pb_page_view_class_source_adapter import page_viewport_id
    from pb_physical_opening_authority import PHYSICAL_OPENING_EXISTS, PhysicalOpeningAuthority

    if type(authority) is not PhysicalOpeningAuthority:
        return None
    selector = ObservationSelector(
        document_id=opening.document_id, revision_id=opening.revision_id,
        source_sha256=opening.source_sha256, snapshot_id=opening.snapshot_id,
        observation_id=opening.representative_observation_id,
    )
    proof = authority.prove_existence(selector)
    record = proof.existence_record
    observation = getattr(proof.source_observation, "observation", None)
    viewport = (record.viewport_id if record is not None and record.viewport_id is not None
                else page_viewport_id(opening.page_id))
    if (
        proof.status is not EvidenceResolutionStatus.CORROBORATED
        or proof.proposition != PHYSICAL_OPENING_EXISTS
        or record is None or observation is None
        or record.record_id != opening.physical_opening_id
        or opening.canonical_opening_id != record.record_id
        or any(getattr(record, field) != getattr(opening, field) for field in (
            "document_id", "revision_id", "source_sha256", "snapshot_id", "page_id",
            "semantic_class", "structural_pattern",
            "source_observation_ids", "source_lineage_root_ids",
        ))
        or opening.viewport_id != viewport
        or observation.observation_id != opening.representative_observation_id
        or opening.source_geometries != (tuple(float(v) for v in observation.geometry),)
    ):
        return None
    return selector, record


def _source_representative_reissue_is_authenticated(authority, previous, current):
    """Preserve an old unsupported object when only its source address reissues.

    The old line remains exact raw support of the same physical record. It is
    not forced to become a uniquely resolving physical selector in the fresh
    policy; the fresh representative independently re-proves that record.
    """
    from pb_source_observation_authority import SOURCE_OBSERVATION_EXISTS
    from pb_source_visibility_authority import (
        RASTER_OPENING_VISIBLE_PRIMITIVE_KINDS, RASTER_OPENING_VISIBLE_PRIMITIVE_ORIGIN_KIND,
        VISIBLE_SOURCE_OBSERVATION_EXISTS,
    )

    # Geometry here is the representative LINE, not an aperture boundary.
    readdressed = replace(previous, source_geometries=current.source_geometries)
    if (
        _physical_core(readdressed) != _physical_core(current)
        or previous.source_observation_ids != current.source_observation_ids
        or previous.source_lineage_root_ids != current.source_lineage_root_ids
        or previous.representative_observation_id not in current.source_observation_ids
    ):
        return False
    try:
        fresh = _canonical_source_proof(authority, current)
        if fresh is None:
            return False
        selector, _record = fresh
        old = authority.prove_existence(replace(
            selector, observation_id=previous.representative_observation_id,
        )).source_observation
        observation = getattr(old, "observation", None)
        return (
            old is not None and old.status is EvidenceResolutionStatus.CORROBORATED
            and observation is not None
            and (
                old.proposition == VISIBLE_SOURCE_OBSERVATION_EXISTS
                or (
                    # The physical authority obtains raster support through
                    # resolve_raster_opening_primitive, which revalidates its
                    # source/parent/geometry receipt then returns this raw
                    # proposition. It is not a native visibility receipt.
                    old.proposition == SOURCE_OBSERVATION_EXISTS
                    and observation.observation_kind in RASTER_OPENING_VISIBLE_PRIMITIVE_KINDS
                    and observation.origin_kind == RASTER_OPENING_VISIBLE_PRIMITIVE_ORIGIN_KIND
                )
            )
            and observation.observation_id == previous.representative_observation_id
            and all(getattr(observation, field) == getattr(current, field) for field in (
                "document_id", "revision_id", "source_sha256", "snapshot_id", "page_id",
            ))
            and previous.source_geometries == (tuple(float(v) for v in observation.geometry),)
        )
    except Exception:
        return False


def _source_partition_proves_distinct(authority, left, right):
    """Reprove the exact canonical pair; never consume a caller receipt list."""
    from pb_physical_opening_authority import PhysicalOpeningPartitionReceipt

    selectors = []
    records = {}
    try:
        for opening in (left, right):
            proof = _canonical_source_proof(authority, opening)
            if proof is None:
                return False
            selector, record = proof
            selectors.append(selector)
            records[record.record_id] = record
        if len(records) != 2:
            return False
        receipt = authority.partition_receipt(*selectors)
        if (
            type(receipt) is not PhysicalOpeningPartitionReceipt
            or not receipt.is_physically_distinct
            or authority.verify_partition_receipt(receipt, *selectors) is not True
            or set(records) != {receipt.left_record_id, receipt.right_record_id}
            or receipt.grants_quantity is not False or receipt.grants_firm_authority is not False
        ):
            return False
        for side in ("left", "right"):
            record = records[getattr(receipt, f"{side}_record_id")]
            if (
                any(getattr(receipt, field) != getattr(record, field) for field in (
                    "document_id", "revision_id", "source_sha256", "snapshot_id", "page_id",
                    "producer_method", "producer_version", "producer_generation",
                ))
                or getattr(receipt, f"{side}_viewport_id") != record.viewport_id
                or getattr(receipt, f"{side}_source_observation_ids")
                != tuple(sorted(record.source_observation_ids))
            ):
                return False
        return receipt.shared_source_observation_ids == tuple(sorted(
            set(left.source_observation_ids) & set(right.source_observation_ids)
        ))
    except Exception:
        # Unreadable source or a failed receipt recomputation cannot partition
        # a rival. This never converts an upstream exception into a positive.
        return False



# In-process authority capability, NOT a portable signed record. Ordinary
# callers cannot confer original-source authority with a boolean, record ID,
# mutable typed inventory or a deserialized customer/source JSON document.
_ORIGINAL_REPLAY_ISSUER = object()


class _OriginalOpeningReplayProof:
    __slots__ = (
        "_issuer", "_source", "_published", "_authority", "_host_authority",
        "_binding_selectors", "_baseline", "_reproved",
    )

    def __init__(
        self, *, issuer, source, published, authority, host_authority,
        binding_selectors, baseline, reproved,
    ):
        if issuer is not _ORIGINAL_REPLAY_ISSUER:
            raise TypeError("original opening replay proof must come from source producer")
        self._issuer = issuer
        self._source = source
        self._published = published
        self._authority = authority
        self._host_authority = host_authority
        self._binding_selectors = dict(binding_selectors)
        self._baseline = baseline
        self._reproved = reproved

    def verify(self, claim) -> bool:
        """Reconsult the live producer; no claimant-provided receipt is trusted."""
        try:
            if (
                self._issuer is not _ORIGINAL_REPLAY_ISSUER
                or claim.opening_area_replay_source_proof is not self
                or self._source.published_snapshot_for_revision(
                    self._published.revision.revision_id
                ) != self._published
                or claim.canonical_openings != self._reproved.canonical_openings
                or claim.opening_quantity_evidence != self._reproved.opening_quantity_evidence
                or claim.opening_area_replay_source_inventory
                != self._reproved.opening_area_replay_source_inventory
                or claim.opening_count_quantity_evidence
                != self._baseline.opening_count_quantity_evidence
                or claim.quantity_m2 != self._baseline.quantity_m2
            ):
                return False
            previous = self._baseline.opening_area_replay_source_proof
            if previous is not None and (type(previous) is not _OriginalOpeningReplayProof
                                         or not previous.verify(self._baseline)):
                return False
            old_ids = {q.quantity_id for q in self._baseline.opening_quantity_evidence}
            fresh = {
                o.canonical_opening_id: o
                for o in self._reproved.opening_area_replay_source_inventory
            }
            if len(fresh) != len(self._reproved.opening_area_replay_source_inventory):
                return False
            # Re-prove the *entire* source candidate roster including
            # unmeasured physical rivals, not only objects with signed areas.
            for opening in fresh.values():
                if _canonical_source_proof(self._authority, opening) is None:
                    return False
            for quantity in self._reproved.opening_quantity_evidence:
                if quantity.quantity_id in old_ids:
                    continue
                if len(quantity.input_entity_ids) != 1:
                    return False
                new = fresh.get(quantity.input_entity_ids[0])
                if new is None or _opening_quantity(new) != quantity:
                    return False
                binding_selector = self._binding_selectors.get(new.physical_opening_id)
                binding = (
                    self._host_authority.resolve(binding_selector)
                    if binding_selector is not None else None
                )
                if (
                    binding is None
                    or binding.status is not EvidenceResolutionStatus.CORROBORATED
                    or binding.record is None
                    or binding.record.record_id != new.host_binding_record_id
                    or binding.record.host_wall_id != new.host_wall_id
                ):
                    return False
                # The fresh physical authority reissues a distinctness proof
                # against every retained rival, including old source ink
                # reissued into the fresh snapshot. No first/nearest selector.
                for rival in fresh.values():
                    if (
                        rival.canonical_opening_id != new.canonical_opening_id
                        and not _source_partition_proves_distinct(
                            self._authority, new, rival,
                        )
                    ):
                        return False
            return True
        except Exception:
            # Source authority unavailable, conflicting, or revoked: abstain.
            return False


def _verify_original_opening_area_replay_proof(claim) -> bool:
    proof = getattr(claim, "opening_area_replay_source_proof", None)
    return type(proof) is _OriginalOpeningReplayProof and proof.verify(claim)


def _append_reproved_areas(baseline, openings, quantities, *, physical_opening_authority=None):
    """Composition only; caller owns original-source/host reauthentication."""
    from pb_live_physical_net_wall_integration import LivePhysicalNetWallClaim

    if type(baseline) is not LivePhysicalNetWallClaim:
        raise TypeError("original live claim required")
    old_objects = _indexed(baseline.canonical_openings, "canonical_opening_id", LiveCanonicalOpeningObject)
    fresh_objects = _indexed(openings, "canonical_opening_id", LiveCanonicalOpeningObject)
    old = _indexed(baseline.opening_quantity_evidence, "quantity_id", QuantityEvidence)
    fresh = _indexed(quantities, "quantity_id", QuantityEvidence)
    physical_claims = set()
    for inventory, objects in ((old, old_objects), (fresh, fresh_objects)):
        seen = set()
        for quantity in inventory.values():
            if quantity.family != "opening_area" or len(quantity.input_entity_ids) != 1:
                raise SourceClosedRunConflictError("foreign opening measurement family or identity")
            oid = quantity.input_entity_ids[0]
            if oid in seen:
                raise SourceClosedRunConflictError("duplicate measured physical opening")
            seen.add(oid)
            opening = objects.get(oid)
            authentic = _opening_quantity(opening) if opening is not None else None
            if authentic is None or authentic.to_dict() != quantity.to_dict():
                raise SourceClosedRunConflictError("opening measurement differs from canonical issuer")
            if inventory is old:
                physical_claims.add(oid)
    for qid, previous in old.items():
        current = fresh.get(qid)
        oid = previous.input_entity_ids[0]
        if current is None:
            # A document-scoped joinery head-height door area uses a cross-page
            # revision note that is absent from a single-page opening replay.
            # Retain it only when the exact physical opening, door kind, and
            # printed single-axis width still match identically in the fresh pass.
            if (
                previous.metadata.get("area_basis")
                == "authenticated_document_joinery_door_height"
                and oid in fresh_objects
                and _physical_core(old_objects[oid]) == _physical_core(fresh_objects[oid])
                and old_objects[oid].source_observation_ids
                == fresh_objects[oid].source_observation_ids
                and old_objects[oid].source_lineage_root_ids
                == fresh_objects[oid].source_lineage_root_ids
                and fresh_objects[oid].opening_kind == "door"
                and fresh_objects[oid].figured_single_axis_mm
                == old_objects[oid].figured_single_axis_mm
            ):
                continue
            raise SourceClosedRunConflictError("previously published opening measurement changed or disappeared")
        if _measurement_core(previous) != _measurement_core(current):
            raise SourceClosedRunConflictError("previously published opening measurement changed or disappeared")
        before, after = old_objects[oid], fresh_objects[oid]
        if (_physical_core(before) != _physical_core(after)
                or before.source_observation_ids != after.source_observation_ids
                or before.source_lineage_root_ids != after.source_lineage_root_ids):
            raise SourceClosedRunConflictError("previously published physical source ownership changed")
    additions = tuple(q for qid, q in sorted(fresh.items()) if qid not in old)
    if not additions:
        return baseline
    # This operation re-proves areas only. A complete count or net-wall
    # publication also depends on the opening universe and its semantics or
    # metric voids. Retaining those totals while enriching that universe would
    # require their own source-authority replay; never silently stale them.
    if baseline.opening_count_quantity_evidence or baseline.quantity_m2 is not None:
        raise SourceClosedRunConflictError(
            "opening recovery requires reproof of published count or net-wall scope"
        )
    replacements = {}
    roots = {(o.document_id, o.revision_id, o.source_sha256) for o in old_objects.values()}
    if len(roots) != 1:
        raise SourceClosedRunConflictError("original opening source root unavailable or ambiguous")
    # This source replay includes measured and unmeasured physical rivals. A
    # complete, independently re-proved roster must belong to ONE real source
    # snapshot; never turn mixed or copied snapshots into an append receipt.
    replay_scopes = {
        (o.document_id, o.revision_id, o.source_sha256, o.snapshot_id)
        for o in fresh_objects.values()
    }
    if (len(replay_scopes) != 1
            or any(type(value) is not str or not value or value != value.strip()
                   for scope in replay_scopes for value in scope)
            or next(iter(replay_scopes))[:3] not in roots
            or len({o.physical_opening_id for o in fresh_objects.values()}) != len(fresh_objects)):
        raise SourceClosedRunConflictError("complete opening replay source scope missing or conflicting")
    # The first producer's unsupported historical candidates are negative
    # evidence too. A second producer cannot assert its source replay is
    # complete while silently dropping one; an old measurement is not the
    # only kind of source rival that must survive. Independent source-owned
    # identity retirement is a different authority and must be explicit.
    missing_historical = set(old_objects) - set(fresh_objects)
    if missing_historical:
        raise SourceClosedRunConflictError(
            "historical opening competitor missing from complete source replay"
        )
    # Preserve every previously observed physical hypothesis, not just those
    # that already minted an area. A fresh replay may legitimately reissue
    # host or snapshot receipts; it may not quietly rewrite an old rival's
    # physical instance, representative, original ink, or source lineage to
    # conceal a conflict. A source-owned retirement would need its own
    # explicit, authenticated authority; no such authority is assumed here.
    for oid, previous in old_objects.items():
        current = fresh_objects[oid]
        if (
            _physical_core(previous) != _physical_core(current)
            or previous.representative_observation_id
            != current.representative_observation_id
            or previous.source_observation_ids != current.source_observation_ids
            or previous.source_lineage_root_ids != current.source_lineage_root_ids
        ):
            if (oid in physical_claims or physical_opening_authority is None
                    or not _source_representative_reissue_is_authenticated(
                        physical_opening_authority, previous, current,
                    )):
                raise SourceClosedRunConflictError(
                    "historical opening source identity changed during replay"
                )
    fresh_measured_ids = {q.input_entity_ids[0] for q in fresh.values()}
    # An unsupported-only sibling is negative evidence, never quietly omitted
    # from a new area. Shared exact observation members require a source-owned
    # physical partition; neither a different record ID nor a partial roster
    # intersection proves distinct apertures. Other rivals stay in the replay
    # inventory for downstream source-owned identity decisions.
    # An old canonical rival can be unmeasured too. Its presence in the
    # historical inventory does not certify the new measured aperture as
    # distinct, so preserve it in this negative-evidence census.
    unmeasured_rivals = tuple(
        o for oid, o in fresh_objects.items()
        if oid not in fresh_measured_ids
    )
    # A complete producer roster may have two *measured* source identities
    # that share an exact original observation. Different physical IDs or
    # quantities do not establish two openings. The composition step cannot
    # authenticate shared wall-face support versus a second reading of one
    # gap, so keep this source-partition-dependent case unissued. A future
    # positive exception must arrive through source-owned identity authority,
    # not a caller-supplied ID or an omitted rival.
    measured_openings = tuple(
        fresh_objects[q.input_entity_ids[0]] for q in fresh.values()
    )
    for quantity in additions:
        oid = quantity.input_entity_ids[0]
        if oid in physical_claims:
            raise SourceClosedRunConflictError("new quantity aliases an already measured physical opening")
        opening = fresh_objects[oid]
        if physical_opening_authority is not None:
            # Every fresh hypothesis counts, including unsupported candidates
            # absent from the old claim. An unequal ID or geometry is not a
            # physical partition. Only this replay's actual source authority
            # can release the shared-wall-support veto below.
            for peer in fresh_objects.values():
                if peer.canonical_opening_id != oid and not _source_partition_proves_distinct(
                    physical_opening_authority, opening, peer,
                ):
                    raise SourceClosedRunConflictError(
                        "fresh opening rival source partition unproven"
                    )
        for other in measured_openings:
            if other.canonical_opening_id == oid:
                continue
            if (
                other.physical_opening_id == opening.physical_opening_id
                or (
                    physical_opening_authority is None
                    and other.source_observation_ids
                    and opening.source_observation_ids
                    and not set(other.source_observation_ids).isdisjoint(
                        opening.source_observation_ids
                    )
                )
                or (
                    other.source_geometries
                    and other.source_geometries == opening.source_geometries
                )
                or _source_owned_metric_voids_overlap(other, opening)
            ):
                raise SourceClosedRunConflictError(
                    "measured opening rival requires source-owned physical partition"
                )
        for sibling in unmeasured_rivals:
            if (sibling.physical_opening_id == opening.physical_opening_id
                    or (
                        physical_opening_authority is None
                        and sibling.source_observation_ids
                        and opening.source_observation_ids
                        and not set(sibling.source_observation_ids).isdisjoint(
                            opening.source_observation_ids
                        )
                    )
                    or (
                        sibling.source_geometries
                        and sibling.source_geometries == opening.source_geometries
                    )
                    or _source_owned_metric_voids_overlap(sibling, opening)):
                raise SourceClosedRunConflictError(
                    "unmeasured opening rival aliases a new area"
                )
        if (opening.document_id, opening.revision_id, opening.source_sha256) not in roots:
            raise SourceClosedRunConflictError("new opening belongs to a foreign source root")
        if (
            oid in old_objects
            and _physical_core(old_objects[oid]) != _physical_core(opening)
            and (
                physical_opening_authority is None
                or not _source_representative_reissue_is_authenticated(
                    physical_opening_authority, old_objects[oid], opening,
                )
            )
        ):
            raise SourceClosedRunConflictError("new measurement changes an existing physical opening")
        if any(other.physical_opening_id != oid
               and other.source_observation_ids == opening.source_observation_ids
               and other.source_lineage_root_ids == opening.source_lineage_root_ids
               and other.source_geometries == opening.source_geometries
               for other in old_objects.values()):
            raise SourceClosedRunConflictError("new opening duplicates original physical source support")
        replacements[oid] = opening
    retained = tuple(replacements.pop(o.canonical_opening_id, o) for o in baseline.canonical_openings)
    return replace(
        baseline,
        canonical_openings=retained + tuple(replacements[key] for key in sorted(replacements)),
        opening_quantity_evidence=baseline.opening_quantity_evidence + additions,
        # Keep every exact fresh canonical sibling (including still-abstained
        # rivals), not only objects granted a new area. The customer seal
        # continues to consume canonical_openings/quantity_evidence only.
        opening_area_replay_source_inventory=tuple(
            fresh_objects[key] for key in sorted(fresh_objects)
        ),
    )



def _preserve_page_local_area_receipts(broad, local):
    """Keep independently produced page receipts when the wider proof agrees.

    This is composition, not evidence authentication. Both claims come from the
    existing collector over the same original bytes. No local positive is added
    if the wider source did not publish it, and a disagreement never picks one.
    Other families and every unsupported broad-source candidate remain intact.
    """
    from pb_live_physical_net_wall_integration import LivePhysicalNetWallClaim

    if type(broad) is not LivePhysicalNetWallClaim or type(local) is not LivePhysicalNetWallClaim:
        raise TypeError("typed source claims required for page receipt preservation")
    if (broad.quantity_m2 is not None or broad.opening_count_quantity_evidence
            or broad.opening_dimension_quantity_evidence):
        # Independent totals/axes depend on the broader canonical source.
        # Their receipts require their own composition, never a silent rewrite.
        return broad
    broad_objects = _indexed(broad.canonical_openings, "canonical_opening_id", LiveCanonicalOpeningObject)
    local_objects = _indexed(local.canonical_openings, "canonical_opening_id", LiveCanonicalOpeningObject)
    broad_quantities = _indexed(broad.opening_quantity_evidence, "quantity_id", QuantityEvidence)
    local_quantities = _indexed(local.opening_quantity_evidence, "quantity_id", QuantityEvidence)
    if broad_quantities.keys() - local_quantities.keys():
        # Broad already carries authenticated cross-page opening receipts (e.g.
        # document-scoped joinery head-height door areas) that do not exist on a
        # single-page decode. Replacing only a subset with page-local snapshots
        # would mix two snapshot IDs inside one signed run.
        return broad
    retained_objects = {}
    retained_quantities = {}
    for qid in broad_quantities.keys() & local_quantities.keys():
        current, previous = broad_quantities[qid], local_quantities[qid]
        for quantity, objects in ((current, broad_objects), (previous, local_objects)):
            if quantity.family != "opening_area" or len(quantity.input_entity_ids) != 1:
                raise SourceClosedRunConflictError("foreign page receipt family or physical identity")
            opening = objects.get(quantity.input_entity_ids[0])
            authentic = _opening_quantity(opening) if opening is not None else None
            if authentic is None or authentic.to_dict() != quantity.to_dict():
                raise SourceClosedRunConflictError("page receipt differs from canonical source issuer")
        oid = current.input_entity_ids[0]
        before, after = local_objects[previous.input_entity_ids[0]], broad_objects[oid]
        if (_measurement_core(previous) != _measurement_core(current)
                or _physical_core(before) != _physical_core(after)
                or before.source_observation_ids != after.source_observation_ids
                or before.source_lineage_root_ids != after.source_lineage_root_ids):
            raise SourceClosedRunConflictError("wider source conflicts with page-local opening receipt")
        retained_objects[oid] = before
        retained_quantities[qid] = previous
    if not retained_quantities:
        return broad
    return replace(
        broad,
        canonical_openings=tuple(retained_objects.get(o.canonical_opening_id, o)
                                 for o in broad.canonical_openings),
        opening_quantity_evidence=tuple(retained_quantities.get(q.quantity_id, q)
                                        for q in broad.opening_quantity_evidence),
    )


def _page_local_receipt_reproof_skip_reason(baseline) -> str | None:
    """Return a non-None reason when page-local receipt preservation is a mathematical no-op.

    ``_preserve_page_local_area_receipts`` only replaces quantities in the
    intersection ``broad.opening_quantity_evidence & local.opening_quantity_evidence``
    and immediately returns ``broad`` whenever independent net-wall / count /
    dimension evidence is present or ``broad.opening_quantity_evidence`` is empty.
    Skipping the second full page-local claim decode in those cases is
    provably equivalent while avoiding holding two full page claims in memory.
    """
    if (
        getattr(baseline, "quantity_m2", None) is not None
        or getattr(baseline, "opening_count_quantity_evidence", ())
        or getattr(baseline, "opening_dimension_quantity_evidence", ())
    ):
        return "coupled_baseline_receipts_retained_directly"
    if not getattr(baseline, "opening_quantity_evidence", ()):
        return "empty_baseline_opening_quantity_evidence"
    if any(
        getattr(q, "metadata", {}).get("area_basis")
        == "authenticated_document_joinery_door_height"
        for q in baseline.opening_quantity_evidence
    ):
        return "cross_page_document_joinery_receipts_retained_directly"
    return None


def _read_replay_page(pdf_bytes, digest, *, page_id, producer_version, exact):
    """The one page's original source, as the opening replay reads it."""
    source = SourceVisibilityProducer(
        producer_method="live-physical-net-wall", producer_version=producer_version,
        raster_paired_outer_faces_shadow=True,
        # Exact original ink recovery belongs only in the isolated reproof.
        # Never change baseline wall identities or signed quantity receipts.
        **({"exact_g17_nomination_shadow": True} if exact else {}),
    )
    published = source.ingest_native_pdf_bytes(
        document_id=f"live-source:{digest[:32]}", source_bytes=pdf_bytes,
        source_locator="memory://live-physical-net-wall-source.pdf",
        page_ids=(int(page_id),),
    )
    return source, published


def _reprove_replay_page(source, published, digest, *, page_id, single_width_uniform_page_door_height_shadow):
    """Walls, openings and opening areas of that page, each measured opening traced back to its source receipts."""
    t_compose = perf_counter()
    composition = compose_live_wall_opening_authority(
        source_visibility_producer=source, revision_id=published.revision.revision_id,
        page_ids=(page_id,), include_unmeasured_ink_closed_flanks_shadow=True,
        source_fragment_roles_shadow=True,
        # The alternate source scope must use the same endpoint tolerance
        # and original straight-primitive ownership in host and frame proof.
        # The baseline remains untouched; the append gate checks overlap and
        # retains every existing signed customer body.
        flank_snap_end_tolerance_shadow=True,
        flank_source_straight_shadow=True,
        # micro-gap opposition stays default-off until the Maryborough
        # 0.5–1.0 thickness-ratio hosted drops are reviewed for promotion.
    )
    t_voids = perf_counter()
    voids = compose_live_physical_opening_voids(
        source_visibility_producer=source, wall_opening_composition=composition,
        single_width_uniform_page_door_height_shadow=single_width_uniform_page_door_height_shadow,
    )
    quantities = publish_live_opening_area_quantities(voids)
    timings = {
        "wall_opening_compose_s": round(t_voids - t_compose, 4),
        "voids_and_publish_s": round(perf_counter() - t_voids, 4),
        "published_opening_area_count": len(quantities),
    }
    published = source.published_snapshot_for_revision(published.revision.revision_id)
    for opening in voids.canonical_openings:
        if not any(q.input_entity_ids == (opening.canonical_opening_id,) for q in quantities):
            continue
        selector = ObservationSelector(
            document_id=published.revision.document_id,
            revision_id=published.revision.revision_id, source_sha256=digest,
            snapshot_id=published.snapshot.snapshot_id,
            observation_id=opening.representative_observation_id,
        )
        proof = composition.physical_opening_authority.prove_existence(selector)
        record = proof.existence_record
        binding_selector = composition.binding_selectors.get(opening.physical_opening_id)
        host = (composition.opening_host_binding_authority.resolve(binding_selector)
                if binding_selector is not None else None)
        if (proof.status is not EvidenceResolutionStatus.CORROBORATED or record is None
                or record.record_id != opening.physical_opening_id
                or record.snapshot_id != opening.snapshot_id
                or record.source_observation_ids != opening.source_observation_ids
                or record.source_lineage_root_ids != opening.source_lineage_root_ids
                or host is None or host.status is not EvidenceResolutionStatus.CORROBORATED
                or host.record is None or host.record.record_id != opening.host_binding_record_id
                or host.record.host_wall_id != opening.host_wall_id):
            raise SourceClosedRunConflictError("recovered opening source or host receipt not authenticated")
    return published, composition, voids, quantities, timings


def _opening_replay_read_apart(digest, **arguments):
    """The two replays if a process of this run read them from these bytes, else a ``None`` for each."""
    from pb_source_run_workers import MISSING, read_apart

    found = read_apart(OPENING_REPLAY_APART, digest, **arguments)
    return (None, None) if found is MISSING else found


OPENING_REPLAY_APART = f"{__name__}:read_opening_replay"
OPENING_REPLAY_NEEDS_KB = 1_300_000


def read_opening_replay(pdf_path, *, page_id, producer_version, single_width_uniform_page_door_height_shadow=False):
    """What the two replays of one page find, read by a process of its own while the run measures everything else.

    Only plain results come back: the page's openings and the areas they publish. No source, authority or proof object
    does, so these results can only ever say that a replay adds nothing. A replay that has a new area to add is run
    again inside the run, where its source receipts live. A replay that fails here is ``None`` and is run there too.
    """
    from pathlib import Path

    pdf_bytes = Path(pdf_path).read_bytes()
    digest = sha256(pdf_bytes).hexdigest()
    found = []
    for exact in (False, True):
        t_ingest = perf_counter()
        source, published = _read_replay_page(
            pdf_bytes, digest, page_id=page_id, producer_version=producer_version, exact=exact)
        timings = {"ingest_s": round(perf_counter() - t_ingest, 4)}
        if not source.raster_opening_image_placements(published.revision.revision_id, page_id):
            return ({"images": False, "timings": timings},) * 2
        try:
            published, composition, voids, quantities, spent = _reprove_replay_page(
                source, published, digest, page_id=page_id,
                single_width_uniform_page_door_height_shadow=single_width_uniform_page_door_height_shadow)
            if source.published_snapshot_for_revision(published.revision.revision_id) != published:
                raise SourceClosedRunConflictError("opening source snapshot changed during reproof")
            found.append({
                "images": True, "openings": tuple(voids.canonical_openings), "quantities": tuple(quantities),
                "timings": {**timings, **spent},
            })
            del voids, composition
        except SourceClosedRunConflictError:
            found.append(None)
        del source, published
        gc.collect()
    return tuple(found)


def recover_source_opening_areas(
    baseline,
    pdf_bytes,
    *,
    page_id,
    producer_version,
    single_width_uniform_page_door_height_shadow: bool = False,
    page_local_source_path=None,
    telemetry_sink=None,
    _exact_reproof=False,
    _read_apart=None,
):
    """Re-prove a single original topology page, then append only new areas."""
    t_start = perf_counter()
    digest = sha256(pdf_bytes).hexdigest()
    telemetry = {
        "page_id": str(page_id),
        "source_sha256_prefix": digest[:16],
        "baseline_opening_count": len(getattr(baseline, "canonical_openings", ()) or ()),
        "baseline_opening_quantity_count": len(
            getattr(baseline, "opening_quantity_evidence", ()) or ()
        ),
        "page_local_reproof_executed": False,
        "page_local_reproof_skipped_reason": None,
        "published_opening_area_count": 0,
    }
    if not baseline.canonical_openings:
        telemetry["total_s"] = round(perf_counter() - t_start, 4)
        if isinstance(telemetry_sink, dict):
            telemetry_sink.update(telemetry)
        return baseline
    if any(o.source_sha256 != digest for o in baseline.canonical_openings):
        raise SourceClosedRunConflictError("original PDF changed during opening source replay")
    if _read_apart is None:
        _read_apart = _opening_replay_read_apart(
            digest, page_id=page_id, producer_version=producer_version,
            single_width_uniform_page_door_height_shadow=single_width_uniform_page_door_height_shadow)
    read = _read_apart[1 if _exact_reproof else 0]
    if read is not None and read["images"] and not (
        {q.quantity_id for q in read["quantities"]} <= {q.quantity_id for q in baseline.opening_quantity_evidence}
    ):
        read = None  # a new area is only ever added from this run's own source receipts
    source = published = None
    if read is None:
        t_ingest = perf_counter()
        source, published = _read_replay_page(
            pdf_bytes, digest, page_id=page_id, producer_version=producer_version, exact=_exact_reproof)
        telemetry["ingest_s"] = round(perf_counter() - t_ingest, 4)
        images = bool(source.raster_opening_image_placements(published.revision.revision_id, page_id))
    else:
        telemetry["ingest_s"] = read["timings"]["ingest_s"]
        images = read["images"]
    if not images:
        # This recovery policy consumes original raster image evidence only.
        # An image-free native drawing keeps its independently valid native
        # claim; an empty raster universe never grants a new measurement.
        telemetry["page_local_reproof_skipped_reason"] = "no_raster_opening_image_placements"
        telemetry["total_s"] = round(perf_counter() - t_start, 4)
        if isinstance(telemetry_sink, dict):
            telemetry_sink.update(telemetry)
        return baseline
    if page_local_source_path is not None:
        from pathlib import Path

        path = Path(page_local_source_path)
        if sha256(path.read_bytes()).hexdigest() != digest:
            raise SourceClosedRunConflictError("page-local source bytes differ from opening replay")
        skip_reason = _page_local_receipt_reproof_skip_reason(baseline)
        if skip_reason is not None:
            telemetry["page_local_reproof_skipped_reason"] = skip_reason
            telemetry["page_local_reproof_s"] = 0.0
        else:
            from pb_live_physical_net_wall_integration import _collect_live_physical_net_wall_claim

            t_local = perf_counter()
            local = _collect_live_physical_net_wall_claim(
                path, pages=(int(page_id) - 1,),
                single_width_uniform_page_door_height_shadow=single_width_uniform_page_door_height_shadow,
            )
            if sha256(path.read_bytes()).hexdigest() != digest:
                raise SourceClosedRunConflictError("page-local source changed during receipt reproof")
            baseline = _preserve_page_local_area_receipts(baseline, local)
            # Release page-local claim before composing the raster-augmented
            # wall/opening authority so both full page structures are not live
            # in memory at the same time.
            del local
            gc.collect()
            telemetry["page_local_reproof_executed"] = True
            telemetry["page_local_reproof_s"] = round(perf_counter() - t_local, 4)
    composition = voids = None
    if read is None:
        published, composition, voids, quantities, timings = _reprove_replay_page(
            source, published, digest, page_id=page_id,
            single_width_uniform_page_door_height_shadow=single_width_uniform_page_door_height_shadow)
        openings = voids.canonical_openings
    else:
        openings, quantities, timings = read["openings"], read["quantities"], dict(read["timings"])
    telemetry.update(timings)
    result = _append_reproved_areas(
        baseline, openings, quantities,
        physical_opening_authority=None if composition is None else composition.physical_opening_authority,
    )
    if source is None and result is not baseline:
        raise SourceClosedRunConflictError("an opening replay read apart cannot add an area")
    if source is not None and source.published_snapshot_for_revision(published.revision.revision_id) != published:
        raise SourceClosedRunConflictError("opening source snapshot changed during reproof")
    if result is not baseline:
        # Mint a non-serializable in-process capability only after the trusted
        # original-PDF reissue, full physical roster and source/host/partition
        # checks have completed. The customer sealer revalidates it on use.
        # The opening replay proof verifies only opening/count/wall receipts.
        # Never let its retained claim snapshots keep unrelated section PDF
        # producers alive after the commercial section consumer releases them.
        from pb_live_physical_net_wall_integration import release_live_section_runtime
        proof = _OriginalOpeningReplayProof(
            issuer=_ORIGINAL_REPLAY_ISSUER, source=source, published=published,
            authority=composition.physical_opening_authority,
            host_authority=composition.opening_host_binding_authority,
            binding_selectors=composition.binding_selectors,
            baseline=release_live_section_runtime(baseline),
            reproved=release_live_section_runtime(result),
        )
        result = replace(result, opening_area_replay_source_proof=proof)
        if not proof.verify(result):
            raise SourceClosedRunConflictError(
                "original opening replay source/host/partition proof failed"
            )
    del voids, composition, source
    gc.collect()
    telemetry["total_s"] = round(perf_counter() - t_start, 4)
    if isinstance(telemetry_sink, dict):
        telemetry_sink.update(telemetry)
    # Preserve the historical pass, including its original producer receipts.
    # The exact policy is a second independent source reproof, never a replacement.
    if not _exact_reproof and any(not o.host_wall_id for o in result.canonical_openings):
        try:
            return recover_source_opening_areas(
                result, pdf_bytes, page_id=page_id, producer_version=producer_version,
                single_width_uniform_page_door_height_shadow=single_width_uniform_page_door_height_shadow,
                _exact_reproof=True, _read_apart=_read_apart,
            )
        except SourceClosedRunConflictError:
            return result
    return result
