"""Wall tile areas from interior elevations: tile grids select the zone, tagged figures supply the values."""
from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal

import fitz

from pb_source_elevation_wall_tile_shadow import (
    KIND_BAND,
    KIND_SHOWER,
    KIND_WALL,
    STATUS_ABSTAINED,
    STATUS_RESOLVED,
    ceiling_height_from_sections,
    niche_width_from_set,
    window_sizes_from_set,
    resolve_elevation_wall_tiles,
)
from pb_source_wall_bounded_room_dimension_shadow import MM_TO_PT_AT_FULL_SIZE


@dataclass(frozen=True)
class _Obs:
    value: float
    orientation: str
    endpoints: tuple
    bbox: tuple


def _word(x, y, text, *, vertical=False, block=0):
    n = len(text)
    if vertical:
        return (x, y, x + 8.0, y + 5.0 * n, text, block, 0, 0)
    return (x, y, x + 5.0 * n, y + 8.0, text, block, 0, 0)


_blocks = iter(range(1, 10_000))


def _w(x, y, text, *, vertical=False):
    return _word(x, y, text, vertical=vertical, block=next(_blocks))


def _grid(x0, y0, x1, y1, pitch, colour=(0.75, 0.75, 0.75)):
    items = []
    y = y0
    while y <= y1 + 1e-6:
        items.append(("l", fitz.Point(x0, y), fitz.Point(x1, y)))
        y += pitch
    x = x0
    while x <= x1 + 1e-6:
        items.append(("l", fitz.Point(x, y0), fitz.Point(x, y1)))
        x += pitch
    items.append(("l", fitz.Point(x0, y1), fitz.Point(x1, y1)))
    items.append(("l", fitz.Point(x1, y0), fitz.Point(x1, y1)))
    return {"fill": None, "color": colour, "width": 0.26, "items": items, "rect": fitz.Rect(x0, y0, x1, y1)}


def _floor(x0, x1, y):
    return {"fill": None, "color": (0.0, 0.0, 0.0), "width": 0.71, "items": [("l", fitz.Point(x0, y), fitz.Point(x1, y))],
            "rect": fitz.Rect(x0, y, x1, y)}


def _pt(mm, scale):
    return mm * MM_TO_PT_AT_FULL_SIZE / scale


def _section(height_mm=2700, scale=50, x=100.0, floor=400.0):
    top = floor - _pt(height_mm, scale)
    words = [_w(x + 2, top - 4, "FCL"), _w(x + 2, floor - 4, "FFL")]
    obs = [_Obs(float(height_mm), "vertical", ((x, top), (x, floor)), (x - 10, top + 20, x - 2, top + 45))]
    return words, obs


# ----------------------------------------------------------------- set-wide values


def test_ceiling_height_is_the_sets_single_ffl_to_fcl_dimension():
    assert ceiling_height_from_sections([_section(), _section(x=300)]) == 2700.0
    assert ceiling_height_from_sections([_section(), _section(2550, x=300)]) is None  # two heights
    words, obs = _section()
    assert ceiling_height_from_sections([(words[1:], obs)]) is None  # no FCL label


def test_niche_width_is_the_sets_single_niche_tagged_value():
    plan = [_w(100, 100, "600"), _w(100, 109, "NICHE")]
    other = [_w(400, 100, "600"), _w(400, 109, "NICHE")]
    assert niche_width_from_set([plan, other]) == 600.0
    assert niche_width_from_set([plan, [_w(400, 100, "450"), _w(400, 109, "NICHE")]]) is None
    assert niche_width_from_set([[_w(100, 100, "NICHE"), _w(130, 100, "1100")]]) is None  # sill height note, no value over


# ----------------------------------------------------------------- style A: 1:50 full-height elevations


def _elevation_sheet_1_to_50():
    s = 50
    pitch = _pt(300, s)
    # Rear wall: fully tiled 1,680 wide, floor to ceiling, with a niche labelled inside.
    a = (100.0, 100.0, 100.0 + _pt(1680, s), 100.0 + _pt(2690, s))
    # Return wall: shower zone drawn 1,800 wide (shower + bench) with a 900 SHW figure.
    b = (400.0, 100.0, 400.0 + _pt(1800, s), 100.0 + _pt(2690, s))
    drawings = [_grid(*a, pitch), _grid(*b, pitch)]
    words = [
        _w(140, a[3] + 30, "1,680"),
        _w(a[0] + 40, a[1] + 60, "NICHE"),
        _w(a[0] - 26, a[1] + 60, "400", vertical=True), _w(a[0] - 18, a[1] + 55, "NICHE", vertical=True),
        _w(b[0] + 20, b[3] + 30, "900"), _w(b[0] + 20, b[3] + 38, "SHW"),
        _w(b[0] + 70, b[3] + 20, "450"),
        _w(800, 800, "1:50"),
    ]
    return words, drawings


