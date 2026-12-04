"""Reusable generic vector-outlined text extraction shadow (multi-DPI render/OCR).

Shadow-only, default-off source-evidence module for architectural PDFs whose
plan/section/setout/schedule text is stored as vector path outlines rather than
embedded font glyphs. Enforces bounded clip rendering, multi-DPI agreement, and
full spatial/SHA provenance. Never invents finish specifications or commercial
quantities.
"""
from __future__ import annotations

from collections import deque
from dataclasses import dataclass
import hashlib
import json
import math
import re
from typing import Any, Callable, Sequence

SHADOW_SCHEMA_VERSION = "1.0.0"
DEFAULT_RENDER_DPIS: tuple[int, ...] = (216, 288, 360)

_DIMENSION_MM_RE = re.compile(r"^\d{3,5}$")
_OPENING_MARK_RE = re.compile(r"^(?:D|W|GD|SD|SL|FD)\s*-?\s*\d{1,3}[A-Z]?$", re.IGNORECASE)


@dataclass(frozen=True)
class OutlinedTextBodyAssessment:
    page_index: int
    total_native_words: int
    border_native_words: int
    body_native_words: int
    vector_drawing_count: int
    raster_image_count: int
    outlined_text_suspected: bool


@dataclass(frozen=True)
class OcrRawToken:
    text: str
    bbox_px: tuple[float, float, float, float]
    confidence: float = 1.0


@dataclass(frozen=True)
class AgreedOutlinedTextToken:
    normalized_text: str
    raw_texts: tuple[str, ...]
    source_sha256: str
    page_index: int
    bbox_pdf_pts: tuple[float, float, float, float]
    agreement_dpis: tuple[int, ...]
    agreement_ratio: float
    mean_confidence: float


@dataclass(frozen=True)
class VectorOutlinedTextExtractionResult:
    status: str
    source_sha256: str
    page_index: int
    region_bbox_pts: tuple[float, float, float, float]
    render_dpis: tuple[int, ...]
    agreed_tokens: tuple[AgreedOutlinedTextToken, ...]
    rejected_single_dpi_count: int
    rejected_conflicting_count: int
    receipt_sha256: str
    reason_codes: tuple[str, ...]
    commercial_projection_allowed: bool = False
    shadow_only: bool = True
    schema_version: str = SHADOW_SCHEMA_VERSION


@dataclass(frozen=True)
class OutlinedCrossSheetWitnessReview:
    status: str
    source_sha256: str
    corroborated_dimension_tokens: tuple[str, ...]
    corroborated_opening_marks: tuple[str, ...]
    finish_authority_status: str
    finish_authority_reason: str
    reason_codes: tuple[str, ...]
    commercial_projection_allowed: bool = False
    shadow_only: bool = True
    schema_version: str = SHADOW_SCHEMA_VERSION


def normalize_outlined_token(text: str) -> str:
    cleaned = re.sub(r"\s+", " ", str(text or "").strip()).upper()
    return cleaned


def _has_full_page_raster_scan(page: Any, *, area_fraction_threshold: float = 0.85) -> bool:
    """Return True if a single raster image covers >=85% of the page area (scanned sheet)."""
    page_area = float(page.rect.width) * float(page.rect.height)
    if page_area <= 0.0:
        return False
    get_img_info = getattr(page, "get_image_info", None)
    if not callable(get_img_info):
        return False
    try:
        infos = get_img_info(xrefs=False) or ()
    except Exception:
        return False
    for info in infos:
        bbox = info.get("bbox") if isinstance(info, dict) else None
        if not bbox or len(bbox) != 4:
            continue
        iw = max(0.0, float(bbox[2]) - float(bbox[0]))
        ih = max(0.0, float(bbox[3]) - float(bbox[1]))
        if (iw * ih) / page_area >= area_fraction_threshold:
            return True
    return False


def detect_outlined_text_drawing_body(
    page: Any,
    *,
    page_index: int,
    right_border_fraction: float = 0.80,
    bottom_border_fraction: float = 0.85,
    max_body_words_for_outlined: int = 20,
    min_vector_drawings_for_outlined: int = 500,
) -> OutlinedTextBodyAssessment:
    """Classify whether a page's drawing body likely stores text as vector outlines.

    Tolerates small embedded raster icons/logos (e.g., title-block builder logos
    or legend symbols) on dense CAD vector sheets, while still excluding
    full-page raster scans (single image covering >=85% of page area).
    """
    words = page.get_text("words") or ()
    drawings = page.get_drawings() or ()
    images = page.get_images() or ()
    width = float(page.rect.width)
    height = float(page.rect.height)
    body_words = sum(
        1
        for w in words
        if float(w[2]) < width * right_border_fraction
        and float(w[3]) < height * bottom_border_fraction
    )
    total_words = len(words)
    border_words = total_words - body_words
    full_page_scan = bool(images) and _has_full_page_raster_scan(page)
    suspected = (
        body_words <= max_body_words_for_outlined
        and len(drawings) >= min_vector_drawings_for_outlined
        and not full_page_scan
    )
    return OutlinedTextBodyAssessment(
        page_index=page_index,
        total_native_words=total_words,
        border_native_words=border_words,
        body_native_words=body_words,
        vector_drawing_count=len(drawings),
        raster_image_count=len(images),
        outlined_text_suspected=suspected,
    )


def _default_rapidocr_callable(png_bytes: bytes) -> list[OcrRawToken]:
    from rapidocr import RapidOCR  # type: ignore

    engine = _RAPIDOCR_SINGLETON.get("engine")
    if engine is None:
        engine = RapidOCR()
        _RAPIDOCR_SINGLETON["engine"] = engine
    res = engine(png_bytes)
    tokens: list[OcrRawToken] = []
    boxes = getattr(res, "boxes", None)
    txts = getattr(res, "txts", None)
    scores = getattr(res, "scores", None)
    if boxes is not None and txts is not None:
        score_seq = scores if scores is not None else [1.0] * len(txts)
        for box, txt, sc in zip(boxes, txts, score_seq):
            xs = [float(pt[0]) for pt in box]
            ys = [float(pt[1]) for pt in box]
            tokens.append(
                OcrRawToken(
                    text=str(txt),
                    bbox_px=(min(xs), min(ys), max(xs), max(ys)),
                    confidence=float(sc),
                )
            )
    return tokens


