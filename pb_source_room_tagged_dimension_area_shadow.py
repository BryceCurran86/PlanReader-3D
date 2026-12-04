"""Room areas from figured dimensions that name the room they measure (shadow, evidence only).

Some plan sets print each room's finished dimensions as a figured dimension followed by the room it
spans: ``4,200 MEDIA``, ``3,000 B2``, ``4,200 B2 & B3``. This module reads that convention from native
text only:

* a tagged dimension line starts with one figured millimetre value and continues with room tags;
  ``&`` separates tags that share the dimension;
* a tag names a room label printed on the same page, either exactly or as the label's initial letter(s)
  and the same number (``B2`` for ``BED 2``); the match must be unique;
* a room needs exactly one horizontal and one vertical value. When an axis carries several different
  values, only a dimension whose bound extent ends on dark-painted wall faces across the room's other
  axis can decide; anything else abstains;
* the floor finish is the material word printed in the room label's own text block.

There are no room names, coordinates, pages or expected values. The result is evidence for a
generic producer, never a customer quantity on its own.
"""
from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal
import math
import re
from typing import Any, Iterable, Mapping, Optional, Sequence

from pb_figured_dimension_authority import DimensionParseError, parse_figured_dimension_mm

STATUS_RESOLVED = "RESOLVED"
STATUS_ABSTAINED = "ABSTAINED"

_FLOOR_FINISH_WORDS = {
    "VINYL": "VINYL",
    "TILE": "TILES",
    "TILES": "TILES",
    "TILED": "TILES",
    "CARPET": "CARPET",
    "CARPETED": "CARPET",
    "TIMBER": "TIMBER",
    "LAMINATE": "LAMINATE",
    "EPOXY": "EPOXY",
    "CONCRETE": "CONCRETE",
    "POLISHED": "CONCRETE",
}
_TAG_TOKEN = re.compile(r"[A-Z][A-Z0-9]*|[0-9]+")
_TAG_SPLIT = re.compile(r"\s*&\s*")
_FACE_TOL_PT = 1.5
_FACE_MIN_SHARE = 0.25


@dataclass(frozen=True)
class _Line:
    text: str
    bbox: tuple[float, float, float, float]
    block: int
    vertical: bool


@dataclass(frozen=True)
class TaggedDimension:
    value_mm: float
    axis: str  # "h" or "v"
    tags: tuple[str, ...]
    text_bbox: tuple[float, float, float, float]
    extent_pdf_pts: Optional[tuple[float, float]] = None  # along the axis, when the binder bound it
    dimension_id: str = ""


@dataclass(frozen=True)
class RoomTaggedArea:
    room_label: str
    label_bbox: tuple[float, float, float, float]
    status: str
    reason: str
    width_mm: Optional[float] = None
    depth_mm: Optional[float] = None
    area_m2: Optional[Decimal] = None
    floor_finish: Optional[str] = None
    dimension_ids: tuple[str, ...] = ()


def _lines(words: Iterable[Sequence[Any]]) -> list[_Line]:
    groups: dict[tuple[int, int], list[Sequence[Any]]] = {}
    for word in words:
        groups.setdefault((int(word[5]), int(word[6])), []).append(word)
    out = []
    for (block, _line), ws in groups.items():
        x0 = min(float(w[0]) for w in ws)
        y0 = min(float(w[1]) for w in ws)
        x1 = max(float(w[2]) for w in ws)
        y1 = max(float(w[3]) for w in ws)
        # Orientation from the longest word: a single glyph ("2") is taller than wide in any direction.
        first = max(ws, key=lambda w: (len(str(w[4])), float(w[0]), float(w[1])))
        vertical = (float(first[3]) - float(first[1])) > (float(first[2]) - float(first[0]))
        ordered = sorted(ws, key=lambda w: int(w[7]) if len(w) > 7 else 0)
        out.append(_Line(" ".join(str(w[4]) for w in ordered), (x0, y0, x1, y1), block, vertical))
    return out


