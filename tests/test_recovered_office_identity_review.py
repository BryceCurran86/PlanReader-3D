from copy import deepcopy
import pytest
from tools.verify_recovered_office_identity import replacement_map_for_review

def fixture():
    digest="a"*64
    mapping={"project_id":"au_qld_maryborough_service_station","source_sha256s":[digest],
             "bindings":[{"benchmark_item_id":"office","production_family":"floor_finish_area",
                          "production_object_identity_refs":["old"]},
                         {"benchmark_item_id":"other","production_family":"floor_finish_area",
                          "production_object_identity_refs":["other"]}]}
    report={"source_sha256":digest,"replacement_proof":{"benchmark_item_id":"office",
            "old_surface_id":"old","replacement_surface_id":"corrected"}}
    return mapping,report

def test_review_changes_only_proven_binding_in_copy():
    mapping,report=fixture()
    original=deepcopy(mapping)
    output=replacement_map_for_review(mapping,report)
    assert mapping==original
    assert output["bindings"][0]["production_object_identity_refs"]==["corrected"]
    assert output["bindings"][1]==original["bindings"][1]

@pytest.mark.parametrize("bad",["foreign","already_owned","wrong_family","wrong_old"])
def test_review_refuses_competing_or_foreign_identity(bad):
    mapping,report=fixture()
    if bad=="foreign":
        report["source_sha256"]="b"*64
    elif bad=="already_owned":
        report["replacement_proof"]["replacement_surface_id"]="other"
    elif bad=="wrong_family":
        mapping["bindings"][0]["production_family"]="floor_area"
    else:
        report["replacement_proof"]["old_surface_id"]="unknown"
    with pytest.raises(ValueError):
        replacement_map_for_review(mapping,report)
