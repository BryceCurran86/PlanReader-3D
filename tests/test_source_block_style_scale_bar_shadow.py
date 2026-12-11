"""Synthetic tests for the shadow-only block-style scale-bar detector.

No private source PDF is used or required: every fixture here is
hand-constructed geometry, per AGENTS.md's required test matrix for a new
geometric hypothesis (synthetic positive, look-alike negative, ambiguity /
conflict, metamorphic, input-order invariance, no-mutation, determinism).
This module is shadow-only and is never called by any live production path,
so there is no "live predictions unchanged" case to prove here; that is
proven instead by the absence of any import of this module from
`pb_physical_scale_authority.py`'s `publish_scope` (see
`test_not_wired_into_live_scale_authority` below).
"""
from __future__ import annotations

import copy

from pb_migration_contracts import EvidenceResolutionStatus
from pb_source_block_style_scale_bar_shadow import (
    BLOCK_BAR_CONFLICT,
    BLOCK_BAR_CORROBORATED,
    BLOCK_BAR_NO_RUNS,
    BlockStyleBarBlock,
    BlockStyleBarLabel,
    detect_block_style_scale_bar_candidates,
)

POINTS_PER_METRE_AT_1_100 = 28.4  # matches the measured 3Laurel p3 bar spacing


def _ten_block_bar(*, x0: float = 100.0, y0: float = 700.0, block_h: float = 4.0,
                    block_w: float = POINTS_PER_METRE_AT_1_100, n: int = 10,
                    label_unit: str = "m"):
    blocks = []
    labels = []
    for i in range(n):
        bx0 = x0 + i * block_w
        bx1 = bx0 + block_w
        blocks.append(BlockStyleBarBlock(
            observation_id=f"blk{i}", bbox=(bx0, y0, bx1, y0 + block_h), filled=(i % 2 == 0),
        ))
    for i in range(n + 1):
        boundary_x = x0 + i * block_w
        text = "0" if i == 0 else (f"{i}{label_unit}" if i == n else str(i))
        labels.append(BlockStyleBarLabel(
            observation_id=f"lbl{i}", text=text,
            bbox=(boundary_x - 1.5, y0 + block_h + 0.5, boundary_x + 1.5, y0 + block_h + 6.0),
        ))
    return blocks, labels


def test_synthetic_positive_ten_block_bar_is_corroborated():
    blocks, labels = _ten_block_bar()
    result = detect_block_style_scale_bar_candidates(blocks, labels)
    assert result.status is EvidenceResolutionStatus.CORROBORATED
    assert result.reason_codes == (BLOCK_BAR_CORROBORATED,)
    assert len(result.candidates) == 1
    candidate = result.candidates[0]
    assert candidate.axis == "horizontal"
    assert candidate.boundary_count == 11
    assert abs(candidate.physical_span_mm - 10000.0) < 1e-6
    assert abs(candidate.points_per_mm - (POINTS_PER_METRE_AT_1_100 / 1000.0)) < 1e-9
    assert len(candidate.block_observation_ids) == 10
    assert len(candidate.label_observation_ids) == 11


def test_synthetic_positive_vertical_bar_is_corroborated():
    blocks, labels = _ten_block_bar()
    rotated_blocks = [
        BlockStyleBarBlock(b.observation_id, (b.bbox[1], b.bbox[0], b.bbox[3], b.bbox[2]), b.filled)
        for b in blocks
    ]
    rotated_labels = [
        BlockStyleBarLabel(l.observation_id, l.text, (l.bbox[1], l.bbox[0], l.bbox[3], l.bbox[2]))
        for l in labels
    ]
    result = detect_block_style_scale_bar_candidates(rotated_blocks, rotated_labels)
    assert result.status is EvidenceResolutionStatus.CORROBORATED
    assert result.candidates[0].axis == "vertical"


