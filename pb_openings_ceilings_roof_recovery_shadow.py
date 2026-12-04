"""Shadow-mode opening host/frame authority, ceiling occurrences, roof authentication, and glazing deductions.

Covers Batch C shadow contracts:
- Tasks 11 & 14: Door/window host identities and external opening frame authority
- Tasks 12 & 15: Source-backed ceiling heights, material associations, and independent ceiling-finish occurrences
- Task 17: Roof geometry authentication against independent elevation/section drawing evidence
- Task 18: Glazing dimensions, clear-glass vs frame split, and exact wall area deductions

Strict shadow-only contract:
- ``diagnostic_only=True`` and ``commercial_projection_allowed=False`` on every output.
- Never mutates inputs, never uses project names/filenames/expected BOQ values, and
  fails closed (``ABSTAINED`` or ``CONFLICT``) on unhosted/ambiguous openings,
  unbacked ceiling heights, uncorroborated roof pitches, or over-deducted walls.
"""

from __future__ import annotations

import math
from collections.abc import Sequence
from dataclasses import dataclass

from pb_migration_contracts import EvidenceResolutionStatus, stable_contract_id

SCHEMA_VERSION = "planreader.openings_ceilings_roof_recovery_shadow.v1"
_EPS = 1e-5

Point = tuple[float, float]


@dataclass(frozen=True)
class BuildingViewScope:
    """Immutable document/revision/page/viewport provenance scope."""

    document_id: str
    revision_id: str
    source_sha256: str
    page_id: str
    viewport_id: str

    def __post_init__(self) -> None:
        for name in ("document_id", "revision_id", "page_id", "viewport_id"):
            val = getattr(self, name)
            if not isinstance(val, str) or not val.strip():
                raise ValueError(f"{name} must be a non-empty string")
        sha = self.source_sha256
        if not isinstance(sha, str) or len(sha) != 64 or any(c not in "0123456789abcdef" for c in sha.lower()):
            raise ValueError("source_sha256 must be a 64-character lowercase hex digest")


def _valid_point(pt: Point) -> Point | None:
    if not isinstance(pt, (tuple, list)) or len(pt) != 2:
        return None
    x, y = pt[0], pt[1]
    if isinstance(x, bool) or isinstance(y, bool) or not isinstance(x, (int, float)) or not isinstance(y, (int, float)):
        return None
    fx, fy = float(x), float(y)
    if not (math.isfinite(fx) and math.isfinite(fy)):
        return None
    return (fx, fy)


def _pos_float(val: object) -> float | None:
    if isinstance(val, bool) or not isinstance(val, (int, float)):
        return None
    f = float(val)
    return f if math.isfinite(f) and f > _EPS else None


def _nonneg_float(val: object) -> float | None:
    if isinstance(val, bool) or not isinstance(val, (int, float)):
        return None
    f = float(val)
    return f if math.isfinite(f) and f >= 0.0 else None


def _has_provenance(ids: Sequence[str]) -> bool:
    return bool(ids) and all(isinstance(s, str) and bool(s.strip()) for s in ids)


# ---------------------------------------------------------------------------
# Tasks 11 & 14: Door/window host identities & external opening frame authority
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class HostWallSegmentEvidence:
    """Authenticated wall centerline/face segment capable of hosting openings."""

    wall_id: str
    start_pt: Point
    end_pt: Point
    thickness_pt: float
    is_external: bool
    source_evidence_ids: tuple[str, ...]


@dataclass(frozen=True)
class OpeningFrameEvidence:
    """Door or window opening span with jamb coordinates and frame depth."""

    opening_id: str
    kind: str  # "door" | "window"
    jamb_a_pt: Point
    jamb_b_pt: Point
    frame_depth_pt: float
    tag_text: str
    source_evidence_ids: tuple[str, ...]


@dataclass(frozen=True)
class HostedOpeningRecordShadow:
    """One authenticated opening bound to a unique host wall."""

    binding_id: str
    opening_id: str
    kind: str
    tag_text: str
    host_wall_id: str
    is_external_host: bool
    opening_width_pt: float
    wall_offset_start_pt: float
    wall_offset_end_pt: float
    frame_depth_pt: float
    source_evidence_ids: tuple[str, ...]