_RAPIDOCR_SINGLETON: dict[str, Any] = {}


def _px_to_pdf_bbox(
    bbox_px: tuple[float, float, float, float],
    clip_pts: tuple[float, float, float, float],
    dpi: int,
) -> tuple[float, float, float, float]:
    scale = 72.0 / float(dpi)
    cx0, cy0, _cx1, _cy1 = clip_pts
    return (
        round(cx0 + float(bbox_px[0]) * scale, 3),
        round(cy0 + float(bbox_px[1]) * scale, 3),
        round(cx0 + float(bbox_px[2]) * scale, 3),
        round(cy0 + float(bbox_px[3]) * scale, 3),
    )


def _center(b: tuple[float, float, float, float]) -> tuple[float, float]:
    return (0.5 * (b[0] + b[2]), 0.5 * (b[1] + b[3]))


def extract_vector_outlined_text_multi_dpi_shadow(
    *,
    page: Any,
    source_sha256: str,
    page_index: int,
    region_bbox_pts: tuple[float, float, float, float],
    render_dpis: Sequence[int] = DEFAULT_RENDER_DPIS,
    ocr_callable: Callable[[bytes], Sequence[OcrRawToken]] | None = None,
    min_dpi_agreement: int = 2,
    max_center_drift_pts: float = 6.0,
    min_confidence: float = 0.50,
) -> VectorOutlinedTextExtractionResult:
    """Render a bounded PDF clip at multiple DPIs and retain only agreed OCR tokens."""
    clean_sha = str(source_sha256 or "").strip()
    dpis = tuple(sorted({int(d) for d in render_dpis if isinstance(d, int) and d >= 72}))
    rx0, ry0, rx1, ry1 = (float(v) for v in region_bbox_pts)

    if len(clean_sha) < 16 or page_index < 0 or rx1 <= rx0 or ry1 <= ry0:
        return _abstain_extraction(
            source_sha256=clean_sha,
            page_index=page_index,
            region_bbox_pts=(rx0, ry0, rx1, ry1),
            render_dpis=dpis,
            reasons=("invalid_provenance_or_region_clip",),
        )
    if len(dpis) < max(2, min_dpi_agreement):
        return _abstain_extraction(
            source_sha256=clean_sha,
            page_index=page_index,
            region_bbox_pts=(rx0, ry0, rx1, ry1),
            render_dpis=dpis,
            reasons=("insufficient_distinct_render_dpis",),
        )

    import fitz

    backend = ocr_callable or _default_rapidocr_callable
    clip = fitz.Rect(rx0, ry0, rx1, ry1)
    observations: list[tuple[int, str, str, tuple[float, float, float, float], float]] = []
    for dpi in dpis:
        pix = page.get_pixmap(dpi=dpi, clip=clip, alpha=False)
        png_bytes = pix.tobytes("png")
        for tok in backend(png_bytes):
            if float(tok.confidence) < min_confidence:
                continue
            norm = normalize_outlined_token(tok.text)
            if not norm:
                continue
            pdf_box = _px_to_pdf_bbox(tok.bbox_px, (rx0, ry0, rx1, ry1), dpi)
            observations.append((dpi, norm, str(tok.text), pdf_box, float(tok.confidence)))

    # Cluster spatial observations across distinct DPIs
    clusters: list[list[tuple[int, str, str, tuple[float, float, float, float], float]]] = []
    for obs in observations:
        oc = _center(obs[3])
        placed = False
        for cl in clusters:
            cc = _center(cl[0][3])
            if math.hypot(oc[0] - cc[0], oc[1] - cc[1]) <= max_center_drift_pts:
                cl.append(obs)
                placed = True
                break
        if not placed:
            clusters.append([obs])

    agreed: list[AgreedOutlinedTextToken] = []
    rejected_single = 0
    rejected_conflict = 0

    for cl in clusters:
        by_dpi: dict[int, list[tuple[int, str, str, tuple[float, float, float, float], float]]] = {}
        for item in cl:
            by_dpi.setdefault(item[0], []).append(item)
        if len(by_dpi) < min_dpi_agreement:
            rejected_single += 1
            continue
        # Pick top-confidence text per DPI and require unanimous normalized text across agreeing DPIs
        per_dpi_best = [max(items, key=lambda x: x[4]) for items in by_dpi.values()]
        distinct_norms = {item[1] for item in per_dpi_best}
        if len(distinct_norms) != 1:
            rejected_conflict += 1
            continue
        norm_txt = next(iter(distinct_norms))
        agreed_dpis = tuple(sorted(item[0] for item in per_dpi_best))
        avg_box = (
            round(sum(item[3][0] for item in per_dpi_best) / len(per_dpi_best), 3),
            round(sum(item[3][1] for item in per_dpi_best) / len(per_dpi_best), 3),
            round(sum(item[3][2] for item in per_dpi_best) / len(per_dpi_best), 3),
            round(sum(item[3][3] for item in per_dpi_best) / len(per_dpi_best), 3),
        )
        mean_conf = round(sum(item[4] for item in per_dpi_best) / len(per_dpi_best), 4)
        agreed.append(
            AgreedOutlinedTextToken(
                normalized_text=norm_txt,
                raw_texts=tuple(item[2] for item in sorted(per_dpi_best, key=lambda x: x[0])),
                source_sha256=clean_sha,
                page_index=page_index,
                bbox_pdf_pts=avg_box,
                agreement_dpis=agreed_dpis,
                agreement_ratio=round(len(agreed_dpis) / len(dpis), 4),
                mean_confidence=mean_conf,
            )
        )

    agreed.sort(key=lambda t: (t.bbox_pdf_pts[1], t.bbox_pdf_pts[0], t.normalized_text))
    receipt_payload = {
        "source_sha256": clean_sha,
        "page_index": page_index,
        "region_bbox_pts": (round(rx0, 3), round(ry0, 3), round(rx1, 3), round(ry1, 3)),
        "render_dpis": dpis,
        "agreed_count": len(agreed),
        "tokens": [(t.normalized_text, t.bbox_pdf_pts, t.agreement_dpis) for t in agreed],
    }
    receipt_sha = hashlib.sha256(json.dumps(receipt_payload, sort_keys=True).encode("utf-8")).hexdigest()

    if not agreed:
        return VectorOutlinedTextExtractionResult(
            status="ABSTAINED",
            source_sha256=clean_sha,
            page_index=page_index,
            region_bbox_pts=(rx0, ry0, rx1, ry1),
            render_dpis=dpis,
            agreed_tokens=(),
            rejected_single_dpi_count=rejected_single,
            rejected_conflicting_count=rejected_conflict,
            receipt_sha256=receipt_sha,
            reason_codes=("no_multi_dpi_agreed_outlined_tokens",),
        )

    return VectorOutlinedTextExtractionResult(
        status="CORROBORATED_MULTI_DPI_OUTLINED_TEXT_SHADOW",
        source_sha256=clean_sha,
        page_index=page_index,
        region_bbox_pts=(rx0, ry0, rx1, ry1),
        render_dpis=dpis,
        agreed_tokens=tuple(agreed),
        rejected_single_dpi_count=rejected_single,
        rejected_conflicting_count=rejected_conflict,
        receipt_sha256=receipt_sha,
        reason_codes=("multi_dpi_outlined_text_corroborated_shadow",),
    )


