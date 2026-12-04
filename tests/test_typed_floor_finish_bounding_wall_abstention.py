"""Synthetic tests for typed FloorFinishBoundingWallAuthorityIncompleteError and handoff abstention."""
from __future__ import annotations

from dataclasses import replace
from pathlib import Path
from types import SimpleNamespace

import fitz
import pytest

from pb_geometry_takeoff_model import AuthorityStatus, MeasurementAuthorityType
from pb_live_canonical_floor_surface import LiveCanonicalFloorSurfaceObject
from pb_live_external_physical_net_wall_publication import (
    LiveExternalPhysicalNetWallPublication,
)
from pb_live_floor_finish_area_source_closed_export import (
    FLOOR_FINISH_BOUNDING_WALL_AUTHORITY_INCOMPLETE,
    FloorFinishBoundingWallAuthorityIncompleteError,
    build_live_floor_finish_area_source_traces,
)
from pb_live_physical_net_wall_integration import LivePhysicalNetWallClaim
from pb_migration_contracts import EvidenceResolutionStatus, QuantityEvidence
from pb_source_closed_run_export import SourceClosedRunConflictError
import tools.run_source_closed_project_handoff as handoff


def _make_minimal_pdf(tmp_path: Path) -> Path:
    pdf_path = tmp_path / "synthetic_plan.pdf"
    doc = fitz.open()
    page = doc.new_page(width=400, height=300)
    page.insert_text((50, 50), "FLOOR PLAN")
    doc.save(str(pdf_path))
    doc.close()
    return pdf_path


def _make_claim(
    *,
    sha: str,
    walls: tuple,
    room_bounding_ids: tuple[str, ...],
    canonical_bounding_ids: tuple[str, ...] = (),
    claim_status=EvidenceResolutionStatus.CANDIDATE,
    wall_status=EvidenceResolutionStatus.CANDIDATE,
    room_status=EvidenceResolutionStatus.CANDIDATE,
    floor_status=EvidenceResolutionStatus.CORROBORATED,
    unresolved_walls: tuple[str, ...] = ("wall_missing_1",),
) -> LivePhysicalNetWallClaim:
    ring = ((10.0, 10.0), (20.0, 10.0), (20.0, 20.0), (10.0, 20.0))
    room = SimpleNamespace(
        canonical_room_id="room-1",
        document_id="doc-1",
        revision_id="rev-1",
        source_sha256=sha,
        snapshot_id="snap-1",
        page_id="1",
        source_room_face_record_id="face-1",
        viewport_id="vp-1",
        polygon_pdf_pts=ring,
        canonical_bounding_wall_ids=canonical_bounding_ids,
        bounding_wall_ids=room_bounding_ids,
    )
    floor = LiveCanonicalFloorSurfaceObject(
        canonical_floor_id="floor-1",
        physical_floor_surface_id="floor-1",
        room_entity_id="room-1",
        document_id="doc-1",
        revision_id="rev-1",
        source_sha256=sha,
        snapshot_id="snap-1",
        page_id="1",
        viewport_id="vp-1",
        polygon_pdf_pts=ring,
        area_page_pts2=100.0,
        bounding_wall_ids=room_bounding_ids,
        canonical_bounding_wall_ids=canonical_bounding_ids,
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
    qty = QuantityEvidence(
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
            "source_sha256": sha,
            "revision_id": "rev-1",
            "page_no": "1",
            "viewport_id": "vp-1",
            "canonical_floor_id": "floor-1",
            "physical_floor_surface_id": "floor-1",
            "source_room_face_record_id": "face-1",
            "finish_code": "FT1",
            "semantic_finish": "tile",
            "support_snapshot_id": "semantic-snap-1",
            "support_page_id": "1",
            "support_viewport_id": "finish-vp",
            "finish_definition_record_id": "def-1",
            "finish_occurrence_record_id": "occ-1",
            "finish_occurrence_evidence_id": "ev-occ",
            "source_dimension_page_id": "1",
            "figured_dimension_ids": ("dim-h-source", "dim-v-source"),
        },
    )
    pub = LiveExternalPhysicalNetWallPublication(
        revision_id="rev-1",
        status=EvidenceResolutionStatus.ABSTAINED,
        reason_codes=("test_abstained",),
        quantity_evidence=None,
        canonical_walls=(),
        external_wall_ids=(),
        gross_geometry_record_ids=(),
        whole_wall_role_record_ids=(),
        physical_void_record_ids=(),
        opening_universe_record_ids=(),
    )
    return LivePhysicalNetWallClaim(
        status=claim_status,
        reason_codes=("test_claim",),
        quantity_m2=None,
        source_pages=(),
        canonical_walls=walls,
        canonical_wall_status=wall_status,
        canonical_wall_reason_codes=("wall_candidate",),
        canonical_wall_source_pages=(1,),
        unresolved_wall_candidate_ids=unresolved_walls,
        canonical_openings=(),
        canonical_rooms=(room,),
        canonical_floors=(floor,),
        canonical_floor_status=floor_status,
        canonical_floor_reason_codes=("floor_ok",),
        canonical_floor_source_pages=(1,),
        canonical_room_status=room_status,
        canonical_room_reason_codes=("room_candidate",),
        canonical_room_source_pages=(1,),
        external_wall_ids=(),
        evidence_ids=(),
        quantity_id=None,
        confidence=0.0,
        publication=pub,
        floor_finish_quantity_evidence=(qty,),
    )


