"""Generic five-gate completeness verifier for registered directed finish reviews (H06/H07).

Audits a source-neutral registered floor/ceiling finish review payload across
all five independent corroboration gates:
1. Target structural clearance (`CLEARANCE_REVIEW_NO_REMAINING_STRIPS`, zero unresolved)
2. Finished-face boundary coverage (`FINISHED_FACE_COVERAGE_CORROBORATED`, zero unresolved edges)
3. Net interior exclusion reconciliation (`NET_EXCLUSION_REVIEW_CORROBORATED`, zero unresolved holes)
4. Same-page registered metric & viewport containment (`METRIC_REVIEW_COMPUTED` + corroborated scale)
5. Independent material ownership (`REGISTERED_FINISH_MATERIAL_CORROBORATED` matching metric viewport)

This module is strictly read-only evidence verification (`commercial_publishable=False`,
`measurement_authorized=False`, `shadow_only=True`). It never promotes a shadow
review into a FIRM commercial quantity or uses job-specific selectors.
"""
from __future__ import annotations

from dataclasses import dataclass
import math
from typing import Any, Mapping

from shapely.geometry import Polygon, box

from pb_migration_contracts import EvidenceResolutionStatus, stable_contract_id

SCHEMA_VERSION = "1.0.0"
_COMPLETENESS_SEAL = object()


def _valid_str(value: object) -> bool:
    return type(value) is str and bool(value) and value == value.strip()


def _valid_sha256(value: object) -> bool:
    return (
        type(value) is str
        and len(value) == 64
        and all(c in "0123456789abcdefABCDEF" for c in value)
    )


def _positive_finite(value: object) -> float | None:
    if type(value) not in (int, float):
        return None
    v = float(value)
    return v if math.isfinite(v) and v > 0.0 else None


@dataclass(frozen=True)
class RegisteredFinishReviewCompletenessReceipt:
    receipt_id: str
    family: str
    page_id: str
    finish_code: str
    source_sha256: str
    status: EvidenceResolutionStatus
    all_five_gates_corroborated: bool
    gate_results: Mapping[str, bool]
    failed_gates: tuple[str, ...]
    first_failing_gate: str | None
    corroborated_net_area_m2: float | None
    corroborated_gross_area_m2: float | None
    semantic_finish: str | None
    definition_id: str | None
    occurrence_ids: tuple[str, ...]
    metric_viewport_id: str | None
    structural_hole_count: int
    schema_version: str = SCHEMA_VERSION
    shadow_only: bool = True
    measurement_authorized: bool = False
    commercial_publishable: bool = False
    _seal: object = None

    def __post_init__(self) -> None:
        if self._seal is not _COMPLETENESS_SEAL:
            raise TypeError("RegisteredFinishReviewCompletenessReceipt is producer-owned")

    def to_dict(self) -> dict[str, Any]:
        return {
            "receipt_id": self.receipt_id,
            "family": self.family,
            "page_id": self.page_id,
            "finish_code": self.finish_code,
            "source_sha256": self.source_sha256,
            "status": self.status.value,
            "all_five_gates_corroborated": self.all_five_gates_corroborated,
            "gate_results": dict(self.gate_results),
            "failed_gates": list(self.failed_gates),
            "first_failing_gate": self.first_failing_gate,
            "corroborated_net_area_m2": self.corroborated_net_area_m2,
            "corroborated_gross_area_m2": self.corroborated_gross_area_m2,
            "semantic_finish": self.semantic_finish,
            "definition_id": self.definition_id,
            "occurrence_ids": list(self.occurrence_ids),
            "metric_viewport_id": self.metric_viewport_id,
            "structural_hole_count": self.structural_hole_count,
            "schema_version": self.schema_version,
            "shadow_only": self.shadow_only,
            "measurement_authorized": self.measurement_authorized,
            "commercial_publishable": self.commercial_publishable,
        }


