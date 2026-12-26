"""Room names of a flat come from the sheet that draws it, laid over the floor plan by its walls."""
import fitz
from shapely.geometry import box

from pb_residential_flat_types import flat_type_labels, names_from_flat_types

FLOOR_MM, SHEET_MM = 200 * 25.4 / 72, 100 * 25.4 / 72
# a flat 10 m by 8 m with a bath in one corner, a bedroom beside it and a nib: no way round looks like another
FLAT = [(0, 0, 10000, 250), (0, 7750, 10000, 8000), (0, 0, 250, 8000), (9750, 0, 10000, 5000), (250, 5000, 4000, 5100), (4000, 3000, 4100, 7750),
        (6500, 0, 6600, 3200), (2200, 5100, 2300, 7000)]
OTHER = [(0, 0, 10000, 250), (0, 7750, 10000, 8000), (0, 0, 250, 8000), (9750, 0, 10000, 8000), (250, 2500, 7000, 2600), (7000, 2600, 7100, 6000)]
ROOMS = [("BATH", 1200, 6300), ("BED", 8200, 1500), ("LIVING", 2500, 1500)]


def _walls(plan, mm, at=(0, 0), mirrored=False):
    side = (lambda a, b: (10000 - b, 10000 - a)) if mirrored else (lambda a, b: (a, b))
    return [box(at[0] + side(a, c)[0] / mm, at[1] + b / mm, at[0] + side(a, c)[1] / mm, at[1] + d / mm) for a, b, c, d in plan]


def _set(plans, floor_type="TYP 1B_01"):
    doc = fitz.open()
    floor = doc.new_page(width=842, height=595)
    floor.insert_text((300, 220), floor_type, fontsize=6)
    for title, _plan in plans:
        page = doc.new_page(width=842, height=595)
        page.insert_text((60, 560), title, fontsize=14)
        page.insert_text((400, 560), "1:100", fontsize=8)
        page.insert_text((400, 500), "TYP 9B_09", fontsize=6)
    return doc, doc[0]                       # adding pages lets go of the first one


def _names(plans, on_floor, floor_type="TYP 1B_01", **how):
    _doc, floor = _set(plans, floor_type)
    return names_from_flat_types(
        floor, _walls(on_floor, FLOOR_MM, (250, 180), **how), mm_per_pt=FLOOR_MM,
        walls_of=lambda sheet, mm: _walls(plans[sheet.number - 1][1], mm, (150, 150)),
        room_names=lambda sheet: [(t, 150 + x / SHEET_MM, 150 + y / SHEET_MM) for t, x, y in ROOMS] if sheet.number else [])


def _near(found, name, x, y):
    return any(t == name and abs(a - (250 + x / FLOOR_MM)) < 3 and abs(b - (180 + y / FLOOR_MM)) < 3 for t, a, b in found)


def test_the_names_land_in_the_same_rooms_of_the_floor_plan():
    found = _names([("1B_01", FLAT)], FLAT)
    assert len(found) == 3 and all(_near(found, *room) for room in ROOMS)


def test_a_flat_drawn_mirrored_takes_its_names_mirrored():
    found = _names([("1B_01", FLAT)], FLAT, mirrored=True)
    assert len(found) == 3 and all(_near(found, t, 10000 - x, y) for t, x, y in ROOMS)


def test_the_walls_decide_when_the_type_printed_at_the_flat_is_another_one():
    assert _names([("1B_01", OTHER), ("3B_01", FLAT)], FLAT) == _names([("3B_01", FLAT)], FLAT) != []


def test_no_names_when_no_sheet_has_these_walls():
    assert _names([("1B_01", OTHER)], FLAT) == []


def test_a_sentence_about_a_type_is_no_flat():
    _doc, floor = _set([], "TYPE AND")
    assert flat_type_labels(floor) == []


def test_a_type_printed_in_two_pieces_is_one():
    doc = fitz.open()
    page = doc.new_page()
    page.insert_text((100, 100), "TYP", fontsize=6)
    page.insert_text((100 + fitz.get_text_length("TYP ", fontsize=6), 100), "S_02", fontsize=6.03)
    assert [code for code, _at in flat_type_labels(page)] == ["S_02"]


def test_every_flats_kitchen_and_laundry_is_counted_though_the_shown_name_is_short():
    from pb_unified_building_takeoff import compute_cabinetry_takeoff

    labels = ["LDRY", "ENTRY", "LIVING", "DINING", "KITCHEN"]
    rooms = [{"region_id": f"r{i}", "display_name": " / ".join(labels[:4]), "labels": labels,
              "polygon_pdf_pts": [[i * 100, 0], [i * 100 + 90, 0], [i * 100 + 90, 90], [i * 100, 90]]} for i in range(3)]
    counts = compute_cabinetry_takeoff(rooms, (), (), mm_per_pt=FLOOR_MM)["counts_by_type"]
    assert counts == {"kitchen_joinery": 3, "laundry_joinery": 3}
