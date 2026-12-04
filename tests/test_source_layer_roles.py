"""General wall and floor-finish layer roles across layer standards.

The same physical evidence drawn to different layer standards must be read the same way. The scene below is drawn
to three conventions: an ArchiCAD-style office template (``Enclosure_WallExternal``/``Finish_Floor``), the AIA/NCS
standard (``A-WALL-EXTR``/``A-FLOR-PATT``) and a plain office vocabulary (``Walls - External``/``Floor Finishes``).
They use structurally different rooms: a 100 x 80 rectangle with 3 pt walls, and an L-shaped room with 6 pt walls.
Annotation, finish and unlayered rows never become walls or floors.
"""
from __future__ import annotations

import fitz
import pytest

from pb_source_floor_wall_face_correspondence_shadow import build_floor_to_physical_wall_candidate_receipt
from pb_source_layer_roles import (
    WALL_ROLE_AMBIGUOUS,
    WALL_ROLE_EXTERNAL,
    WALL_ROLE_INTERNAL,
    WALL_ROLE_UNQUALIFIED,
    is_floor_finish_layer,
    is_source_wall_layer,
    layer_words,
    source_wall_layer_role,
)
from pb_source_painted_wall_corner_witness import _source_wall_rectangle
from pb_source_shared_dwelling_envelope_shadow import _painted_wall
from pb_source_wall_endpoint_aperture_review_shadow import _original_dark_wall_host
from pb_three_laurel_native_slider_wall_end_correspondence_shadow import _dark_source_fill

TEMPLATE = {"external": "Enclosure_WallExternal", "internal": "Enclosure_WallInternal", "floor": "Finish_Floor"}
AIA = {"external": "A-WALL-EXTR", "internal": "A-WALL-INTR", "floor": "A-FLOR-PATT"}
OFFICE = {"external": "Walls - External", "internal": "Internal Walls", "floor": "Floor Finishes"}
STANDARDS = (TEMPLATE, AIA, OFFICE)


@pytest.mark.parametrize(
    "name, role",
    [
        ("Enclosure_WallExternal", WALL_ROLE_EXTERNAL),
        ("Enclosure_WallInternal", WALL_ROLE_INTERNAL),
        ("ENCLOSURE_WALLEXTERNAL", WALL_ROLE_EXTERNAL),  # no camel case to split on
        ("enclosure_wallinternal", WALL_ROLE_INTERNAL),
        ("FINISH_WALLTILES", None),
        ("Wallpaper", None),
        ("A-WALL-EXTR", WALL_ROLE_EXTERNAL),
        ("A-WALL-INTR", WALL_ROLE_INTERNAL),
        ("A-WALL-PARTITION", WALL_ROLE_INTERNAL),
        ("A-WALL", WALL_ROLE_UNQUALIFIED),
        ("A-WALL-PATT", WALL_ROLE_UNQUALIFIED),  # wall poche is the wall body
        ("WallExternal", WALL_ROLE_EXTERNAL),
        ("Walls - External", WALL_ROLE_EXTERNAL),
        ("building.wall.internal", WALL_ROLE_INTERNAL),
        ("Internal Walls", WALL_ROLE_INTERNAL),
        ("Wall External Internal", WALL_ROLE_AMBIGUOUS),
        ("Finish_WallTiles", None),
        ("Finish_WallInternal.Cornice", None),
        ("Structure_WallRetaining", None),  # a site retaining wall is not a building wall
        ("L-WALL-FENC", None),
        ("Garden Walls", None),
        ("S-WALL-25CO", WALL_ROLE_UNQUALIFIED),  # structural engineering standard (core-filled block wall)
        ("S-WALL-MISC-8CO", WALL_ROLE_UNQUALIFIED),
        ("Wall Render", None),
        ("A-WALL-IDEN", None),
        ("A-WALL-DIMS", None),
        ("Annotation_WallTags", None),
        ("Structural - Bearing", None),
        ("Window_Glazing", None),
        ("Layer 1", None),
        ("", None),
        (None, None),
        (7, None),
    ],
)
def test_wall_layer_role_reads_the_words_of_any_standard(name, role):
    assert source_wall_layer_role(name) == role
    assert is_source_wall_layer(name) is (role not in (None, WALL_ROLE_AMBIGUOUS))


@pytest.mark.parametrize(
    "name, expected",
    [
        ("Finish_Floor", True),
        ("FINISH_FLOOR", True),
        ("FLOORFINISH", True),
        ("A-FLOR-PATT", True),
        ("Floor Finishes", True),
        ("FLOORING", True),
        ("Floor Tiles", True),
        ("FloorCovering", True),
        ("A-FLOR", False),  # a floor outline layer says nothing about a finish
        ("A-FLOR-OTLN", False),
        ("Annotation_FloorPlan", False),
        ("Floor Finish Tags", False),
        ("Ceiling Finish", False),
        ("Finish_WallTiles", False),
        ("Wall and Floor Finish", False),
        ("Structure_Slab", False),
        ("", False),
        (None, False),
    ],
)
def test_floor_finish_layer_reads_the_words_of_any_standard(name, expected):
    assert is_floor_finish_layer(name) is expected


def test_layer_words_split_separators_digits_and_camel_case():
    assert layer_words("Enclosure_WallExternal") == ("enclosure", "wall", "external")
    assert layer_words("A-WALL-INTR") == ("a", "wall", "intr")
    assert layer_words("FLOORING2") == ("flooring", "floor", "ing", "2")
    assert layer_words("ENCLOSURE_WALLINTERNAL") == ("enclosure", "wallinternal", "wall", "internal")
    assert layer_words(None) == ()


