"""Regression coverage for review-only procurement."""
import pytest
from pb_material_stock_cut_review import MemberCut, StockOption, plan_stock_cuts


def member(i, length, material="90x45-MGP10"):
    return MemberCut(i, material, length, "schedule:" + i)


def stock(length, cents, material="90x45-MGP10", currency="AUD"):
    return StockOption(material, length, cents, "supplier:" + str(length), currency)


def test_offcut_kerf_and_cost():
    result = plan_stock_cuts([member("a", 2400), member("b", 2400)],
                             [stock(4806, 2000)], kerf_mm=3)
    assert result.complete
    assert len(result.allocations) == 1
    assert result.allocations[0].offcut_mm == 0
    assert result.allocated_cost_cents == 2000
    assert not result.commercial_projection_allowed


def test_material_and_oversize_unresolved():
    result = plan_stock_cuts([member("a", 6000), member("b", 1000, "LVL"),
                              member("c", 1000)], [stock(4800, 1000)], kerf_mm=3)
    assert {c.member_id for c in result.unresolved} == {"a", "b"}
    assert not result.complete
    assert result.allocated_cost_cents == 1000


def test_reject_duplicate_and_mixed_currency():
    with pytest.raises(ValueError):
        plan_stock_cuts([member("a", 100), member("a", 100)], [], kerf_mm=0)
    with pytest.raises(ValueError):
        plan_stock_cuts([], [stock(1000, 100), stock(1000, 100, currency="USD")], kerf_mm=0)


def test_deterministic_conservation():
    members = [member(str(i), n) for i, n in enumerate([1000, 2400, 800, 1200])]
    opts = [stock(3000, 1800), stock(4800, 2500)]
    result = plan_stock_cuts(members, opts, kerf_mm=3)
    assert result == plan_stock_cuts(reversed(members), reversed(opts), kerf_mm=3)
    assert result.complete
    assert sorted(c.member_id for a in result.allocations for c in a.cuts) == sorted(c.member_id for c in members)
    for a in result.allocations:
        assert a.offcut_mm >= 0
        assert a.stock.length_mm == a.offcut_mm + sum(c.length_mm + 3 for c in a.cuts)


def test_invalid_inputs():
    with pytest.raises(ValueError):
        member("a", True)
    with pytest.raises(ValueError):
        plan_stock_cuts([], [], kerf_mm=-1)
    with pytest.raises(ValueError):
        stock(1000, 0)
