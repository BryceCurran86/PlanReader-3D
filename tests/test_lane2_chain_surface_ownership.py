"""Coding-only regressions for exact floor/ceiling room ownership."""
from copy import deepcopy
from itertools import permutations

import pytest

from pb_chain_room_ceiling_publication import (
    admit_disjoint_chain_ceiling_rows,
    admit_disjoint_chain_floor_rows,
)
from pb_migration_contracts import stable_contract_id


SOURCE = "a" * 64
PARTS = ((0, 0, 30, 20), (0, 20, 10, 30))
NOTCH = (10, 20, 30, 30)


def _row(qid, family, bounds, parts=None):
    metadata = {}
    evidence = ()
    if parts:
        if family == "ceiling_lining":
            name = "source_ceiling_profile_evidence"
            contract = "chain_ceiling_profile_witness"
            proof = {"source_sha256": SOURCE, "source_page": "1",
                     "tag": "[RAKED CEILING]", "room_parts": parts}
            metadata["ceiling_profile"] = "raked"
        else:
            name = "source_floor_shape"
            contract = "chain_floor_shape"
            proof = {"source_sha256": SOURCE, "source_page": "1",
                     "source_bbox": bounds, "parts": parts}
        receipt = stable_contract_id(contract, proof, digest_chars=32)
        metadata.update({name: proof, name + "_id": receipt})
        evidence = (receipt,)
    return {"quantity_id": qid, "quantity_family": family,
            "source_sha256": SOURCE, "source_page": "1",
            "source_bbox": bounds, "canonical_entity_ids": ("room-" + qid,),
            "evidence_ids": evidence,
            "commercial_projection_provenance": {"quantity": {"metadata": metadata}}}


@pytest.mark.parametrize("family,admit", [
    ("floor_finish_area", admit_disjoint_chain_floor_rows),
    ("ceiling_lining", admit_disjoint_chain_ceiling_rows),
])
def test_l_surface_and_adjacent_notch_are_both_admitted(family, admit):
    l_shape = _row("l", family, (0, 0, 30, 30), PARTS)
    notch = _row("notch", family, NOTCH)
    for order in permutations((l_shape, notch)):
        assert set(r["quantity_id"] for r in admit(order, ())) == {"l", "notch"}
    assert admit((notch,), (l_shape,)) == (notch,)
    assert admit((l_shape,), (notch,)) == (l_shape,)


@pytest.mark.parametrize("family,admit", [
    ("floor_finish_area", admit_disjoint_chain_floor_rows),
    ("ceiling_lining", admit_disjoint_chain_ceiling_rows),
])
def test_conflicting_new_rows_are_not_elected_by_order(family, admit):
    a = _row("a", family, (0, 0, 20, 20))
    b = _row("b", family, (10, 10, 30, 30))
    disjoint = _row("c", family, (40, 0, 50, 20))
    for order in permutations((a, b, disjoint)):
        assert admit(order, ()) == (disjoint,)
    assert admit((b, disjoint), (a,)) == (disjoint,)
    assert admit((a, a), ()) == ()


def test_ceiling_profile_receipt_cannot_shrink_another_source_scope():
    l_shape = _row("l", "ceiling_lining", (0, 0, 30, 30), PARTS)
    notch = _row("notch", "ceiling_lining", NOTCH)
    for mutation in ("source", "receipt", "parts", "profile"):
        bad = deepcopy(l_shape)
        m = bad["commercial_projection_provenance"]["quantity"]["metadata"]
        p = m["source_ceiling_profile_evidence"]
        if mutation == "source":
            p["source_sha256"] = "b" * 64
        elif mutation == "receipt":
            bad["evidence_ids"] = ()
        elif mutation == "parts":
            p["room_parts"] = ((0, 0, 30, 20), (20, 20, 40, 30))
        else:
            m["ceiling_profile"] = "flat"
        if mutation in ("source", "parts"):
            receipt = stable_contract_id("chain_ceiling_profile_witness", p, digest_chars=32)
            m["source_ceiling_profile_evidence_id"] = receipt
            bad["evidence_ids"] = (receipt,)
        assert admit_disjoint_chain_ceiling_rows((bad,), (notch,)) == ()
        assert admit_disjoint_chain_ceiling_rows((notch,), (bad,)) == ()


def test_unresolved_feature_owner_blocks_only_competing_or_unknown_ceiling_scope():
    from pb_chain_room_ceiling_publication import reject_unresolved_chain_ceiling_scope
    review={"source_ceiling_review":{"source_sha256":SOURCE,"source_page":"1","room_bbox_pdf_pts":(0,0,20,20)}}
    overlap=_row("overlap","ceiling_lining",(0,0,10,10))
    disjoint=_row("disjoint","ceiling_lining",(25,0,30,10))
    foreign={**disjoint,"source_page":"2"}
    unknown={**overlap,"source_bbox":None}
    assert reject_unresolved_chain_ceiling_scope((overlap,disjoint,foreign,unknown),(review,))==(disjoint,)
