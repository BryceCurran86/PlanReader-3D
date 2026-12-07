from __future__ import annotations

from copy import copy

from dataclasses import replace
from types import SimpleNamespace

import pytest

from pb_geometry_takeoff_model import AuthorityStatus, MeasurementAuthorityType
from pb_live_canonical_floor_surface import (
    LiveCanonicalFloorSurfaceObject,
    quarantine_unverified_floor_finish_boundaries,
)
from pb_live_canonical_room_composition import LiveCanonicalRoomObject
from pb_live_external_physical_net_wall_publication import (
    LiveExternalPhysicalNetWallPublication,
)
from pb_customer_output_verification import verify_sealed_customer_output
from pb_live_floor_finish_customer_projection import (
    project_live_floor_finish_customer_rows,
)
from pb_live_floor_finish_area_source_closed_export import (
    build_live_floor_finish_area_source_traces,
    seal_live_floor_finish_area_run,
)
from pb_live_physical_net_wall_integration import LivePhysicalNetWallClaim
from pb_migration_contracts import EvidenceResolutionStatus, QuantityEvidence
from pb_source_closed_run_export import SourceClosedRunConflictError


def _floor() -> LiveCanonicalFloorSurfaceObject:
    return LiveCanonicalFloorSurfaceObject(
        canonical_floor_id="floor-1",
        physical_floor_surface_id="floor-1",
        room_entity_id="room-1",
        document_id="doc-1",
        revision_id="rev-1",
        source_sha256="a" * 64,
        snapshot_id="snap-1",
        page_id="1",
        viewport_id="vp-1",
        polygon_pdf_pts=((10.0, 10.0), (20.0, 10.0), (20.0, 20.0), (10.0, 20.0)),
        area_page_pts2=100.0,
        bounding_wall_ids=("w1", "w2", "w3", "w4"),
        canonical_bounding_wall_ids=(),
        source_room_face_record_id="face-1",
        evidence_ids=("ev-room", "ev-area", "ev-occ", "ev-def"),
        geometry_complete=True,
        metric_geometry_complete=False,
        metric_area_m2=8.64,
        metric_area_quantity_id="room-area-1",
        metric_area_authority=MeasurementAuthorityType.DOCUMENTED_DIMENSION.value,
        finish_descriptor="tile",
        structural_slab_id=None,
        physical_floor_surface_identity_resolved=True,
        commercial_quantity_authority=False,
    )


def _quantity() -> QuantityEvidence:
    return QuantityEvidence(
        quantity_id="floor-finish-q1",
        family="floor_finish_area",
        semantic_key="floor_finish_area:floor-1:FT1:tile",
        value=8.64,
        unit="m2",
        input_entity_ids=("floor-1",),
        formula="authenticated_documented_floor_finish",
        formula_version="1",
        evidence_ids=("ev-area", "ev-occ", "ev-def"),
        authority=MeasurementAuthorityType.DOCUMENTED_DIMENSION.value,
        status=AuthorityStatus.FIRM.value,
        confidence=1.0,
        abstained=False,
        blocking_reasons=(),
        reason_codes=("authenticated_cross_view_floor_finish_area",),
        metadata={
            "source_sha256": "a" * 64,
            "revision_id": "rev-1",
            "page_no": "1",
            "viewport_id": "vp-1",
            "canonical_floor_id": "floor-1",
            "physical_floor_surface_id": "floor-1",
            "source_room_face_record_id": "face-1",
            "finish_code": "FT1",
            "semantic_finish": "tile",
            "support_snapshot_id": "semantic-snap-1",
            "support_page_id": "9",
            "support_viewport_id": "finish-vp",
            "finish_definition_record_id": "def-1",
            "finish_occurrence_record_id": "occ-1",
            "finish_occurrence_evidence_id": "ev-occ",
            "source_dimension_page_id": "2",
            "figured_dimension_ids": ("dim-h-source", "dim-v-source"),
        },
    )


def _publication() -> LiveExternalPhysicalNetWallPublication:
    return LiveExternalPhysicalNetWallPublication(
        revision_id="rev-1",
        status=EvidenceResolutionStatus.ABSTAINED,
        reason_codes=("test",),
        quantity_evidence=None,
        canonical_walls=(),
        external_wall_ids=(),
        gross_geometry_record_ids=(),
        whole_wall_role_record_ids=(),
        physical_void_record_ids=(),
        opening_universe_record_ids=(),
    )


def _claim(floor: LiveCanonicalFloorSurfaceObject | None = None) -> LivePhysicalNetWallClaim:
    floor = floor or _floor()
    return LivePhysicalNetWallClaim(
        status=EvidenceResolutionStatus.ABSTAINED,
        reason_codes=("test",),
        quantity_m2=None,
        source_pages=(),
        canonical_walls=(),
        canonical_wall_status=EvidenceResolutionStatus.ABSTAINED,
        canonical_wall_reason_codes=(),
        canonical_wall_source_pages=(),
        unresolved_wall_candidate_ids=(),
        canonical_openings=(),
        canonical_rooms=(),
        canonical_floors=(floor,),
        canonical_floor_status=EvidenceResolutionStatus.CORROBORATED,
        canonical_floor_reason_codes=(),
        canonical_floor_source_pages=(1,),
        canonical_room_status=EvidenceResolutionStatus.ABSTAINED,
        canonical_room_reason_codes=(),
        canonical_room_source_pages=(),
        external_wall_ids=(),
        evidence_ids=(),
        quantity_id=None,
        confidence=0.0,
        publication=_publication(),
        floor_finish_quantity_evidence=(_quantity(),),
    )


