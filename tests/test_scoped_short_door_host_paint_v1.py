from types import SimpleNamespace

import pytest

from pb_new_exterior_wall_preflight import _scoped_short_door_host_paint


def bridge(bounds, first=0, second=1):
    return SimpleNamespace(bounds_pdf_pts=bounds, first_host_path_id=first,
                           second_host_path_id=second)


def row(bounds, fill=(0, 0, 0)):
    return {"rect": bounds, "fill": fill}


def test_original_short_hosts_recovered_once():
    ink = [row((0, 0, 4, 2)), row((10, 0, 14, 2))]
    opening = bridge((4, 0, 10, 2))
    result = _scoped_short_door_host_paint([opening, opening], ink, set(), None)
    assert [p.bounds for p in result] == [(0, 0, 4, 2), (10, 0, 14, 2)]


def test_existing_wall_bar_not_reissued():
    ink = [row((0, 0, 4, 2)), row((10, 0, 14, 2))]
    result = _scoped_short_door_host_paint(
        [bridge((4, 0, 10, 2))], ink, {0}, None)
    assert [p.bounds for p in result] == [(10, 0, 14, 2)]


def test_excluded_aperture_cannot_supply_host_paint():
    ink = [row((0, 0, 4, 2)), row((10, 0, 14, 2))]
    assert not _scoped_short_door_host_paint(
        [bridge((4, 0, 10, 2))], ink, set(), ((-1, -1, 3, 3),))


def test_outside_host_not_reintroduced():
    ink = [row((0, 0, 4, 2)), row((10, 0, 14, 2))]
    result = _scoped_short_door_host_paint(
        [bridge((4, 0, 10, 2))], ink, set(), ((-1, -1, 9, 3),))
    assert [p.bounds for p in result] == [(0, 0, 4, 2)]


@pytest.mark.parametrize("bad", [
    {}, row(None), row((0, 0, 0, 2)), row((0, 0, float("nan"), 2)),
    row((0, 0, 4, 2), None), row((0, 0, 4, 2), (0.8, 0.8, 0.8)),
    row((0, 0, 4, 2), (0, float("nan"), 0)),
    row((0, 0, 4, 2), (-1, 0, 0)),
])
def test_invalid_host_never_creates_wall_paint(bad):
    assert not _scoped_short_door_host_paint(
        [bridge((4, 0, 10, 2), first=0, second=99)], [bad], set(), None)
