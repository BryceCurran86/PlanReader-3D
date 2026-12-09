"""Universal real-PDF RCP ceiling & cold-room/open-plan extraction bridge (AG17 / AG21 / AG23).

Zero job-specific identifiers, room names, page numbers, coordinates, or benchmark values.
Reads raw PDF bytes via ``pb_source_rcp_ceiling_correspondence_registrar.rcp_set_evidence``
and produces a producer-sealed, structured multi-sheet RCP inventory that:
- Separates resolved single-material closed RCP regions from insulated cold-room/panel
  enclosures (identified purely by legend description keywords),
- Explicitly preserves open-plan multi-mark regions as ``ABSTAINED``
  (``multiple_ceiling_marks_without_documented_division``) rather than inventing walls
  or dividing lines,
- Reports independently figured RCP ceiling extents (width x depth in mm -> m²) without
  copying floor area.

Producer-sealed (`commercial_projection_allowed=False`, `takeoff_eligible=False`).
"""
from __future__ import annotations

from dataclasses import dataclass
import hashlib
from typing import Any, Mapping, Tuple

from pb_migration_contracts import EvidenceResolutionStatus, stable_contract_id
from pb_source_rcp_ceiling_correspondence_registrar import rcp_set_evidence
from pb_source_rcp_closed_ceiling_region_producer import STATUS_RESOLVED

SCHEMA_VERSION = "1.0.0"
_PDF_BRIDGE_SEAL = object()

_INSULATED_PANEL_KEYWORDS = (
    "coldroom",
    "cold room",
    "coolroom",
    "cool room",
    "freezer",
    "insulated panel",
    "insulated coldroom",
)


def _is_insulated_panel_desc(desc: str) -> bool:
    low = " ".join(str(desc or "").lower().split())
    return any(kw in low for kw in _INSULATED_PANEL_KEYWORDS)


@dataclass(frozen=True)
class ExtractedRcpCeilingRegion:
    region_index: int
    rcp_page_no: int
    material_code: str
    material_description: str
    ceiling_height_mm: float
    hole_count: int
    is_insulated_coldroom_panel: bool

    def to_dict(self) -> Mapping[str, Any]:
        return {
            "region_index": self.region_index,
            "rcp_page_no": self.rcp_page_no,
            "material_code": self.material_code,
            "material_description": self.material_description,
            "ceiling_height_mm": self.ceiling_height_mm,
            "hole_count": self.hole_count,
            "is_insulated_coldroom_panel": self.is_insulated_coldroom_panel,
        }


@dataclass(frozen=True)
class ExtractedOpenPlanRcpRegion:
    region_index: int
    rcp_page_no: int
    distinct_marks: Tuple[Tuple[str, float], ...]
    reason_code: str

    def to_dict(self) -> Mapping[str, Any]:
        return {
            "region_index": self.region_index,
            "rcp_page_no": self.rcp_page_no,
            "distinct_marks": [[c, h] for c, h in self.distinct_marks],
            "reason_code": self.reason_code,
        }


@dataclass(frozen=True)
class ExtractedFiguredRcpExtent:
    rcp_page_no: int
    material_code: str
    material_description: str
    ceiling_height_mm: float
    width_mm: float
    depth_mm: float
    figured_area_m2: float
    is_insulated_coldroom_panel: bool

    def to_dict(self) -> Mapping[str, Any]:
        return {
            "rcp_page_no": self.rcp_page_no,
            "material_code": self.material_code,
            "material_description": self.material_description,
            "ceiling_height_mm": self.ceiling_height_mm,
            "width_mm": self.width_mm,
            "depth_mm": self.depth_mm,
            "figured_area_m2": self.figured_area_m2,
            "is_insulated_coldroom_panel": self.is_insulated_coldroom_panel,
        }


