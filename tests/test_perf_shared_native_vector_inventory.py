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


def test_source_run_reuses_exact_reopened_vectors_words_and_render(monkeypatch):
    import pb_shared_native_vector_inventory as inventory
    with fitz.open() as doc:
        page = doc.new_page(width=200, height=150)
        page.insert_text((20, 30), "ROOM")
        page.draw_rect(fitz.Rect(15, 40, 160, 120))
        data = doc.tobytes()
    originals = {name: getattr(fitz.Page, name) for name in ("get_drawings", "get_text", "get_pixmap")}
    calls = {name: 0 for name in originals}
    def instrument(name):
        def wrapped(page, *args, **kwargs):
            calls[name] += 1
            return originals[name](page, *args, **kwargs)
        return wrapped
    for name, constant in [("get_drawings", "_ORIGINAL_GET_DRAWINGS"),
                           ("get_text", "_ORIGINAL_GET_TEXT"), ("get_pixmap", "_ORIGINAL_GET_PIXMAP")]:
        wrapped = instrument(name)
        monkeypatch.setattr(fitz.Page, name, wrapped)
        monkeypatch.setattr(inventory, constant, wrapped)
    with inventory.shared_native_inventory_scope():
        with fitz.open(stream=data, filetype="pdf") as doc:
            page = doc[0]
            expected_drawings = inventory.shared_native_drawings(page)
            expected_words = inventory.shared_native_words(page)
            with inventory.shared_native_ocr_image(page, 150) as image:
                expected_pixels = image.tobytes()
        assert calls == {"get_drawings": 1, "get_text": 1, "get_pixmap": 1}
        with fitz.open(stream=data, filetype="pdf") as doc:
            page = doc[0]
            assert inventory.shared_native_drawings(page) == expected_drawings
            assert inventory.shared_native_words(page) == expected_words
            with inventory.shared_native_ocr_image(page, 150) as image:
                assert image.tobytes() == expected_pixels
            assert calls == {"get_drawings": 1, "get_text": 1, "get_pixmap": 1}
            with inventory.shared_native_ocr_image(page, 225) as image:
                assert image.tobytes() != expected_pixels
            assert calls["get_pixmap"] == 2
            page.insert_text((20, 55), "EDIT")
            assert inventory.shared_native_words(page) != expected_words
            assert calls["get_text"] == 2
    with inventory.shared_native_inventory_scope(), fitz.open(stream=data, filetype="pdf") as doc:
        assert inventory.shared_native_words(doc[0]) == expected_words
        assert calls["get_text"] == 3