def _outline(points, *, layer):
    closed = [*points, points[0]]
    xs = [p[0] for p in points]
    ys = [p[1] for p in points]
    return {
        "layer": layer,
        "type": "f",
        "fill": (1.0, 1.0, 1.0),
        "rect": fitz.Rect(min(xs), min(ys), max(xs), max(ys)),
        "items": [("l", fitz.Point(*a), fitz.Point(*b)) for a, b in zip(closed, closed[1:])],
    }


def _wall(bounds, *, layer):
    return {"layer": layer, "type": "f", "fill": (0.0, 0.0, 0.0), "rect": fitz.Rect(*bounds), "items": []}


def _rectangle_scene(names):
    """A 100 x 80 room with 3 pt walls; two faces external, two internal."""
    return [
        _outline([(100, 100), (200, 100), (200, 180), (100, 180)], layer=names["floor"]),
        _wall((97, 100, 100, 180), layer=names["external"]),
        _wall((200, 100, 203, 180), layer=names["internal"]),
        _wall((100, 97, 200, 100), layer=names["external"]),
        _wall((100, 180, 200, 183), layer=names["internal"]),
    ]


def _l_shaped_scene(names):
    """An L-shaped room with 6 pt walls: a different shape, wall weight and face count from the rectangle."""
    return [
        _outline([(300, 300), (420, 300), (420, 360), (360, 360), (360, 420), (300, 420)], layer=names["floor"]),
        _wall((294, 300, 300, 420), layer=names["external"]),
        _wall((300, 294, 420, 300), layer=names["external"]),
        _wall((420, 300, 426, 360), layer=names["external"]),
        _wall((360, 360, 420, 366), layer=names["internal"]),
        _wall((360, 360, 366, 420), layer=names["internal"]),
        _wall((300, 420, 366, 426), layer=names["external"]),
    ]


def _words(x, y, label="ROOM"):
    return [(x - 10.0, y - 5.0, x + 10.0, y + 5.0, label, 0, 0, 0)]


@pytest.mark.parametrize("names", STANDARDS, ids=("template", "aia", "office"))
@pytest.mark.parametrize(
    "scene, label_at, faces, boundary",
    [(_rectangle_scene, (150, 140), 4, 360.0), (_l_shaped_scene, (330, 330), 6, 480.0)],
    ids=("rectangle", "l_shape"),
)
def test_floor_to_wall_receipt_is_the_same_under_every_layer_standard(names, scene, label_at, faces, boundary):
    drawings = scene(names)
    receipt = build_floor_to_physical_wall_candidate_receipt(drawings, _words(*label_at), "ROOM")
    assert receipt.floor_candidate_native_path_id == 0
    assert receipt.supporting_native_wall_paths == tuple(range(1, len(drawings)))
    assert len(receipt.wall_face_candidates) == faces
    assert receipt.total_boundary_pdf_pt == pytest.approx(boundary)
    assert receipt.supported_boundary_pdf_pt == pytest.approx(boundary)
    assert receipt.status == "ABSTAINED" and receipt.measurement_authorized is False
    baseline = build_floor_to_physical_wall_candidate_receipt(scene(TEMPLATE), _words(*label_at), "ROOM").to_dict()
    assert receipt.to_dict() == baseline


@pytest.mark.parametrize("names", STANDARDS, ids=("template", "aia", "office"))
@pytest.mark.parametrize("wall_layer", ["A-WALL-IDEN", "Finish_WallTiles", "Annotation_Dimensions", None])
def test_annotation_finish_or_unlayered_rows_are_never_wall_support(names, wall_layer):
    drawings = _rectangle_scene(names)
    for row in drawings[1:]:
        row["layer"] = wall_layer
    receipt = build_floor_to_physical_wall_candidate_receipt(drawings, _words(150, 140), "ROOM")
    assert receipt.floor_candidate_native_path_id == 0
    assert receipt.supporting_native_wall_paths == ()
    assert receipt.supported_boundary_pdf_pt == 0.0


@pytest.mark.parametrize("floor_layer", ["A-FLOR-OTLN", "Annotation_FloorPlan", "Ceiling Finish", None, ""])
def test_a_non_finish_floor_layer_never_becomes_a_floor_candidate(floor_layer):
    drawings = _rectangle_scene(AIA)
    drawings[0]["layer"] = floor_layer
    receipt = build_floor_to_physical_wall_candidate_receipt(drawings, _words(150, 140), "ROOM")
    assert receipt.floor_candidate_native_path_id is None
    assert receipt.reason == "no_source_floor_candidate_containing_label"


@pytest.mark.parametrize("names", STANDARDS, ids=("template", "aia", "office"))
def test_every_wall_host_reader_accepts_each_standard_and_refuses_annotations(names):
    for role in ("external", "internal"):
        row = _wall((10, 10, 13, 90), layer=names[role])
        assert _source_wall_rectangle([row], 0, orientation="vertical", floor_scope="") is not None
        assert _painted_wall(None, row) is True
        assert _original_dark_wall_host(row) is not None
        assert _dark_source_fill(row) is True
    for layer in ("A-WALL-IDEN", "Finish_WallTiles", "Annotation_General", None):
        row = _wall((10, 10, 13, 90), layer=layer)
        assert _source_wall_rectangle([row], 0, orientation="vertical", floor_scope="") is None
        assert _painted_wall(None, row) is False
        assert _original_dark_wall_host(row) is None
        assert _dark_source_fill(row) is False
