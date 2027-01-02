"""Kitchens, bathrooms and laundries are read from what the plan draws: each fitting at its place, its size and the way it faces."""
import fitz

from pb_residential_drawn_fixtures import drawn_fixtures

MM = 35.0


def pt(v):
    return v / MM


def line(*points, dashed=False):
    p = [(pt(x), pt(y)) for x, y in points]
    xs, ys = [q[0] for q in p], [q[1] for q in p]
    return {"type": "s", "color": (0, 0, 0), "width": 0.2, "dashes": "[3 3] 0" if dashed else "[] 0",
            "items": [("l", fitz.Point(*a), fitz.Point(*b)) for a, b in zip(p, p[1:])], "rect": (min(xs), min(ys), max(xs), max(ys))}


def rect(x0, y0, x1, y1):
    return line((x0, y0), (x1, y0), (x1, y1), (x0, y1), (x0, y0))


def rounded(x0, y0, x1, y1, c=60):
    return line((x0 + c, y0), (x1 - c, y0), (x1 - c / 3, y0 + c / 3), (x1, y0 + c), (x1, y1 - c), (x1 - c / 3, y1 - c / 3), (x1 - c, y1), (x0 + c, y1),
                (x0 + c / 3, y1 - c / 3), (x0, y1 - c), (x0, y0 + c), (x0 + c / 3, y0 + c / 3), (x0 + c, y0))


def ring(x, y, r):
    import math
    return line(*[(x + r * math.cos(k * math.pi / 12), y + r * math.sin(k * math.pi / 12)) for k in range(25)])


def room(name, x0, y0, x1, y1):
    return {"display_name": name, "polygon_pdf_pts": [[pt(x0), pt(y0)], [pt(x1), pt(y0)], [pt(x1), pt(y1)], [pt(x0), pt(y1)]]}


def house(x1, y1):
    return [rect(0, 0, x1, y1), rect(-90, -90, x1 + 90, y1 + 90)]


def walls(x1, y1):
    c = [(-45, -45), (x1 + 45, -45), (x1 + 45, y1 + 45), (-45, y1 + 45)]
    return [((pt(a[0]), pt(a[1])), (pt(b[0]), pt(b[1])), 90.0) for a, b in zip(c, [*c[1:], c[0]])]


def read(drawings, rooms, size, words=()):
    return drawn_fixtures([*house(*size), *drawings], rooms, mm_per_pt=MM, walls=walls(*size), words=words)


KITCHEN = [rect(1000, 0, 4000, 600), rect(2100, 60, 2700, 540), *[ring(x, y, 80) for x in (2250, 2550) for y in (180, 420)],
           rect(1200, 1700, 3800, 2600), rounded(2200, 1800, 2560, 2200), rounded(2600, 1800, 2960, 2200), ring(2380, 2000, 30), ring(2780, 2000, 30)]


def test_a_kitchen_has_its_bench_on_the_wall_and_its_island_before_it():
    got = {f["kind"]: f for f in read(KITCHEN, [room("KITCHEN", 0, 0, 5000, 5000)], (5000, 5000))}
    assert set(got) == {"kitchen_bench", "cooktop", "kitchen_island", "kitchen_sink"}
    bench, island = got["kitchen_bench"], got["kitchen_island"]
    assert (round(bench["width_m"], 1), round(bench["depth_m"], 1), bench["turn"], bench["wall_side"]) == (3.0, 0.6, 0, "north")
    assert (round(island["width_m"], 1), round(island["depth_m"], 1), island["turn"]) == (2.6, 0.9, 2), "its drawers face the cook"
    assert got["cooktop"]["host_kind"] == "kitchen_bench" and got["cooktop"]["bench"] == bench["bench"]
    assert got["kitchen_sink"]["host_kind"] == "kitchen_island" and got["kitchen_sink"]["bench"] == island["bench"]


