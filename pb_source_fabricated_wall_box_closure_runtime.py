"""Production-reachable #4443 fabricated-box collapse + typed room closure.

Owner defect: two unsupported rectangular excursions on a straight exterior
wall must collapse to one continuous source-backed face; genuine alcoves with
paired wall ink stay; typed doorway/slider gaps close rooms for topology only.

Wires existing shadow collapse + structural room-region helpers into the
original footprint/extractor path. Never FIRM, never customer area.
"""
from __future__ import annotations

import math
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Any

from pb_source_unsupported_rectangular_detour_shadow import (
    collapse_unsupported_rectangular_detours,
    wall_ink_segments_from_drawings,
)
from pb_source_door_swing_closure import DoorSwingClosure, door_swing_closures
from pb_structural_room_region_shadow import RegionLabelInput, derive_structural_room_regions
from pb_structural_wall_ink_shadow import (
    OpeningGapCandidate,
    StructuralInkDecision,
    StructuralWallInkReport,
    WALL_NETWORK_INK_CANDIDATE,
)


@dataclass(frozen=True)
class FabricatedBoxClosureReceipt:
    status: str
    reason: str
    collapsed_detour_count: int = 0
    polygon_pdf_pts: tuple[tuple[float, float], ...] = ()
    room_region_count: int = 0
    doorway_closure_count: int = 0
    suppressed_false_gap_count: int = 0
    unclosed_gap_diagnostics: tuple[dict[str, object], ...] = ()
    open_plan_merged: bool = False
    open_plan_region_ids: tuple[str, ...] = ()
    door_swing_closure_count: int = 0
    topology_only: bool = True
    measurement_authorized: bool = False
    commercial_publishable: bool = False

    def to_dict(self) -> dict[str, object]:
        return {
            "status": self.status,
            "reason": self.reason,
            "collapsed_detour_count": self.collapsed_detour_count,
            "polygon_pdf_pts": [list(p) for p in self.polygon_pdf_pts],
            "room_region_count": self.room_region_count,
            "doorway_closure_count": self.doorway_closure_count,
            "suppressed_false_gap_count": self.suppressed_false_gap_count,
            "unclosed_gap_diagnostics": [dict(d) for d in self.unclosed_gap_diagnostics],
            "open_plan_merged": self.open_plan_merged,
            "open_plan_region_ids": list(self.open_plan_region_ids),
            "door_swing_closure_count": self.door_swing_closure_count,
            "open_plan_basis": "one_enclosed_region_holds_multiple_positioned_room_labels",
            "topology_only": True,
            "doorway_closure_is_not_physical_wall": True,
            "measurement_authorized": False,
            "commercial_publishable": False,
            "official_frozen120_score_change": 0,
            "owner_issue": 4443,
        }


def _ink_report_for_segments(
    segments: Sequence[Mapping[str, Any]],
    gaps: Sequence[OpeningGapCandidate],
) -> StructuralWallInkReport:
    decisions = tuple(
        StructuralInkDecision(
            str(seg["id"]),
            WALL_NETWORK_INK_CANDIDATE,
            ("source_positive_wall_network",),
            None,
            1,
        )
        for seg in segments
    )
    return StructuralWallInkReport(
        decisions=decisions,
        class_table=(),
        network_count=1,
        darkest_ink_color=(0.0, 0.0, 0.0),
        reason_codes=(),
        opening_gaps=tuple(gaps),
    )


