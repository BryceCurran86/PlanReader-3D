"""Source-neutral regression for fixture-front versus structural room boundary."""
from types import SimpleNamespace

import fitz
import pytest

from pb_source_native_tiled_room_face_authority import _fixture_backed_full_face


def _line(a, b, width):
    return {'type': 's', 'width': width, 'color': (0., 0., 0.),
            'items': [('l', fitz.Point(*a), fitz.Point(*b))]}


def _rect(a, b, width):
    rect = fitz.Rect(*a, *b)
    return {'type': 's', 'width': width, 'color': (0., 0., 0.),
            'rect': rect, 'items': [('re', rect, 1)]}


def _fixture():
    # 60x50 hatched room, 20pt fixture band, rear wall with native framed gap.
    return [
        _line((0, 0), (0, 70), .96),
        _line((60, 10), (60, 70), .96),
        _line((0, 70), (10, 70), .96),
        _line((50, 70), (60, 70), .96),
        _line((10, 70), (50, 70), .48),
        _line((10, 74), (50, 74), .48),
        _line((10, 70), (10, 74), .48),
        _line((50, 70), (50, 74), .48),
        _rect((4, 52), (56, 68), .48),
        _rect((5, 53), (55, 67), .24),
    ]


def _support(side='B', supported=True):
    return SimpleNamespace(supported=supported, coincident_fixture_side=side,
                           support_mode='three_structural_walls_plus_coincident_fixture_edge')


def test_fully_framed_built_in_fixture_band_is_recovered():
    bbox, ids = _fixture_backed_full_face(_fixture(), (0, 0, 60, 50), _support())
    assert bbox == (0, 0, 60, 70)
    assert ids == tuple(range(10))


@pytest.mark.parametrize('missing', range(10))
def test_any_missing_native_boundary_or_fixture_witness_abstains(missing):
    ds = _fixture()
    del ds[missing]
    assert _fixture_backed_full_face(ds, (0, 0, 60, 50), _support()) is None


def test_crossing_wall_disallows_extension():
    ds = _fixture() + [_line((0, 60), (60, 60), .96)]
    assert _fixture_backed_full_face(ds, (0, 0, 60, 50), _support()) is None


def test_noncorroborated_hatch_front_disallows_extension():
    assert _fixture_backed_full_face(_fixture(), (0, 0, 60, 50), _support(supported=False)) is None


def test_same_geometry_after_axis_rotation():
    ds = _fixture()
    rotated=[]
    for p in ds:
        item = p['items'][0]
        if item[0] == 'l':
            a,b=item[1:]; rotated.append(_line((a.y,a.x),(b.y,b.x),p['width']))
        else:
            r=item[1]; rotated.append(_rect((r.y0,r.x0),(r.y1,r.x1),p['width']))
    bbox,ids = _fixture_backed_full_face(rotated,(0,0,50,60),_support('R'))
    assert bbox == (0,0,70,60)
    assert ids == tuple(range(10))
