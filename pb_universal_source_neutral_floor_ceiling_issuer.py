"""Source-neutral authenticated floor-finish & independent ceiling-lining issuer (AG24 / AG25 / AG26).

Zero job-specific identifiers, room names, page numbers, coordinates, or benchmark values.
Replaces named-project floor/ceiling issuance patterns with one source-neutral issuer
that consumes independently authenticated geometry, metric authority (figured dimensions
or calibrated scale), and corroborated finish/height witnesses under pinned `source_sha256`
and `revision_id`.

Emits standard `QuantityEvidence`, `CommercialTakeoffSourceTrace`, and
`CommercialMeasurementAuthority` records that pass `seal_source_closed_run` and
`verify_sealed_customer_output` cleanly — never fabricating geometry or copying
floor area into ceiling area.
"""
from __future__ import annotations

from dataclasses import dataclass
import math
from typing import Any, Mapping, Sequence, Tuple

from pb_geometry_takeoff_model import AuthorityStatus
from pb_migration_contracts import QuantityEvidence, stable_contract_id
from pb_quantity_takeoff_adapter import (
    CommercialMeasurementAuthority,
    CommercialTakeoffSourceTrace,
    quantity_evidence_to_takeoff_output_row,
)
from pb_source_closed_run_export import SealedSourceClosedRun, seal_source_closed_run

SCHEMA_VERSION = "1.0.0"
_ISSUER_SEAL = object()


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
class SourceNeutralSurfaceSpec:
    """One independently authenticated floor-finish or ceiling-lining surface input."""

    surface_id: str
    family: str  # "floor_finish_area" | "ceiling_lining"
    location: str
    area_m2: float
    finish_code: str
    semantic_finish: str
    finish_system: str
    source_page: str
    viewport_id: str
    evidence_ids: Tuple[str, ...]
    figured_dimension_ids: Tuple[str, ...] = ()
    resolved_scale_id: str | None = None
    scale_status: str = ""
    ceiling_height_mm: float | None = None
    element_label: str = ""


@dataclass(frozen=True)
class SourceNeutralIssuedBatch:
    status: str  # "ISSUED_SEALED" | "ABSTAINED"
    reason_codes: Tuple[str, ...]
    quantities: Tuple[QuantityEvidence, ...] = ()
    sealed_run: SealedSourceClosedRun | None = None
    customer_rows: Tuple[Mapping[str, Any], ...] = ()
    schema_version: str = SCHEMA_VERSION
    _seal: object = None

    def __post_init__(self) -> None:
        if self._seal is not _ISSUER_SEAL:
            raise TypeError("SourceNeutralIssuedBatch is producer-owned")


def _abstain(reason: str) -> SourceNeutralIssuedBatch:
    return SourceNeutralIssuedBatch(
        status="ABSTAINED",
        reason_codes=(reason,),
        _seal=_ISSUER_SEAL,
    )


