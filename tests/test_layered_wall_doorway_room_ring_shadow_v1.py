"""Synthetic tests for the doorway-closed room ring shadow (no private source needed)."""
from __future__ import annotations

import copy
import hashlib
import math

import fitz
import pytest

from pb_layered_wall_doorway_room_ring_shadow import (
    KIND_STROKE,
    KIND_SLIDING_LEAF,
    KIND_STACKER_LEAF,
    KIND_SWING,
    LayeredRoomRingRecord,
    REASON_OPEN_EXTERIOR,
    REASON_RING_CLOSED,
    build_from_pdf_bytes,
    build_layered_wall_doorway_room_rings,
)
from pb_migration_contracts import EvidenceResolutionStatus
from pb_source_room_boundary_doorway_opening_shadow import (
    SourceRoomDoorwayOpeningSelector,
    SourceRoomOpeningCandidate,
    SourceRoomWallEdge,
    evaluate_source_room_boundary_doorway_shadow,
)

SHA = "ab" * 32
WALL = "Enclosure_WallInternal"
K = 0.5522847498


def identity(x: float, y: float) -> tuple[float, float]:
    return x, y


def _pt(tf, x, y):
    return fitz.Point(*tf(x, y))


def strip(x0, y0, x1, y1, tf=identity, layer=WALL, split=None):
    """A filled black strip as a closed four-line path (so any rigid transform stays valid)."""
    rows = []
    pieces = [(x0, y0, x1, y1)]
    if split is not None:
        if x1 - x0 >= y1 - y0:
            pieces = [(x0, y0, split, y1), (split, y0, x1, y1)]
        else:
            pieces = [(x0, y0, x1, split), (x0, split, x1, y1)]
    for ax, ay, bx, by in pieces:
        c = [(ax, ay), (bx, ay), (bx, by), (ax, by)]
        items = [("l", _pt(tf, *c[i]), _pt(tf, *c[(i + 1) % 4])) for i in range(4)]
        rows.append({"layer": layer, "fill": (0.0, 0.0, 0.0), "items": items})
    return rows


def line(a, b, tf=identity, layer=WALL):
    return {"layer": layer, "fill": None, "items": [("l", _pt(tf, *a), _pt(tf, *b))]}


def swing(centre, open_tip, closed_tip, tf=identity, layer=WALL, with_leaf=True, circular=True):
    (cx, cy), (ox, oy), (tx, ty) = centre, open_tip, closed_tip
    # controls hug the corner of the bounding square that is opposite the centre
    p2 = (ox + K * (tx - cx), oy + K * (ty - cy))
    p3 = (tx + K * (ox - cx), ty + K * (oy - cy))
    if not circular:
        p2 = (p2[0] + 3.0, p2[1] - 3.0)
        p3 = (p3[0] + 3.0, p3[1] - 3.0)
    arc = {"layer": layer, "fill": None,
           "items": [("c", _pt(tf, ox, oy), _pt(tf, *p2), _pt(tf, *p3), _pt(tf, tx, ty))]}
    rows = [arc]
    if with_leaf:
        rows.append(line(centre, open_tip, tf, layer))
    return rows


def room(tf=identity, *, door=True, window=False, layer=WALL, split_top=None, extra=()):
    """A 100 x 100 room, 2 thick walls. Right wall has a 24 wide swing door; bottom may have a window."""
    rows = []
    rows += strip(0, 0, 100, 2, tf, layer, split_top)
    left = strip(0, 2, 2, 98, tf, layer)
    rows += left
    if window:
        rows += strip(0, 98, 30, 100, tf, layer) + strip(60, 98, 100, 100, tf, layer)
        rows.append(line((30, 98), (60, 98), tf, layer))
    else:
        rows += strip(0, 98, 100, 100, tf, layer)
    if door:
        rows += strip(98, 2, 100, 40, tf, layer) + strip(98, 64, 100, 98, tf, layer)
        rows += swing((98, 40), (74, 40), (98, 64), tf, layer)
    else:
        rows += strip(98, 2, 100, 98, tf, layer)
    rows += list(extra)
    return rows


def candidates(result):
    return [r for r in result.rings if r.status is EvidenceResolutionStatus.CANDIDATE]


def bbox_size(r):
    x0, y0, x1, y1 = r.bbox_pdf_pts
    return round(x1 - x0, 3), round(y1 - y0, 3)


def test_closed_room_with_swing_door_yields_one_candidate_ring_on_the_finished_faces():
    result = build_layered_wall_doorway_room_rings(room(), source_sha256=SHA, page_index=0)
    ring = candidates(result)
    assert len(ring) == 1 and len(result.rings) == 1
    assert ring[0].bbox_pdf_pts == (2.0, 2.0, 98.0, 98.0)
    assert math.isclose(ring[0].area_pt2, 96.0 * 96.0, rel_tol=1e-6)
    assert result.reason_codes == (REASON_RING_CLOSED,)
    assert [c.kind for c in result.closures] == [KIND_SWING]
    assert ring[0].closure_edge_count == 1 and ring[0].bounding_closure_ids == (result.closures[0].closure_id,)
    # the closure is a barrier only: it carries no wall length, host or quantity
    assert ring[0].takeoff_eligible is False and ring[0].commercial_projection_allowed is False
    assert ring[0].physical_room_identity_issued is False and ring[0].metric_area_issued is False


def test_independent_existing_verifier_accepts_every_edge_as_wall_or_doorway_chord():
    result = build_layered_wall_doorway_room_rings(room(), source_sha256=SHA, page_index=0)
    ring = candidates(result)[0]
    walls = []
    for index, (ax, ay, bx, by) in enumerate([(0, 0, 100, 2), (0, 2, 2, 98), (0, 98, 100, 100), (98, 2, 100, 40), (98, 64, 100, 98)]):
        corners = [(ax, ay), (bx, ay), (bx, by), (ax, by)]
        for i in range(4):
            walls.append(SourceRoomWallEdge(f"w{index}", corners[i], corners[(i + 1) % 4]))
    selector = SourceRoomDoorwayOpeningSelector("d", "r", SHA, "s", "1", "room")
    verdict = evaluate_source_room_boundary_doorway_shadow(
        selector, polygon_pdf_pts=ring.polygon_pdf_pts, wall_edges=walls,
        opening_candidates=[SourceRoomOpeningCandidate("door", (98.0, 40.0), (98.0, 64.0))],
    )
    assert verdict.status is EvidenceResolutionStatus.CANDIDATE and verdict.unowned_edge_count == 0
    # and without the doorway chord the same polygon has an unowned edge
    bare = evaluate_source_room_boundary_doorway_shadow(
        selector, polygon_pdf_pts=ring.polygon_pdf_pts, wall_edges=walls, opening_candidates=[])
    assert bare.status is EvidenceResolutionStatus.ABSTAINED


def test_gap_without_any_door_evidence_stays_open():
    result = build_layered_wall_doorway_room_rings(room(door=False)[:0] + _open_gap_room(), source_sha256=SHA, page_index=0)
    assert result.rings == () and result.closures == ()
    assert result.status is EvidenceResolutionStatus.ABSTAINED and result.reason_codes == (REASON_OPEN_EXTERIOR,)


