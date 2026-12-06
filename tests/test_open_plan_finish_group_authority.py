from dataclasses import replace
import pytest
from test_commercial_section_quantity import parent, binding, rect
from pb_open_plan_finish_group_authority import resolve_open_plan_finish_groups

def group(*bindings,p=None,registry=None,holes=()):
    if registry is None:
        registry={b.metric.section_id:b for b in bindings}
    return resolve_open_plan_finish_groups(parent=p or parent(),
        parent_ring=rect(0,0,10,10),bindings=bindings,
        resolve_binding=registry.get,interior_holes=holes)

def test_same_finish_complete_group():
    a,b=binding(),binding("b",(4,0,10,10))
    groups,remainder=group(a,b)
    assert len(groups)==1
    g=groups[0]
    assert g.area_m2==20 and g.covers_parent and remainder==0
    assert g.section_ids==("a","b")
    assert {"metric","boundary-a","boundary-b","obs-a","obs-b","def"}<=set(g.evidence_ids)
    assert group(b,a)==(groups,remainder)

def test_mixed_materials_not_collapsed():
    a,b=binding(),replace(binding("b",(4,0,10,10)),definition_id="other",finish_code="FT2",semantic_finish="vinyl")
    groups,remainder=group(a,b)
    assert sorted(g.area_m2 for g in groups)==[8,12]
    assert all(not g.covers_parent for g in groups)
    assert remainder==0

def test_partial_coverage_never_full_parent():
    groups,remainder=group(binding())
    assert groups[0].area_m2==8 and not groups[0].covers_parent and remainder==12

def test_ceiling_group_independent():
    groups,remainder=group(binding(family="ceiling_lining"),p=parent("ceiling_area"))
    assert groups[0].family=="ceiling_lining" and remainder==12

@pytest.mark.parametrize("field,value",[
    ("snapshot_id","foreign"),("page_id","2"),("parent_quantity_id","other"),
    ("family","ceiling_lining"),("definition_id",""),("revision_id","foreign")])
def test_foreign_scope_rejected(field,value):
    with pytest.raises(ValueError):
        group(replace(binding(),**{field:value}))

def test_duplicate_occurrence_rejected():
    a=binding()
    with pytest.raises(ValueError):
        group(a,replace(binding("b",(4,0,10,10)),occurrence_id=a.occurrence_id))

def test_overlap_rejected():
    with pytest.raises(ValueError):
        group(binding(),binding("b",(3,0,10,10)))

def test_exclusion_not_measured():
    with pytest.raises(ValueError):
        group(binding(),holes=(rect(1,1,2,2),))

def test_forged_registry_rejected():
    a=binding()
    with pytest.raises(ValueError):
        group(a,registry={"a":replace(a)})

def test_missing_sections_no_quantity():
    assert group()==((),20)
