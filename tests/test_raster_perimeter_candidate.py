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
    assert evidence['lattice_step_count'] == evidence['source_paint_outside_witnessed_steps'] + evidence['source_paint_junction_witnessed_steps'] + evidence['source_paint_partition_junction_witnessed_steps'] + evidence['source_paint_boundary_contact_steps'] + evidence['unresolved_steps']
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


def test_bounded_corner_paint_path_recovers_only_source_connected_ink():
    from pb_raster_perimeter_candidate import _audit_boundary_pixels
    selected = np.zeros((14,14), dtype=bool)
    selected[5:9,5:9] = True
    barrier = np.zeros_like(selected, dtype=np.uint8)
    barrier[4,5:9] = 1
    barrier[3,5:9] = 1
    outside = np.zeros_like(selected)
    outside[3,9] = True
    rgb = np.full((14,14,3),255,dtype=np.uint8)
    rgb[barrier != 0] = 0
    ring=((5,5),(8,5),(8,8),(5,8))
    evidence=_audit_boundary_pixels(ring,selected,barrier,outside,rgb,max_band=6)
    assert evidence['source_paint_outside_witnessed_steps']==0
    assert evidence['source_paint_junction_witnessed_steps']==3
    assert not evidence['physical_exterior_authenticated']
    for record in evidence['edges'][0]['junction_paths']:
        path=record['pixel_path']
        assert selected[path[0][1],path[0][0]]
        assert outside[path[-1][1],path[-1][0]]
        assert len(path)-2<=7
        assert all(barrier[y,x] and not selected[y,x] and not rgb[y,x].any() for x,y in path[1:-1])
        assert all(abs(a[0]-b[0])+abs(a[1]-b[1])==1 for a,b in zip(path,path[1:]))
    # A coloured or missing source pixel cannot be used even if the mask
    # claims it is barrier. Neither can a distant route beyond the cap.
    rgb[3,8]=(0,100,0)
    assert _audit_boundary_pixels(ring,selected,barrier,outside,rgb,max_band=6)['source_paint_junction_witnessed_steps']==0
    rgb[3,8]=0
    assert _audit_boundary_pixels(ring,selected,barrier,outside,rgb,max_band=1)['source_paint_junction_witnessed_steps']<3


def test_partition_junction_requires_two_identical_straight_wall_cross_sections():
    from pb_raster_perimeter_candidate import _audit_boundary_pixels
    selected=np.zeros((24,24),dtype=bool)
    selected[8:18,4:20]=True
    barrier=np.zeros_like(selected,dtype=np.uint8)
    barrier[4:8,4:20]=1
    barrier[8:15,10:13]=1
    outside=np.zeros_like(selected)
    outside[3,4:20]=True
    rgb=np.full((24,24,3),255,dtype=np.uint8)
    rgb[barrier != 0]=0
    ring=((4,8),(19,8),(19,17),(4,17))
    evidence=_audit_boundary_pixels(ring,selected,barrier,outside,rgb,max_band=6)
    assert evidence['source_paint_partition_junction_witnessed_steps']==4
    run,=evidence['edges'][0]['partition_junction_runs']
    assert run==dict(first_sample_index=6,last_sample_index=8,before_sample_index=5,after_sample_index=9,outward_normal=[0,-1],outside_depth=5)
    assert not evidence['physical_exterior_authenticated']
    # Missing original paint must withhold the continuation. An independently
    # observed variation in band depth is allowed only if every intermediate
    # cross-section is fully painted within the measured anchor depth interval.
    rgb[5,11]=255
    assert _audit_boundary_pixels(ring,selected,barrier,outside,rgb,max_band=6)['source_paint_partition_junction_witnessed_steps']==0
    rgb[5,11]=0
    barrier[3,13]=1
    rgb[3,13]=0
    outside[3,13]=False
    outside[2,13]=True
    tapered=_audit_boundary_pixels(ring,selected,barrier,outside,rgb,max_band=6)
    assert tapered['source_paint_partition_junction_witnessed_steps']==4
    assert tapered['edges'][0]['partition_junction_runs'][0]['anchor_outside_depths']==[5,6]
    barrier[3,11]=1
    barrier[2,11]=1
    rgb[2:4,11]=0
    outside[3,11]=False
    outside[1,11]=True
    assert _audit_boundary_pixels(ring,selected,barrier,outside,rgb,max_band=6)['source_paint_partition_junction_witnessed_steps']==0


def test_painted_contour_contact_is_not_finished_face_or_opening_authority():
    from pb_raster_perimeter_candidate import _audit_boundary_pixels
    selected=np.zeros((14,14),dtype=bool)
    selected[5:10,5:10]=True
    barrier=np.zeros_like(selected,dtype=np.uint8)
    barrier[3:6,5:10]=1
    outside=np.zeros_like(selected)
    outside[2,5:10]=True
    rgb=np.full((14,14,3),255,dtype=np.uint8)
    rgb[barrier!=0]=0
    ring=((5,5),(9,5),(9,9),(5,9))
    evidence=_audit_boundary_pixels(ring,selected,barrier,outside,rgb,max_band=4)
    assert evidence['edges'][0]['paint_boundary_contact_steps']==4
    assert evidence['source_paint_boundary_contact_steps']==4
    assert evidence['source_paint_outside_witnessed_steps']==0
    assert evidence['source_paint_partition_junction_witnessed_steps']==0
    assert not evidence['physical_exterior_authenticated']
    assert not evidence['opening_identity_authenticated']
    assert not evidence['commercial_publishable']
    for receipt in evidence['edges'][0]['paint_boundary_contact_paths']:
        path=receipt['pixel_path']
        assert selected[path[0][1],path[0][0]] and barrier[path[0][1],path[0][0]]
        assert outside[path[-1][1],path[-1][0]] and not barrier[path[-1][1],path[-1][0]]
        assert all(barrier[y,x] and not selected[y,x] and not rgb[y,x].any() for x,y in path[1:-1])
    rgb[5,7]=(0,100,0)
    assert _audit_boundary_pixels(ring,selected,barrier,outside,rgb,max_band=4)['edges'][0]['paint_boundary_contact_steps']==2
    outside[:]=False
    assert _audit_boundary_pixels(ring,selected,barrier,outside,rgb,max_band=4)['source_paint_boundary_contact_steps']==0
