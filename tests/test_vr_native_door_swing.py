"""Review-only native swing recovery must require exact local arc geometry."""
import math
from types import SimpleNamespace
import pytest
from pb_vr_native_door_swing import native_quarter_arcs, apply_source_door_swings

def drawing(theta=math.pi/2, radius=24.66, hinge=(100.,100.), *, leaf=False):
    x,y=hinge; r=radius; k=4/3*math.tan(theta/4)*r
    a=(x+r,y); b=(x+r,y+k)
    e=(x+r*math.cos(theta),y+r*math.sin(theta))
    c=(e[0]+k*math.sin(theta),e[1]-k*math.cos(theta))
    pt=lambda q:SimpleNamespace(x=q[0],y=q[1])
    out=[{"items":[("c",*(pt(q) for q in (a,b,c,e)))],"fill":None}]
    if leaf:out.append({"items":[("l",pt(hinge),pt(e))],"fill":None})
    return out

def wall():
    return {"start":[0,0],"end":[4,0],"openings":[{"openingId":"d","openingKind":"door","doorMechanism":"swing","offsetM":.96,"widthM":.95}]}

@pytest.mark.parametrize("theta",[math.pi/2,math.pi/4])
def test_native_handing_and_leaf_width(theta):
    scale=.87/24.66
    arcs=native_quarter_arcs(drawing(theta,leaf=True),(100-1/scale,100),scale)
    w=wall()
    assert apply_source_door_swings([w],arcs)==[("d",0,"start","left",.87)]
    o=w["openings"][0]
    assert o["doorLeafWidthM"]==.87 and o["widthM"]==.95
    assert o["doorSwingUnverified"] is False

def test_partial_arc_without_leaf_cannot_supply_handing():
    assert native_quarter_arcs(drawing(math.pi/4),(0,0),.035)==()

def test_ambiguous_arcs_and_unverified_sliders_do_not_gain_swing():
    w=wall()
    arcs=native_quarter_arcs(drawing(leaf=True),(100-1/(.87/24.66),100),.87/24.66)
    assert apply_source_door_swings([w],arcs+arcs)==[]
    assert w["openings"][0]["doorSwingUnverified"]
    w["openings"][0].pop("doorMechanism")
    assert apply_source_door_swings([w],arcs)==[]
    assert w["openings"][0]["doorSwingUnverified"]
