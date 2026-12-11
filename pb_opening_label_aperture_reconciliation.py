"""Which opening records measure the gap their printed size describes, and which repeat or borrow it?

A printed size such as ``1,800 - 2,410 ASW`` describes ONE opening, and one of its figures is the length of the gap in
the wall. The opening reader can bind that one label to several records: the outer and the inner frame line of the same
window, and wall breaks near the label that are something else (a 10 mm sliver between two wall runs). Each such record
used to become its own area. This module compares every record's own drawn gap with its own printed figures:

* scale: the one ratio at which at least ``MIN_SCALE_FIGURES`` different printed sizes, on as many different labels,
  equal their drawn gaps. The existing dimension-witness corroboration then has to accept those witnesses. No title
  text, no default scale. A rival ratio with more than half the support means there is no scale.
* fit: a record fits its label when exactly the gap (within ``FRAME_ALLOWANCE_MM``, the frame members drawn at the two
  jambs) is one of the printed figures. The printed figure stays the value; the drawing only says which figure it is.
* one label, one aperture: when all fitting records of a label overlap each other they are one aperture. The other
  records of that label are repeats, or measure some other gap. When they do not all overlap, or the aperture is also
  claimed by another label, the label is CONTESTED and nothing is retired. When no record fits, nothing is retired.
* order: when every fitted two-figure label of the sheet puts the gap length in the same position, that is the sheet's
  own convention, and only then is it used for a label whose gap could not be measured.

Nothing here proves an opening, a host or a kind, and no quantity is created. ``apply_opening_reconciliation`` is the
explicit opt-in that withdraws the repeated areas and publishes the proven widths and heights.
"""
from __future__ import annotations

from dataclasses import asdict, dataclass, replace
import math
from typing import Mapping, Optional, Sequence

from pb_migration_contracts import EvidenceResolutionStatus, stable_contract_id

SCHEMA_VERSION = "1.0.0"
MIN_SCALE_FIGURES = 3
SCALE_WINDOW_REL = 0.003
FRAME_ALLOWANCE_MM = 100.0
MIN_SHARED_LENGTH = 0.85

# dispositions: every record gets exactly one
MEASURED = "measures_its_printed_size"
REPEAT = "repeats_an_opening_already_measured"
OTHER_GAP = "printed_size_belongs_to_another_gap"
CONTESTED = "printed_size_fits_more_than_one_gap"
SIZE_UNCONFIRMED = "printed_size_not_found_in_the_gap"
NO_PRINTED_SIZE = "no_printed_size_owned"
NO_SCALE = "no_scale_proven_from_printed_sizes"
DISPOSITIONS = (MEASURED, REPEAT, OTHER_GAP, CONTESTED, SIZE_UNCONFIRMED, NO_PRINTED_SIZE, NO_SCALE)

WIDTH_FROM_GAP = "printed_figure_equal_to_drawn_gap"
WIDTH_FROM_SHEET_ORDER = "printed_figure_order_proven_on_this_sheet"


@dataclass(frozen=True)
class OpeningGap:
    """One opening record: its drawn gap (points) and the printed label it owns."""

    opening_id: str
    scope_key: str                                   # page and viewport; nothing is compared across scopes
    along: tuple[float, float]                       # gap start and end along the wall
    box: tuple[float, float, float, float]           # the aperture rectangle on the page
    label_key: tuple[str, ...] = ()                  # observation ids of the printed words, sorted
    figures_mm: tuple[float, ...] = ()               # printed order
    label_text: str = ""
    kind: Optional[str] = None
    published_area_m2: Optional[float] = None

    @property
    def span(self) -> float:
        return self.along[1] - self.along[0]


@dataclass(frozen=True)
class PrintedLabel:
    """One printed opening size on the sheet whose own words say door or window."""

    scope_key: str                                   # page only: a label is read before anything owns it
    label_key: tuple[str, ...]
    text: str
    kind: str


@dataclass(frozen=True)
class SheetScale:
    scope_key: str
    mm_per_point: Optional[float]
    figures_mm: tuple[float, ...]
    witness_ids: tuple[str, ...]
    reason: str


