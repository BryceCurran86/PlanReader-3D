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
