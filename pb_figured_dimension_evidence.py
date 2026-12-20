"""Figured-dimension evidence extraction and binding (Phase F.13 completion).

This module closes the raw-evidence gap deliberately left by
``pb_dimension_graph_constraint_engine``.  It converts native PDF text,
vector linework, and explicitly transformed OCR candidates into traceable
``DimensionObservation`` records without conflating four distinct concepts:

1. observed page geometry (PDF vector segments),
2. figured-dimension constraints (printed dimension values),
3. candidate bindings (dimension / witness-line associations), and
4. resolved construction geometry (owned by the F.13 constraint engine).

Important safety properties:
- project/file/benchmark identity is never an input to semantic decisions;
- non-dimension drafting tokens are typed rather than value-blacklisted;
- OCR does not overwrite native evidence -- both candidates are preserved;
- raster coordinates require an explicit transform before they can be mixed
  with PDF-point coordinates;
- figured dimensions do not require drawing scale, while scaled vector
  measurements require a page-matched usable ScaleCalibration;
- ambiguous line/witness association fails closed rather than picking the
  value or geometry that looks most convenient.
"""
from __future__ import annotations

from pb_shared_native_vector_inventory import shared_native_drawings, shared_native_words

from bisect import bisect_left, bisect_right
from collections import OrderedDict
from dataclasses import dataclass, field
from enum import Enum
import math
import re
import statistics
import threading
from typing import Any, Iterable, Optional, Sequence

from pb_dimension_graph_constraint_engine import (
    ConstraintStatus,
    DimensionChain,
    DimensionObservation,
    DimensionOrientation,
    reconcile_duplicate_observations,
)
from pb_drawing_evidence_binding import DrawingViewType
from pb_geometry_takeoff_model import (
    AuthorityStatus,
    MeasurementAuthorityType,
    ScaleCalibration,
)
from pb_page_scale_calibration_authority import measurement_authority_for_page_scale


class CoordinateSpace(str, Enum):
    PDF_POINTS = "pdf_points"
    RASTER_PIXELS = "raster_pixels"


class DimensionTokenKind(str, Enum):
    LINEAR_DIMENSION = "linear_dimension"
    SCALE = "scale"
    DRAWING_REFERENCE = "drawing_reference"
    ROOM_NUMBER = "room_number"
    OPENING_TAG = "opening_tag"
    GRID_LABEL = "grid_label"
    REVISION = "revision"
    YEAR = "year"
    SHEET_NUMBER = "sheet_number"
    DRAWING_NUMBER = "drawing_number"
    OTHER = "other"


class BindingStatus(str, Enum):
    WITNESS_BOUND = "witness_bound"
    LINE_BOUND = "line_bound"
    PARTIAL_WITNESS = "partial_witness"
    AMBIGUOUS = "ambiguous"
    UNSUPPORTED = "unsupported"


class DimensionEvidenceTier(str, Enum):
    WITNESS_BOUND = "witness_bound"
    LINE_BOUND = "line_bound"
    TEXT_ONLY = "text_only"
    OCR_ONLY = "ocr_only"
    CONFLICT = "conflict"


@dataclass(frozen=True)
class TypedDimensionToken:
    raw_text: str
    kind: str
    value: Optional[float] = None
    unit: Optional[str] = None
    normalized_text: str = ""
    reason: str = ""

    @property
    def is_linear_dimension(self) -> bool:
        return self.kind == DimensionTokenKind.LINEAR_DIMENSION.value and self.value is not None


@dataclass(frozen=True)
class ObservedGeometrySegment:
    segment_id: str
    source_page: int
    start: tuple[float, float]
    end: tuple[float, float]
    coordinate_space: str = CoordinateSpace.PDF_POINTS.value
    view_id: str = ""
    source_path_index: Optional[int] = None
    stroke_width_pt: Optional[float] = None
    stroke_color_rgb: Optional[tuple[float, float, float]] = None

    @property
    def dx(self) -> float:
        return self.end[0] - self.start[0]

    @property
    def dy(self) -> float:
        return self.end[1] - self.start[1]

    @property
    def length(self) -> float:
        return math.hypot(self.dx, self.dy)

    @property
    def orientation(self) -> str:
        dx = self.end[0] - self.start[0]
        dy = self.end[1] - self.start[1]
        if dx == 0.0 and dy == 0.0:
            return DimensionOrientation.UNKNOWN.value
        # Axis classification is relative to the segment itself; no project
        # units or scale assumptions are involved.
        adx = abs(dx)
        ady = abs(dy)
        if adx >= ady * 4.0:
            return DimensionOrientation.HORIZONTAL.value
        if ady >= adx * 4.0:
            return DimensionOrientation.VERTICAL.value
        return DimensionOrientation.UNKNOWN.value


@dataclass(frozen=True)
class RasterCoordinateTransform:
    """Explicit raster-pixel -> PDF-point transform for one page.

    OCR boxes must never be mixed with PDF vector coordinates without this
    information. Rotation is intentionally explicit and limited to the four
    lossless page rotations used by the metamorphic suite.
    """

    page_width_pt: float
    page_height_pt: float
    raster_width_px: float
    raster_height_px: float
    rotation_deg: int = 0

    def __post_init__(self) -> None:
        if self.page_width_pt <= 0 or self.page_height_pt <= 0:
            raise ValueError("PDF page dimensions must be positive")
        if self.raster_width_px <= 0 or self.raster_height_px <= 0:
            raise ValueError("Raster dimensions must be positive")
        if self.rotation_deg not in (0, 90, 180, 270):
            raise ValueError("rotation_deg must be one of 0, 90, 180, 270")

    def point_to_pdf(self, point: tuple[float, float]) -> tuple[float, float]:
        x_px, y_px = point
        x = x_px * self.page_width_pt / self.raster_width_px
        y = y_px * self.page_height_pt / self.raster_height_px
        if self.rotation_deg == 0:
            return x, y
        if self.rotation_deg == 90:
            return self.page_width_pt - y, x
        if self.rotation_deg == 180:
            return self.page_width_pt - x, self.page_height_pt - y
        return y, self.page_height_pt - x

    def bbox_to_pdf(
        self, bbox: tuple[float, float, float, float]
    ) -> tuple[float, float, float, float]:
        x0, y0, x1, y1 = bbox
        points = [
            self.point_to_pdf((x0, y0)),
            self.point_to_pdf((x1, y0)),
            self.point_to_pdf((x0, y1)),
            self.point_to_pdf((x1, y1)),
        ]
        xs = [p[0] for p in points]
        ys = [p[1] for p in points]
        return min(xs), min(ys), max(xs), max(ys)


@dataclass(frozen=True)
class DimensionLayoutCalibration:
    """Page-derived spatial tolerances used for evidence association."""

    median_word_height_pt: float
    line_search_distance_pt: float
    witness_endpoint_distance_pt: float
    chain_axis_tolerance_pt: float


@dataclass
class DimensionAnchorBinding:
    observation_id: str
    status: str
    dimension_line_id: Optional[str] = None
    witness_line_ids: tuple[str, ...] = field(default_factory=tuple)
    endpoints: Optional[tuple[tuple[float, float], tuple[float, float]]] = None
    notes: list[str] = field(default_factory=list)


@dataclass
class DimensionCandidateGroup:
    group_id: str
    candidates: list[DimensionObservation]
    resolved: Optional[DimensionObservation]
    status: str
    notes: list[str] = field(default_factory=list)


@dataclass
class ScaledSegmentMeasurement:
    segment_id: str
    status: str
    length_m: Optional[float]
    authority: str
    notes: list[str] = field(default_factory=list)


@dataclass
class DimensionEvidenceBundle:
    observations: list[DimensionObservation] = field(default_factory=list)
    observed_geometry: list[ObservedGeometrySegment] = field(default_factory=list)
    bindings: list[DimensionAnchorBinding] = field(default_factory=list)
    candidate_groups: list[DimensionCandidateGroup] = field(default_factory=list)
    chains: list[DimensionChain] = field(default_factory=list)


# Typed grammar: identity-like drafting tokens are recognized by shape/context.
# No benchmark/project-specific values occur here.
_SCALE_RE = re.compile(r"^\s*\d+(?:\.\d+)?\s*:\s*\d+(?:\.\d+)?\s*$", re.I)
_REFERENCE_RE = re.compile(r"^\s*\d+\s*/\s*[A-Z]{1,4}\d{1,4}\s*$", re.I)
_DRAWING_NUMBER_RE = re.compile(r"^\s*[A-Z]{1,4}\d{2,4}\s*$", re.I)
_OPENING_TAG_RE = re.compile(r"^\s*(?:D|DR|W|WD)\s*[-_]?\s*\d{1,3}[A-Z]?\s*$", re.I)
_ROOM_RE = re.compile(r"^\s*(?:ROOM|RM)\s*[-:#]?\s*\d+[A-Z]?\s*$", re.I)
_GRID_RE = re.compile(r"^\s*GRID\s*[-:#]?\s*[A-Z0-9]+\s*$", re.I)
_REV_RE = re.compile(r"^\s*REV(?:ISION)?\s*[-:#]?\s*[A-Z0-9]+\s*$", re.I)
_SHEET_RE = re.compile(r"^\s*SHEET\s*[-:#]?\s*\d+\s*$", re.I)
_YEAR_RE = re.compile(r"^\s*(?:19|20)\d{2}\s*$")
_METRIC_MM_RE = re.compile(r"^\s*(\d+(?:[,.]\d+)?)\s*mm\s*$", re.I)
_METRIC_M_RE = re.compile(r"^\s*(\d+(?:\.\d+)?)\s*m\s*$", re.I)
_BARE_MM_RE = re.compile(r"^\s*(\d{2,5}|\d{1,2}[,.]\d{3})\s*$")
_IMPERIAL_RE = re.compile(
    r"^\s*(?:(\d+)\s*(?:'|ft))?\s*[-–]?\s*(?:(\d+(?:\.\d+)?)\s*(?:\"|in))?\s*$",
    re.I,
)
_YEARLIKE_PROMOTION_VIEW_TYPES = frozenset(
    {
        DrawingViewType.FLOOR_PLAN.value,
        DrawingViewType.ROOF_PLAN.value,
        DrawingViewType.ELEVATION.value,
        DrawingViewType.SECTION.value,
        DrawingViewType.DETAIL.value,
    }
)
_YEARLIKE_NON_DIMENSION_CONTEXT_RE = re.compile(
    r"\b(?:DATE|DATED|ISSUE|ISSUED|YEAR|REV|REVISION)\s*$",
    re.I,
)