def test_a_plain_outline_before_the_cooktop_is_an_island_and_a_table_with_chairs_is_not():
    plain = KITCHEN[:7]
    space = [room("KITCHEN / DINING", 0, 0, 5000, 5000)]
    assert "kitchen_island" in {f["kind"] for f in read(plain, space, (5000, 5000))}
    chairs = [rect(x, y, x + 400, y + 400) for x in (1500, 2300, 3100) for y in (1500, 2400)]
    assert "kitchen_island" not in {f["kind"] for f in read([*plain, *chairs], space, (5000, 5000))}


def test_a_bathroom_has_its_vanity_bath_and_shower_where_they_are_drawn():
    drawings = [rect(0, 1000, 550, 2200), rounded(100, 1400, 450, 1800), ring(275, 1600, 25),
                rect(1300, 2250, 3000, 3000), rounded(1370, 2320, 2930, 2930, 150),
                rect(2100, 0, 3000, 900), line((2100, 0), (3000, 900)), line((3000, 0), (2100, 900))]
    got = {f["kind"]: f for f in read(drawings, [room("BATH", 0, 0, 3000, 3000)], (3000, 3000))}
    assert set(got) == {"vanity", "bath", "shower"}
    assert (round(got["vanity"]["width_m"], 1), got["vanity"]["turn"], got["vanity"]["wall_side"]) == (1.2, 1, "west")
    assert round(got["bath"]["width_m"], 1) == 1.7 and got["bath"]["turn"] == 0
    b = [round(v * MM, -2) for v in got["shower"]["bounds_pt"]]
    assert b == [2100, 0, 3000, 900]


def test_robe_shelves_beds_and_tiles_are_no_fittings():
    tiles = [line((x, 0), (x, 4000)) for x in range(300, 4000, 300)] + [line((0, y), (4000, y)) for y in range(300, 4000, 300)]
    bed = [rect(1000, 0, 2500, 2000), rounded(1100, 50, 1700, 400), rounded(1800, 50, 2400, 400)]
    assert read([*tiles, *bed], [room("BED 1", 0, 0, 4000, 4000)], (4000, 4000)) == []


def _kinds(*args):
    return sorted(f["kind"] for f in read(*args))


SAID = [(pt(300), pt(400), pt(700), pt(500), "900x1500", 0, 0, 0)]


def test_a_plain_tray_is_known_by_its_printed_size_and_its_drain():
    # a towel rail's box gives the plan enough ink to be read
    tray, drain, other = rect(0, 0, 1500, 900), ring(750, 200, 45), [ring(2700, 2100, 30), ring(2700, 1900, 30)]
    rooms = [room("ENS", 0, 0, 3000, 2400)]
    assert "shower" in _kinds([tray, drain, *other], rooms, (3000, 2400), SAID)
    assert "shower" not in _kinds([tray, *other], rooms, (3000, 2400), SAID)        # clear floor space has no drain
    assert "shower" not in _kinds([tray, drain, *other], rooms, (3000, 2400))       # nor is a tray guessed where no size is printed


def test_a_height_noted_beside_a_tray_is_no_side_of_it():
    tray, shelf, drain, other = rect(0, 100, 1500, 1000), rect(0, 0, 1500, 1200), ring(750, 550, 45), [ring(2700, 2100, 30), ring(2700, 1900, 30)]
    note = (pt(600), pt(200), pt(800), pt(300), "1200", 0, 0, 0)
    found = read([tray, shelf, drain, *other], [room("ENS", 0, 0, 3000, 2400)], (3000, 2400), [*SAID, note])
    assert [[round(v * MM, -2) for v in f["bounds_pt"]] for f in found if f["kind"] == "shower"] == [[0, 100, 1500, 1000]]


