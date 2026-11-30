from dataclasses import replace

import pytest

from pb_source_garage_door_footprint_continuity import (
    GarageDoorFootprintBridge,
    _independent_garage_bridges,
)


def door(start, end, caps, bounds):
    return GarageDoorFootprintBridge(
        start_host_path_id=start, end_host_path_id=end,
        jamb_cap_path_ids=caps, bounds_pdf_pts=bounds,
        native_label_words=("panel", "lift", "door"),
        axis="h", page_index=0,
    )


def test_two_independently_labelled_adjacent_garages_survive():
    a = door(1, 2, (3, 4), (10, 0, 60, 4))
    b = door(2, 5, (6, 7), (70, 0, 120, 4))
    assert _independent_garage_bridges([
        (b, frozenset((3, 4, 5))), (a, frozenset((0, 1, 2))),
    ]) == (a, b)


@pytest.mark.parametrize("conflict", ["word", "cap", "overlap"])
def test_conflicting_candidates_both_abstain(conflict):
    a = door(1, 2, (3, 4), (10, 0, 60, 4))
    b = door(2, 5, (6, 7), (70, 0, 120, 4))
    words = frozenset((3, 4, 5))
    if conflict == "word":
        words = frozenset((2, 4, 5))
    elif conflict == "cap":
        b = replace(b, jamb_cap_path_ids=(4, 7))
    else:
        b = replace(b, bounds_pdf_pts=(50, 0, 120, 4))
    assert _independent_garage_bridges([
        (a, frozenset((0, 1, 2))), (b, words),
    ]) == ()


def test_duplicate_receipt_does_not_create_second_opening():
    a = door(1, 2, (3, 4), (10, 0, 60, 4))
    receipt = (a, frozenset((0, 1, 2)))
    assert _independent_garage_bridges([receipt, receipt]) == (a,)


def test_independent_third_opening_survives_local_conflict():
    a = door(1, 2, (3, 4), (10, 0, 60, 4))
    b = door(2, 5, (6, 7), (50, 0, 120, 4))
    c = door(8, 9, (10, 11), (150, 0, 200, 4))
    assert _independent_garage_bridges([
        (a, frozenset((0, 1, 2))),
        (b, frozenset((3, 4, 5))),
        (c, frozenset((6, 7, 8))),
    ]) == (c,)
