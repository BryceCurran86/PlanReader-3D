"""Tiled faces of interior elevations: drawn synthetically at 1:50, read back by their own proof."""
from types import SimpleNamespace

import fitz
import pytest

from pb_layered_plan_publication import faces_left_out, open_spaces
from pb_source_tiled_face import read_tiled_faces

MM = 72 / 25.4 / 50                                                   # points per millimetre at 1:50
X, FLOOR = 100.0, 400.0
GREY, PALE, BLACK, WHITE = (0.75,) * 3, (0.42,) * 3, (0, 0, 0), (1, 1, 1)


def at(x, y):
    return fitz.Point(X + x * MM, FLOOR - y * MM)


def face(page, x0, y0, x1, y1, colour=GREY, hole=None, joints=True):
    shape = page.new_shape()
    rings = [[(x0, y0), (x1, y0), (x1, y1), (x0, y1)]] + ([hole] if hole else [])
    for ring in rings:
        points = [at(*p) for p in ring]
        for a, b in zip(points, points[1:] + points[:1]):
            shape.draw_line(a, b)
    shape.finish(color=None, fill=WHITE, even_odd=True)
    shape.commit()
    if joints:
        page.draw_line(at(x0, (y0 + y1) / 2), at(x1, (y0 + y1) / 2), color=colour, width=0.43)


def sheet(draw, *, scale="Scale 1:50", tag=190, dx=0.0, dy=0.0, lengths=(900, 1200, 2700)):
    global X, FLOOR
    X, FLOOR = 100.0 + dx, 400.0 + dy
    doc = fitz.open()
    page = doc.new_page(width=800, height=600)
    page.draw_line(at(0, 0), at(2700, 0), color=BLACK, width=0.71)
    draw(page)
    if tag:
        page.insert_text(at(-250, -420), f"{tag} TILES", fontsize=6, rotate=90)
    page.insert_text(at(0, -900), "Bath A", fontsize=14)
    for i in range(6):
        page.insert_text((20, 500 + 9 * i), "general note words", fontsize=6)
    page.insert_text(at(0, -1100), scale, fontsize=6)
    seen = [SimpleNamespace(value=v, endpoints=((10.0, 10.0), (10.0 + v * MM, 10.0))) for v in lengths]
    out = fitz.open(stream=doc.tobytes())[0]
    X, FLOOR = 100.0, 400.0
    return read_tiled_faces(out.get_text("words"), out.get_drawings(), seen)


def skirting(page):
    face(page, 0, 0, 960, 190)
    face(page, 1900, 0, 2700, 190)


def sizes(reading):
    return [(round(f.width_mm), round(f.height_mm), f.area_m2) for f in reading.faces]


def test_a_skirting_is_measured_only_where_it_is_drawn():
    r = sheet(skirting)
    assert r.reason == "read" and r.scale == 50
    assert [(w, h) for w, h, _a in sizes(r)] == [(960, 190), (800, 190)]
    assert sum(a for *_s, a in sizes(r)) == pytest.approx(1.76 * 0.19, abs=1e-3)
    assert {f.title for f in r.faces} == {"Bath A"} and all(f.on_floor for f in r.faces)


def test_moving_the_drawing_changes_nothing():
    assert sizes(sheet(skirting)) == sizes(sheet(skirting, dx=37.0, dy=-21.0)) == sizes(sheet(lambda p: (
        face(p, 1900, 0, 2700, 190), face(p, 0, 0, 960, 190))))


def test_a_splashback_is_tile_by_the_joints_it_shares_and_a_window_is_cut_out():
    def draw(page):
        skirting(page)
        face(page, 0, 850, 600, 1050)
        face(page, 1000, 0, 1850, 1050, hole=[(1200, 600), (1600, 600), (1600, 1000), (1200, 1000)])
    got = {(w, h): a for w, h, a in sizes(sheet(draw))}
    assert got[(600, 200)] == pytest.approx(0.12, abs=1e-3)
    assert got[(850, 1050)] == pytest.approx(0.85 * 1.05 - 0.16, abs=2e-3)


@pytest.mark.parametrize("draw", [
    lambda p: face(p, 0, 0, 960, 190, joints=False),                  # a plain white panel
    lambda p: face(p, 0, 0, 960, 300),                                # ruled, but not the printed height
    lambda p: face(p, 0, 0, 12, 190),                                 # a tile seen edge on
])
def test_look_alikes_are_not_tiles(draw):
    assert sheet(draw).faces == ()


def test_other_joints_and_other_views_are_left_out():
    def draw(page):
        skirting(page)
        face(page, 0, 850, 600, 1050, colour=PALE)                    # a brick pattern no note or height names
        face(page, 4000, 850, 4600, 1050)                             # no proven elevation there
    assert len(sheet(draw).faces) == 2


