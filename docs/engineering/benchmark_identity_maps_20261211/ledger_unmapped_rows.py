"""Ledger of a run's customer rows that no benchmark item names (benchmark side only; reads, never writes a run).

    python docs/engineering/benchmark_identity_maps_20261211/ledger_unmapped_rows.py CUSTOMER_ROWS.json PROJECT_ID

Every row is put in exactly one class, by its family and by what the identity map binds, never by its value:

* ``bound``: a benchmark item names the row's object;
* ``opening_component``: the count, width or height row of an opening whose area row exists (the benchmark lists
  opening areas only), split by whether that opening's area is bound;
* ``opening_without_item``: an opening area no item names (an opening the item list leaves out, or one of two
  items that cannot be told apart);
* ``room_floor_area`` / ``room_net_wall_faces``: the benchmark has no frame floor-area or net-wall item;
* ``room_ceiling`` / ``room_floor_finish`` / ``wall_tile_piece``: surfaces the item list does not name;
* ``same_measurement_twice``: a row whose family, object and value repeat another row's (duplicate issuance);
* ``same_measurement_in_another_family``: an unbound room floor-area or ceiling row whose value and place repeat an
  area row of another family (one measurement issued twice).
"""
from __future__ import annotations

import json
import sys
from collections import Counter, defaultdict
from pathlib import Path

HERE = Path(__file__).resolve().parent


def _rows(path):
    raw = json.loads(Path(path).read_text(encoding="utf-8"))
    return raw if isinstance(raw, list) else raw.get("rows") or raw.get("customer_rows")


def ledger(rows, identity_map) -> dict:
    bound = {ref for b in identity_map["bindings"] for ref in b["production_object_identity_refs"]}
    by_object = defaultdict(list)
    for r in rows:
        q = r["commercial_projection_provenance"]["quantity"]
        by_object[q["input_entity_ids"][0]].append(q)
    areas = defaultdict(set)
    for r in rows:
        q = r["commercial_projection_provenance"]["quantity"]
        if q["family"] in ("floor_area", "ceiling_lining", "floor_finish_area"):
            areas[(q["metadata"].get("location"), q["value"])].add(q["family"])
    out: dict[str, list] = defaultdict(list)
    seen = Counter()
    for r in rows:
        q = r["commercial_projection_provenance"]["quantity"]
        entity, family = q["input_entity_ids"][0], q["family"]
        key = (family, entity, q["value"])
        seen[key] += 1
        if seen[key] > 1:
            cls = "same_measurement_twice"
        elif entity in bound and family in {b["production_family"] for b in identity_map["bindings"]
                                            if entity in b["production_object_identity_refs"]}:
            cls = "bound"
        elif family in ("floor_area", "ceiling_lining") and len(areas[(q["metadata"].get("location"), q["value"])]) > 1:
            cls = "same_measurement_in_another_family"
        elif family in ("opening_count", "opening_width", "opening_height"):
            has_area = any(x["family"] == "opening_area" for x in by_object[entity])
            cls = ("opening_component_of_bound_opening" if entity in bound and has_area
                   else "opening_component_of_unbound_opening")
        else:
            cls = {"opening_area": "opening_without_item", "floor_area": "room_floor_area",
                   "wall_net_area": "room_net_wall_faces", "ceiling_lining": "room_ceiling",
                   "floor_finish_area": "room_floor_finish", "wall_finish_area": "wall_tile_piece"}.get(family, family)
        out[cls].append({"quantity_id": q["quantity_id"], "family": family, "object": entity,
                         "location": q["metadata"].get("location"), "value": q["value"], "unit": q["unit"]})
    return {cls: out[cls] for cls in sorted(out)}