def test_unclosed_source_collinear_gap_reports_native_owner_witness_without_publication():
    rows = _open_gap_room()
    result = build_layered_wall_doorway_room_rings(
        rows, source_sha256=SHA, page_index=0,
    )
    evidence = [
        w for w in result.unresolved_gap_witnesses
        if w["horizontal"] is False
        and w["gap_interval_pdf_pts"] == (40.0, 64.0)
    ]
    assert len(evidence) == 1
    witness = evidence[0]
    assert set(witness["adjacent_wall_native_path_indices"]) == {3, 4}
    assert witness["left_wall_native_path_indices"] == (3,)
    assert witness["right_wall_native_path_indices"] == (4,)
    assert witness["source_path_side_partition_proven"] is True
    assert witness["physical_wall_authenticated"] is False
    assert witness["opening_authenticated"] is False
    assert witness["can_issue_area"] is False
    assert witness["topology_only"] is True
    assert result.rings == () and result.closures == ()
    assert result.unresolved_gap_witness_count >= 1
    assert result.unresolved_gap_witnesses == build_layered_wall_doorway_room_rings(
        rows, source_sha256=SHA, page_index=0,
    ).unresolved_gap_witnesses


def test_authenticated_swing_gap_does_not_appear_as_unresolved_witness():
    result = build_layered_wall_doorway_room_rings(
        room(), source_sha256=SHA, page_index=0,
    )
    assert not any(
        w["gap_interval_pdf_pts"] == (40.0, 64.0)
        and w["horizontal"] is False
        for w in result.unresolved_gap_witnesses
    )
    assert result.closures and result.rings


def _open_gap_room(tf=identity):
    rows = strip(0, 0, 100, 2, tf) + strip(0, 2, 2, 98, tf) + strip(0, 98, 100, 100, tf)
    rows += strip(98, 2, 100, 40, tf) + strip(98, 64, 100, 98, tf)  # a gap and no swing, no stroke
    return rows


def test_window_gap_is_closed_only_by_a_source_stroke_that_spans_it_end_to_end():
    closed = build_layered_wall_doorway_room_rings(room(window=True), source_sha256=SHA, page_index=0)
    assert len(candidates(closed)) == 1
    assert sorted(c.kind for c in closed.closures) == sorted([KIND_SWING, KIND_STROKE])
    # a stroke that stops short of one jamb is not a closure
    short = room(window=True)
    short = [r for r in short if r["items"][0][0] != "l" or r["fill"] is not None or r["items"][0][1] != fitz.Point(30, 98)]
    short.append(line((30, 98), (55, 98)))
    open_result = build_layered_wall_doorway_room_rings(short, source_sha256=SHA, page_index=0)
    assert candidates(open_result) == []
    # nor one that starts inside the gap instead of at the other jamb
    other = [r for r in room(window=True) if r["items"][0][0] != "l" or r["fill"] is not None or r["items"][0][1] != fitz.Point(30, 98)]
    other.append(line((35, 98), (60, 98)))
    assert candidates(build_layered_wall_doorway_room_rings(other, source_sha256=SHA, page_index=0)) == []


def test_look_alike_swing_symbols_never_close_a_gap():
    for kwargs in ({"with_leaf": False}, {"circular": False}):
        rows = _open_gap_room() + swing((98, 40), (74, 40), (98, 64), **kwargs)
        result = build_layered_wall_doorway_room_rings(rows, source_sha256=SHA, page_index=0)
        assert candidates(result) == [] and result.closures == ()
    # a complete swing symbol that sits in the middle of the room, away from any wall gap
    floating = room(door=False) + swing((40, 40), (16, 40), (40, 64))
    result = build_layered_wall_doorway_room_rings(floating, source_sha256=SHA, page_index=0)
    assert result.unplaced_swing_count == 1 and result.closures == ()


def test_two_swings_competing_for_one_gap_close_nothing():
    rows = _open_gap_room() + swing((98, 40), (74, 40), (98, 64)) + swing((98, 64), (74, 64), (98, 40))
    result = build_layered_wall_doorway_room_rings(rows, source_sha256=SHA, page_index=0)
    assert result.ambiguous_swing_count == 2 and result.closures == ()
    assert candidates(result) == []


def test_only_explicit_wall_layers_count():
    result = build_layered_wall_doorway_room_rings(room(layer="Interior_Joinery"), source_sha256=SHA, page_index=0)
    assert result.rings == () and result.wall_strip_count == 0
    assert result.status is EvidenceResolutionStatus.ABSTAINED
    finish = build_layered_wall_doorway_room_rings(room(layer="Finish_WallTiles"), source_sha256=SHA, page_index=0)
    assert finish.wall_strip_count == 0  # a wall FINISH layer is not a wall


def test_hairline_gap_between_wall_pieces_is_a_sliver_not_a_room():
    rows = strip(0, 0, 100, 2) + strip(0, 2.3, 100, 4.3)  # two bands 0.3 apart
    rows += strip(0, 4.3, 2, 98) + strip(98, 4.3, 100, 98) + strip(0, 98, 100, 100)
    result = build_layered_wall_doorway_room_rings(rows, source_sha256=SHA, page_index=0)
    assert result.sliver_region_count >= 1
    assert all(bbox_size(r)[1] > 1.0 for r in result.rings)


def test_jamb_cap_across_a_wall_end_is_part_of_that_wall_not_an_interruption():
    # a 0.28 thick cap drawn across the end of the left wall, as CAD exports do at window jambs
    rows = strip(0, 0, 100, 2) + strip(0, 2, 2, 90) + strip(0, 90, 2, 90.28) + strip(0, 98, 100, 100) + strip(98, 2, 100, 98)
    rows += strip(0, 90.28, 2, 98)
    result = build_layered_wall_doorway_room_rings(rows, source_sha256=SHA, page_index=0)
    assert len(candidates(result)) == 1 and result.unresolved_gap_count == 0


def _signature(result):
    return (
        sorted((tuple(round(v, 2) for v in r.bbox_pdf_pts), r.status.value, len(r.polygon_pdf_pts)) for r in result.rings),
        sorted(c.kind for c in result.closures),
        result.unresolved_gap_count,
    )


def _normalised(result, dx=0.0, dy=0.0, scale=1.0):
    return sorted(round(r.area_pt2 / (scale * scale), 2) for r in result.rings)


@pytest.mark.parametrize("name,tf,scale", [
    ("translation", lambda x, y: (x + 317.25, y - 88.5), 1.0),
    ("rotation90", lambda x, y: (-y + 500.0, x + 40.0), 1.0),
    ("scale2", lambda x, y: (2 * x, 2 * y), 2.0),
])
def test_rigid_and_uniform_scale_transforms_preserve_the_structure(name, tf, scale):
    base = build_layered_wall_doorway_room_rings(room(window=True), source_sha256=SHA, page_index=0)
    moved = build_layered_wall_doorway_room_rings(room(tf, window=True), source_sha256=SHA, page_index=0)
    assert [r.status for r in moved.rings] == [r.status for r in base.rings]
    assert sorted(c.kind for c in moved.closures) == sorted(c.kind for c in base.closures)
    assert _normalised(moved, scale=scale) == _normalised(base)
    assert len(candidates(moved)) == 1


