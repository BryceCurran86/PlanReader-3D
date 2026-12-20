"""Drawn wall-outline continuity (default off: ``wall_outline_continuity``). Synthetic only; no private source.

Each scene copies one drafting convention: a door frame beside a closed leaf, a short step in a wall, a wall face running on past a
stub, and a floor pattern that stops at a wall but runs through an open passage. Nothing here is a wall, an opening or a quantity.
"""
from __future__ import annotations

import copy
import random
from types import SimpleNamespace

import fitz
import pytest
from shapely.geometry import Point, Polygon, box
from shapely.ops import unary_union

import pb_layered_wall_doorway_room_ring_shadow as ring
import pb_source_room_trace_acceptance_runtime as runtime
import pb_source_wall_outline_continuity_shadow as outline
# loaded before any test replaces the builder: these bind it by name at import
import pb_source_interior_face_open_plan_runtime  # noqa: F401
import pb_source_open_plan_room_ring_shadow  # noqa: F401

SHA = "ab" * 32
BLACK, GREY = (0.0, 0.0, 0.0), (0.5, 0.5, 0.5)
TRANSFORMS = [dict(), dict(swap=True), dict(mirror=True), dict(swap=True, mirror=True), dict(dx=731.4, dy=-55.2), dict(scale=1.15)]


class Sheet:
    """Rows drawn in (along, across) coordinates and placed on the page by swap, mirror, shift and scale."""

    def __init__(self, *, swap=False, mirror=False, dx=0.0, dy=0.0, scale=1.0):
        self.swap, self.mirror, self.dx, self.dy, self.scale, self.rows = swap, mirror, dx, dy, scale, []

    def at(self, x, y):
        x, y = x * self.scale, y * self.scale
        if self.mirror:
            x = 1000.0 - x
        if self.swap:
            x, y = y, x
        return x + self.dx, y + self.dy

    def line(self, a, b, color=BLACK, width=0.48):
        self.rows.append({"layer": "", "fill": None, "color": color, "width": width,
                          "items": [("l", fitz.Point(*self.at(*a)), fitz.Point(*self.at(*b)))]})
        return len(self.rows) - 1

    def box(self, x0, y0, x1, y1):
        (ax, ay), (bx, by) = self.at(x0, y0), self.at(x1, y1)
        return box(min(ax, bx), min(ay, by), max(ax, bx), max(ay, by))

    def door(self, perp, lo, hi):
        (ax, ay), (bx, by) = self.at(lo, perp), self.at(hi, perp)
        return (False, ax, min(ay, by), max(ay, by)) if self.swap else (True, ay, min(ax, bx), max(ax, bx))

    def gap(self, band, lo, hi):
        x0, y0, x1, y1 = self.box(lo, band[0], hi, band[1]).bounds
        return (False, (x0, x1), y0, y1) if self.swap else (True, (y0, y1), x0, x1)


def _strip(sheet, index, *bounds):
    return SimpleNamespace(polygon=sheet.box(*bounds), native_path_indices=lambda: (index,))


# --- door frames -----------------------------------------------------------------------------------------------------------------

def _door_scene(sheet, *, low=True, high=True, far=10.0):
    """A leaf closing 200..252 on the line across=100 of a wall 100..106; the wall ink stops ``far`` short of each end."""
    for end, away, drawn in ((200.0, -far, low), (252.0, far, high)):
        sheet.line((end, 100.0), (end, 106.0))
        if drawn:
            sheet.line((end, 100.0), (end + away, 100.0))
            sheet.line((end, 106.0), (end + away, 106.0))
    walls = unary_union([sheet.box(100.0, 100.0, 200.0 - far, 106.0), sheet.box(252.0 + far, 100.0, 350.0, 106.0)])
    return walls, sheet.door(100.0, 200.0, 252.0)


