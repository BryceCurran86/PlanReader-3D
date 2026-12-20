from pb_cursor_commercial_parent_room_receipt_shadow import (
    build_commercial_parent_room_receipt_shadow,
)


def test_receipt_ready_only_when_candidate_parent_without_ambiguous():
    review = {
        "status": "CANDIDATE",
        "reason": "net_physical_room_area_candidate_only",
        "source_sha256": "a" * 64,
        "page_index": 6,
        "family": "floor",
        "source_ring_id": "ring-1",
        "physical_room_id": "room-1",
        "measurement_authorized": False,
        "commercial_publishable": False,
        "native_exclusion_classifications": (
            {"classification": "removable_fixture", "area_pt2": 10.0},
        ),
        "net_review": {"net_area_pt2": 100.0},
    }
    receipt = build_commercial_parent_room_receipt_shadow(review)
    assert receipt["ready_for_gpt_commercial"] is True
    assert receipt["status"] == "CANDIDATE"
    assert receipt["cursor_issues_customer_quantity"] is False
    assert receipt["commercial_publishable"] is False
    assert len(receipt["removable_fixture_exclusions"]) == 1


def test_ambiguous_exclusion_blocks_commercial_ready():
    review = {
        "status": "CANDIDATE",
        "source_ring_id": "ring-1",
        "physical_room_id": "room-1",
        "measurement_authorized": False,
        "commercial_publishable": False,
        "native_exclusion_classifications": (
            {"classification": "ambiguous_exclusion", "area_pt2": 5.0},
        ),
    }
    receipt = build_commercial_parent_room_receipt_shadow(review)
    assert receipt["ready_for_gpt_commercial"] is False
    assert receipt["status"] == "ABSTAINED"


def test_receipt_requires_complete_native_identity():
    review = {"status": "CANDIDATE", "source_ring_id": "ring",
              "physical_room_id": "room", "measurement_authorized": False,
              "commercial_publishable": False, "native_exclusion_classifications": ()}
    assert not build_commercial_parent_room_receipt_shadow(review)["ready_for_gpt_commercial"]
    review.update(source_sha256="a"*64,page_index=0,family="floor")
    assert build_commercial_parent_room_receipt_shadow(review)["ready_for_gpt_commercial"]
    review["native_exclusion_classifications"] = ({"classification":"unknown"},)
    assert not build_commercial_parent_room_receipt_shadow(review)["ready_for_gpt_commercial"]