_CONTEXT_KIND_PATTERNS: tuple[tuple[re.Pattern[str], str], ...] = (
    (re.compile(r"\b(?:ROOM|RM)\s*$", re.I), DimensionTokenKind.ROOM_NUMBER.value),
    (re.compile(r"\bGRID\s*$", re.I), DimensionTokenKind.GRID_LABEL.value),
    (re.compile(r"\bREV(?:ISION)?\s*$", re.I), DimensionTokenKind.REVISION.value),
    (re.compile(r"\bSHEET\s*$", re.I), DimensionTokenKind.SHEET_NUMBER.value),
    (re.compile(r"\b(?:DWG|DRAWING\s*NO)\s*$", re.I), DimensionTokenKind.DRAWING_NUMBER.value),
    (re.compile(r"\bSCALE\s*$", re.I), DimensionTokenKind.SCALE.value),
)


def classify_dimension_token(text: str, *, preceding_context: str = "") -> TypedDimensionToken:
    """Classify one dimension candidate using typed drafting grammar.

    Bare numbers are accepted as millimetres only after typed non-dimension
    forms and immediate drafting-label context have been rejected. This keeps
    ordinary dimension strings usable without creating value blacklists.
    """
    raw = text
    normalized = " ".join(text.strip().split())
    for pattern, kind in (
        (_SCALE_RE, DimensionTokenKind.SCALE.value),
        (_REFERENCE_RE, DimensionTokenKind.DRAWING_REFERENCE.value),
        (_ROOM_RE, DimensionTokenKind.ROOM_NUMBER.value),
        (_GRID_RE, DimensionTokenKind.GRID_LABEL.value),
        (_REV_RE, DimensionTokenKind.REVISION.value),
        (_SHEET_RE, DimensionTokenKind.SHEET_NUMBER.value),
        (_OPENING_TAG_RE, DimensionTokenKind.OPENING_TAG.value),
        (_YEAR_RE, DimensionTokenKind.YEAR.value),
        (_DRAWING_NUMBER_RE, DimensionTokenKind.DRAWING_NUMBER.value),
    ):
        if pattern.match(normalized):
            return TypedDimensionToken(raw, kind, normalized_text=normalized, reason="typed drafting token")

    ctx = preceding_context[-40:]
    for pattern, kind in _CONTEXT_KIND_PATTERNS:
        if pattern.search(ctx):
            return TypedDimensionToken(raw, kind, normalized_text=normalized, reason="typed preceding context")

    m = _METRIC_MM_RE.match(normalized)
    if m:
        value = float(m.group(1).replace(",", ""))
        return TypedDimensionToken(raw, DimensionTokenKind.LINEAR_DIMENSION.value, value, "mm", normalized)

    m = _METRIC_M_RE.match(normalized)
    if m:
        return TypedDimensionToken(raw, DimensionTokenKind.LINEAR_DIMENSION.value, float(m.group(1)), "m", normalized)

    # Imperial notation is accepted only when it contains an explicit foot or
    # inch marker. A bare number therefore never becomes imperial by guess.
    if "'" in normalized or '"' in normalized or re.search(r"\b(?:ft|in)\b", normalized, re.I):
        m = _IMPERIAL_RE.match(normalized)
        if m and (m.group(1) or m.group(2)):
            feet = float(m.group(1) or 0.0)
            inches = float(m.group(2) or 0.0)
            return TypedDimensionToken(
                raw,
                DimensionTokenKind.LINEAR_DIMENSION.value,
                feet * 12.0 + inches,
                "in",
                normalized,
            )

    m = _BARE_MM_RE.match(normalized)
    if m:
        cleaned = m.group(1).replace(",", "").replace(".", "")
        if _YEAR_RE.match(cleaned):
            return TypedDimensionToken(raw, DimensionTokenKind.YEAR.value, normalized_text=normalized)
        value = float(cleaned)
        # The F.13 engine owns the general plausible range; retain only
        # positive finite values here and let constraint semantics decide use.
        if math.isfinite(value) and value > 0:
            return TypedDimensionToken(raw, DimensionTokenKind.LINEAR_DIMENSION.value, value, "mm", normalized)

    return TypedDimensionToken(raw, DimensionTokenKind.OTHER.value, normalized_text=normalized, reason="no dimension grammar matched")


_PAGE_NATIVE_PARSE_CACHE_ATTR = "_pb_figured_dimension_native_parse_cache"


def _page_native_parse_cache(page: Any) -> Optional[dict[str, Any]]:
    try:
        cache = getattr(page, _PAGE_NATIVE_PARSE_CACHE_ATTR, None)
    except Exception:
        cache = None
    if isinstance(cache, dict):
        return cache
    cache = {}
    try:
        setattr(page, _PAGE_NATIVE_PARSE_CACHE_ATTR, cache)
    except Exception:
        return None
    return cache


def _native_words(page: Any) -> tuple:
    cache = _page_native_parse_cache(page)
    if isinstance(cache, dict) and "words" in cache:
        return cache["words"]
    words = shared_native_words(page)
    if isinstance(cache, dict):
        cache["words"] = words
    return words


def _native_word_orientations(page: Any, *, word_aligned: bool = False) -> dict[tuple[int, int], str]:
    """Return exact native text-line orientations keyed by word block/line.

    PyMuPDF word tuples carry block/line indices while the native text dict
    carries the corresponding source text direction. This is stronger than
    inferring orientation from an axis-aligned bbox, especially on rotated
    architectural sheets.

    The default ``get_text("dict")`` profile also numbers image blocks, while
    ``get_text("words")`` (where the lookup keys come from) uses TEXTFLAGS_WORDS and
    has none, so any image earlier in the content stream shifts every later
    (block, line) key and lends one line's direction to another word. With
    ``word_aligned=True`` the dict is read with TEXTFLAGS_WORDS so both sides
    number blocks identically. The default keeps the historical keys byte for
    byte until a reviewed promotion changes the producers' behaviour.
    """
    if type(word_aligned) is not bool:
        raise ValueError("word_aligned must be an explicit boolean")
    cache_key = "word_orientations_word_aligned" if word_aligned else "word_orientations"
    cache = _page_native_parse_cache(page)
    if isinstance(cache, dict) and cache_key in cache:
        return cache[cache_key]
    out: dict[tuple[int, int], str] = {}
    if word_aligned:
        # Imported here, outside the try, so a missing constant can never be swallowed into "no hints".
        import fitz

        text_flags: Optional[int] = fitz.TEXTFLAGS_WORDS
    else:
        text_flags = None
    try:
        data = (page.get_text("dict") if text_flags is None else page.get_text("dict", flags=text_flags)) or {}
    except Exception:
        data = {}
    for block_index, block in enumerate(data.get("blocks", []) or []):
        if int(block.get("type", 0)) != 0:
            continue
        for line_index, line in enumerate(block.get("lines", []) or []):
            direction = line.get("dir")
            if not isinstance(direction, (tuple, list)) or len(direction) < 2:
                continue
            try:
                dx, dy = float(direction[0]), float(direction[1])
            except (TypeError, ValueError):
                continue
            if not math.isfinite(dx) or not math.isfinite(dy):
                continue
            if abs(dx) >= abs(dy) * 4.0:
                out[(block_index, line_index)] = DimensionOrientation.HORIZONTAL.value
            elif abs(dy) >= abs(dx) * 4.0:
                out[(block_index, line_index)] = DimensionOrientation.VERTICAL.value
    if isinstance(cache, dict):
        cache[cache_key] = out
    return out


def _native_drawings(page: Any) -> tuple:
    # Preserve the original per-reader contract for synthetic page adapters;
    # real PDF pages use the bounded shared inventory and its mutation guard.
    import fitz
    if isinstance(page, fitz.Page):
        return shared_native_drawings(page)
    cache = _page_native_parse_cache(page)
    if isinstance(cache, dict) and "drawings" in cache:
        return cache["drawings"]
    drawings = tuple(page.get_drawings() or ())
    if isinstance(cache, dict):
        cache["drawings"] = drawings
    return drawings


def calibrate_dimension_layout_from_word_heights(
    word_heights_pt: Sequence[float],
) -> DimensionLayoutCalibration:
    """Derive dimension-association tolerances from source typography heights.

    The relationship multipliers are the existing figured-dimension contract;
    this helper simply makes the same page-derived calibration reusable by
    producer-owned consumers that already hold authenticated native word
    geometry without reopening/parsing the PDF page.
    """
    heights = [
        float(value)
        for value in word_heights_pt
        if math.isfinite(float(value)) and float(value) > 0.0
    ]
    median_h = statistics.median(heights) if heights else 8.0
    return DimensionLayoutCalibration(
        median_word_height_pt=median_h,
        line_search_distance_pt=max(median_h * 2.0, 2.0),
        witness_endpoint_distance_pt=max(median_h * 1.5, 2.0),
        chain_axis_tolerance_pt=max(median_h * 0.55, 1.0),
    )


