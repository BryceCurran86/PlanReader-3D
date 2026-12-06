"""Bind a scheduled door code to ONE proven physical doorway by its printed width.

GPT2's plan/schedule correspondence pairs a printed ``Dxx`` plan tag with a
same-code schedule row, but deliberately leaves ``physical_door_symbol_bound``
false: a code pair says nothing about which drawn aperture is the door. This
module closes only that geometric step, read-only:

* the candidates are proven physical opening existence records from the same
  source snapshot (never caller geometry, never a nearest label alone);
* the drawing scale is NOT supplied or assumed. Each tag/aperture pair implies
  a ratio ``aperture length (pt) / scheduled leaf width (mm)``. A ratio shared
  by at least ``MIN_CONSENSUS_CODES`` different codes, and clearly ahead of
  any rival ratio, is the sheet's door consensus;
* a tag is bound when exactly one aperture within reach agrees with that
  consensus, and no other tag claims the same aperture.

The consensus ratio is a RELATIVE agreement between drawn apertures and
printed leaf widths (an aperture drawn between frame lines is shorter than
the leaf by a constant factor). It is never a sheet scale or a measurement.

A bound pair is geometry evidence only. It never sets a host, a count, an
area, a customer quantity or a frozen benchmark item. It is ``physically
bound`` only where GPT2's own code correspondence is also proven, so their
text and schedule gates are carried, never bypassed.
"""
from __future__ import annotations

import math
from collections import defaultdict
from dataclasses import dataclass
from typing import Mapping, Optional, Sequence

from pb_source_door_schedule_authority import (
    SourceDoorScheduleResult,
    SourceDoorScheduleWord,
    _producer_owned_native_words,
    inspect_published_door_schedule,
)
from pb_source_plan_door_correspondence_authority import (
    SourcePlanDoorCorrespondence,
    pair_trusted_original_door_codes,
)

SCHEDULED_DOOR_APERTURE_BOUND = "scheduled_door_width_bound_to_one_proven_aperture"
NO_SCHEDULED_WIDTH = "schedule_row_has_no_numeric_leaf_width"
NO_APERTURE_AT_SCHEDULED_WIDTH = "no_proven_aperture_within_reach_at_scheduled_width"
SEVERAL_APERTURES_AT_SCHEDULED_WIDTH = "several_proven_apertures_at_scheduled_width"
APERTURE_CLAIMED_BY_ANOTHER_TAG = "aperture_claimed_by_another_door_tag"
NO_SHEET_SCALE_CONSENSUS = "no_door_width_scale_consensus_on_sheet"
CODE_CORRESPONDENCE_UNPROVEN = "plan_schedule_code_correspondence_unproven"

# The tag must sit within this multiple of the aperture's own length of it,
# and no further than its nearest aperture plus this many tag text heights
# (a drawing-unit allowance; a long aperture never widens a tag's reach).
REACH_APERTURE_LENGTHS = 1.0
REACH_TAG_HEIGHTS = 2.0
# Relative agreement of one pair's implied scale with the sheet consensus.
SCALE_TOLERANCE = 0.03
MIN_CONSENSUS_CODES = 3


@dataclass(frozen=True)
class ApertureEvidence:
    """One proven aperture: an existence record id and its jamb-to-jamb segment."""

    record_id: str
    start: tuple[float, float]
    end: tuple[float, float]

    @property
    def length_pt(self) -> float:
        return math.dist(self.start, self.end)


@dataclass(frozen=True)
class ScheduledDoorApertureBinding:
    code: str
    tag_observation_id: str
    schedule_width_literal: Optional[str]
    record_id: Optional[str]
    aperture_length_pt: Optional[float]
    implied_pt_per_mm: Optional[float]
    aperture_width_agrees: bool
    code_correspondence_proven: bool
    physical_door_symbol_bound: bool
    reason: str
    correspondence_gate: str
    # never a quantity, host or count
    host_wall_id: None = None
    new_customer_quantity_authority: bool = False


@dataclass(frozen=True)
class ScheduledDoorApertureResult:
    plan_page_id: str
    schedule_page_id: str
    consensus_pt_per_mm: Optional[float]
    consensus_codes: tuple[str, ...]
    bindings: tuple[ScheduledDoorApertureBinding, ...]

    @property
    def bound(self) -> tuple[ScheduledDoorApertureBinding, ...]:
        return tuple(b for b in self.bindings if b.aperture_width_agrees)