def issue_source_neutral_floor_and_ceiling_batch(
    *,
    workspace_id: int,
    project_id: str,
    document_id: str,
    revision_id: str,
    source_sha256: str,
    snapshot_id: str,
    surfaces: Sequence[SourceNeutralSurfaceSpec],
) -> SourceNeutralIssuedBatch:
    """Issue and source-seal a batch of source-neutral floor-finish and ceiling-lining rows."""
    if type(workspace_id) is not int or workspace_id <= 0:
        return _abstain("invalid_workspace_id")
    if not all(_valid_token(v) for v in (project_id, document_id, revision_id, snapshot_id)) or not _valid_sha256(source_sha256):
        return _abstain("invalid_source_lineage")
    if not surfaces:
        return _abstain("empty_surface_inventory")

    sha = source_sha256.lower()
    quantities: list[QuantityEvidence] = []
    traces: dict[str, CommercialTakeoffSourceTrace] = {}
    rows: list[dict[str, Any]] = []
    seen_family_surfaces: set[tuple[str, str]] = set()

    for spec in surfaces:
        if not isinstance(spec, SourceNeutralSurfaceSpec):
            return _abstain("invalid_surface_spec_type")
        if spec.family not in ("floor_finish_area", "ceiling_lining"):
            return _abstain("unsupported_surface_family")
        if (
            not all(_valid_token(v) for v in (
                spec.surface_id,
                spec.location,
                spec.finish_code,
                spec.semantic_finish,
                spec.finish_system,
                spec.source_page,
                spec.viewport_id,
            ))
            or not _valid_pos_num(spec.area_m2)
            or not spec.evidence_ids
            or any(not _valid_token(e) for e in spec.evidence_ids)
            or len(set(spec.evidence_ids)) != len(spec.evidence_ids)
        ):
            return _abstain("malformed_surface_spec")

        if spec.family == "ceiling_lining":
            if spec.ceiling_height_mm is None or not _valid_pos_num(spec.ceiling_height_mm):
                return _abstain("ceiling_requires_authenticated_height_mm")

        fe_key = (spec.family, spec.surface_id)
        if fe_key in seen_family_surfaces:
            return _abstain("duplicate_surface_in_family")
        seen_family_surfaces.add(fe_key)

        has_dims = bool(spec.figured_dimension_ids) and all(_valid_token(d) for d in spec.figured_dimension_ids) and len(set(spec.figured_dimension_ids)) == len(spec.figured_dimension_ids)
        has_scale = _valid_token(spec.resolved_scale_id) and spec.scale_status.strip().lower() in ("verified", "resolved", "corroborated")
        if not has_dims and not has_scale:
            return _abstain("missing_independent_metric_authority")

        if has_dims:
            method = "figured_dimension"
            q_authority = "documented_dimension"
            auth = CommercialMeasurementAuthority(
                method="figured_dimension",
                figured_dimension_ids=tuple(sorted(spec.figured_dimension_ids)),
            )
        else:
            method = "scaled_geometry"
            q_authority = "pdf_scaled"
            auth = CommercialMeasurementAuthority(
                method="scaled_geometry",
                resolved_scale_id=spec.resolved_scale_id,
                scale_status=spec.scale_status,
            )

        qid = stable_contract_id(
            "qty_source_neutral",
            {
                "project": project_id,
                "sha": sha,
                "rev": revision_id,
                "family": spec.family,
                "surface_id": spec.surface_id,
                "code": spec.finish_code,
            },
            digest_chars=24,
        )
        meta: dict[str, Any] = {
            "source_sha256": sha,
            "revision_id": revision_id,
            "snapshot_id": snapshot_id,
            "page_id": spec.source_page,
            "viewport_id": spec.viewport_id,
            "location": spec.location,
            "finish_code": spec.finish_code,
            "semantic_finish": spec.semantic_finish,
            "finish_system": spec.finish_system,
            "measurement_method": method,
            "source_neutral_issuer": True,
        }
        if has_dims:
            meta["figured_dimension_ids"] = tuple(sorted(spec.figured_dimension_ids))
        else:
            meta["resolved_scale_id"] = spec.resolved_scale_id
            meta["scale_status"] = spec.scale_status

        if spec.family == "floor_finish_area":
            sem_key = f"floor_finish_area:{spec.surface_id}:{spec.finish_code}:{spec.semantic_finish}"
            meta["canonical_floor_id"] = spec.surface_id
            meta["element"] = spec.element_label or "Floor finish area"
        else:
            sem_key = f"ceiling_lining:{spec.surface_id}"
            meta["canonical_ceiling_id"] = spec.surface_id
            meta["ceiling_height_mm"] = round(float(spec.ceiling_height_mm), 3)
            meta["element"] = spec.element_label or "Ceiling lining"

        qty = QuantityEvidence(
            quantity_id=qid,
            family=spec.family,
            semantic_key=sem_key,
            value=round(float(spec.area_m2), 6),
            unit="m2",
            input_entity_ids=(spec.surface_id,),
            formula="source_neutral_authenticated_surface_area",
            formula_version="source_neutral_v1",
            evidence_ids=tuple(sorted(spec.evidence_ids)),
            authority=q_authority,
            status=AuthorityStatus.FIRM.value,
            confidence=1.0,
            metadata=meta,
        )
        tr = CommercialTakeoffSourceTrace(
            workspace_id=workspace_id,
            project_id=project_id,
            document_id=document_id,
            revision_id=revision_id,
            current_revision_id=revision_id,
            source_sha256=sha,
            source_page=spec.source_page,
            viewport_id=spec.viewport_id,
            canonical_entity_ids=(spec.surface_id,),
            evidence_ids=tuple(sorted(spec.evidence_ids)),
            metadata={"snapshot_id": snapshot_id},
        )
        row = quantity_evidence_to_takeoff_output_row(qty, trace=tr, authority=auth)
        if row is None:
            return _abstain("customer_row_projection_failed")
        quantities.append(qty)
        traces[qid] = tr
        rows.append(row)

    try:
        sealed = seal_source_closed_run(
            quantities, project_id=project_id, traces_by_quantity_id=traces
        )
    except Exception as exc:
        return _abstain(f"source_closed_seal_failed:{type(exc).__name__}")

    return SourceNeutralIssuedBatch(
        status="ISSUED_SEALED",
        reason_codes=("source_neutral_floor_and_ceiling_batch_sealed",),
        quantities=tuple(quantities),
        sealed_run=sealed,
        customer_rows=tuple(rows),
        _seal=_ISSUER_SEAL,
    )