@dataclass(frozen=True)
class OpeningHostAuthorityShadow:
    """Shadow result for Tasks 11 & 14."""

    status: EvidenceResolutionStatus
    reason_codes: tuple[str, ...]
    scope: BuildingViewScope
    candidate_id: str | None = None
    hosted_openings: tuple[HostedOpeningRecordShadow, ...] = ()
    diagnostic_only: bool = True
    commercial_projection_allowed: bool = False
    schema_version: str = SCHEMA_VERSION


def recover_opening_host_and_frame_authority_shadow(
    *,
    scope: BuildingViewScope,
    host_walls: Sequence[HostWallSegmentEvidence],
    openings: Sequence[OpeningFrameEvidence],
    max_frame_to_wall_thickness_ratio: float = 1.5,
) -> OpeningHostAuthorityShadow:
    """Bind door/window openings to unique host walls and validate external frame authority (Tasks 11, 14).

    - Both opening jambs must lie collinearly on a single host wall within its endpoints.
    - External openings must have a frame depth consistent with their host wall thickness.
    - Fails closed on unhosted openings (``ABSTAINED``), multi-host ambiguity (``CONFLICT``),
      overlapping openings on the same wall (``CONFLICT``), or incompatible frame depth (``CONFLICT``).
    """
    if not host_walls or not openings:
        return OpeningHostAuthorityShadow(
            status=EvidenceResolutionStatus.ABSTAINED,
            reason_codes=("missing_host_walls_or_openings",),
            scope=scope,
        )

    valid_walls: list[tuple[HostWallSegmentEvidence, Point, Point, float, float, float]] = []
    seen_wall_ids: set[str] = set()
    for w in sorted(host_walls, key=lambda item: item.wall_id):
        if not w.wall_id.strip() or w.wall_id in seen_wall_ids:
            return OpeningHostAuthorityShadow(
                status=EvidenceResolutionStatus.CONFLICT,
                reason_codes=("duplicate_or_empty_host_wall_id",),
                scope=scope,
            )
        seen_wall_ids.add(w.wall_id)
        p0, p1 = _valid_point(w.start_pt), _valid_point(w.end_pt)
        thick = _pos_float(w.thickness_pt)
        if p0 is None or p1 is None or thick is None or not _has_provenance(w.source_evidence_ids):
            return OpeningHostAuthorityShadow(
                status=EvidenceResolutionStatus.ABSTAINED,
                reason_codes=("invalid_host_wall_evidence",),
                scope=scope,
            )
        dx, dy = p1[0] - p0[0], p1[1] - p0[1]
        length = math.hypot(dx, dy)
        if length <= _EPS:
            return OpeningHostAuthorityShadow(
                status=EvidenceResolutionStatus.ABSTAINED,
                reason_codes=("degenerate_host_wall_length",),
                scope=scope,
            )
        valid_walls.append((w, p0, p1, length, dx / length, dy / length))

    hosted: list[HostedOpeningRecordShadow] = []
    wall_intervals: dict[str, list[tuple[float, float, str]]] = {}
    seen_opening_ids: set[str] = set()

    for op in sorted(openings, key=lambda item: item.opening_id):
        if not op.opening_id.strip() or op.opening_id in seen_opening_ids:
            return OpeningHostAuthorityShadow(
                status=EvidenceResolutionStatus.CONFLICT,
                reason_codes=("duplicate_or_empty_opening_id",),
                scope=scope,
            )
        seen_opening_ids.add(op.opening_id)
        if op.kind not in ("door", "window"):
            return OpeningHostAuthorityShadow(
                status=EvidenceResolutionStatus.ABSTAINED,
                reason_codes=("unsupported_opening_kind",),
                scope=scope,
            )
        ja, jb = _valid_point(op.jamb_a_pt), _valid_point(op.jamb_b_pt)
        fdepth = _pos_float(op.frame_depth_pt)
        if ja is None or jb is None or fdepth is None or not _has_provenance(op.source_evidence_ids):
            return OpeningHostAuthorityShadow(
                status=EvidenceResolutionStatus.ABSTAINED,
                reason_codes=("invalid_opening_frame_evidence",),
                scope=scope,
            )
        op_width = math.hypot(jb[0] - ja[0], jb[1] - ja[1])
        if op_width <= _EPS:
            return OpeningHostAuthorityShadow(
                status=EvidenceResolutionStatus.ABSTAINED,
                reason_codes=("degenerate_opening_span",),
                scope=scope,
            )

        matches: list[tuple[HostWallSegmentEvidence, float, float]] = []
        for w, p0, _p1, wlen, ux, uy in valid_walls:
            vax, vay = ja[0] - p0[0], ja[1] - p0[1]
            vbx, vby = jb[0] - p0[0], jb[1] - p0[1]
            perp_a = abs(ux * vay - uy * vax)
            perp_b = abs(ux * vby - uy * vbx)
            # Jambs must lie within half wall thickness + eps of wall axis.
            axis_tol = max(_EPS, 0.5 * w.thickness_pt + _EPS)
            if perp_a > axis_tol or perp_b > axis_tol:
                continue
            ta = ux * vax + uy * vay
            tb = ux * vbx + uy * vby
            lo, hi = (ta, tb) if ta <= tb else (tb, ta)
            if lo < -_EPS or hi > wlen + _EPS:
                continue
            matches.append((w, max(0.0, lo), min(wlen, hi)))

        if not matches:
            return OpeningHostAuthorityShadow(
                status=EvidenceResolutionStatus.ABSTAINED,
                reason_codes=("opening_unhosted_or_overhanging_wall",),
                scope=scope,
            )
        if len(matches) > 1:
            return OpeningHostAuthorityShadow(
                status=EvidenceResolutionStatus.CONFLICT,
                reason_codes=("ambiguous_multiple_host_walls_for_opening",),
                scope=scope,
            )

        host_w, lo, hi = matches[0]
        if host_w.is_external and fdepth > host_w.thickness_pt * max_frame_to_wall_thickness_ratio + _EPS:
            return OpeningHostAuthorityShadow(
                status=EvidenceResolutionStatus.CONFLICT,
                reason_codes=("external_opening_frame_depth_exceeds_host_wall",),
                scope=scope,
            )

        wall_intervals.setdefault(host_w.wall_id, []).append((lo, hi, op.opening_id))
        bid = stable_contract_id(
            "opening_host_shadow",
            {
                "document_id": scope.document_id,
                "page_id": scope.page_id,
                "opening_id": op.opening_id,
                "host_wall_id": host_w.wall_id,
            },
        )
        hosted.append(
            HostedOpeningRecordShadow(
                binding_id=bid,
                opening_id=op.opening_id,
                kind=op.kind,
                tag_text=op.tag_text.strip(),
                host_wall_id=host_w.wall_id,
                is_external_host=host_w.is_external,
                opening_width_pt=round(op_width, 6),
                wall_offset_start_pt=round(lo, 6),
                wall_offset_end_pt=round(hi, 6),
                frame_depth_pt=round(fdepth, 6),
                source_evidence_ids=tuple(sorted(set(op.source_evidence_ids) | set(host_w.source_evidence_ids))),
            )
        )

    # Reject overlapping openings on the same host wall.
    for intervals in wall_intervals.values():
        intervals.sort(key=lambda item: (item[0], item[1], item[2]))
        for idx in range(len(intervals) - 1):
            if intervals[idx][1] > intervals[idx + 1][0] + _EPS:
                return OpeningHostAuthorityShadow(
                    status=EvidenceResolutionStatus.CONFLICT,
                    reason_codes=("overlapping_openings_on_host_wall",),
                    scope=scope,
                )

    cid = stable_contract_id(
        "opening_host_authority_shadow",
        {
            "document_id": scope.document_id,
            "revision_id": scope.revision_id,
            "page_id": scope.page_id,
            "binding_ids": [h.binding_id for h in hosted],
        },
    )
    return OpeningHostAuthorityShadow(
        status=EvidenceResolutionStatus.CANDIDATE,
        reason_codes=(),
        scope=scope,
        candidate_id=cid,
        hosted_openings=tuple(hosted),
    )