def calibrate_dimension_layout(page: Any) -> DimensionLayoutCalibration:
    """Derive spatial association tolerances from this page's own typography."""
    heights = [
        float(w[3] - w[1])
        for w in _native_words(page)
        if float(w[3] - w[1]) > 0
    ]
    return calibrate_dimension_layout_from_word_heights(heights)


def _xy(point: Any) -> tuple[float, float]:
    if hasattr(point, "x") and hasattr(point, "y"):
        return float(point.x), float(point.y)
    return float(point[0]), float(point[1])


def extract_vector_segments(
    page: Any,
    *,
    page_num: int,
    view_id: str = "",
) -> list[ObservedGeometrySegment]:
    """Extract native vector line segments without assigning construction meaning."""
    segments: list[ObservedGeometrySegment] = []
    for path_index, path in enumerate(_native_drawings(page)):
        for item_index, item in enumerate(path.get("items", [])):
            if not item:
                continue
            kind = item[0]
            if kind == "l" and len(item) >= 3:
                start, end = _xy(item[1]), _xy(item[2])
                if start == end:
                    continue
                segments.append(
                    ObservedGeometrySegment(
                        segment_id=f"vec_p{page_num}_{path_index}_{item_index}",
                        source_page=page_num,
                        start=start,
                        end=end,
                        view_id=view_id,
                        source_path_index=path_index,
                        stroke_width_pt=(
                            float(path.get("width"))
                            if path.get("width") is not None
                            else None
                        ),
                        stroke_color_rgb=(
                            tuple(float(value) for value in path.get("color")[:3])
                            if isinstance(path.get("color"), (tuple, list))
                            and len(path.get("color")) >= 3
                            else None
                        ),
                    )
                )
            elif kind == "re" and len(item) >= 2:
                rect = item[1]
                x0, y0, x1, y1 = float(rect.x0), float(rect.y0), float(rect.x1), float(rect.y1)
                for edge_index, (start, end) in enumerate((
                    ((x0, y0), (x1, y0)),
                    ((x1, y0), (x1, y1)),
                    ((x1, y1), (x0, y1)),
                    ((x0, y1), (x0, y0)),
                )):
                    if start != end:
                        segments.append(
                            ObservedGeometrySegment(
                                segment_id=f"vec_p{page_num}_{path_index}_{item_index}_e{edge_index}",
                                source_page=page_num,
                                start=start,
                                end=end,
                                view_id=view_id,
                                source_path_index=path_index,
                                stroke_width_pt=(
                                    float(path.get("width"))
                                    if path.get("width") is not None
                                    else None
                                ),
                                stroke_color_rgb=(
                                    tuple(float(value) for value in path.get("color")[:3])
                                    if isinstance(path.get("color"), (tuple, list))
                                    and len(path.get("color")) >= 3
                                    else None
                                ),
                            )
                        )
    return segments


def _bbox_center(bbox: tuple[float, float, float, float]) -> tuple[float, float]:
    return (bbox[0] + bbox[2]) / 2.0, (bbox[1] + bbox[3]) / 2.0


def _axis_distance(point: tuple[float, float], segment: ObservedGeometrySegment) -> float:
    if segment.orientation == DimensionOrientation.HORIZONTAL.value:
        return abs(point[1] - (segment.start[1] + segment.end[1]) / 2.0)
    if segment.orientation == DimensionOrientation.VERTICAL.value:
        return abs(point[0] - (segment.start[0] + segment.end[0]) / 2.0)
    return float("inf")


def _projection_contains(point: tuple[float, float], segment: ObservedGeometrySegment, margin: float) -> bool:
    if segment.orientation == DimensionOrientation.HORIZONTAL.value:
        lo, hi = sorted((segment.start[0], segment.end[0]))
        return lo - margin <= point[0] <= hi + margin
    if segment.orientation == DimensionOrientation.VERTICAL.value:
        lo, hi = sorted((segment.start[1], segment.end[1]))
        return lo - margin <= point[1] <= hi + margin
    return False


def _intersection_with_perpendicular(
    dimension_line: ObservedGeometrySegment,
    witness: ObservedGeometrySegment,
    tolerance: float,
) -> Optional[tuple[float, float]]:
    if dimension_line.orientation == DimensionOrientation.HORIZONTAL.value and witness.orientation == DimensionOrientation.VERTICAL.value:
        y = (dimension_line.start[1] + dimension_line.end[1]) / 2.0
        x = (witness.start[0] + witness.end[0]) / 2.0
        wy0, wy1 = sorted((witness.start[1], witness.end[1]))
        dx0, dx1 = sorted((dimension_line.start[0], dimension_line.end[0]))
        if wy0 - tolerance <= y <= wy1 + tolerance and dx0 - tolerance <= x <= dx1 + tolerance:
            return x, y
    if dimension_line.orientation == DimensionOrientation.VERTICAL.value and witness.orientation == DimensionOrientation.HORIZONTAL.value:
        x = (dimension_line.start[0] + dimension_line.end[0]) / 2.0
        y = (witness.start[1] + witness.end[1]) / 2.0
        wx0, wx1 = sorted((witness.start[0], witness.end[0]))
        dy0, dy1 = sorted((dimension_line.start[1], dimension_line.end[1]))
        if wx0 - tolerance <= x <= wx1 + tolerance and dy0 - tolerance <= y <= dy1 + tolerance:
            return x, y
    return None


def _merge_text_split_line_fragments(
    observation_bbox: tuple[float, float, float, float],
    seg_a: ObservedGeometrySegment,
    seg_b: ObservedGeometrySegment,
    *,
    axis_tolerance: float,
    text_margin: float,
) -> Optional[ObservedGeometrySegment]:
    """Merge two same-orientation, same-axis-coordinate line fragments into
    one logical dimension line when the gap between them is consistent with
    the observation's own figured-dimension text sitting directly on the
    line (a common CAD convention: the line is drawn right up to the text
    bbox on each side, breaking one visual line into two vector fragments).

    Never merges fragments whose gap does not bracket the observation's own
    text -- two genuinely separate, merely coincidentally-aligned dimension
    lines elsewhere on the page must not be merged. Overlapping fragments
    (not a clean split) are also refused.
    """
    if seg_a.orientation != seg_b.orientation:
        return None
    orientation = seg_a.orientation
    if orientation not in (DimensionOrientation.HORIZONTAL.value, DimensionOrientation.VERTICAL.value):
        return None

    if orientation == DimensionOrientation.HORIZONTAL.value:
        axis_a = (seg_a.start[1] + seg_a.end[1]) / 2.0
        axis_b = (seg_b.start[1] + seg_b.end[1]) / 2.0
        along_a = sorted((seg_a.start[0], seg_a.end[0]))
        along_b = sorted((seg_b.start[0], seg_b.end[0]))
        text_lo, text_hi = observation_bbox[0], observation_bbox[2]
    else:
        axis_a = (seg_a.start[0] + seg_a.end[0]) / 2.0
        axis_b = (seg_b.start[0] + seg_b.end[0]) / 2.0
        along_a = sorted((seg_a.start[1], seg_a.end[1]))
        along_b = sorted((seg_b.start[1], seg_b.end[1]))
        text_lo, text_hi = observation_bbox[1], observation_bbox[3]

    if abs(axis_a - axis_b) > axis_tolerance:
        return None

    if along_a[1] <= along_b[0]:
        gap_lo, gap_hi = along_a[1], along_b[0]
        far_lo, far_hi = along_a[0], along_b[1]
    elif along_b[1] <= along_a[0]:
        gap_lo, gap_hi = along_b[1], along_a[0]
        far_lo, far_hi = along_b[0], along_a[1]
    else:
        return None  # overlapping fragments -- not a clean text-gap split

    # The gap between the two fragments must bracket the observation's own
    # text span (the reason the line was split in the first place), and must
    # not be so much larger than the text that unrelated line ends elsewhere
    # on the page are being stitched together.
    if not (gap_lo <= text_hi + text_margin and gap_hi >= text_lo - text_margin):
        return None
    if (gap_hi - gap_lo) > (text_hi - text_lo) + 2.0 * text_margin:
        return None

    merged_axis = (axis_a + axis_b) / 2.0
    merged_id = f"{seg_a.segment_id}+{seg_b.segment_id}"
    if orientation == DimensionOrientation.HORIZONTAL.value:
        start, end = (far_lo, merged_axis), (far_hi, merged_axis)
    else:
        start, end = (merged_axis, far_lo), (merged_axis, far_hi)
    return ObservedGeometrySegment(
        segment_id=merged_id,
        source_page=seg_a.source_page,
        start=start,
        end=end,
        coordinate_space=seg_a.coordinate_space,
        view_id=seg_a.view_id or seg_b.view_id,
    )


def _segment_source_luminance(
    segment: ObservedGeometrySegment,
) -> Optional[float]:
    color = segment.stroke_color_rgb
    if color is None or len(color) != 3:
        return None
    if not all(math.isfinite(float(value)) for value in color):
        return None
    return (float(color[0]) + float(color[1]) + float(color[2])) / 3.0


