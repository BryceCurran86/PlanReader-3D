"""Services lettered on plans, points by room, pipe allowances and the smoke alarm check."""
import fitz

from pb_residential_services import add_service_rows, bedrooms, lettered_services, pipe_runs, points_by_room
from pb_residential_structure import structure_said


def _box(name, x0, y0, x1, y1, rid):
    return {"region_id": rid, "display_name": name, "polygon_pdf_pts": [(x0, y0), (x1, y0), (x1, y1), (x0, y1)]}


def _page(texts):
    doc = fitz.open()
    page = doc.new_page(width=600, height=400)
    for x, y, t in texts:
        page.insert_text((x, y), t, fontsize=8)
    return doc


def test_fire_letters_count_only_in_apartments_and_notes_never_do():
    doc = _page([(120, 120, "FHR"), (150, 150, "FE"), (120, 180, "HOSE REEL TO BE PROVIDED"), (180, 120, "SWP")])
    rooms = [_box("LOBBY", 100, 100, 300, 300, "a")]
    assert lettered_services(doc, 0, rooms) == {}
    got = lettered_services(doc, 0, rooms, site_pages=[0], apartments=True)
    assert {k: v["count"] for k, v in got.items()} == {"fire_hose_reel": 1, "fire_extinguisher": 1, "stormwater_pit": 1}


def test_points_go_to_the_nearest_room_name():
    doc = _page([(100, 100, "KITCHEN"), (300, 100, "BED 1"), (100, 300, "GARAGE"), (300, 300, "GARAGE DOOR MOTOR")])
    got = points_by_room([{"item": "DOUBLE GPO", "page_index": 0, "points_pdf_pts": [(110, 110), (120, 90), (310, 110)]}], doc)
    assert [(r["room"], r["total"]) for r in got] == [("KITCHEN", 2), ("BED 1", 1)]
    assert points_by_room([{"item": "DOUBLE GPO", "page_index": 0, "points_pdf_pts": [(110, 110)]}], _page([(100, 100, "KITCHEN")])) == []


def test_pipes_run_to_the_hot_water_unit_only_when_it_is_lettered():
    rooms = [_box("BATH", 0, 0, 100, 100, "a")]
    fitted = {"rooms": [{"region_id": "a", "toilets": 1, "showers": [1], "baths": [], "benches": [], "sinks": 0}]}
    assert "hot_lm" not in pipe_runs(fitted, rooms, [], 35.0)
    assert pipe_runs(fitted, rooms, [(100, 45, 110, 55, "HWS")], 35.0)["hot_lm"] == round(55 * 35 / 1000 + 4.0, 1)


def test_too_few_smoke_alarms_are_said():
    rows = [{"key": "electrical.smoke_alarm", "quantity": 2, "note": "Counted"}]
    add_service_rows(lambda *a, **k: None, rows, {"services": {"bedrooms": 3}}, estimate="E", review="R")
    assert "3 bedrooms" in rows[0]["note"]
    assert bedrooms([_box("BED 1 / ENSUITE", 0, 0, 1, 1, "a"), _box("ENSUITE", 0, 0, 1, 1, "b"), _box("MASTER BEDROOM", 0, 0, 1, 1, "c")]) == 2


def test_two_buildings_keep_their_own_bracing():
    doc = _page([(50, 50, "BRACING SCHEDULE A - REQUIRED = 93.71kN")])
    doc.new_page().insert_text((50, 50), "BRACING SCHEDULE A - REQUIRED = 25.41kN")
    assert structure_said(doc, 0)["bracing_kn"] == {"A on PDF page 1": 93.71, "A on PDF page 2": 25.41}
