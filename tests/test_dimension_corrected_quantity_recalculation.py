import pytest
from pb_dimension_corrected_quantity_recalculation import (
    room_metrics, ceiling_plane_area, wall_face_metrics, material_cost,
)

SHELL=((0,0),(4000,0),(4000,3000),(0,3000))
HOLE=((1000,1000),(2000,1000),(2000,2000),(1000,2000))


def test_room_hole_and_perimeter():
    assert room_metrics(SHELL,(HOLE,)) == {"plan_area_m2":11,"boundary_length_m":18}


def test_independent_ceiling_plane():
    assert ceiling_plane_area(SHELL,(HOLE,),rise_per_run_x=0,rise_per_run_y=0)==11
    assert ceiling_plane_area(SHELL,(HOLE,),rise_per_run_x=.75,rise_per_run_y=0)==pytest.approx(13.75)


def test_wall_deductions_use_union():
    assert wall_face_metrics(length_m=4,height_m=3,openings=[(1,2,0,2),(1.5,2.5,1,2)])=={
        "gross_m2":12,"opening_deduction_m2":2.5,"net_m2":9.5}


def test_outside_opening_rejected():
    with pytest.raises(ValueError):
        wall_face_metrics(length_m=4,height_m=3,openings=[(3,5,0,2)])


def test_material_cost():
    assert material_cost(100,coverage_per_unit=10,coats=2,waste_fraction=.1,unit_rate=20)==pytest.approx(
        {"material_units":22,"material_cost":440})


def test_bad_polygon_rejected():
    with pytest.raises(ValueError):
        room_metrics(((0,0),(1,1),(0,1),(1,0)))
