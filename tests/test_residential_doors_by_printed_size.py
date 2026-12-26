"""Doors read from pale swings, printed sizes and tags, on any plan."""
from pb_residential_garage_doors import garage_doors_between_jambs
from pb_residential_opening_rules import bind_opening_wall_hosts
from pb_residential_swing_door_arcs import find_swing_arcs
from pb_residential_wall_gap_openings import (
    name_by_printed_sizes, one_record_per_doorway, sizes_at_door_tags, sliding_doors_inside)

MM = 35.278                       # 1:100


def _arc(x, y, r=24.66, grey=0.72):
    k = 0.5523 * r
    return {"color": (grey,) * 3, "width": 0.14, "type": "s", "items": [("c", (x, y), (x, y - k), (x + r - k, y - r), (x + r, y - r))]}


def _gap(box, category="open_passage", label=None):
    return {"bounds_pdf_pts": list(box), "opening_category": category, "label": label, "gap_kind": "open"}


def _word(text, x, y):
    return (x - 4, y - 2, x + 4, y + 2, text)


def test_pale_swings_are_read_only_where_none_is_dark():
    assert len(find_swing_arcs([_arc(100, 100), _arc(200, 100)], MM)) == 2
    assert len(find_swing_arcs([_arc(100, 100), _arc(200, 100, grey=0.0)], MM)) == 1     # the pale one is the house as it stands
    assert find_swing_arcs([_arc(100, 100, grey=0.95)], MM) == []


def test_the_gap_in_the_brickwork_and_the_door_behind_it_are_one_door():
    door = _gap((100, 103, 126, 106), "door")
    kept = one_record_per_doorway([door], [_gap((100, 100, 126, 103), label="D03"), _gap((200, 100, 226, 103))], mm_per_pt=MM)
    assert [o["bounds_pdf_pts"][0] for o in kept] == [200]
    assert door["label"] == "D03" and door["bounds_pdf_pts"] == [100, 100, 126, 106]


def test_a_tag_names_the_gap_of_its_own_printed_width():
    wide, narrow = _gap((100, 100, 159.5, 106), "window"), _gap((300, 100, 351, 106), "window")
    words = [_word("D04", 130, 65), _word("2,100-2,100", 130, 75), _word("W01", 325, 65), _word("600-900", 325, 75)]
    name_by_printed_sizes([wide, narrow], words, mm_per_pt=MM)
    assert (wide["label"], wide["opening_category"]) == ("D04", "sliding_door")
    assert narrow["label"] is None                                            # 1,800 wide, printed 600: not its tag


def test_a_door_width_printed_at_an_untagged_gap_inside_makes_it_a_slider():
    tagged = [_gap((x, 0, x + 51, 6), "window", f"W0{n}") for n, x in enumerate((0, 100, 200), 1)]
    inside = _gap((100, 200, 124.9, 202.5), "window")
    sliding_doors_inside([*tagged, inside], [_word("820", 112, 206)], mm_per_pt=MM)
    assert inside["opening_category"] == "sliding_door"
    alone = _gap((100, 200, 124.9, 202.5), "window")
    sliding_doors_inside([alone], [_word("820", 112, 206)], mm_per_pt=MM)
    assert alone["opening_category"] == "window"                              # this sheet tags no windows


def test_a_garage_door_in_a_frame_is_found_by_its_printed_width():
    words = [_word("D04", 142, 130), _word("3,000-2,100", 142, 118)]
    tags = sizes_at_door_tags([], words, mm_per_pt=MM)
    assert [(t[0], t[3]) for t in tags] == [("D04", 3000.0)]
    segs = [(1, 100, 100, 103.4), (1, 185.04, 100, 103.4), (0, 100, 80, 100), (0, 103.4, 80, 100), (0, 100, 185.04, 205), (0, 103.4, 185.04, 205),
            (0, 100, 101, 184.04)]
    find = lambda printed: garage_doors_between_jambs(segs, [t[:3] for t in tags], mm_per_pt=MM, printed_mm=printed)
    assert [o["gap_width_mm"] for o in find({"D04": 3000.0})] == [3000.0]
    assert find({"D04": 2400.0}) == [] and find(None) == []


def test_a_tagged_opening_with_no_leaf_is_a_door_and_the_garage_keeps_its_own():
    room = lambda name, x: {"region_id": name, "display_name": name, "role": "named_region",
                            "polygon_pdf_pts": [(x, 0), (x + 100, 0), (x + 100, 100), (x, 100)]}
    openings = [{**_gap((10, -3, 95, 0), label="D04"), "measured_opening_width_mm": 3000.0},
                {**_gap((210, -3, 270, 0), label="D02"), "measured_opening_width_mm": 2100.0},
                {**_gap((410, -3, 436, 0), label="D01"), "measured_opening_width_mm": 920.0},
                {**_gap((450, -3, 476, 0)), "measured_opening_width_mm": 920.0}]
    out = bind_opening_wall_hosts(openings, [room("GARAGE", 0), room("LIVING", 200), room("ENTRY", 400)], mm_per_pt=MM)
    assert [o["opening_category"] for o in out] == ["garage_door", "sliding_door", "door", "open_passage"]


