from dataclasses import replace

import pytest
from shapely.geometry import box

from pb_wall_finish_region_allocation_review import FinishRegionCandidate, _allocate


GROSS = box(0, 0, 4, 2.4)
# One door crosses the 1.05 m finish boundary; window lies above it.
NET = GROSS.difference(box(0.5, 0, 1.4, 2.1).union(box(2, 1.4, 3, 2)))


def region(name, material, bounds, face="face-a"):
    return FinishRegionCandidate(name, "wall-a", face, "frame-a", material,
                                 box(*bounds).wkb_hex, ("evidence-" + name,))


def review(*regions):
    return _allocate(GROSS, NET, regions, wall_id="wall-a", face_id="face-a",
                     frame_id="frame-a", net_record_id="net-a")


def test_mixed_heights_deduct_openings_from_each_region_once():
    tile = region("tile", "tile", (0, 0, 4, 1.05))
    paint = region("paint", "paint", (0, 1.05, 4, 2.4))
    result = review(tile, paint)
    assert result.status == "geometry_balanced"
    by_name = {r.region_id: r for r in result.regions}
    assert by_name["tile"].opening_deduction_m2 == pytest.approx(0.945)
    assert by_name["paint"].opening_deduction_m2 == pytest.approx(1.545)
    assert by_name["tile"].net_m2 == pytest.approx(3.255)
    assert by_name["paint"].net_m2 == pytest.approx(3.855)
    assert sum(r.net_m2 for r in result.regions) == pytest.approx(NET.area)
    assert result.unallocated_net_m2 == pytest.approx(0)
    assert result.commercial_projection_allowed is False
    assert review(paint, tile) == result


def test_unlabelled_remainder_is_not_automatically_paint():
    result = review(region("tile", "tile", (0, 0, 4, 1.05)))
    assert result.status == "coverage_incomplete"
    assert result.unallocated_net_m2 == pytest.approx(3.855)
    assert len(result.regions) == 1
    assert not result.commercial_projection_allowed


def test_overlap_rejected_even_inside_opening():
    a = region("a", "tile", (0.6, 0, 1.2, 1.1))
    b = region("b", "paint", (0.6, 0.9, 1.2, 2))
    result = review(a, b)
    assert result.status == "overlapping_finish_regions"
    assert not result.regions


@pytest.mark.parametrize("change,reason", [
    ({"physical_face_id": "face-b"}, "candidate_host_or_evidence_mismatch"),
    ({"wall_local_frame_id": "other"}, "candidate_host_or_evidence_mismatch"),
    ({"physical_wall_id": "other"}, "candidate_host_or_evidence_mismatch"),
    ({"source_evidence_ids": ()}, "candidate_host_or_evidence_mismatch"),
    ({"polygon_wkb_hex": "bad"}, "invalid_region_geometry"),
    ({"polygon_wkb_hex": box(-1, 0, 1, 1).wkb_hex}, "region_outside_host_or_invalid"),
])
def test_wrong_lineage_and_invalid_candidates_rejected(change, reason):
    item = region("a", "tile", (0, 0, 4, 1))
    result = review(replace(item, **change))
    assert result.status == reason
    assert not result.regions


def test_duplicate_region_rejected_and_empty_census_reported():
    item = region("a", "tile", (0, 0, 4, 1))
    assert review(item, item).status == "duplicate_region_identity"
    assert review().unallocated_net_m2 == pytest.approx(NET.area)