def test_floor_finish_quantity_seals_on_exact_canonical_floor_lineage() -> None:
    run = seal_live_floor_finish_area_run(
        _claim(),
        workspace_id=1,
        project_id="project-1",
    )

    assert len(run.quantities) == 1
    row = run.quantities[0]
    assert row.family == "floor_finish_area"
    assert row.value == 8.64
    assert row.object_identity_refs == ("floor-1",)
    assert row.lineage_ok is True
    assert set(row.trace_canonical_entity_ids) >= {"floor-1", "room-1"}

    claim = _claim()
    traces = build_live_floor_finish_area_source_traces(
        claim,
        workspace_id=1,
        project_id="project-1",
    )
    quantity_id = claim.floor_finish_quantity_evidence[0].quantity_id
    trace = traces[quantity_id]
    assert trace.metadata["support_page_id"] == "9"
    assert trace.metadata["support_viewport_id"] == "finish-vp"


def test_floor_finish_export_rejects_missing_semantic_snapshot() -> None:
    claim = _claim()
    quantity = claim.floor_finish_quantity_evidence[0]
    tampered = replace(
        quantity,
        metadata={
            **dict(quantity.metadata),
            "support_snapshot_id": "",
        },
    )
    claim = replace(claim, floor_finish_quantity_evidence=(tampered,))
    with pytest.raises(
        SourceClosedRunConflictError,
        match="semantic mismatch",
    ):
        seal_live_floor_finish_area_run(
            claim,
            workspace_id=1,
            project_id="project-1",
        )


def test_floor_finish_export_rejects_semantic_drift_from_canonical_floor() -> None:
    bad_floor = replace(_floor(), finish_descriptor="vinyl")
    with pytest.raises(
        SourceClosedRunConflictError,
        match="semantic mismatch",
    ):
        seal_live_floor_finish_area_run(
            _claim(bad_floor),
            workspace_id=1,
            project_id="project-1",
        )


def test_floor_finish_seal_projects_exactly_one_customer_row() -> None:
    claim = _claim()
    run = seal_live_floor_finish_area_run(
        claim,
        workspace_id=1,
        project_id="project-1",
    )
    rows = project_live_floor_finish_customer_rows(
        claim,
        workspace_id=1,
        project_id="project-1",
    )

    assert len(run.quantities) == len(rows) == 1
    row = rows[0]
    assert row["quantity_id"] == run.quantities[0].quantity_id
    assert row["quantity_family"] == "floor_finish_area"
    assert row["quantity_status"] == "To review"
    assert row["origin"] == "AI"
    assert row["row_role"] == "floor_area"
    assert row["finish_system"] == "tile"

    report = verify_sealed_customer_output(run, rows)
    assert report.valid_quantity_count == 1
    assert report.customer_row_count == 1
    assert report.verified_quantity_ids == (run.quantities[0].quantity_id,)

    persisted = {
        "workspace_id": row["workspace_id"],
        "section": row["section"],
        "element": row["element"],
        "location": row["location"],
        "substrate": row["substrate"],
        "finish_system": row["finish_system"],
        "quantity": row["quantity"],
        "unit": "m²",
        "quantity_status": row["quantity_status"],
        "source_page": row["source_page"],
        "source_reference": "PB Auto Geometry v1.2.19 · " + row["source_reference"],
        "inclusion_status": row["inclusion_status"],
        "confidence": "Documented",
        "notes": row["notes"],
        "row_role": row["row_role"],
    }
    persisted_report = verify_sealed_customer_output(run, [persisted])
    assert persisted_report.verified_quantity_ids == (
        run.quantities[0].quantity_id,
    )


def test_floor_finish_seal_rejects_one_occurrence_on_two_physical_floors() -> None:
    original = _floor()
    other = replace(
        original,
        canonical_floor_id="floor-2",
        physical_floor_surface_id="floor-2",
        room_entity_id="room-2",
        source_room_face_record_id="face-2",
    )
    first = _quantity()
    second = replace(
        first,
        quantity_id="floor-finish-q2",
        semantic_key="floor_finish_area:floor-2:FT1:tile",
        input_entity_ids=("floor-2",),
        metadata={
            **dict(first.metadata),
            "canonical_floor_id": "floor-2",
            "physical_floor_surface_id": "floor-2",
            "source_room_face_record_id": "face-2",
        },
    )
    claim = replace(
        _claim(), canonical_floors=(original, other),
        floor_finish_quantity_evidence=(first, second),
    )
    with pytest.raises(
        SourceClosedRunConflictError,
        match="source occurrence has competing physical floors",
    ):
        seal_live_floor_finish_area_run(
            claim, workspace_id=1, project_id="project-1",
        )


def test_floor_finish_seal_rejects_multiple_quantities_for_one_floor() -> None:
    first = _quantity()
    second = replace(
        first,
        quantity_id="floor-finish-q2",
        semantic_key="floor_finish_area:floor-1:FT2:tile",
        metadata={
            **dict(first.metadata),
            "finish_occurrence_record_id": "occ-2",
        },
    )
    claim = replace(
        _claim(),
        floor_finish_quantity_evidence=(first, second),
    )
    with pytest.raises(
        SourceClosedRunConflictError,
        match="canonical floor has competing finish area quantities",
    ):
        seal_live_floor_finish_area_run(
            claim, workspace_id=1, project_id="project-1",
        )


