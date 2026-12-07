"""One registration-uniqueness gate for every cross-view producer: repeated geometry is ambiguous, wall-face aliases are not.

The earlier gate compared the best pose only with ``ranked[1]``, the best pose of another orientation or scale, so a target
sheet holding the same plan twice (two equally supported translations of one pose) passed as unique. Two drafting
placements: upright, and quarter-turned with an offset."""
from __future__ import annotations

import pytest

import pb_source_cross_view_floor_correspondence_shadow as cv
from pb_source_cross_view_floor_correspondence_shadow import (
    REGISTRATION_NOT_UNIQUE, EvidenceResolutionStatus, build_lines, null_support, rank_registrations,
    registration_uniqueness,
)
from test_source_cross_view_floor_correspondence_shadow import PLAN, TRUE_T, moved, sample_selector, support_sheet


def _turn(segments):
    """Second placement: quarter turn and offset, applied to both sheets alike (registration stays identity)."""
    return [{"x1": 3000.0 - s["y1"], "y1": s["x1"] + 50.0, "x2": 3000.0 - s["y2"], "y2": s["x2"] + 50.0} for s in segments]


def _sheets(style, *, repeat=False):
    support = support_sheet()
    target = PLAN + (moved(PLAN, 0.0, 1400.0) if repeat else [])            # the same plan printed a second time
    if style == "turned":
        support, target = _turn(support), _turn(target)
    return support, target


STYLES = [pytest.param("upright", id="upright"), pytest.param("turned", id="turned-offset")]


def _verdict(support, target):
    lines_s, lines_t = build_lines(support), build_lines(target)
    ranked = rank_registrations(lines_s, lines_t)
    return ranked, null_support(lines_s, lines_t, trials=60), registration_uniqueness(ranked, null_support(lines_s, lines_t, trials=60))


@pytest.mark.parametrize("style", STYLES)
def test_one_placement_registers_uniquely_and_a_wall_face_alias_is_not_a_competitor(style):
    ranked, _null, verdict = _verdict(*_sheets(style))
    top = ranked[0]
    assert verdict["is_unique"] and top["orientation"] == "identity" and top["scale"] == 1.0
    # the nearest distinct same-pose translation slides one wall face onto its twin; it is not counted
    nx, ny = top["next_distinct_translation"]
    assert max(abs(nx - top["dx"]), abs(ny - top["dy"])) <= cv.REGISTRATION_ALIAS_RADIUS_PT
    assert top["next_distinct_min_support_pt"] > top["min_support_pt"] / cv.REGISTRATION_RUNNER_UP_FACTOR


@pytest.mark.parametrize("style", STYLES)
def test_the_same_plan_printed_twice_is_not_a_unique_registration(style):
    ranked, null, verdict = _verdict(*_sheets(style, repeat=True))
    top = ranked[0]
    assert top["next_distant_min_support_pt"] == pytest.approx(top["min_support_pt"], rel=0.02)
    assert verdict["is_unique"] is False
    # the previous gate (null and other-pose runner-up only) accepted this sheet
    old_gate = (top["min_support_pt"] > 10.0 * max(null["max"], 1e-6)
                and (len(ranked) == 1 or top["min_support_pt"] >= 1.5 * ranked[1]["min_support_pt"]))
    assert old_gate is True


@pytest.mark.parametrize("style", STYLES)
def test_the_producer_abstains_on_repeated_geometry(style):
    support, target = _sheets(style, repeat=True)
    result = cv.SourceCrossViewFloorCorrespondenceProducer().evaluate_synthetic(
        selector=sample_selector(), support_segments=support, target_segments=target, measured_boxes=[], marks=[])
    assert result.status == EvidenceResolutionStatus.ABSTAINED
    assert REGISTRATION_NOT_UNIQUE in result.reason_codes


def test_the_gate_refuses_an_empty_ranking_and_non_finite_support():
    assert registration_uniqueness([], {"max": 0.0})["is_unique"] is False
    row = {"orientation": "identity", "scale": 1.0, "dx": 0.0, "dy": 0.0, "min_support_pt": float("nan"),
           "next_distant_min_support_pt": None}
    assert registration_uniqueness([row], {"max": 0.0})["is_unique"] is False


def test_the_gate_constants_are_pinned():
    assert cv.REGISTRATION_NULL_FACTOR == 10.0
    assert cv.REGISTRATION_RUNNER_UP_FACTOR == 1.5
    assert cv.REGISTRATION_ALIAS_RADIUS_PT == 36.0


def test_the_true_translation_is_the_fixture_translation():
    ranked, _null, _verdict_ = _verdict(*_sheets("upright"))
    assert (ranked[0]["dx"], ranked[0]["dy"]) == TRUE_T
