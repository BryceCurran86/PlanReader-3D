"""Shadow-mode vector-outlined text, multi-resolution OCR agreement, scale, and plan-elevation reconciliation.

Covers Batch B shadow contracts:
- Task 7: Vector-outlined text recognition from CAD stroke clusters (baseline grouping & provenance)
- Task 8: Multi-resolution OCR agreement and spatial provenance across distinct DPI renders
- Task 9: Drawing scale recovery from orthogonal authenticated figured dimensions
- Task 10: Cross-view floor-plan and elevation dimension reconciliation

Strict shadow-only contract:
- ``diagnostic_only=True`` and ``commercial_projection_allowed=False`` on every output.
- Never mutates inputs, never uses project names/filenames/expected BOQ values, and
  fails closed (``ABSTAINED`` or ``CONFLICT``) on missing provenance, single-resolution
  uncorroborated OCR, single-axis scale, or cross-view disagreement.
"""

from __future__ import annotations

import math
from collections.abc import Sequence
from dataclasses import dataclass
from statistics import median

from pb_migration_contracts import EvidenceResolutionStatus, stable_contract_id

SCHEMA_VERSION = "planreader.text_scale_elevation_recovery_shadow.v1"
_EPS = 1e-6
_PT_PER_METER_1_TO_1 = 72.0 / 0.0254  # 2834.6456692913384 PDF pts per meter at 1:1

Point = tuple[float, float]
BBox = tuple[float, float, float, float]


# ---------------------------------------------------------------------------
# Shared provenance scope
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class ViewEvidenceScope:
    """Immutable document/revision/page/viewport provenance scope."""

    document_id: str
    revision_id: str
    source_sha256: str
    page_id: str
    viewport_id: str

    def __post_init__(self) -> None:
        for name in ("document_id", "revision_id", "page_id", "viewport_id"):
            val = getattr(self, name)
            if not isinstance(val, str) or not val.strip():
                raise ValueError(f"{name} must be a non-empty string")
        sha = self.source_sha256
        if not isinstance(sha, str) or len(sha) != 64 or any(c not in "0123456789abcdef" for c in sha.lower()):
            raise ValueError("source_sha256 must be a 64-character lowercase hex digest")


# ---------------------------------------------------------------------------
# Geometry & validation helpers
# ---------------------------------------------------------------------------


def _valid_point(pt: Point) -> Point | None:
    if not isinstance(pt, (tuple, list)) or len(pt) != 2:
        return None
    x, y = pt[0], pt[1]
    if isinstance(x, bool) or isinstance(y, bool) or not isinstance(x, (int, float)) or not isinstance(y, (int, float)):
        return None
    fx, fy = float(x), float(y)
    if not (math.isfinite(fx) and math.isfinite(fy)):
        return None
    return (fx, fy)


def _valid_bbox(bbox: BBox) -> BBox | None:
    if not isinstance(bbox, (tuple, list)) or len(bbox) != 4:
        return None
    vals: list[float] = []
    for v in bbox:
        if isinstance(v, bool) or not isinstance(v, (int, float)):
            return None
        fv = float(v)
        if not math.isfinite(fv):
            return None
        vals.append(fv)
    x0, y0, x1, y1 = vals
    if x1 < x0 or y1 < y0:
        return None
    return (x0, y0, x1, y1)


def _bbox_iou(a: BBox, b: BBox) -> float:
    ix0 = max(a[0], b[0])
    iy0 = max(a[1], b[1])
    ix1 = min(a[2], b[2])
    iy1 = min(a[3], b[3])
    iw = max(0.0, ix1 - ix0)
    ih = max(0.0, iy1 - iy0)
    inter = iw * ih
    if inter <= 0.0:
        return 0.0
    area_a = max(0.0, (a[2] - a[0]) * (a[3] - a[1]))
    area_b = max(0.0, (b[2] - b[0]) * (b[3] - b[1]))
    union = area_a + area_b - inter
    return inter / union if union > _EPS else 0.0


def _bbox_union(boxes: Sequence[BBox]) -> BBox:
    return (
        round(min(b[0] for b in boxes), 6),
        round(min(b[1] for b in boxes), 6),
        round(max(b[2] for b in boxes), 6),
        round(max(b[3] for b in boxes), 6),
    )


def _normalize_text(text: str) -> str:
    return " ".join(str(text or "").strip().upper().split())


# ---------------------------------------------------------------------------
# Task 7: Vector-outlined text recognition (shadow)
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class VectorOutlinedGlyphEvidence:
    """One CAD vector-outlined glyph cluster with stroke provenance and orientation."""

    glyph_id: str
    anchor_pt: Point
    char_height_pt: float
    char_width_pt: float
    baseline_angle_rad: float
    recognized_glyph: str
    stroke_count: int
    source_stroke_ids: tuple[str, ...]
    confidence: float = 1.0


