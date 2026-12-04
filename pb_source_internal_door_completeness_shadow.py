"""Original-source internal door symbol inventory, not a physical-opening issuer.

A unique black radial leaf and true cubic quarter-arc on WallInternal
identify a source swing SYMBOL; two genuine hosted wall ends and jambs remain
necessary for a topology barrier. A native "CS" callout records a cavity
slider text witness, not a constructed jamb/threshold/billable door.

Sliding robe/linen openings are a third family. When the caller supplies the
sliding-leaf frame closures its layered ring build already produced (frame box
at each end, two overlapping leaves between), each is inventoried in
``sliding_leaf_marks`` and kept apart from the other two families: a closure
on the same wall band and interval as a native cavity slider is that cavity
slider (not a second door), and one that a swing symbol also claims is a
conflict (neither is chosen). Only the remainder are counted as sliding-leaf
(robe/linen) openings. They stay out of ``marks``, whose consumers know only
swings and cavity sliders.
"""
from __future__ import annotations

import math
import re
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Any

from pb_layered_wall_doorway_room_ring_shadow import _swing_arcs
from pb_source_internal_swing_room_barrier import (
    _INTERNAL_WALL_LAYER,
    detect_source_internal_swing_room_barriers,
)
from pb_source_native_cavity_slider_jamb_shadow import (
    match_source_native_cavity_sliders,
)

# One internal-wall layer predicate for the whole door evidence path: the barrier's (five CAD conventions,
# anchored). The inventory used to keep a looser three-name copy that could list a swing the hosting
# detector could never host, and miss every convention it did not spell.
_WIDTH = re.compile(r"^(?:6\d\d|7\d\d|8\d\d|9\d\d|1[,]?[0-4]\d\d)$")
# The pattern bounds the lower end at 600; this trims the 1401-1499 the pattern would still pass.
_MAX_DOOR_WIDTH_MM = 1400
# A hinge owns a printed width only when exactly one plausible door-width token lies this close.
_HINGE_WIDTH_RADIUS_PT = 15.0
# The ring builder's closure kind for an interruption closed by frame boxes plus two sliding leaves.
SLIDING_LEAF_CLOSURE_KIND = "sliding_leaf_frame_closure"
# A sliding-leaf closure and a native cavity slider are the same opening when they share a wall band
# (orientation, overlapping band) and at least this share of the shorter clear interval.
_SAME_OPENING_INTERVAL_SHARE = 0.5

SLIDING_LEAF_STATUS_TOPOLOGY_ONLY = "SLIDING_LEAF_TOPOLOGY_ONLY"
SLIDING_LEAF_STATUS_CAVITY_SLIDER = "SAME_OPENING_AS_CAVITY_SLIDER"
SLIDING_LEAF_STATUS_AMBIGUOUS_CAVITY = "AMBIGUOUS_CAVITY_SLIDER_MATCH"
SLIDING_LEAF_STATUS_SWING_CONFLICT = "CONFLICT_SWING_SYMBOL_IN_OPENING"
SLIDING_LEAF_STATUS_MALFORMED = "MALFORMED_CLOSURE"


@dataclass(frozen=True)
class SourceSlidingLeafMark:
    """One sliding-leaf frame closure, classified against the cavity-slider and swing families."""

    status: str
    closure_id: str
    horizontal: bool | None
    band_pdf_pts: tuple[float, float] | None
    interval_pdf_pts: tuple[float, float] | None
    native_path_ids: tuple[int, ...] = ()
    cavity_slider_word_indices: tuple[int, ...] = ()
    swing_arc_path_ids: tuple[int, ...] = ()
    physical_opening_authenticated: bool = False
    measurement_authorized: bool = False

    def to_dict(self) -> dict[str, object]:
        return {
            "kind": "native_sliding_leaf_frame",
            "status": self.status,
            "closure_id": self.closure_id,
            "horizontal": self.horizontal,
            "band_pdf_pts": list(self.band_pdf_pts) if self.band_pdf_pts is not None else None,
            "interval_pdf_pts": list(self.interval_pdf_pts) if self.interval_pdf_pts is not None else None,
            "native_path_ids": list(self.native_path_ids),
            "cavity_slider_word_indices": list(self.cavity_slider_word_indices),
            "swing_arc_path_ids": list(self.swing_arc_path_ids),
            "physical_opening_authenticated": False,
            "measurement_authorized": False,
        }


