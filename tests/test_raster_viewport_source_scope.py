"""Source raster viewport admission never invents a crop-edge boundary."""
import fitz
import pytest
from PIL import Image
import numpy as np
import cv2
from io import BytesIO
from pb_raster_perimeter_candidate import trace_source_raster_inside_face_candidate


@pytest.fixture
def tiled_page():
    rgb = np.full((240, 320, 3), 255, dtype=np.uint8)
    cv2.rectangle(rgb, (30, 30), (285, 205), (0, 0, 0), 6)
    with fitz.open() as doc:
        page = doc.new_page(width=320, height=240)
        for y in (0, 120):
            for x in (0, 160):
                b = BytesIO()
                Image.fromarray(rgb[y:y+120, x:x+160]).save(b, format="PNG")
                page.insert_image(fitz.Rect(x,y,x+160,y+120), stream=b.getvalue())
        yield page, tuple(i["xref"] for i in page.get_image_info(xrefs=True))


def test_single_containing_viewport_preserves_exact_whole_page_source_ring(tiled_page):
    page, xrefs = tiled_page
    original = {}
    ring, reason = trace_source_raster_inside_face_candidate(page, source_raster_xrefs=xrefs, boundary_evidence=original)
    assert ring
    for viewport in ((20,20,300,220), ((20,20,300,220),)):
        evidence = {}
        scoped, scoped_reason = trace_source_raster_inside_face_candidate(page, source_raster_xrefs=xrefs, boundary_evidence=evidence, viewport_pdf_pts=viewport)
        assert scoped == ring and scoped_reason == reason
        assert evidence.pop("viewport_pdf_pts") == [20.,20.,300.,220.]
        assert evidence == original
        assert not evidence["physical_exterior_authenticated"]


@pytest.mark.parametrize("viewport", [(40,20,300,220), (20,20,200,220)])
def test_partial_ring_is_rejected_without_cropping_or_stale_receipt(tiled_page, viewport):
    page, xrefs = tiled_page
    evidence = {"old": True}
    ring, reason = trace_source_raster_inside_face_candidate(page, source_raster_xrefs=xrefs, boundary_evidence=evidence, viewport_pdf_pts=viewport)
    assert not ring and not evidence
    assert reason == "raster_perimeter_ring_outside_viewport"


@pytest.mark.parametrize("viewport", [(), ((20,20,300,220),(1,1,10,10)), (-1,0,300,220), (0,0,float("nan"),220), (50,50,40,80)])
def test_invalid_or_ambiguous_viewports_never_select_a_ring(tiled_page, viewport):
    page, xrefs = tiled_page
    evidence = {"old": True}
    ring, reason = trace_source_raster_inside_face_candidate(page, source_raster_xrefs=xrefs, boundary_evidence=evidence, viewport_pdf_pts=viewport)
    assert not ring and not evidence
    assert reason == "raster_perimeter_viewport_invalid_or_ambiguous"
