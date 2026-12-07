"""Independent commercial recovery regressions; no source authority promotion."""
from dataclasses import replace
from types import SimpleNamespace

import pytest

from pb_customer_output_verification import CustomerOutputVerificationError
from tools.audit_owner_retention_receipts import compare_verified_customer_retention
from tests.test_customer_output_verification import sealed_and_rows
from tests.test_source_open_passage_connection_shadow import _make_selector, _make_adjoining_walls
from pb_source_open_passage_connection_shadow import evaluate_source_open_passage_connection_shadow, group_open_passage_sections
from tests.test_viewport_wall_identity_links_v1 import _record, _links
from test_w4_room_face_edge_receipts import _h, CCW
from pb_w4_room_face_edge_receipts import w4_boundary_wall_edges, STATUS_REFUSED
from pb_layered_wall_doorway_room_ring_shadow import _source_wall_ink_candidate_drawings, structural_native_primitive_count


@pytest.mark.parametrize('mutation', ['missing', 'duplicate'])
def test_h06_customer_bijection_rejects_damaged_candidate(mutation):
    sealed, rows = sealed_and_rows()
    candidate = rows[:-1] if mutation == 'missing' else [*rows, rows[0]]
    with pytest.raises(CustomerOutputVerificationError):
        compare_verified_customer_retention(sealed, rows, sealed, candidate)


def test_h07_unwitnessed_passage_does_not_group_sections():
    selector = _make_selector()
    p, c, passage = _make_adjoining_walls()
    result = evaluate_source_open_passage_connection_shadow(selector, passage_endpoints=passage,
        primary_wall_edges=p, connected_wall_edges=c, primary_finish_code='F1',
        connected_finish_code='F1', existing_wall_candidates=(SimpleNamespace(endpoints_pt=passage),))
    groups = group_open_passage_sections((selector.primary_room_id, selector.connected_room_id), (result,),
        source_sha256=selector.source_sha256, document_id=selector.document_id,
        revision_id=selector.revision_id, snapshot_id=selector.snapshot_id, page_id=selector.page_id)
    assert not result.open_topology_verified
    assert len(groups) == 2
    assert all(not group['commercial_publishable'] for group in groups)


def test_h08_duplicate_candidate_cannot_steal_wall_identity():
    assert _links([_record('p'), _record('p', lines=('other',))], [_record('v')]) == {}
    assert _links([_record('p')], [_record('v')], view={'snapshot_id': 'different'}) == {}


def test_h09_missing_owner_refuses_entire_receipt_batch():
    handoff = _h(CCW)
    segments = list(handoff.segments)
    segments[0] = replace(segments[0], wall_id=None)
    result = w4_boundary_wall_edges(replace(handoff, segments=tuple(segments)))
    assert result.status == STATUS_REFUSED
    assert not result.boundary_wall_edges
    assert not result.measurement_authorized


def test_h10_equipment_exclusion_preserves_wall_path_indices():
    wall = {'layer': 'A-WALL', 'fill': (0, 0, 0), 'color': None, 'items': (('re', None),)}
    equipment = {**wall, 'layer': 'A-EQUIPMENT'}
    rows = (wall, equipment, wall)
    selected, count, _ = _source_wall_ink_candidate_drawings(rows)
    assert len(selected) == 3 and selected[0] is wall and selected[2] is wall
    assert not selected[1]['items'] and equipment['items']
    assert count == structural_native_primitive_count(selected) == 2

@pytest.mark.parametrize('tolerance', [float('nan'), float('inf'), -1, 0, True])
def test_h07_invalid_tolerance_never_certifies_passage(tolerance):
    from pb_source_open_passage_connection_shadow import INVALID_PASSAGE_GEOMETRY
    p, c, passage = _make_adjoining_walls()
    result = evaluate_source_open_passage_connection_shadow(_make_selector(), passage_endpoints=passage,
        primary_wall_edges=p, connected_wall_edges=c, primary_finish_code='F1',
        connected_finish_code='F1', snap_tolerance_pt=tolerance)
    assert not result.open_topology_verified
    assert INVALID_PASSAGE_GEOMETRY in result.reason_codes


def test_h07_structural_boundary_crossing_is_not_open():
    from pb_source_open_passage_connection_shadow import SourcePassageWallEdge, OPEN_PASSAGE_OBSTRUCTED_BY_WALL
    p, c, passage = _make_adjoining_walls()
    result = evaluate_source_open_passage_connection_shadow(_make_selector(), passage_endpoints=passage,
        primary_wall_edges=(*p, SourcePassageWallEdge('crossing', (80., 80.), (120., 80.))),
        connected_wall_edges=c, primary_finish_code='F1', connected_finish_code='F1')
    assert not result.open_topology_verified
    assert OPEN_PASSAGE_OBSTRUCTED_BY_WALL in result.reason_codes