def test_splitting_a_wall_strip_does_not_change_the_ring():
    base = build_layered_wall_doorway_room_rings(room(), source_sha256=SHA, page_index=0)
    split = build_layered_wall_doorway_room_rings(room(split_top=37.0), source_sha256=SHA, page_index=0)
    assert [r.bbox_pdf_pts for r in split.rings] == [r.bbox_pdf_pts for r in base.rings]
    assert _normalised(split) == _normalised(base)


def test_input_order_does_not_change_the_geometry():
    rows = room(window=True)
    forward = build_layered_wall_doorway_room_rings(rows, source_sha256=SHA, page_index=0)
    backward = build_layered_wall_doorway_room_rings(list(reversed(rows)), source_sha256=SHA, page_index=0)
    assert _signature(forward) == _signature(backward)


def test_unrelated_far_content_and_extra_frame_do_not_change_the_room():
    base = build_layered_wall_doorway_room_rings(room(), source_sha256=SHA, page_index=0)
    far = strip(1000, 1000, 1100, 1002) + strip(1000, 1098, 1100, 1100) + strip(1000, 1002, 1002, 1098)
    noisy = build_layered_wall_doorway_room_rings(room(extra=far), source_sha256=SHA, page_index=0)
    assert [r.bbox_pdf_pts for r in noisy.rings if r.status is EvidenceResolutionStatus.CANDIDATE][0] == base.rings[0].bbox_pdf_pts
    assert math.isclose(candidates(noisy)[0].area_pt2, base.rings[0].area_pt2, rel_tol=1e-9)


def test_two_rooms_sharing_a_door_are_two_separate_rings():
    rows = room() + strip(100, 0, 200, 2) + strip(100, 98, 200, 100) + strip(198, 2, 200, 98)
    # the shared wall is the first room's right wall (with its swing door); close the second room's own gaps
    result = build_layered_wall_doorway_room_rings(rows, source_sha256=SHA, page_index=0)
    boxes = sorted(r.bbox_pdf_pts for r in candidates(result))
    assert boxes == [(2.0, 2.0, 98.0, 98.0), (100.0, 2.0, 198.0, 98.0)]


def _notched_vertical_wall(x0, y0, x1, y1, notch_lo, notch_hi, inset=0.6):
    """8-line U-notch on the +x face: CAD wall with a door/slider pocket, not a rectangle."""
    pts = [
        (x0, y1), (x0, y0), (x1, y0), (x1, notch_lo),
        (x1 - inset, notch_lo), (x1 - inset, notch_hi),
        (x1, notch_hi), (x1, y1),
    ]
    items = [("l", fitz.Point(*pts[i]), fitz.Point(*pts[(i + 1) % 8])) for i in range(8)]
    return [{"layer": WALL, "fill": (0.0, 0.0, 0.0), "items": items}]


def _white_frame(x0, y0, x1, y1):
    c = [(x0, y0), (x1, y0), (x1, y1), (x0, y1)]
    items = [("l", fitz.Point(*c[i]), fitz.Point(*c[(i + 1) % 4])) for i in range(4)]
    return [{"layer": WALL, "fill": (1.0, 1.0, 1.0), "items": items}]


def test_notched_host_wall_with_swing_splits_two_rooms():
    rows = strip(0, 0, 200, 2) + strip(0, 98, 200, 100) + strip(0, 2, 2, 98) + strip(198, 2, 200, 98)
    rows += _notched_vertical_wall(98, 2, 100, 40, 10, 30)
    rows += _notched_vertical_wall(98, 64, 100, 98, 74, 90)
    rows += swing((98, 40), (74, 40), (98, 64))
    result = build_layered_wall_doorway_room_rings(rows, source_sha256=SHA, page_index=0)
    boxes = sorted(r.bbox_pdf_pts for r in candidates(result))
    assert len(boxes) == 2
    assert boxes[0][2] <= 100.5 and boxes[1][0] >= 97.5
    assert KIND_SWING in {c.kind for c in result.closures}


def test_corner_hinged_swing_splits_two_rooms():
    rows = strip(0, 0, 200, 2) + strip(0, 98, 200, 100) + strip(0, 2, 2, 98) + strip(198, 2, 200, 98)
    rows += strip(98, 40, 100, 98)
    rows += swing((98, 2.4), (60.4, 2.4), (98, 40.0))
    result = build_layered_wall_doorway_room_rings(rows, source_sha256=SHA, page_index=0)
    boxes = sorted(r.bbox_pdf_pts for r in candidates(result))
    assert len(boxes) == 2
    assert KIND_SWING in {c.kind for c in result.closures}


def test_notched_host_wall_without_door_evidence_does_not_invent_a_partition():
    rows = strip(0, 0, 200, 2) + strip(0, 98, 200, 100) + strip(0, 2, 2, 98) + strip(198, 2, 200, 98)
    rows += _notched_vertical_wall(98, 2, 100, 40, 10, 30)
    rows += _notched_vertical_wall(98, 64, 100, 98, 74, 90)
    result = build_layered_wall_doorway_room_rings(rows, source_sha256=SHA, page_index=0)
    assert len(candidates(result)) == 1
    assert result.closures == ()


def test_white_frames_at_both_ends_of_an_opening_split_two_rooms():
    rows = strip(0, 0, 200, 2) + strip(0, 98, 200, 100) + strip(0, 2, 2, 98) + strip(198, 2, 200, 98)
    rows += strip(98, 2, 100, 40) + strip(98, 64, 100, 98)
    rows += _white_frame(98, 39.2, 100, 40.0) + _white_frame(98, 64.0, 100, 64.8)
    # CAD often draws both faces of one jamb as two white boxes.
    rows += _white_frame(98.2, 39.2, 99.8, 40.0)
    result = build_layered_wall_doorway_room_rings(
        rows, source_sha256=SHA, page_index=0, dark_painted_wall_source=True,
    )
    boxes = sorted(r.bbox_pdf_pts for r in candidates(result))
    assert len(boxes) == 2
    assert KIND_STROKE in {c.kind for c in result.closures}


def test_mixed_width_jambs_on_a_notched_wall_split_two_rooms():
    """Cavity slider: full-thickness jamb at one end, two face-caps at the other.

    The host is a notched fill, so run-gaps never see the opening. A long white
    infill in the opening is glazing, not a third jamb.
    """
    rows = strip(0, 0, 200, 2) + strip(0, 98, 200, 100) + strip(0, 2, 2, 98) + strip(198, 2, 200, 98)
    rows += _notched_vertical_wall(98, 2, 100, 40, 10, 30)
    rows += _notched_vertical_wall(98, 64, 100, 98, 74, 90)
    rows += _white_frame(98, 39.2, 100, 40.0)
    rows += _white_frame(98, 64.0, 98.7, 64.8)
    rows += _white_frame(99.3, 64.0, 100, 64.8)
    rows += _white_frame(98.2, 44.0, 98.8, 60.0)
    result = build_layered_wall_doorway_room_rings(
        rows, source_sha256=SHA, page_index=0, dark_painted_wall_source=True,
    )
    boxes = sorted(r.bbox_pdf_pts for r in candidates(result))
    assert len(boxes) == 2
    assert boxes[0][2] <= 100.5 and boxes[1][0] >= 97.5
    assert KIND_STROKE in {c.kind for c in result.closures}
    off = build_layered_wall_doorway_room_rings(rows, source_sha256=SHA, page_index=0)
    assert len(candidates(off)) == 1


