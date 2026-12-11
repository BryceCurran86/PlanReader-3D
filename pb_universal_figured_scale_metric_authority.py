"""Universal independent figured-dimension & calibrated-scale metric authority (AG22 / AG30).

Zero job-specific identifiers, room names, page numbers, coordinates, or benchmark values.

Rules enforced:
- Title-block-only scale NEVER grants metric authority on its own (`ABSTAINED`).
- Foreign-viewport or cross-page/cross-revision dimension observations are rejected.
- Every figured dimension chain along an axis (X or Y) is verified for:
  - collinearity and endpoint continuity across multi-segment chains,
  - positive finite mm values and drawn PDF point spans,
  - agreement between parallel competing chains (conflicting chains fail closed).
- Calibrated `mm/pt` along X and Y must be isotropic within 1% (`abs(rx/ry - 1) <= 0.01`)
  and, when a declared drawing scale (e.g. 1:100, 1:50) is also supplied, must corroborate
  it within 1% (conflicting scale fails closed).
- Producer-sealed receipt (`commercial_projection_allowed=False`, `takeoff_eligible=False`).
"""
from __future__ import annotations

from dataclasses import dataclass
import math
from typing import Any, Mapping, Sequence, Tuple

from shapely.geometry import Polygon

from pb_migration_contracts import EvidenceResolutionStatus, stable_contract_id

SCHEMA_VERSION = "1.0.0"
_METRIC_SEAL = object()
MM_PER_PT_FULL_SCALE = 25.4 / 72.0


def _valid_token(value: object) -> bool:
    return type(value) is str and bool(value) and value == value.strip()


def _valid_sha256(value: object) -> bool:
    return (
        type(value) is str
        and len(value) == 64
        and all(ch in "0123456789abcdefABCDEF" for ch in value)
    )


def _valid_pos_num(value: object) -> bool:
    return type(value) in (int, float) and math.isfinite(float(value)) and float(value) > 0.0


@dataclass(frozen=True)
class FiguredDimensionSegment:
    """One authenticated figured dimension segment on a specific viewport."""

    dimension_id: str
    source_sha256: str
    revision_id: str
    page_id: str
    viewport_id: str
    axis: str  # "x" | "y"
    start_pt: Tuple[float, float]
    end_pt: Tuple[float, float]
    value_mm: float


@dataclass(frozen=True)
class AuthenticatedMetricScaleReceipt:
    receipt_id: str
    target_id: str
    source_sha256: str
    revision_id: str
    page_id: str
    viewport_id: str
    status: EvidenceResolutionStatus
    reason_code: str
    mm_per_pt_x: float | None = None
    mm_per_pt_y: float | None = None
    calibrated_mm_per_pt: float | None = None
    figured_width_mm: float | None = None
    figured_depth_mm: float | None = None
    authenticated_area_m2: float | None = None
    used_dimension_ids: Tuple[str, ...] = ()
    schema_version: str = SCHEMA_VERSION
    commercial_projection_allowed: bool = False
    takeoff_eligible: bool = False
    _seal: object = None

    def __post_init__(self) -> None:
        if self._seal is not _METRIC_SEAL:
            raise TypeError("AuthenticatedMetricScaleReceipt is producer-owned")

    def to_dict(self) -> Mapping[str, Any]:
        return {
            "receipt_id": self.receipt_id,
            "target_id": self.target_id,
            "source_sha256": self.source_sha256,
            "revision_id": self.revision_id,
            "page_id": self.page_id,
            "viewport_id": self.viewport_id,
            "status": self.status.value,
            "reason_code": self.reason_code,
            "mm_per_pt_x": self.mm_per_pt_x,
            "mm_per_pt_y": self.mm_per_pt_y,
            "calibrated_mm_per_pt": self.calibrated_mm_per_pt,
            "figured_width_mm": self.figured_width_mm,
            "figured_depth_mm": self.figured_depth_mm,
            "authenticated_area_m2": self.authenticated_area_m2,
            "used_dimension_ids": list(self.used_dimension_ids),
            "schema_version": self.schema_version,
            "commercial_projection_allowed": self.commercial_projection_allowed,
            "takeoff_eligible": self.takeoff_eligible,
        }


def _abstain(
    *,
    target_id: str,
    source_sha256: str,
    revision_id: str,
    page_id: str,
    viewport_id: str,
    reason_code: str,
) -> AuthenticatedMetricScaleReceipt:
    rid = stable_contract_id(
        "universal_figured_scale_metric",
        {
            "status": EvidenceResolutionStatus.ABSTAINED.value,
            "target_id": target_id,
            "sha": source_sha256.lower(),
            "rev": revision_id,
            "page": page_id,
            "vp": viewport_id,
            "reason": reason_code,
        },
        digest_chars=24,
    )
    return AuthenticatedMetricScaleReceipt(
        receipt_id=rid,
        target_id=target_id,
        source_sha256=source_sha256.lower(),
        revision_id=revision_id,
        page_id=page_id,
        viewport_id=viewport_id,
        status=EvidenceResolutionStatus.ABSTAINED,
        reason_code=reason_code,
        _seal=_METRIC_SEAL,
    )


