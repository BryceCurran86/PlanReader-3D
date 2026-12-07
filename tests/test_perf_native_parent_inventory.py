import fitz
import pytest
import pb_vector_geometry_v130 as vg
from native_paint_prechange_oracle import _prechange_extract_native_page


@pytest.mark.parametrize("rotation", [0,90,180,270])
def test_native_parent_inventory_exact_paint_parity(rotation):
    with fitz.open() as doc:
        p = doc.new_page(width=400,height=300)
        p.draw_rect(fitz.Rect(20,30,100,150), color=None, fill=(.98,.98,.98))
        p.draw_line(fitz.Point(10,10),fitz.Point(180,190),color=(0,0,0),width=.5)
        p.insert_text((20,200),"WALL")
        p.set_rotation(rotation)
        data = doc.tobytes()
    with fitz.open(stream=data,filetype="pdf") as doc:
        p = doc[0]
        ordinary = p.get_drawings()
        baseline = _prechange_extract_native_page(p)
        native, parents = vg._extract_native_page_and_drawings(p)
        assert native == baseline
        assert len(parents) == len(ordinary)
        for seg in native["segments"]:
            a,b = parents[seg["path_index"]],ordinary[seg["path_index"]]
            for field in ("type","color","fill","fill_opacity","stroke_opacity",
                          "width","seqno","items","dashes","layer"):
                assert a.get(field) == b.get(field)


def test_one_parent_inventory_decode(monkeypatch):
    with fitz.open() as doc:
        p = doc.new_page()
        p.draw_line(fitz.Point(10,10),fitz.Point(100,100))
        original = fitz.Page.get_drawings
        calls = []
        def counted(self,*args,**kwargs):
            calls.append(kwargs.get("extended",False))
            return original(self,*args,**kwargs)
        monkeypatch.setattr(fitz.Page,"get_drawings",counted)
        native,parents = vg._extract_native_page_and_drawings(p)
        assert native["segments"] and parents
        assert calls == [True]


def _nested_pdf(rotation, triangular):
    # Native PDF paths, nested clips and an isolated transparency Form group.
    # No customer drawings or benchmark values are used.
    with fitz.open() as doc:
        page = doc.new_page(width=240, height=240)
        page.draw_line((15, 15), (20, 20))
        stream = page.get_contents()[0]
        form = doc.get_new_xref()
        doc.update_object(form, "<< /Type /XObject /Subtype /Form /BBox [0 0 240 240] /Resources << >> /Group << /S /Transparency /I true /K false /CS /DeviceRGB >> >>")
        doc.update_stream(form, b"0.98 0.98 0.98 rg 70 70 30 25 re f 0 0 0 RG 1 w 60 60 m 110 60 l S")
        doc.xref_set_key(page.xref, "Resources", f"<< /XObject << /Fm0 {form} 0 R >> >>")
        inner = b"30 30 m 200 30 l 100 200 l h W n" if triangular else b"30 30 170 170 re W n"
        doc.update_stream(stream, b"q 10 10 220 220 re W n q " + inner
                          + b" /Fm0 Do Q 0 0 1 RG 2 w 15 15 m 30 30 l S Q 0 1 0 RG 5 5 m 20 5 l S")
        page.set_rotation(rotation)
        return doc.tobytes()


@pytest.mark.parametrize("rotation", [0, 90, 180, 270])
@pytest.mark.parametrize("triangular", [False, True])
def test_nested_clip_group_parent_indices_match_independent_oracle(rotation, triangular):
    payload = _nested_pdf(rotation, triangular)
    with fitz.open(stream=payload, filetype="pdf") as doc:
        page = doc[0]
        extended = page.get_drawings(extended=True)
        assert sum(d.get("type") == "clip" for d in extended) >= 2
        assert any(d.get("type") == "group" for d in extended)
        ordinary = page.get_drawings()
        expected = _prechange_extract_native_page(page)
    with fitz.open(stream=payload, filetype="pdf") as doc:
        actual, parents = vg._extract_native_page_and_drawings(doc[0])
    assert actual == expected
    assert len(parents) == len(ordinary) >= 4
    assert any(segment["clip_present"] for segment in actual["segments"])
    assert any(not segment["clip_present"] for segment in actual["segments"])
    for a, b in zip(parents, ordinary):
        assert {k: v for k, v in a.items() if k != "level"} == b


def test_production_paint_and_fill_match_prechange_and_decode_once(monkeypatch):
    from test_source_visibility_authority import _selector, _visible_ingest
    import pb_source_visibility_authority as visibility

    with fitz.open() as doc:
        page = doc.new_page(width=240, height=240)
        page.draw_rect((30, 30, 80, 80), color=None, fill=(1, 1, 1))
        payload = doc.tobytes()
    producer, published, _ = _visible_ingest(payload)
    ids = tuple(published.visible_observation_ids)
    assert len(ids) == 4
    selector = _selector(published, ids[0])
    original = fitz.Page.get_drawings
    calls = []

    def counted(self, *args, **kwargs):
        calls.append(kwargs.get("extended", False))
        return original(self, *args, **kwargs)

    def legacy(page):
        parents = page.get_drawings()
        return _prechange_extract_native_page(page), parents

    # Keep producer/receipt identity identical and clear only the two derived caches.
    with monkeypatch.context() as patch:
        patch.setattr(visibility, "_extract_native_page_and_drawings", legacy)
        expected_paint = producer.native_paint_facts(selector, observation_ids=ids)
        expected_fill = producer.native_unstroked_fill_evidence(selector, support_observation_ids=ids)
    assert len(expected_paint) == 4
    assert len(expected_fill) == 1
    producer._native_paint_facts_page_cache.clear()
    producer._native_paint_page_cache.clear()
    # Count only the consumer's decoder, not any separate receipt authentication.
    decoder = visibility._extract_native_page_and_drawings

    def observed(page):
        with monkeypatch.context() as patch:
            patch.setattr(fitz.Page, "get_drawings", counted)
            return decoder(page)

    monkeypatch.setattr(visibility, "_extract_native_page_and_drawings", observed)
    assert producer.native_paint_facts(selector, observation_ids=ids) == expected_paint
    assert calls == [True]
    calls.clear()
    assert producer.native_unstroked_fill_evidence(selector, support_observation_ids=ids) == expected_fill
    assert calls == []
    assert not producer._native_paint_page_cache
    calls.clear()
    assert producer.native_paint_facts(selector, observation_ids=ids) == expected_paint
    assert producer.native_unstroked_fill_evidence(selector, support_observation_ids=ids) == expected_fill
    assert calls == []
