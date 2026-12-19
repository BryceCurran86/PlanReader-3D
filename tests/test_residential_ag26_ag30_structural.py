"""Targeted tests for Phase 1 structural accuracy (AG26-AG30)."""
from __future__ import annotations

import numpy as np

from pb_raster_ordered_source_cleanup import remove_isolated_printed_glyph_barriers
from pb_residential_structural_authentication import authenticate_residential_structure


def test_ag27_ag28_ag29_native_structural_authentication_and_short_wall_recovery():
    # L-shaped exterior with a recess, connected internal walls, 1 short return nib, 1 square column
    # Scale: 50 mm/pt -> 2 pt = 100 mm
    outer = [(0, 0), (100, 0), (100, 60), (60, 60), (60, 100), (0, 100)]
    walls = [
        {"polygon_pdf_pts": [(0, 0), (100, 0), (100, 2), (0, 2)]},
        {"polygon_pdf_pts": [(0, 2), (2, 2), (2, 100), (0, 100)]},
        {"polygon_pdf_pts": [(50, 2), (52, 2), (52, 60), (50, 60)]},
        # Short internal nib return (length 8 pt = 400 mm, thick 2 pt = 100 mm) connected to wall at x=50
        {"polygon_pdf_pts": [(52, 30), (60, 30), (60, 32), (52, 32)]},
        # Square structural column (6 pt x 6 pt = 300 mm x 300 mm)
        {"polygon_pdf_pts": [(80, 20), (86, 20), (86, 26), (80, 26)]},
    ]
    baseline = {
        "approved_exterior": {"polygon_pdf_pts": outer},
        "walls": walls,
        "fills": [],
    }
    dim_stage = {
        "figures": [{"value_mm": 100}, {"value_mm": 100}, {"value_mm": 3500}],
        "reference_lines": [{"id": "ref-1"}, {"id": "ref-2"}],
    }
    res = {"status": "CANDIDATE", "wall_inventory_sha256": "abc123"}
    report = authenticate_residential_structure(
        res, dimension_stage=dim_stage, baseline=baseline, mm_per_pt=50.0,
    )
    assert report.status == "CANDIDATE_AUTHENTICATED"
    assert report.external_perimeter_closed is True
    assert report.external_recess_count == 1
    assert report.external_column_candidate_count == 1
    assert report.short_wall_recovered_count == 1
    assert report.authenticated_internal_wall_count == 4
    assert report.wall_inventory_unchanged is True
    assert report.quantity_authorized is False


def test_ag27_ag28_ag29_raster_structural_authentication():
    res = {
        "status": "CANDIDATE",
        "review_only": True,
        "wall_inventory_sha256": "aa2b268c",
        "wall_candidate_pixel_count": 25000,
        "nominal_wall_figure_mm": 90.0,
        "short_hash_band_count": 5,
        "source_cleanup": {"corroborated_word_count": 12, "original_source_retained": True},
    }
    dim_stage = {
        "reference_lines": [{"id": "h1"}, {"id": "h2"}],
        "short_raster_hash_band_review": {"candidates": [{"bounds_pdf_pts": [10, 10, 12, 15]}]},
    }
    report = authenticate_residential_structure(res, dimension_stage=dim_stage, mm_per_pt=35.28)
    assert report.status == "CANDIDATE_AUTHENTICATED"
    assert report.modality == "raster"
    assert report.short_wall_recovered_count == 5
    assert report.hash_corroborated_wall_count == 2
    assert report.structural_cleanup_summary["original_source_retained"] is True


def test_ag30_cleanup_excludes_both_horizontal_and_vertical_detached_glyphs_safely():
    rgb = np.full((120, 120, 3), 255, dtype=np.uint8)
    lines = np.zeros((120, 120), dtype=bool)
    protected = np.zeros((120, 120), dtype=bool)

    # Protected wall at left
    protected[5:115, 5:12] = True
    rgb[5:115, 5:12] = 0
    lines[5:115, 5:12] = True

    # Vertical word "BED1" inside x=[60..72], y=[20..65] (4 detached glyph strokes, hollow)
    for y0 in (22, 33, 44, 55):
        rgb[y0:y0 + 7, 62:70] = 0
        rgb[y0 + 1:y0 + 6, 63:69] = 255  # hollow interior (area = 26/56 = 0.46 <= 0.72)
    lines[rgb[:, :, 0] == 0] = True

    words = [(60.0, 20.0, 72.0, 65.0, "BED1", 0, 0, 0)]
    cleaned, summary = remove_isolated_printed_glyph_barriers(
        rgb, lines, protected, words, pixels_per_pt=(1.0, 1.0),
    )
    assert summary["corroborated_word_count"] == 1
    assert summary["detached_glyph_component_count"] == 4
    assert summary["original_source_retained"] is True
    assert summary["wall_inventory_unchanged"] is True
    # Protected wall pixels untouched
    assert cleaned[5:115, 5:12].all()
    # Vertical glyph pixels removed from thin-line barrier
    assert not cleaned[20:65, 60:72].any()