@dataclass(frozen=True)
class OpeningDisposition:
    opening_id: str
    disposition: str
    label_text: str = ""
    kind: Optional[str] = None
    gap_mm: Optional[float] = None
    width_mm: Optional[float] = None
    height_mm: Optional[float] = None
    width_basis: Optional[str] = None
    measured_by: Optional[str] = None                # for REPEAT and OTHER_GAP: the record that keeps the size
    published_area_m2: Optional[float] = None
    withdraw_area: bool = False


@dataclass(frozen=True)
class OpeningReconciliation:
    scales: tuple[SheetScale, ...]
    width_position: Mapping[str, Optional[int]]      # scope -> index of the width figure in a two-figure label
    dispositions: tuple[OpeningDisposition, ...]
    printed_labels: tuple[Mapping[str, object], ...] = ()
    schema_version: str = SCHEMA_VERSION

    def by_id(self) -> dict[str, OpeningDisposition]:
        return {item.opening_id: item for item in self.dispositions}

    def to_dict(self) -> dict:
        counts = {name: 0 for name in DISPOSITIONS}
        for item in self.dispositions:
            counts[item.disposition] += 1
        before = [d for d in self.dispositions if d.published_area_m2 is not None]
        after = [d for d in before if not d.withdraw_area]
        kinds = sorted({str(d.kind) for d in before})
        return {
            "schema_version": self.schema_version,
            "scales": [asdict(scale) for scale in self.scales],
            "width_position": dict(self.width_position),
            "disposition_counts": counts,
            "published_areas": {
                kind: {
                    "rows_now": sum(str(d.kind) == kind for d in before),
                    "area_m2_now": round(sum(d.published_area_m2 for d in before if str(d.kind) == kind), 3),
                    "rows_reconciled": sum(str(d.kind) == kind for d in after),
                    "area_m2_reconciled": round(sum(d.published_area_m2 for d in after if str(d.kind) == kind), 3),
                } for kind in kinds
            },
            # How many printed sizes name each kind, and how many of them were each measured at exactly one gap. Equal
            # numbers mean every PRINTED size of that kind is accounted for; an opening without a size is not counted.
            "printed_labels": {
                kind: {"printed": sum(l["kind"] == kind for l in self.printed_labels),
                       "measured_at_one_gap": sum(l["kind"] == kind and l["measured_by"] is not None for l in self.printed_labels)}
                for kind in sorted({str(l["kind"]) for l in self.printed_labels})},
            "unmeasured_printed_labels": [dict(l) for l in self.printed_labels if l["measured_by"] is None],
            "openings": [asdict(item) for item in self.dispositions],
        }


def _finite(*values) -> bool:
    return all(type(v) in (int, float) and math.isfinite(v) for v in values)


def _valid(gap: OpeningGap) -> bool:
    return (bool(gap.opening_id) and bool(gap.scope_key) and len(gap.along) == 2 and len(gap.box) == 4
            and _finite(*gap.along, *gap.box) and gap.span > 0
            and gap.box[2] >= gap.box[0] and gap.box[3] >= gap.box[1]
            and len(gap.figures_mm) <= 2 and _finite(*gap.figures_mm) and all(f > 0 for f in gap.figures_mm)
            and bool(gap.figures_mm) <= bool(gap.label_key)
            and (gap.published_area_m2 is None or (_finite(gap.published_area_m2) and gap.published_area_m2 > 0)))


