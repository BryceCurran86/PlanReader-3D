"""One door or window is one, however many of its lines or notes the reading finds it by."""
from pb_residential_garage_doors import garage_door_names, garage_doors_between_jambs, name_garage_doors
from pb_residential_opening_rules import build_opening_completeness_audit, drawn_again

MM = 35.278


def op(oid, box, category="window", label=None, **more):
    return {"opening_id": oid, "opening_category": category, "label": label, "bounds_pdf_pts": list(box), "width_mm": (box[2] - box[0]) * MM, **more}


def test_a_window_read_from_two_pairs_of_its_lines_counts_once_and_keeps_its_tag():
    pair = [op("a", (100, 50, 162, 53)), op("b", (100.3, 53.3, 162, 57), label="W04")]
    assert drawn_again(pair, MM) == {"a": ("b", "the_same_opening_read_from_other_lines")}
    kept = build_opening_completeness_audit(pair, mm_per_pt=MM)
    assert [o["opening_id"] for o in kept["openings"]] == ["b"]


def test_openings_that_only_look_alike_are_all_kept():
    across_a_room = [op("a", (100, 50, 162, 54)), op("b", (100, 150, 162, 154))]
    side_by_side = [op("a", (100, 50, 140, 54)), op("b", (141, 50, 181, 54))]
    two_tags = [op("a", (100, 50, 162, 53), label="W04"), op("b", (100, 54, 162, 57), label="W05")]
    stacked = [op("a", (100, 50, 162, 54)), op("a-under", (100, 50, 162, 54), stacked_with="a")]
    for rows in (across_a_room, side_by_side, two_tags, stacked):
        assert drawn_again(rows, MM) == {}


def test_deck_boards_are_not_windows_and_a_tagged_door_among_them_stays():
    boards = [op("d", (470, 306, 615, 312), "sliding_door", "D01"), *(op(f"w{n}", (470, y, 615, y + 6)) for n, y in enumerate((284, 291, 299)))]
    assert set(drawn_again(boards, MM)) == {"w0", "w1", "w2"}


def jambs(x0, x1, y, *, thick=7.0):
    """Two wall ends facing each other up the page, the door line between them and the wall running on."""
    return [(0, y, x0, x1), *((1, x, y, y + thick) for x in (x0, x1)), (0, y + thick, x0 - 30, x0), (0, y + thick, x1, x1 + 30), (0, y, x0 - 30, x0), (0, y, x1, x1 + 30)]


def test_a_garage_door_named_again_on_its_dimension_line_is_one_door():
    segs = [*jambs(100, 243, 200), *jambs(100, 243, 310, thick=4.0)]
    names = [("SECTIONAL", 170.0, 180.0), ("GARAGE", 170.0, 309.0)]
    alone = garage_doors_between_jambs(segs, names[:1], mm_per_pt=MM)
    both = garage_doors_between_jambs(segs, names, mm_per_pt=MM)
    assert len(alone) == 1 and [g["bounds_pdf_pts"] for g in both] == [g["bounds_pdf_pts"] for g in alone]


def test_the_lines_of_a_tagged_window_are_not_called_a_garage_door():
    window = op("a", (100, 53.3, 162, 57), label="W04", axis="horizontal", gap_width_mm=2190.0)
    lines = op("b", (100.3, 50, 162, 53), axis="horizontal", gap_width_mm=2167.0)
    assert name_garage_doors([window, lines], [("PANEL", 130.0, 40.0)], mm_per_pt=MM) == [("PANEL", 130.0, 40.0)]
    assert lines["opening_category"] == "window"


def test_a_round_tag_with_gd_over_its_number_names_a_garage_door():
    tag = [(983, 493, 991, 501, "GD"), (984, 498, 990, 506, "01")]
    assert [n[0] for n in garage_door_names(tag)] == ["GD01"]
    assert garage_door_names([*tag, (500, 493, 508, 501, "GW"), (501, 498, 507, 506, "01")]) == []


def test_a_long_run_of_gd_tags_is_the_glass_doors_and_names_no_garage():
    tags = [w for n in range(1, 9) for w in ((100 * n, 493, 100 * n + 8, 501, "GD"), (100 * n + 1, 498, 100 * n + 7, 506, f"{n:02d}"))]
    assert garage_door_names(tags) == []
    assert garage_door_names([(100 * n, 493, 100 * n + 20, 501, f"GD{n:02d}") for n in range(1, 9)]) == []
    assert [n[0] for n in garage_door_names([*tags, (50, 50, 80, 58, "ROLLER")])] == ["ROLLER"]


def test_a_door_found_twice_by_notes_on_both_lines_is_still_kept_once():
    segs = [*jambs(100, 243, 200), *jambs(100, 243, 290, thick=4.0)]
    for names in ([("RD02", 170.0, 203.0), ("RD02", 170.0, 285.0)], [("RD02", 170.0, 285.0), ("RD02", 170.0, 203.0)], [("RD02", 170.0, 203.0), ("RD02", 170.0, 292.0)]):
        assert len(garage_doors_between_jambs(segs, names, mm_per_pt=MM)) == 1


def test_a_row_of_townhouses_keeps_its_garage_tags_and_a_house_of_glass_doors_does_not():
    tags = [(100 * k, 100, 100 * k + 20, 106, f"GD0{k}") for k in range(1, 7)]
    garages = [(100 * k, 60, 100 * k + 30, 66, "GARAGE") for k in range(1, 7)]
    assert [n[0] for n in garage_door_names([*tags, *garages])] == [f"GD0{k}" for k in range(1, 7)]
    assert garage_door_names([*tags, garages[0]]) == []
    notes = [w for x0, y0, x1, y1, t in garages for w in ((x0, y0, x1, y1, t), (x1 + 3, y0, x1 + 25, y1, "DOOR"))]
    assert not [n for n in garage_door_names([*tags, *notes]) if n[0].startswith("GD")]      # a garage door note is not another garage
