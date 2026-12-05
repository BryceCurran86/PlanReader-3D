"""Production-compatible preview fallback preserves canonical barrier provenance."""
from unittest.mock import patch
import fitz
import pytest

import pb_layered_wall_doorway_room_ring_shadow as canonical
from pb_next_wall_ring_preview import build_production_dark_wall_preview
from pb_user_assisted_review_topology import BarrierRecorder

SHA = "a" * 64

def test_dark_wall_preview_uses_strict_production_options():
    with patch.object(canonical, "build_layered_wall_doorway_room_rings") as build:
        result = build_production_dark_wall_preview([], source_sha256=SHA, page_index=0)
        assert result is build.return_value
        assert build.call_args.kwargs == dict(
            source_sha256=SHA, page_index=0, dark_painted_wall_source=True,
            door_jamb_returns=True, jamb_caps_must_be_wall_ends=True,
            wall_mounted_symbol_exclusion=True, sliding_leaf_frame_closure=True,
            aperture_complete_closures=True, barrier_observer=None,
        )

@pytest.mark.parametrize("filled", [True, False])
def test_dark_wall_preview_matches_canonical_and_records_native_barriers(filled):
    with fitz.open() as doc:
        page = doc.new_page(width=300, height=300)
        if filled:
            for rect in ((20,20,220,24),(20,216,220,220),
                         (20,24,24,216),(216,24,220,216)):
                page.draw_rect(fitz.Rect(*rect), color=None, fill=(0,0,0))
        else:
            for offset in (20,24):
                page.draw_rect(fitz.Rect(offset,offset,240-offset,240-offset),
                               color=(0,0,0), width=0.5)
        drawings = page.get_drawings()
        recorder = BarrierRecorder()
        expected = canonical.build_layered_wall_doorway_room_rings(
            drawings, source_sha256=SHA, page_index=0,
            dark_painted_wall_source=True, door_jamb_returns=True,
            jamb_caps_must_be_wall_ends=True, wall_mounted_symbol_exclusion=True,
            sliding_leaf_frame_closure=True, aperture_complete_closures=True,
        )
        observed = build_production_dark_wall_preview(
            drawings, source_sha256=SHA, page_index=0, barrier_observer=recorder,
        )
        assert observed == expected
        if observed.wall_strip_count:
            assert recorder.strips
            assert all(0 <= key[0] < len(drawings) for key in recorder.strips)
        assert all(not ring.takeoff_eligible and not ring.commercial_projection_allowed
                   for ring in observed.rings)

def test_empty_source_never_fabricates_barriers():
    recorder = BarrierRecorder()
    result = build_production_dark_wall_preview(
        [], source_sha256=SHA, page_index=0, barrier_observer=recorder,
    )
    assert not result.rings
    assert not recorder.strips
