"""May a closed source perimeter stand as the building outline although wall-like ink remains outside it?

Title blocks, legend tables, sheet borders, kerbs and section markers are drawn with the same strokes as walls, so nearly every sheet
keeps some. The owner accepted (2026-12-11) that such a perimeter is a CANDIDATE when the sheet itself shows nothing else is a building:

* at least two different printed room names lie inside it, and every other standalone room name in that lettering size or larger lies
  inside too. Named outdoor spaces (porch, carport, refuse enclosure) may lie outside. A section or elevation title in that lettering
  means the closed shape is not a plan;
* every outside piece is detached from it, carries no label and no authenticated wall identity;
* no outside piece, alone or with neighbours a doorway away, encloses a space or forms an open-fronted one (three sides).

Anything else abstains. Topology only: no wall role, length, area or quantity follows. A separate building with no printed name and no
enclosed or three-sided shape would not be noticed; that is the known limit of this evidence.
"""
from __future__ import annotations

import math
import re
from collections.abc import Mapping, Sequence
from typing import Any

from shapely.geometry import Polygon, box
from shapely.ops import polylabel, unary_union

from pb_source_native_exterior_endpoint_authority_shadow import CONTACT_PT
from pb_source_spatial_subdivision_shadow import _is_outdoor_name

ACCEPTED = "source_closed_ring_holds_every_room_name_outside_ink_detached_unnamed"
MIN_ROOM_NAMES = 2
MAX_LABEL_WORDS = 4
SAME_LETTERING = 0.85          # a label this fraction of the plan's smallest room lettering, or larger, counts as a room label
DOORWAY_BANDS = 6.0            # a doorway is up to about this many wall thicknesses wide
NEAR_MAX_HULL_FRACTION = 0.01  # a piece within a doorway of the building must be a speck beside it
OPEN_FRONT_MAX = 0.40          # share of a space's edge left open: an L leaves at least 0.41, three sides leave less

_ROOM_WORDS = frozenset("""
BED BEDROOM MASTER GUEST LIVING LOUNGE FAMILY RUMPUS MEDIA THEATRE THEATER SNUG KITCHEN DINING PANTRY MEALS CAFE BATH BATHROOM ENS
ENSUITE WC TOILET POWDER SHOWER LAUNDRY LDY LINEN ROBE WIR WIP STORE STORAGE CORRIDOR HALL HALLWAY ENTRY FOYER LOBBY VESTIBULE PASSAGE
AIRLOCK STAIR STAIRS OFFICE STUDY LIBRARY WORKSHOP STUDIO GARAGE SHED NURSERY PLAYROOM SUNROOM CELLAR ROOM SALES RECEPTION FREEZER
KITCHENETTE TEA PLANT MEETING WAITING CONSULT TENANCY SHOP KIOSK UNIT DWELLING
""".split())
_OUTDOOR = re.compile(r"\b(REFUSE|BIN STORE|BIN ENCLOSURE|BIN AREA|BINS|CLOTHES ?LINE|GARBAGE)\b")
_OTHER_VIEW = re.compile(r"\b(SECTION|ELEVATION)S?\b")


def standalone_labels(words: Sequence[Any]) -> list[tuple[str, Polygon, float]]:
    """(text, box, lettering height) of each text block of at most ``MAX_LABEL_WORDS`` words. Needs the source's block numbers."""
    blocks: dict[Any, list[tuple[str, tuple[float, ...]]]] = {}
    for word in words:
        if isinstance(word, Mapping) or len(word) < 6:
            continue
        try:
            bounds = tuple(float(v) for v in word[:4])
        except (TypeError, ValueError):
            continue
        if all(map(math.isfinite, bounds)) and bounds[0] < bounds[2] and bounds[1] < bounds[3] and str(word[4]).strip():
            blocks.setdefault(word[5], []).append((str(word[4]).strip(), bounds))
    out = []
    for rows in blocks.values():
        if len(rows) <= MAX_LABEL_WORDS:
            height = max(min(b[2] - b[0], b[3] - b[1]) for _t, b in rows)
            text = " ".join(t for t, _b in rows).upper()
            out.append((text, unary_union([box(*b) for _t, b in rows]).envelope, height))
    return out


def _is_room_name(text: str) -> bool:
    return any(token in _ROOM_WORDS for token in re.findall(r"[A-Z]+", text))


def _is_outdoor(text: str) -> bool:
    return bool(_OUTDOOR.search(text)) or _is_outdoor_name(text)


def _parts(shape: Any) -> list[Any]:
    return [p for p in getattr(shape, "geoms", [shape]) if p.geom_type == "Polygon" and not p.is_empty]


