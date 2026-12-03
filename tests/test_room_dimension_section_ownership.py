"""A figured section requires its own dimensions and room ownership."""
import hashlib
import os
from pathlib import Path

import fitz
import pytest

import pb_source_cross_view_floor_correspondence_shadow as producer


def segment(x0, y0, x1, y1):
    return dict(x1=x0, y1=y0, x2=x1, y2=y1)


def section():
    # Each shaft extends three points past both of its perpendicular witnesses.
    ink = [
        segment(7, 0, 113, 0), segment(10, -5, 10, 5), segment(110, -5, 110, 5),
        segment(0, 17, 0, 223), segment(-5, 20, 5, 20), segment(-5, 220, 5, 220),
    ]
    words = [
        (50, 1, 70, 9, "1000", 0, 0, 0), (1, 110, 9, 130, "2000", 1, 0, 0),
        (40, 50, 52, 56, "WORK", 2, 0, 0), (54, 50, 65, 56, "ROOM", 2, 0, 1),
    ]
    return ink, words


def test_extended_shafts_stop_at_witnesses_and_require_label_on_one_line():
    ink, words = section()
    box = producer._crossed_dimension_box(ink, words, 1000, 2000)
    assert box == (10, 20, 110, 220)
    assert producer._box_contains_native_label(box, words, ("WORK", "ROOM"))
    split = [*words[:-1], (*words[-1][:6], 1, 1)]
    assert not producer._box_contains_native_label(box, split, ("WORK", "ROOM"))
    outside = [*words[:-2], (0, 50, 8, 56, *words[-2][4:]), words[-1]]
    assert not producer._box_contains_native_label(box, outside, ("WORK", "ROOM"))


def test_ambiguous_or_missing_witnesses_cannot_define_a_section():
    ink, words = section()
    assert producer._crossed_dimension_box(ink[:-1], words, 1000, 2000) is None
    assert producer._crossed_dimension_box(ink + [ink[0]], words, 1000, 2000) is None
    assert producer._crossed_dimension_box(ink + [segment(11, -5, 11, 5)], words, 1000, 2000) is None
    assert producer._crossed_dimension_box(ink, words + [words[0]], 1000, 2000) is None


def test_original_office_and_food_prep_witnesses_and_room_ownership():
    path = Path(os.getenv("PLANREADER_ORIGINAL_MARYBOROUGH",
                          "documents/sources/Arch_Combined_Maryborough_Service_Station.pdf"))
    if not path.is_file():
        pytest.skip("private original unavailable")
    payload = path.read_bytes()
    assert hashlib.sha256(payload).hexdigest() == producer.MARYBOROUGH_SOURCE_SHA256
    with fitz.open(stream=payload, filetype="pdf") as doc:
        plan = producer._extract_segments_from_drawings(doc[6].get_drawings())
        finish = producer._extract_segments_from_drawings(doc[10].get_drawings())
        words = doc[10].get_text("words")

    office = producer._authenticate_p11_office_dimension_witness_box(finish, words)
    food = producer._authenticate_p11_food_prep_dimension_witness_box(finish, words)
    assert office and food
    assert office[2] - office[0] == pytest.approx(143.76, abs=0.01)
    assert office[3] - office[1] == pytest.approx(202.32, abs=0.01)
    assert food[2] - food[0] == pytest.approx(186.96, abs=0.01)
    assert food[3] - food[1] == pytest.approx(228.24, abs=0.01)
    assert producer._box_contains_native_label(office, words, ("OFFICE",))
    assert not producer._box_contains_native_label(food, words, ("FOOD", "PREP"))
    shared = producer._crossed_dimension_box(finish, words, 4000, 4025)
    assert shared is not None
    assert producer._box_contains_native_label(shared, words, ("FOOD", "PREP"))
    assert producer._box_contains_native_label(shared, words, ("WASH", "UP"))
    assert not producer._box_contains_native_label(food, words, ("WASH", "UP"))
    owned = producer.recover_label_owned_figured_extent(finish, words, ("FOOD","PREP"), food, None)
    assert owned is not None
    assert owned["figured_extent_area_m2"] == 16.1
    assert {"FOOD PREP","WASH UP"} <= set(owned["native_labels_in_extent"])
    assert not owned["commercial_publishable"]


    for box, expected in [(office, True), (food, False)]:
        corr = producer.box_correspondence(
            box, lines_support=producer.build_lines(finish), lines_target=producer.build_lines(plan),
            orientation="identity", translation=(-78.0, 0.0),
        )
        assert corr["wall_bounded_on_both_sheets"] is expected

    dx, dy = 10000, -20000
    moved = [segment(s["x1"] + dx, s["y1"] + dy, s["x2"] + dx, s["y2"] + dy)
             for s in finish]
    moved_words = [(w[0] + dx, w[1] + dy, w[2] + dx, w[3] + dy, *w[4:]) for w in words]
    for resolve, original in [(producer._authenticate_p11_office_dimension_witness_box, office),
                              (producer._authenticate_p11_food_prep_dimension_witness_box, food)]:
        assert resolve(moved, moved_words) == pytest.approx(
            (original[0] + dx, original[1] + dy, original[2] + dx, original[3] + dy))

    result = producer.authenticate_maryborough_food_prep_cross_sheet_correspondence(
        document_id="test", revision_id="test", snapshot_id="test",
        source_sha256=producer.MARYBOROUGH_SOURCE_SHA256, source_bytes=payload,
        canonical_floor_id="floor", physical_room_id="room", source_room_face_record_id="face",
    )
    assert result.support_dimension_box_pdf_pts == food
    assert result.reason_codes == (producer.ROOM_LABEL_UNAVAILABLE,)
    assert not result.takeoff_eligible and not result.commercial_projection_allowed