def _solve_axis_chain(
    segments: Sequence[FiguredDimensionSegment],
    *,
    axis: str,
    endpoint_tol_pt: float,
) -> tuple[float, float, tuple[str, ...]] | tuple[None, None, str]:
    """Validate and sum a collinear contiguous chain (or verify agreeing parallel chains)."""
    if not segments:
        return None, None, f"missing_{axis}_figured_dimensions"

    # Normalize each segment to (min_coord, max_coord, cross_coord, span_pt, value_mm, id)
    normed = []
    for seg in segments:
        if axis == "x":
            c0, c1 = float(seg.start_pt[0]), float(seg.end_pt[0])
            cross0, cross1 = float(seg.start_pt[1]), float(seg.end_pt[1])
        else:
            c0, c1 = float(seg.start_pt[1]), float(seg.end_pt[1])
            cross0, cross1 = float(seg.start_pt[0]), float(seg.end_pt[0])
        if abs(cross0 - cross1) > endpoint_tol_pt:
            return None, None, f"non_orthogonal_{axis}_dimension_segment"
        lo, hi = (c0, c1) if c0 <= c1 else (c1, c0)
        span = hi - lo
        if span <= 1e-4:
            return None, None, f"degenerate_{axis}_dimension_span"
        normed.append((lo, hi, 0.5 * (cross0 + cross1), span, float(seg.value_mm), seg.dimension_id))

    # Group into collinear chains by cross_coord within endpoint_tol_pt
    chains: list[list[tuple]] = []
    for item in sorted(normed, key=lambda x: (x[2], x[0])):
        placed = False
        for chain in chains:
            if abs(item[2] - chain[0][2]) <= endpoint_tol_pt:
                chain.append(item)
                placed = True
                break
        if not placed:
            chains.append([item])

    chain_summaries: list[tuple[float, float, float, tuple[str, ...]]] = []
    for chain in chains:
        ordered = sorted(chain, key=lambda x: (x[0], x[1]))
        # Check contiguous non-overlapping endpoints across segments in the chain
        for prev, curr in zip(ordered, ordered[1:]):
            if abs(curr[0] - prev[1]) > endpoint_tol_pt:
                return None, None, f"discontinuous_or_overlapping_{axis}_dimension_chain"
        total_span = ordered[-1][1] - ordered[0][0]
        total_mm = math.fsum(x[4] for x in ordered)
        rate = total_mm / total_span
        # Every segment in the chain must agree on mm/pt within 2%
        if any(abs((x[4] / x[3]) / rate - 1.0) > 0.02 for x in ordered):
            return None, None, f"inconsistent_segment_scale_in_{axis}_chain"
        chain_summaries.append((total_mm, total_span, rate, tuple(x[5] for x in ordered)))

    # If multiple parallel chains exist on the same axis, their calibrated rates must agree within 1%
    ref_rate = chain_summaries[0][2]
    for _mm, _span, rate, _ids in chain_summaries[1:]:
        if abs(rate / ref_rate - 1.0) > 0.01:
            return None, None, f"conflicting_parallel_{axis}_dimension_chains"

    # Use the longest-span chain for total width/depth, and include all corroborated IDs
    best = max(chain_summaries, key=lambda c: c[1])
    all_ids = tuple(sorted({did for c in chain_summaries for did in c[3]}))
    return best[0], best[2], all_ids