@dataclass(frozen=True)
class VectorOutlinedWordShadow:
    """One assembled word token recovered from CAD vector-outlined glyph clusters."""

    word_id: str
    text: str
    baseline_angle_rad: float
    mean_char_height_pt: float
    span_length_pt: float
    glyph_ids: tuple[str, ...]
    source_stroke_ids: tuple[str, ...]
    anchor_start_pt: Point
    anchor_end_pt: Point


@dataclass(frozen=True)
class VectorOutlinedTextRecoveryShadow:
    """Shadow result for Task 7 vector-outlined text recognition."""

    status: EvidenceResolutionStatus
    reason_codes: tuple[str, ...]
    scope: ViewEvidenceScope
    candidate_id: str | None = None
    words: tuple[VectorOutlinedWordShadow, ...] = ()
    diagnostic_only: bool = True
    commercial_projection_allowed: bool = False
    schema_version: str = SCHEMA_VERSION


def _normalize_angle_mod_pi(angle: float) -> float:
    """Wrap angle into [-pi/2, pi/2) so parallel baselines align cleanly."""
    a = math.fmod(angle, math.pi)
    if a >= math.pi * 0.5:
        a -= math.pi
    elif a < -math.pi * 0.5:
        a += math.pi
    return a


def _angle_diff_directed(a: float, b: float) -> float:
    """Smallest angular difference between two directed angles in radians."""
    d = math.fmod(a - b + math.pi, 2.0 * math.pi)
    if d < 0.0:
        d += 2.0 * math.pi
    return abs(d - math.pi)