def reconcile_outlined_cross_sheet_witness_shadow(
    *,
    extractions: Sequence[VectorOutlinedTextExtractionResult],
    expected_source_sha256: str,
    finish_specification_present: bool = False,
) -> OutlinedCrossSheetWitnessReview:
    """Reconcile multi-DPI agreed dimension/opening marks; abstain finishes if spec missing."""
    clean_sha = str(expected_source_sha256 or "").strip()
    if len(clean_sha) < 16 or not extractions:
        return OutlinedCrossSheetWitnessReview(
            status="ABSTAINED",
            source_sha256=clean_sha,
            corroborated_dimension_tokens=(),
            corroborated_opening_marks=(),
            finish_authority_status="ABSTAINED",
            finish_authority_reason="material_specification_missing",
            reason_codes=("source_provenance_or_extractions_missing",),
        )

    for ext in extractions:
        if ext.source_sha256 != clean_sha:
            return OutlinedCrossSheetWitnessReview(
                status="ABSTAINED",
                source_sha256=clean_sha,
                corroborated_dimension_tokens=(),
                corroborated_opening_marks=(),
                finish_authority_status="ABSTAINED",
                finish_authority_reason="cross_revision_or_region_sha_mismatch",
                reason_codes=("cross_revision_or_region_sha_mismatch",),
            )

    dims: set[str] = set()
    marks: set[str] = set()
    for ext in extractions:
        for tok in ext.agreed_tokens:
            val = tok.normalized_text.replace(",", "").strip()
            if _DIMENSION_MM_RE.fullmatch(val):
                mm = int(val)
                if 100 <= mm <= 30000:
                    dims.add(str(mm))
            if _OPENING_MARK_RE.fullmatch(tok.normalized_text):
                marks.add(tok.normalized_text.replace(" ", ""))

    fin_status = "REVIEW_ONLY_SPEC_PRESENT" if finish_specification_present else "ABSTAINED"
    fin_reason = (
        "finish_specification_present_pending_host_binding"
        if finish_specification_present
        else "material_specification_missing"
    )
    if not dims and not marks:
        return OutlinedCrossSheetWitnessReview(
            status="ABSTAINED",
            source_sha256=clean_sha,
            corroborated_dimension_tokens=(),
            corroborated_opening_marks=(),
            finish_authority_status=fin_status,
            finish_authority_reason=fin_reason,
            reason_codes=("no_corroborated_dimension_or_opening_witnesses",),
        )

    return OutlinedCrossSheetWitnessReview(
        status="REVIEW_ONLY_OUTLINED_WITNESSES_RECONCILED",
        source_sha256=clean_sha,
        corroborated_dimension_tokens=tuple(sorted(dims)),
        corroborated_opening_marks=tuple(sorted(marks)),
        finish_authority_status=fin_status,
        finish_authority_reason=fin_reason,
        reason_codes=("outlined_cross_sheet_witnesses_corroborated_review_only",),
    )


def _abstain_extraction(
    *,
    source_sha256: str,
    page_index: int,
    region_bbox_pts: tuple[float, float, float, float],
    render_dpis: tuple[int, ...],
    reasons: tuple[str, ...],
) -> VectorOutlinedTextExtractionResult:
    digest = hashlib.sha256(
        json.dumps({"sha": source_sha256, "page": page_index, "reasons": reasons}, sort_keys=True).encode("utf-8")
    ).hexdigest()
    return VectorOutlinedTextExtractionResult(
        status="ABSTAINED",
        source_sha256=source_sha256,
        page_index=page_index,
        region_bbox_pts=region_bbox_pts,
        render_dpis=render_dpis,
        agreed_tokens=(),
        rejected_single_dpi_count=0,
        rejected_conflicting_count=0,
        receipt_sha256=digest,
        reason_codes=reasons,
    )


_OUTLINED_CAPTION_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("roof_plan", re.compile(r"\broof\s+plan\b", re.IGNORECASE)),
    ("site_plan", re.compile(r"\bsite\s+plan\b", re.IGNORECASE)),
    ("reflected_ceiling_plan", re.compile(r"\b(?:reflected\s+)?ceiling\s+plan\b", re.IGNORECASE)),
    ("floor_finish_plan", re.compile(r"\bfloor\s+finish(?:es)?\s+plan\b", re.IGNORECASE)),
    ("floor_plan", re.compile(r"\b(?:ground\s+|first\s+|upper\s+|lower\s+|level\s+\d+\s+)?floor\s+plan\b", re.IGNORECASE)),
    ("elevation", re.compile(r"\b(?:north|south|east|west|front|rear|side|left|right)?\s*elevations?\b", re.IGNORECASE)),
    ("section", re.compile(r"\bsections?\s*(?:[A-Z]\s*[-–—]\s*[A-Z]|\d+)?\b", re.IGNORECASE)),
    ("schedule", re.compile(r"\b(?:door|window|finish(?:es)?|room|hardware)\s+schedule\b", re.IGNORECASE)),
)


