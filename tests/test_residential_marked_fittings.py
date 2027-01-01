"""Kitchens, laundries and bathrooms drawn in lines: what their letters and their outlines say."""
from collections import Counter

import fitz
import pytest
from shapely.geometry import Point

from pb_residential_drawn_fixtures import _Plan, drawn_fixtures

MM = 35.277778


class Sheet:
    def __init__(self):
        self.doc = fitz.open()
        self.page = self.doc.new_page(width=300, height=300)
        self.words = []

    def rect(self, x0, y0, x1, y1, **k):
        self.page.draw_rect(fitz.Rect(*(v / MM for v in (x0, y0, x1, y1))), width=0.3, **k)

    def line(self, x0, y0, x1, y1):
        self.page.draw_line((x0 / MM, y0 / MM), (x1 / MM, y1 / MM), width=0.3)

    def ring(self, x, y, r):
        self.page.draw_circle((x / MM, y / MM), r / MM, width=0.3)

    def word(self, text, x, y):
        self.words.append((x / MM - 3, y / MM - 3, x / MM + 3, y / MM + 3, text))

    def room(self, name, x0, y0, x1, y1):
        """A room in double-line walls."""
        self.rect(x0, y0, x1, y1)
        self.rect(x0 - 110, y0 - 110, x1 + 110, y1 + 110)
        return {"display_name": name, "polygon_pdf_pts": [[v / MM for v in p] for p in ((x0, y0), (x1, y0), (x1, y1), (x0, y1))]}

    def read(self, *rooms):
        walls = []
        for r in rooms:
            p = r["polygon_pdf_pts"]
            walls += [(a, b, 110.0) for a, b in zip(p, p[1:] + p[:1])]
        got = drawn_fixtures(self.page.get_drawings(), rooms, mm_per_pt=MM, walls=walls, words=self.words)
        return Counter(f["kind"] for f in got), got


def kitchen(s, name="KITCHEN"):
    room = s.room(name, 500, 500, 6000, 5000)
    s.line(500, 1100, 6000, 1100)
    for x in (2000, 2350):
        s.rect(x, 620, x + 300, 980)
        s.ring(x + 150, 800, 40)
    return room


def test_a_fridge_a_pantry_and_a_dishwasher_by_their_letters():
    s = Sheet()
    room = kitchen(s)
    for x0, x1, text in ((500, 1100, "PTY"), (5100, 6000, "REF"), (2800, 3400, "DW")):
        s.line(x0, 500, x0, 1100)
        s.line(x1, 500, x1, 1100)
        s.word(text, (x0 + x1) / 2, 800)
    kinds, got = s.read(room)
    assert kinds["fridge"] == kinds["pantry_cabinet"] == kinds["dishwasher"] == kinds["kitchen_bench"] == kinds["kitchen_sink"] == 1
    bench = next(f for f in got if f["kind"] == "kitchen_bench")
    assert bench["width_m"] == pytest.approx(4.0, abs=0.05)                     # no benchtop over the fridge or the pantry
    washer = next(f for f in got if f["kind"] == "dishwasher")
    assert washer["depth_m"] == 0.05 and washer["cy_pt"] * MM == pytest.approx(1100, abs=30)       # its front, under the top


def test_letters_with_nothing_drawn_round_them_place_nothing():
    s = Sheet()
    room = kitchen(s)
    s.word("REF", 4500, 3000)
    assert not s.read(room)[0]["fridge"]


def test_a_gas_cooktop_with_square_trivets_is_not_a_double_sink():
    s = Sheet()
    room = s.room("KITCHEN", 500, 500, 6000, 5000)
    s.line(500, 1100, 6000, 1100)
    s.rect(3000, 560, 3600, 1040)
    for x in (3020, 3310):
        s.rect(x, 590, x + 270, 1010)
        for y in (690, 910):
            s.ring(x + 135, y, 35)
    kinds, _ = s.read(room)
    assert kinds["cooktop"] == 1 and not kinds["kitchen_sink"]


def test_a_kitchen_read_as_one_with_a_laundry_is_still_a_kitchen():
    s = Sheet()
    room = kitchen(s, "KITCHEN / LAUNDRY")
    s.word("KITCHEN", 2500, 2500)
    s.word("LAUNDRY", 5000, 4500)
    kinds, _ = s.read(room)
    assert kinds["kitchen_bench"] == 1 and not kinds["laundry_cabinet"]