def _scale(scope_key: str, gaps: Sequence[OpeningGap]) -> SheetScale:
    """The unique ratio many different printed sizes share with their own drawn gaps."""
    from pb_source_dimension_witness_scale_shadow import (
        FiguredDimensionScaleWitness,
        corroborate_dimension_witness_scale_shadow,
    )

    pairs = sorted({(figure / gap.span, figure, gap.label_key, gap.opening_id) for gap in gaps for figure in gap.figures_mm})
    windows = []
    for start, (low, *_rest) in enumerate(pairs):
        members = [pair for pair in pairs[start:] if pair[0] <= low * (1 + SCALE_WINDOW_REL)]
        windows.append((min(len({m[1] for m in members}), len({m[2] for m in members})), -start, members))
    if not windows:
        return SheetScale(scope_key, None, (), (), "no_printed_sizes")
    support, _order, best = max(windows, key=lambda item: item[:2])
    figures = tuple(sorted({m[1] for m in best}))
    if support < MIN_SCALE_FIGURES:
        return SheetScale(scope_key, None, figures, (), "too_few_printed_sizes_agree")
    low, high = best[0][0] * (1 - SCALE_WINDOW_REL), best[-1][0] * (1 + SCALE_WINDOW_REL)
    rival = max((s for s, _o, members in windows if members[-1][0] < low or members[0][0] > high), default=0)
    if rival * 2 > support:
        return SheetScale(scope_key, None, figures, (), "two_scales_fit_the_printed_sizes")
    witnesses, seen = [], set()
    for ratio, figure, label, opening_id in best:
        if (label, figure) in seen:
            continue
        seen.add((label, figure))
        witness_id = stable_contract_id("opening_size_scale_witness", {
            "scope": scope_key, "label": label, "figure_mm": figure, "opening": opening_id}, digest_chars=32)
        witnesses.append(FiguredDimensionScaleWitness(
            witness_id=witness_id, document_id=scope_key, revision_id=scope_key, source_sha256=scope_key,
            page_id=scope_key, viewport_id=scope_key, pdf_span_pts=figure / ratio, figured_mm=figure))
    result = corroborate_dimension_witness_scale_shadow(
        document_id=scope_key, revision_id=scope_key, source_sha256=scope_key, page_id=scope_key,
        viewport_id=scope_key, dimension_witnesses=witnesses)
    if result.status is not EvidenceResolutionStatus.CORROBORATED:
        return SheetScale(scope_key, None, figures, (), "printed_sizes_not_corroborated")
    return SheetScale(scope_key, result.mm_per_point, figures, result.corroborating_witness_ids,
                      "printed_sizes_equal_their_drawn_gaps")


def _same_aperture(a: OpeningGap, b: OpeningGap) -> bool:
    """Both rectangles cover the same stretch of wall (inner and outer frame lines sit a little apart in depth)."""
    ax, ay = a.box[2] - a.box[0], a.box[3] - a.box[1]
    bx, by = b.box[2] - b.box[0], b.box[3] - b.box[1]
    if (ax >= ay) != (bx >= by):
        return False
    i = 0 if ax >= ay else 1                           # the long side runs along the wall
    along = min(a.box[i + 2], b.box[i + 2]) - max(a.box[i], b.box[i])
    depth = min(a.box[3 - i], b.box[3 - i]) - max(a.box[1 - i], b.box[1 - i])
    return along >= MIN_SHARED_LENGTH * max(ax if i == 0 else ay, bx if i == 0 else by) and depth > 0


def reconcile_opening_gaps(gaps: Sequence[OpeningGap], printed_labels: Sequence[PrintedLabel] = ()
                           ) -> OpeningReconciliation:
    """One disposition per record. Pure, and independent of the input order."""
    gaps = tuple(sorted(gaps, key=lambda g: g.opening_id))
    if len({g.opening_id for g in gaps}) != len(gaps) or not all(_valid(g) for g in gaps):
        raise ValueError("opening gaps must be valid and unique")
    out: dict[str, OpeningDisposition] = {}
    scales, positions = [], {}
    for scope in sorted({g.scope_key for g in gaps}):
        scoped = [g for g in gaps if g.scope_key == scope]
        scale = _scale(scope, scoped)
        scales.append(scale)
        positions[scope] = _reconcile_scope(scoped, scale.mm_per_point, out)
    measured = [(set(g.label_key), g.opening_id) for g in gaps if out[g.opening_id].disposition == MEASURED]

    def measured_by(label):                             # an opening may own only the figure of "870 cs"
        owners = {opening_id for words, opening_id in measured if words <= set(label.label_key)}
        return next(iter(owners)) if len(owners) == 1 else None

    roster = tuple({"page": label.scope_key, "text": label.text, "kind": label.kind, "measured_by": measured_by(label)}
                   for label in sorted(set(printed_labels), key=lambda l: (l.scope_key, l.label_key)))
    return OpeningReconciliation(tuple(scales), positions, tuple(out[g.opening_id] for g in gaps), roster)


