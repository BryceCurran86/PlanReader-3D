"""Stacked filled-band wall bodies (default off): real PDF drawings, positives and look-alike negatives."""
from __future__ import annotations

import copy
from itertools import pairwise

import fitz
import pytest

from pb_bounded_wall_equivalence_shadow import SourceWallBody
from pb_stacked_band_wall_body_shadow import (
    combine_wall_bodies,
    stacked_band_wall_bodies,
)

WHITE, BLACK = (1, 1, 1), (0, 0, 0)


class _Sheet:
    """Draw in wall-local (along, across) coordinates, optionally rotated 90 degrees and shifted."""

    def __init__(self, shift=(0.0, 0.0), turned=False):
        self.document = fitz.open()
        self.page = self.document.new_page(width=1000, height=1000)
        self.shift, self.turned = shift, turned

    def point(self, x, y):
        if self.turned:
            x, y = 600 - y, x
        return fitz.Point(x + self.shift[0], y + self.shift[1])

    def fill(self, x0, y0, x1, y1, colour=WHITE):
        a, b = self.point(x0, y0), self.point(x1, y1)
        rect = fitz.Rect(min(a.x, b.x), min(a.y, b.y), max(a.x, b.x), max(a.y, b.y))
        self.page.draw_rect(rect, color=None, fill=colour, width=0)

    def line(self, x0, y0, x1, y1, colour=BLACK, width=0.48):
        self.page.draw_line(self.point(x0, y0), self.point(x1, y1), color=colour, width=width)

    def bodies(self):
        return stacked_band_wall_bodies(self.page.get_drawings())


def _wall(sheet, x0, x1, y0=100.0, layers=(4.3, 0.5), caps=(True, True), faces=True, split=()):
    """A horizontal wall: stacked fills from ``y0``, black outer faces (optionally split), black end caps."""
    y = y0
    for thickness in layers:
        sheet.fill(x0, y, x1, y + thickness)
        y += thickness
    if faces:
        cuts = (x0, *split, x1)
        for face in (y0, y):
            for a, b in pairwise(cuts):
                sheet.line(a, face, b, face)
    for end, cap in zip((x0, x1), caps):
        if cap:
            sheet.line(end, y0, end, y)
    return y


def _upright(sheet, y0, y1, x0, thickness=4.8, cap=True):
    """A wall running down from a horizontal wall's face (junction at its top)."""
    sheet.fill(x0, y0, x0 + thickness, y1)
    for face in (x0, x0 + thickness):
        sheet.line(face, y0, face, y1)
    if cap:
        sheet.line(x0, y1, x0 + thickness, y1)


def _corner_room(sheet):
    """A wall with one wall meeting its side: both are bodies."""
    bottom = _wall(sheet, 100.0, 300.0)
    _upright(sheet, bottom, 250.0, 200.0)
    return bottom


def _shape(bodies):
    return sorted((b.horizontal, round(b.along[1] - b.along[0]), round(b.thickness, 1)) for b in bodies)


def test_a_lined_wall_and_the_wall_meeting_it_are_two_bodies_with_their_exterior_faces():
    sheet = _Sheet()
    _corner_room(sheet)
    bodies = sheet.bodies()
    assert _shape(bodies) == [(False, 145, 4.8), (True, 200, 4.8)]
    wall = next(b for b in bodies if b.horizontal)
    assert wall.across == pytest.approx((100.0, 104.8), abs=0.05)  # outer faces, not the lining line
    drawings = sheet.page.get_drawings()
    assert all(drawings[i].get("fill") is not None or drawings[i].get("color") == BLACK for i in wall.path_indices)
    assert len(wall.path_indices) >= 4  # two fills and two face strokes are independent source paths


def test_a_stud_wall_with_inner_lining_strokes_is_one_body_and_keeps_the_lining_paths():
    sheet = _Sheet()
    bottom = _wall(sheet, 100.0, 300.0, layers=(0.5, 5.3, 0.5))
    sheet.line(100.0, 100.5, 300.0, 100.5)
    sheet.line(100.0, 105.8, 300.0, 105.8)
    _upright(sheet, bottom, 250.0, 200.0)
    wall = next(b for b in sheet.bodies() if b.horizontal)
    assert wall.across == pytest.approx((100.0, 106.3), abs=0.05)
    inner = [i for i, d in enumerate(sheet.page.get_drawings())
             if d.get("fill") is None and d["rect"].y0 in (pytest.approx(100.5), pytest.approx(105.8))]
    assert inner and set(inner) <= wall.path_indices


