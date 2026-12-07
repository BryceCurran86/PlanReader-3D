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
