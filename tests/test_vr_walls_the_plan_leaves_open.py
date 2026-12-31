"""The 3D model builds the walls a plan draws: not a way through it leaves open, and not the edge of an island bench."""
from __future__ import annotations

import fitz
import pytest

from pb_residential_source_fixtures import open_gaps
from pb_vr_ordered_geometry_exporter import _without_fittings_and_leaves, _without_open_gaps
from shapely.geometry import box

MM_PER_PT = 35.2778
M = 1000.0 / MM_PER_PT


def _wall(x, y0, y1):
    return {"start": [x, y0], "end": [x, y1], "thickness_mm": 90.0}


WALLS = [_wall(100.0, 0.0, 2.2 * M), _wall(100.0, 3.4 * M, 6.0 * M)]


def _line(a, b):
    return {"items": [("l", fitz.Point(*a), fitz.Point(*b))]}


def test_a_gap_with_nothing_drawn_along_it_is_open():
    floor_boards = [_line((60.0, y), (140.0, y)) for y in range(60, 100, 4)]       # they run across it
    (gap,) = open_gaps(floor_boards, WALLS, MM_PER_PT)
    assert gap == pytest.approx([100.0, 2.2 * M, 100.0, 3.4 * M], abs=0.01)


def test_a_gap_with_a_wall_drawn_in_thin_lines_is_not_open():
    faces = [_line((x, 2.2 * M), (x, 3.4 * M)) for x in (98.7, 101.3)]
    assert open_gaps(faces, WALLS, MM_PER_PT) == []


def test_a_gap_as_wide_as_a_room_is_not_a_way_through():
    assert open_gaps([], [_wall(100.0, 0.0, 2.0 * M), _wall(100.0, 6.0 * M, 8.0 * M)], MM_PER_PT) == []


def test_the_room_edge_over_an_open_gap_is_no_wall_but_a_doorway_keeps_its_own():
    k = 1.0 / M
    gaps = [[100.0, 2.2 * M, 100.0, 3.4 * M]]
    edge = ((100.0 * k, 2.2), (100.0 * k, 3.38))
    other = ((100.0 * k, 4.0), (100.0 * k, 5.0))
    assert _without_open_gaps([edge, other], gaps, [], scale_m=k, ox=0.0, oy=0.0) == [other]
    door = {"bounds_pdf_pts": [98.0, 2.4 * M, 102.0, 3.2 * M]}
    assert _without_open_gaps([edge, other], gaps, [door], scale_m=k, ox=0.0, oy=0.0) == [edge, other]


ROOM = [{"display_name": "KITCHEN", "poly_m": box(0.0, 0.0, 9.0, 7.0)}]
ISLAND = {"kind": "kitchen_island", "source": "drawn", "turn": 0, "bounds_pt": [3.0, 3.0, 5.9, 3.9]}


def _kept(lines):
    return _without_fittings_and_leaves(lines, ROOM, [ISLAND], [], scale_m=1.0, ox=0.0, oy=0.0)


def test_a_line_along_the_back_of_a_free_standing_island_is_no_wall():
    behind = ((3.0, 2.89), (5.9, 2.89))
    assert _kept([behind]) == []


def test_a_wall_an_island_stands_against_is_kept():
    behind, meets = ((3.0, 2.89), (5.9, 2.89)), ((5.95, 0.0), (5.95, 2.89))
    assert behind in _kept([behind, meets])
