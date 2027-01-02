"""Rooms on overseas plans are parted by the walls between them (made-up house, no plan data)."""
from pb_imperial_sheets import plans_from
from pb_overseas_rooms import openings_not_through_walls, rooms_between_their_walls

MM = 10.0                                                 # mm on the ground for each point on the sheet


def _line(x0, y0, x1, y1, width=0.7):
    return {"type": "s", "color": (0, 0, 0), "width": width, "items": [("l", (x0, y0), (x1, y1))]}


def _box(x0, y0, x1, y1):
    return [_line(x0, y0, x1, y0), _line(x1, y0, x1, y1), _line(x1, y1, x0, y1), _line(x0, y1, x0, y0)]


def _house(doorway=True):
    """8.3 m by 4.3 m outside; two rooms with a 100 mm wall between them and a door's gap in it."""
    lines = _box(0, 0, 830, 430) + _box(30, 30, 800, 400)
    for x in (400, 410):
        lines += [_line(x, 30, x, 200), _line(x, 280, x, 400)] if doorway else [_line(x, 30, x, 400)]
    if doorway:
        lines += [_line(400, 200, 410, 200), _line(400, 280, 410, 280)]
    return lines


ENVELOPE = {"status": "CANDIDATE", "outer_ring_pdf_pts": [[0, 0], [830, 0], [830, 430], [0, 430], [0, 0]], "wall_stroke_pt": 0.7}
NAMES = [("BEDROOM", 200, 200), ("BATHROOM", 600, 200)]


def _region(name, x0, y0, x1, y1, rid="outlined-region-1"):
    return {"region_id": rid, "display_name": name, "labels": name.split(" / "), "role": "named_region", "area_m2": (x1 - x0) * (y1 - y0) / 1e4,
            "polygon_pdf_pts": [[x0, y0], [x1, y0], [x1, y1], [x0, y1]]}


def _rooms(regions, drawings, country="GB", names=NAMES, openings=()):
    with plans_from(country):
        return rooms_between_their_walls(regions, names, openings, drawings, ENVELOPE, mm_per_pt=MM)


def test_two_rooms_read_as_one_are_cut_at_the_wall_though_its_doorway_was_not_read():
    got = _rooms([_region("BEDROOM / BATHROOM", 30, 30, 800, 400)], _house())
    assert sorted((r["display_name"], round(r["area_m2"])) for r in got) == [("BATHROOM", 14), ("BEDROOM", 14)]
    assert len({r["region_id"] for r in got}) == 2


def test_what_a_room_had_of_its_neighbour_goes_back_to_it():
    got = _rooms([_region("BEDROOM", 30, 30, 600, 400), _region("BATHROOM", 600, 30, 800, 400, "outlined-region-2")], _house())
    assert sorted((r["display_name"], round(r["area_m2"])) for r in got) == [("BATHROOM", 14), ("BEDROOM", 14)]


def test_a_space_nothing_is_printed_in_is_marked_for_review_and_not_named():
    got = _rooms([_region("BEDROOM", 30, 30, 800, 400)], _house(), names=NAMES[:1])
    blank = [r for r in got if r["role"] != "named_region"]
    assert [r["display_name"] for r in got if r["role"] == "named_region"] == ["BEDROOM"] and len(blank) == 1 and "review" in blank[0]["display_name"]


def test_a_single_line_or_a_bed_parts_nothing():
    drawings = _box(0, 0, 830, 430) + _box(30, 30, 800, 400) + [_line(400, 30, 400, 400)] + _box(100, 100, 250, 300) + _box(106, 106, 244, 294)
    region = _region("BEDROOM / BATHROOM", 30, 30, 800, 400)
    assert _rooms([region], drawings) == [region]


