"""Door swing closures: positives (cubic and segmented arcs), look-alike negatives, ambiguity, invariance and room closure."""
from __future__ import annotations

import math
import random

import pytest

from pb_source_door_swing_closure import (
    REASON_LEAF_BOTH_ENDS,
    REASON_NO_LEAF,
    door_swing_closures,
)
from pb_source_fabricated_wall_box_closure_runtime import (
    _visible_stroke_segments,
    run_fabricated_wall_box_closure_stage,
)
from tests.test_structural_room_region_shadow import (
    BLACK,
    T,
    build,
    partition,
    seg,
    shell,
)

K = 0.5522847498
GREY = (0.5, 0.5, 0.5)


def cubic_quarter(hinge, start, end, *, color=BLACK):
    """One cubic quarter-circle from ``start`` to ``end`` about ``hinge`` (both on the circle, 90 degrees apart)."""
    r = math.dist(hinge, start)
    # tangent at start points towards end's side, tangent at end points back towards start's side
    t0 = (end[0] - hinge[0], end[1] - hinge[1])
    t3 = (start[0] - hinge[0], start[1] - hinge[1])
    p1 = (start[0] + K * t0[0], start[1] + K * t0[1])
    p2 = (end[0] + K * t3[0], end[1] + K * t3[1])
    assert abs(math.dist(hinge, end) - r) < 1e-9
    return {"color": color, "fill": None, "width": 0.5, "items": [("c", start, p1, p2, end)]}


def segmented_quarter(hinge, start_angle_deg, radius, *, pieces=8, color=BLACK):
    """A quarter arc drawn as consecutive single-line paths (one path per chord), as some CAD exports do."""
    rows = []
    pts = [(hinge[0] + radius * math.cos(math.radians(start_angle_deg + 90.0 * k / pieces)),
            hinge[1] + radius * math.sin(math.radians(start_angle_deg + 90.0 * k / pieces))) for k in range(pieces + 1)]
    for a, b in zip(pts, pts[1:]):
        rows.append({"color": color, "fill": None, "width": 0.5, "items": [("l", a, b)]})
    return rows, pts[0], pts[-1]


HINGE = (250.0, 150.0)
R = 100.0
CLOSED = (250.0, 250.0)
OPEN = (350.0, 150.0)


def leaf(ident="leaf", a=HINGE, b=OPEN, **kw):
    return seg(ident, a[0], a[1], b[0], b[1], **kw)


def test_cubic_swing_with_leaf_closes_from_hinge_to_closed_end():
    rep = door_swing_closures([cubic_quarter(HINGE, CLOSED, OPEN)], [leaf()])
    assert len(rep.closures) == 1 and not rep.abstentions
    c = rep.closures[0]
    assert c.hinge == pytest.approx(HINGE, abs=1e-3)
    assert c.closed_end == pytest.approx(CLOSED, abs=1e-3)
    assert c.open_end == pytest.approx(OPEN, abs=1e-3)
    assert c.radius_pt == pytest.approx(R, rel=1e-3)
    assert c.leaf_primitive_ids == ("leaf",)
    assert rep.topology_only and not rep.opening_authority_granted


def test_leaf_on_the_other_end_flips_the_closed_end():
    rep = door_swing_closures([cubic_quarter(HINGE, CLOSED, OPEN)], [leaf(b=CLOSED)])
    assert rep.closures[0].closed_end == pytest.approx(OPEN, abs=1e-3)


def test_segmented_swing_is_read_like_a_cubic():
    rows, start, end = segmented_quarter(HINGE, 0.0, R)          # from OPEN (0 deg) to CLOSED (90 deg)
    rep = door_swing_closures(rows, [leaf()])
    assert len(rep.closures) == 1
    assert rep.closures[0].closed_end == pytest.approx(CLOSED, abs=1e-3)