def test_a_laundry_marked_with_one_letter():
    plan = _Plan([], [], [("LDRY / LIVING / ENTRY", fitz_room())], MM)
    plan.named = {"L": [(20.0, 20.0)]}
    assert plan.room_at(22.0, 22.0) == "LDRY" and plan.room_at(120.0, 120.0) == "LIVING / ENTRY"


def fitz_room():
    from shapely.geometry import box
    return box(0, 0, 150, 150)


def test_a_square_basin_on_its_vanity():
    s = Sheet()
    room = s.room("ENS", 500, 500, 3000, 3500)
    s.rect(500, 500, 1700, 1000)
    s.rect(850, 580, 1330, 910)
    s.line(1090, 540, 1090, 640)
    for k in range(40):
        s.line(100, 4000 + 9 * k, 130, 4000 + 9 * k)
    assert s.read(room)[0]["vanity"] == 1


def test_a_shower_with_its_corner_cut_off():
    s = Sheet()
    room = s.room("ENS", 500, 500, 3000, 3500)
    for a, b in (((510, 510), (1400, 510)), ((1400, 510), (1400, 1000)), ((1400, 1000), (1000, 1400)), ((1000, 1400), (510, 1400)), ((510, 1400), (510, 510))):
        s.line(*a, *b)
    s.line(2990, 2000, 2995, 2000)
    for k in range(40):                                                          # other detail on the sheet
        s.line(100, 4000 + 9 * k, 130, 4000 + 9 * k)
    kinds, _ = s.read(room)
    assert kinds["shower"] == 1


def test_a_shower_by_its_name():
    s = Sheet()
    room = s.room("BATH", 500, 500, 3000, 3500)
    s.line(1400, 2600, 1400, 3500)
    s.line(500, 2600, 1400, 2600)
    for k in range(40):
        s.line(100, 4000 + 9 * k, 130, 4000 + 9 * k)
    assert not s.read(room)[0]["shower"]
    s.word("Shower", 950, 3000)
    assert s.read(room)[0]["shower"] == 1


def pan(s, x, y):
    """A cistern on the wall at y, with its pan before it."""
    s.rect(x - 190, y, x + 190, y + 170)
    s.page.draw_oval(fitz.Rect((x - 185) / MM, (y + 180) / MM, (x + 185) / MM, (y + 640) / MM), width=0.3)
    for k in range(40):
        s.line(100, 3200 + 9 * k, 130, 3200 + 9 * k)


def test_a_room_with_no_name_is_a_bathroom_by_its_toilet():
    s = Sheet()
    room = s.room("ROOM (no name on plan)", 500, 500, 3000, 3000)
    pan(s, 1500, 500)
    kinds, got = s.read(room)
    assert kinds["toilet"] == 1 and got[0]["room_name"] == "BATHROOM (toilet drawn)"


def test_a_bin_with_its_letter_in_it_is_no_toilet():
    s = Sheet()
    room = s.room("ROOM (no name on plan)", 500, 500, 3000, 3000)
    pan(s, 1500, 500)
    s.word("R", 1500, 910)
    assert not s.read(room)[0]["toilet"]


def test_a_room_that_prints_kitchen_is_not_made_a_bathroom():
    s = Sheet()
    room = s.room("ROOM (no name on plan)", 500, 500, 3000, 3000)
    pan(s, 1500, 500)
    s.word("KITCHEN", 2200, 2200)
    assert all(f["room_name"] != "BATHROOM (toilet drawn)" for f in s.read(room)[1])


def test_tiling_cut_by_a_doors_swing_is_no_pan():
    from shapely.geometry import Polygon

    from pb_residential_drawn_fixtures import _like_a_pan
    swing = Polygon([(0, 0), (10, 0), (10, 13), (7, 13), (3, 10), (1, 6)])
    oval = Point(0, 0).buffer(5)
    bin_ = Polygon([(0, 0), (10, 0), (10, 13), (0, 13)])
    assert not _like_a_pan({"poly": swing, "fills": 0.8}) and _like_a_pan({"poly": oval, "fills": 0.78}) and not _like_a_pan({"poly": bin_, "fills": 1.0})


def test_the_drum_in_a_washing_machine_is_no_sink():
    s = Sheet()
    room = s.room("LAUNDRY", 500, 500, 4000, 3500)
    s.line(500, 1100, 4000, 1100)
    s.rect(1000, 500, 1600, 1100)
    s.rect(1100, 600, 1500, 1000)
    s.ring(1300, 800, 40)
    s.word("WM", 1300, 800)
    for k in range(40):
        s.line(100, 3200 + 9 * k, 130, 3200 + 9 * k)
    kinds, _ = s.read(room)
    assert kinds["washing_machine"] == 1 and not kinds["kitchen_sink"]


