import pytest

from pb_layered_wall_doorway_room_ring_shadow import (
    _source_wall_ink_candidate_drawings,
    structural_native_primitive_count,
)


@pytest.mark.parametrize("layer", ["A-EQUIPMENT", "A-FURN", "Furniture", "M_EQPM"])
@pytest.mark.parametrize("filled", [True, False])
def test_explicit_equipment_ink_is_not_a_structural_boundary(layer, filled):
    equipment = {"layer": layer, "fill": (0, 0, 0) if filled else None,
                 "color": (0, 0, 0), "items": (("re", None),)}
    wall = {"layer": "Wall", "fill": (0, 0, 0), "color": None,
            "items": (("re", None),)}
    rows = (equipment, wall)
    selected, supported, _ = _source_wall_ink_candidate_drawings(rows)
    assert len(selected) == len(rows)
    assert not selected[0]["items"]
    assert selected[1] is wall
    assert supported == 1
    assert structural_native_primitive_count(rows) == 1
    assert structural_native_primitive_count(selected) == 1
    assert rows[0]["items"]


def test_anonymous_dark_fill_remains_a_candidate():
    row = {"layer": "", "fill": (0, 0, 0), "color": None,
           "items": (("re", None),)}
    selected, supported, _ = _source_wall_ink_candidate_drawings((row,))
    assert selected[0] is row
    assert supported == 1