@pytest.mark.parametrize('mutation', ['family', 'surface', 'duplicate'])
def test_h06_section_customer_batch_refuses_foreign_or_repeated_identity(monkeypatch, mutation):
    import pb_live_section_customer_output as module
    from pb_source_closed_run_export import SourceClosedRunConflictError
    from test_live_section_customer_output import setup
    claim = setup(monkeypatch)
    original = module.seal_live_floor_sections
    def exporter(**kw):
        quantities, traces, sealed, remainder = original(**kw)
        q = quantities[0]
        if mutation == 'family':
            quantities = (replace(q, family='ceiling_lining'),)
        elif mutation == 'surface':
            quantities = (replace(q, metadata={**q.metadata, 'section_surface_id': 'foreign'}),)
        else:
            quantities = (q, q)
        return quantities, traces, sealed, remainder
    monkeypatch.setattr(module, 'seal_live_floor_sections', exporter)
    with pytest.raises(SourceClosedRunConflictError, match='competing section'):
        module.project_live_section_customer_output(claim=claim, workspace_id=1, project_id='test')


def test_h08_h09_live_identity_link_uses_actual_decision_scope_and_owner_map(monkeypatch):
    from tests.test_viewport_wall_identity_links_v1 import fallback, _compose
    import pb_w4_room_face_owner_map as owner
    original = owner.w4_scope_owner_map
    seen = []
    def observed(scope):
        result = original(scope)
        seen.append((scope, result))
        return result
    monkeypatch.setattr(owner, 'w4_scope_owner_map', observed)
    result = _compose(fallback.__wrapped__(), viewport_wall_identity_links=True)
    assert result.viewport_wall_identity_links
    assert len(seen) >= 2
    assert any(scope.viewport_id and scope.viewport_id != scope.decision_scope_id
               and receipt.wall_owner_of for scope, receipt in seen)
    assert all(not receipt.measurement_authorized for _, receipt in seen)


def test_h10_equipment_not_forwarded_as_door_evidence(monkeypatch):
    import fitz
    import pb_source_fabricated_wall_box_closure_runtime as module
    wall = {'layer': 'a-wall', 'color': (0, 0, 0), 'items': (('l', fitz.Point(0, 0), fitz.Point(100, 0)),)}
    equipment = {**wall, 'layer': 'A-EQUIPMENT'}
    captured = []
    def capture(drawings, segments):
        captured.extend(segments)
        assert len(drawings) == 2 and not drawings[0]['items']
        return SimpleNamespace(closures=())
    monkeypatch.setattr(module, 'door_swing_closures', capture)
    module.run_fabricated_wall_box_closure_from_footprint_trace(
        footprint_polygon_pdf_pts=((0,0),(100,0),(100,100),(0,100)), drawings=(equipment,wall))
    assert [s['id'] for s in captured] == ['path:1:0']
    assert equipment['items']


def test_h09_actual_room_face_issuer_consumes_w4_receipt(tmp_path, monkeypatch):
    import pb_w4_room_face_owner_map as owner
    from tests.test_source_room_face_authority_v1 import _write_plan, _scope
    path = tmp_path / 'partition.pdf'
    _write_plan(path, with_partition=True)
    original = owner.issue_exact_w4_face_edges
    receipts = []
    indexes = []
    def observe(**kwargs):
        from dataclasses import replace
        mapping = kwargs['owner_map']
        assert mapping._source_scope is kwargs['scope']
        indexes.append(mapping._records_by_wall)
        result = original(**kwargs)
        legacy = original(**{**kwargs, 'owner_map': replace(mapping, _source_scope=None, _records_by_wall=None)})
        assert result == legacy
        if result is not None:
            receipts.append(result)
        return result
    monkeypatch.setattr(owner, 'issue_exact_w4_face_edges', observe)
    result = _scope(path)
    assert len(result.records) == len(receipts) == 2
    assert len(indexes) == 2 and indexes[0] is indexes[1] and indexes[0] is not None
    by_face = {r.region_id:r for r in receipts}
    for face in result.records:
        receipt = by_face[face.face_id]
        assert face.bounding_wall_ids == receipt.bounding_wall_ids
        assert face.boundary_wall_edges == tuple((wall,tuple(sorted(edge))) for wall,edge in receipt.boundary_wall_edges)
        assert not receipt.measurement_authorized


def test_transition_requires_both_endpoints_within_tolerance():
    from tests.test_source_open_passage_connection_shadow import _make_selector, _make_adjoining_walls
    from pb_source_open_passage_connection_shadow import evaluate_source_open_passage_connection_shadow, UNPARTITIONED_FINISH_CONFLICT
    p,c,span = _make_adjoining_walls()
    result = evaluate_source_open_passage_connection_shadow(_make_selector(), passage_endpoints=span,
        primary_wall_edges=p, connected_wall_edges=c, transition_mark_geometry=((100,50),(100,113)),
        snap_tolerance_pt=2, primary_finish_code='A', connected_finish_code='B')
    assert UNPARTITIONED_FINISH_CONFLICT in result.reason_codes
