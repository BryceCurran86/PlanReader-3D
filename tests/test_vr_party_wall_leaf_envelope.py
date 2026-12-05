"""VR party-wall envelope from the divider's own filled source leaves.

Synthetic drawings only. The envelope is taken face to face across separate
dark filled leaves listed by the divider; anything ambiguous returns ``None``
so the caller keeps the producer bounds and the provisional default. No job
coordinates, names or expected values.
"""
from __future__ import annotations

import pytest

from pb_vr_source_plan_scene_builder import _party_wall_leaf_envelope_pt

M_PER_PT = 0.035  # about 1:100 at 72 pt/in
DARK = (0.0, 0.0, 0.0)


def _fill(x0, y0, x1, y1, fill=DARK):
    return {"type": "f", "fill": fill, "rect": (x0, y0, x1, y1)}


def _div(orientation, pids):
    return {"orientation": orientation, "wall_native_path_ids": list(pids)}


def test_vertical_two_leaf_divider_spans_face_to_face():
    drawings = [_fill(100, 50, 102, 300), _fill(104, 50, 106, 300)]
    assert _party_wall_leaf_envelope_pt(_div("vertical", [0, 1]), drawings, M_PER_PT) == (100, 50, 106, 300)


def test_horizontal_divider_with_a_leaf_drawn_in_pieces():
    # Different drafting style: horizontal divider, one leaf split at junctions.
    drawings = [
        _fill(40, 200, 400, 202),
        _fill(40, 205, 150, 207),
        _fill(152, 205, 280, 207),
        _fill(282, 205, 400, 207),
    ]
    env = _party_wall_leaf_envelope_pt(_div("horizontal", [0, 1, 2, 3]), drawings, M_PER_PT)
    assert env == (40, 200, 400, 207)


def test_single_leaf_divider_keeps_producer_bounds():
    drawings = [_fill(100, 50, 102, 300)]
    assert _party_wall_leaf_envelope_pt(_div("vertical", [0]), drawings, M_PER_PT) is None


@pytest.mark.parametrize(
    "drawings,pids",
    [
        # A listed path is missing.
        ([_fill(100, 50, 102, 300)], [0, 5]),
        # A listed path is not a dark fill.
        ([_fill(100, 50, 102, 300), _fill(104, 50, 106, 300, fill=(0.8, 0.8, 0.8))], [0, 1]),
        # A listed path is an unfilled stroke.
        ([_fill(100, 50, 102, 300), {"type": "s", "fill": None, "rect": (104, 50, 106, 300)}], [0, 1]),
        # A strip runs across the divider, not along it.
        ([_fill(100, 50, 102, 300), _fill(100, 140, 160, 142)], [0, 1]),
        # Leaves that do not overlap along the divider.
        ([_fill(100, 50, 102, 150), _fill(104, 200, 106, 300)], [0, 1]),
        # Union wider than any wall (two unrelated walls).
        ([_fill(100, 50, 102, 300), _fill(118, 50, 120, 300)], [0, 1]),
        # Overlapping strips only (one leaf drawn twice) are a single leaf.
        ([_fill(100, 50, 102, 300), _fill(101, 50, 103, 300)], [0, 1]),
    ],
)
def test_ambiguous_or_missing_leaf_evidence_abstains(drawings, pids):
    assert _party_wall_leaf_envelope_pt(_div("vertical", pids), drawings, M_PER_PT) is None


def test_union_narrower_than_any_wall_abstains():
    drawings = [_fill(100, 50, 100.4, 300), _fill(100.6, 50, 101.0, 300)]
    assert _party_wall_leaf_envelope_pt(_div("vertical", [0, 1]), drawings, M_PER_PT) is None
