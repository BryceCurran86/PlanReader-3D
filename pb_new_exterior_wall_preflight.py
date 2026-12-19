"""Source-native OUTER painted wall preflight; no image hull or site rectangle.

This stage runs before doorway / internal-wall tracing. A source-painted
closed perimeter can be a *candidate*, not a physical building wall until
source role and opening ownership are independently verified. Nothing issues
quantities and no guessed envelope filters inner walls.
"""
from __future__ import annotations

import math
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from typing import Any

from shapely.geometry import Polygon, box
from shapely.ops import unary_union

from pb_layered_wall_doorway_room_ring_shadow import (
    _collect_dark_painted_source_wall_strips,
    _collect_strips,
    _source_wall_ink_candidate_drawings,
)
from pb_new_wall_graph_diagnostic import (
    NativeWallGraphDiagnostic,
    inspect_native_wall_graph,
)
from pb_next_wall_ring_preview import (
    _as_viewports,
    _bbox_intersects,
    _clip_drawings,
    _collect_cavity_multi_face_strips,
    _collect_monotonic_source_stroke_pairs,
    _collect_source_heavy_stroke_strips,
    _collect_source_wide_face_pairs,
)
from pb_source_garage_door_footprint_continuity import (
    GarageDoorFootprintBridge,
    detect_exterior_garage_door_footprint_bridges,
)
from pb_source_neutral_wall_seam_continuity import (
    SourceNeutralWallSeam,
    detect_source_neutral_wall_seams,
)
from pb_source_shared_dwelling_envelope_shadow import (
    CandidateSharedBuildingDivider,
    closed_loop_uses_interior_dwelling_divider,
    detect_native_shared_dwelling_dividers,
)
from pb_source_sliding_door_footprint_continuity import (
    ExteriorSlidingDoorFootprintBridge,
    detect_exterior_sliding_door_footprint_bridges,
)
from pb_source_wall_joint_paint_continuity import (
    SourceWallJointPaint,
    detect_source_wall_joint_paint,
)
from pb_source_swing_door_footprint_continuity import (
    ExteriorSwingDoorFootprintBridge,
    detect_exterior_swing_door_footprint_bridges,
)
from pb_source_unbounded_building_face_walk_shadow import (
    CONTACT_PT,
    OutsideFacingBuildingWalk,
    walk_source_unbounded_building_face,
)
from pb_source_wall_endpoint_aperture_review_shadow import (
    OriginalSourceWallEndpointAudit,
    reconcile_original_wall_ink_endpoints_with_hosted_apertures,
)
from pb_source_shopfront_glazing_continuity import (
    FramedShopfrontAssembly, detect_exterior_shopfront_glazing_bridges,
)
from pb_source_window_footprint_continuity import (
    WindowFootprintBridge,
    detect_exterior_window_footprint_bridges,
)


@dataclass(frozen=True)
class OutsideWallBandReview:
    """One actual source band, not a deduplicated or truncated path sample."""

    band_index: int
    primary_native_path_id: int
    native_path_ids: tuple[int, ...]
    bounds_pdf_pts: tuple[float, float, float, float]
    existing_source_role: str
    existing_source_role_reason: str
    disposition: str

    def to_dict(self) -> dict[str, Any]:
        return {
            "band_index": self.band_index,
            "primary_native_path_id": self.primary_native_path_id,
            "native_path_ids": list(self.native_path_ids),
            "bounds_pdf_pts": list(self.bounds_pdf_pts),
            "existing_source_role": self.existing_source_role,
            "existing_source_role_reason": self.existing_source_role_reason,
            "disposition": self.disposition,
            "physical_wall_authenticated": False,
            "measurement_authorized": False,
        }


def _outside_wall_band_census(
    bands: Sequence[Any],
    drawings: Sequence[Mapping[str, Any] | object],
    source_words: Sequence[Any],
    *,
    disposition: str,
) -> tuple[OutsideWallBandReview, ...]:
    """Expose every residual band for review; never use this ledger to drop ink.

    Separate bands can share an owner, and composite bands can have several
    owners. Preserve each record and every local native path index.
    """
    from pb_source_outer_house_continuity_shadow import classify_outside_envelope_role

    rows = []
    for index, band in enumerate(bands):
        role, reason = classify_outside_envelope_role(band, drawings, source_words)
        rows.append(OutsideWallBandReview(
            band_index=index,
            primary_native_path_id=int(band.path_index),
            native_path_ids=tuple(sorted({int(v) for v in band.native_path_indices()})),
            bounds_pdf_pts=tuple(float(v) for v in band.polygon.bounds),
            existing_source_role=role,
            existing_source_role_reason=reason,
            disposition=disposition,
        ))
    return tuple(rows)


@dataclass(frozen=True)
class SourceNativeOuterWallAttempt:
    status: str
    reason: str
    polygon_pdf_pts: tuple[tuple[float, float], ...] = ()
    source_wall_path_ids: tuple[int, ...] = ()
    physical_wall_authenticated: bool = False
    internal_wall_filter_authorized: bool = False
    measurement_authorized: bool = False
    source_wall_band_count: int = 0
    source_stroke_pair_band_count: int = 0
    source_heavy_stroke_band_count: int = 0
    source_cavity_multi_face_band_count: int = 0
    source_wide_face_pair_band_count: int = 0
    source_wall_path_count: int = 0
    graph: NativeWallGraphDiagnostic = field(default_factory=NativeWallGraphDiagnostic)
    window_footprint_bridges: tuple[WindowFootprintBridge, ...] = ()
    garage_door_footprint_bridges: tuple[GarageDoorFootprintBridge, ...] = ()
    swing_door_footprint_bridges: tuple[ExteriorSwingDoorFootprintBridge, ...] = ()
    sliding_door_footprint_bridges: tuple[ExteriorSlidingDoorFootprintBridge, ...] = ()
    rejected_candidate_bbox_pdf_pts: tuple[float, float, float, float] | None = None
    diagnostic_closed_wall_loop_count: int = 0
    diagnostic_rejected_loop_bbox_pdf_pts: tuple[float, float, float, float] | None = None
    diagnostic_wall_bands_outside_loop: int = 0
    diagnostic_outside_source_path_sample: tuple[int, ...] = ()
    neutral_wall_seams: tuple[SourceNeutralWallSeam, ...] = ()
    viewport_pdf_pts: tuple[tuple[float, float, float, float], ...] | None = None
    # One connected BUILDING may contain two (or more) DWELLINGS. Never
    # misclassify an annotated internal PARTY wall as outside envelope.
    shared_dwelling_divider_candidates: tuple[CandidateSharedBuildingDivider, ...] = ()
    diagnostic_party_wall_bounded_unit_loops: int = 0
    source_outside_face_walk: OutsideFacingBuildingWalk | None = None
    source_wall_endpoint_aperture_review: OriginalSourceWallEndpointAudit = field(
        default_factory=OriginalSourceWallEndpointAudit
    )
    # Native non-rectangular wall paint admitted to the TOPOLOGY union only
    # (off unless admit_wall_joint_paint is True). Never a bar or a quantity.
    source_wall_joint_paint: tuple[SourceWallJointPaint, ...] = ()
    # Review-only closed component; never substitute for the accepted footprint.
    diagnostic_unsealed_ring_pdf_pts: tuple[tuple[float, float], ...] = ()
    # Why ink outside a closed perimeter was, or was not, accepted as detached and unnamed.
    outside_ink_acceptance_reason: str = ""
    framed_shopfront_assemblies: tuple[FramedShopfrontAssembly, ...] = ()
    diagnostic_outside_wall_band_census: tuple[OutsideWallBandReview, ...] = ()