def test_look_alike_negative_hatch_pattern_no_labels():
    # Same alternating-block geometry (could be a hatch fill or legend
    # swatch row) but with no boundary numerals at all: must not be
    # promoted into a candidate.
    blocks, _ = _ten_block_bar()
    result = detect_block_style_scale_bar_candidates(blocks, labels=())
    assert result.status is EvidenceResolutionStatus.ABSTAINED
    assert result.reason_codes == (BLOCK_BAR_NO_RUNS,)
    assert result.candidates == ()
    assert len(result.rejections) >= 1
    assert all(r.reason == "run_fewer_than_three_corroborating_boundary_labels" for r in result.rejections)


def test_look_alike_negative_non_alternating_fill_is_rejected():
    blocks, labels = _ten_block_bar()
    all_filled = [BlockStyleBarBlock(b.observation_id, b.bbox, True) for b in blocks]
    result = detect_block_style_scale_bar_candidates(all_filled, labels)
    assert result.status is EvidenceResolutionStatus.ABSTAINED
    assert result.candidates == ()
    assert any(r.reason == "run_blocks_not_alternating_fill" for r in result.rejections)


def test_look_alike_negative_mismatched_numerals_conflict_not_silently_dropped():
    blocks, labels = _ten_block_bar()
    # Corrupt one interior label so the implied spacing is no longer uniform,
    # while keeping the sequence monotonically increasing (isolates the
    # spacing-agreement check from the separate non-increasing-label check).
    bad_labels = list(labels)
    bad_labels[5] = BlockStyleBarLabel(bad_labels[5].observation_id, "4.5", bad_labels[5].bbox)
    result = detect_block_style_scale_bar_candidates(blocks, bad_labels)
    assert result.status is EvidenceResolutionStatus.ABSTAINED
    assert result.candidates == ()
    assert any(r.reason == "run_internal_label_spacing_disagrees" for r in result.rejections)


def test_ambiguity_two_boundary_label_candidates_rejected_not_nearest():
    blocks, labels = _ten_block_bar()
    extra = list(labels)
    # A second plausible label sitting at the same boundary as lbl3: the
    # function must not silently pick the nearest/first: this boundary's
    # whole run is rejected.
    near_dup = labels[3]
    extra.append(BlockStyleBarLabel("lbl3_dup", near_dup.text, near_dup.bbox))
    result = detect_block_style_scale_bar_candidates(blocks, extra)
    assert result.status is EvidenceResolutionStatus.ABSTAINED
    assert any(r.reason == "run_boundary_has_more_than_one_label_candidate" for r in result.rejections)


def test_conflict_two_internally_consistent_runs_disagree():
    blocks_a, labels_a = _ten_block_bar(x0=0.0, y0=0.0)
    blocks_b, labels_b = _ten_block_bar(x0=0.0, y0=200.0, block_w=POINTS_PER_METRE_AT_1_100 * 2)
    blocks_b = [BlockStyleBarBlock(f"b_{b.observation_id}", b.bbox, b.filled) for b in blocks_b]
    labels_b = [BlockStyleBarLabel(f"b_{l.observation_id}", l.text, l.bbox) for l in labels_b]
    result = detect_block_style_scale_bar_candidates(blocks_a + blocks_b, labels_a + labels_b)
    assert result.status is EvidenceResolutionStatus.CONFLICT
    assert result.reason_codes == (BLOCK_BAR_CONFLICT,)
    assert len(result.candidates) == 2


def test_metamorphic_translation_invariance():
    blocks, labels = _ten_block_bar()
    shifted_blocks = [
        BlockStyleBarBlock(b.observation_id, tuple(v + 500.0 for v in b.bbox), b.filled)
        for b in blocks
    ]
    shifted_labels = [
        BlockStyleBarLabel(l.observation_id, l.text, tuple(v + 500.0 for v in l.bbox))
        for l in labels
    ]
    baseline = detect_block_style_scale_bar_candidates(blocks, labels)
    shifted = detect_block_style_scale_bar_candidates(shifted_blocks, shifted_labels)
    assert shifted.status is baseline.status is EvidenceResolutionStatus.CORROBORATED
    assert shifted.candidates[0].points_per_mm == baseline.candidates[0].points_per_mm
    assert shifted.candidates[0].physical_span_mm == baseline.candidates[0].physical_span_mm


