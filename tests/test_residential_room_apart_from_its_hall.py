"""A bedroom traced together with the hall outside its door is parted from it, though the hall carries no name."""
from shapely.geometry import box

from pb_residential_room_cells import rooms_from_wall_cells

MM = 100.0            # one point is 100 mm


def _read(hall, bed=box(0, 0, 40, 40)):
    pts = [(0, 0), (40, 0), (40, 41), (70, 41), (70, 56), (0, 56), (0, 0)]
    region = {"region_id": "r1", "role": "named_region", "labels": ["BED 2"], "display_name": "BED 2", "area_m2": 26.0, "polygon_pdf_pts": pts}
    return rooms_from_wall_cells([region], [bed, hall], [("BED 2", 20, 20)], mm_per_pt=MM)


def test_a_hall_a_wall_away_is_its_own_space():
    rows = _read(box(0, 41, 70, 56))
    assert [(r["display_name"], r["area_m2"]) for r in rows] == [("BED 2", 16.0), ("Unlabelled region — review", 10.5)]


def test_a_bench_that_touches_the_room_is_part_of_it():
    assert len(_read(box(0, 40, 70, 56))) == 1
