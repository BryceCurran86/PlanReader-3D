"""Synthetic RCP sheets in two structurally different styles (unrotated framed rooms; a 90-degree rotated sheet
with an L-shaped ceiling, a column, a fitting glyph and an open plan). No real drawing data is used."""
from __future__ import annotations

from decimal import Decimal
from types import SimpleNamespace

import pytest

from pb_source_rcp_closed_ceiling_region_producer import (
    STATUS_ABSTAINED,
    STATUS_RESOLVED,
    defined_codes,
    discover_rcp_ceiling_regions,
    drawing_scale,
    is_reflected_ceiling_plan,
)

M2_PER_PT2_AT_50 = (25.4 / 72.0 * 50) ** 2 / 1e6


class _R:
    def __init__(self, x0, y0, x1, y1):
        self.x0, self.y0, self.x1, self.y1 = x0, y0, x1, y1


def _body(r, fill=(0.0, 0.0, 0.0)):
    return {"fill": fill, "rect": _R(*r), "items": [("re", _R(*r))]}


def _frame(x0, y0, x1, y1, t=5.0):
    return [(x0 - t, y0 - t, x1 + t, y0), (x0 - t, y1, x1 + t, y1 + t), (x0 - t, y0, x0, y1), (x1, y0, x1 + t, y1)]


class _Words:
    def __init__(self):
        self.rows, self.block = [], 0

    def line(self, x, y, text, h=6.0):
        self.block += 1
        for n, token in enumerate(text.split()):
            w = 4.0 * len(token)
            self.rows.append((x, y, x + w, y + h, token, self.block, 0, n))
            x += w + 3.0


def _mark(ws, cx, cy, code, height):
    ws.line(cx - 2.0 * len(code), cy, code)
    ws.line(cx - 8.0, cy + 9.0, str(height))


def _sheet_header(ws, *, title="REFLECTED CEILING PLAN", scale="1:50", x=800.0):
    ws.line(x, 600, title)
    ws.line(x, 612, f"SCALE {scale}")
    ws.line(x, 100, "CEILING MATERIAL LEGEND")
    ws.line(x, 115, "GRID VINYL FACED PLASTER TILE")
    ws.line(x, 125, "FPB FLUSHSET PLASTER BOARD")
    ws.line(x, 135, "CLD EYEBROW CLADDING BY SIGNAGE")
    ws.line(x, 400, "FALL 1:8 TO GRATE")  # a ratio, not a drawing scale


# --------------------------------------------------------------------------- style A: unrotated framed rooms

def _style_a(**header):
    ws = _Words()
    _sheet_header(ws, **header)
    drawings = []
    for r in _frame(100, 100, 280, 240) + [(400, 95, 405, 245), (280, 95, 405, 100), (280, 240, 405, 245)]:
        drawings.append(_body(r))
    # room 3: closed frame marked only with an external code
    for r in _frame(100, 300, 200, 380):
        drawings.append(_body(r))
    # room 4: a wall gap (open ring) -- never a region
    drawings += [_body(r) for r in [(495, 295, 605, 300), (495, 300, 500, 380), (600, 300, 605, 380), (495, 380, 560, 385)]]
    # grid strokes, a viewport frame and a filled non-rectangular glyph: none is a wall body
    drawings += [{"fill": None, "color": (0, 0, 0), "rect": _R(150, 100, 150.2, 240), "items": [("l", None, None)]},
                 {"fill": None, "color": (0, 0, 0), "rect": _R(20, 20, 1100, 700), "items": [("re", _R(20, 20, 1100, 700))]},
                 {"fill": (0, 0, 0), "rect": _R(120, 120, 130, 130), "items": [("c", None, None, None, None)]}]
    _mark(ws, 190, 160, "GRID", 2400)
    ws.line(170, 200, "OFFICE")
    _mark(ws, 340, 160, "FPB", 2700)
    ws.line(320, 200, "STORE ROOM")
    _mark(ws, 150, 330, "CLD", 2400)
    _mark(ws, 550, 330, "FPB", 2700)
    return ws.rows, drawings


def test_sheet_qualification_reads_spaced_scales_and_ignores_ratios():
    ws = _Words()
    ws.line(0, 0, "SCALE 1 : 100 FALL 1:8")
    assert drawing_scale(ws.rows) == 100
    ws.line(0, 10, "DETAIL 1:20")
    assert drawing_scale(ws.rows) is None  # two drawing scales: not one authenticated scale
    assert is_reflected_ceiling_plan(_style_a()[0])


def test_legend_defines_codes_and_external_descriptions():
    codes = defined_codes(_style_a()[0])
    assert set(codes) == {"GRID", "FPB", "CLD"}
    assert "CLADDING" in codes["CLD"]


