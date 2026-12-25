"""CL30/CL35/CL37/CL39: what rests on an untraced outer wall, or on a wet room joined to dry ones, is left unresolved and listed."""
from pb_residential_complete_trades import compute_ncc_waterproofing_takeoff, wet_room_holds_dry_rooms
from pb_unified_building_takeoff import build_discrepancy_review_checklist, compute_framing_takeoff

MM = 35.0
SQUARE = [[0, 0], [60, 0], [60, 60], [0, 60]]


def room(name, rid="r1", **extra):
    return {"region_id": rid, "display_name": name, "role": "named_region", "polygon_pdf_pts": SQUARE, **extra}


def test_a_bathroom_traced_with_a_bedroom_is_not_waterproofed_as_one():
    w = compute_ncc_waterproofing_takeoff([room("BATH / PDR / BED 01"), room("ENS", "r2")], [], mm_per_pt=MM)
    assert [r["display_name"] for r in w["rooms"]] == ["ENS"] and w["status"] == "ACKNOWLEDGED_PARTIAL"
    items = build_discrepancy_review_checklist({"complete_trades": {"waterproofing": w}})["items"]
    assert any(i["category"] == "wet_room_joined_to_dry_rooms" and "BED 01" in i["detail"] for i in items)


def test_unclosed_wet_room_is_not_described_as_joined_to_a_dry_room():
    w = compute_ncc_waterproofing_takeoff([room("LAUNDRY", polygon_pdf_pts=[])], [], mm_per_pt=MM)
    items = build_discrepancy_review_checklist({"complete_trades": {"waterproofing": w}})["items"]
    assert any(i["category"] == "wet_room_boundary_unclosed" and "LAUNDRY" in i["detail"] for i in items)
    assert not any(i["category"] == "wet_room_joined_to_dry_rooms" for i in items)


def test_rooms_that_are_all_wet_still_measure():
    for name in ("WC / ENS", "ENS' / WC", "BATH", "L'DRY", "LAUNDRY / WC"):
        assert not wet_room_holds_dry_rooms(room(name))
        result = compute_ncc_waterproofing_takeoff([room(name)], [], mm_per_pt=MM)
        assert result["total_waterproofing_membrane_m2"] > 0
        assert result["status"] == ("ACKNOWLEDGED_PARTIAL" if "BATH" in name or "ENS" in name else "MEASURED")
    assert not wet_room_holds_dry_rooms(room("Bathroom / WC hall", role="circulation_candidate"))


def test_no_wall_frame_length_without_the_outer_wall():
    f = compute_framing_takeoff([room("BED 1")], [], mm_per_pt=MM, wall_height_mm=2400, outer_wall_unread=True)
    assert f["wall_run_basis"] == "outer_wall_line_not_traced"
    assert f["estimated_wall_frame_run_lm"] is f["total_wall_plates_lm"] is None


def test_the_untraced_outer_wall_is_on_the_checklist():
    walls = {"wall_measurements": {"exterior_perimeter_basis": "outer_wall_line_not_traced"}}
    items = build_discrepancy_review_checklist({"unified_nine_trade_takeoff": {"measurements": walls}})["items"]
    assert [i["category"] for i in items] == ["outer_wall_line_not_traced"]
