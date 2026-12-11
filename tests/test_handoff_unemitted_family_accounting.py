"""A family with sealed rows is never listed as unemitted, whatever its run is called."""
from types import SimpleNamespace as NS

from tools.run_source_closed_project_handoff import _EXPECTED_FAMILIES_BY_GROUP, _published_quantity_families


def _run(*families):
    return NS(quantities=[NS(family=family) for family in families])


def test_ceiling_run_counts_for_the_family_its_rows_carry():
    published = _published_quantity_families([("ceiling_area", _run("ceiling_lining", "ceiling_lining"))])
    assert {"ceiling_area", "ceiling_lining"} <= published


def test_linear_openings_need_both_axes():
    assert "opening_linear" in _published_quantity_families([("opening_metric_axes", _run("opening_width", "opening_height"))])
    for one in ("opening_width", "opening_height"):
        assert "opening_linear" not in _published_quantity_families([("opening_metric_axes", _run(one))])


def test_families_without_rows_stay_unemitted():
    published = _published_quantity_families([("opening_area", _run("opening_area")), ("other", NS())])
    missing = set(_EXPECTED_FAMILIES_BY_GROUP["all"]) - published
    assert {"opening_count", "opening_linear", "wall_net_area", "floor_area", "ceiling_lining"} <= missing
    assert "opening_area" not in missing
