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


def test_project_replay_coverage_and_independent_price():
    from dataclasses import asdict
    import pytest
    from pb_cross_trade_geometry_reuse import DerivedTradeQuantity
    from pb_builder_edition_architecture import canonical_quantity_id
    from tools.structural_project_pricing_replay import replay_project
    q = DerivedTradeQuantity(trade_scope="painting", section="Internal",
        element="Wall paint", location="Demo", substrate="plasterboard",
        quantity=100, unit="m²", host_object_id="wall-demo",
        host_object_type="WALL", derivation_formula="net_wall_area",
        host_evidence_ids=("fixture-host",), spec_evidence_ids=("fixture-spec",))
    qid = canonical_quantity_id(q)
    rates = fixture["synthetic_trade_rates"]()
    rows = [asdict(q)]
    bindings = {qid:"TEST-ONLY:paint_internal_wall"}
    result = replay_project(rows,bindings,rates,expected_quantity_ids=[qid])
    assert result["replay_complete"]
    # 450 material + 22.50 waste + 1200 labour; 10% overhead, 20% gross margin.
    assert result["result"]["direct_cost_total"] == 1672.5
    assert result["result"]["overhead_total"] == 167.25
    assert result["result"]["sell_price_total"] == 2299.69
    assert not replay_project(rows,bindings,rates)["replay_complete"]
    assert not replay_project(rows,{},rates,expected_quantity_ids=[qid])["replay_complete"]
    missing = replay_project(rows,bindings,rates,expected_quantity_ids=[qid,"missing"])
    assert missing["missing_expected_ids"] == ["missing"]
    assert not missing["replay_complete"]
    with pytest.raises(ValueError):
        replay_project(rows+rows,bindings,rates,expected_quantity_ids=[qid])