def diagnose_unclosed_gaps(
    gaps: Sequence[OpeningGapCandidate],
    *,
    closed_chord_ids: Sequence[str],
    suppressed_chord_ids: Sequence[str],
) -> tuple[dict[str, object], ...]:
    """Emit explicit missing-host/gap diagnostics for overlay review."""
    closed = set(closed_chord_ids)
    suppressed = set(suppressed_chord_ids)
    out: list[dict[str, object]] = []
    for gap in gaps:
        from pb_structural_room_region_shadow import chord_id

        cid = chord_id(gap)
        if cid in closed or cid in suppressed:
            continue
        out.append(
            {
                "gap_type": "typed_opening_unclosed",
                "chord_id": cid,
                "a_pdf_pts": list(gap.end_a),
                "b_pdf_pts": list(gap.end_b),
                "width_pt": gap.gap_length_pt,
                "host_a": gap.source_primitive_id_a,
                "host_b": gap.source_primitive_id_b,
                "missing": "room_enclosure_not_formed",
            }
        )
    return tuple(out)


def _path_item_edges(item: Any) -> tuple[tuple[float, float, float, float], ...]:
    """Straight edges of one native path item: a line, or the four sides of a rectangle / quad. Others: none."""
    try:
        kind = item[0]
        if kind == "l" and len(item) >= 3:
            points = [(float(item[1].x), float(item[1].y)), (float(item[2].x), float(item[2].y))]
            closed = False
        elif kind == "re" and len(item) >= 2:
            r = item[1]
            x0, y0, x1, y1 = float(r.x0), float(r.y0), float(r.x1), float(r.y1)
            points = [(x0, y0), (x1, y0), (x1, y1), (x0, y1)]
            closed = True
        elif kind == "qu" and len(item) >= 2:
            q = item[1]
            points = [(float(p.x), float(p.y)) for p in (q.ul, q.ur, q.lr, q.ll)]
            closed = True
        else:
            return ()
    except (AttributeError, TypeError, ValueError, IndexError, OverflowError):
        return ()
    if not all(math.isfinite(v) for point in points for v in point):
        return ()
    pairs = list(zip(points, points[1:] + points[:1])) if closed else [(points[0], points[1])]
    return tuple((a[0], a[1], b[0], b[1]) for a, b in pairs if a != b)


def _source_word_row(word: Any) -> tuple[tuple[float, float, float, float], str, tuple[int, int] | None, int] | None:
    """(bbox, text, native (block, line) or None, word ordinal) for a PyMuPDF word tuple or a mapping row."""
    try:
        if isinstance(word, Mapping):
            text = str(word.get("text") or "")
            box = word.get("bbox_pdf_pts") or word.get("bbox")
            block, line, ordinal = word.get("block_no"), word.get("line_no"), word.get("word_no", 0)
        else:
            text = str(word[4])
            box = word[:4]
            block, line, ordinal = (word[5], word[6], word[7]) if len(word) >= 8 else (None, None, 0)
        bbox = tuple(float(v) for v in box)
    except (TypeError, IndexError, ValueError, OverflowError, AttributeError):
        return None
    if len(bbox) != 4 or not all(math.isfinite(v) for v in bbox) or bbox[0] > bbox[2] or bbox[1] > bbox[3]:
        return None
    try:
        key = (int(block), int(line)) if block is not None and line is not None else None
        order = int(ordinal or 0)
    except (TypeError, ValueError, OverflowError):
        key, order = None, 0
    return bbox, text, key, order  # type: ignore[return-value]


def positioned_room_label_inputs(source_words: Sequence[Any]) -> tuple[RegionLabelInput, ...]:
    """Positioned room-name CANDIDATES from native source words, never authority.

    A label is a whole native text line (PyMuPDF block/line) that the shared room-label vocabulary
    (``pb_source_room_label_authority._normalized_room_line``) reads as a room name; a word without line identity is
    tried on its own. Dimensions, door tags and note fragments do not qualify, so they cannot make a region multi-label.
    """
    from pb_migration_contracts import stable_contract_id
    from pb_source_room_label_authority import _normalized_room_line

    lines: dict[tuple[str, int, int], list[tuple[int, tuple[float, float, float, float], str, int]]] = {}
    for index, word in enumerate(source_words):
        row = _source_word_row(word)
        if row is None:
            continue
        bbox, text, key, order = row
        group = ("line", *key) if key is not None else ("word", index, 0)
        lines.setdefault(group, []).append((order, bbox, text, index))
    out: list[RegionLabelInput] = []
    for group, words in sorted(lines.items()):
        words.sort(key=lambda w: (w[0], w[1][1], w[1][0], w[3]))
        normalized = _normalized_room_line(" ".join(w[2] for w in words))
        if normalized is None:
            continue
        bbox = (min(w[1][0] for w in words), min(w[1][1] for w in words),
                max(w[1][2] for w in words), max(w[1][3] for w in words))
        out.append(RegionLabelInput(
            stable_contract_id("native_room_label_line", {
                "group": list(group), "text": normalized, "bbox": [round(v, 2) for v in bbox],
            }),
            normalized,
            bbox,
            "not_supplied",
            tuple(f"word:{w[3]}" for w in words),
        ))
    return tuple(out)