def _reconcile_scope(gaps, mm_per_point, out) -> Optional[int]:
    def record(gap, disposition, **more):
        out[gap.opening_id] = OpeningDisposition(
            gap.opening_id, disposition, gap.label_text, gap.kind,
            None if mm_per_point is None else round(gap.span * mm_per_point, 1),
            published_area_m2=gap.published_area_m2, **more)

    labels: dict[tuple, list[OpeningGap]] = {}
    for gap in gaps:
        if not gap.figures_mm:
            record(gap, NO_PRINTED_SIZE)
        elif mm_per_point is None:
            record(gap, NO_SCALE)
        else:
            labels.setdefault(gap.label_key, []).append(gap)

    def error(gap, figure):
        return abs(gap.span * mm_per_point - figure)

    def fits(gap):
        return [i for i, figure in enumerate(gap.figures_mm) if error(gap, figure) <= FRAME_ALLOWANCE_MM]

    apertures: dict[tuple, list[OpeningGap]] = {}
    for key, members in labels.items():
        fitting = [g for g in members if fits(g)]
        if fitting:
            apertures[key] = fitting
    contested = {
        key for key, fitting in apertures.items()
        if len({(g.figures_mm, g.kind, g.published_area_m2) for g in fitting if g.published_area_m2 is not None}) > 1
        or len({g.figures_mm for g in labels[key]}) > 1
        or any(not _same_aperture(a, b) for a in fitting for b in fitting)
    }
    for key, fitting in apertures.items():              # two labels on one stretch of wall: neither is trusted
        for other, rivals in apertures.items():
            if key != other and any(_same_aperture(a, b) for a in fitting for b in rivals):
                contested |= {key, other}

    keepers = {}
    for key, fitting in apertures.items():
        if key in contested:
            continue
        # One aperture, one printed size: the members cannot disagree on the value, only on which frame line was read.
        pool = [g for g in fitting if g.published_area_m2 is not None] or fitting
        keepers[key] = min(pool, key=lambda g: (round(min(error(g, f) for f in g.figures_mm), 3), g.opening_id))

    votes: dict[int, set] = {}
    for key, keeper in keepers.items():
        places = {i for g in apertures[key] for i in fits(g)}
        if len(keeper.figures_mm) == 2 and len(places) == 1:
            votes.setdefault(next(iter(places)), set()).add(keeper.figures_mm)
    position = next(iter(votes)) if len(votes) == 1 and len(next(iter(votes.values()))) >= MIN_SCALE_FIGURES else None

    def axes(gap, places, basis):
        if len(gap.figures_mm) == 1:
            return dict(width_mm=gap.figures_mm[0], width_basis=basis) if places else {}
        if len(places) == 2 and gap.figures_mm[0] == gap.figures_mm[1]:
            places = {0}                                 # a square opening: both figures are the same length
        if len(places) != 1:                             # both figures fit, or neither: only the sheet's order can tell
            if position is None:
                return {}
            places, basis = {position}, WIDTH_FROM_SHEET_ORDER
        i = next(iter(places))
        return dict(width_mm=gap.figures_mm[i], height_mm=gap.figures_mm[1 - i], width_basis=basis)

    for key, members in labels.items():
        if key in contested:
            for gap in members:
                record(gap, CONTESTED)
            continue
        keeper = keepers.get(key)
        if keeper is None:
            published = [g for g in members if g.published_area_m2 is not None]
            for gap in members:
                # the printed area stays; its axes follow the sheet's own order when only one record claims the label
                record(gap, SIZE_UNCONFIRMED, **(axes(gap, set(), WIDTH_FROM_SHEET_ORDER)
                                                 if published == [gap] and len(gap.figures_mm) == 2 else {}))
            continue
        fitting = {g.opening_id for g in apertures[key]}
        for gap in members:
            if gap is keeper:
                record(gap, MEASURED, **axes(gap, {i for g in apertures[key] for i in fits(g)}, WIDTH_FROM_GAP))
            else:
                record(gap, REPEAT if gap.opening_id in fitting else OTHER_GAP, measured_by=keeper.opening_id,
                       # an area is withdrawn only when the record that really measures the size carries it
                       withdraw_area=gap.published_area_m2 is not None and keeper.published_area_m2 is not None)
    return position


