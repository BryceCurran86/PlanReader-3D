"""Unit tests for universal cross-sheet floor finish registrar and RCP _rect."""
from __future__ import annotations

import fitz

from pb_source_floor_finish_correspondence_registrar import (
    _cursor_or_legacy_plan_sheet_marks,
    _display_words,
    _extract_doorway_jamb_gaps,
    _find_door_schedule_row,
    _interval_gaps,
)
from pb_source_rcp_ceiling_correspondence_registrar import _rect


def test_registrar_plan_sheet_marks_come_from_cursor_generic_extractor():
    doc = fitz.open()
    page = doc.new_page(width=200, height=80)
    page.insert_text((20.0, 24.0), "FT3", fontsize=12)
    page.insert_text((80.0, 24.0), "FT3", fontsize=12)
    marks = _cursor_or_legacy_plan_sheet_marks(page)
    doc.close()
    codes = [row["code"] for row in marks]
    assert codes.count("FT3") == 2
    assert all(row.get("registered_region") is False for row in marks)


def test_rect_accepts_collinear_wall_split_rectangle_and_rejects_l_shape():
    # 8-vertex rectangle with collinear mid-edge vertices (e.g. wall split at doorway)
    poly_8 = (
        (100.0, 200.0),
        (150.0, 200.0),
        (200.0, 200.0),
        (200.0, 260.0),
        (200.0, 320.0),
        (140.0, 320.0),
        (100.0, 320.0),
        (100.0, 250.0),
    )
    assert _rect(poly_8) == (100.0, 200.0, 200.0, 320.0)

    # Non-rectangular L-shape must fail closed
    l_shape = (
        (0.0, 0.0),
        (100.0, 0.0),
        (100.0, 50.0),
        (50.0, 50.0),
        (50.0, 100.0),
        (0.0, 100.0),
    )
    assert _rect(l_shape) is None


def test_interval_gaps_and_doorway_jamb_gap_extraction():
    covered = ((578.48, 589.76), (646.4, 811.04))
    gaps = _interval_gaps(578.48, 811.04, covered)
    assert gaps == [(589.76, 646.4)]

    side_info = {
        "wall_side": "with_openings",
        "support_sheet": {"covered_intervals": ((578.48, 811.04),)},
        "target_sheet": {"covered_intervals": ((578.48, 589.76), (646.4, 811.04))},
    }
    res = _extract_doorway_jamb_gaps(
        (483.12, 578.48, 678.48, 811.04),
        side_info,
        "x1",
        (-78.0, 0.0),
    )
    assert res == ((589.76, 646.4), (589.76, 646.4))

    # Multiple gaps on one wall side must fail closed
    multi_side = {
        "wall_side": "with_openings",
        "support_sheet": {"covered_intervals": ((0.0, 200.0),)},
        "target_sheet": {"covered_intervals": ((0.0, 20.0), (60.0, 100.0), (150.0, 200.0))},
    }
    assert _extract_doorway_jamb_gaps((0.0, 0.0, 100.0, 200.0), multi_side, "x1", (0.0, 0.0)) is None


def test_find_door_schedule_row_parses_rotated_pdf_and_fails_closed_on_room_mismatch():
    doc = fitz.open()
    page = doc.new_page(width=400, height=600)
    page.insert_text((60, 560), "DOOR SCHEDULE", fontsize=12, rotate=90)
    page.insert_text((100, 560), "D12   PANTRY   SINGLE SWING   920   2040   40", fontsize=10, rotate=90)
    page.set_rotation(90)
    pdf_bytes = doc.tobytes()
    doc.close()

    with fitz.open(stream=pdf_bytes, filetype="pdf") as reloaded:
        words = _display_words(reloaded[0])

    matched = _find_door_schedule_row(
        [("1", words)],
        door_callout="D12",
        room_label="PANTRY",
    )
    assert matched is not None
    assert matched["door_callout"] == "D12"
    assert matched["door_width_mm"] == 920.0
    assert matched["door_height_mm"] == 2040.0
    assert matched["schedule_page_id"] == "1"

    # Wrong room name must fail closed
    assert (
        _find_door_schedule_row(
            [("1", words)],
            door_callout="D12",
            room_label="STORAGE",
        )
        is None
    )
