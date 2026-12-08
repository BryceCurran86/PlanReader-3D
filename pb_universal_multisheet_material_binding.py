"""Universal multi-sheet material schedule, hatch swatch, and legend binding (AG33 / TC06 / H34).

Zero job-specific identifiers, room names, page numbers, coordinates, or benchmark values.
Binds material specifications across multi-sheet schedules, drawing legends, and vector
hatch swatches under pinned `source_sha256` and `revision_id`:
- Verifies native-text and OCR agreement when both channels observe the same entry.
- Fails closed on stale revisions, cross-sheet conflicting descriptions for a code,
  or ambiguous hatch-swatch-to-code mappings.

Producer-sealed (`commercial_projection_allowed=False`, `takeoff_eligible=False`).
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping, Sequence, Tuple

from pb_migration_contracts import EvidenceResolutionStatus, stable_contract_id

SCHEMA_VERSION = "1.0.0"
_MAT_BIND_SEAL = object()


def _valid_token(value: object) -> bool:
    return type(value) is str and bool(value) and value == value.strip()


def _valid_sha256(value: object) -> bool:
    return (
        type(value) is str
        and len(value) == 64
        and all(ch in "0123456789abcdefABCDEF" for ch in value)
    )


def _norm_text(text: str) -> str:
    return " ".join(text.split()).upper()


@dataclass(frozen=True)
class MultiSheetMaterialWitness:
    witness_id: str
    sheet_id: str
    source_sha256: str
    revision_id: str
    source_kind: str  # "material_schedule" | "drawing_legend" | "hatch_swatch"
    surface_role: str  # "floor" | "ceiling" | "wall"
    material_code: str
    native_description: str | None = None
    ocr_description: str | None = None
    hatch_pattern_key: str | None = None


@dataclass(frozen=True)
class BoundMaterialSpecification:
    surface_role: str
    material_code: str
    canonical_description: str
    hatch_pattern_keys: Tuple[str, ...]
    corroborating_witness_ids: Tuple[str, ...]
    native_ocr_agreed: bool

    def to_dict(self) -> Mapping[str, Any]:
        return {
            "surface_role": self.surface_role,
            "material_code": self.material_code,
            "canonical_description": self.canonical_description,
            "hatch_pattern_keys": list(self.hatch_pattern_keys),
            "corroborating_witness_ids": list(self.corroborating_witness_ids),
            "native_ocr_agreed": self.native_ocr_agreed,
        }


@dataclass(frozen=True)
class MultiSheetMaterialBindingReceipt:
    receipt_id: str
    source_sha256: str
    revision_id: str
    status: EvidenceResolutionStatus
    reason_code: str
    specifications: Tuple[BoundMaterialSpecification, ...] = ()
    conflicted_codes: Tuple[str, ...] = ()
    conflicted_hatch_keys: Tuple[str, ...] = ()
    schema_version: str = SCHEMA_VERSION
    commercial_projection_allowed: bool = False
    takeoff_eligible: bool = False
    _seal: object = None

    def __post_init__(self) -> None:
        if self._seal is not _MAT_BIND_SEAL:
            raise TypeError("MultiSheetMaterialBindingReceipt is producer-owned")


def bind_multisheet_material_specifications(
    *,
    source_sha256: str,
    revision_id: str,
    witnesses: Sequence[MultiSheetMaterialWitness],
) -> MultiSheetMaterialBindingReceipt:
    """Reconcile multi-sheet schedule, legend, and hatch-swatch material definitions."""
    if not _valid_sha256(source_sha256) or not _valid_token(revision_id):
        rid = stable_contract_id("mat_bind", {"reason": "bad_root"}, digest_chars=24)
        return MultiSheetMaterialBindingReceipt(
            receipt_id=rid,
            source_sha256=str(source_sha256 or "").lower(),
            revision_id=str(revision_id or ""),
            status=EvidenceResolutionStatus.ABSTAINED,
            reason_code="invalid_source_lineage",
            _seal=_MAT_BIND_SEAL,
        )
    if not witnesses:
        rid = stable_contract_id("mat_bind", {"sha": source_sha256.lower(), "reason": "empty"}, digest_chars=24)
        return MultiSheetMaterialBindingReceipt(
            receipt_id=rid,
            source_sha256=source_sha256.lower(),
            revision_id=revision_id,
            status=EvidenceResolutionStatus.ABSTAINED,
            reason_code="no_material_witnesses_supplied",
            _seal=_MAT_BIND_SEAL,
        )

    sha = source_sha256.lower()
    seen_wids: set[str] = set()
    by_role_code: dict[tuple[str, str], list[tuple[MultiSheetMaterialWitness, str, bool]]] = {}
    hatch_to_codes: dict[tuple[str, str], set[str]] = {}
    conflicted_codes: set[str] = set()

    for w in witnesses:
        if (
            not isinstance(w, MultiSheetMaterialWitness)
            or not all(_valid_token(v) for v in (w.witness_id, w.sheet_id, w.revision_id, w.material_code))
            or w.witness_id in seen_wids
            or w.source_kind not in ("material_schedule", "drawing_legend", "hatch_swatch")
            or w.surface_role not in ("floor", "ceiling", "wall")
            or not _valid_sha256(w.source_sha256)
            or w.source_sha256.lower() != sha
            or w.revision_id != revision_id
        ):
            rid = stable_contract_id("mat_bind", {"sha": sha, "reason": "bad_witness"}, digest_chars=24)
            return MultiSheetMaterialBindingReceipt(
                receipt_id=rid,
                source_sha256=sha,
                revision_id=revision_id,
                status=EvidenceResolutionStatus.ABSTAINED,
                reason_code="malformed_or_foreign_material_witness",
                _seal=_MAT_BIND_SEAL,
            )
        seen_wids.add(w.witness_id)
        nat = " ".join(w.native_description.split()) if _valid_token(w.native_description) else None
        ocr = " ".join(w.ocr_description.split()) if _valid_token(w.ocr_description) else None
        code = w.material_code.upper()
        if nat is None and ocr is None:
            conflicted_codes.add(f"{w.surface_role}:{code}")
            continue
        if nat is not None and ocr is not None:
            if _norm_text(nat) != _norm_text(ocr):
                conflicted_codes.add(f"{w.surface_role}:{code}")
                continue
            desc = nat
            agreed = True
        else:
            desc = nat if nat is not None else ocr
            agreed = False
        by_role_code.setdefault((w.surface_role, code), []).append((w, desc, agreed))
        if _valid_token(w.hatch_pattern_key):
            hatch_to_codes.setdefault((w.surface_role, w.hatch_pattern_key.lower()), set()).add(code)

    conflicted_hatches = sorted(
        f"{role}:{hk}"
        for (role, hk), codes in hatch_to_codes.items()
        if len(codes) > 1
    )
    conflicted_hatch_set = set(conflicted_hatches)

    bound: list[BoundMaterialSpecification] = []
    for (role, code), entries in sorted(by_role_code.items()):
        key_str = f"{role}:{code}"
        if key_str in conflicted_codes:
            continue
        norm_descs = {_norm_text(d): d for _, d, _ in entries}
        if len(norm_descs) != 1:
            conflicted_codes.add(key_str)
            continue
        hatch_keys = tuple(
            sorted(
                {
                    w.hatch_pattern_key.lower()
                    for w, _, _ in entries
                    if _valid_token(w.hatch_pattern_key)
                    and f"{role}:{w.hatch_pattern_key.lower()}" not in conflicted_hatch_set
                }
            )
        )
        bound.append(
            BoundMaterialSpecification(
                surface_role=role,
                material_code=code,
                canonical_description=next(iter(norm_descs.values())),
                hatch_pattern_keys=hatch_keys,
                corroborating_witness_ids=tuple(sorted(w.witness_id for w, _, _ in entries)),
                native_ocr_agreed=any(agreed for _, _, agreed in entries),
            )
        )

    status = (
        EvidenceResolutionStatus.CANDIDATE
        if bound and not conflicted_codes and not conflicted_hatches
        else EvidenceResolutionStatus.ABSTAINED
    )
    reason = (
        "multisheet_material_specifications_bound"
        if status == EvidenceResolutionStatus.CANDIDATE
        else "conflicting_material_code_ocr_or_hatch_binding"
    )
    rid = stable_contract_id(
        "mat_bind",
        {
            "sha": sha,
            "rev": revision_id,
            "status": status.value,
            "specs": [(b.surface_role, b.material_code, b.canonical_description) for b in bound],
            "conflicts": sorted(conflicted_codes),
            "hatch_conflicts": conflicted_hatches,
        },
        digest_chars=24,
    )
    return MultiSheetMaterialBindingReceipt(
        receipt_id=rid,
        source_sha256=sha,
        revision_id=revision_id,
        status=status,
        reason_code=reason,
        specifications=tuple(bound),
        conflicted_codes=tuple(sorted(conflicted_codes)),
        conflicted_hatch_keys=tuple(conflicted_hatches),
        commercial_projection_allowed=False,
        takeoff_eligible=False,
        _seal=_MAT_BIND_SEAL,
    )
