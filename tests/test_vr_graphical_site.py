import hashlib
import pytest
from pb_vr_graphical_site import extract_graphical_site_pdf

@pytest.mark.parametrize("separate",[False,True])
def test_graphical_site_native_edges(separate):
    fitz=pytest.importorskip("fitz")
    lot=[(100,100),(300,100),(300,400),(100,400)]
    house=[(140,160),(220,160),(220,210),(190,210),(190,260),(140,260)]
    with fitz.open() as doc:
        p=doc.new_page()
        p.insert_text((100,60),"SITE PLAN")
        for ring in (lot,house):
            if separate:
                for a,b in zip(ring,ring[1:]+ring[:1]):p.draw_line(a,b)
            else:
                shape=p.new_shape()
                shape.draw_polyline(ring+[ring[0]])
                shape.finish(closePath=True)
                shape.commit()
        for pos,label in [((190,94),"20.00"),((305,250),"30.00"),((190,415),"20.00"),((70,250),"30.00")]:
            p.insert_text(pos,label,fontsize=8)
        raw=doc.tobytes()
    sha=hashlib.sha256(raw).hexdigest()
    target=[((x-140)/10,(z-160)/10) for x,z in house]
    r=extract_graphical_site_pdf(raw,expected_sha256=sha,dwelling_outline_xz=target)
    assert r["areaM2"]==pytest.approx(600)
    assert r["perimeterM"]==pytest.approx(100)
    assert r["registration"]=="matched_dwelling_outline_review"
    with pytest.raises(ValueError):
        extract_graphical_site_pdf(raw,expected_sha256=sha,dwelling_outline_xz=[(0,0),(8,0),(8,8),(0,8)])
