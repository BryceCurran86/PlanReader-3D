"""Universal structural wall, pier, excursion & door-host integrity engine (AG36–AG40).

Zero job-specific identifiers, room names, page numbers, coordinates, or benchmark values.
Covers:
- AG36: Detect missing genuine internal structural walls vs canonical tracer inventory.
- AG37: Reject invented/unbacked extra walls lacking canonical/native path lineage.
- AG38: Filter exterior nonstructural excursions (eaves, porch edges, site stubs, furniture)
        outside the authenticated structural building envelope.
- AG39: Preserve genuine short structural wall flanks and masonry/stud piers (0.08–0.65 m)
        with verified native wall-band thickness or jamb support.
- AG40: Authenticate physical door host walls and flanking jamb/pier support.

Producer-sealed (`commercial_projection_allowed=False`).
"""
from __future__ import annotations

from dataclasses import dataclass
import math
from typing import Any, Mapping, Sequence, Tuple

from shapely.geometry import LineString, Polygon

from pb_migration_contracts import EvidenceResolutionStatus, stable_contract_id

SCHEMA_VERSION = "1.0.0"
_WALL_HOST_SEAL = object()

NONSTRUCTURAL_EXCURSION_ROLES = frozenset(
    {"eave_overhang", "porch_edge", "site_fence", "furniture", "joinery", "annotation", "fixture"}
)


def _valid_token(v: object) -> bool:
    return type(v) is str and bool(v) and v == v.strip()


def _valid_pos(v: object) -> bool:
    return type(v) in (int, float) and math.isfinite(float(v)) and float(v) > 0.0


@dataclass(frozen=True)
class StructuralWallCandidate:
    wall_id: str
    canonical_wall_id: str | None
    role: str  # "exterior" | "party_wall" | "internal" | "pier" | nonstructural roles
    start_m: Tuple[float, float]
    end_m: Tuple[float, float]
    thickness_m: float
    native_path_ids: Tuple[int, ...] = ()
    has_wall_band_fill: bool = False
    is_jamb_flank: bool = False

    @property
    def length_m(self) -> float:
        return math.hypot(self.end_m[0] - self.start_m[0], self.end_m[1] - self.start_m[1])


@dataclass(frozen=True)
class DoorHostCandidate:
    door_id: str
    host_wall_id: str | None
    offset_along_wall_m: float
    width_m: float
    adjacent_pier_ids: Tuple[str, ...] = ()


@dataclass(frozen=True)
class WallHostIntegrityReceipt:
    receipt_id: str
    source_sha256: str
    status: EvidenceResolutionStatus
    missing_internal_wall_ids: Tuple[str, ...]
    invented_wall_ids: Tuple[str, ...]
    filtered_excursion_wall_ids: Tuple[str, ...]
    preserved_short_pier_ids: Tuple[str, ...]
    authenticated_door_ids: Tuple[str, ...]
    unhosted_door_ids: Tuple[str, ...]
    retained_walls: Tuple[StructuralWallCandidate, ...]
    schema_version: str = SCHEMA_VERSION
    commercial_projection_allowed: bool = False
    _seal: object = None

    def __post_init__(self) -> None:
        if self._seal is not _WALL_HOST_SEAL:
            raise TypeError("WallHostIntegrityReceipt is producer-owned")


def detect_missing_internal_walls(
    canonical_internal_walls: Sequence[StructuralWallCandidate],
    exported_walls: Sequence[StructuralWallCandidate],
    *,
    geom_tol_m: float = 0.08,
) -> Tuple[str, ...]:
    """AG36: Return canonical internal wall IDs absent from exported walls (by ID or geometry)."""
    missing: list[str] = []
    for cw in canonical_internal_walls:
        cid = cw.canonical_wall_id or cw.wall_id
        cline = LineString([cw.start_m, cw.end_m])
        # Geometric similarity is corroboration, not identity or source evidence.
        matches = [
            w for w in exported_walls
            if w.canonical_wall_id == cid
            and bool(cw.native_path_ids)
            and set(w.native_path_ids) == set(cw.native_path_ids)
            and w.length_m > 1e-4
            and cline.hausdorff_distance(LineString([w.start_m, w.end_m])) <= geom_tol_m
        ]
        if len(matches) != 1:
            missing.append(cid)
    return tuple(sorted(set(missing)))


