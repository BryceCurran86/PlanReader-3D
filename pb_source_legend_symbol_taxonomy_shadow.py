"""Producer-Owned Source Plan Legend Symbol Taxonomy & Graphical Key Disambiguation Shadow Authority.

Workstream C Item 26:
Detects drawing legend viewports, builds project symbol taxonomies (electrical,
plumbing, HVAC, fire), and quarantines legend boxes to prevent legend symbols
and swatches from falsely injecting ghost walls and fixtures into plan space.

Non-negotiable invariants:
- Shadow mode: candidate status only, non-publishing, zero commercial projection.
- Preserves 2.5 pt snap tolerance and byte-for-byte customer retention.
- No benchmark gold dependencies or project-name heuristics.
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import Enum
import math
from typing import Any, Dict, List, Mapping, Optional, Sequence, Tuple

from pb_migration_contracts import (
    EvidenceResolutionStatus,
    stable_contract_id,
)

SCHEMA_VERSION = "1.0.0"

_LEGEND_SEAL = object()


def _valid_token(value: object) -> bool:
    return type(value) is str and bool(value) and value == value.strip()


def _valid_sha256(value: object) -> bool:
    return (
        type(value) is str
        and len(value) == 64
        and all(c in "0123456789abcdefABCDEF" for c in value)
    )


def _valid_bbox(bbox: object) -> bool:
    if not isinstance(bbox, tuple) or len(bbox) != 4:
        return False
    if any(type(v) not in (int, float) or not math.isfinite(v) for v in bbox):
        return False
    return bbox[0] < bbox[2] and bbox[1] < bbox[3]


class LegendCategory(str, Enum):
    WALL_TYPES = "WALL_TYPES"
    FLOOR_FINISHES = "FLOOR_FINISHES"
    CEILING_FINISHES = "CEILING_FINISHES"
    ELECTRICAL_SYMBOLS = "ELECTRICAL_SYMBOLS"
    MECHANICAL_HVAC = "MECHANICAL_HVAC"
    PLUMBING_FIXTURES = "PLUMBING_FIXTURES"
    FIRE_SERVICES = "FIRE_SERVICES"


@dataclass(frozen=True)
class SymbolTaxonomyEntry:
    symbol_code: str
    description: str
    category: LegendCategory
    swatch_box: Tuple[float, float, float, float]

    def to_dict(self) -> Mapping[str, Any]:
        return {
            "symbol_code": self.symbol_code,
            "description": self.description,
            "category": self.category.value,
            "swatch_box": list(self.swatch_box),
        }


@dataclass(frozen=True)
class LegendViewportRecord:
    viewport_id: str
    sheet_id: str
    bbox: Tuple[float, float, float, float]
    category: LegendCategory
    symbol_count: int
    symbols: Tuple[SymbolTaxonomyEntry, ...]

    def to_dict(self) -> Mapping[str, Any]:
        return {
            "viewport_id": self.viewport_id,
            "sheet_id": self.sheet_id,
            "bbox": list(self.bbox),
            "category": self.category.value,
            "symbol_count": self.symbol_count,
            "symbols": [s.to_dict() for s in self.symbols],
        }

    def contains_point(self, pt: Tuple[float, float]) -> bool:
        min_x, min_y, max_x, max_y = self.bbox
        return min_x <= pt[0] <= max_x and min_y <= pt[1] <= max_y


@dataclass(frozen=True)
class PlanLegendSymbolTaxonomyReceipt:
    receipt_id: str
    document_id: str
    revision_id: str
    source_sha256: str
    total_legend_boxes_count: int
    total_registered_symbols: int
    viewports: Tuple[LegendViewportRecord, ...]
    status: EvidenceResolutionStatus
    schema_version: str = SCHEMA_VERSION
    commercial_projection_allowed: bool = False
    takeoff_eligible: bool = False
    _seal: object = None

    def __post_init__(self) -> None:
        if self._seal is not _LEGEND_SEAL:
            raise TypeError("PlanLegendSymbolTaxonomyReceipt is producer-owned")

    def to_dict(self) -> Mapping[str, Any]:
        return {
            "receipt_id": self.receipt_id,
            "document_id": self.document_id,
            "revision_id": self.revision_id,
            "source_sha256": self.source_sha256,
            "total_legend_boxes_count": self.total_legend_boxes_count,
            "total_registered_symbols": self.total_registered_symbols,
            "viewports": [v.to_dict() for v in self.viewports],
            "status": self.status.value,
            "schema_version": self.schema_version,
            "commercial_projection_allowed": self.commercial_projection_allowed,
            "takeoff_eligible": self.takeoff_eligible,
        }


class SourceLegendSymbolTaxonomyShadowAuthority:
    """Manages legend viewports, quarantining legend regions and cataloging symbol keys."""

    def __init__(self, snap_tolerance_pt: float = 2.5) -> None:
        if (
            type(snap_tolerance_pt) not in (int, float)
            or not math.isfinite(snap_tolerance_pt)
            or snap_tolerance_pt < 0
        ):
            raise ValueError("snap_tolerance_pt must be a non-negative finite number")
        self.snap_tolerance_pt = float(snap_tolerance_pt)

    def register_legend_viewport(
        self,
        *,
        sheet_id: str,
        bbox: Tuple[float, float, float, float],
        category: LegendCategory,
        symbols: Sequence[Tuple[str, str, Tuple[float, float, float, float]]],
    ) -> LegendViewportRecord:
        if not _valid_token(sheet_id):
            raise ValueError("sheet_id must be a non-empty unpadded string")
        if not _valid_bbox(bbox):
            raise ValueError("bbox must be finite (x0, y0, x1, y1) with x0 < x1 and y0 < y1")
        if not isinstance(category, LegendCategory):
            raise ValueError("category must be a LegendCategory")

        entries: List[SymbolTaxonomyEntry] = []
        seen_codes: Dict[str, str] = {}
        for item in symbols:
            if not isinstance(item, tuple) or len(item) != 3:
                raise ValueError("symbol entry must be (code, description, swatch_box)")
            code, desc, swatch = item
            if not _valid_token(code) or not _valid_token(desc) or not _valid_bbox(swatch):
                raise ValueError("invalid symbol taxonomy entry")
            norm_code = code.upper()
            norm_desc = " ".join(desc.split())
            prior = seen_codes.get(norm_code)
            if prior is not None and prior != norm_desc:
                raise ValueError(f"conflicting legend description for symbol code {code}")
            seen_codes[norm_code] = norm_desc
            entries.append(
                SymbolTaxonomyEntry(
                    symbol_code=code,
                    description=desc,
                    category=category,
                    swatch_box=swatch,
                )
            )

        symbol_signature = tuple(
            sorted((e.symbol_code, e.description, e.swatch_box) for e in entries)
        )
        v_id = stable_contract_id(
            "LEGEND_VIEWPORT",
            (sheet_id, bbox, category.value, len(entries), symbol_signature),
        )

        return LegendViewportRecord(
            viewport_id=v_id,
            sheet_id=sheet_id,
            bbox=bbox,
            category=category,
            symbol_count=len(entries),
            symbols=tuple(entries),
        )

    def is_point_quarantined_in_legend(
        self,
        pt: Tuple[float, float],
        viewports: Sequence[LegendViewportRecord],
    ) -> bool:
        return any(v.contains_point(pt) for v in viewports)

    def resolve_finish_code_from_legend(
        self,
        code: str,
        viewports: Sequence[LegendViewportRecord],
        *,
        category: Optional[LegendCategory] = None,
    ) -> Optional[SymbolTaxonomyEntry]:
        """Resolve a finish/material symbol code from registered legend viewports.

        Fails closed (returns ``None``) if absent or if conflicting descriptions
        exist across legend boxes for the same code.
        """
        if not _valid_token(code):
            return None
        target = code.upper()
        matched: List[SymbolTaxonomyEntry] = []
        descriptions: set[str] = set()
        for vp in viewports:
            if category is not None and vp.category != category:
                continue
            for entry in vp.symbols:
                if entry.symbol_code.upper() == target:
                    matched.append(entry)
                    descriptions.add(" ".join(entry.description.split()).upper())
        if not matched or len(descriptions) != 1:
            return None
        return matched[0]

    def compile_taxonomy_receipt(
        self,
        *,
        document_id: str,
        revision_id: str,
        source_sha256: str,
        viewports: Sequence[LegendViewportRecord],
    ) -> PlanLegendSymbolTaxonomyReceipt:
        if not _valid_token(document_id) or not _valid_token(revision_id) or not _valid_sha256(source_sha256):
            raise ValueError("document_id, revision_id, and 64-hex source_sha256 are required")
        v_tuple = tuple(viewports)
        seen_vp: set[str] = set()
        for vp in v_tuple:
            if type(vp) is not LegendViewportRecord:
                raise ValueError("invalid LegendViewportRecord")
            if vp.viewport_id in seen_vp:
                raise ValueError(f"duplicate legend viewport_id: {vp.viewport_id}")
            seen_vp.add(vp.viewport_id)
        total_boxes = len(v_tuple)
        total_symbols = sum(v.symbol_count for v in v_tuple)

        vp_signature = tuple(sorted(v.viewport_id for v in v_tuple))
        receipt_id = stable_contract_id(
            "LEGEND_RECEIPT",
            (document_id, revision_id, source_sha256.lower(), total_boxes, total_symbols, vp_signature),
        )

        status = EvidenceResolutionStatus.CANDIDATE if total_boxes > 0 else EvidenceResolutionStatus.ABSTAINED

        return PlanLegendSymbolTaxonomyReceipt(
            receipt_id=receipt_id,
            document_id=document_id,
            revision_id=revision_id,
            source_sha256=source_sha256,
            total_legend_boxes_count=total_boxes,
            total_registered_symbols=total_symbols,
            viewports=v_tuple,
            status=status,
            schema_version=SCHEMA_VERSION,
            commercial_projection_allowed=False,
            takeoff_eligible=False,
            _seal=_LEGEND_SEAL,
        )
