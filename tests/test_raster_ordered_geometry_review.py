from hashlib import sha256
from types import SimpleNamespace
import numpy as np

from pb_raster_ordered_geometry_review import _contact_threshold, review_raster_ordered_geometry


def test_opening_requires_aligned_source_wall_contacts():
    wall=np.zeros((100,100),bool)
    wall[40:45,10:30]=True
    wall[46:50,70:90]=True
    assert _contact_threshold(wall,(30,40,69,49),'horizontal',(1,1),70,10) is None
    wall[40:45,70:90]=True
    assert _contact_threshold(wall,(30,40,69,49),'horizontal',(1,1),70,10)
    assert _contact_threshold(wall.T,(40,30,49,69),'vertical',(1,1),70,10)
    wall[:,70:]=False
    assert _contact_threshold(wall,(30,40,69,49),'horizontal',(1,1),70,10) is None


def test_raster_review_no_painted_envelope_or_authority(monkeypatch):
    import pb_drawn_opening_symbol_shadow as openings
    rgb=np.full((160,160,3),255,np.uint8)
    rgb[15:21,15:145]=0;rgb[139:145,15:145]=0
    rgb[15:145,15:21]=0;rgb[15:145,139:145]=0
    rgb[21:139,76:82]=0
    words=[(11,12,14,14,'BATH',0,0,0),(24,12,28,14,'LAUNDRY',1,0,0)]
    page=SimpleNamespace(get_text=lambda _: words)
    monkeypatch.setattr(openings,'find_drawn_openings',lambda *a,**k:())
    stage=dict(scale=dict(status='CONSENSUS',mm_per_pt=35),figures=[dict(value_mm=70)])
    emitted=[]
    def run(witness=True):
        emitted.clear()
        return review_raster_ordered_geometry(page,rgb=rgb,pixels_per_pt=(4,4),stage=stage,
            outer_polygon=[(5.25,5.25),(34.5,5.25),(34.5,34.5),(5.25,34.5)],
            boundary_evidence=dict(all_steps_paint_witnessed=witness,frame_rgb_sha256=sha256(rgb.tobytes()).hexdigest()),
            progress=emitted.append)
    result=run()
    assert result['status']=='CANDIDATE'
    assert len(result['regions'])==2 and not result['unbound_labels']
    assert not result['quantity_authorized'] and not result['physical_exterior_authenticated']
    assert not result['openings']
    assert result['stage_order']==['raster_inside_face_paint_witness_checked','raster_wall_candidates_and_hashes_locked',
        'source_symbol_thresholds_and_contact_recovery','bounded_regions_and_shared_spaces']
    assert emitted==result['stage_order']
    assert result['wall_inventory_sha256']==run()['wall_inventory_sha256']
    assert run(False)['status']=='ABSTAINED'
    assert emitted==[]
    # A blank wall gap cannot be filled by using the supplied outer polygon.
    rgb[60:100,15:21]=255
    assert len(run()['regions'])==1


def test_exact_component_polygon_preserves_one_pixel_neck_and_hole():
    from pb_raster_ordered_geometry_review import _exact_component_polygon
    from shapely.geometry import Point
    crop=np.zeros((14,20),np.uint8)
    crop[1:12,1:8]=1; crop[1:12,12:19]=1
    crop[6,8:12]=1; crop[3:6,3:6]=0
    p=_exact_component_polygon(crop,0,0,(2,4))
    assert p.is_valid and abs(p.area-int(crop.sum())/8)<1e-9
    assert len(p.interiors)==1 and not p.covers(Point(2,1))
    assert p.covers(Point(5,1.5))
    assert _exact_component_polygon(np.eye(4,dtype=np.uint8),0,0,(1,1)) is None


def test_invalid_contour_fallback_keeps_original_label_and_wall_digest(monkeypatch):
    import cv2
    import pb_drawn_opening_symbol_shadow as openings
    rgb=np.full((100,100,3),255,np.uint8)
    rgb[10:16,10:90]=0; rgb[84:90,10:90]=0
    rgb[10:90,10:16]=0; rgb[10:90,84:90]=0
    page=SimpleNamespace(get_text=lambda _: [(10,10,14,14,'BATH',0,0,0)])
    monkeypatch.setattr(openings,'find_drawn_openings',lambda *a,**k:())
    stage=dict(scale=dict(status='CONSENSUS',mm_per_pt=35),figures=[dict(value_mm=70)])
    def run():
        return review_raster_ordered_geometry(page,rgb=rgb,pixels_per_pt=(4,4),stage=stage,
            outer_polygon=[(4,4),(20.75,4),(20.75,20.75),(4,20.75)],
            boundary_evidence=dict(all_steps_paint_witnessed=True,frame_rgb_sha256=sha256(rgb.tobytes()).hexdigest()))
    normal=run()
    monkeypatch.setattr(cv2,'findContours',lambda *a,**k:([],None))
    fixed=run()
    assert fixed['exact_pixel_polygon_recoveries']==1
    assert not fixed['unbound_labels'] and fixed['regions'][0]['labels']==['BATH']
    assert fixed['wall_inventory_sha256']==normal['wall_inventory_sha256']


def test_ordered_labels_are_literal_abbreviations_not_note_fragments():
    from pb_raster_ordered_geometry_review import _ordered_room_label
    assert _ordered_room_label("P'TRY")=="PANTRY"
    assert _ordered_room_label("L’DRY")=="LAUNDRY"
    assert _ordered_room_label("L'DRY DOOR TO BE REMOVED") is None
    assert _ordered_room_label("P'TRY 1200") is None
