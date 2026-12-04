"""Blank explicitly named annotation/dimension CAD layers from NEW wall tracing.

A CAD export that names its layers can draw dimension chains, callout
leaders and setout lines in the same black hairline as walls. Those strokes
are drafting annotation, not construction: when admitted as wall ink, the
external boundary trace detours along a dimension line and encloses a
pocket of empty paper outside the building.

Only rows whose layer name *explicitly* says annotation/dimension are
blanked. Anonymous ink, wall-named layers and every other row are untouched,
so a plan without named layers is byte-identical. Blanked rows keep their
index (an inert empty row), so source-native path numbers never shift.
"""
from __future__ import annotations

import re
from typing import Any, Mapping, Sequence

from pb_layered_wall_doorway_room_ring_shadow import is_explicit_wall_layer_name

_ANNOTATION_LAYER_TOKENS = frozenset({
    "annotation", "annotations", "anno",
    "dimension", "dimensions", "dim", "dims",
})
_BLANK: Mapping[str, Any] = {"layer": "", "fill": None, "color": None, "items": ()}


def is_explicit_annotation_layer_name(layer: Any) -> bool:
    if not isinstance(layer, str) or not layer:
        return False
    if is_explicit_wall_layer_name(layer):
        return False
    return bool(set(re.findall(r"[a-z]+", layer.lower())) & _ANNOTATION_LAYER_TOKENS)


def blank_explicit_annotation_layers(
    original: Sequence[Mapping[str, Any]],
    candidates: Sequence[Mapping[str, Any]],
) -> tuple[tuple[Mapping[str, Any], ...], int]:
    """Return ``candidates`` with rows on named annotation layers blanked.

    The layer is read from ``original`` (the unscoped source row at the same
    index) so an earlier selector that already blanked a row cannot hide it.
    """
    if len(original) != len(candidates):
        raise ValueError("source_native_path_identity_length_mismatch")
    out: list[Mapping[str, Any]] = []
    blanked = 0
    for row, cand in zip(original, candidates):
        layer = row.get("layer") if isinstance(row, Mapping) else None
        if is_explicit_annotation_layer_name(layer) and isinstance(cand, Mapping) and cand.get("items"):
            out.append(_BLANK)
            blanked += 1
        else:
            out.append(cand)
    return tuple(out), blanked
