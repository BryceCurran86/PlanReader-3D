import pytest
from pb_material_stock_cut_review import MemberCut, StockOption
from pb_structural_schedule_material_review import ScheduledMember, review_structural_schedule


def test_host_census_and_cost():
    m = ScheduledMember(MemberCut("L1", "LVL", 1800, "schedule:L1"),
                        "lintel", "door1", "S01", "plan:door1")
    stock = StockOption("LVL", 2400, 4500, "supplier:1", "AUD")
    r = review_structural_schedule([m], [("lintel", "door1"), ("truss_member", "T1"),
                                        ("reinforcement", "slab1")], [stock], kerf_mm=3)
    assert r.missing_hosts == ("reinforcement:slab1", "truss_member:T1")
    assert not r.complete
    assert not r.commercial_projection_allowed
    assert r.procurement.allocated_cost_cents == 4500
    with pytest.raises(ValueError):
        review_structural_schedule([m], [], [stock], kerf_mm=3)


def test_no_invented_schedule():
    r = review_structural_schedule([], [("lintel", "door2")], [], kerf_mm=0)
    assert r.missing_hosts == ("lintel:door2",)
    assert not r.complete
    assert not r.procurement.allocations
