"""Registry-driven combined customer review (priority 18: no per-project branch in the app).

The app's original 3Laurel review used to be a hardcoded block (3Laurel title, keys, a fixed 22-row count) calling a
3Laurel-only combiner. It is now driven by a review registered for the source's SHA-256, through one generic combiner
that keeps the legacy checks. No private original is needed here: issuers are synthetic but seal and project REAL
signed source-closed runs; the 3Laurel original replay remains required for acceptance.
"""
from __future__ import annotations

import ast
import hashlib
import sys
import types
from pathlib import Path

import pytest

from pb_customer_output_verification import verify_sealed_customer_output
from pb_source_closed_run_export import combine_source_closed_runs
from pb_source_registered_family_issuers import (
    _CUSTOMER_REVIEWS,
    _REGISTRY,
    RegisteredSourceCustomerReview,
    RegisteredSourceFamilySlot,
    SourceFamilyIssuerRef,
    issue_registered_source_customer_review,
    registered_source_customer_review,
    validate_source_customer_reviews,
)
from test_source_registered_family_issuers import _signed_issue
from tools.audit_no_job_specific_shared_rules import SHARED_PRODUCTION_RULES, audit_paths

ROOT = Path(__file__).resolve().parents[1]
MODULE = "synthetic_registered_review_issuer_module"
THREE_LAUREL_SHA = "014e9f68b377bef4fb556de61b83a94388792dfa4bfb8ea981644f9c323e9e2e"


@pytest.fixture
def source(tmp_path, monkeypatch):
    """A synthetic original on disk plus issuers bound to ITS digest."""
    pdf = tmp_path / "synthetic-original.pdf"
    pdf.write_bytes(b"%PDF-1.7 synthetic registered review source")
    sha = hashlib.sha256(pdf.read_bytes()).hexdigest()
    module = types.ModuleType(MODULE)
    module.project = "synthetic-project"
    module.calls = []

    def make(name, values):
        def issue(pdf_path, *, workspace_id):
            module.calls.append(name)
            return _signed_issue(sha, module.project, name, values, workspace_id=workspace_id)
        return issue

    module.issue_a = make("a", (11.0, 9.75, 13.5))
    module.issue_b = make("b", (4.25, 5.5, 2.0, 3.125))
    module.issue_c = make("c", (6.0, 7.5))
    monkeypatch.setitem(sys.modules, MODULE, module)
    return pdf, sha, module


def _ref(function, count, family="floor_finish_area"):
    return SourceFamilyIssuerRef(MODULE, function, family, count, "DOCUMENT_ID", "SOURCE_SHA256", "REVISION_ID")


def _registry(sha, a=3, b=4, c=2, family_c="floor_finish_area"):
    return (
        RegisteredSourceFamilySlot(sha, "floor_finish_area", (_ref("issue_b", b), _ref("issue_a", a)), "floor"),
        RegisteredSourceFamilySlot(sha, "wall_finish_area", (_ref("issue_c", c, family_c),), "wall"),
    )


def _review(sha, order=(("issue_a",), ("issue_b",), ("issue_c",))):
    return RegisteredSourceCustomerReview(
        sha, tuple((MODULE, name) for (name,) in order), "Synthetic review", "Synthetic caption", "synthetic_review",
    )


def _legacy_combined(pdf, *, sha, project, issuers, workspace_id=1):
    """The pre-registry 3Laurel combiner algorithm, verbatim apart from its constants becoming arguments."""
    original_bodies, seen, runs, all_rows = {}, set(), [], []
    total = sum(count for _, _, count in issuers)
    for function, family, count in issuers:
        part = function(pdf, workspace_id=workspace_id)
        assert part.status == "FIRM_SOURCE_CUSTOMER_TO_REVIEW" and len(part.quantities) == count
        for q in part.quantities:
            assert q.family == family and q.metadata["source_sha256"] == sha and q.metadata["project_id"] == project
            assert not set(q.input_entity_ids) & seen
            seen.update(q.input_entity_ids)
        original_bodies.update({r.quantity_id: r.to_dict() for r in part.sealed_run.quantities})
        verify_sealed_customer_output(part.sealed_run, part.customer_rows)
        runs.append(part.sealed_run)
        all_rows.extend(part.customer_rows)
    combined = combine_source_closed_runs(tuple(runs), project_id=project)
    rows = tuple(all_rows)
    checked = verify_sealed_customer_output(combined, rows)
    assert checked.customer_row_count == total
    assert {r.quantity_id: r.to_dict() for r in combined.quantities} == original_bodies
    return combined, rows