@dataclass(frozen=True)
class OutlinedCaptionViewClassification:
    """Multi-DPI agreed outlined-vector in-drawing caption classification (A06/Q5446 P0)."""

    status: str  # "CORROBORATED" | "CONFLICT" | "ABSTAINED"
    view_type: str  # "floor_plan" | "roof_plan" | ... | "unproven"
    matched_view_types: tuple[str, ...]
    supporting_texts: tuple[str, ...]
    reason_codes: tuple[str, ...]
    commercial_projection_allowed: bool = False
    shadow_only: bool = True
    schema_version: str = SHADOW_SCHEMA_VERSION


def classify_outlined_caption_view_type(
    tokens: Sequence[AgreedOutlinedTextToken],
) -> OutlinedCaptionViewClassification:
    """Classify a sheet's view type from multi-DPI agreed outlined-text captions only.

    - Requires ``len(token.agreement_dpis) >= 2`` on every supporting token.
    - Never guesses on conflicting view types (e.g. both ``floor_plan`` and
      ``roof_plan`` on one sheet -> returns ``status="CONFLICT"``).
    - Never grants commercial authority (``shadow_only=True``).
    """
    multi_dpi = [t for t in tokens if len(t.agreement_dpis) >= 2 and t.normalized_text]
    if not multi_dpi:
        return OutlinedCaptionViewClassification(
            status="ABSTAINED",
            view_type="unproven",
            matched_view_types=(),
            supporting_texts=(),
            reason_codes=("no_multi_dpi_agreed_outlined_tokens",),
        )
    # Group tokens on the same visual row (within 10 pt in y) into caption lines
    ordered = sorted(multi_dpi, key=lambda t: (round(t.bbox_pdf_pts[1] / 10.0), t.bbox_pdf_pts[0]))
    lines: list[str] = []
    cur_y: float | None = None
    cur_parts: list[str] = []
    for tok in ordered:
        y = float(tok.bbox_pdf_pts[1])
        if cur_y is None or abs(y - cur_y) <= 10.0:
            cur_parts.append(tok.normalized_text)
            if cur_y is None:
                cur_y = y
        else:
            lines.append(" ".join(cur_parts))
            cur_y = y
            cur_parts = [tok.normalized_text]
    if cur_parts:
        lines.append(" ".join(cur_parts))

    matched_types: set[str] = set()
    supporting: list[str] = []
    for line in lines:
        for view_type, pattern in _OUTLINED_CAPTION_PATTERNS:
            if pattern.search(line):
                matched_types.add(view_type)
                supporting.append(line)
                break  # specific pattern (e.g., roof_plan) takes precedence over generic

    if not matched_types:
        return OutlinedCaptionViewClassification(
            status="ABSTAINED",
            view_type="unproven",
            matched_view_types=(),
            supporting_texts=(),
            reason_codes=("no_outlined_view_caption_matched",),
        )
    sorted_types = tuple(sorted(matched_types))
    if len(sorted_types) > 1:
        return OutlinedCaptionViewClassification(
            status="CONFLICT",
            view_type="unproven",
            matched_view_types=sorted_types,
            supporting_texts=tuple(sorted(set(supporting))),
            reason_codes=("conflicting_outlined_view_captions_on_sheet",),
        )
    return OutlinedCaptionViewClassification(
        status="CORROBORATED",
        view_type=sorted_types[0],
        matched_view_types=sorted_types,
        supporting_texts=tuple(sorted(set(supporting))),
        reason_codes=("outlined_in_drawing_caption_corroborated",),
    )


_CROSS_REFERENCE_PREFIX_RE = re.compile(
    r"\b(?:REFER(?:\s+TO)?|SEE|AS\s+PER|PER|SHOWN\s+ON|DETAIL\s+ON|NOTE\s+ON)\b",
    re.IGNORECASE,
)


@dataclass(frozen=True)
class OutlinedViewportRegionSpec:
    """Bounded source viewport region on a sheet for per-viewport caption association."""

    viewport_id: str
    page_index: int
    bbox_pdf_pts: tuple[float, float, float, float]


@dataclass(frozen=True)
class ViewportOutlinedCaptionAssociation:
    """Source-bound per-viewport outlined caption verdict (never whole-page winner)."""

    viewport_id: str
    page_index: int
    source_sha256: str
    status: str  # "CORROBORATED" | "CONFLICT" | "ABSTAINED"
    view_type: str
    matched_view_types: tuple[str, ...]
    supporting_texts: tuple[str, ...]
    supporting_bboxes_pdf_pts: tuple[tuple[float, float, float, float], ...]
    rejected_cross_reference_texts: tuple[str, ...]
    reason_codes: tuple[str, ...]
    commercial_projection_allowed: bool = False
    shadow_only: bool = True
    schema_version: str = SHADOW_SCHEMA_VERSION


@dataclass(frozen=True)
class SheetPerViewportOutlinedCaptionResult:
    """Per-viewport outlined caption association across one sheet (supports mixed sheets)."""

    page_index: int
    source_sha256: str
    is_mixed_sheet: bool
    viewports: tuple[ViewportOutlinedCaptionAssociation, ...]
    unassigned_caption_texts: tuple[str, ...]
    rejected_cross_reference_texts: tuple[str, ...]
    reason_codes: tuple[str, ...]
    commercial_projection_allowed: bool = False
    shadow_only: bool = True
    schema_version: str = SHADOW_SCHEMA_VERSION