def test_long_white_infill_alone_does_not_invent_a_jamb_opening():
    rows = strip(0, 0, 200, 2) + strip(0, 98, 200, 100) + strip(0, 2, 2, 98) + strip(198, 2, 200, 98)
    rows += _notched_vertical_wall(98, 2, 100, 40, 10, 30)
    rows += _notched_vertical_wall(98, 64, 100, 98, 74, 90)
    rows += _white_frame(98.2, 44.0, 98.8, 60.0)
    result = build_layered_wall_doorway_room_rings(
        rows, source_sha256=SHA, page_index=0, dark_painted_wall_source=True,
    )
    assert len(candidates(result)) == 1
    assert result.closures == ()


def test_deterministic_replay_and_stable_ids():
    first = build_layered_wall_doorway_room_rings(room(window=True), source_sha256=SHA, page_index=3)
    second = build_layered_wall_doorway_room_rings(room(window=True), source_sha256=SHA, page_index=3)
    assert first == second
    assert [r.record_id for r in first.rings] == [r.record_id for r in second.rings]
    other_page = build_layered_wall_doorway_room_rings(room(window=True), source_sha256=SHA, page_index=4)
    assert other_page.rings[0].record_id != first.rings[0].record_id


def test_inputs_are_not_mutated():
    rows = room(window=True)
    before = copy.deepcopy([(r["layer"], r["fill"], [tuple(map(str, it)) for it in r["items"]]) for r in rows])
    build_layered_wall_doorway_room_rings(rows, source_sha256=SHA, page_index=0)
    after = [(r["layer"], r["fill"], [tuple(map(str, it)) for it in r["items"]]) for r in rows]
    assert before == after


def test_records_are_producer_owned_and_inputs_are_validated():
    with pytest.raises(TypeError):
        LayeredRoomRingRecord("x", SHA, 0, (), 0, 0.0, (0, 0, 0, 0), 0, 0, (), (), EvidenceResolutionStatus.CANDIDATE, ())
    with pytest.raises(ValueError):
        build_layered_wall_doorway_room_rings(room(), source_sha256="XYZ", page_index=0)
    with pytest.raises(ValueError):
        build_layered_wall_doorway_room_rings(room(), source_sha256=SHA, page_index=-1)


def test_pdf_bytes_entry_point_refuses_a_digest_that_does_not_match_the_bytes():
    document = fitz.open()
    page = document.new_page(width=200, height=200)
    page.draw_rect(fitz.Rect(10, 10, 100, 12), color=None, fill=(0, 0, 0))
    data = document.tobytes()
    document.close()
    wrong = build_from_pdf_bytes(data, source_sha256=SHA, page_index=0)
    assert wrong.status is EvidenceResolutionStatus.ABSTAINED and wrong.rings == ()
    right = build_from_pdf_bytes(data, source_sha256=hashlib.sha256(data).hexdigest(), page_index=0)
    assert right.rings == ()  # an unlayered PDF has no explicit wall layer: nothing is claimed


def test_thin_lining_strips_bordering_a_wall_on_one_side_are_not_an_interruption():
    # thin lining pieces at both ends of the bottom face, backed by a continuous wall band below
    rows = strip(0, 0, 100, 2) + strip(0, 2, 2, 98) + strip(98, 2, 100, 98) + strip(0, 98, 100, 100)
    rows += strip(2, 97.72, 30, 98) + strip(70, 97.72, 98, 98)
    result = build_layered_wall_doorway_room_rings(rows, source_sha256=SHA, page_index=0)
    assert len(candidates(result)) == 1 and result.unresolved_gap_count == 0


def test_jamb_caps_at_wall_ends_beside_a_closed_window_do_not_open_the_ring():
    rows = strip(0, 0, 100, 2) + strip(0, 2, 2, 97.72) + strip(0, 97.72, 2, 98)
    rows += strip(98, 2, 100, 40) + strip(98, 64, 100, 97.72) + strip(98, 97.72, 100, 98)
    rows += swing((98, 40), (74, 40), (98, 64))
    rows += strip(0, 98, 30, 100) + strip(60, 98, 100, 100) + [line((30, 98), (60, 98))]
    result = build_layered_wall_doorway_room_rings(rows, source_sha256=SHA, page_index=0)
    assert len(candidates(result)) == 1 and result.unresolved_gap_count == 0


def test_a_free_standing_return_inside_the_room_does_not_open_it():
    # a short wall return hanging into the room leaves a free band interval beside it; that is
    # not a cut wall, so the ring must stay a candidate and the return is a notch in the polygon
    rows = room() + strip(40, 2, 42, 30)
    result = build_layered_wall_doorway_room_rings(rows, source_sha256=SHA, page_index=0)
    ring = candidates(result)
    assert len(ring) == 1 and ring[0].area_pt2 < 96.0 * 96.0
    assert math.isclose(ring[0].area_pt2, 96.0 * 96.0 - 2.0 * 28.0, rel_tol=1e-6)


@pytest.mark.parametrize("tf", [identity, lambda x, y: (-y + 500.0, x + 40.0)], ids=["vertical_gap", "horizontal_gap"])
def test_swing_symbol_wider_than_the_gap_or_off_the_wall_line_closes_nothing(tf):
    too_wide = _open_gap_room(tf) + swing((98, 40), (58, 40), (98, 80), tf)  # closed segment runs past the jamb
    far_from_wall = _open_gap_room(tf) + swing((60, 40), (36, 40), (60, 64), tf)  # same line, 38 away from the wall
    for rows in (too_wide, far_from_wall):
        result = build_layered_wall_doorway_room_rings(rows, source_sha256=SHA, page_index=0)
        assert result.closures == () and result.unplaced_swing_count == 1
        assert candidates(result) == []


def test_a_wall_piece_bridging_part_of_the_band_keeps_the_wall_continuous():
    rows = strip(0, 0, 40, 2) + strip(60, 0, 100, 2) + strip(40, 1, 60, 2)  # a thinner section between two runs
    rows += strip(0, 2, 2, 98) + strip(98, 2, 100, 98) + strip(0, 98, 100, 100)
    result = build_layered_wall_doorway_room_rings(rows, source_sha256=SHA, page_index=0)
    assert len(candidates(result)) == 1 and result.unresolved_gap_count == 0


@pytest.mark.parametrize("seed", [0, 5])
def test_ring_polygons_are_simple_rings_for_downstream_room_area_code(seed):
    # CAD float noise (3e-5 pt) where wall returns and caps meet used to leave repeated vertices
    # (one across the closing edge, one inside the walk), which makes pb_room_area_quantity treat the
    # ring as unusable and every such ring a "duplicate face"
    import random

    from pb_room_area_quantity import _original_pdf_ring

    rnd = random.Random(seed)

    def j():
        return rnd.uniform(-3e-5, 3e-5)

    extra = (strip(40 + j(), 2 + j(), 42 + j(), 30 + j()) + strip(40 + j(), 28 + j(), 44.4 + j(), 30 + j())
             + strip(42 + j(), 10 + j(), 43 + j(), 12 + j()) + strip(41 + j(), 20 + j(), 46 + j(), 22 + j()))
    ring = candidates(build_layered_wall_doorway_room_rings(room() + extra, source_sha256=SHA, page_index=0))[0]
    points = ring.polygon_pdf_pts
    assert all(points[i] != points[(i + 1) % len(points)] for i in range(len(points)))
    assert len(set(points)) == len(points)
    assert _original_pdf_ring(points) is not None