def _independent_outside_nonwall_audit_complete(
    walk: Any, outer: Polygon, *, outside_band_count: int,
    party_divider_count: int,
) -> bool:
    """Only complete ORIGINAL source-negative receipts bypass legacy veto.

    Comparing a candidate polygon to its own tracing walker is insufficient.
    The walker must have audited every actual outside band with native ink,
    source-local role evidence and no unresolved structural wall candidate.
    Never authenticates the physical wall or authorizes a quantity.
    """
    if not party_divider_count or walk is None:
        return False
    if (
        getattr(walk, "status", None) != "CANDIDATE"
        or not getattr(walk, "source_outside_role_audit_applied", False)
        or getattr(walk, "other_source_wall_band_count", None) != 0
        or getattr(walk, "source_outside_band_count_before_role_audit", None)
           != outside_band_count
        or getattr(walk, "source_proven_nonwall_band_count", None)
           != outside_band_count
        or len(getattr(walk, "outer_wall_native_path_ids", ()) or ()) < 4
    ):
        return False
    try:
        other = Polygon(walk.clockwise_pdf_pts)
        return bool(
            outer.is_valid and other.is_valid
            and not outer.is_empty and not other.is_empty
            and outer.equals_exact(other, tolerance=CONTACT_PT)
        )
    except (TypeError, ValueError, AttributeError):
        return False


# Two native wall bands that the drawing abuts but leaves a sub-millimetre
# hairline between (a CAD junction seam, not an aperture) are joined for
# topology only. This is far below any opening and is not the 2.5 pt snap.
HAIRLINE_SEAM_PT = 0.5


def _hairline_wall_seams(bars: Sequence[Any]) -> list[Any]:
    from shapely.strtree import STRtree

    polys = [bar.polygon for bar in bars]
    if len(polys) < 2:
        return []
    tree = STRtree(polys)
    seams = []
    for i, a in enumerate(polys):
        for j in tree.query(a.buffer(HAIRLINE_SEAM_PT)):
            j = int(j)
            if j <= i:
                continue
            b = polys[j]
            d = a.distance(b)
            if 0.0 < d <= HAIRLINE_SEAM_PT:
                r = d + CONTACT_PT
                lens = a.buffer(r, join_style=2).intersection(b.buffer(r, join_style=2))
                if not lens.is_empty:
                    seams.append(lens)
    return seams


# Detached minor site ink: kerbs, wheel stops, bollards and line marking drawn
# with the same stroke style as building walls. A contact component is proven
# site ink only with a POSITIVE native witness (a printed site term, or a code
# beside it that the page legend defines as a site element) and only when it
# never touches the candidate loop and its convex hull is a tiny fraction of
# the envelope. Everything else, including unlabelled or ambiguous ink, still
# abstains.
DETACHED_SITE_MAX_HULL_FRACTION = 0.01


def _band_thickness(shape: Any) -> float:
    """The short side of a shape's minimum rotated rectangle (orientation free)."""
    try:
        rect = shape.minimum_rotated_rectangle
        coords = list(rect.exterior.coords)
    except Exception:
        return 0.0
    if len(coords) < 4:
        return 0.0
    sides = [math.dist(coords[k], coords[k + 1]) for k in range(min(4, len(coords) - 1))]
    return float(min(sides)) if sides else 0.0


def _ring_band_thickness(ring: Any) -> float:
    """Mean band thickness of a walled loop: twice its area over its total
    boundary length (outer plus inner rings). Orientation free."""
    try:
        length = float(ring.exterior.length) + sum(float(r.length) for r in ring.interiors)
    except Exception:
        return 0.0
    return 2.0 * float(ring.area) / length if length > 0 else 0.0


def _detached_minor_site_bars(
    outer: Any,
    outside_bars: Sequence[Any],
    drawings: Sequence[Mapping[str, Any] | object] = (),
    source_words: Sequence[Mapping[str, Any] | Sequence[Any]] = (),
    paint_drawings: Sequence[Mapping[str, Any] | object] = (),
) -> set[int]:
    """Return ``id()`` of outside bars proven detached minor site ink.

    Every member must be unlabelled site ink: no overlapping house/room name
    and no authenticated source wall identity (those keep today's ABSTAIN,
    whatever their size).

    A component with no term beside it may inherit the witness of a named
    site element only through the source's own paint: it borders a chromatic
    fill of exactly the colour that borders a witnessed site component, and
    that colour borders nothing of the candidate building loop. A component
    with a structural or room term beside it never inherits.
    """
    from pb_source_outer_house_continuity_shadow import (
        _is_house_name,
        _overlapping_names,
        _word_records,
        classify_outside_envelope_role,
    )

    from pb_source_site_element_witness import legend_definitions, site_element_witness

    records = _word_records(source_words)
    definitions = legend_definitions(source_words)

    def unlabelled_site_ink(bar: Any) -> bool:
        if any(_is_house_name(name) for name in _overlapping_names(bar, records)):
            return False
        _role, reason = classify_outside_envelope_role(bar, drawings, source_words)
        return reason in {
            "outside_structural_ink_not_droppable",
            "source_exclusion_site_roof_hatch_title_green",
            "source_named_compact_post_not_wall",
        }

    bars = [
        bar for bar in outside_bars
        if getattr(bar, "polygon", None) is not None and not bar.polygon.is_empty
    ]
    if not bars or outer is None or outer.is_empty:
        return set()
    envelope = Polygon(outer.exterior)
    if envelope.is_empty or envelope.area <= 0:
        return set()
    loop_zone = outer.buffer(CONTACT_PT, join_style=2)
    grown = [bar.polygon.buffer(CONTACT_PT, join_style=2) for bar in bars]
    parent = list(range(len(bars)))

    def find(i: int) -> int:
        while parent[i] != i:
            parent[i] = parent[parent[i]]
            i = parent[i]
        return i

    from shapely.strtree import STRtree
    tree = STRtree(grown)
    for i, geom in enumerate(grown):
        for j in tree.query(geom, predicate="intersects"):
            a, b = find(i), find(int(j))
            if a != b:
                parent[max(a, b)] = min(a, b)
    groups: dict[int, list[int]] = {}
    for i in range(len(bars)):
        groups.setdefault(find(i), []).append(i)
    limit = DETACHED_SITE_MAX_HULL_FRACTION * float(envelope.area)
    proven: set[int] = set()
    unnamed: list[tuple[Any, list[int]]] = []
    witnessed_zones: list[Any] = []
    loop_band = _ring_band_thickness(outer)
    for members in groups.values():
        comp = unary_union([grown[i] for i in members])
        if comp.intersects(loop_zone):
            continue
        # Near-touch is attachment: a band stopping short of the loop by no more
        # than one wall band (the loop's own or the component's, measured on
        # rotated rectangles so the plan's orientation never matters) is a wall
        # drafted against the building with a seam or tolerance gap, not
        # detached site ink.
        raw = unary_union([bars[i].polygon for i in members])
        near = max(loop_band, min(_band_thickness(bars[i].polygon) for i in members))
        if float(raw.distance(outer)) <= near:
            continue
        if not all(unlabelled_site_ink(bars[i]) for i in members):
            continue
        if float(comp.convex_hull.area) > limit:
            continue
        # A component that encloses a space wider than its own band is a
        # structure (a bin store, a meter hut, a shed), whatever is printed
        # beside it. It is never site ink and never inherits site paint.
        if _has_room_sized_void(unary_union([bars[i].polygon for i in members]),
                                [bars[i] for i in members]):
            continue
        # Size and detachment are never enough: the source itself must name
        # the component a site element (term or legend-resolved code), with
        # no structural/room term beside it.
        witnessed, reason = site_element_witness(comp, source_words, definitions)
        if witnessed:
            proven.update(id(bars[i]) for i in members)
            witnessed_zones.append(comp)
        elif reason == "no_native_site_element_witness":
            unnamed.append((comp, members))
    if unnamed and witnessed_zones and paint_drawings:
        fills = _chromatic_fills(paint_drawings)
        site_paint = {colour for colour, rect in fills if any(z.intersects(rect) for z in witnessed_zones)}
        # A paint used mainly on the building itself is not a site code: drop
        # any colour with more than half its painted area inside the envelope.
        total: dict[tuple[float, ...], float] = {}
        inside: dict[tuple[float, ...], float] = {}
        for colour, shape in fills:
            if colour in site_paint:
                total[colour] = total.get(colour, 0.0) + float(shape.area)
                inside[colour] = inside.get(colour, 0.0) + float(envelope.intersection(shape).area)
        site_paint = {c for c in site_paint if total.get(c, 0.0) > 0 and inside.get(c, 0.0) <= 0.5 * total[c]}
        for comp, members in unnamed:
            if any(colour in site_paint and comp.intersects(rect) for colour, rect in fills):
                proven.update(id(bars[i]) for i in members)
    return proven


