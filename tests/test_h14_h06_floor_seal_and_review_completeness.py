"""Regression tests for H14 floor seal-boundary guards & H06 five-gate review completeness."""
from __future__ import annotations

from dataclasses import replace
from pathlib import Path
from types import SimpleNamespace

import pytest

import pb_live_floor_family_customer_output as floor_family_out
from pb_live_floor_finish_area_source_closed_export import (
    build_live_floor_finish_area_source_traces,
)
from pb_live_physical_net_wall_integration import LivePhysicalNetWallClaim
from pb_migration_contracts import EvidenceResolutionStatus
from pb_registered_finish_review_completeness import (
    RegisteredFinishReviewCompletenessReceipt,
    verify_registered_finish_review_completeness,
)
from pb_source_closed_run_export import SourceClosedRunConflictError
from tests.test_live_floor_finish_area_source_closed_export import _floor, _quantity
from tools.audit_no_job_specific_shared_rules import audit_paths


def _minimal_claim(quantity):
    floor = _floor()
    room = SimpleNamespace(
        canonical_room_id="room-1",
        physical_room_id="room-1",
        document_id="doc-1",
        revision_id="rev-1",
        source_sha256="a" * 64,
        snapshot_id="snap-1",
        page_id="1",
        viewport_id="vp-1",
        polygon_pdf_pts=floor.polygon_pdf_pts,
        source_room_face_record_id="face-1",
        wall_relationships_complete=True,
        bounding_wall_ids=("w1", "w2", "w3", "w4"),
    )
    claim = object.__new__(LivePhysicalNetWallClaim)
    claim.__dict__.update(
        canonical_floors=(floor,),
        canonical_rooms=(room,),
        canonical_walls=(),
        floor_finish_quantity_evidence=(quantity,),
        room_area_quantity_evidence=(),
        floor_finish_scope_recoveries=(),
        floor_finish_boundary_owner_conflicts=(),
    )
    return claim


@pytest.mark.parametrize(
    "flag_key,flag_val",
    [
        ("commercial_projection_allowed", False),
        ("inclusion_status", "EXCLUSION"),
        ("quantity_handoff_only", True),
        ("shadow_only", True),
    ],
)
def test_h14_floor_finish_seal_boundary_rejects_excluded_or_non_commercial_rows(flag_key, flag_val):
    q = _quantity()
    q = replace(q, metadata={**dict(q.metadata), flag_key: flag_val})
    claim = _minimal_claim(q)
    with pytest.raises(SourceClosedRunConflictError, match="excluded or non-commercial at seal boundary"):
        build_live_floor_finish_area_source_traces(claim, workspace_id=1, project_id="proj")


def test_h14_floor_family_customer_output_rejects_mismatched_quantity_family(monkeypatch):
    claim = object.__new__(LivePhysicalNetWallClaim)
    monkeypatch.setattr(
        floor_family_out,
        "project_live_floor_area_customer_rows",
        lambda *a, **k: ({"quantity_id": "q1", "quantity_family": "ceiling_lining"},),
    )
    monkeypatch.setattr(
        floor_family_out,
        "project_live_floor_finish_customer_rows",
        lambda *a, **k: (),
    )
    with pytest.raises(SourceClosedRunConflictError, match="non-floor_area"):
        floor_family_out.project_live_floor_family_customer_output(
            claim, workspace_id=1, project_id="proj"
        )


