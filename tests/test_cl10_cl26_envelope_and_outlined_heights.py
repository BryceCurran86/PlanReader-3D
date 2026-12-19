"""CL10 exterior wall envelope and CL26 outlined-sheet plate heights (synthetic, source-neutral)."""
from __future__ import annotations

from itertools import pairwise

import fitz
import pytest

from pb_residential_heights_ceilings import (
    extract_floor_and_ceiling_heights,
    ocr_labelled_plate_heights,
)
from pb_residential_materials_measurements import (
    compute_independent_residential_measurements,
)
from pb_residential_wall_envelope import trace_exterior_wall_envelope
from pb_residential_wall_gap_openings import detect_drawn_plan_openings

MM_PER_PT = 25.4 / 72 * 100
T = 240 / MM_PER_PT


def _pt(mm):
    return mm / MM_PER_PT


def _l_shaped_house():
    """10 m x 8 m L-shape (6 m x 3 m notch) with a 1.8 m window gap in the long wall."""
    doc = fitz.open()
    page = doc.new_page(width=842, height=595)
    x0, y0 = 100.0, 100.0
    W, D = _pt(10000), _pt(8000)
    nx, ny = _pt(6000), _pt(3000)
    outer = [(x0, y0), (x0 + W, y0), (x0 + W, y0 + D), (x0 + nx, y0 + D), (x0 + nx, y0 + D - ny),
             (x0, y0 + D - ny), (x0, y0)]
    inner = [(x0 + T, y0 + T), (x0 + W - T, y0 + T), (x0 + W - T, y0 + D - T), (x0 + nx + T, y0 + D - T),
             (x0 + nx + T, y0 + D - ny - T), (x0 + T, y0 + D - ny - T), (x0 + T, y0 + T)]
    win_lo, win_hi = x0 + _pt(3000), x0 + _pt(4800)
    for ring in (outer, inner):
        for a, b in pairwise(ring):
            if a[1] == b[1] and abs(a[1] - ring[0][1]) < 1e-6 and a[1] in (y0, y0 + T):
                # top wall: leave the window gap
                lo, hi = sorted((a[0], b[0]))
                page.draw_line((lo, a[1]), (win_lo, a[1]), color=(0, 0, 0), width=0.96)
                page.draw_line((win_hi, a[1]), (hi, a[1]), color=(0, 0, 0), width=0.96)
            else:
                page.draw_line(a, b, color=(0, 0, 0), width=0.96)
    for x in (win_lo, win_hi):
        page.draw_line((x, y0), (x, y0 + T), color=(0, 0, 0), width=0.96)
    page.draw_line((win_lo, y0 + T / 2), (win_hi, y0 + T / 2), color=(0, 0, 0), width=0.24)
    rooms = [{"region_id": "living", "display_name": "LIVING", "role": "named_region",
              "polygon_pdf_pts": [list(p) for p in inner[:-1]]}]
    return doc, page, rooms


def test_envelope_closes_across_window_and_measures_l_shape():
    doc, page, rooms = _l_shaped_house()
    dr = page.get_drawings()
    ops = detect_drawn_plan_openings(dr, mm_per_pt=MM_PER_PT)
    assert ops["counts_by_category"] == {"window": 1}
    env = trace_exterior_wall_envelope(dr, mm_per_pt=MM_PER_PT, openings=ops["openings"], regions=rooms)
    assert env["status"] == "CANDIDATE"
    assert env["perimeter_m"] == pytest.approx(36.0, abs=0.05)   # 2 x (10 + 8)
    assert env["footprint_area_m2"] == pytest.approx(80 - 18, abs=0.1)
    assert env["indoor_room_coverage"] == pytest.approx(1.0)
    doc.close()


def test_envelope_without_opening_closure_does_not_close_and_room_outside_abstains():
    doc, page, rooms = _l_shaped_house()
    dr = page.get_drawings()
    # No openings: the window gap leaves the outer ring open -> only the room
    # cells close, which cannot contain a room drawn outside them.
    far_room = [{"region_id": "x", "display_name": "BED 1", "role": "named_region",
                 "polygon_pdf_pts": [[600, 400], [700, 400], [700, 480], [600, 480]]}]
    env = trace_exterior_wall_envelope(dr, mm_per_pt=MM_PER_PT, openings=(), regions=rooms + far_room)
    assert env["status"] == "ABSTAINED"
    assert env["reason"] in {"indoor_rooms_outside_traced_envelope", "wall_faces_do_not_close"}
    doc.close()


def test_outdoor_spaces_are_outside_external_walls_by_definition():
    doc, page, rooms = _l_shaped_house()
    dr = page.get_drawings()
    ops = detect_drawn_plan_openings(dr, mm_per_pt=MM_PER_PT)
    alfresco = [{"region_id": "alf", "display_name": "ALFRESCO", "role": "named_region",
                 "polygon_pdf_pts": [[100, 400], [200, 400], [200, 480], [100, 480]]}]
    env = trace_exterior_wall_envelope(dr, mm_per_pt=MM_PER_PT, openings=ops["openings"], regions=rooms + alfresco)
    assert env["status"] == "CANDIDATE"
    doc.close()


