"""Producer-Owned Source Wall Material Hatch Pattern Semantic Binding Shadow Authority.

Workstream A Item 5:
Classifies 2D vector hatch patterns (diagonal hatching, cross-hatch, stipple,
solid fill, insulated zig-zag) within closed wall boundaries to bind architectural/
structural material specifications (concrete, brickwork, CMU, stud drywall, insulated sandwich panel).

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

_HATCH_SEAL = object()


def _valid_token(value: object) -> bool:
    return type(value) is str and bool(value) and value == value.strip()


def _valid_sha256(value: object) -> bool:
    return (
        type(value) is str
        and len(value) == 64
        and all(c in "0123456789abcdefABCDEF" for c in value)
    )


class WallHatchType(str, Enum):
    SOLID_FILL = "SOLID_FILL"
    DIAGONAL_SINGLE = "DIAGONAL_SINGLE"
    CROSS_HATCH_DIAMOND = "CROSS_HATCH_DIAMOND"
    STIPPLE_DOTS = "STIPPLE_DOTS"
    INSULATION_BATT_OR_ZIGZAG = "INSULATION_BATT_OR_ZIGZAG"
    EMPTY_OR_UNHATCHED = "EMPTY_OR_UNHATCHED"


@dataclass(frozen=True)
class WallMaterialBindingRecord:
    wall_id: str
    detected_hatch: WallHatchType
    bound_material: str
    confidence: float
    hatch_line_count: int
    is_structural: bool
    spacing_pt: float

    def to_dict(self) -> Mapping[str, Any]:
        return {
            "wall_id": self.wall_id,
            "detected_hatch": self.detected_hatch.value,
            "bound_material": self.bound_material,
            "confidence": self.confidence,
            "hatch_line_count": self.hatch_line_count,
            "is_structural": self.is_structural,
            "spacing_pt": self.spacing_pt,
        }


@dataclass(frozen=True)
class WallMaterialBindingReceipt:
    receipt_id: str
    document_id: str
    revision_id: str
    source_sha256: str
    total_walls_evaluated: int
    bound_materials_count: int
    unhatched_count: int
    bindings: Tuple[WallMaterialBindingRecord, ...]
    status: EvidenceResolutionStatus
    schema_version: str = SCHEMA_VERSION
    commercial_projection_allowed: bool = False
    takeoff_eligible: bool = False
    _seal: object = None

    def __post_init__(self) -> None:
        if self._seal is not _HATCH_SEAL:
            raise TypeError("WallMaterialBindingReceipt is producer-owned")

    def to_dict(self) -> Mapping[str, Any]:
        return {
            "receipt_id": self.receipt_id,
            "document_id": self.document_id,
            "revision_id": self.revision_id,
            "source_sha256": self.source_sha256,
            "total_walls_evaluated": self.total_walls_evaluated,
            "bound_materials_count": self.bound_materials_count,
            "unhatched_count": self.unhatched_count,
            "bindings": [b.to_dict() for b in self.bindings],
            "status": self.status.value,
            "schema_version": self.schema_version,
            "commercial_projection_allowed": self.commercial_projection_allowed,
            "takeoff_eligible": self.takeoff_eligible,
        }


class SourceWallMaterialHatchPatternBindingShadowAuthority:
    """Binds vector hatch patterns within wall boundaries to semantic materials."""

    def __init__(self, snap_tolerance_pt: float = 2.5) -> None:
        if (
            type(snap_tolerance_pt) not in (int, float)
            or not math.isfinite(snap_tolerance_pt)
            or snap_tolerance_pt < 0
        ):
            raise ValueError("snap_tolerance_pt must be a non-negative finite number")
        self.snap_tolerance_pt = float(snap_tolerance_pt)

    def bind_wall_hatch(
        self,
        *,
        wall_id: str,
        hatch_type: WallHatchType,
        interior_lines_count: int = 0,
        average_spacing_pt: float = 0.0,
    ) -> WallMaterialBindingRecord:
        if not _valid_token(wall_id):
            raise ValueError("wall_id must be a non-empty unpadded string")
        if not isinstance(hatch_type, WallHatchType):
            raise ValueError("hatch_type must be a WallHatchType")
        if type(interior_lines_count) is not int or interior_lines_count < 0:
            raise ValueError("interior_lines_count must be a non-negative int")
        if (
            type(average_spacing_pt) not in (int, float)
            or not math.isfinite(average_spacing_pt)
            or average_spacing_pt < 0
        ):
            raise ValueError("average_spacing_pt must be a non-negative finite number")

        if hatch_type == WallHatchType.SOLID_FILL:
            mat = "REINFORCED_CONCRETE"
            conf = 0.95
            is_struct = True
        elif hatch_type == WallHatchType.DIAGONAL_SINGLE:
            mat = "BRICK_MASONRY"
            conf = 0.90 if interior_lines_count >= 3 else 0.70
            is_struct = True
        elif hatch_type == WallHatchType.CROSS_HATCH_DIAMOND:
            mat = "CONCRETE_MASONRY_UNIT"
            conf = 0.92 if interior_lines_count >= 4 else 0.75
            is_struct = True
        elif hatch_type == WallHatchType.STIPPLE_DOTS:
            mat = "CAST_IN_PLACE_CONCRETE"
            conf = 0.88
            is_struct = True
        elif hatch_type == WallHatchType.INSULATION_BATT_OR_ZIGZAG:
            mat = "INSULATED_SANDWICH_PANEL"
            conf = 0.94
            is_struct = True
        else:
            mat = "LIGHTWEIGHT_STUD_DRYWALL"
            conf = 0.60
            is_struct = False

        return WallMaterialBindingRecord(
            wall_id=wall_id,
            detected_hatch=hatch_type,
            bound_material=mat,
            confidence=conf,
            hatch_line_count=interior_lines_count,
            is_structural=is_struct,
            spacing_pt=round(float(average_spacing_pt), 4),
        )

    def bind_hatch_from_legend_swatch(
        self,
        *,
        surface_id: str,
        hatch_type: WallHatchType,
        legend_swatches: Sequence[Tuple[WallHatchType, str, str]],
        interior_lines_count: int = 0,
        average_spacing_pt: float = 0.0,
        is_structural: bool = False,
    ) -> Optional[WallMaterialBindingRecord]:
        """Bind a surface hatch pattern strictly from authenticated legend swatches.

        Each entry in ``legend_swatches`` is ``(hatch_type, material_code, description)``.
        Fails closed (returns ``None``) if no swatch matches ``hatch_type`` or if
        multiple conflicting material definitions claim the same hatch pattern.
        """
        if not _valid_token(surface_id):
            raise ValueError("surface_id must be a non-empty unpadded string")
        if not isinstance(hatch_type, WallHatchType):
            raise ValueError("hatch_type must be a WallHatchType")
        if type(interior_lines_count) is not int or interior_lines_count < 0:
            raise ValueError("interior_lines_count must be a non-negative int")
        if (
            type(average_spacing_pt) not in (int, float)
            or not math.isfinite(average_spacing_pt)
            or average_spacing_pt < 0
        ):
            raise ValueError("average_spacing_pt must be a non-negative finite number")
        if type(is_structural) is not bool:
            raise ValueError("is_structural must be bool")

        matches: set[Tuple[str, str]] = set()
        for entry in legend_swatches:
            if not isinstance(entry, tuple) or len(entry) != 3:
                raise ValueError("legend_swatches entries must be (WallHatchType, code, description)")
            sw_hatch, code, desc = entry
            if not isinstance(sw_hatch, WallHatchType) or not _valid_token(code) or not _valid_token(desc):
                raise ValueError("invalid legend swatch entry")
            if sw_hatch == hatch_type:
                matches.add((code.upper(), " ".join(desc.split())))
        if len(matches) != 1:
            return None
        code, desc = next(iter(matches))
        return WallMaterialBindingRecord(
            wall_id=surface_id,
            detected_hatch=hatch_type,
            bound_material=f"{code}:{desc}",
            confidence=0.95 if interior_lines_count >= 3 or hatch_type == WallHatchType.SOLID_FILL else 0.85,
            hatch_line_count=interior_lines_count,
            is_structural=is_structural,
            spacing_pt=round(float(average_spacing_pt), 4),
        )

    def compile_hatch_binding_receipt(
        self,
        *,
        document_id: str,
        revision_id: str,
        source_sha256: str,
        bindings: Sequence[WallMaterialBindingRecord],
    ) -> WallMaterialBindingReceipt:
        if not _valid_token(document_id) or not _valid_token(revision_id) or not _valid_sha256(source_sha256):
            raise ValueError("document_id, revision_id, and 64-hex source_sha256 are required")
        b_tuple = tuple(bindings)
        seen_ids: set[str] = set()
        for b in b_tuple:
            if type(b) is not WallMaterialBindingRecord or not _valid_token(b.wall_id):
                raise ValueError("invalid WallMaterialBindingRecord")
            if b.wall_id in seen_ids:
                raise ValueError(f"duplicate wall_id in hatch bindings: {b.wall_id}")
            seen_ids.add(b.wall_id)
        total = len(b_tuple)
        bound_count = sum(1 for b in b_tuple if b.detected_hatch != WallHatchType.EMPTY_OR_UNHATCHED)
        unhatched_count = total - bound_count

        content_digest = tuple(
            sorted(
                (
                    b.wall_id,
                    b.detected_hatch.value,
                    b.bound_material,
                    b.confidence,
                    b.hatch_line_count,
                    b.is_structural,
                    b.spacing_pt,
                )
                for b in b_tuple
            )
        )
        receipt_id = stable_contract_id(
            "WALL_HATCH_BINDING_RECEIPT",
            (document_id, revision_id, source_sha256.lower(), total, bound_count, unhatched_count, content_digest),
        )

        status = EvidenceResolutionStatus.CANDIDATE if total > 0 else EvidenceResolutionStatus.ABSTAINED

        return WallMaterialBindingReceipt(
            receipt_id=receipt_id,
            document_id=document_id,
            revision_id=revision_id,
            source_sha256=source_sha256,
            total_walls_evaluated=total,
            bound_materials_count=bound_count,
            unhatched_count=unhatched_count,
            bindings=b_tuple,
            status=status,
            schema_version=SCHEMA_VERSION,
            commercial_projection_allowed=False,
            takeoff_eligible=False,
            _seal=_HATCH_SEAL,
        )
