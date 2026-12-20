"""Unexecuted regression cases for measured doorway-flank correspondence."""
import pb_source_floor_finish_correspondence_registrar as registrar


def _evaluate(monkeypatch, *, target_intervals, support_intervals=((0, 100),)):
    monkeypatch.setattr(registrar, "_find_door_schedule_row", lambda *args, **kwargs: {
        "door_callout": "D1", "schedule_page_id": "3", "door_width_mm": 900,
        "door_height_mm": 2100, "scheduled_room_name": "AMENITY",
    })
    return registrar._authenticate_doorway_transition(
        target_words=((45, -1, 55, 1, "D1"),), schedule_pages=(),
        box_sup=(0, 0, 100, 50), box_tgt=(0, 0, 100, 50),
        target_page_id="2", room_label="AMENITY", side_ious={"y0": .54},
        measured_sides={"y0": {
            "wall_side": "with_openings",
            "support_sheet": {"covered_intervals": support_intervals},
            "target_sheet": {"covered_intervals": target_intervals},
        }}, translation=(0, 0),
    )


def test_low_raw_overlap_requires_actual_doorway_and_shared_flanks(monkeypatch):
    result = _evaluate(monkeypatch, target_intervals=((0, 27), (73, 100)))
    assert result is not None
    doorway, coverage = result
    assert doorway.threshold_deduction_m2 == 0
    assert doorway.jamb_gap_target_pdf_pts == (27, 73)
    assert coverage == 1.0


def test_low_overlap_without_actual_plan_jambs_abstains(monkeypatch):
    assert _evaluate(monkeypatch, target_intervals=((0, 100),)) is None


def test_low_overlap_with_missing_support_flank_abstains(monkeypatch):
    assert _evaluate(monkeypatch, target_intervals=((0, 27), (73, 100)),
                     support_intervals=((0, 18), (73, 100))) is None
