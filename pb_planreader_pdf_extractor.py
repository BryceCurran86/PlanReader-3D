"""pb_planreader_pdf_extractor.py — Generic PlanReader PDF Takeoff Extractor.

PR F.4: Independent, leak-free PlanReader PDF geometry and schedule extraction.
PR F.7: Accuracy repair — outer-envelope detection, keyword-gated finishes, deduplication.
PR F.7A: Semantic leakage cleanup — complete elimination of hard-coded benchmark values,
         magic multipliers, unevidenced fallbacks, and keyword-presence guessing.

CRITICAL ARCHITECTURAL BOUNDARY:
- This module has ZERO knowledge of benchmark IDs, ground truth BOQs, or expected quantities.
- It operates STRICTLY on drawing evidence from the source PDF document.
- It NEVER imports, reads, or references ground truth manifest files.
- A prediction value may come ONLY from:
  1. parsed figured dimensions
  2. counted schedule/tag occurrences
  3. measured geometry with valid scale
  4. explicit schedule values
  5. deterministic geometry formula whose inputs all came from drawing evidence.
- If evidence is missing: return NO prediction / missed item. Do not guess.
"""
from __future__ import annotations

from collections import Counter
from dataclasses import asdict, dataclass, field
import hashlib
import json
import math
import os
from pathlib import Path
import re
import time
from typing import Any, Dict, List, Mapping, Optional, Sequence, Tuple

import fitz  # PyMuPDF

from pb_native_page_frame import (
    NATIVE_PAGE_FRAME_UNRESOLVED,
    NativePageFrameUnresolved,
    native_page_frame,
)


@dataclass
class ExtractedPrediction:
    """A single predicted takeoff item extracted independently from drawing PDF."""

    tag: str
    trade_type: str  # "doors", "windows", "walls", "finishes", "fixtures", "structure"
    description: str
    quantity: Optional[float]
    unit: str  # "NO", "SM", "M", "M3"
    confidence: float
    source_page: int
    sheet_number: Optional[str] = None
    dimensions: Optional[List[float]] = None
    bounding_box: Optional[List[float]] = None
    metadata: Dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> Dict[str, Any]:
        return {
            "tag": self.tag,
            "trade_type": self.trade_type,
            "description": self.description,
            "quantity": self.quantity,
            "unit": self.unit,
            "confidence": self.confidence,
            "source_page": self.source_page,
            "sheet_number": self.sheet_number,
            "dimensions": self.dimensions,
            "bounding_box": self.bounding_box,
            "metadata": self.metadata,
        }


def _prediction_dimension_pair(
    dimensions: Optional[Sequence[float]],
) -> Optional[Tuple[float, float]]:
    if dimensions is None or len(dimensions) < 2:
        return None
    return (float(dimensions[0]), float(dimensions[1]))


def _extracted_predictions_conflict(
    existing: ExtractedPrediction,
    incoming: ExtractedPrediction,
) -> bool:
    """True when authoritative quantity or dimensions disagree."""
    if existing.quantity is not None and incoming.quantity is not None:
        if abs(float(existing.quantity) - float(incoming.quantity)) > 1e-9:
            return True
    left = _prediction_dimension_pair(existing.dimensions)
    right = _prediction_dimension_pair(incoming.dimensions)
    if left is None or right is None:
        return False
    return left != right


def _scoped_claim_snapshot(pred: ExtractedPrediction) -> Dict[str, Any]:
    return {
        "tag": pred.tag,
        "source_page": pred.source_page,
        "quantity": pred.quantity,
        "dimensions": pred.dimensions,
        "confidence": pred.confidence,
        "description": pred.description,
        "bounding_box": pred.bounding_box,
        "merge_source": (pred.metadata or {}).get("merge_source"),
        "raw_evidence_ref": (pred.metadata or {}).get("raw_evidence_ref"),
    }


def _bbox_tuple(bbox: Optional[Sequence[float]]) -> Optional[Tuple[float, ...]]:
    if bbox is None or len(bbox) < 4:
        return None
    return tuple(float(v) for v in bbox[:4])


def _type_claim_equivalence_key(pred: ExtractedPrediction) -> tuple[Any, ...]:
    """Identity key for schedule/type claim equivalence — not physical instances.

    PROVEN_SAME requires matching evidence identity (raw_evidence_ref and bbox).
    Same tag + dimensions + page alone never proves physical-instance identity.
    """
    metadata = pred.metadata or {}
    return (
        pred.tag,
        pred.source_page,
        pred.quantity,
        _prediction_dimension_pair(pred.dimensions),
        metadata.get("raw_evidence_ref") or "",
        _bbox_tuple(pred.bounding_box),
    )


def _predictions_are_proven_same_type_claim(
    existing: ExtractedPrediction,
    incoming: ExtractedPrediction,
) -> bool:
    """True only when both records share proven type/schedule claim identity.

    Same tag + dimensions + page is never enough. Evidence identity must be
    present and equal (raw_evidence_ref and/or bbox). Missing identity stays
    unresolved rather than inventing PROVEN_SAME.
    """
    if _type_claim_equivalence_key(existing) != _type_claim_equivalence_key(incoming):
        return False
    existing_ref = (existing.metadata or {}).get("raw_evidence_ref") or ""
    incoming_ref = (incoming.metadata or {}).get("raw_evidence_ref") or ""
    existing_bbox = _bbox_tuple(existing.bounding_box)
    incoming_bbox = _bbox_tuple(incoming.bounding_box)
    has_evidence_identity = bool(existing_ref) or existing_bbox is not None
    if not has_evidence_identity:
        return False
    return existing_ref == incoming_ref and existing_bbox == incoming_bbox


def _predictions_have_proven_distinct_source_scope(
    existing: ExtractedPrediction,
    incoming: ExtractedPrediction,
) -> bool:
    """Return True only when source evidence proves distinct claim scope."""
    if (
        existing.source_page is not None
        and incoming.source_page is not None
        and existing.source_page != incoming.source_page
    ):
        return True
    if (
        existing.sheet_number
        and incoming.sheet_number
        and existing.sheet_number != incoming.sheet_number
    ):
        return True

    existing_meta = existing.metadata or {}
    incoming_meta = incoming.metadata or {}
    for key in ("raw_evidence_ref", "decision_scope_id", "scope_id", "source_scope_id"):
        left = str(existing_meta.get(key) or "").strip()
        right = str(incoming_meta.get(key) or "").strip()
        if left and right and left != right:
            return True

    left_bbox = _bbox_tuple(existing.bounding_box)
    right_bbox = _bbox_tuple(incoming.bounding_box)
    if left_bbox is not None and right_bbox is not None and left_bbox != right_bbox:
        return True
    return False


def _scoped_claims_have_measurable_conflict(
    claims: Sequence[Dict[str, Any]],
) -> bool:
    quantities = {
        float(claim["quantity"])
        for claim in claims
        if claim.get("quantity") is not None
    }
    dim_pairs = {
        pair
        for claim in claims
        if (pair := _prediction_dimension_pair(claim.get("dimensions"))) is not None
    }
    return len(quantities) > 1 or len(dim_pairs) > 1


def extracted_prediction_publication_blocked(pred: ExtractedPrediction) -> bool:
    """True when a prediction must not feed deductions or firm publication."""
    metadata = pred.metadata or {}
    if metadata.get("publication_blocked"):
        return True
    status = metadata.get("reconciliation_status")
    if status in {"conflict_manual_review", "ambiguous_unresolved", "extraction_failed"}:
        return True
    if metadata.get("extraction_status") == "extraction_failed":
        return True
    if pred.quantity is None:
        return True
    return False


def publishable_prediction_quantity(pred: ExtractedPrediction) -> Optional[float]:
    """Return quantity only when publication is explicitly allowed."""
    if extracted_prediction_publication_blocked(pred):
        return None
    return pred.quantity


def _blocked_extracted_prediction(
    *,
    tag: str,
    trade_type: str,
    description: str,
    unit: str,
    reconciliation_status: str,
    scoped_claims: Sequence[ExtractedPrediction],
    merge_source: str = "",
    blocking_reason: str = "",
) -> ExtractedPrediction:
    """Umbrella blocked record retaining scoped claims for diagnostics only."""
    pages = sorted({claim.source_page for claim in scoped_claims})
    metadata: Dict[str, Any] = {
        "publication_blocked": True,
        "reconciliation_status": reconciliation_status,
        "merge_source": merge_source,
        "scoped_claims": [_scoped_claim_snapshot(claim) for claim in scoped_claims],
        "blocking_reason": blocking_reason,
    }
    return ExtractedPrediction(
        tag=tag,
        trade_type=trade_type,
        description=description,
        quantity=None,
        unit=unit,
        confidence=0.0,
        source_page=pages[0] if pages else 1,
        dimensions=None,
        bounding_box=None,
        metadata=metadata,
    )


def merge_extracted_prediction(
    pred_dict: Dict[str, ExtractedPrediction],
    incoming: ExtractedPrediction,
    *,
    merge_source: str = "",
) -> None:
    """Merge one prediction into ``pred_dict`` without confidence-as-authority.

    Conflicting quantity or dimensions block publication. Diagnostic values are
    retained in ``metadata.scoped_claims``; ``quantity=None`` blocks consumption.
    Compatible claims on different pages/scopes remain ambiguous, not merged.
    """
    incoming_meta = dict(incoming.metadata or {})
    incoming_meta.setdefault("merge_source", merge_source)
    incoming = ExtractedPrediction(
        tag=incoming.tag,
        trade_type=incoming.trade_type,
        description=incoming.description,
        quantity=incoming.quantity,
        unit=incoming.unit,
        confidence=incoming.confidence,
        source_page=incoming.source_page,
        sheet_number=incoming.sheet_number,
        dimensions=incoming.dimensions,
        bounding_box=incoming.bounding_box,
        metadata=incoming_meta,
    )

    existing = pred_dict.get(incoming.tag)
    if existing is None:
        pred_dict[incoming.tag] = incoming
        return

    if extracted_prediction_publication_blocked(existing):
        metadata = dict(existing.metadata or {})
        scoped_claims = list(metadata.get("scoped_claims") or [])
        scoped_claims.append(_scoped_claim_snapshot(incoming))
        metadata["scoped_claims"] = scoped_claims
        if _scoped_claims_have_measurable_conflict(scoped_claims):
            metadata["reconciliation_status"] = "conflict_manual_review"
            metadata["blocking_reason"] = "conflicting_measurable_fields"
            metadata["extraction_status"] = "evidence_conflict"
        pred_dict[incoming.tag] = ExtractedPrediction(
            tag=existing.tag,
            trade_type=existing.trade_type,
            description=existing.description,
            quantity=None,
            unit=existing.unit,
            confidence=0.0,
            source_page=existing.source_page,
            sheet_number=existing.sheet_number,
            dimensions=None,
            bounding_box=existing.bounding_box,
            metadata=metadata,
        )
        return

    if _extracted_predictions_conflict(existing, incoming):
        pred_dict[incoming.tag] = _blocked_extracted_prediction(
            tag=existing.tag,
            trade_type=existing.trade_type,
            description=(
                f"{existing.description} [dimension/quantity conflict retained; publication blocked]"
            ),
            unit=existing.unit,
            reconciliation_status="conflict_manual_review",
            scoped_claims=[existing, incoming],
            merge_source=merge_source,
            blocking_reason="conflicting_measurable_fields",
        )
        return

    if _predictions_have_proven_distinct_source_scope(existing, incoming):
        pred_dict[incoming.tag] = _blocked_extracted_prediction(
            tag=existing.tag,
            trade_type=existing.trade_type,
            description=(
                f"{existing.description} [distinct source scopes unresolved; publication blocked]"
            ),
            unit=existing.unit,
            reconciliation_status="ambiguous_unresolved",
            scoped_claims=[existing, incoming],
            merge_source=merge_source,
            blocking_reason="distinct_source_scope_unresolved",
        )
        return

    if existing.trade_type in ("windows", "doors") or incoming.trade_type in (
        "windows",
        "doors",
    ):
        if not _predictions_are_proven_same_type_claim(existing, incoming):
            # Same tag/dims/page alone is not physical-instance identity.
            # Distinct evidence refs or bboxes remain AMBIGUOUS.
            pred_dict[incoming.tag] = _blocked_extracted_prediction(
                tag=existing.tag,
                trade_type=existing.trade_type,
                description=(
                    f"{existing.description} [instance/type identity unresolved; publication blocked]"
                ),
                unit=existing.unit,
                reconciliation_status="ambiguous_unresolved",
                scoped_claims=[existing, incoming],
                merge_source=merge_source,
                blocking_reason="instance_or_type_identity_unresolved",
            )
            return

        # PROVEN_SAME type-claim equivalence: confidence may select representative.
        if incoming.confidence > existing.confidence or (
            abs(incoming.confidence - existing.confidence) < 1e-12
            and (
                (incoming.metadata or {}).get("raw_evidence_ref") or "",
                incoming.description or "",
            )
            >= (
                (existing.metadata or {}).get("raw_evidence_ref") or "",
                existing.description or "",
            )
        ):
            pred_dict[incoming.tag] = incoming
        return

    if incoming.confidence >= existing.confidence:
        pred_dict[incoming.tag] = incoming


def _best_effort_process_memory_mb() -> Dict[str, Optional[float]]:
    """Return process memory diagnostics without creating a hard dependency.

    ``psutil`` is intentionally optional: extraction correctness must not depend
    on observability support being installed.  When unavailable, callers still
    receive timing/progress events with ``None`` memory fields.
    """
    try:
        import psutil  # type: ignore

        process = psutil.Process(os.getpid())
        info = process.memory_info()
        result: Dict[str, Optional[float]] = {
            "rss_mb": round(float(info.rss) / (1024.0 * 1024.0), 1),
            "vms_mb": round(float(info.vms) / (1024.0 * 1024.0), 1),
            "private_mb": None,
        }
        try:
            full = process.memory_full_info()
            private_bytes = getattr(full, "private", None)
            if private_bytes is None:
                private_bytes = getattr(full, "uss", None)
            if private_bytes is not None:
                result["private_mb"] = round(
                    float(private_bytes) / (1024.0 * 1024.0), 1
                )
        except Exception:
            pass
        return result
    except Exception:
        return {"rss_mb": None, "vms_mb": None, "private_mb": None}