def test_overhead_cupboards_are_the_broken_line_over_a_bench():
    s = Sheet()
    room = kitchen(s)
    for x in range(500, 2900, 120):                                    # 2,380 mm of dashes 330 off the wall
        s.line(x, 830, x + 70, 830)
    kinds, got = s.read(room)
    over = [f for f in got if f["kind"] == "overhead_cupboard"]
    assert len(over) == 1 and over[0]["wall_side"] == "north" and over[0]["width_m"] == pytest.approx(2.35, abs=0.1) and over[0]["depth_m"] == pytest.approx(0.33, abs=0.02)


def test_a_bench_with_no_line_over_it_has_no_overhead_cupboards():
    s = Sheet()
    assert not s.read(kitchen(s))[0]["overhead_cupboard"]


def test_cupboards_fill_a_run_in_the_widths_they_are_made():
    from pb_vr_ordered_geometry_exporter import _cupboards_along, _opening_behind

    got = _cupboards_along(1.0, 3.4)
    assert [w for _m, w in got] == [900, 900, 600] and got[0][0] == pytest.approx(1.45) and got[-1][0] == pytest.approx(3.1)
    assert _cupboards_along(0.0, 0.2) == []
    wall = {"proposalId": "w", "openings": [{"offsetM": 1.0, "widthM": 1.0, "sillHeightM": 0.9, "heightM": 1.2}]}
    at = lambda x: {"hostId": "draft-wall:w", "anchor": {"offsetM": x}}
    assert _opening_behind([wall], at(1.5), 600, 1.5, 2.2) and not _opening_behind([wall], at(0.6), 600, 1.5, 2.2)


def test_a_boxy_pan_is_believed_only_in_a_named_bathroom():
    from types import SimpleNamespace

    from pb_residential_drawn_fixtures import _square_pan

    from shapely.geometry import Polygon

    poly = Polygon([(0, 0), (11, 0), (11, 13), (0, 13)])
    s = {"poly": poly, "fills": 0.99, "long": 13 * MM, "short": 11 * MM}
    at = lambda name: SimpleNamespace(room_at=lambda x, y: name)
    assert _square_pan(s, at("ENS")) and not _square_pan(s, at("Unlabelled region 55")) and not _square_pan({**s, "fills": 0.95}, at("ENS"))


def test_a_small_bathroom_keeps_the_one_shape_most_like_a_pan():
    from types import SimpleNamespace

    from shapely.geometry import box

    from pb_residential_drawn_fixtures import _one_to_a_bathroom

    plan = SimpleNamespace(rooms=[("BATH", box(0, 0, 2000 / MM, 2500 / MM)), ("AMENITIES", box(100, 0, 100 + 5000 / MM, 5000 / MM))])
    small = [{"c": (10, 10), "even": 0.9}, {"c": (30, 30), "even": 1.0}]
    big = [{"c": (110, 10), "even": 0.9}, {"c": (150, 30), "even": 1.0}]
    assert [t["c"] for t in _one_to_a_bathroom(small + big, plan, MM)] == [(30, 30), (110, 10), (150, 30)]


def _wet_plan(strokes, name="BATH", w=2600, h=1800):
    from shapely.geometry import box

    from pb_residential_drawn_fixtures import _Plan

    room = box(0, 0, w / MM, h / MM)
    edges = [((a[0], a[1]), (b[0], b[1]), 0) for a, b in zip(room.exterior.coords, room.exterior.coords[1:])]
    return _Plan([*strokes, *edges], [], [(name, room)], MM, (40.0, 55.0))


def _mixer(x, y):
    return [((x / MM, (y + 12 * k) / MM), ((x + 60) / MM, (y + 12 * k + 5) / MM), 0) for k in range(12)]


