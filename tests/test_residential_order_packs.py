"""The buying list comes from the take-off's own rows, rounds each line up once, and says what it could not order."""
import pytest

from pb_residential_deep_trades import (
    build_framing_cutting_list,
    compute_material_purchasing_packs,
)


def _row(key, quantity, status="Measured"):
    return {"key": key, "item": key, "quantity": quantity, "unit": "m²", "status": status}


def _packs(*rows, cladding=(), **kw):
    trade = {"schedule": {"rows": list(rows)}, "roof_and_exterior": {"external_finishes": {"all_detected_cladding_systems": dict.fromkeys(cladding, 1)}}}
    out = compute_material_purchasing_packs(trade, {}, **kw)
    return {p["product"].split(" (")[0]: p for p in out["packs"]}, {h["product"]: h["why"] for h in out["not_ordered"]}


def test_every_trade_in_the_take_off_is_ordered():
    got, _ = _packs(_row("inner_wall.painted", 400), _row("ceiling", 100), _row("inner_wall.dry", 300), _row("inner_wall.garage", 20), _row("inner_wall.wet", 80),
                    _row("floor.tiles", 14.4), _row("inner_wall.tiled", 30), _row("floor.vinyl", 50), _row("skirting", 54), _row("architrave", 108),
                    _row("membrane", 20), _row("insulation.ceiling", 100), _row("insulation.wall", 90), _row("insulation.roof", 200), _row("plates", 48),
                    _row("cornice.cornice", 36))
    assert {k: v["order_packs"] for k, v in got.items()} == {
        "Interior wall sealer": 2, "Interior wall paint": 4, "Ceiling paint": 2, "10 mm standard plasterboard": 161, "10 mm wet-area plasterboard": 31,
        "Cornice": 11, "Floor tiles": 11, "Wall tiles": 24, "Tile adhesive": 10, "Grout": 5, "Vinyl or timber boards": 25, "Skirting": 11, "Architraves": 22,
        "Waterproofing membrane": 3, "Ceiling batts": 15, "Outside wall batts": 11, "Roof blanket": 4, "Wall plates, one bottom and two top": 11}


@pytest.mark.parametrize("net,packs", [(14.4, 11), (14.41, 12), (0.01, 1)])
def test_a_line_is_rounded_up_once(net, packs):
    assert _packs(_row("floor.tiles", net))[0]["Floor tiles"]["order_packs"] == packs


def test_an_unmeasured_quantity_is_said_and_an_unsure_one_marked():
    got, held = _packs(_row("inner_wall.dry", None), _row("ceiling", 50), _row("floor.tiles", 10), _row("inner_wall.tiled", 5, "Needs review"))
    assert "10 mm standard plasterboard" not in got and any("plasterboard" in h for h in held)
    assert got["Tile adhesive"]["status"] == "Needs review" and got["Floor tiles"]["status"] == "Measured"


def test_brick_is_not_painted():
    wall = _row("outer_wall", 100)
    assert "Exterior paint" in _packs(wall, cladding=["fc_or_general_cladding"])[0]
    for cladding in ((), ("brick_veneer",), ("brick_veneer", "fc_or_general_cladding")):
        got, held = _packs(wall, cladding=cladding)
        assert "Exterior paint" not in got and "Exterior paint" in held


def test_the_cutting_list_counts_openings_and_makes_up_no_height():
    kw = {"ext_wall_run_lm": 40.0, "int_wall_run_lm": 20.0, "openings": [{"takeoff_width_mm": 900}, {"takeoff_width_mm": 2400}], "stud_spacing_mm": 450}
    cut = build_framing_cutting_list(wall_height_mm=2700.0, **kw)
    assert cut["king_and_jack_studs"] == 8 and cut["lintel_order_total_lm"] == 3.9 and cut["stud_stock_length_m"] == 2.7
    none = build_framing_cutting_list(wall_height_mm=None, **kw)
    assert none["stud_stock_length_m"] is None and none["noggings_net_lm"] is None
    assert build_framing_cutting_list(wall_height_mm=4100.0, **kw)["stud_stock_length_m"] == 4.2
    assert "Wall studs" in _packs(_row("frame", 60), framing_cutting_list=none)[1]
