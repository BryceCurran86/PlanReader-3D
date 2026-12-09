"""Universal multi-sheet RCP viewport, legend, and finish-schedule alignment (AG23 / H05 / H06).

Zero job-specific identifiers, room names, page numbers, coordinates, or benchmark values.
Aligns RCP ceiling regions across multi-sheet PDF sets with drawing legends and material
schedules under pinned `source_sha256` and `revision_id`:
- Independently verifies ceiling material code, description, and height (mm).
- NEVER copies floor area or assumes floor/ceiling extents are identical.
- Fails closed on cross-sheet legend/schedule conflicts, missing definitions,
  invalid ceiling heights, or stale revisions.

Producer-sealed (`commercial_projection_allowed=False`, `takeoff_eligible=False`).
"""
from __future__ import annotations

from dataclasses import dataclass
import math
from typing import Any, Mapping, Sequence, Tuple

from pb_migration_contracts import EvidenceResolutionStatus, stable_contract_id

SCHEMA_VERSION = "1.0.0"
_RCP_ALIGN_SEAL = object()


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
class RcpLegendScheduleEntry:
    entry_id: str
    sheet_id: str
    source_sha256: str
    revision_id: str
    source_kind: str  # "rcp_legend" | "material_schedule"
    ceiling_code: str
    material_description: str
    default_height_mm: float | None = None


@dataclass(frozen=True)
class RcpViewportCeilingObservation:
    observation_id: str
    sheet_id: str
    viewport_id: str
    source_sha256: str
    revision_id: str
    region_id: str
    ceiling_code: str
    observed_height_mm: float | None = None
    rcp_area_m2: float | None = None


@dataclass(frozen=True)
class AlignedRcpCeilingRecord:
    region_id: str
    sheet_id: str
    viewport_id: str
    ceiling_code: str
    material_description: str
    ceiling_height_mm: float
    rcp_area_m2: float | None
    corroborating_entry_ids: Tuple[str, ...]

    def to_dict(self) -> Mapping[str, Any]:
        return {
            "region_id": self.region_id,
            "sheet_id": self.sheet_id,
            "viewport_id": self.viewport_id,
            "ceiling_code": self.ceiling_code,
            "material_description": self.material_description,
            "ceiling_height_mm": self.ceiling_height_mm,
            "rcp_area_m2": self.rcp_area_m2,
            "corroborating_entry_ids": list(self.corroborating_entry_ids),
        }


@dataclass(frozen=True)
class MultiSheetRcpAlignmentReceipt:
    receipt_id: str
    source_sha256: str
    revision_id: str
    status: EvidenceResolutionStatus
    reason_code: str
    aligned_ceilings: Tuple[AlignedRcpCeilingRecord, ...] = ()
    conflicted_codes: Tuple[str, ...] = ()
    unresolved_region_ids: Tuple[str, ...] = ()
    schema_version: str = SCHEMA_VERSION
    commercial_projection_allowed: bool = False
    takeoff_eligible: bool = False
    _seal: object = None

    def __post_init__(self) -> None:
        if self._seal is not _RCP_ALIGN_SEAL:
            raise TypeError("MultiSheetRcpAlignmentReceipt is producer-owned")


