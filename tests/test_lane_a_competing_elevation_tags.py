"""Lane A: same printed tag must not lend elevation area to rival apertures."""
from types import SimpleNamespace as NS

from pb_live_physical_opening_void_composition import _competing_plan_tag_observation_ids


def _claim(tag_id, *, record_tag=None):
    return NS(authenticated_tag_observation_id=tag_id,
              record=None if record_tag is None else NS(tag_observation_id=record_tag))


def test_duplicate_plan_observation_is_contested_even_when_one_row_is_abstained():
    assert _competing_plan_tag_observation_ids({
        "aperture-a": _claim("printed-tag", record_tag="printed-tag"),
        "aperture-b": _claim("printed-tag"),
    }) == frozenset({"printed-tag"})


def test_distinct_printed_instances_are_not_collapsed_by_shared_schedule_type():
    assert not _competing_plan_tag_observation_ids({
        "aperture-a": _claim("printed-tag-a", record_tag="printed-tag-a"),
        "aperture-b": _claim("printed-tag-b", record_tag="printed-tag-b"),
    })


def test_one_opening_does_not_compete_with_its_own_schedule_record():
    assert not _competing_plan_tag_observation_ids({
        "aperture-a": _claim("printed-tag", record_tag="printed-tag"),
    })


def test_same_opening_with_inconsistent_tag_receipts_cannot_lend_elevation_area():
    assert _competing_plan_tag_observation_ids({
        "aperture-a": _claim("different-observation", record_tag="printed-tag"),
    }) == frozenset({"different-observation", "printed-tag"})
