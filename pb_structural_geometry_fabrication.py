"""Review-only fabrication derivation from source-owned host dimensions.

No default bearings, plate deductions, splice allowances or schedule spans.
The trusted geometry producer supplies signed axial allowances and evidence
already registered against the resolved physical member and definition.
"""
from dataclasses import dataclass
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
        if type(row) is not MemberGeometryLength:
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
        if row.host_kind not in _ALLOWED.get(member.member_kind, set()):
            raise ValueError("unsupported fabrication geometry")
        evidence = (row.host_evidence_id, row.start_connection_evidence_id, row.end_connection_evidence_id)
        if any(not e or e not in member.source_evidence_ids for e in evidence):
            raise ValueError("member dimension or end connection evidence missing")
        if not row.specification_evidence_id or row.specification_evidence_id not in definition.source_evidence_ids:
            raise ValueError("member specification evidence missing")
        values = (row.host_length_mm, row.start_adjustment_mm, row.end_adjustment_mm)
        if any(type(v) is not int for v in values) or row.host_length_mm <= 0:
            raise ValueError("integer millimetre dimensions required")
        length = sum(values)
        if length <= 0:
            raise ValueError("nonpositive fabrication length")
        output[row.physical_member_id] = FabricationLength(row.physical_member_id,
            row.source_sha256, row.snapshot_id, definition.section_spec, length, row.host_evidence_id)
    return tuple(output[k] for k in sorted(output))
