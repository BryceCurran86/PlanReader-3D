"""Room-boundary handoff: typed, ordered, source-bound boundaries; abstention on every missing or conflicting authority input."""
from __future__ import annotations

from dataclasses import replace
import math

import pytest

import pb_structural_room_boundary_handoff as handoff_mod
from pb_structural_room_boundary_handoff import (
    KIND_PHYSICAL,
    KIND_VIRTUAL,
    STATUS_ABSTAINED,
    STATUS_READY,
    SourceBinding,
    room_boundary_handoff,
    room_boundary_handoffs,
)
from pb_structural_room_region_shadow import derive_structural_room_regions
from tests.test_structural_room_region_shadow import GREY, _label, build, partition, shell

BIND = SourceBinding("doc-1", "rev-C", "a" * 64, "page-7", "viewport-plan-1", "unresolved")
LABELS = [_label("l1", "BED 1", 150, 195, 190, 205), _label("l2", "BED 2", 300, 195, 340, 205)]


def _scene(labels=LABELS):
    segments = shell() + partition(door=(160.0, 184.0), width=0.37, stroke=GREY)
    ink, part, _ = build(segments, with_partition_report=True)
    report = derive_structural_room_regions(segments, ink, part, labels=labels)
    gaps = tuple(ink.opening_gaps) + tuple(part.opening_gaps)
    return segments, gaps, report


def _owners(segments):
    """An authenticated-wall mapping as the consumer would supply it: each drawn wall strip is one wall."""
    return {s["id"]: ("W:" + s["id"].split(".")[0].rstrip("ab"),) for s in segments}


def _left(report):
    return next(r for r in report.regions if r.labels and r.labels[0].text == "BED 1")


def _handoff(region, segments, gaps, **kw):
    args = dict(segments=segments, gaps=gaps, binding=BIND, requested=BIND, wall_owner_of=_owners(segments),
                owner_binding=BIND)
    args.update(kw)
    return room_boundary_handoff(region, **args)


def test_a_closed_named_room_hands_off_ordered_physical_and_virtual_edges():
    segments, gaps, report = _scene()
    region = _left(report)
    h = _handoff(region, segments, gaps, expected_room_text="BED 1")
    assert h.status == STATUS_READY and h.reason_codes == ()
    kinds = [s.kind for s in h.segments]
    assert kinds.count(KIND_VIRTUAL) == 1 and set(kinds) == {KIND_PHYSICAL, KIND_VIRTUAL}
    door = next(s for s in h.segments if s.kind == KIND_VIRTUAL)
    assert door.wall_id is None and door.source_ids == region.closure_chord_ids and abs(door.length_pt - 24.0) < 1.0
    assert all(s.wall_id for s in h.segments if s.kind == KIND_PHYSICAL)
    for prev, nxt in zip(h.segments, h.segments[1:] + h.segments[:1]):       # ordered and closed
        assert prev.end == nxt.start
    ring = list(region.polygon)
    perimeter = sum(math.dist(a, b) for a, b in zip(ring, ring[1:]))
    assert abs(sum(s.length_pt for s in h.segments) - perimeter) < 1e-3
    assert set(h.bounding_wall_ids) >= {"W:left", "W:top", "W:bot", "W:part"}
    assert h.topology_only and not h.room_authority_granted and not h.measurement_authorized
    assert h.binding.scale_status == "unresolved"


@pytest.mark.parametrize("field,value", [("revision_id", "rev-B"), ("viewport_id", "viewport-detail-3"),
                                         ("source_sha256", "b" * 64), ("page_id", "page-8")])
def test_a_wrong_revision_viewport_source_or_page_abstains(field, value):
    segments, gaps, report = _scene()
    h = _handoff(_left(report), segments, gaps, requested=replace(BIND, **{field: value}))
    assert h.status == STATUS_ABSTAINED and handoff_mod.REASON_BINDING_MISMATCH in h.reason_codes


def test_an_incomplete_binding_abstains():
    segments, gaps, report = _scene()
    h = _handoff(_left(report), segments, gaps, binding=replace(BIND, viewport_id=" "), requested=replace(BIND, viewport_id=" "))
    assert h.status == STATUS_ABSTAINED and handoff_mod.REASON_BINDING_INCOMPLETE in h.reason_codes


def test_a_same_area_room_with_the_wrong_name_abstains():
    segments, gaps, report = _scene()
    left, right = _left(report), next(r for r in report.regions if r.labels[0].text == "BED 2")
    assert abs(left.area_pt2 - right.area_pt2) < 1.0                          # same area, different room
    h = _handoff(right, segments, gaps, expected_room_text="BED 1")
    assert h.status == STATUS_ABSTAINED and h.reason_codes == (handoff_mod.REASON_LABEL_MISMATCH,)