def _parse_tagged(line: _Line) -> Optional[tuple[float, tuple[str, ...]]]:
    head, _, rest = line.text.partition(" ")
    rest = rest.strip()
    if not rest:
        return None
    try:
        value = parse_figured_dimension_mm(head)
    except DimensionParseError:
        return None
    if not head.replace(",", "").isdigit():
        return None
    tags = []
    for part in _TAG_SPLIT.split(rest):
        tokens = part.replace("/", " / ").split()
        if not tokens or not all(t == "/" or _TAG_TOKEN.fullmatch(t) for t in tokens):
            return None
        if not any(any(c.isalpha() for c in t) for t in tokens):
            return None
        tags.append(" ".join(tokens))
    return value, tuple(tags)


def _label_key(text: str) -> tuple[str, ...]:
    return tuple(text.replace("/", " / ").split())


def _tag_matches_label(tag: str, label: str) -> bool:
    t, lab = _label_key(tag), _label_key(label)
    if t == lab:
        return True
    # Abbreviation: letters then a number (B2, BR3) against WORD NUMBER whose word starts with the letters.
    m = re.fullmatch(r"([A-Z]+)([0-9]+)", tag)
    if m and len(lab) == 2 and lab[1].isdigit() and lab[1] == m.group(2):
        return _is_abbreviation(m.group(1), lab[0])
    return False


def _is_abbreviation(letters: str, word: str) -> bool:
    """``B``/``BR``/``BED`` abbreviate ``BEDROOM``: same first letter, remaining letters in order."""
    if not letters or not word or letters[0] != word[0]:
        return False
    position = 1
    for char in letters[1:]:
        position = word.find(char, position)
        if position < 0:
            return False
        position += 1
    return True


def _room_labels(lines: Sequence[_Line], tagged_text: set[int]) -> list[tuple[_Line, Optional[str]]]:
    """Horizontal upper-case label lines (not dimension lines), each with its block's finish word."""
    by_block: dict[int, list[_Line]] = {}
    for line in lines:
        by_block.setdefault(line.block, []).append(line)
    out = []
    for i, line in enumerate(lines):
        if i in tagged_text or line.vertical:
            continue
        tokens = _label_key(line.text)
        if not tokens or not all(t == "/" or _TAG_TOKEN.fullmatch(t) for t in tokens):
            continue
        if not tokens[0].isalpha() or tokens[0] in _FLOOR_FINISH_WORDS:
            continue
        # The finish is printed in the label's block or as the line directly beneath the label.
        height = line.bbox[3] - line.bbox[1]
        centre = (line.bbox[0] + line.bbox[2]) / 2
        beneath = [
            other for other in lines
            if other is not line and not other.vertical
            and (other.block == line.block
                 or (line.bbox[3] - 1.0 <= other.bbox[1] <= line.bbox[3] + height
                     and other.bbox[0] <= centre <= other.bbox[2]))
        ]
        finishes = {
            _FLOOR_FINISH_WORDS[w]
            for other in beneath
            for w in other.text.split() if w in _FLOOR_FINISH_WORDS
        }
        out.append((line, next(iter(finishes)) if len(finishes) == 1 else None))
    return out


def _dark_wall_rects(drawings: Sequence[Mapping[str, Any]]) -> list[tuple[float, float, float, float]]:
    rects = []
    for row in drawings:
        fill = row.get("fill") if isinstance(row, Mapping) else None
        rect = row.get("rect") if isinstance(row, Mapping) else None
        if not fill or rect is None or len(fill) < 3 or max(fill[:3]) >= 0.3:
            continue
        x0, y0, x1, y1 = (float(v) for v in (rect[0], rect[1], rect[2], rect[3])) if not hasattr(rect, "x0") else (
            float(rect.x0), float(rect.y0), float(rect.x1), float(rect.y1))
        if all(math.isfinite(v) for v in (x0, y0, x1, y1)) and x1 > x0 and y1 > y0:
            rects.append((x0, y0, x1, y1))
    return rects


