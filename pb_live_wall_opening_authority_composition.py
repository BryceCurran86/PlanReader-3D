"""Source-owned live wall/opening authority composition.

This module composes already-reviewed producer boundaries without inventing
commercial identities or quantities.  It proves page-scoped physical walls,
semantic physical openings, and exact opening->host bindings from one immutable
SourceVisibilityProducer snapshot.

It also composes the already-reviewed source-authenticated semantic opening
inventory into OpeningUniverseCompletenessAuthority. It intentionally stops
before opening voids, deduction applicability, gross wall geometry, net-wall
union, wall-role aggregation, or commercial publication. Those later
propositions remain independently fail-closed.
"""
from __future__ import annotations

from dataclasses import dataclass, replace
from functools import partial
from types import MappingProxyType
from typing import Mapping, Optional, Sequence

from pb_canonical_source_trace_runtime import (
    validate_canonical_source_trace_model,
)
from pb_universal_wall_host_integrity import audit_native_wall_path_coverage
from pb_migration_contracts import EvidenceResolutionStatus, stable_contract_id
from pb_opening_host_binding_authority import (
    OpeningHostBindingAuthority,
    OpeningHostBindingProducer,
    OpeningHostBindingResult,
    OpeningHostBindingSelector,
    OpeningHostWallUniverseProducer,
    OpeningHostWallUniverseSelector,
)
from pb_opening_host_frame_authority import (
    OpeningHostFrameAuthority,
    OpeningHostFrameProducer,
    OpeningHostFrameSelector,
)
from pb_opening_universe_completeness_authority import (
    OpeningUniverseCompletenessAuthority,
    OpeningUniverseCompletenessResult,
    OpeningUniverseSelector,
)
from pb_opening_universe_completeness_source_adapter import (
    build_semantic_opening_inventory_completeness,
)
from pb_physical_opening_authority import PhysicalOpeningAuthority
from pb_physical_wall_candidate_authority import (
    PHYSICAL_WALL_CANDIDATE_SCOPE_COMPLEXITY_EXCEEDED,
    PhysicalWallCandidateAuthority,
    PhysicalWallCandidateProducer,
    PhysicalWallCandidateSelector,
)
from pb_semantic_opening_enumeration_authority import (
    SemanticOpeningEnumerationAuthority,
    SemanticOpeningEnumerationProducer,
    SemanticOpeningEnumerationResult,
)
from pb_source_observation_authority import ObservationSelector
from pb_source_visibility_authority import SourceVisibilityProducer


LIVE_WALL_OPENING_COMPOSITION_SCHEMA_VERSION = "1.1.0"
LIVE_WALL_OPENING_COMPOSITION_RESOLVED = "live_wall_opening_composition_resolved"
LIVE_WALL_OPENING_COMPOSITION_PARTIAL = "live_wall_opening_composition_partial"
LIVE_WALL_OPENING_COMPOSITION_UNAVAILABLE = "live_wall_opening_composition_unavailable"


class LiveWallOpeningScopeComplexityExceeded(RuntimeError):
    """The source wall scope exceeded the fail-closed topology budget."""


@dataclass(frozen=True)
class LiveOpeningHostTrace:
    opening_identity_id: Optional[str]
    representative_observation_id: str
    page_id: Optional[str]
    status: EvidenceResolutionStatus
    reason_codes: tuple[str, ...]
    record_id: Optional[str]
    host_wall_id: Optional[str]
    member_wall_candidate_ids: tuple[str, ...]


@dataclass(frozen=True)
class LiveOpeningHostFrameTrace:
    opening_identity_id: str
    status: EvidenceResolutionStatus
    reason_codes: tuple[str, ...]
    record_id: Optional[str]
    host_wall_id: Optional[str]
    whole_wall_candidate_ids: tuple[str, ...]
    whole_wall_frame_id: Optional[str] = None


@dataclass(frozen=True)
class LiveWallScopeTrace:
    page_id: str
    status: EvidenceResolutionStatus
    reason_codes: tuple[str, ...]
    scope_complete: bool
    wall_candidate_ids: tuple[str, ...]
    canonical_trace_model_id: Optional[str] = None
    canonical_trace_source_path_ids: tuple[int, ...] = ()
    canonical_trace_wall_candidate_ids: tuple[str, ...] = ()
    canonical_unmapped_native_path_ids: tuple[int, ...] = ()
    physical_unmapped_native_path_ids: tuple[int, ...] = ()