@pytest.mark.parametrize("transform", TRANSFORMS)
def test_a_leaf_whose_frame_reaches_wall_ink_at_both_ends_is_a_doorway(transform):
    sheet = Sheet(**transform)
    walls, door = _door_scene(sheet)
    frame, = outline.framed_leaf_doorways(sheet.rows, walls, (door,), ())
    assert frame is not None
    assert outline.same_framed_doorway(sheet.gap((106.0, 107.2), 199.0, 253.0), door, frame)      # the same opening's other face
    assert not outline.same_framed_doorway(sheet.gap((125.0, 126.2), 199.0, 253.0), door, frame)  # another wall
    assert not outline.same_framed_doorway(sheet.gap((106.0, 107.2), 199.0, 300.0), door, frame)  # a longer opening


@pytest.mark.parametrize("missing", ["low", "high"])
def test_a_frame_drawn_at_one_end_only_abstains(missing):
    sheet = Sheet()
    walls, door = _door_scene(sheet, **{missing: False})
    assert outline.framed_leaf_doorways(sheet.rows, walls, (door,), ()) == (None,)


def test_blank_paper_between_frame_and_wall_is_never_bridged():
    sheet = Sheet()
    _walls, door = _door_scene(sheet)
    far_walls = unary_union([sheet.box(100.0, 100.0, 187.0, 106.0), sheet.box(265.0, 100.0, 350.0, 106.0)])
    assert outline.framed_leaf_doorways(sheet.rows, far_walls, (door,), ()) == (None,)


def test_two_leaves_that_meet_and_a_leaf_lying_on_a_wall_abstain():
    sheet = Sheet()
    walls, door = _door_scene(sheet)
    other = sheet.door(100.0, 252.0, 304.0)
    assert outline.framed_leaf_doorways(sheet.rows, walls, (door, other), ())[0] is None
    assert outline.framed_leaf_doorways(sheet.rows, walls.union(sheet.box(190.0, 99.0, 262.0, 101.0)), (door,), ()) == (None,)


def test_the_door_s_own_strokes_are_never_frame():
    sheet = Sheet()
    walls, door = _door_scene(sheet)
    assert outline.framed_leaf_doorways(sheet.rows, walls, (door,), range(len(sheet.rows))) == (None,)


def test_frame_strokes_stay_beside_the_door_and_inside_the_wall():
    sheet = Sheet()
    walls, door = _door_scene(sheet)
    sheet.line((200.0, 106.0), (252.0, 106.0))     # a threshold across the doorway
    sheet.line((195.0, 106.0), (195.0, 119.0))     # a joinery end running into the room
    pieces = outline.wall_outline_continuity_pieces(sheet.rows, (), walls, (door,), ())
    assert pieces and len(sheet.rows) - 2 not in {index for index, _ in pieces} and len(sheet.rows) - 1 not in {i for i, _ in pieces}
    assert not any(piece.intersects(sheet.box(202.0, 90.0, 250.0, 116.0)) for _index, piece in pieces)


# --- wall steps ------------------------------------------------------------------------------------------------------------------

def _step_scene(sheet, *, gap=0.0, second_face=True, split=False, order=None):
    """A wall 0..206 at across 100..106 that steps to across 130..136 and runs on to 400. Returns (strips, step path indices)."""
    sides = [((0.0, 106.0), (200.0, 106.0)), ((200.0, 136.0), (400.0, 136.0)), ((0.0, 100.0), (206.0, 100.0)), ((206.0, 130.0), (400.0, 130.0))]
    strips = []
    for a, b in sides:
        index = sheet.line(a, b)
        strips.append(_strip(sheet, index, a[0], a[1] - 0.6, b[0], b[1] + 0.6))
    steps = []
    runs = [((200.0, 106.0 + gap), (200.0, 136.0))] + ([((206.0, 100.0), (206.0, 130.0))] if second_face else [])
    for a, b in runs:
        if split:
            middle = (a[0], 118.0)
            steps += [sheet.line(a, middle), sheet.line(middle, b)]
        else:
            steps.append(sheet.line(a, b))
    return strips, steps


def _pieces(sheet, strips):
    return outline.wall_outline_continuity_pieces(sheet.rows, strips, unary_union([s.polygon for s in strips]), (), ())