def recognize_vector_outlined_text_shadow(
    *,
    scope: ViewEvidenceScope,
    glyphs: Sequence[VectorOutlinedGlyphEvidence],
    max_char_gap_ratio: float = 0.85,
    max_baseline_offset_ratio: float = 0.35,
    max_height_ratio: float = 1.35,
    angle_tolerance_rad: float = 0.08,
    min_glyph_confidence: float = 0.70,
) -> VectorOutlinedTextRecoveryShadow:
    """Assemble CAD vector-outlined glyphs into rotation/scale-invariant word runs (Task 7).

    - Requires non-empty vector stroke provenance and finite glyph geometry.
    - Groups glyphs along shared directed baselines using dimensionless ratios of
      ``char_height_pt`` so grouping is invariant to translation, rotation, and uniform scale.
    - Fails closed (``CONFLICT``) on duplicate overlapping glyphs at the same location with
      conflicting characters, or ``ABSTAINED`` when no valid vector glyphs are present.
    """
    if not glyphs:
        return VectorOutlinedTextRecoveryShadow(
            status=EvidenceResolutionStatus.ABSTAINED,
            reason_codes=("missing_vector_glyph_evidence",),
            scope=scope,
        )

    validated: list[VectorOutlinedGlyphEvidence] = []
    seen_ids: set[str] = set()
    for g in glyphs:
        if not isinstance(g, VectorOutlinedGlyphEvidence):
            return VectorOutlinedTextRecoveryShadow(
                status=EvidenceResolutionStatus.ABSTAINED,
                reason_codes=("invalid_vector_glyph_record",),
                scope=scope,
            )
        if not g.glyph_id.strip() or g.glyph_id in seen_ids:
            return VectorOutlinedTextRecoveryShadow(
                status=EvidenceResolutionStatus.CONFLICT,
                reason_codes=("duplicate_or_empty_glyph_id",),
                scope=scope,
            )
        seen_ids.add(g.glyph_id)
        pt = _valid_point(g.anchor_pt)
        if (
            pt is None
            or not math.isfinite(g.char_height_pt)
            or g.char_height_pt <= _EPS
            or not math.isfinite(g.char_width_pt)
            or g.char_width_pt <= _EPS
            or not math.isfinite(g.baseline_angle_rad)
            or g.stroke_count < 1
            or not g.source_stroke_ids
            or any(not isinstance(s, str) or not s.strip() for s in g.source_stroke_ids)
        ):
            return VectorOutlinedTextRecoveryShadow(
                status=EvidenceResolutionStatus.ABSTAINED,
                reason_codes=("invalid_vector_glyph_geometry_or_provenance",),
                scope=scope,
            )
        ch = g.recognized_glyph.strip()
        if len(ch) != 1:
            return VectorOutlinedTextRecoveryShadow(
                status=EvidenceResolutionStatus.ABSTAINED,
                reason_codes=("invalid_vector_glyph_character",),
                scope=scope,
            )
        if not math.isfinite(g.confidence) or g.confidence < min_glyph_confidence or g.confidence > 1.0:
            return VectorOutlinedTextRecoveryShadow(
                status=EvidenceResolutionStatus.ABSTAINED,
                reason_codes=("low_confidence_vector_glyph",),
                scope=scope,
            )
        validated.append(g)

    # Check for conflicting glyphs occupying the same spatial anchor.
    for i in range(len(validated)):
        for j in range(i + 1, len(validated)):
            ga, gb = validated[i], validated[j]
            dist = math.hypot(ga.anchor_pt[0] - gb.anchor_pt[0], ga.anchor_pt[1] - gb.anchor_pt[1])
            min_h = min(ga.char_height_pt, gb.char_height_pt)
            if dist <= 0.15 * min_h:
                return VectorOutlinedTextRecoveryShadow(
                    status=EvidenceResolutionStatus.CONFLICT,
                    reason_codes=("overlapping_conflicting_vector_glyphs",),
                    scope=scope,
                )

    # Build undirected adjacency graph between compatible adjacent glyphs on the same baseline.
    # Deterministic order: sort by glyph_id first.
    ordered = sorted(validated, key=lambda g: g.glyph_id)
    n = len(ordered)
    adj: list[list[int]] = [[] for _ in range(n)]

    for i in range(n):
        gi = ordered[i]
        ux, uy = math.cos(gi.baseline_angle_rad), math.sin(gi.baseline_angle_rad)
        nx, ny = -uy, ux
        for j in range(i + 1, n):
            gj = ordered[j]
            if _angle_diff_directed(gi.baseline_angle_rad, gj.baseline_angle_rad) > angle_tolerance_rad:
                continue
            h_ratio = max(gi.char_height_pt, gj.char_height_pt) / min(gi.char_height_pt, gj.char_height_pt)
            if h_ratio > max_height_ratio:
                continue
            mean_h = 0.5 * (gi.char_height_pt + gj.char_height_pt)
            dx = gj.anchor_pt[0] - gi.anchor_pt[0]
            dy = gj.anchor_pt[1] - gi.anchor_pt[1]
            perp = abs(dx * nx + dy * ny)
            if perp > max_baseline_offset_ratio * mean_h:
                continue
            along = abs(dx * ux + dy * uy)
            # Center-to-center distance along baseline minus half-widths = inter-glyph gap.
            gap = along - 0.5 * (gi.char_width_pt + gj.char_width_pt)
            if gap <= max_char_gap_ratio * mean_h:
                adj[i].append(j)
                adj[j].append(i)

    # Extract connected components = word runs.
    visited = [False] * n
    words: list[VectorOutlinedWordShadow] = []
    for start in range(n):
        if visited[start]:
            continue
        comp_indices: list[int] = []
        stack = [start]
        visited[start] = True
        while stack:
            curr = stack.pop()
            comp_indices.append(curr)
            for nxt in adj[curr]:
                if not visited[nxt]:
                    visited[nxt] = True
                    stack.append(nxt)

        comp = [ordered[idx] for idx in comp_indices]
        # Circular mean of directed baseline angles.
        mean_cos = sum(math.cos(g.baseline_angle_rad) for g in comp) / len(comp)
        mean_sin = sum(math.sin(g.baseline_angle_rad) for g in comp) / len(comp)
        angle = math.atan2(mean_sin, mean_cos)
        ux, uy = math.cos(angle), math.sin(angle)

        # Sort glyphs strictly along the baseline direction (input-order invariant).
        comp.sort(key=lambda g: (round(g.anchor_pt[0] * ux + g.anchor_pt[1] * uy, 6), g.glyph_id))
        text = "".join(g.recognized_glyph.strip() for g in comp)
        mean_h = round(sum(g.char_height_pt for g in comp) / len(comp), 6)
        first_pt = (round(comp[0].anchor_pt[0], 6), round(comp[0].anchor_pt[1], 6))
        last_pt = (round(comp[-1].anchor_pt[0], 6), round(comp[-1].anchor_pt[1], 6))
        span_len = round(
            math.hypot(last_pt[0] - first_pt[0], last_pt[1] - first_pt[1])
            + 0.5 * (comp[0].char_width_pt + comp[-1].char_width_pt),
            6,
        )
        glyph_ids = tuple(g.glyph_id for g in comp)
        stroke_ids = tuple(sorted({sid for g in comp for sid in g.source_stroke_ids}))
        wid = stable_contract_id(
            "vec_word_shadow",
            {
                "document_id": scope.document_id,
                "page_id": scope.page_id,
                "viewport_id": scope.viewport_id,
                "text": text,
                "glyph_ids": glyph_ids,
            },
        )
        words.append(
            VectorOutlinedWordShadow(
                word_id=wid,
                text=text,
                baseline_angle_rad=round(angle, 6),
                mean_char_height_pt=mean_h,
                span_length_pt=span_len,
                glyph_ids=glyph_ids,
                source_stroke_ids=stroke_ids,
                anchor_start_pt=first_pt,
                anchor_end_pt=last_pt,
            )
        )

    words.sort(key=lambda w: (w.text, w.glyph_ids))
    cid = stable_contract_id(
        "vec_text_recovery_shadow",
        {
            "document_id": scope.document_id,
            "revision_id": scope.revision_id,
            "page_id": scope.page_id,
            "viewport_id": scope.viewport_id,
            "word_ids": [w.word_id for w in words],
        },
    )
    return VectorOutlinedTextRecoveryShadow(
        status=EvidenceResolutionStatus.CANDIDATE,
        reason_codes=(),
        scope=scope,
        candidate_id=cid,
        words=tuple(words),
    )