def test_incomplete_bounding_walls_raises_typed_subclass() -> None:
    """Missing bounding wall ID raises FloorFinishBoundingWallAuthorityIncompleteError (subclass of SourceClosedRunConflictError)."""
    sha = "a" * 64
    unrelated_wall = SimpleNamespace(
        canonical_wall_id="wall_other",
        role="internal_finished_wall_face",
        physical_identity_resolved=True,
    )
    claim = _make_claim(
        sha=sha,
        walls=(unrelated_wall,),
        room_bounding_ids=("wall_missing_1", "wall_missing_2"),
    )
    with pytest.raises(FloorFinishBoundingWallAuthorityIncompleteError) as exc_info:
        build_live_floor_finish_area_source_traces(claim, workspace_id=1, project_id="proj_synth")
    err = exc_info.value
    assert isinstance(err, SourceClosedRunConflictError)
    assert err.quantity_id == "floor-finish-q1"
    assert err.room_entity_id == "room-1"
    assert err.missing_bounding_wall_ids == ("wall_missing_1", "wall_missing_2")
    assert err.reason_code == FLOOR_FINISH_BOUNDING_WALL_AUTHORITY_INCOMPLETE


def test_non_internal_wall_role_and_unresolved_identity_raise_generic_conflict_only() -> None:
    """Other bounding-wall conflicts MUST NOT be classified as FloorFinishBoundingWallAuthorityIncompleteError."""
    sha = "b" * 64
    ext_wall = SimpleNamespace(
        canonical_wall_id="wall-1",
        role="external_wall",
        physical_identity_resolved=True,
    )
    claim = _make_claim(
        sha=sha,
        walls=(ext_wall,),
        room_bounding_ids=("wall-1",),
        canonical_bounding_ids=("wall-1",),
        unresolved_walls=(),
    )
    with pytest.raises(SourceClosedRunConflictError) as exc_info:
        build_live_floor_finish_area_source_traces(claim, workspace_id=1, project_id="proj_synth")
    assert type(exc_info.value) is SourceClosedRunConflictError
    assert not isinstance(exc_info.value, FloorFinishBoundingWallAuthorityIncompleteError)

    unresolved_id_wall = SimpleNamespace(
        canonical_wall_id="wall-1",
        role="internal_finished_wall_face",
        physical_identity_resolved=False,
    )
    claim2 = _make_claim(
        sha=sha,
        walls=(unresolved_id_wall,),
        room_bounding_ids=("wall-1",),
        canonical_bounding_ids=("wall-1",),
        unresolved_walls=(),
    )
    with pytest.raises(SourceClosedRunConflictError) as exc_info2:
        build_live_floor_finish_area_source_traces(claim2, workspace_id=1, project_id="proj_synth")
    assert type(exc_info2.value) is SourceClosedRunConflictError
    assert not isinstance(exc_info2.value, FloorFinishBoundingWallAuthorityIncompleteError)


def test_complete_bounding_walls_succeed_trace_export() -> None:
    """Complete authenticated bounding walls pass the wall-authority gate and produce traces."""
    sha = "c" * 64
    ok_wall = SimpleNamespace(
        canonical_wall_id="wall-1",
        role="internal_finished_wall_face",
        physical_identity_resolved=True,
        document_id="doc-1", revision_id="rev-1", source_sha256=sha,
        snapshot_id="snap-1", page_id="1",
    )
    claim = _make_claim(
        sha=sha,
        walls=(ok_wall,),
        room_bounding_ids=("wall-1",),
        canonical_bounding_ids=("wall-1",),
        claim_status=EvidenceResolutionStatus.CORROBORATED,
        wall_status=EvidenceResolutionStatus.CORROBORATED,
        room_status=EvidenceResolutionStatus.CORROBORATED,
        floor_status=EvidenceResolutionStatus.CORROBORATED,
        unresolved_walls=(),
    )
    claim.canonical_rooms[0].wall_relationships_complete = True
    traces = build_live_floor_finish_area_source_traces(claim, workspace_id=1, project_id="proj_synth")
    assert "floor-finish-q1" in traces


