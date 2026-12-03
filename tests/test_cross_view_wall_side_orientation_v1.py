import pytest

from pb_source_cross_view_floor_correspondence_shadow import (
    D4,
    box_correspondence,
    build_lines,
)


def _segments():
    # Asymmetric spans distinguish opposing sides and reversed tangents.
    raw = [
        (0, 0, 0, 30), (0, 40, 0, 80),
        (-5, 0, -5, 30), (-5, 40, -5, 80),
        (120, 0, 120, 80), (125, 0, 125, 80),
        (0, 0, 90, 0), (105, 0, 120, 0),
        (0, -5, 90, -5), (105, -5, 120, -5),
        (0, 80, 120, 80), (0, 85, 120, 85),
    ]
    return raw


def _lines(raw, orientation, shift):
    a, b, c, d = D4[orientation]
    def point(x, y):
        return a*x+b*y+shift[0], c*x+d*y+shift[1]
    return build_lines([
        dict(zip(("x1", "y1", "x2", "y2"), (*point(x1,y1), *point(x2,y2))))
        for x1,y1,x2,y2 in raw
    ])


@pytest.mark.parametrize("orientation", tuple(D4))
def test_exact_side_coverage_survives_every_orientation(orientation):
    raw = _segments()
    shift = (311.0, 227.0)
    result = box_correspondence(
        (0, 0, 120, 80),
        lines_support=_lines(raw, "identity", (0, 0)),
        lines_target=_lines(raw, orientation, shift),
        orientation=orientation, translation=shift,
    )
    assert result["wall_bounded_on_both_sheets"]
    # Geometric parity is diagnostic for nonidentity registrations, not
    # authorization to publish a physically identical wall receipt.
    assert result["wall_evidence_identical_on_both_sheets"] is (orientation == "identity")
    assert result["side_kinds"] == {
        "x0": "with_openings", "x1": "full",
        "y0": "with_openings", "y1": "full",
    }
    key = "covered_interval_iou" if orientation == "identity" else "oriented_covered_interval_iou"
    assert all(side[key] == pytest.approx(1.0)
               for side in result["sides"].values())
    if orientation != "identity":
        assert all(side["covered_interval_iou"] is None for side in result["sides"].values())


@pytest.mark.parametrize("orientation", tuple(D4))
def test_missing_target_span_cannot_be_hidden_by_orientation(orientation):
    raw = _segments()
    shift = (311.0, 227.0)
    result = box_correspondence(
        (0, 0, 120, 80),
        lines_support=_lines(raw, "identity", (0, 0)),
        lines_target=_lines(raw[1:], orientation, shift),
        orientation=orientation, translation=shift,
    )
    assert not result["wall_evidence_identical_on_both_sheets"]
    key = "covered_interval_iou" if orientation == "identity" else "oriented_covered_interval_iou"
    assert result["sides"]["x0"][key] < 0.98
    if orientation != "identity":
        assert result["sides"]["x0"]["covered_interval_iou"] is None


@pytest.mark.parametrize("orientation", tuple(D4))
def test_missing_side_on_both_sheets_is_not_identical(orientation):
    raw = [segment for segment in _segments()
           if not (segment[0] == segment[2] and segment[0] in (0, -5))]
    shift = (311.0, 227.0)
    result = box_correspondence(
        (0, 0, 120, 80),
        lines_support=_lines(raw, "identity", (0, 0)),
        lines_target=_lines(raw, orientation, shift),
        orientation=orientation, translation=shift,
    )
    key = "covered_interval_iou" if orientation == "identity" else "oriented_covered_interval_iou"
    assert result["sides"]["x0"][key] is None
    assert result["sides"]["x0"]["covered_interval_iou"] is None
    assert not result["wall_bounded_on_both_sheets"]
    assert not result["wall_evidence_identical_on_both_sheets"]


def test_matching_single_line_rectangle_is_not_matching_wall_evidence():
    raw = [(0, 0, 120, 0), (120, 0, 120, 80),
           (120, 80, 0, 80), (0, 80, 0, 0)]
    lines = _lines(raw, "identity", (0, 0))
    result = box_correspondence(
        (0, 0, 120, 80), lines_support=lines, lines_target=lines,
        orientation="identity", translation=(0, 0),
    )
    assert all(side["covered_interval_iou"] == pytest.approx(1.0)
               for side in result["sides"].values())
    assert not result["wall_bounded_on_both_sheets"]
    assert not result["wall_evidence_identical_on_both_sheets"]


@pytest.mark.parametrize("orientation", tuple(D4))
def test_staggered_parallel_ink_is_not_a_second_wall_face(orientation):
    raw = _segments()
    # First face covers only the first half; the nearby parallel ink
    # covers only the second. Both separately meet the 50% threshold.
    raw = [s for s in raw if not (s[0] == s[2] and s[0] in (0, -5))]
    raw.extend([(0, 0, 0, 40), (-5, 40, -5, 80)])
    shift = (311.0, 227.0)
    result = box_correspondence(
        (0, 0, 120, 80),
        lines_support=_lines(raw, "identity", (0, 0)),
        lines_target=_lines(raw, orientation, shift),
        orientation=orientation, translation=shift,
    )
    assert result["sides"]["x0"]["support_sheet"]["face_coverage"] == 0.5
    assert not result["sides"]["x0"]["support_sheet"]["second_face"]
    assert result["side_kinds"]["x0"] == "not_wall"
    assert not result["wall_evidence_identical_on_both_sheets"]
