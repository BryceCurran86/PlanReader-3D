"""Source-owned opening-label dimension authority.

Architectural floor plans often label an already-drawn physical opening with a
compact size callout such as 1200 - 1810 ASW or 870 CS instead of a detached
dimension chain or schedule row. This module binds those printed callouts only
to an independently proven physical opening.

It never creates an opening from text, chooses nearest text/opening, infers
width-versus-height order from a two-number callout, uses drawing scale to
manufacture figured dimensions, or reads benchmark truth/project identity.

Two-number callouts publish an order-invariant area. Axis-specific width and
height remain unresolved here until a separate authority proves the source
ordering convention.
"""
from __future__ import annotations

from dataclasses import dataclass, replace
import math
import re
from types import MappingProxyType
from typing import Mapping, Optional, Sequence

from pb_migration_contracts import EvidenceResolutionStatus, stable_contract_id
from pb_physical_opening_authority import (
    GAP_CORROBORATED_DOOR_JAMB_LEAF,
    GAP_CORROBORATED_WINDOW_JAMB_PAIR,
    PHYSICAL_OPENING_EXISTS,
    RASTER_CORNER_FRAMED_OPENING_LEG,
    RASTER_DOOR_SWING_WALL_BAND_INTERRUPTION,
    RASTER_FRAMED_WALL_BAND_INTERRUPTION,
    PhysicalOpeningExistenceRecord,
)
from pb_source_observation_authority import ObservationSelector, SourceObservationRecord
from pb_source_visibility_authority import SourceVisibilityProducer
from pb_pdf_text_integrity_authority import (
    TEXT_CLIP_STATE_UNRESOLVED,
    TEXT_GLYPH_MAPPING_UNVERIFIED,
)
from pb_raster_text_corroboration_authority import (
    RasterTextCorroborationProducer,
    RasterTextCorroborationSelector,
    normalize_reading,
)


OPENING_LABEL_DIMENSION_SCHEMA_VERSION = "1.0.0"
OPENING_LABEL_DIMENSION_RESOLVED = "opening_label_dimension_resolved"
OPENING_LABEL_DIMENSION_UNAVAILABLE = "opening_label_dimension_unavailable"
OPENING_LABEL_DIMENSION_GEOMETRY_UNAVAILABLE = "opening_label_dimension_geometry_unavailable"
OPENING_LABEL_DIMENSION_TEXT_UNAVAILABLE = "opening_label_dimension_text_unavailable"
OPENING_LABEL_DIMENSION_AMBIGUOUS = "opening_label_dimension_ambiguous"
OPENING_LABEL_DIMENSION_SEMANTIC_CONFLICT = "opening_label_dimension_semantic_conflict"
OPENING_LABEL_DIMENSION_SOURCE_SCOPE_UNAVAILABLE = "opening_label_dimension_source_scope_unavailable"

_MIN_OPENING_DIMENSION_MM = 400.0
_MAX_OPENING_DIMENSION_MM = 6000.0
_COORD_TOL = 1e-6

_PAIR_RE = re.compile(
    r"^\s*(?P<a>\d{1,2}[,.]\d{3}|\d{3,4}|\d{1,2})\s*"
    r"(?:[-–—xX×])\s*"
    r"(?P<b>\d{1,2}[,.]\d{3}|\d{3,4}|\d{1,2})"
    r"(?P<tail>.*)$",
    re.IGNORECASE,
)
_SINGLE_RE = re.compile(
    r"^\s*(?P<a>\d{1,2}[,.]\d{3}|\d{3,4})(?P<tail>.*)$",
    re.IGNORECASE,
)
_COMPACT_CODE_RE = re.compile(
    r"^\s*(?P<code>\d{4})\s+"
    r"(?P<tail>[A-Za-z][A-Za-z0-9._/+\-]*"
    r"(?:\s+[A-Za-z][A-Za-z0-9._/+\-]*){0,3})\s*$",
    re.IGNORECASE,
)
_WINDOW_TOKEN_RE = re.compile(
    r"\b(?:ASW|AAW|ADH|ADHW|ASHW|AFW|ALW|WINDOWS?)\b",
    re.IGNORECASE,
)
_DOOR_TOKEN_RE = re.compile(
    r"\b(?:ASD|ASSD|VSD|CS)\b|\b(?:PANEL\s+LIFT\s+)?DOORS?\b",
    re.IGNORECASE,
)
_OPENING_MODIFIER_TOKEN_RE = re.compile(
    r"\b(?:ASW|AAW|ADH|ADHW|ASHW|AFW|ALW|ASD|ASSD|VSD|CS|OBS|"
    r"PANEL|LIFT|DOOR|WINDOW)\b",
    re.IGNORECASE,
)
_ALLOWED_TAIL_RE = re.compile(
    r"^(?:\s*[-–—]?\s*)"
    r"(?:(?:ASW|AAW|ADH|ADHW|ASHW|AFW|ALW|ASD|ASSD|VSD|CS|OBS|"
    r"PANEL|LIFT|DOOR)\b[\s-]*)*$",
    re.IGNORECASE,
)
_ALLOWED_SINGLE_TAIL_RE = re.compile(
    r"^\s*(?:(?:ASW|AAW|ADH|ADHW|ASHW|AFW|ALW|ASD|ASSD|VSD|CS|OBS|"
    r"PANEL|LIFT|DOOR)\b\s*)*$",
    re.IGNORECASE,
)
_FRAGMENT_EXCLUSION_TOKEN_RE = re.compile(
    r"^(?:CLEAR|NICHE|SCALE)$",
    re.IGNORECASE,
)
_FRAGMENT_CONTINUATION_TOKEN_RE = re.compile(
    r"^(?:[-–—xX×])$",
)

_Key = tuple[str, str, str, str, str]


@dataclass(frozen=True)
class ParsedOpeningLabel:
    """Syntax-only opening-label parse; semantics resolve after ownership."""

    raw_text: str
    dimension_tokens: tuple[str, ...]
    dimension_values_mm: tuple[float, ...]
    suffix_text: str
    semantic_kind: Optional[str]
    compact_hundreds_present: bool
    compact_hundreds_used: bool

    @property
    def dimension_count(self) -> int:
        return len(self.dimension_tokens)

    @property
    def area_m2(self) -> Optional[float]:
        return _area_from_dimension_values(self.dimension_values_mm)


@dataclass(frozen=True)
class OpeningLabelDimensionEvidence:
    evidence_id: str
    opening_record_id: str
    page_id: str
    viewport_id: Optional[str]
    source_text_observation_ids: tuple[str, ...]
    raw_text: str
    dimension_values_mm: tuple[float, ...]
    semantic_kind: Optional[str]
    area_m2: Optional[float]
    axis_order_resolved: bool = False
    basis: str = "figured_opening_label"
    schema_version: str = OPENING_LABEL_DIMENSION_SCHEMA_VERSION
    width_mm: Optional[float] = None
    height_mm: Optional[float] = None