def _candidate_has_complete_witness_system(
    candidate: ObservedGeometrySegment,
    same_scope: Sequence[ObservedGeometrySegment],
    calibration: DimensionLayoutCalibration,
    *,
    _scope_index: Optional[_VectorScopeIndex] = None,
    _obs_view_id: str = "",
    _excluded_paths: frozenset[int] = frozenset(),
) -> bool:
    """True only when both physical endpoints have distinct witness support.

    This is a tie-break proof only. It does not create dimension semantics or
    measurement authority by itself; the figured-text observation already owns
    those semantics. Coincident witness fragments are collapsed at exact source
    geometry tolerance, matching the final binder's endpoint logic.
    """
    if _scope_index is not None:
        witness_hits = _scope_index.query_perpendicular_witness_hits(
            candidate,
            obs_view_id=_obs_view_id,
            tolerance=calibration.witness_endpoint_distance_pt,
            excluded_paths=_excluded_paths,
        )
    else:
        witness_hits = []
        for segment in same_scope:
            if segment.segment_id == candidate.segment_id:
                continue
            intersection = _intersection_with_perpendicular(
                candidate,
                segment,
                calibration.witness_endpoint_distance_pt,
            )
            if intersection is not None:
                witness_hits.append((segment, intersection))

    coincidence_tolerance = 1e-3
    unique_hits: list[tuple[ObservedGeometrySegment, tuple[float, float]]] = []
    for segment, point in sorted(
        witness_hits,
        key=lambda hit: (hit[1][0], hit[1][1], hit[0].segment_id),
    ):
        if not any(
            math.hypot(point[0] - prior[0], point[1] - prior[1])
            <= coincidence_tolerance
            for _, prior in unique_hits
        ):
            unique_hits.append((segment, point))

    if candidate.orientation == DimensionOrientation.HORIZONTAL.value:
        start_coord, end_coord = sorted((candidate.start[0], candidate.end[0]))
        along = lambda hit: hit[1][0]
    elif candidate.orientation == DimensionOrientation.VERTICAL.value:
        start_coord, end_coord = sorted((candidate.start[1], candidate.end[1]))
        along = lambda hit: hit[1][1]
    else:
        return False

    def nearest(target: float):
        eligible = [
            hit
            for hit in unique_hits
            if abs(along(hit) - target)
            <= calibration.witness_endpoint_distance_pt
        ]
        if not eligible:
            return None
        return min(
            eligible,
            key=lambda hit: (
                abs(along(hit) - target),
                hit[0].segment_id,
            ),
        )

    first = nearest(start_coord)
    last = nearest(end_coord)
    return (
        first is not None
        and last is not None
        and first[1] != last[1]
    )


def _candidate_brackets_text_span(
    candidate: ObservedGeometrySegment,
    observation_bbox: Sequence[float],
    *,
    text_orientation_hint: Optional[str],
    calibration: DimensionLayoutCalibration,
) -> bool:
    """Whether one source line spans beyond both ends of its figured text.

    This is only a positive tie-break witness. A nearby same-orientation line
    does not win unless it independently encloses the native text extent along
    the dimension axis with a small producer-derived margin.
    """
    if len(observation_bbox) < 4:
        return False
    margin = calibration.median_word_height_pt * 0.25
    if text_orientation_hint == DimensionOrientation.HORIZONTAL.value:
        lo, hi = sorted((float(candidate.start[0]), float(candidate.end[0])))
        return (
            lo <= float(observation_bbox[0]) - margin
            and hi >= float(observation_bbox[2]) + margin
        )
    if text_orientation_hint == DimensionOrientation.VERTICAL.value:
        lo, hi = sorted((float(candidate.start[1]), float(candidate.end[1])))
        return (
            lo <= float(observation_bbox[1]) - margin
            and hi >= float(observation_bbox[3]) + margin
        )
    return False


def _unique_orientation_witness_winner(
    candidates: Sequence[ObservedGeometrySegment],
    *,
    observation_bbox: Sequence[float],
    text_orientation_hint: Optional[str],
    same_scope: Sequence[ObservedGeometrySegment],
    calibration: DimensionLayoutCalibration,
    _scope_index: Optional[_VectorScopeIndex] = None,
    _obs_view_id: str = "",
    _excluded_paths: frozenset[int] = frozenset(),
) -> Optional[ObservedGeometrySegment]:
    """Return one source-proven orientation+witness+span winner.

    Native text orientation is never sufficient alone. The winner must match
    native text orientation, independently prove a complete two-endpoint
    witness system, and physically bracket the native text span. If more than
    one tied candidate satisfies all three source predicates, remain ambiguous.
    """
    if text_orientation_hint not in (
        DimensionOrientation.HORIZONTAL.value,
        DimensionOrientation.VERTICAL.value,
    ):
        return None
    witness_complete = [
        candidate
        for candidate in candidates
        if candidate.orientation == text_orientation_hint
        and _candidate_has_complete_witness_system(
            candidate,
            same_scope,
            calibration,
            _scope_index=_scope_index,
            _obs_view_id=_obs_view_id,
            _excluded_paths=_excluded_paths,
        )
    ]
    if len(witness_complete) == 1:
        candidate = witness_complete[0]
        if not _candidate_brackets_text_span(
            candidate,
            observation_bbox,
            text_orientation_hint=text_orientation_hint,
            calibration=calibration,
        ):
            return None
        return candidate

    # Some PDFs expose one closed/native path as several axis-aligned edge
    # fragments. Those fragments can each look witness-complete even though
    # they are siblings from one source path rather than independent dimension
    # systems. A single bracketing candidate may win only when its source path
    # is unique and every other complete competitor belongs to a repeated
    # source-path fragment family. Distinct complete source paths remain
    # ambiguous.
    bracketing = [
        candidate
        for candidate in witness_complete
        if _candidate_brackets_text_span(
            candidate,
            observation_bbox,
            text_orientation_hint=text_orientation_hint,
            calibration=calibration,
        )
    ]
    if len(bracketing) != 1:
        return None
    candidate = bracketing[0]
    if candidate.source_path_index is None:
        return None
    path_counts: dict[int, int] = {}
    for item in witness_complete:
        if item.source_path_index is None:
            return None
        path_counts[int(item.source_path_index)] = (
            path_counts.get(int(item.source_path_index), 0) + 1
        )
    winner_path = int(candidate.source_path_index)
    if path_counts.get(winner_path) != 1:
        return None
    competitor_counts = [
        count
        for path_index, count in path_counts.items()
        if path_index != winner_path
    ]
    if not competitor_counts or not all(count > 1 for count in competitor_counts):
        return None
    return candidate


def _strict_style_dominator(
    candidates: Sequence[ObservedGeometrySegment],
) -> Optional[ObservedGeometrySegment]:
    """Return one strict darker+thicker source-graphic-state winner.

    This is deliberately a tie-breaker, never a primary dimension detector.
    Equal, missing, or mixed source style remains ambiguous.
    """
    if len(candidates) < 2:
        return candidates[0] if candidates else None
    winners: list[ObservedGeometrySegment] = []
    for candidate in candidates:
        width = candidate.stroke_width_pt
        luminance = _segment_source_luminance(candidate)
        if (
            width is None
            or not math.isfinite(float(width))
            or float(width) <= 0.0
            or luminance is None
        ):
            continue
        dominates = True
        for other in candidates:
            if other is candidate:
                continue
            other_width = other.stroke_width_pt
            other_luminance = _segment_source_luminance(other)
            if (
                other_width is None
                or not math.isfinite(float(other_width))
                or float(other_width) <= 0.0
                or other_luminance is None
                or not (float(width) > float(other_width) + 1e-9)
                or not (luminance < other_luminance - 1e-9)
            ):
                dominates = False
                break
        if dominates:
            winners.append(candidate)
    return winners[0] if len(winners) == 1 else None


# Pre-extracted closed 4-edge rectangle descriptor:
# (px0, py0, px1, py1, max_edge_deviation, path_index)
_FourEdgeRect = tuple[float, float, float, float, float, int]
_HSegEntry = tuple[float, float, float, ObservedGeometrySegment]  # (y_mid, x_lo, x_hi, seg)
_VSegEntry = tuple[float, float, float, ObservedGeometrySegment]  # (x_mid, y_lo, y_hi, seg)


def _extract_four_edge_rect_candidates(
    segments: Sequence[ObservedGeometrySegment],
) -> tuple[tuple[_FourEdgeRect, ...], tuple[float, ...]]:
    """Pre-extract every 4-edge axis-aligned rectangle path once, sorted by px0."""
    by_path: dict[int, list[ObservedGeometrySegment]] = {}
    for segment in segments:
        if segment.source_path_index is None:
            continue
        by_path.setdefault(int(segment.source_path_index), []).append(segment)

    horiz_val = DimensionOrientation.HORIZONTAL.value
    vert_val = DimensionOrientation.VERTICAL.value
    rects: list[_FourEdgeRect] = []
    for path_index, path_segments in by_path.items():
        if len(path_segments) != 4:
            continue
        horizontal: list[ObservedGeometrySegment] = []
        vertical: list[ObservedGeometrySegment] = []
        for segment in path_segments:
            ori = segment.orientation
            if ori == horiz_val:
                horizontal.append(segment)
            elif ori == vert_val:
                vertical.append(segment)
            else:
                break
        if len(horizontal) != 2 or len(vertical) != 2:
            continue

        s0 = path_segments[0]
        px0 = px1 = float(s0.start[0])
        py0 = py1 = float(s0.start[1])
        for segment in path_segments:
            for point in (segment.start, segment.end):
                px = float(point[0])
                py = float(point[1])
                if px < px0:
                    px0 = px
                elif px > px1:
                    px1 = px
                if py < py0:
                    py0 = py
                elif py > py1:
                    py1 = py

        max_dev = 0.0
        for segment in horizontal:
            y0 = float(segment.start[1])
            y1 = float(segment.end[1])
            d0 = abs(y0 - py0)
            d1 = abs(y0 - py1)
            d = d0 if d0 < d1 else d1
            if d > max_dev:
                max_dev = d
            d0 = abs(y1 - py0)
            d1 = abs(y1 - py1)
            d = d0 if d0 < d1 else d1
            if d > max_dev:
                max_dev = d
        for segment in vertical:
            x0 = float(segment.start[0])
            x1 = float(segment.end[0])
            d0 = abs(x0 - px0)
            d1 = abs(x0 - px1)
            d = d0 if d0 < d1 else d1
            if d > max_dev:
                max_dev = d
            d0 = abs(x1 - px0)
            d1 = abs(x1 - px1)
            d = d0 if d0 < d1 else d1
            if d > max_dev:
                max_dev = d
        rects.append((px0, py0, px1, py1, max_dev, path_index))

    rects.sort(key=lambda item: item[0])
    return tuple(rects), tuple(item[0] for item in rects)


