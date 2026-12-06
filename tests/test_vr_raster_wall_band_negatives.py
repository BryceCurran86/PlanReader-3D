"""Raster wall bands (Lot16-style pages): dimension strings and fixture boxes never become walls or rooms; a real band does."""
from __future__ import annotations

import pytest

fitz = pytest.importorskip("fitz")
pytest.importorskip("cv2")

from pb_vr_source_plan_scene_builder import _extract_raster_underlay_walls_and_rooms  # noqa: E402

M_PER_PT_1_100 = 0.0254 / 72.0 * 100.0
WALL_T = 7.0                                    # about 250 mm at 1:100


def _page(extra=None, *, rotate_quarter=False):
    doc = fitz.open()
    page = doc.new_page(width=842, height=595)
    rects = [(100, 100, 400, 100 + WALL_T), (100, 300 - WALL_T, 400, 300), (100, 100, 100 + WALL_T, 300), (400 - WALL_T, 100, 400, 300)]
    if rotate_quarter:
        rects = [(y0 + 200, x0 - 50, y1 + 200, x1 - 50) for x0, y0, x1, y1 in rects]
    for r in rects:
        page.draw_rect(fitz.Rect(*r), color=(0, 0, 0), fill=(0, 0, 0))
    if extra is not None:
        extra(page)
    return doc, page


def _read(page):
    _origin, _extent, walls, _openings, rooms, rejected = _extract_raster_underlay_walls_and_rooms(
        page, page.get_text("words"), m_per_pt=M_PER_PT_1_100)
    return walls, rooms, rejected


def _summary(page):
    walls, rooms, _ = _read(page)
    return (len(walls), sorted(round(r.area_m2, 2) for r in rooms))


def _dimension_string(page):
    page.draw_line((100, 80), (400, 80), color=(0, 0, 0), width=0.5)
    for x in (100, 250, 400):
        page.draw_line((x - 3, 83), (x + 3, 77), color=(0, 0, 0), width=0.5)
    page.insert_text((240, 76), "3,000", fontsize=7)


def _fixture_box(page):
    page.draw_rect(fitz.Rect(300, 120, 380, 150), color=(0, 0, 0), width=0.6)   # a bench outline inside the room
    page.draw_circle((340, 135), 6, color=(0, 0, 0), width=0.4)                  # its sink


def _dimension_inside(page):
    page.draw_line((120, 200), (380, 200), color=(0, 0, 0), width=0.5)          # a running dimension across the room
    for x in (120, 250, 380):
        page.draw_line((x - 3, 203), (x + 3, 197), color=(0, 0, 0), width=0.5)


def _real_partition(page):
    page.draw_rect(fitz.Rect(248, 100, 252.5, 300), color=(0, 0, 0), fill=(0, 0, 0))


def test_a_closed_banded_shell_is_one_room():
    _, page = _page()
    walls, rooms, rejected = _read(page)
    assert len(rooms) == 1 and walls and not rejected


@pytest.mark.parametrize("negative", [_dimension_string, _fixture_box, _dimension_inside])
def test_dimension_strings_and_fixture_boxes_add_no_wall_and_no_room(negative):
    _, plain = _page()
    _, with_negative = _page(negative)
    assert _summary(with_negative) == _summary(plain)


def test_a_real_filled_band_splits_the_room():
    _, page = _page(_real_partition)
    _, rooms, _ = _read(page)
    assert len(rooms) == 2
    assert abs(rooms[0].area_m2 - rooms[1].area_m2) < 0.5


def test_negatives_stay_negative_on_a_quarter_turned_plan():
    _, plain = _page(rotate_quarter=True)

    def fixture_turned(page):
        page.draw_rect(fitz.Rect(320, 300, 350, 380), color=(0, 0, 0), width=0.6)

    _, with_fixture = _page(fixture_turned, rotate_quarter=True)
    assert _summary(with_fixture) == _summary(plain) and len(_read(plain)[1]) == 1