@dataclass(frozen=True)
class OpeningLabelDimensionResult:
    status: EvidenceResolutionStatus
    reason_codes: tuple[str, ...]
    evidence: Optional[OpeningLabelDimensionEvidence] = None
    schema_version: str = OPENING_LABEL_DIMENSION_SCHEMA_VERSION


@dataclass(frozen=True)
class _GapSpan:
    axis: tuple[float, float]
    normal: tuple[float, float]
    along_min: float
    along_max: float
    cross_center: float
    cross_spread: float


@dataclass(frozen=True)
class _TrustedTextLine:
    observation_ids: tuple[str, ...]
    text: str
    bbox: tuple[float, float, float, float]


def _blocked(status: EvidenceResolutionStatus, *reasons: str) -> OpeningLabelDimensionResult:
    return OpeningLabelDimensionResult(
        status=status,
        reason_codes=tuple(dict.fromkeys(reason for reason in reasons if reason))
        or (OPENING_LABEL_DIMENSION_UNAVAILABLE,),
    )


def _semantic_kind_evidence(text: str) -> tuple[Optional[str], bool]:
    """Resolve suffix semantics only after authenticated opening ownership."""
    has_window = _WINDOW_TOKEN_RE.search(text or "") is not None
    has_door = _DOOR_TOKEN_RE.search(text or "") is not None
    if has_window and has_door:
        return None, True
    if has_window:
        return "window", False
    if has_door:
        return "door", False
    return None, False


def _semantic_kind(text: str) -> Optional[str]:
    kind, conflict = _semantic_kind_evidence(text)
    return None if conflict else kind


def _dimension_token_mm(raw: str, *, compact_allowed: bool) -> Optional[tuple[float, bool]]:
    cleaned = str(raw or "").replace(",", "").replace(".", "").strip()
    if not cleaned.isdigit():
        return None
    compact = len(cleaned) <= 2
    value = float(int(cleaned))
    if compact:
        if not compact_allowed:
            return None
        value *= 100.0
    if not (_MIN_OPENING_DIMENSION_MM <= value <= _MAX_OPENING_DIMENSION_MM):
        return None
    return value, compact


def _normalised_suffix(text: str) -> str:
    return " ".join(str(text or "").split())


def parse_opening_label_dimensions(text: str) -> Optional[ParsedOpeningLabel]:
    """Parse syntax only; never infer door/window kind or physical ownership."""
    raw = " ".join(str(text or "").split())
    if not raw:
        return None

    compact_code = _COMPACT_CODE_RE.fullmatch(raw)
    if compact_code is not None:
        code = str(compact_code.group("code"))
        return ParsedOpeningLabel(
            raw_text=raw,
            dimension_tokens=(code[:2], code[2:]),
            dimension_values_mm=(),
            suffix_text=_normalised_suffix(compact_code.group("tail")),
            semantic_kind=None,
            compact_hundreds_present=True,
            compact_hundreds_used=False,
        )

    pair = _PAIR_RE.fullmatch(raw)
    if pair is not None:
        tail = str(pair.group("tail") or "")
        if tail.strip() and _ALLOWED_TAIL_RE.fullmatch(tail) is None:
            return None
        first_raw = str(pair.group("a"))
        second_raw = str(pair.group("b"))
        first_clean = first_raw.replace(",", "").replace(".", "").strip()
        second_clean = second_raw.replace(",", "").replace(".", "").strip()
        if not first_clean.isdigit() or not second_clean.isdigit():
            return None
        compact_present = len(first_clean) <= 2 or len(second_clean) <= 2
        if compact_present and _OPENING_MODIFIER_TOKEN_RE.search(tail) is None:
            return None

        values: list[float] = []
        if not compact_present:
            first = _dimension_token_mm(first_raw, compact_allowed=False)
            second = _dimension_token_mm(second_raw, compact_allowed=False)
            if first is None or second is None:
                return None
            values = [first[0], second[0]]

        return ParsedOpeningLabel(
            raw_text=raw,
            dimension_tokens=(first_raw, second_raw),
            dimension_values_mm=tuple(values),
            suffix_text=_normalised_suffix(tail),
            semantic_kind=None,
            compact_hundreds_present=compact_present,
            compact_hundreds_used=False,
        )

    single = _SINGLE_RE.fullmatch(raw)
    if single is None:
        return None
    tail = str(single.group("tail") or "")
    if tail.strip() and _ALLOWED_SINGLE_TAIL_RE.fullmatch(tail) is None:
        return None
    value = _dimension_token_mm(single.group("a"), compact_allowed=False)
    if value is None:
        return None
    return ParsedOpeningLabel(
        raw_text=raw,
        dimension_tokens=(str(single.group("a")),),
        dimension_values_mm=(value[0],),
        suffix_text=_normalised_suffix(tail),
        semantic_kind=None,
        compact_hundreds_present=False,
        compact_hundreds_used=False,
    )

def _resolve_owned_dimension_values_mm(
    parsed: ParsedOpeningLabel,
    *,
    opening_record_id: str,
    semantic_kind: Optional[str],
    authenticated_semantic_evidence: bool = False,
) -> Optional[tuple[tuple[float, ...], bool]]:
    """Resolve compact units only after authenticated opening ownership exists."""
    if not parsed.compact_hundreds_present:
        return parsed.dimension_values_mm, False
    if (
        not str(opening_record_id or "").strip()
        or semantic_kind not in {"door", "window"}
    ):
        return None
    # Historical compact forms with an established modifier remain supported.
    # New/opaque suffixes do not gain meaning from parsing: they may unlock
    # compact expansion only when the independent producer-owned semantic
    # authority has authenticated the same physical opening label. The shared
    # CRNR STACK assembly phrase is itself that authenticated door kind.
    if (
        _OPENING_MODIFIER_TOKEN_RE.search(parsed.suffix_text) is None
        and not authenticated_semantic_evidence
        and not _is_common_corner_assembly_callout(parsed.raw_text)
    ):
        return None

    resolved: list[float] = []
    for token in parsed.dimension_tokens:
        value = _dimension_token_mm(token, compact_allowed=True)
        if value is None:
            return None
        resolved.append(value[0])
    if len(resolved) != parsed.dimension_count:
        return None
    return tuple(resolved), True


def _area_from_dimension_values(values: Sequence[float]) -> Optional[float]:
    # A hostile/malformed producer packet must not turn NaN, bool, enormous
    # numbers or a single door callout into a physical opening area.
    if not isinstance(values, (tuple, list)) or len(values) != 2:
        return None
    if any(type(value) not in (int, float) for value in values):
        return None
    try:
        width, height = (float(value) for value in values)
    except (TypeError, ValueError, OverflowError):
        return None
    if (
        not math.isfinite(width) or not math.isfinite(height)
        or not (_MIN_OPENING_DIMENSION_MM <= width <= _MAX_OPENING_DIMENSION_MM)
        or not (_MIN_OPENING_DIMENSION_MM <= height <= _MAX_OPENING_DIMENSION_MM)
    ):
        return None
    area = width * height / 1_000_000.0
    return area if math.isfinite(area) and area > 0.0 else None