@pytest.mark.parametrize(
    "receipt",
    ("finish_occurrence_record_id", "finish_definition_record_id"),
)
def test_floor_finish_seal_rejects_missing_source_semantic_receipt(receipt: str) -> None:
    quantity = _quantity()
    invalid = replace(
        quantity,
        metadata={**dict(quantity.metadata), receipt: ""},
    )
    claim = replace(_claim(), floor_finish_quantity_evidence=(invalid,))
    with pytest.raises(
        SourceClosedRunConflictError,
        match="source occurrence/definition receipt is missing",
    ):
        seal_live_floor_finish_area_run(
            claim, workspace_id=1, project_id="project-1",
        )


@pytest.mark.parametrize(
    ("changes", "reason"),
    (
        ({"unit": "ft2"}, "FIRM m2"),
        ({"status": AuthorityStatus.BLOCKED.value}, "FIRM m2"),
    ),
)
def test_floor_finish_seal_requires_firm_metric_area_quantity(
    changes: dict, reason: str,
) -> None:
    invalid = replace(_quantity(), **changes)
    claim = replace(_claim(), floor_finish_quantity_evidence=(invalid,))
    with pytest.raises(SourceClosedRunConflictError, match=reason):
        seal_live_floor_finish_area_run(
            claim, workspace_id=1, project_id="project-1",
        )


@pytest.mark.parametrize(
    ("receipt_key", "reason"),
    (
        ("source_room_face_record_id", "source room face mismatch"),
        ("page_no", "source page mismatch"),
    ),
)
def test_floor_finish_seal_rejects_stale_source_face_or_page(
    receipt_key: str, reason: str,
) -> None:
    quantity = _quantity()
    stale = replace(
        quantity,
        metadata={**dict(quantity.metadata), receipt_key: "foreign-source"},
    )
    claim = replace(_claim(), floor_finish_quantity_evidence=(stale,))
    with pytest.raises(SourceClosedRunConflictError, match=reason):
        seal_live_floor_finish_area_run(
            claim, workspace_id=1, project_id="project-1",
        )


def test_floor_finish_seal_rejects_alias_canonical_ids_for_same_physical_floor() -> None:
    original = _floor()
    alias = replace(
        original,
        canonical_floor_id="floor-alias",
        # Replayed source owned by the same physical floor, not a second one.
        physical_floor_surface_id=original.physical_floor_surface_id,
    )
    first = _quantity()
    alias_quantity = replace(
        first,
        quantity_id="floor-finish-alias-q2",
        semantic_key="floor_finish_area:floor-alias:FT2:tile",
        input_entity_ids=(alias.canonical_floor_id,),
        metadata={
            **dict(first.metadata),
            "canonical_floor_id": alias.canonical_floor_id,
            "finish_occurrence_record_id": "occ-alias",
        },
    )
    claim = replace(
        _claim(),
        canonical_floors=(original, alias),
        floor_finish_quantity_evidence=(first, alias_quantity),
    )
    with pytest.raises(
        SourceClosedRunConflictError,
        match="physical floor has competing finish area quantities",
    ):
        seal_live_floor_finish_area_run(
            claim, workspace_id=1, project_id="project-1",
        )


@pytest.mark.parametrize(
    ("receipt", "value"),
    (
        ("finish_occurrence_evidence_id", ""),
        ("finish_occurrence_evidence_id", "foreign-evidence"),
    ),
)
def test_floor_finish_seal_requires_exact_source_occurrence_witness(
    receipt: str, value: str,
) -> None:
    original = _quantity()
    altered = replace(
        original,
        metadata={**dict(original.metadata), receipt: value},
    )
    claim = replace(_claim(), floor_finish_quantity_evidence=(altered,))
    with pytest.raises(
        SourceClosedRunConflictError,
        match="occurrence evidence receipt mismatch",
    ):
        seal_live_floor_finish_area_run(
            claim, workspace_id=1, project_id="project-1",
        )


def test_floor_finish_seal_cannot_use_missing_floor_occurrence_witness() -> None:
    original = _floor()
    replayed = replace(
        original,
        evidence_ids=tuple(
            source for source in original.evidence_ids if source != "ev-occ"
        ),
    )
    claim = replace(_claim(replayed))
    with pytest.raises(
        SourceClosedRunConflictError,
        match="occurrence evidence receipt mismatch",
    ):
        seal_live_floor_finish_area_run(
            claim, workspace_id=1, project_id="project-1",
        )


@pytest.mark.parametrize("evidence", (
    ("ev-area", "ev-occ", "ev-occ", "ev-def"),
    ("ev-area", "ev-occ", "   ", "ev-def"),
    ("ev-area", "", "ev-occ", "ev-def"),
    (),
))
def test_floor_finish_source_seal_rejects_incomplete_or_duplicate_evidence(evidence):
    claim = _claim()
    altered_quantity = copy(claim.floor_finish_quantity_evidence[0])
    object.__setattr__(altered_quantity, "evidence_ids", evidence)
    altered_claim = replace(claim, floor_finish_quantity_evidence=(altered_quantity,))
    with pytest.raises(SourceClosedRunConflictError):
        build_live_floor_finish_area_source_traces(
            altered_claim, workspace_id=1, project_id="project-1",
        )
    assert len(build_live_floor_finish_area_source_traces(
        claim, workspace_id=1, project_id="project-1",
    )) == 1


