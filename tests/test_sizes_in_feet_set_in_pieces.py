"""Overseas sheets set a size's fraction stacked, and print the metric size in brackets under it."""
import fitz
import pytest

import pb_imperial_sheets as sheets


def _page(*pieces):
    """A sheet with each piece of lettering at its own place and height."""
    doc = fitz.open()
    page = doc.new_page(width=1224, height=792)
    for x, y, text, size in pieces:
        page.insert_text((x, y), text, fontsize=size)
    return page


def _texts(page):
    return [line["text"].strip() for line in sheets._lines(page)]


@pytest.mark.parametrize("digits, raised, below, answer", [
    ("71", 1, 2, (7, 1)), ("111", 1, 2, (11, 1)), ("111", 0, 2, (11, 1)), ("61", 0, 4, (6, 1)),
    ("1115", 2, 16, (11, 15)),
    ("72", 0, 2, None),                    # 2/2 is no fraction
    ("111", 0, 16, None),                  # 1 11/16 or 11 1/16: not guessed
])
def test_the_inches_and_the_top_of_the_fraction_are_told_apart(digits, raised, below, answer):
    assert sheets._fraction_split(digits, raised, below) == answer


def test_a_fraction_kept_in_three_pieces_is_one_size():
    def piece(text, x0, x1, size):
        return {"text": text, "bbox": (x0, 343.6, x1, 350.8), "dir": (1.0, 0.0), "size": size, "raised": 0}

    pieces = [piece("9'-11", 215.5, 226.8, 6.3), piece("1", 226.9, 228.3, 3.1), piece('2"', 226.7, 230.0, 6.3)]
    (size,) = sheets._with_stacked_fractions(pieces)
    assert size["text"] == '9\'-11 1/2"' and size["bbox"][2] == 230.0


def test_a_loose_inch_size_elsewhere_is_not_taken_for_a_fraction():
    page = _page((200, 200, "9'-11", 12), (600, 500, '2"', 12))
    assert _texts(page) == ["9'-11", '2"']


def test_the_metric_size_printed_under_a_size_in_feet_is_the_one_kept():
    lines = [{"text": '8\'-8"'}, {"text": "[2640]"}, {"text": "11'"}, {"text": "[9999]"}]
    kept = sheets._metric_printed_below(lines)
    assert kept == {id(lines[0]): "2640", id(lines[1]): ""}          # 11' is not 9999: both are left as they are