def _line(record: SourceObservationRecord) -> Optional[tuple[float, float, float, float]]:
    if len(record.geometry) != 4:
        return None
    try:
        values = tuple(float(value) for value in record.geometry)
    except (TypeError, ValueError):
        return None
    if not all(math.isfinite(value) for value in values):
        return None
    if math.hypot(values[2] - values[0], values[3] - values[1]) <= _COORD_TOL:
        return None
    return values  # type: ignore[return-value]


def _unit(line: Sequence[float]) -> Optional[tuple[float, float]]:
    dx = float(line[2]) - float(line[0])
    dy = float(line[3]) - float(line[1])
    length = math.hypot(dx, dy)
    if length <= _COORD_TOL:
        return None
    ux, uy = dx / length, dy / length
    if ux < -_COORD_TOL or (abs(ux) <= _COORD_TOL and uy < 0.0):
        ux, uy = -ux, -uy
    return (ux, uy)


def _cross(left: tuple[float, float], right: tuple[float, float]) -> float:
    return left[0] * right[1] - left[1] * right[0]


def _dot(point: tuple[float, float], axis: tuple[float, float]) -> float:
    return point[0] * axis[0] + point[1] * axis[1]


def _endpoints(line: Sequence[float]) -> tuple[tuple[float, float], tuple[float, float]]:
    return ((float(line[0]), float(line[1])), (float(line[2]), float(line[3])))


def _collinear(left: Sequence[float], right: Sequence[float]) -> bool:
    left_axis = _unit(left)
    right_axis = _unit(right)
    if left_axis is None or right_axis is None:
        return False
    if abs(_cross(left_axis, right_axis)) > _COORD_TOL:
        return False
    origin = _endpoints(left)[0]
    other = _endpoints(right)[0]
    return abs(
        _cross(left_axis, (other[0] - origin[0], other[1] - origin[1]))
    ) <= _COORD_TOL


def _gap_span(records: Sequence[SourceObservationRecord]) -> Optional[_GapSpan]:
    lines = tuple(
        (record, geometry)
        for record in records
        if (geometry := _line(record)) is not None
    )
    if len(lines) != len(records):
        return None

    candidates: list[tuple[tuple[float, float], float, float, float]] = []
    for index, (_first_record, first) in enumerate(lines):
        for _second_record, second in lines[index + 1:]:
            if not _collinear(first, second):
                continue
            axis = _unit(first)
            if axis is None:
                continue
            normal = (-axis[1], axis[0])
            first_values = sorted(_dot(point, axis) for point in _endpoints(first))
            second_values = sorted(_dot(point, axis) for point in _endpoints(second))
            if first_values[0] <= second_values[0]:
                left, right = first_values, second_values
            else:
                left, right = second_values, first_values
            gap_start, gap_end = left[1], right[0]
            if gap_end - gap_start <= _COORD_TOL:
                continue
            cross_value = sum(
                _dot(point, normal)
                for point in (*_endpoints(first), *_endpoints(second))
            ) / 4.0
            candidates.append((axis, gap_start, gap_end, cross_value))

    if not candidates:
        return None

    groups: list[list[tuple[tuple[float, float], float, float, float]]] = []
    for candidate in candidates:
        axis, start, end, _ = candidate
        matching_group = None
        for group in groups:
            g_axis, g_start, g_end, _ = group[0]
            if (
                abs(abs(g_axis[0] * axis[0] + g_axis[1] * axis[1]) - 1.0)
                <= _COORD_TOL
                and abs(g_start - start) <= _COORD_TOL
                and abs(g_end - end) <= _COORD_TOL
            ):
                matching_group = group
                break
        if matching_group is None:
            groups.append([candidate])
        else:
            matching_group.append(candidate)

    if len(groups) != 1:
        return None
    group = groups[0]
    axis, start, end, _ = group[0]
    # _unit already canonicalizes direction, so every matching group uses the
    # same projection sign.
    normal = (-axis[1], axis[0])
    cross_values = tuple(item[3] for item in group)
    return _GapSpan(
        axis=axis,
        normal=normal,
        along_min=min(start, end),
        along_max=max(start, end),
        cross_center=sum(cross_values) / len(cross_values),
        cross_spread=max(cross_values) - min(cross_values),
    )


def _gap_span_from_bbox(bbox) -> Optional[_GapSpan]:
    if bbox is None or len(bbox) != 4:
        return None
    try:
        x0, y0, x1, y1 = (float(value) for value in bbox)
    except (TypeError, ValueError):
        return None
    if not all(math.isfinite(value) for value in (x0, y0, x1, y1)):
        return None
    width = x1 - x0
    height = y1 - y0
    if width <= _COORD_TOL or height <= _COORD_TOL:
        return None
    if width > height + _COORD_TOL:
        if width + _COORD_TOL < 2.0 * height:
            return None
        return _GapSpan(
            axis=(1.0, 0.0),
            normal=(0.0, 1.0),
            along_min=x0,
            along_max=x1,
            cross_center=(y0 + y1) / 2.0,
            cross_spread=height,
        )
    if height > width + _COORD_TOL:
        if height + _COORD_TOL < 2.0 * width:
            return None
        return _GapSpan(
            axis=(0.0, 1.0),
            normal=(-1.0, 0.0),
            along_min=y0,
            along_max=y1,
            cross_center=-(x0 + x1) / 2.0,
            cross_spread=width,
        )
    return None


_CORNER_ASSEMBLY_CALLOUT_RE = re.compile(r"\bCRNR\s+STACK(?:ER)?\b", re.IGNORECASE)


def _is_common_corner_assembly_callout(text: str) -> bool:
    """True only for the authenticated shared CRNR STACK compact callout.

    Ordinary DOOR, WINDOW or BIFOLD text on one leaf is not the other leaf's
    label. Compact HHWW without the corner-assembly phrase does not inherit.
    """
    parsed = parse_opening_label_dimensions(text)
    if parsed is None or not parsed.compact_hundreds_present:
        return False
    return _CORNER_ASSEMBLY_CALLOUT_RE.search(text or "") is not None


def _label_ownership_gaps(
    source: SourceVisibilityProducer,
    opening: PhysicalOpeningExistenceRecord,
) -> tuple[tuple[_GapSpan, ...], tuple[_GapSpan, ...]]:
    """Return (primary gaps, sibling gaps) for one proven opening.

    Primary-leg ownership stays ordinary. Sibling inheritance is only the
    independently authenticated common CRNR STACK callout on the paired leaf.
    """
    primary = _gap_span_for_opening(source, opening)
    primaries: tuple[_GapSpan, ...] = () if primary is None else (primary,)
    if opening.structural_pattern != RASTER_CORNER_FRAMED_OPENING_LEG:
        return primaries, ()
    sibling_box = source.physical_opening_authority().raster_corner_leg_sibling_aperture(opening)
    sibling = _gap_span_from_bbox(sibling_box)
    siblings: tuple[_GapSpan, ...] = (
        (sibling,) if sibling is not None and sibling != primary else ()
    )
    return primaries, siblings


