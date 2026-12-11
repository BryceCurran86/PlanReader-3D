"""Shadow-only block-style graphic scale-bar detector.

PlanReader's live physical-scale producer (`pb_physical_scale_authority.py`,
``_bar_candidates``) recognizes exactly one graphic-scale-bar geometry: a
single baseline segment with one tick at each end and exactly two labels (a
"0" at one end and a physical value such as "10m" at the other). A common
architectural convention instead draws a scale bar as a row of N adjacent
alternating filled/unfilled rectangular blocks of equal size, with a numeral
printed at *every* block boundary (0, 1, 2, ..., N[unit]) rather than only at
the two ends. The existing detector cannot represent this at all: there is no
single baseline spanning the whole bar, and there are N+1 labels, not 2. This
is the measured, still-open gap recorded in
``docs/engineering/3laurel_p3_wall_universe_architecture_report_v1.md``
section 9.5/9.7 (original 3Laurel page 3 carries exactly this bar style:
"0 ... 10m spaced about 28.4 pt per metre ... over 10 filled blocks") and
``docs/engineering/3laurel_p3_wall_authority_gate_trace/scale_probe.py``
(returns ``physical_scale_bar_unavailable`` even with the viewport bbox
forced).

This module adds that recognition in shadow mode only:

* It is a pure, side-effect-free function over already-typed block/label
  observations. Nothing here is imported or called by
  ``PhysicalScaleAuthority.publish_scope`` or any other live production path,
  and nothing here changes an existing CORROBORATED / CONFLICT / ABSTAINED
  result for any page. (AGENTS.md: "New topology and extraction work begins
  in shadow mode.")
* Detection is not measurement authority by itself. A candidate is returned
  only when *multiple independent interior numerals* (not just the two ends)
  agree on the same points-per-mm ("label-spacing corroboration" per the
  architecture report) -- strictly more evidence than the two-label tick-bar
  path it sits beside.
* Reuses ``EvidenceResolutionStatus``; this is not a second scale vocabulary,
  schema, or resolver. (AGENTS.md: "Do not introduce a second scale
  resolver... Reuse EvidenceResolutionStatus... and the existing authority
  modules.")
* Two internally-consistent but mutually disagreeing block runs on one page
  are reported as CONFLICT, never silently merged, averaged, or resolved by
  nearest/first choice.
* Every candidate run that was considered and rejected is retained in
  ``rejections`` with an explicit reason -- nothing is silently dropped.
* Axis-aligned (horizontal or vertical) only. Arbitrary rotation is out of
  scope, matching the existing tick-bar detector's own axis-aligned baseline
  assumption; this is a stated limitation, not a silent one.
"""
from __future__ import annotations

from dataclasses import dataclass, field
import math
import re
from typing import Optional, Sequence

from pb_migration_contracts import EvidenceResolutionStatus

__all__ = [
    "BLOCK_BAR_NO_RUNS",
    "BLOCK_BAR_CORROBORATED",
    "BLOCK_BAR_CONFLICT",
    "BlockStyleBarBlock",
    "BlockStyleBarLabel",
    "BlockStyleBarCandidate",
    "BlockStyleBarRejection",
    "BlockStyleBarShadowResult",
    "detect_block_style_scale_bar_candidates",
]

BLOCK_BAR_NO_RUNS = "block_style_scale_bar_no_candidate_runs"
BLOCK_BAR_CORROBORATED = "block_style_scale_bar_label_spacing_corroborated"
BLOCK_BAR_CONFLICT = "block_style_scale_bar_conflict"

_REJECT_NOT_ALTERNATING = "run_blocks_not_alternating_fill"
_REJECT_UNEVEN_EXTENT = "run_blocks_uneven_perpendicular_extent"
_REJECT_TOO_FEW_LABELS = "run_fewer_than_three_corroborating_boundary_labels"
_REJECT_AMBIGUOUS_BOUNDARY_LABEL = "run_boundary_has_more_than_one_label_candidate"
_REJECT_UNPARSEABLE_LABEL = "run_boundary_label_not_a_plain_numeral"
_REJECT_INTERNAL_SPACING_CONFLICT = "run_internal_label_spacing_disagrees"
_REJECT_NO_EXPLICIT_UNIT = "run_no_boundary_label_states_a_physical_unit"

