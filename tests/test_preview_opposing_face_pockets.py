"""Source-neutral regressions for opposing face room-pocket filtering."""
import pytest
from shapely.geometry import box
from pb_next_wall_ring_preview import _Strip, _opposing_face_wall_pocket


def strip(i, bounds):
    return _Strip(i, *bounds, polygon=box(*bounds))


@pytest.mark.parametrize("vertical", [False, True])
@pytest.mark.parametrize("fragmented", [False, True])
def test_thin_strokes_bound_long_wall_pocket(vertical, fragmented):
    def turn(b):
        x0,y0,x1,y1 = b
        return (y0,x0,y1,x1) if vertical else b
    spans = [(0, 100)] if not fragmented else [(0, 40), (40, 100)]
    strips = [
        strip(i, turn((lo, bottom, hi, top)))
        for i,(lo,hi,bottom,top) in enumerate(
            (lo,hi,bottom,top) for lo,hi in spans
            for bottom,top in [(-1.2,0),(7.2,8.4)])
    ]
    assert _opposing_face_wall_pocket(box(*turn((0,0,100,7.2))), strips)


def test_incomplete_opposing_face_is_not_rejected():
    strips = [strip(1,(0,-1.2,100,0)), strip(2,(0,7.2,40,8.4))]
    assert not _opposing_face_wall_pocket(box(0,0,100,7.2), strips)


def test_narrow_short_room_is_not_rejected():
    strips = [strip(1,(0,-1.2,25,0)), strip(2,(0,7.2,25,8.4))]
    assert not _opposing_face_wall_pocket(box(0,0,25,7.2), strips)


def test_long_room_wider_than_wall_band_is_not_rejected():
    strips = [strip(1,(0,-1.2,200,0)), strip(2,(0,20,200,21.2))]
    assert not _opposing_face_wall_pocket(box(0,0,200,20), strips)


def test_parallel_lines_not_touching_room_are_not_evidence():
    strips = [strip(1,(0,-5,100,-3)), strip(2,(0,10,100,12))]
    assert not _opposing_face_wall_pocket(box(0,0,100,7.2), strips)
