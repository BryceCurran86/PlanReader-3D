from pb_three_laurel_floor_wall_face_correspondence_shadow import (
    build_floor_to_physical_wall_candidate_receipt,
)


def outline(x0, y0, x1, y1):
    pts = [(x0,y0),(x1,y0),(x1,y1),(x0,y1),(x0,y0)]
    return {"layer": "Finish_Floor", "type": "f", "fill": (0.5,0.5,0.5),
            "items": [("l", a, b) for a,b in zip(pts,pts[1:])]}


def label(x, y):
    return [(x,y,x+5,y+2,"FOOD",1,1,0),
            (x+6,y,x+11,y+2,"PREP",1,1,1)]


def test_independent_outline_is_retained_without_measurement_authority():
    result = build_floor_to_physical_wall_candidate_receipt(
        [outline(0,0,40,40), outline(40,0,80,40)], label(5,5), "FOOD PREP")
    assert result.floor_candidate_native_path_id == 0
    assert result.total_boundary_pdf_pt == 160
    assert not result.measurement_authorized


def test_nested_finish_outlines_cannot_select_smaller_section():
    result = build_floor_to_physical_wall_candidate_receipt(
        [outline(0,0,40,40), outline(1,1,30,30)], label(5,5), "FOOD PREP")
    assert result.floor_candidate_native_path_id is None
    assert result.reason == "ambiguous_source_floor_section_boundary"


def test_duplicate_printed_labels_cannot_select_one_section():
    result = build_floor_to_physical_wall_candidate_receipt(
        [outline(0,0,40,40), outline(40,0,80,40)],
        label(5,5)+label(45,5), "FOOD PREP")
    assert result.floor_candidate_native_path_id is None
