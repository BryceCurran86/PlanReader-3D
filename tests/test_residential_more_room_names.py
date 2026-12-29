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