@pytest.mark.parametrize("split", [False, True])
@pytest.mark.parametrize("transform", TRANSFORMS)
def test_both_faces_of_a_short_wall_step_are_admitted(transform, split):
    sheet = Sheet(**transform)
    strips, steps = _step_scene(sheet, split=split)
    before = copy.deepcopy([{**row, "items": [tuple(map(str, item)) for item in row["items"]]} for row in sheet.rows])
    pieces = _pieces(sheet, strips)
    assert [index for index, _ in pieces] == steps
    assert [(i, p.bounds) for i, p in pieces] == [(i, p.bounds) for i, p in _pieces(sheet, strips)]
    assert before == [{**row, "items": [tuple(map(str, item)) for item in row["items"]]} for row in sheet.rows]


def test_strip_order_and_unrelated_ink_change_nothing():
    sheet = Sheet()
    strips, steps = _step_scene(sheet)
    for k in range(6):
        sheet.line((600.0 + 20 * k, 300.0), (610.0 + 20 * k, 300.0))
    for seed in range(4):
        shuffled = strips[:]
        random.Random(seed).shuffle(shuffled)
        assert [index for index, _ in _pieces(sheet, shuffled)] == steps


def test_a_single_line_from_wall_to_wall_is_not_a_step():
    sheet = Sheet()
    strips, _steps = _step_scene(sheet, second_face=False)
    assert _pieces(sheet, strips) == ()


def test_a_stroke_that_stops_short_of_the_wall_face_is_not_extended():
    sheet = Sheet()
    strips, steps = _step_scene(sheet, gap=0.5)
    assert steps[0] not in [index for index, _ in _pieces(sheet, strips)]


@pytest.mark.parametrize("colour", [GREY, (1.0, 0.0, 0.0)])
def test_a_step_that_is_not_black_is_not_wall_ink(colour):
    sheet = Sheet()
    strips, steps = _step_scene(sheet)
    for index in steps:
        sheet.rows[index]["color"] = colour
    assert _pieces(sheet, strips) == ()


def test_a_screen_shelf_or_bench_end_between_short_or_single_lines_is_not_a_step():
    sheet = Sheet()
    strips, steps = [], []
    # a shower screen drawn double: its ends meet the middle of one wall and a 25 pt return
    wall = sheet.line((0.0, 100.0), (400.0, 100.0)); strips.append(_strip(sheet, wall, 0, 99.4, 400, 100.6))
    back = sheet.line((0.0, 106.0), (400.0, 106.0)); strips.append(_strip(sheet, back, 0, 105.4, 400, 106.6))
    side = sheet.line((225.0, 131.0), (250.0, 131.0)); strips.append(_strip(sheet, side, 225, 130.4, 250, 131.6))
    steps += [sheet.line((225.0, 106.0), (225.0, 131.0)), sheet.line((226.5, 106.0), (226.5, 131.0))]
    # a bench front 17 pt off the wall: long, but nothing runs beside it within a wall's thickness
    front = sheet.line((300.0, 123.0), (360.0, 123.0)); strips.append(_strip(sheet, front, 300, 122.4, 360, 123.6))
    steps += [sheet.line((300.0, 106.0), (300.0, 123.0)), sheet.line((360.0, 106.0), (360.0, 123.0))]
    assert not set(steps) & {index for index, _ in _pieces(sheet, strips)}


# --- floor pattern through an open passage ---------------------------------------------------------------------------------------

WALL, OPEN_LO, OPEN_HI, PITCH = (100.0, 106.0), 210.0, 290.0, 34.0


def _pattern(sheet, *, through=(220.0, 254.0, 288.0), over_wall=False, stop_at_gap=False, split=False, colour=GREY, beyond=True):
    for k in range(-5, 8):
        x = 220.0 + PITCH * k
        if not beyond and not OPEN_LO < x < OPEN_HI:
            continue
        runs = [(0.0, 200.0)] if x in through and not stop_at_gap or over_wall else [(0.0, WALL[0]), (WALL[1], 200.0)]
        for lo, hi in runs:
            sheet.line((x, lo), (x, hi), color=colour, width=0.24)


def _runs(sheet):
    return outline.floor_pattern_runs_through(sheet.rows, sheet.gap(WALL, OPEN_LO, OPEN_HI))