def white_box(x0, y0, x1, y1, tf=identity, layer=WALL, fill=(1.0, 1.0, 1.0)):
    c = [(x0, y0), (x1, y0), (x1, y1), (x0, y1)]
    items = [("l", _pt(tf, *c[i]), _pt(tf, *c[(i + 1) % 4])) for i in range(4)]
    return {"layer": layer, "fill": fill, "items": items}


def robe_room(tf=identity, *, frame_lo=True, frame_hi=True, leaves=2, leaf_layer=WALL, leaf2_start=70.0,
              leaf1_end=71.0, leaf_perp=30.2, extra=(), occlude=False, leaf1_start=45.5, leaf2_end=92.9,
              frame_fill=(1.0, 1.0, 1.0), duplicate_frame=False, second_frame_source=False):
    """The 100 x 100 room plus a wall return (stub) hanging from the top wall and a wardrobe front: two end
    blocks on a band y 28..30 with a 49.6 wide opening (x 44.4..94) holding a frame box at each end and two
    overlapping sliding leaves between them."""
    rows = room(tf) + strip(40, 2, 42, 30, tf) + strip(40, 28, 44.4, 30, tf) + strip(94, 28, 98, 30, tf)
    if frame_lo:
        rows.append(white_box(44.4, 27.72, 45.5, 30.28, tf, fill=frame_fill))
    if frame_hi:
        rows.append(white_box(92.9, 27.72, 94.0, 30.28, tf, fill=frame_fill))
    if duplicate_frame:
        rows.append(white_box(92.9, 27.72, 94.0, 30.28, tf, fill=frame_fill))
    if second_frame_source:
        # a second, narrower frame box ending at the same jamb: two sources for one end, and it hides nothing
        rows.append(white_box(93.8, 27.72, 94.0, 30.28, tf, fill=frame_fill))
    if leaves >= 1:
        rows.append(line((leaf1_start, 28.0), (leaf1_end, 28.0), tf, leaf_layer))
    if leaves >= 2:
        rows.append(line((leaf2_start, leaf_perp), (leaf2_end, leaf_perp), tf, leaf_layer))
    if leaves >= 3:
        rows.append(line((60.0, 28.1), (80.0, 28.1), tf, leaf_layer))  # a third stroke: not the sliding pair
    rows += list(extra)
    if occlude:
        rows.append(white_box(55.0, 27.0, 60.0, 31.0, tf, "Finish_Floor"))  # painted later, hides leaf one
    return rows


def sliding(rows, **kw):
    return build_layered_wall_doorway_room_rings(rows, source_sha256=SHA, page_index=0, sliding_leaf_frame_closure=True, **kw)


def test_two_frames_and_two_overlapping_leaves_close_the_opening_only_under_their_own_control_and_split_the_alcove():
    on = sliding(robe_room())
    assert sorted(c.kind for c in on.closures) == sorted([KIND_SWING, KIND_SLIDING_LEAF])
    assert sorted(r.bbox_pdf_pts for r in candidates(on)) == [(2.0, 2.0, 98.0, 98.0), (42.0, 2.0, 98.0, 28.0)]
    assert on.unresolved_gap_count == 0
    off = build_layered_wall_doorway_room_rings(robe_room(), source_sha256=SHA, page_index=0)
    assert KIND_SLIDING_LEAF not in {c.kind for c in off.closures} and candidates(off) == []
    with pytest.raises(ValueError):
        build_layered_wall_doorway_room_rings(robe_room(), source_sha256=SHA, page_index=0, sliding_leaf_frame_closure=1)


@pytest.mark.parametrize("defect", [
    {"frame_lo": False},               # a frame is missing
    {"frame_hi": False},
    {"leaves": 1},                     # a leaf is missing
    {"leaves": 3},                     # an extra stroke: one-to-many, not the pair
    {"leaf2_start": 71.5},             # a hole between the leaves (shifted leaf)
    {"leaf1_end": 70.0},               # the leaves touch but do not overlap
    {"leaf_layer": "Interior_Joinery"},  # wrong layer
    {"leaf_perp": 33.0},               # farther than one wall thickness from the band
    {"occlude": True},                 # painted over by a later opaque fill
    {"leaf1_start": 47.0},             # the first leaf stops short of its frame
    {"leaf2_end": 90.0},               # the second leaf stops short of its frame
    {"duplicate_frame": True},         # a frame drawn twice: not one frame source
    {"second_frame_source": True},     # two frame sources at one end, neither hiding the other
    {"frame_fill": (0.5, 0.5, 0.5)},   # not a white frame box
])
def test_every_defect_in_the_sliding_leaf_evidence_abstains(defect):
    result = sliding(robe_room(**defect))
    assert KIND_SLIDING_LEAF not in {c.kind for c in result.closures}
    assert candidates(result) == []  # the interruption stays open, so no ring closes


def test_a_duplicated_leaf_or_a_competing_doorway_in_the_same_interruption_abstains():
    duplicate_leaf = robe_room(extra=[line((70.0, 30.2), (92.9, 30.2))])  # the second leaf drawn twice
    assert KIND_SLIDING_LEAF not in {c.kind for c in sliding(duplicate_leaf).closures}
    # a swing doorway whose closed-door segment lies in the same interruption: two doorway claims, none chosen
    competing = robe_room(extra=swing((46.0, 29.0), (46.0, 5.0), (70.0, 29.0)))
    result = sliding(competing)
    assert KIND_SLIDING_LEAF not in {c.kind for c in result.closures}
    assert [c.kind for c in result.closures] == [KIND_SWING]  # only the room's own door stays closed
    assert candidates(result) == []


def test_one_stroke_cannot_evidence_two_openings():
    def wall_and_frames(shared):
        rows = strip(40, 28, 44.4, 30) + strip(74, 28, 78, 30) + strip(108, 28, 112, 30)
        rows += [white_box(44.4, 27.72, 45.5, 30.28), white_box(72.9, 27.72, 74.0, 30.28),
                 white_box(78.0, 27.72, 79.1, 30.28), white_box(106.9, 27.72, 108.0, 30.28)]
        rows += [line((45.5, 28.0), (60.5, 28.0)), line((99.0, 28.0), (106.9, 28.0))]
        if shared:
            rows.append(line((59.5, 30.2), (100.0, 30.2)))  # one long stroke across both openings
        else:
            rows += [line((59.5, 30.2), (72.9, 30.2)), line((79.1, 30.2), (100.0, 30.2))]
        return rows

    separate = sliding(wall_and_frames(False))
    assert [c.kind for c in separate.closures] == [KIND_SLIDING_LEAF, KIND_SLIDING_LEAF]
    assert sliding(wall_and_frames(True)).closures == ()