def test_handoff_catches_only_typed_abstention_continues_diagnostics_and_stays_unsealed(
    tmp_path: Path, monkeypatch
) -> None:
    """Live handoff catches FloorFinishBoundingWallAuthorityIncompleteError, runs unrelated families, and retains unsealed/no-score semantics."""
    pdf_path = _make_minimal_pdf(tmp_path)
    out_dir = tmp_path / "out"
    sha = handoff._sha256(pdf_path)

    unrelated_wall = SimpleNamespace(
        canonical_wall_id="wall_other",
        role="internal_finished_wall_face",
        physical_identity_resolved=True,
    )
    claim = _make_claim(
        sha=sha,
        walls=(unrelated_wall,),
        room_bounding_ids=("wall_missing_1",),
        unresolved_walls=("wall_missing_1", "wall_missing_2"),
    )
    ceiling_called = {"count": 0}

    monkeypatch.setattr(handoff, "collect_live_physical_net_wall_claim", lambda *a, **kw: claim)

    def fake_ceilings(*a, **kw):
        ceiling_called["count"] += 1
        return SimpleNamespace(canonical_ceilings=(), quantities=())

    monkeypatch.setattr(handoff, "collect_live_ceiling_lining_claims", fake_ceilings)
    monkeypatch.setattr(handoff, "publish_live_ceiling_area_quantities", lambda r: ())

    summary = handoff.generate_project_handoff(
        pdf_path=pdf_path,
        workspace_id=1,
        project_id="proj_synth",
        family_group="all",
        output_dir=out_dir,
    )
    assert ceiling_called["count"] == 1  # unrelated family diagnostics still ran
    assert summary["status"] == "source_attempt_recorded_unsealed"
    assert summary["combined_run_file"] is None
    assert summary["combined_run_id"] is None
    assert summary["customer_rows_verified"] is False
    assert summary["customer_rows_file"] is None
    assert summary["verified_customer_row_count"] == 0
    assert summary["benchmark_score_granted"] is False
    assert summary["floor_finish_customer_first_gate"] == "FLOOR_FINISH_BOUNDING_WALL_AUTHORITY_INCOMPLETE"
    abst = summary["family_abstentions"]["floor_finish_area"]
    assert abst["status"] == "abstained"
    assert abst["reason_code"] == FLOOR_FINISH_BOUNDING_WALL_AUTHORITY_INCOMPLETE
    assert abst["affected_quantity_ids"] == ["floor-finish-q1"]
    assert abst["room_entity_id"] == "room-1"
    assert abst["missing_bounding_wall_ids"] == ["wall_missing_1"]
    assert abst["unresolved_wall_candidate_count"] == 2
    assert not (out_dir / "proj_synth.json").exists()
    assert not (out_dir / "verified_customer_rows.json").exists()


def test_handoff_propagates_generic_floor_finish_conflict(tmp_path: Path, monkeypatch) -> None:
    """Generic SourceClosedRunConflictError from floor-finish sealer MUST NOT be swallowed."""
    pdf_path = _make_minimal_pdf(tmp_path)
    out_dir = tmp_path / "out_conflict"
    sha = handoff._sha256(pdf_path)

    ext_wall = SimpleNamespace(
        canonical_wall_id="wall-1",
        role="external_wall",
        physical_identity_resolved=True,
    )
    claim = _make_claim(
        sha=sha,
        walls=(ext_wall,),
        room_bounding_ids=("wall-1",),
        canonical_bounding_ids=("wall-1",),
        unresolved_walls=(),
    )
    monkeypatch.setattr(handoff, "collect_live_physical_net_wall_claim", lambda *a, **kw: claim)

    with pytest.raises(SourceClosedRunConflictError) as exc_info:
        handoff.generate_project_handoff(
            pdf_path=pdf_path,
            workspace_id=1,
            project_id="proj_synth",
            family_group="all",
            output_dir=out_dir,
        )
    assert not isinstance(exc_info.value, FloorFinishBoundingWallAuthorityIncompleteError)


# ---------------------------------------------------------------------------
# MAX #7220049429: Independent floor_area family-only retention & bijection
# ---------------------------------------------------------------------------


def _fake_floor_family_run(sha: str, qids: tuple[str, ...] = ("floor-q1", "floor-q2", "floor-q3"), family: str = "floor_area"):
    published = tuple(
        QuantityEvidence(
            quantity_id=qid,
            family=family,
            semantic_key=f"{family}:{qid}",
            value=12.5,
            unit="m2",
            status="firm",
            abstained=False,
            authority="live_floor_area_quantity_publication",
            input_entity_ids=(f"ent-{qid}",),
            metadata={
                "source_sha256": sha,
                "commercial_projection_allowed": True,
            },
        )
        for qid in qids
    )
    sealed_rows = tuple(
        SimpleNamespace(
            quantity_id=q.quantity_id,
            family=q.family,
            semantic_key=q.semantic_key,
            value=q.value,
            unit=q.unit,
            status=q.status,
            authority=q.authority,
            confidence=q.confidence,
            abstained=q.abstained,
            object_identity_refs=tuple(sorted(q.input_entity_ids)),
            evidence_ids=tuple(sorted(q.evidence_ids)),
            blocking_reasons=tuple(sorted(q.blocking_reasons)),
            reason_codes=tuple(sorted(q.reason_codes)),
            lineage_ok=True,
        )
        for q in published
    )
    return SimpleNamespace(
        run_id="run_floor_family_01",
        source_sha256s=(sha,),
        quantities=sealed_rows,
        published_quantities=published,
        to_json=lambda: '{"run_id":"run_floor_family_01"}\n',
    )


