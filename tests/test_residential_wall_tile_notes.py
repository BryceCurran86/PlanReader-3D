"""Wall tiles come from what the plan notes for each wet room."""
import fitz
import pytest

from pb_residential_wall_tile_notes import noted_wall_tiles

MM = 35.2778      # 1:100


def plan(*notes, size="900x1900", bath_note="BATH WALL TILES TO\n1200 HIGH."):
    page = fitz.open().new_page()
    if size:
        page.insert_text((120, 115), size, fontsize=4)
    for n, text in enumerate([bath_note, *notes]):
        for k, line in enumerate(text.split("\n")):
            page.insert_text((300, 100 + 60 * n + 6 * k), line, fontsize=5)
    return page


def rect(x, y, w_mm, h_mm):
    return [[x, y], [x + w_mm / MM, y], [x + w_mm / MM, y + h_mm / MM], [x, y + h_mm / MM]]


REGIONS = [{"region_id": "a", "polygon_pdf_pts": rect(100, 100, 1900, 3000)}, {"region_id": "b", "polygon_pdf_pts": rect(100, 200, 1900, 3000)}]
ROOMS = [{"region_id": "a", "display_name": "BATH", "wall_perimeter_m": 9.8, "deducted_opening_ids": ["d", "w"]},
         {"region_id": "b", "display_name": "LDRY", "wall_perimeter_m": 9.8, "deducted_opening_ids": []}]
OPENINGS = [{"opening_id": "d", "opening_category": "door", "takeoff_width_mm": 800.0, "bounds_pdf_pts": [99, 120, 101, 143]},
            {"opening_id": "w", "opening_category": "window", "takeoff_width_mm": 1000.0, "opening_height_mm": 1200.0, "bounds_pdf_pts": [110, 180, 138, 183]}]


def read(page, rooms=ROOMS):
    return noted_wall_tiles(page, rooms, REGIONS, OPENINGS, mm_per_pt=MM, wall_height_mm=2400.0)


def test_a_room_is_tiled_to_its_noted_height_less_the_part_of_each_opening_below_it():
    got = read(plan(size=None))
    # the window sits from 900 to 2100, so 300 mm of it is below 1200; the laundry has no note and is not counted
    assert [r["room"] for r in got["rooms"]] == ["BATH"]
    assert got["total_m2"] == pytest.approx(9.8 * 1.2 - 0.8 * 1.2 - 1.0 * 0.3)
    assert got["ceiling_notes_without_a_size"] == 0


def test_a_shower_between_two_walls_is_tiled_to_the_ceiling_on_three_sides():
    got = read(plan("FLOOR TO CEILING\nTILES TO SHOWER"))
    assert got["rooms"][0]["shower_above_m2"] == pytest.approx((1.9 + 2 * 0.9) * 1.2, abs=0.001) and got["ceiling_notes_without_a_size"] == 0


def test_a_ceiling_note_with_no_size_is_told_not_guessed():
    assert read(plan("FLOOR TO CEILING TILES", size=None))["ceiling_notes_without_a_size"] == 1


def test_no_note_two_heights_or_a_room_not_read_give_nothing():
    assert read(plan(bath_note="TILED SHELF @ 1200 HIGH")) is None
    assert read(plan("BATH WALL TILES TO\n2100 HIGH.")) is None
    assert read(plan("ENSUITE WALL TILES\nTO 1200 HIGH.")) is None


def test_a_plumbing_total_is_not_held_when_every_line_in_it_is_settled():
    from pb_residential_takeoff_schedule import build_takeoff_schedule
    points = {"plumbing": {"total_fixture_count": 2, "counts_by_type": {"wc_toilet": 2}, "drawn_toilets": {"count": 2, "settled": True, "doubtful_rooms": []}}}
    for settled, status in ((True, "Measured"), (False, "Needs review")):
        points["plumbing"]["drawn_toilets"].update(settled=settled, doubtful_rooms=[] if settled else ["ENS"])
        rows = {r["key"]: r for r in build_takeoff_schedule({"complete_trades": {"electrical_and_plumbing": points}})["rows"]}
        assert rows["plumbing"]["status"] == rows["plumbing.wc_toilet"]["status"] == status
