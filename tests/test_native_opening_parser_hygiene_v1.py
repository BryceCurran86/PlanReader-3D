from types import SimpleNamespace

import pytest

from pb_source_window_footprint_continuity import _line, _point, _rect, _words


@pytest.mark.parametrize("items", [None, 1, "", [None], [()], [("l",)], [("re", 1, 2)]])
def test_invalid_line_items_abstain(items):
    assert _line({"items": items}) is None


def test_valid_line_survives():
    p = SimpleNamespace(x=1, y=2)
    q = SimpleNamespace(x=4, y=2)
    assert _line({"items": [("l", p, q)]}) == ((1., 2.), (4., 2.))


@pytest.mark.parametrize("bounds", [
    (0, 0, 0, 1), (2, 0, 1, 1), (0, 2, 1, 1),
    (0, 0, float("inf"), 1), (0, 0, 10**400, 1),
])
def test_invalid_label_and_rectangle_are_rejected(bounds):
    assert _words([{"text": "ASW", "bbox_pdf_pts": bounds}]) == []
    assert _rect({"rect": bounds}) is None


def test_valid_native_label_and_rectangle_survive():
    bounds = (0, 0, 2, 1)
    assert _words([{"text": "ASW", "bbox_pdf_pts": bounds}]) == [("ASW", bounds)]
    assert _rect({"rect": bounds}) == bounds


def test_point_numeric_overflow_abstains():
    assert _point(SimpleNamespace(x=10**400, y=0)) is None
