from __future__ import annotations

from types import SimpleNamespace

import fitz

from pb_viewport_segmentation import (
    _axis_aligned_long_source_lines,
    _drawing_vector_primitive_count,
    _text_fragments,
    calibrate_viewport_layout,
    extract_vector_frames,
)


class _Page:
    def __init__(self) -> None:
        self.rect = SimpleNamespace(width=600.0, height=400.0)
        self.text_calls = {"words": 0, "dict": 0, "blocks": 0}
        self.drawing_calls = 0

    def get_text(self, mode: str):
        self.text_calls[mode] += 1
        if mode == "words":
            return [(10.0, 10.0, 40.0, 20.0, "PLAN", 0, 0, 0)]
        if mode == "dict":
            return {"blocks": []}
        if mode == "blocks":
            return []
        raise AssertionError(f"unexpected mode: {mode}")

    def get_drawings(self):
        self.drawing_calls += 1
        return []


def test_viewport_helpers_share_native_page_parses() -> None:
    page = _Page()
    calibration = calibrate_viewport_layout(page)

    assert _text_fragments(page) == []
    assert _text_fragments(page) == []
    assert extract_vector_frames(page, calibration) == []
    assert _axis_aligned_long_source_lines(page, calibration) == ((), ())
    assert (
        _drawing_vector_primitive_count(
            page,
            (0.0, 0.0, 300.0, 300.0),
            calibration,
        )
        == 0
    )

    assert page.text_calls == {"words": 1, "dict": 1, "blocks": 1}
    assert page.drawing_calls == 1


def test_optional_content_visibility_invalidates_viewport_text_and_cache_keys():
    from pb_page_source_digest import page_source_digest
    from pb_viewport_segmentation import (
        _page_text,
        _segment_page_viewports_cache_key,
        segment_page_viewports,
    )

    with fitz.open() as doc:
        layer = doc.add_ocg("Plan")
        page = doc.new_page()
        page.insert_text((72, 72), "FLOOR PLAN", oc=layer)
        data = doc.tobytes()
    options = dict(
        page_number=1,
        source_connected_table_cell_shadow=False,
        source_native_multipath_semantic_frame_shadow=False,
        source_connected_text_cell_plan_frame_shadow=False,
    )
    with fitz.open(stream=data, filetype="pdf") as doc:
        page = doc[0]
        assert _page_text(page, "words")
        assert _page_text(page, "dict")["blocks"]
        assert page_source_digest(page) is None
        assert _segment_page_viewports_cache_key(page, **options) is None
        assert [view.label for view in segment_page_viewports(page, page_number=1)] == ["FLOOR PLAN"]
        doc.set_layer_ui_config(doc.layer_ui_configs()[0]["number"], 2)
        assert not doc.is_dirty
        assert _page_text(page, "words") == page.get_text("words") == []
        assert _page_text(page, "dict") == page.get_text("dict")
        assert segment_page_viewports(page, page_number=1) == []
        doc.set_layer_ui_config(doc.layer_ui_configs()[0]["number"], 1)
        assert [view.label for view in segment_page_viewports(page, page_number=1)] == ["FLOOR PLAN"]
    with fitz.open(stream=data, filetype="pdf") as other:
        assert [view.label for view in segment_page_viewports(other[0], page_number=1)] == ["FLOOR PLAN"]


def test_optional_content_does_not_consume_worker_views(monkeypatch):
    import pb_viewport_segmentation as segmentation

    with fitz.open() as doc:
        doc.add_ocg("Plan")
        page = doc.new_page()
        monkeypatch.setattr(segmentation, "active_workers", lambda: object())

        def unexpected_worker_read(*args):
            raise AssertionError("layered pages must not consume worker views")

        monkeypatch.setattr(segmentation, "ready_value", unexpected_worker_read)
        assert segmentation._views_read_by_a_worker(page, 1) is None