def _tight_text_enclosure_path_indices_from_rects(
    observation_bbox: Sequence[float],
    rect_candidates: tuple[_FourEdgeRect, ...],
    rect_px0s: tuple[float, ...],
    calibration: DimensionLayoutCalibration,
) -> frozenset[int]:
    if not rect_candidates or len(observation_bbox) < 4:
        return frozenset()
    try:
        ox0, oy0, ox1, oy1 = (float(observation_bbox[i]) for i in range(4))
    except (TypeError, ValueError):
        return frozenset()
    if not (
        math.isfinite(ox0)
        and math.isfinite(oy0)
        and math.isfinite(ox1)
        and math.isfinite(oy1)
    ):
        return frozenset()

    edge_tolerance = max(
        1e-3,
        float(calibration.median_word_height_pt) * 0.20,
    )
    lo = bisect_left(rect_px0s, ox0 - edge_tolerance)
    hi = bisect_right(rect_px0s, ox0 + edge_tolerance)
    if lo >= hi:
        return frozenset()
    excluded: set[int] = set()
    for idx in range(lo, hi):
        px0, py0, px1, py1, max_dev, path_index = rect_candidates[idx]
        if max_dev > edge_tolerance:
            continue
        if (
            abs(px0 - ox0) <= edge_tolerance
            and abs(py0 - oy0) <= edge_tolerance
            and abs(px1 - ox1) <= edge_tolerance
            and abs(py1 - oy1) <= edge_tolerance
        ):
            excluded.add(path_index)
    return frozenset(excluded)


class _VectorScopeIndex:
    """Exact-parity sorted spatial index over axis-aligned PDF-point segments."""

    __slots__ = ("rect_candidates", "rect_px0s", "pages")

    def __init__(self, segments: Sequence[ObservedGeometrySegment]) -> None:
        self.rect_candidates, self.rect_px0s = _extract_four_edge_rect_candidates(segments)
        pdf_space = CoordinateSpace.PDF_POINTS.value
        horiz_val = DimensionOrientation.HORIZONTAL.value
        vert_val = DimensionOrientation.VERTICAL.value
        per_page_h: dict[int, list[_HSegEntry]] = {}
        per_page_v: dict[int, list[_VSegEntry]] = {}
        for seg in segments:
            if seg.coordinate_space != pdf_space:
                continue
            ori = seg.orientation
            if ori == horiz_val:
                sx0, sy0 = seg.start
                sx1, sy1 = seg.end
                x_lo, x_hi = (sx0, sx1) if sx0 <= sx1 else (sx1, sx0)
                per_page_h.setdefault(seg.source_page, []).append(
                    ((sy0 + sy1) / 2.0, x_lo, x_hi, seg)
                )
            elif ori == vert_val:
                sx0, sy0 = seg.start
                sx1, sy1 = seg.end
                y_lo, y_hi = (sy0, sy1) if sy0 <= sy1 else (sy1, sy0)
                per_page_v.setdefault(seg.source_page, []).append(
                    ((sx0 + sx1) / 2.0, y_lo, y_hi, seg)
                )

        pages: dict[
            int,
            tuple[
                tuple[_HSegEntry, ...],
                tuple[float, ...],
                tuple[_VSegEntry, ...],
                tuple[float, ...],
            ],
        ] = {}
        for page_num in set(per_page_h) | set(per_page_v):
            h_list = per_page_h.get(page_num, [])
            h_list.sort(key=lambda item: item[0])
            v_list = per_page_v.get(page_num, [])
            v_list.sort(key=lambda item: item[0])
            pages[page_num] = (
                tuple(h_list),
                tuple(item[0] for item in h_list),
                tuple(v_list),
                tuple(item[0] for item in v_list),
            )
        self.pages = pages

    def query_nearby_candidates(
        self,
        *,
        page_num: int,
        obs_view_id: str,
        center: tuple[float, float],
        distance: float,
        excluded_paths: frozenset[int],
    ) -> list[ObservedGeometrySegment]:
        bucket = self.pages.get(page_num)
        if bucket is None:
            return []
        horiz, horiz_ys, vert, vert_xs = bucket
        cx, cy = center
        candidates: list[ObservedGeometrySegment] = []

        lo_h = bisect_left(horiz_ys, cy - distance)
        hi_h = bisect_right(horiz_ys, cy + distance)
        for idx in range(lo_h, hi_h):
            _y_mid, x_lo, x_hi, seg = horiz[idx]
            if x_lo - distance <= cx <= x_hi + distance:
                if obs_view_id and seg.view_id and seg.view_id != obs_view_id:
                    continue
                if excluded_paths and seg.source_path_index is not None and int(seg.source_path_index) in excluded_paths:
                    continue
                candidates.append(seg)

        lo_v = bisect_left(vert_xs, cx - distance)
        hi_v = bisect_right(vert_xs, cx + distance)
        for idx in range(lo_v, hi_v):
            _x_mid, y_lo, y_hi, seg = vert[idx]
            if y_lo - distance <= cy <= y_hi + distance:
                if obs_view_id and seg.view_id and seg.view_id != obs_view_id:
                    continue
                if excluded_paths and seg.source_path_index is not None and int(seg.source_path_index) in excluded_paths:
                    continue
                candidates.append(seg)
        return candidates

    def query_perpendicular_witness_hits(
        self,
        dimension_line: ObservedGeometrySegment,
        *,
        obs_view_id: str,
        tolerance: float,
        excluded_paths: frozenset[int],
    ) -> list[tuple[ObservedGeometrySegment, tuple[float, float]]]:
        bucket = self.pages.get(dimension_line.source_page)
        if bucket is None:
            return []
        horiz, horiz_ys, vert, vert_xs = bucket
        dim_id = dimension_line.segment_id
        ori = dimension_line.orientation
        hits: list[tuple[ObservedGeometrySegment, tuple[float, float]]] = []
        if ori == DimensionOrientation.HORIZONTAL.value:
            y = (dimension_line.start[1] + dimension_line.end[1]) / 2.0
            sx0, sx1 = dimension_line.start[0], dimension_line.end[0]
            dx0, dx1 = (sx0, sx1) if sx0 <= sx1 else (sx1, sx0)
            lo_v = bisect_left(vert_xs, dx0 - tolerance)
            hi_v = bisect_right(vert_xs, dx1 + tolerance)
            for idx in range(lo_v, hi_v):
                x_mid, wy0, wy1, seg = vert[idx]
                if wy0 - tolerance <= y <= wy1 + tolerance:
                    if seg.segment_id == dim_id:
                        continue
                    if obs_view_id and seg.view_id and seg.view_id != obs_view_id:
                        continue
                    if excluded_paths and seg.source_path_index is not None and int(seg.source_path_index) in excluded_paths:
                        continue
                    hits.append((seg, (x_mid, y)))
        elif ori == DimensionOrientation.VERTICAL.value:
            x = (dimension_line.start[0] + dimension_line.end[0]) / 2.0
            sy0, sy1 = dimension_line.start[1], dimension_line.end[1]
            dy0, dy1 = (sy0, sy1) if sy0 <= sy1 else (sy1, sy0)
            lo_h = bisect_left(horiz_ys, dy0 - tolerance)
            hi_h = bisect_right(horiz_ys, dy1 + tolerance)
            for idx in range(lo_h, hi_h):
                y_mid, wx0, wx1, seg = horiz[idx]
                if wx0 - tolerance <= x <= wx1 + tolerance:
                    if seg.segment_id == dim_id:
                        continue
                    if obs_view_id and seg.view_id and seg.view_id != obs_view_id:
                        continue
                    if excluded_paths and seg.source_path_index is not None and int(seg.source_path_index) in excluded_paths:
                        continue
                    hits.append((seg, (x, y_mid)))
        return hits


# Bounded LRU cache for immutable tuple[ObservedGeometrySegment, ...]; stores the
# tuple reference alongside the index so `id(segments)` can never collide with a
# freed object, and verifies exact `is` identity on every lookup.
_TUPLE_SCOPE_INDEX_CACHE: OrderedDict[
    int, tuple[tuple[ObservedGeometrySegment, ...], _VectorScopeIndex]
] = OrderedDict()
_TUPLE_SCOPE_INDEX_CACHE_LOCK = threading.Lock()
_TUPLE_SCOPE_INDEX_CACHE_MAX = 4


