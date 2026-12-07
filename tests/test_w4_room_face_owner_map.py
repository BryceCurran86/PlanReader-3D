"""W4 producer chain: scope owner map -> existing room-boundary handoff -> boundary_wall_edges receipts.

Two drafting placements (upright, and quarter-turned with black single-weight partition ink); split, shared, reversed and
missing ownership; another document, revision, source file, page or scope on identical coordinates owns nothing."""
from __future__ import annotations

from dataclasses import replace

import pytest

from pb_geometry_takeoff_model import MeasurementAuthorityType
from pb_migration_contracts import EvidenceResolutionStatus as S
from pb_physical_wall_candidate_authority import PhysicalWallCandidateRecord, PhysicalWallCandidateScopeResult
from pb_physical_wall_identity import PhysicalWallIdentity
from pb_structural_room_boundary_handoff import (
    KIND_PHYSICAL, REASON_OWNER_SCOPE_MISMATCH, STATUS_ABSTAINED, STATUS_OPEN_SECTION, STATUS_READY,
)
from pb_structural_room_region_shadow import derive_structural_room_regions
from pb_w4_room_face_edge_receipts import STATUS_RECEIPTS, STATUS_REFUSED as RECEIPTS_REFUSED
import pb_w4_room_face_owner_map as om
from pb_w4_room_face_owner_map import STATUS_OWNER_MAP, w4_room_face_edges, w4_scope_binding, w4_scope_owner_map
from pb_wall_room_topology_contracts import JunctionType, WallCandidate
from tests.test_structural_room_region_shadow import BLACK, GREY, _label, build, partition, shell

DOC, REV, SHA, SNAP, PAGE, SCOPE = "doc-1", "rev-C", "a" * 64, "snap-1", "page-7", "scope-plan-1"


def _turn_seg(s):
    """Second drafting placement: quarter turn and offset of every coordinate."""
    t = lambda x, y: (y + 200.0, x)  # noqa: E731
    x1, y1 = t(s["x1"], s["y1"])
    x2, y2 = t(s["x2"], s["y2"])
    return {**s, "x1": x1, "y1": y1, "x2": x2, "y2": y2}


def _scene(style):
    if style == "upright":
        segments = shell() + partition(door=(160.0, 184.0), width=0.37, stroke=GREY)
        labels = [_label("l1", "BED 1", 150, 195, 190, 205), _label("l2", "BED 2", 300, 195, 340, 205)]
    else:
        segments = [_turn_seg(s) for s in shell() + partition(door=(160.0, 184.0), width=0.96, stroke=BLACK)]
        labels = [_label("l1", "BED 1", 395, 150, 405, 190), _label("l2", "BED 2", 395, 300, 405, 340)]
    ink, part, _ = build(segments, with_partition_report=True)
    report = derive_structural_room_regions(segments, ink, part, labels=labels)
    gaps = tuple(ink.opening_gaps) + tuple(part.opening_gaps)
    return segments, gaps, report


STYLES = [pytest.param("upright", id="upright-grey-partition"), pytest.param("turned", id="turned-black-partition")]


def _wall_of(primitive_id):
    return "W:" + primitive_id.split(".")[0].rstrip("ab")


def _record(wall_id, primitives, *, centreline=((0.0, 0.0), (10.0, 0.0)), status=S.CORROBORATED, viewport=SCOPE,
            identity_wall=None):
    cand = WallCandidate(
        candidate_id=wall_id, viewport_id=viewport, representation="single_line", centerline_pts=tuple(centreline),
        face_a_segment_ids=tuple(primitives) or ("unlinked",), face_b_segment_ids=None, is_curved=False, curve_control_pts=None,
        thickness_m=0.1, thickness_authority=MeasurementAuthorityType.PROVISIONAL, length_m=1.0,
        end_node_ids=("n1", "n2"), junction_types=(JunctionType.ENDPOINT, JunctionType.ENDPOINT),
        interior_exterior="unresolved", level_id=None, supporting_evidence_ids=tuple(primitives) or ("unlinked",), metadata={})
    ident = PhysicalWallIdentity(
        wall_candidate_id=identity_wall or wall_id, viewport_id=viewport, candidate_identity_id=f"ident-{wall_id}",
        path_fingerprint=tuple(centreline), source_primitive_ids=tuple(sorted(primitives)),
        edge_ids=tuple(sorted(primitives)), status=status)
    return PhysicalWallCandidateRecord(wall_candidate_id=wall_id, wall_candidate=cand, physical_identity=ident)