@pytest.mark.parametrize("mapped_candidate", [False, True])
def test_handoff_publishes_family_only_floor_area_when_floor_finish_abstains(
    tmp_path: Path, monkeypatch, mapped_candidate
) -> None:
    """Valid floor_area + abstained floor_finish writes ONLY family-only artifact & manifest, never whole-project verified_customer_rows.json."""
    pdf_path = _make_minimal_pdf(tmp_path)
    out_dir = tmp_path / "out_family_only"
    sha = handoff._sha256(pdf_path)

    unrelated_wall = SimpleNamespace(
        canonical_wall_id="wall_other",
        role="internal_finished_wall_face",
        physical_identity_resolved=True,
    )
    claim = _make_claim(
        sha=sha,
        walls=(unrelated_wall,),
        room_bounding_ids=("wall_missing_1",),
        unresolved_walls=("wall_missing_1",),
    )
    if mapped_candidate:
        candidate = _exact_boundary_member_wall(
            source_sha256=sha, role=None, whole_wall_role_record_id=None,
            physical_wall_id=None, physical_identity_resolved=False,
            identity_status="candidate_physical_equivalence_unresolved",
        )
        claim = _make_claim(
            sha=sha, walls=(candidate,),
            room_bounding_ids=("raw-1",), canonical_bounding_ids=("canonical-1",),
            unresolved_walls=("raw-1",),
        )
        claim.canonical_rooms[0].wall_relationships_complete = False
    floor_run = _fake_floor_family_run(sha)
    floor_rows = tuple(
        {"quantity_id": q.quantity_id, "quantity_family": "floor_area", "unit": "m2", "value": 12.5}
        for q in floor_run.quantities
    )

    monkeypatch.setattr(handoff, "collect_live_physical_net_wall_claim", lambda *a, **kw: claim)
    monkeypatch.setattr(handoff, "publish_live_floor_area_quantities", lambda _c: floor_run.published_quantities)
    monkeypatch.setattr(handoff, "seal_live_floor_area_run", lambda *a, **kw: floor_run)
    monkeypatch.setattr(handoff, "project_live_floor_area_customer_rows", lambda *a, **kw: floor_rows)
    monkeypatch.setattr(
        handoff,
        "verify_sealed_customer_output",
        lambda run, rows: SimpleNamespace(
            customer_row_count=len(rows),
            verified_quantity_ids=tuple(r["quantity_id"] for r in rows),
        ),
    )
    monkeypatch.setattr(
        handoff,
        "collect_live_ceiling_lining_claims",
        lambda *a, **kw: SimpleNamespace(canonical_ceilings=(), quantities=()),
    )
    monkeypatch.setattr(handoff, "publish_live_ceiling_area_quantities", lambda r: ())

    summary = handoff.generate_project_handoff(
        pdf_path=pdf_path,
        workspace_id=1,
        project_id="proj_synth",
        family_group="all",
        output_dir=out_dir,
    )
    # Whole-project invariants remain strictly unsealed / unverified / no score
    assert summary["status"] == "source_attempt_recorded_unsealed"
    assert summary["combined_run_file"] is None
    assert summary["customer_rows_verified"] is False
    assert summary["customer_rows_file"] is None
    assert summary["verified_customer_row_count"] == 0
    assert summary["benchmark_score_granted"] is False
    assert not (out_dir / "verified_customer_rows.json").exists()
    assert not (out_dir / "proj_synth.json").exists()

    if mapped_candidate:
        gate = summary["family_abstentions"]["floor_finish_area"]
        assert gate["missing_bounding_wall_ids"] == []
        assert gate["unresolved_finished_face_wall_ids"] == ["canonical-1"]
        inventory = gate["unresolved_boundary_wall_records"]
        assert len(inventory) == 1
        assert inventory[0]["canonical_wall_id"] == "canonical-1"
        assert inventory[0]["role"] is None
        assert inventory[0]["source_sha256"] == sha
        assert inventory[0]["members"][0]["source_primitive_ids"] == ["source-line-1"]

    # Family-only floor_area artifact & manifest are explicitly verified & labelled incomplete-project
    fam_manifest = summary["family_only_verified_outputs"]["floor_area"]
    assert fam_manifest["verified"] is True
    assert fam_manifest["scope"] == "family_only_incomplete_project"
    assert fam_manifest["whole_project_verified"] is False
    assert fam_manifest["benchmark_score_granted"] is False
    assert fam_manifest["source_sha256"] == sha
    assert fam_manifest["customer_row_count"] == 3
    assert fam_manifest["verified_quantity_ids"] == ["floor-q1", "floor-q2", "floor-q3"]
    fam_file = out_dir / "verified_floor_area_family_customer_rows.json"
    assert fam_file.is_file()
    assert fam_manifest["customer_rows_file"] == str(fam_file)


