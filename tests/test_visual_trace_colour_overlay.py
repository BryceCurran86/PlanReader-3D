"""Tests for mandatory colour-coded visual trace overlay renderer."""
from __future__ import annotations

import fitz

from pb_geometry_fixed_wall_pipeline import render_colour_coded_trace_overlay


def test_render_colour_coded_trace_overlay_produces_valid_png_with_all_layers(tmp_path):
    pdf = tmp_path / "plan.pdf"
    with fitz.open() as doc:
        p = doc.new_page(width=200, height=200)
        p.insert_text((20, 20), "FLOOR PLAN")
        doc.save(pdf)

    result = {
        "status": "CANDIDATE",
        "page_index": 0,
        "regions": [
            {"region_id": "r1", "role": "named_region", "display_name": "BED 1", "polygon_pdf_pts": [(20, 20), (180, 20), (180, 180), (20, 180)]},
        ],
        "openings": [
            {"opening_id": "d1", "kind": "hinged", "label": "870", "bounds_pdf_pts": [40, 20, 65, 24]},
            {"opening_id": "w1", "kind": "coded_frame", "label": "1218 SGW", "bounds_pdf_pts": [90, 20, 140, 24]},
            {"opening_id": "o1", "kind": "open_frame", "label": "2110 SQ. SET OPENING", "bounds_pdf_pts": [20, 80, 24, 110]},
        ],
        "residential_review": {
            "dimension_authority": {
                "rejected_unrelated_figures": [{"text": "4500", "bbox_pdf_pts": [10, 185, 30, 195]}],
            },
        },
    }
    with fitz.open(pdf) as doc:
        png = render_colour_coded_trace_overlay(doc[0], result)
    assert isinstance(png, bytes)
    assert png[:8] == b"\x89PNG\r\n\x1a\n"
    assert len(png) > 500
