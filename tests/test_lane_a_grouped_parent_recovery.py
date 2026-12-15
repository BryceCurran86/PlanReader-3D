"""Lane A recovery gates; execute only with consolidated release validation."""
from types import SimpleNamespace as NS

from pb_migration_contracts import EvidenceResolutionStatus as Status
from pb_live_canonical_room_composition import _needs_automatic_room_recovery
from pb_cursor_grouped_physical_room_closure_shadow import _select_grouped_review_parents


def _room(owner):
    return NS(polygon_pdf_pts=((0, 0), (4, 0), (4, 4), (0, 4)),
              area_page_pts2=16, bounding_wall_ids=(owner,))


def test_one_resolved_room_does_not_prevent_other_room_recovery():
    result = NS(status=Status.CORROBORATED, scope_complete=True,
                face_universe_complete=True, records=(_room("one"), _room("two")))
    assert _needs_automatic_room_recovery(result, {"one": "wall1"}, set())
    assert _needs_automatic_room_recovery(result, {"one": "wall1", "two": "wall2"}, {"two"})
    assert not _needs_automatic_room_recovery(result, {"one": "wall1", "two": "wall2"}, set())


def _owner(pid="parent", label="PREP", bounds=(0, 0, 1, 1)):
    return {"source_ring_id": pid, "physical_room_id": pid,
            "sections": ({"label": label, "label_bounds_pdf_pts": bounds},)}


def test_unresolved_connected_parent_cannot_be_restored_by_other_audit():
    row = _owner()
    accepted, rejected = _select_grouped_review_parents((), (row,), (row,))
    assert accepted == [] and rejected == ("parent",)


def test_duplicate_parent_agrees_or_abstains():
    row = _owner()
    accepted, rejected = _select_grouped_review_parents((row,), (dict(row),), ())
    assert accepted == [row] and not rejected
    for conflict in (_owner(label="OTHER"), dict(row, physical_room_id="foreign")):
        accepted, rejected = _select_grouped_review_parents((row,), (conflict,), ())
        assert not accepted and rejected == ("parent",)


def test_unresolved_wall_alias_does_not_complete_other_room():
    from pb_live_canonical_room_composition import _resolved_wall_mapping
    mapping = {"one": "same-wall", "alias": "same-wall", "other": "other-wall", "bad": 123}
    assert _resolved_wall_mapping(mapping, {"one"}) == {"other": "other-wall"}
    result = NS(status=Status.CORROBORATED, scope_complete=True,
                face_universe_complete=True, records=(_room("alias"),))
    assert _needs_automatic_room_recovery(result, mapping, {"one"})
