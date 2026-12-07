"""Fixture-cell diagnostics never change the room regions; only positive evidence could, and none is read here.

Pins MAX's P0 order for ``derive_structural_room_regions``: every region is retained absent a positive
fixture witness; the shape test (thin divider, shallow cell, one named host) grants no removal or merge
authority; a cell whose thin contact is not a named room, or whose host is not unique, is not even a
candidate. Two drafting placements are covered (upright and a rotated, scaled sheet in the main module).
"""
from __future__ import annotations

import pytest

import pb_structural_room_region_shadow as rooms
from test_structural_room_region_shadow import _fixture_build, _label


def _geometry(report):
    return sorted((r.region_id, r.polygon, r.hole_count, r.area_pt2, r.boundary_primitive_ids) for r in report.regions)


def test_a_fixture_candidate_leaves_every_region_polygon_byte_identical():
    flagged = _fixture_build()
    unread = _fixture_build(labels=[])           # without printed names the fixture test never runs
    assert len(flagged.fixture_cell_candidates) == 1 and unread.fixture_cell_candidates == ()
    assert _geometry(flagged) == _geometry(unread)
    assert sum(r.area_pt2 for r in flagged.regions) == pytest.approx(sum(r.area_pt2 for r in unread.regions))


@pytest.mark.parametrize("stall_kw", [{}, {"w": 12.0, "h": 30.0}, {"w": 30.0, "h": 40.0}, {"thick": 0.2}])
def test_shape_alone_never_authorizes_removal(stall_kw):
    report = _fixture_build(stall_kw=stall_kw)
    unread = _fixture_build(stall_kw=stall_kw, labels=[])
    assert report.fixture_removal_authorized is False
    # identical regions with or without the fixture test (a tiny cell may be dropped by the area floor in BOTH)
    assert _geometry(report) == _geometry(unread)
    assert report.discarded_fragment_count == unread.discarded_fragment_count
    listed = {r.region_id for r in report.regions}
    assert all(cell in listed and host in listed for cell, host in report.fixture_cell_candidates)


def test_a_cell_whose_thin_neighbour_is_unnamed_is_not_a_candidate():
    # only the far room is named: the cell's thin-divider neighbour has no printed name of its own
    report = _fixture_build(labels=[_label("l2", "BED", 300, 195, 340, 205)])
    assert len(report.regions) == 3 and report.fixture_cell_candidates == ()
    assert report.fixture_removal_authorized is False


def test_the_candidate_names_its_host_by_the_hosts_own_label_not_by_position():
    swapped = _fixture_build(labels=[_label("l1", "ENS", 180, 245, 220, 255), _label("l2", "BED", 300, 195, 340, 205)])
    (cell, host), = swapped.fixture_cell_candidates
    host_region = next(r for r in swapped.regions if r.region_id == host)
    assert [lab.text for lab in host_region.labels] == ["ENS"]
    assert cell != host and not next(r for r in swapped.regions if r.region_id == cell).labels


def test_contact_and_depth_bounds_are_the_documented_constants():
    # guard against silently loosening the diagnostic: a looser bound would widen candidates on real sheets
    assert rooms.FIXTURE_SEPARATION_FRACTION == 0.35
    assert rooms.FIXTURE_MIN_CONTACT_FRACTION == 0.10
    assert rooms.FIXTURE_MAX_INRADIUS_IN_WALLS == 5.0