DASH_RUN_MIN_PIECES = 4
DASH_RUN_MAX_GAP_PT = 20.0
DASH_RUN_MIN_GAP_PT = 0.3
DASH_RUN_MAX_SPREAD = 1.6
DASH_COLLINEAR_PT = 0.05
DASH_PARALLEL_SIN = math.sin(math.radians(0.5))


def _stroke_line_items(drawing: Mapping[str, Any] | object) -> list[tuple[tuple[float, float], tuple[float, float]]]:
    get = drawing.get if isinstance(drawing, Mapping) else (lambda key: getattr(drawing, key, None))
    if get("color") is None or get("fill") is not None:
        return []
    out = []
    for item in get("items") or ():
        try:
            if item[0] != "l":
                continue
            a, b = (float(item[1].x), float(item[1].y)), (float(item[2].x), float(item[2].y))
        except (AttributeError, IndexError, TypeError, ValueError):
            continue
        if math.isfinite(sum(a + b)) and math.hypot(b[0] - a[0], b[1] - a[1]) > 0.0:
            out.append((a, b))
    return out


def _native_dash_pattern(drawing: Mapping[str, Any] | object) -> bool:
    get = drawing.get if isinstance(drawing, Mapping) else (lambda key: getattr(drawing, key, None))
    dashes = str(get("dashes") or "").strip()
    return bool(dashes) and not dashes.startswith("[]")


def _line_frame(a: tuple[float, float], b: tuple[float, float]) -> tuple[tuple[float, float], tuple[float, float], float, float, float]:
    """(unit direction, unit normal, offset, lo, hi) with a canonical direction."""
    dx, dy = b[0] - a[0], b[1] - a[1]
    length = math.hypot(dx, dy)
    ux, uy = dx / length, dy / length
    if ux < -1e-9 or (abs(ux) <= 1e-9 and uy < 0):
        ux, uy = -ux, -uy
    nx, ny = -uy, ux
    pa, pb = a[0] * ux + a[1] * uy, b[0] * ux + b[1] * uy
    return (ux, uy), (nx, ny), a[0] * nx + a[1] * ny, min(pa, pb), max(pa, pb)


