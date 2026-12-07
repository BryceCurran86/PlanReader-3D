"""Checking group membership first gives the same conflicting pairs as classifying every pair first."""

import random

from pb_opening_host_binding_authority import _source_same_group_distinct_pair_conflicts
from pb_physical_wall_identity import PhysicalEquivalenceClass, PhysicalWallEquivalenceResolution


def _classify_every_pair(equivalence):
    """The previous order of the same two conditions, kept as the reference."""
    groups_by_member = {}
    for index, group in enumerate(equivalence.equivalence_groups):
        for wall_id in group:
            groups_by_member.setdefault(str(wall_id), set()).add(index)
    result = set()
    for left, right, raw in equivalence.pair_classifications:
        try:
            classification = PhysicalEquivalenceClass(raw)
        except (TypeError, ValueError):
            classification = PhysicalEquivalenceClass.AMBIGUOUS_PHYSICAL_EQUIVALENCE
        if classification is PhysicalEquivalenceClass.SAME_PHYSICAL_WALL:
            continue
        a, b = str(left), str(right)
        if groups_by_member.get(a, set()) & groups_by_member.get(b, set()):
            result.add(tuple(sorted((a, b))))
    return frozenset(result)


def _equivalence(groups, pairs):
    return PhysicalWallEquivalenceResolution(
        scope_viewport_id="v", representative_wall_ids=(), abstained_wall_ids=(),
        equivalence_groups=groups, ambiguous_wall_ids=(), same_wall_ids=(),
        pair_classifications=pairs, blocking_reasons_by_wall_id={},
    )


def test_same_conflicts_as_classifying_every_pair():
    rng = random.Random(20261126)
    classes = [member.value for member in PhysicalEquivalenceClass] + ["not-a-class", "", None]
    conflicts = 0
    for _ in range(400):
        walls = [f"w{i}" for i in range(rng.randint(2, 14))]
        groups = tuple(  # groups may overlap, hold one member, or name a wall that has no pair
            tuple(rng.sample(walls, rng.randint(1, min(5, len(walls))))) for _ in range(rng.randint(0, 4))
        )
        pairs = tuple(
            (a, b, rng.choice(classes))
            for a, b in (rng.sample(walls, 2) for _ in range(rng.randint(0, 40)))
        )
        equivalence = _equivalence(groups, pairs)
        expected = _classify_every_pair(equivalence)
        assert _source_same_group_distinct_pair_conflicts(equivalence) == expected
        conflicts += len(expected)
    assert conflicts > 200  # the cases really contain conflicts


def test_reversed_and_malformed_pairs_inside_one_group_conflict():
    groups = (("a", "b", "c"),)
    pairs = (("b", "a", PhysicalEquivalenceClass.DISTINCT_PHYSICAL_WALLS.value),
             ("a", "c", "broken"),
             ("b", "c", PhysicalEquivalenceClass.SAME_PHYSICAL_WALL.value),
             ("a", "z", PhysicalEquivalenceClass.DISTINCT_PHYSICAL_WALLS.value))
    assert _source_same_group_distinct_pair_conflicts(_equivalence(groups, pairs)) == {("a", "b"), ("a", "c")}
    assert _source_same_group_distinct_pair_conflicts(_equivalence((), pairs)) == frozenset()


def test_indexed_group_conflicts_match_full_scan():
    from pb_opening_host_binding_authority import _unsafe_original_lineage_group_members, _inconsistent_source_group_members
    rng = random.Random(753)
    for _ in range(250):
        walls = [str(i) for i in range(30)]
        groups = tuple(tuple(rng.sample(walls, 4)) for _ in range(10))
        pairs = tuple((a,b,rng.choice(["bad", *[c.value for c in PhysicalEquivalenceClass]]))
                      for a,b in (rng.sample(walls,2) for _ in range(90)))
        eq = _equivalence(groups,pairs)
        conflicts = _classify_every_pair(eq)
        expected = set(_inconsistent_source_group_members(eq))
        for g in groups:
            if any(a in g and b in g for a,b in conflicts):
                expected.update(g)
        assert _unsafe_original_lineage_group_members(eq) == expected


def test_empty_host_roles_do_not_scan_equivalence(monkeypatch):
    import pb_opening_host_binding_authority as host
    def forbidden(*args, **kwargs):
        raise AssertionError("unnecessary full equivalence scan")
    monkeypatch.setattr(host, "_pair_lookup", forbidden)
    eq = _equivalence((), ())
    result = host._resolve_host_bands((), None, eq)
    assert result.status is host.EvidenceResolutionStatus.CORROBORATED
    assert result.bands == ()
    assert host._normalize_role_candidates((), eq, 0.5) == (host.EvidenceResolutionStatus.CORROBORATED, (), ())
