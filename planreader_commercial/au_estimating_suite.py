"""AU NCC 2022 Compliance Summary, Supplier Purchase Orders, Regional Tax & Pricing Waterfall (C41–C45)."""
from __future__ import annotations

import math
from decimal import Decimal, ROUND_HALF_UP
from typing import Any


REGIONAL_TAX_PROFILES: dict[str, dict[str, Any]] = {
    "AU": {"country": "Australia", "currency": "AUD", "symbol": "$", "tax_name": "GST", "tax_pct": 10.0},
    "NZ": {"country": "New Zealand", "currency": "NZD", "symbol": "$", "tax_name": "GST", "tax_pct": 15.0},
    "UK": {"country": "United Kingdom", "currency": "GBP", "symbol": "£", "tax_name": "VAT", "tax_pct": 20.0},
    "US": {"country": "United States", "currency": "USD", "symbol": "$", "tax_name": "Sales Tax", "tax_pct": 0.0},
}

# NCC 2022 Vol 2 minimum total ceiling R-value by Australian climate zone (1..8)
_AU_CEILING_R_VALUE: dict[int, float] = {
    1: 3.7, 2: 4.1, 3: 4.1, 4: 4.6, 5: 4.1, 6: 5.1, 7: 5.1, 8: 6.3,
}


def _cents(v: float | int | Decimal) -> int:
    d = Decimal(str(v)).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
    return int((d * 100).to_integral_value(rounding=ROUND_HALF_UP))


def evaluate_ncc2022_residential_compliance(
    *,
    conditioned_floor_m2: float,
    total_glazing_m2: float,
    wet_area_floor_m2: float,
    bedrooms_count: int,
    storeys: int = 1,
    climate_zone: int = 2,
) -> dict[str, Any]:
    """Generate NCC 2022 / NatHERS / AS 3740 residential compliance summary from authenticated geometry (C41)."""
    zone = max(1, min(8, int(climate_zone)))
    floor_m2 = max(0.0, float(conditioned_floor_m2))
    glazing_m2 = max(0.0, float(total_glazing_m2))
    glazing_ratio_pct = round((glazing_m2 / floor_m2) * 100.0, 2) if floor_m2 > 0 else 0.0
    # NCC 2022 DTS glazing guidance: <= 25% generally passes standard DTS; > 25% flags NatHERS / double glazing check
    glazing_status = "pass_dts" if glazing_ratio_pct <= 25.0 else "nathers_energy_check_required"
    # NCC 2022 Part 9.5 / AS 3786: interconnected photoelectric smoke alarms in every bedroom + hallway per storey
    smoke_alarms_min = max(1, int(bedrooms_count) + max(1, int(storeys)))
    return {
        "standard": "NCC 2022 Volume Two (Class 1a)",
        "climate_zone": zone,
        "conditioned_floor_m2": round(floor_m2, 2),
        "total_glazing_m2": round(glazing_m2, 2),
        "glazing_to_floor_pct": glazing_ratio_pct,
        "glazing_status": glazing_status,
        "min_ceiling_insulation_r": _AU_CEILING_R_VALUE[zone],
        "wet_area_waterproofing_as3740_m2": round(max(0.0, float(wet_area_floor_m2)), 2),
        "interconnected_smoke_alarms_min": smoke_alarms_min,
    }


def generate_au_material_purchase_orders(
    *,
    net_wall_plaster_m2: float = 0.0,
    net_ceiling_plaster_m2: float = 0.0,
    paint_surface_m2: float = 0.0,
    tile_surface_m2: float = 0.0,
    slab_concrete_m3: float = 0.0,
    wall_plate_linear_m: float = 0.0,
) -> dict[str, Any]:
    """Convert net authenticated quantities into AU supplier-pack Purchase Orders with standard wastage (C42)."""
    items: list[dict[str, Any]] = []
    # Plasterboard: 2400 x 1200 mm = 2.88 m² per sheet, 10% wastage
    if net_wall_plaster_m2 > 0:
        sheets = math.ceil((net_wall_plaster_m2 * 1.10) / 2.88)
        items.append({"supplier_category": "Plasterboard", "item": "10mm Standard Plasterboard 2400x1200", "net_qty": round(net_wall_plaster_m2, 2), "wastage_pct": 10, "order_qty": sheets, "order_unit": "sheets"})
    if net_ceiling_plaster_m2 > 0:
        sheets = math.ceil((net_ceiling_plaster_m2 * 1.10) / 2.88)
        items.append({"supplier_category": "Plasterboard", "item": "10mm Unispan Ceiling Board 2400x1200", "net_qty": round(net_ceiling_plaster_m2, 2), "wastage_pct": 10, "order_qty": sheets, "order_unit": "sheets"})
    # Paint: 16 m²/L, 3 coats (1 sealer + 2 topcoats), 15L trade pails
    if paint_surface_m2 > 0:
        litres = (paint_surface_m2 * 3.0) / 16.0
        pails = math.ceil(litres / 15.0)
        items.append({"supplier_category": "Paint", "item": "Low-Sheen Acrylic Trade Pail (15L)", "net_qty": round(paint_surface_m2, 2), "wastage_pct": 5, "order_qty": pails, "order_unit": "15L pails"})
    # Tiles: 10% cutting wastage, 1.44 m²/box
    if tile_surface_m2 > 0:
        boxes = math.ceil((tile_surface_m2 * 1.10) / 1.44)
        items.append({"supplier_category": "Tiles", "item": "600x600 Porcelain Floor/Wall Tile Box (1.44 m²)", "net_qty": round(tile_surface_m2, 2), "wastage_pct": 10, "order_qty": boxes, "order_unit": "boxes"})
    # Ready-mix Concrete: 0.2 m³ truck delivery increments, 5% wastage
    if slab_concrete_m3 > 0:
        ordered_m3 = round(math.ceil((slab_concrete_m3 * 1.05) / 0.2) * 0.2, 1)
        items.append({"supplier_category": "Concrete", "item": "N25 Ready-Mix Concrete (0.2 m³ increments)", "net_qty": round(slab_concrete_m3, 2), "wastage_pct": 5, "order_qty": ordered_m3, "order_unit": "m3"})
    # Timber plates: 4.8m MGP10 lengths, 10% wastage
    if wall_plate_linear_m > 0:
        lengths = math.ceil((wall_plate_linear_m * 1.10) / 4.8)
        items.append({"supplier_category": "Timber Framing", "item": "90x45 MGP10 Pine (4.8m lengths)", "net_qty": round(wall_plate_linear_m, 2), "wastage_pct": 10, "order_qty": lengths, "order_unit": "lengths"})

    return {"item_count": len(items), "purchase_orders": items}


