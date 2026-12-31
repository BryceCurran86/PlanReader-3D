"""A closed space with a door is a room even with no name; a stair with no UP or DN is known by its one walking line."""
from types import SimpleNamespace as P

from pb_residential_room_cells import floor_given_to_its_rooms, rooms_by_their_door
from pb_residential_stair_wells import find_stair_wells, floor_without_the_stairs

MM = 10.0
OUTER = {"status": "CANDIDATE", "outer_ring_pdf_pts": [[0, 0], [1000, 0], [1000, 1000], [0, 1000]]}
SPACE = {"region_id": "r1", "role": "unclassified_enclosed_region", "labels": [], "display_name": "Unlabelled region 1", "area_m2": 4.0,
         "polygon_pdf_pts": [[100, 100], [300, 100], [300, 300], [100, 300]]}
DOOR = {"opening_category": "hinged_door", "bounds_pdf_pts": [300, 150, 309, 232]}


def line(x0, y0, x1, y1):
    return {"color": (0, 0, 0), "items": [("l", P(x=x0, y=y0), P(x=x1, y=y1))]}


def treads(going=25.0, n=8, cross=()):
    return [line(100, 100 + i * going, 200, 100 + i * going) for i in range(n)] + [line(x, 100, x, 100 + (n - 1) * going) for x in cross]


def test_a_closed_space_with_a_door_is_a_room():
    (room,) = rooms_by_their_door([SPACE], [DOOR], (), mm_per_pt=MM, outer_wall=OUTER)
    assert room["role"] == "named_region" and room["display_name"] == "ROOM (no name on plan)" and room["area_m2"] == 4.0


def test_no_door_a_lift_or_a_stair_is_left_for_review():
    for openings, words, stairs in (((), (), ()), ([DOOR], [(190, 190, 210, 205, "LIFT")], ()), ([DOOR], (), [{"bbox_pdf_pts": [100, 100, 200, 300]}])):
        (left,) = rooms_by_their_door([SPACE], openings, words, mm_per_pt=MM, outer_wall=OUTER, stairs=stairs)
        assert left["role"] == "unclassified_enclosed_region"


def test_one_walking_line_is_a_stair_and_a_tile_grid_is_not():
    (well,) = find_stair_wells(treads(cross=(150,)), (), (), MM)
    assert well["directions"] == [] and well["area_m2"] == 1.75
    assert find_stair_wells(treads(cross=(130, 160)), (), (), MM) == []
    assert find_stair_wells(treads(), (), (), MM) == []
    assert find_stair_wells(treads(going=30.0, cross=(150,)), (), (), MM) == []


def test_treads_painted_over_by_a_later_opaque_fill_are_not_a_stair():
    cover = {"fill": (1.0, 1.0, 1.0), "fill_opacity": 1.0, "rect": (90, 90, 210, 300), "items": []}
    assert find_stair_wells(treads(cross=(150,)) + [cover], (), (), MM) == []
    # A page background drawn BEFORE the treads does not hide them.
    assert len(find_stair_wells([cover] + treads(cross=(150,)), (), (), MM)) == 1


def test_the_short_piece_of_a_flight_past_its_break_line_still_counts():
    beside = [line(215, 100 + k * 25, 315, 100 + k * 25) for k in range(3)] + [line(265, 100, 265, 150)]      # three treads, a rail's gap from the first flight
    page = {"fill": (1.0, 1.0, 1.0), "fill_opacity": 1.0, "rect": (0, 0, 900, 900), "items": []}
    (well,) = find_stair_wells([page] + treads(cross=(150,)) + beside, (), (), MM)
    assert sorted(well["tread_lines"]) == [3, 8]
    cover = {"fill": (1.0, 1.0, 1.0), "fill_opacity": 1.0, "rect": (210, 0, 320, 900), "items": []}
    (well,) = find_stair_wells([page] + treads(cross=(150,)) + beside + [cover], (), (), MM)
    assert well["tread_lines"] == [8], "painted over, it is not there"


def test_a_tread_drawn_in_pieces_end_to_end_is_one_tread():
    whole = treads(cross=(150,))
    cut = [d for d in whole if d["items"][0][1].y != 175 or d["items"][0][2].y != 175]
    assert len(cut) == len(whole) - 1
    joined = cut + [line(100, 175, 140, 175), line(140, 175, 155, 175), line(155, 175, 200, 175)]
    assert [w["tread_lines"] for w in find_stair_wells(joined, (), (), MM)] == [[8]]
    gapped = cut + [line(100, 175, 140, 175), line(160, 175, 200, 175)]
    assert [w["tread_lines"] for w in find_stair_wells(gapped, (), (), MM)] != [[8]], "pieces with a gap between them are not one line"


def test_the_stair_comes_off_the_floor_but_not_off_the_walls():
    wells = find_stair_wells(treads(cross=(150,)), (), (), MM)
    (room,) = floor_without_the_stairs([SPACE], wells, MM)
    assert room["area_m2"] == 2.25 and room["stair_left_out_m2"] == 1.75 and room["polygon_pdf_pts"] == SPACE["polygon_pdf_pts"]
    assert floor_without_the_stairs([SPACE], [{**wells[0], "directions": ["UP"]}], MM) == [SPACE]


def test_floor_with_its_own_room_name_is_not_given_to_the_room_beside_it():
    toilet = {**SPACE, "role": "named_region", "labels": ["WC"], "display_name": "WC"}
    rooms = floor_given_to_its_rooms(OUTER, [toilet], (), [], (), mm_per_pt=MM, wall_stroke_pt=0.7, names=[("GARAGE", 700.0, 700.0)])
    assert {r["display_name"] for r in rooms} == {"WC", "GARAGE"} and rooms[0]["area_m2"] == 4.0


def test_letters_printed_apart_are_one_room_name():
    import re

    from pb_residential_room_cells import printed_room_names

    words = [(x, 0, x + 5, 8, c, 1, 0, i) for i, (x, c) in enumerate(zip((0, 7, 14, 21, 28, 35), "GARAGE"))]
    words += [(x, 20, x + 5, 28, c, 2, 0, i) for i, (x, c) in enumerate(zip((0, 7, 14, 21, 40, 47, 54), "BATHWIR"))]
    assert [n[0] for n in printed_room_names(words, re.compile(r"\b(GARAGE|BATH|WIR)\b"))] == ["GARAGE", "BATH WIR"]
