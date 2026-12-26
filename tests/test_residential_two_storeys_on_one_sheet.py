"""A sheet that draws both floors of a house has two outlines, and they are not one slab."""
from pb_residential_storey_footprints import draws_several_storeys

TWO = {"exterior_wall_envelope": {"other_outer_rings_pdf_pts": [[[0, 0], [1, 0], [1, 1]]]}}


def test_two_storeys_named_and_two_outlines():
    assert draws_several_storeys(TWO, "UPPER FLOOR PLAN\nLOWER FLOOR PLAN")
    assert draws_several_storeys(TWO, "Floor Plan - Unit 1\nFirst FFL: 12.0\nGround FFL: 9.0")


def test_one_outline_or_one_storey_is_left_alone():
    assert not draws_several_storeys({"exterior_wall_envelope": {}}, "UPPER FLOOR PLAN\nLOWER FLOOR PLAN")
    assert not draws_several_storeys(TWO, "GROUND FLOOR PLAN\ntactile ground surface indicators")