@pytest.mark.parametrize("change,reason", [
    (dict(tag=None), "no_tile_height_or_note"),
    (dict(scale="Scale NTS"), "sheet_scale_not_proven_by_its_printed_lengths"),
    (dict(scale="Scale 1:100"), "sheet_scale_not_proven_by_its_printed_lengths"),       # the title block is wrong
    (dict(lengths=(900, 1200)), "sheet_scale_not_proven_by_its_printed_lengths"),
])
def test_an_unproven_sheet_gives_nothing(change, reason):
    r = sheet(skirting, **change)
    assert r.reason == reason and r.faces == ()


def recess(page, x0, y0, x1, y1, open_side):
    """A cut through a recess: light, with heavy lines round the back and both ends."""
    face(page, x0, y0, x1, y1, joints=False)
    edges = {"left": ((x0, y0), (x0, y1)), "right": ((x1, y0), (x1, y1)), "low": ((x0, y0), (x1, y0)), "high": ((x0, y1), (x1, y1))}
    for name, (a, b) in edges.items():
        if name != open_side:
            page.draw_line(at(*a), at(*b), color=BLACK, width=0.71)


def niche(*cuts):
    def draw(page):
        skirting(page)
        face(page, 800, 1100, 1400, 1500)
        for cut in cuts:
            recess(page, *cut)
    return {(round(f.width_mm), round(f.height_mm)): f.recess_mm for f in sheet(draw).faces}[(600, 400)]


SECTION, PLAN = (2760, 1100, 2820, 1500, "left"), (3500, 3000, 4100, 3060, "low")


def test_a_niche_depth_needs_two_views_that_agree():
    assert niche(SECTION, PLAN) == pytest.approx(60.0, abs=0.3)
    assert niche(SECTION, (3500, 2400, 3560, 3000, "right")) == pytest.approx(60.0, abs=0.3)     # the plan stands upright
    assert niche(SECTION) is None and niche() is None
    assert niche(SECTION, (3500, 3000, 4100, 3090, "low")) is None                               # 60 and 90
    assert niche(SECTION, (3500, 3000, 4000, 3060, "low")) is None                               # another size


def kitchen(joints="both", note="SPLASHBACK", bench=True):
    def draw(page):
        face(page, 600, 900, 2100, 1600, joints=joints is not None)
        if joints == "both":
            page.draw_line(at(1300, 900), at(1300, 1600), color=GREY, width=0.43)
        if bench:
            page.draw_line(at(600, 900), at(2100, 900), color=BLACK, width=0.71)
        page.insert_text(at(700, 2500), note, fontsize=6)
        start = fitz.Point(at(700, 2500).x - 2, at(700, 2500).y - 2)
        page.draw_line(start, fitz.Point(at(650, 0).x, start.y), color=BLACK, width=0.3)
        page.draw_line(fitz.Point(at(650, 0).x, start.y), at(650, 1400), color=BLACK, width=0.3)
    return sheet(draw, tag=None)


def test_a_splashback_ruled_like_tiles_is_tiles():
    found = kitchen().faces
    assert [(round(f.width_mm), round(f.height_mm), f.proof, f.on_floor, f.title) for f in found] == [
        (1500, 700, "splashback_note", False, "Bath A")]
    assert found[0].area_m2 == pytest.approx(1.05, abs=2e-3)


@pytest.mark.parametrize("change", [dict(joints=None), dict(joints="one way"), dict(note="NO SPLASHBACK"), dict(note="MIRROR")])
def test_a_splashback_of_something_else_is_not_tiles(change):
    assert kitchen(**change).faces == ()


def drawn(box, w, h, area=None, floor=(0, 0, 0, 0), tags=(), recess=None):
    return SimpleNamespace(box=box, width_mm=w, height_mm=h, area_m2=w * h / 1e6 if area is None else area, floor=floor,
                           on_floor=True, title="T", tag_boxes=tags, recess_mm=recess)


def zone(box, w=None, h=None, status="RESOLVED", less=()):
    area = None if w is None else w * h / 1e6 - sum(a * b for a, b in less) / 1e6
    return SimpleNamespace(zone_pdf_pts=box, width_mm=w, height_mm=h, area_m2=area, status=status, deduction_mm=less)


def test_what_a_measured_zone_carries_is_not_counted_again():
    shower, niche, bay = drawn((0, 0, 50, 100), 900, 1800), drawn((10, 10, 20, 20), 180, 180), drawn((50, 40, 100, 100), 900, 1100)
    entries, _answered, unsure = faces_left_out([zone((0, 0, 100, 100), 900, 1800)], [shower, niche, bay])
    assert [(e[1], e[2]) for e in entries] == [((bay.box,), 0.99)] and not unsure


