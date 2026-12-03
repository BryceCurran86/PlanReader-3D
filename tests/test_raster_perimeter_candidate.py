import numpy as np
import cv2
from pb_raster_perimeter_candidate import trace_closed_inside_face_pixels


def _plan():
    image = np.full((240, 320, 3), 255, dtype=np.uint8)
    cv2.rectangle(image, (30, 30), (285, 205), (0, 0, 0), 6)
    return image


def test_source_closed_ring_excludes_outdoor_space():
    image = _plan()
    cv2.line(image, (150, 30), (150, 205), (0, 0, 0), 5)
    ring, reason = trace_closed_inside_face_pixels(image, pixels_per_pt=1.)
    assert reason == "raster_closed_inside_face_candidate_unverified"
    assert min(x for x,y in ring) > 30 and max(x for x,y in ring) < 285
    assert min(y for x,y in ring) > 30 and max(y for x,y in ring) < 205


def test_real_gap_cannot_be_filled():
    image = _plan()
    image[20:42, 120:150] = 255
    ring, reason = trace_closed_inside_face_pixels(image, pixels_per_pt=1.)
    assert not ring and reason == "raster_perimeter_no_substantial_closed_region"


def test_two_distinct_buildings_abstain():
    image = np.full((240, 320, 3), 255, dtype=np.uint8)
    cv2.rectangle(image, (20, 20), (140, 200), (0,0,0), 5)
    cv2.rectangle(image, (170, 20), (300, 200), (0,0,0), 5)
    ring, reason = trace_closed_inside_face_pixels(image, pixels_per_pt=1.)
    assert not ring and reason == "raster_perimeter_competing_closed_regions"


def test_green_ink_cannot_close_gap():
    image = _plan()
    image[20:42, 120:150] = (0, 100, 0)
    assert not trace_closed_inside_face_pixels(image, pixels_per_pt=1.)[0]


def test_boundary_receipts_account_for_every_contour_step_without_claiming_wall_identity():
    image = _plan()
    evidence = {}
    ring, _ = trace_closed_inside_face_pixels(image, pixels_per_pt=1., boundary_evidence=evidence)
    assert evidence['contour_edge_count'] == len(ring)
    assert evidence['lattice_step_count'] == evidence['source_paint_outside_witnessed_steps'] + evidence['unresolved_steps']
    assert evidence['source_paint_outside_witnessed_steps'] > 0
    assert evidence['physical_exterior_authenticated'] is False
    assert evidence['opening_identity_authenticated'] is False
    assert evidence['commercial_publishable'] is False
    for edge in evidence['edges']:
        assert sum(s['steps'] for s in edge['spans']) == edge['steps']
        assert sum(s['steps'] for s in edge['spans'] if s['status'] == 'SOURCE_PAINT_OUTSIDE_WITNESSED') == edge['witnessed_steps']
        assert edge['spans'][0]['pixel_start'] == edge['pixel_start']
        assert edge['spans'][-1]['pixel_end'] == edge['pixel_end']
        assert all(a['pixel_end'] == b['pixel_start'] for a,b in zip(edge['spans'],edge['spans'][1:]))


def test_boundary_audit_rejects_parallel_face_without_outside_and_diagonal_corner():
    from pb_raster_perimeter_candidate import _audit_boundary_pixels
    selected=np.zeros((12,12),dtype=bool)
    selected[4:8,4:8]=True
    barrier=np.zeros_like(selected,dtype=np.uint8)
    barrier[3,4:8]=1
    outside=np.zeros_like(selected)
    outside[2,4:8]=True
    rgb=np.full((12,12,3),255,dtype=np.uint8)
    rgb[3,4:8]=0
    ring=((4,4),(7,4),(7,7),(4,7))
    evidence=_audit_boundary_pixels(ring,selected,barrier,outside,rgb,max_band=2)
    assert evidence['edges'][0]['witnessed_steps']==3
    assert all(e['witnessed_steps']==0 for e in evidence['edges'][1:])
    outside[:]=False
    evidence=_audit_boundary_pixels(ring,selected,barrier,outside,rgb,max_band=2)
    assert evidence['source_paint_outside_witnessed_steps']==0
    evidence=_audit_boundary_pixels(((4,4),(7,4),(4,7)),selected,barrier,outside,rgb,max_band=2)
    assert evidence['edges'][1]['witnessed_steps']==0


def test_failed_trace_clears_previous_receipt():
    evidence={'all_steps_paint_witnessed':True}
    ring,_=trace_closed_inside_face_pixels(np.zeros((2,2),dtype=np.uint8),pixels_per_pt=1.,boundary_evidence=evidence)
    assert not ring and not evidence
