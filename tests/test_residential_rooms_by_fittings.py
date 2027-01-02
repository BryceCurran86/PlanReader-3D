"""A room with no name on the plan, told by what is drawn in it."""
from pb_residential_rooms_by_fittings import named_by_what_is_drawn


def room(n, x, area=8.0, basis="a_door_opens_into_it"):
    return {"region_id": f"r{n}", "labels": ["ROOM"], "display_name": "ROOM (no name on plan)", "role": "named_region", "name_basis": basis, "area_m2": area,
            "polygon_pdf_pts": [[x, 0], [x + 90, 0], [x + 90, 100], [x, 100]]}


def fitting(kind, x):
    return {"kind": kind, "source": "drawn", "bounds_pt": [x, 40, x + 10, 60]}


def names(rooms, words, fittings):
    return [r["display_name"].replace(" (no name on plan)", "") for r in named_by_what_is_drawn(rooms, words, lambda _r: fittings)]


def test_rooms_are_named_by_their_fittings():
    rooms = [room(1, 0), room(2, 100, 2.5), room(3, 200, 30.0), room(4, 300, 11.0)]
    found = [fitting("toilet", 10), fitting("shower", 40), fitting("toilet", 130), fitting("cooktop", 230)]
    assert names(rooms, [], found) == ["BATHROOM", "WC", "KITCHEN", "ROOM WITH NO FITTINGS"]


def test_a_sink_alone_or_a_bedroom_read_with_its_ensuite_says_nothing():
    found = [fitting("toilet", 10), fitting("kitchen_sink", 130), fitting("toilet", 230), fitting("vanity", 250)]
    assert names([room(1, 0), room(2, 100, 5.0), room(3, 200, 42.0), room(4, 300, 5.0)], [], found) == ["BATHROOM", "ROOM", "ROOM", "ROOM"]        # a laundry; a suite; too small to call dry


def test_an_empty_room_stays_unnamed_where_no_toilet_was_read_on_the_sheet():
    assert names([room(1, 0), room(2, 100)], [], [fitting("cooktop", 10)]) == ["KITCHEN", "ROOM"]


def test_a_printed_name_is_never_changed():
    printed = {**room(1, 0, basis="pdf_text_inside_the_space"), "display_name": "STUDY", "labels": ["STUDY"]}
    assert names([printed, room(2, 100)], [], [fitting("toilet", 10), fitting("toilet", 130), fitting("bath", 160)]) == ["STUDY", "BATHROOM"]


def test_numbered_storage_cages_are_stores():
    word = lambda t, x: (x, 40, x + 20, 50, t)
    rooms = [room(k, 100 * k) for k in range(4)]
    assert names(rooms, [word("ST-01", 20), word("ST-02", 120), word("ST-03", 220)], []) == ["STORE ST-01", "STORE ST-02", "STORE ST-03", "ROOM"]
    assert names(rooms, [word("ST1", 20), word("ST1", 120), word("ST1", 220)], []) == ["ROOM"] * 4                      # one stair, drawn three times