def calculate_builder_pricing_waterfall(
    *,
    direct_trade_cost: float,
    preliminaries_pct: float = 8.0,
    contingency_pct: float = 5.0,
    margin_pct: float = 18.0,
    region_code: str = "AU",
    custom_tax_pct: float | None = None,
) -> dict[str, Any]:
    """Exact-cent builder pricing waterfall (Direct -> Prelims -> Contingency -> Margin -> Tax) (C43–C44)."""
    profile = REGIONAL_TAX_PROFILES.get(region_code.upper(), REGIONAL_TAX_PROFILES["AU"])
    tax_pct = float(profile["tax_pct"]) if custom_tax_pct is None else float(custom_tax_pct)
    if margin_pct < 0 or margin_pct >= 95:
        raise ValueError("margin_pct must be between 0 and 95.")

    direct_c = _cents(direct_trade_cost)
    prelims_c = _cents(Decimal(direct_c) * Decimal(str(preliminaries_pct)) / Decimal("10000"))
    cost_plus_prelims_c = direct_c + prelims_c
    contingency_c = _cents(Decimal(cost_plus_prelims_c) * Decimal(str(contingency_pct)) / Decimal("10000"))
    total_cost_base_c = cost_plus_prelims_c + contingency_c

    # True gross margin: sell_ex_tax = cost_base / (1 - margin)
    denom = Decimal("1") - (Decimal(str(margin_pct)) / Decimal("100"))
    sell_ex_tax_c = _cents((Decimal(total_cost_base_c) / Decimal("100")) / denom)
    margin_c = sell_ex_tax_c - total_cost_base_c
    tax_c = _cents(Decimal(sell_ex_tax_c) * Decimal(str(tax_pct)) / Decimal("10000"))
    contract_inc_tax_c = sell_ex_tax_c + tax_c

    return {
        "region": region_code.upper(),
        "currency": profile["currency"],
        "tax_name": profile["tax_name"],
        "tax_pct": tax_pct,
        "direct_trade_cost": round(direct_c / 100.0, 2),
        "preliminaries": round(prelims_c / 100.0, 2),
        "contingency": round(contingency_c / 100.0, 2),
        "total_cost_base": round(total_cost_base_c / 100.0, 2),
        "builder_margin": round(margin_c / 100.0, 2),
        "subtotal_ex_tax": round(sell_ex_tax_c / 100.0, 2),
        "tax_amount": round(tax_c / 100.0, 2),
        "contract_total_inc_tax": round(contract_inc_tax_c / 100.0, 2),
        "contract_total_inc_tax_cents": contract_inc_tax_c,
    }


def audit_trade_margin_guardrails(
    lines: list[dict[str, Any]],
    *,
    min_margin_pct: float = 10.0,
) -> dict[str, Any]:
    """Flag unpriced lines, negative margins, or suspiciously low builder margins before quote issue (C45)."""
    warnings: list[dict[str, Any]] = []
    for idx, line in enumerate(lines, start=1):
        trade = str(line.get("trade") or f"Line {idx}")
        sell = float(line.get("subtotal_aud", line.get("total_aud", 0.0)) or 0.0)
        cost = float(line.get("cost_aud", 0.0) or 0.0)
        if sell <= 0:
            warnings.append({"line_no": idx, "trade": trade, "severity": "error", "reason": "unpriced_or_zero_sell"})
        elif cost > 0:
            margin = ((sell - cost) / sell) * 100.0
            if margin < 0:
                warnings.append({"line_no": idx, "trade": trade, "severity": "error", "reason": f"negative_margin ({margin:.1f}%)"})
            elif margin < min_margin_pct:
                warnings.append({"line_no": idx, "trade": trade, "severity": "warn", "reason": f"low_margin ({margin:.1f}% < {min_margin_pct:.1f}%)"})
    blocking = [w for w in warnings if w["severity"] == "error"]
    return {"passed": len(blocking) == 0, "blocking_count": len(blocking), "warning_count": len(warnings), "warnings": warnings}
