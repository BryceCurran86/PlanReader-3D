import numpy as np
import cv2
from pb_raster_perimeter_candidate import trace_closed_inside_face_pixels


def _plan():
    image = np.full((240, 320, 3), 255, dtype=np.uint8)
    cv2.rectangle(image, (30, 30), (285, 205), (0, 0, 0), 6)
    return image


def test_source_closed_ring_excludes_outdoor_space():
    image = _plan()
    cv2.line(image, (150, 30), (150, 205), (0, 0, 0), 5)
    ring, reason = trace_closed_inside_face_pixels(image, pixels_per_pt=1.)
    assert reason == "raster_closed_inside_face_candidate_unverified"
    assert min(x for x,y in ring) > 30 and max(x for x,y in ring) < 285
    assert min(y for x,y in ring) > 30 and max(y for x,y in ring) < 205


def test_real_gap_cannot_be_filled():
    image = _plan()
    image[20:42, 120:150] = 255
    ring, reason = trace_closed_inside_face_pixels(image, pixels_per_pt=1.)
    assert not ring and reason == "raster_perimeter_no_substantial_closed_region"


def test_two_distinct_buildings_abstain():
    image = np.full((240, 320, 3), 255, dtype=np.uint8)
    cv2.rectangle(image, (20, 20), (140, 200), (0,0,0), 5)
    cv2.rectangle(image, (170, 20), (300, 200), (0,0,0), 5)
    ring, reason = trace_closed_inside_face_pixels(image, pixels_per_pt=1.)
    assert not ring and reason == "raster_perimeter_competing_closed_regions"


def test_green_ink_cannot_close_gap():
    image = _plan()
    image[20:42, 120:150] = (0, 100, 0)
    assert not trace_closed_inside_face_pixels(image, pixels_per_pt=1.)[0]
