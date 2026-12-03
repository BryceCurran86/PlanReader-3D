
from dataclasses import replace
from types import SimpleNamespace as N
import fitz
import pytest
from pb_registered_floor_finish_scope import _target_polygon, RegisteredFloorFinishScope

def test_native_label_inside_true_room_not_a_neighbour():
    doc=fitz.open();page=doc.new_page(width=200,height=200)
    page.insert_text((25,35),"OFFICE",fontsize=10)
    page.insert_text((140,140),"OFFICE",fontsize=10)
    payload=doc.tobytes();doc.close()
    proof=N(target_box_pdf_pts=(10,10,100,100),target_page_id="1")
    room=N(polygon_pdf_pts=((20,20),(70,20),(70,40),(20,40)),
           room_label="OFFICE",viewport_id="v")
    assert _target_polygon(proof,room,payload)==((10,10),(100,10),(100,100),(10,100))
    assert _target_polygon(proof,N(**{**vars(room),"polygon_pdf_pts":((110,110),(180,110),(180,160),(110,160))}),payload) is None
    assert _target_polygon(proof,N(**{**vars(room),"room_label":"STORE"}),payload) is None
    assert _target_polygon(proof,N(**{**vars(room),"polygon_pdf_pts":((20,60),(70,60),(70,80),(20,80))}),payload) is None

def test_caller_cannot_issue_recovery_scope():
    with pytest.raises(TypeError):
        RegisteredFloorFinishScope("old","room","q",None,None)