def test_double_line_leaf_counts_and_unpainted_mask_edge_does_not():
    double = [leaf("l1", (250.0, 149.0), (350.0, 149.0)), leaf("l2", (250.0, 151.0), (350.0, 151.0))]
    rep = door_swing_closures([cubic_quarter(HINGE, CLOSED, OPEN)], double)
    assert rep.closures[0].leaf_primitive_ids == ("l1", "l2")
    mask = dict(leaf("mask", b=CLOSED), stroke=None)              # a white mask rectangle edge: no visible stroke
    rep = door_swing_closures([cubic_quarter(HINGE, CLOSED, OPEN)], [leaf(), mask])
    assert len(rep.closures) == 1 and rep.closures[0].closed_end == pytest.approx(CLOSED, abs=1e-3)


def test_no_leaf_abstains():
    rep = door_swing_closures([cubic_quarter(HINGE, CLOSED, OPEN)], [])
    assert not rep.closures and [a.reason for a in rep.abstentions] == [REASON_NO_LEAF]


def test_equal_leaves_on_both_ends_abstain():
    rep = door_swing_closures([cubic_quarter(HINGE, CLOSED, OPEN)], [leaf("a"), leaf("b", b=CLOSED)])
    assert not rep.closures and [a.reason for a in rep.abstentions] == [REASON_LEAF_BOTH_ENDS]


def test_lighter_closed_position_line_does_not_count_as_a_second_leaf():
    closed_line = leaf("closed", b=CLOSED, stroke=GREY, width=0.24)
    rep = door_swing_closures([cubic_quarter(HINGE, CLOSED, OPEN)], [leaf(width=0.96), closed_line])
    assert len(rep.closures) == 1 and rep.closures[0].leaf_primitive_ids == ("leaf",)


@pytest.mark.parametrize("bad", ["half_sweep", "not_circle", "light", "tiny", "full_circle"])
def test_look_alikes_are_not_swings(bad):
    if bad == "half_sweep":                                       # 45 degrees only
        rows, _, _ = segmented_quarter(HINGE, 0.0, R, pieces=8)
        rows = rows[:4]
    elif bad == "not_circle":                                     # an S-curve between the same ends
        rows = [{"color": BLACK, "fill": None, "items": [("c", CLOSED, (300.0, 250.0), (250.0, 150.0), OPEN)]}]
    elif bad == "light":
        rows = [cubic_quarter(HINGE, CLOSED, OPEN, color=(0.9, 0.9, 0.9))]
    elif bad == "tiny":                                           # a lettering-sized arc
        rows = [cubic_quarter((0.0, 0.0), (0.0, 2.0), (2.0, 0.0))]
    else:                                                         # a tag bubble: four quarters of one circle
        rows = [{"color": BLACK, "fill": None, "items": [
            cubic_quarter(HINGE, a, b)["items"][0]
            for a, b in ((CLOSED, OPEN), (OPEN, (250.0, 50.0)), ((250.0, 50.0), (150.0, 150.0)), ((150.0, 150.0), CLOSED))]}]
    rep = door_swing_closures(rows, [leaf(), leaf("b", b=CLOSED)])
    assert not rep.closures


def test_out_of_order_lines_are_not_assembled_into_an_arc():
    rows, _, _ = segmented_quarter(HINGE, 0.0, R)
    shuffled = rows[:]
    random.Random(3).shuffle(shuffled)
    if shuffled == rows:
        shuffled.reverse()
    assert not door_swing_closures(shuffled, [leaf()]).closures


def test_segment_order_does_not_change_the_result():
    segments = [leaf("a", (250.0, 149.0), (350.0, 149.0)), leaf("b", (250.0, 151.0), (350.0, 151.0)), seg("x", 0, 0, 10, 0)]
    first = door_swing_closures([cubic_quarter(HINGE, CLOSED, OPEN)], segments)
    for seed in range(5):
        again = segments[:]
        random.Random(seed).shuffle(again)
        assert door_swing_closures([cubic_quarter(HINGE, CLOSED, OPEN)], again) == first


# -- room closure ---------------------------------------------------------------------------------------------------------