@pytest.mark.parametrize("transform", TRANSFORMS)
def test_a_pattern_that_stops_at_the_wall_and_runs_through_the_gap_proves_an_open_passage(transform):
    sheet = Sheet(**transform)
    _pattern(sheet)
    assert _runs(sheet)
    random.Random(3).shuffle(sheet.rows)
    assert _runs(sheet)


@pytest.mark.parametrize("change", [
    dict(over_wall=True),                 # drawn over the walls: says nothing about the gap
    dict(stop_at_gap=True),               # something stops it: a threshold, a door
    dict(through=(220.0, 254.0)),         # one line of three stops
    dict(beyond=False),                   # no wall beside the gap stops it
    dict(colour=BLACK),                   # could be a wall, a frame or a track
])
def test_look_alike_patterns_do_not(change):
    sheet = Sheet()
    _pattern(sheet, **change)
    assert not _runs(sheet)


def test_a_single_crossing_line_or_uneven_lines_do_not():
    sheet = Sheet()
    for x in (150.0, 390.0):
        for lo, hi in ((0.0, 100.0), (106.0, 200.0)):
            sheet.line((x, lo), (x, hi), color=GREY)
    sheet.line((250.0, 0.0), (250.0, 200.0), color=GREY)
    assert not _runs(sheet)
    sheet.line((222.0, 0.0), (222.0, 200.0), color=GREY)
    assert not _runs(sheet)


# --- the builder -----------------------------------------------------------------------------------------------------------------

OPTIONS = dict(dark_painted_wall_source=True, door_jamb_returns=True, jamb_caps_must_be_wall_ends=True,
               wall_mounted_symbol_exclusion=True, sliding_leaf_frame_closure=True, aperture_complete_closures=True,
               wall_end_stroke_closures=True)


def _two_spaces(sheet, *, pattern=True, leaf_ink=False):
    """One enclosure 0..500 by 0..400 with a wall across its middle that is open from 210 to 290 and carries nothing else."""
    for x0, y0, x1, y1 in ((0, 0, 500, 6), (0, 394, 500, 400), (0, 0, 6, 400), (494, 0, 500, 400), (6, 197, 210, 203), (290, 197, 494, 203)):
        sheet.rows.append({"layer": "", "fill": BLACK, "color": None, "width": None, "fill_opacity": 1.0,
                           "items": [("re", fitz.Rect(sheet.box(x0, y0, x1, y1).bounds), 1)]})
    if pattern:
        for k in range(1, 15):
            x = 16.0 + PITCH * k
            for lo, hi in ([(6, 394)] if 210 < x < 290 else [(6, 197), (203, 394)]):
                sheet.line((x, lo), (x, hi), color=GREY, width=0.24)
    if leaf_ink:
        sheet.line((215.0, 200.0), (285.0, 200.0), color=(0.0, 0.0, 1.0))
    return sheet


def _build(sheet, on, **kw):
    return ring.build_layered_wall_doorway_room_rings(sheet.rows, source_sha256=SHA, page_index=0, wall_outline_continuity=on,
                                                      **{**OPTIONS, **kw})


def _status(result, sheet):
    points = [Point(sheet.at(100, 100)), Point(sheet.at(100, 300))]
    found = [record for record in result.rings if all(Polygon(record.polygon_pdf_pts).contains(point) for point in points)]
    return [record.status.value for record in found]


@pytest.mark.parametrize("transform", TRANSFORMS[:5])
def test_the_two_spaces_become_one_candidate_room_only_with_the_pattern(transform):
    sheet = _two_spaces(Sheet(**transform))
    assert _status(_build(sheet, False), sheet) == ["abstained"]
    result = _build(sheet, True)
    assert _status(result, sheet) == ["candidate"]
    assert not result.closures                                     # no wall and no doorway was drawn across the passage
    assert _build(sheet, True) == result
    bare = _two_spaces(Sheet(**transform), pattern=False)
    assert _status(_build(bare, True), bare) == ["abstained"]


def test_opening_ink_in_the_gap_still_vetoes_the_passage():
    sheet = _two_spaces(Sheet(), leaf_ink=True)
    assert _status(_build(sheet, True), sheet) != ["candidate"]