def _group_outlined_tokens_to_lines_with_bboxes(
    tokens: Sequence[AgreedOutlinedTextToken],
) -> list[tuple[str, tuple[float, float, float, float]]]:
    """Group multi-DPI agreed tokens on the same visual row into (text, merged_bbox)."""
    ordered = sorted(tokens, key=lambda t: (round(t.bbox_pdf_pts[1] / 10.0), t.bbox_pdf_pts[0]))
    out: list[tuple[str, tuple[float, float, float, float]]] = []
    cur_y: float | None = None
    cur_parts: list[str] = []
    cur_boxes: list[tuple[float, float, float, float]] = []
    for tok in ordered:
        y = float(tok.bbox_pdf_pts[1])
        if cur_y is None or abs(y - cur_y) <= 10.0:
            cur_parts.append(tok.normalized_text)
            cur_boxes.append(tok.bbox_pdf_pts)
            if cur_y is None:
                cur_y = y
        else:
            out.append((
                " ".join(cur_parts),
                (
                    min(b[0] for b in cur_boxes),
                    min(b[1] for b in cur_boxes),
                    max(b[2] for b in cur_boxes),
                    max(b[3] for b in cur_boxes),
                ),
            ))
            cur_y = y
            cur_parts = [tok.normalized_text]
            cur_boxes = [tok.bbox_pdf_pts]
    if cur_parts:
        out.append((
            " ".join(cur_parts),
            (
                min(b[0] for b in cur_boxes),
                min(b[1] for b in cur_boxes),
                max(b[2] for b in cur_boxes),
                max(b[3] for b in cur_boxes),
            ),
        ))
    return out


def _bbox_center_in_viewport(
    line_bbox: tuple[float, float, float, float],
    vp_bbox: tuple[float, float, float, float],
    *,
    caption_below_margin_pts: float = 12.0,
) -> bool:
    cx = 0.5 * (line_bbox[0] + line_bbox[2])
    cy = 0.5 * (line_bbox[1] + line_bbox[3])
    vx0, vy0, vx1, vy1 = vp_bbox
    return (vx0 <= cx <= vx1) and (vy0 <= cy <= vy1 + max(0.0, float(caption_below_margin_pts)))


def associate_outlined_captions_to_viewports_shadow(
    *,
    tokens: Sequence[AgreedOutlinedTextToken],
    viewport_regions: Sequence[OutlinedViewportRegionSpec],
    expected_source_sha256: str,
    page_index: int,
    caption_below_margin_pts: float = 12.0,
) -> SheetPerViewportOutlinedCaptionResult:
    """Associate multi-DPI outlined captions to bounded viewports (MAX #7241230504).

    - Preserves separate view regions on mixed sheets (never forces a whole-page winner).
    - Rejects cross-reference prose (e.g. ``SEE ELEVATIONS``, ``REFER TO SECTION A-A``).
    - Enforces exact ``source_sha256`` + ``page_index`` + ``len(agreement_dpis) >= 2``.
    - Rejects captions claimed by multiple overlapping viewports as ambiguous.
    - Strictly ``shadow_only=True``, ``commercial_projection_allowed=False``.
    """
    clean_sha = str(expected_source_sha256 or "").strip()
    scoped_tokens = [
        t
        for t in tokens
        if len(t.agreement_dpis) >= 2
        and t.normalized_text
        and t.page_index == page_index
        and str(t.source_sha256 or "").strip() == clean_sha
    ]
    scoped_vps = [vp for vp in viewport_regions if vp.page_index == page_index]
    if not scoped_vps:
        return SheetPerViewportOutlinedCaptionResult(
            page_index=page_index,
            source_sha256=clean_sha,
            is_mixed_sheet=False,
            viewports=(),
            unassigned_caption_texts=(),
            rejected_cross_reference_texts=(),
            reason_codes=("no_viewport_regions_provided",),
        )

    lines_with_boxes = _group_outlined_tokens_to_lines_with_bboxes(scoped_tokens)
    per_vp_matches: dict[str, list[tuple[str, str, tuple[float, float, float, float]]]] = {
        vp.viewport_id: [] for vp in scoped_vps
    }
    per_vp_xrefs: dict[str, list[str]] = {vp.viewport_id: [] for vp in scoped_vps}
    unassigned: list[str] = []
    all_xrefs: list[str] = []

    for line_text, line_bbox in lines_with_boxes:
        matched_vt: str | None = None
        for vt, pattern in _OUTLINED_CAPTION_PATTERNS:
            if pattern.search(line_text):
                matched_vt = vt
                break
        if matched_vt is None:
            continue

        owners = [
            vp.viewport_id
            for vp in scoped_vps
            if _bbox_center_in_viewport(
                line_bbox,
                vp.bbox_pdf_pts,
                caption_below_margin_pts=caption_below_margin_pts,
            )
        ]
        if _CROSS_REFERENCE_PREFIX_RE.search(line_text):
            all_xrefs.append(line_text)
            if len(owners) == 1:
                per_vp_xrefs[owners[0]].append(line_text)
            continue

        if len(owners) == 1:
            per_vp_matches[owners[0]].append((matched_vt, line_text, line_bbox))
        else:
            unassigned.append(line_text)

    vp_results: list[ViewportOutlinedCaptionAssociation] = []
    corroborated_types: set[str] = set()
    for vp in scoped_vps:
        hits = per_vp_matches[vp.viewport_id]
        xrefs = tuple(per_vp_xrefs[vp.viewport_id])
        if not hits:
            rcodes = (
                ("outlined_caption_cross_reference_rejected", "no_outlined_view_caption_in_viewport")
                if xrefs
                else ("no_outlined_view_caption_in_viewport",)
            )
            vp_results.append(
                ViewportOutlinedCaptionAssociation(
                    viewport_id=vp.viewport_id,
                    page_index=page_index,
                    source_sha256=clean_sha,
                    status="ABSTAINED",
                    view_type="unproven",
                    matched_view_types=(),
                    supporting_texts=(),
                    supporting_bboxes_pdf_pts=(),
                    rejected_cross_reference_texts=xrefs,
                    reason_codes=rcodes,
                )
            )
            continue
        distinct_vts = tuple(sorted({h[0] for h in hits}))
        texts = tuple(h[1] for h in hits)
        boxes = tuple(h[2] for h in hits)
        if len(distinct_vts) > 1:
            vp_results.append(
                ViewportOutlinedCaptionAssociation(
                    viewport_id=vp.viewport_id,
                    page_index=page_index,
                    source_sha256=clean_sha,
                    status="CONFLICT",
                    view_type="unproven",
                    matched_view_types=distinct_vts,
                    supporting_texts=texts,
                    supporting_bboxes_pdf_pts=boxes,
                    rejected_cross_reference_texts=xrefs,
                    reason_codes=("conflicting_outlined_view_captions_in_viewport",),
                )
            )
            continue
        corroborated_types.add(distinct_vts[0])
        vp_results.append(
            ViewportOutlinedCaptionAssociation(
                viewport_id=vp.viewport_id,
                page_index=page_index,
                source_sha256=clean_sha,
                status="CORROBORATED",
                view_type=distinct_vts[0],
                matched_view_types=distinct_vts,
                supporting_texts=texts,
                supporting_bboxes_pdf_pts=boxes,
                rejected_cross_reference_texts=xrefs,
                reason_codes=("outlined_viewport_caption_corroborated",),
            )
        )

    is_mixed = len(corroborated_types) > 1
    sheet_reasons = (
        ("mixed_sheet_per_viewport_captions_resolved",)
        if is_mixed
        else (
            ("per_viewport_captions_resolved",)
            if corroborated_types
            else ("no_viewport_caption_corroborated",)
        )
    )
    return SheetPerViewportOutlinedCaptionResult(
        page_index=page_index,
        source_sha256=clean_sha,
        is_mixed_sheet=is_mixed,
        viewports=tuple(vp_results),
        unassigned_caption_texts=tuple(unassigned),
        rejected_cross_reference_texts=tuple(all_xrefs),
        reason_codes=sheet_reasons,
    )