def test_family_only_floor_area_rejects_wrong_source_wrong_family_and_bad_bijection(monkeypatch) -> None:
    sha = "a" * 64
    other_sha = "b" * 64
    run_wrong_sha = _fake_floor_family_run(other_sha)
    with pytest.raises(RuntimeError, match="source SHA envelope mismatch"):
        handoff._verify_independent_floor_area_family_customer_projection(
            claim=SimpleNamespace(),
            family_runs=[("floor_area", run_wrong_sha)],
            workspace_id=1,
            project_id="proj_synth",
            source_sha256=sha,
        )

    run_wrong_family = _fake_floor_family_run(sha, family="ceiling_area")
    with pytest.raises(RuntimeError, match="non-floor_area quantity"):
        handoff._verify_independent_floor_area_family_customer_projection(
            claim=SimpleNamespace(),
            family_runs=[("floor_area", run_wrong_family)],
            workspace_id=1,
            project_id="proj_synth",
            source_sha256=sha,
        )

    run_ok = _fake_floor_family_run(sha, qids=("floor-q1", "floor-q2"))
    # Wrong family in projected rows -> reject
    monkeypatch.setattr(
        handoff,
        "project_live_floor_area_customer_rows",
        lambda *a, **kw: (
            {"quantity_id": "floor-q1", "quantity_family": "wall_net_area"},
            {"quantity_id": "floor-q2", "quantity_family": "floor_area"},
        ),
    )
    with pytest.raises(RuntimeError, match="wrong family row"):
        handoff._verify_independent_floor_area_family_customer_projection(
            claim=SimpleNamespace(),
            family_runs=[("floor_area", run_ok)],
            workspace_id=1,
            project_id="proj_synth",
            source_sha256=sha,
        )

    # Duplicate/mismatched bijection (only 1 of 2 IDs verified) -> reject
    monkeypatch.setattr(
        handoff,
        "project_live_floor_area_customer_rows",
        lambda *a, **kw: (
            {"quantity_id": "floor-q1", "quantity_family": "floor_area"},
            {"quantity_id": "floor-q1", "quantity_family": "floor_area"},
        ),
    )
    monkeypatch.setattr(
        handoff,
        "verify_sealed_customer_output",
        lambda run, rows: SimpleNamespace(
            customer_row_count=2,
            verified_quantity_ids=("floor-q1",),
        ),
    )
    with pytest.raises(RuntimeError, match="bijection failed"):
        handoff._verify_independent_floor_area_family_customer_projection(
            claim=SimpleNamespace(),
            family_runs=[("floor_area", run_ok)],
            workspace_id=1,
            project_id="proj_synth",
            source_sha256=sha,
        )


def test_family_only_floor_area_projection_error_writes_no_family_file(
    tmp_path: Path, monkeypatch
) -> None:
    """If independent floor_area projection fails, no family customer file is written and manifest records verified=False."""
    pdf_path = _make_minimal_pdf(tmp_path)
    out_dir = tmp_path / "out_family_fail"
    sha = handoff._sha256(pdf_path)

    unrelated_wall = SimpleNamespace(
        canonical_wall_id="wall_other",
        role="internal_finished_wall_face",
        physical_identity_resolved=True,
    )
    claim = _make_claim(
        sha=sha,
        walls=(unrelated_wall,),
        room_bounding_ids=("wall_missing_1",),
        unresolved_walls=("wall_missing_1",),
    )
    floor_run = _fake_floor_family_run(sha)
    monkeypatch.setattr(handoff, "collect_live_physical_net_wall_claim", lambda *a, **kw: claim)
    monkeypatch.setattr(handoff, "publish_live_floor_area_quantities", lambda _c: floor_run.published_quantities)
    monkeypatch.setattr(handoff, "seal_live_floor_area_run", lambda *a, **kw: floor_run)
    monkeypatch.setattr(
        handoff,
        "project_live_floor_area_customer_rows",
        lambda *a, **kw: (_ for _ in ()).throw(RuntimeError("bijection mismatch")),
    )
    monkeypatch.setattr(
        handoff,
        "collect_live_ceiling_lining_claims",
        lambda *a, **kw: SimpleNamespace(canonical_ceilings=(), quantities=()),
    )
    monkeypatch.setattr(handoff, "publish_live_ceiling_area_quantities", lambda r: ())

    summary = handoff.generate_project_handoff(
        pdf_path=pdf_path,
        workspace_id=1,
        project_id="proj_synth",
        family_group="all",
        output_dir=out_dir,
    )
    assert summary["status"] == "source_attempt_recorded_unsealed"
    assert summary["customer_rows_verified"] is False
    assert not (out_dir / "verified_customer_rows.json").exists()
    assert not (out_dir / "verified_floor_area_family_customer_rows.json").exists()
    fam_manifest = summary["family_only_verified_outputs"]["floor_area"]
    assert fam_manifest["verified"] is False
    assert "bijection mismatch" in fam_manifest["error"]


@pytest.mark.parametrize("role,resolved", [("external_wall", True), ("internal_finished_wall_face", False)])
def test_mixed_missing_and_contradictory_wall_evidence_is_hard_conflict(role, resolved):
    wall = SimpleNamespace(canonical_wall_id="wall-present", role=role, physical_identity_resolved=resolved)
    claim = _make_claim(
        sha="d" * 64, walls=(wall,),
        room_bounding_ids=("wall-absent", "wall-present"),
        canonical_bounding_ids=("wall-absent", "wall-present"),
    )
    with pytest.raises(SourceClosedRunConflictError) as exc:
        build_live_floor_finish_area_source_traces(claim, workspace_id=1, project_id="proj_synth")
    assert type(exc.value) is SourceClosedRunConflictError


@pytest.mark.parametrize("reverse", [False, True])
def test_duplicate_referenced_wall_identity_is_hard_conflict(reverse):
    good = SimpleNamespace(canonical_wall_id="wall-duplicate", role="internal_finished_wall_face", physical_identity_resolved=True)
    bad = SimpleNamespace(canonical_wall_id="wall-duplicate", role="external_wall", physical_identity_resolved=True)
    walls = (good, bad) if reverse else (bad, good)
    claim = _make_claim(
        sha="e" * 64, walls=walls,
        room_bounding_ids=("wall-duplicate",),
        canonical_bounding_ids=("wall-duplicate",),
    )
    with pytest.raises(SourceClosedRunConflictError, match="duplicate floor-finish bounding wall identity") as exc:
        build_live_floor_finish_area_source_traces(claim, workspace_id=1, project_id="proj_synth")
    assert type(exc.value) is SourceClosedRunConflictError