@pytest.mark.parametrize("points", (
    ((0., 0.), (float("nan"), 0.), (2., 2.)),
    ((0., 0.), (float("inf"), 0.), (2., 2.)),
    ((1., 1.), (1., 2.), (1., 3.)),
    ((1., 1.), (2., 1.)),
))
def test_floor_finish_source_seal_rejects_invalid_source_polygon(points):
    altered_floor = replace(_floor(), polygon_pdf_pts=points)
    with pytest.raises(SourceClosedRunConflictError, match="source polygon is invalid"):
        build_live_floor_finish_area_source_traces(
            _claim(altered_floor), workspace_id=1, project_id="project-1",
        )


def test_floor_finish_cannot_seal_without_complete_original_physical_room_face():
    for floor in (
        replace(_floor(), geometry_complete=False),
        replace(_floor(), polygon_pdf_pts=()),
    ):
        with pytest.raises(SourceClosedRunConflictError, match="polygon is invalid or incomplete"):
            build_live_floor_finish_area_source_traces(
                _claim(floor), workspace_id=1, project_id="project-1",
            )


@pytest.mark.parametrize("authority", (
    "pdf_scaled", "model_derived", "user_corrected", "",
))
def test_floor_finish_seal_cannot_relabel_metric_measurement_authority(authority):
    claim = _claim()
    # Replayed sealed evidence must be tested at the export boundary;
    # a blank authority is already rejected by QuantityEvidence.__post_init__.
    forged = copy(claim.floor_finish_quantity_evidence[0])
    object.__setattr__(forged, "authority", authority)
    with pytest.raises(SourceClosedRunConflictError, match="metric authority disagrees"):
        build_live_floor_finish_area_source_traces(
            replace(claim, floor_finish_quantity_evidence=(forged,)),
            workspace_id=1, project_id="project-1",
        )


def test_floor_finish_customer_projection_uses_canonical_not_physical_floor_join():
    original = _floor()
    physical_id = "physical-floor-from-source-face-distinct"
    floor = replace(original, physical_floor_surface_id=physical_id)
    quantity = _quantity()
    corrected = replace(
        quantity,
        metadata={
            **dict(quantity.metadata),
            "physical_floor_surface_id": physical_id,
        },
    )
    claim = replace(
        _claim(floor),
        floor_finish_quantity_evidence=(corrected,),
    )
    sealed = seal_live_floor_finish_area_run(
        claim, workspace_id=1, project_id="project-1",
    )
    assert len(sealed.quantities) == 1
    rows = project_live_floor_finish_customer_rows(
        claim, workspace_id=1, project_id="project-1",
    )
    assert len(rows) == 1
    assert rows[0]["quantity_id"] == corrected.quantity_id
    assert rows[0]["location"] == floor.room_entity_id
    assert rows[0]["finish_system"] == "tile"
    assert verify_sealed_customer_output(sealed, rows).verified_quantity_ids == (
        corrected.quantity_id,
    )


@pytest.mark.parametrize("dimensions", (
    (), ("dim-h-source",), ("dim-h-source", "dim-h-source"),
    ("dim-h-source", ""), "dim-h-source", None,
))
def test_floor_finish_customer_rejects_unowned_figured_measurement(dimensions):
    claim = _claim()
    original = claim.floor_finish_quantity_evidence[0]
    forged = replace(
        original,
        metadata={**dict(original.metadata), "figured_dimension_ids": dimensions},
    )
    altered = replace(claim, floor_finish_quantity_evidence=(forged,))
    # The recovered direct source seal now rejects these before the customer
    # adapter. Both public entry points must preserve the same negative.
    for issue in (seal_live_floor_finish_area_run,
                  project_live_floor_finish_customer_rows):
        with pytest.raises(SourceClosedRunConflictError,
                           match="lacks exact figured dimension pair"):
            issue(altered, workspace_id=1, project_id="project-1")
    assert claim.floor_finish_quantity_evidence == (original,)


def test_floor_finish_customer_retains_two_original_figured_dimensions():
    claim = _claim()
    rows = project_live_floor_finish_customer_rows(
        claim, workspace_id=1, project_id="project-1",
    )
    assert len(rows) == 1
    assert rows[0]["measurement_method"] == "figured_dimension"
    assert set(rows[0]["figured_dimension_ids"]) == {
        "dim-h-source", "dim-v-source",
    }


@pytest.mark.parametrize(
    "invalid",
    ("foreign_family", "foreign_object", "padded_source_id", "blank_source_id"),
)
def test_floor_finish_customer_does_not_hide_invalid_original_inventory(invalid):
    """Even an otherwise empty projection must reject foreign source identities."""
    original = replace(
        _quantity(), abstained=True, value=None,
        blocking_reasons=("source_unresolved",),
    )
    if invalid == "foreign_family":
        record = replace(original, family="ceiling_area")
    elif invalid == "foreign_object":
        record = object()
    elif invalid == "padded_source_id":
        record = replace(original, quantity_id=" floor-finish-q1 ")
    else:
        # Original constructors reject empty IDs. Model an adversarial
        # corrupted in-memory receipt *after* legitimate original creation.
        record = replace(original)
        object.__setattr__(record, "quantity_id", "")
    claim = replace(_claim(), floor_finish_quantity_evidence=(record,))
    error = TypeError if invalid == "foreign_object" else SourceClosedRunConflictError
    with pytest.raises(error):
        project_live_floor_finish_customer_rows(
            claim, workspace_id=1, project_id="project-1"
        )


def test_floor_finish_customer_cannot_hide_duplicate_abstained_source_id():
    original = replace(
        _quantity(), value=None, abstained=True,
        blocking_reasons=("source_unresolved",),
    )
    claim = replace(_claim(), floor_finish_quantity_evidence=(original, original))
    with pytest.raises(
        SourceClosedRunConflictError, match="duplicate_original_floor_finish_quantity_id"
    ):
        project_live_floor_finish_customer_rows(
            claim, workspace_id=1, project_id="project-1"
        )