def extract_interior_vector_drawing_islands_shadow(
    page: Any,
    *,
    page_index: int,
    cell_size_pts: float = 10.0,
    border_margin_pts: float = 28.0,
    right_border_fraction: float = 0.82,
    min_island_width_pts: float = 100.0,
    min_island_height_pts: float = 80.0,
    min_island_area_fraction: float = 0.03,
    max_island_area_fraction: float = 0.85,
) -> tuple[OutlinedViewportRegionSpec, ...]:
    """Propose geometry-derived interior drawing islands on unframed vector sheets.

    Strictly shadow-only diagnostic/proposer (never a producer-owned
    ``SegmentedViewport`` seal). Uses true ``page.get_drawings()`` ink clusters
    separated by whitespace gutters rather than artificial fixed page grids,
    excluding outer sheet borders and sheet-wide frames.
    """
    w = float(page.rect.width)
    h = float(page.rect.height)
    mx0 = max(0.0, float(border_margin_pts))
    my0 = max(0.0, float(border_margin_pts))
    mx1 = min(w, w * float(right_border_fraction))
    my1 = max(my0, h - float(border_margin_pts))
    bw = mx1 - mx0
    bh = my1 - my0
    if bw <= 1.0 or bh <= 1.0 or cell_size_pts <= 0.0:
        return ()

    nx = int(bw / cell_size_pts) + 1
    ny = int(bh / cell_size_pts) + 1
    occ: set[tuple[int, int]] = set()
    for d in (page.get_drawings() or ()):
        r = d.get("rect")
        if r is None:
            continue
        x0, y0, x1, y1 = float(r.x0), float(r.y0), float(r.x1), float(r.y1)
        if x1 <= mx0 or y1 <= my0 or x0 >= mx1 or y0 >= my1:
            continue
        if (x1 - x0) > bw * 0.75 or (y1 - y0) > bh * 0.75:
            continue
        gx0 = max(0, int((max(mx0, x0) - mx0) / cell_size_pts))
        gx1 = min(nx - 1, int((min(mx1, x1) - mx0) / cell_size_pts))
        gy0 = max(0, int((max(my0, y0) - my0) / cell_size_pts))
        gy1 = min(ny - 1, int((min(my1, y1) - my0) / cell_size_pts))
        for gx in range(gx0, gx1 + 1):
            for gy in range(gy0, gy1 + 1):
                occ.add((gx, gy))

    visited: set[tuple[int, int]] = set()
    body_area = bw * bh
    raw_boxes: list[tuple[float, float, float, float]] = []
    for pt in sorted(occ):
        if pt in visited:
            continue
        q: deque[tuple[int, int]] = deque([pt])
        visited.add(pt)
        minx = maxx = pt[0]
        miny = maxy = pt[1]
        while q:
            cx, cy = q.popleft()
            if cx < minx:
                minx = cx
            if cx > maxx:
                maxx = cx
            if cy < miny:
                miny = cy
            if cy > maxy:
                maxy = cy
            for dx in (-1, 0, 1):
                for dy in (-1, 0, 1):
                    nb = (cx + dx, cy + dy)
                    if nb in occ and nb not in visited:
                        visited.add(nb)
                        q.append(nb)
        rx0 = mx0 + minx * cell_size_pts
        ry0 = my0 + miny * cell_size_pts
        rx1 = min(mx1, mx0 + (maxx + 1) * cell_size_pts)
        ry1 = min(my1, my0 + (maxy + 1) * cell_size_pts)
        rw = rx1 - rx0
        rh = ry1 - ry0
        area_frac = (rw * rh) / body_area
        if (
            rw >= min_island_width_pts
            and rh >= min_island_height_pts
            and min_island_area_fraction <= area_frac <= max_island_area_fraction
        ):
            raw_boxes.append((round(rx0, 2), round(ry0, 2), round(rx1, 2), round(ry1, 2)))

    raw_boxes.sort(key=lambda b: (b[1], b[0]))
    return tuple(
        OutlinedViewportRegionSpec(
            viewport_id=f"vector_island_p{page_index + 1}_{idx + 1}",
            page_index=page_index,
            bbox_pdf_pts=box,
        )
        for idx, box in enumerate(raw_boxes)
    )