def _holds_a_space(shape: Any, band: float) -> bool:
    """A space wider than a wall, enclosed or open on one side only."""
    def wide(space: Any) -> bool:
        return space.exterior.distance(polylabel(space, tolerance=max(0.05, 0.1 * band))) > band

    for part in _parts(shape):
        if any(wide(Polygon(ring)) for ring in part.interiors):
            return True
        hull = part.convex_hull
        for pocket in _parts(hull.difference(Polygon(part.exterior))):
            open_edge = pocket.exterior.intersection(hull.exterior.buffer(CONTACT_PT)).length
            if open_edge < OPEN_FRONT_MAX * pocket.exterior.length and wide(pocket):
                return True
    return False


def detached_named_refuse_enclosure_bars(ring, outside, band, source_words):
    """Separate an independently closed, explicitly named refuse enclosure.

    This is only a competing-perimeter classification. Retain all original
    walls for separate external structure measurement. Never remove attached
    structures, unnamed spaces, or components bearing an indoor room name.
    """
    if not outside or band <= 0 or ring.is_empty:
        return set()
    envelope = Polygon(ring.exterior)
    labels = standalone_labels(source_words)
    inside = {t for t, b, _ in labels
              if _is_room_name(t) and not _is_outdoor(t) and envelope.covers(b)}
    if len(inside) < MIN_ROOM_NAMES:
        return set()
    buffered = [bar.polygon.buffer(CONTACT_PT, join_style=2) for bar in outside]
    merged = unary_union(buffered)
    excluded = set()
    for piece in _parts(merged):
        if piece.distance(envelope) <= DOORWAY_BANDS * band:
            continue
        members = [i for i, geom in enumerate(buffered) if piece.covers(geom)]
        if not members:
            continue
        # Require a genuine closed void containing the entire printed name;
        # a nearby refuse note cannot own an unrelated structural component.
        for hole in piece.interiors:
            void = Polygon(hole)
            local = [(t, b) for t, b, _ in labels if void.intersects(b)]
            names = [(t, b) for t, b in local
                     if re.fullmatch(r"(?:REFUSE|GARBAGE|BIN) (?:ENCLOSURE|AREA|STORE)", t)
                     and void.covers(b)]
            if len(names) != 1:
                continue
            if any(_is_room_name(t) and not _is_outdoor(t) for t, _ in local):
                continue
            # A component with multiple rooms is not a simple refuse enclosure.
            if len(piece.interiors) != 1:
                continue
            excluded.update(id(outside[i]) for i in members)
    return excluded


def outside_ink_is_detached_and_unnamed(
    ring: Polygon, outside: Sequence[Any], band: float, source_words: Sequence[Any], has_wall_identity,
) -> tuple[bool, str]:
    """(accepted, reason). ``band`` is the perimeter's wall thickness; ``has_wall_identity(bar)`` is the caller's source-role test."""
    if not outside or band <= 0 or ring.is_empty:
        return False, "nothing_to_decide"
    envelope = Polygon(ring.exterior)
    labels = standalone_labels(source_words)
    inside = [(t, h) for t, b, h in labels if _is_room_name(t) and not _is_outdoor(t) and envelope.covers(b)]
    if len({t for t, _h in inside}) < MIN_ROOM_NAMES:
        return False, "fewer_than_two_room_names_inside"
    lettering = SAME_LETTERING * min(h for _t, h in inside)
    room_lettering = [(t, b, h) for t, b, h in labels if h >= lettering]
    for text, where, _h in room_lettering:
        if _OTHER_VIEW.search(text):
            return False, "section_or_elevation_title_on_the_sheet"
        if _is_room_name(text) and not _is_outdoor(text) and not envelope.covers(where):
            return False, "room_name_outside_the_perimeter"
    if any(has_wall_identity(bar) for bar in outside):
        return False, "outside_ink_has_wall_identity"

    merged = unary_union([bar.polygon.buffer(CONTACT_PT, join_style=2) for bar in outside])
    doorway = DOORWAY_BANDS * band
    lettered = [(t, b, h) for t, b, h in room_lettering if re.search(r"[A-Z]{2}", t) and not envelope.covers(b)]
    for piece in _parts(merged):
        gap = piece.distance(ring)
        if gap <= band:
            return False, "outside_ink_attached_to_the_perimeter"
        if gap <= doorway and piece.convex_hull.area > NEAR_MAX_HULL_FRACTION * envelope.area:
            return False, "outside_ink_a_doorway_from_the_perimeter"
        if any(piece.convex_hull.distance(b) <= h and _is_room_name(t) for t, b, h in lettered):
            return False, "outside_ink_named"
    joined = merged.buffer(doorway / 2, join_style=2).buffer(-doorway / 2, join_style=2).union(merged)
    if _holds_a_space(merged, band) or _holds_a_space(joined, band):
        return False, "outside_ink_holds_a_space"
    return True, ACCEPTED
