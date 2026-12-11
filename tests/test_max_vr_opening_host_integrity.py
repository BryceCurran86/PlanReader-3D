import pytest
from pb_vr_source_plan_scene_builder import (
    SourceWallSegment, SourceOpeningCandidate, _project_openings_onto_walls,
)


def wall(id, y, length=4., path_id=1):
    return SourceWallSegment(id, "internal", (0., y), (length, y), .11, (path_id,))


def opening(id, x, y, width, authenticated=False, host_paths=()):
    return SourceOpeningCandidate(id, "window", "window", (x, y), width, True,
                                  physical_opening_authenticated=authenticated,
                                  host_wall_path_ids=host_paths)


def project(walls, openings):
    rejected = []
    result = _project_openings_onto_walls(walls, openings, wall_height_m=2.7,
                                          unhosted_out=rejected)
    return result, rejected


@pytest.mark.parametrize("reverse", [False, True])
def test_equal_distance_hosts_are_unresolved_regardless_of_input_order(reverse):
    walls = [wall("a", 0.), wall("b", .2)]
    if reverse:
        walls.reverse()
    result, rejected = project(walls, [opening("op", 2., .1, .8)])
    assert not any(result.values())
    assert rejected[0]["reasonCode"] == "ambiguous_host_wall"


def test_unique_nearest_host_is_retained():
    result, rejected = project([wall("a", 0.), wall("b", .2)], [opening("op", 2., .03, .8, True)])
    assert result["a"][0]["widthM"] == pytest.approx(.8)
    assert not result["b"] and not rejected


def test_unique_canonical_witness_resolves_equal_distance_preview_host():
    walls = [wall("a", 0., path_id=1), wall("b", .1, path_id=2)]
    result, rejected = project(
        walls, [opening("op", 2., .05, .8, host_paths=(2,))]
    )
    assert not result["a"] and result["b"][0]["widthM"] == pytest.approx(.8)
    assert not rejected


def test_authenticated_opening_cannot_be_shortened_or_shifted_to_fit():
    result, rejected = project([wall("a", 0., 1.)], [opening("op", .5, 0., 1., True)])
    assert not result["a"]
    assert rejected[0]["reasonCode"] == "authenticated_opening_outside_host"
    assert rejected[0]["widthM"] == 1.


def test_authenticated_opening_cannot_be_trimmed_to_resolve_neighbor():
    result, rejected = project([wall("a", 0.)], [
        opening("a1", 1.4, 0., .8, True), opening("a2", 2.17, 0., .8, True)])
    assert len(result["a"]) == 1
    assert rejected[0]["reasonCode"] == "overlapping_neighbor"


def test_nonfinite_opening_never_creates_scene_geometry():
    result, rejected = project([wall("a", 0.)], [opening("op", 2., 0., float("nan"))])
    assert not result["a"]
    assert rejected[0]["reasonCode"] == "invalid_source_opening_geometry"