def collect_opening_gaps(claim, source_bytes: bytes, *, source_native_finish_text_shadow: bool = False
                         ) -> tuple[tuple[OpeningGap, ...], tuple[PrintedLabel, ...]]:
    """Re-read the original page(s) of a finished claim: each record's drawn gap and the printed label it owns, and
    every printed opening size on those pages.

    Fails closed (ValueError) when the original does not reproduce the claim's own observations."""
    from hashlib import sha256

    from pb_live_physical_net_wall_integration import LIVE_PHYSICAL_NET_WALL_SOURCE_PRODUCER_VERSION
    from pb_opening_label_dimension_authority import OpeningLabelDimensionProducer, _semantic_kind
    from pb_physical_opening_authority import _aperture_corners, _structure_frame
    from pb_source_observation_authority import ObservationSelector
    from pb_source_visibility_authority import SourceVisibilityProducer

    openings = tuple(claim.canonical_openings)
    if not openings:
        return (), ()
    digest = sha256(source_bytes).hexdigest()
    roots = {(o.document_id, o.revision_id, o.source_sha256) for o in openings}
    if len(roots) != 1 or next(iter(roots))[2] != digest:
        raise ValueError("opening reconciliation needs the claim's own original")
    areas = {}
    for quantity in claim.opening_quantity_evidence:
        if not quantity.abstained and len(quantity.input_entity_ids) == 1:
            areas[quantity.input_entity_ids[0]] = float(quantity.value)
    document_id, revision_id, _sha = next(iter(roots))
    gaps, printed = [], []
    for page_id in sorted({str(o.page_id) for o in openings}):
        source = SourceVisibilityProducer(
            producer_method="live-physical-net-wall",
            producer_version=LIVE_PHYSICAL_NET_WALL_SOURCE_PRODUCER_VERSION,
            source_native_finish_text_shadow=source_native_finish_text_shadow)
        published = source.ingest_native_pdf_bytes(
            document_id=document_id, source_bytes=source_bytes,
            source_locator="memory://opening-aperture-reconciliation.pdf", page_ids=(page_id,))
        if published.revision.revision_id != revision_id:
            raise ValueError("original revision not reproduced")
        physical = source.physical_opening_authority()
        labels = OpeningLabelDimensionProducer.from_source_visibility_producer(source)
        records = None
        for opening in (o for o in openings if str(o.page_id) == page_id):
            selector = ObservationSelector(
                document_id=document_id, revision_id=revision_id, source_sha256=digest,
                snapshot_id=published.snapshot.snapshot_id, observation_id=opening.representative_observation_id)
            proof = physical.prove_existence(selector)
            if proof.existence_record is None or proof.existence_record.record_id != opening.physical_opening_id:
                continue                                 # e.g. a raster record this native re-read cannot prove again
            if records is None:
                rows, failures = physical._visible_snapshot_records(proof.source_observation)
                if failures:
                    raise ValueError("original observations could not be verified")
                records = {str(r.observation_id): r for r in rows}
                for line in labels._trusted_text_lines_for_opening(proof.existence_record):
                    if _semantic_kind(line.text) is not None:
                        printed.append(PrintedLabel(page_id, tuple(sorted(line.observation_ids)), line.text,
                                                    _semantic_kind(line.text)))
            frame = _structure_frame(tuple(map(str, proof.existence_record.source_observation_ids)), records)
            if frame is None:
                continue                                 # a framed-box record has no jamb-to-jamb gap to compare
            evidence = labels.publish_scope(selector).evidence
            words = () if evidence is None else tuple(sorted(evidence.source_text_observation_ids))
            if not set(words) <= set(opening.evidence_ids):
                raise ValueError("printed label differs from the one the claim owns")
            corners = _aperture_corners(frame)
            xs, ys = [p[0] for p in corners], [p[1] for p in corners]
            gaps.append(OpeningGap(
                opening_id=opening.canonical_opening_id,
                scope_key=f"{document_id}|{revision_id}|{page_id}|{opening.viewport_id}",
                along=(float(frame.gap_start), float(frame.gap_end)),
                box=(min(xs), min(ys), max(xs), max(ys)),
                label_key=words,
                figures_mm=() if evidence is None else tuple(float(v) for v in evidence.dimension_values_mm),
                label_text="" if evidence is None else str(evidence.raw_text),
                kind=opening.opening_kind,
                published_area_m2=areas.get(opening.canonical_opening_id)))
    return tuple(gaps), tuple(printed)