def exact_saved_score_ledger(rows, report) -> dict:
    """Audit the exact scored run, never substitute a newer identity map.

    Cross-family quantities are distinct measurement families. Numeric
    equality is not proof of duplicated physical scope. This is an audit
    of the saved evaluator output, not a new evaluator or a score override.
    """
    by_id = {}
    for row in rows:
        q = row["commercial_projection_provenance"]["quantity"]
        qid = q["quantity_id"]
        if qid in by_id:
            raise ValueError("duplicate customer quantity ID")
        by_id[qid] = q
    produced = {}
    for item in report["produced_items"]:
        qid = item["quantity_id"]
        if qid in produced:
            raise ValueError("duplicate scored quantity ID")
        if not item["abstained"]:
            produced[qid] = item
    if set(produced) != set(by_id):
        raise ValueError("saved score and customer quantity rosters disagree")
    bound = set()
    extra = set()
    for qid, q in by_id.items():
        item = produced[qid]
        if not item["lineage_ok"] or q["unit"] != item["unit"] or q["value"] != item["value"]:
            raise ValueError("saved score and customer measurement disagree")
        trade = item["trade_category"]
        if trade.startswith("production-unmapped:"):
            if trade != "production-unmapped:" + q["family"]:
                raise ValueError("unmapped score family disagrees with source quantity")
            extra.add(qid)
        else:
            bound.add(qid)
    if len(extra) != report["unsupported_extra"]:
        raise ValueError("unmapped roster differs from reported unsupported extras")
    area_objects = {tuple(by_id[qid]["input_entity_ids"]) for qid in bound
                    if by_id[qid]["family"] == "opening_area"}
    output = defaultdict(list)
    for qid in sorted(extra):
        q = by_id[qid]
        family = q["family"]
        if family in ("opening_count", "opening_width", "opening_height"):
            category = ("opening_component_of_bound_opening"
                        if tuple(q["input_entity_ids"]) in area_objects
                        else "opening_component_of_unbound_opening")
        else:
            category = family
        output[category].append({
            "quantity_id": qid, "family": family,
            "object_identity_refs": list(q["input_entity_ids"]),
            "location": q["metadata"].get("location"), "value": q["value"],
            "unit": q["unit"], "disposition": "review_required",
        })
    return {"bound_count": len(bound), "unsupported_count": len(extra),
            "unsupported_by_class": {k: output[k] for k in sorted(output)}}


