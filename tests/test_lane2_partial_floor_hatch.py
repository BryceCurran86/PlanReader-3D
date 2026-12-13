"""Coding-phase regressions: do not run before consolidated validation."""
from decimal import Decimal

import pytest
import pb_source_chain_bounded_room_shadow as chain
from pb_chain_room_ceiling_publication import _floor_choice


@pytest.mark.parametrize("which", ["large", "bay"])
def test_partial_l_hatch_never_falls_back_to_neighbour_finish(monkeypatch, which):
    # Geometry is synthetic, not a job-specific detector input. Both L parts
    # must independently supply grid evidence; neither may be skipped because
    # the earlier part had no witness.
    room = chain.ChainRoom(
        chain.STATUS_RESOLVED, "printed_chain_l_shape_bounded_by_walls",
        "[FLAT CEILING]", (2, 2, 3, 3), (0, 0, 30, 30),
        3000, 3000, Decimal("7"), wall_pt=1,
        parts=((0, 0, 30, 20), (0, 20, 10, 30)))
    calls = []
    def witness(page, words, bounds, pt, **kwargs):
        calls.append(bounds)
        is_large = (bounds[2] - bounds[0]) > 20
        if is_large != (which == "large"):
            return None
        return chain.FinishGridWitness(10, 0, ((0, 10, 20), (0, 10, 20)), bounds)
    monkeypatch.setattr(chain, "_finish_grid_witness", witness)
    result = chain.room_pattern_finish(object(), [], room)
    assert len(calls) == 2
    assert result is not None and result[0] == "" and len(result[1]) == 1
    assert _floor_choice(((), (("R", ("VINYL",)),), result))[0] is None