def test_style_a_rooms_resolve_with_authenticated_scale_material_height_and_edges():
    words, drawings = _style_a()
    regions = discover_rcp_ceiling_regions(words, drawings)
    by_label = {r.labels: r for r in regions}
    office = by_label[("OFFICE",)]
    assert office.status == STATUS_RESOLVED and office.material_code == "GRID" and office.ceiling_height_mm == 2400
    assert office.rectangular and office.scale == 50
    assert float(office.area_m2) == pytest.approx(180 * 140 * M2_PER_PT2_AT_50, abs=1e-3)
    assert office.side_lengths_mm == pytest.approx((2469.4, 3175.0, 2469.4, 3175.0), abs=0.2)
    assert set(office.edge_source_ids) == {"drawing:0", "drawing:1", "drawing:2", "drawing:3"}
    store = by_label[("STORE ROOM",)]
    assert (store.status, store.material_code, store.ceiling_height_mm) == (STATUS_RESOLVED, "FPB", 2700)
    assert float(store.area_m2) == pytest.approx(115 * 140 * M2_PER_PT2_AT_50, abs=1e-3)
    external = [r for r in regions if r.reason == "external_marks_only"]
    assert len(external) == 1 and external[0].status == STATUS_ABSTAINED and external[0].material_code is None
    # the open ring, grid stroke, viewport frame and glyph produce nothing else
    assert len(regions) == 3


@pytest.mark.parametrize("header", [{"title": "GROUND FLOOR PLAN"}, {"scale": "1:50 AND 1:100"}, {"scale": "NTS"}])
def test_style_a_unqualified_sheets_yield_nothing(header):
    assert discover_rcp_ceiling_regions(*_style_a(**header)) == ()


def test_room_without_a_mark_abstains():
    words, drawings = _style_a()
    words = [w for w in words if w[4] not in ("FPB", "2700") or w[1] > 300]
    store = [r for r in discover_rcp_ceiling_regions(words, drawings) if r.labels == ("STORE ROOM",)][0]
    assert (store.status, store.reason) == (STATUS_ABSTAINED, "no_ceiling_mark_in_region")


# --------------------------------------------------------------------------- style B: rotated sheet

_H = 1000.0
_ROT90 = SimpleNamespace(a=0.0, b=1.0, c=-1.0, d=0.0, e=_H, f=0.0)  # display = (H - y, x)


def _to_native(r):
    x0, y0, x1, y1 = r  # display -> native: x = y', y = H - x'
    return (y0, _H - x1, y1, _H - x0)


def _style_b():
    ws = _Words()
    _sheet_header(ws, scale="1 : 50", x=650.0)
    display = []
    # L-shaped ceiling: frame with the top-right quadrant filled solid; a 30 pt column and a 4 pt fitting glyph
    display += _frame(100, 100, 300, 300) + [(200, 100, 300, 200), (130, 230, 160, 260), (250, 250, 254, 254)]
    # open plan crossing a bulkhead line that is not drawn as a wall
    display += _frame(400, 350, 600, 550)
    # plain rectangle with a glyph only
    display += _frame(100, 400, 250, 500) + [(200, 450, 204, 454)]
    _mark(ws, 150, 150, "FPB", 2700)
    ws.line(120, 280, "KITCHEN")
    _mark(ws, 450, 400, "FPB", 3000)
    _mark(ws, 550, 500, "GRID", 3000)
    _mark(ws, 150, 440, "GRID", 2400)
    native_words = [(*_to_native(w[:4]), *w[4:]) for w in ws.rows]
    native_drawings = [_body(_to_native(r)) for r in display]
    return native_words, native_drawings


def test_style_b_rotated_sheet_nonrectangular_region_with_column_deducted():
    regions = discover_rcp_ceiling_regions(*_style_b(), rotation_matrix=_ROT90)
    kitchen = [r for r in regions if r.labels == ("KITCHEN",)][0]
    assert (kitchen.status, kitchen.material_code, kitchen.ceiling_height_mm) == (STATUS_RESOLVED, "FPB", 2700)
    assert not kitchen.rectangular and len(kitchen.ring_pdf_pts) == 6
    assert len(kitchen.hole_rings_pdf_pts) == 1  # the column; the fitting glyph is not deducted
    assert float(kitchen.area_m2) == pytest.approx((200 * 200 - 100 * 100 - 30 * 30) * M2_PER_PT2_AT_50, abs=1e-3)


def test_style_b_open_plan_with_two_marks_abstains_and_glyph_room_stays_rectangular():
    regions = discover_rcp_ceiling_regions(*_style_b(), rotation_matrix=_ROT90)
    competing = [r for r in regions if r.reason == "competing_ceiling_marks_in_region"]
    assert len(competing) == 1 and competing[0].status == STATUS_ABSTAINED and competing[0].material_code is None
    rect = [r for r in regions if r.material_code == "GRID"]
    assert len(rect) == 1 and rect[0].rectangular and not rect[0].hole_rings_pdf_pts
    assert rect[0].area_m2 == Decimal(str(round(150 * 100 * M2_PER_PT2_AT_50, 4))).normalize()
    assert len(regions) == 3


def test_style_b_without_rotation_matrix_cannot_read_the_legend():
    # in native space the legend rows are vertical text: no codes are defined, so no region resolves
    regions = discover_rcp_ceiling_regions(*_style_b())
    assert all(r.status == STATUS_ABSTAINED for r in regions)