# ---------------------------------------------------------------------------
# Task 8: Multi-resolution OCR agreement and spatial provenance (shadow)
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class MultiResOcrObservation:
    """One OCR token observation at a specific raster DPI with full render provenance."""

    observation_id: str
    dpi: int
    text: str
    bbox_pdf_pts: BBox
    confidence: float
    render_sha256: str
    engine_id: str


@dataclass(frozen=True)
class AgreedOcrTokenShadow:
    """One spatially corroborated OCR token agreed upon across >= 2 distinct DPIs."""

    token_id: str
    normalized_text: str
    consensus_bbox_pdf_pts: BBox
    agreed_dpis: tuple[int, ...]
    observation_ids: tuple[str, ...]
    render_sha256s: tuple[str, ...]
    min_confidence: float


@dataclass(frozen=True)
class MultiResOcrAgreementShadow:
    """Shadow result for Task 8 multi-resolution OCR agreement and spatial provenance."""

    status: EvidenceResolutionStatus
    reason_codes: tuple[str, ...]
    scope: ViewEvidenceScope
    candidate_id: str | None = None
    agreed_tokens: tuple[AgreedOcrTokenShadow, ...] = ()
    diagnostic_only: bool = True
    commercial_projection_allowed: bool = False
    schema_version: str = SCHEMA_VERSION


