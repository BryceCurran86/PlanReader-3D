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


def test_short_garage_door_keeps_its_non_swing_mechanism():
    from pb_vr_ordered_geometry_exporter import _project_openings_onto_draft_walls

    w = {"start": [0, 0], "end": [4, 0], "openings": [],
         "assembly": {"sourceRole": "exterior"}}
    opening = {"opening_id": "garage", "opening_category": "garage_door",
               "bounds_pdf_pts": [10, -1, 28, 1], "width_mm": 1800, "opening_height_mm": 1800}
    _project_openings_onto_draft_walls(
        [w], [opening], scale_m=0.1, ox=0, oy=0, wall_h_m=2.7, default_door_h_m=2.04,
    )
    assert w["openings"][0]["doorMechanism"] == "garage"
    assert w["openings"][0]["heightUnverified"] is True


@pytest.mark.parametrize("category,mechanism,width", [
    ("cavity_slider", "cavity", 0.8),
    ("sliding_door", "sliding", 0.8),
    ("robe_slider", "sliding", 1.6),
])
def test_ordered_non_swing_door_preserves_type_when_no_track_fits(category, mechanism, width):
    from pb_vr_ordered_geometry_exporter import _project_openings_onto_draft_walls

    w = {"start": [0, 0], "end": [width + 0.4, 0], "openings": [],
         "assembly": {"sourceRole": "interior"}}
    opening = {"opening_id": "door", "opening_category": category,
               "bounds_pdf_pts": [2, -1, 2 + width * 10, 1], "width_mm": width * 1000}
    _project_openings_onto_draft_walls(
        [w], [opening], scale_m=0.1, ox=0, oy=0, wall_h_m=2.7, default_door_h_m=2.04,
    )
    assert w["openings"][0]["doorMechanism"] == mechanism
    assert w["openings"][0]["doorMotionUnverified"] is True
    assert "doorSwingUnverified" not in w["openings"][0]


def test_ordered_vr_marks_estimated_opening_dimensions():
    from pb_vr_ordered_geometry_exporter import _project_openings_onto_draft_walls

    w = {"start": [0, 0], "end": [8, 0], "openings": [],
         "assembly": {"sourceRole": "exterior"}}
    openings = [
        {"opening_id": "door", "opening_category": "door", "bounds_pdf_pts": [10, -1, 18, 1], "width_mm": 800},
        {"opening_id": "window", "opening_category": "window", "bounds_pdf_pts": [30, -1, 42, 1], "width_mm": 1200,
         "opening_height_mm": 1000},
        {"opening_id": "assumed", "opening_category": "garage_door", "bounds_pdf_pts": [50, -1, 70, 1],
         "width_mm": 2000, "opening_height_mm": 2040,
         "height_evidence": {"height_source": "standard_garage_door_height"}},
    ]
    _project_openings_onto_draft_walls(
        [w], openings, scale_m=0.1, ox=0, oy=0, wall_h_m=2.7, default_door_h_m=2.04,
    )
    by_id = {op["openingId"]: op for op in w["openings"]}
    assert all(op["widthUnverified"] is True for op in by_id.values())
    assert by_id["door"]["heightUnverified"] is True
    assert by_id["window"]["sillUnverified"] is True
    assert by_id["window"]["heightUnverified"] is True
    assert by_id["assumed"]["heightUnverified"] is True
