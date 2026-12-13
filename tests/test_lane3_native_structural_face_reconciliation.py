"""Candidate reconciliation regressions: no job-specific geometry or expected values."""
from dataclasses import replace
from types import SimpleNamespace as NS

from pb_gptmax_q5446_original_tiled_floor_customer import (
    _face_bound_span_witnesses, _reconcile_native_and_structural_face,
)
from pb_source_native_tiled_room_face_authority import NativeTiledRoomFace


def face(bounds, *, room="ROOM", page=1, hatch=(7,), polygon=()):
    x0, y0, x1, y1 = bounds
    return NativeTiledRoomFace(page, 1, room, bounds, x1-x0, y1-y0,
                               (2, 3, 4, 5), hatch, (360, 540),
                               polygon_pdf_pts=polygon, boundary_source_path_ids=(2, 3, 4, 5) if polygon else ())


def test_same_source_face_retains_native_identity_and_expansion_remains_candidate():
    small = face((0, 0, 10, 10))
    same = face((0, 0, 10, 10), polygon=((0,0),(10,0),(10,10),(0,10)))
    large = face((0, 0, 10, 15), polygon=((0,0),(10,0),(10,15),(0,15)))
    assert _reconcile_native_and_structural_face(small, same) == (small, None)
    assert _reconcile_native_and_structural_face(small, None) == (small, None)
    assert _reconcile_native_and_structural_face(small, large) == (large, None)
    for conflict in (replace(large, room_label="ANOTHER"), replace(large, page_number=2),
                     replace(large, hatch_support_source_path_ids=(99,)),
                     replace(large, boundary_source_path_ids=()),
                     replace(large, wall_support_source_path_ids=()),
                     replace(large, physical_source_verified=False),
                     replace(large, commercial_permission=True),
                     replace(large, raster_ocr_render_dpis=(360, 360))):
        chosen, why = _reconcile_native_and_structural_face(small, conflict)
        assert chosen is None and why


def test_partial_overlap_cannot_replace_source_owned_native_face():
    native = face((0, 0, 50, 70))
    structural = face((20, 0, 70, 70), polygon=((20,0),(70,0),(70,70),(20,70)))
    chosen, reason = _reconcile_native_and_structural_face(native, structural)
    assert chosen is None and reason == "native_structural_face_extent_conflict"


def test_expanded_face_requires_local_dimension_ends_on_each_axis():
    horizontal = NS(axis="x", bbox_pdf_pts=(0, 7, 10, 8))
    vertical = NS(axis="y", bbox_pdf_pts=(4, 0, 5, 15))
    stale = NS(axis="y", bbox_pdf_pts=(4, 0, 5, 10))
    foreign = NS(axis="x", bbox_pdf_pts=(0, 20, 10, 21))
    assert _face_bound_span_witnesses((horizontal, vertical, stale, foreign), (0, 0, 10, 15)) == (horizontal, vertical)
