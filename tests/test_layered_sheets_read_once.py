"""A file with layers is read once per page in a run, and read afresh whenever a layer is switched."""
import fitz
import pytest

import pb_shared_native_vector_inventory as inv
from pb_page_lettering import page_lettering


@pytest.fixture
def layered(tmp_path):
    path = tmp_path / "layered.pdf"
    with fitz.open() as doc:
        for name in ("Plan", "Notes"):
            layer = doc.add_ocg(name)
            page = doc[0] if doc.page_count else doc.new_page()
            page.insert_text((72, 72 if name == "Plan" else 172), name.upper(), oc=layer)
            page.draw_rect(fitz.Rect(20, 30, 70, 80 if name == "Plan" else 90), oc=layer)
        doc[0].set_rotation(90)
        doc.save(path)
    return path


READERS = {"text": inv.page_text, "words": inv.shared_native_words, "lines": inv.shared_native_drawings, "lettering": page_lettering}


@pytest.mark.parametrize("kind", READERS)
def test_a_layered_page_is_read_once_and_a_switched_layer_is_read_again(layered, monkeypatch, kind):
    read, plain = READERS[kind], []
    for name, native in (("TEXTPAGE", fitz.Page.get_textpage), ("LINES", fitz.Page.get_cdrawings if hasattr(fitz.Page, "get_cdrawings") else None)):
        if native is not None:
            monkeypatch.setattr(fitz.Page, native.__name__, lambda self, *a, _n=native, **k: plain.append(1) or _n(self, *a, **k))
    with fitz.open(layered) as doc, fitz.open(layered) as again, inv.shared_native_inventory_scope():
        both = read(doc[0])
        read(doc[0])                    # reading a turned page marks the file as edited, and it is known by its source from then on
        once = len(plain)
        assert repr(read(again[0])) == repr(both) == repr(read(doc[0]))
        read(doc[0])
        assert once and len(plain) == once
        switch = doc.layer_ui_configs()[0]["number"]
        doc.set_layer_ui_config(switch, 2)
        fewer = read(doc[0])
        assert len(repr(fewer)) < len(repr(both))
        assert repr(read(again[0])) == repr(both)          # the other copy still shows it
        doc.set_layer_ui_config(switch, 1)
        assert repr(read(doc[0])) == repr(both)


def test_every_caller_gets_its_own_lettering(layered):
    with fitz.open(layered) as doc, inv.shared_native_inventory_scope():
        first = page_lettering(doc[0])
        first["blocks"].clear()
        assert page_lettering(doc[0])["blocks"]
