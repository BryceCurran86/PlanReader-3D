"""Same-page drawing enumeration shared without changing native path ordinals."""
import fitz
import pytest

from pb_viewport_segmentation import _page_drawings
from pb_wall_finish_face_binding_authority import _page_drawings as finish_drawings


@pytest.mark.parametrize("rotation", [0, 90])
def test_shared_same_page_vector_inventory(monkeypatch, rotation):
    with fitz.open() as doc:
        page = doc.new_page(width=400,height=300)
        page.draw_rect(fitz.Rect(10,20,150,200))
        page.draw_line(fitz.Point(5,5), fitz.Point(25,35))
        page.set_rotation(rotation)
        payload = doc.tobytes()
    with fitz.open(stream=payload, filetype="pdf") as doc:
        page = doc[0]
        expected = tuple(page.get_drawings())
        first = _page_drawings(page)
        second = finish_drawings(page)
        assert second == first
        # Reading a rotated page marks its document as edited; its own source
        # digest then says that nothing was. The real edit below is noticed.
        assert second is first
        assert first == expected
        page.draw_line(fitz.Point(15,15), fitz.Point(35,45))
        assert finish_drawings(page) == tuple(page.get_drawings())