@pytest.mark.parametrize("side_name", ("x0", "y1"))
def test_doorway_wall_coverage_retains_both_flanks_and_uses_registered_jambs(side_name):
    from dataclasses import replace

    door = producer.DoorwayTransitionEvidence(
        door_callout="D7", page_id="1", wall_side=side_name,
        schedule_page_id="3", door_width_mm=900,
        jamb_gap_support_pdf_pts=(25.0, 65.0), jamb_gap_target_pdf_pts=(35.0, 75.0),
    )
    box = (0, 0, 100, 100)
    translation = (10, 10)
    side = {"wall_side": "with_openings",
            "support_sheet": {"covered_intervals": [(0, 25), (65, 100)]},
            "target_sheet": {"covered_intervals": [(10, 110)]}}
    assert producer._doorway_wall_coverage(box, side, door, translation) == 1.0
    assert producer._doorway_wall_coverage(
        box, side, replace(door, jamb_gap_target_pdf_pts=(40, 80)), translation) is None
    side["target_sheet"]["covered_intervals"] = [(35, 110)]  # left wall absent
    assert producer._doorway_wall_coverage(box, side, door, translation) is None
    side["target_sheet"]["covered_intervals"] = [(15, 110)]  # unrelated gap survives scoring
    assert producer._doorway_wall_coverage(box, side, door, translation) < producer.SIDE_FULL


def test_wall_coverage_must_belong_to_the_same_registered_door():
    from dataclasses import replace
    from types import SimpleNamespace

    door = producer.DoorwayTransitionEvidence("D4", "2", "x1", "4", 820)
    record = SimpleNamespace(side_kinds={"x1": "with_openings"}, doorway_transitions=(door,))
    wall = producer.CrossSheetWallEquivalenceRecord("1", "2", "x1", 32, 42, 0.61,
                                                    doorway_transition=door, doorway_wall_coverage=.99)
    assert producer._wall_corresponds_at_door(wall, record)
    for changed in [dict(doorway_transition=None), dict(doorway_transition=replace(door)),
                    dict(side_name="x0"), dict(doorway_wall_coverage=.90),
                    dict(covered_interval_iou=float("nan")), dict(doorway_wall_coverage=1.1)]:
        assert not producer._wall_corresponds_at_door(replace(wall, **changed), record)


def test_original_ceiling_cannot_borrow_adjacent_room_rectangle():
    path = Path(os.getenv("PLANREADER_ORIGINAL_MARYBOROUGH",
                          "documents/sources/Arch_Combined_Maryborough_Service_Station.pdf"))
    if not path.is_file():
        pytest.skip("private original unavailable")
    payload = path.read_bytes()
    result = producer.authenticate_maryborough_food_prep_rcp_ceiling_correspondence(
        document_id="test", revision_id="test", snapshot_id="test",
        source_sha256=producer.MARYBOROUGH_SOURCE_SHA256, source_bytes=payload,
        canonical_ceiling_id="ceiling", physical_room_id="room",
        canonical_room_id="canonical", source_room_face_record_id="face",
    )
    assert result.reason_codes == (producer.ROOM_LABEL_UNAVAILABLE,)
    assert not result.takeoff_eligible and not result.commercial_projection_allowed


