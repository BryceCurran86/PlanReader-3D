"""A plan whose lettering is drawn as shapes, on a sheet whose title block is real text."""
from pb_residential_room_cells import lettering_is_drawn

PLAN = (100, 100, 600, 500)


def words(n, x, y):
    return [(x, y + i, x + 5, y + i + 1, f"W{i}") for i in range(n)]


def test_a_title_block_full_of_text_does_not_make_the_plan_readable():
    assert lettering_is_drawn(words(120, 700, 100), PLAN)
    assert lettering_is_drawn([], PLAN)


def test_a_plan_with_its_own_printed_text_is_read_from_it():
    assert not lettering_is_drawn(words(30, 300, 200), PLAN)


def test_a_long_floor_named_for_its_linen_cupboard_is_the_hall():
    from pb_residential_room_cells import halls_by_their_doorways

    def named(label, x1):
        room = {"role": "named_region", "labels": [label], "display_name": label, "area_m2": x1 * 40 * (35.277778 / 1000) ** 2,
                "polygon_pdf_pts": [(0, 0), (x1, 0), (x1, 40), (0, 40)]}
        doors = [{"opening_category": "hinged_door", "bounds_pdf_pts": (x, 40, x + 10, 43)} for x in (0, 15, 30)]
        return halls_by_their_doorways([room], doors, [(-5, -5), (305, -5), (305, 90), (-5, 90)], mm_per_pt=35.277778)[0]["display_name"]

    assert named("LINEN", 200) == "HALL / LINEN"
    assert named("LINEN", 45) == "LINEN"              # small enough to be the cupboard itself
    assert named("STUDY", 200) == "STUDY"


def test_room_names_an_alteration_plan_prints():
    from pb_residential_ingestion_suite import _OUTLINED_ROOM_RE
    from pb_residential_room_cells import printed_room_names

    def names(text):
        return [n for n, _x, _y in printed_room_names([(10, 10, 60, 18, text, 0, 0, 0)], _OUTLINED_ROOM_RE)]

    assert names("Flexible") == ["FLEXIBLE ROOM"]
    assert names("Ex Loung") == ["EX LOUNGE"]
    assert names("Flexible duct") == names("use flexible") == []


def test_a_name_printed_on_the_bed_takes_the_floor_round_it():
    from pb_residential_room_cells import beds_given_back_to_their_room

    def region(name, pts):
        return {"role": "named_region" if name else "unclassified_enclosed_region", "labels": [name] if name else [], "display_name": name or "Unlabelled",
                "area_m2": 1.0, "polygon_pdf_pts": pts, "interior_hole_rings_pdf_pts": []}

    bed = [(40, 0), (80, 0), (80, 55), (40, 55)]
    floor = [(0, 0), (37, 0), (37, 58), (83, 58), (83, 0), (110, 0), (110, 100), (0, 100)]
    room, = beds_given_back_to_their_room([region("BEDROOM", bed), region(None, floor)], mm_per_pt=35.277778)
    assert room["labels"] == ["BEDROOM"] and 13.0 < room["area_m2"] < 13.8
    # a robe is that small, and a wall away is another space
    assert len(beds_given_back_to_their_room([region("ROBE", bed), region(None, floor)], mm_per_pt=35.277778)) == 2
    apart = [(0, 0), (30, 0), (30, 65), (90, 65), (90, 0), (110, 0), (110, 100), (0, 100)]
    assert len(beds_given_back_to_their_room([region("BEDROOM", bed), region(None, apart)], mm_per_pt=35.277778)) == 2
