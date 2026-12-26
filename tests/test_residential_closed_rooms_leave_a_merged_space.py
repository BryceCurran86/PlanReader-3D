"""A traced space that ran over closed rooms gives them back, and keeps the open floor beside them."""
from shapely.geometry import box

from pb_residential_room_cells import rooms_from_wall_cells

MM = 35.28


def _region(shape, labels):
    return {"region_id": "r1", "display_name": " / ".join(labels), "labels": labels, "role": "named_region",
            "area_m2": shape.area * (MM / 1000) ** 2, "polygon_pdf_pts": [list(p) for p in shape.exterior.coords[:-1]]}


HALL, BED = box(0, 0, 300, 40), box(0, 44, 100, 144)
MERGED = HALL.union(box(0, 40, 100, 144))
BIG_OPEN = box(0, -300, 300, 40)          # the hall is open to a larger space, so it has no closed walls of its own


def test_a_closed_bedroom_is_parted_from_the_hall_it_was_traced_with():
    out = rooms_from_wall_cells([_region(MERGED, ["ENTRY", "BED 1"])], [BIG_OPEN, BED], [("ENTRY", 200, 20), ("BED 1", 50, 90)], mm_per_pt=MM)
    got = {r["display_name"]: r["area_m2"] for r in out}
    assert abs(got["BED 1"] - BED.area * (MM / 1000) ** 2) < 0.05
    assert abs(got["ENTRY"] - HALL.area * (MM / 1000) ** 2) < 0.6


def test_a_porch_past_the_front_door_is_parted_from_the_entry():
    names = [("ENTRY", 150, 20), ("BED 1", 50, 90), ("PORCH", 270, 20)]
    out = rooms_from_wall_cells([_region(MERGED, ["ENTRY", "PORCH", "BED 1"])], [box(0, -300, 230, 40), BED], names, mm_per_pt=MM)
    assert sorted(r["display_name"] for r in out if r["role"] == "named_region")[:1] == ["BED 1"]
    assert {"ENTRY", "PORCH"} <= {r["display_name"] for r in out}


def test_a_space_with_no_other_name_left_in_it_stays_whole():
    out = rooms_from_wall_cells([_region(MERGED, ["BED 1"])], [BED], [("BED 1", 50, 90)], mm_per_pt=MM)
    assert [r["display_name"] for r in out] == ["BED 1"] and len(out) == 1


def test_the_mattress_a_bedroom_name_is_printed_on_is_not_the_bedroom():
    bed = box(30, 60, 72, 104)                                            # 1.5 x 1.55 m, with the name on the quilt
    out = rooms_from_wall_cells([_region(MERGED, ["ROBE", "BED 1"])], [bed], [("BED 1", 50, 90), ("ROBE", 200, 20)], mm_per_pt=MM)
    assert len(out) == 1 and abs(out[0]["area_m2"] - MERGED.area * (MM / 1000) ** 2) < 0.05