def test_sliding_closure_is_invariant_to_rigid_motion_and_never_a_wall():
    base = sliding(robe_room())
    rotated = sliding(robe_room(lambda x, y: (-y + 500.0, x + 40.0)))
    moved = sliding(robe_room(lambda x, y: (x + 317.25, y - 88.5)))
    for other in (rotated, moved):
        assert sorted(c.kind for c in other.closures) == sorted(c.kind for c in base.closures)
        assert sorted(round(r.area_pt2, 2) for r in candidates(other)) == sorted(round(r.area_pt2, 2) for r in candidates(base))
    chord_owners = {o for r in candidates(base) for owners in r.edge_owner_ids for o in owners if "closure" in o}
    assert chord_owners  # the chord exists as a typed owner of ring edges, never as a wall strip id
    assert not any(o.startswith("layered_wall_") for o in chord_owners)


def polygon_row(points, tf=identity, layer=WALL):
    items = [("l", _pt(tf, *points[i]), _pt(tf, *points[(i + 1) % len(points)])) for i in range(len(points))]
    return {"layer": layer, "fill": (0.0, 0.0, 0.0), "items": items}


def real_like_robe_room(tf=identity, *, right_block=True, right_thickness=2.0, middle_ink=False, middle_frame=False,
                        left_thickness=2.0, side_wall=False, frame_fill=(1.0, 1.0, 1.0), leaf2_y=30.2):
    """A wardrobe whose end pieces are NOT recognised wall strips: a chamfered black block on the stub side
    and a narrow vertical-shaped block at the wall side. The opening runs x 44.4..96.86 on the band y 28..30."""
    rows = room(tf) + strip(40, 2, 42, 30, tf)
    rows.append(polygon_row([(40, 28 + left_thickness), (42, 28), (44.4, 28), (44.4, 28 + left_thickness)], tf))  # ~77% of its bbox: not a strip
    if right_block:
        # a chamfered block against the right wall (fills ~77% of its bbox: not a strip either)
        rows.append(polygon_row([(96.86, 28), (98, 28), (99, 28 + right_thickness), (96.86, 28 + right_thickness)], tf))
    rows += [white_box(44.4, 27.72, 45.5, 30.28, tf, fill=frame_fill), white_box(95.76, 27.72, 96.86, 30.28, tf, fill=frame_fill)]
    rows += [line((45.5, 28.0), (71.0, 28.0), tf), line((70.0, leaf2_y), (95.76, leaf2_y), tf)]
    if middle_ink:
        rows += strip(60, 28, 62, 30, tf)
    if middle_frame:
        rows.append(white_box(60.0, 27.72, 61.1, 30.28, tf))
    if side_wall:
        rows += strip(46, 26, 96, 27.95, tf)  # a wall continuing along the band's alcove side across the opening
    return rows


def test_a_wardrobe_with_chamfered_and_narrow_end_blocks_is_found_from_its_frames():
    on = sliding(real_like_robe_room())
    assert KIND_SLIDING_LEAF in {c.kind for c in on.closures}
    assert sorted(r.bbox_pdf_pts for r in candidates(on))[0] == (2.0, 2.0, 98.0, 98.0) or len(candidates(on)) == 2
    off = build_layered_wall_doorway_room_rings(real_like_robe_room(), source_sha256=SHA, page_index=0)
    assert KIND_SLIDING_LEAF not in {c.kind for c in off.closures}
    rotated = sliding(real_like_robe_room(lambda x, y: (-y + 500.0, x + 40.0)))
    assert sorted(c.kind for c in rotated.closures) == sorted(c.kind for c in on.closures)
    assert sorted(round(r.area_pt2, 2) for r in candidates(rotated)) == sorted(round(r.area_pt2, 2) for r in candidates(on))


def test_frame_anchored_opening_needs_black_ink_of_one_thickness_at_both_ends_and_a_free_interval():
    assert KIND_SLIDING_LEAF not in {c.kind for c in sliding(real_like_robe_room(right_block=False)).closures}  # no ink at one end
    assert KIND_SLIDING_LEAF not in {c.kind for c in sliding(real_like_robe_room(right_thickness=2.4)).closures}  # unequal band thickness
    assert KIND_SLIDING_LEAF not in {c.kind for c in sliding(real_like_robe_room(middle_ink=True)).closures}  # ink inside the opening
    assert KIND_SLIDING_LEAF not in {c.kind for c in sliding(real_like_robe_room(middle_frame=True)).closures}  # a frame between: not one opening


def test_frame_anchored_opening_abstains_for_thin_end_ink_a_continuing_wall_and_non_white_frames():
    assert KIND_SLIDING_LEAF in {c.kind for c in sliding(real_like_robe_room()).closures}
    thin = real_like_robe_room(left_thickness=0.4, right_thickness=0.4, leaf2_y=28.3)  # ink at both ends, but a sliver, not the wall
    assert KIND_SLIDING_LEAF not in {c.kind for c in sliding(thin).closures}
    assert KIND_SLIDING_LEAF not in {c.kind for c in sliding(real_like_robe_room(side_wall=True)).closures}
    assert KIND_SLIDING_LEAF not in {c.kind for c in sliding(real_like_robe_room(frame_fill=(0.5, 0.5, 0.5))).closures}


def _cavity_wall_two_rooms():
    """Two rooms sharing a cavity wall: lining caps, face strokes, a core that does not back the lining.

    The 0.4 pt cavity beside each lining leaves both sides of the lining band free, so a face
    stroke would otherwise be stored as a doorway chord of the whole room.
    """
    rows = strip(0, 0, 200, 2) + strip(0, 98, 200, 100) + strip(0, 2, 2, 98) + strip(198, 2, 200, 98)
    rows += strip(99.5, 2, 100.5, 98)
    rows += strip(98, 2, 99.1, 12) + strip(98, 88, 99.1, 98)
    rows += strip(100.9, 2, 102, 12) + strip(100.9, 88, 102, 98)
    rows.append(line((98, 12), (98, 88)))
    rows.append(line((102, 12), (102, 88)))
    return rows


def test_lining_face_stroke_is_a_wall_not_a_doorway():
    result = build_layered_wall_doorway_room_rings(_cavity_wall_two_rooms(), source_sha256=SHA, page_index=0)
    boxes = sorted(r.bbox_pdf_pts for r in candidates(result))
    assert boxes == [(2.0, 2.0, 98.0, 98.0), (102.0, 2.0, 198.0, 98.0)]
    assert all(c.kind != KIND_STROKE or (c.gap_interval[1] - c.gap_interval[0]) < 50.0 for c in result.closures)
    for ring in candidates(result):
        shared = []
        pts = ring.polygon_pdf_pts
        for index, start in enumerate(pts):
            end = pts[(index + 1) % len(pts)]
            if abs(start[0] - end[0]) > 0.05:
                continue
            if abs(start[0] - 98.0) <= 0.05 or abs(start[0] - 102.0) <= 0.05:
                shared.append(ring.edge_owner_ids[index])
        assert shared
        assert all(
            not any(str(owner).startswith("layered_doorway_closure:") for owner in owners)
            for owners in shared
        )


def test_window_stroke_on_a_host_wall_still_closes_as_a_doorway():
    result = build_layered_wall_doorway_room_rings(room(door=False, window=True), source_sha256=SHA, page_index=0)
    assert [c.kind for c in result.closures] == [KIND_STROKE]
    assert len(candidates(result)) == 1