def test_off_is_the_default_and_never_reads_the_rules(monkeypatch):
    def refuse(*_args, **_kwargs):
        raise AssertionError("read while off")
    for name in ("framed_leaf_doorways", "wall_outline_continuity_pieces", "floor_pattern_runs_through", "doorway_frame_leaks"):
        monkeypatch.setattr(outline, name, refuse)
    sheet = _two_spaces(Sheet())
    assert _build(sheet, False) == ring.build_layered_wall_doorway_room_rings(sheet.rows, source_sha256=SHA, page_index=0, **OPTIONS)


def test_the_switch_is_an_explicit_boolean_for_dark_painted_sources():
    sheet = _two_spaces(Sheet())
    with pytest.raises(ValueError):
        _build(sheet, 1)
    with pytest.raises(ValueError):
        ring.build_layered_wall_doorway_room_rings(sheet.rows, source_sha256=SHA, page_index=0, wall_outline_continuity=True)


# --- the fail-closed half --------------------------------------------------------------------------------------------------------

def test_rooms_joined_only_by_a_crack_beside_a_closed_door_are_reported_as_a_leak():
    door = (True, (200.0, 200.0), 240.0, 292.0)
    rooms = [box(0, 0, 500, 197), box(0, 203, 500, 400)]
    crack = box(237.5, 196.0, 239.0, 204.0)
    assert outline.doorway_frame_leaks(unary_union([*rooms, crack]), door, 1.2)
    assert not outline.doorway_frame_leaks(unary_union([*rooms, box(20.0, 196.0, 120.0, 204.0)]), door, 1.2)  # also joined by a passage
    assert not outline.doorway_frame_leaks(rooms[0], door, 1.2)


# --- the outside edge ------------------------------------------------------------------------------------------------------------

def _house(sheet, *, hair=False, door=True):
    """Solid wall bands 0..300 by 0..200 with a cross wall; the doorway's closure is passed in, as the builder does."""
    bands = [sheet.box(*b) for b in ((0, 0, 300, 6), (0, 194, 300, 200), (0, 0, 6, 200), (294, 0, 300, 200), (147, 0, 153, 80), (147, 130, 153, 200))]
    closure = ("door", sheet.box(147, 80, 153, 130))
    lines = [sheet.box(300, 99.4, 420, 100.6), sheet.box(419.4, 20, 420.6, 180)] if hair else []
    barrier = unary_union([*bands, closure[1], *lines])
    rooms = [("left", sheet.box(6, 6, 147, 194)), ("right", sheet.box(153, 6, 294, 194))]
    return outline.enclosed_wall_outlines(barrier, [room for _name, room in rooms], rooms, [closure] if door else [])


@pytest.mark.parametrize("transform", TRANSFORMS)
@pytest.mark.parametrize("hair", [False, True])
def test_the_outside_edge_is_the_outer_wall_face_and_drops_hanging_lines(transform, hair):
    sheet = Sheet(**transform)
    found, = _house(sheet, hair=hair)
    assert Polygon(found["polygon_pdf_pts"]).symmetric_difference(sheet.box(0, 0, 300, 200)).area < 1.0
    assert found["room_candidate_ids"] == ("left", "right") and found["doorway_closure_ids"] == ("door",)
    assert found["exterior_physical_wall_authenticated"] is False and found["metric_area_issued"] is False


@pytest.mark.parametrize("tails", [(), (box(400, -60, 404, 900), box(-600, -51, -80, -47))])
def test_a_boundary_line_round_the_house_is_never_a_candidate_outline(tails):
    sheet = Sheet()
    house, = _house(sheet)
    assert house["status"] == "candidate" and house["edge_fraction_with_wall_depth"] == 1.0
    boundary = box(-80, -50, 400, 206)
    line = boundary.difference(boundary.buffer(-1.2, join_style=2))
    walls = box(0, 0, 300, 206).difference(unary_union([box(6, 6, 147, 194), box(153, 6, 294, 194)]))   # the house stands on the line
    yard = boundary.buffer(-1.2, join_style=2).difference(box(0, 0, 300, 206))
    rooms = [("left", box(6, 6, 147, 194)), ("yard", yard)]
    found, = outline.enclosed_wall_outlines(unary_union([walls, line, *tails]), [yard, box(6, 6, 147, 194), box(153, 6, 294, 194)], rooms,
                                            [("door", box(147, 80, 153, 130))])
    assert found["status"] == "unresolved" and found["reason_code"] == "edge_is_mostly_a_single_line"


