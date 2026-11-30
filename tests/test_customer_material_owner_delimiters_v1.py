"""Material keys use signed owner identities even when those IDs contain colons."""

from dataclasses import replace

import pytest

from pb_customer_output_verification import CustomerOutputVerificationError, verify_sealed_customer_output
from pb_live_floor_finish_area_source_closed_export import seal_live_floor_finish_area_run
from pb_live_floor_finish_customer_projection import project_live_floor_finish_customer_rows
from pb_live_ceiling_lining_source_closed_export import seal_live_ceiling_lining_run
from pb_live_ceiling_customer_projection import project_live_ceiling_customer_rows
from pb_quantity_takeoff_adapter import (
    CommercialMeasurementAuthority, CommercialTakeoffSourceTrace,
    quantity_evidence_to_takeoff_output_row,
)
from pb_source_closed_run_export import SourceClosedRunConflictError, seal_source_closed_run
from test_live_floor_finish_area_source_closed_export import _claim, _floor, _quantity
from test_live_ceiling_lining_source_closed_export import (
    _claim as ceiling_claim, _quantity as ceiling_quantity, _canonical_ceiling,
)


def _receipt(kind, owner, key_owner=None):
    key_owner = owner if key_owner is None else key_owner
    if kind == "ceiling":
        q = ceiling_quantity()
        q = replace(
            q, semantic_key=f"ceiling_lining:{key_owner}:GRID:ceiling_grid",
            input_entity_ids=(owner,),
            metadata={
                **q.metadata, "canonical_ceiling_id": owner,
                "physical_ceiling_surface_id": owner,
            },
        )
        claim = ceiling_claim(
            q, canonical_ceiling=replace(_canonical_ceiling(q), canonical_ceiling_id=owner),
        )
        return (
            seal_live_ceiling_lining_run(claim, workspace_id=1, project_id="project-1"),
            project_live_ceiling_customer_rows(claim, workspace_id=1, project_id="project-1"),
        )
    q = _quantity()
    if kind == "independent":
        q = replace(
            q, semantic_key=f"floor_finish_area:{key_owner}:tile",
            input_entity_ids=(owner,),
            metadata={
                "finished_floor_face_source_id": owner,
                "semantic_finish": "tile", "finish_code": "tile", "finish_system": "tile",
                "net_internal_finished_face_authorized": True,
                "commercial_projection_allowed": True,
            },
        )
        trace = CommercialTakeoffSourceTrace(
            workspace_id=1, project_id="project-1", document_id="doc-1",
            source_sha256="a" * 64, source_page="1", viewport_id="vp-1",
            revision_id="rev-1", current_revision_id="rev-1",
            evidence_ids=q.evidence_ids, canonical_entity_ids=q.input_entity_ids,
        )
        return (
            seal_source_closed_run(
                (q,), project_id="project-1", traces_by_quantity_id={q.quantity_id: trace},
            ),
            (quantity_evidence_to_takeoff_output_row(
                q, trace=trace, authority=CommercialMeasurementAuthority(
                    method="figured_dimension", figured_dimension_ids=("dim-x", "dim-y"),
                ),
            ),),
        )
    q = replace(
        q, semantic_key=f"floor_finish_area:{key_owner}:FT1:tile",
        input_entity_ids=(owner,), metadata={**q.metadata, "canonical_floor_id": owner},
    )
    claim = replace(
        _claim(replace(_floor(), canonical_floor_id=owner)),
        floor_finish_quantity_evidence=(q,),
    )
    return (
        seal_live_floor_finish_area_run(claim, workspace_id=1, project_id="project-1"),
        project_live_floor_finish_customer_rows(claim, workspace_id=1, project_id="project-1"),
    )


@pytest.mark.parametrize("kind", ["floor", "ceiling", "independent"])
@pytest.mark.parametrize("owner", ["level:surface", "level:zone:surface:01"])
def test_delimiter_in_signed_owner_preserves_customer_material(kind, owner):
    sealed, rows = _receipt(kind, owner)
    verified = verify_sealed_customer_output(sealed, rows)
    assert verified.customer_row_count == 1
    assert sealed.quantities[0].object_identity_refs == (owner,)


@pytest.mark.parametrize("kind", ["floor", "ceiling", "independent"])
def test_material_key_cannot_substitute_a_different_delimited_owner(kind):
    with pytest.raises((CustomerOutputVerificationError, SourceClosedRunConflictError)):
        sealed, rows = _receipt(kind, "level:surface", key_owner="other:surface")
        verify_sealed_customer_output(sealed, rows)