def reconcile_multires_ocr_agreement_shadow(
    *,
    scope: ViewEvidenceScope,
    observations: Sequence[MultiResOcrObservation],
    min_distinct_dpis: int = 2,
    min_spatial_iou: float = 0.45,
    min_confidence: float = 0.65,
) -> MultiResOcrAgreementShadow:
    """Corroborate OCR tokens across multiple raster resolutions in PDF-point space (Task 8).

    - Requires >= ``min_distinct_dpis`` distinct DPIs agreeing on normalized text and
      spatial overlap (``IoU >= min_spatial_iou``) for every token cluster.
    - Fails closed with ``CONFLICT`` if distinct DPIs disagree on text for the same spatial
      region, or if multiple observations from the same DPI collide in one spatial cluster.
    - Fails closed with ``ABSTAINED`` if any cluster is only observed at a single DPI.
    """
    if not observations:
        return MultiResOcrAgreementShadow(
            status=EvidenceResolutionStatus.ABSTAINED,
            reason_codes=("missing_multires_ocr_observations",),
            scope=scope,
        )

    validated: list[MultiResOcrObservation] = []
    seen_obs_ids: set[str] = set()
    for obs in observations:
        if not isinstance(obs, MultiResOcrObservation):
            return MultiResOcrAgreementShadow(
                status=EvidenceResolutionStatus.ABSTAINED,
                reason_codes=("invalid_ocr_observation_record",),
                scope=scope,
            )
        if not obs.observation_id.strip() or obs.observation_id in seen_obs_ids:
            return MultiResOcrAgreementShadow(
                status=EvidenceResolutionStatus.CONFLICT,
                reason_codes=("duplicate_or_empty_observation_id",),
                scope=scope,
            )
        seen_obs_ids.add(obs.observation_id)
        bbox = _valid_bbox(obs.bbox_pdf_pts)
        if (
            bbox is None
            or isinstance(obs.dpi, bool)
            or not isinstance(obs.dpi, int)
            or obs.dpi <= 0
            or not _normalize_text(obs.text)
            or not isinstance(obs.render_sha256, str)
            or len(obs.render_sha256) != 64
            or not isinstance(obs.engine_id, str)
            or not obs.engine_id.strip()
            or not math.isfinite(obs.confidence)
            or obs.confidence < min_confidence
            or obs.confidence > 1.0
        ):
            return MultiResOcrAgreementShadow(
                status=EvidenceResolutionStatus.ABSTAINED,
                reason_codes=("invalid_or_low_confidence_ocr_observation",),
                scope=scope,
            )
        validated.append(obs)

    ordered = sorted(validated, key=lambda o: o.observation_id)
    n = len(ordered)
    adj: list[list[int]] = [[] for _ in range(n)]
    for i in range(n):
        for j in range(i + 1, n):
            if _bbox_iou(ordered[i].bbox_pdf_pts, ordered[j].bbox_pdf_pts) >= min_spatial_iou:
                adj[i].append(j)
                adj[j].append(i)

    visited = [False] * n
    agreed: list[AgreedOcrTokenShadow] = []
    for start in range(n):
        if visited[start]:
            continue
        comp_indices: list[int] = []
        stack = [start]
        visited[start] = True
        while stack:
            curr = stack.pop()
            comp_indices.append(curr)
            for nxt in adj[curr]:
                if not visited[nxt]:
                    visited[nxt] = True
                    stack.append(nxt)

        cluster = [ordered[idx] for idx in comp_indices]
        dpis = [o.dpi for o in cluster]
        if len(set(dpis)) != len(dpis):
            return MultiResOcrAgreementShadow(
                status=EvidenceResolutionStatus.CONFLICT,
                reason_codes=("ambiguous_multires_ocr_spatial_collision",),
                scope=scope,
            )
        if len(set(dpis)) < min_distinct_dpis:
            return MultiResOcrAgreementShadow(
                status=EvidenceResolutionStatus.ABSTAINED,
                reason_codes=("single_resolution_ocr_uncorroborated",),
                scope=scope,
            )
        norm_texts = {_normalize_text(o.text) for o in cluster}
        if len(norm_texts) > 1:
            return MultiResOcrAgreementShadow(
                status=EvidenceResolutionStatus.CONFLICT,
                reason_codes=("multires_ocr_text_disagreement",),
                scope=scope,
            )
        agreed_text = next(iter(norm_texts))
        consensus_bbox = _bbox_union([o.bbox_pdf_pts for o in cluster])
        obs_ids = tuple(sorted(o.observation_id for o in cluster))
        dpi_tuple = tuple(sorted(set(dpis)))
        sha_tuple = tuple(sorted({o.render_sha256 for o in cluster}))
        tid = stable_contract_id(
            "ocr_token_shadow",
            {
                "document_id": scope.document_id,
                "page_id": scope.page_id,
                "viewport_id": scope.viewport_id,
                "text": agreed_text,
                "observation_ids": obs_ids,
            },
        )
        agreed.append(
            AgreedOcrTokenShadow(
                token_id=tid,
                normalized_text=agreed_text,
                consensus_bbox_pdf_pts=consensus_bbox,
                agreed_dpis=dpi_tuple,
                observation_ids=obs_ids,
                render_sha256s=sha_tuple,
                min_confidence=round(min(o.confidence for o in cluster), 6),
            )
        )

    agreed.sort(key=lambda t: (t.normalized_text, t.observation_ids))
    cid = stable_contract_id(
        "multires_ocr_agreement_shadow",
        {
            "document_id": scope.document_id,
            "revision_id": scope.revision_id,
            "page_id": scope.page_id,
            "viewport_id": scope.viewport_id,
            "token_ids": [t.token_id for t in agreed],
        },
    )
    return MultiResOcrAgreementShadow(
        status=EvidenceResolutionStatus.CANDIDATE,
        reason_codes=(),
        scope=scope,
        candidate_id=cid,
        agreed_tokens=tuple(agreed),
    )


# ---------------------------------------------------------------------------
# Task 9: Drawing scale recovery from authenticated figured dimensions (shadow)
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class AuthenticatedFiguredDimensionEvidence:
    """One source-backed figured dimension with >= 2 distinct witness IDs."""

    dimension_id: str
    value_mm: float
    endpoint_a_pt: Point
    endpoint_b_pt: Point
    witness_ids: tuple[str, ...]
    text_provenance_id: str


@dataclass(frozen=True)
class FiguredScaleRecoveryShadow:
    """Shadow result for Task 9 drawing scale recovery from figured dimensions."""

    status: EvidenceResolutionStatus
    reason_codes: tuple[str, ...]
    scope: ViewEvidenceScope
    candidate_id: str | None = None
    scale_pt_per_m: float | None = None
    implied_scale_denominator: float | None = None
    max_relative_spread: float | None = None
    corroborated_dimension_ids: tuple[str, ...] = ()
    witness_ids: tuple[str, ...] = ()
    diagnostic_only: bool = True
    commercial_projection_allowed: bool = False
    schema_version: str = SCHEMA_VERSION


