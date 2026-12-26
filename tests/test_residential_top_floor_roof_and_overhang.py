"""The roof plan read for a top floor, and a floor above that reaches past the lowest one."""
import pytest
from shapely.geometry import box

from pb_residential_roof_exterior_costing import roof_is_only_over
from pb_residential_storey_footprints import floor_above_past_this_one_m2

MM = 100.0          # 10 points to a metre
UPPER = box(0, 0, 100, 80)


@pytest.mark.parametrize("drawn,own", [
    ({"roof_plan_m2": 102.0, "eave_widths_mm": [600], "laid_over_floor_plan": True}, True),
    ({"roof_plan_m2": 150.0, "eave_widths_mm": [600], "laid_over_floor_plan": True}, False),        # the lower roofs are in it too
    ({"roof_plan_m2": 102.0, "eave_widths_mm": [600], "laid_over_floor_plan": False}, False)])
def test_only_a_roof_that_fits_the_top_floor_is_its_own(drawn, own):
    assert roof_is_only_over(UPPER, drawn, MM) is own


def test_a_garage_beside_the_lower_floor_is_said_to_reach_past_it():
    storey = {"outline_above": box(0, 0, 100, 120)}
    assert floor_above_past_this_one_m2(UPPER, storey, MM) == pytest.approx(40.0)


@pytest.mark.parametrize("storey", [None, {"outline_above": box(0, 0, 100, 82)}, {"outline_above": box(0, 0, 100, 120), "storey_below": True}])
def test_a_wall_line_apart_or_a_higher_storey_says_nothing(storey):
    assert floor_above_past_this_one_m2(UPPER, storey, MM) == 0.0
