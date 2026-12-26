"""A plan opened from bytes, as the take-off opens it, is known by its bytes, so its title regions are read side by side."""
import fitz

from pb_page_title_authority import _page_identity


def plan(text):
    with fitz.open() as doc:
        for n in range(2):
            doc.new_page().insert_text((50, 50), f"{text} {n}")
        return doc.tobytes(no_new_id=True)


def test_same_bytes_same_page_is_the_same_identity():
    payload = plan("ONE")
    with fitz.open(stream=payload, filetype="pdf") as a, fitz.open(stream=payload, filetype="pdf") as b:
        assert _page_identity(a[0]) == _page_identity(b[0]) is not None
        assert _page_identity(a[0]) != _page_identity(a[1])


def test_other_bytes_are_another_document():
    with fitz.open(stream=plan("ONE"), filetype="pdf") as a, fitz.open(stream=plan("TWO"), filetype="pdf") as b:
        assert _page_identity(a[0])[0] != _page_identity(b[0])[0]


def test_a_document_changed_since_it_was_opened_has_no_identity():
    with fitz.open(stream=plan("ONE"), filetype="pdf") as doc:
        doc[0].insert_text((50, 90), "ADDED")
        assert _page_identity(doc[0]) is None
    with fitz.open() as new:
        assert _page_identity(new.new_page()) is None