class GenericPlanReaderExtractor:
    """Extracts physical building quantities from PDF drawing sets strictly from drawing evidence."""

    def __init__(
        self,
        default_ceiling_height_m: float = 2.80,
        net_wall_authority: Optional[Any] = None,
        net_wall_selectors: Optional[Mapping[str, Any]] = None,
    ) -> None:
        self.default_ceiling_height_m = default_ceiling_height_m
        self.net_wall_authority = net_wall_authority
        self.net_wall_selectors = dict(net_wall_selectors or {})
        self.live_net_wall_shadow: Dict[str, Any] = {
            "status": "abstained",
            "reason": "not_collected",
            "walls": [],
        }
        self._ocr_text_by_page: Dict[int, str] = {}
        self._ocr_pages_attempted: set[int] = set()
        self.hosted_opening_shadow: Dict[str, Any] = {
            "status": "abstained",
            "reason": "not_collected",
            "evidence": [],
        }
        self.opening_provenance_shadow: Dict[str, Any] = {
            "status": "abstained",
            "reason": "not_collected",
            "physical_openings": [],
            "nodes": [],
            "edges": [],
            "resolutions": [],
            "conflicts": [],
        }
        self.opening_authority_shadow: Dict[str, Any] = {
            "status": "abstained",
            "reason": "not_collected",
            "openings": [],
        }
        self.item35_authority_shadow: Dict[str, Any] = {
            "status": "abstained",
            "reason": "not_collected",
            "commercial_count_unlocked": False,
        }
        self.ceiling_lining_live: Dict[str, Any] = {
            "status": "abstained",
            "reason_codes": ["not_collected"],
            "claims": [],
        }
        self.canonical_ceilings_live: Dict[str, Any] = {
            "status": "abstained",
            "reason_codes": ["not_collected"],
            "ceilings": [],
        }
        self.roof_covering_shadow: Dict[str, Any] = {
            "status": "abstained",
            "reason": "not_collected",
            "pitch_deg": None,
            "cross_ridge_span_m": None,
            "ridge_length_m": None,
            "slope_length_m": None,
            "roof_covering_area_m2": None,
        }
        self.canonical_roofs_live: Dict[str, Any] = {
            "status": "abstained",
            "reason_codes": ["not_collected"],
            "roofs": [],
        }
        self.structural_member_coverage_shadow: Dict[str, Any] = {
            "status": "abstained",
            "reason_codes": ["not_collected"],
            "registry_run_id": None,
            "physical_member_ids": [],
            "quantity_id": None,
            "object_universe_snapshot": None,
            "quantity_evidence": None,
            "coverage_registry_summary": None,
        }
        self.canonical_structural_members_live: Dict[str, Any] = {
            "status": "abstained",
            "reason_codes": ["not_collected"],
            "member_kind": None,
            "members": [],
        }
        self.physical_net_wall_live: Dict[str, Any] = {
            "status": "abstained",
            "reason_codes": ["not_collected"],
            "quantity_m2": None,
            "source_pages": [],
            "canonical_walls": [],
            "external_wall_ids": [],
            "evidence_ids": [],
            "quantity_id": None,
        }
        self.source_opening_callouts_live: Dict[str, Any] = {
            "status": "abstained",
            "reason_codes": ["not_collected"],
            "openings": [],
        }
        # Declared source area claims are reconciliation-only diagnostics. They
        # remain observable even when no physical geometry can be established.
        self.declared_floor_area_claims: List[Dict[str, Any]] = []
        self.canonical_levels_live: Dict[str, Any] = {
            "status": "abstained",
            "reason_codes": ["not_collected"],
            "levels": [],
        }
        self.canonical_walls_live: Dict[str, Any] = {
            "status": "abstained",
            "reason_codes": ["not_collected"],
            "source_pages": [],
            "unresolved_wall_candidate_ids": [],
            "walls": [],
        }
        self.canonical_openings_live: Dict[str, Any] = {
            "status": "abstained",
            "reason_codes": ["not_collected"],
            "openings": [],
        }
        self.canonical_doors_live: Dict[str, Any] = {
            "status": "abstained",
            "reason_codes": ["not_collected"],
            "doors": [],
        }
        self.canonical_windows_live: Dict[str, Any] = {
            "status": "abstained",
            "reason_codes": ["not_collected"],
            "windows": [],
        }
        self.canonical_rooms_live: Dict[str, Any] = {
            "status": "abstained",
            "reason_codes": ["not_collected"],
            "source_pages": [],
            "rooms": [],
        }
        self.canonical_spaces_live: Dict[str, Any] = {
            "status": "abstained",
            "reason_codes": ["not_collected"],
            "spaces": [],
        }
        self.canonical_floors_live: Dict[str, Any] = {
            "status": "abstained",
            "reason_codes": ["not_collected"],
            "source_pages": [],
            "floors": [],
        }
        self.canonical_slabs_live: Dict[str, Any] = {
            "status": "abstained",
            "reason_codes": ["not_collected"],
            "source_pages": [],
            "slabs": [],
        }
        self.canonical_building_live: Dict[str, Any] = {
            "status": "abstained",
            "reason_codes": ["not_collected"],
            "building_id": None,
            "levels": [],
            "unassigned": {},
            "object_counts": {},
            "level_assignment_complete": False,
        }
        # Live extraction visibility: distinguish absence from failure/conflict.
        self.extraction_status: Dict[str, str] = {}
        self.coverage_registry_summaries_live: tuple[Any, ...] = ()
        self.coverage_family_gaps_live: Dict[str, list[str]] = {}
        # Diagnostic-only extractor observability. This trace must never feed
        # authority, prediction publication, or benchmark truth.
        self.performance_trace: Dict[str, Any] = {
            "version": "extractor-performance-v1",
            "total_pages": 0,
            "elapsed_seconds": 0.0,
            "events": [],
        }
        self._performance_started_at: Optional[float] = None
        self._performance_last_mark_at: Optional[float] = None
        self._performance_emit_progress = False

    def _reset_performance_trace(self, *, total_pages: int) -> None:
        now = time.perf_counter()
        self._performance_started_at = now
        self._performance_last_mark_at = now
        self._performance_emit_progress = str(
            os.getenv("PLANREADER_EXTRACTOR_PROGRESS", "")
        ).strip().lower() in {"1", "true", "yes", "on"}
        self.performance_trace = {
            "version": "extractor-performance-v1",
            "total_pages": int(total_pages),
            "elapsed_seconds": 0.0,
            "events": [],
        }
        self._mark_performance("extract_start")

    def _mark_performance(
        self,
        stage: str,
        *,
        page: Optional[int] = None,
        total_pages: Optional[int] = None,
        note: Optional[str] = None,
    ) -> None:
        """Record a best-effort diagnostic event without affecting extraction."""
        try:
            now = time.perf_counter()
            started = self._performance_started_at or now
            previous = self._performance_last_mark_at or started
            if stage in {"cross_page_pre_scan_page", "main_page_analysis_page"}:
                memory = {"rss_mb": None, "vms_mb": None, "private_mb": None}
            else:
                try:
                    memory = _best_effort_process_memory_mb()
                except Exception:
                    memory = {"rss_mb": None, "vms_mb": None, "private_mb": None}
            event: Dict[str, Any] = {
                "stage": str(stage),
                "elapsed_seconds": round(now - started, 3),
                "delta_seconds": round(now - previous, 3),
                **memory,
            }
            if page is not None:
                event["page"] = int(page)
            if total_pages is not None:
                event["total_pages"] = int(total_pages)
            if note:
                event["note"] = str(note)
            events = self.performance_trace.setdefault("events", [])
            if isinstance(events, list):
                events.append(event)
            self.performance_trace["elapsed_seconds"] = event["elapsed_seconds"]
            self._performance_last_mark_at = now
            if self._performance_emit_progress:
                progress = ""
                if page is not None:
                    denominator = total_pages or self.performance_trace.get("total_pages")
                    progress = f" page={page}/{denominator}" if denominator else f" page={page}"
                mem = ""
                if event.get("rss_mb") is not None:
                    mem = f" rss_mb={event['rss_mb']}"
                print(
                    f"[PlanReaderPerf] stage={stage}{progress} "
                    f"elapsed_s={event['elapsed_seconds']} delta_s={event['delta_seconds']}{mem}",
                    flush=True,
                )
        except Exception:
            # Observability is explicitly non-authoritative and fail-open.
            pass

    def is_drawing_page(self, page_text: str, page: Optional[fitz.Page] = None) -> bool:
        """Heuristically determine if a PDF page contains architectural drawings."""
        t_lower = page_text.lower()
        # Bill of Quantities text pages with item rates/amounts are not drawing sheets
        if re.search(r"bills?\s*of\s*quantit|rate\s*amount|\bamount\s*\(?kshs?\)?", t_lower):
            return False

        drawing_indicators = [
            "scale 1:",
            "scale: 1:",
            "scale 1 :",
            "scale: 1 :",
            "ground floor plan",
            "floor plan",
            "foundation plan",
            "foundation layout",
            "ground floor slab detail",
            "ground floor slab details",
            "slab detail",
            "slab details",
            "elevation",
            "section",
            "roof plan",
            "layout plan",
            "working drawing",
            "drawing no",
            "drawing title",
            "sheet no",
            "window schedule",
            "door schedule",
            "schedule of doors",
            "schedule of windows",
            "schedule of finishes",
        ]
        if any(ind in t_lower for ind in drawing_indicators):
            return True
        # Outlined-font CAD sheets and embedded plan rasters often have no
        # extractable text layer; treat dense vector/raster drawing content
        # as a drawing page so OCR/spec recovery can still run.
        if page is not None:
            if self._page_has_large_raster(page):
                return True
            try:
                if len(page.get_drawings()) >= 200:
                    return True
            except Exception:
                return False
        return False

    def extract_sheet_number(self, page_text: str, page_number: int) -> str:
        """Return one labelled sheet number.

        Two different labelled numbers abstain. A code that is not beside a
        drawing-number or sheet-number label is not this page's number.
        """
        labelled: List[str] = []
        for match in re.finditer(
            r"(?:drawing\s*no\.?|drg\s*no\.?|sheet\s*no\.?)\s*[:.\-]?\s*([A-Za-z0-9/\-_]+)",
            page_text or "",
            re.I,
        ):
            code = match.group(1).strip()
            if code and code.upper() not in {item.upper() for item in labelled}:
                labelled.append(code)
        if len(labelled) == 1:
            return labelled[0]
        return f"Page-{page_number}"

    @staticmethod
    def _has_dpm_specification(page_text: str) -> bool:
        """Return whether drawing text explicitly specifies a damp-proof membrane.

        CAD exports commonly remove punctuation from ``D.P.M.`` and may spell the
        material out without mentioning polythene.  Keep DPC/course wording out:
        a damp-proof course is a different measured item.
        """
        normalized = re.sub(r"\s+", " ", page_text.lower())
        return bool(
            re.search(r"\bd\s*\.?\s*p\s*\.?\s*m\s*\.?\b", normalized)
            or re.search(r"\bdamp[\s-]*proof\s+membrane\b", normalized)
            or re.search(r"\bpolythene\b", normalized)
        )

    @staticmethod
    def _should_replace_slab_bound_quantity(
        existing: Optional[Any],
        new_quantity: float,
        new_metadata: Optional[Dict[str, Any]] = None,
    ) -> bool:
        """Replace a slab-bound quantity only from the stronger physical basis.

        Declared text-area metadata is reconciliation-only and receives no
        replacement privilege. Existing behaviour remains deterministic: a
        positive later physical quantity replaces only a smaller existing one.
        """
        # Partial compound floor arithmetic is useful for diagnostics but
        # must never displace a smaller complete structural bed/DPM/mesh
        # quantity. Conversely, authentic complete geometry can replace a
        # larger provisional estimate. Neither declared areas nor unrelated
        # receipt strings confer this status; it comes from source geometry.
        try:
            if isinstance(new_quantity, bool):
                return False
            new_m2 = float(new_quantity)
        except (TypeError, ValueError, OverflowError):
            return False
        if not math.isfinite(new_m2) or new_m2 <= 0:
            return False
        if existing is None:
            return True
        current = getattr(existing, "quantity", None)
        try:
            if isinstance(current, bool):
                return False
            current_m2 = float(current) if current is not None else 0.0
        except (TypeError, ValueError, OverflowError):
            return False
        if not math.isfinite(current_m2):
            return False
        source_complete = (
            isinstance(new_metadata, dict)
            and new_metadata.get("commercial_area_authorized") is True
        )
        previous_meta = getattr(existing, "metadata", None)
        previous_complete = (
            isinstance(previous_meta, dict)
            and previous_meta.get("commercial_area_authorized") is True
        )
        if source_complete != previous_complete:
            return source_complete
        return new_m2 > current_m2

    @staticmethod
    def _has_dpc_specification(page_text: str) -> bool:
        """Return whether drawing text explicitly specifies a damp-proof course.

        CAD notes commonly write ``DPC`` without dots, and some title-block
        spellings drop the second 'p' (``Dam Proof Course``).  Membrane
        wording is excluded: DPM is a different measured item.
        """
        normalized = re.sub(r"\s+", " ", page_text.lower())
        return bool(
            re.search(r"\bd\s*\.?\s*p\s*\.?\s*c\s*\.?\b", normalized)
            or re.search(r"\bdam(?:p)?[\s-]*proof\s+course\b", normalized)
        )

    @staticmethod
    def _split_into_logical_notes(page_text: str) -> List[str]:
        """Segment raw page text into logical notes/sentences.

        Numbered drafting notes are commonly hard-wrapped across multiple
        PDF text lines with no sentence-ending punctuation at the wrap
        point (e.g. "...to be of approved\n   bitumious felt provided
        under all walls..."). A naive split on every newline would sever
        that single note into two meaningless fragments. A naive refusal
        to ever split on newlines would instead conflate two genuinely
        separate, newline-only-separated notes into one.

        Distinguishes the two using the one reliable, generic (not
        drawing-specific) typographic signal available: a wrapped
        continuation resumes a sentence already in progress, so it starts
        with a lowercase letter; a new note or sentence starts with an
        uppercase letter or an explicit numbering marker ("3.", "06)").
        Semicolons and periods always end a note outright -- they are
        never treated as wrap points.
        """
        # Periods and semicolons are hard, unambiguous note boundaries.
        segments = re.split(r"[.;]", page_text)
        notes: List[str] = []
        for segment in segments:
            merged_lines: List[str] = []
            for raw_line in segment.splitlines():
                line = raw_line.strip()
                if not line:
                    continue
                starts_new_note = bool(re.match(r"^(?:\d+\s*[.)\]:]|[A-Z])", line))
                if merged_lines and not starts_new_note:
                    merged_lines[-1] = f"{merged_lines[-1]} {line}"
                else:
                    merged_lines.append(line)
            notes.extend(merged_lines)
        return notes

    @staticmethod
    def _has_dpc_all_walls_scope(page_text: str) -> bool:
        """Return whether the drawing's own DPC note explicitly extends its
        scope to every wall, not just the external envelope.

        Some drawings state this outright (e.g. "DPC ... provided under
        all walls on ground floor"). Only when this is genuinely present
        should an internal partition's evidenced length be added to the
        DPC quantity -- otherwise DPC stays scoped to the external
        perimeter alone, matching the narrower default reading.

        Clause-bound: the DPC identity and the "all walls" wording must
        belong to the SAME logical note (see _split_into_logical_notes),
        not merely the same page or the same period-delimited chunk. Two
        notes separated only by a newline (no terminal punctuation at
        all) -- e.g. an unrelated plaster note on the very next line --
        must not be conflated with a DPC note that says nothing about
        scope, even though a plain ``.`` split cannot see that boundary
        while a wrapped DPC note has none to split on either. When the
        note association is ambiguous, this fails closed (returns False).
        """
        for note in GenericPlanReaderExtractor._split_into_logical_notes(page_text):
            normalized_note = re.sub(r"\s+", " ", note.lower())
            if not re.search(r"\b(?:under|to|beneath)\s+all\s+walls\b", normalized_note):
                continue
            if GenericPlanReaderExtractor._has_dpc_specification(note):
                return True
        return False

    @staticmethod
    def _standalone_chalkboard_label_count(page_text: str) -> int:
        """Count plan labels whose entire line is a chalkboard identity.

        Elevation notes such as ``painted surface to be used as the black
        board`` are sentences, not instance labels, and must not inflate
        the count.  Two classroom plan labels ``Chalkboard`` are two
        fixtures.
        """
        count = 0
        for raw in (page_text or "").splitlines():
            line = raw.strip().strip(":-.")
            if re.fullmatch(r"(?:chalk\s*board|chalkboard|black\s*board|blackboard)", line, re.I):
                count += 1
        return count

    @staticmethod
    def _page_has_large_raster(page: fitz.Page) -> bool:
        """True when the page embeds a drawing-sized raster (plan often lives there)."""
        try:
            for image in page.get_images():
                width = int(image[2] or 0)
                height = int(image[3] or 0)
                if width * height >= 400 * 400:
                    return True
        except Exception:
            return False
        return False

    @staticmethod
    def _memory_bounded_ocr_dpi(
        page: fitz.Page,
        *,
        preferred_dpi: int = 120,
        max_raster_pixels: int = 3_000_000,
        minimum_dpi: int = 60,
    ) -> int:
        """Choose OCR DPI from page size while capping rendered pixel area.

        A fixed DPI is unsafe for mixed drawing packages: an A3 sheet at
        120 DPI is modest, while A1/A0 sheets can create multi-megapixel
        rasters large enough to push a 512 MB worker over its limit.  The
        cap is purely geometric and project-agnostic.  Small sheets keep the
        preferred DPI; oversized sheets reduce DPI just enough to stay near
        the same raster-pixel budget.
        """
        try:
            rect = page.rect
            area_points = float(rect.width) * float(rect.height)
        except Exception:
            return int(preferred_dpi)
        if not math.isfinite(area_points) or area_points <= 0:
            return int(preferred_dpi)
        bounded = int(
            math.floor(
                72.0 * math.sqrt(float(max_raster_pixels) / area_points)
            )
        )
        return max(int(minimum_dpi), min(int(preferred_dpi), bounded))

    def _ocr_text_for_page(self, page: fitz.Page, page_index: int) -> str:
        """Raster-OCR a page once with a bounded per-document page budget."""
        cached = self._ocr_text_by_page.get(page_index)
        if cached is not None:
            return cached

        # OCR is a fallback for source pages whose native text is sparse or
        # absent, not an unbounded full-document rasterization pass. Eight
        # pages is enough to cover multiple drawing/schedule sheets while
        # placing a deterministic ceiling on CPU and memory pressure for very
        # large tender packages. Exhaustion fails closed to native evidence.
        ocr_page_budget = 8
        if (
            page_index not in self._ocr_pages_attempted
            and len(self._ocr_pages_attempted) >= ocr_page_budget
        ):
            self._ocr_text_by_page[page_index] = ""
            return ""
        self._ocr_pages_attempted.add(page_index)

        text = ""
        try:
            from pb_drawing_ocr_evidence_layer import DrawingOCREngine
            dpi = self._memory_bounded_ocr_dpi(page)
            lines = DrawingOCREngine().recognize_page_rect(page, dpi=dpi)
            text = "\n".join(str(line.get("text") or "") for line in lines)
        except Exception:
            text = ""
        self._ocr_text_by_page[page_index] = text
        return text

    @staticmethod
    def _has_plan_footprint_context(page_text: str) -> bool:
        """Return whether this page explicitly identifies a plan view that can
        own a measured building footprint.

        Floor/slab quantities must not be synthesized by combining an
        elevation's repeated-bay length with a span discovered on an unrelated
        section or services sheet. This gate is intentionally page-local and
        semantic: only an explicit floor/foundation/slab plan title (or layout
        plan wording) can authorize envelope area publication. Generic
        electrical/mechanical layout titles, elevations and sections do not
        satisfy the contract.
        """
        normalized = re.sub(r"\s+", " ", str(page_text or "").lower())
        return bool(
            re.search(
                r"\b(?:ground\s+floor|first\s+floor|second\s+floor|"
                r"lower\s+floor|upper\s+floor|floor)\s+plan\b|"
                r"\bfoundation\s+plan\b|\bfoundation\s+layout\b|"
                r"\bslab\s+plan\b|\bslab\s+layout\b|\blayout\s+plan\b",
                normalized,
            )
        )

    @staticmethod
    def _has_surface_bed_specification(page_text: str) -> bool:
        """Return whether drawing text explicitly specifies a substructure
        surface bed / ground-bearing slab -- the same floor area that
        substructure_bed_dpm and substructure_a142_mesh already key off,
        but for the bed's own concrete rather than its DPM or mesh
        reinforcement.

        Requires BOTH a bed/slab term AND ground-siting context
        (hardcore/compacted/blinding) nearby, so a suspended or roof slab
        mention is never misread as a ground-bearing surface bed.
        """
        normalized = re.sub(r"\s+", " ", page_text.lower())
        has_bed_or_slab_term = bool(re.search(
            r"\bsurface\s*bed\b|\bfloor\s*bed\b|\bground\s*bed\b|"
            r"\br\s*\.?\s*c\s*\.?\s*slab\b|\breinforced\s+concrete\s+slab\b|"
            r"\bconcrete\s+bed\b",
            normalized,
        ))
        has_ground_siting_context = bool(re.search(
            r"\bhard\s*core\b|\bcompacted\s+(?:earth|ground|hardcore)\b|\bblinding\b",
            normalized,
        ))
        return has_bed_or_slab_term and has_ground_siting_context

    @staticmethod
    def _has_internal_plaster_finish(page_text: str) -> bool:
        """Recognize explicit internal plaster annotations across common grammar."""
        normalized = re.sub(r"\s+", " ", page_text.lower())
        fixed_phrases = (
            "internal plaster",
            "plaster to internal",
            "plaster and paint",
            "finish internally",
            "two-coat plaster",
            "two coat plaster",
            "internal wall finish",
        )
        if any(phrase in normalized for phrase in fixed_phrases):
            return True
        return bool(
            re.search(
                r"\bplaster(?:ed|ing)?\b[^.\n;]{0,45}\binternally\b",
                normalized,
            )
        )

    @staticmethod
    def _contextual_opening_tag_counts(page_text: str) -> Dict[str, Tuple[str, int]]:
        """Count explicitly annotated opening tags using their semantic context.

        Some drawing standards use ``WD-##`` and ``DR-##`` rather than ``W#``
        and ``D#``.  WD is accepted as a window only when both a window heading
        and a hung/casement descriptor are present; this avoids treating common
        wood-door or drawing-number abbreviations as window instances.
        """
        normalized = re.sub(r"\s+", " ", page_text)
        has_window_scope = bool(re.search(r"\bwindows?\b", normalized, re.I))
        counts: Counter[str] = Counter()
        trades: Dict[str, str] = {}
        pattern = re.compile(r"\b(WD|DR)[-_ ]?0*(\d{1,3})\b\s*\(([^)]{1,60})\)", re.I)
        for prefix, number, descriptor in pattern.findall(normalized):
            if prefix.upper() == "WD":
                if not has_window_scope or not re.search(r"\b(?:side|top)[ -]?hung\b|\bcasement\b", descriptor, re.I):
                    continue
                tag, trade = f"W{int(number)}", "windows"
            else:
                if not re.search(r"\b(?:door|casement|panel(?:led)?|flush|batten|steel|timber)\b", descriptor, re.I):
                    continue
                tag, trade = f"D{int(number)}", "doors"
            counts[tag] += 1
            trades[tag] = trade
        return {tag: (trades[tag], count) for tag, count in counts.items()}

    @staticmethod
    def _detect_outer_envelope(
        parsed_dims_m: List[float],
        detected_span: Optional[float],
        is_elevation_page: bool = False,
    ) -> Tuple[Optional[float], Optional[float]]:
        """Determine building outer envelope (length, width) strictly from parsed dimensions.

        A. ELEVATION PAGE (is_elevation_page=True):
           Building length is obtained by summing repeating structural bay dimensions.
           Requires at least 2 repeating bay occurrences. Width comes from detected span.

        B. FLOOR PLAN / MULTI-VIEW PAGE (is_elevation_page=False):
           Selects the two largest orthogonal dimensions. Dims differing by <= 0.6m
           represent internal/external dimensions along the same axis and are not paired.
        """
        if not parsed_dims_m:
            return None, None

        dim_counter = Counter(round(v, 2) for v in parsed_dims_m)

        length_m: Optional[float] = None
        width_m: Optional[float] = None

        if is_elevation_page:
            bay_candidates = sorted(
                [(d, cnt) for d, cnt in dim_counter.items() if 1.0 <= d <= 6.5 and cnt >= 2],
                key=lambda x: (-x[1], -x[0]),
            )
            bay_sequence: List[float] = []
            for d, cnt in bay_candidates:
                bay_sequence.extend([d] * cnt)
            bay_sequence.sort()

            if len(bay_sequence) >= 2:
                bay_sum = round(sum(bay_sequence), 2)
                if 8.0 <= bay_sum <= 60.0:
                    length_m = bay_sum
                    if detected_span is not None and 4.0 <= detected_span <= 20.0:
                        width_m = detected_span
                    else:
                        width_pool = sorted(
                            [d for d in dim_counter if 4.0 <= d <= 20.0 and d != length_m],
                            reverse=True,
                        )
                        if width_pool:
                            width_m = width_pool[0]

        else:
            overall_candidates = [d for d, cnt in dim_counter.items() if cnt <= 2 and d >= 5.0]
            large_dims = [d for d in dim_counter if d >= 10.0]
            candidate_pool = sorted(set(overall_candidates + large_dims), reverse=True)

            for i, ld in enumerate(candidate_pool):
                for wd in candidate_pool[i + 1:]:
                    if ld - wd <= 0.6:
                        continue  # Same axis (internal vs external)
                    if 15.0 <= ld * wd <= 600.0 and wd >= 4.0:
                        length_m = ld
                        width_m = wd
                        break
                if length_m is not None:
                    break

            if length_m is None:
                seen: set = set()
                unique: List[float] = []
                for d in parsed_dims_m:
                    if d not in seen:
                        seen.add(d)
                        unique.append(d)
                if len(unique) >= 2:
                    sd = sorted(unique, reverse=True)
                    for i, l_cand in enumerate(sd):
                        for w_cand in sd[i + 1:]:
                            if l_cand - w_cand > 0.6 and 15.0 <= l_cand * w_cand <= 600.0 and w_cand >= 3.0:
                                length_m, width_m = l_cand, w_cand
                                break
                        if length_m is not None:
                            break

            if length_m is None:
                # Small building / ancillary structure envelope check (e.g. toilet block, store):
                # When no standard building (area >= 15 m2) matched, look for small orthogonal
                # envelope with area >= 4.0 m2, length >= 2.0 m, width >= 1.5 m.
                seen_sm: set = set()
                unique_sm: List[float] = []
                for d in parsed_dims_m:
                    if d not in seen_sm:
                        seen_sm.add(d)
                        unique_sm.append(d)
                if len(unique_sm) >= 2:
                    sd = sorted(unique_sm, reverse=True)
                    for i, l_cand in enumerate(sd):
                        for w_cand in sd[i + 1:]:
                            if (
                                l_cand - w_cand > 0.4
                                and 4.0 <= l_cand * w_cand < 15.0
                                and w_cand >= 1.5
                            ):
                                length_m, width_m = l_cand, w_cand
                                break
                        if length_m is not None:
                            break

        if length_m is not None and width_m is None and detected_span is not None:
            if 4.0 <= length_m * detected_span <= 600.0:
                width_m = detected_span

        return length_m, width_m

    def extract_from_pdf(
        self,
        pdf_path: "Path | str",
        pages: Optional[Sequence[int]] = None,
        *,
        collect_item35_shadow: bool = True,
    ) -> List[ExtractedPrediction]:
        """Extract all identifiable architectural quantities from a PDF document.

        Completely decoupled from any BOQ manifests or expected benchmark values.
        Derives all quantities strictly from parsed figured dimensions, counts, and schedules.
        """
        p_path = Path(pdf_path)
        if not p_path.exists() or not p_path.is_file():
            raise FileNotFoundError(f"PDF file not found at: {p_path}")

        doc = fitz.open(str(p_path))
        target_pages = list(pages) if pages else list(range(len(doc)))
        self._reset_performance_trace(total_pages=len(target_pages))
        self._mark_performance("document_opened")

        # One extraction owns one immutable PDF snapshot. Cache native page text
        # and drawing-page classification once so later authorities do not ask
        # PyMuPDF to reparse the same content stream repeatedly.
        native_page_text: Dict[int, str] = {}
        drawing_page_flags: Dict[int, bool] = {}
        source_sha256_cache: Optional[str] = None

        def _source_sha256() -> str:
            nonlocal source_sha256_cache
            if source_sha256_cache is None:
                digest = hashlib.sha256()
                with p_path.open("rb") as source_file:
                    for chunk in iter(lambda: source_file.read(1024 * 1024), b""):
                        digest.update(chunk)
                source_sha256_cache = digest.hexdigest()
            return source_sha256_cache

        def _native_text(page_index: int) -> str:
            cached = native_page_text.get(page_index)
            if cached is None:
                cached = doc[page_index].get_text("text") or ""
                native_page_text[page_index] = cached
            return cached

        def _is_drawing_page_index(page_index: int) -> bool:
            cached = drawing_page_flags.get(page_index)
            if cached is None:
                cached = self.is_drawing_page(
                    _native_text(page_index),
                    doc[page_index],
                )
                drawing_page_flags[page_index] = bool(cached)
            return bool(cached)

        physical_floor_plan_page_flags: Dict[int, bool] = {}
        page_role_rows: Dict[int, dict] = {}
        resolved_page_titles: Optional[Dict[int, tuple[str, int]]] = None

        def _resolved_page_title_map() -> Dict[int, tuple[str, int]]:
            """Resolve source-owned drawing titles once for page scoping."""
            nonlocal resolved_page_titles
            if resolved_page_titles is None:
                resolved_page_titles = {}
                try:
                    import pb_page_title_authority as page_title_authority

                    analyses = [
                        page_title_authority.analyse_page(doc[index], index + 1)
                        for index in range(len(doc))
                    ]
                    resolved = page_title_authority.resolve_document(analyses)
                    for index, result in enumerate(resolved):
                        resolved_page_titles[index] = (
                            str(getattr(result, "title", "") or ""),
                            int(getattr(result, "confidence", 0) or 0),
                        )
                except Exception:
                    resolved_page_titles = {}
            return resolved_page_titles

        def _is_physical_floor_plan_page(page_index: int) -> bool:
            """Admit only source-classified floor-plan pages to wall topology.

            Drawing-page detection is deliberately too broad for physical wall
            authority because it includes elevations, schedules, roof/RCP,
            sections, and other vector-heavy sheets. This gate reuses the
            established page-title/page-type authority and fails closed unless
            the page is positively classified as a Floor Plan.
            """
            cached = physical_floor_plan_page_flags.get(page_index)
            if cached is None:
                page_type, confidence, evidence = "Other", 0, ""
                try:
                    from pb_page_registration_v1225 import weighted_page_type

                    title, title_confidence = _resolved_page_title_map().get(
                        page_index,
                        ("", 0),
                    )
                    if title and title_confidence > 0:
                        page_type, confidence, evidence = weighted_page_type(
                            "",
                            p_path.name,
                            title,
                        )
                        cached = page_type == "Floor Plan" and confidence >= 60
                    else:
                        page_type, confidence, evidence = weighted_page_type(
                            _native_text(page_index),
                            p_path.name,
                            "",
                        )
                        cached = page_type == "Floor Plan" and confidence >= 64
                except Exception:
                    cached = False
                    page_type, confidence, evidence = "Other", 0, ""
                physical_floor_plan_page_flags[page_index] = bool(cached)
                try:
                    from pb_cursor_raster_source_recognition_runtime import (
                        cursor_page_role_receipt,
                    )

                    page_role_rows[page_index] = cursor_page_role_receipt(
                        page_index=page_index,
                        page_type=str(page_type or "Other"),
                        confidence=int(confidence or 0),
                        evidence=str(evidence or ""),
                    )
                except Exception:
                    pass
            return bool(cached)

        _production_floor_plan_scope_by_pages: Dict[
            tuple[int, ...], Any
        ] = {}

        def _production_floor_plan_scope(page_indices):
            selected = tuple(
                sorted(
                    {
                        int(i)
                        for i in page_indices
                        if isinstance(i, int) and 0 <= int(i) < len(doc)
                    }
                )
            )
            if selected not in _production_floor_plan_scope_by_pages:
                try:
                    from pb_source_floor_plan_page_scope import (
                        classify_source_floor_plan_pages,
                    )

                    _production_floor_plan_scope_by_pages[selected] = (
                        classify_source_floor_plan_pages(
                            doc,
                            selected,
                            allow_corroborated_ocr_titles=True,
                        )
                    )
                except Exception:
                    _production_floor_plan_scope_by_pages[selected] = None
            return selected, _production_floor_plan_scope_by_pages[selected]

        def _physical_topology_pages(page_indices) -> tuple[int, ...]:
            """Admit topology pages via the proven production floor-plan scope.

            Matches closed-project handoff and customer net-wall bridge:
            corroborated OCR titles restrict outlined-vector drawing sets in
            Analyse/live extraction. Unrestricted scope keeps the positive
            Floor Plan gate. Never invents geometry or grants FIRM authority.
            """
            selected, scope = _production_floor_plan_scope(page_indices)
            topology = (
                scope.topology_page_indices() if scope is not None else None
            )
            if topology is not None:
                allowed = set(selected)
                return tuple(i for i in topology if i in allowed)
            return tuple(
                i for i in selected if _is_physical_floor_plan_page(i)
            )

        # The physical claim below owns the one canonical source-native trace
        # for every admitted floor-plan page. Do not invoke the supplementary
        # footprint/inside-face diagnostics here and then retrace during the
        # production claim. Original signed quantities remain independent.
        self.external_footprint_trace_live = {
            "status": "abstained",
            "reason_codes": ["canonical_source_trace_not_run"],
            "traces": [],
        }
        from pb_cursor_raster_source_recognition_runtime import (
            cursor_extractor_finish_scope_placeholder,
        )

        self.cursor_raster_recognition_live = cursor_extractor_finish_scope_placeholder()
        self.cursor_raster_canonical_handoff_live = {
            "status": "abstained",
            "sidecars": [],
            "mutates_canonical_walls_openings_rooms": False,
            "measurement_authorized": False,
            "commercial_publishable": False,
        }
        first_plan_pages = _physical_topology_pages(target_pages)
        if first_plan_pages:
            # Native words and drawings share the unrotated page frame.
            native_plan_bounds: dict[int, tuple[float, float, float, float]] = {}
            for plan_page in first_plan_pages:
                try:
                    frame = native_page_frame(doc[plan_page])
                except NativePageFrameUnresolved:
                    continue
                native_plan_bounds[plan_page] = (
                    0.0, 0.0, frame.native_width, frame.native_height,
                )

            # Supplementary display-only inside-face receipt. This result is
            # never accepted as the production trace or measurement parent;
            # the physical claim below still must run the canonical tracer.
            inside_face_stages: list[dict] = []
            try:
                from pb_external_footprint_inside_face_runtime import (
                    run_inside_face_footprint_runtime_stage,
                )

                for plan_page in first_plan_pages:
                    native_bounds = native_plan_bounds.get(plan_page)
                    if native_bounds is None:
                        inside_face_stages.append({
                            "status": "ABSTAINED",
                            "reason": NATIVE_PAGE_FRAME_UNRESOLVED,
                            "page_index": plan_page,
                            "measurement_authorized": False,
                            "commercial_publishable": False,
                        })
                        continue
                    page = doc[plan_page]
                    inside_face_stages.append(
                        run_inside_face_footprint_runtime_stage(
                            tuple(page.get_drawings()),
                            page_bounds_pdf_pts=native_bounds,
                            source_words=tuple(page.get_text("words")),
                            page_index=plan_page,
                            source_sha256=_source_sha256(),
                        )
                    )
            except Exception as inside_exc:
                inside_face_stages = [{
                    "status": "ABSTAINED",
                    "reason": (
                        "inside_face_runtime_exception:"
                        f"{type(inside_exc).__name__}"
                    ),
                    "measurement_authorized": False,
                    "commercial_publishable": False,
                }]
            self.external_footprint_trace_live[
                "inside_face_footprint_stages"
            ] = inside_face_stages

            # AG-01..AG-04: Door symbol legend reader (Antigravity lane).
            # Runs for every floor-plan page; results are TOPOLOGY_ONLY and
            # never issue physical openings or customer quantities.
            door_legend_stages: list[dict] = []
            try:
                from pb_ag_door_symbol_legend_reader import (
                    run_door_legend_read_stage,
                )

                for plan_page in first_plan_pages:
                    native_bounds = native_plan_bounds.get(plan_page)
                    if native_bounds is None:
                        door_legend_stages.append({
                            "status": "ABSTAINED",
                            "reason": NATIVE_PAGE_FRAME_UNRESOLVED,
                            "page_index": plan_page,
                            "physical_openings_authenticated": False,
                            "measurement_authorized": False,
                            "classification_is_not_physical_opening_authority": True,
                        })
                        continue
                    page = doc[plan_page]
                    door_legend_stages.append(
                        run_door_legend_read_stage(
                            tuple(page.get_drawings()),
                            source_words=tuple(page.get_text("words")),
                            page_bounds_pdf_pts=native_bounds,
                            page_index=plan_page,
                        )
                    )
            except Exception as door_exc:
                door_legend_stages = [{
                    "status": "ABSTAINED",
                    "reason": (
                        "door_legend_reader_exception:"
                        f"{type(door_exc).__name__}"
                    ),
                    "measurement_authorized": False,
                    "classification_is_not_physical_opening_authority": True,
                }]
            self.door_legend_read_live = {
                "status": "candidate" if any(
                    stage.get("status") != "ABSTAINED" for stage in door_legend_stages
                ) else "abstained",
                "pages": door_legend_stages,
                "physical_openings_authenticated": False,
                "measurement_authorized": False,
                "classification_is_not_physical_opening_authority": True,
            }

            # CU01–CU80: raster/vector source recognition. Review/topology only.
            # Door-legend classified marks stay CANDIDATE/ABSTAIN here; never FIRM.
            openings_by_page: dict[int, tuple] = {}
            for legend_stage in door_legend_stages:
                if not isinstance(legend_stage, dict):
                    continue
                legend_page = legend_stage.get("page_index")
                if type(legend_page) is not int:
                    continue
                openings_by_page[legend_page] = tuple(
                    mark for mark in (legend_stage.get("classified_marks") or ())
                    if isinstance(mark, dict) and str(mark.get("kind") or "").strip()
                )
            raster_stages: list[dict] = []
            try:
                from pb_cursor_raster_source_recognition_runtime import (
                    cursor_native_words_from_fitz_page,
                    native_vector_segments_from_page_drawings,
                    run_cursor_raster_recognition_stage,
                )

                for plan_page in first_plan_pages:
                    native_bounds = native_plan_bounds.get(plan_page)
                    if native_bounds is None:
                        raster_stages.append({
                            "status": "ABSTAINED",
                            "reason": NATIVE_PAGE_FRAME_UNRESOLVED,
                            "page_index": plan_page,
                            "measurement_authorized": False,
                            "commercial_publishable": False,
                        })
                        continue
                    page = doc[plan_page]
                    native_segs = native_vector_segments_from_page_drawings(
                        page.get_drawings(),
                    )
                    native_words = cursor_native_words_from_fitz_page(
                        page, page_index=plan_page,
                    )
                    if not self._page_has_large_raster(page):
                        raster_stages.append(
                            run_cursor_raster_recognition_stage(
                                png_bytes=None,
                                source_sha256=_source_sha256(),
                                page_index=plan_page,
                                native_vector_segments=native_segs,
                                native_vector_openings=openings_by_page.get(plan_page, ()),
                                source_words=native_words,
                            )
                        )
                        continue
                    try:
                        dpi = int(self._memory_bounded_ocr_dpi(page, preferred_dpi=144))
                        scale = float(dpi) / 72.0
                        pix = page.get_pixmap(
                            matrix=fitz.Matrix(scale, scale), alpha=False,
                        )
                        png = pix.tobytes("png")
                    except Exception:
                        raster_stages.append({
                            "status": "ABSTAINED",
                            "reason": "raster_page_render_unavailable",
                            "page_index": plan_page,
                            "measurement_authorized": False,
                            "commercial_publishable": False,
                        })
                        continue
                    raster_stages.append(
                        run_cursor_raster_recognition_stage(
                            png_bytes=png,
                            dpi=dpi,
                            source_sha256=_source_sha256(),
                            page_index=plan_page,
                            source_image_sha256=hashlib.sha256(png).hexdigest(),
                            matrix_abcd=(scale, 0.0, 0.0, scale),
                            native_vector_segments=native_segs,
                            native_vector_openings=openings_by_page.get(plan_page, ()),
                            source_words=native_words,
                        )
                    )
            except Exception as raster_exc:
                raster_stages = [{
                    "status": "ABSTAINED",
                    "reason": (
                        "cursor_raster_recognition_exception:"
                        f"{type(raster_exc).__name__}"
                    ),
                    "measurement_authorized": False,
                    "commercial_publishable": False,
                }]
            self.cursor_raster_recognition_live = {
                "status": (
                    "candidate"
                    if any(stage.get("status") == "CANDIDATE" for stage in raster_stages)
                    else "abstained"
                ),
                "pages": raster_stages,
                "page_roles": [],
                "foreign_decoded_page_ids": [],
                "measurement_authorized": False,
                "commercial_publishable": False,
                "official_frozen120_score_change": 0,
            }

        try:
            from pb_cursor_raster_source_recognition_runtime import (
                stamp_cursor_extractor_finish_scope_live,
            )

            stamp_cursor_extractor_finish_scope_live(self, doc, page_role_rows)
        except Exception:
            pass

        # OCR evidence is source-document scoped. Never carry cached text or
        # page-budget state across separate PDFs when an extractor instance is reused.
        self._ocr_text_by_page = {}
        self._ocr_pages_attempted = set()
        self.extraction_status = {
            "external_footprint_first_trace":
                self.external_footprint_trace_live["status"],
        }
        self.declared_floor_area_claims = []
        self.coverage_registry_summaries_live = ()
        self.coverage_family_gaps_live = {}
        # Diagnostic-only canonical metric retention. This does not authorise
        # a customer quantity or alter the original benchmark.
        self.canonical_surface_quantity_coverage_live = {
            family: {
                "status": "source_not_evaluated",
                "quantity_ids": [],
                "customer_rows_verified_here": False,
            }
            for family in ("floor_area", "ceiling_area")
        }
        _coverage_objects: list[Any] = []
        _coverage_quantities: list[Any] = []
        self.hosted_opening_shadow = {
            "status": "abstained",
            "reason": "not_collected",
            "evidence": [],
        }
        self.opening_provenance_shadow = {
            "status": "abstained",
            "reason": "not_collected",
            "physical_openings": [],
            "nodes": [],
            "edges": [],
            "resolutions": [],
            "conflicts": [],
        }
        self.opening_authority_shadow = {
            "status": "abstained",
            "reason": "not_collected",
            "openings": [],
        }
        self.item35_authority_shadow = {
            "status": "abstained",
            "reason": "not_collected",
            "commercial_count_unlocked": False,
        }
        self.ceiling_lining_live = {
            "status": "abstained",
            "reason_codes": ["not_collected"],
            "claims": [],
        }
        self.canonical_ceilings_live = {
            "status": "abstained",
            "reason_codes": ["not_collected"],
            "ceilings": [],
        }
        self.canonical_slabs_live = {
            "status": "abstained",
            "reason_codes": ["not_collected"],
            "source_pages": [],
            "slabs": [],
        }
        self.canonical_roofs_live = {
            "status": "abstained",
            "reason_codes": ["not_collected"],
            "roofs": [],
        }
        self.roof_covering_shadow = {
            "status": "abstained",
            "reason": "not_collected",
            "pitch_deg": None,
            "cross_ridge_span_m": None,
            "ridge_length_m": None,
            "slope_length_m": None,
            "roof_covering_area_m2": None,
        }
        self.structural_member_coverage_shadow = {
            "status": "abstained",
            "reason_codes": ["not_collected"],
            "registry_run_id": None,
            "physical_member_ids": [],
            "quantity_id": None,
            "object_universe_snapshot": None,
            "quantity_evidence": None,
            "coverage_registry_summary": None,
        }
        self.canonical_structural_members_live = {
            "status": "abstained",
            "reason_codes": ["not_collected"],
            "member_kind": None,
            "members": [],
        }
        self.canonical_building_live = {
            "status": "abstained",
            "reason_codes": ["not_collected"],
            "building_id": None,
            "levels": [],
            "unassigned": {},
            "object_counts": {},
            "level_assignment_complete": False,
        }

        self.physical_net_wall_live = {
            "status": "abstained",
            "reason_codes": ["not_collected"],
            "quantity_m2": None,
            "source_pages": [],
            "canonical_walls": [],
            "external_wall_ids": [],
            "evidence_ids": [],
            "quantity_id": None,
        }
        self.source_opening_callouts_live = {
            "status": "abstained",
            "reason_codes": ["not_collected"],
            "openings": [],
        }
        self.canonical_openings_live = {
            "status": "abstained",
            "reason_codes": ["not_collected"],
            "openings": [],
        }
        self.canonical_doors_live = {
            "status": "abstained",
            "reason_codes": ["not_collected"],
            "doors": [],
        }
        self.canonical_windows_live = {
            "status": "abstained",
            "reason_codes": ["not_collected"],
            "windows": [],
        }
        self.canonical_levels_live = {
            "status": "abstained",
            "reason_codes": ["not_collected"],
            "levels": [],
        }
        self.canonical_walls_live = {
            "status": "abstained",
            "reason_codes": ["not_collected"],
            "source_pages": [],
            "unresolved_wall_candidate_ids": [],
            "walls": [],
        }
        self.canonical_rooms_live = {
            "status": "abstained",
            "reason_codes": ["not_collected"],
            "source_pages": [],
            "rooms": [],
        }
        self.canonical_spaces_live = {
            "status": "abstained",
            "reason_codes": ["not_collected"],
            "spaces": [],
        }

        # ------------------------------------------------------------------
        # Cross-page pre-scan: discover drawing evidence across sheet package
        # ------------------------------------------------------------------
        _addr_kws = ("P.O. BOX", "P.O BOX", "PO BOX", "P O BOX", "TEL:", "FAX:", "EMAIL:", "BOX 100727", "BOX 9656")
        detected_span: Optional[float] = None
        # Keep secondary source components in their own original-page scope.
        # A label/width found on another sheet is not proof that it belongs to
        # this physical plan; cross-page reuse needs a separate correspondence.
        verandah_mention_pages: set[int] = set()
        verandah_width_by_page: Dict[int, float] = {}
        global_roof_pitch_deg: Optional[float] = None
        global_has_dpc = False
        global_has_dpm = False
        mesh_evidence_pages: set[int] = set()
        global_has_mesh_specification = False
        global_has_surface_bed = False
        global_level_markers: List[Any] = []  # List[LevelMarker], imported lazily below
        global_dimension_chains: List[Any] = []  # List[DimensionChain], imported lazily below
        global_explicit_floor_area_evidence: List[Any] = []  # source-only figured FLOOR AREA evidence
        global_secondary_area_support_evidence: List[Any] = []  # corroborated repeated-bay support evidence

        for p_idx in target_pages:
            if p_idx < 0 or p_idx >= len(doc):
                continue
            self._mark_performance(
                "cross_page_pre_scan_page",
                page=p_idx + 1,
                total_pages=len(target_pages),
            )
            page_obj = doc[p_idx]
            pg_txt = _native_text(p_idx)
            if not _is_drawing_page_index(p_idx):
                continue
            native_sparse = len((pg_txt or "").strip()) < 150
            if native_sparse or self._page_has_large_raster(page_obj):
                ocr_txt = self._ocr_text_for_page(page_obj, p_idx)
                if ocr_txt.strip():
                    pg_txt = f"{pg_txt}\n{ocr_txt}"
            norm_pg = re.sub(r"\s+", " ", pg_txt.lower())

            # F.26 authority correction: a printed FLOOR AREA is retained as a
            # declared source claim for reconciliation only. It is not physical
            # geometry authority and cannot by itself mint floor/slab quantities.
            from pb_explicit_floor_area_evidence import extract_explicit_floor_area_evidence
            explicit_floor_area = extract_explicit_floor_area_evidence(
                pg_txt, source_page=p_idx + 1
            )
            if explicit_floor_area is not None:
                global_explicit_floor_area_evidence.append(explicit_floor_area)
                self.declared_floor_area_claims.append(
                    {
                        "declared_floor_area_m2": explicit_floor_area.area_m2,
                        "declared_floor_area_source_pages": list(explicit_floor_area.source_pages),
                        "declared_floor_area_raw_evidence": list(explicit_floor_area.raw_evidence),
                        "declared_floor_area_binding": explicit_floor_area.binding,
                        "declared_floor_area_role": explicit_floor_area.authority,
                    }
                )
                self.extraction_status["declared_floor_area"] = (
                    "evidence_present_reconciliation_only"
                )

            # An unfigured secondary space on this *same* page must remain
            # an explicit partial component rather than a borrowed width.
            page_has_verandah_mention = any(
                k in norm_pg for k in ("verandah", "veranda")
            )
            if page_has_verandah_mention:
                verandah_mention_pages.add(p_idx + 1)

            # Only record verandah width if an explicit dimension is figured in text.
            # F.23: prefer same-viewport, adjacency-validated spatial evidence
            # (a real dimension chain bound to the same F.07-resolved
            # floor-plan viewport as the label itself) over the page-wide
            # sentence regex below -- the regex is purely additive as a
            # fallback for wording this stricter resolver does not (yet)
            # anchor to a viewport, never a replacement for it.
            if page_has_verandah_mention:
                from pb_secondary_footprint_evidence import (
                    resolve_secondary_footprint_width_m,
                )

                spatial_evidence = resolve_secondary_footprint_width_m(
                    doc[p_idx], page_num=p_idx + 1
                )
                from pb_gpt1_page_secondary_width_authority import (
                    bind_page_secondary_width,
                )

                # Exact original-page witnesses must agree: do not borrow a
                # dimension from another drawing or select the first of two
                # contradicting printed widths. A conflicting annotation
                # leaves this component partial and blocks total-area issue.
                _page_width = bind_page_secondary_width(
                    pg_txt,
                    spatial_evidence.width_m if spatial_evidence is not None else None,
                )
                if _page_width.width_m is not None:
                    verandah_width_by_page[p_idx + 1] = _page_width.width_m

            # Roof pitch angle: only if explicitly specified
            if global_roof_pitch_deg is None:
                pm = re.search(r"(\d+(?:\.\d+)?)\s*(?:deg|degree)\b.*?pitch", norm_pg)
                if pm:
                    global_roof_pitch_deg = float(pm.group(1))

            # Material specification mentions
            if self._has_dpc_specification(pg_txt):
                global_has_dpc = True
            if self._has_dpm_specification(norm_pg):
                global_has_dpm = True
            if "mesh a142" in norm_pg or "b.r.c" in norm_pg or "a142" in norm_pg:
                # Mesh reinforcement is component-specific structural evidence.
                # Keep exact source-page lineage, and only allow package-wide
                # cross-sheet use when the wording appears in a general drawing/
                # section specification context. Local foundation/slab/detail
                # callouts must not silently bind to an unrelated floor envelope.
                mesh_evidence_pages.add(p_idx + 1)
                local_mesh_detail_context = any(
                    marker in norm_pg
                    for marker in (
                        "foundation plan",
                        "foundation layout",
                        "slab detail",
                        "slab details",
                        "rc detail",
                        "r.c. detail",
                        "reinforcement detail",
                        "structural detail",
                    )
                )
                if not local_mesh_detail_context:
                    global_has_mesh_specification = True
            if self._has_surface_bed_specification(norm_pg):
                global_has_surface_bed = True

            # Cross-sectional building span from structural sections
            c_lines = [ln for ln in pg_txt.splitlines() if not any(k in ln.upper() for k in _addr_kws)]
            c_txt = "\n".join(c_lines)
            for maj, minr in re.findall(r"\b(\d{1,2})[,.]?(\d{3})\b", c_txt):
                v = round(float(maj) + float(minr) / 1000.0, 3)
                if 7.0 <= v <= 14.0 and any(k in norm_pg for k in ("section", "span", "truss", "layout")):
                    detected_span = v
                    break

            # Roof/floor level datum annotations (Phase F.14): real figured
            # evidence of wall/room height, when a section or elevation
            # sheet carries one -- see pb_level_datum_extraction.
            from pb_level_datum_extraction import find_level_markers
            global_level_markers.extend(find_level_markers(pg_txt, source_page=p_idx + 1))

            # Spatially-reconstructed dimension chains (Phase F.15): real
            # figured wall-thickness evidence, when the drawing's own
            # dimension strings carry a genuine wall-span-wall bracket --
            # see pb_dimension_chain_evidence_extractor.
            from pb_dimension_chain_evidence_extractor import extract_dimension_chains_from_page
            page_dimension_chains = extract_dimension_chains_from_page(
                doc[p_idx], page_num=p_idx + 1, view_id=f"page_{p_idx + 1}"
            )
            global_dimension_chains.extend(page_dimension_chains)

            # F.29: count supports to a named secondary area only when two
            # independent repeated-bay chains corroborate one another and
            # spatially bind both the area label and an explicit support spec.
            from pb_secondary_area_support_evidence import (
                extract_secondary_area_support_evidence_from_page,
            )
            secondary_support_evidence = extract_secondary_area_support_evidence_from_page(
                doc[p_idx],
                source_page=p_idx + 1,
                dimension_chains=page_dimension_chains,
            )
            if secondary_support_evidence is not None:
                global_secondary_area_support_evidence.append(secondary_support_evidence)

        self._mark_performance("cross_page_pre_scan_complete")

        # Resolve wall height strictly from real level-datum evidence when
        # present; otherwise this stays None and every wall-height use below
        # falls back to self.default_ceiling_height_m exactly as before --
        # additive only, never a regression on a project with no such evidence.
        from pb_dimension_graph_constraint_engine import ConstraintStatus, resolve_wall_height
        global_resolved_wall_height_m: Optional[float] = None
        if global_level_markers:
            height_res = resolve_wall_height(global_level_markers, scope_id=None)
            if height_res.status == ConstraintStatus.FULLY_CONSTRAINED.value:
                global_resolved_wall_height_m = height_res.clear_height_m

        # Resolve wall thickness strictly from corroborated (>=2 independent
        # chains agreeing) dimension-chain evidence; stays None otherwise,
        # in which case internal-face-area predictions below fall back to
        # their existing external-area-proxy behaviour unchanged.
        from pb_dimension_chain_evidence_extractor import resolve_corroborated_wall_thickness_m
        global_resolved_wall_thickness_m: Optional[float] = resolve_corroborated_wall_thickness_m(global_dimension_chains)

        # Resolve repeated declared values only for reconciliation metadata.
        # Agreement does not bind the claim to geometry or promote quantity
        # authority; disagreement remains visible in declared_floor_area_claims.
        from pb_explicit_floor_area_evidence import resolve_explicit_floor_area_evidence
        global_resolved_explicit_floor_area = resolve_explicit_floor_area_evidence(
            global_explicit_floor_area_evidence
        )

        from pb_secondary_area_support_evidence import (
            resolve_document_secondary_area_support_evidence,
        )
        global_resolved_secondary_support = resolve_document_secondary_area_support_evidence(
            global_secondary_area_support_evidence
        )

        pred_dict: Dict[str, ExtractedPrediction] = {}

        if global_resolved_secondary_support is not None:
            # Structural support quantity is live only after the producer-owned
            # physical-member authority resolves the complete source-visible
            # instance row. Corroborated text/dimension arithmetic may remain
            # useful evidence, but it cannot itself mint physical members.
            from hashlib import sha256

            from pb_migration_contracts import EvidenceResolutionStatus
            from pb_secondary_support_structural_member_adapter import (
                build_secondary_support_structural_member_authority,
            )

            support_page = global_resolved_secondary_support.source_pages[0]
            support_view_id = f"page_{support_page}"
            digest = sha256()
            with p_path.open("rb") as source_file:
                for chunk in iter(lambda: source_file.read(1024 * 1024), b""):
                    digest.update(chunk)
            structural_source_sha256 = digest.hexdigest()

            structural_support = build_secondary_support_structural_member_authority(
                evidence=global_resolved_secondary_support,
                document_id=f"pdf-sha256:{structural_source_sha256}",
                revision_id=f"source:{structural_source_sha256}",
                source_sha256=structural_source_sha256,
                snapshot_id=f"source:{structural_source_sha256}",
                decision_scope_id=(
                    f"secondary-area:{global_resolved_secondary_support.zone_type}:"
                    f"page:{support_page}"
                ),
                view_id=support_view_id,
                # The physical-symbol evidence producer accepts a row only when
                # the complete N+1 universe is present, uniquely matched and
                # unambiguous on one source page.
                view_complete=(
                    global_resolved_secondary_support.evidence_mode == "physical_symbol"
                    and bool(global_resolved_secondary_support.support_symbol_ids)
                ),
            ).resolution

            from pb_live_canonical_structural_member_projection import (
                project_structural_member_resolution,
            )

            structural_projection = project_structural_member_resolution(
                structural_support
            )
            _coverage_objects.extend(structural_projection.objects)
            canonical_structural_member_objects = [
                member.to_dict()
                for member in structural_projection.objects
            ]
            self.canonical_structural_members_live = {
                "status": (
                    "corroborated"
                    if canonical_structural_member_objects
                    else "abstained"
                ),
                "reason_codes": list(structural_projection.reason_codes),
                "member_kind": structural_support.selector.member_kind,
                "members": canonical_structural_member_objects,
            }

            # Review-only fabrication extraction from the existing physical census.
            # Never changes issued quantities or substitutes bbox length for a cut.
            try:
                from dataclasses import asdict
                from pb_structural_authorized_procurement import resolve_fabrication_lengths
                from pb_structural_member_procurement_bridge import reconcile_member_lengths
                cuts, missing = reconcile_member_lengths(
                    structural_support, resolve_fabrication_lengths(structural_support)
                )
                self.canonical_structural_members_live["fabrication_review"] = {
                    "cuts": [asdict(cut) for cut in cuts],
                    "missing_lengths": list(missing),
                    "member_scope": structural_support.selector.decision_scope_id,
                    "source_sha256": structural_support.selector.source_sha256,
                    "snapshot_id": structural_support.selector.snapshot_id,
                    "geometry_provider_status": "not_available_for_secondary_support_scope",
                    "commercial_projection_allowed": False,
                }
            except Exception:
                self.canonical_structural_members_live["fabrication_review"] = {
                    "status": "abstained",
                    "reason": "fabrication_review_unavailable",
                    "commercial_projection_allowed": False,
                }

            # Structural coverage SHADOW only. It reissues the already-resolved
            # producer-owned member universe and quantity trace. Failure here is
            # diagnostic only and must never change live prediction publication.
            try:
                from pb_structural_member_coverage_shadow import (
                    collect_structural_member_coverage_shadow,
                )

                self.structural_member_coverage_shadow = (
                    collect_structural_member_coverage_shadow(
                        structural_support,
                        registry_run_id=(
                            f"extractor-structural:{structural_source_sha256}"
                        ),
                        quantity_evidence_sink=_coverage_quantities.append,
                    )
                )
            except Exception:
                self.structural_member_coverage_shadow = {
                    "status": "abstained",
                    "reason_codes": ["shadow_collection_failed"],
                    "registry_run_id": None,
                    "physical_member_ids": [],
                    "quantity_id": None,
                    "object_universe_snapshot": None,
                    "quantity_evidence": None,
                    "coverage_registry_summary": None,
                }

            if (
                global_resolved_secondary_support.zone_type == "verandah"
                and structural_support.status is EvidenceResolutionStatus.CORROBORATED
                and structural_support.quantity is not None
            ):
                support_sheet_no = self.extract_sheet_number(
                    _native_text(support_page - 1), support_page
                )
                pred_dict["verandah_pillars"] = ExtractedPrediction(
                    tag="verandah_pillars",
                    trade_type="structure",
                    description=(
                        "Verandah physical supports from "
                        f"{global_resolved_secondary_support.bay_count} corroborated "
                        "repeated bay spans"
                    ),
                    quantity=float(structural_support.quantity),
                    unit="NO",
                    confidence=global_resolved_secondary_support.confidence,
                    source_page=support_page,
                    sheet_number=support_sheet_no,
                    metadata={
                        "derivation": "physical_structural_member_authority",
                        "structural_member_status": structural_support.status.value,
                        "physical_member_ids": [
                            member.physical_member_id
                            for member in structural_support.members
                        ],
                        "canonical_structural_member_ids": [
                            member["canonical_structural_member_id"]
                            for member in canonical_structural_member_objects
                        ],
                        "canonical_structural_member_objects": (
                            canonical_structural_member_objects
                        ),
                        "source_sha256": structural_source_sha256,
                        "zone_type": global_resolved_secondary_support.zone_type,
                        "support_kind": global_resolved_secondary_support.support_kind,
                        "evidence_mode": global_resolved_secondary_support.evidence_mode,
                        "support_symbol_ids": list(
                            global_resolved_secondary_support.support_symbol_ids
                        ),
                        "bay_count": global_resolved_secondary_support.bay_count,
                        "bay_spans_m": list(
                            global_resolved_secondary_support.bay_spans_m
                        ),
                        "source_pages": list(
                            global_resolved_secondary_support.source_pages
                        ),
                        "chain_ids": list(
                            global_resolved_secondary_support.chain_ids
                        ),
                        "zone_text": global_resolved_secondary_support.zone_text,
                        "support_text": global_resolved_secondary_support.support_text,
                    },
                )

        self._mark_performance("main_page_analysis_start")
        for pno in target_pages:
            if pno < 0 or pno >= len(doc):
                continue

            self._mark_performance(
                "main_page_analysis_page",
                page=pno + 1,
                total_pages=len(target_pages),
            )
            page = doc[pno]
            page_text = _native_text(pno)

            if not _is_drawing_page_index(pno):
                continue

            sheet_no = self.extract_sheet_number(page_text, pno + 1)
            page_num = pno + 1

            clean_lines = [ln for ln in page_text.splitlines() if not any(k in ln.upper() for k in _addr_kws)]
            clean_page_text = "\n".join(clean_lines)
            pt_lower = page_text.lower()
            pt_norm = re.sub(r"\s+", " ", pt_lower)

            # ------------------------------------------------------------------
            # 1. Figured Room Dimensions & Derived Wall/Floor Geometries
            # ------------------------------------------------------------------
            filtered_lines = [
                ln for ln in clean_page_text.splitlines()
                if not re.search(r"version\s*\d+[\.\d]+", ln, re.I)
                and not re.search(r"GSPublisher", ln, re.I)
            ]
            filtered_page_text = "\n".join(filtered_lines)

            parsed_dims_m: List[float] = []
            for major, minor in re.findall(r"\b(\d{1,2})[,.]?(\d{3})\b", filtered_page_text):
                val = float(major) + float(minor) / 1000.0
                if 2.0 <= val <= 35.0:
                    parsed_dims_m.append(round(val, 3))

            # Structural bay arithmetic is evidence only. It cannot mint live
            # physical-member quantity. Structural support counts must flow
            # through StructuralMemberAuthority from source-owned physical
            # observations (for example the live verandah-support bridge).
            if any(k in pt_norm for k in (
                "pillars to", "pillar to", "columns to", "column to",
                "piers to", "pier to", "posts to", "post to",
                "chs pillar", "chs column", "rhs column", "shs column",
                "masonry pier", "concrete column", "concrete pillar", "steel column",
            )):
                from pb_structural_bay_pillar_count import find_uniform_bay_runs

                bay_runs = find_uniform_bay_runs(parsed_dims_m)
                if len(bay_runs) == 1:
                    self.extraction_status["structural_bay_support"] = (
                        "evidence_present_unresolved_physical_members"
                    )

            is_elevation_page = any(k in pt_lower for k in ("elevation e-", "elevation\ne-", "elev e-")) and not any(
                k in pt_lower for k in ("ground floor plan", "floor plan", "layout plan")
            )

            # F.30 authority correction: dimension/viewport evidence may establish
            # physical plan axes; a printed declared area may not select between
            # competing length/width pairs. Declared area is reconciled only AFTER
            # an envelope has been independently selected.
            page_declared_floor_area = (
                global_resolved_explicit_floor_area
                if global_resolved_explicit_floor_area is not None
                and page_num in global_resolved_explicit_floor_area.source_pages
                else None
            )
            resolved_verandah_width_for_page = verandah_width_by_page.get(page_num)
            floor_plan_dims_m: Optional[List[float]] = None
            if not is_elevation_page:
                try:
                    from pb_wall_hatch_perimeter_correction import _floor_plan_viewport_bbox

                    fp_box = _floor_plan_viewport_bbox(page)
                    if fp_box is not None:
                        fp_rect = fitz.Rect(fp_box)
                        blocks = page.get_text("blocks")
                        scoped_dims: List[float] = []
                        for b in blocks:
                            r = fitz.Rect(b[:4])
                            center = fitz.Point((r.x0 + r.x1) / 2.0, (r.y0 + r.y1) / 2.0)
                            if center in fp_rect:
                                txt = b[4].strip()
                                for major, minor in re.findall(r"\b(\d{1,2})[,.]?(\d{3})\b", txt):
                                    val = float(major) + float(minor) / 1000.0
                                    if 2.0 <= val <= 35.0:
                                        scoped_dims.append(round(val, 3))
                        if len(scoped_dims) >= 2:
                            floor_plan_dims_m = scoped_dims
                except Exception:
                    floor_plan_dims_m = None

            length_m, width_m = None, None
            if floor_plan_dims_m is not None:
                length_m, width_m = self._detect_outer_envelope(
                    floor_plan_dims_m, detected_span, is_elevation_page
                )

            if length_m is None or width_m is None:
                length_m, width_m = self._detect_outer_envelope(
                    parsed_dims_m, detected_span, is_elevation_page
                )
            if length_m is not None and width_m is not None:
                from pb_multi_space_footprint_geometry import MultiSpaceFootprintBuilder

                builder = MultiSpaceFootprintBuilder()
                builder.add_main_room(
                    length_m=length_m,
                    width_m=width_m,
                    label=f"Main Building Envelope ({length_m}m x {width_m}m)",
                    source_page=page_num,
                )

                if page_num in verandah_mention_pages:
                    builder.add_verandah(
                        length_m=length_m,
                        width_m=resolved_verandah_width_for_page,
                        adjacency="front",
                        label="Verandah",
                        source_page=page_num,
                    )

                footprint_res = builder.build()
                derived_footprint_area_m2 = footprint_res.gross_floor_area_m2
                declared_floor_area_for_page = page_declared_floor_area
                # Physical bed/floor quantities remain geometry-derived. A
                # declared aggregate is only reconciled against this result.
                structural_bed_area_m2 = derived_footprint_area_m2
                total_floor_screed = structural_bed_area_m2
                declared_area_reconciliation = None
                if declared_floor_area_for_page is not None:
                    from pb_orthogonal_envelope_evidence import (
                        reconcile_orthogonal_envelope_against_declared_area,
                    )

                    declared_area_reconciliation = (
                        reconcile_orthogonal_envelope_against_declared_area(
                            length_m=length_m,
                            width_m=width_m,
                            declared_floor_area_m2=declared_floor_area_for_page.area_m2,
                            secondary_width_m=resolved_verandah_width_for_page,
                        )
                    )

                # F.22: an enclosed main room's floor finish is measured to
                # the clear wall faces when wall thickness is independently
                # corroborated. Evidenced open verandahs remain at their full
                # component area. Unsupported/partial compound geometry fails
                # closed in the helper and leaves the existing footprint basis
                # unchanged. Structural slab/DPM/mesh area is preserved
                # separately below.
                floor_finish_geometry = None
                if global_resolved_wall_thickness_m is not None:
                    from pb_component_floor_finish_geometry import (
                        derive_component_aware_floor_finish_area,
                    )

                    floor_finish_geometry = derive_component_aware_floor_finish_area(
                        footprint_res,
                        global_resolved_wall_thickness_m,
                    )
                    if floor_finish_geometry is not None:
                        total_floor_screed = floor_finish_geometry.floor_finish_area_m2

                perimeter_m = round(2 * (length_m + width_m), 2)

                # F.32: a naive rectangular perimeter counts every side as
                # solid, which overstates wall length when the drawing's own
                # vector hatch geometry shows part of a side is genuinely
                # open (e.g. a verandah front). This only ever SUBTRACTS a
                # length that is independently confirmed open by both (a)
                # the absence of a masonry hatch signature AND (b) a named
                # open/semi-open space label (verandah/porch/etc.) sitting
                # outward of that specific edge -- hatch absence alone is
                # never sufficient, since some walls on some drawings are
                # genuinely solid without a continuous hatch signature (see
                # module docstring). Fails closed to the unchanged naive
                # perimeter on any ambiguity, missing evidence, or error.
                hatch_confirmed_open_length_m = None
                try:
                    from pb_hatch_detection_v160 import detect_hatch_patterns
                    from pb_wall_hatch_perimeter_correction import (
                        resolve_hatch_confirmed_open_length_m,
                    )

                    _, _hatch_clusters, _ = detect_hatch_patterns(
                        page, scale_info=None, words=None
                    )
                    _correction = resolve_hatch_confirmed_open_length_m(
                        _hatch_clusters, length_m=length_m, width_m=width_m, page=page
                    )
                    if _correction.status == "corrected" and _correction.open_length_m > 0:
                        hatch_confirmed_open_length_m = _correction.open_length_m
                        perimeter_m = round(
                            max(0.0, perimeter_m - hatch_confirmed_open_length_m), 2
                        )
                except Exception:
                    hatch_confirmed_open_length_m = None

                existing_area = pred_dict.get("floor_screed")
                current_best_area = existing_area.quantity if existing_area else 0.0
                page_has_plan_footprint_authority = self._has_plan_footprint_context(page_text)
                # Preserve the legacy source-neutral diagnostic estimates for
                # incomplete plans (including independently evidenced DPC);
                # never mislabel a partial footprint as commercially closed.
                # A real FIRM issuer still needs complete source/physical
                # floor correspondence, independent metric proof and material.
                from pb_multi_space_footprint_geometry import FootprintStatus

                # A figured secondary depth is not an authenticated
                # FULL-LENGTH frontage. The legacy builder synthesizes the
                # entire 'front' strip from the main rectangle. Its quantity
                # remains diagnostic; no source-complete floor can be sealed
                # until the secondary span, edge and polygon are corroborated.
                secondary_span_source_owned = (
                    page_num not in verandah_mention_pages
                )
                compound_area_complete = (
                    footprint_res.status == FootprintStatus.CONFIRMED.value
                    and not footprint_res.missing_components
                    and secondary_span_source_owned
                    and math.isfinite(structural_bed_area_m2)
                    and structural_bed_area_m2 > 0.0
                )
                # Legacy output retains one envelope per document. A larger
                # *incomplete* compound cannot displace a smaller complete
                # footprint simply because its partial arithmetic is bigger.
                # Equally, a subsequently proved complete physical envelope
                # must replace an older incomplete estimate even when its m²
                # is smaller. With equal proof status retain the established
                # largest-area behaviour. FIRM floor/finish source issuers
                # remain separate and require their own physical source scope.
                previous_complete = (
                    existing_area is not None
                    and (existing_area.metadata or {}).get(
                        "commercial_area_authorized"
                    ) is True
                )
                should_replace_area = page_has_plan_footprint_authority and (
                    existing_area is None
                    or (compound_area_complete and not previous_complete)
                    or (
                        compound_area_complete == previous_complete
                        and (total_floor_screed > current_best_area or current_best_area == 0)
                    )
                )

                if should_replace_area:
                    if (
                        resolved_verandah_width_for_page is not None
                        and resolved_verandah_width_for_page > 0
                    ):
                        desc_flr = (
                            f"Floor screed ({length_m}m x {width_m}m envelope + "
                            f"{length_m}m x {resolved_verandah_width_for_page}m verandah)"
                        )
                    else:
                        desc_flr = f"Floor screed ({length_m}m x {width_m}m envelope)"

                    if floor_finish_geometry is not None:
                        desc_flr = (
                            "Floor screed / finish ("
                            f"{floor_finish_geometry.main_clear_area_m2} m2 clear enclosed main space"
                            f" + {floor_finish_geometry.open_verandah_area_m2} m2 evidenced verandah)"
                        )

                    # External wall area: derived deterministically from perimeter * height.
                    # Opening deductions are only applied when openings are actually parsed.
                    # Height prefers real figured level-datum evidence (Phase F.14,
                    # e.g. a section/elevation's Roof Level + Floor Level annotations)
                    # over the convenience default; the default is only ever used when
                    # no such evidence resolved on this document.
                    height_is_genuine_evidence = global_resolved_wall_height_m is not None
                    effective_wall_height_m = (
                        global_resolved_wall_height_m
                        if height_is_genuine_evidence
                        else self.default_ceiling_height_m
                    )
                    gross_wall_area = round(perimeter_m * effective_wall_height_m, 2)

                    pred_dict["floor_screed"] = ExtractedPrediction(
                        tag="floor_screed",
                        trade_type="finishes",
                        description=desc_flr,
                        quantity=total_floor_screed,
                        unit="SM",
                        confidence=0.92 if compound_area_complete else 0.45,
                        source_page=page_num,
                        sheet_number=sheet_no,
                        dimensions=[length_m, width_m],
                        metadata={
                            "commercial_area_authorized": compound_area_complete,
                            "secondary_span_source_owned": secondary_span_source_owned,
                            "original_source_compound_complete": compound_area_complete,
                            "component_areas": footprint_res.component_areas,
                            "gross_floor_area_m2": footprint_res.gross_floor_area_m2,
                            "dpm_area_m2": footprint_res.dpm_area_m2,
                            "mesh_area_m2": footprint_res.mesh_area_m2,
                            "external_perimeter_m": footprint_res.external_perimeter_m,
                            "enclosed_wall_perimeter_m": perimeter_m,
                            "shared_edge_length_m": footprint_res.shared_edge_length_m,
                            "footprint_status": footprint_res.status,
                            "missing_components": footprint_res.missing_components,
                            "structural_bed_area_m2": structural_bed_area_m2,
                            "derived_footprint_area_m2": derived_footprint_area_m2,
                            **(
                                {
                                    "declared_floor_area_m2": declared_floor_area_for_page.area_m2,
                                    "declared_floor_area_source_pages": list(
                                        declared_floor_area_for_page.source_pages
                                    ),
                                    "declared_floor_area_raw_evidence": list(
                                        declared_floor_area_for_page.raw_evidence
                                    ),
                                    "declared_floor_area_binding": declared_floor_area_for_page.binding,
                                    "declared_floor_area_role": declared_floor_area_for_page.authority,
                                    **(
                                        {
                                            "declared_floor_area_reconciliation_status": declared_area_reconciliation.status,
                                            "declared_floor_area_reconstructed_m2": declared_area_reconciliation.reconstructed_area_m2,
                                            "declared_floor_area_delta_m2": declared_area_reconciliation.delta_m2,
                                            "declared_floor_area_relative_error": declared_area_reconciliation.relative_error,
                                        }
                                        if declared_area_reconciliation is not None
                                        else {}
                                    ),
                                }
                                if declared_floor_area_for_page is not None
                                else {}
                            ),
                            **(
                                {
                                    "floor_finish_area_derivation": "component_clear_main_plus_evidenced_verandah",
                                    "wall_thickness_m": floor_finish_geometry.wall_thickness_m,
                                    "main_clear_floor_area_m2": floor_finish_geometry.main_clear_area_m2,
                                    "open_verandah_floor_area_m2": floor_finish_geometry.open_verandah_area_m2,
                                    "component_finish_areas_m2": floor_finish_geometry.component_finish_areas_m2,
                                    "main_clear_dimensions_m": [
                                        floor_finish_geometry.main_clear_length_m,
                                        floor_finish_geometry.main_clear_width_m,
                                    ],
                                }
                                if floor_finish_geometry is not None
                                else {}
                            ),
                        },
                    )

                    # --------------------------------------------------------
                    # F.21: Generic reinforced-floor-slab classification and
                    # geometry binding. Emits `reinforced_floor_slab` only
                    # when a recognized slab annotation spatially binds --
                    # via its own real PDF word position, never page-wide
                    # keyword presence -- to this page's already-confirmed
                    # footprint envelope, with a corroborated thickness and
                    # no conflicting evidence. Reuses the exact same
                    # authoritative footprint (footprint_res /
                    # structural_bed_area_m2) already relied on for
                    # floor_screed/DPM/mesh above -- never a second,
                    # disconnected geometry pipeline. See
                    # pb_slab_classification_geometry.py for the full
                    # resolution engine and its documented scope limits.
                    # --------------------------------------------------------
                    from pb_multi_space_footprint_geometry import FootprintStatus

                    if (
                        "reinforced_floor_slab" not in pred_dict
                        and footprint_res.status == FootprintStatus.CONFIRMED.value
                        and not footprint_res.missing_components
                    ):
                        from pb_slab_classification_geometry import (
                            CandidateBoundary,
                            SlabResolutionState,
                            dimension_word_bbox_envelope,
                            resolve_slabs_from_page,
                        )

                        slab_spatial_envelope = dimension_word_bbox_envelope(page)
                        if slab_spatial_envelope is not None:
                            slab_boundary = CandidateBoundary(
                                boundary_id=f"footprint_p{page_num}",
                                polygon=[
                                    (0.0, 0.0),
                                    (length_m, 0.0),
                                    (length_m, width_m),
                                    (0.0, width_m),
                                ],
                                area_m2=structural_bed_area_m2,
                                source_page=page_num,
                                units_authoritative=True,
                                spatial_envelope=slab_spatial_envelope,
                            )
                            slab_entities = resolve_slabs_from_page(
                                page, [slab_boundary], source_page=page_num
                            )
                            resolved_slabs = [
                                e
                                for e in slab_entities
                                if e.resolution_state == SlabResolutionState.RESOLVED.value
                                and e.area_m2 is not None
                            ]
                            if len(resolved_slabs) == 1:
                                slab = resolved_slabs[0]
                                from pb_live_canonical_slab_projection import (
                                    project_resolved_slab_entity,
                                )

                                slab_source_sha256 = _source_sha256()
                                slab_projection = project_resolved_slab_entity(
                                    slab=slab,
                                    boundary=slab_boundary,
                                    document_id=f"pdf-sha256:{slab_source_sha256}",
                                    revision_id=f"source:{slab_source_sha256}",
                                    source_sha256=slab_source_sha256,
                                    snapshot_id=f"source:{slab_source_sha256}",
                                )
                                canonical_slab_payload = None
                                if slab_projection.object is not None:
                                    _coverage_objects.append(slab_projection.object)
                                    canonical_slab_payload = (
                                        slab_projection.object.to_dict()
                                    )
                                    existing_slabs = list(
                                        self.canonical_slabs_live.get(
                                            "slabs",
                                            [],
                                        )
                                    )
                                    if not any(
                                        existing.get("canonical_slab_id")
                                        == canonical_slab_payload[
                                            "canonical_slab_id"
                                        ]
                                        for existing in existing_slabs
                                    ):
                                        existing_slabs.append(
                                            canonical_slab_payload
                                        )
                                    source_pages = sorted(
                                        {
                                            int(existing.get("source_page"))
                                            for existing in existing_slabs
                                            if existing.get("source_page")
                                            is not None
                                        }
                                    )
                                    self.canonical_slabs_live = {
                                        "status": "corroborated",
                                        "reason_codes": list(
                                            slab_projection.reason_codes
                                        ),
                                        "source_pages": source_pages,
                                        "slabs": existing_slabs,
                                    }

                                pred_dict["reinforced_floor_slab"] = ExtractedPrediction(
                                    tag="reinforced_floor_slab",
                                    trade_type="structure",
                                    description=(
                                        f"Reinforced concrete floor slab "
                                        f"({slab.slab_type}, {slab.thickness_mm}mm thick)"
                                    ),
                                    quantity=slab.area_m2,
                                    unit="SM",
                                    confidence=0.75,
                                    source_page=page_num,
                                    sheet_number=sheet_no,
                                    dimensions=[length_m, width_m],
                                    metadata={
                                        "slab_id": slab.slab_id,
                                        "slab_type": slab.slab_type,
                                        "thickness_mm": slab.thickness_mm,
                                        "reinforcement": [
                                            asdict(r) for r in slab.reinforcement
                                        ],
                                        "boundary_id": slab_boundary.boundary_id,
                                        "resolution_state": slab.resolution_state,
                                        "provenance": slab.provenance,
                                        "canonical_slab_id": (
                                            canonical_slab_payload[
                                                "canonical_slab_id"
                                            ]
                                            if canonical_slab_payload
                                            is not None
                                            else None
                                        ),
                                        "canonical_slab_object": (
                                            canonical_slab_payload
                                        ),
                                    },
                                )

                    height_desc = (
                        f"{effective_wall_height_m}m height (resolved from Roof/Floor "
                        f"level datum evidence)"
                        if height_is_genuine_evidence
                        else f"{effective_wall_height_m}m height (no level-datum evidence "
                        f"found; assumed default -- provisional, not a firm measurement)"
                    )
                    # Known authority/safety debt (F.23A): this default-height
                    # fallback still exists -- a genuinely unresolved height
                    # is not replaced with a real measurement, only with a
                    # clearly-flagged, low-confidence assumption. Investigated
                    # directly against both real diagnostic project PDFs for
                    # stronger generic vertical evidence (explicit floor-to-
                    # ceiling dimensions, wall-plate/eaves/beam/lintel datums,
                    # section dimension chains, ceiling/floor level
                    # annotations) beyond what F.14's level-datum parser
                    # already recognizes: comprehensive keyword search across
                    # every page of both documents, plus a spatial check for
                    # a genuine vertical (column-oriented) dimension chain
                    # near the elevation/section views, found nothing further
                    # in either document. Where no such evidence exists, this
                    # fallback is demoted (never invented a different guessed
                    # height) so a downstream commercial consumer gating on
                    # confidence or wall_height_authority cannot mistake an
                    # assumption for a firm, evidence-based quantity.
                    from pb_geometry_takeoff_model import MeasurementAuthorityType
                    wall_height_authority = (
                        MeasurementAuthorityType.DOCUMENTED_DIMENSION.value
                        if height_is_genuine_evidence
                        else MeasurementAuthorityType.PROVISIONAL.value
                    )
                    pred_dict["perimeter_walling"] = ExtractedPrediction(
                        tag="perimeter_walling",
                        trade_type="walls",
                        description=f"Perimeter walling (2x({length_m}+{width_m})m perimeter at {height_desc})",
                        quantity=gross_wall_area,
                        unit="SM",
                        confidence=0.93 if height_is_genuine_evidence else 0.6,
                        source_page=page_num,
                        sheet_number=sheet_no,
                        dimensions=[perimeter_m, effective_wall_height_m],
                        metadata={
                            "external_perimeter_m": footprint_res.external_perimeter_m,
                            "enclosed_wall_perimeter_m": perimeter_m,
                            "shared_edge_length_m": footprint_res.shared_edge_length_m,
                            "footprint_status": footprint_res.status,
                            "wall_height_source": (
                                "resolved_level_datum_evidence"
                                if height_is_genuine_evidence
                                else "default_ceiling_height_assumption"
                            ),
                            "wall_height_authority": wall_height_authority,
                            **(
                                {
                                    "hatch_confirmed_open_length_m": hatch_confirmed_open_length_m,
                                    "perimeter_reduction_reason": (
                                        "vector hatch evidence confirms part of the naive "
                                        "rectangular perimeter is open, corroborated by a "
                                        "named open/semi-open space label"
                                    ),
                                }
                                if hatch_confirmed_open_length_m is not None
                                else {}
                            ),
                        },
                    )

                    # Gable walling: ONLY emitted if roof pitch or gable height was parsed from drawing
                    if global_roof_pitch_deg is not None and global_roof_pitch_deg > 0:
                        pitch_rad = math.radians(global_roof_pitch_deg)
                        gable_h = (width_m / 2.0) * math.tan(pitch_rad)
                        # Two triangular gable ends: 2 * (1/2 * W * h) = W * h
                        gable_area = round(width_m * gable_h, 2)
                        pred_dict["gable_walling"] = ExtractedPrediction(
                            tag="gable_walling",
                            trade_type="walls",
                            description=f"Gable walling (2 ends x {width_m}m wide at {global_roof_pitch_deg} deg pitch)",
                            quantity=gable_area,
                            unit="SM",
                            confidence=0.85,
                            source_page=page_num,
                            sheet_number=sheet_no,
                            dimensions=[width_m, round(gable_h, 2)],
                        )

            # Finishes require the physical floor and the wall they cover to
            # belong to THIS source page. pred_dict is document-scoped; on
            # another elevation, RCP or smaller floor plan it may still hold
            # the previously selected largest envelope. A keyword on that
            # other sheet is not a source-owned room-to-finish correspondence.
            # Preserve the original plan-page finish logic unchanged.
            if (
                "floor_screed" in pred_dict
                and "perimeter_walling" in pred_dict
                and pred_dict["floor_screed"].source_page == page_num
                and pred_dict["perimeter_walling"].source_page == page_num
            ):
                cur_wall = pred_dict["perimeter_walling"].quantity
                cur_perim = pred_dict["perimeter_walling"].dimensions[0] if pred_dict["perimeter_walling"].dimensions else 0.0
                cur_wall_dims = pred_dict["perimeter_walling"].dimensions
                cur_height = cur_wall_dims[1] if cur_wall_dims and len(cur_wall_dims) > 1 else None

                # Internal face area (Phase F.15): when real, corroborated
                # wall-thickness dimension-chain evidence resolved, compute
                # a genuine internal perimeter (external perimeter minus 8x
                # the wall thickness -- the standard rectangle relation) and
                # a true internal face area, distinct from (and smaller
                # than) the external wall's gross area. The opening
                # deduction pipeline (F.9) deducts the SAME openings from
                # this independent gross value via
                # metadata["independent_gross_area_m2"] rather than
                # overwriting it with the external wall's net area -- see
                # pb_opening_deduction_pipeline.propagate_to_predictions.
                # Falls back to the pre-existing external-area proxy,
                # unchanged, whenever thickness evidence does not resolve.
                internal_face_gross_area_m2: Optional[float] = None
                if (
                    global_resolved_wall_thickness_m is not None
                    and cur_height is not None
                    and cur_perim > 0
                ):
                    internal_perimeter_m = cur_perim - 8.0 * global_resolved_wall_thickness_m
                    if internal_perimeter_m > 0:
                        internal_face_gross_area_m2 = round(internal_perimeter_m * cur_height, 4)

                if self._has_internal_plaster_finish(page_text):
                    if internal_face_gross_area_m2 is not None:
                        _internal_face_derivation = {
                            "derivation": "internal_face_area_from_resolved_wall_thickness",
                            "wall_thickness_m": global_resolved_wall_thickness_m,
                            "independent_gross_area_m2": internal_face_gross_area_m2,
                            "wall_height_authority": wall_height_authority,
                            "note": (
                                "Internal face area computed from a genuinely "
                                "corroborated wall-thickness dimension chain "
                                "(internal perimeter = external perimeter - 8x "
                                "thickness), not copied from the external wall area."
                            ),
                        }
                        # The wall-thickness evidence is genuine either way,
                        # but this area still multiplies by cur_height -- when
                        # that height is only the assumed default (F.23A
                        # authority debt), the result silently inherits that
                        # same unresolved-height uncertainty and must not be
                        # presented at the same confidence as when BOTH
                        # thickness and height are genuinely evidenced.
                        if height_is_genuine_evidence:
                            internal_confidence = 0.8
                            _internal_face_derivation["note"] += (
                                " Wall height is also genuinely evidenced."
                            )
                        else:
                            internal_confidence = 0.65
                            _internal_face_derivation["note"] += (
                                " Wall height is still only the assumed default "
                                "(no level-datum evidence resolved), so this "
                                "area is provisional despite the genuine "
                                "thickness evidence."
                            )
                        internal_quantity = internal_face_gross_area_m2
                    else:
                        _internal_face_derivation = {
                            "derivation": "external_wall_area_proxy_no_internal_face_evidence",
                            "wall_height_authority": wall_height_authority,
                            "note": (
                                "No wall-thickness evidence available to compute a true "
                                "internal face area; this reuses the external net wall "
                                "area as a rough proxy and should be treated as provisional."
                            ),
                        }
                        internal_confidence = 0.5
                        internal_quantity = cur_wall

                    pred_dict["internal_plaster"] = ExtractedPrediction(
                        tag="internal_plaster",
                        trade_type="finishes",
                        description="Internal plastering to wall surfaces",
                        quantity=internal_quantity,
                        unit="SM",
                        confidence=internal_confidence,
                        source_page=page_num,
                        sheet_number=sheet_no,
                        metadata=dict(_internal_face_derivation),
                    )
                    pred_dict["internal_paint"] = ExtractedPrediction(
                        tag="internal_paint",
                        trade_type="finishes",
                        description="Internal vinyl/emulsion paint to wall surfaces",
                        quantity=internal_quantity,
                        unit="SM",
                        confidence=internal_confidence,
                        source_page=page_num,
                        sheet_number=sheet_no,
                        metadata=dict(_internal_face_derivation),
                    )

                # External key pointing / exposed-masonry finish: a page-wide
                # keyword such as "key to finish externally" proves at most that
                # this finish is specified somewhere on the drawing. It does not
                # prove which physical wall faces receive it or their measured
                # extent, so copying perimeter_walling's quantity here would
                # mint a finish-face area with no independent binding of its
                # own. Keep the keyword as visible diagnostic evidence and fail
                # closed until a producer-owned finish/face-binding authority
                # can supply an independently measured extent.
                if any(k in pt_norm for k in (
                    "key pointing", "key finish", "pointing externally",
                    "key to finish", "keyed pointing",
                )):
                    self.extraction_status["external_key_pointing"] = (
                        "evidence_present_unresolved"
                    )

                # DPC from evidenced external envelope perimeter.
                # Prefer confirmed compound external_perimeter_m (verandah /
                # multi-space) over hatch-reduced wall length in dimensions[0].
                # NO hardcoded project perimeter fallback; no missing→zero.
                if global_has_dpc and cur_perim > 0:
                    from pb_multi_space_footprint_geometry import (
                        resolve_external_envelope_perimeter_m,
                    )

                    _wall_meta_for_dpc = pred_dict["perimeter_walling"].metadata or {}
                    _envelope = resolve_external_envelope_perimeter_m(
                        external_perimeter_m=_wall_meta_for_dpc.get("external_perimeter_m"),
                        footprint_status=_wall_meta_for_dpc.get("footprint_status"),
                        fallback_wall_perimeter_m=cur_perim,
                    )
                    if _envelope.perimeter_m is not None and _envelope.perimeter_m > 0:
                        dpc_length_m = float(_envelope.perimeter_m)
                        dpc_envelope_base_m = dpc_length_m
                        internal_partition_dpc_length_m = None
                        # F.33: only when THIS PAGE's own DPC note explicitly
                        # extends scope to "all walls" (not just the external
                        # envelope) does an evidenced internal partition's
                        # length get added here. Deliberately page-local, not
                        # document-global: a document-wide flag would let an
                        # "all walls" note on one sheet leak into a DPC
                        # quantity computed from a different page's geometry
                        # that carries no such scope statement of its own.
                        # Never applied to perimeter_walling/internal_plaster/
                        # internal_paint -- DPC is a distinct linear quantity
                        # and this partition-length evidence is only being
                        # asserted for the specific case this page's own note
                        # describes.
                        page_dpc_scoped_to_all_walls = self._has_dpc_all_walls_scope(page_text)
                        is_compound_verandah = False
                        transverse_runs_count = 0
                        longitudinal_runs_count = 0
                        if page_dpc_scoped_to_all_walls:
                            try:
                                from pb_wall_fill_internal_partition_evidence import (
                                    resolve_dpc_all_walls_geometry,
                                    resolve_internal_partition_length_m,
                                )

                                _dpc_geom = resolve_dpc_all_walls_geometry(
                                    page.get_drawings(),
                                    length_m=length_m,
                                    width_m=width_m,
                                    page=page,
                                    page_text=page_text,
                                )
                                if _dpc_geom.status == "found" and _dpc_geom.total_internal_length_m > 0:
                                    internal_partition_dpc_length_m = _dpc_geom.total_internal_length_m
                                    dpc_length_m = round(
                                        dpc_envelope_base_m + internal_partition_dpc_length_m, 2
                                    )
                                    is_compound_verandah = len(_dpc_geom.longitudinal_runs) > 0
                                    transverse_runs_count = len(_dpc_geom.transverse_runs)
                                    longitudinal_runs_count = len(_dpc_geom.longitudinal_runs)
                                else:
                                    _partition_evidence = resolve_internal_partition_length_m(
                                        page.get_drawings(), length_m=length_m, width_m=width_m, page=page
                                    )
                                    if (
                                        _partition_evidence.status == "found"
                                        and _partition_evidence.total_length_m > 0
                                    ):
                                        internal_partition_dpc_length_m = _partition_evidence.total_length_m
                                        dpc_length_m = round(
                                            dpc_envelope_base_m + internal_partition_dpc_length_m, 2
                                        )
                                        transverse_runs_count = len(_partition_evidence.segment_lengths_m)
                                        longitudinal_runs_count = 0
                            except Exception:
                                internal_partition_dpc_length_m = None
                                dpc_length_m = dpc_envelope_base_m
                        dpc_qty = round(dpc_length_m, 1)
                        dpc_meta = dict(pred_dict["floor_screed"].metadata or {})
                        dpc_meta["dpc_envelope_resolution"] = _envelope.status
                        dpc_meta["dpc_envelope_reason"] = _envelope.reason
                        dpc_meta["dpc_envelope_source"] = _envelope.source
                        dpc_meta["dpc_envelope_base_m"] = dpc_envelope_base_m
                        # A fallback wall perimeter is a diagnostic, not the
                        # authenticated external envelope of an incomplete
                        # compound. Preserve its numeric legacy quantity but
                        # distinguish it from source-complete DPC for all
                        # future customer quantity consumers.
                        dpc_source_complete = (
                            _envelope.status == "confirmed_external"
                            and dpc_meta.get("commercial_area_authorized") is True
                        )
                        dpc_meta["commercial_perimeter_authorized"] = dpc_source_complete
                        if internal_partition_dpc_length_m is not None:
                            dpc_meta["internal_partition_length_m"] = internal_partition_dpc_length_m
                            dpc_meta["transverse_runs_count"] = transverse_runs_count
                            dpc_meta["longitudinal_runs_count"] = longitudinal_runs_count
                            dpc_meta["dpc_scope"] = (
                                "external_perimeter_plus_compound_internal_walls"
                                if is_compound_verandah
                                else "external_perimeter_plus_evidenced_internal_partitions"
                            )
                            if is_compound_verandah:
                                dpc_description = (
                                    f"Bituminous damp proof course ({dpc_envelope_base_m:.1f}m external perimeter + "
                                    f"{internal_partition_dpc_length_m:.1f}m source-evidenced compound internal wall runs, "
                                    "per drawing's own \"under all walls\" note)"
                                )
                            else:
                                dpc_description = (
                                    f"Bituminous damp proof course ({dpc_envelope_base_m:.1f}m external perimeter + "
                                    f"{internal_partition_dpc_length_m:.1f}m evidenced internal partition, "
                                    "per drawing's own \"under all walls\" note)"
                                )
                        else:
                            dpc_description = f"Bituminous damp proof course ({dpc_qty:.1f}m perimeter)"
                        if self._should_replace_slab_bound_quantity(
                            pred_dict.get("damp_proof_course"), dpc_qty, dpc_meta
                        ):
                            pred_dict["damp_proof_course"] = ExtractedPrediction(
                                tag="damp_proof_course",
                                trade_type="finishes",
                                description=dpc_description,
                                quantity=dpc_qty,
                                unit="M",
                                confidence=0.90 if dpc_source_complete else 0.45,
                                source_page=page_num,
                                sheet_number=sheet_no,
                                metadata=dpc_meta,
                            )

                # Substructure DPM & mesh: exactly equal to floor slab area
                # NO 1.06 magic multiplier
                tot_flr = pred_dict["floor_screed"].quantity
                flr_meta = pred_dict["floor_screed"].metadata or {}
                bed_area_for_substructure_m2 = float(
                    flr_meta.get(
                        "structural_bed_area_m2",
                        flr_meta.get("gross_floor_area_m2", tot_flr),
                    )
                )
                if global_has_dpm and self._should_replace_slab_bound_quantity(
                    pred_dict.get("substructure_bed_dpm"),
                    bed_area_for_substructure_m2,
                    flr_meta,
                ):
                    pred_dict["substructure_bed_dpm"] = ExtractedPrediction(
                        tag="substructure_bed_dpm",
                        trade_type="finishes",
                        description=f"Polythene damp-proof membrane under bed ({bed_area_for_substructure_m2} m2)",
                        quantity=bed_area_for_substructure_m2,
                        unit="SM",
                        confidence=0.90,
                        source_page=page_num,
                        sheet_number=sheet_no,
                        metadata=flr_meta,
                    )
                floor_source_page = int(pred_dict["floor_screed"].source_page or page_num)
                mesh_is_bound_to_floor = (
                    floor_source_page in mesh_evidence_pages
                    or global_has_mesh_specification
                )
                if mesh_is_bound_to_floor and self._should_replace_slab_bound_quantity(
                    pred_dict.get("substructure_a142_mesh"),
                    bed_area_for_substructure_m2,
                    flr_meta,
                ):
                    pred_dict["substructure_a142_mesh"] = ExtractedPrediction(
                        tag="substructure_a142_mesh",
                        trade_type="structure",
                        description=f"Fabric mesh reinforcement A142 in floor bed ({bed_area_for_substructure_m2} m2)",
                        quantity=bed_area_for_substructure_m2,
                        unit="SM",
                        confidence=0.90,
                        source_page=page_num,
                        sheet_number=sheet_no,
                        metadata=flr_meta,
                    )
                if global_has_surface_bed and self._should_replace_slab_bound_quantity(
                    pred_dict.get("substructure_surface_bed"),
                    bed_area_for_substructure_m2,
                    flr_meta,
                ):
                    pred_dict["substructure_surface_bed"] = ExtractedPrediction(
                        tag="substructure_surface_bed",
                        trade_type="structure",
                        description=f"Reinforced concrete ground-bearing surface bed ({bed_area_for_substructure_m2} m2)",
                        quantity=bed_area_for_substructure_m2,
                        unit="SM",
                        confidence=0.90,
                        source_page=page_num,
                        sheet_number=sheet_no,
                        metadata=flr_meta,
                    )

            # ------------------------------------------------------------------
            # 2. Structural Trusses & Columns: ONLY from parsed count evidence
            # ------------------------------------------------------------------
            truss_matches = re.findall(
                r"(?:TRUSS|TRUSSES)\s*([A-Za-z0-9\-]+)?\s*\(?(\d+)\s*(?:No\.?s?|Nos?)\)?",
                page_text,
                re.I,
            )
            for t_code, t_qty_str in truss_matches:
                t_qty = float(t_qty_str)
                pred_dict["roof_trusses"] = ExtractedPrediction(
                    tag="roof_trusses",
                    trade_type="structure",
                    description=f"Roof trusses complete ({int(t_qty)} No parsed from drawing)",
                    quantity=t_qty,
                    unit="NO",
                    confidence=0.95,
                    source_page=page_num,
                    sheet_number=sheet_no,
                )

            # Explicit pier count text is evidence only. Physical masonry-pier
            # quantity must come from StructuralMemberAuthority after source-owned
            # member observations and completeness are proven.
            pier_matches = re.findall(
                r"(\d+)\s*(?:No\.?s?|Nos?)\s*.*?pier|pier.*?(\d+)\s*(?:No\.?s?|Nos?)",
                page_text,
                re.I,
            )
            if pier_matches:
                self.extraction_status["masonry_pier_text_count"] = (
                    "evidence_present_unresolved_physical_members"
                )

            # ------------------------------------------------------------------
            # 3. Permanent / Brick Ventilation Openings: Handled authoritatively
            # by Phase F.8 Schedule / Vector Vent Extractor after the page loop.
            # ------------------------------------------------------------------

            # ------------------------------------------------------------------
            # 4 & 5. Window and Door Identity
            # ------------------------------------------------------------------
            # Opening identities are deliberately NOT inferred from dimensions.
            # Generic documented schedule/tag extraction is applied across the
            # whole drawing package by Phase F.8 after this page loop. The
            # contextual explicit-tag path below may add a count only when a
            # W/D identity is actually present in drawing text.

            # Alternate explicit opening-tag conventions. Existing reconciled
            # schedule/geometry predictions retain authority when present.
            for opening_tag, (trade, count) in self._contextual_opening_tag_counts(page_text).items():
                if opening_tag in pred_dict:
                    continue
                pred_dict[opening_tag] = ExtractedPrediction(
                    tag=opening_tag,
                    trade_type=trade,
                    description=f"{opening_tag} explicit tagged opening occurrences",
                    quantity=float(count),
                    unit="NO",
                    confidence=0.88,
                    source_page=page_num,
                    sheet_number=sheet_no,
                    metadata={"derivation": "contextual_explicit_opening_tag_count"},
                )

            # steel_casement_windows: ONLY if a total schedule count is explicitly found in drawing text
            sched_total_m = re.findall(
                r"(?:casement\s*windows|windows\s*complete)\s*\(?(\d+)\s*(?:No\.?s?|Nos?)\)?|"
                r"(\d+)\s*(?:No\.?s?|Nos?)\s*(?:steel\s*)?(?:casement\s*windows|windows\s*complete)",
                pt_norm,
                re.I,
            )
            if sched_total_m:
                qty_str = sched_total_m[0][0] or sched_total_m[0][1]
                tot_win_qty = float(qty_str)
                pred_dict["steel_casement_windows"] = ExtractedPrediction(
                    tag="steel_casement_windows",
                    trade_type="windows",
                    description=f"Steel casement windows complete ({int(tot_win_qty)} No parsed from schedule)",
                    quantity=tot_win_qty,
                    unit="NO",
                    confidence=0.92,
                    source_page=page_num,
                    sheet_number=sheet_no,
                )

            # doors_complete: ONLY if schedule count is explicitly parsed from drawing text
            door_sched_m = re.findall(
                r"(?:doors\s*complete|flush\s*doors|casement\s*doors)\s*\(?(\d+)\s*(?:No\.?s?|Nos?)\)?|"
                r"(\d+)\s*(?:No\.?s?|Nos?)\s*(?:steel\s*)?(?:doors\s*complete|flush\s*doors|casement\s*doors)",
                pt_norm,
                re.I,
            )
            if door_sched_m:
                qty_str = door_sched_m[0][0] or door_sched_m[0][1]
                d_tot_qty = float(qty_str)
                pred_dict["doors_complete"] = ExtractedPrediction(
                    tag="doors_complete",
                    trade_type="doors",
                    description=f"Doors complete ({int(d_tot_qty)} No parsed from schedule)",
                    quantity=d_tot_qty,
                    unit="NO",
                    confidence=0.92,
                    source_page=page_num,
                    sheet_number=sheet_no,
                )

            # ------------------------------------------------------------------
            # 6. Room Fixtures: ONLY from figured dimensions or explicit counts
            # Keyword presence alone does NOT emit a chalkboard
            # ------------------------------------------------------------------
            bb_matches = re.findall(
                r"(\d{1,2}[,.]?\d{3}|\d{3,4})\s*mm\s*[xX]\s*(\d{1,2}[,.]?\d{3}|\d{3,4})\s*mm\s*(?:[^\d\n]{0,35})?(?:black\s*board|chalkboard|blackboard|painted\s*surface)",
                pt_norm,
                re.I,
            )
            bb_count_m = re.findall(
                r"\b(\d+)\s*(?:No\.?s?|Nos?)\b\s*(?:[^\d\n]{0,25})?(?:black\s*board|chalkboard|blackboard)",
                pt_norm,
                re.I,
            )
            line_standalone_bb = self._standalone_chalkboard_label_count(page_text)
            native_standalone_bb = 0
            try:
                from pb_native_fixture_label_evidence import count_standalone_chalkboard_spans

                native_standalone_bb = count_standalone_chalkboard_spans(
                    page.get_text("dict")
                )
            except Exception:
                native_standalone_bb = 0
            standalone_bb = max(line_standalone_bb, native_standalone_bb)

            if bb_matches or bb_count_m or standalone_bb:
                if bb_count_m:
                    bb_qty = float(bb_count_m[0])
                elif standalone_bb:
                    bb_qty = float(standalone_bb)
                else:
                    bb_qty = 1.0
                if bb_matches:
                    bb_w = float(bb_matches[0][0].replace(",", "").replace(".", ""))
                    bb_h = float(bb_matches[0][1].replace(",", "").replace(".", ""))
                    bb_dims = [bb_w, bb_h]
                    bb_desc = f"Classroom chalkboard ({int(bb_w)}mm x {int(bb_h)}mm parsed from drawing)"
                elif standalone_bb:
                    bb_dims = None
                    bb_desc = f"Classroom chalkboard ({int(bb_qty)} labelled instances on drawing)"
                else:
                    bb_dims = None
                    bb_desc = f"Classroom chalkboard ({int(bb_qty)} No parsed from schedule)"

                pred_dict["chalkboard"] = ExtractedPrediction(
                    tag="chalkboard",
                    trade_type="fixtures",
                    description=bb_desc,
                    quantity=bb_qty,
                    unit="NO",
                    confidence=0.90,
                    source_page=page_num,
                    sheet_number=sheet_no,
                    dimensions=bb_dims,
                )

            # Explicit structural-support count text is evidence only. It
            # cannot mint live physical members or override producer-owned
            # StructuralMemberAuthority results.
            pillar_matches = re.findall(
                r"(\d+)\s*(?:No\.?s?|Nos?)\s*.*?(?:pillar|chs|circular\s+hollow|verandah\s+pillar)|(?:pillar|chs).*?(\d+)\s*(?:No\.?s?|Nos?)",
                pt_norm,
                re.I,
            )
            if pillar_matches:
                self.extraction_status["structural_support_text_count"] = (
                    "evidence_present_unresolved_physical_members"
                )

        self._mark_performance("main_page_analysis_complete")

        # ------------------------------------------------------------------
        # Generic Schedule & Table Extraction (Phase F.8)
        # ------------------------------------------------------------------
        try:
            from pb_raster_schedule_extractor import GenericScheduleTableExtractor
            schedule_extractor = GenericScheduleTableExtractor()
            dwg_pages = [p for p in target_pages if 0 <= p < len(doc) and _is_drawing_page_index(p)]
            schedule_rows = schedule_extractor.extract_from_document(doc, pages=dwg_pages)

            self.extraction_status["schedule"] = (
                "no_evidence_found" if not schedule_rows else "evidence_present"
            )
            for s_row in schedule_rows:
                if s_row.tag in {
                    "verandah_pillars",
                    "masonry_piers",
                    "structural_columns",
                }:
                    # Legacy schedule/callout count rows are not a physical-member
                    # authority. Keep them as evidence only and require the
                    # producer-owned StructuralMemberAuthority for publication.
                    self.extraction_status["structural_schedule_support"] = (
                        "evidence_present_unresolved_physical_members"
                    )
                    continue
                if s_row.is_provisional:
                    if "schedule_conflict" in (s_row.evidence_text or "").lower():
                        merge_extracted_prediction(
                            pred_dict,
                            ExtractedPrediction(
                                tag=s_row.tag,
                                trade_type=s_row.trade_type,
                                description=s_row.description,
                                quantity=None,
                                unit=s_row.unit,
                                confidence=0.0,
                                source_page=s_row.source_page,
                                sheet_number=s_row.sheet_number,
                                dimensions=s_row.dimensions,
                                bounding_box=list(s_row.bbox) if s_row.bbox else None,
                                metadata={
                                    "extraction_status": "evidence_conflict",
                                    "publication_blocked": True,
                                    "reconciliation_status": "conflict_manual_review",
                                    "raw_evidence_ref": s_row.evidence_text,
                                },
                            ),
                            merge_source="schedule_conflict_row",
                        )
                    continue
                if s_row.quantity is None or s_row.quantity <= 0:
                    continue
                merge_extracted_prediction(
                    pred_dict,
                    ExtractedPrediction(
                        tag=s_row.tag,
                        trade_type=s_row.trade_type,
                        description=s_row.description,
                        quantity=s_row.quantity,
                        unit=s_row.unit,
                        confidence=s_row.confidence,
                        source_page=s_row.source_page,
                        sheet_number=s_row.sheet_number,
                        dimensions=s_row.dimensions,
                        bounding_box=list(s_row.bbox) if s_row.bbox else None,
                    ),
                    merge_source="schedule_row",
                )
        except Exception:
            self.extraction_status["schedule"] = "extraction_failed"
        self._mark_performance("schedule_extraction_complete")

        # ------------------------------------------------------------------
        # Plan instance marks (hyphenated W-# / D-# stamps on scanned plans)
        # ------------------------------------------------------------------
        try:
            from pb_plan_opening_instance_marks import (
                extract_plan_instance_opening_totals,
                package_documents_casement_windows,
                package_documents_door_system,
                should_emit_casement_window_total,
                should_emit_door_total,
            )

            dwg_pages = [
                p for p in target_pages
                if 0 <= p < len(doc) and _is_drawing_page_index(p)
            ]
            drawing_texts = [_native_text(p) for p in dwg_pages]

            # Opening-system semantics must come from drawing-owned source pages.
            # BOQ/specification pages may describe commercial scope but cannot
            # authorize a drawing-derived instance count.
            has_casement_spec = package_documents_casement_windows(drawing_texts)
            has_door_spec = package_documents_door_system(drawing_texts)

            if has_casement_spec or has_door_spec:
                totals = extract_plan_instance_opening_totals(doc, dwg_pages)
                if totals is not None:
                    # A D-tag-seeded chromatic swing repeat is self-authenticating
                    # drawing evidence: OCR identifies the door system while the
                    # same-page physical swing geometry supplies the missed count.
                    # BOQ/spec text is still never consulted for this authority.
                    has_seeded_door_geometry = bool(
                        totals.door_geometry_count is not None
                        and totals.door_geometry_count == totals.door_count
                        and totals.door_geometry_evidence
                        and totals.door_types
                    )
                    has_verified_door_marks = bool(
                        len(totals.door_types) >= 2
                        and totals.door_count >= 2
                        and all(t.startswith("D") for t in totals.door_types)
                    )
                    if has_casement_spec and should_emit_casement_window_total(
                        totals, pred_dict.keys()
                    ):
                        pred_dict["steel_casement_windows"] = ExtractedPrediction(
                            tag="steel_casement_windows",
                            trade_type="windows",
                            description=(
                                "Steel casement windows complete "
                                f"({totals.window_count} No from plan instance marks)"
                            ),
                            quantity=float(totals.window_count),
                            unit="NO",
                            confidence=0.86,
                            source_page=totals.source_page,
                            metadata={
                                "derivation": "plan_instance_opening_marks",
                                "window_types": list(totals.window_types),
                                "raw_evidence_ref": totals.evidence_text,
                            },
                        )

                    if (
                        has_door_spec
                        or has_seeded_door_geometry
                        or has_verified_door_marks
                    ) and should_emit_door_total(
                        totals, pred_dict.keys()
                    ):
                        pred_dict["doors_complete"] = ExtractedPrediction(
                            tag="doors_complete",
                            trade_type="doors",
                            description=(
                                "Doors complete "
                                f"({totals.door_count} No from plan instance marks)"
                            ),
                            quantity=float(totals.door_count),
                            unit="NO",
                            confidence=0.86,
                            source_page=totals.source_page,
                            metadata={
                                "derivation": (
                                    "plan_instance_marks_plus_seeded_swing_repeat"
                                    if has_seeded_door_geometry
                                    else "plan_instance_opening_marks"
                                ),
                                "door_types": list(totals.door_types),
                                "door_geometry_count": totals.door_geometry_count,
                                "door_geometry_evidence": totals.door_geometry_evidence,
                                "raw_evidence_ref": totals.evidence_text,
                            },
                        )
        except Exception:
            self.extraction_status["plan_instance_marks"] = "extraction_failed"
        self._mark_performance("plan_instance_marks_complete")

        # ------------------------------------------------------------------
        # Sole unlabeled floor-plan door swing (native quarter-circle cubic)
        # ------------------------------------------------------------------
        try:
            from pb_plan_door_swing_geometry import (
                extract_sole_plan_door_swing,
                should_emit_sole_unlabeled_door,
            )

            dwg_pages = [
                p for p in target_pages
                if 0 <= p < len(doc) and _is_drawing_page_index(p)
            ]
            sole = extract_sole_plan_door_swing(doc, dwg_pages)
            if (
                sole is not None
                and should_emit_sole_unlabeled_door(sole.count, pred_dict.keys())
            ):
                pred_dict["D1"] = ExtractedPrediction(
                    tag="D1",
                    trade_type="doors",
                    description="Door complete (1 No from unique plan door swing)",
                    quantity=1.0,
                    unit="NO",
                    confidence=0.84,
                    source_page=sole.source_page,
                    metadata={
                        "derivation": "plan_door_swing_cubic",
                        "raw_evidence_ref": sole.evidence_text,
                    },
                )
        except Exception:
            pass

        # ------------------------------------------------------------------
        # Interior unlabeled door swings on inverted CAD floor-plan rasters
        # ------------------------------------------------------------------
        try:
            from pb_plan_raster_door_swings import (
                extract_exterior_plan_door_swings,
                extract_interior_plan_door_swings,
                should_emit_exterior_door_total,
                should_emit_interior_door_total,
            )

            dwg_pages = [
                p for p in target_pages
                if 0 <= p < len(doc) and _is_drawing_page_index(p)
            ]
            interior = extract_interior_plan_door_swings(doc, dwg_pages)
            if interior is not None and should_emit_interior_door_total(
                interior.count,
                interior.radii,
                pred_dict.keys(),
            ):
                pred_dict["D2"] = ExtractedPrediction(
                    tag="D2",
                    trade_type="doors",
                    description=(
                        "Interior doors complete "
                        f"({interior.count} No from inverted-CAD door swings)"
                    ),
                    quantity=float(interior.count),
                    unit="NO",
                    confidence=0.83,
                    source_page=interior.source_page,
                    metadata={
                        "derivation": "plan_raster_interior_door_swings",
                        "raw_evidence_ref": interior.evidence_text,
                    },
                )
            exterior = extract_exterior_plan_door_swings(doc, dwg_pages)
            if exterior is not None and should_emit_exterior_door_total(
                exterior.count, pred_dict.keys()
            ):
                pred_dict["D1"] = ExtractedPrediction(
                    tag="D1",
                    trade_type="doors",
                    description=(
                        "External doors complete "
                        f"({exterior.count} No from inverted-CAD double-leaf swings)"
                    ),
                    quantity=float(exterior.count),
                    unit="NO",
                    confidence=0.83,
                    source_page=exterior.source_page,
                    metadata={
                        "derivation": "plan_raster_exterior_door_swings",
                        "raw_evidence_ref": exterior.evidence_text,
                    },
                )
        except Exception:
            pass

        self._mark_performance("door_geometry_passes_complete")

        # ------------------------------------------------------------------
        # Generic Drawing Vision / OCR Evidence Layer (Phase F.10)
        # ------------------------------------------------------------------
        self._mark_performance("drawing_ocr_reconciliation_start")
        try:
            from pb_drawing_ocr_evidence_layer import (
                DrawingEvidenceParser,
                DrawingEvidenceRecord,
                DrawingOCREngine,
                EvidenceMethod,
                EvidenceReconciler,
                EvidenceStatus,
            )

            ocr_engine = DrawingOCREngine()
            dwg_pages = [p for p in target_pages if 0 <= p < len(doc) and _is_drawing_page_index(p)]

            for p_num in dwg_pages:
                page = doc[p_num]
                p_text = _native_text(p_num)

                # Prefer native evidence first:
                # Only run raster OCR if native extraction on this sheet is insufficient:
                native_openings_on_page = [
                    p for p in pred_dict.values()
                    if p.source_page == p_num + 1 and p.trade_type in ("windows", "doors")
                ]
                has_complete_native_openings = (
                    len(native_openings_on_page) > 0
                    and all(p.quantity is not None and p.quantity > 0 for p in native_openings_on_page)
                )
                is_scanned_or_raster = len(p_text.strip()) < 150
                has_schedule_word = any(
                    k in p_text.lower()
                    for k in ("schedule of doors", "schedule of windows", "window schedule", "door schedule")
                )
                # Broader, still-generic signal (bug fix, this PR): a real
                # door/window schedule sheet does not always literally say
                # "schedule" -- found against a real project PDF whose
                # window/door detail sheet describes types via "Steel
                # casement frames", "Fixed glass", door/frame material
                # notes, with no "schedule" heading text anywhere on it.
                # Only ever broadens the trigger, never narrows it: still
                # requires zero usable native openings on this specific
                # page before OCR is even considered.
                has_opening_keyword = any(
                    k in p_text.lower()
                    for k in (
                        "casement", "glazing", "glazed", "steel frame",
                        "timber door", "flush door", "panelled door", "panel door",
                    )
                )

                native_insufficient = (
                    (is_scanned_or_raster and not has_complete_native_openings)
                    or (self._page_has_large_raster(page) and not has_complete_native_openings)
                    or ((has_schedule_word or has_opening_keyword) and not has_complete_native_openings)
                )
                if not native_insufficient:
                    continue

                # Bug fix (this PR): the OCR extraction below previously sat
                # unreachable after an unconditional `continue` in the
                # branch that skips OCR (native already sufficient) --
                # meaning Phase F.10's OCR evidence layer never actually
                # ran, on any page, regardless of native sufficiency. It now
                # correctly runs only in the remaining case: native
                # evidence on this page is insufficient (raster/scanned
                # sheet, or a schedule-word page with incomplete native
                # window/door quantities).
                self._mark_performance(
                    "drawing_ocr_page_start",
                    page=p_num + 1,
                    total_pages=len(target_pages),
                )
                ocr_lines = ocr_engine.recognize_page_rect(page, dpi=150)
                self._mark_performance(
                    "drawing_ocr_page_complete",
                    page=p_num + 1,
                    total_pages=len(target_pages),
                )
                ocr_records: List[DrawingEvidenceRecord] = []
                for o_line in ocr_lines:
                    rec = DrawingEvidenceParser.parse_schedule_line(
                        o_line["text"],
                        source_page=p_num + 1,
                        bbox=o_line.get("bounding_box"),
                        confidence=o_line.get("confidence", 0.85),
                        method=EvidenceMethod.RASTER_OCR.value,
                    )
                    if rec:
                        ocr_records.append(rec)

                if ocr_records:
                    # Bug fix (this PR): this reconciliation is strictly a
                    # window/door evidence layer -- collecting every
                    # prediction on the page regardless of trade_type (as
                    # written before this fix) meant an unrelated
                    # prediction (e.g. internal_plaster, structural_columns)
                    # would be round-tripped through DrawingEvidenceRecord
                    # and rebuilt below with a bare extraction_method/
                    # raw_evidence_ref/status metadata dict, silently
                    # discarding its real metadata (e.g. "derivation").
                    # Newly reachable now that the dead-code bug above is
                    # fixed, so this scope restriction is what keeps that
                    # activation additive rather than destructive.
                    native_records = []
                    for tag, pred in list(pred_dict.items()):
                        if pred.source_page == p_num + 1 and pred.trade_type in ("windows", "doors"):
                            native_records.append(
                                DrawingEvidenceRecord(
                                    tag=pred.tag,
                                    trade_type=pred.trade_type,
                                    description=pred.description,
                                    quantity=pred.quantity,
                                    unit=pred.unit,
                                    dimensions=pred.dimensions,
                                    source_page=pred.source_page,
                                    bounding_box=pred.bounding_box,
                                    extracted_text=pred.description,
                                    extracted_value=pred.quantity,
                                    confidence=pred.confidence,
                                    extraction_method=EvidenceMethod.NATIVE_TEXT.value,
                                    status=EvidenceStatus.CONFIRMED.value,
                                )
                            )

                    reconciled = EvidenceReconciler.reconcile(native_records, ocr_records)
                    for r in reconciled:
                        if r.status == EvidenceStatus.CONFIRMED.value and r.quantity is not None and r.quantity > 0:
                            merge_extracted_prediction(
                                pred_dict,
                                ExtractedPrediction(
                                    tag=r.tag,
                                    trade_type=r.trade_type,
                                    description=r.description,
                                    quantity=r.quantity,
                                    unit=r.unit,
                                    confidence=r.confidence,
                                    source_page=r.source_page,
                                    dimensions=r.dimensions,
                                    bounding_box=r.bounding_box,
                                    metadata={
                                        "extraction_method": r.extraction_method,
                                        "raw_evidence_ref": r.raw_evidence_ref,
                                        "status": r.status,
                                    },
                                ),
                                merge_source="ocr_reconcile",
                            )
                        elif r.status in (
                            EvidenceStatus.CONFLICT_MANUAL_REVIEW.value,
                            EvidenceStatus.UNRESOLVED.value,
                        ):
                            merge_extracted_prediction(
                                pred_dict,
                                ExtractedPrediction(
                                    tag=r.tag,
                                    trade_type=r.trade_type,
                                    description=r.description or r.notes or r.tag,
                                    quantity=None,
                                    unit=r.unit,
                                    confidence=0.0,
                                    source_page=r.source_page,
                                    dimensions=r.dimensions,
                                    bounding_box=r.bounding_box,
                                    metadata={
                                        "extraction_status": (
                                            "evidence_conflict"
                                            if r.status
                                            == EvidenceStatus.CONFLICT_MANUAL_REVIEW.value
                                            else "evidence_present_unresolved"
                                        ),
                                        "publication_blocked": True,
                                        "reconciliation_status": (
                                            "conflict_manual_review"
                                            if r.status
                                            == EvidenceStatus.CONFLICT_MANUAL_REVIEW.value
                                            else "ambiguous_unresolved"
                                        ),
                                        "raw_evidence_ref": r.raw_evidence_ref,
                                        "status": r.status,
                                    },
                                ),
                                merge_source="ocr_reconcile_blocked",
                            )
            self.extraction_status.setdefault("ocr_reconcile", "evidence_present")
        except Exception:
            self.extraction_status["ocr_reconcile"] = "extraction_failed"
        self._mark_performance("drawing_ocr_reconciliation_complete")

        # ------------------------------------------------------------------
        # Source-owned compact floor-plan opening callouts
        # ------------------------------------------------------------------
        self._mark_performance("source_plan_opening_callouts_start")
        try:
            from pb_source_plan_opening_callout import (
                extract_source_plan_opening_callouts,
            )

            source_sha256 = _source_sha256()
            source_callouts = []
            for page_index in target_pages:
                if 0 <= page_index < len(doc):
                    source_callouts.extend(
                        extract_source_plan_opening_callouts(
                            doc[page_index],
                            source_sha256=source_sha256,
                            source_page=page_index + 1,
                        )
                    )
            if source_callouts:
                self.source_opening_callouts_live = {
                    "status": "corroborated",
                    "reason_codes": ["source_plan_opening_callouts_resolved"],
                    "openings": [item.to_dict() for item in source_callouts],
                }
                _coverage_quantities.extend(
                    item.quantity_evidence for item in source_callouts
                )
                self.extraction_status["source_plan_opening_callouts"] = (
                    "corroborated"
                )
            else:
                self.source_opening_callouts_live = {
                    "status": "abstained",
                    "reason_codes": ["source_plan_opening_callouts_unavailable"],
                    "openings": [],
                }
                self.extraction_status["source_plan_opening_callouts"] = (
                    "abstained"
                )
        except Exception as exc:
            self.source_opening_callouts_live = {
                "status": "abstained",
                "reason_codes": [
                    f"source_plan_opening_callouts_exception:{type(exc).__name__}"
                ],
                "openings": [],
            }
            self.extraction_status["source_plan_opening_callouts"] = (
                "extraction_failed"
            )
        self._mark_performance("source_plan_opening_callouts_complete")

        # ------------------------------------------------------------------
        # Unique door WxH callout → already identified dimensionless D#
        # ------------------------------------------------------------------
        try:
            from pb_opening_callout_dimension_binder import (
                bind_unique_door_callout_dimensions,
            )

            dwg_texts = [
                _native_text(p)
                for p in target_pages
                if 0 <= p < len(doc)
            ]
            bind_unique_door_callout_dimensions(list(pred_dict.values()), dwg_texts)
        except Exception:
            pass

        # ------------------------------------------------------------------
        # Generic Opening Deduction Pipeline (Phase F.9)
        # ------------------------------------------------------------------
        self._mark_performance("opening_deduction_start")
        try:
            from pb_opening_deduction_pipeline import (
                GenericOpeningDeductionPipeline,
                OpeningInstance,
                WallInstance,
            )

            if "perimeter_walling" in pred_dict:
                wall_pred = pred_dict["perimeter_walling"]
                gross_wall = wall_pred.quantity
                wall_inst = WallInstance(
                    wall_id="perimeter_walling",
                    length_m=wall_pred.dimensions[0] if wall_pred.dimensions else None,
                    height_m=wall_pred.dimensions[1] if wall_pred.dimensions and len(wall_pred.dimensions) > 1 else None,
                    gross_area_m2=gross_wall,
                )

                opening_instances: List[OpeningInstance] = []
                for p_tag, p_obj in list(pred_dict.items()):
                    if p_obj.trade_type in ("windows", "doors"):
                        if extracted_prediction_publication_blocked(p_obj):
                            continue
                        w_m = None
                        h_m = None
                        if p_obj.dimensions and len(p_obj.dimensions) >= 2:
                            w_raw, h_raw = p_obj.dimensions[0], p_obj.dimensions[1]
                            if w_raw is not None and w_raw > 0:
                                w_m = w_raw / 1000.0 if w_raw > 50.0 else w_raw
                            if h_raw is not None and h_raw > 0:
                                h_m = h_raw / 1000.0 if h_raw > 50.0 else h_raw

                        qty = publishable_prediction_quantity(p_obj)
                        if qty is None or qty <= 0:
                            continue

                        opening_instances.append(
                            OpeningInstance(
                                opening_id=p_tag,
                                trade_type=p_obj.trade_type,
                                width_m=round(w_m, 4) if w_m is not None else None,
                                height_m=round(h_m, 4) if h_m is not None else None,
                                quantity=qty,
                                bound_wall_id="perimeter_walling",
                                source_page=p_obj.source_page,
                                bounding_box=p_obj.bounding_box,
                            )
                        )

                # Always route through the fail-closed deduction/publication
                # gate, even when no opening was detected for this wall. An
                # empty opening_instances list is NOT evidence that the wall
                # truly has zero openings -- it is at least as likely to mean
                # opening detection/schedule extraction was incomplete for
                # this document. Bypassing the gate in that case let a wall's
                # raw, un-deducted gross area publish as if it were final,
                # silently overcounting whenever openings went undetected.
                pipeline = GenericOpeningDeductionPipeline(
                    net_wall_authority=self.net_wall_authority,
                    net_wall_selectors=self.net_wall_selectors,
                )
                wall_results = pipeline.deduct_openings_for_all_walls([wall_inst], opening_instances)
                preds_list = pipeline.propagate_to_predictions(list(pred_dict.values()), wall_results)
                pred_dict = {p.tag: p for p in preds_list}
                from pb_live_opening_net_wall_integration import collect_live_net_wall_shadow
                self.live_net_wall_shadow = collect_live_net_wall_shadow(wall_results)
        except Exception:
            self.extraction_status["opening_deduction"] = "extraction_failed"
        self._mark_performance("opening_deduction_complete")

        # Hosted-opening SHADOW only. Never appended to F.9 live openings.
        self._mark_performance("opening_shadows_start")
        # Collection requires an F.07 RESOLVED floor-plan viewport bbox.
        try:
            from pb_hosted_opening_instance_adapter import (
                collect_hosted_opening_shadow_evidence,
                empty_hosted_opening_shadow,
            )

            self.hosted_opening_shadow = collect_hosted_opening_shadow_evidence(
                doc, target_pages
            )
        except Exception:
            from pb_hosted_opening_instance_adapter import empty_hosted_opening_shadow

            self.hosted_opening_shadow = empty_hosted_opening_shadow(
                reason="detector_exception"
            )

        # Opening provenance SHADOW only. Never mutates pred_dict or F.9.
        try:
            from pb_opening_provenance_graph import collect_opening_provenance_shadow_for_doc

            self.opening_provenance_shadow = collect_opening_provenance_shadow_for_doc(
                doc, target_pages, self.hosted_opening_shadow
            )
        except Exception:
            from pb_opening_provenance_graph import empty_opening_provenance_shadow

            self.opening_provenance_shadow = empty_opening_provenance_shadow(
                reason="provenance_exception"
            )

        try:
            from pb_live_extractor_authority_shadow import collect_opening_authority_shadow

            self.opening_authority_shadow = collect_opening_authority_shadow(
                list(pred_dict.values())
            )
        except Exception:
            self.opening_authority_shadow = {
                "status": "abstained",
                "reason": "shadow_exception",
                "openings": [],
            }

        self._mark_performance("opening_shadows_complete")

        # Item 35 production-authority SHADOW only. This executes the real
        # source-visibility -> semantic-opening -> commercial-count gate on the
        # same PDF bytes, but never mutates pred_dict or the F.9 deduction path.
        #
        # Scoped extraction passes only page addresses. The Item 35 producer
        # still owns source observations, physical-opening discovery, and
        # semantic inventory; callers cannot inject a candidate universe.
        self._mark_performance("item35_shadow_start")
        if collect_item35_shadow:
            try:
                from pb_item35_production_authority_shadow import (
                    collect_item35_authority_shadow,
                )

                self.item35_authority_shadow = collect_item35_authority_shadow(
                    p_path,
                    document_id=f"extractor:{p_path.name}",
                    pages=(target_pages if pages is not None else None),
                )
                self.extraction_status["item35_authority_shadow"] = str(
                    self.item35_authority_shadow.get("status") or "abstained"
                )
            except Exception as exc:
                from pb_item35_production_authority_shadow import (
                    empty_item35_authority_shadow,
                )

                self.item35_authority_shadow = empty_item35_authority_shadow(
                    reason=f"shadow_exception:{type(exc).__name__}"
                )
                self.extraction_status["item35_authority_shadow"] = "extraction_failed"
        self._mark_performance("item35_shadow_complete")

        # Source-owned floor-plan level identity. Only authoritative F.07
        # floor-plan viewport labels can mint a level scope; no default
        # "Ground" level is introduced for unlabeled geometry.
        _live_level_records = ()
        try:
            from pb_live_floor_plan_level_identity import (
                LIVE_FLOOR_PLAN_LEVEL_RESOLVED,
                LIVE_FLOOR_PLAN_LEVEL_UNAVAILABLE,
                collect_source_owned_floor_plan_levels,
            )

            _level_source_sha = _source_sha256()
            _level_pages = list(_physical_topology_pages(target_pages))
            _live_level_records = collect_source_owned_floor_plan_levels(
                doc,
                page_indices=_level_pages,
                source_sha256=_level_source_sha,
            )
            self.canonical_levels_live = {
                "status": (
                    "corroborated"
                    if _live_level_records
                    else "abstained"
                ),
                "reason_codes": [
                    (
                        LIVE_FLOOR_PLAN_LEVEL_RESOLVED
                        if _live_level_records
                        else LIVE_FLOOR_PLAN_LEVEL_UNAVAILABLE
                    )
                ],
                "levels": [
                    record.to_dict() for record in _live_level_records
                ],
            }
            self.extraction_status["canonical_levels_live"] = (
                self.canonical_levels_live["status"]
            )
        except Exception as _level_exc:  # noqa: BLE001
            _live_level_records = ()
            self.canonical_levels_live = {
                "status": "abstained",
                "reason_codes": [
                    f"live_floor_plan_level_exception:{type(_level_exc).__name__}"
                ],
                "levels": [],
            }
            self.extraction_status["canonical_levels_live"] = (
                "extraction_failed"
            )

        # Source-owned physical external net-wall LIVE firm output.
        _live_room_area_quantities_for_ceiling = ()
        self._mark_performance("physical_net_wall_live_start")
        #
        # This is intentionally late: the complete source-owned
        # wall -> opening/void -> gross geometry -> whole-wall role ->
        # physical net-wall chain must corroborate before it can replace the
        # legacy perimeter_walling claim. Abstention/conflict never deletes or
        # mutates the pre-existing prediction.
        try:
            from pb_live_physical_net_wall_integration import (
                collect_live_physical_net_wall_claim,
            )

            physical_net_pages = list(_physical_topology_pages(target_pages))

            # Opening frame-area authority may need a same-document marked
            # WINDOW/DOOR ELEVATIONS sheet even when that sheet is not one of
            # the caller's extraction targets. Route only positively
            # source-titled opening-elevation sheets into the decoded evidence
            # universe. They never enter topology: title routing can spend
            # work, but the downstream producer must independently re-prove
            # title words, opening mark, figured dimensions, witness binding
            # and closed frame geometry before any quantity can publish.
            physical_opening_evidence_pages: list[int] = []
            if physical_net_pages:
                try:
                    from pb_opening_elevation_frame_area_authority import (
                        opening_elevation_claim_family,
                    )

                    topology_page_set = set(physical_net_pages)
                    for page_index, (
                        source_title,
                        source_title_confidence,
                    ) in sorted(_resolved_page_title_map().items()):
                        if (
                            page_index in topology_page_set
                            or not source_title
                            or source_title_confidence <= 0
                        ):
                            continue
                        title_words = tuple(
                            token
                            for token in re.findall(
                                r"[A-Za-z0-9]+",
                                source_title,
                            )
                            if token
                        )
                        if opening_elevation_claim_family(title_words) is not None:
                            physical_opening_evidence_pages.append(page_index)
                except Exception:
                    # Evidence expansion is additive only. Failure to classify
                    # support pages preserves the historical floor-plan-only
                    # path rather than widening by guess.
                    physical_opening_evidence_pages = []

            physical_claim_pages = tuple(
                sorted(
                    set(physical_net_pages)
                    | set(physical_opening_evidence_pages)
                )
            )
            from pb_physical_wall_candidate_authority import (
                MAX_WALL_TOPOLOGY_SOURCE_SEGMENTS,
                PHYSICAL_WALL_CANDIDATE_PAGE_FRAME_UNRESOLVED,
                PHYSICAL_WALL_CANDIDATE_SCOPE_COMPLEXITY_EXCEEDED,
                WallPageFrameUnresolved,
                live_wall_topology_preflight_segment_count,
                native_wall_scope_page_extent,
            )
            from pb_vector_geometry_v130 import extract_native_page

            physical_net_preflight_reason = None
            for page_index in physical_net_pages:
                source_page = doc[page_index]
                try:
                    page_width, page_height = native_wall_scope_page_extent(
                        source_page
                    )
                except WallPageFrameUnresolved:
                    physical_net_preflight_reason = (
                        PHYSICAL_WALL_CANDIDATE_PAGE_FRAME_UNRESOLVED
                    )
                    break
                native_page = extract_native_page(source_page)
                # Match the live wall-opening composition path: apply the
                # existing typed-negative non-wall ink filter before the
                # unchanged 20k safety census. Never raise the cap.
                topology_segment_count = live_wall_topology_preflight_segment_count(
                    native_page.get("segments") or (),
                    page_width=page_width,
                    page_height=page_height,
                )
                if topology_segment_count > MAX_WALL_TOPOLOGY_SOURCE_SEGMENTS:
                    physical_net_preflight_reason = (
                        PHYSICAL_WALL_CANDIDATE_SCOPE_COMPLEXITY_EXCEEDED
                    )
                    break

            if physical_net_preflight_reason is not None:
                self.physical_net_wall_live = {
                    "status": "abstained",
                    "reason_codes": [
                        physical_net_preflight_reason
                    ],
                    "quantity_m2": None,
                    "source_pages": [],
                    "external_wall_ids": [],
                    "evidence_ids": [],
                    "quantity_id": None,
                }
                self.canonical_walls_live = {
                    "status": "abstained",
                    "reason_codes": [
                        physical_net_preflight_reason
                    ],
                    "source_pages": [],
                    "unresolved_wall_candidate_ids": [],
                    "walls": [],
                }
                self.canonical_openings_live = {
                    "status": "abstained",
                    "reason_codes": [
                        physical_net_preflight_reason
                    ],
                    "openings": [],
                }
                self.canonical_doors_live = {
                    "status": "abstained",
                    "reason_codes": [
                        physical_net_preflight_reason
                    ],
                    "doors": [],
                }
                self.canonical_windows_live = {
                    "status": "abstained",
                    "reason_codes": [
                        physical_net_preflight_reason
                    ],
                    "windows": [],
                }
                self.canonical_rooms_live = {
                    "status": "abstained",
                    "reason_codes": [
                        physical_net_preflight_reason
                    ],
                    "rooms": [],
                }
                self.canonical_spaces_live = {
                    "status": "abstained",
                    "reason_codes": [
                        physical_net_preflight_reason
                    ],
                    "spaces": [],
                }
                self.canonical_floors_live = {
                    "status": "abstained",
                    "reason_codes": [
                        physical_net_preflight_reason
                    ],
                    "source_pages": [],
                    "floors": [],
                }
                self.extraction_status["physical_net_wall_live"] = "abstained"
            elif physical_net_pages:
                # Prefer source-scoped support pages when OCR/title scope
                # restricts (handoff/customer-bridge parity). Unrestricted
                # keeps the caller's extraction universe as decode-only support.
                room_area_support_pages: tuple[int, ...] = tuple(target_pages)
                _selected_pages, _support_scope = _production_floor_plan_scope(
                    target_pages
                )
                if _support_scope is not None and _support_scope.restricts:
                    room_area_support_pages = tuple(
                        getattr(
                            _support_scope,
                            "room_area_support_page_indices",
                            (),
                        )
                        or ()
                    )
                physical_claim_kwargs: dict[str, object] = {
                    "pages": physical_claim_pages,
                    "recover_supported_opening_areas": True,
                    # Decode-only room-area support; never wall topology.
                    "room_area_support_pages": room_area_support_pages,
                    # Always restrict wall topology to positively classified
                    # floor-plan pages. Elevation/support sheets stay evidence
                    # only even when the support set is empty.
                    "topology_pages": tuple(physical_net_pages),
                }
                physical_wall_result = collect_live_physical_net_wall_claim(
                    p_path,
                    **physical_claim_kwargs,
                )
                _live_room_area_quantities_for_ceiling = tuple(
                    getattr(
                        physical_wall_result,
                        "room_area_quantity_evidence",
                        (),
                    )
                )
                _coverage_objects.extend(physical_wall_result.canonical_walls)
                _coverage_objects.extend(physical_wall_result.canonical_openings)
                canonical_door_fillings = ()
                canonical_window_fillings = ()
                canonical_filling_reason_codes = ()
                try:
                    from pb_live_canonical_opening_filling import (
                        project_live_canonical_opening_fillings,
                    )

                    canonical_filling_projection = (
                        project_live_canonical_opening_fillings(
                            physical_wall_result.canonical_openings
                        )
                    )
                    canonical_door_fillings = canonical_filling_projection.doors
                    canonical_window_fillings = canonical_filling_projection.windows
                    canonical_filling_reason_codes = (
                        canonical_filling_projection.reason_codes
                    )
                    _coverage_objects.extend(canonical_door_fillings)
                    _coverage_objects.extend(canonical_window_fillings)
                except Exception as exc:
                    canonical_filling_reason_codes = (
                        f"live_canonical_opening_filling_exception:{type(exc).__name__}",
                    )
                _coverage_objects.extend(getattr(physical_wall_result, "canonical_rooms", ()))
                _coverage_objects.extend(getattr(physical_wall_result, "canonical_floors", ()))
                _wall_quantity = getattr(getattr(physical_wall_result, "publication", None), "quantity_evidence", None)
                if _wall_quantity is not None:
                    _coverage_quantities.append(_wall_quantity)
                _coverage_quantities.extend(
                    getattr(physical_wall_result, "opening_quantity_evidence", ())
                )
                _coverage_quantities.extend(
                    getattr(
                        physical_wall_result,
                        "opening_count_quantity_evidence",
                        (),
                    )
                )
                _coverage_quantities.extend(
                    getattr(
                        physical_wall_result,
                        "room_area_quantity_evidence",
                        (),
                    )
                )
                # Keep the producer's complete finish inventory, including
                # blocked or competing receipts, for read-only coverage.
                _coverage_quantities.extend(
                    getattr(physical_wall_result, "floor_finish_quantity_evidence", ())
                )
                # Preserve source-publisher FIRM area dependencies independently
                # of room-finish and customer trade authority.
                try:
                    from pb_live_canonical_surface_quantity_retention import (
                        live_floor_area_coverage_quantities,
                    )
                    _firm_floors = live_floor_area_coverage_quantities(physical_wall_result)
                    _coverage_quantities.extend(_firm_floors)
                    self.canonical_surface_quantity_coverage_live["floor_area"] = {
                        "status": "source_bound_firm" if _firm_floors else "source_firm_unavailable",
                        "quantity_ids": [q.quantity_id for q in _firm_floors],
                        "customer_rows_verified_here": False,
                    }
                except Exception as _floor_retention_exc:
                    self.canonical_surface_quantity_coverage_live["floor_area"] = {
                        "status": "source_retention_conflict",
                        "reason_codes": [
                            f"floor_area_retention_error:{type(_floor_retention_exc).__name__}"
                        ],
                        "quantity_ids": [],
                        "customer_rows_verified_here": False,
                    }
                canonical_wall_objects = [
                    wall.to_dict()
                    for wall in physical_wall_result.canonical_walls
                ]
                from pb_live_floor_plan_level_identity import (
                    enrich_live_wall_level_ownership,
                )

                canonical_wall_objects = list(
                    enrich_live_wall_level_ownership(
                        canonical_wall_objects,
                        levels=_live_level_records,
                    )
                )
                wall_status = getattr(
                    physical_wall_result,
                    "canonical_wall_status",
                    None,
                )
                wall_status_value = getattr(wall_status, "value", None)
                if wall_status_value is None:
                    wall_status_value = (
                        "corroborated"
                        if canonical_wall_objects
                        else "abstained"
                    )
                self.canonical_walls_live = {
                    "status": wall_status_value,
                    "reason_codes": list(
                        getattr(
                            physical_wall_result,
                            "canonical_wall_reason_codes",
                            (),
                        )
                    ),
                    "source_pages": list(
                        getattr(
                            physical_wall_result,
                            "canonical_wall_source_pages",
                            (),
                        )
                    ),
                    "unresolved_wall_candidate_ids": list(
                        getattr(
                            physical_wall_result,
                            "unresolved_wall_candidate_ids",
                            (),
                        )
                    ),
                    "walls": canonical_wall_objects,
                }
                canonical_opening_objects = [
                    opening.to_dict()
                    for opening in physical_wall_result.canonical_openings
                ]
                canonical_room_objects = [
                    room.to_dict()
                    for room in getattr(
                        physical_wall_result,
                        "canonical_rooms",
                        (),
                    )
                ]
                canonical_space_objects = [
                    space.to_dict()
                    for space in getattr(
                        physical_wall_result,
                        "canonical_spaces",
                        (),
                    )
                ]
                canonical_floor_objects = [
                    floor.to_dict()
                    for floor in getattr(
                        physical_wall_result,
                        "canonical_floors",
                        (),
                    )
                ]
                self.canonical_openings_live = {
                    "status": (
                        "corroborated"
                        if canonical_opening_objects
                        else "abstained"
                    ),
                    "reason_codes": list(physical_wall_result.reason_codes),
                    "openings": canonical_opening_objects,
                }
                canonical_door_objects = [
                    door.to_dict() for door in canonical_door_fillings
                ]
                canonical_window_objects = [
                    window.to_dict() for window in canonical_window_fillings
                ]
                self.canonical_doors_live = {
                    "status": (
                        "corroborated"
                        if canonical_door_objects
                        else "abstained"
                    ),
                    "reason_codes": list(canonical_filling_reason_codes),
                    "doors": canonical_door_objects,
                }
                self.canonical_windows_live = {
                    "status": (
                        "corroborated"
                        if canonical_window_objects
                        else "abstained"
                    ),
                    "reason_codes": list(canonical_filling_reason_codes),
                    "windows": canonical_window_objects,
                }
                room_status = getattr(
                    physical_wall_result,
                    "canonical_room_status",
                    None,
                )
                room_status_value = getattr(room_status, "value", None)
                if room_status_value is None:
                    room_status_value = (
                        "corroborated"
                        if canonical_room_objects
                        else "abstained"
                    )
                room_reason_codes = list(
                    getattr(
                        physical_wall_result,
                        "canonical_room_reason_codes",
                        (),
                    )
                )
                self.canonical_rooms_live = {
                    "status": room_status_value,
                    "reason_codes": room_reason_codes,
                    "source_pages": list(
                        getattr(
                            physical_wall_result,
                            "canonical_room_source_pages",
                            (),
                        )
                    ),
                    "rooms": canonical_room_objects,
                }
                space_status = getattr(
                    physical_wall_result,
                    "canonical_space_status",
                    None,
                )
                space_status_value = getattr(space_status, "value", None)
                if space_status_value is None:
                    space_status_value = (
                        "corroborated"
                        if canonical_space_objects
                        else "abstained"
                    )
                self.canonical_spaces_live = {
                    "status": space_status_value,
                    "reason_codes": list(
                        getattr(
                            physical_wall_result,
                            "canonical_space_reason_codes",
                            (),
                        )
                    ),
                    "spaces": canonical_space_objects,
                }
                floor_status = getattr(
                    physical_wall_result,
                    "canonical_floor_status",
                    None,
                )
                floor_status_value = getattr(floor_status, "value", None)
                if floor_status_value is None:
                    floor_status_value = (
                        "corroborated"
                        if canonical_floor_objects
                        else "abstained"
                    )
                self.canonical_floors_live = {
                    "status": floor_status_value,
                    "reason_codes": list(
                        getattr(
                            physical_wall_result,
                            "canonical_floor_reason_codes",
                            (),
                        )
                    ),
                    "source_pages": list(
                        getattr(
                            physical_wall_result,
                            "canonical_floor_source_pages",
                            (),
                        )
                    ),
                    "floors": canonical_floor_objects,
                }
                canonical_source_traces = tuple(
                    getattr(
                        physical_wall_result,
                        "canonical_source_traces",
                        (),
                    )
                )
                if canonical_source_traces:
                    supplementary_footprint_diagnostics = {
                        key: value
                        for key, value in self.external_footprint_trace_live.items()
                        if key not in {"status", "reason_codes", "traces"}
                    }
                    expected_source_sha = _source_sha256()
                    if any(
                        trace.source_sha256 != expected_source_sha
                        for trace in canonical_source_traces
                    ):
                        self.external_footprint_trace_live = {
                            "status": "abstained",
                            "reason_codes": [
                                "canonical_source_trace_original_changed_between_stages"
                            ],
                            "traces": [],
                        }
                    else:
                        trace_receipts = [
                            trace.receipt() for trace in canonical_source_traces
                        ]
                        trace_failures = [
                            str(trace.summary.get("external_wall_trace_reason"))
                            for trace in canonical_source_traces
                            if trace.summary.get("external_wall_trace_status")
                            not in {"CANDIDATE", "candidate"}
                        ]
                        self.external_footprint_trace_live = {
                            "status": (
                                "candidate"
                                if not trace_failures
                                else "abstained"
                            ),
                            "reason_codes": (
                                trace_failures
                                if trace_failures
                                else [
                                    "canonical_source_trace_candidate_not_physical_authority"
                                ]
                            ),
                            "traces": trace_receipts,
                            "trace_model_ids": [
                                trace.trace_model_id
                                for trace in canonical_source_traces
                            ],
                            **supplementary_footprint_diagnostics,
                        }
                        try:
                            from pb_cursor_raster_source_recognition_runtime import (
                                attach_cursor_raster_evidence_to_canonical_trace,
                                cursor_raster_handoff_live_status,
                            )

                            raster_pages = list(
                                (getattr(self, "cursor_raster_recognition_live", {}) or {})
                                .get("pages") or ()
                            )
                            sidecars = []
                            for trace in canonical_source_traces:
                                receipt = next(
                                    (
                                        row for row in raster_pages
                                        if isinstance(row, dict)
                                        and row.get("page_index") == trace.page_index
                                    ),
                                    None,
                                )
                                if not isinstance(receipt, dict):
                                    continue
                                sidecars.append(
                                    attach_cursor_raster_evidence_to_canonical_trace(
                                        trace, receipt,
                                    )
                                )
                            self.cursor_raster_canonical_handoff_live = {
                                "status": cursor_raster_handoff_live_status(sidecars),
                                "sidecars": sidecars,
                                "mutates_canonical_walls_openings_rooms": False,
                                "measurement_authorized": False,
                                "commercial_publishable": False,
                            }
                        except Exception as handoff_exc:
                            self.cursor_raster_canonical_handoff_live = {
                                "status": "abstained",
                                "reason": (
                                    "cursor_raster_canonical_handoff_exception:"
                                    f"{type(handoff_exc).__name__}"
                                ),
                                "mutates_canonical_walls_openings_rooms": False,
                                "measurement_authorized": False,
                                "commercial_publishable": False,
                            }

                self.physical_net_wall_live = {
                    "status": physical_wall_result.status.value,
                    "reason_codes": list(physical_wall_result.reason_codes),
                    "quantity_m2": physical_wall_result.quantity_m2,
                    "source_pages": list(physical_wall_result.source_pages),
                    "canonical_walls": canonical_wall_objects,
                    "external_wall_ids": list(
                        physical_wall_result.external_wall_ids
                    ),
                    "evidence_ids": list(physical_wall_result.evidence_ids),
                    "quantity_id": physical_wall_result.quantity_id,
                    # Viewer/report consumers can display the first-stage
                    # exterior overlay without using it as a measured wall.
                    "external_footprint_first_trace":
                        self.external_footprint_trace_live,
                }
                self.extraction_status["physical_net_wall_live"] = (
                    physical_wall_result.status.value
                )

                if (
                    physical_wall_result.status.value == "corroborated"
                    and physical_wall_result.quantity_m2 is not None
                    and physical_wall_result.quantity_m2 > 0
                    and physical_wall_result.quantity_id
                ):
                    source_page = (
                        min(physical_wall_result.source_pages)
                        if physical_wall_result.source_pages
                        else (
                            physical_net_pages[0] + 1
                            if physical_net_pages
                            else 1
                        )
                    )
                    pred_dict["perimeter_walling"] = ExtractedPrediction(
                        tag="perimeter_walling",
                        trade_type="walls",
                        description=(
                            "External walling — source-authenticated physical "
                            "net whole-wall area with proven opening voids "
                            "deducted"
                        ),
                        quantity=round(
                            float(physical_wall_result.quantity_m2),
                            4,
                        ),
                        unit="SM",
                        confidence=float(physical_wall_result.confidence),
                        source_page=int(source_page),
                        sheet_number=None,
                        dimensions=None,
                        bounding_box=None,
                        metadata={
                            "derivation": (
                                "source_owned_physical_external_net_wall"
                            ),
                            "live_authority_status": (
                                physical_wall_result.status.value
                            ),
                            "commercial_projection_allowed": True,
                            "source_pages": list(
                                physical_wall_result.source_pages
                            ),
                            "external_wall_ids": list(
                                physical_wall_result.external_wall_ids
                            ),
                            "canonical_wall_ids": [
                                wall["canonical_wall_id"]
                                for wall in canonical_wall_objects
                            ],
                            "canonical_wall_objects": canonical_wall_objects,
                            "canonical_opening_ids": [
                                opening["canonical_opening_id"]
                                for opening in canonical_opening_objects
                            ],
                            "canonical_opening_objects": canonical_opening_objects,
                            "evidence_ids": list(
                                physical_wall_result.evidence_ids
                            ),
                            "quantity_id": physical_wall_result.quantity_id,
                            "reason_codes": list(
                                physical_wall_result.reason_codes
                            ),
                            "raw_evidence_ref": (
                                physical_wall_result.quantity_id
                            ),
                        },
                    )
            else:
                self.physical_net_wall_live = {
                    "status": "abstained",
                    "reason_codes": ["no_drawing_pages_selected"],
                    "quantity_m2": None,
                    "source_pages": [],
                    "external_wall_ids": [],
                    "evidence_ids": [],
                    "quantity_id": None,
                }
                self.canonical_walls_live = {
                    "status": "abstained",
                    "reason_codes": ["no_drawing_pages_selected"],
                    "source_pages": [],
                    "unresolved_wall_candidate_ids": [],
                    "walls": [],
                }
                self.canonical_openings_live = {
                    "status": "abstained",
                    "reason_codes": ["no_drawing_pages_selected"],
                    "openings": [],
                }
                self.canonical_doors_live = {
                    "status": "abstained",
                    "reason_codes": ["no_drawing_pages_selected"],
                    "doors": [],
                }
                self.canonical_windows_live = {
                    "status": "abstained",
                    "reason_codes": ["no_drawing_pages_selected"],
                    "windows": [],
                }
                self.canonical_rooms_live = {
                    "status": "abstained",
                    "reason_codes": ["no_drawing_pages_selected"],
                    "rooms": [],
                }
                self.canonical_spaces_live = {
                    "status": "abstained",
                    "reason_codes": ["no_drawing_pages_selected"],
                    "spaces": [],
                }
                self.canonical_floors_live = {
                    "status": "abstained",
                    "reason_codes": ["no_drawing_pages_selected"],
                    "source_pages": [],
                    "floors": [],
                }
                self.extraction_status["physical_net_wall_live"] = "abstained"
        except Exception as exc:
            self.physical_net_wall_live = {
                "status": "abstained",
                "reason_codes": [
                    f"live_physical_net_wall_exception:{type(exc).__name__}"
                ],
                "quantity_m2": None,
                "source_pages": [],
                "external_wall_ids": [],
                "evidence_ids": [],
                "quantity_id": None,
            }
            self.canonical_walls_live = {
                "status": "abstained",
                "reason_codes": [
                    f"live_canonical_wall_exception:{type(exc).__name__}"
                ],
                "source_pages": [],
                "unresolved_wall_candidate_ids": [],
                "walls": [],
            }
            self.canonical_openings_live = {
                "status": "abstained",
                "reason_codes": [
                    f"live_canonical_opening_exception:{type(exc).__name__}"
                ],
                "openings": [],
            }
            self.canonical_doors_live = {
                "status": "abstained",
                "reason_codes": [
                    f"live_canonical_door_exception:{type(exc).__name__}"
                ],
                "doors": [],
            }
            self.canonical_windows_live = {
                "status": "abstained",
                "reason_codes": [
                    f"live_canonical_window_exception:{type(exc).__name__}"
                ],
                "windows": [],
            }
            self.canonical_rooms_live = {
                "status": "abstained",
                "reason_codes": [
                    f"live_canonical_room_exception:{type(exc).__name__}"
                ],
                "rooms": [],
            }
            self.canonical_spaces_live = {
                "status": "abstained",
                "reason_codes": [
                    f"live_canonical_space_exception:{type(exc).__name__}"
                ],
                "spaces": [],
            }
            self.canonical_floors_live = {
                "status": "abstained",
                "reason_codes": [
                    f"live_canonical_floor_exception:{type(exc).__name__}"
                ],
                "source_pages": [],
                "floors": [],
            }
            self.extraction_status["physical_net_wall_live"] = (
                "extraction_failed"
            )
        self._mark_performance("physical_net_wall_live_complete")

        # Source-owned ceiling-lining LIVE provisional output.
        self._mark_performance("ceiling_lining_live_start")
        #
        # This is deliberately late and additive: it cannot feed any floor,
        # wall, opening-deduction, or legacy finish derivation above.  The
        # producer re-ingests the same PDF bytes through SourceVisibility,
        # accepts only F.07 RESOLVED floor-plan vector-frame viewports, and
        # revalidates room/finish/scale authority before returning a live
        # provisional claim.  Commercial review remains a separate authority
        # path in pb_ceiling_lining_review_promotion.
        try:
            from pb_live_ceiling_lining_integration import (
                collect_live_ceiling_lining_claims,
            )

            ceiling_result = collect_live_ceiling_lining_claims(
                p_path,
                pages=target_pages,
                authoritative_room_area_quantities=(
                    _live_room_area_quantities_for_ceiling
                ),
            )
            canonical_ceiling_objects = [
                ceiling.to_dict()
                for ceiling in getattr(
                    ceiling_result,
                    "canonical_ceilings",
                    (),
                )
            ]
            self.canonical_ceilings_live = {
                "status": (
                    "corroborated"
                    if canonical_ceiling_objects
                    else "abstained"
                ),
                "reason_codes": list(ceiling_result.reason_codes),
                "ceilings": canonical_ceiling_objects,
            }
            self.ceiling_lining_live = {
                "status": ceiling_result.status.value,
                "reason_codes": list(ceiling_result.reason_codes),
                "claims": [
                    {
                        "claim_id": claim.claim_id,
                        "tag": claim.tag,
                        "finish_descriptor": claim.finish_descriptor,
                        "quantity_m2": claim.quantity_m2,
                        "source_page": claim.source_page,
                        "viewport_id": claim.viewport_id,
                        "room_quantity_ids": list(claim.room_quantity_ids),
                        "room_entity_ids": list(claim.room_entity_ids),
                        "physical_scale_record_id": claim.physical_scale_record_id,
                        "measurement_authority": claim.measurement_authority,
                        "figured_dimension_ids": list(claim.figured_dimension_ids),
                    }
                    for claim in ceiling_result.claims
                ],
            }
            self.extraction_status["ceiling_lining_live"] = ceiling_result.status.value
            _coverage_objects.extend(ceiling_result.canonical_ceilings)
            _coverage_quantities.extend(
                getattr(ceiling_result, "quantity_evidence", ())
            )
            # Provisional source text alone is never a billable metric ceiling.
            # The original FIRM publisher reissues verified canonical areas.
            try:
                from pb_live_canonical_surface_quantity_retention import (
                    live_ceiling_area_coverage_quantities,
                )
                _firm_ceilings = live_ceiling_area_coverage_quantities(ceiling_result)
                _coverage_quantities.extend(_firm_ceilings)
                self.canonical_surface_quantity_coverage_live["ceiling_area"] = {
                    "status": "source_bound_firm" if _firm_ceilings else "source_firm_unavailable",
                    "quantity_ids": [q.quantity_id for q in _firm_ceilings],
                    "customer_rows_verified_here": False,
                }
            except Exception as _ceiling_retention_exc:
                self.canonical_surface_quantity_coverage_live["ceiling_area"] = {
                    "status": "source_retention_conflict",
                    "reason_codes": [
                        f"ceiling_area_retention_error:{type(_ceiling_retention_exc).__name__}"
                    ],
                    "quantity_ids": [],
                    "customer_rows_verified_here": False,
                }

            for claim in ceiling_result.claims:
                claim_ceiling_objects = [
                    ceiling
                    for ceiling in canonical_ceiling_objects
                    if ceiling.get("room_entity_id")
                    in set(claim.room_entity_ids)
                ]
                merge_extracted_prediction(
                    pred_dict,
                    ExtractedPrediction(
                        tag=claim.tag,
                        trade_type="finishes",
                        description=(
                            "Ceiling lining / finish — "
                            f"{claim.finish_descriptor}"
                        ),
                        quantity=round(float(claim.quantity_m2), 4),
                        unit="SM",
                        confidence=float(claim.confidence),
                        source_page=int(claim.source_page),
                        dimensions=None,
                        bounding_box=None,
                        metadata={
                            "derivation": "source_owned_ceiling_lining",
                            "live_authority_status": claim.status,
                            "commercial_projection_allowed": False,
                            "source_sha256": claim.source_sha256,
                            "revision_id": claim.revision_id,
                            "viewport_id": claim.viewport_id,
                            "finish_descriptor": claim.finish_descriptor,
                            "room_quantity_ids": list(claim.room_quantity_ids),
                            "room_entity_ids": list(claim.room_entity_ids),
                            "canonical_ceiling_ids": [
                                ceiling["canonical_ceiling_id"]
                                for ceiling in claim_ceiling_objects
                            ],
                            "canonical_ceiling_objects": claim_ceiling_objects,
                            "evidence_ids": list(claim.evidence_ids),
                            "physical_scale_record_id": claim.physical_scale_record_id,
                            "raw_evidence_ref": claim.claim_id,
                        },
                    ),
                    merge_source="source_owned_ceiling_lining",
                )
        except Exception as exc:
            self.ceiling_lining_live = {
                "status": "abstained",
                "reason_codes": [f"live_ceiling_exception:{type(exc).__name__}"],
                "claims": [],
            }
            self.canonical_ceilings_live = {
                "status": "abstained",
                "reason_codes": [
                    f"live_canonical_ceiling_exception:{type(exc).__name__}"
                ],
                "ceilings": [],
            }
            self.extraction_status["ceiling_lining_live"] = "extraction_failed"
        self._mark_performance("ceiling_lining_live_complete")

        # ------------------------------------------------------------------
        # Generic source-owned roof covering measurement (shadow mode)
        # ------------------------------------------------------------------
        self._mark_performance("roof_covering_shadow_start")
        # ------------------------------------------------------------------
        try:
            from pb_source_roof_covering_authority import (
                resolve_document_gable_roof_covering,
            )

            _roof_source_sha256 = _source_sha256()
            _roof_document_id = f"extractor:{p_path.name}"
            _roof_revision_id = f"source:{_roof_source_sha256}"
            _roof_snapshot_id = f"source:{_roof_source_sha256}"

            # Discover actual building footprint axes. A wall-area prediction's
            # dimensions are [wall perimeter, wall height], not plan length/width,
            # so they must never be reused as roof/gable footprint axes.
            _b_len_m: float | None = None
            _b_wid_m: float | None = None

            _floor_pred = pred_dict.get("floor_screed")
            if (
                _floor_pred is not None
                and _floor_pred.dimensions
                and len(_floor_pred.dimensions) >= 2
            ):
                _d0 = float(_floor_pred.dimensions[0])
                _d1 = float(_floor_pred.dimensions[1])
                if _d0 > 0.0 and _d1 > 0.0:
                    _b_len_m = max(_d0, _d1)
                    _b_wid_m = min(_d0, _d1)

            # Fallback only to explicitly carried footprint metadata. Never
            # reinterpret perimeter_walling.dimensions as plan axes.
            if _b_len_m is None or _b_wid_m is None:
                _wall_pred = pred_dict.get("perimeter_walling")
                _wall_meta = (
                    _wall_pred.metadata
                    if _wall_pred is not None and isinstance(_wall_pred.metadata, dict)
                    else {}
                )
                _footprint_dims = _wall_meta.get("footprint_dimensions_m")
                if (
                    isinstance(_footprint_dims, (list, tuple))
                    and len(_footprint_dims) >= 2
                ):
                    _d0 = float(_footprint_dims[0])
                    _d1 = float(_footprint_dims[1])
                    if _d0 > 0.0 and _d1 > 0.0:
                        _b_len_m = max(_d0, _d1)
                        _b_wid_m = min(_d0, _d1)

            if _b_len_m is not None and _b_wid_m is not None and _b_wid_m <= _b_len_m:
                _roof_meas = resolve_document_gable_roof_covering(
                    doc,
                    building_length_m=_b_len_m,
                    building_width_m=_b_wid_m,
                    source_sha256=_roof_source_sha256,
                    target_pages=target_pages,
                    document_id=_roof_document_id,
                    revision_id=_roof_revision_id,
                    snapshot_id=_roof_snapshot_id,
                )

                # A source-scaled structural gable span can legitimately align
                # to the clear wall-face axis while the orthogonal ridge axis
                # remains the gross building axis. When the initial gross-axis
                # call can only use the legacy long-axis fallback, retry the
                # two independently evidenced clear-axis substitutions and
                # accept one only when exactly one produces a real scaled-span
                # footprint-axis match. Ambiguity leaves the legacy result
                # untouched.
                if (
                    _roof_meas.status.value == "corroborated"
                    and _roof_meas.metadata.get("matched_footprint_axis")
                    == "legacy_long_axis_fallback"
                    and _floor_pred is not None
                    and isinstance(_floor_pred.metadata, dict)
                ):
                    _clear_dims = _floor_pred.metadata.get("main_clear_dimensions_m")
                    if (
                        isinstance(_clear_dims, (list, tuple))
                        and len(_clear_dims) >= 2
                    ):
                        try:
                            _clear0 = float(_clear_dims[0])
                            _clear1 = float(_clear_dims[1])
                        except (TypeError, ValueError):
                            _clear0 = _clear1 = 0.0

                        if _clear0 > 0.0 and _clear1 > 0.0:
                            _clear_len = max(_clear0, _clear1)
                            _clear_wid = min(_clear0, _clear1)
                            _axis_trials = []
                            for _trial_len, _trial_wid in (
                                (_clear_len, _b_wid_m),
                                (_b_len_m, _clear_wid),
                            ):
                                if (
                                    abs(_trial_len - _b_len_m) <= 1e-9
                                    and abs(_trial_wid - _b_wid_m) <= 1e-9
                                ):
                                    continue
                                _trial = resolve_document_gable_roof_covering(
                                    doc,
                                    building_length_m=_trial_len,
                                    building_width_m=_trial_wid,
                                    source_sha256=_roof_source_sha256,
                                    target_pages=target_pages,
                                    document_id=_roof_document_id,
                                    revision_id=_roof_revision_id,
                                    snapshot_id=_roof_snapshot_id,
                                )
                                if (
                                    _trial.status.value == "corroborated"
                                    and _trial.metadata.get("matched_footprint_axis")
                                    in {"length", "width"}
                                    and _trial.metadata.get(
                                        "scaled_structural_span_m"
                                    )
                                    is not None
                                ):
                                    _axis_trials.append(_trial)

                            if len(_axis_trials) == 1:
                                _roof_meas = _axis_trials[0]

                from pb_live_canonical_roof_projection import (
                    project_source_gable_roof,
                )

                _roof_projection = project_source_gable_roof(_roof_meas)
                if _roof_projection.object is not None:
                    _coverage_objects.append(_roof_projection.object)
                    if _roof_meas.quantity_evidence is not None:
                        _coverage_quantities.append(_roof_meas.quantity_evidence)
                _canonical_roof_payload = (
                    _roof_projection.object.to_dict()
                    if _roof_projection.object is not None
                    else None
                )
                self.canonical_roofs_live = {
                    "status": (
                        "corroborated"
                        if _canonical_roof_payload is not None
                        else "abstained"
                    ),
                    "reason_codes": list(_roof_projection.reason_codes),
                    "roofs": (
                        [_canonical_roof_payload]
                        if _canonical_roof_payload is not None
                        else []
                    ),
                }

                self.roof_covering_shadow = {
                    "status": _roof_meas.status.value,
                    "reason_codes": list(_roof_meas.reason_codes),
                    "pitch_deg": _roof_meas.pitch_deg,
                    "cross_ridge_span_m": _roof_meas.cross_ridge_span_m,
                    "ridge_length_m": _roof_meas.ridge_length_m,
                    "slope_length_m": _roof_meas.slope_length_m,
                    "roof_covering_area_m2": _roof_meas.roof_covering_area_m2,
                    "quantity_evidence": (
                        _roof_meas.quantity_evidence.to_dict()
                        if _roof_meas.quantity_evidence
                        else None
                    ),
                    "canonical_roof_id": (
                        _canonical_roof_payload["canonical_roof_id"]
                        if _canonical_roof_payload is not None
                        else None
                    ),
                    "canonical_roof_object": _canonical_roof_payload,
                }
                self.extraction_status["roof_covering_shadow"] = _roof_meas.status.value

                # If the source-owned elevation geometry resolves a physically
                # scaled gable span and uniquely matches one footprint axis,
                # revise only the already-present legacy gable prediction.
                # This prevents the historical width-axis assumption from
                # selecting the wrong orthogonal dimension while preserving
                # fail-closed behavior when span/axis ownership is ambiguous.
                if (
                    "gable_walling" in pred_dict
                    and _roof_meas.status.value == "corroborated"
                    and _roof_meas.pitch_deg is not None
                    and _roof_meas.cross_ridge_span_m is not None
                    and _roof_meas.gable_evidence is not None
                    and _roof_meas.metadata.get("matched_footprint_axis")
                    in {"length", "width"}
                    and _roof_meas.metadata.get("scaled_structural_span_m")
                    is not None
                ):
                    _gable_span_m = float(_roof_meas.cross_ridge_span_m)
                    _gable_pitch_deg = float(_roof_meas.pitch_deg)
                    _gable_h_m = (
                        _gable_span_m
                        / 2.0
                        * math.tan(math.radians(_gable_pitch_deg))
                    )
                    _gable_area_m2 = round(_gable_span_m * _gable_h_m, 2)
                    _gable_pred = pred_dict["gable_walling"]
                    _gable_pred.quantity = _gable_area_m2
                    _gable_pred.description = (
                        "Gable walling (2 ends x "
                        f"{_gable_span_m}m source-scaled structural span at "
                        f"{_gable_pitch_deg} deg pitch)"
                    )
                    _gable_pred.dimensions = [
                        _gable_span_m,
                        round(_gable_h_m, 3),
                    ]
                    _gable_pred.confidence = max(_gable_pred.confidence, 0.9)
                    _gable_pred.metadata.update(
                        {
                            "gable_span_authority": (
                                "source_scaled_elevation_structural_endpoints"
                            ),
                            "matched_footprint_axis": _roof_meas.metadata.get(
                                "matched_footprint_axis"
                            ),
                            "scaled_structural_span_m": _roof_meas.metadata.get(
                                "scaled_structural_span_m"
                            ),
                            "source_scale_denominator": (
                                _roof_meas.gable_evidence.source_scale_denominator
                            ),
                            "source_gable_viewport_id": (
                                _roof_meas.gable_evidence.source_viewport_id
                            ),
                            "source_gable_page": _roof_meas.gable_evidence.source_page,
                        }
                    )
            else:
                self.canonical_roofs_live = {
                    "status": "abstained",
                    "reason_codes": ["footprint_envelope_unavailable"],
                    "roofs": [],
                }
                self.roof_covering_shadow = {
                    "status": "abstained",
                    "reason": "footprint_envelope_unavailable",
                    "pitch_deg": None,
                    "cross_ridge_span_m": None,
                    "ridge_length_m": None,
                    "slope_length_m": None,
                    "roof_covering_area_m2": None,
                }
                self.extraction_status["roof_covering_shadow"] = "abstained"
        except Exception as _exc:  # noqa: BLE001
            self.canonical_roofs_live = {
                "status": "abstained",
                "reason_codes": [
                    f"live_canonical_roof_exception:{type(_exc).__name__}"
                ],
                "roofs": [],
            }
            self.roof_covering_shadow = {
                "status": "abstained",
                "reason": f"roof_covering_shadow_exception:{type(_exc).__name__}",
                "pitch_deg": None,
                "cross_ridge_span_m": None,
                "ridge_length_m": None,
                "slope_length_m": None,
                "roof_covering_area_m2": None,
            }
            self.extraction_status["roof_covering_shadow"] = "failed"
        self._mark_performance("roof_covering_shadow_complete")

        # Native roof framing axis discovery is source-scoped review evidence.
        # It cannot establish a physical member census or metric 3D endpoints.
        try:
            from pb_structural_roof_endpoint_discovery import discover_roof_member_endpoints
            self.canonical_structural_members_live["roof_endpoint_review"] = (
                discover_roof_member_endpoints(doc, target_pages, _native_text, _source_sha256())
            )
        except Exception as exc:
            self.canonical_structural_members_live["roof_endpoint_review"] = {
                "status": "abstained",
                "reason": f"roof_endpoint_discovery_failed:{type(exc).__name__}",
                "commercial_projection_allowed": False,
            }


        # Assemble the source-revision canonical Building -> Level graph only
        # after every live object family has completed. Storey ownership is
        # propagated solely through proven level IDs / physical relationships;
        # missing ownership remains explicitly unassigned.
        try:
            from pb_live_canonical_building_core import (
                assemble_live_canonical_building_core,
            )

            _building_core = assemble_live_canonical_building_core(
                source_sha256=_source_sha256(),
                levels=self.canonical_levels_live.get("levels", ()),
                walls=self.canonical_walls_live.get("walls", ()),
                openings=self.canonical_openings_live.get("openings", ()),
                rooms=self.canonical_rooms_live.get("rooms", ()),
                floors=self.canonical_floors_live.get("floors", ()),
                slabs=self.canonical_slabs_live.get("slabs", ()),
                ceilings=self.canonical_ceilings_live.get("ceilings", ()),
                roofs=self.canonical_roofs_live.get("roofs", ()),
                structural_members=self.canonical_structural_members_live.get(
                    "members",
                    (),
                ),
            )
            self.canonical_building_live = _building_core.to_dict()
            self.extraction_status["canonical_building_live"] = (
                _building_core.status.value
            )
        except Exception as _building_exc:  # noqa: BLE001
            self.canonical_building_live = {
                "status": "abstained",
                "reason_codes": [
                    f"live_canonical_building_exception:{type(_building_exc).__name__}"
                ],
                "building_id": None,
                "levels": [],
                "unassigned": {},
                "object_counts": {},
                "level_assignment_complete": False,
            }
            self.extraction_status["canonical_building_live"] = (
                "extraction_failed"
            )

        # Read-only exact producer coverage. A diagnostic failure cannot change
        # predictions or promote a canonical candidate into physical authority.
        try:
            from pb_live_canonical_coverage_registry import collect_live_canonical_coverage

            self.coverage_registry_summaries_live, self.coverage_family_gaps_live = (
                collect_live_canonical_coverage(
                    objects=_coverage_objects, quantities=_coverage_quantities,
                    registry_run_scope="generic_pdf_extractor",
                )
            )
        except Exception as _coverage_exc:
            self.coverage_registry_summaries_live = ()
            self.coverage_family_gaps_live = {
                "wall": [f"live_coverage_collection_failed:{type(_coverage_exc).__name__}"]
            }
        self._mark_performance("extract_complete")
        doc.close()
        return list(pred_dict.values())

    def save_predictions_json(
        self,
        predictions: Sequence[ExtractedPrediction],
        output_path: "Path | str",
    ) -> Path:
        """Serialize predictions to independent JSON file."""
        out = Path(output_path)
        out.parent.mkdir(parents=True, exist_ok=True)
        data = [p.to_dict() for p in predictions]
        out.write_text(json.dumps(data, indent=2), encoding="utf-8")
        return out