@dataclass(frozen=True)
class SourceInternalDoorMark:
    kind: str
    status: str
    bounds_pdf_pts: tuple[float, float, float, float]
    native_path_ids: tuple[int, ...] = ()
    source_word_index: int | None = None
    label_width_word_index: int | None = None
    label_width_mm: int | None = None
    host_wall_native_path_ids: tuple[int, ...] = ()
    jamb_native_path_ids: tuple[int, ...] = ()
    leaf_native_path_id: int | None = None
    clear_interval_pdf_pts: tuple[float, float] | None = None
    physical_opening_authenticated: bool = False
    measurement_authorized: bool = False

    def to_dict(self) -> dict[str, object]:
        return {
            "kind": self.kind,
            "status": self.status,
            "bounds_pdf_pts": list(self.bounds_pdf_pts),
            "native_path_ids": list(self.native_path_ids),
            "source_word_index": self.source_word_index,
            "label_width_word_index": self.label_width_word_index,
            "label_width_mm": self.label_width_mm,
            "host_wall_native_path_ids": list(self.host_wall_native_path_ids),
            "jamb_native_path_ids": list(self.jamb_native_path_ids),
            "leaf_native_path_id": self.leaf_native_path_id,
            "clear_interval_pdf_pts": (
                list(self.clear_interval_pdf_pts)
                if self.clear_interval_pdf_pts is not None else None
            ),
            "physical_opening_authenticated": False,
            "measurement_authorized": False,
        }


@dataclass(frozen=True)
class SourceInternalDoorCompleteness:
    swing_symbol_count: int
    hosted_swing_count: int
    unhosted_swing_symbol_count: int
    cavity_slider_callout_count: int
    cavity_slider_geometry_authenticated_count: int
    marks: tuple[SourceInternalDoorMark, ...]
    physical_openings_authenticated: bool = False
    measurement_authorized: bool = False
    sliding_leaf_marks: tuple[SourceSlidingLeafMark, ...] = ()
    sliding_leaf_closures_supplied: bool = False

    @property
    def sliding_leaf_opening_count(self) -> int:
        """Sliding-leaf (robe/linen) openings that are neither a cavity slider nor contested by a swing."""
        return sum(m.status == SLIDING_LEAF_STATUS_TOPOLOGY_ONLY for m in self.sliding_leaf_marks)

    def to_dict(self) -> dict[str, object]:
        return {
            "swing_symbol_count": self.swing_symbol_count,
            "hosted_swing_count": self.hosted_swing_count,
            "unhosted_swing_symbol_count": self.unhosted_swing_symbol_count,
            "cavity_slider_callout_count": self.cavity_slider_callout_count,
            "cavity_slider_geometry_authenticated_count": self.cavity_slider_geometry_authenticated_count,
            "marks": [m.to_dict() for m in self.marks],
            # None (not 0) when the caller supplied no sliding-leaf closures: absent evidence is not "no robes".
            "sliding_leaf_opening_count": (
                self.sliding_leaf_opening_count if self.sliding_leaf_closures_supplied else None
            ),
            "sliding_leaf_marks": [m.to_dict() for m in self.sliding_leaf_marks],
            "physical_openings_authenticated": False,
            "measurement_authorized": False,
            "physical_door_count_is_not_established": True,
        }


def _word(row: Sequence[Any] | Mapping[str, Any]) -> tuple[tuple[float, float, float, float], str] | None:
    try:
        if isinstance(row, Mapping):
            label = str(row.get("text") or "").strip()
            box = row.get("bbox_pdf_pts") or row.get("bbox")
        else:
            label = str(row[4]).strip()
            box = row[:4]
        coords = tuple(float(x) for x in box)
        if len(coords) != 4 or not all(math.isfinite(v) for v in coords):
            return None
        if coords[0] > coords[2] or coords[1] > coords[3]:
            return None
        return coords, label.upper()
    except (IndexError, TypeError, ValueError, OverflowError):
        return None


