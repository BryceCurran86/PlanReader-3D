"""Synthetic RCP sheets in two structurally different styles (unrotated framed rooms; a 90-degree rotated sheet
with an L-shaped ceiling, a column, a fitting glyph and an open plan). No real drawing data is used."""
from __future__ import annotations

import itertools
from decimal import Decimal
from types import SimpleNamespace

import pytest

from pb_source_rcp_closed_ceiling_region_producer import (
    STATUS_ABSTAINED,
    STATUS_RESOLVED,
    OtherSheet,
    bind_figured_extents,
    defined_codes,
    discover_rcp_ceiling_regions,
    drawing_scale,
    is_reflected_ceiling_plan,
    reference_datums,
    register_sheet,
    tick_dimension_segments,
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
    store = next(r for r in discover_rcp_ceiling_regions(words, drawings) if r.labels == ("STORE ROOM",))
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
    kitchen = next(r for r in regions if r.labels == ("KITCHEN",))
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


# --------------------------------------------------------------------------- figured extents from a registered sheet

_DX, _DY = -30.0, 12.0  # the other sheet's placement relative to the RCP


def _stroke(x0, y0, x1, y1):
    return {"color": (0, 0, 0), "fill": None, "items": [("l", SimpleNamespace(x=x0, y=y0), SimpleNamespace(x=x1, y=y1))]}


def _obs(value, a, b, ident):
    return SimpleNamespace(value=value, endpoints=((a[0] - _DX, a[1] - _DY), (b[0] - _DX, b[1] - _DY)), dimension_id=ident)


def _other_sheet(regions, observations, *, strokes=True, extra_drawings=(), words=()):
    drawings = list(extra_drawings)
    if strokes:
        for r in regions:
            ring = list(r.ring_pdf_pts) + [r.ring_pdf_pts[0]]
            drawings += [_stroke(a[0] - _DX, a[1] - _DY, b[0] - _DX, b[1] - _DY) for a, b in itertools.pairwise(ring)]
        drawings += [_stroke(10, 10, 10, 90), _stroke(15, 700, 300, 700)]  # unrelated linework
    return OtherSheet("sheet:floor", drawings, observations, words=tuple(words))


def _figures():
    return [
        _obs(3190, (99.6, 260), (280.4, 260), "office_w"),     # office faces x 100..280 (span 3175 mm)
        _obs(2480, (60, 99.5), (60, 240.6), "office_d"),       # office faces y 100..240
        _obs(2040, (284.6, 260), (400.5, 260), "store_w1"),    # store faces x 285..400
        _obs(2060, (284.5, 270), (400.6, 270), "store_w2"),    # a second, different figure on the same faces
        _obs(2000, (100, 400), (200, 400), "wrong_scale"),     # ends on room 3's faces but disagrees with its span
    ]


def test_registration_recovers_the_translation_from_matching_strokes():
    regions = discover_rcp_ceiling_regions(*_style_a())
    reg = register_sheet(regions, _other_sheet(regions, ()))
    assert reg is not None and (reg.dx, reg.dy) == (_DX, _DY) and reg.support >= 12
    assert register_sheet(regions, _other_sheet(regions, (), strokes=False)) is None


def test_figured_extents_bind_only_on_ring_faces_with_one_value_per_axis():
    regions = discover_rcp_ceiling_regions(*_style_a())
    by_label = {f.region.labels: f for f in bind_figured_extents(regions, [_other_sheet(regions, _figures())])}
    office = by_label[("OFFICE",)]
    assert (office.status, office.width_mm, office.depth_mm) == (STATUS_RESOLVED, 3190, 2480)
    assert office.figured_area_m2 == Decimal("7.9112") and office.dimension_ids == ("office_d", "office_w")
    store = by_label[("STORE ROOM",)]
    assert (store.status, store.reason) == (STATUS_ABSTAINED, "competing_figured_x_dimensions")
    # room 3 abstained on its external mark, so it is not bound at all
    assert len(by_label) == 2


def test_figured_extents_need_a_registered_sheet():
    regions = discover_rcp_ceiling_regions(*_style_a())
    out = bind_figured_extents(regions, [_other_sheet(regions, _figures(), strokes=False)])
    assert all(f.status == STATUS_ABSTAINED and f.reason.startswith("no_figured_") for f in out)


def test_nonrectangular_ring_is_not_given_a_figured_rectangle():
    regions = discover_rcp_ceiling_regions(*_style_b(), rotation_matrix=_ROT90)
    kitchen = next(f for f in bind_figured_extents(regions, []) if f.region.labels == ("KITCHEN",))
    assert (kitchen.status, kitchen.reason) == (STATUS_ABSTAINED, "ring_not_rectangular")


# --------------------------------------------------------------------------- tick-terminated chains, scaled sheets

def _ticks_at(x, y):
    return [_stroke(x, y, x - 2.9, y - 2.9), _stroke(x, y, x + 2.9, y + 2.9)]


def _chain(words, *, tick_right=True, extra_figure=False, rotated_text=False):
    drawings = [_stroke(100, 50, 200, 50), *_ticks_at(100, 50)]
    if tick_right:
        drawings += _ticks_at(200, 50)
    if rotated_text:
        words.rows.append((147, 30, 153, 48, "1764", 90, 0, 0))
    else:
        words.line(141, 42, "1764")
    if extra_figure:
        words.line(141, 52, "1800")
    return drawings


def test_tick_dimension_segment_reads_the_centred_parallel_figure():
    ws = _Words()
    seg = tick_dimension_segments(ws.rows, _chain(ws))
    assert len(seg) == 1 and seg[0].value == 1764 and seg[0].endpoints == ((100, 50), (200, 50))


@pytest.mark.parametrize("kw", [{"tick_right": False}, {"extra_figure": True}, {"rotated_text": True}])
def test_tick_dimension_segment_negatives(kw):
    ws = _Words()
    assert tick_dimension_segments(ws.rows, _chain(ws, **kw)) == ()


def test_scaled_sheet_drawn_in_pieces_registers_and_binds():
    regions = discover_rcp_ceiling_regions(*_style_a())
    k = 0.5  # the other sheet is drawn at 1:25 against the RCP's 1:50
    drawings = []
    for r in regions:
        ring = list(r.ring_pdf_pts) + [r.ring_pdf_pts[0]]
        for a, b in itertools.pairwise(ring):
            (ax, ay), (bx, by) = ((a[0] - _DX) / k, (a[1] - _DY) / k), ((b[0] - _DX) / k, (b[1] - _DY) / k)
            mx, my = (ax + bx) / 2, (ay + by) / 2  # each face drawn in two pieces
            drawings += [_stroke(ax, ay, mx, my), _stroke(mx, my, bx, by)]
    obs = [SimpleNamespace(value=3190, endpoints=(((99.6 - _DX) / k, (260 - _DY) / k), ((280.4 - _DX) / k, (260 - _DY) / k)),
                           dimension_id="w"),
           SimpleNamespace(value=2480, endpoints=(((60 - _DX) / k, (99.5 - _DY) / k), ((60 - _DX) / k, (240.6 - _DY) / k)),
                           dimension_id="d")]
    sheet = OtherSheet("sheet:enlarged", drawings, obs, scale=25)
    reg = register_sheet(regions, sheet)
    assert reg is not None and reg.k == 0.5 and (reg.dx, reg.dy) == (_DX, _DY)
    office = next(f for f in bind_figured_extents(regions, [sheet]) if f.region.labels == ("OFFICE",))
    assert (office.status, office.figured_area_m2) == (STATUS_RESOLVED, Decimal("7.9112"))
    # read at the RCP's own scale instead, the same sheet does not register
    assert register_sheet(regions, OtherSheet("sheet:enlarged", drawings, obs)) is None


def test_tick_dimension_segment_ignores_overshoot_past_the_end_ticks():
    ws = _Words()
    ws.line(141, 42, "1764")
    drawings = [_stroke(94, 50, 206, 50), *_ticks_at(100, 50), *_ticks_at(200, 50)]  # line runs 6 pt past each tick
    seg = tick_dimension_segments(ws.rows, drawings)
    assert len(seg) == 1 and seg[0].endpoints == ((100, 50), (200, 50))


# --------------------------------------------------------------------------- figured bays in an open plan

def _open_plan():
    ws = _Words()
    _sheet_header(ws)
    walls = _frame(100, 100, 400, 300) + [(100, 180, 250, 185)]  # a wall stub with a free end at x = 250
    walls += _frame(500, 100, 600, 200)  # a closed room, so the other sheet has enough faces to register
    _mark(ws, 170, 230, "FPB", 3000)
    _mark(ws, 330, 250, "GRID", 3000)
    _mark(ws, 540, 140, "GRID", 2400)
    return ws.rows, [_body(r) for r in walls]


def _bays(depth_end, depth_value, extra=(), sheet_lines=(), sheet_words=(), rcp_datums=()):
    regions = discover_rcp_ceiling_regions(*_open_plan())
    assert [r.reason for r in regions].count("competing_ceiling_marks_in_region") == 1
    figures = [_obs(2646, (100, 320), (250, 320), "bay_w"), _obs(depth_value, (90, 185), (90, depth_end), "bay_d"), *extra]
    words = [(x0 - _DX, y0 - _DY, x1 - _DX, y1 - _DY, *rest) for x0, y0, x1, y1, *rest in sheet_words]
    sheet = _other_sheet(regions, figures, extra_drawings=[_shift(d) for d in sheet_lines], words=words)
    return [f for f in bind_figured_extents(regions, [sheet], rcp_datums) if "bay" in f.reason]


def _grid(y, label, x_bubble=30.0):
    """A horizontal grid line at RCP y, dashed across the sheet and headed by a labelled bubble to the west."""
    word = (x_bubble - 2, y - 3, x_bubble + 2, y + 3, label, 0, 0, 0)
    return _dashed(x_bubble + 20, 640, y) + [_bubble(x_bubble, y)], [word]


def _shift(row):  # RCP coordinates -> the other sheet's coordinates
    items = [(it[0], SimpleNamespace(x=it[1].x - _DX, y=it[1].y - _DY), SimpleNamespace(x=it[2].x - _DX, y=it[2].y - _DY))
             if it[0] == "l" else (it[0], *(SimpleNamespace(x=p.x - _DX, y=p.y - _DY) for p in it[1:]))
             for it in row["items"]]
    out = dict(row, items=items)
    if "rect" in row:
        r = row["rect"]
        out["rect"] = _R(r.x0 - _DX, r.y0 - _DY, r.x1 - _DX, r.y1 - _DY)
    return out


def _dashed(x0, x1, y, colour=(1.0, 0.0, 0.0)):
    out, x = [], x0
    while x < x1:
        out.append({"color": colour, "fill": None,
                    "items": [("l", SimpleNamespace(x=x, y=y), SimpleNamespace(x=min(x + 20, x1), y=y))]})
        x += 29  # 20 pt dash, 9 pt gap
    return out


def _bubble(cx, cy, r=10.0):
    pts = [SimpleNamespace(x=cx + dx, y=cy + dy) for dx, dy in ((r, 0), (0, r), (-r, 0), (0, -r), (r, 0))]
    return {"color": (0, 0, 0), "fill": None, "rect": _R(cx - r, cy - r, cx + r, cy + r),
            "items": [("c", a, a, b, b) for a, b in itertools.pairwise(pts)]}


def test_figured_bay_resolves_inside_an_open_plan_with_its_own_mark():
    bays = _bays(300, 2030)
    assert len(bays) == 1
    bay = bays[0]
    assert (bay.status, bay.width_mm, bay.depth_mm, bay.figured_area_m2) == (STATUS_RESOLVED, 2646, 2030, Decimal("5.37138"))
    assert (bay.region.material_code, bay.region.ceiling_height_mm) == ("FPB", 3000)


def test_figured_bay_offset_reconciles_only_a_boundary_the_figure_sheet_draws():
    # the figure runs 4 pt (about 70 mm) past the RCP's wall and the plan draws its wall there: plan size governs
    wall = [_stroke(100, 304, 250, 304)]
    assert [b.depth_mm for b in _bays(304, 2099, sheet_lines=wall) if b.status == STATUS_RESOLVED] == [2099]
    # the same offset with nothing drawn at the figure's end is reported, never resolved
    bays = _bays(304, 2099)
    assert [(b.status, b.reason) for b in bays] == [(STATUS_ABSTAINED, "bay_boundary_not_drawn_on_figure_sheet")]
    # 12 pt (about 210 mm) is beyond the accepted drafting offset: no bay at all
    assert _bays(312, 2240, sheet_lines=[_stroke(100, 312, 250, 312)]) == []


def test_dashed_section_boundary_divides_an_open_plan():
    # a dashed line from wall to wall across the open plan, on the figure's sheet, closes the bay's south side
    bays = _bays(250, 1147, sheet_lines=_dashed(100, 400, 250))
    assert [(b.status, b.depth_mm, b.figured_area_m2) for b in bays] == [(STATUS_RESOLVED, 1147, Decimal("3.034962"))]


def test_reference_datums_need_a_labelled_bubble_on_the_line():
    lines, words = _grid(304, "B")
    assert reference_datums(words, lines) == [("h", 304.0, "B")]
    assert reference_datums([], lines) == []                                       # unlabelled bubble
    assert reference_datums(words + [(28, 301, 32, 307, "X", 0, 0, 0)], lines) == []  # two words: not a label
    assert reference_datums(words, _dashed(50, 640, 304)) == []                    # no bubble: not a datum


def test_figure_set_out_from_a_validated_cross_page_datum_resolves_to_the_figured_size():
    # The figure ends on grid B, 4 pt (about 70 mm) beyond the RCP's wall; the plan draws its physical wall along
    # that side within the offset. Grid B is on the RCP too, same label, same registered position: the figure owns
    # the side and its value governs.
    lines, words = _grid(304, "B")
    bays = _bays(304, 2099, sheet_lines=lines, sheet_words=words, rcp_datums=[("h", 304.0, "B")])
    assert [(b.status, b.reason, b.depth_mm) for b in bays] == [
        (STATUS_RESOLVED, "figured_bay_set_out_from_cross_page_datum", 2099)]
    assert "datum:sheet:floor:h:B" in bays[0].dimension_ids


@pytest.mark.parametrize("rcp_datums", [
    [],                         # the RCP carries no datum: the position is not cross-referenced
    [("h", 304.0, "C")],        # a different label at that position
    [("h", 310.0, "B")],        # the same label, but the drawings disagree on its position
    [("h", 304.0, "B"), ("h", 306.0, "B")],  # the label is not unique on the RCP
])
def test_unvalidated_datum_does_not_set_out_a_figure(rcp_datums):
    lines, words = _grid(304, "B")
    bays = _bays(304, 2099, sheet_lines=lines, sheet_words=words, rcp_datums=rcp_datums)
    assert [(b.status, b.reason) for b in bays] == [(STATUS_ABSTAINED, "bay_boundary_not_drawn_on_figure_sheet")]


def test_datum_is_never_a_boundary_on_its_own():
    # a validated grid line across the open plan with no wall near it: the figure ending on it bounds nothing
    lines, words = _grid(250, "B")
    bays = _bays(250, 1147, sheet_lines=lines, sheet_words=words, rcp_datums=[("h", 250.0, "B")])
    assert not any(b.status == STATUS_RESOLVED for b in bays)


@pytest.mark.parametrize("lines", [
    _dashed(100, 400, 250) + [_bubble(410, 250)],        # ends in a reference bubble: a grid line
    _dashed(40, 460, 250),                               # runs on past the open plan's walls
    [_stroke(100, 250, 400, 250)],                       # a solid line in mid-room is not a section boundary
])
def test_grid_and_unrelated_lines_are_not_section_boundaries(lines):
    bays = _bays(250, 1147, sheet_lines=lines)
    assert all(b.status == STATUS_ABSTAINED for b in bays)


def test_figured_bay_with_a_side_in_mid_room_is_not_a_bay():
    # 2646 x 1147 would put the bay's south side across the open room: rejected, and the true bay still resolves
    bays = _bays(300, 2030, extra=[_obs(1147, (80, 185), (80, 250), "short_d")])
    assert [(b.status, b.depth_mm) for b in bays] == [(STATUS_RESOLVED, 2030)]
