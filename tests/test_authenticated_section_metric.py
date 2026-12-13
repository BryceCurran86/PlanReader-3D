import pytest

from pb_authenticated_section_metric import (
    SectionMetric, allocate_authenticated_section_metrics,
)


def rectangle(x0, y0, x1, y1):
    return ((x0,y0),(x1,y0),(x1,y1),(x0,y1))


PARENT = rectangle(0,0,10,10)


def section(key, bounds, receipt=None):
    return SectionMetric(key,(receipt or key,),rectangle(*bounds))


def allocate(*sections, holes=(), area=20):
    return allocate_authenticated_section_metrics(
        parent_ring=PARENT,parent_area_m2=area,sections=sections,
        interior_holes=holes)


def test_independent_sections_share_edge_without_double_count():
    assert allocate(section("a",(0,0,4,10)),
                    section("b",(4,0,10,10))) == ((("a",8),("b",12)),0)


def test_partial_section_does_not_assign_remaining_finish():
    assert allocate(section("a",(0,0,4,10))) == ((("a",8),),12)


def test_order_independent():
    a=section("a",(0,0,4,10))
    b=section("b",(4,0,10,10))
    assert allocate(a,b)==allocate(b,a)


@pytest.mark.parametrize("sections", [
    (section("a",(0,0,6,10)),section("b",(5,0,10,10))),
    (section("a",(0,0,4,10)),section("a",(4,0,10,10))),
    (section("a",(0,0,4,10),"same"),section("b",(4,0,10,10),"same")),
    (section("a",(-1,0,4,10)),),
    (section("a",(0,0,0,10)),),
])
def test_invalid_section_inventory_fails_closed(sections):
    with pytest.raises(ValueError):
        allocate(*sections)


def test_interior_exclusion_cannot_be_measured():
    with pytest.raises(ValueError):
        allocate(section("a",(0,0,10,10)),holes=(rectangle(4,4,6,6),))


def test_hole_aware_area_scale():
    areas,remaining=allocate(section("a",(0,0,4,10)),
                              holes=(rectangle(4,4,6,6),),area=96)
    assert areas == (("a",40),)
    assert remaining == 56


@pytest.mark.parametrize("area",[0,-1,float("nan"),float("inf"),True])
def test_invalid_parent_metric(area):
    with pytest.raises(ValueError):
        allocate(section("a",(0,0,4,10)),area=area)


def test_unbounded_section_is_not_issued():
    assert allocate()==((),20)


def test_scaled_grouped_parent_net_geometry_excludes_island():
    from pb_authenticated_section_metric import validated_scaled_parent_polygon
    exterior = ((0,0),(10,0),(10,10),(0,10))
    island = ((4,4),(6,4),(6,6),(4,6))
    args = dict(parent_ring=exterior, interior_holes=(island,),
                source_area_pts2=96, mm_per_point=100, parent_area_m2=.96)
    assert validated_scaled_parent_polygon(**args).area == 96
    import pytest
    for wrong in ({"source_area_pts2":100}, {"parent_area_m2":1},
                  {"mm_per_point":0}, {"interior_holes":(island,island)},
                  {"interior_holes":(((9,9),(11,9),(11,11),(9,11)),)}):
        with pytest.raises(ValueError):
            validated_scaled_parent_polygon(**{**args, **wrong})
