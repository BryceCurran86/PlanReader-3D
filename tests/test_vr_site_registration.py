import hashlib
import math
import pytest
from pb_vr_site_registration import SiteControl, register_dwelling
from pb_vr_site_boundary import BoundaryLeg, reconstruct_site_boundary
from pb_vr_site_pdf_extraction import extract_numbered_traverse, extract_registered_site_boundary_pdf

def test_registration_rigid_and_conflicting():
    pts=((0,0),(10,0),(0,8))
    controls=tuple(SiteControl(str(i),(x,z),(5-z,7+x)) for i,(x,z) in enumerate(pts))
    r=register_dwelling(controls)
    assert r["origin_xz"]==pytest.approx((5,7))
    assert r["north_rotation_deg"]==pytest.approx(90)
    with pytest.raises(ValueError):
        register_dwelling(controls[:2]+(SiteControl("2",(0,8),(50,50)),))

def test_traverse_and_pdf():
    fitz=pytest.importorskip("fitz")
    site="SITE PLAN\nBOUNDARY SCHEDULE\n1 90 deg 20 m\n2 180 deg 30 m\n3 270 deg 20 m\n4 0 deg 30 m\nTRAVERSE ORIGIN 0 0; NORTH -Z\nCONTROL A 0 0 m\nCONTROL B 10 0 m\nCONTROL C 0 8 m"
    dwelling="DWELLING MODEL XZ METRES\nCONTROL A 5 7 m\nCONTROL B 5 17 m\nCONTROL C -3 7 m"
    with fitz.open() as doc:
        for t in (site,dwelling):
            doc.new_page().insert_text((50,50),t,fontsize=10)
        raw=doc.tobytes()
    sha=hashlib.sha256(raw).hexdigest()
    result=extract_registered_site_boundary_pdf(raw,expected_sha256=sha,site_page=0,dwelling_page=1)
    assert result["areaM2"]==pytest.approx(600)
    assert result["perimeterM"]==pytest.approx(100)
    assert result["verticesXZ"][0]==pytest.approx((5,7))
    assert result["status"]=="review_only"
    with pytest.raises(ValueError):
        extract_registered_site_boundary_pdf(raw,expected_sha256="0"*64,site_page=0,dwelling_page=1)
    with pytest.raises(ValueError):
        reconstruct_site_boundary((BoundaryLeg(10,90),BoundaryLeg(10,180),BoundaryLeg(5,270)),origin_xz=(0,0))
    with pytest.raises(ValueError):
        extract_numbered_traverse(site+"\n1 90 deg 20 m")