def test_rooms_that_keep_to_their_walls_and_australian_plans_are_left_alone():
    right = [_region("BEDROOM", 30, 30, 400, 400), _region("BATHROOM", 410, 30, 800, 400, "outlined-region-2")]
    assert _rooms(right, _house()) == right
    joined = [_region("BEDROOM / BATHROOM", 30, 30, 800, 400)]
    assert _rooms(joined, _house(), country="AU") == joined


def test_a_wide_gap_with_a_wall_across_it_is_no_opening():
    wall = {"kind": "wall_gap_open", "bounds_pdf_pts": [200, 210, 600, 220]}
    door = {"kind": "swing", "bounds_pdf_pts": [400, 200, 410, 280]}
    clear = {"kind": "wall_gap_open", "bounds_pdf_pts": [100, 210, 300, 220]}
    with plans_from("GB"):
        assert openings_not_through_walls([wall, door, clear], _house(doorway=False), ENVELOPE, mm_per_pt=MM) == [door, clear]
    with plans_from("AU"):
        assert openings_not_through_walls([wall], _house(doorway=False), ENVELOPE, mm_per_pt=MM) == [wall]


def test_one_fill_can_hold_several_walls():
    from pb_overseas_outside_wall import _grey_walls

    def ring(x0, y0, x1, y1):
        c = [(x0, y0), (x1, y0), (x1, y1), (x0, y1), (x0, y0)]
        return [("l", a, b) for a, b in zip(c, c[1:])]

    walls = _grey_walls([{"fill": (0.5, 0.5, 0.5), "items": ring(0, 0, 200, 10) + ring(0, 300, 200, 310)}], MM)
    assert sorted(g.bounds for g in walls) == [(0, 0, 200, 10), (0, 300, 200, 310)]


def test_ensuite_hallway_and_cupboard_as_written_overseas():
    from pb_overseas_room_names import known_name

    assert [known_name(n, "GB") for n in ("EN-SUITE", "HALLWAY", "CUP'D")] == ["ENSUITE", "HALL", "CUPBOARD"] and known_name("EN-SUITE", "AU") is None


def test_a_wall_drawn_as_its_four_corners_parts_rooms_too():
    wall = {"type": "s", "color": (0, 0, 0), "width": 0.84, "items": [("qu", ((400, 30), (410, 30), (410, 400), (400, 400)))]}
    got = _rooms([_region("BEDROOM / BATHROOM", 30, 30, 800, 400)], _box(0, 0, 830, 430) + _box(30, 30, 800, 400) + [wall])
    assert sorted(r["display_name"] for r in got) == ["BATHROOM", "BEDROOM"]


def test_a_door_leaf_drawn_as_its_four_corners_does_not_hide_the_doorway():
    leaf = {"type": "s", "color": (0, 0, 0), "width": 0.84, "items": [("qu", ((330, 200), (410, 200), (410, 204), (330, 204)))]}
    got = _rooms([_region("BEDROOM / BATHROOM", 30, 30, 800, 400)], _house() + [leaf])
    assert sorted((r["display_name"], round(r["area_m2"])) for r in got) == [("BATHROOM", 14), ("BEDROOM", 14)]


def test_one_bathroom_read_in_two_halves_is_one():
    halves = [_region("BATHROOM", 410, 30, 600, 400), _region("BATHROOM", 606, 30, 800, 400, "outlined-region-2")]
    got = _rooms([_region("BEDROOM", 30, 30, 400, 400, "outlined-region-3"), *halves], _house(), names=[*NAMES, ("BATHROOM", 602, 203)])
    assert sorted((r["display_name"], round(r["area_m2"])) for r in got) == [("BATHROOM", 14), ("BEDROOM", 14)]
    twice = _rooms([_region("BEDROOM", 30, 30, 400, 400, "outlined-region-3"), *halves], _house(), names=[NAMES[0], ("BATHROOM", 500, 200), ("BATHROOM", 700, 200)])
    assert sum(r["display_name"] == "BATHROOM" for r in twice) == 2