# ---------------------------------------------------------------------------
# Tasks 12 & 15: Ceiling heights, material associations & independent occurrences
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class RoomCeilingZoneEvidence:
    """One bounded room/ceiling zone with area and source polygon provenance."""

    zone_id: str
    room_label: str
    area_m2: float
    source_polygon_id: str


@dataclass(frozen=True)
class CeilingHeightWitnessEvidence:
    """Source-backed ceiling height observation from section/elevation/RCP."""

    witness_id: str
    zone_id: str
    height_mm: float
    source_view_id: str
    elevation_figure_id: str


@dataclass(frozen=True)
class CeilingFinishCalloutEvidence:
    """Source-backed ceiling material/finish callout for a specific zone."""

    callout_id: str
    zone_id: str
    material_code: str
    finish_group: str
    source_evidence_ids: tuple[str, ...]


@dataclass(frozen=True)
class CeilingFinishOccurrenceShadow:
    """One independent source-backed ceiling finish occurrence."""

    occurrence_id: str
    zone_id: str
    room_label: str
    area_m2: float
    ceiling_height_mm: float
    material_code: str
    finish_group: str
    height_witness_ids: tuple[str, ...]
    callout_ids: tuple[str, ...]


@dataclass(frozen=True)
class CeilingRecoveryShadow:
    """Shadow result for Tasks 12 & 15."""

    status: EvidenceResolutionStatus
    reason_codes: tuple[str, ...]
    scope: BuildingViewScope
    candidate_id: str | None = None
    occurrences: tuple[CeilingFinishOccurrenceShadow, ...] = ()
    area_m2_by_material: tuple[tuple[str, float], ...] = ()
    diagnostic_only: bool = True
    commercial_projection_allowed: bool = False
    schema_version: str = SCHEMA_VERSION