def test_recover_labelled_boundary_ignores_single_grid_lines():
    ink = [segment(0,0,100,0), segment(0,100,100,100),
           segment(0,0,0,100), segment(100,0,100,100),
           segment(-5,-5,105,-5), segment(-5,105,105,105),
           segment(-5,-5,-5,105), segment(105,-5,105,105),
           segment(50,0,50,100)]
    words = [(20,30,40,40,"ROOM",0,0,0)]
    lines = producer.build_lines(ink)
    assert producer._recover_labelled_section_boundary(
        words, ("ROOM",), lines, lines, (0,0)) == (0,0,100,100)
    missing = producer.build_lines(ink[:1]+ink[2:4]+ink[4:7]+ink[8:])
    assert producer._recover_labelled_section_boundary(
        words, ("ROOM",), lines, missing, (0,0)) is None


def test_nonrectangular_ring_and_registered_doorway_closure():
    from types import SimpleNamespace as N
    from dataclasses import replace
    from pb_layered_wall_doorway_room_ring_shadow import LayeredDoorwayClosure
    ring = ((0,0),(100,0),(100,40),(60,40),(60,100),(0,100))
    door = LayeredDoorwayClosure("door","swing",True,(0,5),(20,50),(1,2),(3,4))
    r = N(status=producer.EvidenceResolutionStatus.CANDIDATE, hole_count=0,
          polygon_pdf_pts=ring, edge_owner_ids=(("wall",),)*6,
          bounding_closure_ids=("door",), record_id="ring")
    result = N(rings=(r,),closures=(door,))
    words = [(10,20,20,30,"ROOM",0,0,0)]
    fn = producer.recover_source_polygon_boundary
    assert fn(result,result,words,words,("ROOM",),(0,0))["plan_ring"] == ring
    for bad in (replace(door,wall_path_indices=()),replace(door,gap_interval=(30,60))):
        assert fn(result,N(rings=(r,),closures=(bad,)),words,words,("ROOM",),(0,0)) is None
    assert fn(result,result,[(70,70,80,80,"ROOM",0,0,0)],words,("ROOM",),(0,0)) is None


def test_open_plan_labels_share_parent_without_inventing_walls():
    outer = ((0,0),(100,0),(100,80),(60,80),(60,100),(0,100))
    words = [(10,20,20,30,"FOOD",0,0,0),(21,20,35,30,"PREP",0,0,1),
             (10,60,20,70,"WASH",1,0,0),(21,60,35,70,"UP",1,0,1),
             (120,20,130,30,"OFFICE",2,0,0)]
    result = producer.classify_open_plan_room_sections(
        outer, words, (("FOOD","PREP"),("WASH","UP"),("OFFICE",)), "parent")
    assert result["parent_area_pdf_pt2"] == 9200
    assert result["additional_physical_wall_count"] == 0
    assert {x["label"] for x in result["sections"]} == {"FOOD PREP","WASH UP"}
    assert all(x["physical_room_id"] == "parent" and x["area_m2"] is None
               for x in result["sections"])
    assert producer.classify_open_plan_room_sections(
        outer, words + [(40,20,50,30,"FOOD",3,0,0),(51,20,55,30,"PREP",3,0,1)],
        (("FOOD","PREP"),("WASH","UP")), "parent") is None

def test_split_dimension_witnesses_with_opposing_native_ticks():
    ink, words = section()
    replacement = [segment(10,0,110,0), segment(10,0,10,-5),
                   segment(10,0,10,5), segment(110,0,110,-5),
                   segment(110,0,110,5),
                   segment(10,0,7,3), segment(10,0,13,-3),
                   segment(110,0,107,3), segment(110,0,113,-3)]
    # Nearby wall line must not take the place of an actual dimension tick.
    nearby = segment(11,-5,11,5)
    assert producer._crossed_dimension_box(replacement+ink[3:]+[nearby],words,1000,2000)==(10,20,110,220)
    assert producer._crossed_dimension_box(replacement[:6]+replacement[7:]+ink[3:]+[nearby],words,1000,2000) is None