def test_a_missing_edge_owner_abstains_and_no_wall_is_invented():
    segments, gaps, report = _scene()
    owners = {k: v for k, v in _owners(segments).items() if not k.startswith("left")}
    h = _handoff(_left(report), segments, gaps, wall_owner_of=owners)
    assert h.status == STATUS_ABSTAINED and h.reason_codes == (handoff_mod.REASON_MISSING_WALL_OWNER,)
    assert "W:left" not in h.bounding_wall_ids
    assert any(s.kind == KIND_PHYSICAL and s.wall_id is None for s in h.segments)


def test_an_edge_with_two_authenticated_owners_abstains():
    segments, gaps, report = _scene()
    owners = _owners(segments)
    owners = {k: (v + ("W:other",) if k.startswith("top") else v) for k, v in owners.items()}
    h = _handoff(_left(report), segments, gaps, wall_owner_of=owners)
    assert h.status == STATUS_ABSTAINED and h.reason_codes == (handoff_mod.REASON_AMBIGUOUS_WALL_OWNER,)


def test_one_region_identity_with_two_geometries_abstains_in_every_copy():
    segments, gaps, report = _scene()
    left = _left(report)
    shifted = replace(left, polygon=tuple((x + 0.5, y) for x, y in left.polygon))
    out = room_boundary_handoffs([left, shifted], segments=segments, gaps=gaps, binding=BIND, requested=BIND,
                                 wall_owner_of=_owners(segments), owner_binding=BIND)
    assert len(out) == 2 and all(h.status == STATUS_ABSTAINED for h in out)
    assert all(handoff_mod.REASON_DUPLICATE_IDENTITY in h.reason_codes for h in out)
    again = room_boundary_handoffs([left, left], segments=segments, gaps=gaps, binding=BIND, requested=BIND,
                                   wall_owner_of=_owners(segments), owner_binding=BIND)
    assert len(again) == 1 and again[0].status == STATUS_READY


def test_an_open_plan_region_with_two_names_is_not_handed_off_as_one_room():
    segments = shell()
    ink, part, _ = build(segments, with_partition_report=True)
    labels = [_label("l1", "LIVING", 150, 195, 190, 205), _label("l2", "DINING", 300, 195, 340, 205)]
    report = derive_structural_room_regions(segments, ink, part, labels=labels)
    h = room_boundary_handoff(report.regions[0], segments=segments, binding=BIND, requested=BIND,
                              wall_owner_of=_owners(segments), owner_binding=BIND)
    assert h.status == handoff_mod.STATUS_OPEN_SECTION and h.reason_codes == (handoff_mod.REASON_MULTI_LABEL,)
    assert h.room_label_texts == ("DINING", "LIVING") and not h.room_authority_granted


def test_an_unnamed_region_abstains():
    segments, gaps, report = _scene(labels=[])
    h = _handoff(report.regions[0], segments, gaps)
    assert h.status == STATUS_ABSTAINED and h.reason_codes == (handoff_mod.REASON_NO_LABEL,)


def test_an_edge_no_barrier_explains_is_unowned_and_abstains():
    segments, gaps, report = _scene()
    left = _left(report)
    h = _handoff(left, segments, (), swings=())                                 # the doorway chord withheld
    assert h.status == STATUS_ABSTAINED and handoff_mod.REASON_UNOWNED_EDGE in h.reason_codes


def test_the_handoff_does_not_depend_on_input_order():
    segments, gaps, report = _scene()
    left = _left(report)
    a = _handoff(left, segments, gaps)
    b = _handoff(left, list(reversed(segments)), tuple(reversed(gaps)))
    assert a == b


def test_an_owner_map_without_a_source_scope_owns_nothing():
    segments, gaps, report = _scene()
    h = _handoff(_left(report), segments, gaps, owner_binding=None)
    assert h.status == STATUS_ABSTAINED and h.reason_codes == (handoff_mod.REASON_OWNER_SCOPE_MISSING,)
    h = _handoff(_left(report), segments, gaps, owner_binding=replace(BIND, revision_id=""))
    assert h.status == STATUS_ABSTAINED and h.reason_codes == (handoff_mod.REASON_OWNER_SCOPE_MISSING,)


@pytest.mark.parametrize("field,value", [("revision_id", "rev-B"), ("viewport_id", "viewport-detail-3"),
                                         ("page_id", "page-8"), ("document_id", "doc-2")])
def test_an_owner_map_from_another_revision_or_viewport_abstains(field, value):
    segments, gaps, report = _scene()
    h = _handoff(_left(report), segments, gaps, owner_binding=replace(BIND, **{field: value}))
    assert h.status == STATUS_ABSTAINED and h.reason_codes == (handoff_mod.REASON_OWNER_SCOPE_MISMATCH,)
    assert h.topology_only and not h.room_authority_granted and not h.measurement_authorized


