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


def main(argv=None) -> int:
    argv = argv if argv is not None else sys.argv[1:]
    rows_path, project = argv[0], argv[1]
    identity_map = json.loads((HERE / f"{project}.identity_map.json").read_text(encoding="utf-8"))
    result = ledger(_rows(rows_path), identity_map)
    print(json.dumps({cls: len(items) for cls, items in result.items()}, indent=1))
    if len(argv) > 2:
        Path(argv[2]).write_text(json.dumps(result, indent=1), encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
