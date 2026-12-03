"""Fail-closed final canonical ceiling QuantityEvidence -> customer projection."""
from __future__ import annotations

from collections.abc import Mapping
from dataclasses import replace
from typing import Any

from pb_customer_output_verification import verify_sealed_customer_output
from pb_geometry_takeoff_model import MeasurementAuthorityType

from pb_live_ceiling_lining_source_closed_export import (
    build_live_ceiling_lining_source_traces,
)
from pb_live_physical_net_wall_integration import LivePhysicalNetWallClaim
from pb_migration_contracts import QuantityEvidence
from pb_source_customer_inclusion_scope import (
    require_uncontested_source_inclusion, unique_customer_ceiling_owners,
    require_uncontested_source_commercial_scope,
    require_source_ceiling_owner_parity,
)
from pb_source_closed_run_export import SourceClosedRunConflictError, seal_source_closed_run
from pb_quantity_takeoff_adapter import (
    CommercialMeasurementAuthority,
    quantities_to_takeoff_output_rows,
)


LIVE_CEILING_CUSTOMER_PROJECTION_SCHEMA_VERSION = "1.0.0"


def _clean(value: Any) -> str:
    return str(value if value is not None else "").strip()


def _original_ceiling_room_location(
    claim: LivePhysicalNetWallClaim,
    ceiling: Any,
    metadata: Mapping[str, Any],
) -> str:
    """Show one original RCP room label, never a guessed cross-room name.

    The ceiling quantity/source sealer independently checks room geometry
    and original room-face lineage. This helper only selects a customer
    presentation label from that same exact corroborated canonical room.
    """
    fallback = _clean(
        metadata.get("physical_room_id")
        or metadata.get("canonical_room_id")
        or ceiling.room_entity_id
    )
    rooms = [
        room for room in claim.canonical_rooms
        if getattr(room, "canonical_room_id", None) == ceiling.room_entity_id
    ]
    if len(rooms) != 1:
        return fallback
    room = rooms[0]
    label = getattr(room, "room_label", None)
    receipt = getattr(room, "room_label_binding_record_id", None)
    evidence = getattr(room, "room_label_evidence_ids", None)
    if (
        type(label) is not str or not label or label != label.strip()
        or type(receipt) is not str or not receipt
        or receipt != receipt.strip()
        or type(evidence) not in (tuple, list) or not evidence
        or any(type(item) is not str or not item or item != item.strip()
               for item in evidence)
        or len(set(evidence)) != len(evidence)
        or room.document_id != ceiling.document_id
        or room.revision_id != ceiling.revision_id
        or room.source_sha256.lower() != ceiling.source_sha256.lower()
        or room.snapshot_id != ceiling.snapshot_id
        or room.canonical_room_id != ceiling.room_entity_id
        or metadata.get("source_room_face_record_id")
        != room.source_room_face_record_id
    ):
        return fallback
    norm = " ".join(label.casefold().split())
    if any(
        other is not room
        and type(getattr(other, "room_label", None)) is str
        and " ".join(other.room_label.casefold().split()) == norm
        for other in claim.canonical_rooms
    ):
        return fallback
    observed_label = metadata.get("room_label")
    if observed_label is not None and (
        type(observed_label) is not str
        or " ".join(observed_label.casefold().split()) != norm
    ):
        raise SourceClosedRunConflictError(
            "ceiling source material room label contradicts canonical original room"
        )
    return label


def _figured_authority(quantity: QuantityEvidence) -> CommercialMeasurementAuthority | None:
    metadata = quantity.metadata if isinstance(quantity.metadata, Mapping) else {}
    # The original producer must supply exactly two distinct native figured
    # axes. Never trim, cast, drop or set()-deduplicate a malformed source
    # inventory into a valid-looking commercial measurement. This final
    # customer boundary must agree with the stricter source-closed sealer.
    raw = metadata.get("figured_dimension_ids")
    if (
        quantity.authority != MeasurementAuthorityType.DOCUMENTED_DIMENSION.value
        or type(raw) not in (list, tuple)
        or len(raw) != 2
        or any(
            type(source_id) is not str
            or not source_id
            or source_id != source_id.strip()
            for source_id in raw
        )
        or raw[0] == raw[1]
    ):
        return None
    figured_ids = tuple(sorted(raw))
    return CommercialMeasurementAuthority(
        method="figured_dimension",
        figured_dimension_ids=figured_ids,
        metadata={
            "source": "live_ceiling_customer_projection",
            "quantity_id": quantity.quantity_id,
            "finish_code": metadata.get("finish_code"),
            "semantic_finish": metadata.get("semantic_finish"),
        },
    )


