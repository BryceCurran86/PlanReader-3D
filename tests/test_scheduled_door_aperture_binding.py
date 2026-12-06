"""A scheduled door code binds to ONE proven aperture only by printed-width agreement at a sheet consensus.

Synthetic only. Two drafting styles: (A) apertures drawn between frame lines, horizontal, small tags beside the
doorway; (B) structural openings, vertical, large tags inside the room. Each is checked moved, scaled and turned.
"""
from __future__ import annotations

from dataclasses import replace

import pytest

from pb_source_door_schedule_authority import SourceDoorScheduleResult, SourceDoorScheduleRow, SourceDoorScheduleWord
from pb_source_plan_door_correspondence_authority import SourcePlanDoorCodePair, SourcePlanDoorCorrespondence
from pb_source_scheduled_door_aperture_binding import (
    APERTURE_CLAIMED_BY_ANOTHER_TAG,
    CODE_CORRESPONDENCE_UNPROVEN,
    NO_APERTURE_AT_SCHEDULED_WIDTH,
    NO_SCHEDULED_WIDTH,
    NO_SHEET_SCALE_CONSENSUS,
    SCHEDULED_DOOR_APERTURE_BOUND,
    SEVERAL_APERTURES_AT_SCHEDULED_WIDTH,
    ApertureEvidence,
    bind_scheduled_doors_to_apertures,
)

STYLES = {
    # pt per mm of the drawn aperture, tag text height, tag offset from the aperture, vertical apertures
    "frame_lines": dict(ratio=0.0548, tag_h=4.0, offset=0.0, vertical=False),
    "structural_vertical": dict(ratio=0.142, tag_h=9.0, offset=-14.0, vertical=True),
}
DOORS = (("D01", "920"), ("D02", "920"), ("D03", "820"), ("D04", "920"), ("D05", "600"))


def _sheet(style, **kw):
    return bind_scheduled_doors_to_apertures(**_inputs(style, **kw))


def _inputs(style, *, doors=DOORS, extra=(), scale=1.0, dx=0.0, turned=False, proven=True, lengths=None):
    s = STYLES[style]
    words, rows, pairs, apertures = [], [], [], []

    def place(x, y):
        x, y = x * scale + dx, y * scale
        return (-y, x) if turned else (x, y)

    for i, (code, width) in enumerate(doors):
        x0, y0 = 200.0 * i, 0.0
        length = (lengths or {}).get(code, s["ratio"] * float(width) if width else 50.0)
        end = (x0, y0 + length) if s["vertical"] else (x0 + length, y0)
        mid = ((x0 + end[0]) / 2.0, (y0 + end[1]) / 2.0)
        tag = (mid[0] + (s["offset"] if s["vertical"] else 0.0), mid[1] + (0.0 if s["vertical"] else s["offset"]))
        cx, cy = place(*tag)
        h = s["tag_h"] * scale
        words.append(SourceDoorScheduleWord(f"w-{code}", "7", "page:7", i, 0, 0, code, True,
                                            (cx - h, cy - h / 2.0, cx + h, cy + h / 2.0)))
        apertures.append(ApertureEvidence(f"op-{code}", place(x0, y0), place(*end)))
        rows.append(SourceDoorScheduleRow(code, "28", i, (f"s-{code}",), width or None, "2040", "swing", (), True,
                                          "ok", "none"))
        pairs.append(SourcePlanDoorCodePair(code, "7", "28", (f"w-{code}",), (f"s-{code}",), ((i, 0, 0),), "ok",
                                            proven, "none" if proven else "original_plan_text_integrity_unverified"))
    for record_id, start, end in extra:
        apertures.append(ApertureEvidence(record_id, place(*start), place(*end)))
    schedule = SourceDoorScheduleResult("sha", "rev", "snap", "28", tuple(rows), tuple(c for c, _ in doors), True, True)
    corr = SourcePlanDoorCorrespondence("sha", "rev", "snap", "7", "28", True, True, tuple(pairs), (), len(pairs))
    return dict(plan_words=tuple(words), schedule=schedule, correspondence=corr, apertures=tuple(apertures),
                plan_page_id="7")


def _bound(result):
    return {b.code: b.record_id for b in result.bindings if b.aperture_width_agrees}


@pytest.mark.parametrize("style", sorted(STYLES))
@pytest.mark.parametrize("kw", [{}, dict(scale=0.25), dict(scale=4.0), dict(dx=731.5), dict(turned=True)],
                         ids=["plain", "small", "large", "moved", "turned"])
def test_each_scheduled_door_binds_its_own_aperture_in_both_styles(style, kw):
    result = _sheet(style, **kw)
    assert _bound(result) == {c: f"op-{c}" for c, _ in DOORS}
    assert all(b.reason == SCHEDULED_DOOR_APERTURE_BOUND and b.physical_door_symbol_bound for b in result.bindings)
    assert result.consensus_pt_per_mm == pytest.approx(STYLES[style]["ratio"] * kw.get("scale", 1.0), rel=1e-6)