def _t_junction_doorway():
    """A partition stub from the top wall down to y=150; the doorway runs from there to the bottom wall's face, so its far
    jamb is the face of a crossing wall, not a facing wall end."""
    bottom_face = 300.0 - T
    walls = shell() + partition(door=(150.0, bottom_face))
    hinge, closed = (250.0, 150.0), (250.0, bottom_face)
    radius = bottom_face - 150.0
    opened = (250.0 + radius, 150.0)
    swing = cubic_quarter(hinge, closed, opened)
    leaf_seg = seg("leaf", hinge[0], hinge[1], opened[0], opened[1], width=0.5)
    return walls, swing, leaf_seg


def test_swing_closes_a_t_junction_doorway_into_two_rooms():
    walls, swing, leaf_seg = _t_junction_doorway()
    ink, part, without = build(walls)
    assert len([r for r in without.regions if r.area_pt2 > 1000]) == 1          # the gap is not two facing ends: open
    closures = door_swing_closures([swing], walls + [leaf_seg]).closures
    assert len(closures) == 1
    from pb_structural_room_region_shadow import derive_structural_room_regions
    with_swing = derive_structural_room_regions(walls, ink, part, door_swings=closures)
    big = [r for r in with_swing.regions if r.area_pt2 > 1000]
    assert len(big) == 2
    assert with_swing.door_swing_closure_ids == (closures[0].closure_id,)
    assert all(closures[0].closure_id in r.closure_chord_ids for r in big)
    assert not with_swing.room_authority_granted and not with_swing.scale_authority_granted


def test_no_swing_input_leaves_regions_unchanged():
    walls, _, _ = _t_junction_doorway()
    ink, part, before = build(walls)
    from pb_structural_room_region_shadow import derive_structural_room_regions
    assert derive_structural_room_regions(walls, ink, part, door_swings=()) == before


def test_runtime_stage_reports_swing_closures():
    walls, swing, leaf_seg = _t_junction_doorway()
    closures = door_swing_closures([swing], walls + [leaf_seg]).closures
    poly = ((100.0, 100.0), (400.0, 100.0), (400.0, 300.0), (100.0, 300.0))
    plain = run_fabricated_wall_box_closure_stage(exterior_polygon_pdf_pts=poly, wall_network_segments=walls)
    closed = run_fabricated_wall_box_closure_stage(exterior_polygon_pdf_pts=poly, wall_network_segments=walls, door_swings=closures)
    assert plain.door_swing_closure_count == 0
    assert closed.door_swing_closure_count == 1
    assert closed.room_region_count > plain.room_region_count
    assert closed.to_dict()["door_swing_closure_count"] == 1
    assert not closed.measurement_authorized and not closed.commercial_publishable


def test_visible_stroke_segments_skip_fill_only_paths():
    import fitz
    a, b = fitz.Point(0, 0), fitz.Point(5, 0)
    rows = [{"color": None, "fill": (1, 1, 1), "items": [("l", a, b)]},
            {"color": BLACK, "width": 0.5, "items": [("l", a, b)]}]
    out = _visible_stroke_segments(rows)
    assert len(out) == 1 and out[0]["stroke"] == BLACK


# -- typed gaps that only link two doors' hinge jambs ----------------------------------------------------------------------

def _swing(cid, hinge, closed):
    from pb_source_door_swing_closure import DoorSwingClosure
    return DoorSwingClosure(cid, hinge, closed, (hinge[0] + 1.0, hinge[1]), 50.0, 90.0, 0, ("leaf",))


def _gap(a, b):
    from pb_structural_wall_ink_shadow import OpeningGapCandidate
    return OpeningGapCandidate(a, b, math.dist(a, b), 2.4, "pa", "pb")


def test_a_gap_across_two_facing_doors_hinges_is_a_jamb_link():
    from pb_structural_room_region_shadow import _links_two_door_hinges
    left = _swing("L", (100.0, 200.0), (100.0, 150.0))         # door in a vertical wall, closed leaf runs up
    right = _swing("R", (200.0, 200.0), (200.0, 150.0))        # facing door in the opposite wall
    assert _links_two_door_hinges(_gap((100.5, 200.0), (199.5, 200.0)), (left, right))