def _traced(a, b):
    """A line added where two faces look like a wall: here it was a bed."""
    import fitz

    return {"type": "s", "items": [("l", fitz.Point(a), fitz.Point(b))], "color": (0.0, 0.0, 0.0), "fill": None, "width": 0.7, "layer": "", "seqno": 0}


def test_the_pen_of_the_outside_wall_tells_the_walls_from_the_furniture():
    import fitz

    from pb_imperial_sheets import plans_from
    from pb_overseas_rooms import rooms_between_their_walls

    def pen(x0, y0, x1, y1):
        return {"type": "s", "items": [("l", fitz.Point(x0, y0), fitz.Point(x1, y1))], "color": (0.1, 0.1, 0.1), "fill": None, "width": 0.54, "seqno": 9}

    def frame(x0, y0, x1, y1):
        return [pen(x0, y0, x1, y0), pen(x1, y0, x1, y1), pen(x1, y1, x0, y1), pen(x0, y1, x0, y0)]

    outer = [(0, 0), (800, 0), (800, 400), (0, 400)]
    walls = [*frame(0, 0, 800, 400), *frame(15, 15, 395, 385), *frame(405, 15, 785, 385)]
    beds = [_traced((15, 100 + k), (395, 100 + k)) for k in range(0, 200, 4)]
    regions = [{"region_id": "outlined-region-1", "display_name": "BEDROOM", "role": "named_region", "labels": ["BEDROOM"], "area_m2": 1.0,
                "polygon_pdf_pts": [[15, 15], [395, 15], [395, 90], [15, 90]]}]
    names = [("BEDROOM", 100.0, 50.0), ("BATHROOM", 600.0, 200.0)]
    with plans_from("CA"):
        got = rooms_between_their_walls(regions, names, [], [*walls, *beds], {"status": "CANDIDATE", "outer_ring_pdf_pts": outer}, mm_per_pt=10.0)
    areas = {r["display_name"]: round(r["area_m2"], 1) for r in got}
    assert set(areas) == {"BEDROOM", "BATHROOM"}
    assert all(13.5 < a < 14.5 for a in areas.values())


def test_a_washroom_in_canada_is_a_bathroom():
    from pb_imperial_sheets import plans_from
    from pb_overseas_rooms import names_in_drawn_lettering

    with plans_from("CA"):
        assert names_in_drawn_lettering([], [{"text": "WASHROOM", "cx": 5.0, "cy": 6.0}, {"text": "STEEL BEAM", "cx": 9.0, "cy": 9.0}]) == [("BATHROOM", 5.0, 6.0)]
    with plans_from("AU"):
        assert names_in_drawn_lettering([{"name": "BED", "cx": 1, "cy": 1}], []) == []


def test_the_floor_goes_on_under_the_bath_but_not_into_a_cupboard_with_a_door():
    region = _region("BATHROOM", 30, 30, 700, 400)
    lines = _box(0, 0, 830, 430) + _box(30, 30, 700, 400) + _box(710, 30, 800, 180) + _box(710, 195, 800, 400)               # a bath 0.9 by 1.5 m, its rim 100 mm wide
    (got,) = _rooms([region], lines, names=[("BATHROOM", 300, 200)])
    assert 1.0 < got["area_m2"] - region["area_m2"] < 2.3
    door = {"kind": "swing_door", "bounds_pdf_pts": [700, 60, 710, 140]}
    assert _rooms([region], lines, names=[("BATHROOM", 300, 200)], openings=[door])[0]["area_m2"] < region["area_m2"] + 0.5


def test_a_studio_names_as_many_rooms_as_it_has_uses():
    from pb_overseas_rooms import rooms_named_together

    anchors = [{"name": "KITCHEN/DINING/LIVING", "cx": 5.0, "cy": 5.0}]
    with plans_from("CA"):
        assert rooms_named_together(anchors, [{"text": "WASHROOM", "cx": 50.0, "cy": 6.0}]) == 4
    with plans_from("AU"):
        assert rooms_named_together(anchors, []) == 0
