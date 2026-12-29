"""Site boundary, ground areas, walls by side, scaffold and finishes by room."""
import fitz
import pytest

from pb_residential_outside_works import finishes_by_room, ground_areas, lettered_on_site, materials_by_elevation, rated_parts, scaffold, site_boundary, site_work_listed_once, walls_by_side


def _page(texts, shapes=()):
    doc = fitz.open()
    page = doc.new_page(width=800, height=600)
    for pts, fill in shapes:
        page.draw_polyline([fitz.Point(p) for p in pts], fill=fill, closePath=True)
    for x, y, t in texts:
        page.insert_text((x, y), t, fontsize=8)
    return doc


def test_a_boundary_counts_only_when_its_sides_close():
    good = [(100, 50, "90°00'00\" 20.00 m"), (400, 200, "180°00'00\" 30.00 m"), (100, 400, "270°00'00\" 20.00 m"), (50, 200, "180°00'00\" 30.00 m")]
    got = site_boundary(_page(good)[0])
    assert got["perimeter_m"] == 100.0 and got["area_m2_if_no_corner_turns_in"] == 600.0
    assert site_boundary(_page([*good[:3], (50, 200, "180°00'00\" 25.00 m")])[0]) is None


def test_a_printed_area_wins_and_a_green_shape_is_no_driveway():
    square = [(100, 100), (200, 100), (200, 200), (100, 200)]
    assert ground_areas(_page([(20, 20, "CONCRETE DRIVE - 108.0m 2")])[0])["driveway"] == {"area_m2": 108.0, "basis": "printed"}
    grey = ground_areas(_page([(120, 150, "DRIVEWAY"), (20, 20, "SCALE 1:200")], [(square, (0.7, 0.7, 0.7))])[0])
    assert grey["driveway"]["area_m2"] == pytest.approx(49.8, abs=0.1)
    assert ground_areas(_page([(120, 150, "DRIVEWAY"), (20, 20, "SCALE 1:200")], [(square, (0.6, 0.9, 0.6))])[0]) == {}
    assert ground_areas(_page([(120, 150, "DRIVEWAY"), (20, 20, "SCALE 1:200"), (20, 40, "1:100")], [(square, (0.7, 0.7, 0.7))])[0]) == {}


def test_existing_walls_and_gate_houses_are_not_new_work():
    page = _page([(20, 20, "EXISTING RETAINING WALL"), (20, 40, "SLEEPER RETAINING WALL"), (20, 60, "SIDE GATE"), (20, 80, "GATE HOUSE")])[0]
    assert lettered_on_site(page) == {"gates": 1, "retaining:SLEEPER RETAINING WALL": 1}


def test_walls_by_side_make_up_the_whole():
    ring = [(0, 0), (100, 0), (100, 50), (0, 50), (0, 0)]
    got = walls_by_side(ring, [{"wall_location": "external", "opening_area_m2": 2.0, "centroid_pdf_pts": (50, 0)}], 100.0, 2400.0)
    assert {s["side"]: s["area_m2"] for s in got} == {"Top side": 22.0, "Right side": 12.0, "Bottom side": 24.0, "Left side": 12.0}


def test_scaffold_is_for_high_walls_only():
    assert scaffold(60.0, 4, 2700.0) is None
    assert scaffold(60.0, 4, 2700.0, 2700.0)["area_m2"] == pytest.approx(68.0 * 6.4)


def test_sheets_ratings_and_materials():
    rooms = finishes_by_room({"floor_measurements": [{"region_id": "a", "display_name": "BED 1", "flooring_finish": "carpet", "finished_installation_area_m2": 12.0}],
                              "ceiling_measurements": [{"region_id": "a", "measured_ceiling_area_m2": 12.0}], "wall_measurements": {"rooms": [{"region_id": "a", "net_wall_area_m2": 30.0}]}})
    assert (rooms[0]["wall_sheets"], rooms[0]["ceiling_sheets"]) == (12, 5)
    doc = _page([(100, 300, "NORTH ELEVATION"), (500, 300, "SOUTH ELEVATION"), (110, 200, "FACE BRICKWORK"), (510, 200, "RENDERED BRICKWORK"), (20, 500, "PARTY WALL FRL 60/60/60")])
    assert [(e["elevation"], e["materials"]) for e in materials_by_elevation(doc, [0])] == [("North elevation", ["Face brickwork"]), ("South elevation", ["Rendered brickwork"])]
    assert rated_parts(doc) == [{"says": "PARTY WALL FRL 60/60/60", "pages": [1]}]


def test_a_legend_is_not_a_place_on_the_site():
    page = _page([(600, 40, "SITE LEGEND"), (640, 60, "TIMBER RETAINING WALL"), (640, 80, "SINGLE GATE"), (200, 300, "TIMBER RETAINING WALL"), (300, 200, "SIDE GATE")])[0]
    assert lettered_on_site(page) == {"gates": 1, "retaining:TIMBER RETAINING WALL": 1}


def test_the_site_is_listed_with_one_floor_plan_only():
    def report():
        rows = [{"key": k, "item": k, "quantity": q} for k, q in (("floor", 90.0), ("site.gates", 2), ("service.rainwater_tank", 1))]
        return {"residential_review": {"unified_nine_trade_takeoff": {"schedule": {"rows": rows, "checks": [{"check": "No quantity is listed twice", "total": 3, "sum_of_parts": 3}]},
                                                                     "canonical_provisional_rows": [{"element": r["item"]} for r in rows]}}}
    ground, upper = report(), report()
    site_work_listed_once([ground, upper])
    of = [r["residential_review"]["unified_nine_trade_takeoff"] for r in (ground, upper)]
    assert [[r["key"] for r in t["schedule"]["rows"]] for t in of] == [["floor", "site.gates", "service.rainwater_tank"], ["floor"]]
    assert of[1]["canonical_provisional_rows"] == [{"element": "floor"}] and of[1]["schedule"]["checks"][0]["total"] == 1