def test_full_height_zones_use_the_set_ceiling_height_and_deduct_a_labelled_niche():
    words, drawings = _elevation_sheet_1_to_50()
    rows = resolve_elevation_wall_tiles(words, drawings, ceiling_height_mm=2700.0, niche_width_mm=600.0)
    got = sorted((r.kind, r.status, r.width_mm, r.height_mm, r.deduction_mm, r.area_m2) for r in rows)
    assert got == [
        (KIND_SHOWER, STATUS_RESOLVED, 900.0, 2700.0, (), Decimal("2.43")),
        (KIND_WALL, STATUS_RESOLVED, 1680.0, 2700.0, ((600.0, 400.0),), Decimal("4.296")),
    ]
    assert all(r.opening_policy == "niches_and_windows_deducted" for r in rows)


def test_niche_without_a_set_width_abstains_and_no_ceiling_height_skips_full_height_zones():
    words, drawings = _elevation_sheet_1_to_50()
    rows = resolve_elevation_wall_tiles(words, drawings, ceiling_height_mm=2700.0, niche_width_mm=None)
    assert [r.reason for r in rows if r.kind == KIND_WALL] == ["niche_dimensions_not_unique"]
    assert resolve_elevation_wall_tiles(words, drawings, ceiling_height_mm=None, niche_width_mm=600.0) == ()


# ----------------------------------------------------------------- style B: 1:20 part-height bands and skirting


def _elevation_sheet_1_to_20():
    s = 20
    pitch = _pt(200, s)
    floor_y = 500.0
    band = (100.0, floor_y - _pt(1050, s), 100.0 + _pt(1110, s), floor_y)
    floor_grid = (500.0, 100.0, 500.0 + _pt(1560, s), 100.0 + _pt(1110, s))  # a plan's floor tiles
    drawings = [_grid(*band, pitch), _grid(*floor_grid, pitch), _floor(700.0, 700.0 + _pt(1600, s), 700.0)]
    words = [
        _w(140, floor_y + 25, "1,110"),
        _w(band[2] + 20, band[1] + 30, "1,050", vertical=True), _w(band[2] + 28, band[1] + 30, "TILES", vertical=True),
        _w(floor_grid[0] - 30, 150, "1,110", vertical=True),  # untagged: the floor grid is not a wall zone
        _w(800, 800, "1:20"),
        _w(705.0 + _pt(1600, 20), 705, "190", vertical=True), _w(713.0 + _pt(1600, 20), 702, "TILES", vertical=True),
        _w(760, 725, "1,600"),
    ]
    x_dim = 702.0 + _pt(1600, 20) + 8.0
    obs = [
        _Obs(190.0, "vertical", ((x_dim, 700.0 - _pt(190, 20)), (x_dim, 700.0)), words[5][:4]),
        _Obs(1600.0, "horizontal", ((700.0, 735.0), (700.0 + _pt(1600, 20), 735.0)), words[7][:4]),
    ]
    return words, drawings, obs


def test_part_height_band_uses_its_tagged_height_and_a_skirting_uses_the_floor_line_length():
    words, drawings, obs = _elevation_sheet_1_to_20()
    rows = resolve_elevation_wall_tiles(words, drawings, ceiling_height_mm=2400.0, dimension_observations=obs)
    got = sorted((r.kind, r.status, r.width_mm, r.height_mm, r.area_m2) for r in rows)
    assert got == [
        (KIND_BAND, STATUS_RESOLVED, 1600.0, 190.0, Decimal("0.304")),
        (KIND_WALL, STATUS_RESOLVED, 1110.0, 1050.0, Decimal("1.1655")),
    ]


def test_band_whose_width_is_not_figured_abstains():
    words, drawings, obs = _elevation_sheet_1_to_20()
    words = [w for w in words if not (w[4] == "1,110" and w[2] - w[0] > w[3] - w[1])]
    rows = resolve_elevation_wall_tiles(words, drawings, ceiling_height_mm=2400.0, dimension_observations=obs)
    assert [(r.kind, r.status) for r in rows if r.kind == KIND_WALL] == [(KIND_WALL, STATUS_ABSTAINED)]


def test_sheet_without_a_single_scale_reads_nothing():
    words, drawings, obs = _elevation_sheet_1_to_20()
    words = [w for w in words if w[4] != "1:20"]
    assert resolve_elevation_wall_tiles(words, drawings, ceiling_height_mm=2400.0, dimension_observations=obs) == ()


def test_input_order_does_not_change_results():
    words, drawings = _elevation_sheet_1_to_50()
    a = resolve_elevation_wall_tiles(words, drawings, ceiling_height_mm=2700.0, niche_width_mm=600.0)
    b = resolve_elevation_wall_tiles(words[::-1], drawings[::-1], ceiling_height_mm=2700.0, niche_width_mm=600.0)
    assert a == b


def _title(x, y, text):
    block = next(_blocks)
    out, cursor = [], x
    for n, word in enumerate(text.split()):
        out.append((cursor, y, cursor + 9.0 * len(word), y + 17.0, word, block, 0, n))
        cursor += 9.0 * len(word) + 5.0
    return out


