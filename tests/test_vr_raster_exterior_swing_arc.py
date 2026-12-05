"""Exterior swing-door typing for raster gaps: a concentric leaf sweep, not any band ink.

Synthetic rasters only; no job coordinates, names or expected values. Two
drafting styles are covered: a thin single-stroke arc and a heavier arc drawn
from a hinge set on the wall face. Negative cases cover stripe/hatch edges that
cross the radial band, which the internal-door test admits.
"""
from __future__ import annotations

import cv2
import numpy as np
import pytest

from pb_vr_source_plan_scene_builder import (
    _raster_exterior_swing_arc_evidence,
    _raster_swing_arc_evidence,
)

SPAN = 60
CX, CY = 200, 150


def _canvas() -> np.ndarray:
    img = np.zeros((300, 400), dtype=np.uint8)
    cv2.line(img, (60, CY), (CX - SPAN // 2, CY), 255, 6)
    cv2.line(img, (CX + SPAN // 2, CY), (340, CY), 255, 6)
    return img


def _arc(img: np.ndarray, hinge_x: int, side: int, radius: int, thick: int = 2) -> np.ndarray:
    toward = 0 if hinge_x < CX else 180
    if side > 0:
        start, end = (toward, toward + 90) if toward == 0 else (90, 180)
    else:
        start, end = (270, 360) if toward == 0 else (180, 270)
    cv2.ellipse(img, (hinge_x, CY), (radius, radius), 0, start, end, 255, thick)
    return img


def _stripes(img: np.ndarray, side: int, pitch: int, band: int) -> np.ndarray:
    # Outlined diagonal marking bands beside the gap: each band is two parallel
    # edge strokes ``band`` apart, repeated every ``pitch`` px.
    for off in range(-180, 260, pitch):
        for edge in (0, band):
            x0 = CX - 60 + off + edge
            cv2.line(img, (x0, CY + side * 4), (x0 + 106, CY + side * 110), 255, 2)
    return img


STRIPE_STYLES = [
    pytest.param(84, 28, id="marking-bands-pitch-above-span"),
    pytest.param(18, 9, id="dense-hatch"),
]


@pytest.mark.parametrize("hinge_x", [CX - SPAN // 2, CX + SPAN // 2])
@pytest.mark.parametrize("side", [1, -1])
def test_thin_arc_on_any_hinge_and_side_is_exterior_door(hinge_x, side):
    img = _arc(_canvas(), hinge_x, side, SPAN)
    assert _raster_exterior_swing_arc_evidence(img, CX, CY, SPAN, horizontal=True)


def test_heavy_arc_hinged_on_wall_face_is_exterior_door():
    img = _canvas()
    cv2.ellipse(img, (CX - SPAN // 2, CY + 3), (SPAN - 2, SPAN - 2), 0, 0, 90, 255, 3)
    assert _raster_exterior_swing_arc_evidence(img, CX, CY, SPAN, horizontal=True)


def test_vertical_gap_arc_is_exterior_door():
    img = _arc(_canvas(), CX - SPAN // 2, 1, SPAN).T.copy()
    assert _raster_exterior_swing_arc_evidence(img, CY, CX, SPAN, horizontal=False)


def test_bare_exterior_gap_is_not_a_door():
    assert not _raster_exterior_swing_arc_evidence(_canvas(), CX, CY, SPAN, horizontal=True)


@pytest.mark.parametrize("pitch,band", STRIPE_STYLES)
@pytest.mark.parametrize("side", [1, -1])
def test_stripe_edges_beside_the_gap_are_not_an_exterior_door(side, pitch, band):
    img = _stripes(_canvas(), side, pitch, band)
    assert not _raster_exterior_swing_arc_evidence(img, CX, CY, SPAN, horizontal=True)


def test_dense_hatch_satisfies_the_band_only_test_but_not_the_exterior_gate():
    img = _stripes(_canvas(), 1, 18, 9)
    assert _raster_swing_arc_evidence(img, CX, CY, SPAN, horizontal=True)
    assert not _raster_exterior_swing_arc_evidence(img, CX, CY, SPAN, horizontal=True)


def test_arc_over_a_hatched_sweep_is_not_an_exterior_door():
    # A real-looking arc whose sector is filled with hatch is not clear floor.
    img = _arc(_stripes(_canvas(), 1, 18, 9), CX - SPAN // 2, 1, SPAN)
    assert not _raster_exterior_swing_arc_evidence(img, CX, CY, SPAN, horizontal=True)


def test_arc_with_a_few_strokes_in_the_sweep_is_still_an_exterior_door():
    img = _arc(_canvas(), CX - SPAN // 2, 1, SPAN)
    cv2.line(img, (CX - 20, CY + 10), (CX - 20, CY + 40), 255, 2)
    assert _raster_exterior_swing_arc_evidence(img, CX, CY, SPAN, horizontal=True)


def test_arc_at_a_different_radius_is_not_an_exterior_door():
    # A sweep for a much narrower leaf does not reach the gap's jamb radius.
    img = _arc(_canvas(), CX - SPAN // 2, 1, SPAN // 2)
    assert not _raster_exterior_swing_arc_evidence(img, CX, CY, SPAN, horizontal=True)


def test_exterior_gate_is_never_looser_than_the_internal_test():
    rng = np.random.default_rng(7)
    for _ in range(40):
        img = _canvas()
        for _ in range(int(rng.integers(3, 15))):
            p = tuple(int(v) for v in rng.integers(0, 300, 2))
            q = tuple(int(v) for v in rng.integers(0, 300, 2))
            cv2.line(img, p, q, 255, 2)
        if _raster_exterior_swing_arc_evidence(img, CX, CY, SPAN, horizontal=True):
            assert _raster_swing_arc_evidence(img, CX, CY, SPAN, horizontal=True)
