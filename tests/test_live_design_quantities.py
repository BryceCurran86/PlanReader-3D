from types import SimpleNamespace as S
from pb_live_design_quantities import design_quantities,design_cost
import pytest


def room(x,profile='flat'):
    return S(polygon_m=((x,0),(x+2,0),(x+2,2),(x,2)),interior_holes_m=(),space_class='internal',ceiling_profile=profile)


def test_union_and_live_cost_after_geometry_change():
    g=S(rooms=[room(0),room(1,'raked')],walls=[S(start_m=(0,0),end_m=(2,0)),S(start_m=(1,0),end_m=(3,0))])
    q=design_quantities(g)
    assert q['floor_m2']==6 and q['flat_ceiling_m2']==4 and q['wall_centreline_m']==3
    assert q['unresolved_ceiling_rooms']==1 and not q['measurement_authorized']
    rates={'floor_m2':20,'flat_ceiling_m2':10,'wall_centreline_m':5}
    assert design_cost(q,rates)[1]==175
    g.rooms.pop()
    assert design_cost(design_quantities(g),rates)[1]==135
    with pytest.raises(ValueError): design_cost(q,{'floor_m2':-1})