def test_the_hollow_of_a_wall_is_not_a_room_behind_its_edge():
    hollow = box(1.2, 1.2, 298.8, 11.0)
    inner = box(12.2, 12.2, 287.8, 187.8)
    walls = box(0, 0, 300, 200).difference(unary_union([hollow, inner]))
    found, = outline.enclosed_wall_outlines(walls, [hollow, inner], [("hollow", hollow), ("inner", inner)], [("door", box(0, 80, 12, 130))])
    assert found["room_candidate_ids"] == ("inner",) and found["edge_fraction_with_wall_depth"] == 1.0


def test_a_table_of_cells_without_a_doorway_is_not_a_building():
    assert _house(Sheet(), door=False) == ()


def test_the_builder_reports_outlines_only_when_the_switch_is_on():
    sheet = _two_spaces(Sheet())
    assert _build(sheet, False).enclosed_wall_outlines == ()
    assert _build(sheet, True).enclosed_wall_outlines == ()      # an enclosure, but no doorway closes it


# --- the review path: last resort only -------------------------------------------------------------------------------------------

def _review(monkeypatch, *, label_in_ordinary_build, outlined_rooms=1, **kw):
    from pb_migration_contracts import EvidenceResolutionStatus as S
    words = ((10, 10, 20, 15, "PREP", 0, 0, 0), (70, 60, 80, 65, "STORE", 1, 0, 0))
    page = SimpleNamespace(get_text=lambda mode: words, get_drawings=lambda: ())

    def room(name, x, status=S.CANDIDATE):
        return SimpleNamespace(status=status, hole_count=0, record_id=name, edge_owner_ids=(("wall",),) * 4, bounding_closure_ids=(),
                               polygon_pdf_pts=((x, 0), (x + 100, 0), (x + 100, 100), (x, 100)), interior_hole_rings_pdf_pts=())

    calls = []

    def build(_drawings, **options):
        calls.append(options)
        if options.get("wall_outline_continuity"):
            rooms = tuple(room(f"parent{k}", 0) for k in range(outlined_rooms))
        else:
            rooms = (room("ordinary", 0 if label_in_ordinary_build else 400),)
        return SimpleNamespace(status=S.CANDIDATE, rings=rooms, closures=(), unresolved_gap_witnesses=(), unresolved_gap_witness_count=0)

    monkeypatch.setattr(ring, "build_layered_wall_doorway_room_rings", build)
    monkeypatch.setattr(runtime, "selected_view_opening_words", lambda *a, **k: ())
    monkeypatch.setattr(runtime, "recover_bounded_section_parent", lambda *a, **k: None)
    result = runtime.review_original_section_quantity([page], source_sha256=SHA, page_id="1", room_label="PREP", family="floor", **kw)
    return result, [bool(options.get("wall_outline_continuity")) for options in calls]


def test_a_label_no_other_reading_owns_becomes_a_section_of_one_parent_room(monkeypatch):
    result, switched = _review(monkeypatch, label_in_ordinary_build=False)
    assert switched == [False, False, True]
    assert result["status"] == "CANDIDATE" and result["parent_ring_evidence"] == "source_wall_outline_continuity"
    assert result["section_labels"] == ("PREP", "STORE") and result["quantity_owner_count"] == 1
    assert result["section_label_is_measurement_boundary"] is False
    assert result["candidate_area_m2"] is None and not result["measurement_authorized"] and not result["commercial_publishable"]


def test_a_label_already_owned_never_reaches_the_new_reading(monkeypatch):
    result, switched = _review(monkeypatch, label_in_ordinary_build=True)
    assert switched == [False] and "parent_ring_evidence" not in result


def test_a_directed_review_never_reaches_the_new_reading(monkeypatch):
    result, switched = _review(monkeypatch, label_in_ordinary_build=False, required_labels=("PREP",), excluded_labels=("STORE",))
    assert True not in switched and result["status"] == "ABSTAINED"