def _ends_on_wall_faces(
    extent: tuple[float, float], axis: str, across: tuple[float, float],
    walls: Sequence[tuple[float, float, float, float]],
) -> bool:
    """Both ends of the extent coincide with a wall face that crosses the room's other span."""
    lo_a, hi_a = sorted(across)

    def face_at(value: float) -> bool:
        covered = []
        for x0, y0, x1, y1 in walls:
            if axis == "v":  # vertical extent: faces of walls running horizontally across the room
                runs, lo, hi, faces = (x1 - x0) > (y1 - y0), x0, x1, (y0, y1)
            else:
                runs, lo, hi, faces = (y1 - y0) > (x1 - x0), y0, y1, (x0, x1)
            if runs and min(abs(f - value) for f in faces) <= _FACE_TOL_PT:
                a, b = max(lo, lo_a), min(hi, hi_a)
                if b > a:
                    covered.append((a, b))
        # Union of the face pieces must cover a real share of the room's span (openings break walls).
        total, end = 0.0, -math.inf
        for a, b in sorted(covered):
            if b > end:
                total += b - max(a, end)
                end = b
        return total >= _FACE_MIN_SHARE * (hi_a - lo_a)

    return all(face_at(v) for v in extent)


def collect_tagged_dimensions(
    words: Iterable[Sequence[Any]],
    dimension_observations: Iterable[Any] = (),
) -> tuple[list[TaggedDimension], list[_Line], set[int]]:
    lines = _lines(words)
    bound = []
    for obs in dimension_observations:
        ends = getattr(obs, "endpoints", None)
        bbox = getattr(obs, "bbox", None)
        if ends and bbox and getattr(obs, "orientation", "") in ("horizontal", "vertical"):
            bound.append(obs)
    tagged, tagged_idx = [], set()
    for i, line in enumerate(lines):
        parsed = _parse_tagged(line)
        if parsed is None:
            continue
        value, tags = parsed
        axis = "v" if line.vertical else "h"
        extent, dim_id = None, ""
        matches = [
            o for o in bound
            if abs(float(getattr(o, "value", 0) or 0) - value) < 0.5
            and ("vertical" if line.vertical else "horizontal") == o.orientation
            and line.bbox[0] - 1 <= o.bbox[0] <= line.bbox[2] + 1 and line.bbox[1] - 1 <= o.bbox[1] <= line.bbox[3] + 1
        ]
        if len(matches) == 1:
            (a, b) = matches[0].endpoints
            k = 1 if axis == "v" else 0
            extent = tuple(sorted((float(a[k]), float(b[k]))))
            dim_id = str(getattr(matches[0], "dimension_id", ""))
        tagged.append(TaggedDimension(value, axis, tags, line.bbox, extent, dim_id))
        tagged_idx.add(i)
    return tagged, lines, tagged_idx


