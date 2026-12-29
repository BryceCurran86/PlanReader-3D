from pb_residential_opening_heights import heights_from_table, heights_printed_beside


def _window(n, x, wide, label=None):
    return {"opening_id": f"o{n}", "opening_category": "window", "label": label, "bounds_pdf_pts": [x, 100.0, x + wide / 35.28, 107.0],
            "geometric_width_mm": wide, "gap_width_mm": wide}


def test_a_code_typed_with_a_space_or_up_the_sheet_is_still_one_code():
    ops = [_window(1, 50, 1800), _window(2, 200, 2100), _window(3, 350, 1800), _window(4, 500, 1800)]
    words = [(55, 110, 85, 120, "18-18AW"), (205, 110, 235, 120, "18-21AW"),
             (355, 110, 375, 120, "09-18"), (378, 110, 390, 120, "AW"),
             (505, 121, 513, 136, "04-18"), (505, 110, 513, 119, "AW")]
    got = {k: v["height_mm"] for k, v in heights_printed_beside(ops, words, page_index=0).items()}
    assert got == {"o1": 1800.0, "o2": 1800.0, "o3": 900.0, "o4": 400.0}


def test_two_figures_with_no_maker_letters_after_them_are_not_a_code():
    ops = [_window(1, 50, 1800), _window(2, 200, 2100), _window(3, 350, 1800), _window(4, 500, 1800)]
    words = [(55, 110, 85, 120, "18-18AW"), (205, 110, 235, 120, "18-21AW"), (505, 110, 535, 120, "18-18AW"), (355, 110, 375, 120, "09-18")]
    assert "o3" not in heights_printed_beside(ops, words, page_index=0)


def _scheduled(agreeing, short):
    ops = [_window(i, 60 * i, 900 + 200 * i, f"W{i}") for i in range(1, agreeing + 1)] + [_window(9, 700, 1810 - short, "W27")]
    rows = [{"tag": f"W{i}", "width_mm": 900.0 + 200 * i, "height_mm": 1200.0} for i in range(1, agreeing + 1)] + [{"tag": "W27", "width_mm": 1810.0, "height_mm": 515.0}]
    return heights_from_table(ops, rows, schedule_page_index=8, words=[(700, 110, 712, 118, "W27")]).get("o9", {}).get("height_mm")


def test_a_window_drawn_a_little_short_takes_the_entry_under_its_own_tag():
    assert _scheduled(6, 215) == 515.0
    assert _scheduled(6, 700) is None          # too far off to be that window
    assert _scheduled(2, 215) is None          # the rest of the plan does not bear the schedule out


def test_sizes_printed_in_metres_give_the_heights_and_a_rooms_size_does_not():
    from pb_residential_opening_heights import heights_printed_beside

    def label(tag, high, wide, x, kind="AW"):
        return [(x, 20, x + 14, 26, tag), (x - 10, 28, x - 1, 34, high), (x + 1, 28, x + 4, 34, "x"), (x + 6, 28, x + 15, 34, wide), *([(x + 17, 28, x + 27, 34, kind)] if kind else [])]

    def window(k, tag, wide, x):
        return {"opening_id": k, "opening_category": "window", "label": tag, "geometric_width_mm": wide, "bounds_pdf_pts": [x - 25, 40, x + 25, 43]}

    openings = [window("a", "W1", 1822.0, 100), window("b", "W2", 1523.0, 300), window("c", "W3", 1225.0, 500), window("d", "W4", 2647.0, 700), window("e", "W5", 2425.0, 900)]
    words = [*label("W1", "1.5", "1.8", 100), *label("W2", "0.9", "1.5", 300), *label("W3", "1.8", "1.2", 500), *label("W4", "1.8", "3.0", 700), *label("W5", "0.5", "1.8", 900)]
    got = {k: v["height_mm"] for k, v in heights_printed_beside(openings, words, page_index=0).items()}
    assert got == {"a": 1500.0, "b": 900.0, "c": 1800.0, "d": 1800.0}          # W4 is drawn a little short of its size; W5 is another size altogether
    assert heights_printed_beside(openings, [w for w in words if w[4] != "AW"], page_index=0) == {}
