"""Native wall-island review and same-view net geometry must fail closed."""
import pytest
from pb_source_grouped_room_net_review import review_native_wall_island, _measure_reviewed_net

OUTER = ((0, 0), (10, 0), (10, 10), (0, 10))
ISLAND = ((4, 4), (6, 4), (6, 6), (4, 6))


def paint(bounds, **kwargs):
    return {"layer": "A-WALL", "fill": (0., 0., 0.), "fill_opacity": 1.,
            "items": (("re", bounds, 1),), "rect": bounds, **kwargs}


def review(drawings, ids=(0,), family="floor"):
    return review_native_wall_island(hole=ISLAND, wall_path_ids=ids,
        drawings=drawings, source_sha256="a"*64, page_index=0, family=family)


def test_exact_native_wall_body_can_be_reviewed_without_commercial_authority():
    receipt = review([paint((4, 4, 6, 6))])
    assert receipt["area_pt2"] == 4
    assert receipt["native_wall_path_indices"] == (0,)
    assert receipt["commercial_publishable"] is False
    assert review([paint((4,4,5,6)), paint((5,4,6,6))], (0,1))


@pytest.mark.parametrize("drawings,ids,family", [
    ([paint((4,4,6,5))], (0,), "floor"),
    ([paint((4,4,6,6), layer="A-FIXTURE")], (0,), "floor"),
    ([paint((4,4,6,6), fill_opacity=.5)], (0,), "floor"),
    ([paint((4,4,6,6)), paint((4,4,5,5), layer="A-OTHER")], (0,), "floor"),
    ([paint((4,4,6,6))], (0,), "ceiling"),
    ([paint((4,4,6,6))], (0,0), "floor"),
])
def test_incomplete_foreign_or_projected_wall_evidence_cannot_deduct(drawings, ids, family):
    assert review(drawings, ids, family) is None


def test_same_view_metric_receives_exact_deduction_ring():
    area = {"status":"CANDIDATE", "ambiguous_exclusion_pt2":0,
            "structural_exclusion_pt2":4, "net_area_pt2":96}
    def measure(**kw):
        return kw
    args = dict(area=area, parent_ring=OUTER, structural_holes=(ISLAND,),
                measure=measure, scope={"viewport_id":"own-view"})
    result = _measure_reviewed_net(**args)
    assert result["interior_holes_pdf_pts"] == (ISLAND,)
    assert result["viewport_id"] == "own-view"
    assert _measure_reviewed_net(**{**args, "structural_holes":()}) is None
    assert _measure_reviewed_net(**{**args, "area":{**area,"net_area_pt2":100}}) is None
    assert _measure_reviewed_net(**{**args, "area":{**area,"ambiguous_exclusion_pt2":1}}) is None
