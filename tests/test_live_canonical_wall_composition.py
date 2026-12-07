from __future__ import annotations

import fitz

from pb_live_canonical_wall_composition import (
    LIVE_CANONICAL_WALL_BOUNDARY_CLEAN_PARTIAL,
    LIVE_CANONICAL_WALL_IDENTITY_CANDIDATE,
    LIVE_CANONICAL_WALL_PARTIAL,
    compose_live_canonical_walls,
)
from pb_live_wall_opening_authority_composition import (
    compose_live_wall_opening_authority,
)
from pb_migration_contracts import EvidenceResolutionStatus
from pb_physical_wall_candidate_authority import (
    BOUNDARY_EVALUATION_EVALUATED,
    PhysicalWallCandidateSelector,
)
from pb_source_visibility_authority import SourceVisibilityProducer
from tests.test_live_canonical_room_composition import _source


def test_ambiguous_equivalence_preserves_candidate_wall_objects() -> None:
    source, wall_opening = _source(page_partitions=(True,))

    result = compose_live_canonical_walls(
        source_visibility_producer=source,
        wall_opening_composition=wall_opening,
    )

    assert result.status is EvidenceResolutionStatus.CANDIDATE
    assert result.reason_codes[0] == LIVE_CANONICAL_WALL_PARTIAL
    assert LIVE_CANONICAL_WALL_IDENTITY_CANDIDATE in result.reason_codes
    assert result.source_pages == (1,)
    assert len(result.walls) == 5
    assert len(result.unresolved_wall_candidate_ids) == 5
    assert len(result.candidate_to_canonical_wall_id) == 5

    for wall in result.walls:
        assert wall.physical_wall_id is None
        assert wall.physical_identity_resolved is False
        assert wall.identity_status == "candidate_physical_equivalence_unresolved"
        assert wall.geometry_complete is True
        assert wall.metric_geometry_complete is False
        assert wall.quantity_complete is False
        assert len(wall.member_wall_candidate_ids) == 1
        assert len(wall.plan_members) == 1
        member_id = wall.member_wall_candidate_ids[0]
        assert result.candidate_to_canonical_wall_id[member_id] == wall.canonical_wall_id
        assert wall.plan_members[0].centerline_pts


def test_candidate_wall_payload_exposes_resolution_state() -> None:
    source, wall_opening = _source(page_partitions=(True,))
    result = compose_live_canonical_walls(
        source_visibility_producer=source,
        wall_opening_composition=wall_opening,
    )

    payload = result.walls[0].to_dict()

    assert payload["identity_status"] == "candidate_physical_equivalence_unresolved"
    assert payload["physical_identity_resolved"] is False
    assert payload["geometry_complete"] is True
    assert payload["metric_geometry_complete"] is False
    assert payload["quantity_complete"] is False
    assert payload["plan_members"]

def _boundary_incomplete_source():
    doc = fitz.open()
    try:
        page = doc.new_page(width=520.0, height=400.0)

        # Positive floor-plan framing matches the already-frozen boundary
        # evaluation fixture. The frame is ownership evidence, not a wall.
        page.draw_rect(
            fitz.Rect(40.0, 30.0, 420.0, 330.0),
            color=(0, 0, 0),
            width=1.0,
        )
        page.insert_text(
            (80.0, 310.0),
            "GROUND FLOOR PLAN",
            fontsize=11.0,
        )

        # Two closed physical rooms wholly inside the framed plan.
        for first, second in (
            ((90.0, 80.0), (330.0, 80.0)),
            ((330.0, 80.0), (330.0, 230.0)),
            ((330.0, 230.0), (90.0, 230.0)),
            ((90.0, 230.0), (90.0, 80.0)),
            ((210.0, 80.0), (210.0, 230.0)),
        ):
            page.draw_line(
                fitz.Point(*first),
                fitz.Point(*second),
                color=(0, 0, 0),
                width=1.0,
            )

        # Reference-region line outside the authenticated plan frame. Its
        # free ends make the page-wide wall scope incomplete, while the plan
        # walls remain independently boundary-clean. This is the same generic
        # condition pinned by the merged #1300 boundary-evaluation tests.
        page.draw_line(
            fitz.Point(440.0, 60.0),
            fitz.Point(480.0, 60.0),
            color=(0, 0, 0),
            width=1.0,
        )
        payload = doc.tobytes()
    finally:
        doc.close()

    source = SourceVisibilityProducer(
        producer_method="boundary-clean-canonical-wall-test",
        producer_version="1.0",
    )
    published = source.ingest_native_pdf_bytes(
        document_id="boundary-clean-canonical-wall-doc",
        source_bytes=payload,
        source_locator="memory://boundary-clean-canonical-wall.pdf",
    )
    wall_opening = compose_live_wall_opening_authority(
        source_visibility_producer=source,
        revision_id=published.revision.revision_id,
        page_ids=("1",),
    )
    current = source.published_snapshot_for_revision(
        published.revision.revision_id
    )
    assert current is not None
    scope = wall_opening.physical_wall_candidate_authority.resolve_scope(
        PhysicalWallCandidateSelector(
            document_id=current.revision.document_id,
            revision_id=current.revision.revision_id,
            source_sha256=current.revision.source_sha256,
            snapshot_id=current.snapshot.snapshot_id,
            page_id="1",
            decision_scope_id="wall-source:page-1",
        )
    )
    return source, wall_opening, scope