@pytest.mark.parametrize("case", ["along_leaf", "one_hinge", "same_door", "no_swings", "far_end"])
def test_genuine_openings_are_not_jamb_links(case):
    from pb_structural_room_region_shadow import _links_two_door_hinges
    left = _swing("L", (100.0, 200.0), (100.0, 150.0))
    right = _swing("R", (200.0, 200.0), (200.0, 150.0))
    if case == "along_leaf":                                   # the doorway itself: collinear with the closed leaf
        assert not _links_two_door_hinges(_gap((100.0, 200.0), (100.0, 150.0)), (left, right))
    elif case == "one_hinge":                                  # only one end at a hinge
        assert not _links_two_door_hinges(_gap((100.0, 200.0), (180.0, 200.0)), (left, right))
    elif case == "same_door":                                  # both ends near one door's hinge
        assert not _links_two_door_hinges(_gap((100.0, 200.0), (101.0, 200.0)), (left,))
    elif case == "no_swings":
        assert not _links_two_door_hinges(_gap((100.0, 200.0), (200.0, 200.0)), ())
    else:
        assert not _links_two_door_hinges(_gap((100.0, 200.0), (200.0, 210.0)), (left, right))


def test_jamb_link_chords_are_reported_and_not_used():
    walls, swing, leaf_seg = _t_junction_doorway()
    ink, part, base = build(walls)
    from pb_structural_room_region_shadow import derive_structural_room_regions
    report = derive_structural_room_regions(walls, ink, part, door_swings=())
    assert report.suppressed_jamb_link_chord_ids == ()
    assert report == base


# ---------------------------------------------------------------- hardening: budget, malformed paint, duplicate ids
import pb_source_door_swing_closure as swing_mod  # noqa: E402

SECOND_HINGE = (650.0, 150.0)


def _two_swings():
    drawings = [cubic_quarter(HINGE, CLOSED, OPEN), cubic_quarter(SECOND_HINGE, (650.0, 250.0), (750.0, 150.0))]
    segments = [leaf(), leaf("leaf2", SECOND_HINGE, (750.0, 150.0))]
    return drawings, segments


def test_both_swings_close_within_budget():
    rep = door_swing_closures(*_two_swings())
    assert len(rep.closures) == 2 and rep.reason_codes == ()


@pytest.mark.parametrize("name,limit", [("MAX_INPUT_PRIMITIVES", 3), ("MAX_ARC_PIECES", 1)])
def test_over_budget_input_abstains_whole_never_partially(monkeypatch, name, limit):
    monkeypatch.setattr(swing_mod, name, limit)
    rep = door_swing_closures(*_two_swings())
    assert rep.closures == () and rep.abstentions == ()
    assert rep.reason_codes == (swing_mod.REASON_INPUT_TOO_LARGE,)


@pytest.mark.parametrize("paint", [
    {"stroke": "red"}, {"stroke": (math.nan, 0.0, 0.0)}, {"stroke": (2.0, 0.0, 0.0)}, {"stroke": ()},
    {"stroke": (True, False, False)}, {"width": math.nan}, {"width": "heavy"}, {"width": -1.0}, {"width": math.inf},
])
def test_malformed_leaf_paint_is_never_a_leaf_and_never_raises(paint):
    bad = leaf()
    bad.update(paint)
    rep = door_swing_closures([cubic_quarter(HINGE, CLOSED, OPEN)], [bad])
    assert rep.closures == ()
    assert [a.reason for a in rep.abstentions] == [REASON_NO_LEAF]


def test_a_valid_dark_stroke_with_finite_width_is_a_leaf():
    good = leaf(stroke=(0.1, 0.1, 0.1), width=0.35)
    rep = door_swing_closures([cubic_quarter(HINGE, CLOSED, OPEN)], [good])
    assert [c.leaf_primitive_ids for c in rep.closures] == [("leaf",)]