@pytest.mark.parametrize("backs,less,count", [
    ([(600, 400)], ((600, 400),), 1),
    ([(600, 400)], ((600, 400), (1210, 600)), 1),                     # the window beside it stays deducted
    ([], ((600, 400),), 0),                                           # no tiles drawn on its back
    ([(500, 400)], ((600, 400),), 0),                                 # not the opening that was deducted
    ([(600, 400), (600, 400)], ((600, 400),), 0),                     # which of the two was deducted?
    ([(600, 400)], (), 0),                                            # nothing deducted, so already counted
])
def test_a_tiled_niche_back_is_counted_once(backs, less, count):
    wall = drawn((0, 0, 100, 150), 1800, 2700)
    faces = [wall, *(drawn((10 + 40 * i, 40, 40 + 40 * i, 60), w, h) for i, (w, h) in enumerate(backs))]
    entries, _a, unsure = faces_left_out([zone((0, 0, 100, 150), 1800, 2700, less=less)], faces)
    assert [(e[2], e[4]) for e in entries] == [(0.24, "niche back")] * count and not unsure


def test_the_sides_of_a_niche_follow_from_its_drawn_depth():
    faces = [drawn((0, 0, 100, 150), 1800, 2700), drawn((10, 40, 40, 60), 600, 400, recess=60.0)]
    entries, _a, _u = faces_left_out([zone((0, 0, 100, 150), 1800, 2700, less=((600, 400),))], faces)
    assert [(e[2], e[4]) for e in entries] == [(0.24, "niche back"), (0.12, "niche sides")]


def test_a_face_that_runs_past_a_zone_keeps_only_the_rest():
    wall = drawn((0, 0, 150, 100), 2700, 1800)
    entries, answered, unsure = faces_left_out([zone((100, 0, 150, 100), 900, 1800), zone((0, 50, 90, 100), status="ABSTAINED")], [wall])
    assert [e[2] for e in entries] == [pytest.approx(3.24)] and len(answered) == 1 and not unsure
    entries, _a, unsure = faces_left_out([zone((100, 0, 150, 100), 900, 1800, less=((600, 400),))], [wall])
    assert entries == [] and unsure == [wall]


def test_a_face_that_shares_part_of_a_zone_is_listed_not_guessed():
    wall = drawn((50, 0, 150, 100), 1800, 1800)
    entries, _a, unsure = faces_left_out([zone((0, 0, 100, 100), 1700, 1800)], [wall])
    assert entries == [] and unsure == [wall]


def test_the_pieces_of_one_strip_are_one_entry():
    a, b = drawn((0, 90, 20, 100), 360, 190, tags=((200, 110, 208, 120),)), drawn((60, 90, 70, 100), 180, 190)
    entries, answered, _u = faces_left_out([zone((200, 110, 208, 120), status="ABSTAINED")], [b, a])
    assert [(len(e[1]), e[2]) for e in entries] == [(2, pytest.approx(0.1026))] and len(answered) == 1


def word(text, x, y, block, line=0):
    return (x, y, x + 6 * len(text), y + 10, text, block, line, 0)


ROWS = [SimpleNamespace(label="LIVING AREA", amount_m2=90), SimpleNamespace(label="PORCH AREA", amount_m2=7),
        SimpleNamespace(label="UNIT PORCH AREA", amount_m2=2)]
SPACES = [word("PORCH", 100, 100, 1), word("TILES", 100, 111, 2), word("PORCH", 300, 100, 3), word("TILES", 300, 111, 4)]


def test_a_porch_takes_the_area_table_when_every_one_is_accounted_for():
    assert [(r.label, f) for r, f in open_spaces(ROWS, SPACES, [])] == [("PORCH AREA", "TILES"), ("UNIT PORCH AREA", "TILES")]
    assert [(r.label, f) for r, f in open_spaces(ROWS, SPACES[::-1], [])] == [("PORCH AREA", "TILES"), ("UNIT PORCH AREA", "TILES")]


@pytest.mark.parametrize("words,rooms", [
    (SPACES[:2], []),                                                                  # one porch, two table rows
    ([*SPACES[:3], word("CONCRETE", 300, 111, 4)], []),                                # two finishes: which is which?
    ([*SPACES[:3], word("TILES", 300, 111, 4), word("UNDER", 330, 111, 4)], []),       # a note, not a label
    ([*SPACES[:3], word("TILES", 300, 160, 4)], []),                                   # too far under the name
    (SPACES, [(90, 90, 150, 130)]),                                                    # one is an enclosed room
])
def test_a_porch_that_is_not_settled_gets_no_area(words, rooms):
    assert open_spaces(ROWS, words, rooms) == []


def test_independent_finish_heights_share_one_elevation_without_merging():
    floor=(0,99,100,100)
    tall=drawn((0,0,40,100),900,2400,floor=floor)
    band=drawn((40,90,100,100),1350,200,floor=floor)
    entries,_,unsure=faces_left_out([], [tall,band])
    assert not unsure
    assert sorted((e[3],e[2]) for e in entries)==[(200,0.27),(2400,2.16)]


def test_crossing_unallocated_finish_heights_are_not_double_counted():
    a=drawn((0,0,60,100),900,2400)
    b=drawn((40,80,100,100),900,480)
    independent=drawn((150,90,180,100),450,200)
    for faces in ([a,b,independent],[independent,b,a]):
        entries,_,unsure=faces_left_out([],faces)
        assert len(entries)==1 and entries[0][1]==(independent.box,)
        assert {f.box for f in unsure}=={a.box,b.box}
