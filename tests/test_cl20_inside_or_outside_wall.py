"""CL17/CL20/CL34: an opening is outside only on the outer wall line, and comes off the rooms whose walls it is in."""
from shapely.geometry import Polygon, box

from pb_residential_opening_rules import bind_opening_wall_hosts, room_is_at_opening
from pb_unified_building_takeoff import build_discrepancy_review_checklist, compute_skirting_takeoff

MM = 35.0
RING = {"status": "CANDIDATE", "outer_ring_pdf_pts": [[0, 0], [300, 0], [300, 200], [0, 200]]}


def rect(x0, y0, x1, y1):
    return [[x0, y0], [x1, y0], [x1, y1], [x0, y1]]


def room(rid, name, *r, role="named_region"):
    return {"region_id": rid, "display_name": name, "role": role, "polygon_pdf_pts": rect(*r)}


BED = room("bed", "BED 1", 8, 8, 100, 98)                                   # stops 2 pt (70 mm) short of its walls
HALL = room("hall", "Unlabelled region", 8, 106, 292, 130, role="unclassified_enclosed_region")
DOOR = {"opening_id": "d", "opening_category": "door", "takeoff_width_mm": 875.0, "bounds_pdf_pts": [60, 100, 85, 104]}
WINDOW = {"opening_id": "w", "opening_category": "window", "takeoff_width_mm": 1400.0, "bounds_pdf_pts": [30, 0, 70, 6]}


def place(opening, rooms=(BED, HALL), **kw):
    return bind_opening_wall_hosts([opening], rooms, mm_per_pt=MM, exterior_wall_envelope=RING, **kw)[0]


def test_door_to_an_unnamed_hall_is_an_inside_door():
    row = place(DOOR)
    assert (row["wall_location"], row["adjacent_room_ids"], row["host_wall_id"]) == ("internal", ["bed"], "wall-host:bed|UNNAMED_SPACE")
    assert bind_opening_wall_hosts([DOOR], [BED, HALL], mm_per_pt=MM)[0]["wall_location"] == "external"     # no outer wall line to go by


def test_opening_on_the_outer_wall_line_is_outside():
    assert place(WINDOW)["wall_location"] == "external"
    assert place(dict(DOOR, bounds_pdf_pts=[0, 40, 6, 65]))["wall_location"] == "external"


def test_opening_onto_a_court_is_outside_though_the_court_is_within_the_walls():
    court = room("c", "COURTYARD", 8, 106, 292, 192)
    assert place(DOOR, (BED, court))["wall_location"] == "external"


def test_a_window_is_not_moved_inside():
    assert place(dict(WINDOW, bounds_pdf_pts=[30, 100, 70, 104]))["wall_location"] == "external"


def test_room_must_run_along_the_opening():
    opening = box(60, 100, 85, 104)
    assert room_is_at_opening(Polygon(rect(8, 8, 100, 98)), opening, MM)
    assert not room_is_at_opening(Polygon(rect(8, 8, 100, 95)), opening, MM)       # 175 mm away
    assert not room_is_at_opening(Polygon(rect(8, 8, 68, 98)), opening, MM)        # passes only a third of it
    assert not room_is_at_opening(Polygon(rect(87, 100, 120, 130)), opening, MM)   # round the corner, past the jamb


def test_skirting_stops_at_the_door():
    out = compute_skirting_takeoff([BED], [dict(DOOR), dict(WINDOW)], mm_per_pt=MM)
    assert out["rooms"][0]["doorway_deduction_lm"] == 0.875


def test_openings_without_a_height_are_listed():
    audit = {"openings": [dict(DOOR), dict(WINDOW)]}
    def found(openings):
        items = build_discrepancy_review_checklist({"opening_completeness_audit": audit, "unified_nine_trade_takeoff": {"openings": openings}})
        items = items.get("items") or next(v for v in items.values() if isinstance(v, list))
        return [i["detail"][:10] for i in items if i["category"] == "openings_without_a_height"]
    assert found([]) == ["2 openings"]
    assert found([{"opening_id": "d", "opening_area_m2": 1.8}]) == ["1 opening "]
    assert found([{"opening_id": i, "opening_area_m2": 1.8} for i in "dw"]) == []