@pytest.mark.parametrize("color", ["black", (math.nan, 0.0, 0.0), (0.0, -1.0, 0.0), object()])
def test_malformed_arc_colour_is_not_read_as_a_swing_and_never_raises(color):
    rep = door_swing_closures([cubic_quarter(HINGE, CLOSED, OPEN, color=color)], [leaf()])
    assert rep.closures == () and rep.abstentions == ()


def test_an_id_repeated_with_identical_geometry_and_paint_is_one_leaf():
    rep = door_swing_closures([cubic_quarter(HINGE, CLOSED, OPEN)], [leaf(), leaf()])
    assert [c.leaf_primitive_ids for c in rep.closures] == [("leaf",)] and rep.conflicting_primitive_ids == ()


@pytest.mark.parametrize("other", [
    leaf(b=(350.0, 151.5)),                       # same id, different end point
    leaf(stroke=(0.3, 0.3, 0.3), width=2.0),      # same id, different paint
])
def test_an_id_carrying_conflicting_readings_is_never_a_leaf_in_any_order(other):
    results = []
    for segments in ([leaf(), other], [other, leaf()]):
        rep = door_swing_closures([cubic_quarter(HINGE, CLOSED, OPEN)], segments)
        results.append((rep.closures, [a.reason for a in rep.abstentions], rep.conflicting_primitive_ids))
    assert results[0] == results[1]
    assert results[0][0] == () and results[0][1] == [REASON_NO_LEAF] and results[0][2] == ("leaf",)


def test_a_conflicting_id_does_not_hide_an_unrelated_valid_leaf():
    rep = door_swing_closures([cubic_quarter(HINGE, CLOSED, OPEN)],
                              [leaf("leaf2"), seg("other", 0, 0, 10, 0), seg("other", 0, 0, 20, 0)])
    assert [c.leaf_primitive_ids for c in rep.closures] == [("leaf2",)] and rep.conflicting_primitive_ids == ("other",)


def test_one_swing_drawn_twice_gives_the_same_closure_in_any_drawing_order():
    rows, start, end = segmented_quarter(HINGE, 90.0, R)
    cubic = cubic_quarter(HINGE, CLOSED, OPEN)
    a = door_swing_closures([cubic] + rows, [leaf()])
    b = door_swing_closures(rows + [cubic], [leaf()])
    assert [(c.closure_id, c.leaf_primitive_ids, c.open_end) for c in a.closures] == [
        (c.closure_id, c.leaf_primitive_ids, c.open_end) for c in b.closures]
    assert len(a.closures) == 1
# -- a swing closes a doorway only where it hangs on wall ink, and one aperture is closed once ------------------------------

def _regions_with(walls, swings, gaps=()):
    from dataclasses import replace as _replace
    from pb_structural_room_region_shadow import derive_structural_room_regions
    ink, part, _ = build(walls)
    if gaps:
        ink = _replace(ink, opening_gaps=tuple(ink.opening_gaps) + tuple(gaps))
    return derive_structural_room_regions(walls, ink, part, door_swings=swings)


def test_a_free_standing_furniture_arc_never_closes_a_room():
    walls, _, _ = _t_junction_doorway()
    table = _swing("furniture", (180.0, 200.0), (180.0, 240.0))                # mid-room: neither end touches wall ink
    report = _regions_with(walls, [table])
    assert report.unsupported_door_swing_ids == ("furniture",) and report.door_swing_closure_ids == ()
    assert [r.region_id for r in report.regions] == [r.region_id for r in _regions_with(walls, []).regions]


def test_a_swing_hung_on_the_wall_but_ending_in_free_space_does_not_close_a_room():
    walls, _, _ = _t_junction_doorway()
    half_hung = _swing("halfhung", (250.0, 150.0), (250.0, 220.0))             # hinge on the stub, closed end mid-doorway
    report = _regions_with(walls, [half_hung])
    assert report.unsupported_door_swing_ids == ("halfhung",)
    assert len([r for r in report.regions if r.area_pt2 > 1000]) == 1


