"""Page text is read once per page in a run, is exactly the plain reading, and never crosses pages, edits or runs."""
import fitz
import pytest

import pb_shared_native_vector_inventory as inv


@pytest.fixture
def plan(tmp_path):
    path = tmp_path / "plan.pdf"
    with fitz.open() as doc:
        for text in ("BED 1 3000", "BED 2 3600"):
            doc.new_page().insert_text((72, 72), text)
        doc.save(path)
    return path


def counted(monkeypatch):
    calls, plain = [], fitz.Page.get_text
    def spy(page, *args, **kwargs):
        calls.append(page.number)
        return plain(page, *args, **kwargs)
    monkeypatch.setattr(fitz.Page, "get_text", spy)
    monkeypatch.setattr(inv, "_ORIGINAL_GET_TEXT", spy)
    return calls


def test_separately_opened_copies_share_one_reading(plan, monkeypatch):
    calls = counted(monkeypatch)
    with inv.shared_native_inventory_scope():
        for _ in range(3):
            with fitz.open(plan) as doc:
                assert "BED 1" in inv.page_text(doc[0]) and "BED 2" in inv.page_text(doc[1])
    assert calls == [0, 1]


@pytest.mark.parametrize("option", ["text", "words", "blocks"])
def test_the_reading_is_the_plain_one_and_each_list_is_fresh(plan, option):
    with fitz.open(plan) as doc, inv.shared_native_inventory_scope():
        plain = doc[0].get_text(option)
        first = inv.page_text(doc[0], option)
        assert first == plain and type(first) is type(plain)
        if isinstance(first, list):
            first.clear()
        assert inv.page_text(doc[0], option) == plain


def test_an_edited_page_is_read_again_and_nothing_outlives_the_run(plan, monkeypatch):
    with fitz.open(plan) as doc:
        with inv.shared_native_inventory_scope():
            assert "STUDY" not in inv.page_text(doc[0])
            doc[0].insert_text((72, 120), "STUDY")
            assert "STUDY" in inv.page_text(doc[0])
        calls = counted(monkeypatch)
        inv.page_text(doc[1])
        inv.page_text(doc[1])
        assert calls == [1, 1]


def test_a_signed_form_is_identified_by_its_unedited_file_only(plan, monkeypatch):
    monkeypatch.setattr(inv, "page_source_digest", lambda page: None)
    calls = counted(monkeypatch)
    with inv.shared_native_inventory_scope():
        for _ in range(2):
            with fitz.open(plan) as doc:
                inv.page_text(doc[0])
        assert calls == [0]
        with fitz.open(stream=plan.read_bytes(), filetype="pdf") as doc:
            inv.page_text(doc[0])
            inv.page_text(doc[0])
        with fitz.open(plan) as doc:
            doc[0].insert_text((72, 120), "STUDY")
            assert "STUDY" in inv.page_text(doc[0])
        assert calls == [0, 0, 0, 0]


def test_work_done_once_per_page_is_copied_for_every_caller(plan):
    runs = []

    def compute():
        runs.append(1)
        return {"values": [3000]}
    with inv.shared_native_inventory_scope():
        for _ in range(2):
            with fitz.open(plan) as doc:
                got = inv.once_per_page(doc[0], "dims", compute)
                assert got == {"values": [3000]}
                got["values"].clear()
        with fitz.open(plan) as doc:
            inv.once_per_page(doc[1], "dims", compute)
            inv.once_per_page(doc[0], "other", compute)
    assert len(runs) == 3
    with fitz.open(plan) as doc:
        inv.once_per_page(doc[0], "dims", compute)
    assert len(runs) == 4