def _point_segment_distance(point, start, end) -> float:
    dx, dy = end[0] - start[0], end[1] - start[1]
    length2 = dx * dx + dy * dy
    if length2 <= 0.0:
        return math.dist(point, start)
    t = max(0.0, min(1.0, ((point[0] - start[0]) * dx + (point[1] - start[1]) * dy) / length2))
    return math.dist(point, (start[0] + t * dx, start[1] + t * dy))


def _width_mm(literal: Optional[str]) -> Optional[float]:
    if literal is None or not str(literal).isdecimal():
        return None
    value = float(literal)
    return value if value > 0.0 else None


def _consensus(pairs: Sequence[tuple[str, float]]) -> tuple[Optional[float], tuple[str, ...]]:
    """The ratio most distinct codes agree on, if it clearly leads every rival."""
    best: list[tuple[int, float, tuple[str, ...]]] = []
    for _, centre in pairs:
        codes = {c for c, r in pairs if abs(r / centre - 1.0) <= SCALE_TOLERANCE}
        members = [r for c, r in pairs if abs(r / centre - 1.0) <= SCALE_TOLERANCE]
        best.append((len(codes), sorted(members)[len(members) // 2], tuple(sorted(codes))))
    if not best:
        return None, ()
    best.sort(key=lambda x: (-x[0], x[1]))
    count, ratio, codes = best[0]
    if count < MIN_CONSENSUS_CODES:
        return None, ()
    rivals = [n for n, r, _ in best if abs(r / ratio - 1.0) > 2 * SCALE_TOLERANCE]
    if rivals and max(rivals) * 2 > count:
        return None, ()  # two scales are about equally supported: refuse
    return ratio, codes


def bind_scheduled_doors_to_apertures(
    *,
    plan_words: Sequence[SourceDoorScheduleWord],
    schedule: SourceDoorScheduleResult,
    correspondence: SourcePlanDoorCorrespondence,
    apertures: Sequence[ApertureEvidence],
    plan_page_id: str,
) -> ScheduledDoorApertureResult:
    widths = {row.code: row.original_width_literal for row in schedule.rows}
    pair_by_code = {p.code: p for p in correspondence.pairs}
    tags = [w for w in plan_words if w.literal in pair_by_code and w.bbox_pdf_pts is not None
            and w.bbox_pdf_pts[0] < w.bbox_pdf_pts[2] and w.bbox_pdf_pts[1] < w.bbox_pdf_pts[3]]

    def centre(word):
        x0, y0, x1, y1 = word.bbox_pdf_pts
        return ((x0 + x1) / 2.0, (y0 + y1) / 2.0)

    reach: dict[str, list[tuple[ApertureEvidence, float]]] = {}
    pairs: list[tuple[str, float]] = []
    for word in tags:
        width = _width_mm(widths.get(word.literal))
        distance = {a.record_id: _point_segment_distance(centre(word), a.start, a.end)
                    for a in apertures if a.length_pt > 0.0}
        slack = REACH_TAG_HEIGHTS * (word.bbox_pdf_pts[3] - word.bbox_pdf_pts[1])
        nearest = min(distance.values(), default=math.inf)
        near = [a for a in apertures if a.record_id in distance
                and distance[a.record_id] <= REACH_APERTURE_LENGTHS * a.length_pt
                and distance[a.record_id] <= nearest + slack]
        reach[word.observation_id] = [(a, a.length_pt / width) for a in near] if width else []
        pairs.extend((word.literal, ratio) for _, ratio in reach[word.observation_id])
    scale, consensus_codes = _consensus(pairs)

    provisional: dict[str, tuple[Optional[ApertureEvidence], str]] = {}
    for word in tags:
        if _width_mm(widths.get(word.literal)) is None:
            provisional[word.observation_id] = (None, NO_SCHEDULED_WIDTH)
        elif scale is None:
            provisional[word.observation_id] = (None, NO_SHEET_SCALE_CONSENSUS)
        else:
            agree = [a for a, r in reach[word.observation_id] if abs(r / scale - 1.0) <= SCALE_TOLERANCE]
            if not agree:
                provisional[word.observation_id] = (None, NO_APERTURE_AT_SCHEDULED_WIDTH)
            elif len({a.record_id for a in agree}) > 1:
                provisional[word.observation_id] = (None, SEVERAL_APERTURES_AT_SCHEDULED_WIDTH)
            else:
                provisional[word.observation_id] = (agree[0], SCHEDULED_DOOR_APERTURE_BOUND)
    claims: Mapping[str, int] = defaultdict(int)
    for aperture, _ in provisional.values():
        if aperture is not None:
            claims[aperture.record_id] += 1

    bindings = []
    for word in sorted(tags, key=lambda w: (w.literal, w.observation_id)):
        aperture, reason = provisional[word.observation_id]
        if aperture is not None and claims[aperture.record_id] > 1:
            aperture, reason = None, APERTURE_CLAIMED_BY_ANOTHER_TAG
        pair = pair_by_code[word.literal]
        proven = bool(pair.source_code_correspondence_proven)
        width = _width_mm(widths.get(word.literal))
        bindings.append(ScheduledDoorApertureBinding(
            code=word.literal,
            tag_observation_id=word.observation_id,
            schedule_width_literal=widths.get(word.literal),
            record_id=None if aperture is None else aperture.record_id,
            aperture_length_pt=None if aperture is None else aperture.length_pt,
            implied_pt_per_mm=None if aperture is None or not width else aperture.length_pt / width,
            aperture_width_agrees=aperture is not None,
            code_correspondence_proven=proven,
            physical_door_symbol_bound=aperture is not None and proven,
            reason=reason if (aperture is None or proven) else CODE_CORRESPONDENCE_UNPROVEN,
            correspondence_gate=pair.first_unclosed_gate,
        ))
    return ScheduledDoorApertureResult(
        plan_page_id=plan_page_id, schedule_page_id=schedule.page_id,
        consensus_pt_per_mm=scale, consensus_codes=consensus_codes, bindings=tuple(bindings))


def proven_apertures_from_composition(composition, physical_opening_authority, page_id: str) -> tuple[ApertureEvidence, ...]:
    """Proven existence records on one page, as jamb-to-jamb segments, from the live composition."""
    from pb_opening_host_binding_authority import _opening_geometry
    from pb_source_observation_authority import ObservationSelector

    out: dict[str, ApertureEvidence] = {}
    for trace in composition.opening_bindings:
        if trace.page_id != page_id or not trace.opening_identity_id or trace.opening_identity_id in out:
            continue
        selector = composition.binding_selectors.get(trace.opening_identity_id)
        if selector is None:
            continue
        existence = physical_opening_authority.prove_existence(ObservationSelector(
            document_id=selector.document_id, revision_id=selector.revision_id,
            source_sha256=selector.source_sha256, snapshot_id=selector.snapshot_id,
            observation_id=trace.representative_observation_id))
        record = existence.existence_record
        geometry = None if record is None else _opening_geometry(physical_opening_authority, record)
        if geometry is None:
            continue
        start = geometry.origin
        end = (start[0] + geometry.axis[0] * geometry.length, start[1] + geometry.axis[1] * geometry.length)
        out[trace.opening_identity_id] = ApertureEvidence(record.record_id, start, end)
    return tuple(out[k] for k in sorted(out))


def inspect_scheduled_door_apertures(
    producer, *, revision_id: str, plan_page_id: str, schedule_page_id: str,
    apertures: Sequence[ApertureEvidence],
) -> ScheduledDoorApertureResult:
    """Read the plan words and the schedule from the producer's own published snapshot."""
    published = producer.published_snapshot_for_revision(revision_id)
    if published is None:
        raise ValueError("source revision missing from active producer")
    schedule = inspect_published_door_schedule(producer, revision_id=revision_id, page_id=schedule_page_id)
    plan_words = _producer_owned_native_words(producer, published, plan_page_id)
    correspondence = pair_trusted_original_door_codes(
        plan_words=plan_words, schedule=schedule, plan_page_id=plan_page_id)
    return bind_scheduled_doors_to_apertures(
        plan_words=plan_words, schedule=schedule, correspondence=correspondence,
        apertures=apertures, plan_page_id=plan_page_id)


__all__ = [
    "ApertureEvidence",
    "ScheduledDoorApertureBinding",
    "ScheduledDoorApertureResult",
    "bind_scheduled_doors_to_apertures",
    "inspect_scheduled_door_apertures",
    "proven_apertures_from_composition",
]