@pytest.mark.parametrize("style", sorted(STYLES))
def test_a_wrong_width_aperture_at_the_tag_is_never_bound(style):
    result = _sheet(style, lengths={"D04": STYLES[style]["ratio"] * 1400.0})  # drawn 1400 for a scheduled 920
    assert "D04" not in _bound(result)
    assert {b.code: b.reason for b in result.bindings}["D04"] == NO_APERTURE_AT_SCHEDULED_WIDTH
    assert set(_bound(result)) == {"D01", "D02", "D03", "D05"}


@pytest.mark.parametrize("style", sorted(STYLES))
def test_two_equal_apertures_equally_near_the_tag_are_ambiguous(style):
    s = STYLES[style]
    length = s["ratio"] * 920.0
    # a twin aperture mirrored about the tag of D01, exactly as near
    twin = ((0.0 + 2 * s["offset"], 0.0), (2 * s["offset"], length)) if s["vertical"] else \
        ((0.0, 2 * s["offset"]), (length, 2 * s["offset"]))
    result = _sheet(style, extra=[("op-twin", *twin)])
    assert {b.code: b.reason for b in result.bindings}["D01"] == SEVERAL_APERTURES_AT_SCHEDULED_WIDTH
    assert "D01" not in _bound(result)


def test_two_tags_on_one_aperture_are_both_refused():
    doors = DOORS + (("D06", "920"),)
    inputs = _inputs("frame_lines", doors=doors)
    d01 = next(w for w in inputs["plan_words"] if w.literal == "D01").bbox_pdf_pts
    # D06's tag is printed on D01's doorway, and D06 has no doorway of its own
    inputs["plan_words"] = tuple(replace(w, bbox_pdf_pts=d01) if w.literal == "D06" else w
                                 for w in inputs["plan_words"])
    inputs["apertures"] = tuple(a for a in inputs["apertures"] if a.record_id != "op-D06")
    reasons = {b.code: b.reason for b in bind_scheduled_doors_to_apertures(**inputs).bindings}
    assert reasons["D01"] == reasons["D06"] == APERTURE_CLAIMED_BY_ANOTHER_TAG
    assert {reasons[c] for c in ("D02", "D03", "D04", "D05")} == {SCHEDULED_DOOR_APERTURE_BOUND}


def test_fewer_than_three_agreeing_codes_give_no_consensus_and_no_binding():
    result = _sheet("frame_lines", doors=DOORS[:2])
    assert result.consensus_pt_per_mm is None
    assert not _bound(result)
    assert {b.reason for b in result.bindings} == {NO_SHEET_SCALE_CONSENSUS}


def test_two_equally_supported_scales_are_refused():
    s = STYLES["frame_lines"]["ratio"]
    lengths = {"D01": s * 920, "D02": s * 920, "D03": s * 820, "D04": 2 * s * 920, "D05": 2 * s * 600}
    doors = DOORS + (("D06", "920"),)
    lengths["D06"] = 2 * s * 920
    result = _sheet("frame_lines", doors=doors, lengths=lengths)
    assert result.consensus_pt_per_mm is None and not _bound(result)


def test_a_long_aperture_does_not_widen_a_tags_reach():
    """A wall-length aperture 600 mm away must not let a tag vote for a rival scale."""
    s = STYLES["frame_lines"]["ratio"]
    long_runs = [(f"long-{i}", (200.0 * i - 40.0, 33.0), (200.0 * i - 40.0 + s * 3000.0, 33.0)) for i in range(5)]
    result = _sheet("frame_lines", extra=long_runs)
    assert result.consensus_pt_per_mm == pytest.approx(s)
    assert set(_bound(result)) == {c for c, _ in DOORS}


def test_unproven_code_correspondence_is_carried_never_bypassed():
    result = _sheet("frame_lines", proven=False)
    assert set(_bound(result)) == {c for c, _ in DOORS}  # the geometry agrees ...
    for binding in result.bindings:  # ... but nothing is physically bound until GPT2's gate passes
        assert binding.physical_door_symbol_bound is False
        assert binding.reason == CODE_CORRESPONDENCE_UNPROVEN
        assert binding.correspondence_gate == "original_plan_text_integrity_unverified"


def test_a_row_without_a_width_is_never_bound_and_no_host_or_quantity_is_ever_set():
    result = _sheet("frame_lines", doors=DOORS + (("D09", ""),))
    by_code = {b.code: b for b in result.bindings}
    assert by_code["D09"].reason == NO_SCHEDULED_WIDTH and not by_code["D09"].aperture_width_agrees
    assert all(b.host_wall_id is None and b.new_customer_quantity_authority is False for b in result.bindings)