@dataclass(frozen=True)
class PdfMultiSheetRcpInventoryReceipt:
    receipt_id: str
    source_sha256: str
    status: EvidenceResolutionStatus
    reason_code: str
    rcp_pages: Tuple[int, ...] = ()
    registered_target_pages: Tuple[int, ...] = ()
    legend_codes: Mapping[str, str] = None  # type: ignore[assignment]
    resolved_regions: Tuple[ExtractedRcpCeilingRegion, ...] = ()
    coldroom_panel_regions: Tuple[ExtractedRcpCeilingRegion, ...] = ()
    open_plan_abstained_regions: Tuple[ExtractedOpenPlanRcpRegion, ...] = ()
    figured_extents: Tuple[ExtractedFiguredRcpExtent, ...] = ()
    schema_version: str = SCHEMA_VERSION
    commercial_projection_allowed: bool = False
    takeoff_eligible: bool = False
    _seal: object = None

    def __post_init__(self) -> None:
        if self._seal is not _PDF_BRIDGE_SEAL:
            raise TypeError("PdfMultiSheetRcpInventoryReceipt is producer-owned")

    def to_dict(self) -> Mapping[str, Any]:
        return {
            "receipt_id": self.receipt_id,
            "source_sha256": self.source_sha256,
            "status": self.status.value,
            "reason_code": self.reason_code,
            "rcp_pages": list(self.rcp_pages),
            "registered_target_pages": list(self.registered_target_pages),
            "legend_codes": dict(self.legend_codes or {}),
            "resolved_regions": [r.to_dict() for r in self.resolved_regions],
            "coldroom_panel_regions": [r.to_dict() for r in self.coldroom_panel_regions],
            "open_plan_abstained_regions": [r.to_dict() for r in self.open_plan_abstained_regions],
            "figured_extents": [e.to_dict() for e in self.figured_extents],
            "schema_version": self.schema_version,
            "commercial_projection_allowed": self.commercial_projection_allowed,
            "takeoff_eligible": self.takeoff_eligible,
        }


