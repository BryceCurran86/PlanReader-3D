"""A schedule with one column to an entry: windows tagged by their floor, paired leaves, and doors drawn with their frames."""
from pb_residential_opening_heights import heights_from_table, read_schedule_table


def _table(rows, tags):
    """ID across the top, then one heading to a line with a figure under each tag."""
    out = [("ID", (0.0, 0.0, 8.0, 6.0))] + [(t, (100.0 + 80 * i, 0.0, 120.0 + 80 * i, 6.0)) for i, t in enumerate(tags)]
    for k, (name, values) in enumerate(rows, 1):
        x = 0.0
        for word in name.split():
            out.append((word, (x, 12.0 * k, x + 4 * len(word), 12.0 * k + 6)))
            x += 4 * len(word) + 3
        out += [(v, (100.0 + 80 * i, 12.0 * k, 120.0 + 80 * i, 12.0 * k + 6)) for i, v in enumerate(values)]
    return out


WINDOWS = _table([("Height", ("1,200", "300")), ("Width", ("2,100", "900")), ("Window sill height", ("1,200", "2,100")), ("Window head height", ("2,400", "2,400"))], ("GW01", "FW04"))
DOORS = _table([("Height", ("2,340", "2,340", "2,340")), ("Width", ("820", "2/820", "3,200"))], ("GD02", "GD05", "GD17"))


def _opening(kind, width, label=None, x=0.0):
    return {"opening_id": "o1", "opening_category": kind, "geometric_width_mm": width, "label": label, "bounds_pdf_pts": [x, 0.0, x + 25.0, 3.0]}


def _height(op, table, words=()):
    return (heights_from_table([op], read_schedule_table(table), schedule_page_index=9, words=words).get("o1") or {}).get("height_mm")


def test_windows_tagged_by_their_floor_have_a_height_head_and_sill():
    rows = {r["tag"]: r for r in read_schedule_table(WINDOWS)}
    assert (rows["GW1"]["height_mm"], rows["GW1"]["sill_height_mm"], rows["GW1"]["head_height_mm"]) == (1200.0, 1200.0, 2400.0)
    assert _height(_opening("window", 2100.0, "GW01"), WINDOWS) == 1200.0 and _height(_opening("window", 900.0, "FW04"), WINDOWS) == 300.0


def test_two_leaves_are_as_wide_as_both():
    assert {r["tag"]: r["width_mm"] for r in read_schedule_table(DOORS)}["GD5"] == 1640.0
    assert _height(_opening("open_passage", 1719.0, "GD05"), DOORS) == 2340.0


def test_a_door_drawn_with_its_frame_takes_the_height_of_the_tag_beside_it():
    beside = [(5.0, 8.0, 20.0, 14.0, "GD02")]
    assert _height(_opening("door", 900.0), DOORS, beside) == 2340.0
    assert _height(_opening("door", 900.0), DOORS) is None                       # no tag, no height
    assert _height(_opening("door", 1200.0), DOORS, beside) is None              # that tag is a narrower door
    assert _height(_opening("open_passage", 900.0), DOORS, beside) is None       # no door is drawn there: the tag is some other door's


def test_a_stack_of_glass_drawn_a_little_short_is_still_its_own_tag():
    assert _height(_opening("stacker", 3120.0, "GD17"), DOORS) == 2340.0
    assert _height(_opening("stacker", 2900.0, "GD17"), DOORS) is None


def test_a_tag_is_read_when_an_opening_carries_it_with_its_floor_letter():
    from pb_residential_wall_gap_openings import printed_tag_shortfall

    words = [(0, 0, 5, 5, t) for t in ("W01", "W02", "W08", "D01", "D05")]
    openings = [{"opening_category": "window", "gap_kind": "between_wall_ends", "label": "GW01"}, {"opening_category": "window", "gap_kind": "glazed", "label": "GW02"},
                {"opening_category": "open_passage", "label": "GD05"}, {"opening_category": "door"}]
    (short,) = printed_tag_shortfall(words, openings, storey="G")
    assert (short["kind"], short["tags_printed"], short["openings_read"], short["tags_without_an_opening"]) == ("window", 3, 2, ["GW08"])
