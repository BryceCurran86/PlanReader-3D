"""CL33/CL34: tiles are measured where they are drawn, and a ceiling note reaches only the rooms it means."""
import fitz
import pytest

from pb_residential_complete_trades import compute_wall_tiling_painting_and_cladding_split
from pb_residential_roof_exterior_costing import extract_and_measure_roof_exterior_envelope
from pb_residential_wall_tile_elevations import measure_tiled_elevations, room_of_title
from pb_unified_building_takeoff import build_discrepancy_review_checklist

PT = 72.0 / 25.4 / 50.0  # points per millimetre at 1:50
GREY, WHITE = (0.75, 0.75, 0.75), (1, 1, 1)


def _tiles(pg, x, floor, w_mm, h_mm, window=None):
    x1, y = x + w_mm * PT, floor - h_mm * PT
    sh = pg.new_shape()
    sh.draw_polyline([(x, y), (x1, y), (x1, floor), (x, floor), (x, y)])
    if window:
        a, b, c, d = window
        sh.draw_polyline([(x + a * PT, y + b * PT), (x + c * PT, y + b * PT), (x + c * PT, y + d * PT), (x + a * PT, y + d * PT), (x + a * PT, y + b * PT)])
    sh.finish(color=None, fill=WHITE, even_odd=True)
    for k in range(1, int(w_mm // 300) + 1):
        if x + k * 300 * PT < x1 - 1:
            sh.draw_line((x + k * 300 * PT, y), (x + k * 300 * PT, floor))
            sh.finish(color=GREY, width=0.4)
    sh.commit()


def _sheet(path, title="BATHROOM A", tiles=True):
    with fitz.open() as doc:
        pg = doc.new_page(width=800, height=500)
        sh = pg.new_shape()  # the wall behind, with nothing but its own outline
        sh.draw_rect(fitz.Rect(100, 400 - 2700 * PT, 100 + 2700 * PT, 400))
        sh.finish(color=None, fill=WHITE)
        sh.commit()
        if tiles:
            _tiles(pg, 100, 400, 900, 2090, window=(100, 200, 700, 800))
            _tiles(pg, 100 + 900 * PT, 400, 1800, 190)
        pg.insert_text((100, 430), title, fontsize=14)
        pg.insert_text((100, 442), "Scale 1:50", fontsize=8)
        pg.insert_text((400, 300), "2,100 TILES", fontsize=8)
        pg.insert_text((400, 60), "FULL HEIGHT TILES TO SHOWER", fontsize=8)
        doc.save(path)
    return path


WALLS = {"internal_dry_plasterboard_net_m2": 100.0, "internal_wet_area_net_m2": 50.0, "internal_garage_net_m2": 0.0,
         "total_net_wall_area_m2": 150.0, "rooms": [{"display_name": "BATH", "net_wall_area_m2": 50.0}]}


def test_tiled_shapes_are_measured_less_the_window_and_the_bare_wall_is_not_tile(tmp_path):
    with fitz.open(_sheet(tmp_path / "a.pdf")) as doc:
        got = measure_tiled_elevations(doc)
    assert got["total_m2"] == pytest.approx(0.9 * 2.09 - 0.36 + 1.8 * 0.19, abs=0.01)
    assert got["walls"][0]["room"] == "BATHROOM" and got["walls"][0]["heights_matching_printed_mm"] == [2090]


def test_a_floor_plan_tile_pattern_is_not_wall_tile(tmp_path):
    with fitz.open(_sheet(tmp_path / "p.pdf", title="Bathroom Plan")) as doc:
        assert measure_tiled_elevations(doc)["total_m2"] == 0


def test_drawn_tiles_replace_the_whole_room_assumption_and_the_assumption_is_flagged(tmp_path):
    drawn = compute_wall_tiling_painting_and_cladding_split(_sheet(tmp_path / "a.pdf"), wall_measurements=WALLS, wall_height_mm=2700)
    assert drawn["wall_tiling_status"] == "MEASURED_FROM_ELEVATIONS" and drawn["internal_wall_tiling_m2"] < 2.0
    assert drawn["zero_overlap_verified"]
    guess = compute_wall_tiling_painting_and_cladding_split(_sheet(tmp_path / "b.pdf", tiles=False), wall_measurements=WALLS, wall_height_mm=2700)
    assert guess["wall_tiling_status"] == "ASSUMED_EXTENT_NEEDS_REVIEW"
    listed = [build_discrepancy_review_checklist({"complete_trades": {"wall_tiling_and_painting_split": x}}) for x in (drawn, guess)]
    assert ["wall_tiling_extent_not_drawn" in str(x) for x in listed] == [False, True]


def test_room_names_from_titles():
    assert [room_of_title(t) for t in ("Bathroom C", "LAUNDRY ELEVATION 2", "GF Ens/Ldry B", "Wc E")] == ["BATHROOM", "LAUNDRY", "GF ENS/LDRY", "WC"]


def _junctions(path, notes, rooms):
    with fitz.open() as doc:
        pg = doc.new_page(width=800, height=500)
        for x, y, text in notes:
            pg.insert_text((x, y), text, fontsize=8)
        doc.save(path)
    regs = [{"region_id": n + str(i), "display_name": n, "role": "named_region",
             "polygon_pdf_pts": [(x, 100), (x + 100, 100), (x + 100, 200), (x, 200)]} for i, (n, x) in enumerate(rooms)]
    out = extract_and_measure_roof_exterior_envelope(path, regions=regs, mm_per_pt=35.0, wall_height_mm=2700, dominant_pitch_degrees=20.0,
                                                     registration=None, floor_plan_page_index=0, external_wall_net_area_m2=None,
                                                     external_wall_gross_area_m2=None, exterior_perimeter_m=None)
    return [r["region_id"] for r in out["ceiling_wall_junctions"]["rooms"] if r["junction_type"] == "square_set"]


def test_a_squareset_note_reaches_the_bathroom_it_stands_beside(tmp_path):
    rooms = [("BATH", 50), ("BED 1", 250), ("BATH", 600)]
    assert _junctions(tmp_path / "n.pdf", [(60, 230, "SQUARESET CEILING IN BATH")], rooms) == ["BATH0"]


def test_squareset_throughout_except_the_room_printed_with_a_cornice(tmp_path):
    rooms = [("GARAGE", 50), ("BED 1", 250)]
    for i, note in enumerate(("SQUARE SET CORNICE THROUGHOUT THE HOUSE", "ALL CEILING AREAS TO BE SQUARE SET UNLESS NOTED OTHERWISE")):
        notes = [(50, 400, note), (80, 130, "GARAGE"), (75, 145, "COVED CORNICE"), (280, 130, "BED 1"), (270, 145, "SQUARE SET CORNICE")]
        assert _junctions(tmp_path / f"{i}.pdf", notes, rooms) == ["BED 11"]


def test_shower_waterproofing_is_the_drawn_shower_walls_and_the_allowance_only_for_the_rest(tmp_path):
    with fitz.open(_sheet(tmp_path / "s.pdf")) as doc:
        drawn = measure_tiled_elevations(doc)
    assert drawn["walls"][0]["shower_wall_width_mm"] == pytest.approx(900, abs=2)
    from pb_residential_complete_trades import compute_ncc_waterproofing_takeoff
    rooms = [{"region_id": n, "display_name": n, "polygon_pdf_pts": [(0, 0), (60, 0), (60, 60), (0, 60)]} for n in ("BATH", "ENSUITE")]
    got = compute_ncc_waterproofing_takeoff(rooms, [], mm_per_pt=35.0, drawn_wall_tiles=drawn)
    assert got["shower_wall_membrane_m2"] == pytest.approx(0.9 * 1.8 + 4.32, abs=0.01)
    assert got["shower_wall_basis"].endswith("_and_allowance_for_1_not_drawn")
    assert compute_ncc_waterproofing_takeoff(rooms, [], mm_per_pt=35.0)["shower_wall_membrane_m2"] == pytest.approx(8.64)
