"""CL50: expected against measured, item by item."""
from tools.residential_accuracy_report import deviations, report

TRUTH = {"items": [{"item_id": "floor", "description": "Bath floor", "unit": "m2", "expected_quantity": 5.0, "tolerance_fraction": 0.05},
                   {"item_id": "door", "description": "Entry door", "unit": "m2", "expected_quantity": 2.0, "tolerance_fraction": 0.05},
                   {"item_id": "note", "expected_quantity": 1.0, "denominator_eligible": False}]}
MAP = {"bindings": [{"benchmark_item_id": "floor", "production_family": "floor_area", "production_object_identity_refs": ["a", "b"]},
                    {"benchmark_item_id": "door", "production_family": "opening_area", "production_object_identity_refs": ["d"]}]}


def quantity(i, ref, family, value, **more):
    return {"quantity_id": i, "object_identity_refs": [ref], "family": family, "value": value, "abstained": False, **more}


def test_measured_parts_are_added_and_nothing_measured_is_said_so():
    sealed = {"quantities": [quantity("1", "a", "floor_area", 3.0), quantity("2", "b", "floor_area", 2.1), quantity("3", "a", "ceiling_area", 9.0),
                             quantity("4", "d", "opening_area", None, abstained=True)]}
    floor, door = deviations(TRUTH, sealed, MAP)
    assert (floor["measured"], floor["difference"], floor["difference_pct"], floor["tolerance_pct"]) == (5.1, 0.1, 2.0, 5.0)
    assert door["measured"] is None and door["difference_pct"] is None
    text = report({"House": [floor, door]})
    assert "| House | 2 | 1 | 1 | +2.00% (Bath floor) |" in text and "| Entry door | 2.000 m2 | not measured |  |" in text
