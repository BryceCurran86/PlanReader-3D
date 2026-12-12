import fitz
import pytest

from pb_shared_native_vector_inventory import shared_native_drawings
from pb_viewport_segmentation import _page_drawings
from pb_figured_dimension_evidence import _native_drawings


@pytest.mark.parametrize("rotation", [0, 90, 180, 270])
def test_reopened_page_shares_exact_vector_order(rotation):
    with fitz.open() as doc:
        page = doc.new_page(width=400, height=300)
        page.draw_rect(fitz.Rect(20, 30, 100, 150), fill=(.2,.4,.6))
        page.draw_line(fitz.Point(10,10), fitz.Point(80,90))
        page.set_rotation(rotation)
        data = doc.tobytes()
    with fitz.open(stream=data, filetype="pdf") as doc:
        page = doc[0]
        expected = tuple(page.get_drawings())
        first = _page_drawings(page)
        assert first == expected
        second = _native_drawings(page)
        third = shared_native_drawings(page)
        assert second == third == first
        # Reading a rotated page marks its document as edited; its own source
        # digest then says that nothing was.
        assert second is third is first
        page.draw_line(fitz.Point(12,12), fitz.Point(100,110))
        assert shared_native_drawings(page) == tuple(page.get_drawings())
        assert len(shared_native_drawings(page)) == len(expected) + 1


def test_mock_page_not_cached():
    class Page:
        calls = 0
        def get_drawings(self):
            self.calls += 1
            return [{"items": [], "seqno": self.calls}]
    page = Page()
    assert shared_native_drawings(page) != shared_native_drawings(page)
    assert page.calls == 2