def test_a_frame_offset_hinge_within_one_wall_pairing_bound_still_hangs_the_door():
    walls, _, _ = _t_junction_doorway()
    bottom_face = 300.0 - T
    offset = _swing("framed", (255.0, 150.0), (255.0, bottom_face))           # a drawn frame puts the hinge 5 pt off the stub
    report = _regions_with(walls, [offset])
    assert report.unsupported_door_swing_ids == () and report.door_swing_closure_ids == ("framed",)
    assert len([r for r in report.regions if r.area_pt2 > 1000]) == 2


def test_a_swing_and_a_typed_gap_on_one_doorway_close_it_once():
    walls, _, _ = _t_junction_doorway()
    bottom_face = 300.0 - T
    from pb_structural_room_region_shadow import chord_id
    gap = _gap((250.0, 150.0), (250.0, bottom_face))
    swing = _swing("door", (250.0, 150.0), (250.0, bottom_face))
    both = _regions_with(walls, [swing], [gap])
    gap_only = _regions_with(walls, [], [gap])
    assert both.same_aperture_swing_chords == (("door", chord_id(gap)),) and both.door_swing_closure_ids == ()
    assert [(r.region_id, r.closure_chord_ids) for r in both.regions] == [(r.region_id, r.closure_chord_ids) for r in gap_only.regions]
    assert all(chord_id(gap) in r.closure_chord_ids for r in both.regions if r.area_pt2 > 1000)


def test_a_typed_gap_across_a_different_aperture_does_not_swallow_the_swing():
    walls, _, _ = _t_junction_doorway()
    bottom_face = 300.0 - T
    swing = _swing("door", (250.0, 150.0), (250.0, bottom_face))
    elsewhere = _gap((150.0, 100.0 + T), (190.0, 100.0 + T))                    # a gap in the top wall, perpendicular
    report = _regions_with(walls, [swing], [elsewhere])
    assert report.same_aperture_swing_chords == () and report.door_swing_closure_ids == ("door",)


def test_a_leaf_over_two_separate_typed_chords_is_ambiguous_and_keeps_its_own_closure():
    walls, _, _ = _t_junction_doorway()
    bottom_face = 300.0 - T
    mid = (150.0 + bottom_face) / 2.0
    upper = _gap((250.0, 150.0), (250.0, mid - 4.0))                            # two chords, disjoint along the leaf
    lower = _gap((250.0, mid + 4.0), (250.0, bottom_face))
    swing = _swing("door", (250.0, 150.0), (250.0, bottom_face))
    report = _regions_with(walls, [swing], [upper, lower])
    assert report.ambiguous_aperture_swing_ids == ("door",) and report.same_aperture_swing_chords == ()
    assert report.door_swing_closure_ids == ("door",)                         # the real doorway stays closed by its leaf
    assert len([r for r in report.regions if r.area_pt2 > 1000]) == 2
    reordered = _regions_with(walls, [swing], [lower, upper])
    assert reordered == report


def test_chords_on_both_faces_of_one_doorway_are_one_aperture():
    walls, _, _ = _t_junction_doorway()
    bottom_face = 300.0 - T
    from pb_structural_room_region_shadow import chord_id
    near = _gap((251.0, 150.0), (251.0, bottom_face))                          # a gap typed on each face of the stub
    far = _gap((249.0, 152.0), (249.0, bottom_face - 2.0))
    swing = _swing("door", (250.0, 150.0), (250.0, bottom_face))
    report = _regions_with(walls, [swing], [near, far])
    assert report.ambiguous_aperture_swing_ids == ()
    assert report.same_aperture_swing_chords == (("door", chord_id(near)),)   # the one overlapping the leaf most
    assert report.door_swing_closure_ids == ()
    assert _regions_with(walls, [swing], [far, near]) == report
