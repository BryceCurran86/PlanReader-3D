"""Generic same-page figured-dimension scale corroboration & open-plan boundary shadow.

Shadow-only, default-off source-evidence module. Corroborates isotropic `mm/pt`
calibration for a floor-plan page from any verified orthogonal figured-dimension
witnesses on that exact same page — allowing rooms without their own centered
internal `W x D` text to inherit the page's independently corroborated isotropic
scale without unverified cross-page scale transfer. Also extracts generic
structural wall boundary candidates surrounding open-plan room regions.

Never mutates live issuers or grants commercial publication authority.
"""
from __future__ import annotations

from dataclasses import dataclass
import hashlib
import json
import math
import re
from typing import Any, Sequence

SHADOW_SCHEMA_VERSION = "1.1.0"
DEFAULT_MAX_REL_SCALE_TOLERANCE = 0.01
MAX_ALLOWED_REL_SCALE_TOLERANCE = 0.01
SOURCE_PRIMITIVE_CAP = 20_000
_SHA256_HEX_RE = re.compile(r"^[0-9a-f]{64}$")


def _is_valid_sha256(value: object) -> bool:
    return type(value) is str and bool(_SHA256_HEX_RE.fullmatch(value))


def _finite_positive_number(value: object) -> float | None:
    if type(value) is bool or value is None:
        return None
    try:
        num = float(value)
    except (TypeError, ValueError, OverflowError):
        return None
    if not math.isfinite(num) or num <= 0.0:
        return None
    return num


@dataclass(frozen=True)
class OrthogonalFiguredSpanWitness:
    """One source-owned figured-dimension span witness bound to a specific page & viewport."""

    witness_id: str
    source_sha256: str
    page_number: int
    viewport_id: str
    axis: str  # "x" (horizontal) or "y" (vertical)
    figured_mm: float
    span_pdf_pts: float
    source_path_ids: tuple[int, ...]
    bbox_pdf_pts: tuple[float, float, float, float]


@dataclass(frozen=True)
class SamePageFiguredScaleReport:
    """Immutable same-page viewport-bound isotropic scale corroboration receipt (shadow-only)."""

    status: str  # "CORROBORATED_SAME_PAGE_FIGURED_SCALE_SHADOW" | "ABSTAINED"
    source_sha256: str
    page_number: int
    viewport_id: str
    mm_per_pt_x: float | None
    mm_per_pt_y: float | None
    isotropy_error: float | None
    max_intra_axis_spread: float | None
    horizontal_witness_ids: tuple[str, ...]
    vertical_witness_ids: tuple[str, ...]
    supporting_source_path_ids: tuple[int, ...]
    target_room_bbox_pdf_pts: tuple[float, float, float, float] | None
    target_page_rect_matches_calibration: bool
    receipt_sha256: str
    reason_codes: tuple[str, ...]
    commercial_projection_allowed: bool = False
    shadow_only: bool = True
    schema_version: str = SHADOW_SCHEMA_VERSION

    def __post_init__(self) -> None:
        if self.commercial_projection_allowed is not False:
            raise ValueError("SamePageFiguredScaleReport cannot authorize commercial projection")
        if self.shadow_only is not True:
            raise ValueError("SamePageFiguredScaleReport must remain shadow_only=True")


@dataclass(frozen=True)
class ShadowRoomMetricEstimate:
    """Shadow-only metric measurement derived from a corroborated same-page scale."""

    status: str  # "SHADOW_METRIC_COMPUTED" | "ABSTAINED"
    source_sha256: str
    page_number: int
    width_m: float | None
    depth_m: float | None
    area_m2: float | None
    scale_receipt_sha256: str
    reason_codes: tuple[str, ...]
    commercial_projection_allowed: bool = False
    shadow_only: bool = True
    schema_version: str = SHADOW_SCHEMA_VERSION

    def __post_init__(self) -> None:
        if self.commercial_projection_allowed is not False:
            raise ValueError("ShadowRoomMetricEstimate cannot authorize commercial projection")
        if self.shadow_only is not True:
            raise ValueError("ShadowRoomMetricEstimate must remain shadow_only=True")


@dataclass(frozen=True)
class OpenPlanWallBoundaryCandidate:
    """Generic structural stroke boundary candidate for open-plan room composition."""

    path_id: int
    orientation: str  # "horizontal" | "vertical"
    stroke_width_pts: float
    length_pts: float
    bbox_pdf_pts: tuple[float, float, float, float]


@dataclass(frozen=True)
class OpenPlanBoundaryExtractionReport:
    """Shadow-only summary of structural wall segments around an open-plan seed."""

    status: str  # "BOUNDARY_CANDIDATES_COLLECTED_SHADOW" | "ABSTAINED"
    source_sha256: str
    page_number: int
    seed_point_pdf_pts: tuple[float, float]
    search_bbox_pdf_pts: tuple[float, float, float, float]
    horizontal_candidates: tuple[OpenPlanWallBoundaryCandidate, ...]
    vertical_candidates: tuple[OpenPlanWallBoundaryCandidate, ...]
    total_drawings_inspected: int
    receipt_sha256: str
    reason_codes: tuple[str, ...]
    commercial_projection_allowed: bool = False
    shadow_only: bool = True
    schema_version: str = SHADOW_SCHEMA_VERSION

    def __post_init__(self) -> None:
        if self.commercial_projection_allowed is not False:
            raise ValueError("OpenPlanBoundaryExtractionReport cannot authorize commercial projection")
        if self.shadow_only is not True:
            raise ValueError("OpenPlanBoundaryExtractionReport must remain shadow_only=True")


