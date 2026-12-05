"""Continuity receipts between two pinned W4 runs of one source never relabel and fail closed.

Synthetic records only (no job names, coordinates or expected values from any plan).
"""
from __future__ import annotations

from types import SimpleNamespace

import pytest

import pb_physical_wall_identity_continuity as C

PIN = C.W4RunPin("doc", "sha", "rev", "snap", "wall-source:page-1")


def _wall(wid, lineage, points, *, nodes=None, edges=None, role="exterior", curved=False, viewport="vp", level=None):
    nodes = nodes or (f"n:{points[0]}", f"n:{points[-1]}")
    edges = edges if edges is not None else (tuple(lineage),)
    return SimpleNamespace(
        wall_candidate_id=wid,
        wall_candidate=SimpleNamespace(viewport_id=viewport, level_id=level, representation="double_line",
                                       interior_exterior=role, is_curved=curved, centerline_pts=tuple(points),
                                       end_node_ids=nodes),
        physical_identity=SimpleNamespace(source_primitive_ids=tuple(lineage)),
        source_edge_fragments=tuple(SimpleNamespace(source_primitive_ids=tuple(e)) for e in edges))


def _corner(prefix, dx=0.0, dy=0.0, reverse=False, **kw):
    """Two walls meeting at one shared node; the first is the wall under test."""
    a = ((0.0 + dx, 0.0 + dy), (100.0 + dx, 0.0 + dy))
    if reverse:
        a = tuple(reversed(a))
    shared = "corner"
    first = _wall(f"{prefix}-a", ("p1", "p2"), a,
                  nodes=(("end", shared) if not reverse else (shared, "end")), **kw)
    second = _wall(f"{prefix}-b", ("p3",), ((100.0, 0.0), (100.0, 80.0)), nodes=(shared, "far"))
    return [first, second]


def _receipt(base, head, **kw):
    receipts = C.prove_wall_identity_continuity(PIN, base, kw.pop("head_pin", PIN), head, **kw)
    assert len(receipts) >= 1
    return receipts[0]


def test_a_sub_snap_shift_with_identical_lineage_and_connectivity_is_proven():
    base = _corner("old")
    head = [_wall("new-a", ("p1", "p2"), ((0.05, 0.0), (100.05, 0.0)), nodes=("end", "corner")), base[1]]
    receipt = _receipt(base, head)
    assert receipt.proven and receipt.head_wall_id == "new-a"
    assert receipt.max_point_displacement_pt == pytest.approx(0.05)
    assert receipt.quantity_parity_proven is False  # identity evidence only, never a quantity proof


def test_a_canonically_reversed_path_is_proven_with_its_ends_swapped():
    base = _corner("old")
    head = [_wall("new-a", ("p1", "p2"), ((100.0, 0.0), (0.0, 0.0)), nodes=("corner", "end")), base[1]]
    receipt = _receipt(base, head)
    assert receipt.proven and receipt.reversed_path


def test_unchanged_ids_get_no_receipt_and_nothing_is_relabelled():
    base = _corner("same")
    assert C.prove_wall_identity_continuity(PIN, base, PIN, list(base)) == ()


@pytest.mark.parametrize("field", ["document_id", "source_sha256", "revision_id", "snapshot_id", "decision_scope_id"])
def test_a_changed_source_or_scope_pin_abstains_every_wall(field):
    base = _corner("old")
    head = [_wall("new-a", ("p1", "p2"), ((0.0, 0.0), (100.0, 0.0)), nodes=("end", "corner")), base[1]]
    other = C.W4RunPin(**{**PIN.__dict__, field: "changed"})
    receipt = _receipt(base, head, head_pin=other)
    assert not receipt.proven and receipt.reason_codes == (C.PINNED_SOURCE_CHANGED,)