_NUMERAL_RE = re.compile(r"^\s*(\d+(?:\.\d+)?)\s*(m|cm|mm|km)?\s*$", re.I)
_UNIT_TO_MM = {"mm": 1.0, "cm": 10.0, "m": 1000.0, "km": 1_000_000.0}

# A "0" boundary carries no useful unit information (0 of anything is 0),
# so it is never trusted as the run's unit anchor even if written "0m".

_DEFAULT_GAP_TOL_PT = 0.75
_DEFAULT_PERP_TOL_PT = 0.75
_DEFAULT_LABEL_SNAP_PT = 3.0
_DEFAULT_SPACING_RELTOL = 0.01


@dataclass(frozen=True)
class BlockStyleBarBlock:
    """One candidate scale-bar block (a filled or unfilled rectangle)."""

    observation_id: str
    bbox: tuple[float, float, float, float]  # (x0, y0, x1, y1), any corner order
    filled: bool

    def _normalized(self) -> tuple[float, float, float, float]:
        x0, y0, x1, y1 = self.bbox
        return (min(x0, x1), min(y0, y1), max(x0, x1), max(y0, y1))


@dataclass(frozen=True)
class BlockStyleBarLabel:
    """One candidate numeral label near a block boundary."""

    observation_id: str
    text: str
    bbox: tuple[float, float, float, float]

    @property
    def center(self) -> tuple[float, float]:
        x0, y0, x1, y1 = self.bbox
        return ((x0 + x1) / 2.0, (y0 + y1) / 2.0)


@dataclass(frozen=True)
class BlockStyleBarCandidate:
    span_pt: float
    physical_span_mm: float
    block_observation_ids: tuple[str, ...]
    label_observation_ids: tuple[str, ...]
    boundary_count: int
    axis: str  # "horizontal" or "vertical"

    @property
    def points_per_mm(self) -> float:
        return self.span_pt / self.physical_span_mm


@dataclass(frozen=True)
class BlockStyleBarRejection:
    reason: str
    block_observation_ids: tuple[str, ...]
    detail: str = ""


@dataclass(frozen=True)
class BlockStyleBarShadowResult:
    status: EvidenceResolutionStatus
    reason_codes: tuple[str, ...]
    candidates: tuple[BlockStyleBarCandidate, ...] = field(default_factory=tuple)
    rejections: tuple[BlockStyleBarRejection, ...] = field(default_factory=tuple)


def _axis_extent(bbox: tuple[float, float, float, float], axis: str) -> tuple[float, float]:
    x0, y0, x1, y1 = bbox
    return (x0, x1) if axis == "horizontal" else (y0, y1)


def _perp_extent(bbox: tuple[float, float, float, float], axis: str) -> tuple[float, float]:
    x0, y0, x1, y1 = bbox
    return (y0, y1) if axis == "horizontal" else (x0, x1)


def _parse_numeral(text: str) -> Optional[tuple[float, Optional[str]]]:
    """Return (raw_count, explicit_unit_or_None), or None if not a plain numeral.

    No unit is ever assumed here. A boundary label is only ever "10m" style
    (explicit) or a bare count ("3"); resolving a bare count into a physical
    distance is a run-level decision (``_evaluate_run``), because it needs at
    least one *other* boundary in the same run to have stated the unit.
    """
    match = _NUMERAL_RE.match(str(text or ""))
    if not match:
        return None
    value = float(match.group(1))
    unit = match.group(2)
    return value, (unit.lower() if unit else None)


def _perp_mid(block: BlockStyleBarBlock, axis: str) -> float:
    lo, hi = _perp_extent(block._normalized(), axis)
    return (lo + hi) / 2.0


def _group_contiguous_runs(
    blocks: Sequence[BlockStyleBarBlock], axis: str, gap_tol_pt: float, perp_tol_pt: float,
) -> list[list[BlockStyleBarBlock]]:
    # Two unrelated bars (or a bar and unrelated geometry) at different
    # perpendicular positions must never be interleaved by axis position
    # alone -- partition into perpendicular bands first, using each band's
    # first member as a stable reference so a long run cannot "walk" its
    # tolerance window away from where it started.
    bands: list[list[BlockStyleBarBlock]] = []
    for block in sorted(blocks, key=lambda b: _perp_mid(b, axis)):
        mid = _perp_mid(block, axis)
        placed = False
        for band in bands:
            if abs(mid - _perp_mid(band[0], axis)) <= perp_tol_pt:
                band.append(block)
                placed = True
                break
        if not placed:
            bands.append([block])

    runs: list[list[BlockStyleBarBlock]] = []
    for band in bands:
        ordered = sorted(band, key=lambda b: _axis_extent(b._normalized(), axis)[0])
        current: list[BlockStyleBarBlock] = []
        last_end: Optional[float] = None
        for block in ordered:
            start, end = _axis_extent(block._normalized(), axis)
            if current and last_end is not None and abs(start - last_end) <= gap_tol_pt:
                current.append(block)
            else:
                if current:
                    runs.append(current)
                current = [block]
            last_end = end
        if current:
            runs.append(current)
    return [run for run in runs if len(run) >= 2]