def align_multisheet_rcp_viewports(
    *,
    source_sha256: str,
    revision_id: str,
    legend_and_schedule_entries: Sequence[RcpLegendScheduleEntry],
    observations: Sequence[RcpViewportCeilingObservation],
) -> MultiSheetRcpAlignmentReceipt:
    """Align multi-sheet RCP observations against legends and material schedules."""
    if not _valid_sha256(source_sha256) or not _valid_token(revision_id):
        rid = stable_contract_id("rcp_align", {"reason": "invalid_root"}, digest_chars=24)
        return MultiSheetRcpAlignmentReceipt(
            receipt_id=rid,
            source_sha256=str(source_sha256 or "").lower(),
            revision_id=str(revision_id or ""),
            status=EvidenceResolutionStatus.ABSTAINED,
            reason_code="invalid_source_lineage",
            _seal=_RCP_ALIGN_SEAL,
        )

    sha = source_sha256.lower()
    # Index legend & schedule entries by normalized ceiling_code, detecting conflicts
    by_code: dict[str, list[RcpLegendScheduleEntry]] = {}
    for entry in legend_and_schedule_entries:
        if (
            not isinstance(entry, RcpLegendScheduleEntry)
            or not all(_valid_token(v) for v in (entry.entry_id, entry.sheet_id, entry.revision_id, entry.ceiling_code, entry.material_description))
            or entry.source_kind not in ("rcp_legend", "material_schedule")
            or not _valid_sha256(entry.source_sha256)
            or entry.source_sha256.lower() != sha
            or entry.revision_id != revision_id
            or (entry.default_height_mm is not None and not _valid_pos_num(entry.default_height_mm))
        ):
            rid = stable_contract_id("rcp_align", {"sha": sha, "reason": "bad_entry"}, digest_chars=24)
            return MultiSheetRcpAlignmentReceipt(
                receipt_id=rid,
                source_sha256=sha,
                revision_id=revision_id,
                status=EvidenceResolutionStatus.ABSTAINED,
                reason_code="malformed_or_foreign_legend_schedule_entry",
                _seal=_RCP_ALIGN_SEAL,
            )
        by_code.setdefault(entry.ceiling_code.upper(), []).append(entry)

    resolved_catalog: dict[str, tuple[str, float | None, tuple[str, ...]]] = {}
    conflicted_codes: list[str] = []
    for code, entries in sorted(by_code.items()):
        descs = {" ".join(e.material_description.split()).upper(): " ".join(e.material_description.split()) for e in entries}
        heights = {round(float(e.default_height_mm), 3) for e in entries if e.default_height_mm is not None}
        if len(descs) != 1 or len(heights) > 1:
            conflicted_codes.append(code)
            continue
        desc = next(iter(descs.values()))
        h = next(iter(heights)) if heights else None
        resolved_catalog[code] = (desc, h, tuple(sorted(e.entry_id for e in entries)))

    aligned: list[AlignedRcpCeilingRecord] = []
    unresolved_regions: list[str] = []
    seen_obs: set[str] = set()
    for obs in observations:
        if (
            not isinstance(obs, RcpViewportCeilingObservation)
            or not all(_valid_token(v) for v in (obs.observation_id, obs.sheet_id, obs.viewport_id, obs.revision_id, obs.region_id, obs.ceiling_code))
            or obs.observation_id in seen_obs
            or not _valid_sha256(obs.source_sha256)
            or obs.source_sha256.lower() != sha
            or obs.revision_id != revision_id
            or (obs.observed_height_mm is not None and not _valid_pos_num(obs.observed_height_mm))
            or (obs.rcp_area_m2 is not None and not _valid_pos_num(obs.rcp_area_m2))
        ):
            rid = stable_contract_id("rcp_align", {"sha": sha, "reason": "bad_obs"}, digest_chars=24)
            return MultiSheetRcpAlignmentReceipt(
                receipt_id=rid,
                source_sha256=sha,
                revision_id=revision_id,
                status=EvidenceResolutionStatus.ABSTAINED,
                reason_code="malformed_or_foreign_rcp_observation",
                _seal=_RCP_ALIGN_SEAL,
            )
        seen_obs.add(obs.observation_id)
        code = obs.ceiling_code.upper()
        cat = resolved_catalog.get(code)
        if cat is None:
            unresolved_regions.append(obs.region_id)
            continue
        desc, default_h, entry_ids = cat
        if obs.observed_height_mm is not None and default_h is not None:
            if abs(float(obs.observed_height_mm) - default_h) > 1.0:
                unresolved_regions.append(obs.region_id)
                continue
            final_h = float(obs.observed_height_mm)
        elif obs.observed_height_mm is not None:
            final_h = float(obs.observed_height_mm)
        elif default_h is not None:
            final_h = float(default_h)
        else:
            unresolved_regions.append(obs.region_id)
            continue
        aligned.append(
            AlignedRcpCeilingRecord(
                region_id=obs.region_id,
                sheet_id=obs.sheet_id,
                viewport_id=obs.viewport_id,
                ceiling_code=code,
                material_description=desc,
                ceiling_height_mm=round(final_h, 3),
                rcp_area_m2=None if obs.rcp_area_m2 is None else round(float(obs.rcp_area_m2), 6),
                corroborating_entry_ids=entry_ids,
            )
        )

    aligned_sorted = tuple(sorted(aligned, key=lambda r: (r.sheet_id, r.viewport_id, r.region_id)))
    status = (
        EvidenceResolutionStatus.CANDIDATE
        if aligned_sorted and not conflicted_codes and not unresolved_regions
        else EvidenceResolutionStatus.ABSTAINED
    )
    reason = (
        "multisheet_rcp_alignment_resolved"
        if status == EvidenceResolutionStatus.CANDIDATE
        else (
            "conflicting_cross_sheet_ceiling_code_definition"
            if conflicted_codes
            else "unresolved_rcp_region_or_missing_height"
        )
    )
    rid = stable_contract_id(
        "rcp_align",
        {
            "sha": sha,
            "rev": revision_id,
            "status": status.value,
            "aligned": [(r.region_id, r.ceiling_code, r.ceiling_height_mm) for r in aligned_sorted],
            "conflicts": conflicted_codes,
            "unresolved": unresolved_regions,
        },
        digest_chars=24,
    )
    return MultiSheetRcpAlignmentReceipt(
        receipt_id=rid,
        source_sha256=sha,
        revision_id=revision_id,
        status=status,
        reason_code=reason,
        aligned_ceilings=aligned_sorted,
        conflicted_codes=tuple(sorted(conflicted_codes)),
        unresolved_region_ids=tuple(sorted(unresolved_regions)),
        commercial_projection_allowed=False,
        takeoff_eligible=False,
        _seal=_RCP_ALIGN_SEAL,
    )