def test_incomplete_scope_preserves_only_boundary_clean_candidate_walls() -> None:
    source, wall_opening, scope = _boundary_incomplete_source()

    assert scope.status is EvidenceResolutionStatus.CORROBORATED
    assert scope.scope_complete is False
    assert scope.records
    evaluation = scope.boundary_evaluation
    assert evaluation is not None
    assert evaluation.status == BOUNDARY_EVALUATION_EVALUATED

    evaluated = set(evaluation.evaluated_wall_candidate_ids)
    tainted = set(evaluation.boundary_tainted_wall_candidate_ids)
    clean = evaluated - tainted
    assert clean
    assert tainted

    result = compose_live_canonical_walls(
        source_visibility_producer=source,
        wall_opening_composition=wall_opening,
    )

    assert result.status is EvidenceResolutionStatus.CANDIDATE
    assert LIVE_CANONICAL_WALL_BOUNDARY_CLEAN_PARTIAL in result.reason_codes
    assert result.source_pages == (1,)

    emitted_member_ids = {
        member_id
        for wall in result.walls
        for member_id in wall.member_wall_candidate_ids
    }
    assert emitted_member_ids == clean
    assert emitted_member_ids.isdisjoint(tainted)
    assert set(result.candidate_to_canonical_wall_id) == clean

    # Candidate preservation is not a physical-identity or completeness
    # promotion. Every member of the incomplete scope remains unresolved.
    assert set(result.unresolved_wall_candidate_ids) == {
        record.wall_candidate_id for record in scope.records
    }
    assert all(wall.physical_identity_resolved is False for wall in result.walls)
    assert all(wall.physical_wall_id is None for wall in result.walls)
    assert all(
        wall.identity_status == "candidate_boundary_clean_scope_incomplete"
        for wall in result.walls
    )



def _opening_frame_map_fixture(**override):
    from dataclasses import replace
    from types import SimpleNamespace
    from pb_opening_host_frame_authority import OpeningHostFrameEvidence, OpeningHostFrameSelector
    selector = OpeningHostFrameSelector(
        document_id='doc', revision_id='revision', source_sha256='a'*64,
        snapshot_id='snapshot', page_id='1', decision_scope_id='wall-source:page-1',
        opening_identity_id='opening-1',
    )
    first = OpeningHostFrameEvidence(
        selector=selector, record_id='frame-receipt-1', opening_identity_id='opening-1',
        host_binding_record_id='binding-1', host_wall_id='binding-host-1',
        whole_wall_frame_id='frame-1', whole_wall_candidate_ids=('member-1',),
        source_observation_ids=('obs-1',), origin_pt=(10., 20.), axis_unit=(1.,0.),
        normal_unit=(0.,1.), u0_pt=15., u1_pt=35., wall_thickness_pt=3.,
        whole_wall_length_pt=100.,
    )
    second_selector=replace(selector, opening_identity_id='opening-2')
    second=replace(first, selector=second_selector, record_id='frame-receipt-2',
                   opening_identity_id='opening-2', host_binding_record_id='binding-2',
                   host_wall_id='binding-host-2', whole_wall_frame_id='frame-2',
                   source_observation_ids=('obs-2',), u0_pt=55., u1_pt=80., **override)
    def composition(records):
        by_selector={record.selector:record for record in records}
        return SimpleNamespace(
            host_frame_selectors={record.opening_identity_id:record.selector for record in records},
            opening_host_frame_authority=SimpleNamespace(resolve=lambda selector:SimpleNamespace(
                status=EvidenceResolutionStatus.CORROBORATED, evidence=by_selector[selector])),
        )
    return first,second,composition