@dataclass(frozen=True)
class LiveWallOpeningAuthorityComposition:
    revision_id: str
    page_ids: tuple[str, ...]
    status: EvidenceResolutionStatus
    reason_codes: tuple[str, ...]
    semantic_enumeration_result: SemanticOpeningEnumerationResult
    opening_universe_result: OpeningUniverseCompletenessResult
    opening_universe_results: Mapping[str, OpeningUniverseCompletenessResult]
    wall_scopes: tuple[LiveWallScopeTrace, ...]
    opening_bindings: tuple[LiveOpeningHostTrace, ...]
    host_frames: tuple[LiveOpeningHostFrameTrace, ...]
    physical_wall_candidate_authority: PhysicalWallCandidateAuthority
    physical_opening_authority: PhysicalOpeningAuthority
    semantic_opening_enumeration_authority: SemanticOpeningEnumerationAuthority
    opening_universe_completeness_authority: OpeningUniverseCompletenessAuthority
    opening_universe_completeness_authorities: Mapping[
        str, OpeningUniverseCompletenessAuthority
    ]
    opening_host_binding_authority: OpeningHostBindingAuthority
    opening_host_frame_authority: OpeningHostFrameAuthority
    binding_selectors: Mapping[str, OpeningHostBindingSelector]
    host_frame_selectors: Mapping[str, OpeningHostFrameSelector]
    evidence_page_ids: tuple[str, ...] = ()
    schema_version: str = LIVE_WALL_OPENING_COMPOSITION_SCHEMA_VERSION
    supplemental_physical_wall_candidate_authority: Optional[PhysicalWallCandidateAuthority] = None


def _clean_page_ids(page_ids: Sequence[str]) -> tuple[str, ...]:
    cleaned = tuple(
        sorted(
            {str(page_id).strip() for page_id in page_ids if str(page_id).strip()},
            key=lambda value: (0, int(value)) if value.isdigit() else (1, value),
        )
    )
    if not cleaned:
        raise ValueError("page_ids must contain at least one source page")
    return cleaned


def _clean_optional_page_ids(page_ids: Sequence[str]) -> tuple[str, ...]:
    return tuple(
        sorted(
            {
                str(page_id).strip()
                for page_id in page_ids
                if str(page_id).strip()
            },
            key=lambda value: (
                (0, int(value)) if value.isdigit() else (1, value)
            ),
        )
    )


def _canonical_trace_parent(
    model: Mapping,
    *,
    source_sha256: str,
    page_id: str,
) -> tuple[str, tuple[int, ...]]:
    """Validate one candidate-only trace parent and return its path universe."""
    try:
        expected_page_index = int(page_id) - 1
    except (TypeError, ValueError) as exc:
        raise ValueError("canonical trace parent page id invalid") from exc
    model = validate_canonical_source_trace_model(
        model,
        source_sha256=source_sha256,
        page_index=expected_page_index,
    )
    trace_model_id = str(model["trace_model_id"])
    walls = model.get("walls")
    exterior = model.get("exterior")
    if not isinstance(walls, list) or not isinstance(exterior, Mapping):
        raise ValueError("canonical trace parent geometry missing")
    path_ids = {
        int(path_id)
        for row in walls
        if isinstance(row, Mapping)
        for path_id in (row.get("native_path_indices") or ())
    }
    path_ids.update(
        int(path_id)
        for path_id in (exterior.get("native_path_indices") or ())
    )
    return trace_model_id, tuple(sorted(path_ids))


def _primitive_path_index(primitive_id: str) -> Optional[int]:
    """Native segment ``d<path>i<item>[e<edge>]`` -> drawing path index."""
    value = str(primitive_id)
    if not value.startswith("d") or "i" not in value:
        return None
    try:
        return int(value[1:value.index("i")])
    except (TypeError, ValueError):
        return None


OWNER_GREEN_INK_GUARD_DEFAULT = "owner_green_ink (default)"

