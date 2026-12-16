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
    def run(witness=True):
        return review_raster_ordered_geometry(page,rgb=rgb,pixels_per_pt=(4,4),stage=stage,
            outer_polygon=[(5.25,5.25),(34.5,5.25),(34.5,34.5),(5.25,34.5)],
            boundary_evidence=dict(all_steps_paint_witnessed=witness,frame_rgb_sha256=sha256(rgb.tobytes()).hexdigest()))
    result=run()
    assert result['status']=='CANDIDATE'
    assert len(result['regions'])==2 and not result['unbound_labels']
    assert not result['quantity_authorized'] and not result['physical_exterior_authenticated']
    assert not result['openings']
    assert result['stage_order']==['raster_inside_face_paint_witness_checked','raster_wall_candidates_and_hashes_locked',
        'source_symbol_thresholds_and_contact_recovery','bounded_regions_and_shared_spaces']
    assert result['wall_inventory_sha256']==run()['wall_inventory_sha256']
    assert run(False)['status']=='ABSTAINED'
    # A blank wall gap cannot be filled by using the supplied outer polygon.
    rgb[60:100,15:21]=255
    assert len(run()['regions'])==1