def test_metamorphic_uniform_geometry_scale_changes_points_per_mm_proportionally():
    blocks, labels = _ten_block_bar()
    factor = 2.0
    doubled_blocks = [
        BlockStyleBarBlock(b.observation_id, tuple(v * factor for v in b.bbox), b.filled)
        for b in blocks
    ]
    doubled_labels = [
        BlockStyleBarLabel(l.observation_id, l.text, tuple(v * factor for v in l.bbox))
        for l in labels
    ]
    baseline = detect_block_style_scale_bar_candidates(blocks, labels)
    doubled = detect_block_style_scale_bar_candidates(doubled_blocks, doubled_labels)
    assert doubled.status is EvidenceResolutionStatus.CORROBORATED
    assert abs(doubled.candidates[0].points_per_mm - baseline.candidates[0].points_per_mm * factor) < 1e-9
    # The physical (real-world) span is a property of the drawing's labels,
    # not its page geometry, so it must be unchanged by a pure page-scale
    # stretch.
    assert doubled.candidates[0].physical_span_mm == baseline.candidates[0].physical_span_mm


def test_input_order_invariance():
    blocks, labels = _ten_block_bar()
    import random
    shuffled_blocks = list(blocks)
    shuffled_labels = list(labels)
    random.Random(42).shuffle(shuffled_blocks)
    random.Random(7).shuffle(shuffled_labels)
    baseline = detect_block_style_scale_bar_candidates(blocks, labels)
    shuffled = detect_block_style_scale_bar_candidates(shuffled_blocks, shuffled_labels)
    assert shuffled.status is baseline.status
    assert shuffled.candidates[0].points_per_mm == baseline.candidates[0].points_per_mm
    assert shuffled.candidates[0].block_observation_ids == baseline.candidates[0].block_observation_ids
    assert shuffled.candidates[0].label_observation_ids == baseline.candidates[0].label_observation_ids


def test_no_mutation_of_inputs():
    blocks, labels = _ten_block_bar()
    blocks_copy = copy.deepcopy(blocks)
    labels_copy = copy.deepcopy(labels)
    detect_block_style_scale_bar_candidates(blocks, labels)
    assert blocks == blocks_copy
    assert labels == labels_copy


def test_deterministic_replay():
    blocks, labels = _ten_block_bar()
    first = detect_block_style_scale_bar_candidates(blocks, labels)
    second = detect_block_style_scale_bar_candidates(blocks, labels)
    assert first == second


def test_unrelated_content_invariance_extra_geometry_does_not_change_result():
    blocks, labels = _ten_block_bar()
    unrelated_block = BlockStyleBarBlock("furniture1", (9000.0, 9000.0, 9050.0, 9020.0), True)
    unrelated_label = BlockStyleBarLabel("roomlabel1", "BED2", (9000.0, 9030.0, 9060.0, 9045.0))
    baseline = detect_block_style_scale_bar_candidates(blocks, labels)
    with_noise = detect_block_style_scale_bar_candidates(
        list(blocks) + [unrelated_block], list(labels) + [unrelated_label]
    )
    assert with_noise.status is baseline.status is EvidenceResolutionStatus.CORROBORATED
    assert with_noise.candidates[0].points_per_mm == baseline.candidates[0].points_per_mm


def test_too_few_blocks_abstains():
    blocks, labels = _ten_block_bar(n=1)
    result = detect_block_style_scale_bar_candidates(blocks, labels)
    assert result.status is EvidenceResolutionStatus.ABSTAINED
    assert result.candidates == ()


def test_not_wired_into_live_scale_authority():
    """Proof that live predictions are unchanged in shadow mode (AGENTS.md
    required test). The live producer must not import this shadow module."""
    import inspect
    import pb_physical_scale_authority as live

    source = inspect.getsource(live)
    assert "pb_source_block_style_scale_bar_shadow" not in inspect.getsource(live.PhysicalScaleProducer.publish_scope)
    assert callable(live.PhysicalScaleProducer.block_style_scale_bar_shadow)