def authenticate_figured_scale_metric(
    *,
    target_id: str,
    source_sha256: str,
    revision_id: str,
    page_id: str,
    viewport_id: str,
    segments: Sequence[FiguredDimensionSegment],
    target_polygon_pdf_pts: Sequence[Tuple[float, float]] | None = None,
    interior_holes_pdf_pts: Sequence[Sequence[Tuple[float, float]]] = (),
    declared_scale_denominator: float | None = None,
    endpoint_tol_pt: float = 2.5,
) -> AuthenticatedMetricScaleReceipt:
    """Authenticate independent X/Y figured dimensions & calibrated scale on one viewport."""
    if not all(_valid_token(v) for v in (target_id, revision_id, page_id, viewport_id)) or not _valid_sha256(source_sha256):
        return _abstain(
            target_id=str(target_id or ""),
            source_sha256=str(source_sha256 or ""),
            revision_id=str(revision_id or ""),
            page_id=str(page_id or ""),
            viewport_id=str(viewport_id or ""),
            reason_code="invalid_target_scope_lineage",
        )
    if not segments:
        # Title-block-only scale can NEVER authorize metric quantities!
        return _abstain(
            target_id=target_id,
            source_sha256=source_sha256,
            revision_id=revision_id,
            page_id=page_id,
            viewport_id=viewport_id,
            reason_code="title_block_only_or_missing_figured_dimensions",
        )
    if declared_scale_denominator is not None and not _valid_pos_num(declared_scale_denominator):
        return _abstain(
            target_id=target_id,
            source_sha256=source_sha256,
            revision_id=revision_id,
            page_id=page_id,
            viewport_id=viewport_id,
            reason_code="invalid_declared_scale_denominator",
        )

    sha = source_sha256.lower()
    seen_ids: set[str] = set()
    x_segs: list[FiguredDimensionSegment] = []
    y_segs: list[FiguredDimensionSegment] = []

    for seg in segments:
        if (
            not isinstance(seg, FiguredDimensionSegment)
            or not _valid_token(seg.dimension_id)
            or seg.dimension_id in seen_ids
            or not _valid_sha256(seg.source_sha256)
            or not _valid_pos_num(seg.value_mm)
            or seg.axis not in ("x", "y")
        ):
            return _abstain(
                target_id=target_id,
                source_sha256=sha,
                revision_id=revision_id,
                page_id=page_id,
                viewport_id=viewport_id,
                reason_code="malformed_or_duplicate_dimension_segment",
            )
        if (
            seg.source_sha256.lower() != sha
            or seg.revision_id != revision_id
            or seg.page_id != page_id
            or seg.viewport_id != viewport_id
        ):
            return _abstain(
                target_id=target_id,
                source_sha256=sha,
                revision_id=revision_id,
                page_id=page_id,
                viewport_id=viewport_id,
                reason_code="foreign_viewport_or_source_dimension_segment",
            )
        seen_ids.add(seg.dimension_id)
        if seg.axis == "x":
            x_segs.append(seg)
        else:
            y_segs.append(seg)

    w_mm, rx, x_ids = _solve_axis_chain(x_segs, axis="x", endpoint_tol_pt=float(endpoint_tol_pt))
    if w_mm is None or rx is None:
        return _abstain(
            target_id=target_id,
            source_sha256=sha,
            revision_id=revision_id,
            page_id=page_id,
            viewport_id=viewport_id,
            reason_code=str(x_ids),
        )
    d_mm, ry, y_ids = _solve_axis_chain(y_segs, axis="y", endpoint_tol_pt=float(endpoint_tol_pt))
    if d_mm is None or ry is None:
        return _abstain(
            target_id=target_id,
            source_sha256=sha,
            revision_id=revision_id,
            page_id=page_id,
            viewport_id=viewport_id,
            reason_code=str(y_ids),
        )

    if abs(rx / ry - 1.0) > 0.01:
        return _abstain(
            target_id=target_id,
            source_sha256=sha,
            revision_id=revision_id,
            page_id=page_id,
            viewport_id=viewport_id,
            reason_code="anisotropic_xy_figured_scale_conflict",
        )

    cal_mm_per_pt = 0.5 * (rx + ry)
    if declared_scale_denominator is not None:
        declared_mm_per_pt = MM_PER_PT_FULL_SCALE * float(declared_scale_denominator)
        if abs(cal_mm_per_pt / declared_mm_per_pt - 1.0) > 0.01:
            return _abstain(
                target_id=target_id,
                source_sha256=sha,
                revision_id=revision_id,
                page_id=page_id,
                viewport_id=viewport_id,
                reason_code="declared_scale_contradicts_figured_dimensions",
            )

    if target_polygon_pdf_pts is not None:
        poly = Polygon(target_polygon_pdf_pts, interior_holes_pdf_pts)
        if not poly.is_valid or not poly.exterior.is_simple or not math.isfinite(poly.area) or poly.area <= 0:
            return _abstain(
                target_id=target_id,
                source_sha256=sha,
                revision_id=revision_id,
                page_id=page_id,
                viewport_id=viewport_id,
                reason_code="invalid_target_polygon_for_scaled_area",
            )
        area_m2 = round(poly.area * (rx * ry) / 1_000_000.0, 6)
        reason = "calibrated_figured_scale_polygon_area_authenticated"
    else:
        area_m2 = round((w_mm * d_mm) / 1_000_000.0, 6)
        reason = "figured_dimension_axes_area_authenticated"

    used_ids = tuple(sorted((*x_ids, *y_ids)))
    rid = stable_contract_id(
        "universal_figured_scale_metric",
        {
            "target_id": target_id,
            "sha": sha,
            "rev": revision_id,
            "page": page_id,
            "vp": viewport_id,
            "used_ids": used_ids,
            "area_m2": area_m2,
        },
        digest_chars=24,
    )
    return AuthenticatedMetricScaleReceipt(
        receipt_id=rid,
        target_id=target_id,
        source_sha256=sha,
        revision_id=revision_id,
        page_id=page_id,
        viewport_id=viewport_id,
        status=EvidenceResolutionStatus.CANDIDATE,
        reason_code=reason,
        mm_per_pt_x=round(rx, 6),
        mm_per_pt_y=round(ry, 6),
        calibrated_mm_per_pt=round(cal_mm_per_pt, 6),
        figured_width_mm=round(w_mm, 3),
        figured_depth_mm=round(d_mm, 3),
        authenticated_area_m2=area_m2,
        used_dimension_ids=used_ids,
        commercial_projection_allowed=False,
        takeoff_eligible=False,
        _seal=_METRIC_SEAL,
    )