def test_rows_name_their_view_and_the_figures_they_read():
    words, drawings = _elevation_sheet_1_to_50()
    # Two views side by side, titles under each view aligned to its left, larger than the dimension text.
    words += _title(95, 330, "Ensuite A") + _title(395, 330, "Ensuite B")
    rows = resolve_elevation_wall_tiles(words, drawings, ceiling_height_mm=2700.0, niche_width_mm=600.0)
    by_kind = {r.kind: r for r in rows}
    assert by_kind[KIND_WALL].title == "Ensuite A" and by_kind[KIND_SHOWER].title == "Ensuite B"
    # Wall: the clear width and the niche height. Shower: the SHW width.
    assert len(by_kind[KIND_WALL].figure_bboxes) == 2 and len(by_kind[KIND_SHOWER].figure_bboxes) == 1
    assert all(r.status == STATUS_RESOLVED for r in rows)


_LEGEND = "WINDOW LEGEND:\nASW - ALU. SLIDING\nAAW - ALU. AWNING\n"


def test_window_sizes_come_from_tags_whose_type_a_window_legend_lists():
    blocks = [[_LEGEND, "600 - 1,210\nasw obs\n", "1,800 - 910 AAW\n"], ["2,100 - 4,800 Panel\n", "900 - 1100 ABOVE\n"]]
    assert window_sizes_from_set(blocks) == frozenset({(600.0, 1210.0), (1800.0, 910.0)})
    assert window_sizes_from_set([["600 - 1,210 asw\n"]]) == frozenset()  # no legend, no window tags


def _window(x0, y0, width_mm, height_mm, scale=50, frame_mm=40):
    """A window drawn as nested outlines: trim, then frame; the frame is near the tagged size."""
    out = []
    for inset_mm in (-frame_mm, 0.0, frame_mm / 2):
        inset = _pt(inset_mm, scale)
        r = fitz.Rect(x0 + inset, y0 + inset, x0 + _pt(width_mm, scale) - inset, y0 + _pt(height_mm, scale) - inset)
        out.append({"fill": (1.0, 1.0, 1.0), "color": None, "items": [("re", r, 1)], "rect": r})
    return out


def test_window_drawn_inside_a_tiled_zone_is_deducted_at_its_tagged_size():
    words, drawings = _elevation_sheet_1_to_50()
    drawn = _window(100.0 + _pt(200, 50), 100.0 + _pt(300, 50), 1195, 590)  # frame within 5 % of 1,210 x 600
    rows = resolve_elevation_wall_tiles(words, drawings + drawn, ceiling_height_mm=2700.0, niche_width_mm=600.0,
                                        window_sizes_mm=frozenset({(600.0, 1210.0), (600.0, 1510.0)}))
    wall = next(r for r in rows if r.kind == KIND_WALL)
    assert wall.status == STATUS_RESOLVED
    assert wall.deduction_mm == ((600.0, 400.0), (1210.0, 600.0))
    assert wall.area_m2 == Decimal("3.57")


def test_window_that_matches_no_tag_or_crosses_the_zone_edge_abstains():
    words, drawings = _elevation_sheet_1_to_50()
    sizes = frozenset({(600.0, 1210.0)})
    crossing = _window(100.0 - _pt(300, 50), 100.0 + _pt(300, 50), 1195, 590)
    rows = resolve_elevation_wall_tiles(words, drawings + crossing, ceiling_height_mm=2700.0, niche_width_mm=600.0,
                                        window_sizes_mm=sizes)
    assert [r.reason for r in rows if r.kind == KIND_WALL] == ["window_in_zone_not_sized_uniquely"]
    # A rectangle matching no tag (a fitting, a mirror) is not a window and is not deducted.
    other = _window(100.0 + _pt(200, 50), 100.0 + _pt(300, 50), 800, 800)
    rows = resolve_elevation_wall_tiles(words, drawings + other, ceiling_height_mm=2700.0, niche_width_mm=600.0,
                                        window_sizes_mm=sizes)
    assert next(r for r in rows if r.kind == KIND_WALL).area_m2 == Decimal("4.296")


def test_registered_view_binding_requires_unique_source_zone():
    from dataclasses import replace
    from pb_source_elevation_wall_tile_shadow import select_unique_elevation_tile_zone
    words, drawings = _elevation_sheet_1_to_50()
    words += _title(95, 330, "Ensuite A") + _title(395, 330, "Ensuite B")
    zones = resolve_elevation_wall_tiles(words, drawings, ceiling_height_mm=2700.0, niche_width_mm=600.0)
    wall = next(r for r in zones if r.kind == KIND_WALL)
    kw = dict(title=wall.title, width_mm=wall.width_mm, height_mm=wall.height_mm, kind=wall.kind)
    assert select_unique_elevation_tile_zone(zones, **kw) == wall
    assert select_unique_elevation_tile_zone((*zones, wall), **kw) is None
    assert select_unique_elevation_tile_zone((replace(wall, status=STATUS_ABSTAINED),), **kw) is None
    assert select_unique_elevation_tile_zone((replace(wall, area_m2=Decimal("100")),), **kw) is None
    assert select_unique_elevation_tile_zone(zones, **{**kw, "title":"other"}) is None