def recover_ceiling_height_and_finish_occurrences_shadow(
    *,
    scope: BuildingViewScope,
    zones: Sequence[RoomCeilingZoneEvidence],
    height_witnesses: Sequence[CeilingHeightWitnessEvidence],
    finish_callouts: Sequence[CeilingFinishCalloutEvidence],
    height_tolerance_mm: float = 5.0,
) -> CeilingRecoveryShadow:
    """Recover independent ceiling-finish occurrences with source-backed heights (Tasks 12, 15).

    - Every zone requires >= 1 source-backed height witness and >= 1 material callout.
    - Conflicting heights (> ``height_tolerance_mm``) or conflicting material codes on
      the same zone fail closed with ``CONFLICT``.
    - Preserves independent occurrences per zone alongside exact material area totals.
    """
    if not zones:
        return CeilingRecoveryShadow(
            status=EvidenceResolutionStatus.ABSTAINED,
            reason_codes=("missing_ceiling_zones",),
            scope=scope,
        )

    height_by_zone: dict[str, list[CeilingHeightWitnessEvidence]] = {}
    for hw in height_witnesses:
        hval = _pos_float(hw.height_mm)
        if not hw.witness_id.strip() or not hw.zone_id.strip() or hval is None or not hw.source_view_id.strip() or not hw.elevation_figure_id.strip():
            return CeilingRecoveryShadow(
                status=EvidenceResolutionStatus.ABSTAINED,
                reason_codes=("invalid_ceiling_height_witness",),
                scope=scope,
            )
        height_by_zone.setdefault(hw.zone_id.strip(), []).append(hw)

    callout_by_zone: dict[str, list[CeilingFinishCalloutEvidence]] = {}
    for fc in finish_callouts:
        if (
            not fc.callout_id.strip()
            or not fc.zone_id.strip()
            or not fc.material_code.strip()
            or not fc.finish_group.strip()
            or not _has_provenance(fc.source_evidence_ids)
        ):
            return CeilingRecoveryShadow(
                status=EvidenceResolutionStatus.ABSTAINED,
                reason_codes=("invalid_ceiling_finish_callout",),
                scope=scope,
            )
        callout_by_zone.setdefault(fc.zone_id.strip(), []).append(fc)

    occurrences: list[CeilingFinishOccurrenceShadow] = []
    totals_by_mat: dict[str, float] = {}
    seen_zone_ids: set[str] = set()

    for zone in sorted(zones, key=lambda z: z.zone_id):
        zid = zone.zone_id.strip()
        area = _pos_float(zone.area_m2)
        if not zid or zid in seen_zone_ids or area is None or not zone.source_polygon_id.strip():
            return CeilingRecoveryShadow(
                status=EvidenceResolutionStatus.CONFLICT if zid in seen_zone_ids else EvidenceResolutionStatus.ABSTAINED,
                reason_codes=("duplicate_or_invalid_ceiling_zone",),
                scope=scope,
            )
        seen_zone_ids.add(zid)

        hws = height_by_zone.get(zid, [])
        if not hws:
            return CeilingRecoveryShadow(
                status=EvidenceResolutionStatus.ABSTAINED,
                reason_codes=("missing_source_backed_ceiling_height",),
                scope=scope,
            )
        h_vals = [float(h.height_mm) for h in hws]
        if max(h_vals) - min(h_vals) > height_tolerance_mm + _EPS:
            return CeilingRecoveryShadow(
                status=EvidenceResolutionStatus.CONFLICT,
                reason_codes=("conflicting_ceiling_height_witnesses",),
                scope=scope,
            )
        resolved_h = round(sum(h_vals) / len(h_vals), 4)

        fcs = callout_by_zone.get(zid, [])
        if not fcs:
            return CeilingRecoveryShadow(
                status=EvidenceResolutionStatus.ABSTAINED,
                reason_codes=("missing_ceiling_material_association",),
                scope=scope,
            )
        mat_pairs = {(c.material_code.strip().upper(), c.finish_group.strip().upper()) for c in fcs}
        if len(mat_pairs) > 1:
            return CeilingRecoveryShadow(
                status=EvidenceResolutionStatus.CONFLICT,
                reason_codes=("conflicting_ceiling_material_callout",),
                scope=scope,
            )
        mat_code, finish_grp = next(iter(mat_pairs))
        hw_ids = tuple(sorted(h.witness_id for h in hws))
        fc_ids = tuple(sorted(c.callout_id for c in fcs))
        oid = stable_contract_id(
            "ceiling_occurrence_shadow",
            {
                "document_id": scope.document_id,
                "page_id": scope.page_id,
                "zone_id": zid,
                "material_code": mat_code,
                "height_mm": f"{resolved_h:.2f}",
            },
        )
        occurrences.append(
            CeilingFinishOccurrenceShadow(
                occurrence_id=oid,
                zone_id=zid,
                room_label=zone.room_label.strip(),
                area_m2=round(area, 6),
                ceiling_height_mm=resolved_h,
                material_code=mat_code,
                finish_group=finish_grp,
                height_witness_ids=hw_ids,
                callout_ids=fc_ids,
            )
        )
        totals_by_mat[mat_code] = round(totals_by_mat.get(mat_code, 0.0) + area, 6)

    mat_summary = tuple(sorted(totals_by_mat.items()))
    cid = stable_contract_id(
        "ceiling_recovery_shadow",
        {
            "document_id": scope.document_id,
            "revision_id": scope.revision_id,
            "occurrence_ids": [o.occurrence_id for o in occurrences],
        },
    )
    return CeilingRecoveryShadow(
        status=EvidenceResolutionStatus.CANDIDATE,
        reason_codes=(),
        scope=scope,
        candidate_id=cid,
        occurrences=tuple(occurrences),
        area_m2_by_material=mat_summary,
    )


