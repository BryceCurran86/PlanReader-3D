from pb_source_room_opening_review import printed_room_names


def word(text, x, block=1, line=1):
    return (x, 0, x + 10, 10, text, block, line, 0)


def test_compound_room_names_remain_distinct():
    assert printed_room_names([
        word("FOOD", 0), word("PREP", 12),
        word("FOOD", 30), word("SERVICE", 42),
        word("DRY", 60), word("STORE", 72),
        word("OFFICE", 90),
    ]) == ("FOOD PREP", "FOOD SERVICE", "DRY STORE", "OFFICE")


def test_compound_label_does_not_cross_source_lines_or_large_gaps():
    assert printed_room_names([
        word("FOOD", 0), word("PREP", 12, line=2),
        word("COLD", 30), word("ROOM", 100),
    ]) == ()
