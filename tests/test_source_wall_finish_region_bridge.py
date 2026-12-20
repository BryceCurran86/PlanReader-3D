from dataclasses import replace
from decimal import Decimal
from types import SimpleNamespace

import pytest
from shapely import wkb
from shapely.geometry import box

from pb_source_elevation_wall_tile_shadow import WallTileZone, STATUS_RESOLVED, KIND_WALL
from pb_source_wall_finish_region_bridge import ElevationFrameProposal, _map_zones
from pb_wall_finish_region_allocation_review import _allocate

FRAME = ElevationFrameProposal((100,100,500,340), True, ("datum","orientation"))
GROSS = SimpleNamespace(length_m=4, height_m=2.4, wall_local_frame_id="frame")
MAPPING = SimpleNamespace(source_sha256="a"*64, target_page_id="9",
    target_viewport_id="elev", physical_face_id="face", physical_wall_id="wall",
    record_id="face-record", cross_sheet_registration_record_id="registration")


def zone(bounds=(100,235,500,340), width=4000, height=1050, area="3.255"):
    return WallTileZone(STATUS_RESOLVED, "figured", KIND_WALL, bounds, "Bathroom A",
                        width,height,((900,1050),), Decimal(area),
                        figure_bboxes=((1,2,3,4),))


def mapped(zones, frame=FRAME):
    return _map_zones(zones, frame=frame, gross=GROSS, metres_per_pt=.01, mapping=MAPPING)


def test_source_gross_bounds_go_to_allocator_not_pre_deducted_area():
    candidates, expected = mapped((zone(),))
    c, = candidates
    assert wkb.loads(c.polygon_wkb_hex,hex=True).area == pytest.approx(4.2)
    gross = box(0,0,4,2.4)
    net = gross.difference(box(.5,0,1.4,2.1))
    result = _allocate(gross,net,candidates,wall_id="wall",face_id="face",
                       frame_id="frame",net_record_id="net")
    assert result.regions[0].net_m2 == pytest.approx(expected[c.region_id])
    assert result.regions[0].opening_deduction_m2 == pytest.approx(.945)
    assert result.status == "coverage_incomplete"
    assert not result.commercial_projection_allowed


def test_reversed_elevation_maps_to_opposite_wall_end():
    z = zone((100,240,200,340),1000,1000,"1")
    c, = mapped((z,),replace(FRAME,left_is_wall_origin=False))[0]
    assert wkb.loads(c.polygon_wkb_hex,hex=True).bounds == pytest.approx((3,0,4,1))


def test_other_elevation_ignored_but_crossing_region_rejected():
    outside = zone((600,235,1000,340))
    assert mapped((outside,)) == ((),{})
    with pytest.raises(ValueError,match="crosses_host"):
        mapped((zone((90,235,490,340)),))


@pytest.mark.parametrize("item,reason", [
    (replace(zone(),width_mm=3800),"figure_geometry"),
    (replace(zone(),figure_bboxes=()),"region_unresolved"),
    (replace(zone(),status="ABSTAINED"),"region_unresolved"),
])
def test_unproven_regions_abstain(item,reason):
    with pytest.raises(ValueError,match=reason):
        mapped((item,))


def test_duplicate_and_wrong_frame_rejected():
    with pytest.raises(ValueError,match="duplicate"):
        mapped((zone(),zone()))
    with pytest.raises(ValueError,match="frame_metric"):
        mapped((zone(),),replace(FRAME,bounds_pdf_pts=(100,100,600,340)))
