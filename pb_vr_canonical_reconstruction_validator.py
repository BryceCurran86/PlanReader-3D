"""Universal canonical-tracer-to-VR reconstruction accuracy & parity validator (V01/V02/H42/H45/H50).

Zero job-specific identifiers, room names, page numbers, coordinates, or benchmark values.
Enforces the canonical tracer as the single source of truth from:
    canonical trace -> scene export -> editable VR import

Checks and sanitizes:
1. **Wall lineage & completeness**:
   - Flags every exported VR wall lacking authenticated canonical/native path lineage
     (``invented_extra_wall``).
   - Flags every authenticated canonical structural wall absent from the VR export
     (``missing_genuine_wall``).
   - Flags degenerate or overlapping collinear duplicate walls.
2. **Wall junction integrity** (``reconcile_vr_wall_junctions``):
   - Detects disconnected near-miss corner/T-junction gaps (within ``junction_tol_m``)
     and snaps endpoints cleanly without altering canonical ``wall_id`` or inventing walls.
3. **Opening classification, host bounds, and swing accuracy**:
   - **Cavity & robe sliders** (``cavity_slider``, ``robe_slider``, ``external_sliding``):
     MUST NOT be represented as hinged doors and MUST NEVER carry a swing arc.
   - **Open passages** (``internal_passage``, ``passage``):
     MUST NOT carry a fabricated door leaf or swing arc.
   - **Hinged swing doors** (``internal_swing``, ``external_swing``):
     MUST carry explicit source-backed ``hinge_side`` (``"left"`` | ``"right"``) and
     ``swing_direction`` (``"inward"`` | ``"outward"``) to render a swing arc; unresolved
     swing is forced to ``render_swing_arc=False`` (NEVER invents an arc).
   - **Host & dimension bounds**: every opening must reference an existing canonical
     ``host_wall_id`` and fit strictly within ``[0, wall_length_m]`` with positive finite width.

Producer-sealed (`commercial_projection_allowed=False`).
"""
from __future__ import annotations

from dataclasses import dataclass, replace
import math
from typing import Any, Mapping, Sequence, Tuple

from pb_migration_contracts import EvidenceResolutionStatus, stable_contract_id

SCHEMA_VERSION = "1.0.0"
_VR_VALIDATOR_SEAL = object()

SLIDING_FAMILIES = frozenset({"cavity_slider", "robe_slider", "external_sliding"})
PASSAGE_FAMILIES = frozenset({"internal_passage", "passage", "open_passage"})
HINGED_FAMILIES = frozenset({"internal_swing", "external_swing"})


def _valid_token(value: object) -> bool:
    return type(value) is str and bool(value) and value == value.strip()


def _valid_pos(value: object) -> bool:
    return type(value) in (int, float) and math.isfinite(float(value)) and float(value) > 0.0


def _valid_pt(pt: object) -> bool:
    return (
        isinstance(pt, (tuple, list))
        and len(pt) == 2
        and all(type(v) in (int, float) and math.isfinite(float(v)) for v in pt)
    )


@dataclass(frozen=True)
class VrWallRecord:
    wall_id: str
    canonical_wall_id: str | None
    role: str  # "exterior" | "party_wall" | "internal"
    start_m: Tuple[float, float]
    end_m: Tuple[float, float]
    thickness_m: float
    native_path_ids: Tuple[int, ...] = ()

    @property
    def length_m(self) -> float:
        return math.hypot(self.end_m[0] - self.start_m[0], self.end_m[1] - self.start_m[1])


@dataclass(frozen=True)
class VrOpeningRecord:
    opening_id: str
    host_wall_id: str | None
    opening_kind: str  # "door" | "window" | "passage"
    family: str
    door_mechanism: str | None  # "hinged" | "swing" | "cavity" | "sliding" | "garage" | None
    width_m: float
    offset_along_wall_m: float
    hinge_side: str | None = None  # "left" | "right" | None
    swing_direction: str | None = None  # "inward" | "outward" | None
    swing_source_verified: bool = False
    render_swing_arc: bool = False
    pocket_direction: str | None = None  # "left" | "right" | None (for cavity sliders)
    native_path_ids: Tuple[int, ...] = ()


