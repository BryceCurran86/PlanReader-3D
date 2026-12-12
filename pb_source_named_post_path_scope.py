"""Source-owned POST/COLUMN/PIER callouts for wall-mask exclusion.

Geometry alone is never a post witness.  A compact filled path is typed
only when one thin source annotation leader has a typed post word at one end
and exactly one compact wall-layer path at the other. Native indices and ink
are retained; role-aware consumers may exclude the typed row without changing
the candidate topology presented to other consumers.
"""
from __future__ import annotations

import math
import re
from collections.abc import Mapping, Sequence
from typing import Any

_POST_WORDS = frozenset({"POST", "COLUMN", "PIER"})
_LEADER_LAYERS = frozenset({"annotation", "annotations", "anno"})


def _xy(point: Any) -> tuple[float, float]:
    if hasattr(point, "x"):
        return float(point.x), float(point.y)
    return float(point[0]), float(point[1])


def _rect(row: Mapping[str, Any]) -> tuple[float, float, float, float] | None:
    value = row.get("rect")
    try:
        box = tuple(float(value[i]) for i in range(4))
    except (TypeError, ValueError, IndexError):
        return None
    if not all(map(math.isfinite, box)) or box[2] <= box[0] or box[3] <= box[1]:
        return None
    return box


def _distance_to_box(point: tuple[float, float], box) -> float:
    x, y = point
    return math.hypot(max(box[0] - x, 0.0, x - box[2]),
                      max(box[1] - y, 0.0, y - box[3]))


def _word_records(words) -> tuple[tuple[str, tuple[float, float, float, float]], ...]:
    out = []
    for word in words:
        try:
            if isinstance(word, Mapping):
                text = str(word.get("text") or "")
                box = tuple(float(v) for v in word["bbox_pdf_pts"])
            else:
                text = str(word[4])
                box = tuple(float(v) for v in word[:4])
            if len(box) == 4 and all(map(math.isfinite, box)):
                out.append((re.sub(r"[^A-Z]", "", text.upper()), box))
        except (KeyError, IndexError, TypeError, ValueError):
            continue
    return tuple(out)


def _typed_label_near(point, records, radius: float) -> bool:
    return any(text in _POST_WORDS and _distance_to_box(point, box) <= radius
               for text, box in records)


def _leader(row: Mapping[str, Any]) -> tuple[tuple[float, float], tuple[float, float]] | None:
    tokens = set(re.findall(r"[a-z]+", str(row.get("layer") or "").lower()))
    width = row.get("width")
    items = row.get("items") or ()
    if (tokens and not tokens & _LEADER_LAYERS) or row.get("type") != "s" or row.get("fill") is not None:
        return None
    if type(width) not in (int, float) or not math.isfinite(float(width)) or not 0 < float(width) <= 0.85:
        return None
    if len(items) != 1 or not items[0] or items[0][0] != "l" or len(items[0]) < 3:
        return None
    try:
        a, b = _xy(items[0][1]), _xy(items[0][2])
    except (TypeError, ValueError, IndexError):
        return None
    dx, dy = abs(a[0] - b[0]), abs(a[1] - b[1])
    length = math.hypot(dx, dy)
    return (a, b) if 15.0 <= length <= 250.0 and min(dx, dy) <= 0.03 else None


def _compact_wall_path(row: Mapping[str, Any]) -> tuple[float, float, float, float] | None:
    box = _rect(row)
    if box is None or row.get("fill") is None:
        return None
    compact = "".join(c for c in str(row.get("layer") or "").lower() if c.isalnum())
    if "wall" not in compact:
        return None
    width, height = box[2] - box[0], box[3] - box[1]
    span, girth = max(width, height), min(width, height)
    if 0.5 <= girth and span <= 8.0 and span / girth <= 1.8:
        return box
    return None


def source_named_post_path_ids(
    drawings: Sequence[Mapping[str, Any] | object],
    words: Sequence[Mapping[str, Any] | Sequence[Any]],
    *,
    label_radius_pt: float = 32.0,
    pointer_radius_pt: float = 12.0,
) -> frozenset[int]:
    """Exact native path IDs proved by one typed source callout, else none."""
    records = _word_records(words)
    compact = tuple((i, box) for i, row in enumerate(drawings)
                    if isinstance(row, Mapping) and (box := _compact_wall_path(row)) is not None)
    proved = set()
    for row in drawings:
        if not isinstance(row, Mapping) or (line := _leader(row)) is None:
            continue
        for label_end, pointer_end in (line, line[::-1]):
            if not _typed_label_near(label_end, records, label_radius_pt):
                continue
            targets = [i for i, box in compact if _distance_to_box(pointer_end, box) <= pointer_radius_pt]
            if len(targets) == 1:
                proved.add(targets[0])
    return frozenset(proved)


def mark_source_named_post_paths(original, candidates, words):
    """Attach a typed role without removing or changing any native path ink."""
    if len(original) != len(candidates):
        raise ValueError("source path identity mismatch")
    ids = source_named_post_path_ids(original, words)
    out = list(candidates)
    count = 0
    for i in sorted(ids):
        if out[i].get("items") and out[i].get("source_typed_role") != "post":
            out[i] = {**out[i], "source_typed_role": "post"}
            count += 1
    return tuple(out), count


__all__ = ["mark_source_named_post_paths", "source_named_post_path_ids"]
