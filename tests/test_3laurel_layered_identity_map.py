"""The 3Laurel layered-plan identity map follows from positions on the drawing, and reconciles the new sealed run."""
from __future__ import annotations

import copy
from hashlib import sha256
import importlib
import importlib.util
import json
import os
from pathlib import Path

import pytest

from tests.original_source_3laurel import ORIGINAL_SHA256
from tools.report_gpt3_four_project_evidence import FROZEN_ROOT, _load_unchanged_frozen_modules

ROOT = Path(__file__).resolve().parents[1]
FOLDER = ROOT / "docs/engineering/3laurel_production_identity_map_20261211"
RUN_ENV = "PLANREADER_3LAUREL_LAYERED_SEALED_RUN"
_, load_suite_manifests, identity_map_from_dict, reconcile_sealed_run_v2, _ = _load_unchanged_frozen_modules()
board = importlib.import_module("_gpt3_four_project_frozen_v2.development_scoreboard")

# Bound since 12 December 2026: the benchmark now records each callout box (proposed amendment, owner review).
TWO_ALIKE = {"3laurel-600x1210-asw-obs-01-area", "3laurel-600x1210-asw-obs-02-area"}
CEILINGS = {f"3laurel-ceiling-{n}-area" for n in (
    "gf-living", "main-living", "gf-porch", "main-porch", "gf-alfresco", "main-alfresco")}
WINDOW_DEDUCTED = {"3laurel-wall-tile-ensuite-rear-flat-after-niche-area",
                   "3laurel-wall-tile-gf-ensuite-rear-flat-after-niche-area"}


def _json(name):
    return json.loads((FOLDER / name).read_text(encoding="utf-8"))