# ---------------------------------------------------------------------------
# Task 17: Authenticate roof geometry against independent drawing evidence
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class RoofPlanePlanEvidence:
    """Roof plane projection on roof plan with pitch callout."""

    plane_id: str
    plan_projection_area_m2: float
    pitch_deg: float
    ridge_length_m: float
    eave_length_m: float
    source_evidence_ids: tuple[str, ...]


@dataclass(frozen=True)
class RoofElevationPitchWitness:
    """Independent roof pitch and ridge/eave height witness from elevation/section."""

    witness_id: str
    plane_id: str
    pitch_deg: float
    ridge_height_mm: float
    eave_height_mm: float
    source_evidence_ids: tuple[str, ...]


@dataclass(frozen=True)
class AuthenticatedRoofPlaneShadow:
    """One corroborated roof plane with true sloped area."""

    plane_record_id: str
    plane_id: str
    plan_projection_area_m2: float
    corroborated_pitch_deg: float
    sloped_area_m2: float
    witness_ids: tuple[str, ...]


@dataclass(frozen=True)
class RoofGeometryAuthenticationShadow:
    """Shadow result for Task 17 roof geometry authentication."""

    status: EvidenceResolutionStatus
    reason_codes: tuple[str, ...]
    plan_scope: BuildingViewScope
    elevation_scope: BuildingViewScope
    candidate_id: str | None = None
    authenticated_planes: tuple[AuthenticatedRoofPlaneShadow, ...] = ()
    total_sloped_area_m2: float | None = None
    diagnostic_only: bool = True
    commercial_projection_allowed: bool = False
    schema_version: str = SCHEMA_VERSION


