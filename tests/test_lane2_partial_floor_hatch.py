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


def _l_room():
    return chain.ChainRoom(
        chain.STATUS_RESOLVED, "printed_chain_l_shape_bounded_by_walls",
        "[FLAT CEILING]", (2, 2, 3, 3), (0, 0, 30, 30),
        3000, 3000, Decimal("7"), wall_pt=1,
        parts=((0, 0, 30, 20), (0, 20, 10, 30)))


def _grid(bounds, pitch):
    return chain.FinishGridWitness(pitch, 0, ((0, pitch, 2*pitch), (0, pitch, 2*pitch)), bounds)


def test_competing_grids_cannot_be_treated_as_no_floor_pattern(monkeypatch):
    def competing(page, words, bounds, pt, **kwargs):
        if bounds[2] - bounds[0] < 20:
            return None
        return chain.FinishGridConflict((_grid(bounds, 6), _grid(bounds, 12)))
    monkeypatch.setattr(chain, "_finish_grid_witness", competing)
    result = chain.room_pattern_finish(object(), [], _l_room())
    assert result[0] == "" and len(result[1]) == 2
    assert _floor_choice(((), (("R", ("VINYL",)),), result))[0] is None


def test_independently_labelled_conflicting_bay_grid_vetoes_primary_material(monkeypatch):
    labels = [(x, 100, x+2, 102, code, i, 0, 0) for i, (x, code) in
              enumerate(((100, "TILES"), (200, "TILES"), (300, "VINYL")))]

    def witness(page, words, bounds, pt, *, anchor=None):
        if anchor is None:
            return _grid(bounds, 12 if bounds[2] - bounds[0] > 20 else 6)
        return _grid(bounds, 12 if anchor[0] < 250 else 6)

    monkeypatch.setattr(chain, "_finish_grid_witness", witness)
    assert chain.room_pattern_finish(object(), labels[:2], _l_room())[0] == "TILES"
    result = chain.room_pattern_finish(object(), labels, _l_room())
    assert result[0] == "" and {ref[0] for ref in result[2]} == {"TILES", "VINYL"}
    assert _floor_choice(((), (("R", ("VINYL",)),), result))[0] is None