def _dashed_annotation_pairing_bars(
    outer: Any,
    outside_bars: Sequence[Any],
    drawings: Sequence[Mapping[str, Any] | object],
    source_words: Sequence[Mapping[str, Any] | Sequence[Any]] = (),
) -> set[int]:
    """Return ``id()`` of outside bars that are a dash of an annotation outline paired with a solid line.

    A stroke-pair "bar" can be a drafting coincidence: one dash of a dashed
    review/annotation outline running beside an unrelated solid line. That is
    not a wall band. A bar is proven such a pairing only when every
    proposition holds in the native source:

    - one face is a single stroked dash piece of a dashed run: a native dash
      pattern, or at least ``DASH_RUN_MIN_PIECES`` collinear pieces of the same
      stroke with consistent gaps (largest/smallest gap within
      ``DASH_RUN_MAX_SPREAD``);
    - the bar spans that dash piece only, ending where the dash ends;
    - the other face is an undashed stroke that continues straight across the
      dash's neighbouring gaps, so the "band" has no second face there;
    - printed text sits inside the outline: within the run's span, on the side
      of the run away from the solid partner.

    Two dashed faces (a hidden or overhead wall), a dashed outline with no
    text, a bar longer than its dash, a bar touching the candidate loop or
    under a house/room name keep today's ABSTAIN. Size is never used.
    """
    from pb_source_outer_house_continuity_shadow import (
        _is_house_name,
        _overlapping_names,
        _word_records,
    )

    records = _word_records(source_words)
    bars = [bar for bar in outside_bars if getattr(bar, "polygon", None) is not None and not bar.polygon.is_empty]
    if not records or not bars or outer is None or outer.is_empty:
        return set()
    loop_zone = outer.buffer(CONTACT_PT, join_style=2)

    # Collinear single-stroke pieces, keyed by stroke and quantized line.
    lines: dict[tuple[Any, ...], list[tuple[float, float, int, float]]] = {}
    for index, drawing in enumerate(drawings):
        items = _stroke_line_items(drawing)
        if len(items) != 1:
            continue
        get = drawing.get if isinstance(drawing, Mapping) else (lambda key, d=drawing: getattr(d, key, None))
        (ux, uy), _n, offset, lo, hi = _line_frame(*items[0])
        try:
            style = (tuple(round(float(c), 3) for c in get("color")), round(float(get("width") or 0.0), 3))
        except (TypeError, ValueError):
            continue
        key = style + (round(math.degrees(math.atan2(uy, ux)) * 2.0) / 2.0, round(offset * 10.0))
        lines.setdefault(key, []).append((lo, hi, index, offset))

    def dash_run(index: int) -> tuple[float, float, float, float, float] | None:
        """(run lo, run hi, gap before, gap after, offset) of the dashed run holding piece ``index``."""
        drawing = drawings[index]
        items = _stroke_line_items(drawing)
        if len(items) != 1:
            return None
        get = drawing.get if isinstance(drawing, Mapping) else (lambda key: getattr(drawing, key, None))
        (ux, uy), _n, offset, lo, hi = _line_frame(*items[0])
        if _native_dash_pattern(drawing):
            # The gaps are inside this one native path, so its whole length is the run.
            return lo, hi, math.inf, math.inf, offset
        try:
            style = (tuple(round(float(c), 3) for c in get("color")), round(float(get("width") or 0.0), 3))
        except (TypeError, ValueError):
            return None
        angle = round(math.degrees(math.atan2(uy, ux)) * 2.0) / 2.0
        pieces = []
        for shift in (-1, 0, 1):
            for piece in lines.get(style + (angle, round(offset * 10.0) + shift), ()):
                if abs(piece[3] - offset) <= DASH_COLLINEAR_PT:
                    pieces.append(piece)
        pieces = sorted(set(pieces))
        at = next((i for i, piece in enumerate(pieces) if piece[2] == index), None)
        if at is None:
            return None

        def gap(i: int) -> float | None:
            g = pieces[i + 1][0] - pieces[i][1]
            return g if DASH_RUN_MIN_GAP_PT < g <= DASH_RUN_MAX_GAP_PT else None

        first = at
        while first > 0 and gap(first - 1) is not None:
            first -= 1
        last = at
        while last < len(pieces) - 1 and gap(last) is not None:
            last += 1
        if last - first + 1 < DASH_RUN_MIN_PIECES:
            return None
        gaps = [gap(i) for i in range(first, last)]
        if max(gaps) > DASH_RUN_MAX_SPREAD * min(gaps):
            return None
        inner = [pieces[i][1] - pieces[i][0] for i in range(first + 1, last)]
        if inner and max(inner) > DASH_RUN_MAX_SPREAD * min(inner):
            return None
        before = gap(at - 1) if at > first else 0.0
        after = gap(at) if at < last else 0.0
        return pieces[first][0], pieces[last][1], before, after, offset

    proven: set[int] = set()
    for bar in bars:
        polygon = bar.polygon
        if polygon.intersects(loop_zone):
            continue
        if any(_is_house_name(name) for name in _overlapping_names(bar, records)):
            continue
        indices = tuple(getattr(bar, "path_indices", ()) or ()) or (getattr(bar, "path_index", None),)
        indices = tuple(i for i in indices if isinstance(i, int) and 0 <= i < len(drawings))
        for dash_index in indices:
            run = dash_run(dash_index)
            if run is None:
                continue
            run_lo, run_hi, before, after, dash_offset = run
            (dash_a, dash_b), = _stroke_line_items(drawings[dash_index])
            (ux, uy), (nx, ny), _o, lo, hi = _line_frame(dash_a, dash_b)
            along = [x * ux + y * uy for x, y in polygon.exterior.coords]
            if min(along) < lo - DASH_COLLINEAR_PT * 2 or max(along) > hi + DASH_COLLINEAR_PT * 2:
                continue
            across = [x * nx + y * ny for x, y in polygon.exterior.coords]
            width = max(across) - min(across)
            partner_offset = None
            for other in indices:
                if other == dash_index or _native_dash_pattern(drawings[other]) or dash_run(other) is not None:
                    continue
                for a, b in _stroke_line_items(drawings[other]):
                    (vx, vy), _m, offset, plo, phi = _line_frame(a, b)
                    if abs(vx * uy - vy * ux) > DASH_PARALLEL_SIN:
                        continue
                    separation = abs(offset - dash_offset)
                    if not (DASH_RUN_MIN_GAP_PT <= separation <= width + DASH_COLLINEAR_PT * 2):
                        continue
                    if math.isinf(before):
                        crosses = plo <= lo - DASH_COLLINEAR_PT and phi >= hi + DASH_COLLINEAR_PT
                    else:
                        crosses = (before or after) and plo <= lo - before - DASH_COLLINEAR_PT \
                            and phi >= hi + after + DASH_COLLINEAR_PT
                    if crosses:
                        partner_offset = offset
                        break
                if partner_offset is not None:
                    break
            if partner_offset is None:
                continue
            side = 1.0 if dash_offset > partner_offset else -1.0
            depth = run_hi - run_lo
            for _text, (x0, y0, x1, y1) in records:
                cx, cy = (x0 + x1) / 2.0, (y0 + y1) / 2.0
                t, n = cx * ux + cy * uy, (cx * nx + cy * ny - dash_offset) * side
                if run_lo <= t <= run_hi and 0.0 < n <= depth:
                    proven.add(id(bar))
                    break
            if id(bar) in proven:
                break
    return proven


SITE_PAINT_MIN_CHROMA = 0.2


def _chromatic_fills(drawings: Sequence[Mapping[str, Any] | object]) -> list[tuple[tuple[float, ...], Any]]:
    """(rounded fill colour, painted footprint) of every chromatic native fill.

    The footprint is the fill's own outline (its path points), so an L-shaped
    or diagonal kerb paint is not inflated to its bounding box. Neutral greys,
    black and white are poche, hatch and paper, never a paint code, so they
    are not considered."""
    from shapely.geometry import MultiPoint, box

    out = []
    for drawing in drawings:
        get = drawing.get if isinstance(drawing, Mapping) else (lambda key: getattr(drawing, key, None))
        fill, rect = get("fill"), get("rect")
        if not fill or rect is None or len(fill) < 3:
            continue
        try:
            colour = tuple(round(float(c), 2) for c in fill[:3])
            x0, y0, x1, y1 = (float(v) for v in tuple(rect)[:4])
        except (TypeError, ValueError):
            continue
        if max(colour) - min(colour) < SITE_PAINT_MIN_CHROMA:
            continue
        points = []
        for item in get("items") or ():
            try:
                kind = item[0]
                if kind == "l":
                    points += [item[1], item[2]]
                elif kind == "c":
                    points += [item[1], item[2], item[3], item[4]]
                elif kind == "re":
                    r = item[1]
                    points += [(r.x0, r.y0), (r.x1, r.y0), (r.x1, r.y1), (r.x0, r.y1)]
                elif kind == "qu":
                    q = item[1]
                    points += [q.ul, q.ur, q.lr, q.ll]
            except (AttributeError, IndexError, TypeError):
                continue
        try:
            coords = [(float(p[0]), float(p[1])) for p in points]
        except (TypeError, ValueError, IndexError):
            coords = []
        shape = None
        if len(coords) >= 3:
            from shapely.geometry import Polygon as _Polygon
            shape = _Polygon(coords)
            if not shape.is_valid:
                shape = shape.buffer(0)
            if shape.is_empty or shape.area <= 0:
                shape = MultiPoint(coords).convex_hull
        if shape is None or shape.is_empty:
            shape = box(min(x0, x1), min(y0, y1), max(x0, x1), max(y0, y1))
        out.append((colour, shape))
    return out


