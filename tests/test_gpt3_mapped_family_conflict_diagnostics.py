from types import SimpleNamespace
import pytest

from tools.gpt3_signed_v2_family_trade_integrity import (
    mapped_family_conflicts,
    require_signed_v2_family_trade_integrity,
)


@pytest.mark.parametrize("typed", [False, True])
def test_reports_every_wrong_family_without_reclassifying(typed):
    items = [
        dict(item_id=i, denominator_eligible=True, trade_category="tiling")
        for i in ("a", "b", "c")
    ]
    quantities = [
        dict(object_identity_refs=[i], family="floor_area", unit="m2")
        for i in ("a", "b")
    ]
    quantities.append(dict(object_identity_refs=["c"], family="floor_finish_area", unit="m2"))
    bindings = [
        dict(benchmark_item_id=i, production_object_identity_refs=[i],
             production_family="floor_finish_area")
        for i in ("a", "b", "c")
    ]
    if typed:
        items, quantities, bindings = (
            [SimpleNamespace(**row) for row in rows]
            for rows in (items, quantities, bindings)
        )
    inputs = dict(verified_items=items, sealed_quantities=quantities,
                  identity_bindings=bindings)
    result = mapped_family_conflicts(**inputs)
    assert [row["benchmark_item_id"] for row in result] == ["a", "b"]
    assert all(row["required_family"] == "floor_finish_area" and
               row["present_families"] == ("floor_area",) for row in result)
    with pytest.raises(ValueError, match="explicit original production family"):
        require_signed_v2_family_trade_integrity(**inputs)


def test_missing_and_independent_other_family_do_not_create_false_conflict():
    items = [dict(item_id="a", denominator_eligible=True, trade_category="tiling")]
    binding = dict(benchmark_item_id="a", production_object_identity_refs=["floor"],
                   production_family="floor_finish_area")
    plain = dict(object_identity_refs=["floor"], family="floor_area")
    finish = dict(object_identity_refs=["floor"], family="floor_finish_area")
    for quantities in ([], [plain, finish]):
        assert mapped_family_conflicts(
            verified_items=items, sealed_quantities=quantities,
            identity_bindings=[binding]) == ()