def compose_live_wall_opening_authority(
    *,
    source_visibility_producer: SourceVisibilityProducer,
    revision_id: str,
    page_ids: Sequence[str],
    evidence_page_ids: Sequence[str] = (),
    include_unmeasured_ink_closed_flanks_shadow: bool = False,
    source_fragment_roles_shadow: bool = False,
    source_revision_scope_shadow: bool = False,
    require_plan_view_host_ownership_shadow: bool = False,
    typed_negative_ink_promotion_guard: Optional[str] = OWNER_GREEN_INK_GUARD_DEFAULT,
    bounded_wall_equivalence_shadow: bool = False,
    flank_snap_end_tolerance_shadow: bool = False,
    flank_source_straight_shadow: bool = False,
    micro_gap_opening_opposition_shadow: bool = False,
    canonical_source_trace_models: Optional[Mapping[str, Mapping]] = None,
    stage_checkpoint=None,
) -> LiveWallOpeningAuthorityComposition:
    """Compose exact source-owned wall/opening host authority for source pages.

    Page ids are addressing only.  Every wall, opening, equivalence relation,
    completeness state, and host proposition is re-derived by producer-owned
    authorities from the immutable source snapshot.

    page_ids are topology pages. evidence_page_ids are additional pages whose
    wall scopes may support cross-sheet evidence but cannot mint openings,
    hosts, completeness obligations or canonical topology objects.
    """
    def mark(name):
        if stage_checkpoint is not None:
            stage_checkpoint(name)

    if type(source_visibility_producer) is not SourceVisibilityProducer:
        raise TypeError("source_visibility_producer must be producer-owned")
    if type(include_unmeasured_ink_closed_flanks_shadow) is not bool:
        raise TypeError("unmeasured G17 capture shadow must be an explicit boolean")
    if type(source_fragment_roles_shadow) is not bool:
        raise TypeError("source fragment roles shadow must be an explicit boolean")
    if type(source_revision_scope_shadow) is not bool:
        raise TypeError("source revision scope shadow must be an explicit boolean")
    if type(require_plan_view_host_ownership_shadow) is not bool:
        raise TypeError("plan view host ownership shadow must be an explicit boolean")
    if typed_negative_ink_promotion_guard is OWNER_GREEN_INK_GUARD_DEFAULT:
        typed_negative_ink_promotion_guard = (None if (source_revision_scope_shadow or bounded_wall_equivalence_shadow) else "owner_green_ink")
    if typed_negative_ink_promotion_guard is not None and source_revision_scope_shadow:
        raise ValueError("typed negative ink guard is not combined with the revision scope shadow")
    if type(bounded_wall_equivalence_shadow) is not bool:
        raise TypeError("bounded wall equivalence shadow must be an explicit boolean")
    if type(flank_snap_end_tolerance_shadow) is not bool:
        raise TypeError("flank snap end tolerance shadow must be an explicit boolean")
    if type(flank_source_straight_shadow) is not bool:
        raise TypeError("flank source straight shadow must be an explicit boolean")
    if type(micro_gap_opening_opposition_shadow) is not bool:
        raise TypeError("micro gap opposition shadow must be an explicit boolean")
    if bounded_wall_equivalence_shadow and (
            source_revision_scope_shadow or typed_negative_ink_promotion_guard is not None):
        raise ValueError("bounded wall equivalence is not combined with another wall scope option")
    if source_fragment_roles_shadow and not include_unmeasured_ink_closed_flanks_shadow:
        raise ValueError("source fragment roles require isolated G17 source capture")
    revision_id = str(revision_id or "").strip()
    if not revision_id:
        raise ValueError("revision_id must be non-empty")
    selected_pages = _clean_page_ids(page_ids)
    evidence_pages = tuple(
        page_id
        for page_id in _clean_optional_page_ids(evidence_page_ids)
        if page_id not in selected_pages
    )

    published = source_visibility_producer.published_snapshot_for_revision(revision_id)
    if published is None:
        raise ValueError(LIVE_WALL_OPENING_COMPOSITION_UNAVAILABLE)

    if micro_gap_opening_opposition_shadow:
        # Before the augmentation below, which already proves openings.
        source_visibility_producer.physical_opening_authority().enable_micro_gap_opposition_shadow()
    published = source_visibility_producer.augment_with_raster_opening_primitives(
        revision_id,
        page_ids=selected_pages,
    )

    if include_unmeasured_ink_closed_flanks_shadow:
        # An original G17 opening nomination is an exact ONE-plan-page
        # source policy. Cross-view evidence pages are independent source
        # witnesses, NOT additional pages whose openings may be minted under
        # the single-plan G17 hypothesis. Prior composition incorrectly
        # supplied (plan,elevation) to a one-page capture and raised before
        # any W4/host/frame proof could run.
        if len(selected_pages) != 1:
            raise ValueError(
                "original G17 ink-shadow requires exactly one topology page"
            )
        source_visibility_producer.augment_with_unmeasured_g17_flanks_source_shadow(
            revision_id,
            page_ids=selected_pages,
        )
    mark("wall_raster_opening_capture")
    # Build the canonical old W4 universe over ALL selected original/evidence
    # pages; the G17 page's new source families are already receipted and
    # are excluded by the ordinary page AND F.07 viewport source filters.
    # The separate incomplete supplemental wall producer below consumes the
    # one-page G17 families, never the elevation as another opening.
    if source_revision_scope_shadow:
        wall_producer = PhysicalWallCandidateProducer.from_source_revision_shadow(
            source_visibility_producer,revision_id=revision_id,
            page_ids=_clean_page_ids((*selected_pages, *evidence_pages)))
    elif typed_negative_ink_promotion_guard is not None:
        # Owner-excluded green ink stays a candidate but cannot publish (C05).
        wall_producer = PhysicalWallCandidateProducer.from_source_visibility_typed_negative_ink_guard_shadow(
            source_visibility_producer, guard=typed_negative_ink_promotion_guard,
            page_ids=_clean_page_ids((*selected_pages, *evidence_pages)),
            # As below: an evidence page's walls are built when one is addressed.
            **({"deferred_page_ids": evidence_pages} if evidence_pages else {}))
    elif bounded_wall_equivalence_shadow:
        # Default off (MAX 7240613240).
        wall_producer = PhysicalWallCandidateProducer.from_source_visibility_bounded_equivalence_shadow(
            source_visibility_producer, page_ids=_clean_page_ids((*selected_pages, *evidence_pages)))
    elif evidence_pages:
        # Cross-sheet consumers address an evidence page by its id; its walls are built when one does.
        wall_producer = PhysicalWallCandidateProducer.from_source_visibility_producer_deferring_pages(
            source_visibility_producer,
            page_ids=_clean_page_ids((*selected_pages, *evidence_pages)),
            deferred_page_ids=evidence_pages,
        )
    else:
        wall_producer = PhysicalWallCandidateProducer.from_source_visibility_producer(
            source_visibility_producer,
            page_ids=_clean_page_ids((*selected_pages, *evidence_pages)),
        )
    mark("wall_ordinary_w4")
    supplemental_factory = (
        PhysicalWallCandidateProducer.from_opening_local_exact_g17_source_shadow
        if include_unmeasured_ink_closed_flanks_shadow
        else PhysicalWallCandidateProducer.from_opening_local_supplemental_source_visibility_producer
    )
    if source_revision_scope_shadow:
        supplemental_factory = PhysicalWallCandidateProducer.from_opening_local_source_revision_shadow
    elif evidence_pages and not include_unmeasured_ink_closed_flanks_shadow:
        supplemental_factory = partial(
            PhysicalWallCandidateProducer.from_source_visibility_producer_deferring_pages,
            deferred_page_ids=evidence_pages, opening_local_supplemental=True)
    supplemental_wall_producer = supplemental_factory(
        source_visibility_producer,
        **({"revision_id":revision_id,
            "exact_endpoints_shadow":include_unmeasured_ink_closed_flanks_shadow}
           if source_revision_scope_shadow else {}),
        # Exact-endpoint G17 is a SOURCE-OWNED PLAN-opening proposal only.
        # Elevation support pages may prove independent width/height/ink, but
        # cannot emit G17 hosts from their page-local terminal-band texture.
        # Ordinary supplemental production retains its historical all-page scope.
        page_ids=(
            selected_pages
            if include_unmeasured_ink_closed_flanks_shadow
            else _clean_page_ids((*selected_pages, *evidence_pages))
        ),
    )

    mark("wall_supplemental_w4")
    # Wall-candidate materialization may legitimately augment the producer-owned
    # source snapshot with raster-visible segments. Any selector built after
    # that point must use the refreshed snapshot lineage; otherwise the wall
    # authority is keyed to the new snapshot while downstream selectors still
    # address the stale pre-augmentation snapshot and fail closed.
    refreshed = source_visibility_producer.published_snapshot_for_revision(revision_id)
    if refreshed is None:
        raise ValueError(LIVE_WALL_OPENING_COMPOSITION_UNAVAILABLE)
    if (
        refreshed.revision.document_id != published.revision.document_id
        or refreshed.revision.revision_id != published.revision.revision_id
        or refreshed.revision.source_sha256 != published.revision.source_sha256
    ):
        raise ValueError(LIVE_WALL_OPENING_COMPOSITION_UNAVAILABLE)
    published = refreshed

    wall_authority = wall_producer.authority()
    supplemental_wall_authority = supplemental_wall_producer.authority()

    # Resolve producer-owned wall scopes before any semantic-opening work. If
    # exact topology has already failed closed on source complexity, no later
    # host/opening proposition can restore a publishable wall quantity; avoid
    # spending minutes reconciling openings against an unavailable wall universe.
    wall_traces: list[LiveWallScopeTrace] = []
    for page_id in selected_pages:
        trace_model_id = None
        trace_path_ids: tuple[int, ...] = ()
        if canonical_source_trace_models is not None:
            if page_id not in canonical_source_trace_models:
                raise ValueError("canonical trace parent missing for topology page")
            trace_model_id, trace_path_ids = _canonical_trace_parent(
                canonical_source_trace_models[page_id],
                source_sha256=published.revision.source_sha256,
                page_id=page_id,
            )
        wall_result = wall_authority.resolve_scope(
            PhysicalWallCandidateSelector(
                document_id=published.revision.document_id,
                revision_id=published.revision.revision_id,
                source_sha256=published.revision.source_sha256,
                snapshot_id=published.snapshot.snapshot_id,
                page_id=page_id,
                decision_scope_id=f"wall-source:page-{page_id}",
            )
        )
        trace_path_set = set(trace_path_ids)
        trace_wall_candidate_ids = tuple(
            record.wall_candidate_id
            for record in wall_result.records
            if any(
                _primitive_path_index(primitive_id) in trace_path_set
                for primitive_id in record.physical_identity.source_primitive_ids
            )
        )
        missing_paths, extra_paths = (), ()
        if trace_model_id is not None:
            physical_paths = tuple(
                index
                for record in wall_result.records
                for primitive_id in record.physical_identity.source_primitive_ids
                if (index := _primitive_path_index(primitive_id)) is not None
                and index >= 0
            )
            missing_paths, extra_paths = audit_native_wall_path_coverage(
                trace_path_ids, physical_paths,
            )
        wall_traces.append(
            LiveWallScopeTrace(
                page_id=page_id,
                status=wall_result.status,
                reason_codes=tuple(wall_result.reason_codes),
                scope_complete=bool(wall_result.scope_complete),
                wall_candidate_ids=tuple(
                    record.wall_candidate_id for record in wall_result.records
                ),
                canonical_trace_model_id=trace_model_id,
                canonical_trace_source_path_ids=trace_path_ids,
                canonical_trace_wall_candidate_ids=trace_wall_candidate_ids,
                canonical_unmapped_native_path_ids=missing_paths,
                physical_unmapped_native_path_ids=extra_paths,
            )
        )
    if any(
        PHYSICAL_WALL_CANDIDATE_SCOPE_COMPLEXITY_EXCEEDED
        in trace.reason_codes
        for trace in wall_traces
    ):
        raise LiveWallOpeningScopeComplexityExceeded(
            PHYSICAL_WALL_CANDIDATE_SCOPE_COMPLEXITY_EXCEEDED
        )

    host_universe_authority = (
        OpeningHostWallUniverseProducer.from_physical_wall_candidate_authority(
            wall_authority
        ).authority()
    )

    physical_opening_authority = (
        source_visibility_producer.physical_opening_authority()
    )
    semantic_producer = (
        SemanticOpeningEnumerationProducer.from_source_visibility_producer(
            source_visibility_producer
        )
    )
    semantic_scope_id = stable_contract_id(
        "live_wall_opening_scope",
        {
            "document_id": published.revision.document_id,
            "revision_id": published.revision.revision_id,
            "source_sha256": published.revision.source_sha256,
            "snapshot_id": published.snapshot.snapshot_id,
            "page_ids": list(selected_pages),
        },
        digest_chars=24,
    )
    semantic_result = semantic_producer.publish_page_scope(
        revision_id=revision_id,
        decision_scope_id=semantic_scope_id,
        page_ids=selected_pages,
    )
    opening_universe_authority = build_semantic_opening_inventory_completeness(
        source_visibility_producer=source_visibility_producer,
        revision_id=revision_id,
        decision_scope_id=semantic_scope_id,
        page_ids=selected_pages,
        _semantic_opening_producer=semantic_producer,
    )
    opening_universe_result = opening_universe_authority.resolve(
        OpeningUniverseSelector(
            document_id=published.revision.document_id,
            revision_id=published.revision.revision_id,
            source_sha256=published.revision.source_sha256,
            snapshot_id=published.snapshot.snapshot_id,
            decision_scope_id=semantic_scope_id,
        )
    )

    # PhysicalWallCandidateAuthority owns the canonical page decision scope
    # "wall-source:page-{page_id}". PhysicalOpeningVoidAuthority requires
    # completeness, host binding, and void selectors to share that exact scope
    # identity, so publish one source-authenticated semantic opening inventory
    # completeness record per selected page under the producer-owned wall scope.
    page_opening_universe_authorities: dict[
        str, OpeningUniverseCompletenessAuthority
    ] = {}
    page_opening_universe_results: dict[
        str, OpeningUniverseCompletenessResult
    ] = {}
    for page_id in selected_pages:
        page_scope_id = f"wall-source:page-{page_id}"
        page_authority = build_semantic_opening_inventory_completeness(
            source_visibility_producer=source_visibility_producer,
            revision_id=revision_id,
            decision_scope_id=page_scope_id,
            page_ids=(page_id,),
            _semantic_opening_producer=semantic_producer,
        )
        page_result = page_authority.resolve(
            OpeningUniverseSelector(
                document_id=published.revision.document_id,
                revision_id=published.revision.revision_id,
                source_sha256=published.revision.source_sha256,
                snapshot_id=published.snapshot.snapshot_id,
                decision_scope_id=page_scope_id,
            )
        )
        page_opening_universe_authorities[page_id] = page_authority
        page_opening_universe_results[page_id] = page_result

    mark("wall_semantic_inventory")
    binding_producer = OpeningHostBindingProducer.from_authorities(
        physical_opening_authority=physical_opening_authority,
        host_wall_universe_authority=host_universe_authority,
        supplemental_wall_candidate_authority=supplemental_wall_authority,
        **({"source_fragment_roles_shadow": True} if source_fragment_roles_shadow else {}),
        **({"flank_snap_end_tolerance_shadow": True} if flank_snap_end_tolerance_shadow else {}),
        **({"flank_source_straight_shadow": True} if flank_source_straight_shadow else {}),
        **({"reconcile_all_source_scopes_shadow": True}
           if source_visibility_producer._exact_g17_nomination_shadow else {}),
    )


    opening_traces: list[LiveOpeningHostTrace] = []
    binding_selectors: dict[str, OpeningHostBindingSelector] = {}
    opening_observation_selectors: dict[str, ObservationSelector] = {}
    record = semantic_result.record
    representative_ids = (
        tuple(record.representative_observation_ids)
        if record is not None
        else ()
    )
    for observation_id in representative_ids:
        obs_selector = ObservationSelector(
            document_id=published.revision.document_id,
            revision_id=published.revision.revision_id,
            source_sha256=published.revision.source_sha256,
            snapshot_id=published.snapshot.snapshot_id,
            observation_id=observation_id,
        )
        existence = physical_opening_authority.prove_existence(obs_selector)
        opening_record = existence.existence_record
        if opening_record is None:
            opening_traces.append(
                LiveOpeningHostTrace(
                    opening_identity_id=None,
                    representative_observation_id=observation_id,
                    page_id=None,
                    status=existence.status,
                    reason_codes=tuple(existence.reason_codes),
                    record_id=None,
                    host_wall_id=None,
                    member_wall_candidate_ids=(),
                )
            )
            continue

        page_id = str(opening_record.page_id)
        if page_id not in selected_pages:
            opening_traces.append(
                LiveOpeningHostTrace(
                    opening_identity_id=opening_record.record_id,
                    representative_observation_id=observation_id,
                    page_id=page_id,
                    status=EvidenceResolutionStatus.CONFLICT,
                    reason_codes=("opening_outside_selected_source_scope",),
                    record_id=None,
                    host_wall_id=None,
                    member_wall_candidate_ids=(),
                )
            )
            continue

        universe_selector = OpeningHostWallUniverseSelector(
            document_id=opening_record.document_id,
            revision_id=opening_record.revision_id,
            source_sha256=opening_record.source_sha256,
            snapshot_id=opening_record.snapshot_id,
            page_id=page_id,
            decision_scope_id=f"wall-source:page-{page_id}",
        )
        result: OpeningHostBindingResult = binding_producer.publish(
            opening_left_selector=obs_selector,
            opening_right_selector=obs_selector,
            host_universe_selector=universe_selector,
        )
        bound_record = result.record
        opening_traces.append(
            LiveOpeningHostTrace(
                opening_identity_id=opening_record.record_id,
                representative_observation_id=observation_id,
                page_id=page_id,
                status=result.status,
                reason_codes=tuple(result.reason_codes),
                record_id=bound_record.record_id if bound_record is not None else None,
                host_wall_id=bound_record.host_wall_id if bound_record is not None else None,
                member_wall_candidate_ids=(
                    tuple(bound_record.member_wall_candidate_ids)
                    if bound_record is not None
                    else ()
                ),
            )
        )
        opening_observation_selectors[opening_record.record_id] = obs_selector
        binding_selectors[opening_record.record_id] = OpeningHostBindingSelector(
            document_id=opening_record.document_id,
            revision_id=opening_record.revision_id,
            source_sha256=opening_record.source_sha256,
            snapshot_id=opening_record.snapshot_id,
            page_id=page_id,
            decision_scope_id=universe_selector.decision_scope_id,
            opening_identity_id=opening_record.record_id,
        )

    binding_producer.drop_borrowed_mixed_scope_hosts()
    if require_plan_view_host_ownership_shadow:
        # Opt-in demotion only (#4764 geometry task C02): a host no floor-plan view owns is withheld, never re-bound.
        from pb_opening_host_plan_view_shadow import published_hosts_without_plan_view_owner

        binding_producer.withhold_published_hosts(published_hosts_without_plan_view_owner(
            source_producer=source_visibility_producer,
            revision_id=revision_id,
            binding_results=binding_producer.published_results(),
            opening_authority=physical_opening_authority,
            opening_selectors=opening_observation_selectors,
            wall_authorities=(wall_authority, supplemental_wall_authority),
        ))
    by_opening = {
        key[-1]: result
        for key, result in binding_producer.published_results().items()
    }
    refreshed_traces: list[LiveOpeningHostTrace] = []
    for trace in opening_traces:
        result = (
            by_opening.get(trace.opening_identity_id)
            if trace.opening_identity_id is not None else None
        )
        if result is None:
            refreshed_traces.append(trace)
            continue
        record = result.record
        refreshed_traces.append(replace(
            trace,
            status=result.status,
            reason_codes=tuple(result.reason_codes),
            record_id=None if record is None else record.record_id,
            host_wall_id=None if record is None else record.host_wall_id,
            member_wall_candidate_ids=(
                () if record is None else tuple(record.member_wall_candidate_ids)
            ),
        ))
    opening_traces = refreshed_traces

    mark("wall_host_binding")
    binding_authority = binding_producer.authority()
    frame_producer = OpeningHostFrameProducer.from_authorities(
        physical_opening_authority=physical_opening_authority,
        host_binding_authority=binding_authority,
        physical_wall_candidate_authority=wall_authority,
        **({"supplemental_wall_candidate_authority": supplemental_wall_authority}
           if include_unmeasured_ink_closed_flanks_shadow else {}),
        **({"source_fragment_roles_shadow": True, "raster_split_frame_shadow": True} if source_fragment_roles_shadow else {}),
        **({"flank_snap_end_tolerance_shadow": True} if flank_snap_end_tolerance_shadow else {}),
        **({"flank_source_straight_shadow": True} if flank_source_straight_shadow else {}),
    )
    host_frame_traces: list[LiveOpeningHostFrameTrace] = []
    host_frame_selectors: dict[str, OpeningHostFrameSelector] = {}
    for opening_identity_id, binding_selector in binding_selectors.items():
        observation_selector = opening_observation_selectors[opening_identity_id]
        frame_result = frame_producer.publish(
            opening_selector=observation_selector,
            host_binding_selector=binding_selector,
        )
        evidence = frame_result.evidence
        frame_selector = OpeningHostFrameSelector(
            document_id=binding_selector.document_id,
            revision_id=binding_selector.revision_id,
            source_sha256=binding_selector.source_sha256,
            snapshot_id=binding_selector.snapshot_id,
            page_id=binding_selector.page_id,
            decision_scope_id=binding_selector.decision_scope_id,
            opening_identity_id=binding_selector.opening_identity_id,
        )
        host_frame_selectors[opening_identity_id] = frame_selector
        host_frame_traces.append(
            LiveOpeningHostFrameTrace(
                opening_identity_id=opening_identity_id,
                status=frame_result.status,
                reason_codes=tuple(frame_result.reason_codes),
                record_id=evidence.record_id if evidence is not None else None,
                host_wall_id=evidence.host_wall_id if evidence is not None else None,
                whole_wall_candidate_ids=(
                    tuple(evidence.whole_wall_candidate_ids)
                    if evidence is not None
                    else ()
                ),
                whole_wall_frame_id=(
                    evidence.whole_wall_frame_id if evidence is not None else None
                ),
            )
        )
    mark("wall_host_frames")
    host_frame_authority = frame_producer.authority()
    has_wall_failure = any(
        trace.status is not EvidenceResolutionStatus.CORROBORATED
        or not trace.scope_complete
        or not trace.wall_candidate_ids
        for trace in wall_traces
    )
    has_binding_failure = any(
        trace.status is not EvidenceResolutionStatus.CORROBORATED
        or trace.record_id is None
        for trace in opening_traces
    )
    has_frame_failure = any(
        trace.status is not EvidenceResolutionStatus.CORROBORATED
        or trace.record_id is None
        for trace in host_frame_traces
    )
    semantic_unavailable = semantic_result.record is None
    opening_universe_unavailable = any(
        result.status is not EvidenceResolutionStatus.CORROBORATED
        or result.record is None
        or not bool(result.decision_scope_complete)
        for result in page_opening_universe_results.values()
    )
    if semantic_unavailable:
        status = EvidenceResolutionStatus.ABSTAINED
        reasons = (
            LIVE_WALL_OPENING_COMPOSITION_UNAVAILABLE,
            *tuple(semantic_result.reason_codes),
        )
    elif (
        opening_universe_unavailable
        or has_wall_failure
        or has_binding_failure
        or has_frame_failure
    ):
        status = (
            EvidenceResolutionStatus.CONFLICT
            if (
                semantic_result.status is EvidenceResolutionStatus.CONFLICT
                or any(
                    result.status is EvidenceResolutionStatus.CONFLICT
                    for result in page_opening_universe_results.values()
                )
                or any(t.status is EvidenceResolutionStatus.CONFLICT for t in opening_traces)
                or any(t.status is EvidenceResolutionStatus.CONFLICT for t in wall_traces)
            )
            else EvidenceResolutionStatus.ABSTAINED
        )
        reasons = (
            LIVE_WALL_OPENING_COMPOSITION_PARTIAL,
            *tuple(semantic_result.reason_codes),
            *(
                reason
                for result in page_opening_universe_results.values()
                for reason in result.reason_codes
            ),
            *(reason for trace in wall_traces for reason in trace.reason_codes),
            *(reason for trace in opening_traces for reason in trace.reason_codes),
            *(reason for trace in host_frame_traces for reason in trace.reason_codes),
        )
    else:
        status = EvidenceResolutionStatus.CORROBORATED
        reasons = (
            LIVE_WALL_OPENING_COMPOSITION_RESOLVED,
            *tuple(semantic_result.reason_codes),
        )

    return LiveWallOpeningAuthorityComposition(
        revision_id=revision_id,
        page_ids=selected_pages,
        status=status,
        reason_codes=tuple(dict.fromkeys(reasons)),
        semantic_enumeration_result=semantic_result,
        opening_universe_result=opening_universe_result,
        opening_universe_results=MappingProxyType(
            dict(page_opening_universe_results)
        ),
        wall_scopes=tuple(wall_traces),
        opening_bindings=tuple(opening_traces),
        host_frames=tuple(host_frame_traces),
        physical_wall_candidate_authority=wall_authority,
        physical_opening_authority=physical_opening_authority,
        semantic_opening_enumeration_authority=semantic_producer.authority(),
        opening_universe_completeness_authority=opening_universe_authority,
        opening_universe_completeness_authorities=MappingProxyType(
            dict(page_opening_universe_authorities)
        ),
        opening_host_binding_authority=binding_authority,
        opening_host_frame_authority=host_frame_authority,
        supplemental_physical_wall_candidate_authority=supplemental_wall_authority,
        binding_selectors=MappingProxyType(dict(binding_selectors)),
        host_frame_selectors=MappingProxyType(dict(host_frame_selectors)),
        evidence_page_ids=evidence_pages,
    )


__all__ = [
    "LIVE_WALL_OPENING_COMPOSITION_PARTIAL",
    "LIVE_WALL_OPENING_COMPOSITION_RESOLVED",
    "LIVE_WALL_OPENING_COMPOSITION_SCHEMA_VERSION",
    "LIVE_WALL_OPENING_COMPOSITION_UNAVAILABLE",
    "LiveOpeningHostFrameTrace",
    "LiveOpeningHostTrace",
    "LiveWallOpeningAuthorityComposition",
    "LiveWallScopeTrace",
    "compose_live_wall_opening_authority",
]
