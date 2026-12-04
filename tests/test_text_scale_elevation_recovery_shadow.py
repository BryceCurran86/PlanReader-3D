"""Comprehensive AGENTS.md test matrix for Batch B shadow contracts (Tasks 7–10)."""

from __future__ import annotations

import copy
import math
from pathlib import Path

from pb_migration_contracts import EvidenceResolutionStatus
from pb_text_scale_elevation_recovery_shadow import (
    AuthenticatedFiguredDimensionEvidence,
    CrossViewDimensionEvidence,
    MultiResOcrObservation,
    VectorOutlinedGlyphEvidence,
    ViewEvidenceScope,
    recognize_vector_outlined_text_shadow,
    reconcile_multires_ocr_agreement_shadow,
    reconcile_plan_elevation_dimensions_shadow,
    recover_drawing_scale_from_figured_dimensions_shadow,
)

_SHA_A = "a" * 64
_SHA_B = "b" * 64
_SHA_R150 = "1" * 64
_SHA_R300 = "3" * 64


def _scope(page_id: str = "page-1", viewport_id: str = "vp-plan-1", sha: str = _SHA_A) -> ViewEvidenceScope:
    return ViewEvidenceScope(
        document_id="doc-synth-b",
        revision_id="rev-1",
        source_sha256=sha,
        page_id=page_id,
        viewport_id=viewport_id,
    )


def _make_word_glyphs(
    text: str,
    *,
    prefix: str,
    origin: tuple[float, float] = (100.0, 200.0),
    angle_rad: float = 0.0,
    char_h: float = 10.0,
    char_w: float = 6.0,
    step: float = 8.0,
) -> list[VectorOutlinedGlyphEvidence]:
    ux, uy = math.cos(angle_rad), math.sin(angle_rad)
    glyphs: list[VectorOutlinedGlyphEvidence] = []
    for idx, ch in enumerate(text):
        px = origin[0] + idx * step * ux
        py = origin[1] + idx * step * uy
        glyphs.append(
            VectorOutlinedGlyphEvidence(
                glyph_id=f"{prefix}_g{idx}",
                anchor_pt=(px, py),
                char_height_pt=char_h,
                char_width_pt=char_w,
                baseline_angle_rad=angle_rad,
                recognized_glyph=ch,
                stroke_count=3,
                source_stroke_ids=(f"{prefix}_s{idx}_a", f"{prefix}_s{idx}_b"),
                confidence=0.96,
            )
        )
    return glyphs


# ---------------------------------------------------------------------------
# Task 7: Vector-outlined text recognition
# ---------------------------------------------------------------------------


def test_task7_vector_outlined_text_horizontal_and_rotated_words():
    scope = _scope()
    g1 = _make_word_glyphs("3600", prefix="dim", origin=(50.0, 80.0), angle_rad=0.0)
    g2 = _make_word_glyphs("LIVING", prefix="rm", origin=(300.0, 400.0), angle_rad=math.pi / 2.0)

    res = recognize_vector_outlined_text_shadow(scope=scope, glyphs=g1 + g2)
    assert res.status is EvidenceResolutionStatus.CANDIDATE
    assert res.diagnostic_only is True
    assert res.commercial_projection_allowed is False
    assert [w.text for w in res.words] == ["3600", "LIVING"]
    assert res.words[0].glyph_ids == ("dim_g0", "dim_g1", "dim_g2", "dim_g3")
    assert len(res.words[0].source_stroke_ids) == 8


def test_task7_vector_outlined_text_abstains_and_conflicts():
    scope = _scope()
    # Missing glyphs abstains.
    empty = recognize_vector_outlined_text_shadow(scope=scope, glyphs=())
    assert empty.status is EvidenceResolutionStatus.ABSTAINED

    # Missing stroke provenance abstains.
    bad_prov = VectorOutlinedGlyphEvidence(
        glyph_id="g_bad",
        anchor_pt=(10.0, 10.0),
        char_height_pt=10.0,
        char_width_pt=6.0,
        baseline_angle_rad=0.0,
        recognized_glyph="A",
        stroke_count=1,
        source_stroke_ids=(),
    )
    res_bad = recognize_vector_outlined_text_shadow(scope=scope, glyphs=[bad_prov])
    assert res_bad.status is EvidenceResolutionStatus.ABSTAINED

    # Overlapping glyphs at same anchor conflict.
    g_a = VectorOutlinedGlyphEvidence("g1", (50.0, 50.0), 10.0, 6.0, 0.0, "3", 2, ("s1",))
    g_b = VectorOutlinedGlyphEvidence("g2", (50.5, 50.2), 10.0, 6.0, 0.0, "8", 2, ("s2",))
    res_conf = recognize_vector_outlined_text_shadow(scope=scope, glyphs=[g_a, g_b])
    assert res_conf.status is EvidenceResolutionStatus.CONFLICT
    assert "overlapping_conflicting_vector_glyphs" in res_conf.reason_codes