def run_fabricated_wall_box_closure_stage(
    *,
    exterior_polygon_pdf_pts: Sequence[tuple[float, float]],
    wall_ink_segments: Sequence[tuple[float, float, float, float]] = (),
    drawings: Sequence[Mapping[str, Any] | object] = (),
    wall_network_segments: Sequence[Mapping[str, Any]] = (),
    opening_gaps: Sequence[OpeningGapCandidate] = (),
    room_labels: Sequence[str] = (),
    room_label_inputs: Sequence[RegionLabelInput] = (),
    door_swings: Sequence[DoorSwingClosure] = (),
) -> FabricatedBoxClosureReceipt:
    """Collapse unsupported boxes then close rooms on typed doorway gaps.

    Open plan is a TOPOLOGY fact, never a vocabulary one: ``open_plan_merged`` is true only when one enclosed region
    (walls plus typed doorway closures) holds two or more distinct positioned room-name labels
    (``room_label_inputs``), i.e. the named areas are sections of one room with no genuine boundary between them.
    Bare ``room_labels`` strings carry no position and can never establish it (two dwellings each with one LIVING
    and one KITCHEN are not one open-plan room); they are accepted for compatibility only.
    """
    if len(exterior_polygon_pdf_pts) < 4:
        return FabricatedBoxClosureReceipt(
            "ABSTAINED", "exterior_polygon_too_few_vertices",
        )

    ink = tuple(wall_ink_segments)
    if not ink and drawings:
        ink = wall_ink_segments_from_drawings(
            tuple(row for row in drawings if isinstance(row, Mapping))
        )

    detour = collapse_unsupported_rectangular_detours(
        tuple(exterior_polygon_pdf_pts), ink,
    )
    poly = detour.polygon_pdf_pts

    room_count = 0
    doorway_closures = 0
    suppressed = 0
    diagnostics: tuple[dict[str, object], ...] = ()
    open_plan_regions: tuple[str, ...] = ()
    swing_closures = 0
    if wall_network_segments:
        report = derive_structural_room_regions(
            wall_network_segments,
            _ink_report_for_segments(wall_network_segments, opening_gaps),
            labels=tuple(room_label_inputs),
            door_swings=tuple(door_swings),
        )
        room_count = len(report.regions)
        swing_closures = len(report.door_swing_closure_ids)
        open_plan_regions = tuple(sorted(
            region.region_id for region in report.regions
            if len({" ".join(label.text.upper().split()) for label in region.labels if label.text.strip()}) >= 2
        ))
        doorway_closures = len(report.chord_ids)
        suppressed = len(report.suppressed_wall_covered_chord_ids)
        diagnostics = diagnose_unclosed_gaps(
            opening_gaps,
            closed_chord_ids=report.chord_ids,
            suppressed_chord_ids=report.suppressed_wall_covered_chord_ids,
        )

    status = "CANDIDATE"
    reason = "fabricated_box_collapse_and_typed_room_closure"
    if detour.collapsed_detour_count == 0 and room_count == 0 and not opening_gaps:
        reason = detour.reason_codes[0] if detour.reason_codes else reason
        if "no_unsupported_rectangular_detour" in (detour.reason_codes or ()):
            status = "CANDIDATE"

    return FabricatedBoxClosureReceipt(
        status=status,
        reason=reason,
        collapsed_detour_count=detour.collapsed_detour_count,
        polygon_pdf_pts=poly,
        room_region_count=room_count,
        doorway_closure_count=doorway_closures,
        suppressed_false_gap_count=suppressed,
        unclosed_gap_diagnostics=diagnostics,
        open_plan_merged=bool(open_plan_regions),
        open_plan_region_ids=open_plan_regions,
        door_swing_closure_count=swing_closures,
    )