def test_floor_finish_customer_legitimate_abstained_only_inventory_stays_empty():
    source = replace(
        _quantity(), value=None, abstained=True,
        blocking_reasons=("original_source_unresolved",),
    )
    claim = replace(_claim(), floor_finish_quantity_evidence=(source,))
    assert project_live_floor_finish_customer_rows(
        claim, workspace_id=1, project_id="project-1"
    ) == ()


@pytest.mark.parametrize("alias", [True, 1, 1.0, " 1", "1 ", "", None])
def test_floor_finish_source_page_metadata_rejects_untyped_or_trimmed_aliases(alias):
    claim = _claim()
    quantity = claim.floor_finish_quantity_evidence[0]
    tampered = replace(
        quantity,
        metadata={**dict(quantity.metadata), "page_no": alias},
    )
    with pytest.raises(SourceClosedRunConflictError, match="source page mismatch"):
        seal_live_floor_finish_area_run(
            replace(claim, floor_finish_quantity_evidence=(tampered,)),
            workspace_id=1,
            project_id="project-1",
        )


@pytest.mark.parametrize("alias", [True, 1, 1.0, " 1", "1 ", "", None])
def test_floor_finish_canonical_page_rejects_untyped_or_trimmed_aliases(alias):
    with pytest.raises(SourceClosedRunConflictError, match="source page mismatch"):
        seal_live_floor_finish_area_run(
            _claim(replace(_floor(), page_id=alias)),
            workspace_id=1,
            project_id="project-1",
        )


@pytest.mark.parametrize("stolen_identity", (
    "finish_occurrence_record_id", "finish_occurrence_evidence_id",
))
def test_original_abstained_source_claim_cannot_fund_new_firm_floor_finish(
    stolen_identity,
):
    """A failed physical claimant still owns a competing original source mark."""
    firm = _quantity()
    rival_meta = dict(firm.metadata)
    other_key = (
        "finish_occurrence_evidence_id"
        if stolen_identity == "finish_occurrence_record_id"
        else "finish_occurrence_record_id"
    )
    rival_meta[other_key] = "originally-independent-source-receipt"
    denied = replace(
        firm, quantity_id="floor-finish-original-abstained-rival",
        abstained=True, value=None,
        blocking_reasons=("original_room_identity_ambiguous",),
        metadata=rival_meta,
    )
    claim = replace(
        _claim(), floor_finish_quantity_evidence=(firm, denied),
    )
    for produce in (
        seal_live_floor_finish_area_run,
        project_live_floor_finish_customer_rows,
    ):
        with pytest.raises(
            SourceClosedRunConflictError,
            match="original material source owner contested by an abstained quantity",
        ):
            produce(claim, workspace_id=1, project_id="project-1")


@pytest.mark.parametrize("foreign_field,foreign_value", (
    ("source_sha256", "b"*64),
    ("revision_id", "independent-original-revision"),
))
def test_foreign_source_abstained_receipt_not_a_false_finish_collision(
    foreign_field, foreign_value,
):
    firm = _quantity()
    rival = replace(
        firm, quantity_id="independent-foreign-source-rival",
        abstained=True, value=None,
        blocking_reasons=("foreign_source_unmeasured",),
        metadata={**dict(firm.metadata), foreign_field: foreign_value},
    )
    claim = replace(
        _claim(), floor_finish_quantity_evidence=(rival,firm),
    )
    sealed=seal_live_floor_finish_area_run(
        claim, workspace_id=1, project_id="project-1",
    )
    assert len(sealed.quantities)==1
    rows=project_live_floor_finish_customer_rows(
        claim, workspace_id=1, project_id="project-1",
    )
    assert len(rows)==1
    assert rows[0]["quantity_id"]==firm.quantity_id


def test_different_abstained_original_material_mark_keeps_signed_floor():
    firm=_quantity()
    denied=replace(
        firm,quantity_id="independent-abstained-material",
        abstained=True,value=None,
        blocking_reasons=("unproven_other_floor",),
        metadata={
            **dict(firm.metadata),
            "finish_occurrence_record_id":"independent-mark",
            "finish_occurrence_evidence_id":"independent-native-word",
        },
    )
    claim=replace(_claim(),floor_finish_quantity_evidence=(firm,denied))
    assert len(seal_live_floor_finish_area_run(
        claim,workspace_id=1,project_id="project-1"
    ).quantities)==1
    assert len(project_live_floor_finish_customer_rows(
        claim,workspace_id=1,project_id="project-1"
    ))==1


@pytest.mark.parametrize("bad_root", (
    {"source_sha256": None},
    {"source_sha256": "not-a-sha"},
    {"revision_id": None},
    {"revision_id": " unresolved-revision "},
))
@pytest.mark.parametrize("stolen_identity", (
    "finish_occurrence_record_id", "finish_occurrence_evidence_id",
))
@pytest.mark.parametrize("reverse", (False, True))
def test_unresolved_source_root_must_not_hide_abstained_original_finish_rival(
    bad_root, stolen_identity, reverse,
):
    """Unknown PDF/revision is not proof a reused native mark is foreign."""
    firm = _quantity()
    metadata = dict(firm.metadata)
    metadata.update(bad_root)
    other = (
        "finish_occurrence_evidence_id"
        if stolen_identity == "finish_occurrence_record_id"
        else "finish_occurrence_record_id"
    )
    metadata[other] = "independently-owned-other-source-identity"
    rival = replace(
        firm,
        quantity_id="unresolved-original-floor-finish-rival",
        value=None,
        abstained=True,
        blocking_reasons=("source_original_root_unavailable",),
        metadata=metadata,
    )
    original = (rival, firm) if reverse else (firm, rival)
    claim = replace(_claim(), floor_finish_quantity_evidence=original)
    for output in (seal_live_floor_finish_area_run,
                   project_live_floor_finish_customer_rows):
        with pytest.raises(
            SourceClosedRunConflictError,
            match="original material source owner contested by an abstained quantity",
        ):
            output(claim, workspace_id=1, project_id="project-1")