def _owned_hinge_width(
    box: tuple[float, float, float, float],
    source_words: Sequence[Sequence[Any] | Mapping[str, Any]],
) -> tuple[int | None, int | None]:
    """A hinge gets a printed width only when exactly ONE plausible door-width token lies near it.

    Every plausible token (600-1400 mm, the range the cavity-slider detector uses) inside the radius is a
    candidate. Two or more are ambiguous: none is chosen, and no nearest tie-break is applied. No width value is
    privileged. The result is a witness, never a measurement.
    """
    cx, cy = (box[0] + box[2]) / 2., (box[1] + box[3]) / 2.
    options = []
    for index, row in enumerate(source_words):
        parsed = _word(row)
        if parsed is None:
            continue
        bounds, token = parsed
        if _WIDTH.fullmatch(token) is None:
            continue
        width_mm = int(token.replace(",", ""))
        if width_mm > _MAX_DOOR_WIDTH_MM:
            continue
        x, y = (bounds[0] + bounds[2]) / 2., (bounds[1] + bounds[3]) / 2.
        if math.hypot(x - cx, y - cy) < _HINGE_WIDTH_RADIUS_PT:
            options.append((index, width_mm))
    if len(options) != 1:
        return None, None
    return options[0]


def _interval(pair: Any) -> tuple[float, float] | None:
    try:
        lo, hi = (float(v) for v in pair)
    except (TypeError, ValueError, OverflowError):
        return None
    if not (math.isfinite(lo) and math.isfinite(hi)) or hi < lo:
        return None
    return lo, hi


def _overlap(a: tuple[float, float], b: tuple[float, float]) -> float:
    return max(0.0, min(a[1], b[1]) - max(a[0], b[0]))


def classify_sliding_leaf_closures(
    closures: Sequence[Any],
    cavity_sliders: Sequence[Any] = (),
    swing_marks: Sequence[SourceInternalDoorMark] = (),
) -> tuple[SourceSlidingLeafMark, ...]:
    """Classify the ring builder's sliding-leaf closures against cavity sliders and swing symbols.

    Only closures whose ``kind`` is the sliding-leaf frame closure are read; swing and stroke closures are other
    families. Each closure is the SAME opening as a cavity slider that shares its orientation and wall band and at
    least half the shorter clear interval (one match: that cavity slider; several: ambiguous). A swing symbol whose
    bounds meet the closure's opening rectangle is a conflict. Nothing here measures or authenticates an opening.
    """
    out: list[SourceSlidingLeafMark] = []
    for closure in closures:
        if getattr(closure, "kind", None) != SLIDING_LEAF_CLOSURE_KIND:
            continue
        closure_id = str(getattr(closure, "closure_id", ""))
        horizontal = getattr(closure, "horizontal", None)
        band = _interval(getattr(closure, "band", None))
        gap = _interval(getattr(closure, "gap_interval", None))
        try:
            native = tuple(sorted({int(v) for v in getattr(closure, "native_path_indices", ())}))
        except (TypeError, ValueError, OverflowError):
            native = ()
        if type(horizontal) is not bool or band is None or gap is None or gap[1] - gap[0] <= 0.0:
            out.append(SourceSlidingLeafMark(
                SLIDING_LEAF_STATUS_MALFORMED, closure_id,
                horizontal if type(horizontal) is bool else None, band, gap, native,
            ))
            continue
        thickness = max(band[1] - band[0], 0.0)
        cavity_words: list[int] = []
        for slider in cavity_sliders:
            if getattr(slider, "horizontal", None) is not horizontal:
                continue
            s_band = _interval(getattr(slider, "band_pdf_pts", None))
            s_gap = _interval(getattr(slider, "clear_interval_pdf_pts", None))
            if s_band is None or s_gap is None:
                continue
            if s_band[1] < band[0] - thickness or s_band[0] > band[1] + thickness:
                continue
            shorter = min(gap[1] - gap[0], s_gap[1] - s_gap[0])
            if shorter > 0.0 and _overlap(gap, s_gap) >= _SAME_OPENING_INTERVAL_SHARE * shorter:
                cavity_words.append(int(getattr(slider, "cs_word_index", -1)))
        if horizontal:
            rect = (gap[0], band[0] - thickness, gap[1], band[1] + thickness)
        else:
            rect = (band[0] - thickness, gap[0], band[1] + thickness, gap[1])
        swing_ids: list[int] = []
        for mark in swing_marks:
            if mark.kind != "native_swing_arc_leaf" or not mark.native_path_ids:
                continue
            x0, y0, x1, y1 = mark.bounds_pdf_pts
            if x0 < rect[2] and rect[0] < x1 and y0 < rect[3] and rect[1] < y1:
                swing_ids.append(mark.native_path_ids[0])
        if swing_ids:
            status = SLIDING_LEAF_STATUS_SWING_CONFLICT
        elif len(cavity_words) == 1:
            status = SLIDING_LEAF_STATUS_CAVITY_SLIDER
        elif cavity_words:
            status = SLIDING_LEAF_STATUS_AMBIGUOUS_CAVITY
        else:
            status = SLIDING_LEAF_STATUS_TOPOLOGY_ONLY
        out.append(SourceSlidingLeafMark(
            status, closure_id, horizontal, band, gap, native,
            cavity_slider_word_indices=tuple(sorted(cavity_words)),
            swing_arc_path_ids=tuple(sorted(set(swing_ids))),
        ))
    out.sort(key=lambda m: (
        m.interval_pdf_pts or (math.inf, math.inf), m.band_pdf_pts or (math.inf, math.inf),
        m.horizontal is not True, m.closure_id,
    ))
    return tuple(out)


