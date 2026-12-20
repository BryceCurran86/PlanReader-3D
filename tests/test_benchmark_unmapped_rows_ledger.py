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


def scored(r, *, unmapped):
    q = r["commercial_projection_provenance"]["quantity"]
    return dict(quantity_id=q["quantity_id"], abstained=False, lineage_ok=True,
                value=q["value"], unit=q["unit"],
                trade_category="production-unmapped:"+q["family"] if unmapped else "bound")


def test_saved_score_audit_uses_exact_roster_and_preserves_distinct_families():
    rows = [row("opening_area", "o1", 1.8), row("opening_width", "o1", .9),
            row("opening_area", "o2", 1.8), row("opening_width", "o2", .9),
            row("floor_area", "r", 9), row("ceiling_lining", "r", 9)]
    report = {"produced_items": [scored(r, unmapped=i!=0) for i,r in enumerate(rows)],
              "unsupported_extra": 5}
    result = L.exact_saved_score_ledger(rows, report)
    assert result["bound_count"] == 1 and result["unsupported_count"] == 5
    assert {k:len(v) for k,v in result["unsupported_by_class"].items()} == {
        "opening_component_of_bound_opening":1, "opening_component_of_unbound_opening":1,
        "opening_area":1, "floor_area":1, "ceiling_lining":1}


def test_saved_score_audit_refuses_mismatched_rosters_or_values():
    import pytest
    r = row("ceiling_lining", "r", 9)
    item = scored(r, unmapped=True)
    report = {"produced_items":[item], "unsupported_extra":1}
    for bad in ({**report,"unsupported_extra":0},
                {**report,"produced_items":[{**item,"value":8}]},
                {**report,"produced_items":[{**item,"trade_category":"production-unmapped:floor_area"}]},
                {**report,"produced_items":[]}):
        with pytest.raises(ValueError):
            L.exact_saved_score_ledger([r], bad)
    with pytest.raises(ValueError):
        L.exact_saved_score_ledger([r,r], report)


def scope_row(family, entity, value, unit, *, bbox=(0,0,1,1)):
    r=row(family,entity,value)
    q=r["commercial_projection_provenance"]["quantity"]
    q["unit"]=unit
    r.update(source_page="1",source_bbox=list(bbox),source_sha256="a"*64)
    r["commercial_projection_provenance"]["source_trace"]={
        "source_sha256":"a"*64,"document_id":"d","revision_id":"r","source_page":"1",
        "viewport_id":"v","source_bbox":list(bbox),"canonical_entity_ids":[entity],
        "evidence_ids":["original-evidence"]}
    return r


def test_scope_reconciliation_preserves_components_and_checks_exact_roster():
    group=[scope_row(f,"o",v,u) for f,v,u in
           [("opening_area",1.8,"m2"),("opening_width",.9,"m"),
            ("opening_height",2,"m"),("opening_count",1,"ea")]]
    frame=scope_row("floor_area","r",9,"m2")
    finish=scope_row("floor_finish_area","f",8.9,"m2")
    mapped={"bindings":[{"production_family":"opening_area","production_object_identity_refs":["o"]}]}
    result=L.reconcile_current_scopes([*group,frame,finish],mapped,retained_rows=[*group,finish])
    assert result["bound_count"]==1
    assert result["unmapped_original_count"]==5 and result["unmapped_retained_count"]==4
    assert result["counts"]=={"component_of_mapped_opening":3,
                              "floor_finish_boundary_review":1,
                              "frame_floor_removed_in_source_replay":1}


def test_scope_reconciliation_does_not_join_opening_components_from_other_views():
    group=[scope_row(f,"o",v,u,bbox=(0,0,1,1) if f!="opening_width" else (2,2,3,3))
           for f,v,u in [("opening_area",1.8,"m2"),("opening_width",.9,"m"),
                          ("opening_height",2,"m"),("opening_count",1,"ea")]]
    mapped={"bindings":[{"production_family":"opening_area","production_object_identity_refs":["o"]}]}
    result=L.reconcile_current_scopes(group,mapped)
    assert result["counts"]=={"opening_component_conflict_review":3}
    import pytest
    with pytest.raises(ValueError,match="mapped quantity"):
        L.reconcile_current_scopes(group,mapped,retained_rows=group[1:])
