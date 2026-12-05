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
        expected = tuple(page.get_drawings())
        real = fitz.Page.get_drawings
        calls = []
        def counted(self, *args, **kwargs):
            calls.append(self.number)
            return real(self, *args, **kwargs)
        monkeypatch.setattr(fitz.Page, "get_drawings", counted)
        first = _page_drawings(page)
        assert finish_drawings(page) is first
        assert first == expected
        assert calls == [0]
