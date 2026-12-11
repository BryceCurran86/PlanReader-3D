"""Companion finish-specification admission & regional binding for Acacia packages (AG09 / H15).

Consumes an independently verified ``AcaciaOriginalPackage`` and binds an
explicit companion "Design Options" / finish specification document of the SAME
regional variant (Sydney, Melbourne, or Brisbane).

Non-negotiable invariants:
- Regional isolation: cross-region pairing (e.g., Sydney spec + Brisbane plan)
  fails closed immediately.
- Conflict fail-closed: conflicting finish descriptions for the same
  ``(surface_role, room_scope)`` abstain rather than picking a winner.
- Metric honesty: companion finish specifications NEVER grant commercial
  quantity authority while title-block-only drawing scale remains unproven
  (``commercial_quantities_authorized=False``, ``frozen120_score_authorized=False``).
- Producer-owned receipt seal prevents caller forgery.
"""
from __future__ import annotations

from dataclasses import dataclass
from hashlib import sha256
import re
from typing import Any, Mapping, Sequence

from pb_migration_contracts import stable_contract_id
from tools.pb_gpt1_acacia_source_packet import (
    ACACIA_ORIGINAL_SHA256,
    AcaciaOriginalPackage,
)

SCHEMA_VERSION = "1.0.0"
_ACACIA_SPEC_SEAL = object()

VALID_SURFACE_ROLES = frozenset(
    {
        "floor_finish",
        "ceiling_lining",
        "wall_finish",
        "wet_area_tile",
        "roof_cladding",
    }
)

_ROLE_KEYWORDS: tuple[tuple[str, tuple[str, ...]], ...] = (
    ("wet_area_tile", ("wet area", "bathroom", "ensuite", "laundry", "splashback", "wall tile", "floor tile")),
    ("floor_finish", ("floor finish", "flooring", "carpet", "timber floor", "hybrid", "vinyl", "porcelain", "polished concrete")),
    ("ceiling_lining", ("ceiling", "plasterboard", "gyprock", "cornice", "raked ceiling", "soffit")),
    ("wall_finish", ("internal wall", "wall lining", "paint", "render", "cladding", "brickwork", "feature wall")),
    ("roof_cladding", ("roof", "colorbond", "metal deck", "roof tile")),
)

_SPEC_LINE_RE = re.compile(
    r"^\s*(?P<role>floor_finish|ceiling_lining|wall_finish|wet_area_tile|roof_cladding)"
    r"\s*\|\s*(?P<scope>[^|]+?)\s*\|\s*(?P<code>[^|]+?)\s*\|\s*(?P<desc>[^|]+?)\s*$",
    re.IGNORECASE,
)

_COLON_LINE_RE = re.compile(
    r"^\s*(?P<label>[A-Za-z][A-Za-z0-9 /\-]{1,40})\s*:\s*(?P<desc>.{3,160})\s*$"
)


def _valid_token(value: object) -> bool:
    return type(value) is str and bool(value) and value == value.strip()


def _valid_sha256(value: object) -> bool:
    return (
        type(value) is str
        and len(value) == 64
        and all(c in "0123456789abcdefABCDEF" for c in value)
    )


def _norm_space(text: str) -> str:
    return " ".join(text.split())


@dataclass(frozen=True)
class AcaciaFinishSpecificationItem:
    surface_role: str
    room_scope: str
    finish_code: str
    material_description: str
    source_line_no: int

    def to_dict(self) -> Mapping[str, Any]:
        return {
            "surface_role": self.surface_role,
            "room_scope": self.room_scope,
            "finish_code": self.finish_code,
            "material_description": self.material_description,
            "source_line_no": self.source_line_no,
        }


@dataclass(frozen=True)
class AcaciaFinishSpecificationAdmissionReceipt:
    receipt_id: str
    status: str
    reason: str
    region: str | None
    drawing_source_sha256: str
    spec_source_sha256: str
    specifications: tuple[AcaciaFinishSpecificationItem, ...] = ()
    conflict_keys: tuple[str, ...] = ()
    package_roles_verified: bool = False
    regional_spec_bound: bool = False
    finish_material_authorized: bool = False
    commercial_quantities_authorized: bool = False
    frozen120_score_authorized: bool = False
    schema_version: str = SCHEMA_VERSION
    _seal: object = None

    def __post_init__(self) -> None:
        if self._seal is not _ACACIA_SPEC_SEAL:
            raise TypeError("AcaciaFinishSpecificationAdmissionReceipt is producer-owned")

    def to_dict(self) -> Mapping[str, Any]:
        return {
            "receipt_id": self.receipt_id,
            "status": self.status,
            "reason": self.reason,
            "region": self.region,
            "drawing_source_sha256": self.drawing_source_sha256,
            "spec_source_sha256": self.spec_source_sha256,
            "specifications": [s.to_dict() for s in self.specifications],
            "conflict_keys": list(self.conflict_keys),
            "package_roles_verified": self.package_roles_verified,
            "regional_spec_bound": self.regional_spec_bound,
            "finish_material_authorized": self.finish_material_authorized,
            "commercial_quantities_authorized": self.commercial_quantities_authorized,
            "frozen120_score_authorized": self.frozen120_score_authorized,
            "schema_version": self.schema_version,
        }