def reject_invented_walls(
    walls: Sequence[StructuralWallCandidate],
    *,
    canonical_wall_ids: Sequence[str] = (),
) -> tuple[tuple[StructuralWallCandidate, ...], tuple[str, ...]]:
    """AG37: Split walls into source-backed walls and invented/unbacked extra wall IDs."""
    canon_set = {c for c in canonical_wall_ids if _valid_token(c)}
    kept: list[StructuralWallCandidate] = []
    invented: list[str] = []
    for w in walls:
        has_native = bool(w.native_path_ids) and all(
            type(i) is int and i >= 0 for i in w.native_path_ids
        )
        has_canon = _valid_token(w.canonical_wall_id) and w.canonical_wall_id in canon_set
        if not has_canon or not has_native:
            invented.append(w.wall_id)
            continue
        kept.append(w)
    return tuple(kept), tuple(sorted(set(invented)))


def filter_exterior_nonstructural_excursions(
    walls: Sequence[StructuralWallCandidate],
    *,
    structural_envelope_ring_m: Sequence[Tuple[float, float]] | None = None,
    min_structural_thickness_m: float = 0.07,
    envelope_margin_m: float = 0.12,
) -> tuple[tuple[StructuralWallCandidate, ...], tuple[str, ...]]:
    """AG38: Separate nonstructural exterior excursions from genuine structural walls."""
    envelope = None
    if structural_envelope_ring_m is not None and len(structural_envelope_ring_m) >= 3:
        p = Polygon(structural_envelope_ring_m)
        if p.is_valid and p.area > 0:
            envelope = p.buffer(float(envelope_margin_m), join_style=2)

    kept: list[StructuralWallCandidate] = []
    filtered: list[str] = []
    for w in walls:
        role_low = w.role.strip().lower()
        if role_low in NONSTRUCTURAL_EXCURSION_ROLES:
            filtered.append(w.wall_id)
            continue
        if not _valid_pos(w.thickness_m) or w.thickness_m < min_structural_thickness_m:
            filtered.append(w.wall_id)
            continue
        if envelope is not None:
            seg = LineString([w.start_m, w.end_m])
            inside_len = seg.intersection(envelope).length
            if w.length_m > 1e-6 and (inside_len / w.length_m) < 0.25 and not w.has_wall_band_fill:
                filtered.append(w.wall_id)
                continue
        kept.append(w)
    return tuple(kept), tuple(sorted(set(filtered)))


def preserve_short_structural_walls_and_piers(
    walls: Sequence[StructuralWallCandidate],
    *,
    min_pier_len_m: float = 0.08,
    max_pier_len_m: float = 0.65,
    min_thickness_m: float = 0.07,
) -> Tuple[str, ...]:
    """AG39: Identify genuine short structural wall flanks & piers that must be preserved."""
    preserved: list[str] = []
    for w in walls:
        if min_pier_len_m <= w.length_m <= max_pier_len_m and w.thickness_m >= min_thickness_m:
            if w.has_wall_band_fill or w.is_jamb_flank or w.role.strip().lower() == "pier" or bool(w.native_path_ids):
                preserved.append(w.wall_id)
    return tuple(sorted(set(preserved)))