@pytest.mark.parametrize("points", [
    ((0, 0), (1, 0), (float("nan"), 1)),
    ((0, 0), (1, 0), (1, 1, 2)),
    ((0, 0), (1, 0), ("1", 1)),
])
def test_followup_invalid_native_floor_vertices_abstain(points):
    from pb_cross_view_floor_finish_authority import _same_sheet_floor_polygon
    floor = SimpleNamespace(
        geometry_complete=True, physical_floor_surface_identity_resolved=True,
        coordinate_space="source_page_points", viewport_id="vp",
        polygon_pdf_pts=points,
    )
    assert _same_sheet_floor_polygon(floor) is None


@pytest.mark.parametrize("value", [123, True, " ", " padded "])
def test_followup_noncanonical_host_identifiers_rejected(value):
    from pb_opening_host_frame_authority import _require_nonempty
    with pytest.raises(ValueError):
        _require_nonempty(value, "opening_identity_id")


@pytest.mark.parametrize("scale", [0, -1, float("inf"), float("nan"), True])
def test_followup_invalid_floor_scale_abstains(scale):
    from pb_gptmax_q5446_original_tiled_floor_customer import _corroborate_same_page_room_figure_scale
    face = SimpleNamespace(source_bbox_pts=(0, 0, 10, 10),
                           finished_width_pts=10, finished_depth_pts=10)
    assert _corroborate_same_page_room_figure_scale([], face, scale, 1.0) is None


@pytest.mark.parametrize("evidence_id", ["", " padded "])
def test_followup_noncanonical_documented_area_evidence_is_not_attached(evidence_id):
    from pb_source_cross_view_floor_correspondence_shadow import enrich_cross_sheet_floor_with_documented_area
    claim = _make_claim(sha="a" * 64, walls=(), room_bounding_ids=())
    floor = replace(claim.canonical_floors[0], metric_area_m2=None, metric_area_quantity_id=None)
    evidence = SimpleNamespace(evidence_id=evidence_id)
    record = SimpleNamespace(source_room_face_record_id=floor.source_room_face_record_id, area_evidence=evidence)
    floors = SimpleNamespace(floors=(floor,), status=EvidenceResolutionStatus.CORROBORATED,
                             reason_codes=(), source_pages=(1,))
    areas = SimpleNamespace(records=(record,), status=EvidenceResolutionStatus.CORROBORATED)
    result = enrich_cross_sheet_floor_with_documented_area(floors=floors, room_areas=areas)
    assert result.floors[0] is floor


def test_live_cross_sheet_enrichment_requires_per_floor_receipt(monkeypatch):
    import pb_source_cross_view_floor_correspondence_shadow as correspondence
    claim = _make_claim(sha="a" * 64, walls=(), room_bounding_ids=())
    first = replace(claim.canonical_floors[0], metric_area_m2=None, metric_area_quantity_id=None)
    second = replace(first, canonical_floor_id="floor-2", physical_floor_surface_id="floor-2",
                     source_room_face_record_id="face-2", room_entity_id="room-2")
    def area(floor, physical_room_id, evidence_id):
        ev = SimpleNamespace(
            evidence_id=evidence_id, status=EvidenceResolutionStatus.CORROBORATED,
            kind="explicit_room_area", unit="m2", normalized_value=8.64,
            document_id=floor.document_id, metadata={
                "room_revision_id": floor.revision_id, "room_snapshot_id": floor.snapshot_id,
                "source_sha256": floor.source_sha256,
                "source_room_face_record_id": floor.source_room_face_record_id,
                "physical_room_id": physical_room_id, "source_dimension_page_id": "2",
            },
        )
        return SimpleNamespace(source_room_face_record_id=floor.source_room_face_record_id,
                               physical_room_id=physical_room_id, source_dimension_page_id="2",
                               area_evidence=ev)
    areas = SimpleNamespace(status=EvidenceResolutionStatus.CORROBORATED,
                            records=(area(first, "physical-1", "ev-1"), area(second, "physical-2", "ev-2")))
    floors = SimpleNamespace(floors=(first, second), status=EvidenceResolutionStatus.CORROBORATED,
                             reason_codes=(), source_pages=(1,))
    rec = correspondence.SourceCrossViewFloorCorrespondenceRecord(
        record_id="rec-1", canonical_floor_id=first.canonical_floor_id,
        physical_room_id="physical-1", source_room_face_record_id=first.source_room_face_record_id,
        support_page_id="2", target_page_id="1",
        support_dimension_box_pdf_pts=(0, 0, 10, 10), target_box_pdf_pts=(0, 0, 10, 10),
        registration_orientation="identity", registration_scale=1.0,
        registration_translation_pdf_pts=(0, 0), registration_support_pt=100,
        registration_runner_up_support_pt=0, registration_null_support_pt=0,
        wall_bounded_on_both_sheets=True, wall_evidence_identical_on_both_sheets=True,
        side_kinds={}, finish_codes_in_box={}, material_code="FT1",
        status=EvidenceResolutionStatus.CORROBORATED, reason_codes=(), authority_blockers=(),
        commercial_projection_allowed=True, takeoff_eligible=True, snapshot_id=first.snapshot_id,
    )
    monkeypatch.setattr(correspondence, "get_authenticated_floor_correspondence",
                        lambda snapshot, record_id: rec if record_id == rec.record_id else None)
    result = correspondence.enrich_cross_sheet_floor_with_documented_area(
        floors=floors, room_areas=areas, correspondence_records=(rec,))
    assert result.floors[0].metric_area_m2 == 8.64
    assert result.floors[1] is second
    for receipts in ((), (rec, rec), (replace(rec),)):
        rejected = correspondence.enrich_cross_sheet_floor_with_documented_area(
            floors=floors, room_areas=areas, correspondence_records=receipts)
        assert rejected.floors == (first, second)