def _complete_review(*, family="floor", page_id="11", finish_code="FT3", sha="b" * 64):
    return {
        "family": family,
        "page_id": page_id,
        "finish_code": finish_code,
        "status": "CANDIDATE",
        "measurement_authorized": False,
        "commercial_publishable": False,
        "registration": {"is_unique": True},
        "finished_face_candidate_pdf_pts": [[10.0, 10.0], [110.0, 10.0], [110.0, 60.0], [10.0, 60.0]],
        "registered_viewport_bbox_pdf_pts": [0.0, 0.0, 200.0, 200.0],
        "target_clearance_review": {
            "status": "CLEARANCE_REVIEW_NO_REMAINING_STRIPS",
            "unresolved": [],
        },
        "finished_face_coverage_review": {
            "status": "FINISHED_FACE_COVERAGE_CORROBORATED",
            "unresolved_edges": [],
        },
        "net_exclusion_review": {
            "status": "NET_EXCLUSION_REVIEW_CORROBORATED",
            "structural_holes_pdf_pts": [],
            "exclusion_receipts": [],
            "commercial_publishable": False,
        },
        "registered_metric_review": {
            "status": "METRIC_REVIEW_COMPUTED",
            "scale": {
                "status": "CORROBORATED_SAME_PAGE_FIGURED_SCALE_SHADOW",
                "source_sha256": sha,
                "page_number": int(page_id),
                "viewport_id": "vp_finish_1",
            },
            "gross_metric": {"area_m2": 56.808147},
            "net_metric": {"area_m2": 56.808147},
        },
        "material_ownership_review": {
            "status": "REGISTERED_FINISH_MATERIAL_CORROBORATED",
            "source_sha256": sha,
            "page_id": page_id,
            "finish_code": finish_code,
            "metric_viewport_id": "vp_finish_1",
            "definition_id": "def_ft3",
            "semantic_finish": "tile",
            "occurrence_ids": ("occ_1", "occ_2"),
            "observation_ids": ("obs_1", "obs_2"),
            "commercial_publishable": False,
        },
    }


@pytest.mark.parametrize("family,page_id,code", [("floor", "11", "FT3"), ("ceiling", "9", "FPB")])
def test_h06_five_gate_completeness_verifier_corroborates_all_gates_without_promoting_firm(
    family, page_id, code
):
    sha = "b" * 64
    rev = _complete_review(family=family, page_id=page_id, finish_code=code, sha=sha)
    receipt = verify_registered_finish_review_completeness(
        rev, expected_source_sha256=sha, expected_page_id=page_id,
        expected_family=family, expected_finish_code=code,
    )
    assert receipt.status is EvidenceResolutionStatus.CANDIDATE
    assert receipt.all_five_gates_corroborated is True
    assert receipt.first_failing_gate is None
    assert receipt.corroborated_net_area_m2 == pytest.approx(56.808147)
    assert receipt.commercial_publishable is False
    assert receipt.measurement_authorized is False
    assert receipt.shadow_only is True


def test_h06_five_gate_completeness_verifier_identifies_exact_first_failing_gate():
    sha = "b" * 64
    # Missing material_ownership_review (exact pre-#5134 Dec08 review state)
    rev_no_mat = _complete_review(sha=sha)
    rev_no_mat.pop("material_ownership_review")
    r_mat = verify_registered_finish_review_completeness(
        rev_no_mat, expected_source_sha256=sha, expected_page_id="11",
        expected_family="floor", expected_finish_code="FT3",
    )
    assert r_mat.status is EvidenceResolutionStatus.ABSTAINED
    assert r_mat.all_five_gates_corroborated is False
    assert r_mat.first_failing_gate == "material_ownership_review_missing_or_uncorroborated"
    assert r_mat.corroborated_net_area_m2 is None

    # Viewport mismatch between material and metric fails closed
    rev_vp = _complete_review(sha=sha)
    rev_vp["material_ownership_review"]["metric_viewport_id"] = "foreign_vp"
    r_vp = verify_registered_finish_review_completeness(
        rev_vp, expected_source_sha256=sha, expected_page_id="11",
        expected_family="floor", expected_finish_code="FT3",
    )
    assert r_vp.all_five_gates_corroborated is False
    assert r_vp.first_failing_gate == "material_ownership_review_missing_or_uncorroborated"

    # Producer seal enforced
    with pytest.raises(TypeError, match="producer-owned"):
        RegisteredFinishReviewCompletenessReceipt(
            receipt_id="forged", family="floor", page_id="11", finish_code="FT3",
            source_sha256=sha, status=EvidenceResolutionStatus.CANDIDATE,
            all_five_gates_corroborated=True, gate_results={}, failed_gates=(),
            first_failing_gate=None, corroborated_net_area_m2=10.0,
            corroborated_gross_area_m2=10.0, semantic_finish="tile",
            definition_id="d", occurrence_ids=("o",), metric_viewport_id="v",
            structural_hole_count=0,
        )


def test_extended_shared_production_rules_audit_is_clean():
    root = Path(__file__).resolve().parents[1]
    assert audit_paths(root) == ()
