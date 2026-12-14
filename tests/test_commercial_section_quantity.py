from dataclasses import replace

import pytest

from pb_authenticated_section_metric import SectionMetric
from pb_commercial_section_quantity import (
    SectionFinishBinding, build_commercial_section_quantities,
)
from pb_geometry_takeoff_model import AuthorityStatus
from pb_migration_contracts import QuantityEvidence


def rect(a,b,c,d):
    return ((a,b),(c,b),(c,d),(a,d))


ROOT = dict(source_sha256="a"*64,revision_id="rev",snapshot_id="snap",
            page_id="1",viewport_id="v")


def parent(family="floor_area"):
    return QuantityEvidence(quantity_id="parent",family=family,
        semantic_key="parent",value=20,unit="m2",input_entity_ids=("surface",),
        evidence_ids=("metric",),authority="documented",
        status=AuthorityStatus.FIRM.value,confidence=1,metadata=ROOT)


def binding(key="a", bounds=(0,0,4,10), family="floor_finish_area"):
    return SectionFinishBinding(SectionMetric(key,("boundary-"+key,),rect(*bounds)),
        "parent", **ROOT, family=family, occurrence_id="occ-"+key,
        observation_id="obs-"+key,definition_id="def",finish_code="FT1",
        semantic_finish="tile")


def issue(*bindings, p=None, resolver=None):
    registry={b.metric.section_id:b for b in bindings}
    return build_commercial_section_quantities(
        parent=p or parent(),parent_ring=rect(0,0,10,10),bindings=bindings,
        resolve_binding=resolver or registry.get,parent_metric_receipt_id="metric")


def test_floor_sections_issue_distinct_quantities_and_keep_lineage():
    a,b=binding(),binding("b",(4,0,10,10))
    rows,remaining=issue(a,b)
    assert [q.value for q in rows]==[8,12]
    assert remaining==0
    assert len({q.quantity_id for q in rows})==2
    assert all(q.family=="floor_finish_area" for q in rows)
    assert rows[0].metadata["parent_quantity_id"]=="parent"
    assert {"metric","boundary-a","obs-a","def"}.issubset(rows[0].evidence_ids)
    assert issue(b,a)==(rows,remaining)


def test_ceiling_has_independent_family_and_parent():
    rows,remaining=issue(binding(family="ceiling_lining"),p=parent("ceiling_area"))
    assert rows[0].family=="ceiling_lining"
    assert rows[0].value==8 and remaining==12


@pytest.mark.parametrize("field,value",[
    ("revision_id","old"),("snapshot_id","other"),("page_id","2"),
    ("viewport_id","other"),("source_sha256","b"*64),
    ("parent_quantity_id","another"),("family","ceiling_lining"),
    ("occurrence_id",""),("definition_id",""),("observation_id",""),
])
def test_foreign_or_incomplete_binding_rejected(field,value):
    with pytest.raises(ValueError):
        issue(replace(binding(),**{field:value}))


def test_equal_but_unregistered_binding_rejected():
    a=binding()
    with pytest.raises(ValueError):
        issue(a,resolver=lambda _:replace(a))


@pytest.mark.parametrize("field",["occurrence_id","observation_id"])
def test_mark_reuse_rejected(field):
    a=binding()
    b=replace(binding("b",(4,0,10,10)),**{field:getattr(a,field)})
    with pytest.raises(ValueError):
        issue(a,b)


def test_overlap_rejected():
    with pytest.raises(ValueError):
        issue(binding(),binding("b",(3,0,10,10)))


def test_parent_blocker_rejected():
    with pytest.raises(ValueError):
        issue(binding(),p=replace(parent(),blocking_reasons=("unresolved",)))


def test_unallocated_area_not_issued():
    assert issue()==((),20)


@pytest.mark.parametrize("family,parent_family", [("floor_finish_area","floor_area"),("ceiling_lining","ceiling_area")])
def test_repeated_material_marks_reserve_all_evidence_without_extra_area(family,parent_family):
    a=replace(binding(family=family),additional_mark_pairs=(("second-mark","second-observation"),))
    rows,remaining=issue(a,p=parent(parent_family))
    assert len(rows)==1 and rows[0].value==8 and remaining==12
    assert rows[0].metadata["additional_finish_mark_pairs"]==a.additional_mark_pairs
    assert "second-observation" in rows[0].evidence_ids
    assert rows[0].quantity_id==issue(binding(family=family),p=parent(parent_family))[0][0].quantity_id
    b=replace(binding("b",(4,0,10,10),family),occurrence_id="second-mark")
    with pytest.raises(ValueError,match="reused original"):
        issue(a,b,p=parent(parent_family))
    b=replace(b,occurrence_id="different",observation_id="second-observation")
    with pytest.raises(ValueError,match="reused original"):
        issue(a,b,p=parent(parent_family))


def test_additional_mark_pair_duplicate_rejected():
    with pytest.raises(ValueError,match="reused"):
        issue(replace(binding(),additional_mark_pairs=(("occ-a","different"),)))


def test_authenticated_label_reaches_quantity_metadata_without_changing_quantity():
    from pb_live_section_floor_connection import corroborate_cursor_section_issuance
    original, _ = issue(binding())
    rows, _ = issue(replace(binding(), authenticated_section_label="WORK ZONE",
                            additional_mark_pairs=(("extra", "extra-observation"),)))
    assert rows[0].metadata["authenticated_section_label"] == "WORK ZONE"
    assert rows[0].quantity_id == original[0].quantity_id
    assert rows[0].value == original[0].value == 8
    assert rows[0].metadata["additional_finish_mark_pairs"] == (("extra", "extra-observation"),)
    assert corroborate_cursor_section_issuance(rows, [("work zone", 8)]) == ("cursor_section_issuance_corroborated",)
    assert corroborate_cursor_section_issuance(rows, [("ZONE WORK", 8)]) == ("cursor_section_issuance_identity_unproven",)
    assert corroborate_cursor_section_issuance(rows, [("OTHER ZONE", 8)]) == ("cursor_section_issuance_identity_unproven",)
    assert corroborate_cursor_section_issuance(rows, [("WORK ZONE", 9)]) == ("cursor_section_issuance_metric_conflict",)
    assert corroborate_cursor_section_issuance(rows + rows, [("WORK ZONE", 8)]) == ("cursor_section_issuance_identity_unproven",)
    assert corroborate_cursor_section_issuance(original, [("WORK ZONE", 8)]) == ("cursor_section_issuance_identity_unproven",)