def _label_matches_owned_opening(
    line: "_TrustedTextLine",
    primaries: tuple[_GapSpan, ...],
    siblings: tuple[_GapSpan, ...],
) -> bool:
    if any(_label_matches_gap(line, gap) for gap in primaries):
        return True
    if not siblings or not _is_common_corner_assembly_callout(line.text):
        return False
    return any(_label_matches_gap(line, gap) for gap in siblings)


def _gap_span_for_opening(
    source: SourceVisibilityProducer,
    opening: PhysicalOpeningExistenceRecord,
) -> Optional[_GapSpan]:
    """Resolve spatial label ownership for one already-proven physical opening.

    Native/vector openings keep the historical source-line reconstruction
    byte-for-byte. The G17 raster-framed pattern is different by design: its
    supporting primitives are isolated from ordinary visible observations.
    For that one pattern only, consume G17's sealed aperture bbox as spatial
    ownership geometry. The bbox cannot establish semantic kind, figured
    dimensions, metric measurement authority, host identity, or quantity.
    """

    if opening.structural_pattern in {
        RASTER_FRAMED_WALL_BAND_INTERRUPTION,
        RASTER_DOOR_SWING_WALL_BAND_INTERRUPTION,
        RASTER_CORNER_FRAMED_OPENING_LEG,
    }:
        return _gap_span_from_bbox(opening.aperture_bbox_pt)

    visibility = source.authority()
    source_records: list[SourceObservationRecord] = []
    for observation_id in opening.source_observation_ids:
        resolved = visibility.resolve_visible(
            ObservationSelector(
                document_id=opening.document_id,
                revision_id=opening.revision_id,
                source_sha256=opening.source_sha256,
                snapshot_id=opening.snapshot_id,
                observation_id=observation_id,
            )
        )
        if (
            resolved.status is not EvidenceResolutionStatus.CORROBORATED
            or resolved.observation is None
        ):
            return None
        source_records.append(resolved.observation)
    return _gap_span(source_records)


def _bbox_union(values: Sequence[Sequence[float]]) -> Optional[tuple[float, float, float, float]]:
    if not values:
        return None
    try:
        boxes = [tuple(float(value) for value in item[:4]) for item in values]
    except (TypeError, ValueError):
        return None
    if any(len(box) != 4 or not all(math.isfinite(value) for value in box) for box in boxes):
        return None
    return (
        min(box[0] for box in boxes),
        min(box[1] for box in boxes),
        max(box[2] for box in boxes),
        max(box[3] for box in boxes),
    )


def _adjacent_exclusion_token(
    rows: Sequence[tuple[int, str, str, tuple[float, ...]]],
    *,
    start: int,
    end: int,
) -> bool:
    """Reject a partial parse when a nearby source token changes its meaning."""

    def _is_close(left: tuple[float, ...], right: tuple[float, ...]) -> bool:
        lx0, ly0, lx1, ly1 = (float(v) for v in left[:4])
        rx0, ry0, rx1, ry1 = (float(v) for v in right[:4])
        horizontal_gap = max(0.0, max(lx0, rx0) - min(lx1, rx1))
        vertical_overlap = max(0.0, min(ly1, ry1) - max(ly0, ry0))
        min_height = max(
            _COORD_TOL,
            min(abs(ly1 - ly0), abs(ry1 - ry0)),
        )
        return (
            vertical_overlap >= 0.5 * min_height
            and horizontal_gap <= 1.5 * min_height
        )

    if start > 0:
        token = str(rows[start - 1][2] or "").strip()
        if (
            (
                _FRAGMENT_EXCLUSION_TOKEN_RE.fullmatch(token) is not None
                or _FRAGMENT_CONTINUATION_TOKEN_RE.fullmatch(token) is not None
            )
            and _is_close(rows[start - 1][3], rows[start][3])
        ):
            return True
    if end < len(rows):
        token = str(rows[end][2] or "").strip()
        if (
            (
                _FRAGMENT_EXCLUSION_TOKEN_RE.fullmatch(token) is not None
                or _FRAGMENT_CONTINUATION_TOKEN_RE.fullmatch(token) is not None
            )
            and _is_close(rows[end - 1][3], rows[end][3])
        ):
            return True
    return False


def _select_fragment_candidates(
    candidates: Sequence[tuple[tuple[int, int], int, int, _TrustedTextLine]],
) -> tuple[_TrustedTextLine, ...]:
    """Resolve overlap components by syntax rank; preserve equal-rank ties."""
    pending = sorted(
        candidates,
        key=lambda item: (item[1], item[2], item[3].observation_ids, item[3].text),
    )
    components: list[list[tuple[tuple[int, int], int, int, _TrustedTextLine]]] = []
    for candidate in pending:
        _rank, start, end, _fragment = candidate
        touched: list[int] = []
        for index, component in enumerate(components):
            if any(
                start < other_end and other_start < end
                for _r, other_start, other_end, _f in component
            ):
                touched.append(index)
        if not touched:
            components.append([candidate])
            continue
        merged = [candidate]
        for index in reversed(touched):
            merged.extend(components.pop(index))
        components.append(merged)

    winners: list[tuple[int, int, _TrustedTextLine]] = []
    for component in components:
        best_rank = max(item[0] for item in component)
        seen: set[tuple[int, int, tuple[str, ...], str]] = set()
        for rank, start, end, fragment in sorted(
            component,
            key=lambda item: (item[1], item[2], item[3].observation_ids, item[3].text),
        ):
            if rank != best_rank:
                continue
            key = (start, end, fragment.observation_ids, fragment.text)
            if key in seen:
                continue
            seen.add(key)
            winners.append((start, end, fragment))

    return tuple(
        fragment
        for _start, _end, fragment in sorted(
            winners,
            key=lambda item: (item[0], item[1], item[2].observation_ids, item[2].text),
        )
    )


def _parseable_opening_label_fragments(
    rows: Sequence[tuple[int, str, str, tuple[float, ...]]],
) -> tuple[_TrustedTextLine, ...]:
    """Split one native text line using deterministic syntax evidence only."""
    ordered = sorted(rows, key=lambda item: (item[0], item[1]))
    if not ordered:
        return ()

    candidates: list[tuple[tuple[int, int], int, int, _TrustedTextLine]] = []
    max_words = 7
    for start in range(len(ordered)):
        for end in range(start + 1, min(len(ordered), start + max_words) + 1):
            subset = ordered[start:end]
            text_value = " ".join(row[2] for row in subset)
            parsed = parse_opening_label_dimensions(text_value)
            if parsed is None:
                continue
            if _adjacent_exclusion_token(ordered, start=start, end=end):
                continue
            bbox = _bbox_union([row[3] for row in subset])
            if bbox is None:
                continue
            rank = (parsed.dimension_count, end - start)
            candidates.append(
                (rank, start, end, _TrustedTextLine(
                    observation_ids=tuple(row[1] for row in subset),
                    text=text_value,
                    bbox=bbox,
                ))
            )
    return _select_fragment_candidates(candidates)

def _bbox_overlap_fraction(
    first_min: float,
    first_max: float,
    second_min: float,
    second_max: float,
) -> float:
    overlap = max(0.0, min(first_max, second_max) - max(first_min, second_min))
    denominator = min(first_max - first_min, second_max - second_min)
    if denominator <= _COORD_TOL:
        return 0.0
    return overlap / denominator