def authenticate_roof_geometry_shadow(
    *,
    plan_scope: BuildingViewScope,
    elevation_scope: BuildingViewScope,
    roof_planes: Sequence[RoofPlanePlanEvidence],
    elevation_witnesses: Sequence[RoofElevationPitchWitness],
    pitch_tolerance_deg: float = 0.5,
) -> RoofGeometryAuthenticationShadow:
    """Authenticate roof plane pitch and compute true sloped area from independent views (Task 17)."""
    if (
        plan_scope.document_id != elevation_scope.document_id
        or plan_scope.revision_id != elevation_scope.revision_id
        or plan_scope.source_sha256 != elevation_scope.source_sha256
    ):
        return RoofGeometryAuthenticationShadow(
            status=EvidenceResolutionStatus.CONFLICT,
            reason_codes=("roof_cross_view_revision_mismatch",),
            plan_scope=plan_scope,
            elevation_scope=elevation_scope,
        )

    if not roof_planes:
        return RoofGeometryAuthenticationShadow(
            status=EvidenceResolutionStatus.ABSTAINED,
            reason_codes=("missing_roof_plane_evidence",),
            plan_scope=plan_scope,
            elevation_scope=elevation_scope,
        )

    witnesses_by_plane: dict[str, list[RoofElevationPitchWitness]] = {}
    for w in elevation_witnesses:
        p_deg = _nonneg_float(w.pitch_deg)
        rh = _pos_float(w.ridge_height_mm)
        eh = _pos_float(w.eave_height_mm)
        if not w.witness_id.strip() or not w.plane_id.strip() or p_deg is None or p_deg >= 75.0 or rh is None or eh is None or not _has_provenance(w.source_evidence_ids):
            return RoofGeometryAuthenticationShadow(
                status=EvidenceResolutionStatus.ABSTAINED,
                reason_codes=("invalid_roof_elevation_witness",),
                plan_scope=plan_scope,
                elevation_scope=elevation_scope,
            )
        if p_deg > _EPS and rh <= eh + _EPS:
            return RoofGeometryAuthenticationShadow(
                status=EvidenceResolutionStatus.CONFLICT,
                reason_codes=("pitched_roof_ridge_not_above_eave",),
                plan_scope=plan_scope,
                elevation_scope=elevation_scope,
            )
        witnesses_by_plane.setdefault(w.plane_id.strip(), []).append(w)

    auth_planes: list[AuthenticatedRoofPlaneShadow] = []
    seen_planes: set[str] = set()
    for plane in sorted(roof_planes, key=lambda p: p.plane_id):
        pid = plane.plane_id.strip()
        proj_area = _pos_float(plane.plan_projection_area_m2)
        p_deg = _nonneg_float(plane.pitch_deg)
        if not pid or pid in seen_planes or proj_area is None or p_deg is None or p_deg >= 75.0 or not _has_provenance(plane.source_evidence_ids):
            return RoofGeometryAuthenticationShadow(
                status=EvidenceResolutionStatus.CONFLICT if pid in seen_planes else EvidenceResolutionStatus.ABSTAINED,
                reason_codes=("duplicate_or_invalid_roof_plane",),
                plan_scope=plan_scope,
                elevation_scope=elevation_scope,
            )
        seen_planes.add(pid)

        w_list = witnesses_by_plane.get(pid, [])
        if not w_list:
            return RoofGeometryAuthenticationShadow(
                status=EvidenceResolutionStatus.ABSTAINED,
                reason_codes=("uncorroborated_roof_plane_missing_elevation_witness",),
                plan_scope=plan_scope,
                elevation_scope=elevation_scope,
            )
        all_pitches = [p_deg] + [float(w.pitch_deg) for w in w_list]
        if max(all_pitches) - min(all_pitches) > pitch_tolerance_deg + _EPS:
            return RoofGeometryAuthenticationShadow(
                status=EvidenceResolutionStatus.CONFLICT,
                reason_codes=("conflicting_roof_pitch_between_plan_and_elevation",),
                plan_scope=plan_scope,
                elevation_scope=elevation_scope,
            )
        corroborated_pitch = round(sum(all_pitches) / len(all_pitches), 4)
        sloped_area = round(proj_area / math.cos(math.radians(corroborated_pitch)), 6)
        w_ids = tuple(sorted(w.witness_id for w in w_list))
        rec_id = stable_contract_id(
            "roof_plane_shadow",
            {
                "document_id": plan_scope.document_id,
                "plane_id": pid,
                "pitch_deg": f"{corroborated_pitch:.2f}",
                "sloped_area_m2": f"{sloped_area:.4f}",
            },
        )
        auth_planes.append(
            AuthenticatedRoofPlaneShadow(
                plane_record_id=rec_id,
                plane_id=pid,
                plan_projection_area_m2=round(proj_area, 6),
                corroborated_pitch_deg=corroborated_pitch,
                sloped_area_m2=sloped_area,
                witness_ids=w_ids,
            )
        )

    total_sloped = round(sum(p.sloped_area_m2 for p in auth_planes), 6)
    cid = stable_contract_id(
        "roof_auth_shadow",
        {
            "document_id": plan_scope.document_id,
            "revision_id": plan_scope.revision_id,
            "plane_record_ids": [p.plane_record_id for p in auth_planes],
        },
    )
    return RoofGeometryAuthenticationShadow(
        status=EvidenceResolutionStatus.CANDIDATE,
        reason_codes=(),
        plan_scope=plan_scope,
        elevation_scope=elevation_scope,
        candidate_id=cid,
        authenticated_planes=tuple(auth_planes),
        total_sloped_area_m2=total_sloped,
    )