def _scope_index_for_segments(
    segments: Sequence[ObservedGeometrySegment],
) -> _VectorScopeIndex:
    if isinstance(segments, tuple):
        key = id(segments)
        with _TUPLE_SCOPE_INDEX_CACHE_LOCK:
            entry = _TUPLE_SCOPE_INDEX_CACHE.get(key)
            if entry is not None and entry[0] is segments:
                _TUPLE_SCOPE_INDEX_CACHE.move_to_end(key)
                return entry[1]
        index = _VectorScopeIndex(segments)
        with _TUPLE_SCOPE_INDEX_CACHE_LOCK:
            _TUPLE_SCOPE_INDEX_CACHE[key] = (segments, index)
            _TUPLE_SCOPE_INDEX_CACHE.move_to_end(key)
            if len(_TUPLE_SCOPE_INDEX_CACHE) > _TUPLE_SCOPE_INDEX_CACHE_MAX:
                _TUPLE_SCOPE_INDEX_CACHE.popitem(last=False)
        return index
    return _VectorScopeIndex(segments)


def _tight_text_enclosure_path_indices(
    observation_bbox: Sequence[float],
    segments: Sequence[ObservedGeometrySegment],
    calibration: DimensionLayoutCalibration,
) -> frozenset[int]:
    """Identify native four-edge paths that only frame this text observation.

    Some CAD/PDF producers emit a tight vector rectangle around dimension text
    (often a wipeout/background frame).  Its two opposite edges can be closer
    to the text centre than the real split dimension line and therefore look
    like two equally plausible dimension candidates.  Such a frame is not
    measurement geometry and must not supply endpoint witnesses either.

    Filtering is deliberately narrow and source-structural:
    * all four edges belong to one native source path;
    * the path contains exactly two horizontal and two vertical edges; and
    * the path bounding box matches the observation bbox within a tolerance
      derived from this page's own median text height.

    Larger boxes, incomplete paths and distinct source paths remain untouched.
    """
    rect_candidates, rect_px0s = _extract_four_edge_rect_candidates(segments)
    return _tight_text_enclosure_path_indices_from_rects(
        observation_bbox,
        rect_candidates,
        rect_px0s,
        calibration,
    )


def _without_dimension_text_enclosure_paths(
    segments: Sequence[ObservedGeometrySegment],
    text_bboxes: Sequence[Sequence[float]],
    calibration: DimensionLayoutCalibration,
) -> tuple[ObservedGeometrySegment, ...]:
    """Remove only native paths proven to tightly frame dimension-like text.

    The raw segment universe is preserved by the caller for provenance. This
    filtered tuple is used only for dimension-line/witness association so the
    text frame for one nearby dimension cannot become geometry for another.
    """
    if not text_bboxes or not segments:
        return tuple(segments)
    rect_candidates, rect_px0s = _extract_four_edge_rect_candidates(segments)
    if not rect_candidates:
        return tuple(segments)
    excluded: set[int] = set()
    for bbox in text_bboxes:
        excluded.update(
            _tight_text_enclosure_path_indices_from_rects(
                bbox,
                rect_candidates,
                rect_px0s,
                calibration,
            )
        )
    if not excluded:
        return tuple(segments)
    return tuple(
        segment
        for segment in segments
        if (
            segment.source_path_index is None
            or int(segment.source_path_index) not in excluded
        )
    )


def bind_observation_to_vector_geometry(
    observation: DimensionObservation,
    segments: Sequence[ObservedGeometrySegment],
    calibration: DimensionLayoutCalibration,
    *,
    text_orientation_hint: Optional[str] = None,
    _scope_index: Optional[_VectorScopeIndex] = None,
) -> DimensionAnchorBinding:
    """Bind one figured dimension to a unique nearby dimension/witness-line system."""
    if observation.bbox is None:
        return DimensionAnchorBinding(observation.dimension_id, BindingStatus.UNSUPPORTED.value, notes=["observation has no PDF-space bbox"])
    center = _bbox_center(observation.bbox)
    scope_index = _scope_index if _scope_index is not None else _scope_index_for_segments(segments)
    excluded_text_frame_paths = _tight_text_enclosure_path_indices_from_rects(
        observation.bbox,
        scope_index.rect_candidates,
        scope_index.rect_px0s,
        calibration,
    )
    candidates = scope_index.query_nearby_candidates(
        page_num=observation.source_page,
        obs_view_id=observation.view_id,
        center=center,
        distance=calibration.line_search_distance_pt,
        excluded_paths=excluded_text_frame_paths,
    )
    if not candidates:
        return DimensionAnchorBinding(observation.dimension_id, BindingStatus.UNSUPPORTED.value, notes=["no nearby axis-aligned vector dimension line"])

    tie_tolerance = calibration.median_word_height_pt * 0.25
    if text_orientation_hint in (
        DimensionOrientation.HORIZONTAL.value,
        DimensionOrientation.VERTICAL.value,
    ):
        hinted = [
            candidate
            for candidate in candidates
            if candidate.orientation == text_orientation_hint
        ]
        if len(hinted) >= 2:
            hinted.sort(key=lambda s: (_axis_distance(center, s), -s.length, s.segment_id))
            hinted_best = _axis_distance(center, hinted[0])
            hinted_tied = [
                candidate
                for candidate in hinted
                if abs(_axis_distance(center, candidate) - hinted_best) <= tie_tolerance
            ]
            # Native text direction is a tie-break hint only. It may narrow the
            # universe when same-orientation source geometry is itself ambiguous
            # and source graphic state independently proves one strict winner.
            # It must never create a binding by suppressing one perpendicular
            # nearby primitive.
            if (
                len(hinted_tied) >= 2
                and _strict_style_dominator(hinted_tied) is not None
            ):
                candidates = hinted

    candidates.sort(key=lambda s: (_axis_distance(center, s), -s.length, s.segment_id))
    best = candidates[0]
    if len(candidates) > 1:
        d0 = _axis_distance(center, candidates[0])
        tied = [
            candidate
            for candidate in candidates
            if abs(_axis_distance(center, candidate) - d0) <= tie_tolerance
        ]
        if len(tied) > 1:
            # A dimension line is frequently exported as two collinear vector
            # fragments split by its own text. Preserve that exact special case.
            merged = (
                _merge_text_split_line_fragments(
                    observation.bbox,
                    tied[0],
                    tied[1],
                    axis_tolerance=calibration.chain_axis_tolerance_pt,
                    text_margin=calibration.median_word_height_pt,
                )
                if len(tied) == 2
                else None
            )
            if merged is not None:
                best = merged
            else:
                # Native graphic state may prove that one near-tied line is a
                # foreground drafting primitive while every competitor is both
                # lighter and thinner. This is only a strict tie-break; absent
                # unanimous dominance, preserve the historical abstention.
                orientation_winner = _unique_orientation_witness_winner(
                    tied,
                    observation_bbox=observation.bbox,
                    text_orientation_hint=text_orientation_hint,
                    same_scope=(),
                    calibration=calibration,
                    _scope_index=scope_index,
                    _obs_view_id=observation.view_id,
                    _excluded_paths=excluded_text_frame_paths,
                )
                style_winner = _strict_style_dominator(tied)
                # Preserve historical strict graphic-state authority.
                # Orientation+witness is additive only: it may recover a case
                # that previously abstained, but it must not veto or replace an
                # already source-proven style winner.
                winner = style_winner or orientation_winner
                if winner is None:
                    return DimensionAnchorBinding(
                        observation.dimension_id,
                        BindingStatus.AMBIGUOUS.value,
                        notes=[
                            "multiple equally plausible dimension lines: "
                            + ", ".join(item.segment_id for item in tied)
                        ],
                    )
                best = winner

    witness_hits = scope_index.query_perpendicular_witness_hits(
        best,
        obs_view_id=observation.view_id,
        tolerance=calibration.witness_endpoint_distance_pt,
        excluded_paths=excluded_text_frame_paths,
    )

    # Collapse only truly coincident witness fragments. The broad
    # witness_endpoint_distance_pt is a SEARCH tolerance and must not also be
    # used as an identity/deduplication tolerance: on dense CAD pages it can
    # merge a real endpoint witness with a different nearby annotation edge.
    coincidence_tolerance = 1e-3
    unique_hits: list[tuple[ObservedGeometrySegment, tuple[float, float]]] = []
    for segment, point in sorted(
        witness_hits,
        key=lambda h: (h[1][0], h[1][1], h[0].segment_id),
    ):
        if not any(
            math.hypot(point[0] - prior[0], point[1] - prior[1])
            <= coincidence_tolerance
            for _, prior in unique_hits
        ):
            unique_hits.append((segment, point))

    if best.orientation == DimensionOrientation.HORIZONTAL.value:
        start_coord, end_coord = sorted((best.start[0], best.end[0]))
        along = lambda hit: hit[1][0]
    else:
        start_coord, end_coord = sorted((best.start[1], best.end[1]))
        along = lambda hit: hit[1][1]

    def nearest_endpoint_hit(
        target: float,
    ) -> Optional[tuple[ObservedGeometrySegment, tuple[float, float]]]:
        eligible = [
            hit
            for hit in unique_hits
            if abs(along(hit) - target)
            <= calibration.witness_endpoint_distance_pt
        ]
        if not eligible:
            return None
        eligible.sort(
            key=lambda hit: (
                abs(along(hit) - target),
                hit[0].segment_id,
            )
        )
        return eligible[0]

    first = nearest_endpoint_hit(start_coord)
    last = nearest_endpoint_hit(end_coord)
    if first is not None and last is not None and first[1] != last[1]:
        return DimensionAnchorBinding(
            observation.dimension_id,
            BindingStatus.WITNESS_BOUND.value,
            dimension_line_id=best.segment_id,
            witness_line_ids=(first[0].segment_id, last[0].segment_id),
            endpoints=(first[1], last[1]),
        )

    partial = first if first is not None else last
    if partial is not None:
        return DimensionAnchorBinding(
            observation.dimension_id,
            BindingStatus.PARTIAL_WITNESS.value,
            dimension_line_id=best.segment_id,
            witness_line_ids=(partial[0].segment_id,),
            notes=["only one endpoint witness/extension line resolved"],
        )
    return DimensionAnchorBinding(
        observation.dimension_id,
        BindingStatus.LINE_BOUND.value,
        dimension_line_id=best.segment_id,
        notes=["dimension line resolved but witness/extension endpoints did not"],
    )