# --------------------------------------------------------------------------- live registration


def test_live_3laurel_review_keeps_the_legacy_issuer_order_counts_and_text():
    review = registered_source_customer_review(THREE_LAUREL_SHA)
    assert review is not None
    assert [m for m, _ in review.issuer_order] == [
        "pb_three_laurel_vinyl_floor_customer",
        "pb_three_laurel_wet_area_floor_customer",
        "pb_three_laurel_wall_tile_customer",
        "pb_three_laurel_ceiling_customer",
    ]
    counts = {(i.module, i.function): i.expected_count for slot in _REGISTRY for i in slot.issuers}
    assert [counts[key] for key in review.issuer_order] == [3, 4, 8, 7]
    assert review.label == "3Laurel — verified floor, wall-tile and ceiling review"
    assert review.export_file_stem == "3laurel_22_original_source_finish_review"
    validate_source_customer_reviews(_CUSTOMER_REVIEWS)


@pytest.mark.parametrize("digest", [THREE_LAUREL_SHA.upper(), THREE_LAUREL_SHA[:-1], "", None, 3, "a1" * 32])
def test_review_lookup_is_by_exact_full_lowercase_digest_only(digest):
    assert registered_source_customer_review(digest) is None


# --------------------------------------------------------------------------- generic combiner


def test_generic_review_is_byte_identical_to_the_legacy_combiner(source):
    pdf, sha, module = source
    result = issue_registered_source_customer_review(
        pdf, workspace_id=1, reviews=(_review(sha),), registry=_registry(sha),
    )
    assert result.status == "FIRM_SOURCE_CUSTOMER_TO_REVIEW"
    assert result.reason_codes == ("9_independently_dimensioned_finish_rows_preserved",)
    assert result.family_counts == (3, 4, 2) and result.expected_row_count == 9
    combined, rows = _legacy_combined(
        pdf, sha=sha, project="synthetic-project",
        issuers=((module.issue_a, "floor_finish_area", 3), (module.issue_b, "floor_finish_area", 4),
                 (module.issue_c, "floor_finish_area", 2)),
    )
    assert result.sealed_run.to_dict() == combined.to_dict()
    assert result.sealed_run.run_id == combined.run_id
    assert result.customer_rows == rows
    assert module.calls[:3] == ["a", "b", "c"]          # review order, not slot order


def test_review_order_decides_combination_order(source):
    pdf, sha, module = source
    forward = issue_registered_source_customer_review(pdf, reviews=(_review(sha),), registry=_registry(sha))
    swapped = issue_registered_source_customer_review(
        pdf, reviews=(_review(sha, (("issue_b",), ("issue_a",), ("issue_c",))),), registry=_registry(sha),
    )
    assert swapped.status == forward.status == "FIRM_SOURCE_CUSTOMER_TO_REVIEW"
    assert swapped.family_counts == (4, 3, 2)
    assert [r["location"] for r in swapped.customer_rows][:4] == [r["location"] for r in forward.customer_rows][3:7]


def test_unregistered_source_never_runs_an_issuer(source, tmp_path):
    pdf, sha, module = source
    other = tmp_path / "other.pdf"
    other.write_bytes(b"%PDF-1.7 another source")
    result = issue_registered_source_customer_review(other, reviews=(_review(sha),), registry=_registry(sha))
    assert result.status == "ABSTAIN" and result.reason_codes == ("no_registered_source_customer_review",)
    assert module.calls == []