def resolve_room_tagged_areas(
    words: Iterable[Sequence[Any]],
    drawings: Sequence[Mapping[str, Any]] = (),
    dimension_observations: Iterable[Any] = (),
) -> tuple[RoomTaggedArea, ...]:
    tagged, lines, tagged_idx = collect_tagged_dimensions(words, dimension_observations)
    labels = _room_labels(lines, tagged_idx)
    walls = _dark_wall_rects(drawings)
    results = []
    decided: dict[tuple[str, tuple[TaggedDimension, ...]], TaggedDimension] = {}
    deferred = []
    for label, finish in labels:
        mine = [d for d in tagged if any(_tag_matches_label(t, label.text) for t in d.tags)]
        if not mine:
            continue
        if finish is None:
            # Joinery and fixtures ("1,800 VANITY") carry tagged dimensions too; a floor-finish room
            # states its finish under its label.
            results.append(RoomTaggedArea(label.text, label.bbox, STATUS_ABSTAINED, "no_floor_finish_under_label"))
            continue
        # The tag must not also name another label on the page.
        rivals = {
            other.text for other, _f in labels
            if other.text != label.text and any(_tag_matches_label(t, other.text) for d in mine for t in d.tags
                                               if _tag_matches_label(t, label.text))
        }
        same_text = [other for other, _f in labels if other.text == label.text]
        if rivals or len(same_text) != 1:
            results.append(RoomTaggedArea(label.text, label.bbox, STATUS_ABSTAINED, "room_tag_not_unique"))
            continue
        chosen: dict[str, TaggedDimension] = {}
        reason = ""
        for axis in ("h", "v"):
            cands = [d for d in mine if d.axis == axis]
            values = {round(d.value_mm, 3) for d in cands}
            if not cands:
                reason = f"no_{axis}_tagged_dimension"
                break
            if len(values) == 1:
                chosen[axis] = cands[0]
                continue
            other = [d for d in mine if d.axis != axis and d.extent_pdf_pts]
            other_extents = {d.extent_pdf_pts for d in other}
            if len(other_extents) != 1:
                reason = f"competing_{axis}_dimensions_without_room_extent"
                deferred.append((label, finish, axis, tuple(cands), dict(chosen), mine))
                break
            across = next(iter(other_extents))
            passing = [d for d in cands if d.extent_pdf_pts and _ends_on_wall_faces(d.extent_pdf_pts, axis, across, walls)]
            if len({round(d.value_mm, 3) for d in passing}) != 1:
                reason = f"competing_{axis}_dimensions_not_resolved_by_wall_faces"
                break
            chosen[axis] = passing[0]
            decided[(axis, tuple(sorted(cands, key=lambda d: d.text_bbox)))] = passing[0]
        if reason:
            results.append(RoomTaggedArea(label.text, label.bbox, STATUS_ABSTAINED, reason, floor_finish=finish))
            continue
        w, d = chosen["h"].value_mm, chosen["v"].value_mm
        area = (Decimal(str(w)) * Decimal(str(d)) / Decimal(1_000_000)).normalize()
        results.append(RoomTaggedArea(
            label.text, label.bbox, STATUS_RESOLVED, "room_tagged_figured_dimensions",
            w, d, area, finish,
            tuple(x for x in (chosen["h"].dimension_id, chosen["v"].dimension_id) if x),
        ))
    # A dimension that names several rooms ("4,200 B2 & B3") states one extent for all of them. Once its
    # competing chain was decided against one named room's wall faces, the same dimension holds for the
    # other rooms it names, when they carry exactly the same competing set and no other ambiguity.
    for label, finish, axis, cands, partial, mine in deferred:
        key = (axis, tuple(sorted(cands, key=lambda d: d.text_bbox)))
        pick = decided.get(key)
        if pick is None:
            continue
        chosen = dict(partial)
        chosen[axis] = pick
        remaining = [a for a in ("h", "v") if a not in chosen]
        ok = True
        for other_axis in remaining:
            values = {round(d.value_mm, 3) for d in mine if d.axis == other_axis}
            if len(values) != 1:
                ok = False
                break
            chosen[other_axis] = next(d for d in mine if d.axis == other_axis)
        if not ok:
            continue
        w, d = chosen["h"].value_mm, chosen["v"].value_mm
        area = (Decimal(str(w)) * Decimal(str(d)) / Decimal(1_000_000)).normalize()
        results = [r for r in results if not (r.room_label == label.text and r.label_bbox == label.bbox)]
        results.append(RoomTaggedArea(
            label.text, label.bbox, STATUS_RESOLVED, "room_tagged_figured_dimensions_shared_chain",
            w, d, area, finish,
            tuple(x for x in (chosen["h"].dimension_id, chosen["v"].dimension_id) if x),
        ))
    return tuple(sorted(results, key=lambda r: (r.label_bbox[1], r.label_bbox[0], r.room_label)))