def test_measurement_prefers_traced_envelope_and_does_not_guess_when_it_stays_open():
    rooms = [{"region_id": "a", "display_name": "BED 1", "role": "named_region",
              "polygon_pdf_pts": [[0, 0], [100, 0], [100, 80], [0, 80]]}]
    base = compute_independent_residential_measurements(rooms, [], mm_per_pt=MM_PER_PT, wall_height_mm=2440.0)
    wm = base["wall_measurements"]
    assert wm["exterior_perimeter_basis"] == "room_union_envelope"
    env = {"status": "CANDIDATE", "perimeter_m": 12.5, "basis": "outer_ring_of_polygonized_wall_faces_closed_across_openings"}
    m = compute_independent_residential_measurements(rooms, [], mm_per_pt=MM_PER_PT, wall_height_mm=2440.0,
                                                     exterior_wall_envelope=env)
    assert m["wall_measurements"]["exterior_perimeter_m"] == pytest.approx(12.5)
    assert m["wall_measurements"]["exterior_perimeter_basis"].startswith("outer_ring")
    abst = compute_independent_residential_measurements(rooms, [], mm_per_pt=MM_PER_PT, wall_height_mm=2440.0,
                                                        exterior_wall_envelope={"status": "ABSTAINED"})
    w = abst["wall_measurements"]
    assert w["exterior_perimeter_basis"] == "outer_wall_line_not_traced"
    assert w["exterior_perimeter_m"] is w["total_wall_frame_run_lm"] is w["external_wall_net_area_m2"] is None
    assert w["total_net_wall_area_m2"] == wm["total_net_wall_area_m2"]        # the rooms' own walls still measure


def test_plate_figure_counts_only_with_adjacent_plate_label():
    tok = [("2440", (100, 100, 140, 112), 90), ("GROUND PLATES", (100, 114, 190, 126), 90),
           ("2100", (300, 100, 340, 112), 90), ("DOOR HEAD", (300, 114, 380, 126), 90),
           ("2575", (500, 100, 540, 112), 90), ("PLATES", (700, 400, 760, 412), 90)]
    assert ocr_labelled_plate_heights(tok) == [2440]


class _FakeOcr:
    def __init__(self, txts, boxes):
        self.txts, self.boxes = txts, boxes

    def __call__(self, _img):
        return self


def test_outlined_page_heights_read_by_ocr_only_when_engine_given(tmp_path):
    pdf = tmp_path / "outlined.pdf"
    with fitz.open() as doc:
        page = doc.new_page(width=400, height=300)
        page.draw_line((50, 50), (50, 250), color=(0, 0, 0), width=0.5)  # no native text at all
        doc.save(pdf)
    assert extract_floor_and_ceiling_heights(pdf, evidence_page_indices=[0]).status == "ABSTAINED"
    box = lambda x0, y0, x1, y1: [(x0, y0), (x1, y0), (x1, y1), (x0, y1)]
    ocr = _FakeOcr(["2440", "0/ALL PLATES"], [box(10, 10, 50, 22), box(10, 24, 120, 36)])
    h = extract_floor_and_ceiling_heights(pdf, evidence_page_indices=[0], ocr_engine=ocr)
    assert h.plate_height_mm == 2440.0
    assert "plate_height_from_ocr_labelled_vertical_dimension" in h.evidence_notes


def test_scale_cross_check_verifies_only_agreeing_printed_overalls():
    from pb_residential_wall_envelope import cross_check_scale_against_printed_overalls

    ring = [[100, 100], [100 + _pt(10000), 100], [100 + _pt(10000), 100 + _pt(8000)], [100, 100 + _pt(8000)], [100, 100]]
    env = {"status": "CANDIDATE", "outer_ring_pdf_pts": ring}
    x_mid, y_mid = 100 + _pt(5000), 100 + _pt(4000)
    width_word = (x_mid - 10, 80, x_mid + 10, 88, "10,000", 0, 0, 0)     # horizontal text above
    depth_word = (80, y_mid - 12, 88, y_mid + 12, "8000", 0, 0, 0)       # vertical text left
    ok = cross_check_scale_against_printed_overalls(env, [width_word, depth_word], mm_per_pt=MM_PER_PT)
    assert ok["status"] == "VERIFIED" and ok["verified_axis_count"] == 2
    off = cross_check_scale_against_printed_overalls(env, [width_word, (80, y_mid - 12, 88, y_mid + 12, "8300", 0, 0, 0)],
                                                     mm_per_pt=MM_PER_PT)
    assert off["status"] == "PARTIAL"
    assert off["axes"]["depth"]["verified"] is False
    assert off["axes"]["depth"]["relative_difference"] > 0.03
    none = cross_check_scale_against_printed_overalls({"status": "ABSTAINED"}, [], mm_per_pt=MM_PER_PT)
    assert none["status"] == "UNAVAILABLE"