def test_an_edge_only_partly_owned_abstains():
    # A second primitive drafted exactly over the left wall's strokes: the edge is explained by both, so one owned
    # primitive does not make the whole edge owned.
    base = shell() + partition(door=(160.0, 184.0), width=0.37, stroke=GREY)
    overdraw = [{**s, "id": "overdraw." + s["id"].split(".")[1]} for s in base if s["id"].startswith("left.")]
    segments = base + overdraw
    ink, part, _ = build(segments, with_partition_report=True)
    report = derive_structural_room_regions(segments, ink, part, labels=LABELS)
    gaps = tuple(ink.opening_gaps) + tuple(part.opening_gaps)
    left = _left(report)
    assert any(i.startswith("overdraw.") for i in left.boundary_primitive_ids)
    owners = {k: v for k, v in _owners(segments).items() if not k.startswith("overdraw.")}
    h = _handoff(left, segments, gaps, wall_owner_of=owners)
    assert h.status == STATUS_ABSTAINED
    assert set(h.reason_codes) == {handoff_mod.REASON_PARTIAL_WALL_OWNER, handoff_mod.REASON_MISSING_WALL_OWNER}
    assert "W:left" not in h.bounding_wall_ids
    owned = {**owners, **{s["id"]: ("W:left",) for s in overdraw}}
    again = _handoff(left, segments, gaps, wall_owner_of=owned)
    assert again.status == STATUS_READY and "W:left" in again.bounding_wall_ids


def test_a_bare_string_owner_is_one_wall_not_its_characters():
    segments, gaps, report = _scene()
    owners = {k: v[0] for k, v in _owners(segments).items()}
    h = _handoff(_left(report), segments, gaps, wall_owner_of=owners)
    assert h.status == STATUS_READY and set(h.bounding_wall_ids) >= {"W:left", "W:top"}
    malformed = {k: (None, 7, " ") for k in owners}
    h = _handoff(_left(report), segments, gaps, wall_owner_of=malformed)
    assert h.status == STATUS_ABSTAINED and handoff_mod.REASON_MISSING_WALL_OWNER in h.reason_codes


def test_a_wall_missing_from_the_source_leaves_an_unowned_edge():
    segments, gaps, report = _scene()
    kept = [s for s in segments if not s["id"].startswith("top.")]
    h = _handoff(_left(report), kept, gaps)
    assert h.status == STATUS_ABSTAINED and handoff_mod.REASON_UNOWNED_EDGE in h.reason_codes
    assert "W:top" not in h.bounding_wall_ids


def _open_plan():
    segments = shell()
    ink, part, _ = build(segments, with_partition_report=True)
    labels = [_label("l1", "LIVING", 150, 195, 190, 205), _label("l2", "DINING", 300, 195, 340, 205)]
    report = derive_structural_room_regions(segments, ink, part, labels=labels)
    return segments, report.regions[0]


def test_an_open_section_is_one_parent_with_every_name_and_no_split():
    segments, region = _open_plan()
    h = room_boundary_handoff(region, segments=segments, binding=BIND, requested=BIND,
                              wall_owner_of=_owners(segments), owner_binding=BIND, expected_room_text="DINING")
    assert h.status == handoff_mod.STATUS_OPEN_SECTION
    assert h.room_label_texts == ("DINING", "LIVING")
    assert h.virtual_edge_ids == ()                                           # no partition or closure invented
    assert all(s.kind == KIND_PHYSICAL for s in h.segments)
    assert h.topology_only and not h.room_authority_granted and not h.measurement_authorized


def test_an_open_section_without_the_expected_name_abstains():
    segments, region = _open_plan()
    h = room_boundary_handoff(region, segments=segments, binding=BIND, requested=BIND,
                              wall_owner_of=_owners(segments), owner_binding=BIND, expected_room_text="KITCHEN")
    assert h.status == STATUS_ABSTAINED
    assert set(h.reason_codes) == {handoff_mod.REASON_MULTI_LABEL, handoff_mod.REASON_LABEL_MISMATCH}


@pytest.mark.parametrize("break_it", ["owner_scope", "missing_owner", "binding"])
def test_an_open_section_with_any_other_gap_abstains(break_it):
    segments, region = _open_plan()
    kw = dict(segments=segments, binding=BIND, requested=BIND, wall_owner_of=_owners(segments), owner_binding=BIND)
    if break_it == "owner_scope":
        kw["owner_binding"] = replace(BIND, viewport_id="viewport-detail-3")
    elif break_it == "missing_owner":
        kw["wall_owner_of"] = {k: v for k, v in _owners(segments).items() if not k.startswith("left")}
    else:
        kw["requested"] = replace(BIND, revision_id="rev-B")
    h = room_boundary_handoff(region, **kw)
    assert h.status == STATUS_ABSTAINED and handoff_mod.REASON_MULTI_LABEL in h.reason_codes