@pytest.mark.parametrize("unresolved_root", (
    {"source_sha256": None},
    {"revision_id": None},
))
def test_unresolved_root_unrelated_original_mark_does_not_veto_firm(
    unresolved_root,
):
    firm = _quantity()
    unrelated = replace(
        firm,
        quantity_id="unresolved-but-distinct-mark",
        value=None,
        abstained=True,
        blocking_reasons=("source_root_not_verified",),
        metadata={
            **dict(firm.metadata),
            **unresolved_root,
            "finish_occurrence_record_id": "independent-occurrence",
            "finish_occurrence_evidence_id": "independent-evidence",
        },
    )
    claim = replace(
        _claim(), floor_finish_quantity_evidence=(unrelated, firm)
    )
    signed = seal_live_floor_finish_area_run(
        claim, workspace_id=1, project_id="project-1",
    )
    rows = project_live_floor_finish_customer_rows(
        claim, workspace_id=1, project_id="project-1",
    )
    assert len(signed.quantities) == len(rows) == 1
    assert rows[0]["quantity_id"] == firm.quantity_id

def _two_original_floor_finish_claims(
    *,
    second_sha: str = "a" * 64,
    second_revision: str = "rev-1",
    second_occurrence: str = "occ-1",
    second_observation: str = "ev-occ",
) -> LivePhysicalNetWallClaim:
    """Two distinct canonical floors; local PDF IDs may legitimately repeat."""
    first_floor = _floor()
    second_floor = replace(
        first_floor,
        canonical_floor_id="floor-2",
        physical_floor_surface_id="floor-2",
        room_entity_id="room-2",
        document_id=(
            "doc-2"
            if (second_sha, second_revision)
            != (first_floor.source_sha256, first_floor.revision_id)
            else "doc-1"
        ),
        revision_id=second_revision,
        source_sha256=second_sha,
        source_room_face_record_id="face-2",
        evidence_ids=("ev-room", "ev-area", second_observation, "ev-def"),
    )
    first = _quantity()
    second = replace(
        first,
        quantity_id="floor-finish-q2",
        semantic_key="floor_finish_area:floor-2:FT1:tile",
        input_entity_ids=("floor-2",),
        evidence_ids=("ev-area", second_observation, "ev-def"),
        metadata={
            **dict(first.metadata),
            "source_sha256": second_sha,
            "revision_id": second_revision,
            "canonical_floor_id": "floor-2",
            "physical_floor_surface_id": "floor-2",
            "source_room_face_record_id": "face-2",
            "finish_occurrence_record_id": second_occurrence,
            "finish_occurrence_evidence_id": second_observation,
        },
    )
    return replace(
        _claim(),
        canonical_floors=(first_floor, second_floor),
        floor_finish_quantity_evidence=(first, second),
    )


def _finish_rooms(floors):
    return tuple(
        LiveCanonicalRoomObject(
            canonical_room_id=floor.room_entity_id,
            physical_room_id=floor.room_entity_id,
            document_id=floor.document_id,
            revision_id=floor.revision_id,
            source_sha256=floor.source_sha256,
            snapshot_id=floor.snapshot_id,
            page_id=floor.page_id,
            viewport_id=floor.viewport_id,
            decision_scope_id="original-plan-view",
            polygon_pdf_pts=floor.polygon_pdf_pts,
            bounding_wall_ids=(f"wall-{index}",),
            canonical_bounding_wall_ids=(f"wall-{index}",),
            wall_relationships_complete=True,
            area_page_pts2=floor.area_page_pts2,
            source_room_face_record_id=floor.source_room_face_record_id,
            evidence_ids=floor.evidence_ids,
            geometry_complete=True,
            metric_geometry_complete=True,
        )
        for index, floor in enumerate(floors, start=1)
    )


def _finished_wall(wall_id):
    return SimpleNamespace(
        canonical_wall_id=wall_id,
        role="internal_finished_wall_face",
        physical_identity_resolved=True,
        document_id="doc-1", revision_id="rev-1", source_sha256="a" * 64,
        snapshot_id="snap-1", page_id="1",
    )


