"""Open plan is decided by enclosed-region topology, never by room-name vocabulary (3Laurel task 12).

Named areas (LIVING, KITCHEN, DINING ...) are sections of ONE room only when a single enclosed region, formed by
walls plus typed doorway closures, holds them. Bare strings without a position, the same name repeated, labels split
by a genuine wall, and non-room text (dimensions, door tags) can never establish it.
"""
from __future__ import annotations

import copy
from types import SimpleNamespace

import pytest

from pb_source_fabricated_wall_box_closure_runtime import (
    positioned_room_label_inputs,
    run_fabricated_wall_box_closure_from_footprint_trace,
    run_fabricated_wall_box_closure_stage,
)
from pb_structural_room_region_shadow import RegionLabelInput

_POLY = [(100.0, 100.0), (400.0, 100.0), (400.0, 300.0), (100.0, 300.0)]
_BOX = [
    {"id": "top", "x1": 100, "y1": 100, "x2": 400, "y2": 100},
    {"id": "right", "x1": 400, "y1": 100, "x2": 400, "y2": 300},
    {"id": "bottom", "x1": 400, "y1": 300, "x2": 100, "y2": 300},
    {"id": "left", "x1": 100, "y1": 300, "x2": 100, "y2": 100},
]
_DIVIDER = {"id": "mid", "x1": 250, "y1": 100, "x2": 250, "y2": 300}
_LIVING_W = RegionLabelInput("a", "LIVING", (140.0, 180.0, 180.0, 190.0))
_KITCHEN_E = RegionLabelInput("b", "KITCHEN", (300.0, 180.0, 345.0, 190.0))


def _run(scene, labels=(), names=()):
    return run_fabricated_wall_box_closure_stage(
        exterior_polygon_pdf_pts=_POLY,
        wall_network_segments=tuple(scene),
        room_labels=tuple(names),
        room_label_inputs=tuple(labels),
    )


def test_two_named_sections_in_one_enclosed_region_are_open_plan():
    r = _run(_BOX, (_LIVING_W, _KITCHEN_E))
    assert r.room_region_count == 1
    assert r.open_plan_merged is True
    assert len(r.open_plan_region_ids) == 1
    d = r.to_dict()
    assert d["open_plan_region_ids"] == list(r.open_plan_region_ids)
    assert d["open_plan_basis"] == "one_enclosed_region_holds_multiple_positioned_room_labels"
    assert d["measurement_authorized"] is False


def test_names_alone_never_establish_open_plan():
    # The pre-fix stage returned True here: LIVING + KITCHEN anywhere in the word list.
    r = _run(_BOX, (), names=("LIVING", "KITCHEN", "DINING"))
    assert r.open_plan_merged is False
    assert r.open_plan_region_ids == ()


def test_no_wall_network_never_open_plan_even_with_labels():
    r = _run((), (_LIVING_W, _KITCHEN_E), names=("LIVING", "KITCHEN"))
    assert r.room_region_count == 0
    assert r.open_plan_merged is False


def test_genuine_wall_between_sections_is_not_open_plan():
    r = _run([*_BOX, _DIVIDER], (_LIVING_W, _KITCHEN_E), names=("LIVING", "KITCHEN"))
    assert r.room_region_count == 2
    assert r.open_plan_merged is False


def test_two_dwellings_each_one_living_one_kitchen_not_merged_across_party_wall():
    # Each dwelling's LIVING and KITCHEN sit in separate rooms; the party wall and the dividers are real walls.
    scene = [
        *_BOX,
        _DIVIDER,
        {"id": "w.split", "x1": 100, "y1": 200, "x2": 250, "y2": 200},
        {"id": "e.split", "x1": 250, "y1": 200, "x2": 400, "y2": 200},
    ]
    labels = (
        RegionLabelInput("w1", "LIVING", (140.0, 140.0, 180.0, 150.0)),
        RegionLabelInput("w2", "KITCHEN", (140.0, 240.0, 185.0, 250.0)),
        RegionLabelInput("e1", "LIVING", (300.0, 140.0, 340.0, 150.0)),
        RegionLabelInput("e2", "KITCHEN", (300.0, 240.0, 345.0, 250.0)),
    )
    r = _run(scene, labels, names=("LIVING", "KITCHEN", "LIVING", "KITCHEN"))
    assert r.room_region_count == 4
    assert r.open_plan_merged is False