def associate_outlined_captions_to_segmented_viewports_shadow(
    *,
    tokens: Sequence[AgreedOutlinedTextToken],
    segmented_viewports: Sequence[Any],
    expected_source_sha256: str,
    page_index: int,
    caption_below_margin_pts: float = 12.0,
) -> SheetPerViewportOutlinedCaptionResult:
    """Connect multi-DPI outlined captions strictly to producer-owned SegmentedViewports (MAX #7241647457).

    - Verifies ``is_segment_page_viewports_product(vp)`` on every viewport,
      rejecting caller-fabricated / synthetic grid regions.
    - Enforces exact ``vp.page_number == page_index + 1`` and valid finite ``bounding_box``.
    - Never promotes a whole-page role on mixed sheets; rejects cross-references.
    - Strictly ``shadow_only=True``, ``commercial_projection_allowed=False``.
    """
    from pb_viewport_segmentation import is_segment_page_viewports_product

    clean_sha = str(expected_source_sha256 or "").strip()
    expected_page_number = page_index + 1
    verified_specs: list[OutlinedViewportRegionSpec] = []
    rejected_non_producer = 0
    rejected_unbounded = 0

    for vp in segmented_viewports:
        if not is_segment_page_viewports_product(vp):
            rejected_non_producer += 1
            continue
        if int(getattr(vp, "page_number", -1)) != expected_page_number:
            continue
        bbox = getattr(vp, "bounding_box", None)
        if (
            bbox is None
            or len(bbox) != 4
            or not all(math.isfinite(float(c)) for c in bbox)
            or float(bbox[2]) <= float(bbox[0])
            or float(bbox[3]) <= float(bbox[1])
        ):
            rejected_unbounded += 1
            continue
        verified_specs.append(
            OutlinedViewportRegionSpec(
                viewport_id=str(vp.view_id),
                page_index=page_index,
                bbox_pdf_pts=(
                    float(bbox[0]),
                    float(bbox[1]),
                    float(bbox[2]),
                    float(bbox[3]),
                ),
            )
        )

    if not verified_specs:
        reasons: list[str] = []
        if rejected_non_producer:
            reasons.append("unverified_non_producer_segmented_viewport_rejected")
        if rejected_unbounded:
            reasons.append("segmented_viewport_bounding_box_unavailable")
        if not reasons:
            reasons.append("no_producer_owned_segmented_viewports_on_page")
        return SheetPerViewportOutlinedCaptionResult(
            page_index=page_index,
            source_sha256=clean_sha,
            is_mixed_sheet=False,
            viewports=(),
            unassigned_caption_texts=(),
            rejected_cross_reference_texts=(),
            reason_codes=tuple(reasons),
        )

    res = associate_outlined_captions_to_viewports_shadow(
        tokens=tokens,
        viewport_regions=verified_specs,
        expected_source_sha256=clean_sha,
        page_index=page_index,
        caption_below_margin_pts=caption_below_margin_pts,
    )
    extra_reasons = list(res.reason_codes)
    if rejected_non_producer:
        extra_reasons.append("unverified_non_producer_segmented_viewport_rejected")
    if rejected_unbounded:
        extra_reasons.append("segmented_viewport_bounding_box_unavailable")
    return SheetPerViewportOutlinedCaptionResult(
        page_index=res.page_index,
        source_sha256=res.source_sha256,
        is_mixed_sheet=res.is_mixed_sheet,
        viewports=res.viewports,
        unassigned_caption_texts=res.unassigned_caption_texts,
        rejected_cross_reference_texts=res.rejected_cross_reference_texts,
        reason_codes=tuple(extra_reasons),
    )


@dataclass(frozen=True)
class AuthenticatedDrawingRegionCaptionResult:
    """Integrated drawing-region detection + multi-DPI caption association result.

    Explicitly distinguishes Tier-1 producer-owned ``SegmentedViewport`` seals
    from Tier-2 geometry-derived vector-island fallback on unframed outlined
    sheets, and never conflates shadow islands with producer-owned viewport seals.
    """

    page_index: int
    source_sha256: str
    region_authority: str  # "producer_owned_segmented_viewports" | "geometry_derived_vector_islands_shadow" | "abstained_no_regions"
    producer_owned_viewport_seal: bool
    outlined_text_suspected: bool
    sheet_result: SheetPerViewportOutlinedCaptionResult
    reason_codes: tuple[str, ...]
    commercial_projection_allowed: bool = False
    shadow_only: bool = True
    schema_version: str = SHADOW_SCHEMA_VERSION