def apply_opening_reconciliation(claim, reconciliation: OpeningReconciliation, *, publish_dimensions: bool = True):
    """Opt-in: withdraw repeated areas and, with ``publish_dimensions``, give each kept figured opening its proven
    width and height. Without it every kept area and opening stays byte for byte what it was.

    Every canonical opening stays in the claim. Areas and axes are re-issued by the existing publishers, so the
    existing seals check them unchanged. A claim whose areas come from two source snapshots is returned unchanged."""
    from pb_live_opening_area_quantity_publication import _opening_quantity
    from pb_live_opening_metric_dimensions_quantity_publication import publish_live_opening_dimension_quantities
    from pb_live_physical_opening_void_composition import LivePhysicalOpeningVoidComposition

    if type(reconciliation) is not OpeningReconciliation:
        raise TypeError("a reconciliation issued by this module is required")
    if len({o.snapshot_id for o in claim.canonical_openings}) != 1 or claim.opening_count_quantity_evidence:
        return claim
    verdicts = reconciliation.by_id()
    scales = {s.scope_key: s for s in reconciliation.scales}
    openings, changed = [], set()
    for opening in claim.canonical_openings:
        verdict = verdicts.get(opening.canonical_opening_id)
        if (publish_dimensions and verdict is not None and not verdict.withdraw_area and verdict.published_area_m2 is not None
                and opening.area_basis == "figured_opening_label" and opening.width_m is None and opening.height_m is None
                and verdict.width_mm and verdict.height_mm
                and math.isclose(verdict.width_mm * verdict.height_mm / 1e6, opening.area_m2, rel_tol=0, abs_tol=0.005)):
            scope = f"{opening.document_id}|{opening.revision_id}|{opening.page_id}|{opening.viewport_id}"
            receipts = [stable_contract_id(f"opening_label_{axis}_axis", {
                "opening": opening.canonical_opening_id, "label": opening.figured_area_record_id, "value_mm": value,
                "basis": verdict.width_basis, "scale_witnesses": scales[scope].witness_ids}, digest_chars=32)
                for axis, value in (("width", verdict.width_mm), ("height", verdict.height_mm))]
            opening = replace(
                opening, width_m=verdict.width_mm / 1000.0, height_m=verdict.height_mm / 1000.0,
                width_record_id=receipts[0], height_record_id=receipts[1],
                evidence_ids=tuple(sorted({*opening.evidence_ids, *receipts})))
            changed.add(opening.canonical_opening_id)
        openings.append(opening)
    by_id = {o.canonical_opening_id: o for o in openings}
    kept = []
    for quantity in claim.opening_quantity_evidence:
        ids = quantity.input_entity_ids
        verdict = verdicts.get(ids[0]) if len(ids) == 1 else None
        if verdict is not None and verdict.withdraw_area:
            continue
        kept.append(_opening_quantity(by_id[ids[0]]) if len(ids) == 1 and ids[0] in changed else quantity)
    if not changed:
        return replace(claim, opening_quantity_evidence=tuple(kept))
    if any(q is None for q in kept):
        raise ValueError("a kept opening lost its area")
    composition = LivePhysicalOpeningVoidComposition(
        revision_id=claim.canonical_openings[0].revision_id, status=EvidenceResolutionStatus.CORROBORATED,
        reason_codes=(), traces=(), physical_opening_void_authorities={}, void_selectors={},
        canonical_openings=tuple(openings))
    dimensions = tuple(q for q in publish_live_opening_dimension_quantities(composition)
                       if q.input_entity_ids[0] in changed)
    return replace(claim, canonical_openings=tuple(openings), opening_quantity_evidence=tuple(kept),
                   opening_dimension_quantity_evidence=tuple(sorted(
                       (*claim.opening_dimension_quantity_evidence, *dimensions), key=lambda q: q.quantity_id)))
