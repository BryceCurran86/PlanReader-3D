"""Raster-underlay walls drafted as a mid-tone poché band between edge strokes.

Synthetic plans only: several wall drafting styles of the same layout must give
the same rooms, a mid-tone band counts as wall only when edge ink encloses it
with no light pixel between, and an opening span already filled by wall is
rejected. No job coordinates, names or expected values are used.
"""
from __future__ import annotations

import cv2
import fitz
import numpy as np
import pytest

from pb_vr_source_plan_scene_builder import (
    _enclosed_without_light,
    _extract_raster_underlay_walls_and_rooms,
    _poche_wall_band_masks,
)

M_PER_PT = (25.4 / 72.0) * 100.0 / 1000.0  # 1:100


def _band(img: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    return _poche_wall_band_masks(img, 28)


def _h_wall_image(rows: list[int]) -> np.ndarray:
    """One 200 px horizontal band whose rows have the given grey values."""
    img = np.full((60, 260), 255, dtype=np.uint8)
    for i, value in enumerate(rows):
        img[20 + i, 30:230] = value
    return img


def test_grey_poche_between_dark_edges_is_wall_ink():
    img = _h_wall_image([0, 0, 160, 160, 160, 160, 160, 160, 0])
    band_h, _band_v = _band(img)
    assert (band_h[22:28, 40:220] > 0).all()


def test_antialiased_lower_edge_still_encloses_the_band():
    img = _h_wall_image([10, 20, 160, 165, 164, 163, 161, 142, 115])
    band_h, _ = _band(img)
    assert (band_h[22:27, 40:220] > 0).all()


def test_hollow_wall_white_between_strokes_is_not_filled():
    img = _h_wall_image([0, 0, 255, 255, 255, 255, 255, 255, 0])
    band_h, _ = _band(img)
    assert not (band_h[22:28, 40:220] > 0).any()


def test_glazing_sash_with_white_between_rails_is_not_wall():
    img = np.full((60, 260), 255, dtype=np.uint8)
    img[20, 30:230] = 0
    img[28, 30:230] = 0
    # Left sash rails at rows 22-23, right sash rails at rows 25-26; white elsewhere.
    img[22:24, 30:130] = 110
    img[25:27, 130:230] = 110
    img[27, 30:230] = 170
    band_h, _ = _band(img)
    assert not (band_h[21:28, 40:220] > 0).any()


def test_grey_room_fill_wider_than_a_wall_is_not_wall():
    img = np.full((200, 260), 255, dtype=np.uint8)
    img[20:22, 30:230] = 0
    img[170:172, 30:230] = 0
    img[22:170, 30:230] = 160
    band_h, band_v = _band(img)
    assert not (band_h[40:150, 40:220] > 0).any()
    assert not (band_v[40:150, 40:220] > 0).any()


def test_grey_band_without_edge_strokes_is_not_wall():
    img = _h_wall_image([255, 160, 160, 160, 160, 160, 160, 160, 255])
    band_h, _ = _band(img)
    assert not (band_h > 0).any()


def test_vertical_grey_poche_is_wall_ink_for_vertical_walls_only():
    img = _h_wall_image([0, 0, 160, 160, 160, 160, 160, 160, 0]).T.copy()
    band_h, band_v = _band(img)
    assert (band_v[40:220, 22:28] > 0).all()
    assert not (band_h[40:220, 22:28] > 0).any()


def test_enclosure_requires_edges_on_both_sides_without_light_gap():
    edge = np.zeros((9, 1), dtype=bool)
    light = np.zeros((9, 1), dtype=bool)
    edge[0, 0] = edge[8, 0] = True
    assert _enclosed_without_light(edge, light, 10, axis=0)[1:8, 0].all()
    light[4, 0] = True
    got = _enclosed_without_light(edge, light, 10, axis=0)[:, 0]
    # The light pixel itself is never mid-tone; every other pixel is cut off on one side.
    assert not got[[1, 2, 3, 5, 6, 7]].any()
    # Too thick for the band limit.
    light[4, 0] = False
    assert not _enclosed_without_light(edge, light, 3, axis=0)[4, 0]


def _plan_page(tmp_path, partition_style: str, *, doorway: bool = False, swing_arc: bool = False):
    """Two rooms split by a vertical partition drafted in ``partition_style``."""
    img = np.full((600, 800), 255, dtype=np.uint8)
    for x0, y0, x1, y1 in ((150, 120, 650, 130), (150, 470, 650, 480), (150, 120, 160, 480), (640, 120, 650, 480)):
        cv2.rectangle(img, (x0, y0), (x1, y1), 0, -1)
    y_spans = [(130, 470)]
    if doorway:
        y_spans = [(130, 265), (315, 470)]
        cv2.line(img, (400, 265), (400, 315), 40, 2)  # thin door/track ink across the doorway
        if swing_arc:
            # Leaf drawn open from the top jamb and its quarter-arc sweep back to the other jamb.
            cv2.line(img, (400, 265), (450, 265), 0, 2)
            cv2.ellipse(img, (400, 265), (50, 50), 0, 0, 90, 0, 2)
    for ya, yb in y_spans:
        if partition_style == "black":
            cv2.rectangle(img, (395, ya), (405, yb), 0, -1)
        elif partition_style == "grey_poche":
            cv2.rectangle(img, (395, ya), (405, yb), 0, -1)
            cv2.rectangle(img, (397, ya), (403, yb), 160, -1)
        elif partition_style == "hollow":
            cv2.rectangle(img, (395, ya), (396, yb), 0, -1)
            cv2.rectangle(img, (404, ya), (405, yb), 0, -1)
        else:
            raise ValueError(partition_style)
    png = tmp_path / f"plan_{partition_style}_{int(doorway)}_{int(swing_arc)}.png"
    cv2.imwrite(str(png), img)
    doc = fitz.open()
    page = doc.new_page(width=400, height=300)
    page.insert_image(fitz.Rect(0, 0, 400, 300), filename=str(png))
    return doc, page


def _extract(page, words=()):
    return _extract_raster_underlay_walls_and_rooms(page, list(words), m_per_pt=M_PER_PT, dpi=150)


@pytest.mark.parametrize("style", ["black", "grey_poche"])
def test_black_and_grey_poche_partitions_give_the_same_two_rooms(tmp_path, style):
    doc, page = _plan_page(tmp_path, style)
    _o, _e, walls, openings, rooms, _r = _extract(page)
    doc.close()
    big = sorted(round(r.area_m2, 1) for r in rooms if r.area_m2 > 5.0)
    assert len(big) == 2
    assert abs(big[0] - big[1]) <= 0.5
    # A wall drawn as poché is never reported as an opening along its own line.
    assert not openings
    assert any(abs(w.start_m[0] - w.end_m[0]) < 1e-6 and w.length_m > 5.0 for w in walls if w.role == "internal")


def test_hollow_thin_partition_is_unchanged_single_room(tmp_path):
    doc, page = _plan_page(tmp_path, "hollow")
    _o, _e, _walls, _openings, rooms, _r = _extract(page)
    doc.close()
    assert len([r for r in rooms if r.area_m2 > 5.0]) == 1


_SLD_WORDS = [(196.0, 138.0, 206.0, 142.0, "2"), (207.0, 138.0, 214.0, 142.0, "sld"), (215.0, 138.0, 222.0, 142.0, "drs")]


@pytest.mark.parametrize("style", ["black", "grey_poche"])
def test_interior_sliding_callout_with_storage_word_is_a_robe_slider(tmp_path, style):
    doc, page = _plan_page(tmp_path, style, doorway=True)
    # Page pt ~ image px / 2; the doorway is centred near (200, 145) pt.
    words = _SLD_WORDS + [(205.0, 148.0, 220.0, 153.0, "ROBE")]
    _o, _e, _walls, openings, _rooms, _r = _extract(page, words)
    doc.close()
    doors = [o for o in openings if not o.horizontal]
    assert [o.family for o in doors] == ["robe_slider"]
    assert doors[0].door_mechanism == "sliding"


def test_interior_location_alone_does_not_make_a_sliding_callout_a_robe(tmp_path):
    doc, page = _plan_page(tmp_path, "grey_poche", doorway=True)
    _o, _e, _walls, openings, _rooms, _r = _extract(page, _SLD_WORDS)
    doc.close()
    doors = [o for o in openings if not o.horizontal]
    assert [o.family for o in doors] == ["external_sliding"]
    assert doors[0].door_mechanism == "sliding"


@pytest.mark.parametrize("style", ["black", "grey_poche"])
def test_interior_doorway_with_swing_arc_and_no_callout_is_internal_swing(tmp_path, style):
    doc, page = _plan_page(tmp_path, style, doorway=True, swing_arc=True)
    _o, _e, _walls, openings, _rooms, _r = _extract(page)
    doc.close()
    doors = [o for o in openings if not o.horizontal]
    assert [(o.opening_kind, o.family, o.door_mechanism) for o in doors] == [("door", "internal_swing", "swing")]


@pytest.mark.parametrize("style", ["black", "grey_poche"])
def test_interior_doorway_without_callout_or_arc_is_a_passage_not_a_door(tmp_path, style):
    doc, page = _plan_page(tmp_path, style, doorway=True)
    _o, _e, _walls, openings, _rooms, _r = _extract(page)
    doc.close()
    gaps = [o for o in openings if not o.horizontal]
    assert [(o.opening_kind, o.family, o.door_mechanism) for o in gaps] == [("passage", "internal_passage", None)]
