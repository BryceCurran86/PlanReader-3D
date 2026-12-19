"""A note about a room's tiles does not name the space it is written over; a space nobody named with three doorways is the hall."""
from pb_residential_ingestion_suite import _OUTLINED_ROOM_RE
from pb_residential_room_cells import halls_by_their_doorways, printed_room_names


def line(text, y):
    return (100.0, y, 100.0 + 5 * len(text), y + 6.0, text)


def test_notes_do_not_name_rooms():
    words = [line(t, 20.0 * i) for i, t in enumerate(("BATH WALL TILES TO", "ENSUITE WALL TILES", "FLAT CEILING TO WIP", "WC", "BED 4", "MASTER BED"))]
    assert [n for n, *_ in printed_room_names(words, _OUTLINED_ROOM_RE)] == ["WC", "BED 4", "MASTER BED"]


def region(**more):
    return {"region_id": "r", "role": "unclassified_enclosed_region", "display_name": "Unlabelled", "area_m2": 12.0,
            "polygon_pdf_pts": [[10, 10], [210, 10], [210, 50], [10, 50]], **more}


def door(x, y, kind="door"):
    return {"opening_category": kind, "bounds_pdf_pts": [x, y, x + 24, y + 3]}


def test_an_unnamed_space_with_three_doorways_is_the_hall():
    outer = [[0, 0], [400, 0], [400, 400], [0, 400]]
    doors = [door(20, 6), door(80, 6), door(140, 51, "open_passage")]
    got = halls_by_their_doorways([region()], doors, outer, mm_per_pt=35.0)[0]
    assert got["role"] == "named_region" and got["labels"] == ["HALL"]
    assert halls_by_their_doorways([region()], doors[:2], outer, mm_per_pt=35.0)[0]["role"] == "unclassified_enclosed_region"
    assert halls_by_their_doorways([region()], doors, [[300, 0], [400, 0], [400, 400], [300, 400]], mm_per_pt=35.0)[0]["role"] != "named_region"
    assert halls_by_their_doorways([region(role="named_region", display_name="ENTRY")], doors, outer, mm_per_pt=35.0)[0]["display_name"] == "ENTRY"


def test_wall_tile_notes_are_not_a_floor_finish():
    from pb_residential_materials_measurements import identify_room_flooring_finishes

    words = [(10, 20, 60, 26, "CARPET", 1, 0, 0)]
    for b, note in enumerate(("TILED SHELF @ 1200 HIGH", "FLOOR TO CEILING TILES", "BATH WALL TILES TO"), 2):
        words += [(10 + 12 * i, 20 * b, 20 + 12 * i, 20 * b + 6, w, b, 0, i) for i, w in enumerate(note.split())]
    bed = {"region_id": "r", "display_name": "BED 4", "polygon_pdf_pts": [[0, 0], [200, 0], [200, 200], [0, 200]]}
    assert identify_room_flooring_finishes([bed], words)["r"]["flooring_finish"] == "carpet"
