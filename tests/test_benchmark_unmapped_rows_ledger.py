"""The unmapped-row ledger puts every customer row in exactly one class, by family and binding, never by value."""
import importlib.util
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location(
    "ledger_unmapped_rows", ROOT / "docs/engineering/benchmark_identity_maps_20261211/ledger_unmapped_rows.py")
L = importlib.util.module_from_spec(spec)
spec.loader.exec_module(L)


def row(family, entity, value, location="R"):
    return {"commercial_projection_provenance": {"quantity": {
        "quantity_id": f"q:{family}:{entity}:{value}", "family": family, "input_entity_ids": [entity],
        "value": value, "unit": "m2", "metadata": {"location": location}}}}


def test_every_row_gets_one_class():
    rows = [row("opening_area", "o1", 1.8), row("opening_width", "o1", 0.9), row("opening_count", "o2", 1.0),
            row("opening_area", "o2", 1.5), row("floor_area", "r1", 9.0, "BED"), row("ceiling_lining", "r1", 9.0, "BED"),
            row("floor_area", "r2", 4.0, "WIR"), row("wall_net_area", "r1", 30.0), row("wall_finish_area", "t1", 2.0),
            row("floor_finish_area", "f1", 4.0, "HALL"), row("opening_area", "o1", 1.8)]
    mapped = {"bindings": [{"benchmark_item_id": "a", "production_family": "opening_area",
                            "production_object_identity_refs": ["o1"]}]}
    got = {cls: [r["quantity_id"] for r in items] for cls, items in L.ledger(rows, mapped).items()}
    assert sum(len(v) for v in got.values()) == len(rows)
    assert got["bound"] == ["q:opening_area:o1:1.8"] and got["same_measurement_twice"] == ["q:opening_area:o1:1.8"]
    assert got["opening_component_of_bound_opening"] == ["q:opening_width:o1:0.9"]
    assert got["opening_component_of_unbound_opening"] == ["q:opening_count:o2:1.0"]
    assert got["opening_without_item"] == ["q:opening_area:o2:1.5"]
    assert sorted(got["same_measurement_in_another_family"]) == ["q:ceiling_lining:r1:9.0", "q:floor_area:r1:9.0"]
    assert got["room_floor_area"] == ["q:floor_area:r2:4.0"] and got["room_net_wall_faces"] == ["q:wall_net_area:r1:30.0"]
    assert got["wall_tile_piece"] == ["q:wall_finish_area:t1:2.0"] and got["room_floor_finish"] == ["q:floor_finish_area:f1:4.0"]