def _finite_bbox(bbox: Sequence[object] | None) -> tuple[float, float, float, float] | None:
    if bbox is None or len(bbox) != 4:
        return None
    try:
        vals = tuple(float(v) for v in bbox)
    except (TypeError, ValueError, OverflowError):
        return None
    if not all(math.isfinite(v) for v in vals) or vals[2] <= vals[0] or vals[3] <= vals[1]:
        return None
    return vals  # type: ignore[return-value]


def _inside_rect(
    inner: tuple[float, float, float, float],
    outer: tuple[float, float, float, float],
    tol: float = 0.5,
) -> bool:
    return (
        inner[0] >= outer[0] - tol
        and inner[1] >= outer[1] - tol
        and inner[2] <= outer[2] + tol
        and inner[3] <= outer[3] + tol
    )


def _abstain_scale(
    *,
    source_sha256: str,
    page_number: int,
    viewport_id: str,
    reasons: tuple[str, ...],
    target_room_bbox_pdf_pts: tuple[float, float, float, float] | None = None,
    page_rect_match: bool = False,
) -> SamePageFiguredScaleReport:
    digest = hashlib.sha256(
        json.dumps(
            {
                "sha": source_sha256,
                "page": page_number,
                "viewport_id": viewport_id,
                "reasons": list(reasons),
            },
            sort_keys=True,
        ).encode("utf-8")
    ).hexdigest()
    return SamePageFiguredScaleReport(
        status="ABSTAINED",
        source_sha256=source_sha256,
        page_number=page_number,
        viewport_id=viewport_id,
        mm_per_pt_x=None,
        mm_per_pt_y=None,
        isotropy_error=None,
        max_intra_axis_spread=None,
        horizontal_witness_ids=(),
        vertical_witness_ids=(),
        supporting_source_path_ids=(),
        target_room_bbox_pdf_pts=target_room_bbox_pdf_pts,
        target_page_rect_matches_calibration=page_rect_match,
        receipt_sha256=digest,
        reason_codes=reasons,
    )