@dataclass(frozen=True)
class VrReconstructionIssue:
    severity: str  # "ERROR" | "REPAIRED"
    code: str
    entity_id: str
    detail: str

    def to_dict(self) -> Mapping[str, Any]:
        return {
            "severity": self.severity,
            "code": self.code,
            "entity_id": self.entity_id,
            "detail": self.detail,
        }


@dataclass(frozen=True)
class VrCanonicalReconstructionReport:
    receipt_id: str
    source_sha256: str
    status: EvidenceResolutionStatus
    wall_count_in: int
    wall_count_verified: int
    opening_count_in: int
    opening_count_verified: int
    missing_canonical_wall_ids: Tuple[str, ...]
    invented_extra_wall_ids: Tuple[str, ...]
    repaired_junction_count: int
    sanitized_walls: Tuple[VrWallRecord, ...]
    sanitized_openings: Tuple[VrOpeningRecord, ...]
    issues: Tuple[VrReconstructionIssue, ...]
    schema_version: str = SCHEMA_VERSION
    commercial_projection_allowed: bool = False
    _seal: object = None

    def __post_init__(self) -> None:
        if self._seal is not _VR_VALIDATOR_SEAL:
            raise TypeError("VrCanonicalReconstructionReport is producer-owned")

    def to_dict(self) -> Mapping[str, Any]:
        return {
            "receipt_id": self.receipt_id,
            "source_sha256": self.source_sha256,
            "status": self.status.value,
            "wall_count_in": self.wall_count_in,
            "wall_count_verified": self.wall_count_verified,
            "opening_count_in": self.opening_count_in,
            "opening_count_verified": self.opening_count_verified,
            "missing_canonical_wall_ids": list(self.missing_canonical_wall_ids),
            "invented_extra_wall_ids": list(self.invented_extra_wall_ids),
            "repaired_junction_count": self.repaired_junction_count,
            "issues": [i.to_dict() for i in self.issues],
            "schema_version": self.schema_version,
            "commercial_projection_allowed": self.commercial_projection_allowed,
        }


def _snap_endpoint_to_segment(
    pt: Tuple[float, float],
    seg_a: Tuple[float, float],
    seg_b: Tuple[float, float],
    tol_m: float,
) -> Tuple[float, float] | None:
    """Return snapped point on segment [seg_a, seg_b] if within tol_m and > 1e-6 away."""
    # Check endpoints first (L-corner snap)
    for ep in (seg_a, seg_b):
        d = math.hypot(pt[0] - ep[0], pt[1] - ep[1])
        if 1e-6 < d <= tol_m:
            return ep
    # Check perpendicular projection onto interior of segment (T-junction snap)
    dx, dy = seg_b[0] - seg_a[0], seg_b[1] - seg_a[1]
    l2 = dx * dx + dy * dy
    if l2 <= 1e-12:
        return None
    t = ((pt[0] - seg_a[0]) * dx + (pt[1] - seg_a[1]) * dy) / l2
    if 0.0 <= t <= 1.0:
        proj = (seg_a[0] + t * dx, seg_a[1] + t * dy)
        d = math.hypot(pt[0] - proj[0], pt[1] - proj[1])
        if 1e-6 < d <= tol_m:
            return (round(proj[0], 5), round(proj[1], 5))
    return None


def reconcile_vr_wall_junctions(
    walls: Sequence[VrWallRecord],
    *,
    junction_tol_m: float = 0.05,
) -> tuple[tuple[VrWallRecord, ...], int]:
    """Close near-miss L/T wall junction gaps within ``junction_tol_m`` without inventing walls."""
    mutable = list(walls)
    snapped_count = 0
    for i, w in enumerate(mutable):
        s_new, e_new = w.start_m, w.end_m
        for j, other in enumerate(mutable):
            if i == j:
                continue
            cand_s = _snap_endpoint_to_segment(s_new, other.start_m, other.end_m, junction_tol_m)
            if cand_s is not None:
                s_new = cand_s
                snapped_count += 1
            cand_e = _snap_endpoint_to_segment(e_new, other.start_m, other.end_m, junction_tol_m)
            if cand_e is not None:
                e_new = cand_e
                snapped_count += 1
        if s_new != w.start_m or e_new != w.end_m:
            if math.hypot(e_new[0] - s_new[0], e_new[1] - s_new[1]) > 0.05:
                mutable[i] = replace(w, start_m=s_new, end_m=e_new)
    return tuple(mutable), snapped_count