# ---------------------------------------------------------------------------
# Task 18: Recover glazing dimensions and wall deductions
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class GrossWallElevationEvidence:
    """Gross elevation wall area before opening deductions."""

    wall_id: str
    gross_length_m: float
    gross_height_m: float
    is_external: bool
    source_evidence_ids: tuple[str, ...]


@dataclass(frozen=True)
class GlazingOpeningEvidence:
    """Source-backed glazing opening dimensions bound to a host wall."""

    opening_id: str
    host_wall_id: str
    width_mm: float
    height_mm: float
    frame_width_mm: float
    glazing_type: str
    source_evidence_ids: tuple[str, ...]


@dataclass(frozen=True)
class GlazingOpeningQuantityShadow:
    """Per-opening clear glazing, frame, and gross wall deduction quantities."""

    opening_id: str
    host_wall_id: str
    glazing_type: str
    gross_opening_area_m2: float
    clear_glazing_area_m2: float
    frame_area_m2: float


@dataclass(frozen=True)
class WallNetDeductionShadow:
    """Per-wall gross area, total opening deduction, and net wall area."""

    wall_id: str
    gross_wall_area_m2: float
    opening_deduction_area_m2: float
    net_wall_area_m2: float
    deducted_opening_ids: tuple[str, ...]


@dataclass(frozen=True)
class GlazingAndWallDeductionShadow:
    """Shadow result for Task 18 glazing dimensions and wall deductions."""

    status: EvidenceResolutionStatus
    reason_codes: tuple[str, ...]
    scope: BuildingViewScope
    candidate_id: str | None = None
    glazing_quantities: tuple[GlazingOpeningQuantityShadow, ...] = ()
    wall_deductions: tuple[WallNetDeductionShadow, ...] = ()
    total_clear_glazing_m2: float | None = None
    total_opening_deduction_m2: float | None = None
    diagnostic_only: bool = True
    commercial_projection_allowed: bool = False
    schema_version: str = SCHEMA_VERSION