def recover_drawing_scale_from_figured_dimensions_shadow(
    *,
    scope: ViewEvidenceScope,
    dimensions: Sequence[AuthenticatedFiguredDimensionEvidence],
    max_relative_spread: float = 0.01,
    min_orthogonal_sin: float = 0.85,
) -> FiguredScaleRecoveryShadow:
    """Recover drawing scale from >= 2 mutually consistent orthogonal figured dimensions (Task 9).

    - Requires >= 2 independent dimensions with >= 2 distinct witness IDs each.
    - Requires at least one pair of dimensions whose directions are sufficiently independent
      (``|sin(angle_diff)| >= min_orthogonal_sin``) to prevent single-axis distortion errors.
    - Fails closed with ``CONFLICT`` if implied scales disagree beyond ``max_relative_spread``.
    """
    if len(dimensions) < 2:
        return FiguredScaleRecoveryShadow(
            status=EvidenceResolutionStatus.ABSTAINED,
            reason_codes=("insufficient_figured_dimension_evidence",),
            scope=scope,
        )

    ratios: list[float] = []
    directions: list[tuple[float, float]] = []
    dim_ids: list[str] = []
    all_witnesses: set[str] = set()
    seen_dim_ids: set[str] = set()

    for dim in sorted(dimensions, key=lambda d: d.dimension_id):
        if not isinstance(dim, AuthenticatedFiguredDimensionEvidence):
            return FiguredScaleRecoveryShadow(
                status=EvidenceResolutionStatus.ABSTAINED,
                reason_codes=("invalid_figured_dimension_record",),
                scope=scope,
            )
        if not dim.dimension_id.strip() or dim.dimension_id in seen_dim_ids:
            return FiguredScaleRecoveryShadow(
                status=EvidenceResolutionStatus.CONFLICT,
                reason_codes=("duplicate_or_empty_dimension_id",),
                scope=scope,
            )
        seen_dim_ids.add(dim.dimension_id)
        pa = _valid_point(dim.endpoint_a_pt)
        pb = _valid_point(dim.endpoint_b_pt)
        if (
            pa is None
            or pb is None
            or isinstance(dim.value_mm, bool)
            or not isinstance(dim.value_mm, (int, float))
            or not math.isfinite(float(dim.value_mm))
            or float(dim.value_mm) <= 0.0
            or not dim.text_provenance_id.strip()
            or len(dim.witness_ids) < 2
            or any(not isinstance(w, str) or not w.strip() for w in dim.witness_ids)
            or len(set(dim.witness_ids)) < 2
        ):
            return FiguredScaleRecoveryShadow(
                status=EvidenceResolutionStatus.ABSTAINED,
                reason_codes=("unauthenticated_figured_dimension_evidence",),
                scope=scope,
            )
        dx = pb[0] - pa[0]
        dy = pb[1] - pa[1]
        span_pt = math.hypot(dx, dy)
        if span_pt <= _EPS:
            return FiguredScaleRecoveryShadow(
                status=EvidenceResolutionStatus.ABSTAINED,
                reason_codes=("degenerate_figured_dimension_span",),
                scope=scope,
            )
        value_m = float(dim.value_mm) / 1000.0
        ratios.append(span_pt / value_m)
        directions.append((dx / span_pt, dy / span_pt))
        dim_ids.append(dim.dimension_id)
        all_witnesses.update(dim.witness_ids)

    # Verify independent (near-orthogonal) two-axis coverage.
    has_orthogonal_pair = False
    for i in range(len(directions)):
        for j in range(i + 1, len(directions)):
            sin_theta = abs(directions[i][0] * directions[j][1] - directions[i][1] * directions[j][0])
            if sin_theta >= min_orthogonal_sin:
                has_orthogonal_pair = True
                break
        if has_orthogonal_pair:
            break

    if not has_orthogonal_pair:
        return FiguredScaleRecoveryShadow(
            status=EvidenceResolutionStatus.ABSTAINED,
            reason_codes=("missing_orthogonal_figured_dimension_axis",),
            scope=scope,
        )

    med_scale = float(median(ratios))
    spread = max(abs(r - med_scale) / med_scale for r in ratios)
    if spread > max_relative_spread:
        return FiguredScaleRecoveryShadow(
            status=EvidenceResolutionStatus.CONFLICT,
            reason_codes=("conflicting_figured_dimension_scales",),
            scope=scope,
            max_relative_spread=round(spread, 6),
        )

    scale_rounded = round(med_scale, 6)
    denom_rounded = round(_PT_PER_METER_1_TO_1 / med_scale, 4)
    cid = stable_contract_id(
        "figured_scale_shadow",
        {
            "document_id": scope.document_id,
            "revision_id": scope.revision_id,
            "page_id": scope.page_id,
            "viewport_id": scope.viewport_id,
            "dimension_ids": dim_ids,
            "scale_pt_per_m": f"{scale_rounded:.4f}",
        },
    )
    return FiguredScaleRecoveryShadow(
        status=EvidenceResolutionStatus.CANDIDATE,
        reason_codes=(),
        scope=scope,
        candidate_id=cid,
        scale_pt_per_m=scale_rounded,
        implied_scale_denominator=denom_rounded,
        max_relative_spread=round(spread, 6),
        corroborated_dimension_ids=tuple(dim_ids),
        witness_ids=tuple(sorted(all_witnesses)),
    )


