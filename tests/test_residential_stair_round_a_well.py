"""A stair that climbs round a well in short flights is one stair, though no flight has five treads."""
import fitz
import pytest

from pb_residential_stair_wells import find_stair_wells

MM = 35.28


def line(x0, y0, x1, y1):
    return {"color": (0, 0, 0), "items": [("l", fitz.Point(x0, y0), fitz.Point(x1, y1))]}


def flight(axis, at, lo, hi, going=7.1, n=4):
    return [line(lo, at + i * going, hi, at + i * going) if axis == "h" else line(at + i * going, lo, at + i * going, hi) for i in range(n)]


# up the left, across the bottom, down the right, round a well 21 pt wide
STAIR = [*flight("v", 100, 100, 129), *flight("h", 131, 122, 151), *flight("v", 100, 154, 183)]
UP = [(96, 140, 101, 146, "up", 0, 0, 0)]


def test_three_short_flights_round_a_well_are_one_stair():
    wells = find_stair_wells(STAIR, UP, [], MM)
    assert len(wells) == 1
    assert wells[0]["tread_lines"] == [4, 4, 4] and wells[0]["directions"] == ["UP"]
    assert wells[0]["bbox_pdf_pts"] == pytest.approx([100, 100, 151, 183], abs=0.5)


def test_it_is_no_stair_without_its_mark():
    assert find_stair_wells(STAIR, [], [], MM) == []


def test_two_flights_or_another_going_are_no_stair():
    assert find_stair_wells(STAIR[:8], UP, [], MM) == []
    uneven = [*flight("v", 100, 100, 129), *flight("h", 131, 122, 151, going=9.0), *flight("v", 100, 154, 183)]
    assert find_stair_wells(uneven, UP, [], MM) == []
