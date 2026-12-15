"""Independent synthetic pricing expectations, not market estimates."""
import runpy
from pathlib import Path
from pb_material_stock_cut_review import MemberCut, plan_stock_cuts

fixture = runpy.run_path(str(Path(__file__).parent / "fixtures" / "synthetic_material_catalogue.py"))


def test_catalogue_stock_cut_total():
    cuts = [MemberCut(str(i), "90x45 MGP10 H2", 2397, "TEST-ONLY:cut")
            for i in range(4)]
    result = plan_stock_cuts(cuts, fixture["synthetic_stock_options"](), kerf_mm=3)
    assert result.complete
    assert len(result.allocations) == 2
    assert result.allocated_cost_cents == 4700
    assert all(a.offcut_mm == 0 for a in result.allocations)
    assert not result.commercial_projection_allowed


def test_catalogue_rates_have_explicit_test_provenance():
    rates = fixture["synthetic_trade_rates"]()
    assert len(rates) == 17
    assert len({r.rate_key for r in rates}) == 17
    assert all(r.currency == "AUD" and r.rate_key.startswith("TEST-ONLY:") for r in rates)