def _abstain(
    *,
    reason: str,
    region: str | None,
    drawing_sha: str,
    spec_sha: str,
    package_roles_verified: bool = False,
    regional_spec_bound: bool = False,
    conflict_keys: Sequence[str] = (),
) -> AcaciaFinishSpecificationAdmissionReceipt:
    rid = stable_contract_id(
        "acacia_finish_spec_admission",
        {
            "status": "ABSTAINED",
            "reason": reason,
            "region": region or "",
            "drawing_sha": drawing_sha,
            "spec_sha": spec_sha,
            "conflicts": tuple(sorted(conflict_keys)),
        },
        digest_chars=24,
    )
    return AcaciaFinishSpecificationAdmissionReceipt(
        receipt_id=rid,
        status="ABSTAINED",
        reason=reason,
        region=region,
        drawing_source_sha256=drawing_sha,
        spec_source_sha256=spec_sha,
        specifications=(),
        conflict_keys=tuple(sorted(conflict_keys)),
        package_roles_verified=package_roles_verified,
        regional_spec_bound=regional_spec_bound,
        finish_material_authorized=False,
        commercial_quantities_authorized=False,
        frozen120_score_authorized=False,
        _seal=_ACACIA_SPEC_SEAL,
    )


def _infer_role(label: str, desc: str) -> str | None:
    combined = f"{label} {desc}".lower()
    for role, keywords in _ROLE_KEYWORDS:
        if any(kw in combined for kw in keywords):
            return role
    return None


def _extract_spec_text(spec_bytes: bytes) -> str | None:
    if spec_bytes.startswith(b"%PDF"):
        try:
            import fitz

            doc = fitz.open(stream=spec_bytes, filetype="pdf")
            try:
                return "\n".join(page.get_text("text") for page in doc)
            finally:
                doc.close()
        except Exception:
            return None
    try:
        return spec_bytes.decode("utf-8")
    except UnicodeDecodeError:
        return None


def _verify_regional_header(text: str, region: str) -> tuple[bool, str]:
    lower = text.lower()
    if "acacia house" not in lower:
        return False, "companion_spec_missing_acacia_project_identity"
    if not any(tok in lower for tok in ("design options", "finish schedule", "finishes schedule", "specification")):
        return False, "companion_spec_missing_specification_role"
    present_regions = [
        r for r in ACACIA_ORIGINAL_SHA256
        if re.search(rf"\b{re.escape(r.lower())}\b", lower)
    ]
    if region not in present_regions:
        return False, "companion_spec_region_missing_or_mismatch"
    if len(present_regions) > 1:
        return False, "companion_spec_ambiguous_multi_region"
    return True, "ok"


