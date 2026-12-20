from types import SimpleNamespace
import json
import fitz
import pb_geometry_only_engine as engine


def test_document_selection_and_trace_routing(tmp_path, monkeypatch):
    source = tmp_path / "source.pdf"
    with fitz.open() as doc:
        for _ in range(4):
            doc.new_page()
        doc.save(source)
    decisions = tuple(SimpleNamespace(page_index=i, classification=c,
        is_mixed_sheet=False, view_types=(), viewport_types=())
        for i,c in enumerate((engine.NOT_FLOOR_PLAN, engine.FLOOR_PLAN,
                             "unproven", engine.FLOOR_PLAN)))
    from dataclasses import make_dataclass
    Decision = make_dataclass("Decision", [(k, object) for k in vars(decisions[0])])
    decisions = tuple(Decision(**vars(d)) for d in decisions)
    def classify(doc, pages, **kwargs):
        assert tuple(pages) == (0,1,2,3)
        return SimpleNamespace(decisions=decisions)
    monkeypatch.setattr(engine, "classify_source_floor_plan_pages", classify)
    calls = []
    def trace(path, page, **kwargs):
        calls.append(page)
        assert kwargs["expected_source_sha256"] == engine.sha256(source.read_bytes()).hexdigest()
        return SimpleNamespace(model={"exterior":{"status":"CANDIDATE"},
            "walls":[], "openings":[], "rooms":[]}, summary={}, preview_png=None)
    monkeypatch.setattr(engine, "trace_canonical_source_page", trace)
    result = engine.trace_structural_document(source, tmp_path / "out")
    assert calls == [1,3]
    assert result["selected_pages"] == [2,4]
    assert result["unresolved_pages"] == [3]
    assert not result["quantity_authorized"]
    assert not result["pages"][0]["hash_corrected_room_closure_verified"]
    assert json.loads((tmp_path / "out/geometry-report.json").read_text()) == result
