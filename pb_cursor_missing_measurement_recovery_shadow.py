"""COM08: recover missing measurements via drawn openings + chain rooms (review).

Source-neutral assist for plans whose walls are sparse or raster-under-text:
pairs printed opening sizes / chain rooms already resolved by existing producers
into a Commercial recovery envelope. Lot16 is a held-out fixture only — never a
production selector. Never invents hosts, kinds, or FIRM quantities.
"""
from __future__ import annotations

from typing import Any, Mapping, Sequence

_DENY = {
    "measurement_authorized": False,
    "commercial_publishable": False,
    "takeoff_eligible": False,
    "prediction_input": False,
    "invents_openings": False,
    "invents_rooms": False,
}


def _deny(**extra: Any) -> dict[str, Any]:
    out = dict(_DENY)
    out.update(extra)
    return out


def recover_missing_measurements_for_commercial(
    *,
    source_sha256: str,
    page_index: int,
    drawn_openings: Sequence[Any] = (),
    existing_opening_boxes_pdf_pts: Sequence[Sequence[float]] = (),
    chain_room_rows: Sequence[Mapping[str, Any]] = (),
    existing_room_ids: Sequence[str] = (),
) -> dict[str, Any]:
    """Package unresolved vs recoverable measurement candidates for Commercial."""
    import math
    import re

    if not isinstance(source_sha256, str) or re.fullmatch(r"[0-9a-f]{64}", source_sha256) is None:
        return _deny(
            lane="cursor_com08_missing_measurement_recovery",
            status="ABSTAINED",
            reason="source_sha256_unresolved",
        )
    if type(page_index) is not int or page_index < 0:
        return _deny(
            lane="cursor_com08_missing_measurement_recovery",
            status="ABSTAINED",
            reason="page_index_unresolved",
        )

    def _box(value: Any) -> tuple[float, float, float, float] | None:
        try:
            box = tuple(float(v) for v in value)
        except (TypeError, ValueError):
            return None
        if len(box) != 4 or not all(map(math.isfinite,box)) or not (box[0] < box[2] and box[1] < box[3]):
            return None
        return box

    existing = []
    for raw in existing_opening_boxes_pdf_pts:
        box = _box(raw)
        if box is None:
            return _deny(
                lane="cursor_com08_missing_measurement_recovery",
                status="ABSTAINED",
                reason="invalid_existing_opening_box",
            )
        existing.append(box)

    def _overlaps(a, b, pad: float = 2.0) -> bool:
        return not (a[2] + pad < b[0] or b[2] + pad < a[0] or a[3] + pad < b[1] or b[3] + pad < a[1])

    recoverable_openings = []
    unresolved_openings = []
    for item in drawn_openings:
        status = str(getattr(item, "status", None) or (item.get("status") if isinstance(item, Mapping) else "") or "")
        label = str(getattr(item, "label", None) or (item.get("label") if isinstance(item, Mapping) else "") or "")
        reason = str(getattr(item, "reason", None) or (item.get("reason") if isinstance(item, Mapping) else "") or "")
        opening_box = getattr(item, "opening_box", None)
        if opening_box is None and isinstance(item, Mapping):
            opening_box = item.get("opening_box") or item.get("opening_box_pt")
        box = _box(opening_box) if opening_box is not None else None
        row = {
            "label": label,
            "status": status,
            "reason": reason,
            "opening_box_pdf_pts": box,
            "measurement_authorized": False,
            "commercial_publishable": False,
        }
        if status.lower() in {"resolved", "status_resolved"} and box is not None:
            # Preserve original closed leaf source witnesses even where an
            # existing opening already owns the commercial opening area.
            line=getattr(item,"closed_leaf_line_pdf_pts",())
            proof=getattr(item,"closed_leaf_source_evidence",None)
            if line and isinstance(proof,Mapping):
                from pb_migration_contracts import stable_contract_id
                leaf_proof={"source_sha256":source_sha256,"page_index":page_index,
                            "opening_label":label,"source_swing":dict(proof)}
                row["closed_leaf_line_pdf_pts"]=tuple(line)
                row["closed_leaf_source_evidence"]=leaf_proof
                row["closed_leaf_source_evidence_id"]=stable_contract_id(
                    "source_drawn_closed_leaf",leaf_proof,digest_chars=32)
            if any(_overlaps(box, other) for other in existing):
                unresolved_openings.append(
                    {**row, "status": "KEPT", "reason": "issued_opening_already_covers_drawn_symbol"}
                )
            else:
                recoverable_openings.append({**row, "status": "CANDIDATE", "reason": "drawn_opening_ready_for_commercial_review"})
        else:
            unresolved_openings.append(
                {
                    **row,
                    "status": "ABSTAINED",
                    "first_failing_gate": reason or "drawn_opening_unresolved",
                }
            )

    owned_rooms = {str(x) for x in existing_room_ids if str(x).strip()}
    recoverable_rooms = []
    unresolved_rooms = []
    for row in chain_room_rows:
        if not isinstance(row, Mapping):
            unresolved_rooms.append(
                {
                    "status": "ABSTAINED",
                    "reason": "invalid_chain_room_row",
                    "measurement_authorized": False,
                    "commercial_publishable": False,
                }
            )
            continue
        rid = str(row.get("physical_room_id") or row.get("room_id") or "")
        packet = {
            "physical_room_id": rid,
            "location": row.get("location"),
            "printed_width_mm": row.get("printed_width_mm") or row.get("width_mm"),
            "printed_depth_mm": row.get("printed_depth_mm") or row.get("depth_mm"),
            "plan_area_m2": row.get("plan_area_m2"),
            "measurement_authorized": False,
            "commercial_publishable": False,
        }
        if rid and rid in owned_rooms:
            unresolved_rooms.append({**packet, "status": "KEPT", "reason": "room_already_issued"})
        elif rid and all(type(v) in (int,float) and math.isfinite(v) and v>0 for v in
                         (packet["printed_width_mm"],packet["printed_depth_mm"],packet["plan_area_m2"])):
            recoverable_rooms.append(
                {**packet, "status": "CANDIDATE", "reason": "chain_room_ready_for_commercial_review"}
            )
        else:
            unresolved_rooms.append(
                {
                    **packet,
                    "status": "ABSTAINED",
                    "first_failing_gate": "chain_room_figures_or_identity_unresolved",
                }
            )

    ready = bool(recoverable_openings or recoverable_rooms)
    return _deny(
        lane="cursor_com08_missing_measurement_recovery",
        status="CANDIDATE" if ready else "ABSTAINED",
        reason=(
            "missing_measurements_recoverable_for_commercial_review"
            if ready
            else "no_recoverable_missing_measurements"
        ),
        source_sha256=source_sha256,
        page_index=page_index,
        recoverable_opening_count=len(recoverable_openings),
        unresolved_opening_count=len(unresolved_openings),
        recoverable_room_count=len(recoverable_rooms),
        unresolved_room_count=len(unresolved_rooms),
        recoverable_openings=tuple(recoverable_openings),
        unresolved_openings=tuple(unresolved_openings),
        recoverable_rooms=tuple(recoverable_rooms),
        unresolved_rooms=tuple(unresolved_rooms),
    )
