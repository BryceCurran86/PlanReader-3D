"""CL21: every space printed on the sheet is bound to a region or listed unresolved."""
from __future__ import annotations

from pb_residential_room_geometry import audit_complete_space_accounting

SQ = [[0, 0], [10, 0], [10, 10], [0, 10]]


def test_printed_spaces_without_region_are_listed_never_invented():
    regions = [
        {"region_id": "a", "display_name": "BEDROOM 1", "role": "named_region", "polygon_pdf_pts": SQ},
        {"region_id": "b", "display_name": "KITCHEN / MEALS", "labels": ["KITCHEN", "MEALS"], "polygon_pdf_pts": SQ},
    ]
    res = audit_complete_space_accounting(
        regions, mm_per_pt=35.0, printed_space_names=["Bedroom 1", "KITCHEN", "W.I.R", "Living Court", "kitchen"]
    )
    # Listed names (4 distinct) plus bound region labels (BEDROOM 1, KITCHEN, MEALS).
    assert res["printed_spaces_listed_without_binding_count"] == 4
    assert res["printed_spaces_bound_to_region_count"] == 3
    assert res["printed_space_count"] == 5
    assert res["printed_spaces_without_region"] == ["W I R", "LIVING COURT"]
    assert res["printed_space_accounting_complete"] is False
    # No region, area or partition is added for an unmatched name.
    assert res["total_enclosed_regions"] == 2
    assert res["artificial_partitions_invented"] is False


def test_no_printed_names_keeps_previous_behaviour():
    res = audit_complete_space_accounting([
        {"region_id": "a", "display_name": "WC", "role": "named_region", "polygon_pdf_pts": SQ},
        {"region_id": "b", "display_name": "Unlabelled region 2 - review", "role": "unclassified_enclosed_region", "polygon_pdf_pts": SQ},
    ], mm_per_pt=35.0)
    # The bound WC label counts as a printed space; an unlabelled placeholder does not.
    assert res["printed_space_count"] == 1
    assert res["printed_spaces_without_region"] == []
    assert res["printed_space_accounting_complete"] is True
