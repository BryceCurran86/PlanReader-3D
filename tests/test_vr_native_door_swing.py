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


@pytest.mark.parametrize("category,mechanism,width", [
    ("cavity_slider", "cavity", 0.8),
    ("sliding_door", "sliding", 0.8),
    ("robe_slider", "sliding", 1.1),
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


@pytest.mark.parametrize("category,width", [("robe_slider", 1.6), ("sliding_door", 2.1)])
def test_a_wide_slider_is_two_leaves_that_need_no_wall_beside_them(category, width):
    from pb_vr_ordered_geometry_exporter import _project_openings_onto_draft_walls

    w = {"start": [0, 0], "end": [width + 0.4, 0], "openings": [], "assembly": {"sourceRole": "interior"}}
    opening = {"opening_id": "door", "opening_category": category,
               "bounds_pdf_pts": [2, -1, 2 + width * 10, 1], "width_mm": width * 1000}
    _project_openings_onto_draft_walls(
        [w], [opening], scale_m=0.1, ox=0, oy=0, wall_h_m=2.7, default_door_h_m=2.04,
    )
    assert w["openings"][0]["doorMechanism"] == "two-panel"
    assert "doorMotionUnverified" not in w["openings"][0]


def _pocket_case(off_line):
    room = {"heightM": 2.55, "levelId": "level-1", "assembly": {"sourceRole": "internal", "thicknessMm": 116}}
    door = {"openingId": "cavity", "openingKind": "door", "offsetM": 0.02, "widthM": 0.83, "heightM": 2.04, "sillHeightM": 0.0,
            "doorMechanism": "cavity", "doorMotionUnverified": True}
    return [{**room, "start": [5.31, 5.31], "end": [4.43, 5.31], "openings": [door]},
            {**room, "start": [5.31, round(5.31 + off_line, 3)], "end": [6.37, round(5.31 + off_line, 3)], "openings": []}]


def test_a_cavity_door_shares_one_wall_with_its_pocket():
    from pb_vr_ordered_geometry_exporter import _cavity_doors_on_one_wall_with_their_pockets

    walls = _pocket_case(0.05)
    assert _cavity_doors_on_one_wall_with_their_pockets(walls) == 1
    (wall,) = walls
    assert (wall["start"], wall["end"]) == ([4.43, 5.36], [6.37, 5.36])
    (door,) = wall["openings"]
    assert "doorMotionUnverified" not in door
    assert door["offsetM"] == pytest.approx(5.31 - 0.02 - 0.83 - 4.43)      # the door has not moved


def test_a_wall_well_off_the_line_of_a_cavity_door_is_not_its_pocket():
    from pb_vr_ordered_geometry_exporter import _cavity_doors_on_one_wall_with_their_pockets

    walls = _pocket_case(0.3)
    assert _cavity_doors_on_one_wall_with_their_pockets(walls) == 0
    assert len(walls) == 2 and walls[0]["openings"][0]["doorMotionUnverified"] is True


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