@pytest.mark.parametrize("wall_role, identity_resolved, reason", (
    (None, False, "floor_finish_bounding_wall_authority_incomplete"),
    ("wall_centerline", True, "floor_finish_bounding_wall_not_finished_face"),
    ("internal_finished_wall_face", False, "floor_finish_bounding_wall_identity_unresolved"),
))
@pytest.mark.parametrize("reverse", (False, True))
def test_unverified_floor_wall_keeps_independent_signed_finish(wall_role, identity_resolved, reason, reverse):
    claim = _two_original_floor_finish_claims(
        second_occurrence="occ-2", second_observation="ev-occ-2",
    )
    valid, unverified = claim.floor_finish_quantity_evidence
    claim = replace(claim, canonical_floors=tuple(
        replace(floor, bounding_wall_ids=(f"wall-{index}",),
                canonical_bounding_wall_ids=(f"wall-{index}",))
        for index, floor in enumerate(claim.canonical_floors, 1)
    ))
    rooms = _finish_rooms(claim.canonical_floors)
    if wall_role is None:
        rooms = (rooms[0], replace(
            rooms[1],
            canonical_bounding_wall_ids=(),
            bounding_wall_ids=(),
            wall_relationships_complete=False,
        ))
    walls = {
        "wall-1": _finished_wall("wall-1"),
    }
    if wall_role is not None:
        walls["wall-2"] = SimpleNamespace(
            canonical_wall_id="wall-2", role=wall_role, physical_identity_resolved=identity_resolved,
            document_id="doc-1", revision_id="rev-1", source_sha256="a"*64, snapshot_id="snap-1", page_id="1",
        )
    source_quantities = (unverified, valid) if reverse else (valid, unverified)
    claim = replace(
        claim,
        canonical_rooms=rooms,
        canonical_walls=tuple(walls.values()),
        floor_finish_quantity_evidence=source_quantities,
    )
    with pytest.raises(SourceClosedRunConflictError, match="floor-finish bounding wall"):
        seal_live_floor_finish_area_run(claim, workspace_id=1, project_id="independent-plan")

    recovered = quarantine_unverified_floor_finish_boundaries(
        source_quantities, floors=claim.canonical_floors, rooms=rooms, walls_by_id=walls,
    )
    retained, abstained = tuple(reversed(recovered)) if reverse else recovered
    assert retained is valid
    assert abstained.abstained and abstained.value is None
    assert abstained.blocking_reasons == (reason,)
    assert abstained.quantity_id == unverified.quantity_id
    assert abstained.evidence_ids == unverified.evidence_ids
    assert abstained.metadata == unverified.metadata
    assert not unverified.abstained

    clean = replace(claim, floor_finish_quantity_evidence=(valid,))
    validated = replace(claim, floor_finish_quantity_evidence=recovered)
    sealed = seal_live_floor_finish_area_run(validated, workspace_id=1, project_id="independent-plan")
    assert sealed == seal_live_floor_finish_area_run(clean, workspace_id=1, project_id="independent-plan")
    rows = project_live_floor_finish_customer_rows(validated, workspace_id=1, project_id="independent-plan")
    assert verify_sealed_customer_output(sealed, rows).verified_quantity_ids == (valid.quantity_id,)


@pytest.mark.parametrize("missing", ("floors", "rooms", "walls", "boundary_ids", "wall_relationships"))
def test_live_floor_finish_requires_owned_boundaries(missing):
    floor = _floor()
    room, = _finish_rooms((floor,))
    finish = _quantity()
    plain_area = replace(finish, quantity_id="plain-area", family="floor_area")
    prior_abstention = replace(
        finish, quantity_id="already-abstained", abstained=True, value=None,
        blocking_reasons=("material_unresolved",),
    )
    if missing == "boundary_ids":
        room = replace(room, canonical_bounding_wall_ids=(), bounding_wall_ids=())
    elif missing == "wall_relationships":
        room = replace(room, wall_relationships_complete=False)
    recovered, retained_area, retained_abstention = quarantine_unverified_floor_finish_boundaries(
        (finish, plain_area, prior_abstention),
        floors=() if missing == "floors" else (floor,),
        rooms=() if missing == "rooms" else (room,),
        walls_by_id={} if missing == "walls" else {"wall-1": _finished_wall("wall-1")},
    )
    reason = {
        "floors": "floor_finish_canonical_floor_owner_missing",
        "rooms": "floor_finish_canonical_room_owner_missing",
        "walls": "floor_finish_bounding_wall_authority_incomplete",
        "boundary_ids": "floor_finish_bounding_wall_authority_incomplete",
        "wall_relationships": "floor_finish_boundary_wall_relationships_incomplete",
    }[missing]
    assert recovered == replace(
        finish, abstained=True, value=None, confidence=0.0,
        status=EvidenceResolutionStatus.ABSTAINED.value, blocking_reasons=(reason,),
    )
    assert retained_area is plain_area
    assert retained_abstention is prior_abstention


