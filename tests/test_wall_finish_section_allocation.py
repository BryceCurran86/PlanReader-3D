import pytest
from shapely.geometry import box, Polygon
from shapely.ops import unary_union
from pb_wall_finish_section_allocation import WallFinishRegion, allocate_wall_finish_regions


def region(name, shape, code="WT1"):
    return WallFinishRegion(name, code, "tile" if code=="WT1" else "paint", shape)


def test_mixed_height_wall_allocates_each_opening_once():
    gross=box(0,0,4,2.4)
    # Door crosses both finishes; window crosses the transition too.
    voids=unary_union([box(.5,0,1.3,2.1),box(2,0.8,3,1.8)])
    net=gross.difference(voids)
    tile=region("tile",box(0,0,4,1.2))
    paint=region("paint",box(0,1.2,4,2.4),"IPF2")
    rows=allocate_wall_finish_regions(gross=gross,net=net,regions=(tile,paint))
    got={r.region_id:r for r in rows}
    assert got["tile"].gross_area_m2==pytest.approx(4.8)
    assert got["tile"].opening_deduction_m2==pytest.approx(1.36)
    assert got["tile"].net_area_m2==pytest.approx(3.44)
    assert got["paint"].opening_deduction_m2==pytest.approx(1.32)
    assert got["paint"].net_area_m2==pytest.approx(3.48)
    assert sum(r.net_area_m2 for r in rows)==pytest.approx(net.area)
    assert rows==allocate_wall_finish_regions(gross=gross,net=net,regions=(paint,tile))


def test_full_height_shower_and_low_skirting_remain_independent():
    gross=box(0,0,3,2.4)
    tile=unary_union([box(0,0,.9,2.4),box(.9,0,3,.2)])
    paint=gross.difference(tile)
    door=box(1.5,0,2.3,2)
    rows=allocate_wall_finish_regions(gross=gross,net=gross.difference(door),
        regions=(region("tile",tile),region("paint",paint,"IPF2")))
    got={r.region_id:r for r in rows}
    assert got["tile"].net_area_m2==pytest.approx(2.42)
    assert got["paint"].net_area_m2==pytest.approx(3.18)


@pytest.mark.parametrize("regions",[
    (region("a",box(0,0,2,2)),region("b",box(1,0,4,2),"IPF2")),
    (region("a",box(0,0,1,2)),region("b",box(2,0,4,2),"IPF2")),
    (region("a",box(0,0,2,2)),region("a",box(2,0,4,2),"IPF2")),
    (region("a",box(-1,0,4,2)),),
    (region("a",Polygon([(0,0),(4,2),(0,2),(4,0)])),),
])
def test_bad_finish_partitions_fail_closed(regions):
    gross=box(0,0,4,2)
    with pytest.raises(ValueError):
        allocate_wall_finish_regions(gross=gross,net=gross,regions=regions)


def test_fully_removed_section_remains_zero_not_a_positive_charge():
    gross=box(0,0,3,2)
    opening=box(0,0,1,2)
    rows=allocate_wall_finish_regions(gross=gross,net=gross.difference(opening),
        regions=(region("opening",opening),region("paint",box(1,0,3,2),"IPF2")))
    assert rows[0].net_area_m2==0
    assert rows[0].opening_deduction_m2==2


def test_net_outside_host_cannot_be_allocated():
    with pytest.raises(ValueError):
        allocate_wall_finish_regions(gross=box(0,0,4,2),net=box(0,0,5,2),
                                     regions=(region("a",box(0,0,4,2)),))


def test_elevation_frames_with_horizontal_material_bands_are_orientation_invariant():
    from pb_wall_finish_section_allocation import allocate_elevation_finish_regions
    host=box(100,200,500,440)
    gross=box(0,0,4,2.4)
    net=gross.difference(box(.5,0,1.3,2.1))
    regions=(region("tile",box(100,320,500,440)),
             region("paint",box(100,200,500,320),"IPF2"))
    rows=allocate_elevation_finish_regions(gross=gross,net=net,host=host,
        source_regions=regions,metres_per_point=.01)
    got={r["region_id"]:r for r in rows}
    assert got["tile"]["net_area_m2"]==pytest.approx(3.84)
    assert got["paint"]["net_area_m2"]==pytest.approx(4.08)
    assert all("net_geometry_wkb_hex" not in r for r in rows)


def test_asymmetric_openings_cannot_choose_a_wall_orientation_by_guessing():
    from pb_wall_finish_section_allocation import allocate_elevation_finish_regions
    host=box(0,0,400,240)
    gross=box(0,0,4,2.4)
    net=gross.difference(box(.5,0,1.3,2.1))
    regions=(region("tile",box(0,0,150,240)),
             region("paint",box(150,0,400,240),"IPF2"))
    with pytest.raises(ValueError,match="orientation affects"):
        allocate_elevation_finish_regions(gross=gross,net=net,host=host,
            source_regions=regions,metres_per_point=.01)
    # Without an opening, per-material quantities are invariant.
    rows=allocate_elevation_finish_regions(gross=gross,net=gross,host=host,
        source_regions=regions,metres_per_point=.01)
    assert sum(r["net_area_m2"] for r in rows)==pytest.approx(9.6)
    with pytest.raises(ValueError,match="independent elevation metric"):
        allocate_elevation_finish_regions(gross=gross,net=net,host=host,
            source_regions=regions,metres_per_point=.012)