def project_live_ceiling_customer_rows(
    claim: LivePhysicalNetWallClaim,
    *,
    workspace_id: int,
    project_id: str,
) -> tuple[dict[str, Any], ...]:
    """Project every final sealable canonical ceiling quantity to one AI-review row."""
    if type(claim) is not LivePhysicalNetWallClaim:
        raise TypeError("claim must be LivePhysicalNetWallClaim")
    if type(workspace_id) is not int or workspace_id <= 0:
        raise ValueError("workspace_id must be an authenticated positive integer")
    # Validate workspace identity before inspecting optional recovery evidence.
    # Missing recovery inventory never grants a new source authority.
    if getattr(claim, "floor_finish_scope_recoveries", ()):
        from pb_registered_floor_finish_scope import ceiling_recovery_scope_view
        claim = ceiling_recovery_scope_view(claim)

    # Validate the ORIGINAL ceiling inventory before filtering blocked or
    # ABSTAINED records. A broken source family/identity must never be
    # laundered into a valid-looking empty customer result.
    seen_original_ids: set[str] = set()
    for original in claim.ceiling_lining_quantity_evidence:
        if not isinstance(original, QuantityEvidence):
            raise TypeError("ceiling customer source inventory requires QuantityEvidence")
        if original.family != "ceiling_lining":
            raise SourceClosedRunConflictError(
                "non-ceiling original quantity reached ceiling customer inventory"
            )
        source_id = original.quantity_id
        if (
            type(source_id) is not str
            or not source_id
            or source_id != source_id.strip()
            or source_id in seen_original_ids
        ):
            raise SourceClosedRunConflictError(
                f"duplicate or invalid original ceiling customer quantity id: {source_id}"
            )
        seen_original_ids.add(source_id)
        require_uncontested_source_inclusion(original)
        if (
            not original.abstained
            and original.value is not None
            and original.blocking_reasons
        ):
            raise SourceClosedRunConflictError(
                "numeric ceiling source quantity retains unresolved blockers: "
                f"{source_id}"
            )

    # GPT2's source-issued original RCP GRID/IPF1 MATERIAL witness can
    # precede independently measured ceiling m². A downstream adapter
    # must never change an explicit producer denial to True while creating
    # a customer-facing square metre estimate. Do not reject legacy source
    # quantities that carry no such optional commercial marker.
    for original in claim.ceiling_lining_quantity_evidence:
        if original.abstained or original.value is None:
            continue
        require_uncontested_source_commercial_scope(original)
        source_metadata = (
            original.metadata if isinstance(original.metadata, Mapping) else {}
        )
        if (
            "commercial_projection_allowed" in source_metadata
            and source_metadata["commercial_projection_allowed"] is not True
        ):
            raise SourceClosedRunConflictError(
                "ceiling original material-only receipt forbids customer "
                f"area projection: {original.quantity_id}"
            )

    quantities = tuple(
        quantity
        for quantity in claim.ceiling_lining_quantity_evidence
        if (
            isinstance(quantity, QuantityEvidence)
            and quantity.family == "ceiling_lining"
            and not quantity.abstained
            and quantity.value is not None
            and not quantity.blocking_reasons
        )
    )
    if not quantities:
        return ()

    ceilings = unique_customer_ceiling_owners(claim.canonical_ceilings)
    traces = build_live_ceiling_lining_source_traces(
        claim,
        workspace_id=workspace_id,
        project_id=project_id,
    )
    projected_quantities: list[QuantityEvidence] = []
    authorities: dict[str, CommercialMeasurementAuthority] = {}
    for quantity in quantities:
        if len(quantity.input_entity_ids) != 1:
            continue
        ceiling = ceilings.get(_clean(quantity.input_entity_ids[0]))
        if ceiling is None:
            continue
        require_source_ceiling_owner_parity(quantity, ceiling)
        metadata = (
            dict(quantity.metadata)
            if isinstance(quantity.metadata, Mapping)
            else {}
        )
        # The complete source-closed trace has already authenticated the
        # exact original RCP occurrence and schedule definition. Preserve
        # that SOURCE code in the commercial element rather than presenting
        # different original ceiling systems under one generic label. Never
        # trim/cast an invalid code into a customer-facing material identity.
        source_finish_code = metadata.get("finish_code")
        if (
            type(source_finish_code) is not str
            or not source_finish_code
            or source_finish_code != source_finish_code.strip()
        ):
            raise SourceClosedRunConflictError(
                "ceiling customer source finish code is not exact"
            )
        metadata.update(
            {
                "commercial_projection_allowed": True,
                "section": "Internal",
                "element": f"Ceiling lining area ({source_finish_code})",
                "location": _original_ceiling_room_location(
                    claim, ceiling, metadata,
                ),
                "substrate": "Other",
                "finish_system": _clean(
                    metadata.get("semantic_finish")
                    or ceiling.finish_descriptor
                ),
                "inclusion_status": "INCLUSION",
                "row_role": "ceiling_area",
            }
        )
        customer_quantity = replace(quantity, metadata=metadata)
        projected_quantities.append(customer_quantity)
        authority = _figured_authority(customer_quantity)
        if authority is not None:
            authorities[quantity.quantity_id] = authority
    rows = tuple(
        quantities_to_takeoff_output_rows(
            tuple(projected_quantities),
            traces_by_quantity_id=traces,
            authorities_by_quantity_id=authorities,
        )
    )
    sealed = seal_source_closed_run(
        quantities,
        project_id=project_id,
        traces_by_quantity_id=traces,
    )
    verify_sealed_customer_output(sealed, rows)
    return rows


__all__ = [
    "LIVE_CEILING_CUSTOMER_PROJECTION_SCHEMA_VERSION",
    "project_live_ceiling_customer_rows",
]
