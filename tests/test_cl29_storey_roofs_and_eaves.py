"""CL29/CL30/CL13: roof, eaves and slab are measured on the storey outline, once per building."""
import pytest

from pb_residential_complete_trades import extract_and_measure_roof_details_and_insulation
from pb_residential_heights_ceilings import ocr_labelled_eave_widths
from pb_residential_storey_footprints import roof_of_storey, stacked_storeys, storey_footprint

MM = 100.0  # one point is 100 mm


def rect(x0, y0, x1, y1):
    return [[x0, y0], [x1, y0], [x1, y1], [x0, y1]]


def room(name, *r, role="named_region"):
    return {"display_name": name, "role": role, "polygon_pdf_pts": rect(*r)}


def level(index, ring, rooms, direction, shift=0.0, **stair):
    well = {"bbox_pdf_pts": [50 + shift, 50, 70 + shift, 70], "width_mm": 2000, "going_mm": 240, "directions": [direction]}
    return {"status": "CANDIDATE", "page_index": index, "mm_per_pt": MM, "regions": rooms, "stair_wells": [dict(well, **stair)],
            "exterior_wall_envelope": {"status": "CANDIDATE", "outer_ring_pdf_pts": rect(*ring)}}


def two_storeys(**upper):
    """15 x 10 m ground with a 5 m garage beside a 10 x 10 m first floor, whose sheet is drawn 30 pt to the right."""
    return [level(0, (0, 0, 150, 100), [room("LIVING", 2, 2, 98, 98), room("GARAGE", 102, 2, 148, 98)], "UP"),
            level(1, (30, 0, 130, 100), [room("BED 1", 32, 2, 128, 98)], "DN", shift=30.0, **upper)]


def test_outline_has_no_slits_between_rooms_and_takes_in_the_alfresco_but_not_a_court():
    envelope = {"status": "CANDIDATE", "outer_ring_pdf_pts": rect(0, 0, 150, 100)}
    rooms = [room("LIVING", 2, 2, 98, 98), room("ALFRESCO", 151, 20, 180, 60), room("COURTYARD", 40, 40, 60, 60)]
    out = storey_footprint(envelope, rooms, MM)
    assert out.area * 0.01 == pytest.approx(150 + 3.0 * 4 - 4.0, abs=0.01)
    assert out.exterior.length * 0.1 == pytest.approx(56.0, abs=0.01)
    assert storey_footprint({"status": "ABSTAINED"}, rooms, MM) is None


def test_lower_roof_is_only_what_the_storey_above_leaves_uncovered():
    pages = two_storeys()
    storeys = stacked_storeys(pages)
    assert storeys[0]["storey_below"] is False and storeys[1]["storey_below"] is True
    ground = storey_footprint(pages[0]["exterior_wall_envelope"], pages[0]["regions"], MM)
    bare = roof_of_storey(ground, storeys[0]["outline_above"], 0, MM)
    assert (bare["plan_area_m2"], bare["eaves_lm"]) == (50.0, pytest.approx(20.0, abs=0.7))      # no gutter on the upper wall
    eaves = roof_of_storey(ground, storeys[0]["outline_above"], 500, MM)
    corners = 2 * 0.5 * 0.5       # the overhang also returns past the two corners of the upper wall
    assert eaves["plan_area_m2"] == pytest.approx(5.5 * 11.0 + corners, abs=0.01)
    assert eaves["soffit_m2"] == pytest.approx(5.5 * 11.0 - 50.0 + corners, abs=0.01)
    assert [p["against_storey_above"] for p in eaves["pieces"]] == [True]
    assert (eaves["pieces"][0]["span_m"], eaves["pieces"][0]["run_m"]) == (11.0, 6.0)


def test_pages_in_the_other_order_stack_the_same():
    storeys = stacked_storeys(two_storeys()[::-1])
    assert storeys[0]["storey_above"] and storeys[1]["storey_below"]


def test_storeys_are_not_stacked_on_a_different_stair_or_one_going_the_wrong_way():
    for change in ({"width_mm": 900}, {"directions": ["UP"]}):
        assert stacked_storeys(two_storeys(**change)) == {0: {"stacking_unproven": True}, 1: {"stacking_unproven": True}}
    assert stacked_storeys(two_storeys()[:1]) == {}


def test_eave_width_needs_the_word_eave_on_the_touching_line():
    assert ocr_labelled_eave_widths([("450", (100, 100, 145, 127), 0), ("EAVE -", (100, 125, 160, 151), 0)]) == [450]
    assert ocr_labelled_eave_widths([("450", (100, 100, 127, 145), 90), ("EAVE", (80, 98, 102, 150), 90)]) == [450]
    assert ocr_labelled_eave_widths([("450", (100, 100, 145, 127), 0), ("EAVE -", (100, 190, 160, 216), 0)]) == []
    assert ocr_labelled_eave_widths([("450", (100, 100, 145, 127), 0), ("EAVE -", (160, 100, 220, 127), 90)]) == []
    assert ocr_labelled_eave_widths([("2440", (100, 100, 145, 127), 0), ("EAVE -", (100, 125, 160, 151), 0)]) == []


def test_ridge_and_hips_per_roof_piece(tmp_path):
    import fitz

    path = tmp_path / "blank.pdf"
    doc = fitz.open(); doc.new_page(); doc.save(path); doc.close()
    regions = [{"polygon_pdf_pts": rect(0, 0, 150, 100)}]
    def capping(parts):
        return extract_and_measure_roof_details_and_insulation(
            path, regions=regions, mm_per_pt=MM, dominant_pitch_degrees=45.0, sloped_main_roof_m2=1.0, secondary_patio_roof_m2=None,
            total_ceiling_m2=None, roof_parts=parts)["roof_capping"]
    whole = capping([{"span_m": 15.0, "run_m": 10.0, "against_storey_above": False}])
    assert (whole["ridge_capping_lm"], whole["hip_capping_lm"]) == (5.0, pytest.approx(4 * 5 * 3 ** 0.5, abs=0.01))
    lean = capping([{"span_m": 6.0, "run_m": 5.0, "against_storey_above": True}])
    assert (lean["ridge_capping_lm"], lean["hip_capping_lm"]) == (2.0, pytest.approx(2 * 3 * 3 ** 0.5, abs=0.01))
    assert capping(None)["ridge_capping_lm"] == 5.0