def _scope(records, *, status=S.CORROBORATED, **lineage):
    ids = dict(document_id=DOC, revision_id=REV, source_sha256=SHA, snapshot_id=SNAP, page_id=PAGE,
               decision_scope_id=SCOPE)
    ids.update(lineage)
    return PhysicalWallCandidateScopeResult(status=status, scope_complete=True, records=tuple(records),
                                            source_observation_ids=(), reason_codes=(), viewport_id=SCOPE, **ids)


def _records_for(segments, *, reverse=False):
    """One W4 wall per drawn strip, split over its four primitives (several primitives, one wall)."""
    groups = {}
    for s in segments:
        groups.setdefault(_wall_of(s["id"]), []).append(s)
    out = []
    for wall_id, segs in sorted(groups.items()):
        first = segs[0]
        line = ((first["x1"], first["y1"]), (first["x2"], first["y2"]))
        out.append(_record(wall_id, [s["id"] for s in segs], centreline=line[::-1] if reverse else line))
    return out


def _region(report, text):
    return next(r for r in report.regions if r.labels and r.labels[0].text == text)


def _chain(style, records=None, *, scope_kw=None, binding=None, requested=None, text="BED 1"):
    segments, gaps, report = _scene(style)
    scope = _scope(records if records is not None else _records_for(segments), **(scope_kw or {}))
    bind = binding or w4_scope_binding(_scope(()))
    return w4_room_face_edges(_region(report, text), scope=scope, segments=segments, gaps=gaps, binding=bind,
                              requested=requested or bind, expected_room_text=text), segments


# --- producer chain, positive ------------------------------------------------------------------------------------------

@pytest.mark.parametrize("style", STYLES)
def test_a_w4_scope_owns_a_closed_room_and_the_chain_gives_ring_ordered_receipts(style):
    (owner_map, handoff, receipts), _segments = _chain(style)
    assert owner_map.status == STATUS_OWNER_MAP and owner_map.shared_primitive_ids == ()
    assert handoff.status == STATUS_READY and handoff.reason_codes == ()
    assert receipts.status == STATUS_RECEIPTS and receipts.reason_codes == ()
    assert set(receipts.bounding_wall_ids) == {"W:left", "W:top", "W:bot", "W:part"}
    edges = [edge for _owner, edge in receipts.boundary_wall_edges]
    assert len(edges) == sum(1 for s in handoff.segments if s.kind == KIND_PHYSICAL)
    assert receipts.virtual_edge_ids == handoff.virtual_edge_ids and len(receipts.virtual_edge_ids) == 1
    assert not receipts.sealed and not receipts.room_authority_granted and not receipts.measurement_authorized
    assert not owner_map.sealed and not owner_map.room_authority_granted


@pytest.mark.parametrize("style", STYLES)
def test_a_split_wall_owns_every_primitive_it_was_assembled_from(style):
    segments, _gaps, _report = _scene(style)
    owner_map = w4_scope_owner_map(_scope(_records_for(segments)))
    assert owner_map.wall_owner_of["top.a"] == owner_map.wall_owner_of["top.c"] == ("W:top",)
    assert owner_map.wall_owner_of["parta.b"] == owner_map.wall_owner_of["partb.d"] == ("W:part",)


@pytest.mark.parametrize("style", STYLES)
def test_a_reversed_centreline_gives_the_same_map_and_the_same_receipts(style):
    segments, _gaps, _report = _scene(style)
    forward = w4_scope_owner_map(_scope(_records_for(segments)))
    backward = w4_scope_owner_map(_scope(_records_for(segments, reverse=True)))
    assert dict(forward.wall_owner_of) == dict(backward.wall_owner_of)
    (_m1, _h1, r1), _ = _chain(style)
    (_m2, _h2, r2), _ = _chain(style, _records_for(segments, reverse=True))
    assert r1 == r2 and r1.status == STATUS_RECEIPTS


