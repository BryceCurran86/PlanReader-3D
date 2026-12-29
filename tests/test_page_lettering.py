import fitz

from pb_page_lettering import page_lettering


def _page_with_pictures():
    doc = fitz.open()
    page = doc.new_page()
    page.insert_text((50, 50), "GROUND FLOOR PLAN")
    dot = fitz.Pixmap(fitz.csRGB, fitz.IRect(0, 0, 4, 4))
    dot.clear_with(120)
    for i in range(20):
        page.insert_image(fitz.Rect(10 * i, 100, 10 * i + 8, 108), pixmap=dot)
    page.insert_text((50, 200), "SCALE 1:100")
    return doc, page


def test_the_words_are_the_same_and_no_picture_is_copied():
    doc, page = _page_with_pictures()
    everything, words = page.get_text("dict"), page_lettering(page)
    assert any(b["type"] == 1 for b in everything["blocks"])
    assert all(b["type"] == 0 for b in words["blocks"])
    assert [b["lines"] for b in words["blocks"]] == [b["lines"] for b in everything["blocks"] if b["type"] == 0]
    doc.close()


def test_a_stand_in_page_is_read_as_before():
    class Page:
        def get_text(self, mode):
            return {"blocks": [mode]}
    assert page_lettering(Page()) == {"blocks": ["dict"]}
