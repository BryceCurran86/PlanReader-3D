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