def recover_glazing_and_wall_deductions_shadow(
    *,
    scope: BuildingViewScope,
    walls: Sequence[GrossWallElevationEvidence],
    glazing_openings: Sequence[GlazingOpeningEvidence],
) -> GlazingAndWallDeductionShadow:
    """Compute glazing areas and exact host-wall opening deductions with conservation checks (Task 18)."""
    if not walls:
        return GlazingAndWallDeductionShadow(
            status=EvidenceResolutionStatus.ABSTAINED,
            reason_codes=("missing_gross_wall_evidence",),
            scope=scope,
        )

    wall_map: dict[str, tuple[GrossWallElevationEvidence, float]] = {}
    for w in sorted(walls, key=lambda item: item.wall_id):
        wid = w.wall_id.strip()
        wlen = _pos_float(w.gross_length_m)
        wht = _pos_float(w.gross_height_m)
        if not wid or wid in wall_map or wlen is None or wht is None or not _has_provenance(w.source_evidence_ids):
            return GlazingAndWallDeductionShadow(
                status=EvidenceResolutionStatus.CONFLICT if wid in wall_map else EvidenceResolutionStatus.ABSTAINED,
                reason_codes=("duplicate_or_invalid_gross_wall",),
                scope=scope,
            )
        wall_map[wid] = (w, round(wlen * wht, 6))

    glazing_recs: list[GlazingOpeningQuantityShadow] = []
    deductions_by_wall: dict[str, list[tuple[str, float]]] = {wid: [] for wid in wall_map}
    seen_op_ids: set[str] = set()

    for op in sorted(glazing_openings, key=lambda item: item.opening_id):
        oid = op.opening_id.strip()
        hwid = op.host_wall_id.strip()
        w_mm = _pos_float(op.width_mm)
        h_mm = _pos_float(op.height_mm)
        f_mm = _nonneg_float(op.frame_width_mm)
        if not oid or oid in seen_op_ids or w_mm is None or h_mm is None or f_mm is None or not op.glazing_type.strip() or not _has_provenance(op.source_evidence_ids):
            return GlazingAndWallDeductionShadow(
                status=EvidenceResolutionStatus.CONFLICT if oid in seen_op_ids else EvidenceResolutionStatus.ABSTAINED,
                reason_codes=("duplicate_or_invalid_glazing_opening",),
                scope=scope,
            )
        seen_op_ids.add(oid)
        if hwid not in wall_map:
            return GlazingAndWallDeductionShadow(
                status=EvidenceResolutionStatus.ABSTAINED,
                reason_codes=("glazing_opening_unknown_host_wall",),
                scope=scope,
            )
        if w_mm <= 2.0 * f_mm + _EPS or h_mm <= 2.0 * f_mm + _EPS:
            return GlazingAndWallDeductionShadow(
                status=EvidenceResolutionStatus.CONFLICT,
                reason_codes=("glazing_frame_exceeds_opening_dimensions",),
                scope=scope,
            )
        host_w, _gross_area = wall_map[hwid]
        if (w_mm / 1000.0) > host_w.gross_length_m + _EPS or (h_mm / 1000.0) > host_w.gross_height_m + _EPS:
            return GlazingAndWallDeductionShadow(
                status=EvidenceResolutionStatus.CONFLICT,
                reason_codes=("glazing_opening_exceeds_host_wall_bounds",),
                scope=scope,
            )

        gross_op = round((w_mm / 1000.0) * (h_mm / 1000.0), 6)
        clear_op = round(((w_mm - 2.0 * f_mm) / 1000.0) * ((h_mm - 2.0 * f_mm) / 1000.0), 6)
        frame_op = round(gross_op - clear_op, 6)
        glazing_recs.append(
            GlazingOpeningQuantityShadow(
                opening_id=oid,
                host_wall_id=hwid,
                glazing_type=op.glazing_type.strip().upper(),
                gross_opening_area_m2=gross_op,
                clear_glazing_area_m2=clear_op,
                frame_area_m2=frame_op,
            )
        )
        deductions_by_wall[hwid].append((oid, gross_op))

    wall_deds: list[WallNetDeductionShadow] = []
    for wid in sorted(wall_map.keys()):
        _w, gross_area = wall_map[wid]
        ops = deductions_by_wall[wid]
        ded_sum = round(sum(a for _oid, a in ops), 6)
        if ded_sum > gross_area + _EPS:
            return GlazingAndWallDeductionShadow(
                status=EvidenceResolutionStatus.CONFLICT,
                reason_codes=("wall_opening_deductions_exceed_gross_area",),
                scope=scope,
            )
        net_area = round(max(0.0, gross_area - ded_sum), 6)
        wall_deds.append(
            WallNetDeductionShadow(
                wall_id=wid,
                gross_wall_area_m2=gross_area,
                opening_deduction_area_m2=ded_sum,
                net_wall_area_m2=net_area,
                deducted_opening_ids=tuple(oid for oid, _a in ops),
            )
        )

    tot_clear = round(sum(g.clear_glazing_area_m2 for g in glazing_recs), 6)
    tot_ded = round(sum(w.opening_deduction_area_m2 for w in wall_deds), 6)
    cid = stable_contract_id(
        "glazing_wall_deduction_shadow",
        {
            "document_id": scope.document_id,
            "revision_id": scope.revision_id,
            "wall_ids": [w.wall_id for w in wall_deds],
            "opening_ids": [g.opening_id for g in glazing_recs],
        },
    )
    return GlazingAndWallDeductionShadow(
        status=EvidenceResolutionStatus.CANDIDATE,
        reason_codes=(),
        scope=scope,
        candidate_id=cid,
        glazing_quantities=tuple(glazing_recs),
        wall_deductions=tuple(wall_deds),
        total_clear_glazing_m2=tot_clear,
        total_opening_deduction_m2=tot_ded,
    )