def test_a_washing_machine_space_is_no_tub():
    rooms = [room("LAUNDRY", 0, 0, 3000, 2400)]
    ink = [rect(0, 0, 2000, 600), rounded(900, 100, 1300, 500), ring(2700, 2100, 30), ring(2700, 1900, 30)]
    assert "kitchen_sink" in _kinds(ink, rooms, (3000, 2400))
    assert "kitchen_sink" not in _kinds(ink, rooms, (3000, 2400), [(pt(1050), pt(270), pt(1150), pt(330), "WM", 0, 0, 0)])


def test_an_island_is_whole_though_its_stools_break_its_line():
    drawings = [rect(1000, 0, 4000, 600), rect(2100, 60, 2700, 540), *[ring(x, y, 80) for x in (2250, 2550) for y in (180, 420)],
                rect(1200, 1700, 3800, 2600), rounded(2200, 1800, 2560, 2200), ring(2380, 2000, 30), *[ring(x, 2600, 150) for x in (1500, 2100, 2700, 3300)]]
    island = next(f for f in read(drawings, [room("KITCHEN", 0, 0, 5000, 4000)], (5000, 4000)) if f["kind"] == "kitchen_island")
    assert round(island["width_m"], 1) == 2.6


def test_benches_meet_in_their_corner_and_run_round_a_leg():
    # a sink bench on the back wall, a cooktop bench on the left one, and a leg out from the sink bench with no wall behind it
    drawings = [line((600, 600), (2200, 600)), line((2200, 600), (2200, 2400)), line((2200, 2400), (2900, 2400)), line((2900, 2400), (2900, 0)),
                rounded(1300, 100, 1700, 500), ring(1500, 300, 30),
                line((600, 600), (600, 3000)), line((0, 3000), (600, 3000)), rect(60, 1200, 540, 1800), *[ring(x, y, 80) for x in (180, 420) for y in (1350, 1650)]]
    found = read(drawings, [room("KITCHEN", 0, 0, 5000, 4000)], (5000, 4000))
    back = next(f for f in found if f["kind"] == "kitchen_bench" and f["wall_side"] == "north")
    leg = next(f for f in found if f["kind"] == "kitchen_island")
    assert [round(v * MM, -2) for v in back["bounds_pt"]] == [0, 0, 2900, 600]
    assert [round(v * MM, -2) for v in leg["bounds_pt"]] == [2200, 600, 2900, 2400]


def test_a_cooktop_read_slightly_through_the_wall_behind_it_ends_at_that_wall():
    # Double-faced wall at y=0 (thickness 100mm -> faces at y=-100 and y=0); bench along y=0..600;
    # cooktop box accidentally extends 60mm into the wall (y=-60..540) because of a line on the other side.
    wall = [line((-500, -100), (2500, -100)), line((-500, 0), (2500, 0))]
    bench = [line((0, 600), (2000, 600)), line((0, 0), (0, 600)), line((2000, 0), (2000, 600))]
    cooktop = [rect(700, -60, 1300, 540), *[ring(x, y, 80) for x in (850, 1150) for y in (90, 390)]]
    found = read([*wall, *bench, *cooktop], [room("KITCHEN", 0, 0, 2000, 3000)], (2000, 3000))
    hob = next(f for f in found if f["kind"] == "cooktop")
    assert round(hob["bounds_pt"][1] * MM, -1) == 0


def test_a_vanity_whose_wall_line_is_broken_at_the_tap_is_read_whole():
    bath = [rect(1300, 2250, 3000, 3000), rounded(1370, 2320, 2930, 2930, 150)]
    vanity = [line((550, 1000), (550, 2200)), line((0, 1000), (550, 1000)), line((0, 2200), (550, 2200)), rounded(100, 1400, 450, 1800), ring(275, 1600, 25)]
    outside = [line((-90, -90), (3090, -90)), line((3090, -90), (3090, 3090)), line((3090, 3090), (-90, 3090)), line((0, 0), (3000, 0)), line((3000, 0), (3000, 3000)), line((0, 3000), (3000, 3000))]
    wall = [line((0, 0), (0, 1550)), line((0, 1650), (0, 3000))]                # broken where the tap crosses it
    got = drawn_fixtures([*outside, *wall, *vanity, *bath], [room("BATH", 0, 0, 3000, 3000)], mm_per_pt=MM, walls=walls(3000, 3000), words=())
    found = [f for f in got if f["kind"] == "vanity"]
    assert len(found) == 1 and round(found[0]["width_m"], 1) == 1.2 and found[0]["wall_side"] == "west"


