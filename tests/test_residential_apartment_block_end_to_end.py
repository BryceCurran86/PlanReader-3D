"""One apartment block, basement to top floor, from its PDF to the take-off of every level. The building is made up; no real plan is used.

Two flats to a floor, each with a living room, a bedroom and a bathroom, either side of a stair lobby. Walls are solid fill, windows and
doorways are cut out of them in white, every sheet is at 1:100 and prints its own title, scale and overall sizes."""
import fitz
import pytest

from pb_geometry_fixed_wall_pipeline import run_ordered_geometry

MM = 25.4 / 72 * 100                      # a point at 1:100
X, Y = 200.0, 200.0                       # where the building stands on every sheet
OUTER, INNER = 250.0, 110.0
W, D = 16000.0, 9000.0                    # outside of the walls
DARK, WHITE = (0.2, 0.2, 0.2), (1, 1, 1)


def at(x, y):
    return X + x / MM, Y + y / MM


class Sheet:
    def __init__(self, doc, title):
        self.page, self.faces, self.cuts = doc.new_page(width=1190, height=842), [], []
        self.page.insert_text((900, 780), title, fontsize=12)
        self.page.insert_text((900, 800), "SCALE 1:100 @ A3", fontsize=8)

    def box(self, x0, y0, x1, y1, fill):
        self.page.draw_rect(fitz.Rect(*at(x0, y0), *at(x1, y1)), color=None, fill=fill, width=0)
        if fill == DARK:                                        # each face of the wall is a line, broken at the openings cut later
            along = x1 - x0 >= y1 - y0
            self.faces += [(along, y, x0, x1) for y in (y0, y1)] if along else [(along, x, y0, y1) for x in (x0, x1)]

    def line(self, x0, y0, x1, y1, width=0.25):
        self.page.draw_line(at(x0, y0), at(x1, y1), width=width)

    def draw_faces(self):
        """The wall faces in a heavy line, stopped at every opening, with the wall's end drawn at each side of it."""
        for along, level, lo, hi in self.faces:
            gaps = sorted((a, b) for x0, y0, x1, y1 in self.cuts for a, b, c, d in [(x0, x1, y0, y1) if along else (y0, y1, x0, x1)]
                          if c - 1 <= level <= d + 1 and lo <= a and b <= hi and (b - a > d - c))
            for a, b in zip([lo, *(g[1] for g in gaps)], [*(g[0] for g in gaps), hi]):
                self.line(*((a, level, b, level) if along else (level, a, level, b)), 0.7)
        for x0, y0, x1, y1 in self.cuts:
            for ends in (((x0, y0, x0, y1), (x1, y0, x1, y1)) if x1 - x0 > y1 - y0 else ((x0, y0, x1, y0), (x0, y1, x1, y1))):
                self.line(*ends, 0.7)

    def text(self, words, x, y, size=8):
        px, py = at(x, y)
        self.page.insert_text((px - fitz.get_text_length(words, fontsize=size) / 2, py), words, fontsize=size)

    def hatch(self, x0, y0, x1, y1, step):
        """Floor tiles, or the paving round the building, in pale thin lines."""
        for k in range(1, int((x1 - x0) / step)):
            self.page.draw_line(at(x0 + k * step, y0), at(x0 + k * step, y1), width=0.1, color=(0.8, 0.8, 0.8))
        for k in range(1, int((y1 - y0) / step)):
            self.page.draw_line(at(x0, y0 + k * step), at(x1, y0 + k * step), width=0.1, color=(0.8, 0.8, 0.8))

    def shell(self):
        for b in ((0, 0, W, OUTER), (0, D - OUTER, W, D), (0, 0, OUTER, D), (W - OUTER, 0, W, D)):
            self.box(*b, DARK)

    def window(self, x0, x1, y0, y1):
        """Glass in an outer wall that runs across the sheet."""
        self.box(x0, y0, x1, y1, WHITE)
        self.cuts.append((x0, y0, x1, y1))
        for y in (y0, (y0 + y1) / 2, y1):
            self.line(x0, y, x1, y)

    def door(self, x, y0, y1, thick, swing):
        """A doorway in a wall that runs down the sheet from x to x + thick, its leaf open into the room at the side of ``swing``."""
        self.box(x, y0, x + thick, y1, WHITE)
        self.cuts.append((x, y0, x + thick, y1))
        hinge = x + (thick if swing > 0 else 0)
        leaf = y1 - y0
        self.line(hinge, y0, hinge + swing * leaf, y0)
        a, b, c = fitz.Point(at(hinge + swing * leaf, y0)), fitz.Point(at(hinge, y1)), fitz.Point(at(hinge, y0))
        k = 0.5523
        self.page.draw_bezier(a, a + (0, (b.y - c.y) * k), b + ((a.x - c.x) * k, 0), b, width=0.25)

    def size(self, x0, x1, y, value):
        self.line(x0, y, x1, y)
        for x in (x0, x1):
            self.line(x, y - 150, x, y + 150)
        self.text(value, (x0 + x1) / 2, y - 60, 6)