def test_glass_standing_out_from_the_wall_before_a_mixer_is_a_shower():
    from pb_residential_drawn_fixtures import _screened_showers

    glass = [((1600 / MM, 1100 / MM), (1600 / MM, 1800 / MM), 0)]
    got = _screened_showers([*glass, *_mixer(2400, 800)], _wet_plan(glass), [], MM)
    assert len(got) == 1 and got[0] == pytest.approx((1600 / MM, 0, 2600 / MM, 1800 / MM), abs=0.01)
    assert not _screened_showers(glass, _wet_plan(glass), [], MM)                                      # no mixer
    from shapely.geometry import box

    assert not _screened_showers([*glass, *_mixer(2400, 800)], _wet_plan(glass), [box(2000 / MM, 200 / MM, 2400 / MM, 700 / MM)], MM)      # a toilet stands there
    assert not _screened_showers([*glass, *_mixer(2400, 800)], _wet_plan(glass, "BED"), [], MM)
    assert not _screened_showers([*glass, *_mixer(2400, 800)], _wet_plan(glass, "WC"), [], MM)
    assert not _screened_showers([*glass, *_mixer(2400, 800)], _wet_plan(glass), [], MM, [(0, 0, 900 / MM, 900 / MM)])       # the room has its shower
    beyond = [((3500 / MM, 0), (3500 / MM, 1800 / MM), 0)]                                             # a line past the room's own wall
    assert not _screened_showers([*beyond, *_mixer(3000, 800)], _wet_plan(beyond), [], MM)


def test_a_tray_inside_a_tray_needs_its_waste():
    from shapely.geometry import Point, box

    from pb_residential_drawn_fixtures import _ringed_trays, _shape

    outer, inner, waste = box(0, 0, 900 / MM, 900 / MM), box(50 / MM, 50 / MM, 850 / MM, 850 / MM), Point(450 / MM, 450 / MM).buffer(40 / MM)
    shapes = [_shape(q, MM) for q in (outer, inner, waste)]
    plan = _wet_plan([])
    assert len(_ringed_trays(shapes, plan, MM)) == 1 and not _ringed_trays(shapes[:2], plan, MM)


def test_a_hob_is_known_by_four_marks_or_a_row_of_knobs():
    from shapely.geometry import Point, box

    from pb_residential_drawn_fixtures import _shape, _tops_by_their_marks

    plan = _wet_plan([], "KITCHEN")
    plan.tops = [box(0, 0, 600 / MM, 500 / MM)]
    square = lambda x, y, w: box((x - w / 2) / MM, (y - w / 2) / MM, (x + w / 2) / MM, (y + w / 2) / MM)
    marks = [_shape(square(x, y, 180), MM) for x in (160, 440) for y in (130, 370)]
    knobs = [_shape(Point(x / MM, 460 / MM).buffer(15 / MM), MM) for x in (120, 220, 320, 420)]
    assert len(_tops_by_their_marks(marks, plan, MM)) == 1 and len(_tops_by_their_marks(knobs, plan, MM)) == 1
    assert not _tops_by_their_marks(marks[:3], plan, MM) and not _tops_by_their_marks(knobs[:3], plan, MM) and not _tops_by_their_marks([], plan, MM)


def test_letters_only_drawn_are_read_beside_the_text():
    from pb_residential_source_fixtures import words_read_both_ways

    native = [(10 * k, 0, 10 * k + 8, 8, f"T{k}") for k in range(12)]
    ocr = [(21, 1, 27, 7, "T2"), (200, 100, 210, 108, "FR")]
    assert [w[4] for w in words_read_both_ways(native, ocr)][-1] == "FR" and len(words_read_both_ways(native, ocr)) == 13
    assert words_read_both_ways(native[:3], ocr) == ocr and words_read_both_ways(native, None) == native and words_read_both_ways([], None) == []


def test_an_island_under_a_bulkhead_line_with_a_wide_overhang():
    s = Sheet()
    room = s.room("KITCHEN / LIVING", 500, 500, 8500, 6500)
    s.rect(2000, 2500, 5000, 3570)
    s.line(1700, 2500, 5300, 2500)                                                     # the bulkhead's line along its front
    s.rect(3600, 3080, 4300, 3500), s.rect(3630, 3110, 3930, 3470), s.rect(3970, 3110, 4270, 3470)
    s.ring(3780, 3290, 35), s.ring(4120, 3290, 35)
    kinds, got = s.read(room)
    island = next(f for f in got if f["kind"] == "kitchen_island")
    assert kinds["kitchen_sink"] == 1 and abs(island["width_m"] - 3.0) < 0.06 and abs(island["depth_m"] - 1.07) < 0.06


def test_a_fridge_space_marked_fs_holds_a_fridge():
    s = Sheet()
    room = kitchen(s)
    s.line(5100, 500, 5100, 1100), s.line(6000, 500, 6000, 1100), s.word("fs", 5550, 800)
    kinds, _got = s.read(room)
    assert kinds["fridge"] == kinds["kitchen_bench"] == 1