def test_the_rings_of_a_basins_tap_are_no_burners_in_a_bathroom():
    drawings = [rect(0, 1000, 550, 2200), ring(275, 1600, 190), ring(275, 1600, 165), *[ring(x, y, 32) for x in (160, 400) for y in (1480, 1720)]]
    got = [f["kind"] for f in read(drawings, [room("ENSUITE", 0, 0, 3000, 3000)], (3000, 3000))]
    assert got == ["vanity"]


def _said(x, y):
    return (pt(x) - 2, pt(y) - 2, pt(x) + 2, pt(y) + 2, "KITCHEN")


PLAIN = [rect(1000, 0, 4000, 600), *[rect(x, 4300, x + 300, 4600) for x in range(500, 4500, 400)]]          # a bench, and ten boxes across the room


def test_a_bench_drawn_with_nothing_on_it_is_read_by_the_word_kitchen():
    space = [room("KITCHEN", 0, 0, 5000, 5000)]
    got = [f for f in read(PLAIN, space, (5000, 5000), [_said(2500, 1300)]) if f["kind"] == "kitchen_bench"]
    assert len(got) == 1 and (round(got[0]["width_m"], 1), round(got[0]["depth_m"], 1), got[0]["wall_side"]) == (3.0, 0.6, "north")
    bedroom = [room("BED 1", 0, 0, 5000, 5000)]
    assert not [f for f in read(PLAIN, bedroom, (5000, 5000), [_said(2500, 1300)]) if f["kind"] == "kitchen_bench"]
    open_ended = [line((1000, 600), (4000, 600)), *PLAIN[1:]]
    assert not [f for f in read(open_ended, space, (5000, 5000), [_said(2500, 1300)]) if f["kind"] == "kitchen_bench"]


def test_a_wide_island_with_the_square_of_its_sink_in_it():
    wide = [*PLAIN[:1], rect(1000, 1900, 4000, 3300), rect(2200, 1950, 2650, 2400), *PLAIN[1:]]
    got = {f["kind"]: f for f in read(wide, [room("KITCHEN", 0, 0, 5000, 5000)], (5000, 5000), [_said(2500, 1300)])}
    assert {"kitchen_bench", "kitchen_island", "kitchen_sink"} <= set(got)
    assert round(got["kitchen_island"]["depth_m"], 1) == 1.4 and got["kitchen_sink"]["host_kind"] == "kitchen_island"


def test_a_shower_whose_falls_are_a_tick_at_each_corner_and_a_cross_at_the_waste():
    x, y, size, tick = 0, 2000, 1000, 150
    falls = [line(p, q) for cx, cy, sx, sy in ((x, y, 1, 1), (x + size, y, -1, 1), (x + size, y + size, -1, -1), (x, y + size, 1, -1))
             for p, q in (((cx, cy), (cx + sx * tick, cy + sy * tick)), ((cx + sx * 350, cy + sy * 350), (x + size / 2, y + size / 2)))]
    drawn = [rect(x, y, x + size, y + size), *falls, rect(1500, 2400, 3000, 3000), rounded(1560, 2460, 2940, 2940, 150)]
    drawn += [rect(x0, 100, x0 + 60, 160) for x0 in range(300, 2700, 200)]           # twelve tiles
    got = [f["kind"] for f in read(drawn, [room("BATH", 0, 0, 3000, 3000)], (3000, 3000))]
    assert got.count("shower") == 1