def flats(doc, title, floor):
    s = Sheet(doc, title)
    s.shell()
    left, right = 6500.0, 9500.0 - INNER
    for x in (left, right):
        s.box(x, OUTER, x + INNER, D - OUTER, DARK)
    for n, (x0, x1, lobby, out) in enumerate(((OUTER, left, left, -1), (right + INNER, W - OUTER, right, 1))):
        s.box(x0, 5000, x1, 5000 + INNER, DARK)                                    # living above, bedroom and bathroom below
        part = x0 + 3600 if n == 0 else x1 - 3600 - INNER
        s.box(part, 5000, part + INNER, D - OUTER, DARK)
        s.door(lobby, 3000, 3900, INNER, out)
        s.door(part, 6000, 6820, INNER, -1 if n == 0 else 1)
        s.hatch(part + INNER if n == 0 else x0, 5000 + INNER, x1 if n == 0 else part, D - OUTER, 100)
        s.window(x0 + 1500, x0 + 3300, 0, OUTER)
        s.window(x0 + 1200 if n == 0 else x1 - 3000, x0 + 3000 if n == 0 else x1 - 1200, D - OUTER, D)
        mid = (x0 + x1) / 2
        s.text("LIVING", mid, 2400)
        s.text(f"APARTMENT {floor}0{n + 1}", mid, 1500)
        s.text("BED 1", (x0 + part) / 2 if n == 0 else (part + x1) / 2, 7800)
        s.text("BATH", (part + x1) / 2 if n == 0 else (x0 + part) / 2, 7800)
    s.hatch(left + INNER, OUTER, right, D - OUTER, 100)
    s.text("LOBBY", W / 2, 4500)
    s.size(0, W, -900, "16,000")
    s.draw_faces()


def basement(doc):
    s = Sheet(doc, "BASEMENT PLAN")
    s.shell()
    s.box(5000, OUTER, 5000 + INNER, D - OUTER, DARK)
    s.box(OUTER, 4400, 5000, 4400 + INNER, DARK)
    s.door(5000, 2000, 2900, INNER, -1)
    s.door(5000, 6000, 6900, INNER, -1)
    s.hatch(OUTER, 4400 + INNER, 5000, D - OUTER, 40)
    s.text("BIKE ROOM", 2600, 2400)
    s.text("PLANT ROOM", 2600, 6600)
    s.text("CARPARK", 10500, 4500)
    s.text("STORAGE ROOM", 10500, 7800)
    s.size(0, W, -900, "16,000")
    s.draw_faces()


@pytest.fixture(scope="module")
def read(tmp_path_factory):
    path = tmp_path_factory.mktemp("block") / "block.pdf"
    with fitz.open() as doc:
        basement(doc)
        flats(doc, "GROUND FLOOR PLAN", 0)
        flats(doc, "FIRST FLOOR PLAN", 1)
        flats(doc, "SECOND FLOOR PLAN", 2)
        doc.save(path)
    return run_ordered_geometry(str(path))


def rows(page):
    return {r["key"]: r for r in page["residential_review"]["unified_nine_trade_takeoff"]["schedule"]["rows"] if r["kind"] == "total"}


def test_every_level_is_found_and_none_twice(read):
    assert [p["page_index"] for p in read["pages"]] == [0, 1, 2, 3]
    assert read["multistorey_rollup"]["storey_count"] == 4


def test_the_basement_rooms_are_read(read):
    names = " / ".join(r["display_name"] for r in read["pages"][0]["regions"])
    for name in ("CARPARK", "BIKE ROOM", "PLANT ROOM"):
        assert name in names
    assert sum(o["opening_category"] == "door" for o in read["pages"][0]["openings"]) == 2


@pytest.mark.parametrize("level", [1, 2, 3])
def test_a_floor_of_flats_has_its_rooms_openings_and_trades(read, level):
    page = read["pages"][level]
    rooms = sorted((r["display_name"], round(r["area_m2"], 1)) for r in page["regions"])
    assert [n for n, _ in rooms] == ["BATH", "BATH", "BED 1", "BED 1", "LIVING", "LIVING", "LOBBY"]
    kinds = [o["opening_category"] for o in page["openings"]]
    assert (kinds.count("door"), kinds.count("window"), len(kinds)) == (4, 4, 8)       # walls in line across the lobby are no passage
    got = rows(page)
    assert got["outer_run"]["quantity"] == pytest.approx(2 * (W + D) / 1000, abs=0.05)
    inside = sum(a for _n, a in rooms)
    assert got["floor"]["quantity"] == pytest.approx(inside, rel=0.02)
    # drawn sizes: living 6,250 x 4,750, bedroom 3,600 x 3,640, bath 2,540 x 3,640, lobby 2,780 x 8,500 (mm)
    by_hand = 2 * (6.25 * 4.75 + 3.6 * 3.64 + 2.54 * 3.64) + 2.78 * 8.5
    assert inside == pytest.approx(by_hand, rel=0.01)
    for wet in ("membrane", "tile_skirting", "waterstop"):
        assert got[wet]["quantity"] > 0
    assert got["skirting"]["status"] == "Measured"


def test_no_wall_area_is_made_up_where_no_height_is_printed(read):
    for page in read["pages"]:
        assert rows(page)["outer_wall"]["quantity"] is None


def test_the_slab_and_roof_are_counted_once(read):
    assert [("slab" in rows(p)) for p in read["pages"]] == [True, False, False, False]
    assert sum("roof" in rows(p) for p in read["pages"]) <= 1