def corroborate_same_page_figured_scale_shadow(
    *,
    source_sha256: str,
    page_number: int,
    target_viewport_id: str,
    page_rect_pts: tuple[float, float, float, float],
    witnesses: Sequence[OrthogonalFiguredSpanWitness],
    target_viewport_bbox_pdf_pts: tuple[float, float, float, float] | None = None,
    target_room_bbox_pdf_pts: tuple[float, float, float, float] | None = None,
    reference_mm_per_pt_x: float | None = None,
    reference_mm_per_pt_y: float | None = None,
    reference_page_rect_pts: tuple[float, float, float, float] | None = None,
    max_rel_tolerance: float = DEFAULT_MAX_REL_SCALE_TOLERANCE,
) -> SamePageFiguredScaleReport:
    """Corroborate isotropic same-page viewport-bound mm/pt scale from orthogonal figured spans."""
    clean_sha = source_sha256.strip() if type(source_sha256) is str else ""
    clean_vp = target_viewport_id.strip() if type(target_viewport_id) is str else ""
    safe_page = page_number if type(page_number) is int else 0
    page_box = _finite_bbox(page_rect_pts)
    tol = _finite_positive_number(max_rel_tolerance)

    if not _is_valid_sha256(clean_sha) or type(page_number) is not int or page_number < 1 or page_box is None or tol is None:
        return _abstain_scale(
            source_sha256=clean_sha,
            page_number=safe_page,
            viewport_id=clean_vp,
            reasons=("invalid_scale_input_or_provenance",),
        )
    if tol > MAX_ALLOWED_REL_SCALE_TOLERANCE:
        return _abstain_scale(
            source_sha256=clean_sha,
            page_number=page_number,
            viewport_id=clean_vp,
            reasons=("scale_tolerance_exceeds_ceiling",),
        )
    if not clean_vp:
        return _abstain_scale(
            source_sha256=clean_sha,
            page_number=page_number,
            viewport_id="",
            reasons=("missing_target_viewport_provenance",),
        )

    page_rect_match = True
    if reference_page_rect_pts is not None:
        ref_box = _finite_bbox(reference_page_rect_pts)
        if ref_box is None or any(abs(a - b) > 0.5 for a, b in zip(page_box, ref_box)):
            return _abstain_scale(
                source_sha256=clean_sha,
                page_number=page_number,
                viewport_id=clean_vp,
                reasons=("page_rect_mismatch_against_reference",),
                page_rect_match=False,
            )

    clean_vp_box: tuple[float, float, float, float] | None = None
    if target_viewport_bbox_pdf_pts is not None:
        clean_vp_box = _finite_bbox(target_viewport_bbox_pdf_pts)
        if clean_vp_box is None or not _inside_rect(clean_vp_box, page_box):
            return _abstain_scale(
                source_sha256=clean_sha,
                page_number=page_number,
                viewport_id=clean_vp,
                reasons=("target_viewport_bbox_outside_page_rect",),
                page_rect_match=page_rect_match,
            )

    clean_room_box: tuple[float, float, float, float] | None = None
    if target_room_bbox_pdf_pts is not None:
        clean_room_box = _finite_bbox(target_room_bbox_pdf_pts)
        if clean_room_box is None or not _inside_rect(clean_room_box, page_box):
            return _abstain_scale(
                source_sha256=clean_sha,
                page_number=page_number,
                viewport_id=clean_vp,
                reasons=("target_room_bbox_outside_page_rect",),
                target_room_bbox_pdf_pts=clean_room_box,
                page_rect_match=page_rect_match,
            )
        if clean_vp_box is not None and not _inside_rect(clean_room_box, clean_vp_box):
            return _abstain_scale(
                source_sha256=clean_sha,
                page_number=page_number,
                viewport_id=clean_vp,
                reasons=("target_room_bbox_outside_target_viewport_bbox",),
                target_room_bbox_pdf_pts=clean_room_box,
                page_rect_match=page_rect_match,
            )

    hx: list[tuple[float, OrthogonalFiguredSpanWitness]] = []
    vy: list[tuple[float, OrthogonalFiguredSpanWitness]] = []
    seen_witness_ids: set[str] = set()
    for w in witnesses:
        if not isinstance(w, OrthogonalFiguredSpanWitness):
            return _abstain_scale(
                source_sha256=clean_sha,
                page_number=page_number,
                viewport_id=clean_vp,
                reasons=("invalid_witness_type",),
                target_room_bbox_pdf_pts=clean_room_box,
                page_rect_match=page_rect_match,
            )
        clean_wid = w.witness_id.strip() if type(w.witness_id) is str else ""
        if not clean_wid:
            return _abstain_scale(
                source_sha256=clean_sha,
                page_number=page_number,
                viewport_id=clean_vp,
                reasons=("invalid_witness_identity",),
                target_room_bbox_pdf_pts=clean_room_box,
                page_rect_match=page_rect_match,
            )
        if clean_wid in seen_witness_ids:
            return _abstain_scale(
                source_sha256=clean_sha,
                page_number=page_number,
                viewport_id=clean_vp,
                reasons=("duplicate_witness_id_conflict",),
                target_room_bbox_pdf_pts=clean_room_box,
                page_rect_match=page_rect_match,
            )
        seen_witness_ids.add(clean_wid)

        if not _is_valid_sha256(w.source_sha256):
            return _abstain_scale(
                source_sha256=clean_sha,
                page_number=page_number,
                viewport_id=clean_vp,
                reasons=("invalid_witness_sha256",),
                target_room_bbox_pdf_pts=clean_room_box,
                page_rect_match=page_rect_match,
            )
        if w.source_sha256 != clean_sha:
            return _abstain_scale(
                source_sha256=clean_sha,
                page_number=page_number,
                viewport_id=clean_vp,
                reasons=("cross_revision_witness_sha_mismatch",),
                target_room_bbox_pdf_pts=clean_room_box,
                page_rect_match=page_rect_match,
            )
        if type(w.page_number) is not int or w.page_number < 1:
            return _abstain_scale(
                source_sha256=clean_sha,
                page_number=page_number,
                viewport_id=clean_vp,
                reasons=("invalid_witness_page_number",),
                target_room_bbox_pdf_pts=clean_room_box,
                page_rect_match=page_rect_match,
            )
        if w.page_number != page_number:
            # Never silently transfer witnesses from another page.
            continue

        w_vp = w.viewport_id.strip() if type(w.viewport_id) is str else ""
        if not w_vp:
            return _abstain_scale(
                source_sha256=clean_sha,
                page_number=page_number,
                viewport_id=clean_vp,
                reasons=("missing_witness_viewport_provenance",),
                target_room_bbox_pdf_pts=clean_room_box,
                page_rect_match=page_rect_match,
            )
        if w_vp != clean_vp:
            return _abstain_scale(
                source_sha256=clean_sha,
                page_number=page_number,
                viewport_id=clean_vp,
                reasons=("mixed_viewport_witness_scope_conflict",),
                target_room_bbox_pdf_pts=clean_room_box,
                page_rect_match=page_rect_match,
            )

        wbox = _finite_bbox(w.bbox_pdf_pts)
        fig_mm = _finite_positive_number(w.figured_mm)
        span_pts = _finite_positive_number(w.span_pdf_pts)
        if (
            wbox is None
            or not _inside_rect(wbox, page_box)
            or fig_mm is None
            or span_pts is None
            or not isinstance(w.source_path_ids, tuple)
            or not w.source_path_ids
            or any(type(pid) is not int or pid < 0 for pid in w.source_path_ids)
        ):
            continue
        if clean_vp_box is not None and not _inside_rect(wbox, clean_vp_box):
            return _abstain_scale(
                source_sha256=clean_sha,
                page_number=page_number,
                viewport_id=clean_vp,
                reasons=("witness_outside_target_viewport_bbox",),
                target_room_bbox_pdf_pts=clean_room_box,
                page_rect_match=page_rect_match,
            )
        ratio = fig_mm / span_pts
        if not math.isfinite(ratio) or ratio <= 0.0:
            continue
        axis = w.axis.strip().lower() if type(w.axis) is str else ""
        if axis == "x":
            hx.append((ratio, w))
        elif axis == "y":
            vy.append((ratio, w))

    if not hx or not vy:
        return _abstain_scale(
            source_sha256=clean_sha,
            page_number=page_number,
            viewport_id=clean_vp,
            reasons=("missing_same_page_orthogonal_figured_witnesses",),
            target_room_bbox_pdf_pts=clean_room_box,
            page_rect_match=page_rect_match,
        )

    # Orthogonal readings must not reuse the same source primitive as
    # independent proof of both axes.
    horizontal_paths = {pid for _, w in hx for pid in w.source_path_ids}
    vertical_paths = {pid for _, w in vy for pid in w.source_path_ids}
    if horizontal_paths & vertical_paths:
        return _abstain_scale(
            source_sha256=clean_sha, page_number=page_number,
            viewport_id=clean_vp, reasons=("orthogonal_witness_source_overlap",),
            target_room_bbox_pdf_pts=clean_room_box,
            page_rect_match=page_rect_match,
        )

    def _axis_summary(items: list[tuple[float, OrthogonalFiguredSpanWitness]]) -> tuple[float, float]:
        vals = sorted(r for r, _ in items)
        median = vals[len(vals) // 2] if len(vals) % 2 == 1 else 0.5 * (vals[len(vals) // 2 - 1] + vals[len(vals) // 2])
        spread = max(abs(r / median - 1.0) for r in vals)
        return median, spread

    mx, spread_x = _axis_summary(hx)
    my, spread_y = _axis_summary(vy)
    max_spread = max(spread_x, spread_y)
    if max_spread > tol:
        return _abstain_scale(
            source_sha256=clean_sha,
            page_number=page_number,
            viewport_id=clean_vp,
            reasons=("same_page_scale_axis_conflict",),
            target_room_bbox_pdf_pts=clean_room_box,
            page_rect_match=page_rect_match,
        )

    isotropy_err = abs(mx / my - 1.0)
    if isotropy_err > tol:
        return _abstain_scale(
            source_sha256=clean_sha,
            page_number=page_number,
            viewport_id=clean_vp,
            reasons=("same_page_scale_anisotropy_conflict",),
            target_room_bbox_pdf_pts=clean_room_box,
            page_rect_match=page_rect_match,
        )

    if reference_mm_per_pt_x is not None or reference_mm_per_pt_y is not None:
        ref_x = _finite_positive_number(reference_mm_per_pt_x)
        ref_y = _finite_positive_number(reference_mm_per_pt_y)
        if (
            ref_x is None
            or ref_y is None
            or abs(mx / ref_x - 1.0) > tol
            or abs(my / ref_y - 1.0) > tol
        ):
            return _abstain_scale(
                source_sha256=clean_sha,
                page_number=page_number,
                viewport_id=clean_vp,
                reasons=("reference_calibration_mismatch",),
                target_room_bbox_pdf_pts=clean_room_box,
                page_rect_match=page_rect_match,
            )

    h_ids = tuple(sorted(w.witness_id.strip() for _, w in hx))
    v_ids = tuple(sorted(w.witness_id.strip() for _, w in vy))
    all_pids = tuple(sorted({pid for _, w in (*hx, *vy) for pid in w.source_path_ids}))

    payload = {
        "source_sha256": clean_sha,
        "page_number": page_number,
        "viewport_id": clean_vp,
        "mm_per_pt_x": round(mx, 6),
        "mm_per_pt_y": round(my, 6),
        "h_ids": list(h_ids),
        "v_ids": list(v_ids),
        "pids": list(all_pids),
    }
    receipt_sha = hashlib.sha256(json.dumps(payload, sort_keys=True).encode("utf-8")).hexdigest()

    return SamePageFiguredScaleReport(
        status="CORROBORATED_SAME_PAGE_FIGURED_SCALE_SHADOW",
        source_sha256=clean_sha,
        page_number=page_number,
        viewport_id=clean_vp,
        mm_per_pt_x=round(mx, 6),
        mm_per_pt_y=round(my, 6),
        isotropy_error=round(isotropy_err, 6),
        max_intra_axis_spread=round(max_spread, 6),
        horizontal_witness_ids=h_ids,
        vertical_witness_ids=v_ids,
        supporting_source_path_ids=all_pids,
        target_room_bbox_pdf_pts=clean_room_box,
        target_page_rect_matches_calibration=page_rect_match,
        receipt_sha256=receipt_sha,
        reason_codes=("same_page_orthogonal_figured_scale_corroborated_shadow",),
    )


def measure_room_face_from_same_page_scale_shadow(
    *,
    scale_report: SamePageFiguredScaleReport,
    finished_width_pts: float,
    finished_depth_pts: float,
    max_plausible_room_area_m2: float = 250.0,
) -> ShadowRoomMetricEstimate:
    """Compute a shadow-only metric room-face estimate from a corroborated same-page scale."""
    if (
        scale_report.status != "CORROBORATED_SAME_PAGE_FIGURED_SCALE_SHADOW"
        or scale_report.mm_per_pt_x is None
        or scale_report.mm_per_pt_y is None
        or not math.isfinite(float(finished_width_pts))
        or not math.isfinite(float(finished_depth_pts))
        or float(finished_width_pts) <= 0.0
        or float(finished_depth_pts) <= 0.0
    ):
        return ShadowRoomMetricEstimate(
            status="ABSTAINED",
            source_sha256=scale_report.source_sha256,
            page_number=scale_report.page_number,
            width_m=None,
            depth_m=None,
            area_m2=None,
            scale_receipt_sha256=scale_report.receipt_sha256,
            reason_codes=("same_page_scale_or_dimensions_unavailable",),
        )

    width_m = round(float(finished_width_pts) * scale_report.mm_per_pt_x / 1000.0, 6)
    depth_m = round(float(finished_depth_pts) * scale_report.mm_per_pt_y / 1000.0, 6)
    area_m2 = round(width_m * depth_m, 6)
    if (
        not all(math.isfinite(v) and v > 0.0 for v in (width_m, depth_m, area_m2))
        or area_m2 > float(max_plausible_room_area_m2)
    ):
        return ShadowRoomMetricEstimate(
            status="ABSTAINED",
            source_sha256=scale_report.source_sha256,
            page_number=scale_report.page_number,
            width_m=None,
            depth_m=None,
            area_m2=None,
            scale_receipt_sha256=scale_report.receipt_sha256,
            reason_codes=("shadow_room_metric_out_of_bounds",),
        )

    return ShadowRoomMetricEstimate(
        status="SHADOW_METRIC_COMPUTED",
        source_sha256=scale_report.source_sha256,
        page_number=scale_report.page_number,
        width_m=width_m,
        depth_m=depth_m,
        area_m2=area_m2,
        scale_receipt_sha256=scale_report.receipt_sha256,
        reason_codes=("shadow_metric_computed_from_corroborated_same_page_scale",),
    )


def recover_native_crossed_scale_witnesses(drawings, words, *, source_sha256,
        page_number, viewport_id, viewport_bbox):
    """Recover unique native text dimensions with crossed native shaft ends.

    Retain drawing path provenance and reject conflicting spans rather than
    selecting by expected scale. All inputs must belong to the supplied view.
    """
    from pb_source_cross_view_floor_correspondence_shadow import (
        _extract_segments_from_drawings, _crossed_dimension_spans, build_lines, LineIndex)
    from collections import Counter
    scoped=[]; path_segments={}
    for i,d in enumerate(drawings):
        r=d.get("rect")
        if r is None or not _inside_rect(tuple(r),viewport_bbox):
            continue
        parts=_extract_segments_from_drawings((d,))
        scoped.extend(parts)
        for seg in parts:
            path_segments.setdefault(tuple(seg[k] for k in ("x1","y1","x2","y2")),set()).add(i)
    native=[w for w in words if len(w)>=5 and _inside_rect(tuple(w[:4]),viewport_bbox)]
    counts=Counter(str(w[4]) for w in native)
    index=LineIndex(build_lines(scoped,min_len=1))
    out=[]
    for w in native:
        token=str(w[4])
        if not re.fullmatch(r"[1-9][0-9]{2,4}",token) or counts[token]!=1:
            continue
        mm=int(token)
        for horizontal in (True,False):
            spans=set(_crossed_dimension_spans(scoped,index,native,mm,horizontal))
            if len(spans)!=1:continue
            a,b=next(iter(spans)); along,normal=(0,1) if horizontal else (1,0)
            thickness=w[normal+2]-w[normal]
            ids=set(); stations=[]
            for coords, owners in path_segments.items():
                x,y,X,Y=coords; u,v,U,V=(x,y,X,Y) if horizontal else (y,x,Y,X)
                if abs(v-V)<.02 and min(u,U)<=a+.02 and max(u,U)>=b-.02 and w[normal]-thickness<=v<=w[normal+2]+thickness:
                    stations.append(v);ids.update(owners)
            if not stations:continue
            for coords,owners in path_segments.items():
                x,y,X,Y=coords;u,v,U,V=(x,y,X,Y) if horizontal else (y,x,Y,X)
                if any(abs(u-end)<.03 and abs(U-end)<.03 and min(v,V)<=st and max(v,V)>=st for st in stations for end in (a,b)):
                    ids.update(owners)
            if len(ids)<3:continue
            box=(a,min(w[1],*stations),b,max(w[3],*stations)) if horizontal else (min(w[0],*stations),a,max(w[2],*stations),b)
            if not _inside_rect(box,viewport_bbox):continue
            axis="x" if horizontal else "y"
            out.append(OrthogonalFiguredSpanWitness(f"native-cross:{axis}:{token}:{a}:{b}",source_sha256,page_number,viewport_id,axis,mm,b-a,tuple(sorted(ids)),box))
    return tuple(out)


def recover_ticked_dimension_ink(drawings):
    """Identify connected dimension chains from opposing ticks and cross strokes.

    Require native diagonal half-ticks and a perpendicular extension at each
    station. Only single straight strokes on the witnessed chain are owned.
    """
    from collections import defaultdict
    from math import hypot
    ends=defaultdict(list); rails={"x":[],"y":[]}
    def key(p):return tuple(round(float(v),2) for v in p)
    for i,d in enumerate(drawings):
        items=d.get("items",())
        if d.get("type")!="s" or d.get("color")!=(0.,0.,0.) or len(items)!=1 or items[0][0]!="l":continue
        a,b=map(key,items[0][1:3]);dx=b[0]-a[0];dy=b[1]-a[1]
        for u,v in ((a,b),(b,a)):ends[u].append((i,v))
        if abs(dy)<.02 and abs(dx)>.1:rails["x"].append((i,a,b))
        if abs(dx)<.02 and abs(dy)>.1:rails["y"].append((i,a,b))
    owned=set()
    for axis,rows in rails.items():
        along=0 if axis=="x" else 1;normal=1-along
        stations=defaultdict(dict)
        for p,neighbors in ends.items():
            diagonal={};cross={}
            for i,q in neighbors:
                dx=q[along]-p[along];dy=q[normal]-p[normal]
                if 1<=abs(dx)<=8 and 1<=abs(dy)<=8 and abs(abs(dx)-abs(dy))<=.6:diagonal[(dx>0,dy>0)]=i
                if abs(dx)<.02 and 2<=abs(dy)<=30:cross[dy>0]=i
            if len(cross)==2 and any((not a,not b) in diagonal for a,b in diagonal):stations[p[normal]][p[along]]=set(cross.values())|set(diagonal.values())
        grouped=defaultdict(list)
        for i,a,b in rows:grouped[a[normal]].append((min(a[along],b[along]),max(a[along],b[along]),i))
        for station,ticks in stations.items():
            if len(ticks)<2:continue
            chain=grouped.get(station,());points=sorted(ticks)
            for lo,hi in zip(points,points[1:]):
                pieces=sorted((a,b,i) for a,b,i in chain if a>=lo-.03 and b<=hi+.03 and b>lo and a<hi)
                reach=lo;ids=set()
                for a,b,i in pieces:
                    if a>reach+.03:break
                    reach=max(reach,b);ids.add(i)
                if reach>=hi-.03:owned.update(ids|ticks[lo]|ticks[hi])
            # An overrun can be split at an arbitrary CAD path boundary,
            # including a long shaft whose tick falls inside the path.
            # Require two witnessed stations on the continuous rail, and
            # bound the unsupported extension beyond the outermost ticks.
            runs=[]
            for a,b,i in sorted(chain):
                if runs and a<=runs[-1][1]+.03:
                    lo,hi,ids=runs[-1];runs[-1]=(lo,max(hi,b),ids|{i})
                else:runs.append((a,b,{i}))
            for lo,hi,ids in runs:
                marks=[t for t in points if lo-.03<=t<=hi+.03]
                if len(marks)>=2 and marks[0]-lo<=12 and hi-marks[-1]<=12:
                    owned.update(ids)
                    for t in marks:owned.update(ticks[t])
            for a,b,i in chain:
                if b-a<=12 and ((a in ticks and ticks[a]<=owned) or (b in ticks and ticks[b]<=owned)):owned.add(i)
    return frozenset(owned)


def recover_native_ticked_scale_witnesses(drawings, words, *, source_sha256,
        page_number, viewport_id, viewport_bbox):
    """Bind dimension text to consecutive opposing-tick stations, not wall ink.

    Preserve exact native shaft, extension and diagonal path IDs. A figure must
    be aligned with its shaft and own exactly one adjacent tick interval; no
    expected scale or majority ratio is used to select a witness.
    """
    from collections import defaultdict
    ends=defaultdict(list);rails={"x":defaultdict(list),"y":defaultdict(list)}
    def key(p):return tuple(round(float(v),2) for v in p)
    for i,d in enumerate(drawings):
        items=d.get("items",())
        if d.get("type")!="s" or d.get("color")!=(0.,0.,0.) or len(items)!=1 or items[0][0]!="l":continue
        if not _inside_rect(tuple(d["rect"]),viewport_bbox):continue
        a,b=map(key,items[0][1:3]);dx=b[0]-a[0];dy=b[1]-a[1]
        for u,v in ((a,b),(b,a)):ends[u].append((i,v))
        if abs(dy)<.02 and abs(dx)>.1:rails["x"][a[1]].append((min(a[0],b[0]),max(a[0],b[0]),i))
        if abs(dx)<.02 and abs(dy)>.1:rails["y"][a[0]].append((min(a[1],b[1]),max(a[1],b[1]),i))
    intervals=[]
    for axis,by_station in rails.items():
        along=0 if axis=="x" else 1;normal=1-along
        stations=defaultdict(dict)
        for p,neighbors in ends.items():
            diagonal={};cross={}
            for i,q in neighbors:
                dx=q[along]-p[along];dy=q[normal]-p[normal]
                if 1<=abs(dx)<=8 and 1<=abs(dy)<=8 and abs(abs(dx)-abs(dy))<=.6:diagonal[(dx>0,dy>0)]=i
                if abs(dx)<.02 and 2<=abs(dy)<=30:cross[dy>0]=i
            if len(cross)==2 and any((not a,not b) in diagonal for a,b in diagonal):
                stations[p[normal]][p[along]]=set(cross.values())|set(diagonal.values())
        for st,ticks in stations.items():
            for lo,hi in zip(sorted(ticks),sorted(ticks)[1:]):
                if hi-lo<1:continue
                pieces=sorted((a,b,i) for a,b,i in by_station.get(st,()) if a<hi and b>lo and a>=lo-12 and b<=hi+12)
                reach=lo;ids=set()
                for a,b,i in pieces:
                    if a>reach+.03:break
                    if b>reach:reach=b;ids.add(i)
                if reach>=hi-.03:intervals.append((axis,st,lo,hi,ids|ticks[lo]|ticks[hi]))
    out=[]
    for w in words:
        if len(w)<5 or not re.fullmatch(r"[1-9][0-9]{2,4}",str(w[4])) or not _inside_rect(tuple(w[:4]),viewport_bbox):continue
        width=w[2]-w[0];height=w[3]-w[1]
        if abs(width-height)<.1:continue
        axis="x" if width>height else "y";along=0 if axis=="x" else 1;normal=1-along
        thickness=w[normal+2]-w[normal];mid=(w[along]+w[along+2])/2
        matches=[(st,lo,hi,ids) for ax,st,lo,hi,ids in intervals if ax==axis
                 and lo<=w[along] and w[along+2]<=hi and abs(mid-(lo+hi)/2)<=thickness*.5
                 and w[normal]-thickness*.5<=st<=w[normal+2]+thickness*.5]
        if len(matches)!=1:continue
        st,lo,hi,ids=matches[0];bbox=(lo,min(st,w[1]),hi,max(st,w[3])) if axis=="x" else (min(st,w[0]),lo,max(st,w[2]),hi)
        if not _inside_rect(bbox,viewport_bbox):continue
        out.append(OrthogonalFiguredSpanWitness(f"native-tick:{axis}:{st}:{lo}:{hi}:{w[4]}",source_sha256,page_number,viewport_id,axis,int(w[4]),hi-lo,tuple(sorted(ids)),bbox))
    # Competing text labels for the same interval cannot both authenticate it.
    from collections import Counter
    counts=Counter((w.axis,w.source_path_ids) for w in out)
    return tuple(w for w in out if counts[(w.axis,w.source_path_ids)]==1)


def resolve_registered_metric_review(candidate, drawings, words, *, source_sha256,
        page_number, page_rect, viewport_id, viewport_bbox):
    """Automatically bind a registered polygon to its own scoped scale receipt."""
    from shapely.geometry import Polygon
    from dataclasses import asdict
    ring=candidate.get("finished_face_candidate_pdf_pts")
    if not ring:return {"status":"ABSTAIN","reason":"missing_finished_polygon"}
    shape=Polygon(ring)
    if not shape.is_valid or shape.is_empty:return {"status":"ABSTAIN","reason":"invalid_finished_polygon"}
    witnesses=recover_native_ticked_scale_witnesses(drawings,words,source_sha256=source_sha256,page_number=page_number,viewport_id=viewport_id,viewport_bbox=viewport_bbox)
    scale=corroborate_same_page_figured_scale_shadow(source_sha256=source_sha256,page_number=page_number,target_viewport_id=viewport_id,page_rect_pts=page_rect,target_viewport_bbox_pdf_pts=viewport_bbox,target_room_bbox_pdf_pts=shape.bounds,witnesses=witnesses)
    metric=measure_polygon_from_same_page_scale_shadow(scale_report=scale,polygon_pdf_pts=ring,source_sha256=source_sha256,page_number=page_number,viewport_id=viewport_id)
    net=None
    exclusions=candidate.get("net_exclusion_review",{})
    if metric is not None and exclusions.get("status")=="NET_EXCLUSION_REVIEW_CORROBORATED" and exclusions.get("structural_holes_pdf_pts")==():
        # Only source-corroborated no-deduction reviews are supported here.
        # Structural holes require a separate independently verified receipt.
        from pb_source_room_trace_acceptance_runtime import reconcile_registered_net_exclusions
        verified=reconcile_registered_net_exclusions(candidate)
        if verified.get("status")=="NET_EXCLUSION_REVIEW_CORROBORATED":
            net=measure_polygon_from_same_page_scale_shadow(scale_report=scale,polygon_pdf_pts=ring,interior_holes_pdf_pts=(),source_sha256=source_sha256,page_number=page_number,viewport_id=viewport_id)
    return {"status":"METRIC_REVIEW_COMPUTED" if metric else "ABSTAIN","scale":asdict(scale),"gross_metric":metric,"net_metric":net,"commercial_publishable":False}


def measure_polygon_from_same_page_scale_shadow(*, scale_report, polygon_pdf_pts,
        interior_holes_pdf_pts=(), source_sha256, page_number, viewport_id):
    """Measure a nonrectangular source polygon on its own corroborated metric plane.

    No bounding-box area substitution, cross-page scale inheritance or commercial
    authority. The scale receipt must explicitly cover this polygon's bounds.
    """
    from shapely.geometry import Polygon
    if not isinstance(scale_report, SamePageFiguredScaleReport):
        return None
    if (scale_report.status != "CORROBORATED_SAME_PAGE_FIGURED_SCALE_SHADOW"
            or (scale_report.source_sha256, scale_report.page_number, scale_report.viewport_id)
            != (source_sha256, page_number, viewport_id)
            or not scale_report.target_page_rect_matches_calibration
            or not scale_report.horizontal_witness_ids or not scale_report.vertical_witness_ids
            or not scale_report.supporting_source_path_ids):
        return None
    sx = _finite_positive_number(scale_report.mm_per_pt_x)
    sy = _finite_positive_number(scale_report.mm_per_pt_y)
    if sx is None or sy is None or abs(sx-sy)/max(sx,sy)>MAX_ALLOWED_REL_SCALE_TOLERANCE:
        return None
    try:
        shape = Polygon(polygon_pdf_pts, holes=interior_holes_pdf_pts)
        if not shape.is_valid or shape.is_empty or not math.isfinite(shape.area) or shape.area<=0:
            return None
        bounds=scale_report.target_room_bbox_pdf_pts
        if bounds is None or any(abs(a-b)>.001 for a,b in zip(shape.bounds,bounds)):
            return None
        area=shape.area*sx*sy/1e6
        if not math.isfinite(area) or area<=0:
            return None
        payload={"source_sha256":source_sha256,"page_number":page_number,"viewport_id":viewport_id,
                 "polygon_pdf_pts":tuple(tuple(v) for v in shape.exterior.coords),
                 "interior_holes_pdf_pts":tuple(tuple(tuple(v) for v in h.coords) for h in shape.interiors),
                 "scale_receipt_sha256":scale_report.receipt_sha256,"area_m2":area}
        return {**payload,"metric_receipt_sha256":hashlib.sha256(json.dumps(payload,sort_keys=True).encode()).hexdigest(),
                "status":"SHADOW_POLYGON_METRIC_COMPUTED","commercial_projection_allowed":False}
    except (ValueError,TypeError,OverflowError,AttributeError):
        return None


def _is_dark_stroke(color: Any) -> bool:
    if not color or not isinstance(color, (tuple, list)):
        return False
    try:
        vals = [float(c) for c in color]
    except (TypeError, ValueError):
        return False
    return bool(vals) and all(0.0 <= c <= 0.35 for c in vals)


def extract_open_plan_multi_wall_boundary_candidates_shadow(
    *,
    drawings: Sequence[dict[str, Any]],
    source_sha256: str,
    page_number: int,
    seed_point_pdf_pts: tuple[float, float],
    search_radius_pts: float = 160.0,
    min_wall_stroke_width_pts: float = 0.65,
    max_wall_stroke_width_pts: float = 2.60,
    min_segment_length_pts: float = 18.0,
) -> OpenPlanBoundaryExtractionReport:
    """Extract generic orthogonal structural wall candidates around an open-plan seed."""
    clean_sha = source_sha256.strip() if type(source_sha256) is str else ""
    sx, sy = float(seed_point_pdf_pts[0]), float(seed_point_pdf_pts[1])
    rad = float(search_radius_pts)
    search_box = (sx - rad, sy - rad, sx + rad, sy + rad)

    def _abstain(reasons: tuple[str, ...]) -> OpenPlanBoundaryExtractionReport:
        digest = hashlib.sha256(
            json.dumps({"sha": clean_sha, "page": page_number, "reasons": list(reasons)}, sort_keys=True).encode("utf-8")
        ).hexdigest()
        return OpenPlanBoundaryExtractionReport(
            status="ABSTAINED",
            source_sha256=clean_sha,
            page_number=page_number if type(page_number) is int else 0,
            seed_point_pdf_pts=(sx, sy),
            search_bbox_pdf_pts=search_box,
            horizontal_candidates=(),
            vertical_candidates=(),
            total_drawings_inspected=len(drawings),
            receipt_sha256=digest,
            reason_codes=reasons,
        )

    if (
        not _is_valid_sha256(clean_sha)
        or type(page_number) is not int
        or page_number < 1
        or not (math.isfinite(sx) and math.isfinite(sy) and math.isfinite(rad) and rad > 0.0)
    ):
        return _abstain(("invalid_open_plan_seed_or_provenance",))
    if len(drawings) > SOURCE_PRIMITIVE_CAP:
        return _abstain(("source_primitive_cap_exceeded",))

    horiz: list[OpenPlanWallBoundaryCandidate] = []
    vert: list[OpenPlanWallBoundaryCandidate] = []
    for pid, rec in enumerate(drawings):
        width = rec.get("width")
        if width is None:
            continue
        try:
            sw = float(width)
        except (TypeError, ValueError):
            continue
        if not (min_wall_stroke_width_pts <= sw <= max_wall_stroke_width_pts):
            continue
        if not _is_dark_stroke(rec.get("color")):
            continue
        rect = rec.get("rect")
        if rect is None:
            continue
        try:
            bx = (float(rect.x0), float(rect.y0), float(rect.x1), float(rect.y1))
        except AttributeError:
            parsed = _finite_bbox(rect)
            if parsed is None:
                continue
            bx = parsed
        if not all(math.isfinite(v) for v in bx):
            continue
        # Must intersect search window
        if bx[2] < search_box[0] or bx[0] > search_box[2] or bx[3] < search_box[1] or bx[1] > search_box[3]:
            continue
        w_pts = bx[2] - bx[0]
        h_pts = bx[3] - bx[1]
        if w_pts >= min_segment_length_pts and h_pts <= 3.5:
            horiz.append(
                OpenPlanWallBoundaryCandidate(
                    path_id=pid,
                    orientation="horizontal",
                    stroke_width_pts=round(sw, 3),
                    length_pts=round(w_pts, 3),
                    bbox_pdf_pts=tuple(round(v, 3) for v in bx),  # type: ignore[arg-type]
                )
            )
        elif h_pts >= min_segment_length_pts and w_pts <= 3.5:
            vert.append(
                OpenPlanWallBoundaryCandidate(
                    path_id=pid,
                    orientation="vertical",
                    stroke_width_pts=round(sw, 3),
                    length_pts=round(h_pts, 3),
                    bbox_pdf_pts=tuple(round(v, 3) for v in bx),  # type: ignore[arg-type]
                )
            )

    if not horiz or not vert:
        return _abstain(("insufficient_orthogonal_open_plan_wall_candidates",))

    payload = {
        "sha": clean_sha,
        "page": page_number,
        "h_pids": [c.path_id for c in horiz],
        "v_pids": [c.path_id for c in vert],
    }
    digest = hashlib.sha256(json.dumps(payload, sort_keys=True).encode("utf-8")).hexdigest()
    return OpenPlanBoundaryExtractionReport(
        status="BOUNDARY_CANDIDATES_COLLECTED_SHADOW",
        source_sha256=clean_sha,
        page_number=page_number,
        seed_point_pdf_pts=(sx, sy),
        search_bbox_pdf_pts=search_box,
        horizontal_candidates=tuple(horiz),
        vertical_candidates=tuple(vert),
        total_drawings_inspected=len(drawings),
        receipt_sha256=digest,
        reason_codes=("open_plan_structural_wall_candidates_collected_shadow",),
    )
