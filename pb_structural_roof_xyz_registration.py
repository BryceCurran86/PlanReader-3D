"""Convert registered native roof axes to metric fabrication geometry.

Controls are supplied by a trusted, source-owned registration producer.
This module verifies correspondence, not the truth of an arbitrary control
point. No scale or elevation is inferred from a nominal roof or page size.
"""
from dataclasses import dataclass
import math
from pb_migration_contracts import EvidenceResolutionStatus, stable_contract_id
from pb_structural_geometry_fabrication import RoofMemberGeometryLength, derive_geometry_lengths
from pb_structural_member_authority import StructuralMemberResolution

@dataclass(frozen=True)
class RoofAxisRegistration:
    physical_member_id: str
    candidate_id: str
    source_sha256: str
    snapshot_id: str
    page: int
    definition_id: str
    # Exactly three noncollinear source points and their registered XYZ values.
    source_controls: tuple
    metric_controls_mm: tuple
    view_kind: str
    calibration_evidence_ids: tuple[str, ...]
    start_adjustment_mm: int
    end_adjustment_mm: int
    start_connection_evidence_id: str
    end_connection_evidence_id: str
    specification_evidence_id: str

def _point(value, n):
    if not isinstance(value, (tuple,list)) or len(value) != n or any(
        type(v) not in (int,float) or not math.isfinite(v) for v in value):
        raise ValueError("invalid calibration point")
    return tuple(float(v) for v in value)

def _calibration(reg):
    if len(reg.source_controls) != 3 or len(reg.metric_controls_mm) != 3:
        raise ValueError("three controls required")
    a,b,c = (_point(p,2) for p in reg.source_controls)
    A,B,C = (_point(p,3) for p in reg.metric_controls_mm)
    u,v = tuple(y-x for x,y in zip(a,b)), tuple(y-x for x,y in zip(a,c))
    det = u[0]*v[1]-u[1]*v[0]
    if abs(det) <= 1e-8 * max(1,math.hypot(*u)*math.hypot(*v)):
        raise ValueError("degenerate source controls")
    U,V = tuple(y-x for x,y in zip(A,B)), tuple(y-x for x,y in zip(A,C))
    dx = tuple((U[i]*v[1]-V[i]*u[1])/det for i in range(3))
    dy = tuple((V[i]*u[0]-U[i]*v[0])/det for i in range(3))
    # A roof PLAN is an orthographic XY view; a SECTION is a vertical
    # orthographic plane. Both must have uniform scale and orthogonal axes.
    if reg.view_kind == "roof_plan":
        x,y = dx[:2],dy[:2]
    elif reg.view_kind == "vertical_section":
        x,y = dx,dy
        cross_z = dx[0]*dy[1]-dx[1]*dy[0]
        if abs(cross_z) > 1e-6*math.hypot(*dx)*math.hypot(*dy):
            raise ValueError("section controls not vertical")
    else:
        raise ValueError("unsupported registration view")
    sx,sy = math.hypot(*x),math.hypot(*y)
    if min(sx,sy) <= 0 or abs(sx-sy) > .001*max(sx,sy) or abs(sum(i*j for i,j in zip(x,y))) > .001*sx*sy:
        raise ValueError("nonmetric or distorted registration")
    def convert(point):
        p = _point(point,2)
        q = (p[0]-a[0],p[1]-a[1])
        s=(q[0]*v[1]-q[1]*v[0])/det
        t=(u[0]*q[1]-u[1]*q[0])/det
        # Do not extrapolate outside the authenticated control triangle.
        if min(s,t,1-s-t) < -1e-7:
            raise ValueError("endpoint outside registered controls")
        return tuple(round(A[i]+s*U[i]+t*V[i]) for i in range(3))
    return convert

def convert_registered_roof_axes(resolution, candidates, registrations):
    if type(resolution) is not StructuralMemberResolution or resolution.status is not EvidenceResolutionStatus.CORROBORATED or resolution.unresolved_observation_ids:
        raise ValueError("corroborated structural census required")
    by_member = {m.physical_member_id:m for m in resolution.members}
    by_candidate = {}
    for candidate in candidates:
        payload = {k:candidate[k] for k in ("source_sha256","page","path_index","member_kind","endpoints_source_pts","source_layer")}
        cid = candidate["candidate_id"]
        if cid != stable_contract_id("roof_axis_candidate_v1", payload) or cid in by_candidate:
            raise ValueError("candidate identity conflict")
        by_candidate[cid] = candidate
    rows, used = [], set()
    for reg in registrations:
        if type(reg) is not RoofAxisRegistration:
            raise TypeError("typed roof registration required")
        m = by_member.get(reg.physical_member_id)
        c = by_candidate.get(reg.candidate_id)
        if m is None or c is None or reg.candidate_id in used:
            raise ValueError("unknown or reused roof axis")
        if (reg.source_sha256,reg.snapshot_id) != (resolution.selector.source_sha256,resolution.selector.snapshot_id) or c["source_sha256"] != reg.source_sha256:
            raise ValueError("roof registration source conflict")
        if type(reg.page) is not int or reg.page != c["page"] or str(reg.page) not in m.page_ids or c["member_kind"] != m.member_kind:
            raise ValueError("roof registration page or kind conflict")
        evidence = (reg.candidate_id,*reg.calibration_evidence_ids)
        if len(set(reg.calibration_evidence_ids)) < 3 or any(not e or e not in m.source_evidence_ids for e in evidence):
            raise ValueError("axis and three control evidence receipts required")
        if reg.view_kind == "roof_plan" and m.member_kind.startswith("truss_"):
            raise ValueError("truss component requires individual section registration")
        endpoints = c["endpoints_source_pts"]
        if len(endpoints) != 2:
            raise ValueError("individual axis endpoints required")
        convert = _calibration(reg)
        rows.append(RoofMemberGeometryLength(reg.physical_member_id,reg.source_sha256,
            reg.snapshot_id,reg.definition_id,
            "individual_truss_component_axis" if m.member_kind.startswith("truss_") else "individual_roof_member_axis",
            convert(endpoints[0]),convert(endpoints[1]),reg.start_adjustment_mm,
            reg.end_adjustment_mm,reg.candidate_id,reg.start_connection_evidence_id,
            reg.end_connection_evidence_id,reg.specification_evidence_id))
        used.add(reg.candidate_id)
    # Existing resolver independently checks definitions, ownership and connections.
    derive_geometry_lengths(resolution,rows)
    return tuple(rows)
