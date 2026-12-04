"""Named annotation/dimension layers never become NEW wall-trace ink."""
import pytest

from pb_new_source_annotation_layer_scope import (
    blank_explicit_annotation_layers,
    is_explicit_annotation_layer_name,
)


def _row(layer, items=(("l", (0, 0), (10, 0)),)):
    return {"layer": layer, "fill": None, "color": (0.0, 0.0, 0.0), "items": items}


@pytest.mark.parametrize("layer", [
    "Annotation_FloorPlan",         # descriptive CAD export
    "Annotation_General",
    "A-ANNO-DIMS",                  # AIA/NCS discipline-major-minor naming
    "A-ANNO-NOTE",
    "DIMENSIONS",
    "S-DIM",
])
def test_explicit_annotation_layer_names(layer):
    assert is_explicit_annotation_layer_name(layer)


@pytest.mark.parametrize("layer", [
    "", None, 0,
    "Enclosure_WallExternal",       # walls are never annotation
    "A-WALL", "A-WALL-DIMS",        # wall-named layer wins over a dim token
    "A-DOOR", "A-GLAZ", "0", "Defpoints",
    "Dimmable lighting",            # substring is not a token
    "Annotated walls",              # not the exact token "annotation"
])
def test_non_annotation_layer_names(layer):
    assert not is_explicit_annotation_layer_name(layer)


def test_blanks_only_named_annotation_rows_and_keeps_indices():
    original = [_row("A-WALL"), _row("Annotation_FloorPlan"), _row(""), _row("A-ANNO-DIMS")]
    out, n = blank_explicit_annotation_layers(original, original)
    assert n == 2 and len(out) == 4
    assert out[0] is original[0] and out[2] is original[2]
    assert out[1]["items"] == () and out[3]["items"] == ()


def test_reads_layer_from_original_not_from_earlier_blanked_candidate():
    original = [_row("Annotation_FloorPlan")]
    # an earlier selector (e.g. neutral-dark inclusion) may hand back a row copy
    candidates = [dict(original[0])]
    out, n = blank_explicit_annotation_layers(original, candidates)
    assert n == 1 and out[0]["items"] == ()


def test_unnamed_plan_is_identity():
    original = [_row(""), _row(None), _row("0")]
    out, n = blank_explicit_annotation_layers(original, original)
    assert n == 0 and all(a is b for a, b in zip(out, original))


def test_already_blank_candidate_is_not_counted():
    original = [_row("Annotation_FloorPlan")]
    blank = {"layer": "", "fill": None, "color": None, "items": ()}
    out, n = blank_explicit_annotation_layers(original, [blank])
    assert n == 0 and out[0] is blank


def test_length_mismatch_fails_closed():
    with pytest.raises(ValueError):
        blank_explicit_annotation_layers([_row("")], [])