def test_swing_picks_the_host_wall_gap_not_a_lining_sliver():
    rows = strip(0, 0, 100, 2) + strip(0, 98, 100, 100) + strip(0, 2, 2, 98)
    rows += strip(98, 2, 100, 40) + strip(98, 64, 100, 98)
    rows += strip(97.72, 2, 98.0, 30) + strip(97.72, 70, 98.0, 98)
    rows += swing((98, 40), (74, 40), (98, 64))
    result = build_layered_wall_doorway_room_rings(rows, source_sha256=SHA, page_index=0)
    assert result.ambiguous_swing_count == 0
    assert KIND_SWING in {c.kind for c in result.closures}
    swing_closures = [c for c in result.closures if c.kind == KIND_SWING]
    assert len(swing_closures) == 1
    assert abs((swing_closures[0].band[1] - swing_closures[0].band[0]) - 2.0) < 0.1


def test_swing_through_a_thick_open_pier_closes_the_opening():
    rows = strip(0, 0, 200, 2) + strip(0, 98, 200, 100) + strip(0, 2, 2, 98) + strip(198, 2, 200, 98)
    rows += strip(90, 2, 106, 30) + strip(90, 64, 106, 98)
    rows += swing((98, 30), (64, 30), (98, 64))
    result = build_layered_wall_doorway_room_rings(rows, source_sha256=SHA, page_index=0)
    assert KIND_SWING in {c.kind for c in result.closures}
    boxes = sorted(r.bbox_pdf_pts for r in candidates(result))
    assert len(boxes) == 2


def _colored_line(a, b, *, color, layer=WALL):
    row = line(a, b, layer=layer)
    row["color"] = color
    return row


def test_mid_gray_non_wall_glazing_stroke_closes_a_host_window_gap():
    """Acacia Living/Court: mid-gray glazing on a non-wall layer still closes the host."""
    rows = strip(0, 0, 100, 2) + strip(0, 2, 2, 98) + strip(98, 2, 100, 98)
    rows += strip(0, 98, 30, 100) + strip(60, 98, 100, 100)
    rows.append(_colored_line((30, 98), (60, 98), color=(0.48, 0.48, 0.48), layer="Window_Glazing"))
    result = build_layered_wall_doorway_room_rings(
        rows, source_sha256=SHA, page_index=0, dark_painted_wall_source=True,
    )
    assert result.unresolved_gap_count == 0
    assert KIND_STROKE in {c.kind for c in result.closures}
    assert len(candidates(result)) == 1


def test_inset_and_split_jamb_caps_close_a_powder_door_opening():
    """Acacia powder door: inset through-jamb + colinear split jamb with a track notch."""
    rows = strip(0, 0, 200, 2) + strip(0, 98, 200, 100) + strip(0, 2, 2, 98) + strip(198, 2, 200, 98)
    rows += strip(98, 2, 100, 40) + strip(98, 70, 100, 98)
    rows.append(line((98, 41), (100, 41)))  # inset through-jamb at the low end
    rows.append(line((98, 68.5), (98.9, 68.5)))  # split high jamb
    rows.append(line((99.3, 68.5), (100, 68.5)))
    result = build_layered_wall_doorway_room_rings(
        rows, source_sha256=SHA, page_index=0, dark_painted_wall_source=True,
    )
    assert result.unresolved_gap_count == 0
    assert KIND_STROKE in {c.kind for c in result.closures}
    assert len(candidates(result)) == 2


def test_parallel_face_gap_is_consumed_when_sibling_face_is_jamb_closed():
    """Acacia window: closing one overlapping face also resolves the parallel face."""
    rows = strip(0, 0, 2, 100) + strip(198, 0, 200, 100) + strip(2, 0, 198, 2) + strip(2, 98, 198, 100)
    rows += strip(2, 40, 80, 44) + strip(120, 40, 198, 44)
    rows += strip(2, 40.8, 80, 44) + strip(120, 40.8, 198, 44)
    rows.append(line((80, 40.8), (80, 44)))
    rows.append(line((120, 40.8), (120, 44)))
    result = build_layered_wall_doorway_room_rings(
        rows, source_sha256=SHA, page_index=0, dark_painted_wall_source=True,
    )
    assert result.unresolved_gap_count == 0
    assert len(result.closures) >= 2
    assert all(c.kind == KIND_STROKE for c in result.closures)


def test_parallel_face_consume_survives_translation_and_segment_split():
    """Sibling-face consume must be invariant to rigid shift and collinear splits."""
    def build(dx: float, dy: float, *, split_jamb: bool):
        rows = (
            strip(0 + dx, 0 + dy, 2 + dx, 100 + dy)
            + strip(198 + dx, 0 + dy, 200 + dx, 100 + dy)
            + strip(2 + dx, 0 + dy, 198 + dx, 2 + dy)
            + strip(2 + dx, 98 + dy, 198 + dx, 100 + dy)
        )
        rows += strip(2 + dx, 40 + dy, 80 + dx, 44 + dy) + strip(120 + dx, 40 + dy, 198 + dx, 44 + dy)
        rows += strip(2 + dx, 40.8 + dy, 80 + dx, 44 + dy) + strip(120 + dx, 40.8 + dy, 198 + dx, 44 + dy)
        if split_jamb:
            rows.append(line((80 + dx, 40.8 + dy), (80 + dx, 42 + dy)))
            rows.append(line((80 + dx, 42 + dy), (80 + dx, 44 + dy)))
            rows.append(line((120 + dx, 40.8 + dy), (120 + dx, 42 + dy)))
            rows.append(line((120 + dx, 42 + dy), (120 + dx, 44 + dy)))
        else:
            rows.append(line((80 + dx, 40.8 + dy), (80 + dx, 44 + dy)))
            rows.append(line((120 + dx, 40.8 + dy), (120 + dx, 44 + dy)))
        return build_layered_wall_doorway_room_rings(
            rows, source_sha256=SHA, page_index=0, dark_painted_wall_source=True,
        )

    baseline = build(0.0, 0.0, split_jamb=False)
    shifted = build(17.5, -9.0, split_jamb=False)
    split = build(0.0, 0.0, split_jamb=True)
    for result in (baseline, shifted, split):
        assert result.unresolved_gap_count == 0
        assert len(result.closures) >= 2
        assert all(c.kind == KIND_STROKE for c in result.closures)


def test_parallel_face_without_sibling_jamb_closure_stays_unresolved():
    """Parallel faces alone must not invent a doorway when no jamb closes either gap."""
    rows = strip(0, 0, 2, 100) + strip(198, 0, 200, 100) + strip(2, 0, 198, 2) + strip(2, 98, 198, 100)
    rows += strip(2, 40, 80, 44) + strip(120, 40, 198, 44)
    rows += strip(2, 40.8, 80, 44) + strip(120, 40.8, 198, 44)
    result = build_layered_wall_doorway_room_rings(
        rows, source_sha256=SHA, page_index=0, dark_painted_wall_source=True,
    )
    assert result.unresolved_gap_count >= 1
    assert all(c.kind != KIND_STROKE for c in result.closures)


