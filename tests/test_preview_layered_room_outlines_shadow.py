"""The preview's opt-in layered room outlines: additive, read only when the preview has no room, and without any authority."""
from __future__ import annotations

import hashlib

import fitz
import pytest

import pb_layered_room_outline_preview_shadow as shadow
import pb_new_source_trace_preview as canonical
from tools import run_canonical_source_native_preview as runner

KEY = "layered_room_outlines"
SHA = "ef" * 32


def _walls(*, gap=False):
    """Two rooms side by side, painted as black wall bands; ``gap`` leaves the outside wall of the left room open."""
    bands = [(0, 0, 400, 6), (0, 194, 400, 200), (0, 0, 6, 200), (394, 0, 400, 200), (197, 6, 203, 194)]
    if gap:
        bands[2:3] = [(0, 0, 6, 70), (0, 130, 6, 200)]
    return [fitz.Rect(x0 + 60, y0 + 60, x1 + 60, y1 + 60) for x0, y0, x1, y1 in bands]


def _rows(**kw):
    return [{"layer": "", "fill": (0.0, 0.0, 0.0), "color": None, "width": None, "fill_opacity": 1.0, "items": [("re", rect, 1)]}
            for rect in _walls(**kw)]


def _block(rows, **kw):
    return shadow.layered_room_outlines(rows, **{**dict(source_sha256=SHA, page_index=0, preview_room_count=0, native_vector_rows=True), **kw})


def test_both_rooms_are_reported_as_candidates_without_any_authority():
    block = _block(_rows())
    assert block["builder_called"] and block["candidate_count"] == 2 and block["unresolved_count"] == 0
    assert not any(block[flag] for flag in ("applied_to_preview_topology", "quantity_authorized", "commercial_publishable"))
    assert all(outline["metric_area_issued"] is False and outline["source_wall_path_indices"] for outline in block["outlines"])
    assert block == _block(_rows())


def test_a_room_open_to_the_outside_is_not_reported():
    assert _block(_rows(gap=True))["candidate_count"] == 1


@pytest.mark.parametrize("change,reason", [
    (dict(preview_room_count=3), "preview_already_has_room_candidates"), (dict(native_vector_rows=False), "no_native_vector_wall_rows")])
def test_the_builder_is_not_called_when_the_preview_has_rooms_or_the_page_is_raster(monkeypatch, change, reason):
    def refuse(*_a, **_k):
        raise AssertionError("called")
    monkeypatch.setattr(shadow, "build_layered_wall_doorway_room_rings", refuse)
    block = _block(_rows(), **change)
    assert block["reason"] == reason and block["builder_called"] is False and block["outlines"] == []


def test_the_preview_is_unchanged_except_for_the_one_key(tmp_path):
    path = tmp_path / "scene.pdf"
    with fitz.open() as document:
        page = document.new_page(width=520, height=320)
        for rect in _walls():
            page.draw_rect(rect, color=None, fill=(0, 0, 0))
        document.save(path)
    off, off_png = canonical.source_native_trace_preview(path, 0)
    on, on_png = canonical.source_native_trace_preview(path, 0, layered_room_outlines=True)
    assert KEY not in off and {k: v for k, v in on.items() if k != KEY} == off and on_png == off_png
    runner.validate_layered_room_outlines(on[KEY], expected_source_sha256=hashlib.sha256(path.read_bytes()).hexdigest(), expected_page_index=0)
    with pytest.raises(ValueError, match="layered_room_outlines_must_be_bool"):
        canonical.source_native_trace_preview(path, 0, layered_room_outlines=1)


@pytest.mark.parametrize("change", [
    dict(source_sha256="0" * 64), dict(page_index=4), dict(quantity_authorized=True), dict(commercial_publishable=True),
    dict(applied_to_preview_topology=True), dict(outlines=None), dict(outlines=[{"metric_area_issued": True}])])
def test_the_runner_refuses_a_block_that_is_foreign_or_claims_authority(change):
    good = _block(_rows())
    runner.validate_layered_room_outlines(good, expected_source_sha256=SHA, expected_page_index=0)
    with pytest.raises(runner.WrongTraceRoute):
        runner.validate_layered_room_outlines({**good, **change}, expected_source_sha256=SHA, expected_page_index=0)