CHAIRS = [rect(x, 4300, x + 300, 4600) for x in range(500, 4500, 400)]
SHEET = [rect(2000, 2060, 3100, 2540), rect(2650, 2110, 3030, 2490)]                       # a sheet with one bowl
GROOVES = [line((2080, y), (2500, y)) for y in range(2150, 2480, 50)]


def _sinks(drawn, name="KITCHEN"):
    got = read([*CHAIRS, *drawn], [room(name, 0, 0, 5000, 5000)], (5000, 5000), [])
    return [f for f in got if f["kind"] == "kitchen_sink"], [f for f in got if f["kind"] in ("kitchen_bench", "kitchen_island")]


def test_a_sink_drawn_whole_is_read_with_the_peninsula_it_is_set_in():
    peninsula = [line((0, 2000), (3900, 2000)), line((0, 2800), (3900, 2800)), line((3900, 2000), (3900, 2800))]
    sinks, tops = _sinks([*peninsula, *SHEET, *GROOVES])
    assert len(sinks) == 1 and round(sinks[0]["bounds_pt"][0] * MM, -1) == 2000
    assert len(tops) == 1 and round(tops[0]["width_m"], 1) == 3.9 and round(tops[0]["depth_m"], 1) == 0.8


def test_one_square_in_a_box_is_no_sink_without_grooves_and_four_rings_are_a_cooktop():
    peninsula = [line((0, 2000), (3900, 2000)), line((0, 2800), (3900, 2800)), line((3900, 2000), (3900, 2800))]
    assert not _sinks([*peninsula, *SHEET])[0]
    assert not _sinks([*peninsula, *SHEET, *GROOVES], "BED 1")[0]
    two = [rect(2000, 2060, 2900, 2540), rect(2060, 2110, 2420, 2490), rect(2480, 2110, 2840, 2490)]
    assert len(_sinks([*peninsula, *two])[0]) == 1


def _hob(*marks, top=(1000, 60, 1600, 540)):
    got = read([*CHAIRS, rect(400, 0, 4000, 600), rect(*top), *marks], [room("KITCHEN", 0, 0, 5000, 5000)], (5000, 5000))
    return [f for f in got if f["kind"] == "cooktop"]


def _cross(x, y, arm=75):
    return [line((x, y), (x + dx, y + dy)) for dx, dy in ((arm, 0), (-arm, 0), (0, arm), (0, -arm))]


def test_a_hob_whose_burners_are_only_crosses_or_two_rings():
    four = [s for x in (1150, 1450) for y in (180, 420) for s in _cross(x, y)]
    assert len(_hob(*four)) == 1
    assert not _hob(*four[:8]), "two crosses are a pair of taps"
    assert len(_hob(ring(1150, 170, 72), ring(1150, 380, 100), top=(1000, 50, 1300, 540))) == 1
    assert not _hob(ring(1150, 300, 100), top=(1000, 50, 1300, 540))


def _shower(*drawn, rooms=None):
    tiles = [rect(x, 2700, x + 60, 2760) for x in range(300, 2700, 200)]
    return [f for f in read([*tiles, *drawn], rooms or [room("BATH", 0, 0, 3000, 3000)], (3000, 3000)) if f["kind"] == "shower"]


def test_a_shower_known_by_the_grate_along_its_wall():
    ticks = lambda x0, x1, step: [line((x, 60), (x, 140)) for x in range(x0, x1, step)]
    got = _shower(*ticks(1900, 2800, 22))
    assert len(got) == 1 and all(abs(v * MM - w) <= 80 for v, w in zip(got[0]["bounds_pt"], (1900, 0, 3000, 900)))
    assert not _shower(*ticks(1900, 2800, 100)), "a few marks along a wall are no grate"
    assert not _shower(*ticks(1900, 2800, 22), rooms=[room("BED 1", 0, 0, 3000, 3000)])


