"""An open plan holds several numbered rooms; two closed rooms traced as one are parted by their two names."""
from shapely.geometry import box

from pb_residential_room_cells import open_plans_take_their_numbers, rooms_from_wall_cells

MM = 25.4 / 72 * 100
PT = 1000 / MM


def region(shape, name, m2):
    return {"region_id": name, "labels": [name], "display_name": name, "role": "named_region", "area_m2": m2,
            "polygon_pdf_pts": [list(p) for p in shape.exterior.coords[:-1]]}


def test_the_open_plan_takes_every_number_that_stands_in_it():
    living = region(box(0, 0, 10 * PT, 6 * PT), "LIVING", 60.0)
    bed = region(box(11 * PT, 0, 14 * PT, 4 * PT), "BEDROOM 1", 12.0)
    court = region(box(0, 7 * PT, 10 * PT, 9 * PT), "COURTYARD", 20.0)
    read = [("KITCHEN", 3 * PT, PT), ("LIVING", PT, PT), ("MEALS", 12 * PT, PT), ("PORCH", 5 * PT, PT), ("STORE", PT, 8 * PT), ("ENTRY", 50 * PT, PT)]
    out = open_plans_take_their_numbers([living, bed, court], read)
    assert [r["labels"] for r in out] == [["LIVING", "KITCHEN"], ["BEDROOM 1"], ["COURTYARD"]]


def test_a_bedroom_and_its_ensuite_traced_as_one_are_two_rooms():
    bed, ens = box(0, 0, 3.4 * PT, 4 * PT), box(3.5 * PT, 0, 5.2 * PT, 2 * PT)
    merged = region(box(0, 0, 3.4 * PT, 4 * PT).union(box(3.4 * PT, 0, 4.9 * PT, 2 * PT)), "BED 1", 16.6)
    out = rooms_from_wall_cells([merged], [bed, ens], [("BED 1", PT, 2 * PT), ("ENS", 4 * PT, PT)], mm_per_pt=MM)
    assert sorted(r["display_name"] for r in out if r["area_m2"] > 1) == ["BED 1", "ENS"]
