import pytest

from pb_source_sliding_door_footprint_continuity import _unique_track_evidence


def test_duplicate_native_track_is_one_witness():
    assert _unique_track_evidence([(1, 20., 30.), (1, 20., 30.)]) == ((1, 20., 30.),)


def test_distinct_native_tracks_survive():
    assert _unique_track_evidence([(3, 40., 20.), (1, 10., 20.)]) == (
        (1, 10., 20.), (3, 40., 20.))


@pytest.mark.parametrize("second", [(1, 30., 20.), (1, 20., 40.)])
def test_conflicting_native_track_cannot_supply_support(second):
    assert _unique_track_evidence([(1, 20., 20.), second, (2, 40., 20.)]) == (
        (2, 40., 20.),)


@pytest.mark.parametrize("bad", [
    (-1, 20., 20.), (True, 20., 20.), (1, float("nan"), 20.),
    (1, 20., float("inf")), (1, 20., 0.), (1, 20., -5.),
])
def test_invalid_track_does_not_supply_support(bad):
    assert _unique_track_evidence([bad]) == ()


def test_nearly_equal_representations_do_not_multiply_support():
    result = _unique_track_evidence([(1, 20., 30.), (1, 20.01, 30.01)])
    assert len(result) == 1
    assert sum(track[2] for track in result) == pytest.approx(30.)
