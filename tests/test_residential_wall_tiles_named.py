"""What a plan says of its wall tiles is repeated as it stands: named with no extent is not the same as nothing said."""
import fitz

from pb_residential_complete_trades import compute_wall_tiling_painting_and_cladding_split
from pb_residential_review_questions import CHOICES, topics_of
from pb_residential_takeoff_schedule import build_takeoff_schedule

WALLS = {"total_net_wall_area_m2": 60.0, "total_gross_wall_area_m2": 70.0, "total_opening_deduction_m2": 10.0, "internal_wet_area_net_m2": 25.0,
         "internal_dry_plasterboard_net_m2": 35.0, "internal_garage_net_m2": 0.0, "rooms": [{"display_name": "BATH", "net_wall_area_m2": 25.0}]}


def _split(tmp_path, note):
    doc = fitz.open()
    doc.new_page().insert_text((50, 50), "GROUND FLOOR PLAN")
    doc.new_page().insert_text((50, 50), note)
    doc.save(tmp_path / "p.pdf")
    return compute_wall_tiling_painting_and_cladding_split(tmp_path / "p.pdf", wall_measurements=WALLS, wall_height_mm=2700.0)


def test_the_pages_that_name_wall_tiles_are_kept(tmp_path):
    assert _split(tmp_path, "FEATURE TILE")["wall_tiles_named_on_pages"] == [2]
    assert _split(tmp_path, "FLOOR TILES")["wall_tiles_named_on_pages"] == []
    full = _split(tmp_path, "TILED WALL TO CEILING")
    assert full["wall_tiles_named_on_pages"] == [2] and full["wall_tiling_status"] == "ASSUMED_EXTENT_NEEDS_REVIEW"


def test_the_note_still_asks_for_a_wet_room_tile_height():
    row = {"key": "inner_wall.painted", "section": "Internal walls", "of": "inner_wall", "note": "PDF pages 9, 10 name wall tiles but not how far they run, so none are taken out"}
    assert topics_of(row, {}) == [CHOICES]
    assert callable(build_takeoff_schedule)


def test_an_entered_tile_height_works_where_only_the_rooms_carry_the_wall_height(tmp_path):
    from pb_residential_complete_trades import wall_tile_height_entered
    doc = fitz.open()
    doc.new_page().insert_text((50, 50), "GROUND FLOOR PLAN")
    doc.save(tmp_path / "p.pdf")
    room = {"display_name": "BATH", "net_wall_area_m2": 25.0, "wall_height_m": 2.5}

    def tiled(*rooms):
        with wall_tile_height_entered(2000.0):
            split = compute_wall_tiling_painting_and_cladding_split(tmp_path / "p.pdf", wall_measurements={**WALLS, "rooms": list(rooms)}, wall_height_mm=None)
        return split["internal_wall_tiling_m2"]

    assert tiled(room) == 20.0
    assert tiled(room, {**room, "display_name": "BED 1", "wall_height_m": 3.0}) == 0.0      # two heights: which one is not known
