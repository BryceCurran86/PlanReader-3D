"""Original candidate exclusions must survive the live scope's fail-closed gate."""
from dataclasses import replace
from types import SimpleNamespace

from pb_layered_wall_doorway_room_face_scope_shadow import layered_ring_room_face_scope
from pb_migration_contracts import EvidenceResolutionStatus as Status
from pb_source_room_face_authority import scope_override_digest


def ring(record_id, outer, holes=(), *, area=None, count=None):
    return SimpleNamespace(
        record_id=record_id, polygon_pdf_pts=outer, hole_count=len(holes) if count is None else count,
        interior_hole_rings_pdf_pts=holes, area_pt2=area,
        edge_owner_ids=(("layered_wall_strip:1",),) * len(outer),
        bounding_closure_ids=(), status=Status.CANDIDATE,
    )


OUTER = ((0, 0), (10, 0), (10, 10), (0, 10))
ISLAND = ((4, 4), (6, 4), (6, 6), (4, 6))
NEIGHBOUR = ((20, 0), (30, 0), (30, 10), (20, 10))


def scope(candidate):
    return layered_ring_room_face_scope(
        SimpleNamespace(rings=(candidate, ring("neighbour", NEIGHBOUR, area=100))),
        document_id="doc", revision_id="rev", source_sha256="a" * 64,
        snapshot_id="snapshot", page_id="1", decision_scope_id="scope",
    )


def test_hole_geometry_retained_without_issuing_gross_or_net_room():
    result = scope(ring("parent", OUTER, (ISLAND,), area=96))
    assert len(result.records) == 1
    assert result.records[0].polygon_pdf_pts != OUTER
    withheld, = result.abstained_faces
    assert withheld.source_ring_record_id == "parent"
    assert withheld.candidate_interior_hole_count == 1
    assert withheld.interior_hole_rings_pdf_pts == (ISLAND,)
    assert withheld.area_page_pts2 == 100  # legacy gross diagnostic only
    assert withheld.candidate_net_area_page_pts2 == 96
    assert not result.face_universe_complete
    changed = replace(withheld, candidate_net_area_page_pts2=100)
    assert scope_override_digest(result) != scope_override_digest(
        replace(result, abstained_faces=(changed,)))


def test_invalid_or_unreconciled_holes_never_report_net_candidate_area():
    for candidate in (
        ring("gross", OUTER, (ISLAND,), area=100),
        ring("duplicate", OUTER, (ISLAND, ISLAND), area=92),
        ring("wrong-count", OUTER, (ISLAND,), area=96, count=2),
        ring("outside", OUTER, (NEIGHBOUR,), area=0),
    ):
        result = scope(candidate)
        assert len(result.records) == 1
        withheld, = result.abstained_faces
        assert withheld.candidate_net_area_page_pts2 is None
        assert not result.face_universe_complete
