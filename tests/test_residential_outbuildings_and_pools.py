"""A pool house or shed drawn with a house: its own building, and the floor of the room its pool is in."""
from pb_residential_complete_trades import aggregate_multistorey_building_takeoff
from pb_residential_pool_room import pool_rooms_named
from pb_residential_storey_footprints import outbuilding_name, outbuildings

MM = 50.0
WALL = {"status": "CANDIDATE", "outer_ring_pdf_pts": [(0, 0), (400, 0), (400, 200), (0, 200), (0, 0)]}


def _room(x0, y0, x1, y1, role="unclassified_enclosed_region", name="Unlabelled region"):
    return {"role": role, "display_name": name, "polygon_pdf_pts": [(x0, y0), (x1, y0), (x1, y1), (x0, y1)], "area_m2": (x1 - x0) * (y1 - y0) * 0.0025}


POOL = {"type": "s", "color": (0, 0, 0), "items": [("re", (50, 50, 250, 110), 1)]}
WORD = (140, 75, 160, 85, "Pool")


def test_the_room_takes_its_name_from_the_pool_and_the_water_is_no_floor():
    got = pool_rooms_named([_room(2, 2, 398, 198)], [WORD], [POOL], WALL, mm_per_pt=MM)[0]
    assert (got["display_name"], got["role"], got["pool_m2"]) == ("POOL ROOM", "named_region", 30.0)


def test_an_outdoor_pool_a_named_room_or_a_pool_without_an_edge_changes_nothing():
    out = _room(402, 2, 800, 198)
    for room, words, drawn in ((out, [(540, 75, 560, 85, "Pool")], [{**POOL, "items": [("re", (450, 50, 650, 110), 1)]}]),
                               (_room(2, 2, 398, 198, "named_region", "GYM"), [WORD], [POOL]), (_room(2, 2, 398, 198), [WORD], []),
                               (_room(2, 2, 398, 198), [(140, 75, 160, 85, "Pool pump")], [POOL])):
        assert pool_rooms_named([room], words, drawn, WALL, mm_per_pt=MM) == [room]
    assert pool_rooms_named([_room(2, 2, 398, 198)], [WORD], [POOL], {"status": "ABSTAINED"}, mm_per_pt=MM)[0]["role"] != "named_region"


def test_a_room_read_out_through_its_sliding_doors_stops_at_the_wall():
    got = pool_rooms_named([_room(2, 2, 398, 220)], [WORD], [POOL], WALL, mm_per_pt=MM)[0]
    assert (got["display_name"], got["area_m2"], got["pool_m2"]) == ("POOL ROOM", 194.04, 30.0)
    assert pool_rooms_named([_room(2, 2, 398, 320)], [WORD], [POOL], WALL, mm_per_pt=MM)[0]["role"] != "named_region"     # mostly yard


def test_only_a_building_in_the_yard_is_an_outbuilding():
    titles = {1: "Ground Floor", 2: "Pool House Floor Plan & Elevations", 3: "Proposed Shed Plan", 4: "Garage Plan", 5: "Studio Floor Plan", 6: "Shed Elevations", 7: None}
    assert outbuildings(titles) == {2, 3}
    assert [outbuilding_name(titles[i]) for i in (2, 3)] == ["Pool House", "Shed"]
    assert outbuildings({3: "Shed Plan"}) == set()               # a set for the shed alone


def test_an_outbuilding_counts_in_the_totals_and_not_as_a_storey():
    page = lambda i, q, **more: {"page_index": i, "status": "CANDIDATE", "regions": [], "residential_review": {
        "unified_nine_trade_takeoff": {"trade_ledger": [{"trade": "5_floors", "primary_quantity": q, "unit": "m²"}]}}, **more}
    got = aggregate_multistorey_building_takeoff({"pages": [page(0, 100.0), page(1, 20.0, separate_building="Shed Plan")]})
    assert (got["storey_count"], got["is_multistorey"]) == (1, False)
    assert got["combined_trade_totals"][0]["quantity"] == 120.0 and got["levels"][1]["level_name"] == "Shed Plan"