def test_only_regions_holding_two_sections_are_reported():
    scene = [*_BOX, _DIVIDER]
    labels = (
        RegionLabelInput("a", "LIVING", (120.0, 150.0, 160.0, 160.0)),
        RegionLabelInput("b", "DINING", (120.0, 250.0, 160.0, 260.0)),
        RegionLabelInput("c", "BED 2", (300.0, 180.0, 340.0, 190.0)),
    )
    r = _run(scene, labels)
    assert r.room_region_count == 2
    assert r.open_plan_merged is True
    assert len(r.open_plan_region_ids) == 1


def test_same_name_repeated_in_one_region_is_not_open_plan():
    labels = (
        RegionLabelInput("a", "LIVING", (140.0, 180.0, 180.0, 190.0)),
        RegionLabelInput("b", "living", (300.0, 180.0, 340.0, 190.0)),
    )
    assert _run(_BOX, labels).open_plan_merged is False


def test_blank_label_text_does_not_count():
    labels = (_LIVING_W, RegionLabelInput("b", "   ", (300.0, 180.0, 340.0, 190.0)))
    assert _run(_BOX, labels).open_plan_merged is False


def test_label_order_and_input_immutability():
    labels = [_LIVING_W, _KITCHEN_E]
    scene = copy.deepcopy(_BOX)
    before = (copy.deepcopy(labels), copy.deepcopy(scene))
    a = _run(scene, labels)
    b = _run(list(reversed(scene)), list(reversed(labels)))
    assert (labels, scene) == before
    assert a.open_plan_region_ids == b.open_plan_region_ids
    assert a.to_dict() == _run(scene, labels).to_dict()


# --- positioned label candidates from native source words -----------------------------------------------------


def test_positioned_labels_take_whole_native_lines_from_shared_vocabulary():
    words = [
        (140, 180, 180, 190, "LIVING", 0, 0, 0),
        (300, 180, 320, 190, "BED", 1, 0, 0),
        (322, 180, 326, 190, "2", 1, 0, 1),
        (200, 250, 220, 260, "2400", 2, 0, 0),   # a dimension is not a room name
        (200, 270, 215, 280, "D03", 3, 0, 0),    # nor is a door tag
    ]
    labels = positioned_room_label_inputs(words)
    assert [x.text for x in labels] == ["LIVING", "BED 2"]
    assert labels[1].bbox == (300.0, 180.0, 326.0, 190.0)
    assert labels[1].source_word_ids == ("word:1", "word:2")
    assert all(x.trust == "not_supplied" for x in labels)


def test_room_word_embedded_in_a_note_line_is_not_cherry_picked():
    words = [
        (140, 180, 160, 190, "PROVIDE", 0, 0, 0),
        (162, 180, 200, 190, "KITCHEN", 0, 0, 1),
        (202, 180, 240, 190, "EXHAUST", 0, 0, 2),
        (242, 180, 250, 190, "FAN", 0, 0, 3),
        (252, 180, 290, 190, "AS", 0, 0, 4),
        (292, 180, 330, 190, "REQUIRED", 0, 0, 5),
        (332, 180, 370, 190, "BY", 0, 0, 6),
        (372, 180, 390, 190, "CODE", 0, 0, 7),
    ]
    assert positioned_room_label_inputs(words) == ()


def test_positioned_labels_accept_mappings_and_reject_malformed_rows():
    words = [
        {"text": "KITCHEN", "bbox": (300, 180, 345, 190)},
        {"text": "LIVING", "bbox": (float("nan"), 0, 1, 1)},
        {"text": "LIVING", "bbox": (10, 10, 5, 5)},
        ("short",),
        None,
    ]
    labels = positioned_room_label_inputs(words)
    assert [x.text for x in labels] == ["KITCHEN"]


def test_positioned_labels_are_deterministic_and_order_independent():
    words = [(140, 180, 180, 190, "LIVING", 0, 0, 0), (300, 180, 345, 190, "KITCHEN", 1, 0, 0)]
    a = positioned_room_label_inputs(words)
    b = positioned_room_label_inputs(list(reversed(words)))
    # word ids index the caller's list (provenance), so compare identity, text and position
    assert [(x.label_id, x.text, x.bbox) for x in a] == [(x.label_id, x.text, x.bbox) for x in b]
    assert a == positioned_room_label_inputs(words)
    assert len({x.label_id for x in a}) == 2


# --- footprint-trace entry -----------------------------------------------------------------------------------


def _line_drawing(x1, y1, x2, y2):
    p = SimpleNamespace
    return {"layer": "WallExternal", "items": [("l", p(x=x1, y=y1), p(x=x2, y=y2))]}