def inspect_source_internal_door_completeness(
    drawings: Sequence[Mapping[str, Any] | object],
    source_words: Sequence[Sequence[Any] | Mapping[str, Any]] = (),
    *,
    page_index: int = -1,
    sliding_leaf_closures: Sequence[Any] | None = None,
) -> SourceInternalDoorCompleteness:
    """Report source-only symbols missed by the strict existing host matcher.

    A width annotation/CS text cannot authorize a physical opening, room
    closure, area or a customer door. Only exact original arc+radial leaf
    count as a native swing symbol; printed CS words remain unhosted.
    """
    hosted = detect_source_internal_swing_room_barriers(
        drawings, source_words, page_index=page_index,
    )
    native_cavity_sliders = tuple(match_source_native_cavity_sliders(
        drawings, source_words, page_index=page_index,
    )) if page_index >= 0 else ()
    return _inspect_with_detections(
        drawings, source_words, hosted, native_cavity_sliders,
        sliding_leaf_closures=sliding_leaf_closures,
    )


def _inspect_with_detections(
    drawings: Sequence[Mapping[str, Any] | object],
    source_words: Sequence[Sequence[Any] | Mapping[str, Any]],
    hosted: Sequence[Any],
    native_cavity_sliders: Sequence[Any],
    *,
    sliding_leaf_closures: Sequence[Any] | None = None,
) -> SourceInternalDoorCompleteness:
    """The inventory over detector results this module's callers computed from THESE drawings and words.

    Private on purpose: the aperture review needs the same swing barriers and cavity sliders, and used to
    extract them a second time. Callers outside this package use the public entry, which detects them itself.
    """
    arcs, _rejected = _swing_arcs(drawings, unlabelled_source_ink=True)
    marks: list[SourceInternalDoorMark] = []
    for arc in arcs:
        arc_id, leaf_id = arc["arc"], arc["leaf"]
        row = drawings[arc_id]
        if not isinstance(row, Mapping) or not _INTERNAL_WALL_LAYER.search(str(row.get("layer") or "")):
            continue
        rect = row.get("rect")
        if rect is None:
            continue
        try:
            bounds = tuple(float(v) for v in rect)
            if len(bounds) != 4 or not all(math.isfinite(x) for x in bounds):
                continue
        except (TypeError, ValueError, OverflowError):
            continue
        matches = [r for r in hosted if r.swing_arc_path_id == arc_id]
        matches = matches if len(matches) == 1 else []
        native = ((arc_id, leaf_id, matches[0].first_host_path_id,
                   matches[0].second_host_path_id, *matches[0].jamb_cap_path_ids)
                  if matches else (arc_id, leaf_id))
        width_index, width_mm = _owned_hinge_width(bounds, source_words)
        marks.append(SourceInternalDoorMark(
            "native_swing_arc_leaf",
            "HOSTED_TOPOLOGY_ONLY" if matches else "NEEDS_HOST",
            bounds,
            native_path_ids=tuple(native),
            label_width_word_index=width_index,
            label_width_mm=width_mm,
            host_wall_native_path_ids=(
                (matches[0].first_host_path_id, matches[0].second_host_path_id)
                if matches else ()
            ),
            jamb_native_path_ids=matches[0].jamb_cap_path_ids if matches else (),
        ))

    # A partial 25-65 degree original swing plus diagonal leaf may not
    # appear in the quarter-circle parser. It nevertheless has independent
    # source-positive wall-end and jamb ownership in the strict detector.
    standard_arcs = {
        m.native_path_ids[0] for m in marks
        if m.kind == "native_swing_arc_leaf" and m.native_path_ids
    }
    for r in hosted:
        if r.swing_arc_path_id in standard_arcs:
            continue
        row = drawings[r.swing_arc_path_id]
        rect = row.get("rect") if isinstance(row, Mapping) else None
        if rect is None:
            continue
        bounds = tuple(float(v) for v in rect)
        width_index, width_mm = _owned_hinge_width(bounds, source_words)
        marks.append(SourceInternalDoorMark(
            "native_swing_arc_leaf", "HOSTED_TOPOLOGY_ONLY",
            bounds,
            native_path_ids=(r.swing_arc_path_id, r.first_host_path_id,
                             r.second_host_path_id, *r.jamb_cap_path_ids),
            label_width_word_index=width_index,
            label_width_mm=width_mm,
            host_wall_native_path_ids=(r.first_host_path_id, r.second_host_path_id),
            jamb_native_path_ids=r.jamb_cap_path_ids,
        ))
    sliders_from_native = {rec.cs_word_index: rec for rec in native_cavity_sliders}
    parsed = [_word(w) for w in source_words]
    widths: list[tuple[int, int, tuple[float, float, float, float]]] = []
    for i, value in enumerate(parsed):
        if value is None:
            continue
        bounds, token = value
        if _WIDTH.fullmatch(token):
            mm = int(token.replace(",", ""))
            if mm <= _MAX_DOOR_WIDTH_MM:
                widths.append((i, mm, bounds))
    for index, value in enumerate(parsed):
        if value is None or value[1] != "CS":
            continue
        bounds, _ = value
        cx, cy = (bounds[0] + bounds[2]) / 2, (bounds[1] + bounds[3]) / 2
        near = []
        for w_index, width_mm, wbox in widths:
            wx, wy = (wbox[0] + wbox[2]) / 2, (wbox[1] + wbox[3]) / 2
            dist = math.hypot(cx - wx, cy - wy)
            if dist <= 17.0:
                near.append((dist, w_index, width_mm))
        near.sort()
        width_witness = (
            near[0] if near and (len(near) == 1 or near[1][0] - near[0][0] > 1.0)
            else None
        )
        native = sliders_from_native.get(index)
        marks.append(SourceInternalDoorMark(
            "native_cavity_slider_callout",
            "HOSTED_TOPOLOGY_ONLY" if native else "NEEDS_JAMB_WITNESS",
            bounds,
            native_path_ids=tuple(sorted({
                *native.host_path_ids, *native.jamb_path_ids, native.leaf_path_id,
            })) if native else (),
            source_word_index=index,
            label_width_word_index=width_witness[1] if width_witness else None,
            label_width_mm=width_witness[2] if width_witness else None,
            host_wall_native_path_ids=native.host_path_ids if native else (),
            jamb_native_path_ids=native.jamb_path_ids if native else (),
            leaf_native_path_id=native.leaf_path_id if native else None,
            clear_interval_pdf_pts=native.clear_interval_pdf_pts if native else None,
        ))

    marks.sort(key=lambda m: (m.bounds_pdf_pts[1], m.bounds_pdf_pts[0], m.kind, m.native_path_ids))
    swings = [m for m in marks if m.kind == "native_swing_arc_leaf"]
    sliders = [m for m in marks if m.kind == "native_cavity_slider_callout"]
    sliding_leaf_marks = (
        classify_sliding_leaf_closures(sliding_leaf_closures, native_cavity_sliders, swings)
        if sliding_leaf_closures is not None else ()
    )
    return SourceInternalDoorCompleteness(
        swing_symbol_count=len(swings),
        hosted_swing_count=sum(m.status == "HOSTED_TOPOLOGY_ONLY" for m in swings),
        unhosted_swing_symbol_count=sum(m.status == "NEEDS_HOST" for m in swings),
        cavity_slider_callout_count=len(sliders),
        cavity_slider_geometry_authenticated_count=sum(
            m.status == "HOSTED_TOPOLOGY_ONLY" for m in sliders
        ),
        marks=tuple(marks),
        sliding_leaf_marks=sliding_leaf_marks,
        sliding_leaf_closures_supplied=sliding_leaf_closures is not None,
    )