def _exact_boundary_member_wall(**overrides):
    fields = dict(
        canonical_wall_id="canonical-1",
        physical_wall_id="physical-1",
        physical_identity_resolved=True,
        role="internal_finished_wall_face",
        whole_wall_role_record_id="role-proof-1",
        document_id="doc-1",
        revision_id="rev-1",
        source_sha256="a" * 64,
        snapshot_id="snap-1",
        page_id="1",
        decision_scope_id="scope-1",
        member_wall_candidate_ids=("raw-1",),
        plan_members=(SimpleNamespace(
            wall_candidate_id="raw-1",
            physical_identity_id="member-proof-1",
            source_primitive_ids=("source-line-1",),
            supporting_evidence_ids=("source-evidence-1",),
        ),),
    )
    fields.update(overrides)
    return SimpleNamespace(**fields)


def _exact_boundary_member_claim(walls, *, unresolved=(), raw=("raw-1",)):
    claim = _make_claim(sha="a" * 64, walls=walls, room_bounding_ids=raw,
                        unresolved_walls=unresolved)
    claim.canonical_rooms[0].decision_scope_id = "scope-1"
    return claim


def test_exact_boundary_member_recovers_existing_finished_wall_address():
    claim = _exact_boundary_member_claim((_exact_boundary_member_wall(),))
    traces = build_live_floor_finish_area_source_traces(
        claim, workspace_id=1, project_id="proj_synth")
    assert "floor-finish-q1" in traces
    assert claim.canonical_rooms[0].bounding_wall_ids == ("raw-1",)
    assert claim.canonical_floors[0].metric_area_m2 == 8.64


@pytest.mark.parametrize("override", [
    {"document_id": "foreign"},
    {"revision_id": "foreign"},
    {"source_sha256": "b" * 64},
    {"snapshot_id": "foreign"},
    {"page_id": "2"},
    {"decision_scope_id": "foreign"},
    {"physical_identity_resolved": False},
    {"physical_wall_id": None},
    {"role": "external_wall"},
    {"whole_wall_role_record_id": None},
    {"plan_members": ()},
    {"member_wall_candidate_ids": ("different-member",)},
])
def test_boundary_member_requires_exact_source_and_existing_face_authority(override):
    claim = _exact_boundary_member_claim((_exact_boundary_member_wall(**override),))
    with pytest.raises(FloorFinishBoundingWallAuthorityIncompleteError) as exc:
        build_live_floor_finish_area_source_traces(claim, workspace_id=1, project_id="proj_synth")
    assert exc.value.missing_bounding_wall_ids == ("raw-1",)


@pytest.mark.parametrize("unresolved,duplicate", [(("raw-1",), False), ((), True)])
def test_boundary_member_rejects_unresolved_or_competing_owners(unresolved, duplicate):
    walls = (_exact_boundary_member_wall(),)
    if duplicate:
        walls += (_exact_boundary_member_wall(canonical_wall_id="canonical-2"),)
    claim = _exact_boundary_member_claim(walls, unresolved=unresolved)
    with pytest.raises(FloorFinishBoundingWallAuthorityIncompleteError):
        build_live_floor_finish_area_source_traces(claim, workspace_id=1, project_id="proj_synth")


def test_boundary_member_recovery_does_not_fill_missing_edges():
    claim = _exact_boundary_member_claim((_exact_boundary_member_wall(),),
                                          raw=("raw-1", "raw-2"))
    with pytest.raises(FloorFinishBoundingWallAuthorityIncompleteError) as exc:
        build_live_floor_finish_area_source_traces(claim, workspace_id=1, project_id="proj_synth")
    assert exc.value.missing_bounding_wall_ids == ("raw-2",)