# ---------------------------------------------------------------------------
# Task 8: Multi-resolution OCR agreement and spatial provenance
# ---------------------------------------------------------------------------


def test_task8_multires_ocr_agreement_corroborates_across_dpis():
    scope = _scope()
    obs = [
        MultiResOcrObservation("obs_150_a", 150, " 4200 ", (100.0, 200.0, 140.0, 214.0), 0.91, _SHA_R150, "rapidocr"),
        MultiResOcrObservation("obs_300_a", 300, "4200", (101.0, 200.5, 141.0, 213.5), 0.97, _SHA_R300, "rapidocr"),
        MultiResOcrObservation("obs_150_b", 150, "kitchen", (300.0, 400.0, 360.0, 415.0), 0.88, _SHA_R150, "rapidocr"),
        MultiResOcrObservation("obs_300_b", 300, "KITCHEN", (301.0, 399.5, 359.0, 415.5), 0.95, _SHA_R300, "rapidocr"),
    ]
    res = reconcile_multires_ocr_agreement_shadow(scope=scope, observations=obs)
    assert res.status is EvidenceResolutionStatus.CANDIDATE
    assert res.diagnostic_only is True
    assert res.commercial_projection_allowed is False
    assert [t.normalized_text for t in res.agreed_tokens] == ["4200", "KITCHEN"]
    assert res.agreed_tokens[0].agreed_dpis == (150, 300)
    assert res.agreed_tokens[0].render_sha256s == (_SHA_R150, _SHA_R300)


def test_task8_multires_ocr_abstains_single_dpi_and_conflicts_disagreement():
    scope = _scope()
    # Single DPI -> ABSTAINED.
    single = [
        MultiResOcrObservation("obs_150_only", 150, "4200", (100.0, 200.0, 140.0, 214.0), 0.92, _SHA_R150, "rapidocr"),
    ]
    res_single = reconcile_multires_ocr_agreement_shadow(scope=scope, observations=single)
    assert res_single.status is EvidenceResolutionStatus.ABSTAINED
    assert "single_resolution_ocr_uncorroborated" in res_single.reason_codes

    # Disagreement between 150 DPI and 300 DPI -> CONFLICT.
    disagree = [
        MultiResOcrObservation("obs_150", 150, "4200", (100.0, 200.0, 140.0, 214.0), 0.90, _SHA_R150, "rapidocr"),
        MultiResOcrObservation("obs_300", 300, "4800", (100.5, 200.0, 140.5, 214.0), 0.95, _SHA_R300, "rapidocr"),
    ]
    res_dis = reconcile_multires_ocr_agreement_shadow(scope=scope, observations=disagree)
    assert res_dis.status is EvidenceResolutionStatus.CONFLICT
    assert "multires_ocr_text_disagreement" in res_dis.reason_codes

    # Same-DPI overlapping collision -> CONFLICT.
    collide = [
        MultiResOcrObservation("obs_150_1", 150, "4200", (100.0, 200.0, 140.0, 214.0), 0.90, _SHA_R150, "rapidocr"),
        MultiResOcrObservation("obs_150_2", 150, "4200", (102.0, 200.0, 142.0, 214.0), 0.91, _SHA_R150, "rapidocr"),
        MultiResOcrObservation("obs_300_1", 300, "4200", (101.0, 200.0, 141.0, 214.0), 0.95, _SHA_R300, "rapidocr"),
    ]
    res_col = reconcile_multires_ocr_agreement_shadow(scope=scope, observations=collide)
    assert res_col.status is EvidenceResolutionStatus.CONFLICT
    assert "ambiguous_multires_ocr_spatial_collision" in res_col.reason_codes