def test_falls_in_many_short_dashes_mark_a_tray():
    def dashes(a, b, n=12):
        at = lambda t: (a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t)
        return [line(at((k + 0.15) / n), at((k + 0.8) / n)) for k in range(n)]
    got = _shower(rect(0, 0, 1500, 1000), *dashes((0, 0), (1500, 1000)), *dashes((0, 1000), (1500, 0)))
    assert len(got) == 1 and [round(v * MM, -2) for v in got[0]["bounds_pt"]] == [0, 0, 1500, 1000]


def test_a_marked_tray_in_an_alcove_read_with_the_room_behind_it_is_the_bathrooms():
    tray = [rect(0, 0, 900, 900), line((0, 0), (900, 900)), line((0, 900), (900, 0))]
    rooms = [room("LIVING", 0, 0, 3000, 950), room("ENSUITE", 0, 1000, 3000, 3000)]
    got = _shower(*tray, ring(450, 450, 40), rooms=rooms)
    assert [f["room_name"] for f in got] == ["ENSUITE"]
    assert not _shower(*tray, rooms=rooms), "a cross in a box alone may be a void or a skylight"


def test_a_basin_by_a_toilet_in_a_room_with_no_name_is_a_vanity_and_a_tub_in_a_small_one_is_the_laundrys():
    bench = [rect(1000, 0, 2400, 550), rounded(1500, 80, 1900, 430), ring(1700, 250, 25)]
    pan = [rect(300, 0, 700, 180), line((330, 190), (670, 190), (680, 450), (620, 600), (500, 660), (380, 600), (320, 450), (330, 190))]
    bare = "ROOM (no name on plan)"
    kinds = lambda drawn, name, size: {f["kind"] for f in read(drawn, [room(name, 0, 0, *size)], size)}
    beside = kinds([*bench, *pan], bare, (6000, 5000))
    assert "vanity" in beside and "kitchen_sink" not in beside
    assert "laundry_cabinet" in kinds(bench, bare, (2600, 2600)), "a small room of its own"
    ldy = [(pt(1200), pt(200), pt(1400), pt(350), "LDY", 0, 0, 0)]
    assert "laundry_cabinet" in {f["kind"] for f in read([*bench, *pan], [room("LIVING / ENTRY", 0, 0, 6000, 5000)], (6000, 5000), ldy)}
    assert "vanity" not in kinds([*bench, *pan], "GARDEN", (6000, 5000)), "trees are drawn in rings too"
    assert "kitchen_bench" in kinds(bench, bare, (6000, 5000)), "an open room with no toilet keeps its kitchen sink"
    assert "kitchen_bench" in kinds([*bench, *pan], "KITCHEN", (6000, 5000)), "the plan's own name stands"


def test_a_roof_window_drawn_over_the_bath_and_over_the_living_room_is_no_shower():
    # an upright box with two lines from its top corners to the middle of its foot, in the bathroom and the same again over the living room
    pane = lambda x, y: [rect(x, y, x + 800, y + 1400), line((x, y), (x + 400, y + 1400)), line((x + 800, y), (x + 400, y + 1400))]
    rooms = [room("BATHROOM", 0, 0, 3000, 3000), room("LIVING", 3000, 0, 9000, 3000)]
    tiles = [rect(x, 2900, x + 60, 2960) for x in range(1200, 2900, 100)]
    showers = lambda *d: [f for f in read([*tiles, *d], rooms, (9000, 3000)) if f["kind"] == "shower"]
    assert len(showers(*pane(0, 0))) == 1, "on its own in the bathroom it is the shower's tray"
    assert not showers(*pane(0, 0), *pane(5000, 800))
    other = [rect(5000, 800, 6000, 2000), line((5000, 800), (5500, 2000)), line((6000, 800), (5500, 2000))]
    assert len(showers(*pane(0, 0), *other)) == 1, "another size of it elsewhere says nothing of this one"
