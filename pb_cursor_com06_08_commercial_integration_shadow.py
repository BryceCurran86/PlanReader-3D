"""COM06/07/08 Cursor commercial integration packet (review only)."""
from __future__ import annotations

from typing import Any, Mapping, Sequence

from pb_cursor_feature_ceiling_commercial_integration_shadow import (
    integrate_feature_ceiling_measurement_for_commercial,
)
from pb_cursor_flooring_allowance_boundary_shadow import (
    OWNER_FLOORING_ALLOWANCE_MM,
    verify_flooring_allowance_boundaries,
)
from pb_cursor_missing_measurement_recovery_shadow import (
    recover_missing_measurements_for_commercial,
)


def build_com06_08_commercial_integration_packet(
    *,
    source_sha256: str,
    page_index: int,
    revision_id: str = "review",
    host_ceiling_id: str | None = None,
    host_gross_area_m2: float | None = None,
    ceiling_features: Sequence[Any] = (),
    ceiling_profile_kind: str | None = None,
    ceiling_pitch_degrees: float | None = None,
    finished_face_rings_pdf_pts: Sequence[Sequence[Sequence[float]]] = (),
    flooring_rings_pdf_pts: Sequence[Sequence[Sequence[float]]] = (),
    finish_ids: Sequence[str] = (),
    shared_doorway_boxes_pdf_pts: Sequence[Sequence[float]] = (),
    structural_inside_face_rings_pdf_pts: Sequence[Sequence[Sequence[float]]] = (),
    mm_per_pt: float | None = None,
    drawn_openings: Sequence[Any] = (),
    existing_opening_boxes_pdf_pts: Sequence[Sequence[float]] = (),
    chain_room_rows: Sequence[Mapping[str, Any]] = (),
    existing_room_ids: Sequence[str] = (),
) -> dict[str, Any]:
    """Assemble COM06 + COM07 + COM08 review packets. Never FIRM."""
    com06 = integrate_feature_ceiling_measurement_for_commercial(
        host_ceiling_id=str(host_ceiling_id or ""),
        source_sha256=source_sha256,
        revision_id=revision_id,
        host_gross_area_m2=float(host_gross_area_m2 or 0.0),
        features=ceiling_features,
        profile_kind=ceiling_profile_kind,
        pitch_degrees=ceiling_pitch_degrees,
    )
    com07 = verify_flooring_allowance_boundaries(
        finished_face_rings_pdf_pts=finished_face_rings_pdf_pts,
        mm_per_pt=mm_per_pt,
        flooring_rings_pdf_pts=flooring_rings_pdf_pts,
        finish_ids=finish_ids,
        shared_doorway_boxes_pdf_pts=shared_doorway_boxes_pdf_pts,
        structural_inside_face_rings_pdf_pts=structural_inside_face_rings_pdf_pts,
        allowance_mm=OWNER_FLOORING_ALLOWANCE_MM,
    )
    com08 = recover_missing_measurements_for_commercial(
        source_sha256=source_sha256,
        page_index=page_index,
        drawn_openings=drawn_openings,
        existing_opening_boxes_pdf_pts=existing_opening_boxes_pdf_pts,
        chain_room_rows=chain_room_rows,
        existing_room_ids=existing_room_ids,
    )
    statuses = (com06.get("status"), com07.get("status"), com08.get("status"))
    any_ready = any(s == "CANDIDATE" for s in statuses)
    return {
        "lane": "cursor_com06_08_commercial_integration",
        "status": "CANDIDATE" if any_ready else "ABSTAINED",
        "reason": (
            "commercial_integration_candidates_ready_for_review"
            if any_ready
            else "commercial_integration_inputs_incomplete"
        ),
        "measurement_authorized": False,
        "commercial_publishable": False,
        "takeoff_eligible": False,
        "COM06_feature_ceiling": com06,
        "COM07_flooring_allowance": com07,
        "COM08_missing_measurement_recovery": com08,
        "cu_overlays": {
            "CU77": {
                "status": com06.get("status"),
                "reason": com06.get("reason"),
                "n": len((com06.get("feature_receipt") or {}).get("features") or ()),
            },
            "CU67": {
                "status": com07.get("status"),
                "reason": com07.get("reason"),
                "n": int(com07.get("finish_count") or 0),
                "allowance_mm": OWNER_FLOORING_ALLOWANCE_MM,
            },
        },
    }