# ---------------------------------------------------------------------------
# Task 10: Reconcile floor-plan and elevation dimensions (shadow)
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class CrossViewDimensionEvidence:
    """One figured span on either a floor plan or an elevation view linked to a shared entity."""

    dimension_id: str
    shared_entity_id: str
    dimension_role: str  # e.g., "overall_wall_length", "opening_width", "facade_span"
    value_mm: float
    witness_ids: tuple[str, ...]


@dataclass(frozen=True)
class ReconciledPlanElevationSpanShadow:
    """One corroborated plan-to-elevation span pair."""

    reconciled_id: str
    shared_entity_id: str
    dimension_role: str
    plan_dimension_id: str
    elevation_dimension_id: str
    plan_value_mm: float
    elevation_value_mm: float
    delta_mm: float
    reconciled_value_mm: float


@dataclass(frozen=True)
class PlanElevationReconciliationShadow:
    """Shadow result for Task 10 floor-plan and elevation dimension reconciliation."""

    status: EvidenceResolutionStatus
    reason_codes: tuple[str, ...]
    plan_scope: ViewEvidenceScope
    elevation_scope: ViewEvidenceScope
    candidate_id: str | None = None
    reconciled_spans: tuple[ReconciledPlanElevationSpanShadow, ...] = ()
    unpaired_entity_ids: tuple[str, ...] = ()
    diagnostic_only: bool = True
    commercial_projection_allowed: bool = False
    schema_version: str = SCHEMA_VERSION