def _line_stitchable(
    first: _TrustedTextLine,
    second: _TrustedTextLine,
) -> bool:
    """Return True only for source lines that are geometrically contiguous."""
    ax0, ay0, ax1, ay1 = first.bbox
    bx0, by0, bx1, by1 = second.bbox
    a_width, a_height = ax1 - ax0, ay1 - ay0
    b_width, b_height = bx1 - bx0, by1 - by0
    if min(a_width, a_height, b_width, b_height) <= _COORD_TOL:
        return False

    x_overlap = _bbox_overlap_fraction(ax0, ax1, bx0, bx1)
    y_overlap = _bbox_overlap_fraction(ay0, ay1, by0, by1)
    vertical_gap = max(0.0, max(ay0, by0) - min(ay1, by1))
    horizontal_gap = max(0.0, max(ax0, bx0) - min(ax1, bx1))

    stacked = (
        x_overlap >= 0.65
        and vertical_gap <= 0.75 * max(a_height, b_height)
    )
    side_by_side = (
        y_overlap >= 0.65
        and horizontal_gap <= 0.75 * max(a_width, b_width)
    )
    return stacked or side_by_side


def _stitched_opening_label_fragment(
    first: _TrustedTextLine,
    second: _TrustedTextLine,
) -> Optional[_TrustedTextLine]:
    """Join contiguous native lines only for one unique syntax parse."""
    if not _line_stitchable(first, second):
        return None
    bbox = _bbox_union((first.bbox, second.bbox))
    if bbox is None:
        return None

    possibilities: dict[tuple[tuple[str, ...], str], tuple[str, tuple[str, ...]]] = {}
    for left, right in ((first, second), (second, first)):
        combined = f"{left.text} {right.text}"
        parsed = parse_opening_label_dimensions(combined)
        if parsed is None:
            continue
        signature = (
            tuple(token.lower() for token in parsed.dimension_tokens),
            parsed.suffix_text.lower(),
        )
        possibilities.setdefault(
            signature,
            (combined, (*left.observation_ids, *right.observation_ids)),
        )
    if len(possibilities) != 1:
        return None
    combined, observation_ids = next(iter(possibilities.values()))
    return _TrustedTextLine(
        observation_ids=tuple(dict.fromkeys(observation_ids)),
        text=combined,
        bbox=bbox,
    )

def _prefer_richer_label_fragments(
    fragments: Sequence[_TrustedTextLine],
) -> tuple[_TrustedTextLine, ...]:
    """Suppress only strictly weaker provenance-contained syntax parses."""
    parsed_rows: list[tuple[_TrustedTextLine, ParsedOpeningLabel]] = []
    for fragment in fragments:
        parsed = parse_opening_label_dimensions(fragment.text)
        if parsed is not None:
            parsed_rows.append((fragment, parsed))

    kept: list[_TrustedTextLine] = []
    for fragment, parsed in parsed_rows:
        own_ids = set(fragment.observation_ids)
        dominated = False
        for other, other_parsed in parsed_rows:
            if other is fragment:
                continue
            other_ids = set(other.observation_ids)
            if not own_ids < other_ids:
                continue
            if other_parsed.dimension_count > parsed.dimension_count:
                dominated = True
                break
            if (
                other_parsed.dimension_count == parsed.dimension_count
                and tuple(token.lower() for token in other_parsed.dimension_tokens)
                == tuple(token.lower() for token in parsed.dimension_tokens)
                and len(other.observation_ids) > len(fragment.observation_ids)
            ):
                dominated = True
                break
        if not dominated:
            kept.append(fragment)
    return tuple(kept)

def _raw_text_fallback_permitted(resolved: object) -> bool:
    """Only a stated, recognized glyph/clip failure permits raw diagnostic input.

    Empty reason sets and conflicting/untrusted states never authenticate raw text.
    Source/word ownership and independent raster corroboration remain separate gates.
    """
    receipt = getattr(resolved, "receipt", None)
    if receipt is None:
        return False
    reasons = set(receipt.reason_codes or ())
    return (
        resolved.status is EvidenceResolutionStatus.ABSTAINED
        and not receipt.trusted
        and bool(reasons)
        and reasons.issubset({
            TEXT_GLYPH_MAPPING_UNVERIFIED,
            TEXT_CLIP_STATE_UNRESOLVED,
        })
    )


def _trusted_text_lines(
    source: SourceVisibilityProducer,
    opening: PhysicalOpeningExistenceRecord,
) -> tuple[_TrustedTextLine, ...]:
    published = source.published_snapshot_for_revision(opening.revision_id)
    if published is None or published.snapshot.snapshot_id != opening.snapshot_id:
        return ()
    integrity = source.text_integrity_authority()
    grouped: dict[
        tuple[object, ...],
        list[tuple[int, str, str, tuple[float, ...]]],
    ] = {}
    for observation_id in published.text_observation_ids:
        resolved = integrity.resolve_text(
            ObservationSelector(
                document_id=opening.document_id,
                revision_id=opening.revision_id,
                source_sha256=opening.source_sha256,
                snapshot_id=opening.snapshot_id,
                observation_id=observation_id,
            )
        )
        receipt = resolved.receipt
        if receipt is None or str(receipt.page_id) != str(opening.page_id):
            continue
        text_val = None
        if resolved.status is EvidenceResolutionStatus.CORROBORATED and resolved.trusted_text:
            text_val = str(resolved.trusted_text)
        elif (
            _raw_text_fallback_permitted(resolved)
            and str(receipt.raw_text or "").strip()
        ):
            text_val = str(receipt.raw_text).strip()
        if text_val is None:
            continue
        if receipt.block_no is not None and receipt.line_no is not None:
            key = ("native-line", int(receipt.block_no), int(receipt.line_no))
            order = int(receipt.word_no or 0)
        else:
            key = ("observation", observation_id)
            order = 0
        grouped.setdefault(key, []).append(
            (
                order,
                observation_id,
                text_val,
                tuple(float(value) for value in receipt.geometry),
            )
        )

    raw_lines: list[_TrustedTextLine] = []
    fragments: list[_TrustedTextLine] = []
    for rows in grouped.values():
        ordered = sorted(rows, key=lambda item: (item[0], item[1]))
        bbox = _bbox_union([row[3] for row in ordered])
        if bbox is None:
            continue
        raw_lines.append(
            _TrustedTextLine(
                observation_ids=tuple(row[1] for row in ordered),
                text=" ".join(row[2] for row in ordered),
                bbox=bbox,
            )
        )
        fragments.extend(
            _parseable_opening_label_fragments(ordered)
        )

    # Some CAD exports wrap one callout over two immediately adjacent native
    # lines. Add only syntax-valid, geometry-contiguous two-line claims.
    for index, first in enumerate(raw_lines):
        for second in raw_lines[index + 1:]:
            stitched = _stitched_opening_label_fragment(first, second)
            if stitched is not None:
                fragments.append(stitched)

    fragments = list(
        _prefer_richer_label_fragments(fragments)
    )
    return tuple(
        sorted(
            fragments,
            key=lambda item: (
                item.bbox[1],
                item.bbox[0],
                item.bbox[3],
                item.bbox[2],
                item.observation_ids,
            ),
        )
    )