def test_two_possible_parent_rooms_abstain(monkeypatch):
    result, _switched = _review(monkeypatch, label_in_ordinary_build=False, outlined_rooms=2)
    assert result["status"] == "ABSTAINED" and result["reason"] == "section_parent_ring_unresolved_or_ambiguous"


@pytest.mark.parametrize("turned", [False, True])
@pytest.mark.parametrize("defect", [None, "no_paint", "broken_far_face", "missing_stem", "unshared_face", "excluded_stem"])
def test_painted_t_junction_requires_exact_native_faces_and_stem_paint(turned, defect):
    import fitz
    from pb_layered_wall_doorway_room_ring_shadow import _Gap
    doc = fitz.open()
    page = doc.new_page(width=100, height=100)
    def pt(x,y):
        return (y,x) if turned else (x,y)
    def line(a,b):
        page.draw_line(pt(*a),pt(*b),color=(0,0,0),width=.48)
    if defect != "no_paint":
        page.draw_rect(fitz.Rect(*pt(40,16),*pt(46,40)),color=None,fill=(1,1,1))
    offset=len(page.get_drawings())
    line((10,10),(43 if defect=="broken_far_face" else 90,10))
    line((10,16),(40,16))
    line((46,16),(90,16))
    line((40,16),(40,40))
    if defect!="missing_stem":
        line((46,16),(46,40))
    rows=page.get_drawings()
    left=(offset,offset+1)
    right=(offset+2,) if defect=="unshared_face" else (offset,offset+2)
    gap=_Gap(not turned,(10,16),40,46,left,right,True)
    results=outline.source_painted_t_junctions(rows,[gap],excluded_paths=(offset+3,) if defect=="excluded_stem" else ())
    if defect is None:
        assert len(results)==1
        assert results[0][0]==gap
        assert set(results[0][1])==set(range(len(rows)))
    else:
        assert not results


@pytest.mark.parametrize("turned", [False, True])
@pytest.mark.parametrize("defect", [None, "no_paint", "partial_paint", "broken_inner", "broken_outer", "wrong_depth", "excluded_back", "green_paint"])
def test_painted_recess_requires_paired_native_u_and_full_paint(turned, defect):
    from pb_layered_wall_doorway_room_ring_shadow import _Gap
    from shapely.geometry import Point
    doc = fitz.open()
    page = doc.new_page(width=200, height=200)
    def pt(s,t):
        return (t,s) if turned else (s,t)
    def line(a,b):
        page.draw_line(pt(*a),pt(*b),color=(0,0,0),width=.48)
    def paint(s0,t0,s1,t1):
        page.draw_rect(fitz.Rect(*pt(s0,t0),*pt(s1,t1)),color=None,fill=(0,1,0) if defect=="green_paint" else (1,1,1))
    if defect != "no_paint":
        paint(34,20,40,56)
        if defect != "partial_paint":
            paint(40,50,80,56)
        paint(80,20,86,56)
    start=len(page.get_drawings())
    for a,b in [((10,20),(40,20)),((80,20),(110,20)),((10,26),(34,26)),((86,26),(110,26)),
                ((40,20),(40,50)),((80,20),(80,50)),((40,50),(65 if defect=="broken_inner" else 80,50)),
                ((34,26),(34,56)),((86,26),(86,56)),
                ((34,56),(65 if defect=="broken_outer" else 86,56))]:
        line(a,b)
    rows=page.get_drawings()
    inner=_Gap(not turned,(19.4,20.6),40,80,(start,),(start+1,),True)
    outer=_Gap(not turned,(25.4,26.6),34,85 if defect=="wrong_depth" else 86,(start+2,),(start+3,),True)
    result=outline.source_painted_recess_bodies(rows,[inner,outer],excluded_paths=(start+6,) if defect=="excluded_back" else ())
    if defect is None:
        assert len(result)==1
        poly,ids,resolved=result[0]
        assert set(resolved)=={inner,outer}
        assert set(ids)==set(range(len(rows)))
        assert poly.covers(Point(pt(60,53)))
        assert not poly.intersects(Point(pt(60,35))) # the actual recess is open
        assert not poly.intersects(Point(pt(60,20))) # never close the original gap
    else:
        assert not result
