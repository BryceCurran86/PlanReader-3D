from dataclasses import replace

import pytest

from pb_source_garage_door_footprint_continuity import (
    GarageDoorFootprintBridge,
    _independent_garage_bridges,
    detect_exterior_garage_door_footprint_bridges,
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


@pytest.mark.parametrize("axis", ["h", "v"])
@pytest.mark.parametrize(
    ("offset", "found"),
    [(0, True), (0.125, True), (0.5, False), (4.5, False)],
    ids=["aligned", "within-tolerance", "partial", "disjoint"],
)
def test_native_cap_covers_the_transverse_bridge(axis, offset, found):
    def orient(rect):
        x0, y0, x1, y1 = rect
        return rect if axis == "h" else (y0, x0, y1, x1)

    drawings = [
        {"rect": orient(rect), "layer": "Exterior wall", "fill": (tone,) * 3}
        for rect, tone in (
            ((0, 0, 30, 4), 0.1),
            ((90, 0, 120, 4), 0.1),
            ((29.7, offset, 30.3, 4 + offset), 0.5),
            ((89.7, 0, 90.3, 4), 0.5),
        )
    ]
    words = [
        {"text": token, "bbox_pdf_pts": orient((x, 1, x + 4, 3))}
        for x, token in zip((44, 54, 64), ("panel", "lift", "door"))
    ]
    bridges = detect_exterior_garage_door_footprint_bridges(drawings, words)
    if found:
        bridge, = bridges
        assert bridge.bounds_pdf_pts == orient((30, 0, 90, 4))
        assert bridge.jamb_cap_path_ids == (2, 3)
        assert bridge.axis == axis
        assert not bridge.physical_wall_authenticated
        assert not bridge.measurement_authorized
    else:
        assert bridges == ()