def admit_acacia_companion_finish_specification(
    package: AcaciaOriginalPackage,
    *,
    companion_spec_bytes: bytes,
    expected_spec_sha256: str | None = None,
) -> AcaciaFinishSpecificationAdmissionReceipt:
    """Admit a companion Design Options finish specification for one verified Acacia region.

    Returns a producer-sealed receipt with ``status="FINISH_SPECIFICATION_ADMITTED"``
    only when:
    1. ``package`` is an authenticated 4-role ``AcaciaOriginalPackage`` matching
       its pinned regional SHA-256;
    2. ``companion_spec_bytes`` matches ``expected_spec_sha256`` (when given),
       names Acacia House and exclusively the same region as ``package``;
    3. at least one corroborated finish specification item is extracted with
       zero conflicting definitions for the same ``(surface_role, room_scope)``.

    ``commercial_quantities_authorized`` and ``frozen120_score_authorized`` ALWAYS
    remain ``False`` because scale/metric calibration is an independent gate.
    """
    if not isinstance(package, AcaciaOriginalPackage):
        return _abstain(
            reason="invalid_acacia_original_package",
            region=None,
            drawing_sha="",
            spec_sha="",
        )
    drawing_sha = str(package.source_sha256 or "").lower()
    region = package.region
    spec_sha = (
        sha256(companion_spec_bytes).hexdigest()
        if isinstance(companion_spec_bytes, bytes)
        else ""
    )

    if (
        package.status != "ORIGINAL_ROLES_AUTHENTICATED_REVIEW_ONLY"
        or not package.original_byte_roles_verified
        or not _valid_token(region)
        or region not in ACACIA_ORIGINAL_SHA256
        or drawing_sha != ACACIA_ORIGINAL_SHA256[region]
    ):
        return _abstain(
            reason="acacia_drawing_package_not_verified",
            region=region,
            drawing_sha=drawing_sha,
            spec_sha=spec_sha,
        )

    if not isinstance(companion_spec_bytes, bytes) or not companion_spec_bytes:
        return _abstain(
            reason="companion_spec_bytes_missing",
            region=region,
            drawing_sha=drawing_sha,
            spec_sha=spec_sha,
            package_roles_verified=True,
        )

    if expected_spec_sha256 is not None:
        if not _valid_sha256(expected_spec_sha256) or spec_sha != expected_spec_sha256.lower():
            return _abstain(
                reason="companion_spec_sha256_mismatch",
                region=region,
                drawing_sha=drawing_sha,
                spec_sha=spec_sha,
                package_roles_verified=True,
            )

    text = _extract_spec_text(companion_spec_bytes)
    if text is None or not text.strip():
        return _abstain(
            reason="companion_spec_unreadable",
            region=region,
            drawing_sha=drawing_sha,
            spec_sha=spec_sha,
            package_roles_verified=True,
        )

    ok_region, region_reason = _verify_regional_header(text, region)
    if not ok_region:
        return _abstain(
            reason=region_reason,
            region=region,
            drawing_sha=drawing_sha,
            spec_sha=spec_sha,
            package_roles_verified=True,
        )

    items: list[AcaciaFinishSpecificationItem] = []
    by_key: dict[tuple[str, str], set[tuple[str, str]]] = {}
    for line_no, raw_line in enumerate(text.splitlines(), start=1):
        line = raw_line.strip()
        if not line:
            continue
        m = _SPEC_LINE_RE.match(line)
        if m:
            role = m.group("role").lower()
            scope = _norm_space(m.group("scope"))
            code = _norm_space(m.group("code")).upper()
            desc = _norm_space(m.group("desc"))
        else:
            cm = _COLON_LINE_RE.match(line)
            if not cm:
                continue
            label = _norm_space(cm.group("label"))
            desc = _norm_space(cm.group("desc"))
            if label.lower() in {
                "project", "project design", "region", "designed for", "document",
                "date issued", "project stage", "scale", "paper size", "drawing title",
                "drawing number",
            }:
                continue
            role = _infer_role(label, desc)
            if role is None:
                continue
            scope = label
            code = re.sub(r"[^A-Z0-9]+", "_", label.upper()).strip("_")
        if role not in VALID_SURFACE_ROLES or not scope or not code or not desc:
            continue
        item = AcaciaFinishSpecificationItem(
            surface_role=role,
            room_scope=scope,
            finish_code=code,
            material_description=desc,
            source_line_no=line_no,
        )
        items.append(item)
        by_key.setdefault((role, scope.lower()), set()).add((code, desc.lower()))

    conflicts = sorted(
        f"{role}:{scope}"
        for (role, scope), defs in by_key.items()
        if len(defs) > 1
    )
    if conflicts:
        return _abstain(
            reason="companion_spec_finish_conflict",
            region=region,
            drawing_sha=drawing_sha,
            spec_sha=spec_sha,
            package_roles_verified=True,
            regional_spec_bound=True,
            conflict_keys=conflicts,
        )

    if not items:
        return _abstain(
            reason="companion_spec_no_finish_entries",
            region=region,
            drawing_sha=drawing_sha,
            spec_sha=spec_sha,
            package_roles_verified=True,
            regional_spec_bound=True,
        )

    # Deduplicate identical repeat entries deterministically
    unique_items: list[AcaciaFinishSpecificationItem] = []
    seen_entries: set[tuple[str, str, str, str]] = set()
    for item in items:
        sig = (
            item.surface_role,
            item.room_scope.lower(),
            item.finish_code,
            item.material_description.lower(),
        )
        if sig not in seen_entries:
            seen_entries.add(sig)
            unique_items.append(item)

    sorted_items = tuple(
        sorted(unique_items, key=lambda x: (x.surface_role, x.room_scope.lower(), x.finish_code))
    )
    rid = stable_contract_id(
        "acacia_finish_spec_admission",
        {
            "status": "FINISH_SPECIFICATION_ADMITTED",
            "region": region,
            "drawing_sha": drawing_sha,
            "spec_sha": spec_sha,
            "items": [
                (i.surface_role, i.room_scope, i.finish_code, i.material_description)
                for i in sorted_items
            ],
        },
        digest_chars=24,
    )
    return AcaciaFinishSpecificationAdmissionReceipt(
        receipt_id=rid,
        status="FINISH_SPECIFICATION_ADMITTED",
        reason="acacia_regional_companion_finish_specification_corroborated",
        region=region,
        drawing_source_sha256=drawing_sha,
        spec_source_sha256=spec_sha,
        specifications=sorted_items,
        conflict_keys=(),
        package_roles_verified=True,
        regional_spec_bound=True,
        finish_material_authorized=True,
        commercial_quantities_authorized=False,
        frozen120_score_authorized=False,
        _seal=_ACACIA_SPEC_SEAL,
    )