def reconcile_plan_elevation_dimensions_shadow(
    *,
    plan_scope: ViewEvidenceScope,
    elevation_scope: ViewEvidenceScope,
    plan_dimensions: Sequence[CrossViewDimensionEvidence],
    elevation_dimensions: Sequence[CrossViewDimensionEvidence],
    tolerance_mm: float = 15.0,
) -> PlanElevationReconciliationShadow:
    """Reconcile floor-plan and elevation dimensions for shared physical entities (Task 10).

    - Requires ``plan_scope`` and ``elevation_scope`` to share identical ``document_id``,
      ``revision_id``, and ``source_sha256`` (stale/cross-revision views fail closed).
    - Pairs strictly by ``(shared_entity_id, dimension_role)`` — never by nearest value.
    - Fails closed with ``CONFLICT`` on duplicate conflicting spans within one view or
      cross-view disagreement exceeding ``tolerance_mm``.
    - Fails closed with ``ABSTAINED`` if any entity is unpaired across views.
    """
    if (
        plan_scope.document_id != elevation_scope.document_id
        or plan_scope.revision_id != elevation_scope.revision_id
        or plan_scope.source_sha256 != elevation_scope.source_sha256
    ):
        return PlanElevationReconciliationShadow(
            status=EvidenceResolutionStatus.CONFLICT,
            reason_codes=("cross_view_document_or_revision_mismatch",),
            plan_scope=plan_scope,
            elevation_scope=elevation_scope,
        )

    if not plan_dimensions or not elevation_dimensions:
        return PlanElevationReconciliationShadow(
            status=EvidenceResolutionStatus.ABSTAINED,
            reason_codes=("missing_plan_or_elevation_dimensions",),
            plan_scope=plan_scope,
            elevation_scope=elevation_scope,
        )

    def _index_view(
        items: Sequence[CrossViewDimensionEvidence],
    ) -> tuple[dict[tuple[str, str], CrossViewDimensionEvidence] | None, str | None]:
        out: dict[tuple[str, str], CrossViewDimensionEvidence] = {}
        for item in items:
            if not isinstance(item, CrossViewDimensionEvidence):
                return None, "invalid_cross_view_dimension_record"
            if (
                not item.dimension_id.strip()
                or not item.shared_entity_id.strip()
                or not item.dimension_role.strip()
                or isinstance(item.value_mm, bool)
                or not isinstance(item.value_mm, (int, float))
                or not math.isfinite(float(item.value_mm))
                or float(item.value_mm) <= 0.0
                or len(item.witness_ids) < 2
                or any(not isinstance(w, str) or not w.strip() for w in item.witness_ids)
                or len(set(item.witness_ids)) < 2
            ):
                return None, "unauthenticated_cross_view_dimension"
            key = (item.shared_entity_id.strip(), item.dimension_role.strip())
            if key in out:
                return None, "duplicate_entity_dimension_in_single_view"
            out[key] = item
        return out, None

    plan_map, plan_err = _index_view(plan_dimensions)
    if plan_err or plan_map is None:
        status = (
            EvidenceResolutionStatus.CONFLICT
            if plan_err == "duplicate_entity_dimension_in_single_view"
            else EvidenceResolutionStatus.ABSTAINED
        )
        return PlanElevationReconciliationShadow(
            status=status,
            reason_codes=(plan_err or "invalid_plan_dimensions",),
            plan_scope=plan_scope,
            elevation_scope=elevation_scope,
        )

    elev_map, elev_err = _index_view(elevation_dimensions)
    if elev_err or elev_map is None:
        status = (
            EvidenceResolutionStatus.CONFLICT
            if elev_err == "duplicate_entity_dimension_in_single_view"
            else EvidenceResolutionStatus.ABSTAINED
        )
        return PlanElevationReconciliationShadow(
            status=status,
            reason_codes=(elev_err or "invalid_elevation_dimensions",),
            plan_scope=plan_scope,
            elevation_scope=elevation_scope,
        )

    all_keys = sorted(set(plan_map.keys()) | set(elev_map.keys()))
    unpaired: list[str] = []
    reconciled: list[ReconciledPlanElevationSpanShadow] = []

    for key in all_keys:
        if key not in plan_map or key not in elev_map:
            unpaired.append(key[0])
            continue
        p_dim = plan_map[key]
        e_dim = elev_map[key]
        delta = abs(float(p_dim.value_mm) - float(e_dim.value_mm))
        if delta > tolerance_mm + _EPS:
            return PlanElevationReconciliationShadow(
                status=EvidenceResolutionStatus.CONFLICT,
                reason_codes=("plan_elevation_dimension_mismatch",),
                plan_scope=plan_scope,
                elevation_scope=elevation_scope,
            )
        rec_val = round(0.5 * (float(p_dim.value_mm) + float(e_dim.value_mm)), 4)
        rid = stable_contract_id(
            "plan_elev_span_shadow",
            {
                "document_id": plan_scope.document_id,
                "revision_id": plan_scope.revision_id,
                "shared_entity_id": key[0],
                "dimension_role": key[1],
                "plan_dimension_id": p_dim.dimension_id,
                "elevation_dimension_id": e_dim.dimension_id,
            },
        )
        reconciled.append(
            ReconciledPlanElevationSpanShadow(
                reconciled_id=rid,
                shared_entity_id=key[0],
                dimension_role=key[1],
                plan_dimension_id=p_dim.dimension_id,
                elevation_dimension_id=e_dim.dimension_id,
                plan_value_mm=round(float(p_dim.value_mm), 4),
                elevation_value_mm=round(float(e_dim.value_mm), 4),
                delta_mm=round(delta, 4),
                reconciled_value_mm=rec_val,
            )
        )

    if unpaired:
        return PlanElevationReconciliationShadow(
            status=EvidenceResolutionStatus.ABSTAINED,
            reason_codes=("unpaired_cross_view_dimension",),
            plan_scope=plan_scope,
            elevation_scope=elevation_scope,
            reconciled_spans=tuple(reconciled),
            unpaired_entity_ids=tuple(sorted(set(unpaired))),
        )

    cid = stable_contract_id(
        "plan_elev_reconcile_shadow",
        {
            "document_id": plan_scope.document_id,
            "revision_id": plan_scope.revision_id,
            "plan_page_id": plan_scope.page_id,
            "elevation_page_id": elevation_scope.page_id,
            "reconciled_ids": [r.reconciled_id for r in reconciled],
        },
    )
    return PlanElevationReconciliationShadow(
        status=EvidenceResolutionStatus.CANDIDATE,
        reason_codes=(),
        plan_scope=plan_scope,
        elevation_scope=elevation_scope,
        candidate_id=cid,
        reconciled_spans=tuple(reconciled),
        unpaired_entity_ids=(),
    )