def _same_line_preceding_context(
    words: Sequence[object],
    index: int,
    *,
    max_words: int = 2,
) -> str:
    """Return immediate preceding native words from the same PDF text line.

    Typed drafting context such as ROOM 300 is meaningful only when the label
    and number share one native line. Using prior words globally can
    misclassify an unrelated dimension on the next line merely because PDF
    extraction order places a room label immediately before it.
    """

    if index <= 0 or index >= len(words) or max_words <= 0:
        return ""
    current = words[index]
    try:
        current_block = int(current[5])  # type: ignore[index]
        current_line = int(current[6])  # type: ignore[index]
    except (IndexError, TypeError, ValueError):
        return ""

    collected: list[str] = []
    for prior in reversed(words[:index]):
        try:
            prior_block = int(prior[5])  # type: ignore[index]
            prior_line = int(prior[6])  # type: ignore[index]
            prior_text = str(prior[4])  # type: ignore[index]
        except (IndexError, TypeError, ValueError):
            break
        if (prior_block, prior_line) != (current_block, current_line):
            break
        collected.append(prior_text)
        if len(collected) >= max_words:
            break
    return " ".join(reversed(collected))


def extract_native_dimension_observations(
    page: Any,
    *,
    page_num: int,
    sheet: str = "",
    view_id: str = "",
    view_type: str = DrawingViewType.UNKNOWN.value,
) -> list[DimensionObservation]:
    """Extract typed native-text figured-dimension candidates from a PDF page."""
    words = list(_native_words(page))
    observations: list[DimensionObservation] = []
    for index, word in enumerate(words):
        text = str(word[4]).strip()
        preceding = _same_line_preceding_context(words, index)
        token = classify_dimension_token(text, preceding_context=preceding)
        if not token.is_linear_dimension:
            continue
        bbox = (float(word[0]), float(word[1]), float(word[2]), float(word[3]))
        observations.append(
            DimensionObservation(
                dimension_id=f"native_dim_p{page_num}_{index}",
                source_page=page_num,
                sheet=sheet,
                view_id=view_id,
                view_type=view_type,
                bbox=bbox,
                raw_text=text,
                value=float(token.value),
                unit=str(token.unit),
                authority=MeasurementAuthorityType.DOCUMENTED_DIMENSION.value,
                confidence=1.0,
                conflict_state=ConstraintStatus.FULLY_CONSTRAINED.value,
                extraction_method="native_text",
            )
        )
    return observations


def _extract_witness_promoted_yearlike_observations(
    page: Any,
    *,
    page_num: int,
    segments: Sequence[ObservedGeometrySegment],
    calibration: DimensionLayoutCalibration,
    sheet: str = "",
    view_id: str = "",
    view_type: str = DrawingViewType.UNKNOWN.value,
    _scope_index: Optional[_VectorScopeIndex] = None,
) -> tuple[list[DimensionObservation], list[DimensionAnchorBinding]]:
    """Promote year-shaped bare numbers only after source geometry proves dimension semantics.

    Four-digit values in the 19xx/20xx range remain typed as YEAR everywhere
    else.  In an explicitly geometric drawing view, a candidate may become a
    figured millimetre dimension only when the existing vector binder resolves
    one dimension line plus two witness lines.  Immediate date/revision context
    remains non-dimensional even if nearby linework is present.
    """
    if view_type not in _YEARLIKE_PROMOTION_VIEW_TYPES:
        return [], []

    words = list(_native_words(page))
    alphabetic_word_count_by_line: dict[tuple[int, int], int] = {}
    for candidate in words:
        try:
            line_key = (int(candidate[5]), int(candidate[6]))
            candidate_text = str(candidate[4] or "")
        except (IndexError, TypeError, ValueError):
            continue
        if re.search(r"[A-Za-z]", candidate_text):
            alphabetic_word_count_by_line[line_key] = (
                alphabetic_word_count_by_line.get(line_key, 0) + 1
            )

    promoted: list[DimensionObservation] = []
    bindings: list[DimensionAnchorBinding] = []
    for index, word in enumerate(words):
        text = str(word[4]).strip()
        preceding = " ".join(str(w[4]) for w in words[max(0, index - 2):index])
        token = classify_dimension_token(text, preceding_context=preceding)
        if token.kind != DimensionTokenKind.YEAR.value:
            continue
        if _YEARLIKE_NON_DIMENSION_CONTEXT_RE.search(preceding[-40:]):
            continue

        # A year-shaped value remains non-dimensional when its native text
        # line carries semantic lettering (for example a month/year title
        # block or copyright notice), even if box borders happen to resemble
        # a dimension/witness system. Ambiguous year-shaped values are only
        # eligible when their own text line is otherwise numeric/punctuation.
        try:
            block_no, line_no = int(word[5]), int(word[6])
        except (IndexError, TypeError, ValueError):
            continue
        if alphabetic_word_count_by_line.get((block_no, line_no), 0):
            continue

        match = _BARE_MM_RE.match(token.normalized_text)
        if match is None:
            continue
        cleaned = match.group(1).replace(",", "").replace(".", "")
        if _YEAR_RE.match(cleaned) is None:
            continue
        value = float(cleaned)
        if not math.isfinite(value) or value <= 0.0:
            continue

        bbox = (float(word[0]), float(word[1]), float(word[2]), float(word[3]))
        provisional = DimensionObservation(
            dimension_id=f"native_yearlike_dim_p{page_num}_{index}",
            source_page=page_num,
            sheet=sheet,
            view_id=view_id,
            view_type=view_type,
            bbox=bbox,
            raw_text=text,
            value=value,
            unit="mm",
            authority=MeasurementAuthorityType.DOCUMENTED_DIMENSION.value,
            confidence=1.0,
            conflict_state=ConstraintStatus.FULLY_CONSTRAINED.value,
            extraction_method="native_text_witness_promoted",
        )
        if _scope_index is None:
            _scope_index = _scope_index_for_segments(segments)
        binding = bind_observation_to_vector_geometry(
            provisional,
            segments,
            calibration,
            _scope_index=_scope_index,
        )
        if (
            binding.status != BindingStatus.WITNESS_BOUND.value
            or binding.endpoints is None
            or len(binding.witness_line_ids) < 2
        ):
            continue
        promoted.append(apply_anchor_binding(provisional, binding))
        bindings.append(binding)

    return promoted, bindings


def make_ocr_dimension_observation(
    *,
    dimension_id: str,
    raw_text: str,
    bbox_px: tuple[float, float, float, float],
    transform: Optional[RasterCoordinateTransform],
    source_page: int,
    sheet: str = "",
    view_id: str = "",
    view_type: str = DrawingViewType.UNKNOWN.value,
    confidence: float = 0.7,
) -> Optional[DimensionObservation]:
    """Create an OCR candidate only when its coordinate transform is explicit."""
    token = classify_dimension_token(raw_text)
    if not token.is_linear_dimension:
        return None
    if transform is None:
        return None
    bbox = transform.bbox_to_pdf(bbox_px)
    return DimensionObservation(
        dimension_id=dimension_id,
        source_page=source_page,
        sheet=sheet,
        view_id=view_id,
        view_type=view_type,
        bbox=bbox,
        raw_text=raw_text,
        value=float(token.value),
        unit=str(token.unit),
        authority=MeasurementAuthorityType.AI_DETECTED.value,
        confidence=confidence,
        conflict_state=ConstraintStatus.PARTIALLY_CONSTRAINED.value,
        extraction_method="ocr",
    )


def reconcile_candidate_group(
    group_id: str,
    candidates: Sequence[DimensionObservation],
) -> DimensionCandidateGroup:
    """Preserve all candidates while delegating value arbitration to F.13."""
    resolved, status, notes = reconcile_duplicate_observations(candidates)
    return DimensionCandidateGroup(group_id, list(candidates), resolved, status, list(notes))


def apply_anchor_binding(
    observation: DimensionObservation,
    binding: DimensionAnchorBinding,
) -> DimensionObservation:
    """Return a bound copy without mutating the raw evidence object."""
    return DimensionObservation(
        dimension_id=observation.dimension_id,
        source_page=observation.source_page,
        sheet=observation.sheet,
        view_id=observation.view_id,
        view_type=observation.view_type,
        bbox=observation.bbox,
        raw_text=observation.raw_text,
        value=observation.value,
        unit=observation.unit,
        orientation=(
            DimensionOrientation.HORIZONTAL.value
            if binding.endpoints and abs(binding.endpoints[1][0] - binding.endpoints[0][0]) >= abs(binding.endpoints[1][1] - binding.endpoints[0][1])
            else DimensionOrientation.VERTICAL.value
            if binding.endpoints
            else observation.orientation
        ),
        endpoints=binding.endpoints,
        witness_targets=binding.witness_line_ids,
        candidate_geometry_ids=observation.candidate_geometry_ids,
        bound_geometry_id=observation.bound_geometry_id,
        authority=observation.authority,
        confidence=observation.confidence,
        conflict_state=(
            ConstraintStatus.CONFLICT_MANUAL_REVIEW.value
            if binding.status == BindingStatus.AMBIGUOUS.value
            else observation.conflict_state
        ),
        extraction_method=observation.extraction_method,
    )


