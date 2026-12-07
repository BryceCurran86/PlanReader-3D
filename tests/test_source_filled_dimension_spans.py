from pathlib import Path
import fitz
import pytest
from pb_source_filled_dimension_spans import recover_filled_dimension_spans


def line(a,b):
    return dict(type='s',color=(0.,0.,0.),width=.48,items=[('l',fitz.Point(*a),fitz.Point(*b))])


def dot(x,y):
    c=(x,y); corners=[(x-1,y-1),(x+1,y-1),(x+1,y+1),(x-1,y+1)]
    out=[]
    for a,b in zip(corners,corners[1:]+corners[:1]):
        pts=[c,a,b,c]
        out.append(dict(type='f',fill=(0.,0.,0.),rect=fitz.Rect(min(p[0] for p in pts),min(p[1] for p in pts),max(p[0] for p in pts),max(p[1] for p in pts)),items=[('l',fitz.Point(*u),fitz.Point(*v)) for u,v in zip(pts,pts[1:])]))
    return out

@pytest.mark.parametrize('axis',['x','y'])
def test_filled_native_dimension_span(axis):
    def pt(x,y): return (x,y) if axis=='x' else (y,x)
    ds=[line(pt(12,30),pt(108,30)),line(pt(10,20),pt(10,40)),line(pt(110,20),pt(110,40))]+dot(*pt(10,30))+dot(*pt(110,30))
    box=(48,23,72,28) if axis=='x' else (23,48,28,72)
    kw=dict(source_sha256='a'*64,page_number=2,viewport_id='floor')
    r=recover_filled_dimension_spans(ds,[(axis,3500,box,(100,101))],**kw)
    assert len(r)==1 and r[0].span_pdf_pts==100
    assert {0,1,2,100,101}<=set(r[0].source_path_ids)
    assert recover_filled_dimension_spans(ds[:-4],[(axis,3500,box,(100,101))],**kw)==()
    assert recover_filled_dimension_spans(ds,[(axis,3500,(20,23,35,28) if axis=='x' else (23,20,28,35),(100,101))],**kw)==()