def detect_authenticated_drawing_regions_and_captions_shadow(
    page: Any,
    *,
    source_sha256: str,
    page_index: int,
    render_dpis: Sequence[int] = (144, 216),
    body_right_fraction: float = 0.82,
    body_bottom_fraction: float = 0.90,
    ocr_callable: Callable[[bytes], Sequence[OcrRawToken]] | None = None,
    allow_vector_island_fallback: bool = True,
    caption_below_margin_pts: float = 12.0,
) -> AuthenticatedDrawingRegionCaptionResult:
    """Integrate producer-owned SegmentedViewport detection with outlined-caption association.

    1. Runs ``pb_viewport_segmentation.segment_page_viewports(page, page_number=page_index + 1)``
       and verifies every returned viewport via ``is_segment_page_viewports_product``.
    2. If bounded producer-owned viewports exist, associates multi-DPI agreed
       outlined captions strictly to those producer-owned viewports.
    3. Only when ``segment_page_viewports`` returns 0 bounded viewports AND
       ``detect_outlined_text_drawing_body`` detects an outlined-vector body
       (and ``allow_vector_island_fallback=True``), falls back explicitly to
       ``extract_interior_vector_drawing_islands_shadow`` with
       ``producer_owned_viewport_seal=False``.
    """
    from pb_viewport_segmentation import (
        is_segment_page_viewports_product,
        segment_page_viewports,
    )

    clean_sha = str(source_sha256 or "").strip()
    assess = detect_outlined_text_drawing_body(page, page_index=page_index)
    seg_vps = segment_page_viewports(page, page_number=page_index + 1)
    bounded_producer_vps = tuple(
        vp
        for vp in seg_vps
        if is_segment_page_viewports_product(vp)
        and int(getattr(vp, "page_number", -1)) == page_index + 1
        and getattr(vp, "bounding_box", None) is not None
        and len(vp.bounding_box) == 4
        and float(vp.bounding_box[2]) > float(vp.bounding_box[0])
        and float(vp.bounding_box[3]) > float(vp.bounding_box[1])
    )

    w = float(page.rect.width)
    h = float(page.rect.height)
    body_clip = (
        0.0,
        0.0,
        max(1.0, w * float(body_right_fraction)),
        max(1.0, h * float(body_bottom_fraction)),
    )

    # Tier 1: Producer-owned SegmentedViewports available
    if bounded_producer_vps:
        extraction = extract_vector_outlined_text_multi_dpi_shadow(
            page=page,
            source_sha256=clean_sha,
            page_index=page_index,
            region_bbox_pts=body_clip,
            render_dpis=render_dpis,
            ocr_callable=ocr_callable,
        )
        sheet_res = associate_outlined_captions_to_segmented_viewports_shadow(
            tokens=extraction.agreed_tokens,
            segmented_viewports=bounded_producer_vps,
            expected_source_sha256=clean_sha,
            page_index=page_index,
            caption_below_margin_pts=caption_below_margin_pts,
        )
        return AuthenticatedDrawingRegionCaptionResult(
            page_index=page_index,
            source_sha256=clean_sha,
            region_authority="producer_owned_segmented_viewports",
            producer_owned_viewport_seal=True,
            outlined_text_suspected=assess.outlined_text_suspected,
            sheet_result=sheet_res,
            reason_codes=("authenticated_producer_segmented_viewports", *sheet_res.reason_codes),
        )

    # Tier 2: Unframed outlined-vector sheet -> optional geometry-derived vector islands
    if allow_vector_island_fallback and assess.outlined_text_suspected:
        islands = extract_interior_vector_drawing_islands_shadow(
            page,
            page_index=page_index,
            right_border_fraction=body_right_fraction,
        )
        if islands:
            extraction = extract_vector_outlined_text_multi_dpi_shadow(
                page=page,
                source_sha256=clean_sha,
                page_index=page_index,
                region_bbox_pts=body_clip,
                render_dpis=render_dpis,
                ocr_callable=ocr_callable,
            )
            sheet_res = associate_outlined_captions_to_viewports_shadow(
                tokens=extraction.agreed_tokens,
                viewport_regions=islands,
                expected_source_sha256=clean_sha,
                page_index=page_index,
                caption_below_margin_pts=caption_below_margin_pts,
            )
            return AuthenticatedDrawingRegionCaptionResult(
                page_index=page_index,
                source_sha256=clean_sha,
                region_authority="geometry_derived_vector_islands_shadow",
                producer_owned_viewport_seal=False,
                outlined_text_suspected=True,
                sheet_result=sheet_res,
                reason_codes=(
                    "no_producer_owned_segmented_viewports_on_page",
                    "fallback_geometry_derived_vector_islands_shadow",
                    *sheet_res.reason_codes,
                ),
            )

    empty_sheet = SheetPerViewportOutlinedCaptionResult(
        page_index=page_index,
        source_sha256=clean_sha,
        is_mixed_sheet=False,
        viewports=(),
        unassigned_caption_texts=(),
        rejected_cross_reference_texts=(),
        reason_codes=("no_authenticated_drawing_regions_available",),
    )
    return AuthenticatedDrawingRegionCaptionResult(
        page_index=page_index,
        source_sha256=clean_sha,
        region_authority="abstained_no_regions",
        producer_owned_viewport_seal=False,
        outlined_text_suspected=assess.outlined_text_suspected,
        sheet_result=empty_sheet,
        reason_codes=("no_authenticated_drawing_regions_available",),
    )


def classify_page_in_drawing_outlined_captions_shadow(
    page: Any,
    *,
    source_sha256: str,
    page_index: int,
    render_dpis: Sequence[int] = (144, 216),
    body_right_fraction: float = 0.82,
    body_bottom_fraction: float = 0.90,
    ocr_callable: Callable[[bytes], Sequence[OcrRawToken]] | None = None,
    require_outlined_body: bool = True,
) -> OutlinedCaptionViewClassification:
    """Classify a sheet's view type via multi-DPI in-drawing body OCR (outside title block).

    Intended for outlined-vector architectural sheets where title-block-only OCR
    returns 0 titles because view captions (e.g. ``FLOOR PLAN``, ``ELEVATIONS``,
    ``ROOF PLAN``) are drawn as vector outlines inside the drawing body itself.
    Strictly shadow-only (``shadow_only=True``, ``commercial_projection_allowed=False``).
    """
    if require_outlined_body:
        assessment = detect_outlined_text_drawing_body(page, page_index=page_index)
        if not assessment.outlined_text_suspected:
            return OutlinedCaptionViewClassification(
                status="ABSTAINED",
                view_type="unproven",
                matched_view_types=(),
                supporting_texts=(),
                reason_codes=("outlined_text_body_not_suspected",),
            )
    width = float(page.rect.width)
    height = float(page.rect.height)
    body_clip = (
        0.0,
        0.0,
        max(1.0, width * float(body_right_fraction)),
        max(1.0, height * float(body_bottom_fraction)),
    )
    extraction = extract_vector_outlined_text_multi_dpi_shadow(
        page=page,
        source_sha256=source_sha256,
        page_index=page_index,
        region_bbox_pts=body_clip,
        render_dpis=render_dpis,
        ocr_callable=ocr_callable,
    )
    if not extraction.agreed_tokens:
        return OutlinedCaptionViewClassification(
            status="ABSTAINED",
            view_type="unproven",
            matched_view_types=(),
            supporting_texts=(),
            reason_codes=(*extraction.reason_codes, "no_multi_dpi_agreed_outlined_tokens"),
        )
    return classify_outlined_caption_view_type(extraction.agreed_tokens)
