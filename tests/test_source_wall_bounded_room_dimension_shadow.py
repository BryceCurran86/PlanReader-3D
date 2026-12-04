"""Room areas from figured dimensions that span facing wall faces: geometry selects, text supplies the value."""
from __future__ import annotations

from decimal import Decimal

import fitz

from pb_source_wall_bounded_room_dimension_shadow import (
    MM_TO_PT_AT_FULL_SIZE,
    STATUS_ABSTAINED,
    STATUS_RESOLVED,
    resolve_wall_bounded_rooms,
    sheet_scale,
)

T = 4.0  # wall thickness on paper, pt


def _wall(x0, y0, x1, y1):
    return {"fill": (0.0, 0.0, 0.0), "rect": fitz.Rect(x0, y0, x1, y1), "items": []}


def _grid(x0, y0, x1, y1, pitch):
    items = []
    y = y0 + pitch
    while y < y1:
        items.append(("l", fitz.Point(x0, y), fitz.Point(x1, y)))
        y += pitch
    x = x0 + pitch
    while x < x1:
        items.append(("l", fitz.Point(x, y0), fitz.Point(x, y1)))
        x += pitch
    return {"fill": None, "color": (0.75, 0.75, 0.75), "items": items, "rect": fitz.Rect(x0, y0, x1, y1)}


def _word(x, y, text, *, vertical=False, block=0):
    n = len(text)
    if vertical:
        return (x, y, x + 8.0, y + 5.0 * n, text, block, 0, 0)
    return (x, y, x + 5.0 * n, y + 8.0, text, block, 0, 0)


def _room(x0, y0, width_mm, depth_mm, scale, *, door_on_bottom=False):
    """Walls around a clear rectangle; returns (walls, clear rect, words for the two dimensions)."""
    w = width_mm * MM_TO_PT_AT_FULL_SIZE / scale
    d = depth_mm * MM_TO_PT_AT_FULL_SIZE / scale
    x1, y1 = x0 + w, y0 + d
    walls = [
        _wall(x0 - T, y0 - T, x1 + T, y0),          # top
        _wall(x0 - T, y0, x0, y1),                  # left
        _wall(x1, y0, x1 + T, y1),                  # right
    ]
    if door_on_bottom:  # jambs only, a wide doorway between them
        walls += [_wall(x0 - T, y1, x0 + 0.1 * w, y1 + T), _wall(x1 - 0.1 * w, y1, x1 + T, y1 + T)]
    else:
        walls.append(_wall(x0 - T, y1, x1 + T, y1 + T))
    words = [
        _word((x0 + x1) / 2 - 10, y1 + 20, f"{width_mm:,.0f}"),
        _word(x0 - 30, (y0 + y1) / 2 - 10, f"{depth_mm:,.0f}", vertical=True),
    ]
    return walls, (x0, y0, x1, y1), words


def _scale_note(n):
    return _word(500, 700, f"1:{n}")


def test_detail_plan_at_1_to_50_with_tile_grid():
    walls, rect, words = _room(100, 100, 2750, 1880, 50)
    drawings = walls + [_grid(*rect, 300 * MM_TO_PT_AT_FULL_SIZE / 50)]
    (room,) = resolve_wall_bounded_rooms(words + [_scale_note(50)], drawings)
    assert room.status == STATUS_RESOLVED
    assert room.area_m2 == Decimal("5.17") and room.floor_finish == "TILES"
    assert room.sheet_scale == 50


def test_enlarged_plan_at_1_to_20_open_doorway_side_without_grid():
    walls, _rect, words = _room(60, 60, 1560, 1110, 20, door_on_bottom=True)
    (room,) = resolve_wall_bounded_rooms(words + [_scale_note(20)], walls)
    assert room.status == STATUS_RESOLVED
    assert room.area_m2 == Decimal("1.7316") and room.floor_finish is None


def test_cupboard_inside_a_room_yields_to_the_room():
    walls, rect, words = _room(100, 100, 1680, 3080, 50)
    x0, y0, x1, y1 = rect
    cup_depth = 1200 * MM_TO_PT_AT_FULL_SIZE / 50
    cup_x0 = x1 - 0.35 * (x1 - x0)
    walls += [_wall(cup_x0, y0 + cup_depth, x1, y0 + cup_depth + T), _wall(cup_x0 - T, y0, cup_x0, y0 + cup_depth + T)]
    words.append(_word(x1 + 20, y0 + cup_depth / 2 - 10, "1,200", vertical=True))
    rooms = [r for r in resolve_wall_bounded_rooms(words + [_scale_note(50)], walls) if r.status == STATUS_RESOLVED]
    assert [(r.width_mm, r.depth_mm) for r in rooms] == [(1680.0, 3080.0)]


def test_wall_across_the_interior_divides_an_overall_dimension():
    walls, rect, words = _room(100, 100, 3000, 8000, 100)
    x0, y0, x1, y1 = rect
    mid = (y0 + y1) / 2
    walls.append(_wall(x0, mid, x1, mid + T))
    assert [r for r in resolve_wall_bounded_rooms(words + [_scale_note(100)], walls) if r.status == STATUS_RESOLVED] == []


def test_two_values_fitting_the_same_faces_abstain():
    walls, rect, words = _room(100, 100, 3150, 4200, 100)
    x0, y0, x1, y1 = rect
    words = [_word((x0 + x1) / 2 - 10, y1 + 20, "3,130"), _word((x0 + x1) / 2 - 10, y1 + 34, "3,170"), words[1]]
    rooms = resolve_wall_bounded_rooms(words + [_scale_note(100)], walls)
    assert rooms and all(r.status == STATUS_ABSTAINED for r in rooms)


def test_sheet_with_several_scales_or_none_abstains():
    walls, _rect, words = _room(100, 100, 2750, 1880, 50)
    assert resolve_wall_bounded_rooms(words + [_scale_note(50), _scale_note(100)], walls) == ()
    assert resolve_wall_bounded_rooms(words, walls) == ()
    assert sheet_scale([_scale_note(50), _scale_note(50)]) == 50


def test_value_that_does_not_match_the_wall_spacing_is_not_used():
    walls, rect, words = _room(100, 100, 2750, 1880, 50)
    words[0] = _word(200, 300, "2,900")  # 5 % away from the drawn spacing
    assert [r for r in resolve_wall_bounded_rooms(words + [_scale_note(50)], walls) if r.status == STATUS_RESOLVED] == []


def test_input_order_does_not_change_results():
    walls, rect, words = _room(100, 100, 1680, 3080, 50, door_on_bottom=True)
    drawings = walls + [_grid(*rect, 17.0)]
    words = words + [_scale_note(50)]
    assert resolve_wall_bounded_rooms(words, drawings) == resolve_wall_bounded_rooms(words[::-1], drawings[::-1])
