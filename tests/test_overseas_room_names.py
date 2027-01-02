import fitz
import pytest

from pb_imperial_sheets import sheets_in_millimetres
from pb_overseas_room_names import known_name, on_the_plan


@pytest.mark.parametrize("label,country,known", [
    ("CLOSET", "US", "ROBE"), ("Walk-in Closet", "US", "WIR"), ("W.I.C.", "CA", "WIR"), ("GREAT ROOM", "US", "LIVING"), ("UTILITY", "US", "LAUNDRY"), ("DEN", "CA", "STUDY"),
    ("OWNER'S BATH", "US", "ENSUITE"), ("CLOSET 2", "US", "ROBE 2"), ("UTILITY ROOM", "GB", "LAUNDRY"), ("LANDING", "GB", "HALL"), ("Cloakroom", "GB", "POWDER"),
    ("KITCHEN", "US", None), ("UTILITY TRENCH", "US", None), ("CLOSET", "AU", None), ("LANDING", None, None), ("UTILITY", "NZ", None), ("GARDEN", "US", None), ("DENVER", "US", None)])
def test_the_name_the_reading_knows(label, country, known):
    assert known_name(label, country) == known


def test_the_customer_sees_the_plans_own_word():
    assert on_the_plan("BED 1 / ROBE", {"ROBE": "CLOSET"}) == "BED 1 / CLOSET" and on_the_plan("WARDROBE", {"ROBE": "CLOSET"}) == "WARDROBE"


def _sheet(*words):
    doc = fitz.open()
    page = doc.new_page()
    for i, text in enumerate(words):
        page.insert_text((60, 60 + 40 * i), text, fontsize=10)
    return doc.tobytes()


def test_a_british_set_changes_only_its_room_names_and_only_when_said_to_be_british():
    source = _sheet("UTILITY", "3810", "SCALE 1:50", "9'-1\"")
    assert sheets_in_millimetres(source) == (source, {}) and sheets_in_millimetres(source, "AU") == (source, {})
    made, changed = sheets_in_millimetres(source, "GB")
    assert changed == {0: {"sizes_written_in_mm": 0, "room_names": {"LAUNDRY": "UTILITY"}}}
    said = fitz.open(stream=made, filetype="pdf")[0].get_text()
    assert "LAUNDRY" in said and "3810" in said and "1:50" in said and "9'-1" in said


def test_a_set_in_feet_has_american_rooms():
    _made, changed = sheets_in_millimetres(_sheet("SCALE: 1/4\" = 1'-0\"", "CLOSET", "12'-6\""))
    assert changed[0] == {"sizes_written_in_mm": 2, "room_names": {"ROBE": "CLOSET"}}


def test_a_floor_too_big_for_the_closet_along_it_is_the_hall_on_an_overseas_plan():
    from pb_imperial_sheets import plans_from
    from pb_residential_room_cells import halls_by_their_doorways
    ring = [(0, 0), (600, 0), (600, 400), (0, 400)]
    floor = {"role": "named_region", "labels": ["ROBE"], "display_name": "ROBE", "area_m2": 24.0, "polygon_pdf_pts": ring}
    doors = [{"opening_category": "door", "bounds_pdf_pts": (x, 0, x + 80, 10)} for x in (20, 200, 400)]
    read = lambda f: halls_by_their_doorways([f], doors, [(-10, -10), (610, -10), (610, 410), (-10, 410)], mm_per_pt=10.0)[0]["display_name"]
    assert read(floor) == "ROBE"
    with plans_from("US"):
        assert read(floor) == "HALL / ROBE" and read({**floor, "area_m2": 6.0}) == "ROBE" and read({**floor, "labels": ["BEDROOM", "ROBE"], "display_name": "BED"}) == "BED"


def test_a_sheet_title_is_not_a_drawing_room_and_a_new_closet_is_a_closet():
    from pb_overseas_room_names import known_name
    assert known_name("DRAWING", "GB") is None and known_name("DRAWING ROOM", "GB") == "LIVING" and known_name("RECEPTION 2", "GB") == "LIVING 2"
    assert known_name("(N) CLOSET", "US") == "ROBE" and known_name("(E) UTILITY ROOM", "CA") == "LAUNDRY" and known_name("(N) WALL", "US") is None


def test_the_upper_floor_of_an_american_house():
    from pb_overseas_room_names import known_name
    said = {"(OPEN TO BELOW)": "VOID", "BRIDGE": "HALL", "HIS": "WIR", "HERS": "WIR", "ELEV.": "LIFT", "(N) COVERED VERANDA": "VERANDAH", "(R) DEN": "STUDY", "SIDE PORCH": "PORCH"}
    assert {k: known_name(k, "US") for k in said} == said
    assert all(known_name(k, "US") is None for k in ("(OPEN TO ABOVE)", "ELEV. 100'-0\"", "BRIDGE BEAM", "HIS SINK")) and known_name("BRIDGE", "AU") is None


def test_the_short_names_on_a_new_zealand_plan():
    from pb_overseas_room_names import known_name

    assert [known_name(said, "NZ") for said in ("bed04", "En-s", "WD", "Laundry")] == ["BEDROOM 4", "ENSUITE", "ROBE", None]
    assert known_name("W/D", "US") is None                     # a washer and dryer there
    assert known_name("bed04", None) is None and known_name("bed04", "AU") is None


def test_a_playroom_is_a_room():
    from pb_overseas_room_names import known_name

    assert [known_name("PLAYROOM", c) for c in ("GB", "US", "CA", "NZ")] == ["RUMPUS"] * 4 and known_name("PLAYROOM", "AU") is None


@pytest.mark.parametrize("country", ["US", "CA", "GB", "NZ"])
def test_a_scullery_is_read_as_a_pantry(country):
    assert known_name("Scullery", country) == "PANTRY" and known_name("SCULLERY", "AU") is None


def _names_given_back(country, *sheets):
    doc = fitz.open()
    for words in sheets:
        doc.insert_pdf(fitz.open(stream=_sheet(*words), filetype="pdf"))
    return {k: v for c in sheets_in_millimetres(doc.tobytes(), country)[1].values() for k, v in c.get("room_names", {}).items()}


def test_a_word_is_given_back_only_where_it_can_mean_one_thing():
    assert _names_given_back("GB", ["UTILITY", "LANDING"]) == {"LAUNDRY": "UTILITY", "HALL": "LANDING"}
    assert _names_given_back("GB", ["UTILITY", "LANDING", "HALL"]) == {"LAUNDRY": "UTILITY"}                # the hall is not a landing
    assert _names_given_back("GB", ["HALL"], ["LANDING"]) == {}                                              # nor on another sheet of the set
    assert _names_given_back("US", ["PANTRY", "SCULLERY"]) == {}
    assert _names_given_back("US", ["GREAT ROOM", "FAMILY ROOM"]) == {}
    assert _names_given_back("US", ["CLOSET", "CLOSET 2", "(N) CLOSET"]).keys() == {"ROBE", "ROBE 2"}