def test_distinct_opening_receipts_with_exact_same_host_form_one_wall():
    from pb_live_canonical_wall_composition import _host_frame_maps
    first,second,composition=_opening_frame_map_fixture()
    forward=_host_frame_maps(composition((first,second)))
    reverse=_host_frame_maps(composition((second,first)))
    assert forward==reverse
    members,by_frame,openings,receipts,conflicted,shared=forward
    assert not conflicted and len(shared)==1
    owner=members['member-1']
    assert owner in shared and by_frame[owner]=={'member-1'}
    assert openings[owner]=={'opening-1','opening-2'}
    assert receipts[owner]=={'frame-receipt-1','frame-receipt-2'}
    single=_host_frame_maps(composition((first,)))
    assert single[0]=={'member-1':'frame-1'} and not single[-1]


def test_same_member_different_geometry_or_incomplete_frame_stays_contested():
    from pb_live_canonical_wall_composition import _host_frame_maps
    for override in ({'origin_pt':(10.,20.000001)}, {'wall_thickness_pt':4.},
                     {'whole_wall_length_pt':101.}, {'whole_wall_length_pt':None},
                     {'whole_wall_candidate_ids':('member-1','member-2')},
                     {'coordinate_unit':'mm'}, {'axis_unit':(-1.,0.)},
                     {'normal_unit':(0.,-1.)}, {'origin_pt':(float('nan'),20.)}):
        first,second,composition=_opening_frame_map_fixture(**override)
        result=_host_frame_maps(composition((first,second)))
        assert 'member-1' in result[-2] and not result[-1]


def test_exact_frame_geometry_does_not_cross_snapshot_lineage():
    from dataclasses import replace
    from pb_live_canonical_wall_composition import _host_frame_maps
    first,second,composition=_opening_frame_map_fixture()
    second=replace(second,selector=replace(second.selector,snapshot_id='different-snapshot'))
    result=_host_frame_maps(composition((first,second)))
    assert 'member-1' in result[-2] and not result[-1]


def test_boundary_clean_recovery_requires_independent_representative_and_exclusive_source():
    from dataclasses import replace
    from pb_live_canonical_wall_composition import _recover_boundary_clean_representatives
    _, _, scope = _boundary_incomplete_source()
    representative, = scope.equivalence.representative_wall_ids
    # Exercise the local recovery predicate independently of the boundary
    # evaluator. The real fixture's representative is boundary-tainted;
    # the unchanged live test above verifies that it is not promoted.
    clean = {representative}
    assert _recover_boundary_clean_representatives(scope, clean, set(), {}) == (representative,)
    assert not _recover_boundary_clean_representatives(scope, set(), set(), {})
    assert not _recover_boundary_clean_representatives(scope, clean, {representative}, {})
    assert not _recover_boundary_clean_representatives(scope, clean, set(), {representative:"frame"})
    for change in (
        {"ambiguous_wall_ids":(representative,)},
        {"abstained_wall_ids":(representative,)},
        {"equivalence_groups":((representative,"other"),)},
        {"scope_viewport_id":"foreign"},
    ):
        modified = replace(scope, equivalence=replace(scope.equivalence, **change))
        assert not _recover_boundary_clean_representatives(modified, clean, set(), {})
    record = next(r for r in scope.records if r.wall_candidate_id == representative)
    competitor = next(r for r in scope.records if r.wall_candidate_id != representative)
    competing = replace(competitor, physical_identity=replace(
        competitor.physical_identity, source_primitive_ids=record.physical_identity.source_primitive_ids))
    modified = replace(scope, records=tuple(competing if r is competitor else r for r in scope.records))
    assert not _recover_boundary_clean_representatives(modified, clean, set(), {})
