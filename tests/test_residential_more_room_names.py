"""Room names the plans print short, and a nameless space that has its name printed in it."""
from pb_residential_ingestion_suite import _OUTLINED_ROOM_RE
from pb_residential_room_cells import named_by_what_is_printed_inside, spelled_out


def test_short_names_are_rooms_and_spelled_out():
    assert spelled_out("P'WDR") == "POWDER" and spelled_out("P'DR") == "POWDER" and spelled_out("SCUL") == "SCULLERY"
    assert all(_OUTLINED_ROOM_RE.search(t) for t in ("P'WDR", "SCUL", "MEETING", "MULTI-FUNCTION ROOM", "CARE TAKER", "DOG WASH"))
    assert not any(_OUTLINED_ROOM_RE.search(t) for t in ("SCULPTURE", "LANDING"))          # a landing can be the steps outside


def test_a_nameless_space_takes_the_name_printed_in_it():
    box = lambda x: [[x, 0], [x + 50, 0], [x + 50, 40], [x, 40]]
    cupboard = {"role": "named_region", "labels": [], "display_name": "CUPBOARD (no name on plan)", "polygon_pdf_pts": box(0)}
    hall = {"role": "named_region", "labels": ["HALL"], "display_name": "HALL", "polygon_pdf_pts": box(100)}
    names = [("L'DRY", 20.0, 20.0), ("HALL", 120.0, 20.0)]
    assert [r["display_name"] for r in named_by_what_is_printed_inside([cupboard, hall], names)] == ["L'DRY", "HALL"]
    assert named_by_what_is_printed_inside([cupboard, hall], [*names, ("L'DRY", 130.0, 20.0)])[0]["display_name"] == cupboard["display_name"]
    stair = {**cupboard, "display_name": "STAIR (no name on plan)"}
    assert named_by_what_is_printed_inside([stair], [("STORE", 20.0, 20.0)])[0]["display_name"] == stair["display_name"]


def test_an_ensuite_named_inside_the_bedroom_is_a_room_not_read():
    import re

    from pb_residential_room_cells import room_names_without_a_room

    rooms = [{"role": "named_region", "display_name": "MASTER", "labels": ["MASTER"], "polygon_pdf_pts": [(0, 0), (200, 0), (200, 100), (0, 100)]},
             {"role": "named_region", "display_name": "BATH / WC", "labels": ["BATH", "WC"], "polygon_pdf_pts": [(220, 0), (300, 0), (300, 100), (220, 100)]}]
    pattern = re.compile(r"ENS|MASTER|BATH|WC|ROBE")
    names = [("MASTER", 150, 50), ("ENS", 60, 50), ("BATH", 250, 50), ("ROBE", 20, 50)]
    assert room_names_without_a_room(rooms, names, pattern, mm_per_pt=35.28) == ["ENS"]


def test_a_bedroom_bigger_than_any_bedroom_is_several_rooms_run_together():
    from pb_residential_takeoff_schedule import _too_big_for_a_bedroom

    assert _too_big_for_a_bedroom({"display_name": "MASTER", "area_m2": 48.8})
    assert not _too_big_for_a_bedroom({"display_name": "MASTER / W.I.R", "area_m2": 25.4})
    assert not _too_big_for_a_bedroom({"display_name": "LIVING / BED 1", "area_m2": 52.0})      # an open studio