# ---------------------------------------------------------------------------
# Task 9: Drawing scale recovery from authenticated figured dimensions
# ---------------------------------------------------------------------------


def test_task9_recover_drawing_scale_from_orthogonal_figured_dimensions():
    scope = _scope()
    # Exact 1:100 scale: 28.34645669 pt per meter.
    pt_per_m = (72.0 / 0.0254) / 100.0
    dims = [
        AuthenticatedFiguredDimensionEvidence(
            dimension_id="dim_h1",
            value_mm=10000.0,
            endpoint_a_pt=(50.0, 100.0),
            endpoint_b_pt=(50.0 + 10.0 * pt_per_m, 100.0),
            witness_ids=("w_h1_a", "w_h1_b"),
            text_provenance_id="txt_h1",
        ),
        AuthenticatedFiguredDimensionEvidence(
            dimension_id="dim_v1",
            value_mm=6000.0,
            endpoint_a_pt=(50.0, 100.0),
            endpoint_b_pt=(50.0, 100.0 + 6.0 * pt_per_m),
            witness_ids=("w_v1_a", "w_v1_b"),
            text_provenance_id="txt_v1",
        ),
    ]
    res = recover_drawing_scale_from_figured_dimensions_shadow(scope=scope, dimensions=dims)
    assert res.status is EvidenceResolutionStatus.CANDIDATE
    assert res.diagnostic_only is True
    assert res.commercial_projection_allowed is False
    assert math.isclose(res.scale_pt_per_m or 0.0, pt_per_m, rel_tol=1e-5)
    assert math.isclose(res.implied_scale_denominator or 0.0, 100.0, rel_tol=1e-4)
    assert res.corroborated_dimension_ids == ("dim_h1", "dim_v1")


def test_task9_scale_abstains_single_axis_and_conflicts_inconsistent_ratios():
    scope = _scope()
    pt_per_m = 28.346457
    # Parallel horizontal dimensions only -> ABSTAINED.
    parallel = [
        AuthenticatedFiguredDimensionEvidence(
            "dim_h1", 5000.0, (0.0, 0.0), (5.0 * pt_per_m, 0.0), ("w1", "w2"), "t1"
        ),
        AuthenticatedFiguredDimensionEvidence(
            "dim_h2", 8000.0, (0.0, 50.0), (8.0 * pt_per_m, 50.0), ("w3", "w4"), "t2"
        ),
    ]
    res_par = recover_drawing_scale_from_figured_dimensions_shadow(scope=scope, dimensions=parallel)
    assert res_par.status is EvidenceResolutionStatus.ABSTAINED
    assert "missing_orthogonal_figured_dimension_axis" in res_par.reason_codes

    # Orthogonal but inconsistent scale (1:100 vs 1:50) -> CONFLICT.
    conflicting = [
        AuthenticatedFiguredDimensionEvidence(
            "dim_h1", 5000.0, (0.0, 0.0), (5.0 * pt_per_m, 0.0), ("w1", "w2"), "t1"
        ),
        AuthenticatedFiguredDimensionEvidence(
            "dim_v1", 5000.0, (0.0, 0.0), (0.0, 10.0 * pt_per_m), ("w3", "w4"), "t2"
        ),
    ]
    res_conf = recover_drawing_scale_from_figured_dimensions_shadow(scope=scope, dimensions=conflicting)
    assert res_conf.status is EvidenceResolutionStatus.CONFLICT
    assert "conflicting_figured_dimension_scales" in res_conf.reason_codes


# ---------------------------------------------------------------------------
# Task 10: Reconcile floor-plan and elevation dimensions
# ---------------------------------------------------------------------------