def _evaluate_run(
    run: Sequence[BlockStyleBarBlock],
    labels: Sequence[BlockStyleBarLabel],
    axis: str,
    *,
    label_snap_pt: float,
    spacing_reltol: float,
    perp_tol_pt: float = _DEFAULT_PERP_TOL_PT,
) -> tuple[Optional[BlockStyleBarCandidate], Optional[BlockStyleBarRejection]]:
    block_ids = tuple(sorted(b.observation_id for b in run))

    # Alternating fill is the defining visual signature of a block-style bar
    # (distinguishes it from a hatch pattern, a legend swatch row, or a bar
    # chart). Required, not inferred from count or position.
    for first, second in zip(run, run[1:]):
        if first.filled == second.filled:
            return None, BlockStyleBarRejection(_REJECT_NOT_ALTERNATING, block_ids)

    # All blocks must share the same perpendicular extent (one bar, one
    # thickness) within tolerance.
    perp_extents = [_perp_extent(b._normalized(), axis) for b in run]
    widths = [hi - lo for lo, hi in perp_extents]
    if max(widths) - min(widths) > perp_tol_pt:
        return None, BlockStyleBarRejection(_REJECT_UNEVEN_EXTENT, block_ids)

    boundaries: list[float] = [_axis_extent(run[0]._normalized(), axis)[0]]
    for block in run:
        boundaries.append(_axis_extent(block._normalized(), axis)[1])
    # boundaries now has len(run) + 1 entries, in increasing axis order.

    perp_lo = min(lo for lo, _ in perp_extents)
    perp_hi = max(hi for _, hi in perp_extents)
    perp_pad = max(1.0, (perp_hi - perp_lo))

    # (label, raw_count, explicit_unit_or_None) per matched boundary index.
    matched: dict[int, tuple[BlockStyleBarLabel, float, Optional[str]]] = {}
    for index, boundary_pos in enumerate(boundaries):
        candidates_here = []
        for label in labels:
            center = label.center
            axis_center = center[0] if axis == "horizontal" else center[1]
            perp_center = center[1] if axis == "horizontal" else center[0]
            if abs(axis_center - boundary_pos) > label_snap_pt:
                continue
            if not (perp_lo - perp_pad <= perp_center <= perp_hi + perp_pad):
                continue
            parsed = _parse_numeral(label.text)
            if parsed is None:
                continue
            candidates_here.append((label, parsed[0], parsed[1]))
        if len(candidates_here) > 1:
            return None, BlockStyleBarRejection(
                _REJECT_AMBIGUOUS_BOUNDARY_LABEL, block_ids, detail=f"boundary_index={index}"
            )
        if len(candidates_here) == 1:
            matched[index] = candidates_here[0]

    if len(matched) < 3:
        return None, BlockStyleBarRejection(_REJECT_TOO_FEW_LABELS, block_ids)

    # Establish the run's real-world unit from whichever matched, non-zero
    # boundary states one explicitly. Never assumed, never defaulted.
    unit_anchors = [
        (raw, unit) for _, raw, unit in matched.values() if unit is not None and raw != 0.0
    ]
    if not unit_anchors:
        return None, BlockStyleBarRejection(_REJECT_NO_EXPLICIT_UNIT, block_ids)
    mm_per_count_values = {round(_UNIT_TO_MM[unit] * 1.0, 9) for _, unit in unit_anchors}
    # mm-per-count is simply "1 count == 1 <unit>"; if two anchors disagree
    # about the unit itself (e.g. one says "m", another "cm" for what must be
    # the same count scale) that is itself an internal conflict.
    if len(mm_per_count_values) != 1:
        return None, BlockStyleBarRejection(_REJECT_INTERNAL_SPACING_CONFLICT, block_ids,
                                             detail="disagreeing_units")
    mm_per_count = next(iter(mm_per_count_values))

    indices = sorted(matched)
    values_mm = {index: matched[index][1] * mm_per_count for index in indices}

    implied_mm_per_pt: set[float] = set()
    for i, j in zip(indices, indices[1:]):
        pos_i, pos_j = boundaries[i], boundaries[j]
        value_i, value_j = values_mm[i], values_mm[j]
        if value_j <= value_i:
            return None, BlockStyleBarRejection(_REJECT_UNPARSEABLE_LABEL, block_ids,
                                                 detail="non_increasing_labels")
        span_pt = pos_j - pos_i
        span_mm = value_j - value_i
        implied_mm_per_pt.add(round(span_mm / span_pt, 9))

    reference = next(iter(implied_mm_per_pt))
    for value in implied_mm_per_pt:
        if reference == 0 or abs(value - reference) > abs(reference) * spacing_reltol:
            return None, BlockStyleBarRejection(_REJECT_INTERNAL_SPACING_CONFLICT, block_ids)

    first_index, last_index = indices[0], indices[-1]
    span_pt = boundaries[last_index] - boundaries[first_index]
    physical_span_mm = values_mm[last_index] - values_mm[first_index]
    label_ids = tuple(sorted(matched[i][0].observation_id for i in indices))

    return (
        BlockStyleBarCandidate(
            span_pt=span_pt,
            physical_span_mm=physical_span_mm,
            block_observation_ids=block_ids,
            label_observation_ids=label_ids,
            boundary_count=len(indices),
            axis=axis,
        ),
        None,
    )