def _label_matches_gap(label: _TrustedTextLine, gap: _GapSpan) -> bool:
    x0, y0, x1, y1 = label.bbox
    corners = (
        (x0, y0),
        (x0, y1),
        (x1, y0),
        (x1, y1),
    )
    along_values = tuple(_dot(point, gap.axis) for point in corners)
    label_along_min = min(along_values)
    label_along_max = max(along_values)
    # Spatial ownership belongs to the actual authenticated text bbox, not
    # only its centre point. A drafting label may straddle a jamb or be
    # leader-placed so its centre falls just outside the sealed aperture.
    # Mere proximity still cannot bind: the projected bbox must physically
    # overlap the gap on the opening axis.
    if (
        label_along_max < gap.along_min - _COORD_TOL
        or label_along_min > gap.along_max + _COORD_TOL
    ):
        return False

    center = ((x0 + x1) / 2.0, (y0 + y1) / 2.0)
    cross = _dot(center, gap.normal)
    glyph_height = max(_COORD_TOL, min(abs(x1 - x0), abs(y1 - y0)))
    cross_allowance = max(3.0 * glyph_height, 2.0 * gap.cross_spread)
    return abs(cross - gap.cross_center) <= cross_allowance + _COORD_TOL


def _structural_kind(pattern: str) -> Optional[str]:
    if pattern in {
        GAP_CORROBORATED_DOOR_JAMB_LEAF,
        RASTER_DOOR_SWING_WALL_BAND_INTERRUPTION,
    }:
        return "door"
    if pattern == GAP_CORROBORATED_WINDOW_JAMB_PAIR:
        return "window"
    return None


_PRODUCER_SEAL = object()
_AUTHORITY_SEAL = object()