def test_equally_near_competing_through_jambs_abstain():
    """Two full through-jambs at equal distance from a gap end must not pick a winner."""
    rows = strip(0, 0, 200, 2) + strip(0, 98, 200, 100) + strip(0, 2, 2, 98) + strip(198, 2, 200, 98)
    rows += strip(98, 2, 100, 40) + strip(98, 70, 100, 98)
    # Separate station clusters (1.0 pt apart > cluster tol) but equal distance to the end.
    rows.append(line((98, 40.5), (100, 40.5)))
    rows.append(line((98, 39.5), (100, 39.5)))
    rows.append(line((98, 70), (100, 70)))
    result = build_layered_wall_doorway_room_rings(
        rows, source_sha256=SHA, page_index=0, dark_painted_wall_source=True,
    )
    # Low end abstains → opening stays unresolved (no jamb stroke closure).
    assert result.unresolved_gap_count >= 1
    assert all(c.kind != KIND_STROKE for c in result.closures)


def test_closed_layered_rings_remain_fail_closed_on_commercial_authority():
    rows = room()
    result = build_layered_wall_doorway_room_rings(
        rows, source_sha256=SHA, page_index=0, dark_painted_wall_source=True,
    )
    assert result.rings
    for rec in result.rings:
        assert rec.commercial_projection_allowed is False
        assert rec.takeoff_eligible is False
        assert rec.metric_area_issued is False
        assert rec.physical_room_identity_issued is False
        assert rec.diagnostic_only is True

def test_native_wall_producer_groups_three_sections_through_open_wall_stubs():
    from pb_source_open_plan_room_ring_shadow import audit_open_plan_room_rings
    from pb_source_interior_face_open_plan_runtime import run_interior_face_open_plan_runtime_stage
    walls=room(door=False,extra=strip(32,2,34,30)+strip(65,70,67,98))
    labels=("SERVICE","COUNTER","SALES")
    words=tuple((x,40,x+8,46,label,i,0,0)
        for i,(x,label) in enumerate(zip((10,45,80),labels)))
    result=build_layered_wall_doorway_room_rings(walls,source_sha256=SHA,page_index=0)
    audit=audit_open_plan_room_rings(walls,source_sha256=SHA,page_index=0,
        open_section_labels=labels,native_words=words,ring_result=result)
    assert len(audit.connected_physical_rooms)==1
    group=audit.connected_physical_rooms[0]
    assert set(group["section_labels"])==set(labels)
    assert group["quantity_owner_count"]==1 and not group["invented_partition"]
    assert group["source_ring_id"]==result.rings[0].record_id
    live=run_interior_face_open_plan_runtime_stage(walls,source_words=words,
        page_index=0,source_sha256=SHA)["open_plan_room_rings"]
    assert live["connected_physical_rooms"]==list(audit.connected_physical_rooms)
    # A complete structural wall must stop connectivity.
    divided=room(door=False,extra=strip(32,2,34,98))
    other=audit_open_plan_room_rings(divided,source_sha256=SHA,page_index=0,
        open_section_labels=labels,native_words=words)
    assert not any(set(g["section_labels"])==set(labels) for g in other.connected_physical_rooms)

def test_unnamed_native_wall_ink_feeds_connected_group_without_supplied_passages():
    from pb_source_interior_face_open_plan_runtime import run_interior_face_open_plan_runtime_stage
    walls=room(door=False,extra=strip(32,2,34,30)+strip(65,70,67,98))
    drawings=[dict(d,layer="",type="f",fill_opacity=1.) for d in walls]
    names=("SERVICE","COUNTER","SALES")
    words=tuple((x,40,x+8,46,label,i,0,0)
        for i,(x,label) in enumerate(zip((10,45,80),names)))
    out=run_interior_face_open_plan_runtime_stage(drawings,source_words=words,
        page_index=0,source_sha256=SHA)["open_plan_room_rings"]
    assert len(out["connected_physical_rooms"])==1
    assert set(out["connected_physical_rooms"][0]["section_labels"])==set(names)


def stacker_room(tf=identity, *, frames=3):
    """Alcove opening x 44.4..94 on band y 28..30 filled by overlapping white frames, not two sliding leaves."""
    rows = room(tf) + strip(40, 2, 42, 30, tf) + strip(40, 28, 44.4, 30, tf) + strip(94, 28, 98, 30, tf)
    boxes = (
        (44.4, 27.72, 62.0, 30.28),
        (58.0, 27.72, 78.0, 30.28),
        (74.0, 27.72, 94.0, 30.28),
    )
    for item in boxes[:frames]:
        rows.append(white_box(*item, tf))
    return rows


def stacker(rows, **kw):
    return build_layered_wall_doorway_room_rings(
        rows, source_sha256=SHA, page_index=0,
        sliding_leaf_frame_closure=True, stacker_leaf_frame_closure=True, **kw,
    )


def test_three_overlapping_white_frames_close_as_a_stacker_only_under_their_own_control():
    on = stacker(stacker_room())
    assert KIND_STACKER_LEAF in {c.kind for c in on.closures}
    assert KIND_SLIDING_LEAF not in {c.kind for c in on.closures}
    assert sorted(c.kind for c in on.closures) == sorted([KIND_SWING, KIND_STACKER_LEAF])
    off = build_layered_wall_doorway_room_rings(stacker_room(), source_sha256=SHA, page_index=0)
    assert KIND_STACKER_LEAF not in {c.kind for c in off.closures}
    sliding_only = sliding(stacker_room())
    assert KIND_STACKER_LEAF not in {c.kind for c in sliding_only.closures}
    with pytest.raises(ValueError):
        build_layered_wall_doorway_room_rings(
            stacker_room(), source_sha256=SHA, page_index=0, stacker_leaf_frame_closure=True,
        )
    with pytest.raises(ValueError):
        build_layered_wall_doorway_room_rings(
            stacker_room(), source_sha256=SHA, page_index=0,
            sliding_leaf_frame_closure=True, stacker_leaf_frame_closure=1,
        )


def test_two_white_frames_are_not_a_stacker_and_two_leaf_sliding_is_not_stolen():
    assert KIND_STACKER_LEAF not in {c.kind for c in stacker(stacker_room(frames=2)).closures}
    both = stacker(robe_room())
    assert KIND_SLIDING_LEAF in {c.kind for c in both.closures}
    assert KIND_STACKER_LEAF not in {c.kind for c in both.closures}


def test_a_competing_doorway_in_the_same_stacker_interruption_abstains():
    competing = stacker_room() + swing((46.0, 29.0), (46.0, 5.0), (70.0, 29.0))
    result = stacker(competing)
    assert KIND_STACKER_LEAF not in {c.kind for c in result.closures}


def test_a_head_sill_stroke_on_a_stacker_is_the_units_own_ink_not_a_second_doorway():
    rows = stacker_room() + [line((44.4, 29.0), (94.0, 29.0))]
    result = stacker(rows)
    assert KIND_STACKER_LEAF in {c.kind for c in result.closures}
    stackers = [c for c in result.closures if c.kind == KIND_STACKER_LEAF]
    assert len(stackers) == 1
    assert not any(
        c.kind == KIND_STROKE and abs(c.gap_interval[0] - 44.4) < 0.5 and abs(c.gap_interval[1] - 94.0) < 0.5
        for c in result.closures
    )


def test_stacker_closure_is_invariant_to_rigid_motion():
    base = stacker(stacker_room())
    rotated = stacker(stacker_room(lambda x, y: (-y + 500.0, x + 40.0)))
    moved = stacker(stacker_room(lambda x, y: (x + 317.25, y - 88.5)))
    for other in (rotated, moved):
        assert sorted(c.kind for c in other.closures) == sorted(c.kind for c in base.closures)