@pytest.mark.parametrize("turned,shift", [(False, (0.0, 0.0)), (False, (31.0, 77.0)), (True, (0.0, 0.0)), (True, (12.0, -9.0))])
def test_translation_and_rotation_keep_the_same_bodies(turned, shift):
    sheet = _Sheet(shift, turned)
    _corner_room(sheet)
    expected = [(True, 145, 4.8), (False, 200, 4.8)] if turned else [(False, 145, 4.8), (True, 200, 4.8)]
    assert _shape(sheet.bodies()) == sorted(expected)


def test_split_face_strokes_and_drawing_order_do_not_change_the_bodies():
    plain, split, reordered = _Sheet(), _Sheet(), _Sheet()
    _corner_room(plain)
    bottom = _wall(split, 100.0, 300.0, split=(137.0, 201.5, 260.0))
    _upright(split, bottom, 250.0, 200.0)
    _upright(reordered, 104.8, 250.0, 200.0)
    _wall(reordered, 100.0, 300.0)
    assert _shape(plain.bodies()) == _shape(split.bodies()) == _shape(reordered.bodies())


def test_a_door_gap_gives_two_capped_bodies_and_nothing_spans_the_gap():
    sheet = _Sheet()
    for x0, x1 in ((100.0, 200.0), (224.0, 330.0)):
        _wall(sheet, x0, x1)
    _upright(sheet, 104.8, 220.0, 120.0)
    _upright(sheet, 104.8, 220.0, 300.0)
    horizontal = sorted(b.along for b in sheet.bodies() if b.horizontal)
    assert len(horizontal) == 2
    assert horizontal[0][1] == pytest.approx(200.0, abs=0.5) and horizontal[1][0] == pytest.approx(224.0, abs=0.5)


def test_an_unfaced_window_stretch_splits_the_wall_but_keeps_both_sides():
    sheet = _Sheet()
    sheet.fill(100.0, 100.0, 330.0, 104.8)
    for a, b in ((100.0, 190.0), (230.0, 330.0)):
        sheet.line(a, 100.0, b, 100.0)
        sheet.line(a, 104.8, b, 104.8)
    for end in (100.0, 330.0):
        sheet.line(end, 100.0, end, 104.8)
    _upright(sheet, 104.8, 220.0, 120.0)
    _upright(sheet, 104.8, 220.0, 300.0)
    horizontal = sorted(b.along for b in sheet.bodies() if b.horizontal)
    assert [(round(a), round(b)) for a, b in horizontal] == [(100, 190), (230, 330)]


def test_two_walls_side_by_side_with_a_gap_stay_two_bodies():
    sheet = _Sheet()
    _wall(sheet, 100.0, 300.0, y0=100.0)
    _wall(sheet, 100.0, 300.0, y0=108.0)
    _upright(sheet, 112.8, 220.0, 150.0)
    _upright(sheet, 60.0, 100.0, 150.0, cap=False)
    sheet.line(150.0, 60.0, 154.8, 60.0)
    assert sorted(round(b.thickness, 1) for b in sheet.bodies() if b.horizontal) == [4.8, 4.8]


@pytest.mark.parametrize("draw", [
    lambda s: [s.line(100.0, y, 400.0, y) for y in range(100, 200, 5)] + [s.line(x, 100.0, x, 195.0) for x in range(100, 400, 20)],
    lambda s: [s.line(100.0, 100.0 + 1.4 * i, 300.0, 100.0 + 1.4 * i) for i in range(12)],
    lambda s: _wall(s, 100.0, 160.0, layers=(10.0,)),  # a free-standing box closed at both ends
    lambda s: (_wall(s, 100.0, 160.0, layers=(10.0,)), _wall(s, 100.0, 160.0, y0=140.0, layers=(10.0,))),
])
def test_grids_hatching_and_free_standing_boxes_make_no_body(draw):
    sheet = _Sheet()
    draw(sheet)
    assert sheet.bodies() == ()