def authenticate_door_wall_hosts(
    doors: Sequence[DoorHostCandidate],
    walls: Sequence[StructuralWallCandidate],
) -> tuple[tuple[str, ...], tuple[str, ...]]:
    """AG40: Verify every door has a genuine host wall and fits within its structural span."""
    from collections import Counter
    counts = Counter(w.wall_id for w in walls)
    wall_by_id = {
        w.wall_id: w for w in walls
        if counts[w.wall_id] == 1 and _valid_token(w.canonical_wall_id)
        and w.native_path_ids and all(type(i) is int and i >= 0 for i in w.native_path_ids)
        and w.role in ("internal", "exterior", "party_wall", "pier")
    }
    ok: list[str] = []
    unhosted: list[str] = []
    for d in doors:
        if not _valid_token(d.host_wall_id) or d.host_wall_id not in wall_by_id:
            unhosted.append(d.door_id)
            continue
        host = wall_by_id[d.host_wall_id]
        if (
            not _valid_pos(d.width_m)
            or type(d.offset_along_wall_m) not in (int, float)
            or not math.isfinite(d.offset_along_wall_m)
            or d.offset_along_wall_m < -1e-3
            or (d.offset_along_wall_m + d.width_m) > (host.length_m + 1e-2)
        ):
            unhosted.append(d.door_id)
            continue
        if any(pid not in wall_by_id for pid in d.adjacent_pier_ids):
            unhosted.append(d.door_id)
            continue
        ok.append(d.door_id)
    return tuple(sorted(set(ok))), tuple(sorted(set(unhosted)))


def audit_wall_and_door_host_integrity(
    *,
    source_sha256: str,
    canonical_internal_walls: Sequence[StructuralWallCandidate],
    exported_walls: Sequence[StructuralWallCandidate],
    doors: Sequence[DoorHostCandidate],
    canonical_wall_ids: Sequence[str] = (),
    structural_envelope_ring_m: Sequence[Tuple[float, float]] | None = None,
) -> WallHostIntegrityReceipt:
    """Run unified AG36–AG40 wall, excursion, pier & door-host integrity audit."""
    backed, invented = reject_invented_walls(exported_walls, canonical_wall_ids=canonical_wall_ids)
    structural, excursions = filter_exterior_nonstructural_excursions(
        backed, structural_envelope_ring_m=structural_envelope_ring_m
    )
    missing_int = detect_missing_internal_walls(canonical_internal_walls, structural)
    piers = preserve_short_structural_walls_and_piers(structural)
    ok_doors, bad_doors = authenticate_door_wall_hosts(doors, structural)

    clean = not missing_int and not invented and not bad_doors
    status = EvidenceResolutionStatus.CANDIDATE if clean else EvidenceResolutionStatus.ABSTAINED
    rid = stable_contract_id(
        "wall_host_integrity",
        {
            "sha": str(source_sha256).lower(),
            "status": status.value,
            "missing": missing_int,
            "invented": invented,
            "excursions": excursions,
            "unhosted": bad_doors,
        },
        digest_chars=24,
    )
    return WallHostIntegrityReceipt(
        receipt_id=rid,
        source_sha256=str(source_sha256).lower(),
        status=status,
        missing_internal_wall_ids=missing_int,
        invented_wall_ids=invented,
        filtered_excursion_wall_ids=excursions,
        preserved_short_pier_ids=piers,
        authenticated_door_ids=ok_doors,
        unhosted_door_ids=bad_doors,
        retained_walls=structural,
        commercial_projection_allowed=False,
        _seal=_WALL_HOST_SEAL,
    )


def audit_native_wall_path_coverage(
    canonical_path_ids: Sequence[int],
    physical_wall_path_ids: Sequence[int],
) -> tuple[tuple[int, ...], tuple[int, ...]]:
    """Compare independent same-page source path inventories, not wall authority.

    A shared native path is only a correspondence candidate. Unmatched paths
    are retained as diagnostics, since either producer may represent additional
    legitimate wall geometry or use different primitive decomposition.
    """
    if any(type(i) is not int or i < 0 for ids in
           (canonical_path_ids, physical_wall_path_ids) for i in ids):
        raise ValueError("invalid_native_wall_path_identity")
    canonical = set(canonical_path_ids)
    physical = set(physical_wall_path_ids)
    return tuple(sorted(canonical - physical)), tuple(sorted(physical - canonical))