def evidence_tier_for(
    observation: DimensionObservation,
    binding: Optional[DimensionAnchorBinding],
) -> str:
    if observation.conflict_state == ConstraintStatus.CONFLICT_MANUAL_REVIEW.value:
        return DimensionEvidenceTier.CONFLICT.value
    if observation.extraction_method == "ocr" and binding is None:
        return DimensionEvidenceTier.OCR_ONLY.value
    if binding is None:
        return DimensionEvidenceTier.TEXT_ONLY.value
    if binding.status == BindingStatus.WITNESS_BOUND.value:
        return DimensionEvidenceTier.WITNESS_BOUND.value
    if binding.status in (BindingStatus.LINE_BOUND.value, BindingStatus.PARTIAL_WITNESS.value):
        return DimensionEvidenceTier.LINE_BOUND.value
    if binding.status == BindingStatus.AMBIGUOUS.value:
        return DimensionEvidenceTier.CONFLICT.value
    return DimensionEvidenceTier.TEXT_ONLY.value


def build_chains_from_bound_observations(
    observations: Sequence[DimensionObservation],
    *,
    calibration: DimensionLayoutCalibration,
) -> list[DimensionChain]:
    """Build same-page/view/axis chains from bound or positioned observations."""
    buckets: dict[tuple[int, str, str, int], list[DimensionObservation]] = {}
    for observation in observations:
        if observation.conflict_state == ConstraintStatus.CONFLICT_MANUAL_REVIEW.value:
            continue
        if observation.bbox is None:
            continue
        orientation = observation.orientation
        if orientation == DimensionOrientation.UNKNOWN.value:
            # Native text without anchors remains horizontally row-groupable,
            # preserving the proven F.15 behavior. Vertical semantics require
            # vector anchors rather than guessing from text rotation metadata.
            orientation = DimensionOrientation.HORIZONTAL.value
        center = _bbox_center(observation.bbox)
        axis_coord = center[1] if orientation == DimensionOrientation.HORIZONTAL.value else center[0]
        axis_index = round(axis_coord / calibration.chain_axis_tolerance_pt)
        key = (observation.source_page, observation.view_id, orientation, axis_index)
        buckets.setdefault(key, []).append(observation)

    chains: list[DimensionChain] = []
    for seq, (key, bucket) in enumerate(sorted(buckets.items(), key=lambda kv: kv[0])):
        page_num, view_id, orientation, _ = key
        if orientation == DimensionOrientation.HORIZONTAL.value:
            ordered = sorted(bucket, key=lambda o: _bbox_center(o.bbox)[0] if o.bbox else 0.0)
        else:
            ordered = sorted(bucket, key=lambda o: _bbox_center(o.bbox)[1] if o.bbox else 0.0)
        chains.append(
            DimensionChain(
                chain_id=f"bound_chain_p{page_num}_{seq}",
                view_id=view_id,
                source_page=page_num,
                orientation=orientation,
                observations=ordered,
            )
        )
    return chains


def measure_segment_with_page_scale(
    segment: ObservedGeometrySegment,
    calibration: Optional[ScaleCalibration],
) -> ScaledSegmentMeasurement:
    """Convert PDF-point line length to metres only under a usable same-page scale."""
    if segment.coordinate_space != CoordinateSpace.PDF_POINTS.value:
        return ScaledSegmentMeasurement(segment.segment_id, AuthorityStatus.BLOCKED.value, None, MeasurementAuthorityType.PROVISIONAL.value, ["segment is not in canonical PDF-point coordinates"])
    if calibration is None:
        return ScaledSegmentMeasurement(segment.segment_id, AuthorityStatus.BLOCKED.value, None, MeasurementAuthorityType.PROVISIONAL.value, ["no page scale calibration"])
    if calibration.page_no != segment.source_page:
        return ScaledSegmentMeasurement(segment.segment_id, AuthorityStatus.BLOCKED.value, None, MeasurementAuthorityType.PROVISIONAL.value, ["scale calibration belongs to a different page"])
    status = measurement_authority_for_page_scale(calibration)
    if status == AuthorityStatus.BLOCKED.value or calibration.px_per_m <= 0:
        return ScaledSegmentMeasurement(segment.segment_id, AuthorityStatus.BLOCKED.value, None, MeasurementAuthorityType.PROVISIONAL.value, list(calibration.issues))
    return ScaledSegmentMeasurement(
        segment.segment_id,
        status,
        segment.length / calibration.px_per_m,
        MeasurementAuthorityType.PDF_SCALED.value,
        list(calibration.issues),
    )


def extract_dimension_evidence_bundle(
    page: Any,
    *,
    page_num: int,
    sheet: str = "",
    view_id: str = "",
    view_type: str = DrawingViewType.UNKNOWN.value,
    ocr_candidates: Iterable[DimensionObservation] = (),
    word_aligned_text_blocks: bool = False,
) -> DimensionEvidenceBundle:
    """Extract native/vector evidence, bind candidates, preserve OCR, and form chains.

    ``word_aligned_text_blocks`` is a default-off shadow switch for the native text-direction hints (see
    ``_native_word_orientations``); no production caller forwards it, so default output is unchanged.
    """
    if type(word_aligned_text_blocks) is not bool:
        raise ValueError("word_aligned_text_blocks must be an explicit boolean")
    ocr_candidates = list(ocr_candidates)

    def extract() -> DimensionEvidenceBundle:
        return _extract_bundle(page, page_num=page_num, sheet=sheet, view_id=view_id, view_type=view_type,
                               ocr_candidates=ocr_candidates, word_aligned_text_blocks=word_aligned_text_blocks)

    if ocr_candidates:
        return extract()
    from pb_shared_native_vector_inventory import once_per_page

    return once_per_page(page, ("dimension-evidence", page_num, sheet, view_id, view_type, word_aligned_text_blocks), extract)


def _extract_bundle(page: Any, *, page_num: int, sheet: str, view_id: str, view_type: str,
                    ocr_candidates: Iterable[DimensionObservation], word_aligned_text_blocks: bool) -> DimensionEvidenceBundle:
    layout = calibrate_dimension_layout(page)
    segments = extract_vector_segments(page, page_num=page_num, view_id=view_id)
    native = extract_native_dimension_observations(
        page,
        page_num=page_num,
        sheet=sheet,
        view_id=view_id,
        view_type=view_type,
    )
    native_words = list(_native_words(page))
    dimension_like_text_bboxes: list[tuple[float, float, float, float]] = []
    line_word_bboxes: dict[tuple[int, int], list[tuple[float, float, float, float]]] = {}
    for index, word in enumerate(native_words):
        try:
            text = str(word[4]).strip()
            if not text:
                continue
            wbbox = (
                float(word[0]),
                float(word[1]),
                float(word[2]),
                float(word[3]),
            )
            dimension_like_text_bboxes.append(wbbox)
            if len(word) >= 7:
                line_word_bboxes.setdefault(
                    (int(word[5]), int(word[6])),
                    [],
                ).append(wbbox)
        except (IndexError, TypeError, ValueError):
            continue
    for line_bboxes in line_word_bboxes.values():
        if len(line_bboxes) > 1:
            dimension_like_text_bboxes.append(
                (
                    min(b[0] for b in line_bboxes),
                    min(b[1] for b in line_bboxes),
                    max(b[2] for b in line_bboxes),
                    max(b[3] for b in line_bboxes),
                )
            )
    binding_segments = _without_dimension_text_enclosure_paths(
        segments,
        dimension_like_text_bboxes,
        layout,
    )

    word_orientations = _native_word_orientations(page, word_aligned=word_aligned_text_blocks)
    orientation_hints: dict[str, str] = {}
    prefix = f"native_dim_p{page_num}_"
    for observation in native:
        if not observation.dimension_id.startswith(prefix):
            continue
        try:
            word_index = int(observation.dimension_id[len(prefix):])
            word = native_words[word_index]
            hint = word_orientations.get((int(word[5]), int(word[6])))
        except (IndexError, TypeError, ValueError):
            hint = None
        if hint in (
            DimensionOrientation.HORIZONTAL.value,
            DimensionOrientation.VERTICAL.value,
        ):
            orientation_hints[observation.dimension_id] = hint

    scope_index = _scope_index_for_segments(binding_segments) if native else None
    bindings: list[DimensionAnchorBinding] = []
    bound_native: list[DimensionObservation] = []
    for observation in native:
        binding = bind_observation_to_vector_geometry(
            observation,
            binding_segments,
            layout,
            text_orientation_hint=orientation_hints.get(observation.dimension_id),
            _scope_index=scope_index,
        )
        bindings.append(binding)
        bound_native.append(apply_anchor_binding(observation, binding))

    promoted_yearlike, promoted_bindings = _extract_witness_promoted_yearlike_observations(
        page,
        page_num=page_num,
        segments=binding_segments,
        calibration=layout,
        sheet=sheet,
        view_id=view_id,
        view_type=view_type,
        _scope_index=scope_index,
    )
    bound_native.extend(promoted_yearlike)
    bindings.extend(promoted_bindings)

    observations = bound_native + list(ocr_candidates)
    chains = build_chains_from_bound_observations(bound_native, calibration=layout)
    return DimensionEvidenceBundle(
        observations=observations,
        observed_geometry=segments,
        bindings=bindings,
        chains=chains,
    )
