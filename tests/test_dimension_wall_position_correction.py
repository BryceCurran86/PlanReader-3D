from dataclasses import replace

from pb_dimension_wall_position_correction import (
    WallPosition, FiguredSpan, solve_wall_positions,
)


def wall(name, pos, axis="x", anchor=""):
    return WallPosition(name, axis, pos, pos + 90, "physical-" + name, anchor)


def span(name, a, b, value):
    return FiguredSpan(name, a, "upper", b, "lower", value,
                       name + "-first", name + "-second")


def test_anchored_chain_preserves_thickness_and_shared_translation():
    walls = [wall("a", 0, anchor="fixed-a"), wall("b", 1000), wall("c", 2000)]
    spans = [span("ab", "a", "b", 920), span("bc", "b", "c", 900)]
    result = solve_wall_positions(walls, spans, max_shift_mm=30)
    assert result.translations_mm == {"a": 0, "b": 10, "c": 0}
    assert result.corrected_positions_mm["b"] == (1010, 1100)
    assert not result.rejected
    assert solve_wall_positions(reversed(walls), reversed(spans), max_shift_mm=30) == result


def test_conflicting_cycle_rejects_entire_component():
    walls = [wall("a", 0, anchor="fixed-a"), wall("b", 1000), wall("c", 2000)]
    spans = [span("ab", "a", "b", 920), span("bc", "b", "c", 900),
             span("ac", "a", "c", 1920)]
    result = solve_wall_positions(walls, spans, max_shift_mm=30)
    assert not result.translations_mm
    assert set(result.rejected.values()) == {"conflicting_dimension_cycle"}


def test_unanchored_excessive_and_fixed_conflict():
    a, b = wall("a", 0), wall("b", 1000)
    s = span("ab", "a", "b", 920)
    assert not solve_wall_positions([a, b], [s], max_shift_mm=30).translations_mm
    a = replace(a, anchor_receipt="fixed-a")
    assert not solve_wall_positions([a, b], [s], max_shift_mm=5).translations_mm
    b = replace(b, anchor_receipt="fixed-b")
    assert not solve_wall_positions([a, b], [s], max_shift_mm=30).translations_mm


def test_missing_endpoint_blocks_connected_component_but_not_independent_axis():
    walls = [wall("a", 0, anchor="fixed-a"), wall("b", 1000), wall("c", 2000),
             wall("d", 0, "y", "fixed-d"), wall("e", 1000, "y")]
    spans = [span("ab", "a", "b", 920),
             replace(span("bc", "b", "c", 910), second_endpoint_receipt=""),
             span("de", "d", "e", 915)]
    result = solve_wall_positions(walls, spans, max_shift_mm=30)
    assert result.translations_mm == {"d": 0, "e": 5}
    assert result.rejected["a"] == "invalid_dimension_component"
    assert result.rejected["bc"] == "invalid_dimension_binding"