def reconcile_current_scopes(rows, identity_map, *, retained_rows=None):
    """Record a disposition for every unmapped quantity, without scoring it.

    Call only with independently verified customer rows. Match the full
    family/object roster; dimensions are checked *after* identity matching.
    No inference of physical authority from the presence of a customer seal.
    Removed frame rows must be proven by a separate source replay.
    """
    import math
    def index(items):
        out = {}
        for row in items:
            q = row["commercial_projection_provenance"]["quantity"]
            qid = q["quantity_id"]
            if qid in out:
                raise ValueError("duplicate quantity ID")
            out[qid] = row
        return out
    original = index(rows)
    retained = original if retained_rows is None else index(retained_rows)
    if any(qid not in original or row != original[qid] for qid, row in retained.items()):
        raise ValueError("retained rows changed or added")
    bound = {(b["production_family"], tuple(b["production_object_identity_refs"]))
             for b in identity_map["bindings"]}
    def quantity(row):
        return row["commercial_projection_provenance"]["quantity"]
    def key(q):
        return q["family"], tuple(q["input_entity_ids"])
    def trace(row):
        t = row["commercial_projection_provenance"]["source_trace"]
        return (t["source_sha256"], t["document_id"], t["revision_id"],
                t["source_page"], t["viewport_id"], tuple(t["source_bbox"]),
                tuple(t["canonical_entity_ids"]), tuple(t["evidence_ids"]))
    groups = defaultdict(list)
    for row in original.values():
        q = quantity(row)
        if q["family"].startswith("opening_"):
            groups[tuple(q["input_entity_ids"])].append(row)
    def opening_components(q):
        members = groups[tuple(q["input_entity_ids"])]
        by_family = {quantity(r)["family"]: r for r in members}
        if len(members) != 4 or set(by_family) != {
                "opening_count", "opening_width", "opening_height", "opening_area"}:
            return None
        if len({trace(r) for r in members}) != 1:
            return None
        qs = {f: quantity(r) for f, r in by_family.items()}
        a,w,h,c = (qs[f] for f in ("opening_area","opening_width","opening_height","opening_count"))
        if (a["unit"],w["unit"],h["unit"],c["unit"]) != ("m2","m","m","ea"):
            return None
        if c["value"] != 1 or min(w["value"],h["value"]) <= 0 or not math.isclose(
                a["value"],w["value"]*h["value"],rel_tol=0,abs_tol=0.00005):
            return None
        return a
    dispositions = []
    bound_count = 0
    for qid, row in sorted(original.items()):
        q=quantity(row)
        family=q["family"]
        if key(q) in bound:
            if qid not in retained:
                raise ValueError("mapped quantity was removed")
            bound_count += 1
            continue
        meta=q["metadata"]
        if qid not in retained:
            if family != "floor_area":
                raise ValueError("unexpected removed quantity family")
            status = "frame_floor_removed_in_source_replay"
        elif family in ("opening_count","opening_width","opening_height","opening_area"):
            a=opening_components(q)
            if a is None:
                status="opening_component_conflict_review"
            elif key(a) in bound and family != "opening_area":
                status="component_of_mapped_opening"
            else:
                status="unmapped_opening_scope_review"
        elif family == "wall_net_area":
            status="net_wall_finished_face_review"
        elif family == "floor_finish_area":
            status="floor_finish_boundary_review"
        elif family == "wall_finish_area":
            status="additional_tile_piece_scope_review"
        else:
            status="other_scope_review"
        dispositions.append({
            "quantity_id":qid,"family":family,"object_identity_refs":list(q["input_entity_ids"]),
            "location":meta.get("location"),"value":q["value"],"unit":q["unit"],
            "source_page":row["source_page"],"source_bbox":row["source_bbox"],
            "source_sha256":row["source_sha256"],
            "measurement_basis":meta.get("measurement_basis"),
            "disposition":status,"retained":qid in retained,
        })
    return {"bound_count":bound_count,"unmapped_original_count":len(dispositions),
            "unmapped_retained_count":sum(d["retained"] for d in dispositions),
            "counts":dict(sorted(Counter(d["disposition"] for d in dispositions).items())),
            "rows":dispositions}


def main(argv=None) -> int:
    argv = list(argv if argv is not None else sys.argv[1:])
    if "--score-report" in argv:
        i = argv.index("--score-report")
        score_path = argv[i + 1]
        del argv[i:i + 2]
        rows_path, project = argv[0], argv[1]
        score = json.loads(Path(score_path).read_text(encoding="utf-8"))
        matches = [p["exact_project_report"] for p in score["projects"]
                   if p["project_id"] == project]
        if len(matches) != 1:
            raise ValueError("exact saved project report unavailable")
        result = exact_saved_score_ledger(_rows(rows_path), matches[0])
        print(json.dumps({"bound_count": result["bound_count"],
                          "unsupported_count": result["unsupported_count"],
                          "classes": {k: len(v) for k, v in result["unsupported_by_class"].items()}}, indent=1))
        if len(argv) > 2:
            Path(argv[2]).write_text(json.dumps(result, indent=1), encoding="utf-8")
        return 0
    rows_path, project = argv[0], argv[1]
    identity_map = json.loads((HERE / f"{project}.identity_map.json").read_text(encoding="utf-8"))
    result = ledger(_rows(rows_path), identity_map)
    print(json.dumps({cls: len(items) for cls, items in result.items()}, indent=1))
    if len(argv) > 2:
        Path(argv[2]).write_text(json.dumps(result, indent=1), encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
