"""General source layer roles for native CAD exports: wall bodies and floor-finish outlines.

Several shared producers used to recognise walls by one CAD template's literal layer names
(``Enclosure_WallExternal`` / ``Enclosure_WallInternal``) and floor finishes by ``Finish_Floor``. A plan drawn to the
AIA/NCS standard (``A-WALL-EXTR``, ``A-FLOR-PATT``), to ISO 13567, or to an office's own vocabulary then had no wall
or floor-finish evidence at all. These roles read the WORDS of a layer name instead, so any layer standard that names
its walls and floor finishes is understood the same way.

Rules (layer name only; never geometry, a project, a page, a file name or an expected value):

* A **wall** layer is one the repository's wall convention already accepts (``is_explicit_wall_layer_name``: the name
  says wall and not finish/tile/lining/cladding/paint), whose words do not name a finish applied to a wall (tiles,
  render, plaster, skirting, ...) and are not an annotation of walls (tags, dimensions, notes, text, identifiers).
  A wall hatch/pattern layer (``A-WALL-PATT``) is the wall body's poche and stays a wall layer. A site or landscape
  wall (retaining wall, fence, planter) is not a building wall.
* Its **role** is ``external`` or ``internal`` when its words say so (``external``/``exterior``/``ext``/``extr``;
  ``internal``/``interior``/``int``/``intr``/``partition``/``part``), ``unqualified`` when they say neither, and
  ``ambiguous`` when they say both. Only ``ambiguous`` is ever refused.
* A **floor-finish** layer names a floor (``floor``/``floors``/``flor``) together with a finish
  or floor material (``finish``/``fin``/``covering``/``patt``/``pattern``/``tile``/``vinyl``/``carpet``, plurals
  included), or is ``flooring``. It never also
  names a wall, ceiling or roof, and is never an annotation.

A layer that is missing, empty or not a string has no role. Unlayered documents therefore behave exactly as before:
these roles only replace one template's literals with the general reading of the same kind of source fact.
"""
from __future__ import annotations

import re
from typing import Any, Optional

from pb_wall_layer_evidence_shadow import is_explicit_wall_layer_name

WALL_ROLE_EXTERNAL = "external"
WALL_ROLE_INTERNAL = "internal"
WALL_ROLE_UNQUALIFIED = "unqualified"
WALL_ROLE_AMBIGUOUS = "ambiguous"

_EXTERNAL_WORDS = frozenset({"external", "exterior", "ext", "extr"})
_INTERNAL_WORDS = frozenset({"internal", "interior", "int", "intr", "partition", "partitions", "part"})
_ANNOTATION_WORDS = frozenset({
    "anno", "annotation", "annotations", "dim", "dims", "dimension", "dimensions", "iden", "ident", "tag", "tags",
    "note", "notes", "text", "txt", "label", "labels",
})
# Finishes applied TO a wall are not the wall body (the shared convention already refuses finish/tile/lining/
# cladding/paint as whole tokens; camel-case words such as ``WallTiles`` are caught here).
_WALL_FINISH_WORDS = frozenset({
    "finish", "finishes", "tile", "tiles", "tiling", "lining", "linings", "cladding", "paint", "wallpaper",
    "render", "rendering", "plaster", "skirting", "skirtings",
})
# Site and landscape walls (retaining walls, fences, planters) are walls, but not the walls of a building or dwelling.
_SITE_WALL_WORDS = frozenset({
    "retaining", "retain", "ret", "fence", "fences", "fenc", "fencing", "landscape", "landscaping", "garden", "planter",
    "planters",
})
_FLOOR_WORDS = frozenset({"floor", "floors", "flor"})
_FLOOR_FINISH_WORDS = frozenset({
    "finish", "finishes", "fin", "covering", "coverings", "patt", "pattern", "tile", "tiles", "tiling", "vinyl",
    "carpet", "carpets",
})
_NOT_FLOOR_FINISH_WORDS = frozenset({"wall", "walls", "ceiling", "ceilings", "clng", "roof", "roofs"}) | _ANNOTATION_WORDS
_WORD = re.compile(r"[A-Z]+(?![a-z])|[A-Z]?[a-z]+|[0-9]+")


_ANCHORS = ("wall", "floor")


def layer_words(name: Any) -> tuple[str, ...]:
    """Lower-case words of a layer name, split at separators, digits and camel-case boundaries.

    An all-capitals or all-lower-case compound (``WALLINTERNAL``, ``floorfinish``) has no camel-case boundary, so a
    word containing ``wall`` or ``floor`` also contributes its pieces around that anchor; the compound itself is kept.
    """
    if not isinstance(name, str):
        return ()
    words: list[str] = []
    for word in (w.lower() for w in _WORD.findall(name)):
        words.append(word)
        for anchor in _ANCHORS:
            if anchor in word and word != anchor:
                head, _, tail = word.partition(anchor)
                words.extend(piece for piece in (head, anchor, tail) if piece)
                break
    return tuple(words)


def source_wall_layer_role(name: Any) -> Optional[str]:
    """The wall role a layer name states, or None when the layer is not a wall body layer."""
    if not isinstance(name, str) or not name.strip() or not is_explicit_wall_layer_name(name):
        return None
    words = set(layer_words(name))
    if words & (_ANNOTATION_WORDS | _WALL_FINISH_WORDS | _SITE_WALL_WORDS):
        return None
    external = bool(words & _EXTERNAL_WORDS)
    internal = bool(words & _INTERNAL_WORDS)
    if external and internal:
        return WALL_ROLE_AMBIGUOUS
    if external:
        return WALL_ROLE_EXTERNAL
    if internal:
        return WALL_ROLE_INTERNAL
    return WALL_ROLE_UNQUALIFIED


def is_source_wall_layer(name: Any) -> bool:
    """True for a wall body layer of any stated role except one that names both external and internal."""
    role = source_wall_layer_role(name)
    return role is not None and role != WALL_ROLE_AMBIGUOUS


def is_floor_finish_layer(name: Any) -> bool:
    """True when the layer name states a floor finish (and nothing that would make it a wall, ceiling or note)."""
    words = set(layer_words(name))
    if not words or words & _NOT_FLOOR_FINISH_WORDS:
        return False
    if "flooring" in words:
        return True
    return bool(words & _FLOOR_WORDS) and bool(words & _FLOOR_FINISH_WORDS)
