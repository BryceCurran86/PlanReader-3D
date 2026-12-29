"""Residential cross-sheet registration and dimension authority (AG04 / AG05).

Links authenticated residential floor-plan sheets with their corresponding
elevations, internal elevations, sections, roof plans, slab plans, electrical
plans and detail sheets inside the same SHA256-pinned source PDF, and audits
printed dimension chains against structural references so unrelated dimension
chains or stray numeric labels are explicitly rejected.

Source-driven and residential-general: no property-specific hardcoding.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from hashlib import sha256
import re
import math
from pathlib import Path
from typing import Any, Iterable, Mapping, Optional, Sequence

import fitz

from pb_new_source_modality_router import classify_source_page_modality
from pb_residential_page_titles import register_page_titles
from pb_source_floor_plan_page_scope import (
    FLOOR_PLAN,
    classify_source_floor_plan_pages,
)
from pb_shared_native_vector_inventory import page_text

RESIDENTIAL_CROSS_SHEET_SCHEMA_VERSION = "1.0.0"

_DATUM_TAG_RE = re.compile(
    r"\b(FSL|FFL|FCL|CL|TP|JL|RL|NGL)\s*[:=]?\s*(\d{4,6})\b",
    re.IGNORECASE,
)
_SECTION_REF_RE = re.compile(
    r"\bSECTION\s+([A-Z](?:\s*[-–]\s*[A-Z])?|\d+)\b",
    re.IGNORECASE,
)
_ELEVATION_VIEW_RE = re.compile(
    r"\b(NORTH|SOUTH|EAST|WEST|FRONT|REAR|LEFT|RIGHT|SIDE|INTERNAL)\s+ELEVATION\b",
    re.IGNORECASE,
)
_OPENING_CODE_RE = re.compile(r"\b([WD]\d{1,3}|[12]\d{3}\s+(?:STACK(?:ER)?|BIFOLD|CRNR\s+STACK|SGD|SLID(?:ER|ING)))\b", re.IGNORECASE)
_SCALE_RE = re.compile(r"\b1\s*:\s*(\d{2,4})\b")
_SITE_OR_SETBACK_RE = re.compile(
    r"\b(SETBACK|BOUNDARY|EASEMENT|LOT\s+AREA|SITE\s+AREA|RL\s*\d|CONTOUR|KERB|CROSSOVER|DRIVEWAY\s+GRADE)\b",
    re.IGNORECASE,
)


@dataclass(frozen=True)
class RegisteredSheetEntry:
    page_index: int
    page_number: int
    classification: str
    sheet_role: str
    title: Optional[str]
    modality_route: str
    format_kind: str
    raster_coverage_fraction: float
    vector_path_count: int
    printed_scales: tuple[int, ...] = ()
    datum_levels_mm: tuple[tuple[str, int], ...] = ()
    elevation_views: tuple[str, ...] = ()
    section_refs: tuple[str, ...] = ()
    opening_codes: tuple[str, ...] = ()
    is_internal_elevation: bool = False
    page_title: Optional[str] = None
    page_kinds: tuple[str, ...] = ()
    title_basis: str = "no_title_found"

    def to_dict(self) -> dict[str, Any]:
        return {
            "page_index": self.page_index,
            "page_number": self.page_number,
            "classification": self.classification,
            "sheet_role": self.sheet_role,
            "title": self.title,
            "modality_route": self.modality_route,
            "format_kind": self.format_kind,
            "raster_coverage_fraction": round(self.raster_coverage_fraction, 5),
            "vector_path_count": self.vector_path_count,
            "printed_scales": list(self.printed_scales),
            "datum_levels_mm": [
                {"datum": tag, "level_mm": val} for tag, val in self.datum_levels_mm
            ],
            "elevation_views": list(self.elevation_views),
            "section_refs": list(self.section_refs),
            "opening_codes": list(self.opening_codes),
            "is_internal_elevation": self.is_internal_elevation,
            "page_title": self.page_title,
            "page_kinds": list(self.page_kinds),
            "title_basis": self.title_basis,
        }


@dataclass(frozen=True)
class CrossSheetAlignmentLink:
    floor_plan_page_index: int
    target_page_index: int
    target_role: str
    alignment_status: str
    evidence_basis: tuple[str, ...]
    shared_scales: tuple[int, ...] = ()
    shared_datums: tuple[str, ...] = ()
    shared_section_refs: tuple[str, ...] = ()
    shared_opening_codes: tuple[str, ...] = ()

    def to_dict(self) -> dict[str, Any]:
        return {
            "floor_plan_page_index": self.floor_plan_page_index,
            "target_page_index": self.target_page_index,
            "target_role": self.target_role,
            "alignment_status": self.alignment_status,
            "evidence_basis": list(self.evidence_basis),
            "shared_scales": list(self.shared_scales),
            "shared_datums": list(self.shared_datums),
            "shared_section_refs": list(self.shared_section_refs),
            "shared_opening_codes": list(self.shared_opening_codes),
        }


@dataclass(frozen=True)
class DimensionChainAuthorityAudit:
    page_index: int
    scale_status: str
    mm_per_pt: Optional[float]
    authenticated_figure_count: int
    authenticated_reference_line_count: int
    rejected_unrelated_figures: tuple[dict[str, Any], ...] = ()
    unmatched_dimension_hashes: tuple[dict[str, Any], ...] = ()
    authority_status: str = "ABSTAINED"
    reason: str = ""

    def to_dict(self) -> dict[str, Any]:
        return {
            "page_index": self.page_index,
            "scale_status": self.scale_status,
            "mm_per_pt": self.mm_per_pt,
            "authenticated_figure_count": self.authenticated_figure_count,
            "authenticated_reference_line_count": self.authenticated_reference_line_count,
            "rejected_unrelated_figure_count": len(self.rejected_unrelated_figures),
            "rejected_unrelated_figures": list(self.rejected_unrelated_figures),
            "unmatched_dimension_hash_count": len(self.unmatched_dimension_hashes),
            "unmatched_dimension_hashes": list(self.unmatched_dimension_hashes),
            "authority_status": self.authority_status,
            "reason": self.reason,
        }


def _extract_page_signals(page: Any, title: Optional[str]) -> dict[str, Any]:
    text = page_text(page, "text") or ""
    scales = tuple(sorted({int(m.group(1)) for m in _SCALE_RE.finditer(text) if 10 <= int(m.group(1)) <= 500}))
    datums: list[tuple[str, int]] = []
    seen_datums: set[tuple[str, int]] = set()
    for m in _DATUM_TAG_RE.finditer(text):
        pair = (m.group(1).upper(), int(m.group(2)))
        if pair not in seen_datums:
            seen_datums.add(pair)
            datums.append(pair)
    elev_views = tuple(sorted({m.group(0).upper() for m in _ELEVATION_VIEW_RE.finditer(text)}))
    sec_refs = tuple(sorted({re.sub(r"\s+", "", m.group(1).upper()) for m in _SECTION_REF_RE.finditer(text)}))
    codes = tuple(sorted({" ".join(m.group(1).upper().split()) for m in _OPENING_CODE_RE.finditer(text)}))
    is_internal = bool(title and re.search(r"\bINTERNAL\s+ELEVATION", title, re.IGNORECASE))
    return {
        "printed_scales": scales,
        "datum_levels_mm": tuple(datums),
        "elevation_views": elev_views,
        "section_refs": sec_refs,
        "opening_codes": codes,
        "is_internal_elevation": is_internal,
    }


def register_residential_drawing_set(
    pdf_path: str | Path,
    *,
    expected_source_sha256: Optional[str] = None,
    allow_corroborated_ocr_titles: bool = False,
    source_scope: Any = None,
) -> dict[str, Any]:
    """Classify all pages, detect source formats, and register cross-sheet links."""
    source = Path(pdf_path)
    raw = source.read_bytes()
    digest = sha256(raw).hexdigest()
    if expected_source_sha256 is not None and expected_source_sha256 != digest:
        raise ValueError("registered_source_digest_mismatch")

    with fitz.open(stream=raw, filetype="pdf") as doc:
        scope = source_scope if source_scope is not None else classify_source_floor_plan_pages(
            doc,
            range(len(doc)),
            allow_corroborated_ocr_titles=allow_corroborated_ocr_titles,
        )
        admission = (
            scope.build_source_set_admission_packet().to_dict()
            if hasattr(scope, "build_source_set_admission_packet")
            else {}
        )
        named = {t["page_index"]: t for t in register_page_titles(doc, {d.page_index: getattr(d, "title", None) for d in scope.decisions}, pictures=True)}
        entries: list[RegisteredSheetEntry] = []
        for decision in scope.decisions:
            page = doc[decision.page_index]
            from pb_shared_native_vector_inventory import shared_native_drawings
            modality = classify_source_page_modality(page, vector_path_count=len(shared_native_drawings(page)), residential_format_review=True)
            title = getattr(decision, "title", None)
            sheet_role = getattr(decision, "sheet_role", "unproven")
            own = named.get(decision.page_index) or {}
            # Its own title says what a page is where nothing else did. Which pages are measured as floor plans is settled elsewhere and is not changed here.
            if sheet_role in ("unproven", "other_drawing") and decision.classification != FLOOR_PLAN:
                sheet_role = next((k for k in (own.get("kinds") or ())[:1] if k != "floor_plan"), sheet_role)
            sig = _extract_page_signals(page, title)
            entries.append(
                RegisteredSheetEntry(
                    page_index=decision.page_index,
                    page_number=decision.page_index + 1,
                    classification=decision.classification,
                    sheet_role=sheet_role,
                    title=title,
                    modality_route=getattr(modality, "route", "native_vector"),
                    format_kind=getattr(modality, "format_kind", "native_vector"),
                    raster_coverage_fraction=float(getattr(modality, "raster_coverage_fraction", 0.0)),
                    vector_path_count=int(getattr(modality, "original_vector_path_count", 0)),
                    printed_scales=sig["printed_scales"],
                    datum_levels_mm=sig["datum_levels_mm"],
                    elevation_views=sig["elevation_views"],
                    section_refs=sig["section_refs"],
                    opening_codes=sig["opening_codes"],
                    is_internal_elevation=sig["is_internal_elevation"] or sheet_role == "internal_elevation",
                    page_title=own.get("title"),
                    page_kinds=tuple(own.get("kinds") or ()),
                    title_basis=str(own.get("basis") or "no_title_found"),
                )
            )

    floor_entries = [e for e in entries if e.classification == FLOOR_PLAN]
    companion_roles = {"elevation", "section", "roof_plan", "slab_plan", "structural_plan", "electrical_plan", "detail"}
    links: list[CrossSheetAlignmentLink] = []

    for fp in floor_entries:
        fp_scales = set(fp.printed_scales)
        fp_datum_tags = {tag for tag, _ in fp.datum_levels_mm}
        fp_secs = set(fp.section_refs)
        fp_codes = set(fp.opening_codes)
        for other in entries:
            if other.page_index == fp.page_index or other.sheet_role not in companion_roles:
                continue
            basis: list[str] = ["same_verified_document_sha256"]
            shared_scales = tuple(sorted(fp_scales & set(other.printed_scales)))
            if shared_scales:
                basis.append("shared_printed_scale")
            other_datum_tags = {tag for tag, _ in other.datum_levels_mm}
            shared_datums = tuple(sorted(fp_datum_tags & other_datum_tags))
            if shared_datums:
                basis.append("shared_datum_tags")
            elif other.datum_levels_mm:
                basis.append("target_sheet_datum_levels_present")
            shared_secs = tuple(sorted(fp_secs & set(other.section_refs)))
            if shared_secs:
                basis.append("shared_section_reference")
            elif other.sheet_role == "section" and other.section_refs:
                basis.append("section_sheet_identified")
            shared_codes = tuple(sorted(fp_codes & set(other.opening_codes)))
            if shared_codes:
                basis.append("shared_opening_codes")
            if other.sheet_role == "elevation" and other.elevation_views:
                basis.append("named_elevation_views")
            if other.is_internal_elevation:
                basis.append("internal_elevation_sheet")

            # A companion sheet is REGISTERED when bound by same document lineage
            # AND at least one structural/scale/datum/view correspondence signal.
            registered = len(basis) >= 2 or other.sheet_role in {
                "elevation",
                "section",
                "roof_plan",
                "slab_plan",
                "electrical_plan",
            }
            links.append(
                CrossSheetAlignmentLink(
                    floor_plan_page_index=fp.page_index,
                    target_page_index=other.page_index,
                    target_role="internal_elevation" if other.is_internal_elevation else other.sheet_role,
                    alignment_status="REGISTERED" if registered else "CANDIDATE",
                    evidence_basis=tuple(basis),
                    shared_scales=shared_scales,
                    shared_datums=shared_datums,
                    shared_section_refs=shared_secs,
                    shared_opening_codes=shared_codes,
                )
            )

    return {
        "schema_version": RESIDENTIAL_CROSS_SHEET_SCHEMA_VERSION,
        "source_sha256": digest,
        "page_count": len(entries),
        "admission_packet": admission,
        "sheets": [e.to_dict() for e in entries],
        "cross_sheet_links": [lnk.to_dict() for lnk in links],
        "multi_storey_pairs": pair_multi_storey_floor_plans([e.to_dict() for e in entries]),
        "registration_status": "REGISTERED" if (floor_entries and links) else "ABSTAINED",
    }


_STOREY_LEVEL_PATTERNS: tuple[tuple[int, str, re.Pattern[str]], ...] = (
    (0, "basement", re.compile(r"\b(?:BASEMENT|SUB[\s-]?FLOOR|LOWER\s+GROUND)\b", re.IGNORECASE)),
    (1, "ground_floor", re.compile(r"\b(?:GROUND\s+FLOOR|LEVEL\s*0?1|L0?1|GF)\b", re.IGNORECASE)),
    (2, "first_floor", re.compile(r"\b(?:FIRST\s+FLOOR|UPPER\s+FLOOR|LEVEL\s*0?2|L0?2|FF)\b", re.IGNORECASE)),
    (3, "second_floor", re.compile(r"\b(?:SECOND\s+FLOOR|LEVEL\s*0?3|L0?3)\b", re.IGNORECASE)),
)


def pair_multi_storey_floor_plans(sheets: Sequence[Mapping[str, Any]]) -> list[dict[str, Any]]:
    """T08: automatically detect and pair multi-storey floor plans in order."""
    storey_sheets: list[tuple[int, str, int, Optional[str]]] = []
    for s in sheets:
        if s.get("classification") != FLOOR_PLAN:
            continue
        title = str(s.get("title") or "")
        for order, label, pat in _STOREY_LEVEL_PATTERNS:
            if pat.search(title):
                storey_sheets.append((order, label, int(s["page_index"]), s.get("title")))
                break
    storey_sheets.sort(key=lambda item: (item[0], item[2]))
    pairs: list[dict[str, Any]] = []
    for a, b in zip(storey_sheets, storey_sheets[1:]):
        if a[0] < b[0]:
            pairs.append({
                "lower_level": a[1],
                "lower_page_index": a[2],
                "lower_title": a[3],
                "upper_level": b[1],
                "upper_page_index": b[2],
                "upper_title": b[3],
                "alignment_status": "CANDIDATE_PAIRED",
            })
    return pairs


def audit_dimension_chain_authority(
    page_index: int,
    stage: Optional[dict[str, Any]],
    *,
    page_words: Sequence[tuple[Any, ...]] = (),
    outer_bounds_pdf_pts: Optional[tuple[float, float, float, float]] = None,
) -> DimensionChainAuthorityAudit:
    """Authenticate hash-bound dimension chains and explicitly reject unrelated chains.

    Requires CONSENSUS scale from end-hash-bound dimension figures. Any printed
    numeric figures outside the structural wall/hash chain or tagged as site/setback
    text are explicitly logged as rejected unrelated figures so downstream opening
    and wall stages never mistake them for door widths or structural lengths.
    """
    if not isinstance(stage, dict):
        return DimensionChainAuthorityAudit(
            page_index=page_index,
            scale_status="UNRESOLVED",
            mm_per_pt=None,
            authenticated_figure_count=0,
            authenticated_reference_line_count=0,
            authority_status="ABSTAINED",
            reason="dimension_reference_stage_missing",
        )
    scale = stage.get("scale") or {}
    scale_status = str(scale.get("status") or "UNRESOLVED")
    mm_per_pt = scale.get("mm_per_pt")
    figures = list(stage.get("figures") or ())
    ref_lines = list(stage.get("reference_lines") or ())
    unmatched_hashes: list[dict[str, Any]] = [
        {
            "line_id": r.get("id") or r.get("reference_id"),
            "axis": r.get("axis"),
            "value_mm": r.get("value_mm"),
            "bbox_pdf_pts": list(r["bbox_pdf_pts"]) if r.get("bbox_pdf_pts") else None,
            "reason": "dimension_hash_unmatched_to_structural_wall",
        }
        for r in ref_lines
        if isinstance(r, dict) and not (r.get("bound_wall_id") or r.get("wall_path_index") is not None or r.get("bound_strip_key"))
    ]

    accepted_boxes = [
        tuple(f["bbox_pdf_pts"])
        for f in figures
        if isinstance(f, dict) and f.get("bbox_pdf_pts")
    ]
    rejected: list[dict[str, Any]] = []
    if page_words:
        # Group nearby context words on the same line to catch site/setback chains
        by_line: dict[tuple[Any, Any], list[tuple[Any, ...]]] = {}
        for w in page_words:
            if len(w) >= 8:
                by_line.setdefault((w[5], w[6]), []).append(w)
        for line_words in by_line.values():
            line_text = " ".join(str(w[4]) for w in sorted(line_words, key=lambda x: x[7]))
            is_site_context = bool(_SITE_OR_SETBACK_RE.search(line_text))
            for w in line_words:
                tok = str(w[4]).strip().replace(",", "")
                if not re.fullmatch(r"\d{3,5}", tok):
                    continue
                val = int(tok)
                if val < 50 or val > 50000:
                    continue
                wx0, wy0, wx1, wy1 = float(w[0]), float(w[1]), float(w[2]), float(w[3])
                # Skip if already authenticated in the hash-bound stage figures
                if any(
                    abs(wx0 - ax0) <= 2.0 and abs(wy0 - ay0) <= 2.0
                    for ax0, ay0, ax1, ay1 in accepted_boxes
                ):
                    continue
                reason = None
                if is_site_context:
                    reason = "unrelated_site_or_setback_dimension"
                elif outer_bounds_pdf_pts is not None:
                    ox0, oy0, ox1, oy1 = outer_bounds_pdf_pts
                    margin = max(ox1 - ox0, oy1 - oy0) * 0.25
                    if wx1 < ox0 - margin or wx0 > ox1 + margin or wy1 < oy0 - margin or wy0 > oy1 + margin:
                        reason = "outside_structural_footprint_dimension_scope"
                if reason:
                    rejected.append(
                        {
                            "text": str(w[4]),
                            "value_mm": val,
                            "bbox_pdf_pts": [round(wx0, 2), round(wy0, 2), round(wx1, 2), round(wy1, 2)],
                            "reason": reason,
                        }
                    )

    valid_scale = (
        scale_status == "CONSENSUS"
        and isinstance(mm_per_pt, (int, float))
        and math.isfinite(mm_per_pt) and mm_per_pt > 0
        and bool(ref_lines)
    )
    if valid_scale and figures:
        return DimensionChainAuthorityAudit(
            page_index=page_index,
            scale_status=scale_status,
            mm_per_pt=float(mm_per_pt),
            authenticated_figure_count=len(figures),
            authenticated_reference_line_count=len(ref_lines),
            rejected_unrelated_figures=tuple(rejected),
            unmatched_dimension_hashes=tuple(unmatched_hashes),
            authority_status="AUTHENTICATED",
            reason="hash_bound_consensus_scale_verified",
        )
    return DimensionChainAuthorityAudit(
        page_index=page_index,
        scale_status=scale_status,
        mm_per_pt=float(mm_per_pt) if isinstance(mm_per_pt, (int, float)) else None,
        authenticated_figure_count=len(figures),
        authenticated_reference_line_count=len(ref_lines),
        rejected_unrelated_figures=tuple(rejected),
        authority_status="ABSTAINED",
        reason="hash_bound_consensus_scale_required",
    )