def extract_multisheet_rcp_inventory_from_pdf(
    source_bytes: bytes,
    *,
    expected_source_sha256: str | None = None,
) -> PdfMultiSheetRcpInventoryReceipt:
    """Extract structured multi-sheet RCP ceiling regions and figured extents from raw PDF bytes."""
    if type(source_bytes) is not bytes or not source_bytes:
        rid = stable_contract_id("pdf_rcp_bridge", {"reason": "empty_bytes"}, digest_chars=24)
        return PdfMultiSheetRcpInventoryReceipt(
            receipt_id=rid,
            source_sha256="",
            status=EvidenceResolutionStatus.ABSTAINED,
            reason_code="invalid_or_empty_pdf_bytes",
            legend_codes={},
            _seal=_PDF_BRIDGE_SEAL,
        )

    sha = hashlib.sha256(source_bytes).hexdigest()
    if expected_source_sha256 is not None:
        if type(expected_source_sha256) is not str or sha != expected_source_sha256.lower():
            rid = stable_contract_id("pdf_rcp_bridge", {"sha": sha, "reason": "sha_mismatch"}, digest_chars=24)
            return PdfMultiSheetRcpInventoryReceipt(
                receipt_id=rid,
                source_sha256=sha,
                status=EvidenceResolutionStatus.ABSTAINED,
                reason_code="source_sha256_mismatch",
                legend_codes={},
                _seal=_PDF_BRIDGE_SEAL,
            )

    ev = rcp_set_evidence(source_bytes)
    if not ev.rcp_pages:
        rid = stable_contract_id("pdf_rcp_bridge", {"sha": sha, "reason": "no_rcp"}, digest_chars=24)
        return PdfMultiSheetRcpInventoryReceipt(
            receipt_id=rid,
            source_sha256=sha,
            status=EvidenceResolutionStatus.ABSTAINED,
            reason_code="no_reflected_ceiling_plan_pages_detected",
            legend_codes={},
            _seal=_PDF_BRIDGE_SEAL,
        )

    registered_pages = tuple(sorted(ev.registered.keys()))
    legend_codes: dict[str, str] = {}
    resolved_regions: list[ExtractedRcpCeilingRegion] = []
    coldroom_regions: list[ExtractedRcpCeilingRegion] = []
    open_plan_regions: list[ExtractedOpenPlanRcpRegion] = []
    seen_rcp_pages: set[int] = set()

    for _pg, regs in sorted(ev.registered.items()):
        for reg in regs:
            if reg.rcp_page_no in seen_rcp_pages:
                continue
            seen_rcp_pages.add(reg.rcp_page_no)
            for k, v in reg.codes.items():
                legend_codes[str(k)] = str(v)
            for idx, r in enumerate(reg.regions):
                if r.status == STATUS_RESOLVED and r.material_code and r.ceiling_height_mm is not None:
                    code = str(r.material_code)
                    desc = str(reg.codes.get(code, ""))
                    is_cold = _is_insulated_panel_desc(desc)
                    item = ExtractedRcpCeilingRegion(
                        region_index=idx,
                        rcp_page_no=reg.rcp_page_no,
                        material_code=code,
                        material_description=desc,
                        ceiling_height_mm=float(r.ceiling_height_mm),
                        hole_count=len(r.hole_rings_pdf_pts),
                        is_insulated_coldroom_panel=is_cold,
                    )
                    if is_cold:
                        coldroom_regions.append(item)
                    else:
                        resolved_regions.append(item)
                else:
                    distinct_marks = tuple(sorted({(str(m.code), float(m.height_mm)) for m in r.marks}))
                    if len(distinct_marks) > 1:
                        open_plan_regions.append(
                            ExtractedOpenPlanRcpRegion(
                                region_index=idx,
                                rcp_page_no=reg.rcp_page_no,
                                distinct_marks=distinct_marks,
                                reason_code="multiple_ceiling_marks_without_documented_division",
                            )
                        )

    # Deduplicate figured extents across target plan pages
    seen_ext: set[tuple] = set()
    figured_extents: list[ExtractedFiguredRcpExtent] = []
    for _pg, mapped_list in sorted(ev.by_target_page.items()):
        for m in mapped_list:
            e = m.extent
            code = str(e.region.material_code or "")
            h = float(e.region.ceiling_height_mm or 0.0)
            sig = (m.rcp_page_no, code, round(h, 2), round(e.width_mm, 2), round(e.depth_mm, 2), round(e.figured_area_m2, 6), m.rcp_native_box)
            if sig in seen_ext:
                continue
            seen_ext.add(sig)
            figured_extents.append(
                ExtractedFiguredRcpExtent(
                    rcp_page_no=m.rcp_page_no,
                    material_code=code,
                    material_description=str(m.material_description or ""),
                    ceiling_height_mm=h,
                    width_mm=float(e.width_mm),
                    depth_mm=float(e.depth_mm),
                    figured_area_m2=float(e.figured_area_m2),
                    is_insulated_coldroom_panel=_is_insulated_panel_desc(m.material_description),
                )
            )

    status = (
        EvidenceResolutionStatus.CANDIDATE
        if (resolved_regions or coldroom_regions or figured_extents)
        else EvidenceResolutionStatus.ABSTAINED
    )
    rid = stable_contract_id(
        "pdf_rcp_bridge",
        {
            "sha": sha,
            "rcp_pages": ev.rcp_pages,
            "resolved": len(resolved_regions),
            "coldroom": len(coldroom_regions),
            "open_plan": len(open_plan_regions),
            "figured": len(figured_extents),
        },
        digest_chars=24,
    )
    return PdfMultiSheetRcpInventoryReceipt(
        receipt_id=rid,
        source_sha256=sha,
        status=status,
        reason_code="pdf_multisheet_rcp_inventory_extracted" if status == EvidenceResolutionStatus.CANDIDATE else "no_resolved_rcp_regions",
        rcp_pages=tuple(ev.rcp_pages),
        registered_target_pages=registered_pages,
        legend_codes=dict(sorted(legend_codes.items())),
        resolved_regions=tuple(resolved_regions),
        coldroom_panel_regions=tuple(coldroom_regions),
        open_plan_abstained_regions=tuple(open_plan_regions),
        figured_extents=tuple(figured_extents),
        commercial_projection_allowed=False,
        takeoff_eligible=False,
        _seal=_PDF_BRIDGE_SEAL,
    )
