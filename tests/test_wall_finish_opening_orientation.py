import pytest
from shapely.geometry import box
from pb_wall_finish_opening_orientation import _unique_orientation
from pb_wall_finish_section_allocation import WallFinishRegion, review_elevation_finish_region_geometry

HOST=box(100,100,500,340)
GROSS=box(0,0,4,2.4)
VOID=box(.5,0,1.3,2.1)
NET=GROSS.difference(VOID)


def orientation(pairs, net=NET):
    return _unique_orientation(host=HOST,gross=GROSS,net=net,pairs=pairs,
                               metres_per_point=.01)


def test_opening_position_proves_left_or_right():
    assert orientation(((box(150,130,230,340),VOID),))=="left"
    assert orientation(((box(370,130,450,340),VOID),))=="right"


def test_wrong_position_and_incomplete_roster_refuse():
    with pytest.raises(ValueError,match="positions_conflict"):
        orientation(((box(250,130,330,340),VOID),))
    with pytest.raises(ValueError,match="roster_incomplete"):
        orientation(((box(150,130,230,340),VOID),),
                    NET.difference(box(2,1,3,2)))


def test_symmetric_opening_cannot_choose_orientation():
    v=box(1.5,0,2.5,2.1)
    assert orientation(((box(250,130,350,340),v),),GROSS.difference(v)) is None


def test_authenticated_orientation_resolves_asymmetric_finish():
    regions=(WallFinishRegion("tile","WT1","tile",box(100,100,250,340)),
             WallFinishRegion("paint","IPF2","paint",box(250,100,500,340)))
    with pytest.raises(ValueError,match="horizontal orientation"):
        review_elevation_finish_region_geometry(gross=GROSS,net=NET,host=HOST,
                source_regions=regions,metres_per_point=.01)
    result=review_elevation_finish_region_geometry(gross=GROSS,net=NET,host=HOST,
                source_regions=regions,metres_per_point=.01,orientation="left")
    assert result["coordinate_status"]=="opening_frame_registered"
    assert len(result["region_geometry"])==2
    assert {x["region_id"]:x["net_area_m2"] for x in result["sections"]}==pytest.approx(
        {"tile":1.92,"paint":6.0})
