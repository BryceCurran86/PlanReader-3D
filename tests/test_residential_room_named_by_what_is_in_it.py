from pb_residential_room_cells import named_by_what_is_printed_inside


def _r(name, x0, x1, labels=None):
    return {"display_name": name, "labels": labels or [name], "role": "named_region", "polygon_pdf_pts": [[x0, 0], [x1, 0], [x1, 10], [x0, 10]]}


def test_a_laundry_left_with_its_cupboards_names_takes_its_own():
    rooms = [_r("PANTRY / LINEN", 0, 50, ["PANTRY", "LINEN"]), _r("PANTRY", 50, 60), _r("LINEN", 60, 70)]
    names = [("LDRY", 20, 5), ("PANTRY", 55, 5), ("LINEN", 65, 5)]
    out = named_by_what_is_printed_inside(rooms, names)
    assert [r["display_name"] for r in out] == ["LDRY", "PANTRY", "LINEN"]


def test_a_name_kept_in_the_room_or_printed_nowhere_else_stays():
    names = [("ROBE", 5, 5), ("BED 1", 20, 5), ("LINEN", 65, 5)]
    rooms = [_r("BED 1 / ROBE", 0, 50, ["BED 1", "ROBE"]), _r("STUDY", 60, 70)]
    assert named_by_what_is_printed_inside(rooms, names) == rooms
