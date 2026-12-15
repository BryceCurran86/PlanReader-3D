"""Synthetic AUD prices for isolated formula testing; never production defaults."""
from pb_material_stock_cut_review import StockOption

# Deliberately illustrative ex-tax costs, not supplier quotes.
TRADE_RATES = (
    ("paint_internal_wall", "m²", 4.50, 12.00),
    ("paint_ceiling", "m²", 4.00, 11.00),
    ("plasterboard_wall", "m²", 13.00, 20.00),
    ("carpet", "m²", 32.00, 18.00),
    ("vinyl", "m²", 38.00, 22.00),
    ("floor_tile", "m²", 35.00, 55.00),
    ("wall_tile", "m²", 40.00, 65.00),
    ("roof_sheet", "m²", 32.00, 28.00),
    ("gable_cladding", "m²", 35.00, 42.00),
    ("fascia", "lm", 18.00, 16.00),
    ("gutter", "lm", 22.00, 18.00),
    ("soffit", "m²", 22.00, 28.00),
    ("concrete", "m³", 300.00, 85.00),
    ("reinforcement", "kg", 2.00, 1.20),
    ("door_install", "No.", 220.00, 150.00),
    ("window_install", "No.", 450.00, 180.00),
    ("roof_truss_assembly", "No.", 240.00, 80.00),
)

STOCK = (
    ("90x45 MGP10 H2", 2400, 1200),
    ("90x45 MGP10 H2", 3600, 1800),
    ("90x45 MGP10 H2", 4800, 2350),
    ("70x35 MGP10 H2", 2400, 900),
    ("70x35 MGP10 H2", 4800, 1700),
    ("300x45 LVL E14", 3600, 7200),
    ("300x45 LVL E14", 4800, 9600),
    ("N12 REBAR", 6000, 1450),
    ("N16 REBAR", 6000, 2450),
)


def synthetic_stock_options():
    return tuple(StockOption(key, length, cents, f"TEST-ONLY:{i}", "AUD")
                 for i, (key, length, cents) in enumerate(STOCK))


def synthetic_trade_rates():
    from pb_builder_edition_architecture import CanonicalCompanyRate
    return tuple(CanonicalCompanyRate(rate_key="TEST-ONLY:" + key, unit=unit,
                     currency="AUD", material_cost_per_unit=material,
                     labour_cost_per_unit=labour, material_waste_pct=5,
                     overhead_pct=10, gross_margin_pct=20,
                     evidence_ids=("TEST-ONLY:synthetic-fixture:" + key,))
                 for key, unit, material, labour in TRADE_RATES)