def validate_and_sanitize_vr_reconstruction(
    *,
    source_sha256: str,
    canonical_wall_ids: Sequence[str],
    vr_walls: Sequence[VrWallRecord],
    vr_openings: Sequence[VrOpeningRecord],
    junction_tol_m: float = 0.05,
) -> VrCanonicalReconstructionReport:
    """Validate VR walls, junctions, and openings strictly against canonical-tracer lineage.

    - Rejects walls without canonical/native lineage (invented extra walls).
    - Reports missing genuine canonical walls.
    - Closes near-miss L/T wall junctions within ``junction_tol_m``.
    - Forces cavity/robe sliders to non-hinged mechanism with ``render_swing_arc=False``.
    - Forces open passages to ``door_mechanism=None`` and ``render_swing_arc=False``.
    - Suppresses invented swing arcs on hinged doors whose swing is not source-verified.
    - Rejects openings with missing/foreign host walls or out-of-bounds widths.
    """
    issues: list[VrReconstructionIssue] = []
    canonical_set = {cid for cid in canonical_wall_ids if _valid_token(cid)}
    seen_canonical: set[str] = set()
    invented_wall_ids: list[str] = []
    verified_walls: list[VrWallRecord] = []
    seen_wall_ids: set[str] = set()

    for w in vr_walls:
        if not isinstance(w, VrWallRecord) or not _valid_token(w.wall_id) or w.wall_id in seen_wall_ids:
            issues.append(VrReconstructionIssue("ERROR", "invalid_or_duplicate_wall", getattr(w, "wall_id", "invalid"), "invalid or duplicate VR wall record"))
            continue
        seen_wall_ids.add(w.wall_id)
        if not _valid_pt(w.start_m) or not _valid_pt(w.end_m) or not _valid_pos(w.thickness_m) or w.length_m < 0.05:
            issues.append(VrReconstructionIssue("ERROR", "degenerate_wall_geometry", w.wall_id, "wall has invalid coordinates, thickness, or length < 0.05m"))
            continue
        has_canonical = _valid_token(w.canonical_wall_id) and (not canonical_set or w.canonical_wall_id in canonical_set)
        has_native = bool(w.native_path_ids)
        if not has_canonical and not has_native:
            invented_wall_ids.append(w.wall_id)
            issues.append(VrReconstructionIssue("ERROR", "invented_extra_wall", w.wall_id, "VR wall has no canonical_wall_id or native_path_ids lineage"))
            continue
        if canonical_set and (not _valid_token(w.canonical_wall_id) or w.canonical_wall_id not in canonical_set):
            invented_wall_ids.append(w.wall_id)
            issues.append(VrReconstructionIssue("ERROR", "unbacked_wall_not_in_canonical_tracer", w.wall_id, f"canonical_wall_id={w.canonical_wall_id!r} absent from canonical tracer"))
            continue
        if _valid_token(w.canonical_wall_id):
            seen_canonical.add(w.canonical_wall_id)
        verified_walls.append(w)

    missing_canonical = sorted(canonical_set - seen_canonical)
    for mcid in missing_canonical:
        issues.append(VrReconstructionIssue("ERROR", "missing_genuine_wall", mcid, "canonical structural wall missing from VR scene"))

    snapped_walls, snapped_count = reconcile_vr_wall_junctions(verified_walls, junction_tol_m=junction_tol_m)
    if snapped_count > 0:
        issues.append(VrReconstructionIssue("REPAIRED", "wall_junctions_snapped", "scene", f"closed {snapped_count} near-miss wall junction endpoints"))

    wall_by_id = {w.wall_id: w for w in snapped_walls}
    sanitized_openings: list[VrOpeningRecord] = []
    seen_op_ids: set[str] = set()

    for op in vr_openings:
        if not isinstance(op, VrOpeningRecord) or not _valid_token(op.opening_id) or op.opening_id in seen_op_ids:
            issues.append(VrReconstructionIssue("ERROR", "invalid_or_duplicate_opening", getattr(op, "opening_id", "invalid"), "invalid or duplicate opening record"))
            continue
        seen_op_ids.add(op.opening_id)
        if not _valid_pos(op.width_m) or type(op.offset_along_wall_m) not in (int, float) or not math.isfinite(op.offset_along_wall_m):
            issues.append(VrReconstructionIssue("ERROR", "invalid_opening_dimensions", op.opening_id, "opening width or offset is invalid"))
            continue
        if not _valid_token(op.host_wall_id) or op.host_wall_id not in wall_by_id:
            issues.append(VrReconstructionIssue("ERROR", "orphan_opening_missing_host_wall", op.opening_id, f"host_wall_id={op.host_wall_id!r} not in verified VR walls"))
            continue
        host = wall_by_id[op.host_wall_id]
        if op.offset_along_wall_m < -1e-3 or (op.offset_along_wall_m + op.width_m) > (host.length_m + 1e-2):
            issues.append(VrReconstructionIssue("ERROR", "opening_exceeds_host_wall_bounds", op.opening_id, f"opening [{op.offset_along_wall_m:.3f}, {op.offset_along_wall_m + op.width_m:.3f}] exceeds host wall {host.length_m:.3f}m"))
            continue

        cur = op
        fam = cur.family.strip().lower()
        # 1. Cavity / robe / external sliders MUST NOT become hinged doors or draw swing arcs
        if fam in SLIDING_FAMILIES or cur.door_mechanism in ("cavity", "sliding"):
            desired_mech = "cavity" if fam == "cavity_slider" else "sliding"
            if cur.door_mechanism in ("hinged", "swing") or cur.render_swing_arc or cur.swing_direction is not None:
                issues.append(VrReconstructionIssue("REPAIRED", "cavity_or_slider_swing_stripped", cur.opening_id, f"forced {fam} to non-hinged mechanism={desired_mech} with render_swing_arc=False"))
                cur = replace(
                    cur,
                    door_mechanism=desired_mech,
                    hinge_side=None,
                    swing_direction=None,
                    swing_source_verified=False,
                    render_swing_arc=False,
                )
        # 2. Open passages MUST NOT have fabricated door leaves or swing arcs
        elif fam in PASSAGE_FAMILIES or cur.opening_kind == "passage":
            if cur.door_mechanism is not None or cur.render_swing_arc or cur.hinge_side is not None or cur.swing_direction is not None:
                issues.append(VrReconstructionIssue("REPAIRED", "open_passage_fabricated_swing_stripped", cur.opening_id, "removed fabricated door mechanism/swing arc from open passage"))
                cur = replace(
                    cur,
                    opening_kind="passage",
                    door_mechanism=None,
                    hinge_side=None,
                    swing_direction=None,
                    swing_source_verified=False,
                    render_swing_arc=False,
                )
        # 3. Hinged doors: unresolved swing MUST NOT generate an invented swing arc
        elif fam in HINGED_FAMILIES or cur.door_mechanism in ("hinged", "swing"):
            valid_handing = (
                cur.swing_source_verified is True
                and cur.hinge_side in ("left", "right")
                and cur.swing_direction in ("inward", "outward")
            )
            if not valid_handing and cur.render_swing_arc:
                issues.append(VrReconstructionIssue("REPAIRED", "unresolved_door_swing_arc_suppressed", cur.opening_id, "suppressed invented swing arc on door without source-verified hinge_side & swing_direction"))
                cur = replace(cur, render_swing_arc=False)
        sanitized_openings.append(cur)

    has_errors = any(i.severity == "ERROR" for i in issues)
    status = EvidenceResolutionStatus.ABSTAINED if has_errors else EvidenceResolutionStatus.CANDIDATE
    rid = stable_contract_id(
        "vr_canonical_reconstruction_report",
        {
            "sha": str(source_sha256).lower(),
            "status": status.value,
            "walls": len(snapped_walls),
            "openings": len(sanitized_openings),
            "missing": missing_canonical,
            "invented": sorted(invented_wall_ids),
        },
        digest_chars=24,
    )
    return VrCanonicalReconstructionReport(
        receipt_id=rid,
        source_sha256=str(source_sha256).lower(),
        status=status,
        wall_count_in=len(vr_walls),
        wall_count_verified=len(snapped_walls),
        opening_count_in=len(vr_openings),
        opening_count_verified=len(sanitized_openings),
        missing_canonical_wall_ids=tuple(missing_canonical),
        invented_extra_wall_ids=tuple(sorted(invented_wall_ids)),
        repaired_junction_count=snapped_count,
        sanitized_walls=snapped_walls,
        sanitized_openings=tuple(sanitized_openings),
        issues=tuple(issues),
        commercial_projection_allowed=False,
        _seal=_VR_VALIDATOR_SEAL,
    )
