"""Cursor → GPT Commercial parent-room receipt (CUR-B03). Never issues quantities.

Packages authenticated-or-candidate parent geometry + exclusion ownership from
``review_selected_grouped_room_net`` into a stable handoff envelope. Commercial
issuance, finished-face authority and customer sealing stay with GPT Commercial.
"""
from __future__ import annotations

from typing import Any, Mapping
import re


_DENY = {
    "measurement_authorized": False,
    "commercial_publishable": False,
    "takeoff_eligible": False,
    "prediction_input": False,
    "wall_authority": False,
    "invents_parent_geometry": False,
    "invents_exclusion_geometry": False,
}


def build_commercial_parent_room_receipt_shadow(
    net_review: Mapping[str, Any] | None,
) -> dict[str, Any]:
    """Normalize a grouped net-room review into a Commercial handoff receipt."""
    review = dict(net_review or {})
    status = str(review.get("status") or "ABSTAINED").upper()
    if status in {"", "NONE"}:
        status = "ABSTAINED"

    exclusions = tuple(review.get("native_exclusion_classifications") or ())
    owned = [
        row for row in exclusions
        if isinstance(row, Mapping)
        and str(row.get("classification") or "") == "removable_fixture"
    ]
    structural = [
        row for row in exclusions
        if isinstance(row, Mapping)
        and row.get("classification") == "structural_wall_cavity"
        and isinstance(row.get("native_structural_review"), Mapping)
        and row["native_structural_review"].get("status") == "NATIVE_WALL_FILL_REVIEW_CORROBORATED"
        and row["native_structural_review"].get("commercial_publishable") is False
        and row["native_structural_review"].get("source_sha256") == review.get("source_sha256")
        and row["native_structural_review"].get("page_index") == review.get("page_index")
        and row["native_structural_review"].get("family") == review.get("family") == "floor"
        and bool(row["native_structural_review"].get("record_id"))
        and row["native_structural_review"].get("polygon_pdf_pts") == row.get("polygon_pdf_pts")
    ]
    ambiguous = [
        row for row in exclusions
        if isinstance(row, Mapping)
        and str(row.get("classification") or "") == "ambiguous_exclusion"
    ]

    ready = (
        status == "CANDIDATE"
        and isinstance(review.get("source_sha256"), str)
        and re.fullmatch(r"[0-9a-f]{64}", review["source_sha256"]) is not None
        and type(review.get("page_index")) is int
        and review["page_index"] >= 0
        and review.get("family") in {"floor", "ceiling"}
        and "native_exclusion_classifications" in review
        and len(owned) + len(structural) == len(exclusions)
        and bool(review.get("source_ring_id"))
        and bool(review.get("physical_room_id"))
        and not ambiguous
        and review.get("measurement_authorized") is False
        and review.get("commercial_publishable") is False
    )

    out = dict(_DENY)
    out.update(
        {
            "lane": "cursor_commercial_parent_room_receipt",
            "status": "CANDIDATE" if ready else "ABSTAINED",
            "reason": (
                "parent_room_receipt_ready_for_commercial_review"
                if ready
                else str(review.get("reason") or "parent_room_receipt_incomplete")
            ),
            "source_sha256": review.get("source_sha256"),
            "page_index": review.get("page_index"),
            "family": review.get("family"),
            "source_ring_id": review.get("source_ring_id"),
            "physical_room_id": review.get("physical_room_id"),
            "removable_fixture_exclusions": tuple(owned),
            "reviewed_structural_exclusions": tuple(structural),
            "reviewed_structural_hole_rings_pdf_pts": tuple(
                row["polygon_pdf_pts"] for row in structural),
            "ambiguous_exclusions": tuple(ambiguous),
            "net_review": review.get("net_review"),
            "section_group_review": review.get("section_group_review"),
            "independent_metric_review": review.get("independent_metric_review"),
            "rcp_equipment_tag_reviews": review.get("rcp_equipment_tag_reviews") or (),
            "metric_authority_required": True,
            "ready_for_gpt_commercial": ready,
            "cursor_issues_customer_quantity": False,
        }
    )
    return out