def test_displacement_beyond_the_snap_tolerance_is_not_proven():
    base = _corner("old")
    head = [_wall("new-a", ("p1", "p2"), ((3.0, 0.0), (103.0, 0.0)), nodes=("end", "corner")), base[1]]
    assert _receipt(base, head).reason_codes == (C.DISPLACEMENT_EXCEEDS_SNAP,)


def test_a_split_wall_is_not_proven():
    base = _corner("old")
    head = [_wall("new-a", ("p1", "p2"), ((0.0, 0.0), (50.0, 0.0), (100.0, 0.0)), nodes=("end", "corner"),
                  edges=(("p1",), ("p2",))), base[1]]
    assert _receipt(base, head).reason_codes == (C.SPLIT_OR_JOIN,)


def test_an_extra_path_point_is_a_topology_change():
    base = _corner("old")
    head = [_wall("new-a", ("p1", "p2"), ((0.0, 0.0), (50.0, 0.0), (100.0, 0.0)), nodes=("end", "corner")),
            base[1]]
    assert _receipt(base, head).reason_codes == (C.PATH_TOPOLOGY_CHANGED,)


def test_lineage_absent_in_the_head_run_is_not_proven():
    base = _corner("old")
    head = [_wall("new-a", ("p1",), ((0.0, 0.0), (100.0, 0.0)), nodes=("end", "corner")), base[1]]
    assert _receipt(base, head).reason_codes == (C.LINEAGE_ABSENT,)


def test_duplicate_lineage_on_either_side_is_ambiguous():
    base = _corner("old")
    twin = _wall("new-twin", ("p1", "p2"), ((0.0, 10.0), (100.0, 10.0)))
    head = [_wall("new-a", ("p1", "p2"), ((0.0, 0.0), (100.0, 0.0)), nodes=("end", "corner")), twin, base[1]]
    assert _receipt(base, head).reason_codes == (C.LINEAGE_NOT_UNIQUE,)
    base_twin = base + [_wall("old-twin", ("p1", "p2"), ((0.0, 10.0), (100.0, 10.0)))]
    head = [_wall("new-a", ("p1", "p2"), ((0.0, 0.0), (100.0, 0.0)), nodes=("end", "corner")), base[1]]
    assert all(r.reason_codes == (C.LINEAGE_NOT_UNIQUE,)
               for r in C.prove_wall_identity_continuity(PIN, base_twin, PIN, head))


@pytest.mark.parametrize("change", [{"role": "interior"}, {"curved": True}, {"viewport": "vp2"}, {"level": "L2"}])
def test_a_changed_role_is_not_proven(change):
    base = _corner("old")
    head = [_wall("new-a", ("p1", "p2"), ((0.0, 0.0), (100.0, 0.0)), nodes=("end", "corner"), **change), base[1]]
    assert _receipt(base, head).reason_codes == (C.ROLE_CHANGED,)


def test_changed_end_connectivity_is_not_proven():
    base = _corner("old")
    detached = _wall("old-b2", ("p3",), ((100.0, 0.0), (100.0, 80.0)), nodes=("elsewhere", "far"))
    head = [_wall("new-a", ("p1", "p2"), ((0.0, 0.0), (100.0, 0.0)), nodes=("end", "corner")), detached]
    assert _receipt(base, head).reason_codes == (C.CONNECTIVITY_CHANGED,)


def test_a_new_id_that_names_another_old_wall_is_not_a_rekey():
    base = _corner("old")
    head = [_wall("old-b", ("p1", "p2"), ((0.0, 0.0), (100.0, 0.0)), nodes=("end", "corner"))]
    receipt = next(r for r in C.prove_wall_identity_continuity(PIN, base, PIN, head) if r.base_wall_id == "old-a")
    assert receipt.reason_codes == (C.HEAD_ID_REUSES_BASE_ID,)