def test_task10_reconcile_plan_and_elevation_dimensions_positive():
    plan_scope = _scope(page_id="page-1", viewport_id="vp-plan")
    elev_scope = _scope(page_id="page-3", viewport_id="vp-elev-north")

    plan_dims = [
        CrossViewDimensionEvidence("p_wall_n", "ext_wall_north", "overall_wall_length", 12450.0, ("pw1", "pw2")),
        CrossViewDimensionEvidence("p_win_1", "opening_w01", "opening_width", 1810.0, ("pw3", "pw4")),
    ]
    elev_dims = [
        CrossViewDimensionEvidence("e_wall_n", "ext_wall_north", "overall_wall_length", 12455.0, ("ew1", "ew2")),
        CrossViewDimensionEvidence("e_win_1", "opening_w01", "opening_width", 1810.0, ("ew3", "ew4")),
    ]
    res = reconcile_plan_elevation_dimensions_shadow(
        plan_scope=plan_scope,
        elevation_scope=elev_scope,
        plan_dimensions=plan_dims,
        elevation_dimensions=elev_dims,
        tolerance_mm=15.0,
    )
    assert res.status is EvidenceResolutionStatus.CANDIDATE
    assert res.diagnostic_only is True
    assert res.commercial_projection_allowed is False
    assert len(res.reconciled_spans) == 2
    assert res.reconciled_spans[0].shared_entity_id == "ext_wall_north"
    assert math.isclose(res.reconciled_spans[0].delta_mm, 5.0)
    assert res.unpaired_entity_ids == ()


def test_task10_plan_elevation_conflicts_and_abstentions():
    plan_scope = _scope(page_id="page-1", viewport_id="vp-plan", sha=_SHA_A)
    elev_scope_stale = _scope(page_id="page-3", viewport_id="vp-elev", sha=_SHA_B)
    elev_scope = _scope(page_id="page-3", viewport_id="vp-elev", sha=_SHA_A)

    p1 = [CrossViewDimensionEvidence("p1", "ext_wall_n", "overall_wall_length", 12000.0, ("w1", "w2"))]
    e1 = [CrossViewDimensionEvidence("e1", "ext_wall_n", "overall_wall_length", 12000.0, ("w3", "w4"))]

    # Cross-revision/source mismatch -> CONFLICT.
    res_stale = reconcile_plan_elevation_dimensions_shadow(
        plan_scope=plan_scope,
        elevation_scope=elev_scope_stale,
        plan_dimensions=p1,
        elevation_dimensions=e1,
    )
    assert res_stale.status is EvidenceResolutionStatus.CONFLICT
    assert "cross_view_document_or_revision_mismatch" in res_stale.reason_codes

    # Dimension mismatch > tolerance -> CONFLICT.
    e_bad = [CrossViewDimensionEvidence("e1", "ext_wall_n", "overall_wall_length", 12250.0, ("w3", "w4"))]
    res_mis = reconcile_plan_elevation_dimensions_shadow(
        plan_scope=plan_scope,
        elevation_scope=elev_scope,
        plan_dimensions=p1,
        elevation_dimensions=e_bad,
        tolerance_mm=15.0,
    )
    assert res_mis.status is EvidenceResolutionStatus.CONFLICT
    assert "plan_elevation_dimension_mismatch" in res_mis.reason_codes

    # Unpaired entity -> ABSTAINED.
    p_extra = p1 + [CrossViewDimensionEvidence("p2", "ext_wall_e", "overall_wall_length", 8000.0, ("w5", "w6"))]
    res_unp = reconcile_plan_elevation_dimensions_shadow(
        plan_scope=plan_scope,
        elevation_scope=elev_scope,
        plan_dimensions=p_extra,
        elevation_dimensions=e1,
    )
    assert res_unp.status is EvidenceResolutionStatus.ABSTAINED
    assert res_unp.unpaired_entity_ids == ("ext_wall_e",)


# ---------------------------------------------------------------------------
# Metamorphic, invariance, determinism, no-mutation, and no-shortcut tests
# ---------------------------------------------------------------------------


