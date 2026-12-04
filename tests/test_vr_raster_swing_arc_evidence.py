"""Swing-door arc evidence for raster gaps, and passage export without a door leaf.

Synthetic rasters only; no job coordinates, names or expected values.
"""
from __future__ import annotations

import cv2
import numpy as np
import pytest

from pb_vr_source_plan_scene_builder import (
    SourceOpeningCandidate,
    SourceWallSegment,
    _project_openings_onto_walls,
    _raster_swing_arc_evidence,
)

SPAN = 60
CX, CY = 200, 150  # horizontal gap from x=170 to x=230 on the line y=150


def _canvas() -> np.ndarray:
    img = np.zeros((300, 400), dtype=np.uint8)
    cv2.line(img, (60, CY), (CX - SPAN // 2, CY), 255, 6)
    cv2.line(img, (CX + SPAN // 2, CY), (340, CY), 255, 6)
    return img


def _arc(img: np.ndarray, hinge_x: int, side: int, radius: int) -> np.ndarray:
    # Closed position points from the hinge towards the other jamb; the sweep opens to ``side``.
    toward = 0 if hinge_x < CX else 180
    if side > 0:
        start, end = (toward, toward + 90) if toward == 0 else (90, 180)
    else:
        start, end = (270, 360) if toward == 0 else (180, 270)
    cv2.ellipse(img, (hinge_x, CY), (radius, radius), 0, start, end, 255, 2)
    return img


@pytest.mark.parametrize("hinge_x", [CX - SPAN // 2, CX + SPAN // 2])
@pytest.mark.parametrize("side", [1, -1])
def test_arc_on_any_hinge_and_side_is_evidence(hinge_x, side):
    img = _arc(_canvas(), hinge_x, side, SPAN)
    assert _raster_swing_arc_evidence(img, CX, CY, SPAN, horizontal=True)


def test_arc_with_hinge_on_the_wall_face_is_still_evidence():
    img = _canvas()
    cv2.ellipse(img, (CX - SPAN // 2, CY + 3), (SPAN - 2, SPAN - 2), 0, 0, 90, 255, 2)
    assert _raster_swing_arc_evidence(img, CX, CY, SPAN, horizontal=True)


def test_vertical_gap_arc_is_evidence():
    img = _arc(_canvas(), CX - SPAN // 2, 1, SPAN).T.copy()
    assert _raster_swing_arc_evidence(img, CY, CX, SPAN, horizontal=False)


def test_bare_gap_is_not_evidence():
    assert not _raster_swing_arc_evidence(_canvas(), CX, CY, SPAN, horizontal=True)


def test_open_leaf_line_without_sweep_is_not_evidence():
    img = _canvas()
    cv2.line(img, (CX - SPAN // 2, CY), (CX - SPAN // 2, CY + SPAN), 255, 2)
    assert not _raster_swing_arc_evidence(img, CX, CY, SPAN, horizontal=True)


def test_arc_of_a_much_smaller_radius_is_not_evidence():
    img = _arc(_canvas(), CX - SPAN // 2, 1, SPAN // 2)
    assert not _raster_swing_arc_evidence(img, CX, CY, SPAN, horizontal=True)


def test_arc_running_off_the_image_abstains():
    img = np.zeros((40, 400), dtype=np.uint8)
    cv2.ellipse(img, (170, 20), (SPAN, SPAN), 0, 0, 90, 255, 2)
    assert not _raster_swing_arc_evidence(img, 200, 20, SPAN, horizontal=True)


def test_passage_is_exported_without_a_door_leaf_or_mechanism():
    wall = SourceWallSegment("w1", "internal", (0.0, 0.0), (4.0, 0.0), 0.11, (1,))
    passage = SourceOpeningCandidate("op-p", "passage", "internal_passage", (2.0, 0.0), 1.0, True)
    door = SourceOpeningCandidate("op-d", "door", "internal_swing", (0.7, 0.0), 0.8, True, door_mechanism="swing")
    hosted = _project_openings_onto_walls([wall], [passage, door], wall_height_m=2.4)
    rows = {row["openingId"]: row for row in hosted["w1"]}
    assert rows["op-p"]["openingKind"] == "passage"
    assert "doorMechanism" not in rows["op-p"]
    assert rows["op-p"]["sillHeightM"] == 0.0
    assert rows["op-d"]["openingKind"] == "door"
    assert rows["op-d"]["doorMechanism"] == "swing"