def test_host_classification_proven_rekey_transfer_gain_loss():
    base = _corner("old") + [_wall("old-glass", ("g1",), ((0.0, 20.0), (100.0, 20.0)))]
    head = [_wall("new-a", ("p1", "p2"), ((0.05, 0.0), (100.05, 0.0)), nodes=("end", "corner")), base[1],
            _wall("new-glassy", ("g1", "p9"), ((0.0, 20.0), (100.0, 20.0)))]
    receipts = C.prove_wall_identity_continuity(PIN, base, PIN, head)
    hosts = C.classify_host_binding_continuity(
        {"o1": ("old-a",), "o2": ("old-b",), "o3": ("old-a",), "o4": None, "o5": ("old-b",),
         "o6": ("old-a", "old-b")},
        {"o1": ("new-a",), "o2": ("old-b",), "o3": ("new-glassy",), "o4": ("old-b",), "o5": (),
         "o6": ("new-a", "old-b")},
        receipts, base, head)
    kinds = {h.opening_id: h.classification for h in hosts}
    assert kinds == {"o1": C.HOST_REKEY_PROVEN, "o2": C.HOST_UNCHANGED, "o3": C.HOST_TRANSFERRED,
                     "o4": C.HOST_GAINED, "o5": C.HOST_LOST, "o6": C.HOST_REKEY_PROVEN}


def test_a_host_moving_to_an_unproven_wall_is_an_unproven_rekey():
    base = _corner("old")
    head = [_wall("new-a", ("p1", "p2"), ((9.0, 0.0), (109.0, 0.0)), nodes=("end", "corner")), base[1]]
    receipts = C.prove_wall_identity_continuity(PIN, base, PIN, head)
    hosts = C.classify_host_binding_continuity({"o": ("old-a",)}, {"o": ("new-a",)}, receipts, base, head)
    assert hosts[0].classification == C.HOST_REKEY_UNPROVEN


def test_a_host_member_set_that_gains_or_loses_a_wall_is_never_a_proven_rekey():
    base = _corner("old")
    head = [_wall("new-a", ("p1", "p2"), ((0.05, 0.0), (100.05, 0.0)), nodes=("end", "corner")), base[1]]
    receipts = C.prove_wall_identity_continuity(PIN, base, PIN, head)
    hosts = C.classify_host_binding_continuity({"o": ("old-a",), "q": ("old-a", "old-b")},
                                               {"o": ("new-a", "old-b"), "q": ("new-a",)}, receipts, base, head)
    kinds = {h.opening_id: h.classification for h in hosts}
    # Gaining another wall's ink is a transfer; losing a member leaves the rekey unproven.
    assert kinds == {"o": C.HOST_TRANSFERRED, "q": C.HOST_REKEY_UNPROVEN}


def test_identical_primitives_regrouped_into_other_walls_are_reported_and_stay_unproven():
    base = [_wall("old-x", ("p1",), ((0.0, 0.0), (50.0, 0.0))), _wall("old-y", ("p2",), ((50.0, 0.0), (100.0, 0.0)))]
    head = [_wall("new-xy", ("p1", "p2"), ((0.0, 0.0), (100.0, 0.0)))]
    receipts = C.prove_wall_identity_continuity(PIN, base, PIN, head)
    hosts = C.classify_host_binding_continuity({"o": ("old-x", "old-y")}, {"o": ("new-xy",)}, receipts, base, head)
    assert hosts[0].classification == C.HOST_REGROUPED


def test_a_primitive_shared_by_several_old_walls_is_not_a_transfer_when_the_host_already_had_it():
    base = [_wall("old-x", ("p1", "s"), ((0.0, 0.0), (50.0, 0.0))), _wall("old-z", ("s", "p9"), ((0.0, 9.0), (9.0, 9.0)))]
    head = [_wall("new-x", ("p1", "s"), ((0.0, 0.0), (50.0, 0.0)), nodes=("q", "r")), base[1]]
    receipts = C.prove_wall_identity_continuity(PIN, base, PIN, head)
    hosts = C.classify_host_binding_continuity({"o": ("old-x",)}, {"o": ("new-x",)}, receipts, base, head)
    assert hosts[0].classification != C.HOST_TRANSFERRED
