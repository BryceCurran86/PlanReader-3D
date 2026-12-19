"""CL14/CL19: opening heights from printed schedule tables and door notes."""
import pytest

from pb_residential_opening_heights import heights_from_door_note, heights_from_table, read_schedule_table


def tok(text, x, y):
    return text, (x, y - 3, x + 4.0 * len(text), y + 3)


def line(y, *cells):
    return [tok(t, x, y) for x, t in cells]


HEAD = line(20, (40, "Window"), (70, "Schedule")) + line(40, (20, "Mark"), (90, "Width"), (160, "Height"), (215, "Head"), (233, "Height"))
ROWS = HEAD + line(60, (20, "01"), (90, "2100"), (160, "1800"), (213, "2340")) + line(75, (20, "02"), (90, "1400"), (160, "1200"), (213, "2340")) \
    + line(90, (20, "03"), (90, "1400"), (160, "900"), (213, "2340"))


def op(oid, width, label=None, kind="window", **kw):
    return {"opening_id": oid, "geometric_width_mm": width, "label": label, "opening_category": kind, **kw}


def test_one_entry_to_a_line_with_marks_lettered_by_the_table_title():
    rows = read_schedule_table(ROWS)
    assert [(r["tag"], r["width_mm"], r["height_mm"], r["sill_height_mm"]) for r in rows] == [("W1", 2100, 1800, 540), ("W2", 1400, 1200, 1140), ("W3", 1400, 900, 1440)]


def test_one_entry_to_a_column_with_notes_beside_the_table():
    toks = line(20, (200, "ID"), (300, "W1"), (400, "W2")) + line(35, (30, "2000"), (200, "Height"), (300, "600"), (400, "2,098")) \
        + line(45, (200, "Width"), (300, "1,800"), (400, "1,722")) + line(55, (200, "Window"), (228, "sill"), (246, "height"), (300, "1,050"), (400, "0")) \
        + line(65, (200, "Window"), (228, "head"), (248, "height"), (300, "1,650"), (400, "2,098"))
    assert read_schedule_table(toks) == [
        {"tag": "W1", "width_mm": 1800, "height_mm": 600, "head_height_mm": 1650, "sill_height_mm": 1050},
        {"tag": "W2", "width_mm": 1722, "height_mm": 2098, "head_height_mm": 2098, "sill_height_mm": 0}]


def test_tag_decides_and_width_alone_only_where_every_entry_agrees():
    rows = read_schedule_table(ROWS)
    got = heights_from_table([op("a", 1405, "W-02"), op("b", 1405), op("c", 2101), op("d", 1405, "W-01"), op("e", 1405, kind="door")], rows, schedule_page_index=9)
    assert {k: v["height_mm"] for k, v in got.items()} == {"a": 1200, "c": 1800}


def test_entry_with_an_illegible_height_rules_its_width_out():
    toks = ROWS + line(105, (20, "04"), (90, "2100"), (160, "1B00"), (213, "2340"))
    assert "c" not in heights_from_table([op("c", 2101)], read_schedule_table(toks), schedule_page_index=9)


def test_same_tag_with_two_sizes_is_left_out():
    toks = ROWS + line(105, (20, "01"), (90, "2100"), (160, "1500"), (213, "2340"))
    assert "W1" not in {r["tag"] for r in read_schedule_table(toks)}


def test_internal_door_note_covers_internal_doors_only():
    words = [(0, 0, 1, 1, w) for w in "ALL GROUND FLOOR INTERNAL DOORS TO BE 2340 HIGH UNLESS NOTED OTHERWISE".split()]
    ops = [op("in", 820, kind="door", wall_location="internal"), op("out", 820, kind="door", wall_location="external"),
           op("wir", 820, kind="door", wall_location="internal", physical_location_key="door:820x0:internal:BED 1+WIR@1,2")]
    assert {k: v["height_mm"] for k, v in heights_from_door_note(ops, words, page_index=2).items()} == {"in": 2340.0}
    two = words + [(0, 0, 1, 1, w) for w in "INTERNAL DOORS 2040 HIGH".split()]
    assert heights_from_door_note(ops, two, page_index=2) == {}


def test_two_sheets_that_disagree_on_a_tag_settle_nothing():
    rows = read_schedule_table(ROWS) + [{"tag": "W2", "width_mm": 1400, "height_mm": 1500}]
    assert heights_from_table([op("a", 1405, "W-02")], rows, schedule_page_index=9) == {}


@pytest.mark.parametrize("turn", [0, 90, 270])
def test_untitled_sheet_with_a_tagged_table_is_read(tmp_path, turn):
    import fitz
    from pb_residential_opening_heights import OpeningHeightReader
    with fitz.open() as doc:
        doc.new_page()
        page = doc.new_page()
        page.set_rotation(turn)
        for text, b in ROWS:
            page.insert_text(fitz.Point(b[0], b[3]) * page.derotation_matrix, text, fontsize=6, rotate=turn)
        doc.save(tmp_path / "s.pdf")
    reader = OpeningHeightReader(str(tmp_path / "s.pdf"), [], {}, {"sheets": [
        {"page_index": 0, "classification": "floor_plan"}, {"page_index": 1, "classification": "not_floor_plan", "title": None}]})
    got = reader(0, [op("a", 1405, "W-02", wall_location="external"), op("b", 2100, "W-01")])
    assert {k: (v["height_mm"], v["sill_height_mm"], v["height_page_index"]) for k, v in got.items()} == {"a": (1200, 1140, 1), "b": (1800, 540, 1)}