def _binder():
    spec = importlib.util.spec_from_file_location("bind_by_location_3laurel", FOLDER / "bind_by_location.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _manifest():
    return next(m for m in load_suite_manifests(FROZEN_ROOT) if m.project_id == "au_qld_3laurel")


def _bound(mapped):
    return {b["benchmark_item_id"]: tuple(b["production_object_identity_refs"]) for b in mapped["bindings"]}


def _seal(payload):
    clean = {k: v for k, v in payload.items() if k != "fingerprint"}
    text = json.dumps(clean, sort_keys=True, separators=(",", ":"), ensure_ascii=False, allow_nan=False)
    return {**clean, "fingerprint": sha256(text.encode("utf-8")).hexdigest()}


def _run(rows):
    return _seal({"schema_version": "1.0.0", "project_id": "au_qld_3laurel", "run_id": "synthetic",
                  "source_sha256s": [ORIGINAL_SHA256], "quantities": [_seal(r) for r in rows]})


def _row(family, entity, value):
    return {"quantity_id": f"q-{family}-{entity}", "family": family, "object_identity_refs": [entity], "unit": "m2",
            "value": value, "abstained": False, "lineage_ok": True}


def test_map_is_exactly_what_the_positions_give():
    mapped, unbound = _binder().bind(_json("location_evidence.json"))
    assert mapped == _json("identity_map.json")
    assert unbound == _json("unbound_items.json")
    identity_map_from_dict(mapped)


def test_every_item_is_either_bound_once_or_listed():
    truth = {i.item_id for i in _manifest().verified_items if i.denominator_eligible}
    bound, unbound = _bound(_json("identity_map.json")), {u["benchmark_item_id"] for u in _json("unbound_items.json")}
    assert len(truth) == 63 and set(bound) | unbound == truth and not set(bound) & unbound
    assert unbound == CEILINGS and TWO_ALIKE <= set(bound)
    keys = [(b["production_family"], *b["production_object_identity_refs"]) for b in _json("identity_map.json")["bindings"]]
    assert len(keys) == len(set(keys)) == 57


def test_evidence_holds_places_only():
    evidence = _json("location_evidence.json")
    assert evidence["source_sha256"] == ORIGINAL_SHA256
    assert all(set(o) == {"id", "family", "page", "box"} for o in evidence["production_objects"])
    assert all(set(i) <= {"benchmark_item_id", "family", "page", "rule", "place", "if_unbound"} for i in evidence["items"])
    universe = json.loads((FROZEN_ROOT / "projects/au_qld_3laurel/object_universe.json").read_text(encoding="utf-8"))
    recorded = sorted(o["attributes"]["source_bbox_pdf_pt"] for group in universe.values() if isinstance(group, list)
                      for o in group if isinstance(o, dict) and "source_bbox_pdf_pt" in o.get("attributes", {}))
    used = sorted(i["place"]["boxes"][0] for i in evidence["items"] if i["place"]["from"] == "benchmark_object_universe")
    assert used == recorded and len(used) == 35


@pytest.mark.parametrize("change", ["twin", "moved", "removed"])
def test_an_object_that_is_not_unique_or_not_there_is_not_bound(change):
    evidence = _json("location_evidence.json")
    name = "3laurel-1200x1810-asw-01-area"
    (ref,) = _bound(_json("identity_map.json"))[name]
    target = next(o for o in evidence["production_objects"] if o["id"] == ref)
    if change == "twin":
        evidence["production_objects"].append({**target, "id": "another-object-in-the-same-place"})
    elif change == "moved":
        target["box"] = [target["box"][0] + 200, target["box"][1], target["box"][2] + 200, target["box"][3]]
    else:
        evidence["production_objects"].remove(target)
    mapped, unbound = _binder().bind(evidence)
    assert name not in _bound(mapped)
    assert name in {u["benchmark_item_id"] for u in unbound}


def test_one_object_claimed_by_two_items_binds_neither():
    evidence = _json("location_evidence.json")
    item = next(i for i in evidence["items"] if i["benchmark_item_id"] == "3laurel-vinyl-floor-media-area")
    evidence["items"].append({**copy.deepcopy(item), "benchmark_item_id": "a-second-claim"})
    mapped, _unbound = _binder().bind(evidence)
    assert not {"3laurel-vinyl-floor-media-area", "a-second-claim"} & set(_bound(mapped))


def test_input_order_and_page_offset_do_not_change_the_bindings():
    evidence = _json("location_evidence.json")
    evidence["items"].reverse()
    evidence["production_objects"].reverse()

    def shift(box):
        return [box[0] + 37.5, box[1] - 12.25, box[2] + 37.5, box[3] - 12.25]

    for o in evidence["production_objects"]:
        o["box"] = shift(o["box"])
    for item in evidence["items"]:
        place = item["place"]
        for key in ("boxes", "titles", "tags"):
            if key in place:
                place[key] = [shift(b) for b in place[key]]
        if "title" in place:
            place["title"] = shift(place["title"])
    assert _binder().bind(evidence)[0] == _json("identity_map.json")


def test_unchanged_reconciler_uses_ids_not_values():
    """Deliberately wrong values still land on their items, and an unlisted object lands on none."""
    mapped = _json("identity_map.json")
    rows = [_row(b["production_family"], b["production_object_identity_refs"][0], 999.0) for b in mapped["bindings"]]
    produced = reconcile_sealed_run_v2(_manifest(), _run([*rows, _row("opening_area", "unlisted", 1.0)]), identity_map_from_dict(mapped))
    result = board.evaluate_development_project_v2(_manifest(), produced, execution_present=True)
    assert (result.matched_within_tolerance, result.matched_outside_tolerance, result.missed) == (0, 57, 6)
    assert result.unsupported_extra == 1


def test_new_sealed_run_reconciles():
    """The real run stays on the owner's computer. Not running this is not a pass."""
    named = os.environ.get(RUN_ENV, "").strip()
    if not named:
        pytest.skip(f"SEALED_RUN_NOT_RUN: set {RUN_ENV} to the new au_qld_3laurel.json; this is not a reconciliation pass")
    sealed = json.loads(Path(named).read_text(encoding="utf-8"))
    manifest, identity = _manifest(), identity_map_from_dict(_json("identity_map.json"))
    ids = {ref for row in sealed["quantities"] for ref in row["object_identity_refs"]}
    assert {ref for binding in identity.bindings for ref in binding.production_object_identity_refs} <= ids
    produced = reconcile_sealed_run_v2(manifest, sealed, identity)
    result = board.evaluate_development_project_v2(manifest, produced, execution_present=True)
    assert result.truth_denominator == 63
    # Owner ruling 12 December 2026 (B125): the truth deducts the window too, so both rear walls now match.
    assert result.matched_within_tolerance == 57
    assert result.matched_outside_tolerance == 0
    assert result.missed == len(CEILINGS) == 6
    assert result.lineage_conflicts == 0
    assert result.unsupported_extra == len(sealed["quantities"]) - 57
    truth = {item.expected_object_refs: item for item in manifest.verified_items}
    outside = {truth[p.object_refs].item_id for p in produced if p.object_refs in truth
               and abs(p.value - truth[p.object_refs].expected_quantity) > 0.05 * truth[p.object_refs].expected_quantity}
    assert outside == set() and WINDOW_DEDUCTED <= {truth[p.object_refs].item_id for p in produced if p.object_refs in truth}
    assert manifest.status == "INCOMPLETE"                # no official score is published
