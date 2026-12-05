from types import SimpleNamespace as N

import pytest
from shapely.geometry import box

from pb_cross_view_floor_finish_authority import (
    _continuous_parent_finish_candidates,
    _quarantine_reused_floor_finish_occurrences,
)


def candidate(key, code="F1", definition="d1", bounds=(2, 2, 3, 3), page="1"):
    return (N(record_id=key, source_evidence_id="e"+key, code=code,
              semantic_finish="tile", bbox_pdf_pts=bounds, page_id=page,
              viewport_id="v"), N(record_id=definition))


def resolve(candidates, same_sheet=True):
    return _continuous_parent_finish_candidates(
        candidates, floor=N(page_id="1", viewport_id="v", geometry_complete=True,
                            physical_floor_surface_identity_resolved=True),
        same_sheet=same_sheet, native_floor=box(0, 0, 10, 10))


def test_three_identical_section_marks_measure_parent_once():
    candidates = [candidate("c"), candidate("a"), candidate("b")]
    assert resolve(candidates) == [candidates[1]]
    assert resolve(candidates[::-1]) == [candidates[1]]


@pytest.mark.parametrize("second", [
    candidate("b", code="F2"), candidate("b", definition="d2"),
    candidate("b", bounds=(9, 9, 11, 11)), candidate("b", page="2"),
    candidate("a"),
])
def test_unproven_or_different_marks_are_not_collapsed(second):
    candidates = [candidate("a"), second]
    assert resolve(candidates) == candidates


def test_cross_sheet_requires_separate_authority():
    candidates = [candidate("a"), candidate("b")]
    assert resolve(candidates, same_sheet=False) == candidates


def test_secondary_mark_cannot_be_reused_by_another_floor():
    def record(floor, mark, metadata):
        return N(canonical_floor_id=floor, physical_floor_surface_id=floor,
                 occurrence_record_id=mark, occurrence_evidence_id="e"+mark,
                 quantity=N(metadata=metadata))
    a = record("floor1", "a", {"shared_parent_finish_mark_ids": ["a","b"],
                                "shared_parent_finish_evidence_ids": ["ea","eb"]})
    b = record("floor2", "b", {})
    c = record("floor3", "c", {})
    assert _quarantine_reused_floor_finish_occurrences([a,b,c]) == (
        (c,), ("floor1","floor2"))
def test_independently_bounded_sections_keep_separate_material_claims():
    left = candidate("left", bounds=(1, 1, 2, 2))
    right = candidate("right", code="F2", definition="d2", bounds=(7, 7, 8, 8))
    floor = N(page_id="1", viewport_id="v", geometry_complete=True,
              physical_floor_surface_identity_resolved=True)
    for mark, polygon in ((left, box(0, 0, 5, 10)),
                          (right, box(5, 0, 10, 10))):
        assert _continuous_parent_finish_candidates(
            [mark], floor=floor, same_sheet=True, native_floor=polygon) == [mark]
    assert resolve([left, right]) == [left, right]


@pytest.mark.parametrize("field", ["geometry_complete", "physical_floor_surface_identity_resolved"])
def test_unresolved_parent_cannot_coalesce_section_marks(field):
    floor = N(page_id="1", viewport_id="v", geometry_complete=True,
              physical_floor_surface_identity_resolved=True)
    setattr(floor, field, False)
    marks = [candidate("a"), candidate("b")]
    assert _continuous_parent_finish_candidates(
        marks, floor=floor, same_sheet=True, native_floor=box(0, 0, 10, 10)) == marks