def _control(sheet, x1=300.0, layers=(4.3, 0.5), face=BLACK, fill_opacity=1.0, caps=(True, True), dashed=False,
             stub=True):
    """A valid wall (capped, with a wall meeting its side); each negative changes one property of it."""
    y = 100.0
    for thickness in layers:
        a, b = sheet.point(100.0, y), sheet.point(x1, y + thickness)
        sheet.page.draw_rect(fitz.Rect(a, b), color=None, fill=WHITE, width=0, fill_opacity=fill_opacity)
        y += thickness
    for position in (100.0, y):
        if dashed:
            for step in range(int((x1 - 100.0) // 3.7)):
                sheet.line(100.0 + 3.7 * step, position, 103.0 + 3.7 * step, position, face)
        else:
            sheet.line(100.0, position, x1, position, face)
    for end, cap in zip((100.0, x1), caps):
        if cap:
            sheet.line(end, 100.0, end, y)
    if stub:
        _upright(sheet, y, 220.0, 100.0 + (x1 - 100.0) / 2)


def _horizontal(sheet):
    return [b for b in sheet.bodies() if b.horizontal]


def test_the_control_wall_is_a_body():
    sheet = _Sheet()
    _control(sheet)
    assert len(_horizontal(sheet)) == 1


@pytest.mark.parametrize("change", [
    {"face": (0.5, 0.5, 0.5)}, {"face": (0.0, 0.5, 0.0)},  # grey grid and green equipment ink are not faces
    {"fill_opacity": 0.5},  # a see-through tint is not wall paint
    {"layers": (22.0,)}, {"layers": (9.0, 9.0)},  # too thick, as one shape or stacked
    {"layers": (0.9,)},  # thinner than a stroke pair
    {"dashed": True},  # faces drawn only in dashes
    {"x1": 107.0},  # shorter than the stroke-pair span
    {"caps": (True, False)},  # one end open into nothing
    {"stub": False},  # no junction anywhere
])
def test_changing_one_property_of_the_control_wall_removes_it(change):
    sheet = _Sheet()
    _control(sheet, **change)
    assert _horizontal(sheet) == []


def test_face_edges_of_filled_and_stroked_shapes_are_not_face_strokes():
    sheet = _Sheet()
    sheet.fill(100.0, 100.0, 300.0, 104.8)
    for top, bottom in ((60.0, 100.0), (104.8, 150.0)):  # too thick to be bands themselves
        sheet.page.draw_rect(fitz.Rect(100, top, 300, bottom), color=BLACK, fill=WHITE, width=0.48)
    for end in (100.0, 300.0):
        sheet.line(end, 100.0, end, 104.8)
    _upright(sheet, 104.8, 220.0, 200.0)
    assert _horizontal(sheet) == []


def test_faces_from_one_filled_and_stroked_shape_are_not_independent():
    sheet = _Sheet()
    sheet.page.draw_rect(fitz.Rect(100, 100, 300, 104.8), color=BLACK, fill=WHITE, width=0.48)
    _upright(sheet, 104.8, 250.0, 200.0)
    assert _horizontal(sheet) == []


def test_faces_from_one_black_stroke_path_are_not_independent():
    sheet = _Sheet()
    sheet.fill(100.0, 100.0, 300.0, 104.8)
    shape = sheet.page.new_shape()
    for y in (100.0, 104.8):
        shape.draw_line((100.0, y), (300.0, y))
    shape.finish(color=BLACK, width=0.48, closePath=False)
    shape.commit()
    for end in (100.0, 300.0):
        sheet.line(end, 100.0, end, 104.8)
    _upright(sheet, 104.8, 220.0, 200.0)
    assert _horizontal(sheet) == []


def test_a_door_leaf_of_a_swing_arc_is_not_a_wall_body():
    sheet = _Sheet()
    sheet.fill(200.0, 104.8, 201.5, 130.0)
    for x in (200.0, 201.5):
        sheet.line(x, 104.8, x, 130.0)  # the leaf: both edges, one of them the swing's own leaf line
    sheet.line(200.0, 130.0, 201.5, 130.0)
    _wall(sheet, 100.0, 300.0)
    radius, k = 25.2, 0.5523 * 25.2
    sheet.page.draw_bezier((200.0, 130.0), (200.0 + k, 130.0), (225.2, 104.8 + k), (225.2, 104.8), color=BLACK, width=0.48)
    assert radius == pytest.approx(25.2)
    assert [b for b in sheet.bodies() if not b.horizontal] == []


def test_a_white_fill_edge_on_a_face_belongs_to_that_face():
    sheet = _Sheet()
    sheet.fill(100.0, 40.0, 300.0, 100.0)  # a room-sized white fill ending on the wall face
    _corner_room(sheet)
    wall = next(b for b in sheet.bodies() if b.horizontal)
    assert 0 in wall.path_indices
    assert wall.across == pytest.approx((100.0, 104.8), abs=0.05)


def test_the_drawings_are_not_changed():
    sheet = _Sheet()
    _corner_room(sheet)
    drawings = sheet.page.get_drawings()
    before = copy.deepcopy([{k: str(v) for k, v in d.items()} for d in drawings])
    assert stacked_band_wall_bodies(drawings) == stacked_band_wall_bodies(drawings)
    assert [{k: str(v) for k, v in d.items()} for d in drawings] == before


def _body(along, across, paths, horizontal=True):
    return SourceWallBody(horizontal, along, across, frozenset(paths))


def test_combining_merges_a_face_line_body_into_its_stacked_wall_and_keeps_others():
    stacked = (_body((0.0, 200.0), (100.0, 113.0), {1, 2, 3}),)
    face_pair = _body((-20.0, 150.0), (99.4, 100.6), {9})  # a double-drawn face read as a thin body
    elsewhere = _body((0.0, 200.0), (130.0, 135.0), {7})
    upright = _body((0.0, 50.0), (101.0, 105.0), {8}, horizontal=False)
    pooled = combine_wall_bodies((face_pair, elsewhere, upright), stacked)
    assert len(pooled) == 3
    composite = next(b for b in pooled if b.path_indices >= {1, 9})
    assert composite.across == (100.0, 113.0) and composite.along == (-20.0, 200.0)
    assert elsewhere in pooled and upright in pooled
    assert combine_wall_bodies((elsewhere, upright, face_pair), stacked) == pooled


def test_combining_does_not_choose_between_two_possible_hosts_or_short_overlaps():
    stacked = (_body((0.0, 200.0), (100.0, 113.0), {1}), _body((0.0, 200.0), (99.5, 112.8), {2}))
    inner = _body((0.0, 200.0), (101.0, 104.0), {9})
    assert inner in combine_wall_bodies((inner,), stacked)
    barely = _body((195.0, 300.0), (101.0, 104.0), {9})
    assert barely in combine_wall_bodies((barely,), stacked[:1])


def test_combining_does_not_depend_on_the_order_of_the_base_bodies():
    stacked = (_body((0.0, 100.0), (100.0, 113.0), {1}),)
    far = _body((95.0, 200.0), (101.0, 104.0), {2})  # overlaps the stacked body too little on its own
    near = _body((50.0, 190.0), (101.0, 104.0), {3})
    assert combine_wall_bodies((far, near), stacked) == combine_wall_bodies((near, far), stacked)
    assert far in combine_wall_bodies((near, far), stacked)


def test_the_default_off_equivalence_option_receives_the_stacked_bodies(monkeypatch):
    import pb_bounded_wall_equivalence_shadow as bounded
    import pb_physical_wall_candidate_authority as authority

    sheet = _Sheet()
    _corner_room(sheet)
    source = sheet.document.tobytes()
    seen = {}

    def release(identities, equivalence, bodies, **kwargs):
        seen["bodies"] = bodies
        return equivalence, {}, {}

    monkeypatch.setattr(bounded, "release_bounded_equivalence", release)
    assert authority._bounded_wall_equivalence("equivalence", (), (), source, "1") == "equivalence"
    assert any(b.horizontal and b.across == pytest.approx((100.0, 104.8), abs=0.05) for b in seen["bodies"])
