"""Scoped production preview regressions; no customer authority."""
from types import SimpleNamespace
from unittest.mock import patch
import fitz
import pytest
from shapely.geometry import box
import pb_layered_wall_doorway_room_ring_shadow as canonical
from pb_migration_contracts import EvidenceResolutionStatus
from pb_next_wall_ring_preview import (
    build_production_dark_wall_preview, _contained_preview_drawings,
    _preview_ring_is_room,
)
from pb_user_assisted_review_topology import BarrierRecorder

SHA = "a" * 64
VIEW = (0, 0, 250, 250)

def test_missing_viewport_does_not_trace_whole_sheet():
    with patch.object(canonical, "build_layered_wall_doorway_room_rings") as build:
        build_production_dark_wall_preview([{"items": ("ink",)}], source_sha256=SHA, page_index=0)
        assert build.call_args.args == ([],)

def test_strict_production_options_and_native_path_positions():
    rows = [{"rect": fitz.Rect(10,10,20,20)}, {"rect": fitz.Rect(260,10,290,20)}]
    with patch.object(canonical, "build_layered_wall_doorway_room_rings") as build:
        build_production_dark_wall_preview(rows, source_sha256=SHA, page_index=0, viewport_pdf_pts=VIEW)
        assert build.call_args.args[0][0] is rows[0]
        assert not build.call_args.args[0][1]["items"]
        for key in ("dark_painted_wall_source", "door_jamb_returns", "jamb_caps_must_be_wall_ends",
                    "wall_mounted_symbol_exclusion", "sliding_leaf_frame_closure", "aperture_complete_closures"):
            assert build.call_args.kwargs[key] is True

@pytest.mark.parametrize("filled", [True, False])
def test_table_and_crossing_paths_excluded_without_renumbering(filled):
    with fitz.open() as doc:
        page = doc.new_page(width=500, height=300)
        for rect in ((20,20,220,24),(280,20,400,24),(240,20,280,24),(20,216,220,220)):
            page.draw_rect(fitz.Rect(*rect), color=None if filled else (0,0,0),
                           fill=(0,0,0) if filled else None, width=0.5)
        rows = page.get_drawings()
        scoped = _contained_preview_drawings(rows, VIEW)
        assert len(scoped) == len(rows)
        assert scoped[0] is rows[0] and scoped[3] is rows[3]
        assert not scoped[1]["items"] and not scoped[2]["items"]

def test_narrow_wall_pocket_and_view_edge_rejected():
    strip = SimpleNamespace(x0=10,y0=10,x1=14,y1=100,polygon=box(10,10,14,100),
                            native_path_indices=lambda: (0,))
    def ring(x1):
        return SimpleNamespace(polygon_pdf_pts=((14,10),(x1,10),(x1,100),(14,100)),
                               bounding_wall_path_indices=(0,),
                               status=EvidenceResolutionStatus.CANDIDATE)
    assert not _preview_ring_is_room(ring(16), [strip], VIEW)
    assert _preview_ring_is_room(ring(100), [strip], VIEW)
    assert not _preview_ring_is_room(ring(250), [strip], VIEW)

def test_empty_source_never_fabricates_barriers():
    recorder = BarrierRecorder()
    result = build_production_dark_wall_preview([], source_sha256=SHA, page_index=0,
                                                viewport_pdf_pts=VIEW, barrier_observer=recorder)
    assert not result.rings and not recorder.strips