class OpeningLabelDimensionProducer:
    def __init__(self, source: SourceVisibilityProducer, *, _seal: object = None,
                 bifold_descriptor_shadow: bool = False) -> None:
        if _seal is not _PRODUCER_SEAL:
            raise TypeError(
                "OpeningLabelDimensionProducer must be obtained from "
                "from_source_visibility_producer()"
            )
        if type(source) is not SourceVisibilityProducer:
            raise TypeError("source must be producer-owned")
        if type(bifold_descriptor_shadow) is not bool:
            raise ValueError("bifold descriptor shadow must be explicit boolean")
        self._bifold_descriptor_shadow = bifold_descriptor_shadow
        self._source = source
        self._physical = source.physical_opening_authority()
        self._results: dict[_Key, OpeningLabelDimensionResult] = {}
        # Trusted native text lines are page/snapshot facts, not opening facts.
        # Reuse the immutable parsed line universe across openings on the same
        # producer-owned source page instead of re-resolving every text receipt.
        self._trusted_text_lines_by_scope: dict[
            tuple[str, str, str, str, str], tuple[_TrustedTextLine, ...]
        ] = {}
        self._raster_producer: Optional[RasterTextCorroborationProducer] = None
        self._word_authentication_cache: dict[tuple[str, str, str, str, str], bool] = {}

    def _corroborate_word_in_line_context(
        self,
        opening: PhysicalOpeningExistenceRecord,
        raster_producer: RasterTextCorroborationProducer,
        raw: str,
        line_bbox: Optional[tuple[float, float, float, float]],
    ) -> bool:
        """Two-DPI independent raster corroboration on the padded full label line.

        Used only when an isolated single-word tight crop abstains with
        ``raster_text_view_disagreement``. Remains strictly fail-closed: both
        independent 300 DPI and 450 DPI renders must produce an exact normalized
        token match with >= 0.90 confidence against SHA-verified source bytes.
        """
        if line_bbox is None or len(line_bbox) != 4:
            return False
        store = getattr(getattr(raster_producer, "_source_producer", None), "_store", None)
        if store is None or not hasattr(store, "source_bytes_by_revision"):
            return False
        source_bytes = store.source_bytes_by_revision.get(opening.revision_id)
        if (
            not isinstance(source_bytes, bytes)
            or not store.source_bytes_match_revision(
                opening.revision_id, source_bytes, opening.source_sha256
            )
        ):
            return False
        backend = getattr(raster_producer, "_backend", None)
        if backend is None or not callable(getattr(backend, "extract_lines", None)):
            return False
        target = normalize_reading(raw).lower()
        if not target:
            return False
        try:
            import io
            import fitz
            from PIL import Image

            page_index = int(opening.page_id) - 1
            x0, y0, x1, y1 = (float(v) for v in line_bbox)
            pad = 2.0
            with fitz.open(stream=source_bytes, filetype="pdf") as doc:
                if page_index < 0 or page_index >= doc.page_count:
                    return False
                page = doc[page_index]
                clip = fitz.Rect(x0 - pad, y0 - pad, x1 + pad, y1 + pad) & page.rect
                if clip.is_empty:
                    return False
                for dpi in (300, 450):
                    pix = page.get_pixmap(dpi=dpi, clip=clip)
                    img = Image.open(io.BytesIO(pix.tobytes("png")))
                    ocr_lines = backend.extract_lines(img, dpi=dpi)
                    matched = any(
                        normalize_reading(getattr(tok, "text", "")).lower() == target
                        and float(getattr(tok, "confidence", 0.0) or 0.0) >= 0.90
                        for tok in (ocr_lines or ())
                    )
                    if not matched:
                        return False
            return True
        except Exception:
            return False

    def _authenticate_word_observation(
        self,
        opening: PhysicalOpeningExistenceRecord,
        observation_id: str,
        line_bbox: Optional[tuple[float, float, float, float]] = None,
    ) -> bool:
        cache_key = (
            opening.document_id,
            opening.revision_id,
            opening.source_sha256,
            opening.snapshot_id,
            str(observation_id),
        )
        source_cache = getattr(self._source, "_raster_text_word_auth_cache", None)
        if source_cache is None:
            source_cache = {}
            try:
                self._source._raster_text_word_auth_cache = source_cache
            except Exception:
                pass
        cached = source_cache.get(cache_key)
        if cached is not None:
            return cached
        resolved = self._source.text_integrity_authority().resolve_text(
            ObservationSelector(
                document_id=opening.document_id,
                revision_id=opening.revision_id,
                source_sha256=opening.source_sha256,
                snapshot_id=opening.snapshot_id,
                observation_id=observation_id,
            )
        )
        if resolved.status is EvidenceResolutionStatus.CORROBORATED and resolved.trusted_text:
            source_cache[cache_key] = True
            return True
        receipt = resolved.receipt
        if receipt is None:
            source_cache[cache_key] = False
            return False
        raw = str(receipt.raw_text or '').strip()
        if not raw or not _raw_text_fallback_permitted(resolved):
            source_cache[cache_key] = False
            return False
        if raw in ('-', '–', '—', 'x', '×', 'X'):
            # Punctuation has no lexical raster comparison, so the explicit
            # source-text reason/status gate above must always hold.
            source_cache[cache_key] = True
            return True
        raster_producer = getattr(self._source, "_raster_corroboration_producer", None)
        if raster_producer is None:
            raster_producer = RasterTextCorroborationProducer.for_physical_plan_view_shadow(self._source)
            try:
                self._source._raster_corroboration_producer = raster_producer
            except Exception:
                pass
        raster_res = raster_producer.publish(
            RasterTextCorroborationSelector(
                document_id=opening.document_id,
                revision_id=opening.revision_id,
                source_sha256=opening.source_sha256,
                snapshot_id=opening.snapshot_id,
                observation_id=observation_id,
            )
        )
        ok = (
            raster_res.status is EvidenceResolutionStatus.CORROBORATED
            and raster_res.corroborated_text is not None
            and normalize_reading(raster_res.corroborated_text).lower() == normalize_reading(raw).lower()
        )
        if (
            not ok
            and raster_res.status is EvidenceResolutionStatus.ABSTAINED
            and "raster_text_view_disagreement" in tuple(getattr(raster_res, "reason_codes", None) or ())
            and line_bbox is not None
        ):
            ok = self._corroborate_word_in_line_context(
                opening, raster_producer, raw, line_bbox
            )
        source_cache[cache_key] = ok
        return ok

    def _trusted_text_lines_for_opening(
        self,
        opening: PhysicalOpeningExistenceRecord,
    ) -> tuple[_TrustedTextLine, ...]:
        # Re-check current lineage before serving a cache hit. If the source
        # producer has advanced to a different snapshot, the historical
        # opening must fail closed exactly as the uncached helper does.
        published = self._source.published_snapshot_for_revision(opening.revision_id)
        if published is None or published.snapshot.snapshot_id != opening.snapshot_id:
            return ()
        key = (
            opening.document_id,
            opening.revision_id,
            opening.source_sha256,
            opening.snapshot_id,
            str(opening.page_id),
        )
        cache = getattr(self._source, "_trusted_dimension_lines_by_scope", None)
        if cache is None:
            cache = {}
            try:
                self._source._trusted_dimension_lines_by_scope = cache
            except Exception:
                pass
        cached = cache.get(key)
        if cached is not None:
            return cached
        lines = _trusted_text_lines(self._source, opening)
        cache[key] = lines
        return lines

    @classmethod
    def from_source_visibility_producer(
        cls,
        source: SourceVisibilityProducer,
        *, bifold_descriptor_shadow: bool = False,
    ) -> "OpeningLabelDimensionProducer":
        return cls(source, _seal=_PRODUCER_SEAL, bifold_descriptor_shadow=bifold_descriptor_shadow)

    def publish_scope(self, selector: ObservationSelector) -> OpeningLabelDimensionResult:
        if type(selector) is not ObservationSelector:
            raise TypeError("selector must be ObservationSelector")
        physical = self._physical.prove_existence(selector)
        opening = physical.existence_record
        if (
            physical.status is not EvidenceResolutionStatus.CORROBORATED
            or physical.proposition != PHYSICAL_OPENING_EXISTS
            or opening is None
        ):
            return _blocked(
                EvidenceResolutionStatus.ABSTAINED,
                OPENING_LABEL_DIMENSION_SOURCE_SCOPE_UNAVAILABLE,
            )

        key = (
            opening.document_id,
            opening.revision_id,
            opening.source_sha256,
            opening.snapshot_id,
            opening.record_id,
        )
        prior = self._results.get(key)
        if prior is not None:
            return prior

        primaries, siblings = _label_ownership_gaps(self._source, opening)
        if not primaries:
            return self._store(
                key,
                _blocked(
                    EvidenceResolutionStatus.ABSTAINED,
                    OPENING_LABEL_DIMENSION_GEOMETRY_UNAVAILABLE,
                ),
            )

        structural_kind = _structural_kind(opening.structural_pattern)
        # Semantic authority is independent of syntax parsing. Import lazily to
        # avoid a module cycle: semantic authority reuses the geometry helpers
        # defined in this module, while this producer consumes only its
        # producer-owned result after the physical opening is proven.
        from pb_opening_label_semantic_authority import (
            OpeningLabelSemanticProducer,
        )

        semantic_result = (
            OpeningLabelSemanticProducer.from_source_visibility_producer(
                self._source,
                **({"bifold_descriptor_shadow": True} if self._bifold_descriptor_shadow else {})
            ).publish_scope(selector)
        )
        semantic_evidence = getattr(semantic_result, "evidence", None)
        authenticated_label_kind = (
            getattr(semantic_evidence, "semantic_kind", None)
            if semantic_result.status is EvidenceResolutionStatus.CORROBORATED
            and semantic_evidence is not None
            and getattr(semantic_evidence, "opening_record_id", None)
            == opening.record_id
            else None
        )
        authenticated_label_source_ids = {
            str(value)
            for value in (
                getattr(semantic_evidence, "source_text_observation_ids", ())
                if authenticated_label_kind is not None
                else ()
            )
            if str(value)
        }
        if semantic_result.status is EvidenceResolutionStatus.CONFLICT:
            return self._store(
                key,
                _blocked(
                    EvidenceResolutionStatus.CONFLICT,
                    OPENING_LABEL_DIMENSION_SEMANTIC_CONFLICT,
                ),
            )

        candidates: dict[
            tuple[str, tuple[float, ...], Optional[str], tuple[float, float, float, float]],
            tuple[
                _TrustedTextLine,
                ParsedOpeningLabel,
                Optional[str],
                tuple[float, ...],
                bool,
            ],
        ] = {}
        for line in self._trusted_text_lines_for_opening(opening):
            parsed = parse_opening_label_dimensions(line.text)
            if parsed is None or not _label_matches_owned_opening(line, primaries, siblings):
                continue
            if not all(self._authenticate_word_observation(opening, oid, line.bbox) for oid in line.observation_ids):
                continue
            suffix_kind, suffix_conflict = _semantic_kind_evidence(parsed.suffix_text)
            authenticated_kinds = tuple(
                kind
                for kind in (
                    structural_kind,
                    suffix_kind,
                    authenticated_label_kind,
                )
                if kind is not None
            )
            if suffix_conflict or len(set(authenticated_kinds)) > 1:
                return self._store(
                    key,
                    _blocked(
                        EvidenceResolutionStatus.CONFLICT,
                        OPENING_LABEL_DIMENSION_SEMANTIC_CONFLICT,
                    ),
                )
            semantic_kind = (
                authenticated_kinds[0] if authenticated_kinds else None
            )
            line_source_ids = {
                str(value)
                for value in line.observation_ids
                if str(value)
            }
            semantic_evidence_owns_line = (
                authenticated_label_kind is not None
                and bool(authenticated_label_source_ids)
                and authenticated_label_source_ids.issubset(line_source_ids)
            )
            owned_values = _resolve_owned_dimension_values_mm(
                parsed,
                opening_record_id=opening.record_id,
                semantic_kind=semantic_kind,
                authenticated_semantic_evidence=semantic_evidence_owns_line,
            )
            if owned_values is None:
                continue
            resolved_values_mm, compact_used = owned_values
            signature = (
                parsed.raw_text.lower(),
                resolved_values_mm,
                semantic_kind,
                tuple(round(value, 4) for value in line.bbox),
            )
            candidates.setdefault(
                signature,
                (line, parsed, semantic_kind, resolved_values_mm, compact_used),
            )
        if not candidates:
            return self._store(
                key,
                _blocked(
                    EvidenceResolutionStatus.ABSTAINED,
                    OPENING_LABEL_DIMENSION_TEXT_UNAVAILABLE,
                ),
            )
        if len(candidates) != 1:
            filtered_candidates = {
                sig: cand
                for sig, cand in candidates.items()
                if cand[1].suffix_text or len(cand[1].dimension_tokens) > 1
            }
            if len(filtered_candidates) == 1:
                candidates = filtered_candidates

        if len(candidates) != 1:
            return self._store(
                key,
                _blocked(
                    EvidenceResolutionStatus.CONFLICT,
                    OPENING_LABEL_DIMENSION_AMBIGUOUS,
                ),
            )

        (
            line,
            parsed,
            semantic_kind,
            resolved_values_mm,
            compact_used,
        ) = next(iter(candidates.values()))
        payload = {
            "schema_version": OPENING_LABEL_DIMENSION_SCHEMA_VERSION,
            "opening_record_id": opening.record_id,
            "page_id": opening.page_id,
            "viewport_id": opening.viewport_id,
            "source_text_observation_ids": tuple(sorted(line.observation_ids)),
            "raw_text": parsed.raw_text,
            "dimension_values_mm": resolved_values_mm,
            "compact_hundreds_used": compact_used,
            "semantic_kind": semantic_kind,
        }
        evidence = OpeningLabelDimensionEvidence(
            evidence_id=stable_contract_id(
                "opening_label_dimension",
                payload,
                digest_chars=32,
            ),
            opening_record_id=opening.record_id,
            page_id=opening.page_id,
            viewport_id=opening.viewport_id,
            source_text_observation_ids=tuple(sorted(line.observation_ids)),
            raw_text=parsed.raw_text,
            dimension_values_mm=resolved_values_mm,
            semantic_kind=semantic_kind,
            area_m2=_area_from_dimension_values(resolved_values_mm),
        )
        return self._store(
            key,
            OpeningLabelDimensionResult(
                status=EvidenceResolutionStatus.CORROBORATED,
                reason_codes=(OPENING_LABEL_DIMENSION_RESOLVED,),
                evidence=evidence,
            ),
        )

    def ordered_compact_axes_shadow(self, selector: ObservationSelector) -> OpeningLabelDimensionResult:
        """Reissue owned HHWW axis facts separately from the legacy area row.

        The existing source convention reader defines HHWW as nominal height
        then width. An explicit type plus four-digit code may resolve those
        two axes only AFTER this producer has proved exact physical ownership.
        No host-frame, rough-opening, vertical placement or count is inferred.
        Legacy publisher/authority results remain immutable and unchanged.
        """
        base = self.publish_scope(selector)
        evidence = base.evidence
        if base.status is not EvidenceResolutionStatus.CORROBORATED or evidence is None:
            return base
        from pb_source_plan_opening_callout import (
            classify_compact_source_opening_text, _compact_dimensions_mm,
        )
        match = _COMPACT_CODE_RE.fullmatch(evidence.raw_text)
        kind, conflict = classify_compact_source_opening_text(evidence.raw_text)
        axes = None if match is None or conflict or kind != evidence.semantic_kind else (
            _compact_dimensions_mm(match.group("code"), kind))
        if (axes is None or len(evidence.dimension_values_mm) != 2
                or tuple(evidence.dimension_values_mm) != (axes[1], axes[0])):
            return _blocked(EvidenceResolutionStatus.ABSTAINED,
                            "opening_label_compact_axis_order_unresolved")
        width, height = axes
        ordered = replace(evidence,
            evidence_id=stable_contract_id("opening_label_compact_axes_shadow", {
                "parent_label_evidence_id": evidence.evidence_id,
                "opening_record_id": evidence.opening_record_id,
                "source_text_observation_ids": evidence.source_text_observation_ids,
                "width_mm": width, "height_mm": height,
            }, digest_chars=32),
            axis_order_resolved=True, width_mm=width, height_mm=height,
            basis="figured_compact_HHWW_nominal_axes_shadow")
        return OpeningLabelDimensionResult(
            status=EvidenceResolutionStatus.CORROBORATED,
            reason_codes=(OPENING_LABEL_DIMENSION_RESOLVED,
                          "opening_label_nominal_compact_axes_shadow"),
            evidence=ordered)

    def _store(self, key: _Key, result: OpeningLabelDimensionResult) -> OpeningLabelDimensionResult:
        existing = self._results.get(key)
        if existing is not None and existing != result:
            raise RuntimeError("opening-label dimension producer equivocation")
        self._results[key] = result
        return result

    def authority(self) -> "OpeningLabelDimensionAuthority":
        return OpeningLabelDimensionAuthority(
            MappingProxyType(dict(self._results)),
            _seal=_AUTHORITY_SEAL,
        )


