"""Review-only fabrication derivation from source-owned host dimensions.

No default bearings, plate deductions, splice allowances or schedule spans.
The trusted geometry producer supplies signed axial allowances and evidence
already registered against the resolved physical member and definition.
"""
from dataclasses import dataclass
from math import isqrt
from pb_structural_member_procurement_bridge import FabricationLength
from pb_migration_contracts import EvidenceResolutionStatus

@dataclass(frozen=True)
class MemberGeometryLength:
    physical_member_id: str
    source_sha256: str
    snapshot_id: str
    definition_id: str
    host_kind: str
    host_length_mm: int
    start_adjustment_mm: int
    end_adjustment_mm: int
    host_evidence_id: str
    start_connection_evidence_id: str
    end_connection_evidence_id: str
    specification_evidence_id: str

@dataclass(frozen=True)
class RoofMemberGeometryLength:
    physical_member_id: str
    source_sha256: str
    snapshot_id: str
    definition_id: str
    host_kind: str
    start_xyz_mm: tuple[int, int, int]
    end_xyz_mm: tuple[int, int, int]
    start_adjustment_mm: int
    end_adjustment_mm: int
    host_evidence_id: str
    start_connection_evidence_id: str
    end_connection_evidence_id: str
    specification_evidence_id: str

_ROOF_ALLOWED = {
    "rafter": {"individual_roof_member_axis"},
    "hip_rafter": {"individual_roof_member_axis"},
    "valley_rafter": {"individual_roof_member_axis"},
    "jack_rafter": {"individual_roof_member_axis"},
    "truss_top_chord": {"individual_truss_component_axis"},
    "truss_bottom_chord": {"individual_truss_component_axis"},
    "truss_web": {"individual_truss_component_axis"},
}

def _roof_axis_length(row):
    for point in (row.start_xyz_mm, row.end_xyz_mm):
        if type(point) is not tuple or len(point) != 3 or any(type(v) is not int for v in point):
            raise ValueError("integer calibrated xyz endpoints required")
    squared = sum((a-b)**2 for a,b in zip(row.start_xyz_mm, row.end_xyz_mm))
    if not squared:
        raise ValueError("coincident member endpoints")
    # Round Euclidean axis length to nearest mm, using integer arithmetic.
    root = isqrt(squared)
    return root + int(4*squared >= (2*root+1)**2)


# These represent individual straight members, not aggregate wall lengths,
# stock piece sizes, truss spacing or nominal maximum schedule spans.
_ALLOWED = {
    "lintel": {"opening_clear_width"},
    "stud": {"framing_clear_height"},
    "plate": {"individual_wall_segment"},
    "beam": {"support_clear_span"},
    "post": {"framing_clear_height"},
}

def derive_geometry_lengths(resolution, geometry):
    if resolution.status is not EvidenceResolutionStatus.CORROBORATED or resolution.unresolved_observation_ids:
        raise ValueError("unresolved physical member census")
    members = {m.physical_member_id: m for m in resolution.members}
    definitions = {d.definition_id: d for d in resolution.definitions}
    if len(members) != len(resolution.members) or len(definitions) != len(resolution.definitions):
        raise ValueError("duplicate structural identity")
    output = {}
    for row in geometry:
        if type(row) not in (MemberGeometryLength, RoofMemberGeometryLength):
            raise TypeError("typed geometry length required")
        member = members.get(row.physical_member_id)
        if member is None or row.physical_member_id in output:
            raise ValueError("unknown or duplicate member geometry")
        if (row.source_sha256, row.snapshot_id) != (resolution.selector.source_sha256, resolution.selector.snapshot_id):
            raise ValueError("geometry source scope conflict")
        if tuple(member.definition_ids) != (row.definition_id,):
            raise ValueError("geometry definition conflict")
        definition = definitions.get(row.definition_id)
        if definition is None or definition.member_kind != member.member_kind:
            raise ValueError("geometry member kind conflict")
        allowed = _ROOF_ALLOWED if type(row) is RoofMemberGeometryLength else _ALLOWED
        if row.host_kind not in allowed.get(member.member_kind, set()):
            raise ValueError("unsupported fabrication geometry")
        evidence = (row.host_evidence_id, row.start_connection_evidence_id, row.end_connection_evidence_id)
        if any(not e or e not in member.source_evidence_ids for e in evidence):
            raise ValueError("member dimension or end connection evidence missing")
        if not row.specification_evidence_id or row.specification_evidence_id not in definition.source_evidence_ids:
            raise ValueError("member specification evidence missing")
        host_length = _roof_axis_length(row) if type(row) is RoofMemberGeometryLength else row.host_length_mm
        values = (host_length, row.start_adjustment_mm, row.end_adjustment_mm)
        if any(type(v) is not int for v in values) or host_length <= 0:
            raise ValueError("integer millimetre dimensions required")
        length = sum(values)
        if length <= 0:
            raise ValueError("nonpositive fabrication length")
        output[row.physical_member_id] = FabricationLength(row.physical_member_id,
            row.source_sha256, row.snapshot_id, definition.section_spec, length, row.host_evidence_id)
    return tuple(output[k] for k in sorted(output))
