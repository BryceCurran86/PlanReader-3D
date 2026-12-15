"""Server-side structural member review bridge.

Physical identity is resolved by the existing producer. Fabrication length
must be supplied by a separate trusted source schedule reader; this bridge
checks scope and correspondence, not engineering adequacy.
"""
from dataclasses import dataclass
from pb_structural_member_authority import StructuralMemberResolution
from pb_migration_contracts import EvidenceResolutionStatus
from pb_live_canonical_structural_member_projection import project_structural_member_resolution
from pb_vr_live_ratebook_store import load_authorized_cost_book
from pb_material_stock_cut_review import MemberCut


@dataclass(frozen=True)
class FabricationLength:
    physical_member_id: str
    source_sha256: str
    snapshot_id: str
    section_spec: str
    length_mm: int
    evidence_id: str


def reconcile_member_lengths(resolution, lengths):
    """Return review cuts and explicit missing identities; never infer length."""
    if type(resolution) is not StructuralMemberResolution:
        raise TypeError("structural resolution required")
    if resolution.status is not EvidenceResolutionStatus.CORROBORATED or resolution.unresolved_observation_ids:
        raise ValueError("structural member census unresolved")
    selector = resolution.selector
    import re
    if not re.fullmatch(r"[0-9a-fA-F]{64}", selector.source_sha256) or not all(
        isinstance(v, str) and v.strip() for v in (
            selector.document_id, selector.revision_id, selector.snapshot_id,
            selector.decision_scope_id, selector.member_kind
        )
    ):
        raise ValueError("structural source lineage invalid")
    member_ids = tuple(m.physical_member_id for m in resolution.members)
    if (not member_ids or any(not isinstance(i, str) or not i or i != i.strip() for i in member_ids)
            or len(set(member_ids)) != len(member_ids)
            or any(m.member_kind != selector.member_kind or not m.source_evidence_ids for m in resolution.members)):
        raise ValueError("structural member census conflict")
    projection = project_structural_member_resolution(resolution)
    by_id = {o.physical_member_id: o for o in projection.objects}
    if set(by_id) != set(member_ids):
        raise ValueError("structural member census conflict")
    cuts = {}
    for item in lengths:
        if type(item) is not FabricationLength:
            raise TypeError("typed fabrication record required")
        obj = by_id.get(item.physical_member_id)
        if obj is None or item.physical_member_id in cuts:
            raise ValueError("unknown or duplicate fabrication member")
        if (item.source_sha256 != resolution.selector.source_sha256
                or item.snapshot_id != resolution.selector.snapshot_id):
            raise ValueError("fabrication source scope conflict")
        if len(obj.section_specs) != 1 or item.section_spec != obj.section_specs[0]:
            raise ValueError("fabrication section conflict")
        cuts[item.physical_member_id] = MemberCut(
            item.physical_member_id, item.section_spec, item.length_mm, item.evidence_id)
    return tuple(cuts[k] for k in sorted(cuts)), tuple(sorted(set(by_id) - set(cuts)))


def load_structural_company_rate_review(connection, principal, workspace, canonical_member_ids):
    """Reuse authorized ratebook loader; expose only exact member bindings.

    Existing supported pricing targets do not include fabrication stock units.
    Do not reinterpret a wall/area rate as a member or stock price.
    """
    book = load_authorized_cost_book(connection, principal, workspace)
    ids = set(canonical_member_ids)
    return tuple(binding for binding in book.bindings if binding.canonical_object_id in ids)