def test_translation_rotation_and_scale_metamorphic_invariance():
    scope = _scope()
    base_glyphs = _make_word_glyphs("2400", prefix="d", origin=(40.0, 60.0), angle_rad=0.0)
    base_txt = recognize_vector_outlined_text_shadow(scope=scope, glyphs=base_glyphs)
    assert base_txt.status is EvidenceResolutionStatus.CANDIDATE

    theta = 0.65
    scale = 2.5
    tx, ty = 175.0, -90.0
    c, s = math.cos(theta), math.sin(theta)

    def _xform(pt: tuple[float, float]) -> tuple[float, float]:
        x, y = pt[0] * scale, pt[1] * scale
        return (c * x - s * y + tx, s * x + c * y + ty)

    xform_glyphs = [
        VectorOutlinedGlyphEvidence(
            glyph_id=g.glyph_id,
            anchor_pt=_xform(g.anchor_pt),
            char_height_pt=g.char_height_pt * scale,
            char_width_pt=g.char_width_pt * scale,
            baseline_angle_rad=g.baseline_angle_rad + theta,
            recognized_glyph=g.recognized_glyph,
            stroke_count=g.stroke_count,
            source_stroke_ids=g.source_stroke_ids,
            confidence=g.confidence,
        )
        for g in base_glyphs
    ]
    xform_txt = recognize_vector_outlined_text_shadow(scope=scope, glyphs=xform_glyphs)
    assert xform_txt.status is EvidenceResolutionStatus.CANDIDATE
    assert xform_txt.words[0].text == base_txt.words[0].text == "2400"
    assert math.isclose(xform_txt.words[0].span_length_pt, base_txt.words[0].span_length_pt * scale, rel_tol=1e-5)

    # Task 9 scale metamorphic check: translation + rotation leave scale unchanged; coordinate scaling scales it by `scale`.
    pt_per_m = 28.346457
    base_dims = [
        AuthenticatedFiguredDimensionEvidence("d1", 6000.0, (10.0, 20.0), (10.0 + 6.0 * pt_per_m, 20.0), ("w1", "w2"), "t1"),
        AuthenticatedFiguredDimensionEvidence("d2", 4000.0, (10.0, 20.0), (10.0, 20.0 + 4.0 * pt_per_m), ("w3", "w4"), "t2"),
    ]
    base_scale = recover_drawing_scale_from_figured_dimensions_shadow(scope=scope, dimensions=base_dims)
    xform_dims = [
        AuthenticatedFiguredDimensionEvidence(
            d.dimension_id, d.value_mm, _xform(d.endpoint_a_pt), _xform(d.endpoint_b_pt), d.witness_ids, d.text_provenance_id
        )
        for d in base_dims
    ]
    xform_scale = recover_drawing_scale_from_figured_dimensions_shadow(scope=scope, dimensions=xform_dims)
    assert xform_scale.status is EvidenceResolutionStatus.CANDIDATE
    assert math.isclose(xform_scale.scale_pt_per_m or 0.0, (base_scale.scale_pt_per_m or 0.0) * scale, rel_tol=1e-5)


def test_input_order_and_unrelated_content_invariance():
    scope = _scope()
    glyphs = _make_word_glyphs("BED1", prefix="rm", origin=(100.0, 100.0))
    r1 = recognize_vector_outlined_text_shadow(scope=scope, glyphs=glyphs)
    r2 = recognize_vector_outlined_text_shadow(scope=scope, glyphs=list(reversed(glyphs)))
    assert r1 == r2

    # Unrelated distant word does not alter BED1 word_id or geometry.
    extra = _make_word_glyphs("NOTES", prefix="note", origin=(2000.0, 2000.0))
    r3 = recognize_vector_outlined_text_shadow(scope=scope, glyphs=glyphs + extra)
    bed_words = [w for w in r3.words if w.text == "BED1"]
    assert len(bed_words) == 1
    assert bed_words[0] == r1.words[0]

    # Multi-res OCR order invariance.
    obs = [
        MultiResOcrObservation("o1", 150, "W01", (10.0, 10.0, 30.0, 20.0), 0.9, _SHA_R150, "rapidocr"),
        MultiResOcrObservation("o2", 300, "W01", (10.5, 10.0, 30.5, 20.0), 0.95, _SHA_R300, "rapidocr"),
    ]
    assert reconcile_multires_ocr_agreement_shadow(scope=scope, observations=obs) == (
        reconcile_multires_ocr_agreement_shadow(scope=scope, observations=list(reversed(obs)))
    )


def test_deterministic_replay_no_mutation_and_no_project_shortcuts():
    scope = _scope()
    glyphs = _make_word_glyphs("3000", prefix="d")
    snapshot = copy.deepcopy(glyphs)
    a = recognize_vector_outlined_text_shadow(scope=scope, glyphs=glyphs)
    b = recognize_vector_outlined_text_shadow(scope=scope, glyphs=glyphs)
    assert a == b
    assert glyphs == snapshot

    src = Path(__file__).resolve().parents[1].joinpath("pb_text_scale_elevation_recovery_shadow.py").read_text("utf-8").lower()
    for forbidden in ("q5446", "acacia", "lot16", "maryborough", "3laurel", "frozen_holdout"):
        assert forbidden not in src