def _visible_stroke_segments(drawings: Sequence[Mapping[str, Any] | object]) -> tuple[dict[str, Any], ...]:
    """Straight edges of every stroked native path, with their paint, for door-leaf evidence (not wall evidence)."""
    out: list[dict[str, Any]] = []
    for index, row in enumerate(drawings):
        if not isinstance(row, Mapping) or row.get("color") is None:
            continue
        edge = 0
        for item in row.get("items") or ():
            for x1, y1, x2, y2 in _path_item_edges(item):
                out.append({"id": f"path:{index}:{edge}", "x1": x1, "y1": y1, "x2": x2, "y2": y2,
                            "stroke": row.get("color"), "width": row.get("width")})
                edge += 1
    return tuple(out)


def run_fabricated_wall_box_closure_from_footprint_trace(
    *,
    footprint_polygon_pdf_pts: Sequence[tuple[float, float]],
    drawings: Sequence[Mapping[str, Any] | object],
    source_words: Sequence[Any] = (),
) -> dict[str, object]:
    """Extractor/runner entry: footprint polygon + native drawings → #4443 receipt."""
    labels: list[str] = []
    for word in source_words:
        try:
            text = str(
                word.get("text") if isinstance(word, Mapping) else word[4]
            )
        except (TypeError, IndexError, AttributeError):
            continue
        token = "".join(ch for ch in text.upper() if ch.isalnum())
        if token:
            labels.append(token)
    label_inputs = positioned_room_label_inputs(source_words)

    # Build simple wall-network segments from wall-layer paths for room preview; opening gaps are left empty
    # unless a caller supplies typed ones. EVERY edge of a wall path counts: walls are usually drawn as closed
    # four-line (or rectangle) strips, and keeping only a path's first line left three faces out, so no room
    # could ever enclose.
    from pb_layered_wall_doorway_room_ring_shadow import _explicit_equipment_layer
    from pb_wall_layer_evidence_shadow import is_explicit_wall_layer_name

    # Keep original indices while excluding explicit nonstructural artwork.
    filtered_drawings = tuple(
        {**row, "items": (), "color": None, "fill": None}
        if isinstance(row, Mapping) and _explicit_equipment_layer(row) else row
        for row in drawings
    )
    segments: list[dict[str, Any]] = []
    for index, row in enumerate(filtered_drawings):
        if not isinstance(row, Mapping):
            continue
        layer = str(row.get("layer") or "")
        if not is_explicit_wall_layer_name(layer):
            continue
        edge = 0
        for item in row.get("items") or ():
            for x1, y1, x2, y2 in _path_item_edges(item):
                segments.append(
                    {"id": f"path:{index}:{edge}", "x1": x1, "y1": y1, "x2": x2, "y2": y2}
                )
                edge += 1

    receipt = run_fabricated_wall_box_closure_stage(
        exterior_polygon_pdf_pts=footprint_polygon_pdf_pts,
        drawings=drawings,
        wall_network_segments=tuple(segments),
        room_labels=tuple(labels),
        room_label_inputs=label_inputs,
        door_swings=door_swing_closures(filtered_drawings, _visible_stroke_segments(filtered_drawings)).closures if segments else (),
    )
    return receipt.to_dict()
