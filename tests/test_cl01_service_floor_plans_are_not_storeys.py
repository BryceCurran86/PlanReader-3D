"""A storey drawn again for a service trade is not another floor plan."""
import pytest

from pb_source_floor_plan_page_scope import NOT_FLOOR_PLAN, _infer_sheet_role, _title_view_types


@pytest.mark.parametrize("title", [
    "ELECTRICAL FIRST FLOOR PLAN", "ELECTRICAL GROUND FLOOR PLAN", "FIRST FLOOR ELECTRICAL PLAN", "LIGHTING FLOOR PLAN",
    "GROUND FLOOR LIGHTING LAYOUT", "ELECTRICAL PLAN", "Electrical Layout 2"])
def test_electrical_storey(title):
    types = _title_view_types(title)
    assert types == {"electrical_plan"}
    assert _infer_sheet_role(NOT_FLOOR_PLAN, tuple(types), is_mixed=False, title=title) == "electrical_plan"


@pytest.mark.parametrize("title", ["PLUMBING FIRST FLOOR PLAN", "GROUND FLOOR HYDRAULIC PLAN"])
def test_other_services(title):
    assert _title_view_types(title) == {"other_drawing"}


@pytest.mark.parametrize("title", ["FIRST FLOOR PLAN", "GROUND FLOOR PLAN", "PROPOSED FLOOR PLAN", "LEVEL 2 FLOOR PLAN"])
def test_real_storeys_stay_floor_plans(title):
    assert "floor_plan" in _title_view_types(title)