def verify_registered_finish_review_completeness(
    review: Mapping[str, Any],
    *,
    expected_source_sha256: str,
    expected_page_id: str,
    expected_family: str,
    expected_finish_code: str,
) -> RegisteredFinishReviewCompletenessReceipt:
    """Audit all five independent corroboration gates on a registered finish review."""
    if not isinstance(review, Mapping):
        raise TypeError("review must be a mapping")
    if not _valid_sha256(expected_source_sha256):
        raise ValueError("expected_source_sha256 must be a 64-hex digest")
    if expected_family not in ("floor", "ceiling"):
        raise ValueError("expected_family must be 'floor' or 'ceiling'")
    if not _valid_str(expected_page_id) or not _valid_str(expected_finish_code):
        raise ValueError("expected_page_id and expected_finish_code are required")

    sha_norm = expected_source_sha256.lower()
    failed: list[str] = []

    # 0. Base review structure, unique registration, and valid finished-face polygon
    reg = review.get("registration") if isinstance(review.get("registration"), Mapping) else {}
    poly_pts = review.get("finished_face_candidate_pdf_pts")
    poly: Polygon | None = None
    if isinstance(poly_pts, (list, tuple)) and len(poly_pts) >= 3:
        try:
            cand = Polygon([(float(p[0]), float(p[1])) for p in poly_pts])
            if cand.is_valid and cand.area > 0.0:
                poly = cand
        except (TypeError, ValueError, IndexError):
            poly = None
    base_ok = (
        review.get("status") == "CANDIDATE"
        and review.get("family") == expected_family
        and str(review.get("page_id", "")) == expected_page_id
        and str(review.get("finish_code", "")) == expected_finish_code
        and review.get("commercial_publishable") is False
        and review.get("measurement_authorized") is False
        and reg.get("is_unique") is True
        and poly is not None
    )
    if not base_ok:
        failed.append("registered_finish_base_scope_uncorroborated")

    # 1. Target structural clearance gate
    clearance = (
        review.get("target_clearance_review")
        if isinstance(review.get("target_clearance_review"), Mapping)
        else {}
    )
    clearance_ok = (
        clearance.get("status") == "CLEARANCE_REVIEW_NO_REMAINING_STRIPS"
        and isinstance(clearance.get("unresolved"), (list, tuple))
        and len(clearance.get("unresolved")) == 0
    )
    if not clearance_ok:
        failed.append("target_clearance_review_uncorroborated")

    # 2. Finished-face coverage gate
    coverage = (
        review.get("finished_face_coverage_review")
        if isinstance(review.get("finished_face_coverage_review"), Mapping)
        else {}
    )
    coverage_ok = (
        coverage.get("status") == "FINISHED_FACE_COVERAGE_CORROBORATED"
        and isinstance(coverage.get("unresolved_edges"), (list, tuple))
        and len(coverage.get("unresolved_edges")) == 0
    )
    if not coverage_ok:
        failed.append("finished_face_coverage_review_uncorroborated")

    # 3. Net exclusion reconciliation gate
    net_excl = (
        review.get("net_exclusion_review")
        if isinstance(review.get("net_exclusion_review"), Mapping)
        else {}
    )
    structural_holes = net_excl.get("structural_holes_pdf_pts")
    structural_hole_count = (
        len(structural_holes) if isinstance(structural_holes, (list, tuple)) else 0
    )
    unresolved_holes = net_excl.get("unresolved_holes")
    net_excl_ok = (
        net_excl.get("status") == "NET_EXCLUSION_REVIEW_CORROBORATED"
        and isinstance(structural_holes, (list, tuple))
        and isinstance(net_excl.get("exclusion_receipts"), (list, tuple))
        and net_excl.get("commercial_publishable") is False
        and (unresolved_holes is None or (isinstance(unresolved_holes, (list, tuple)) and len(unresolved_holes) == 0))
    )
    if not net_excl_ok:
        failed.append("net_exclusion_review_uncorroborated")

    # 4. Same-page registered metric & viewport containment gate
    metric = (
        review.get("registered_metric_review")
        if isinstance(review.get("registered_metric_review"), Mapping)
        else {}
    )
    scale = metric.get("scale") if isinstance(metric.get("scale"), Mapping) else {}
    gross = metric.get("gross_metric") if isinstance(metric.get("gross_metric"), Mapping) else {}
    net = metric.get("net_metric") if isinstance(metric.get("net_metric"), Mapping) else {}
    gross_m2 = _positive_finite(gross.get("area_m2"))
    net_m2 = _positive_finite(net.get("area_m2"))
    metric_vp = scale.get("viewport_id")
    vp_bbox = review.get("registered_viewport_bbox_pdf_pts")
    vp_covers_poly = False
    if (
        poly is not None
        and isinstance(vp_bbox, (list, tuple))
        and len(vp_bbox) == 4
        and all(type(v) in (int, float) and math.isfinite(float(v)) for v in vp_bbox)
    ):
        vp_covers_poly = box(*vp_bbox).buffer(0.001, join_style=2).covers(poly)
    scale_sha = scale.get("source_sha256")
    metric_ok = (
        metric.get("status") == "METRIC_REVIEW_COMPUTED"
        and scale.get("status") == "CORROBORATED_SAME_PAGE_FIGURED_SCALE_SHADOW"
        and _valid_sha256(scale_sha)
        and str(scale_sha).lower() == sha_norm
        and str(scale.get("page_number", "")) == expected_page_id
        and _valid_str(metric_vp)
        and gross_m2 is not None
        and net_m2 is not None
        and net_m2 <= gross_m2 + 1e-9
        and vp_covers_poly
    )
    if not metric_ok:
        failed.append("registered_metric_review_uncorroborated")

    # 5. Material ownership gate
    mat = (
        review.get("material_ownership_review")
        if isinstance(review.get("material_ownership_review"), Mapping)
        else {}
    )
    mat_sha = mat.get("source_sha256")
    occ_ids = mat.get("occurrence_ids")
    obs_ids = mat.get("observation_ids")
    material_ok = (
        mat.get("status") == "REGISTERED_FINISH_MATERIAL_CORROBORATED"
        and _valid_sha256(mat_sha)
        and str(mat_sha).lower() == sha_norm
        and str(mat.get("page_id", "")) == expected_page_id
        and str(mat.get("finish_code", "")) == expected_finish_code
        and _valid_str(mat.get("metric_viewport_id"))
        and _valid_str(metric_vp)
        and mat.get("metric_viewport_id") == metric_vp
        and _valid_str(mat.get("definition_id"))
        and _valid_str(mat.get("semantic_finish"))
        and isinstance(occ_ids, (list, tuple))
        and bool(occ_ids)
        and all(_valid_str(item) for item in occ_ids)
        and len(set(occ_ids)) == len(occ_ids)
        and isinstance(obs_ids, (list, tuple))
        and bool(obs_ids)
        and all(_valid_str(item) for item in obs_ids)
        and mat.get("commercial_publishable") is False
    )
    if not material_ok:
        failed.append("material_ownership_review_missing_or_uncorroborated")

    gate_results = {
        "base_registration": base_ok,
        "target_clearance": clearance_ok,
        "finished_face_coverage": coverage_ok,
        "net_exclusion_reconciliation": net_excl_ok,
        "registered_metric": metric_ok,
        "material_ownership": material_ok,
    }
    all_ok = all(gate_results.values())
    status = (
        EvidenceResolutionStatus.CANDIDATE
        if all_ok
        else EvidenceResolutionStatus.ABSTAINED
    )
    receipt_id = stable_contract_id(
        "registered_finish_review_completeness",
        {
            "family": expected_family,
            "page_id": expected_page_id,
            "finish_code": expected_finish_code,
            "source_sha256": sha_norm,
            "all_ok": all_ok,
            "failed": failed,
            "net_m2": round(net_m2, 6) if (all_ok and net_m2 is not None) else None,
            "definition_id": mat.get("definition_id") if all_ok else None,
            "occurrence_ids": sorted(occ_ids) if (all_ok and isinstance(occ_ids, (list, tuple))) else [],
        },
        digest_chars=24,
    )
    return RegisteredFinishReviewCompletenessReceipt(
        receipt_id=receipt_id,
        family=expected_family,
        page_id=expected_page_id,
        finish_code=expected_finish_code,
        source_sha256=sha_norm,
        status=status,
        all_five_gates_corroborated=all_ok,
        gate_results=gate_results,
        failed_gates=tuple(failed),
        first_failing_gate=failed[0] if failed else None,
        corroborated_net_area_m2=round(net_m2, 6) if (all_ok and net_m2 is not None) else None,
        corroborated_gross_area_m2=round(gross_m2, 6) if (all_ok and gross_m2 is not None) else None,
        semantic_finish=str(mat["semantic_finish"]) if all_ok else None,
        definition_id=str(mat["definition_id"]) if all_ok else None,
        occurrence_ids=tuple(sorted(str(x) for x in occ_ids)) if all_ok else (),
        metric_viewport_id=str(metric_vp) if all_ok else None,
        structural_hole_count=structural_hole_count,
        _seal=_COMPLETENESS_SEAL,
    )


__all__ = [
    "RegisteredFinishReviewCompletenessReceipt",
    "SCHEMA_VERSION",
    "verify_registered_finish_review_completeness",
]
