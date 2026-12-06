import fitz
import pytest
import pb_vector_geometry_v130 as vg


@pytest.mark.parametrize("rotation", [0,90,180,270])
def test_native_parent_inventory_exact_paint_parity(rotation):
    with fitz.open() as doc:
        p = doc.new_page(width=400,height=300)
        p.draw_rect(fitz.Rect(20,30,100,150), color=None, fill=(.98,.98,.98))
        p.draw_line(fitz.Point(10,10),fitz.Point(180,190),color=(0,0,0),width=.5)
        p.insert_text((20,200),"WALL")
        p.set_rotation(rotation)
        data = doc.tobytes()
    with fitz.open(stream=data,filetype="pdf") as doc:
        p = doc[0]
        ordinary = p.get_drawings()
        baseline = vg.extract_native_page(p)
        native, parents = vg._extract_native_page_and_drawings(p)
        assert native == baseline
        assert len(parents) == len(ordinary)
        for seg in native["segments"]:
            a,b = parents[seg["path_index"]],ordinary[seg["path_index"]]
            for field in ("type","color","fill","fill_opacity","stroke_opacity",
                          "width","seqno","items","dashes","layer"):
                assert a.get(field) == b.get(field)


def test_one_parent_inventory_decode(monkeypatch):
    with fitz.open() as doc:
        p = doc.new_page()
        p.draw_line(fitz.Point(10,10),fitz.Point(100,100))
        original = fitz.Page.get_drawings
        calls = []
        def counted(self,*args,**kwargs):
            calls.append(kwargs.get("extended",False))
            return original(self,*args,**kwargs)
        monkeypatch.setattr(fitz.Page,"get_drawings",counted)
        native,parents = vg._extract_native_page_and_drawings(p)
        assert native["segments"] and parents
        assert calls == [True]
