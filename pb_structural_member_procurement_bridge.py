"""Server-side structural member review bridge.

Physical identity is resolved by the existing producer. Fabrication length
must be supplied by a separate trusted source schedule reader; this bridge
checks scope and correspondence, not engineering adequacy.
"""
from dataclasses import dataclass
from pb_structural_member_quantity import build_structural_member_count_quantity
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
    count = build_structural_member_count_quantity(resolution)
    projection = project_structural_member_resolution(resolution)
    if count.abstained or not projection.objects:
        raise ValueError("structural member census unresolved")
    by_id = {o.physical_member_id: o for o in projection.objects}
    if set(by_id) != set(count.input_entity_ids):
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