@pytest.mark.parametrize("mutation,reason", [
    ("wrong_count", "independently_dimensioned_finish_family_unavailable"),
    ("wrong_family", "source_quantity_identity_or_finish_conflict"),
    ("unsealed", "independently_dimensioned_finish_family_unavailable"),
    ("missing_function", "independently_dimensioned_finish_family_unavailable"),
    ("duplicate_entities", "source_quantity_identity_or_finish_conflict"),
    ("mixed_project", "source_quantity_identity_or_finish_conflict"),
    ("other_workspace", "source_quantity_identity_or_finish_conflict"),
])
def test_any_failing_member_withholds_the_whole_review(source, monkeypatch, mutation, reason):
    pdf, sha, module = source
    registry = _registry(sha)
    if mutation == "wrong_count":
        registry = _registry(sha, a=2)
    elif mutation == "wrong_family":
        registry = _registry(sha, family_c="wall_finish_area")
    elif mutation == "unsealed":
        module.issue_c = lambda pdf_path, *, workspace_id: types.SimpleNamespace(
            status="ABSTAINED", sealed_run=None, quantities=(), customer_rows=())
    elif mutation == "missing_function":
        monkeypatch.delattr(module, "issue_c")
    elif mutation == "duplicate_entities":
        module.issue_c = lambda pdf_path, *, workspace_id: _signed_issue(
            sha, module.project, "a", (1.0, 2.0), workspace_id=workspace_id)
    elif mutation == "mixed_project":
        real_c = module.issue_c

        def relabelled(pdf_path, *, workspace_id):
            module.project = "another-project"
            try:
                return real_c(pdf_path, workspace_id=workspace_id)
            finally:
                module.project = "synthetic-project"
        module.issue_c = relabelled
    elif mutation == "other_workspace":
        real_c = module.issue_c
        module.issue_c = lambda pdf_path, *, workspace_id: real_c(pdf_path, workspace_id=workspace_id + 1)
    result = issue_registered_source_customer_review(pdf, reviews=(_review(sha),), registry=registry)
    assert result.status == "ABSTAIN"
    assert result.reason_codes == (reason,)
    assert result.sealed_run is None and result.customer_rows == ()


def test_symlink_missing_path_and_bad_workspace_fail_closed(source, tmp_path):
    pdf, sha, module = source
    link = tmp_path / "link.pdf"
    try:
        link.symlink_to(pdf)
    except OSError:
        pytest.skip("symlink unsupported")
    kwargs = dict(reviews=(_review(sha),), registry=_registry(sha))
    assert issue_registered_source_customer_review(link, **kwargs).reason_codes == ("original_source_path_unavailable",)
    assert issue_registered_source_customer_review(tmp_path / "absent.pdf", **kwargs).reason_codes == (
        "original_source_path_unavailable",)
    for bad in (0, -1, True, "1", 1.0):
        assert issue_registered_source_customer_review(pdf, workspace_id=bad, **kwargs).reason_codes == (
            "authenticated_workspace_unavailable",)
    assert module.calls == []


@pytest.mark.parametrize("bad", [
    lambda sha: (_review(sha), _review(sha)),                                                  # one review per source
    lambda sha: (_review(sha, (("issue_a",), ("issue_a",))),),                                 # issuer twice
    lambda sha: (_review(sha, (("issue_absent",),)),),                                         # not registered
    lambda sha: (_review(sha, ()),),                                                           # empty
    lambda sha: (RegisteredSourceCustomerReview(sha, ((MODULE, "issue_a"),), " ", "c", "s"),),  # no label
    lambda sha: (RegisteredSourceCustomerReview("A" * 64, ((MODULE, "issue_a"),), "l", "c", "s"),),
    lambda sha: ("not a review",),
])
def test_malformed_review_registry_is_rejected(source, bad):
    pdf, sha, module = source
    with pytest.raises((ValueError, TypeError)):
        validate_source_customer_reviews(bad(sha), registry=_registry(sha))


# --------------------------------------------------------------------------- the app holds no per-project branch


def test_app_has_no_project_branch_and_is_audited():
    assert "pb_planreader_3d_app.py" in SHARED_PRODUCTION_RULES
    assert audit_paths(ROOT, ["pb_planreader_3d_app.py"]) == ()
    tree = ast.parse((ROOT / "pb_planreader_3d_app.py").read_text(encoding="utf-8"))
    imported = {
        node.module for node in ast.walk(tree) if isinstance(node, ast.ImportFrom) and node.module
    }
    assert not any("three_laurel" in name for name in imported)
    assert "pb_source_registered_family_issuers" in imported


def test_legacy_3laurel_entry_delegates_to_the_registry_review():
    tree = ast.parse((ROOT / "pb_three_laurel_22_finish_combined_customer.py").read_text(encoding="utf-8"))
    calls = {
        node.func.id for node in ast.walk(tree) if isinstance(node, ast.Call) and isinstance(node.func, ast.Name)
    }
    assert "issue_registered_source_customer_review" in calls
    assert "combine_source_closed_runs" not in calls