class OpeningLabelDimensionAuthority:
    def __init__(
        self,
        results: Mapping[_Key, OpeningLabelDimensionResult],
        *,
        _seal: object = None,
    ) -> None:
        if _seal is not _AUTHORITY_SEAL:
            raise TypeError("OpeningLabelDimensionAuthority is producer-owned")
        self._results = MappingProxyType(dict(results))

    def resolve(self, opening: PhysicalOpeningExistenceRecord) -> OpeningLabelDimensionResult:
        if type(opening) is not PhysicalOpeningExistenceRecord:
            raise TypeError("opening must be PhysicalOpeningExistenceRecord")
        key = (
            opening.document_id,
            opening.revision_id,
            opening.source_sha256,
            opening.snapshot_id,
            opening.record_id,
        )
        return self._results.get(
            key,
            _blocked(
                EvidenceResolutionStatus.ABSTAINED,
                OPENING_LABEL_DIMENSION_UNAVAILABLE,
            ),
        )


__all__ = [
    "OPENING_LABEL_DIMENSION_AMBIGUOUS",
    "OPENING_LABEL_DIMENSION_GEOMETRY_UNAVAILABLE",
    "OPENING_LABEL_DIMENSION_RESOLVED",
    "OPENING_LABEL_DIMENSION_SCHEMA_VERSION",
    "OPENING_LABEL_DIMENSION_SEMANTIC_CONFLICT",
    "OPENING_LABEL_DIMENSION_SOURCE_SCOPE_UNAVAILABLE",
    "OPENING_LABEL_DIMENSION_TEXT_UNAVAILABLE",
    "OPENING_LABEL_DIMENSION_UNAVAILABLE",
    "OpeningLabelDimensionAuthority",
    "OpeningLabelDimensionEvidence",
    "OpeningLabelDimensionProducer",
    "OpeningLabelDimensionResult",
    "ParsedOpeningLabel",
    "parse_opening_label_dimensions",
]