def _has_room_sized_void(union: Any, bars: Sequence[Any]) -> bool:
    """True when some enclosed void is wider than a wall band (not a pinhole)."""
    from shapely.ops import polylabel

    thick = sorted(
        2.0 * bar.polygon.area / bar.polygon.length
        for bar in bars
        if getattr(bar, "polygon", None) is not None and bar.polygon.length > 0
    )
    band = thick[len(thick) // 2] if thick else 0.0
    parts = list(union.geoms) if hasattr(union, "geoms") else [union]
    for part in parts:
        for ring in getattr(part, "interiors", ()):
            hole = Polygon(ring)
            if not hole.is_valid or hole.is_empty:
                continue
            centre = polylabel(hole, tolerance=max(0.05, 0.1 * band))
            if hole.exterior.distance(centre) > band:
                return True
    return False


def _unique_enclosing_closed_component(closed: Sequence[Polygon]) -> Polygon | None:
    """Select an actual closed painted exterior, not an unrelated inner loop.

    Detached enclosed internal partitions can contribute additional closed
    components. Only a source-painted component whose own exterior contains
    every other closed component qualifies. Never union, hull or bridge the
    candidates; separate wings and competing envelopes remain unresolved.
    """
    if len(closed) == 1:
        return closed[0]
    if not closed:
        return None
    ranked = sorted(closed, key=lambda part: Polygon(part.exterior).area, reverse=True)
    candidate = ranked[0]
    envelope = Polygon(candidate.exterior)
    if not envelope.is_valid or envelope.is_empty:
        return None
    if any(
        not envelope.covers(part)
        or envelope.equals(Polygon(part.exterior))
        for part in ranked[1:]
    ):
        return None
    return candidate


def _scoped_short_door_host_paint(
    bridges: Sequence[Any],
    wall_ink: Sequence[Mapping[str, Any]],
    source_bar_paths: set[int],
    viewports: Sequence[tuple[float, float, float, float]] | None,
) -> tuple[Polygon, ...]:
    """Recover native jamb host bodies only inside the admitted aperture scope.

    The host must survive source filtering as dark native fill; an index
    alone is not evidence. The recovered rectangle is topology only.
    """
    indices = {
        path
        for bridge in bridges
        if viewports is None or any(
            _bbox_intersects(bridge.bounds_pdf_pts, vp) for vp in viewports
        )
        for path in (bridge.first_host_path_id, bridge.second_host_path_id)
        if type(path) is int and path not in source_bar_paths
    }
    paint = []
    for idx in sorted(indices):
        if not 0 <= idx < len(wall_ink):
            continue
        row = wall_ink[idx]
        if not isinstance(row, Mapping):
            continue
        fill = row.get("fill")
        rect = row.get("rect")
        try:
            if fill is None or len(fill) < 3 or any(
                not math.isfinite(float(v)) or not 0 <= float(v) < .3
                for v in fill[:3]
            ):
                continue
            bounds = tuple(float(v) for v in rect)
            if (len(bounds) != 4 or not all(math.isfinite(v) for v in bounds)
                    or bounds[0] >= bounds[2] or bounds[1] >= bounds[3]):
                continue
            if viewports is not None and not any(
                _bbox_intersects(bounds, vp) for vp in viewports
            ):
                continue
            paint.append(box(*bounds))
        except (TypeError, ValueError, OverflowError):
            continue
    return tuple(paint)


def attempt_source_native_outer_wall_first(
    drawings: Sequence[Mapping[str, Any]],
    *,
    baseline_source_drawings: Sequence[Mapping[str, Any]] | None = None,
    source_ink_already_scoped: bool = False,
    source_words: Sequence[Mapping[str, Any] | Sequence[Any]] = (),
    window_source_drawings: Sequence[Mapping[str, Any] | object] | None = None,
    source_page_index: int = -1,
    viewport_pdf_pts: tuple[float, float, float, float] | Sequence[tuple[float, float, float, float]] | None = None,
    admit_wall_joint_paint: bool = False,
) -> SourceNativeOuterWallAttempt:
    """Find one joined perimeter in *source wall fills*, NOT the sheet bbox.

    Only accepts a continuous source-painted wall band with an interior hole.
    Requires all other painted structural wall bands be contained inside the
    candidate. Ambiguous outer candidates and separate wings fail closed.
    This is deliberately stricter than a raster contour or concave hull.

    ``admit_wall_joint_paint`` (default False) also lets mitred or junction
    pieces of native wall paint into the topology union; see
    ``pb_source_wall_joint_paint_continuity``.
    """
    if type(source_ink_already_scoped) is not bool:
        raise ValueError("source_ink_already_scoped_must_be_bool")
    if type(admit_wall_joint_paint) is not bool:
        raise ValueError("admit_wall_joint_paint_must_be_bool")
    if type(source_page_index) is not int or source_page_index < -1:
        raise ValueError("source_page_index_invalid")
    viewports = _as_viewports(viewport_pdf_pts)
    if viewports is not None:
        drawings = _clip_drawings(drawings, viewports)
        if baseline_source_drawings is not None:
            baseline_source_drawings = _clip_drawings(baseline_source_drawings, viewports)
        if window_source_drawings is not None:
            window_source_drawings = _clip_drawings(window_source_drawings, viewports)
    # The preview already applies original source-negative paint hygiene.
    # Reapplying its original black-only mask here would silently discard
    # the newly recovered neutral-grey paths.
    wall_ink = (
        tuple(drawings)
        if source_ink_already_scoped
        else _source_wall_ink_candidate_drawings(drawings)[0]
    )
    strict_ink = None
    if baseline_source_drawings is not None:
        if len(baseline_source_drawings) != len(drawings):
            raise ValueError("source_pair_baseline_path_identity_length_mismatch")
        strict_ink = (
            tuple(baseline_source_drawings)
            if source_ink_already_scoped
            else _source_wall_ink_candidate_drawings(baseline_source_drawings)[0]
        )
    named, barrier_polygons = _collect_strips(wall_ink)
    dark = _collect_dark_painted_source_wall_strips(wall_ink)
    # Architectural walls can be two separate native ink strokes, not opaque
    # filled rectangles. The original preflight omitted them entirely.
    # Source paired faces are candidates, NEVER automatically physical walls.
    paired = _collect_monotonic_source_stroke_pairs(wall_ink, strict_ink)
    # Preserve native thick-line paint. Those source strokes are physical
    # wall candidates, not inferred or double-line approximations.
    thick = _collect_source_heavy_stroke_strips(wall_ink)
    cavity = _collect_cavity_multi_face_strips(wall_ink)
    wide_pairs = _collect_source_wide_face_pairs(wall_ink)
    bars = named + dark + paired + thick + cavity + wide_pairs
    unique_bars = {}
    for bar in bars:
        if bar.polygon is None or bar.polygon.is_empty or not bar.polygon.is_valid:
            continue
        key = (
            int(bar.path_index),
            *(round(float(v), 4) for v in bar.polygon.bounds),
        )
        unique_bars[key] = bar
    bars = list(unique_bars.values())
    if viewports is not None:
        bars = [
            bar for bar in bars
            if bar.polygon and not bar.polygon.is_empty
            and any(_bbox_intersects(bar.polygon.bounds, vp) for vp in viewports)
        ]
    graph = inspect_native_wall_graph(bars, source_drawings=wall_ink)
    # Windows are holes in wall paint but NOT holes in the exterior footprint.
    # The synthetic bridging solids below exist only in this topology union;
    # they are never emitted as wall, frame, length or customer quantities.
    opening_drawings = window_source_drawings if window_source_drawings is not None else wall_ink
    window_bridges = detect_exterior_window_footprint_bridges(
        opening_drawings, source_words, page_index=source_page_index, wall_bars=bars,
    ) if source_words else ()
    # Shopfront/curtain-wall runs have no wall fill beside each pane, so the
    # punched-window detector cannot host them; add them as window continuity.
    framed_shopfronts: list[FramedShopfrontAssembly] = []
    window_bridges = (*window_bridges, *detect_exterior_shopfront_glazing_bridges(
        opening_drawings, source_words, page_index=source_page_index, wall_bars=bars,
        framed_assemblies=framed_shopfronts,
    )) if source_words else window_bridges
    garage_bridges = detect_exterior_garage_door_footprint_bridges(
        opening_drawings, source_words, page_index=source_page_index,
    ) if source_words else ()
    swing_bridges = detect_exterior_swing_door_footprint_bridges(
        opening_drawings, source_words, page_index=source_page_index, wall_bars=bars,
    )
    sliding_bridges = detect_exterior_sliding_door_footprint_bridges(
        opening_drawings, source_words, page_index=source_page_index, wall_bars=bars,
    ) if source_words else ()
    seam_candidates = detect_source_neutral_wall_seams(
        opening_drawings, page_index=source_page_index,
    )
    party_dividers = (
        detect_native_shared_dwelling_dividers(
            opening_drawings,
            source_words,
            source_page_index=source_page_index,
        )
        if source_words
        else ()
    )
    source_bar_paths = {path for bar in bars for path in bar.native_path_indices()}
    # Compound frame topology requires the actual exterior host candidates,
    # not merely two native path ordinals. It remains separate from the
    # ordinary window/door inventory (the nested door belongs to its bay).
    shopfront_assemblies = tuple(
        a for a in framed_shopfronts
        if a.left_host_path_id in source_bar_paths
        and a.right_host_path_id in source_bar_paths
        and (viewports is None or any(
            v[0] <= a.bounds_pdf_pts[0] and v[1] <= a.bounds_pdf_pts[1]
            and v[2] >= a.bounds_pdf_pts[2] and v[3] >= a.bounds_pdf_pts[3]
            for v in viewports))
    )
    window_bridges = tuple(
        bridge for bridge in window_bridges
        if (
            (bridge.left_host_path_id in source_bar_paths and bridge.right_host_path_id in source_bar_paths)
            or (0 <= bridge.left_host_path_id < len(opening_drawings) and 0 <= bridge.right_host_path_id < len(opening_drawings))
        )
    )
    garage_bridges = tuple(
        bridge for bridge in garage_bridges
        if bridge.start_host_path_id in source_bar_paths
        and bridge.end_host_path_id in source_bar_paths
    )
    # The general wall-band collector can exclude legitimate short
    # jamb-side painted wall ends. A swing bridge already proves the two
    # native dark wall faces + their arc and separate caps. Require these
    # source faces to survive the wall-ink scope, but do NOT require a
    # commercial/measurement wall-strip issuer to have accepted them.
    swing_bridges = tuple(
        bridge for bridge in swing_bridges
        if (
            (bridge.first_host_path_id in source_bar_paths and bridge.second_host_path_id in source_bar_paths)
            or (0 <= bridge.first_host_path_id < len(opening_drawings) and 0 <= bridge.second_host_path_id < len(opening_drawings))
        )
    )
    sliding_bridges = tuple(
        bridge for bridge in sliding_bridges
        if (
            (bridge.first_host_path_id in source_bar_paths and bridge.second_host_path_id in source_bar_paths)
            or (0 <= bridge.first_host_path_id < len(opening_drawings) and 0 <= bridge.second_host_path_id < len(opening_drawings))
        )
    )
    # A native GREY wall infill is actual source paint, not a distance
    # snap. Preserve only when all its path owners survive the original
    # page source filter and remain on the same source wall layer.
    # Grey fills are not black wall bars; the source detector must prove
    # the independently hosted original black faces and same-layer grey seam.

    neutral_seams = tuple(
        seam for seam in seam_candidates
        if all(
            0 <= idx < len(wall_ink)
            and isinstance(wall_ink[idx], Mapping)
            and wall_ink[idx].get("fill") is not None
            and .3 < min(wall_ink[idx]["fill"][:3]) < .75
            and wall_ink[idx].get("layer") == opening_drawings[idx].get("layer")
            for idx in seam.neutral_fill_path_ids
        )
        # Short, source-painted black wall faces can be omitted by the
        # commercial wall-strip collector. The native seam detector has
        # already proved unique wall-layer/dark-host/full-grey-fill geometry;
        # require original source identity here, not a separate billable strip.
        and all(
            0 <= idx < len(wall_ink)
            and isinstance(wall_ink[idx], Mapping)
            and wall_ink[idx].get("fill") is not None
            and max(wall_ink[idx]["fill"][:3]) < .3
            and wall_ink[idx].get("layer") == opening_drawings[idx].get("layer")
            for idx in (seam.first_host_path_id, seam.second_host_path_id)
        )
    )
    if viewports is not None:
        window_bridges = tuple(
            b for b in window_bridges
            if any(_bbox_intersects(b.bounds_pdf_pts, vp) for vp in viewports)
        )
        garage_bridges = tuple(
            b for b in garage_bridges
            if any(_bbox_intersects(b.bounds_pdf_pts, vp) for vp in viewports)
        )
        swing_bridges = tuple(
            b for b in swing_bridges
            if any(_bbox_intersects(b.bounds_pdf_pts, vp) for vp in viewports)
        )
        sliding_bridges = tuple(
            b for b in sliding_bridges
            if any(_bbox_intersects(b.bounds_pdf_pts, vp) for vp in viewports)
        )
        neutral_seams = tuple(
            s for s in neutral_seams
            if any(_bbox_intersects(s.bounds_pdf_pts, vp) for vp in viewports)
        )
    door_host_ink = _scoped_short_door_host_paint(
        (*swing_bridges, *sliding_bridges), wall_ink, source_bar_paths, viewports,
    )
    counts = {
        "window_footprint_bridges": window_bridges,
        "framed_shopfront_assemblies": shopfront_assemblies,
        "garage_door_footprint_bridges": garage_bridges,
        "swing_door_footprint_bridges": swing_bridges,
        "sliding_door_footprint_bridges": sliding_bridges,
        "neutral_wall_seams": neutral_seams,
        "shared_dwelling_divider_candidates": party_dividers,
        "viewport_pdf_pts": tuple(viewports) if viewports is not None else None,
        "graph": graph,
        "source_wall_band_count": len(bars),
        "source_stroke_pair_band_count": len(paired),
        "source_heavy_stroke_band_count": len(thick),
        "source_cavity_multi_face_band_count": len(cavity),
        "source_wide_face_pair_band_count": len(wide_pairs),
        "source_wall_path_count": len({
            path for bar in bars for path in bar.native_path_indices()
        }),
    }

    def _review(source_wall_union=None):
        # The graph above runs BEFORE hosted openings. Its raw source-ink
        # tips are not automatically missing walls; classify terminals
        # covered by original SOURCE-DARK wall hosts, EXISTING native
        # aperture receipts, then the post-aperture union / unique owner
        # layer. Never modify the graph or add an aperture/wall.
        return reconcile_original_wall_ink_endpoints_with_hosted_apertures(
            graph,
            source_page_index=source_page_index,
            original_source_drawings=opening_drawings,
            existing_native_aperture_bridges=(
                *window_bridges, *garage_bridges, *swing_bridges, *sliding_bridges,
            ),
            source_wall_union=source_wall_union,
            wall_bars=bars,
        )

    if len(bars) < 4:
        counts["source_wall_endpoint_aperture_review"] = _review()
        return SourceNativeOuterWallAttempt(
            "ABSTAINED", "source_exterior_continuous_wall_band_not_found",
            **counts,
        )
    # Footprint bridges are axis-aligned host-to-host solids. Edge-only
    # contact against a host fill can leave a separate GEOS component; a
    # CONTACT_PT overlap merges topology without the 2.5 pt commercial snap.
    def _bridge_paint(bounds: tuple[float, float, float, float]):
        return box(*bounds).buffer(CONTACT_PT, join_style=2)

    # A mitred corner or junction piece is native wall paint, not a bridge. It
    # joins this topology union only; it never becomes a bar or a path owner.
    # Scope barrier polygons to the active viewports before contact checks so
    # out-of-viewport pieces never enter joint detection.
    scoped_barriers = (
        tuple(
            (path_index, polygon)
            for path_index, polygon in barrier_polygons
            if getattr(polygon, "is_empty", True) is False
            and any(_bbox_intersects(polygon.bounds, vp) for vp in viewports)
        )
        if viewports is not None else barrier_polygons
    )
    joint_paint = detect_source_wall_joint_paint(
        scoped_barriers, source_drawings=wall_ink, wall_bars=bars,
        page_index=source_page_index,
    ) if admit_wall_joint_paint else ()
    counts["source_wall_joint_paint"] = joint_paint

    union = unary_union(
        [bar.polygon for bar in bars]
        + [_bridge_paint(bridge.bounds_pdf_pts) for bridge in window_bridges]
        + [_bridge_paint(assembly.bounds_pdf_pts) for assembly in shopfront_assemblies]
        + [_bridge_paint(bridge.bounds_pdf_pts) for bridge in garage_bridges]
        + [_bridge_paint(bridge.bounds_pdf_pts) for bridge in swing_bridges]
        + [_bridge_paint(bridge.bounds_pdf_pts) for bridge in sliding_bridges]
        + [_bridge_paint(seam.bounds_pdf_pts) for seam in neutral_seams]
        + list(door_host_ink)
        + [Polygon(j.outline_pdf_pts).buffer(CONTACT_PT, join_style=2) for j in joint_paint]
    )
    # Fallback only: when the painted network has no room-sized void at all
    # (just pinholes), close sub-millimetre CAD junction seams between bands.
    # A network that already encloses a room is left exactly as drawn.
    if not _has_room_sized_void(union, bars):
        seams = _hairline_wall_seams(bars)
        if seams:
            union = unary_union([union, *seams])
    counts["source_wall_endpoint_aperture_review"] = _review(union)
    # No duplicate original-page decode/union. This outside-face walker
    # reuses the source-native wall-and-hosted-opening network computed above.
    # The outside is one building face, never a party-wall-bounded unit face.
    if party_dividers:
        counts["source_outside_face_walk"] = walk_source_unbounded_building_face(
            bars, source_words,
            shared_dividers=party_dividers,
            source_wall_union=union,
            # Preserve original native path indices, layers and viewport
            # identity for source-positive non-wall role discrimination.
            source_drawings=opening_drawings,
        )
    polygons = list(union.geoms) if hasattr(union, "geoms") else [union]
    # A true wall-band perimeter has an interior void. Open-ended lines,
    # dimension ticks and boxed landscape art cannot be promoted by hull.
    closed = [
        part for part in polygons
        if isinstance(part, Polygon)
        and part.is_valid
        and len(part.interiors) >= 1
        and len(part.exterior.coords) >= 5
    ]
    if viewports is not None:
        closed = [
            part for part in closed
            if any(_bbox_intersects(part.bounds, vp) for vp in viewports)
        ]
    walk = counts.get("source_outside_face_walk")
    if party_dividers and walk is not None and walk.status != "CANDIDATE":
        # Party-covering uniqueness lives in the canonical walker. Paint
        # cavities are not rival building envelopes; do not override the
        # walker's first failing reason with a pinhole loop count.
        return SourceNativeOuterWallAttempt(
            "ABSTAINED", walk.reason,
            diagnostic_closed_wall_loop_count=len(closed),
            **counts,
        )
    if party_dividers and walk is not None and walk.clockwise_pdf_pts:
        outer = Polygon(walk.clockwise_pdf_pts)
        if not isinstance(outer, Polygon) or not outer.is_valid or outer.is_empty:
            return SourceNativeOuterWallAttempt(
                "ABSTAINED", "source_unbounded_face_not_closed",
                diagnostic_closed_wall_loop_count=len(closed),
                **counts,
            )
    else:
        outer = _unique_enclosing_closed_component(closed)
        if outer is None:
            return SourceNativeOuterWallAttempt(
                "ABSTAINED", "source_exterior_perimeter_not_unique_and_closed",
                diagnostic_closed_wall_loop_count=len(closed),
                **counts,
            )
    # A closed paint cavity is not a building. The same room-sized void
    # test used to decide whether to recover hairline seams must also gate
    # the final non-party candidate; otherwise a thin cavity can pass merely
    # because four source paths surround it. The party walker has its own
    # independent dwelling-domain proof and returns an exterior-only polygon.
    if not party_dividers and not _has_room_sized_void(outer, bars):
        return SourceNativeOuterWallAttempt(
            "ABSTAINED", "source_exterior_no_room_sized_void",
            diagnostic_closed_wall_loop_count=len(closed),
            **counts,
        )
    # A building-wall union may have a fully closed VOID on either side
    # of an internal party wall. Such an interior ring is not the shared
    # outside footprint. Track this proof separately; NEVER promote the
    # first/leftmost closed room loop to a building envelope.
    divider_bounded_unit_loops = sum(
        closed_loop_uses_interior_dwelling_divider(
            Polygon(hole),
            party_dividers,
        )
        for hole in outer.interiors
    )
    party_wall_misused_as_outer_boundary = closed_loop_uses_interior_dwelling_divider(
        outer,
        party_dividers,
    )
    if outer.area <= 0 or not math.isfinite(outer.area):
        return SourceNativeOuterWallAttempt(
            "ABSTAINED", "source_exterior_perimeter_not_finite",
            **counts,
        )
    # A single ROOM perimeter with other walls beyond it is not the outer
    # building boundary. Proven ALFRESCO/PORCH/POST labels may leave the
    # envelope; Living/Bed/garage structure may not. Never x-crop leftovers.
    from pb_source_outer_house_continuity_shadow import bar_proven_outside_envelope

    expanded_outer = outer.buffer(.05)
    envelope = Polygon(outer.exterior).buffer(.05)
    outside_bars = [
        bar for bar in bars
        if not (expanded_outer.covers(bar.polygon) or envelope.covers(bar.polygon))
    ]
    # Candidate topology cannot authenticate the role of every independent
    # outside structural band. Retain ABSTAIN until each residual is proven
    # non-exterior by its source evidence; polygon equality is not sufficient.
    # Independent source-negative receipt from the canonical outside walker
    # may resolve every outside band missed by the old generic word-only gate.
    # A CANDIDATE/self-matching polygon is never enough on its own: all bars
    # must be original source-authenticated nonwalls, with matching count and
    # independently source-owned external wall path indices. Still no FIRM.
    fully_proven_nonwall_outside = _independent_outside_nonwall_audit_complete(
        walk, outer, outside_band_count=len(outside_bars),
        party_divider_count=len(party_dividers),
    )
    detached_site = (
        set() if fully_proven_nonwall_outside
        else _detached_minor_site_bars(outer, outside_bars, wall_ink, source_words, drawings)
    )
    dashed_annotation = (
        set() if fully_proven_nonwall_outside
        else _dashed_annotation_pairing_bars(outer, outside_bars, wall_ink, source_words)
    )
    structural_outside = [] if fully_proven_nonwall_outside else [
        bar for bar in outside_bars
        if id(bar) not in detached_site
        and id(bar) not in dashed_annotation
        and not bar_proven_outside_envelope(bar, wall_ink, source_words)
    ]
    detached_outside: list = []
    ring_reason = "source_closed_painted_wall_ring_needs_exterior_role_authentication"
    if structural_outside and not party_dividers:
        from pb_source_closed_perimeter_acceptance import ACCEPTED, outside_ink_is_detached_and_unnamed
        from pb_source_outer_house_continuity_shadow import classify_outside_envelope_role

        accepted, acceptance_reason = outside_ink_is_detached_and_unnamed(
            outer, structural_outside, _ring_band_thickness(outer), source_words,
            lambda bar: classify_outside_envelope_role(bar, wall_ink, source_words)[1] not in {
                "outside_structural_ink_not_droppable", "outdoor_name_alone_does_not_exclude_wall",
            },
        )
        counts["outside_ink_acceptance_reason"] = acceptance_reason
        if accepted:
            detached_outside, structural_outside, ring_reason = structural_outside, [], ACCEPTED
    if structural_outside:
        # The short receipt contains actual original path_index owners for
        # rejected source wall BANDS; composite bars may reference many more
        # primitive paths. A bounded first-seen owner sample is readable on
        # the original drawing, and never authorizes any physical wall area.
        bbox = tuple(round(float(v), 3) for v in outer.bounds)
        outside_source_paths = tuple(
            dict.fromkeys(int(bar.path_index) for bar in structural_outside)
        )
        review_ring = ()
        if not party_wall_misused_as_outer_boundary and outer.is_valid:
            coords = tuple((float(x), float(y)) for x, y in outer.exterior.coords)
            if 5 <= len(coords) <= 20_000 and coords[0] == coords[-1]:
                review_ring = coords
        return SourceNativeOuterWallAttempt(
            "ABSTAINED",
            (
                "source_party_wall_is_internal_not_building_outer_boundary"
                if party_wall_misused_as_outer_boundary
                else "source_exterior_other_wall_ink_outside_candidate"
            ),
            rejected_candidate_bbox_pdf_pts=bbox,
            diagnostic_closed_wall_loop_count=len(closed),
            diagnostic_party_wall_bounded_unit_loops=divider_bounded_unit_loops,
            diagnostic_rejected_loop_bbox_pdf_pts=bbox,
            diagnostic_wall_bands_outside_loop=len(structural_outside),
            diagnostic_outside_source_path_sample=outside_source_paths[:32],
            diagnostic_outside_wall_band_census=_outside_wall_band_census(
                structural_outside, wall_ink, source_words, disposition="unresolved_veto",
            ),
            diagnostic_unsealed_ring_pdf_pts=review_ring,
            **counts,
        )
    if party_wall_misused_as_outer_boundary:
        return SourceNativeOuterWallAttempt(
            "ABSTAINED",
            "source_party_wall_is_internal_not_building_outer_boundary",
            diagnostic_closed_wall_loop_count=len(closed),
            diagnostic_party_wall_bounded_unit_loops=divider_bounded_unit_loops,
            **counts,
        )
    # Party-wall adjacency must prove TWO enclosed dwelling domains before
    # the common building perimeter can be even a geometry CANDIDATE.
    # A left-hand unit loop returning home is NOT this outside face.
    if party_dividers and (
        counts["source_outside_face_walk"].status != "CANDIDATE"
    ):
        return SourceNativeOuterWallAttempt(
            "ABSTAINED",
            counts["source_outside_face_walk"].reason,
            diagnostic_closed_wall_loop_count=len(closed),
            diagnostic_party_wall_bounded_unit_loops=divider_bounded_unit_loops,
            **counts,
        )
    points = tuple(
        (round(float(x), 3), round(float(y), 3))
        for x, y in list(outer.exterior.coords)[:-1]
    )
    sources = tuple(sorted({
        int(bar.path_index) for bar in bars
        if outer.boundary.distance(bar.polygon) <= 0.05
    }))
    if len(points) < 4 or len(sources) < 4:
        return SourceNativeOuterWallAttempt(
            "ABSTAINED", "source_exterior_wall_path_owners_incomplete",
            **counts,
        )
    return SourceNativeOuterWallAttempt(
        "CANDIDATE", ring_reason,
        points, sources,
        diagnostic_closed_wall_loop_count=len(closed),
        diagnostic_party_wall_bounded_unit_loops=divider_bounded_unit_loops,
        # Accepted as detached, unnamed ink: still counted and listed, never hidden.
        diagnostic_wall_bands_outside_loop=len(detached_outside),
        diagnostic_outside_source_path_sample=tuple(dict.fromkeys(
            int(bar.path_index) for bar in detached_outside))[:32],
        diagnostic_outside_wall_band_census=_outside_wall_band_census(
            detached_outside, wall_ink, source_words, disposition="detached_by_existing_gate",
        ),
        # Retain source-positive PARTY / original aperture / outside-walk
        # evidence on the successful path, just as on ABSTAIN paths.
        **counts,
    )