# --- producer chain, negative ------------------------------------------------------------------------------------------

@pytest.mark.parametrize("style", STYLES)
@pytest.mark.parametrize("field,value", [("revision_id", "rev-B"), ("source_sha256", "b" * 64), ("document_id", "doc-2"),
                                         ("page_id", "page-8"), ("decision_scope_id", "scope-detail-3")])
def test_a_wall_on_the_same_coordinates_from_another_source_owns_nothing(style, field, value):
    """Identical geometry and primitive ids, but the W4 scope is another revision / file / document / page / scope."""
    (owner_map, handoff, receipts), _ = _chain(style, scope_kw={field: value})
    if field == "decision_scope_id":
        # The records retain the original decision scope: they cannot own a
        # primitive in the relabelled scope, even before the handoff.
        assert owner_map.status == om.STATUS_REFUSED
        assert not owner_map.wall_owner_of and handoff is None
    else:
        assert owner_map.status == STATUS_OWNER_MAP
        assert owner_map.owner_binding.scope() != w4_scope_binding(_scope(())).scope()
        assert handoff.status == STATUS_ABSTAINED and REASON_OWNER_SCOPE_MISMATCH in handoff.reason_codes
    assert receipts.status == RECEIPTS_REFUSED and receipts.boundary_wall_edges == ()


@pytest.mark.parametrize("style", STYLES)
def test_a_missing_wall_leaves_its_edges_unowned_and_the_room_refused(style):
    segments, _gaps, _report = _scene(style)
    records = [r for r in _records_for(segments) if r.wall_candidate_id != "W:left"]
    (owner_map, handoff, receipts), _ = _chain(style, records)
    assert owner_map.status == STATUS_OWNER_MAP and "W:left" not in owner_map.owning_wall_ids
    assert handoff.status == STATUS_ABSTAINED
    assert receipts.status == RECEIPTS_REFUSED and receipts.boundary_wall_edges == ()


@pytest.mark.parametrize("style", STYLES)
def test_a_primitive_claimed_by_two_walls_is_never_given_to_either(style):
    segments, _gaps, _report = _scene(style)
    records = _records_for(segments)
    left = next(r for r in records if r.wall_candidate_id == "W:left")
    twin = _record("W:left-merged", left.physical_identity.source_primitive_ids)  # merged duplicate of the left wall
    owner_map = w4_scope_owner_map(_scope(records + [twin]))
    assert owner_map.wall_owner_of["left.b"] == ("W:left", "W:left-merged")
    assert "left.b" in owner_map.shared_primitive_ids
    (_m, handoff, receipts), _ = _chain(style, records + [twin])
    assert handoff.status == STATUS_ABSTAINED and receipts.status == RECEIPTS_REFUSED


@pytest.mark.parametrize("style", STYLES)
@pytest.mark.parametrize("spoil", ["uncorroborated", "names_other_wall", "other_viewport"])
def test_a_wall_without_good_identity_owns_nothing_and_a_shared_primitive_stays_ambiguous(style, spoil):
    segments, _gaps, _report = _scene(style)
    records = _records_for(segments)
    top = next(r for r in records if r.wall_candidate_id == "W:top")
    kw = {"uncorroborated": dict(status=S.ABSTAINED), "names_other_wall": dict(identity_wall="W:bot"),
          "other_viewport": dict(viewport="scope-detail-3")}[spoil]
    bad = _record("W:top", top.physical_identity.source_primitive_ids, **kw)
    alone = [bad if r is top else r for r in records]
    owner_map = w4_scope_owner_map(_scope(alone))
    assert "W:top" not in owner_map.owning_wall_ids and "top.a" not in owner_map.wall_owner_of
    assert dict(owner_map.non_owning_walls)["W:top"] in (
        om.WALL_IDENTITY_NOT_CORROBORATED, om.WALL_IDENTITY_NAMES_OTHER_WALL, om.WALL_IDENTITY_OTHER_VIEWPORT)
    (_m, _h, receipts), _ = _chain(style, alone)
    assert receipts.status == RECEIPTS_REFUSED
    # the same bad wall sharing a primitive with a good wall makes that primitive unresolvable, not the good wall's
    shared = [_record("W:top-bad", top.physical_identity.source_primitive_ids[:1], **kw)] + records
    owner_map = w4_scope_owner_map(_scope(shared))
    first = top.physical_identity.source_primitive_ids[0]
    assert owner_map.wall_owner_of[first] == ("W:top", "W:top-bad") and first in owner_map.shared_primitive_ids