def test_sizes_in_hundreds_beside_a_tag_give_its_width():
    from pb_residential_wall_gap_openings import widths_printed_at_tags

    words = [_word("W01", 100, 60), _word("18-21AW", 100, 70), _word("W02", 300, 60), _word("21-24SD", 300, 70), _word("W03", 600, 60)]
    assert widths_printed_at_tags(words, mm_per_pt=MM) == {"W01": (2100.0, False), "W02": (2400.0, True)}


def test_a_sized_tag_past_the_end_of_its_window_still_finds_it():
    from shapely.geometry import box

    from pb_residential_wall_gap_openings import tagged_gaps_in_solid_walls

    walls = [box(0, 100, 100, 103), box(159.5, 100, 260, 103)]             # 2,100 mm apart
    find = lambda **kw: tagged_gaps_in_solid_walls(walls, mm_per_pt=MM, words=[_word("W01", 92, 72)], scheduled_widths={"W01": 2100.0}, **kw)
    assert find() == []
    assert [o["label"] for o in find(sized_at_tag={"W01"})] == ["W01"]


def test_a_cavity_door_is_the_gap_its_width_is_printed_in():
    from shapely.geometry import box

    from pb_residential_wall_gap_openings import doors_of_plain_printed_width

    pocket = box(0, 100, 100, 102.6).difference(box(70, 100.9, 101, 101.7))
    walls, words = [pocket, box(124.7, 100, 250, 102.6)], [_word("870", 112, 101)]
    assert [o["opening_category"] for o in doors_of_plain_printed_width(walls, words, mm_per_pt=MM)] == ["cavity_slider"]
    assert doors_of_plain_printed_width(walls, [_word("620", 112, 101)], mm_per_pt=MM) == []
    assert doors_of_plain_printed_width(walls, words, mm_per_pt=MM, taken=[(100, 100, 124.7, 102.6)]) == []


def _room(name, x0, y0, x1, y1, role="named_region"):
    return {"display_name": name, "labels": [name], "role": role, "polygon_pdf_pts": [(x0, y0), (x1, y0), (x1, y1), (x0, y1)]}


def test_an_arrow_names_the_deck_it_points_into():
    from pb_residential_room_cells import outdoors_named_by_an_arrow

    arrow = {"color": (0, 0, 0), "items": [("l", (150, 50), (230, 50))]}
    words = [(232, 46, 250, 54, "Deck"), (252, 46, 256, 54, "&")]
    named = lambda rooms, lines=(arrow,): [r["display_name"] for r in outdoors_named_by_an_arrow(rooms, lines, words)]
    assert named([_room("Unlabelled", 0, 0, 200, 100, "unclassified_enclosed_region")]) == ["DECK"]
    assert named([_room("LIVING", 0, 0, 200, 100)]) == ["LIVING"]
    assert named([_room("Unlabelled", 0, 0, 200, 100, "unclassified_enclosed_region")], ()) == ["Unlabelled"]


def test_a_deck_at_the_edge_is_left_out_of_the_outer_wall_and_a_courtyard_is_not():
    from pb_residential_wall_envelope import outline_without_decks

    wall = {"status": "CANDIDATE", "outer_ring_pdf_pts": [(0, 0), (300, 0), (300, 300), (200, 300), (200, 400), (0, 400)]}
    living = _room("LIVING", 5, 5, 295, 295)
    out = outline_without_decks(wall, [living, _room("DECK", 3, 300, 197, 397)], mm_per_pt=MM)
    assert out["decks_left_out"] and out["bbox_m"] == [10.583, 10.583]
    assert "decks_left_out" not in outline_without_decks(wall, [living, _room("COURTYARD", 100, 100, 200, 200)], mm_per_pt=MM)
    assert "decks_left_out" not in outline_without_decks(wall, [living, _room("LIVING / DECK", 3, 300, 197, 397)], mm_per_pt=MM)


def test_a_circled_number_is_no_door_width():
    from shapely.geometry import box

    from pb_residential_wall_gap_openings import doors_of_plain_printed_width

    words = [_word("\u2460", 112, 101)]
    assert doors_of_plain_printed_width([box(0, 100, 100, 102.6)], words, mm_per_pt=MM) == []
    sliding_doors_inside([_gap((x, 0, x + 51, 6), "window", f"W0{n}") for n, x in enumerate((0, 100, 200), 1)], words, mm_per_pt=MM)


def test_a_passage_with_a_door_width_printed_in_it_has_a_door():
    from pb_residential_wall_gap_openings import passages_with_a_door_width

    span = 928 / MM
    passage = lambda: {"opening_category": "open_passage", "label": None, "bounds_pdf_pts": [100, 100, 100 + span, 102.5]}
    door, wide, beyond = passage(), passage(), passage()
    middle = 100 + span / 2
    passages_with_a_door_width([door], [_word("870", middle, 101)], mm_per_pt=MM)
    passages_with_a_door_width([wide], [_word("720", middle, 101)], mm_per_pt=MM)
    passages_with_a_door_width([beyond], [_word("870", middle, 101 + 600 / MM)], mm_per_pt=MM)
    assert [o["opening_category"] for o in (door, wide, beyond)] == ["door", "open_passage", "open_passage"]