def detect_block_style_scale_bar_candidates(
    blocks: Sequence[BlockStyleBarBlock],
    labels: Sequence[BlockStyleBarLabel],
    *,
    gap_tolerance_pt: float = _DEFAULT_GAP_TOL_PT,
    perpendicular_tolerance_pt: float = _DEFAULT_PERP_TOL_PT,
    label_snap_pt: float = _DEFAULT_LABEL_SNAP_PT,
    spacing_relative_tolerance: float = _DEFAULT_SPACING_RELTOL,
) -> BlockStyleBarShadowResult:
    """Shadow-only: find block-style scale-bar candidates. Never FIRM.

    Inputs are not mutated. Both the horizontal and vertical axis are tried
    independently; a bar is reported on whichever axis its blocks actually
    line up on. Every run considered is either a candidate or an explicit
    rejection -- nothing is silently dropped.
    """
    blocks = tuple(blocks)
    labels = tuple(labels)
    all_candidates: list[BlockStyleBarCandidate] = []
    all_rejections: list[BlockStyleBarRejection] = []

    for axis in ("horizontal", "vertical"):
        for run in _group_contiguous_runs(blocks, axis, gap_tolerance_pt, perpendicular_tolerance_pt):
            candidate, rejection = _evaluate_run(
                run, labels, axis,
                label_snap_pt=label_snap_pt, spacing_reltol=spacing_relative_tolerance,
                perp_tol_pt=perpendicular_tolerance_pt,
            )
            if candidate is not None:
                all_candidates.append(candidate)
            if rejection is not None:
                all_rejections.append(rejection)

    # De-duplicate identical candidates found on both axis passes (a run of
    # near-square blocks can satisfy both orderings); keep one.
    unique: dict[tuple[tuple[str, ...], tuple[str, ...]], BlockStyleBarCandidate] = {}
    for candidate in all_candidates:
        unique.setdefault((candidate.block_observation_ids, candidate.label_observation_ids), candidate)
    deduped = tuple(unique[key] for key in sorted(unique))

    if not deduped:
        return BlockStyleBarShadowResult(
            status=EvidenceResolutionStatus.ABSTAINED,
            reason_codes=(BLOCK_BAR_NO_RUNS,),
            candidates=(),
            rejections=tuple(all_rejections),
        )

    mappings = {round(candidate.points_per_mm, 9) for candidate in deduped}
    if len(mappings) != 1:
        return BlockStyleBarShadowResult(
            status=EvidenceResolutionStatus.CONFLICT,
            reason_codes=(BLOCK_BAR_CONFLICT,),
            candidates=deduped,
            rejections=tuple(all_rejections),
        )

    return BlockStyleBarShadowResult(
        status=EvidenceResolutionStatus.CORROBORATED,
        reason_codes=(BLOCK_BAR_CORROBORATED,),
        candidates=deduped,
        rejections=tuple(all_rejections),
    )