@pytest.mark.parametrize("foreign", [False, True])
def test_partial_boundary_diagnostic_distinguishes_known_candidate_from_missing_edge(foreign):
    wall = _exact_boundary_member_wall(
        physical_identity_resolved=False, role=None,
        snapshot_id="different-snapshot" if foreign else "snap-1")
    claim = _exact_boundary_member_claim((wall,), raw=("raw-1", "raw-2"))
    claim.canonical_rooms[0].partial_boundary_wall_links = (("raw-1", "canonical-1"),)
    with pytest.raises(FloorFinishBoundingWallAuthorityIncompleteError) as caught:
        build_live_floor_finish_area_source_traces(
            claim, workspace_id=1, project_id="proj_synth")
    error = caught.value
    if foreign:
        assert error.missing_bounding_wall_ids == ("raw-1", "raw-2")
        assert not error.known_boundary_candidate_links
    else:
        assert error.missing_bounding_wall_ids == ("raw-2",)
        assert error.known_boundary_candidate_links == (("raw-1", "canonical-1"),)
        assert error.unresolved_finished_face_wall_ids == ("canonical-1",)


def _mapped_unassigned_candidate_claim(**wall_overrides):
    wall = _exact_boundary_member_wall(
        **dict({
            "role": None,
            "physical_wall_id": None,
            "physical_identity_resolved": False,
            "whole_wall_role_record_id": None,
            "identity_status": "candidate_physical_equivalence_unresolved",
        }, **wall_overrides))
    claim = _make_claim(
        sha="a" * 64, walls=(wall,),
        room_bounding_ids=("raw-1",), canonical_bounding_ids=("canonical-1",),
        unresolved_walls=("raw-1",),
    )
    claim.canonical_rooms[0].wall_relationships_complete = False
    return claim


def test_mapped_unassigned_candidate_faces_abstain_without_publishing_finish():
    claim = _mapped_unassigned_candidate_claim()
    with pytest.raises(FloorFinishBoundingWallAuthorityIncompleteError) as exc:
        build_live_floor_finish_area_source_traces(
            claim, workspace_id=1, project_id="proj_synth")
    assert exc.value.missing_bounding_wall_ids == ()
    assert exc.value.unresolved_finished_face_wall_ids == ("canonical-1",)


@pytest.mark.parametrize("override", [
    {"role": "external_wall"},
    {"role": "internal_finished_wall_face"},
    {"whole_wall_role_record_id": "asserted-role"},
    {"physical_wall_id": "asserted-physical-id"},
    {"physical_identity_resolved": True, "role": "external_wall"},
    {"identity_status": "physical_resolved"},
    {"snapshot_id": "other-snapshot"},
    {"page_id": "2"},
])
def test_mapped_candidate_with_contradictory_evidence_remains_hard_conflict(override):
    claim = _mapped_unassigned_candidate_claim(**override)
    with pytest.raises(SourceClosedRunConflictError) as exc:
        build_live_floor_finish_area_source_traces(
            claim, workspace_id=1, project_id="proj_synth")
    assert type(exc.value) is SourceClosedRunConflictError


def test_asserted_complete_room_cannot_downgrade_unresolved_wall_conflict():
    claim = _mapped_unassigned_candidate_claim()
    claim.canonical_rooms[0].wall_relationships_complete = True
    with pytest.raises(SourceClosedRunConflictError) as exc:
        build_live_floor_finish_area_source_traces(
            claim, workspace_id=1, project_id="proj_synth")
    assert type(exc.value) is SourceClosedRunConflictError


@pytest.mark.parametrize("fault", ["foreign", "incomplete", "ambiguous", "repeated"])
def test_explicit_finished_wall_authority_cannot_be_laundered(fault):
    wall = _exact_boundary_member_wall()
    claim = _make_claim(
        sha="a" * 64, walls=(wall,), room_bounding_ids=("raw-1",),
        canonical_bounding_ids=("canonical-1",), unresolved_walls=(),
    )
    room = claim.canonical_rooms[0]
    room.wall_relationships_complete = True
    if fault == "foreign":
        wall.snapshot_id = "different-snapshot"
    elif fault == "incomplete":
        room.wall_relationships_complete = False
    elif fault == "ambiguous":
        claim = replace(claim, floor_finish_boundary_owner_conflicts=frozenset({"canonical-1"}))
    else:
        room.canonical_bounding_wall_ids = ("canonical-1", "canonical-1")
    with pytest.raises(SourceClosedRunConflictError) as exc:
        build_live_floor_finish_area_source_traces(claim, workspace_id=1, project_id="proj_synth")
    assert type(exc.value) is SourceClosedRunConflictError


def test_source_wall_owner_conflicts_survive_canonical_map_merge():
    from pb_live_canonical_floor_surface import ambiguous_canonical_wall_owner_ids

    a = _exact_boundary_member_wall()
    b = _exact_boundary_member_wall(physical_wall_id="other-physical")
    assert ambiguous_canonical_wall_owner_ids(((a,), (b,))) == frozenset({"canonical-1"})
    assert ambiguous_canonical_wall_owner_ids(((a,), (a,))) == frozenset()
    assert ambiguous_canonical_wall_owner_ids(((a, a),)) == frozenset({"canonical-1"})

def test_boundary_clean_partial_wall_is_a_typed_abstention_not_a_hard_conflict():
    claim = _mapped_unassigned_candidate_claim(identity_status="candidate_boundary_clean_scope_incomplete")
    with pytest.raises(FloorFinishBoundingWallAuthorityIncompleteError) as exc:
        build_live_floor_finish_area_source_traces(claim, workspace_id=1, project_id="proj_synth")
    assert exc.value.unresolved_finished_face_wall_ids == ("canonical-1",)