@pytest.mark.parametrize("fault, reason", (
    ("no_floor_claim", "floor_finish_canonical_floor_scope_missing"),
    ("multiple_floor_claims", "floor_finish_canonical_floor_scope_missing"),
    ("missing_floor", "floor_finish_canonical_floor_owner_missing"),
    ("duplicate_floor", "floor_finish_canonical_floor_owner_ambiguous"),
    ("missing_room", "floor_finish_canonical_room_owner_missing"),
    ("duplicate_room", "floor_finish_canonical_room_owner_ambiguous"),
))
def test_live_floor_finish_owner_failure_preserves_unrelated_signed_and_customer_rows(fault, reason):
    claim = _two_original_floor_finish_claims(
        second_occurrence="occ-2", second_observation="ev-occ-2",
    )
    known, affected = claim.floor_finish_quantity_evidence
    floors = tuple(
        replace(floor, bounding_wall_ids=(f"wall-{index}",),
                canonical_bounding_wall_ids=(f"wall-{index}",))
        for index, floor in enumerate(claim.canonical_floors, 1)
    )
    rooms = _finish_rooms(floors)
    walls = {key: _finished_wall(key) for key in ("wall-1", "wall-2")}
    clean = replace(
        claim, canonical_floors=floors[:1], canonical_rooms=rooms[:1],
        canonical_walls=(walls["wall-1"],), floor_finish_quantity_evidence=(known,),
    )
    if fault == "no_floor_claim":
        affected = replace(affected, input_entity_ids=())
    elif fault == "multiple_floor_claims":
        affected = replace(affected, input_entity_ids=("floor-1", "floor-2"))
    elif fault == "missing_floor":
        floors = floors[:1]
    elif fault == "duplicate_floor":
        floors += (replace(floors[1], source_room_face_record_id="foreign-face"),)
    elif fault == "missing_room":
        rooms = rooms[:1]
    elif fault == "duplicate_room":
        rooms += (replace(rooms[1], source_room_face_record_id="foreign-face"),)

    quantities = quarantine_unverified_floor_finish_boundaries(
        (affected, known), floors=floors, rooms=rooms, walls_by_id=walls,
    )
    assert quantities[0] == replace(
        affected, abstained=True, value=None, confidence=0.0,
        status=EvidenceResolutionStatus.ABSTAINED.value, blocking_reasons=(reason,),
    )
    assert quantities[1] is known
    validated = replace(
        claim, canonical_floors=floors, canonical_rooms=rooms,
        canonical_walls=tuple(walls.values()), floor_finish_quantity_evidence=quantities,
    )
    for output in (seal_live_floor_finish_area_run, project_live_floor_finish_customer_rows):
        assert output(validated, workspace_id=1, project_id="independent-plan") == output(
            clean, workspace_id=1, project_id="independent-plan",
        )


@pytest.mark.parametrize("source_root", (
    ("b" * 64, "rev-1"),
    ("a" * 64, "rev-2"),
    ("b" * 64, "rev-2"),
))
@pytest.mark.parametrize("reverse", (False, True))
def test_independent_original_source_local_finish_marks_seal_both_customer_rows(
    source_root, reverse,
):
    """A foreign verified SHA/revision is not a rival for local mark IDs."""
    claim = _two_original_floor_finish_claims(
        second_sha=source_root[0], second_revision=source_root[1],
    )
    if reverse:
        claim = replace(
            claim,
            canonical_floors=tuple(reversed(claim.canonical_floors)),
            floor_finish_quantity_evidence=tuple(
                reversed(claim.floor_finish_quantity_evidence)
            ),
        )
    run = seal_live_floor_finish_area_run(
        claim, workspace_id=1, project_id="project-1",
    )
    rows = project_live_floor_finish_customer_rows(
        claim, workspace_id=1, project_id="project-1",
    )
    assert {q.quantity_id for q in run.quantities} == {
        "floor-finish-q1", "floor-finish-q2",
    }
    assert {r["quantity_id"] for r in rows} == {
        "floor-finish-q1", "floor-finish-q2",
    }
    verified = verify_sealed_customer_output(run, rows)
    assert verified.valid_quantity_count == 2
    assert verified.customer_row_count == 2


@pytest.mark.parametrize("reverse", (False, True))
@pytest.mark.parametrize("second_occurrence,second_observation,expected", (
    ("occ-1", "ev-occ", "source occurrence has competing physical floors"),
    ("independent-occ", "ev-occ", "original observation has competing physical floors"),
    ("occ-1", "independent-ev", "source occurrence has competing physical floors"),
))
def test_same_original_source_finish_owner_rivals_remain_blocked(
    reverse, second_occurrence, second_observation, expected,
):
    claim = _two_original_floor_finish_claims(
        second_occurrence=second_occurrence,
        second_observation=second_observation,
    )
    if reverse:
        claim = replace(
            claim,
            canonical_floors=tuple(reversed(claim.canonical_floors)),
            floor_finish_quantity_evidence=tuple(
                reversed(claim.floor_finish_quantity_evidence)
            ),
        )
    for output in (
        seal_live_floor_finish_area_run,
        project_live_floor_finish_customer_rows,
    ):
        with pytest.raises(SourceClosedRunConflictError, match=expected):
            output(claim, workspace_id=1, project_id="project-1")


@pytest.mark.parametrize("invalid_revision", ("", " rev-2 ", None, True))
def test_unproved_revision_never_licenses_independent_original_mark(
    invalid_revision,
):
    claim = _two_original_floor_finish_claims(
        second_sha="b" * 64, second_revision=invalid_revision,
    )
    for output in (
        seal_live_floor_finish_area_run,
        project_live_floor_finish_customer_rows,
    ):
        with pytest.raises(SourceClosedRunConflictError, match="revision mismatch"):
            output(claim, workspace_id=1, project_id="project-1")

@pytest.mark.parametrize("reverse", (False, True))
def test_same_document_cannot_mix_source_revisions_even_when_mark_roots_differ(
    reverse,
):
    """The downstream sealed-run document snapshot veto must remain intact."""
    claim = _two_original_floor_finish_claims(
        second_sha="a" * 64, second_revision="rev-2",
    )
    second = replace(claim.canonical_floors[1], document_id="doc-1")
    claim = replace(claim, canonical_floors=(claim.canonical_floors[0], second))
    if reverse:
        claim = replace(
            claim,
            canonical_floors=tuple(reversed(claim.canonical_floors)),
            floor_finish_quantity_evidence=tuple(
                reversed(claim.floor_finish_quantity_evidence)
            ),
        )
    for output in (
        seal_live_floor_finish_area_run,
        project_live_floor_finish_customer_rows,
    ):
        with pytest.raises(
            SourceClosedRunConflictError,
            match="conflicting sealed source revisions or snapshots",
        ):
            output(claim, workspace_id=1, project_id="project-1")
