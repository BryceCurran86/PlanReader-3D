"""A sheet that draws one flat, or the same numbered flats again, is not another storey of the building."""
from pb_residential_complete_trades import aggregate_multistorey_building_takeoff
from pb_residential_storey_footprints import sheets_drawn_twice
from pb_residential_takeoff_schedule import build_takeoff_schedule

FIRST, FIFTH = "APT 101\nAPT 102\nFIRST FLOOR PLAN \n", "APT 502\nAPT 503\nFIFTH FLOOR PLAN \n"


def test_a_repeated_floor_and_the_plan_of_one_flat_are_found():
    twice = sheets_drawn_twice([(4, FIRST), (8, FIFTH), (57, "BED 1\nAPARTMENT PLAN \n"), (119, "APT 502\nAPT 503\nSERVICES DIAGRAM - \nFIFTH FLOOR\n")])
    assert twice == {57: {"page_index": 4, "reason": "plan_of_one_flat"}, 119: {"page_index": 8, "reason": "same_numbered_flats"}}


def test_storeys_of_the_same_homes_are_all_kept():
    # townhouses keep their numbers on every storey, and so does a flat on two levels
    assert sheets_drawn_twice([(1, "UNIT 1\nUNIT 2\nGROUND FLOOR PLAN"), (2, "UNIT 1\nUNIT 2\nFIRST FLOOR PLAN")]) == {}
    assert sheets_drawn_twice([(1, "APT 501\nAPT 502\nFIFTH FLOOR PLAN"), (2, "APT 501\nAPT 502\nSIXTH FLOOR PLAN")]) == {}
    # a set made only of plans of single homes has nothing else that draws them
    assert sheets_drawn_twice([(1, "UNIT PLAN\nBED 1"), (2, "UNIT PLAN\nBED 1")]) == {}


def test_a_sheet_drawn_twice_is_not_added_to_the_building():
    page = lambda i, **kw: {"page_index": i, "status": "CANDIDATE", **kw, "residential_review": {"unified_nine_trade_takeoff": {
        "trade_ledger": [{"trade": "5_floors", "unit": "m²", "primary_quantity": 50.0}]}}}
    out = aggregate_multistorey_building_takeoff({"pages": [page(4), page(8), page(57, already_drawn_on={"page_index": 4, "reason": "plan_of_one_flat"})]})
    assert out["storey_count"] == 2 and out["combined_trade_totals"][0]["quantity"] == 100.0


def test_frame_length_is_held_where_a_room_was_not_read():
    outer = {"status": "CANDIDATE", "outer_ring_pdf_pts": [[0, 0], [400, 0], [400, 300], [0, 300]]}                        # 48 m2
    room = lambda x1: {"region_id": "r", "role": "named_region", "display_name": "BED", "labels": ["BED"], "area_m2": x1 * 0.12,
                       "polygon_pdf_pts": [[0, 0], [x1, 0], [x1, 300], [0, 300]]}
    status = lambda x1: {r["key"]: r["status"] for r in build_takeoff_schedule(
        {"measurements": {"mm_per_pt": 20.0}, "framing": FRAME}, regions=[room(x1)], outer_wall=outer)["rows"]}
    assert status(200)["frame"] == status(200)["plates"] == "Needs review" and status(400)["frame"] == "Measured"


FRAME = {"estimated_wall_frame_run_lm": 28.0, "exterior_wall_frame_run_lm": 28.0, "total_wall_plates_lm": 84.0}