@pytest.mark.parametrize("bad,reason", [
    (dict(status=S.ABSTAINED), om.REASON_SCOPE_NOT_CORROBORATED),
    (dict(revision_id=" "), om.REASON_SCOPE_LINEAGE_INCOMPLETE),
    (dict(decision_scope_id=""), om.REASON_SCOPE_LINEAGE_INCOMPLETE),
])
def test_an_unusable_scope_gives_no_map_and_no_receipts(bad, reason):
    segments, _gaps, _report = _scene("upright")
    status = bad.pop("status", S.CORROBORATED)
    owner_map = w4_scope_owner_map(_scope(_records_for(segments), status=status, **bad))
    assert owner_map.status == om.STATUS_REFUSED and reason in owner_map.reason_codes
    assert dict(owner_map.wall_owner_of) == {} and owner_map.owner_binding is None
    if status is S.CORROBORATED:                                           # lineage holes also stop the whole chain
        (m, handoff, receipts), _ = _chain("upright", scope_kw=bad)
        assert m.status == om.STATUS_REFUSED and handoff is None
        assert receipts.status == RECEIPTS_REFUSED and om.REASON_OWNER_MAP_REFUSED in receipts.reason_codes


def test_an_empty_or_repeated_or_foreign_roster_gives_no_map():
    segments, _gaps, _report = _scene("upright")
    records = _records_for(segments)
    assert om.REASON_SCOPE_EMPTY in w4_scope_owner_map(_scope(())).reason_codes
    assert om.REASON_WALL_ID_REPEATED in w4_scope_owner_map(_scope(records + records[:1])).reason_codes
    assert w4_scope_owner_map(object()).reason_codes == (om.REASON_NOT_A_SCOPE,)
    no_ids = [_record("W:x", [])]
    assert w4_scope_owner_map(_scope(no_ids)).reason_codes == (om.REASON_NO_OWNED_PRIMITIVE,)


def test_an_open_plan_parent_is_never_given_wall_receipts():
    segments = shell()                                                        # no partition: one open area, two names
    labels = [_label("l1", "KITCHEN", 150, 195, 190, 205), _label("l2", "DINING", 300, 195, 340, 205)]
    ink, part, _ = build(segments, with_partition_report=True)
    report = derive_structural_room_regions(segments, ink, part, labels=labels)
    region = max(report.regions, key=lambda r: r.area_pt2)
    bind = w4_scope_binding(_scope(()))
    owner_map, handoff, receipts = w4_room_face_edges(region, scope=_scope(_records_for(segments)), segments=segments,
                                                      binding=bind, requested=bind)
    assert owner_map.status == STATUS_OWNER_MAP
    assert handoff.status in (STATUS_OPEN_SECTION, STATUS_ABSTAINED)
    assert receipts.status == RECEIPTS_REFUSED and receipts.boundary_wall_edges == ()


def test_the_map_is_read_only():
    segments, _gaps, _report = _scene("upright")
    owner_map = w4_scope_owner_map(_scope(_records_for(segments)))
    with pytest.raises(TypeError):
        owner_map.wall_owner_of["top.a"] = ("W:intruder",)                 # type: ignore[index]
    assert replace(owner_map).wall_owner_of["top.a"] == ("W:top",)