@pytest.mark.parametrize("divided", [False, True])
def test_footprint_entry_derives_open_plan_from_positioned_source_words(divided):
    drawings = [
        _line_drawing(100, 100, 400, 100),
        _line_drawing(400, 100, 400, 300),
        _line_drawing(400, 300, 100, 300),
        _line_drawing(100, 300, 100, 100),
    ]
    if divided:
        drawings.append(_line_drawing(250, 100, 250, 300))
    words = [(140, 180, 180, 190, "LIVING", 0, 0, 0), (300, 180, 345, 190, "KITCHEN", 1, 0, 0)]
    out = run_fabricated_wall_box_closure_from_footprint_trace(
        footprint_polygon_pdf_pts=_POLY, drawings=drawings, source_words=words,
    )
    assert out["room_region_count"] == (2 if divided else 1)
    assert out["open_plan_merged"] is (not divided)
    assert out["measurement_authorized"] is False


def test_footprint_entry_names_without_region_never_open_plan():
    words = [(140, 180, 180, 190, "LIVING", 0, 0, 0), (300, 180, 345, 190, "KITCHEN", 1, 0, 0)]
    out = run_fabricated_wall_box_closure_from_footprint_trace(
        footprint_polygon_pdf_pts=_POLY, drawings=[], source_words=words,
    )
    assert out["open_plan_merged"] is False


# --- wall paths drawn as closed strips (every edge counts) -------------------------------------------------------


def _strip_rows(x0, y0, x1, y1, kind="lines"):
    p = SimpleNamespace
    if kind == "re":
        return [{"layer": "Enclosure_WallInternal", "fill": (0, 0, 0),
                 "items": [("re", SimpleNamespace(x0=x0, y0=y0, x1=x1, y1=y1))]}]
    if kind == "qu":
        quad = SimpleNamespace(ul=p(x=x0, y=y0), ur=p(x=x1, y=y0), lr=p(x=x1, y=y1), ll=p(x=x0, y=y1))
        return [{"layer": "Enclosure_WallInternal", "fill": (0, 0, 0), "items": [("qu", quad)]}]
    c = [(x0, y0), (x1, y0), (x1, y1), (x0, y1)]
    items = [("l", p(x=c[i][0], y=c[i][1]), p(x=c[(i + 1) % 4][0], y=c[(i + 1) % 4][1])) for i in range(4)]
    return [{"layer": "Enclosure_WallInternal", "fill": (0, 0, 0), "items": items}]


def _strip_room(kind, divided):
    rows = []
    for box in ((0, 0, 100, 2), (0, 2, 2, 98), (98, 2, 100, 98), (0, 98, 100, 100)):
        rows += _strip_rows(*box, kind=kind)
    if divided:
        rows += _strip_rows(49, 2, 51, 98, kind=kind)
    return rows


@pytest.mark.parametrize("kind", ["lines", "re", "qu"])
@pytest.mark.parametrize("divided", [False, True])
def test_footprint_entry_encloses_rooms_from_strip_walls(kind, divided):
    # Main kept only the FIRST line of each wall path: a strip-walled room gave 0 regions, so room counts and
    # open-plan topology were dead on ordinarily drawn walls.
    words = [(20, 40, 40, 48, "LIVING", 0, 0, 0), (70, 40, 90, 48, "KITCHEN", 1, 0, 0)]
    out = run_fabricated_wall_box_closure_from_footprint_trace(
        footprint_polygon_pdf_pts=[(0, 0), (100, 0), (100, 100), (0, 100)],
        drawings=_strip_room(kind, divided),
        source_words=words,
    )
    assert out["room_region_count"] == (2 if divided else 1)
    assert out["open_plan_merged"] is (not divided)


def test_path_item_edges_rejects_malformed_items():
    from pb_source_fabricated_wall_box_closure_runtime import _path_item_edges

    p = SimpleNamespace
    assert _path_item_edges(("c", p(x=0, y=0), p(x=1, y=1), p(x=2, y=2), p(x=3, y=3))) == ()   # curves: not walls
    assert _path_item_edges(("l", p(x=float("nan"), y=0), p(x=1, y=1))) == ()
    assert _path_item_edges(("l", p(x=1, y=1), p(x=1, y=1))) == ()                              # zero length
    assert _path_item_edges(("re", "not a rect")) == ()
    assert _path_item_edges(()) == ()
    assert _path_item_edges(None) == ()
    assert len(_path_item_edges(("re", p(x0=0, y0=0, x1=4, y1=2)))) == 4
