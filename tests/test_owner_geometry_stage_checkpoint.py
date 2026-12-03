from dataclasses import asdict
from hashlib import sha256
import os
from types import SimpleNamespace

import fitz
import pytest

from pb_owner_native_page_checkpoint import cached_geometry_stage, native_page_checkpoint_scope
from pb_external_footprint_first_trace import trace_external_footprint_first
from pb_wall_room_topology_stage_a import build_wall_graph_for_viewport
from pb_wall_room_topology_junction_classifier import deduplicate_coincident_edges
from pb_accuracy_v13_engines_v145 import extract_planar_faces
from pb_layered_wall_face_identity_shadow import apply_lined_finished_face_polygon
from pb_same_view_room_area_authority import _face_polygon_area_m2_from_figured_pair

pytestmark = pytest.mark.skipif(os.name != 'posix', reason='private POSIX cache')


def _segments():
    ring = [(0., 0.), (40., 0.), (40., 30.), (0., 30.)]
    pairs = list(zip(ring, ring[1:] + ring[:1]))
    rows = [dict(id=f's{i}', kind='line', x1=a[0], y1=a[1], x2=b[0], y2=b[1], width=1.,
                 stroke=(0, 0, 0), fill=None, layer='', dashes='') for i, (a, b) in enumerate(pairs)]
    return ring, pairs, rows


def test_geometry_kernel_checkpoints_exact_and_live_authority_stays_out(tmp_path, monkeypatch):
    ring, pairs, rows = _segments()
    h = SimpleNamespace(endpoints_pt=((0, 0), (40, 0)), value_mm=4000)
    v = SimpleNamespace(endpoints_pt=((0, 0), (0, 30)), value_mm=3000)
    cache = tmp_path / 'cache'
    with native_page_checkpoint_scope(cache, '1' * 40):
        graph = build_wall_graph_for_viewport(rows)
        dedup = deduplicate_coincident_edges(graph)
        faces = extract_planar_faces(pairs, min_area=1e-6)
        finished = apply_lined_finished_face_polygon(ring, [(0, 10.)], 100.)
        area = _face_polygon_area_m2_from_figured_pair(ring, h, v)
        assert len(list(cache.glob('*.stage'))) == 5
        assert area == 12.0
        import pb_wall_room_topology_stage_a as walls
        import pb_accuracy_v13_engines_v145 as rooms
        import pb_same_view_room_area_authority as quantity
        def unavailable(*a, **k):
            pytest.fail('completed kernel should be recovered')
        monkeypatch.setattr(walls, 'filter_structural_segments', unavailable)
        monkeypatch.setattr(rooms, 'split_segments_at_intersections', unavailable)
        monkeypatch.setattr(quantity, '_polygon_area', unavailable)
        assert build_wall_graph_for_viewport(rows) == graph
        assert deduplicate_coincident_edges(graph) == dedup
        assert extract_planar_faces(pairs, min_area=1e-6) == faces
        assert apply_lined_finished_face_polygon(ring, [(0, 10.)], 100.) == finished
        assert _face_polygon_area_m2_from_figured_pair(ring, h, v) == area
        assert all(type(k) is int for k in graph['adjacency'])
        token = object()
        assert cached_geometry_stage('wall-graph', ('unsupported', token), lambda: token) is token
        assert len(list(cache.glob('*.stage'))) == 5


def test_footprint_checkpoint_persists_non_authoritative_candidate(tmp_path):
    with fitz.open() as doc:
        page = doc.new_page(width=500, height=500)
        page.draw_rect(fitz.Rect(100, 100, 350, 300), color=(0, 0, 0), width=8)
        payload = doc.tobytes()
    digest = sha256(payload).hexdigest()
    def compute():
        return asdict(trace_external_footprint_first(payload, source_sha256=digest, page_indices=(0,))[0])
    with native_page_checkpoint_scope(tmp_path / 'cache', '1' * 40):
        result = cached_geometry_stage('footprint', (digest, 0, False), compute)
        assert result['measurement_authorized'] is False
        assert result['commercial_publishable'] is False
        assert cached_geometry_stage('footprint', (digest, 0, False), lambda: pytest.fail('retrace')) == result


def test_changed_inputs_app_and_tamper_force_kernel_recomputation(tmp_path):
    cache = tmp_path / 'cache'
    calls = []
    def compute():
        calls.append(1)
        return {1: (2, 3), 'value': [4, 5]}
    with native_page_checkpoint_scope(cache, '1' * 40):
        original = cached_geometry_stage('wall-graph', ([1, 2],), compute)
        assert cached_geometry_stage('wall-graph', ([1, 2],), compute) == original
        assert len(calls) == 1
        cached_geometry_stage('wall-graph', ([2, 1],), compute)
        assert len(calls) == 2
        for file in cache.glob('*.stage'):
            file.write_bytes(b'bad')
        assert cached_geometry_stage('wall-graph', ([1, 2],), compute) == original
        assert len(calls) == 3
    with native_page_checkpoint_scope(cache, '2' * 40):
        cached_geometry_stage('wall-graph', ([1, 2],), compute)
    assert len(calls) == 4
