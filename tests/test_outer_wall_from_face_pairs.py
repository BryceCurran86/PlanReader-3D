"""The outer wall where its two faces are drawn but their ends are left open."""
from __future__ import annotations

import pytest
from shapely.geometry import LineString, box

from pb_residential_wall_envelope import _all_outdoors, _walls_between_face_pairs

MM = 35.2778


def _line(x0, y0, x1, y1):
    return LineString([(x / MM, y / MM) for x, y in ((x0, y0), (x1, y1))])


def test_two_faces_side_by_side_are_a_wall_even_with_open_ends():
    (strip,) = _walls_between_face_pairs([_line(0, 0, 5000, 0), _line(200, 240, 6000, 240)], box(0, 100, 1, 101), MM)
    assert strip.bounds == pytest.approx((200 / MM, 0, 5000 / MM, 240 / MM))


@pytest.mark.parametrize("other", [(0, 900, 5000, 900), (0, 30, 5000, 30), (4900, 240, 9000, 240)])
def test_lines_too_far_apart_too_close_or_barely_beside_each_other_are_not(other):
    assert _walls_between_face_pairs([_line(0, 0, 5000, 0), _line(*other)], box(900, 900, 901, 901), MM) == []


def test_a_strip_with_a_room_in_it_is_not_a_wall():
    assert _walls_between_face_pairs([_line(0, 0, 5000, 0), _line(0, 400, 5000, 400)], box(0, 0, 5000 / MM, 400 / MM), MM) == []


@pytest.mark.parametrize("name,outdoors", [("GARDEN", True), ("REFLECTIVE COURT", True), ("PATIO / DECK", True), ("DINING / CENTRAL COURTYARD / LIVING", False), ("", False)])
def test_an_open_plan_space_with_a_patio_in_it_is_still_indoors(name, outdoors):
    assert _all_outdoors(name) is outdoors
