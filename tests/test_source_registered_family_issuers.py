"""Source-keyed registered family issuers: the shared handoff never branches on a project (#4594 P0, #4599).

No private original is needed: issuers here are synthetic, but they seal and project REAL signed source-closed runs and
customer rows through the same production functions the original issuers use, for an arbitrary synthetic source.
"""
from __future__ import annotations

import sys
import types
from pathlib import Path

import pytest

import tools.run_source_closed_project_handoff as handoff
from pb_customer_output_verification import verify_sealed_customer_output
from pb_migration_contracts import QuantityEvidence, stable_contract_id
from pb_quantity_takeoff_adapter import (
    CommercialMeasurementAuthority,
    CommercialTakeoffSourceTrace,
    quantities_to_takeoff_output_rows,
)
from pb_source_closed_run_export import combine_source_closed_runs, seal_source_closed_run
from pb_source_registered_family_issuers import (
    _REGISTRY,
    REGISTERED_SOURCE_FAMILY_SLOTS,
    RegisteredSourceFamilySlot,
    SourceFamilyIssuerRef,
    issuer_receipt,
    preflight_registered_source_family_issuers,
    registered_slot,
    registered_source_family_slots,
    require_source_issuer_revision_contract,
    resolve_issuer,
    validate_source_family_registry,
)
from tools.audit_no_job_specific_shared_rules import SHARED_PRODUCTION_RULES, audit_paths

ROOT = Path(__file__).resolve().parents[1]
SYNTHETIC_SHA = "5e" * 32
OTHER_SHA = "a1" * 32
SYNTHETIC_MODULE = "synthetic_registered_family_issuer_module"


def _document_id(sha: str) -> str:
    return "live-source:" + sha[:32]


def _revision_id(sha: str) -> str:
    return stable_contract_id(
        "source_revision", {"document_id": _document_id(sha), "source_sha256": sha}, digest_chars=32,
    )


def _signed_issue(sha: str, project: str, prefix: str, values: tuple[float, ...], *, workspace_id: int):
    """One genuinely sealed + customer-projected family issue for a synthetic source."""
    quantities, traces, authorities = [], {}, {}
    for index, value in enumerate(values):
        ref = f"synthetic-room-{prefix}-{index}"
        quantity_id = stable_contract_id("synthetic_floor_finish", {"ref": ref, "project": project}, digest_chars=32)
        dimension_ids = (f"{prefix}-dim-{index}-a", f"{prefix}-dim-{index}-b")
        quantities.append(QuantityEvidence(
            quantity_id=quantity_id, family="floor_finish_area", semantic_key=f"floor_finish_area:{ref}:VINYL:VINYL",
            value=value, unit="m2", input_entity_ids=(ref,), authority="figured_dimension", status="firm",
            confidence=1.0, abstained=False,
            metadata={
                "document_id": _document_id(sha), "revision_id": _revision_id(sha), "project_id": project,
                "source_sha256": sha, "workspace_id": workspace_id, "source_page": "1",
                "viewport_id": "synthetic-viewport", "canonical_floor_id": ref, "physical_floor_id": ref,
                "physical_room_id": ref, "finish_code": "VINYL", "semantic_finish": "VINYL",
                "commercial_projection_allowed": True, "takeoff_eligible": True,
                "figured_dimension_ids": dimension_ids, "element": "Floor finish area", "row_role": "floor_area",
                "section": "Internal", "location": ref, "substrate": "Concrete slab", "finish_system": "Vinyl",
                "object_ref": ref,
            },
        ))
        traces[quantity_id] = CommercialTakeoffSourceTrace(
            workspace_id=workspace_id, project_id=project, document_id=_document_id(sha), source_sha256=sha,
            source_page="1", viewport_id="synthetic-viewport", revision_id=_revision_id(sha),
            current_revision_id=_revision_id(sha), canonical_entity_ids=(ref,), evidence_ids=dimension_ids,
            metadata={"review_required": True, "object_ref": ref, "trade_category": "flooring"},
        )
        authorities[quantity_id] = CommercialMeasurementAuthority(
            method="figured_dimension", figured_dimension_ids=dimension_ids,
            metadata={"finish_code": "VINYL", "semantic_finish": "VINYL", "object_ref": ref},
        )
    sealed = seal_source_closed_run(tuple(quantities), project_id=project, traces_by_quantity_id=traces)
    rows = tuple(quantities_to_takeoff_output_rows(
        tuple(quantities), traces_by_quantity_id=traces, authorities_by_quantity_id=authorities,
    ))
    verify_sealed_customer_output(sealed, rows)
    return types.SimpleNamespace(
        status="FIRM_SOURCE_CUSTOMER_TO_REVIEW", sealed_run=sealed, quantities=tuple(quantities), customer_rows=rows,
    )


@pytest.fixture
def synthetic_issuers(monkeypatch):
    """A synthetic issuer module registered for SYNTHETIC_SHA, recording its calls."""
    calls: list[tuple[str, int]] = []
    module = types.ModuleType(SYNTHETIC_MODULE)
    module.DOCUMENT_ID = _document_id(SYNTHETIC_SHA)
    module.SOURCE_SHA256 = SYNTHETIC_SHA
    module.REVISION_ID = _revision_id(SYNTHETIC_SHA)
    module.project = "synthetic-project"

    def make(name, values):
        def issue(pdf_path, *, workspace_id):
            calls.append((name, workspace_id))
            return _signed_issue(SYNTHETIC_SHA, module.project, name, values, workspace_id=workspace_id)
        return issue

    module.issue_wet = make("wet", (4.25, 5.5, 2.0, 3.125))
    module.issue_vinyl = make("vinyl", (11.0, 9.75, 13.5))
    module.issue_tile = make("tile", (6.0,))
    monkeypatch.setitem(sys.modules, SYNTHETIC_MODULE, module)
    return module, calls


def _ref(function: str, count: int, family: str = "floor_finish_area", **overrides) -> SourceFamilyIssuerRef:
    fields = dict(
        module=SYNTHETIC_MODULE, function=function, quantity_family=family, expected_count=count,
        document_id_attr="DOCUMENT_ID", source_sha256_attr="SOURCE_SHA256", revision_id_attr="REVISION_ID",
    )
    fields.update(overrides)
    return SourceFamilyIssuerRef(**fields)


def _slot(issuers, *, sha=SYNTHETIC_SHA, slot="floor_finish_area", **overrides) -> RegisteredSourceFamilySlot:
    fields = dict(source_sha256=sha, slot=slot, issuers=tuple(issuers), handoff_reason_code="synthetic_handoff")
    fields.update(overrides)
    return RegisteredSourceFamilySlot(**fields)


# --------------------------------------------------------------------------- registry shape and lookup


def test_live_registry_is_valid_and_every_issuer_receipt_is_the_canonical_source_revision():
    validate_source_family_registry(_REGISTRY)
    assert {entry.slot for entry in _REGISTRY} <= set(REGISTERED_SOURCE_FAMILY_SLOTS)
    for entry in _REGISTRY:
        for issuer in entry.issuers:
            assert callable(resolve_issuer(issuer))
            document_id, sha, revision = issuer_receipt(issuer)
            assert sha == entry.source_sha256
            assert document_id == _document_id(entry.source_sha256)
            assert revision == _revision_id(entry.source_sha256)
    # Unchanged cardinalities and combination order moved out of the shared runner.
    original_slots = registered_source_family_slots(_REGISTRY[0].source_sha256)
    floor = [entry for entry in original_slots if entry.slot == "floor_finish_area"]
    assert [issuer.function for issuer in floor[0].issuers] == [
        "issue_original_three_laurel_wet_area_floor_customer_quantities",
        "issue_original_three_laurel_vinyl_floor_customer_quantities",
    ]
    assert {entry.slot: entry.expected_count for entry in original_slots} == {
        "floor_finish_area": 7, "wall_finish_area": 8, "ceiling_area": 7,
    }


def test_lookup_is_by_exact_full_lowercase_digest_only():
    registered = _REGISTRY[0].source_sha256
    slots = registered_source_family_slots(registered)
    assert [entry.slot for entry in slots] == ["floor_finish_area", "wall_finish_area", "ceiling_area"]
    for other in ("0" * 64, registered.upper(), registered[:-1], registered + "0", "", None, 7, b"x" * 64):
        assert registered_source_family_slots(other) == ()
        assert preflight_registered_source_family_issuers(other) == ()


def test_lookup_returns_runner_slot_order_regardless_of_registry_order(synthetic_issuers):
    registry = (
        _slot((_ref("issue_tile", 1, "ceiling_lining"),), slot="ceiling_area"),
        _slot((_ref("issue_wet", 4),), slot="floor_finish_area"),
    )
    for ordering in (registry, tuple(reversed(registry))):
        slots = registered_source_family_slots(SYNTHETIC_SHA, registry=ordering)
        assert [entry.slot for entry in slots] == ["floor_finish_area", "ceiling_area"]
        assert registered_slot(slots, "wall_finish_area") is None
        assert registered_slot(slots, "ceiling_area").issuers[0].function == "issue_tile"


@pytest.mark.parametrize("bad", [
    lambda: (_slot((_ref("issue_wet", 4),)), _slot((_ref("issue_vinyl", 3),))),            # duplicate slot
    lambda: (_slot((_ref("issue_wet", 4),), slot="opening_area"),),                          # unknown slot
    lambda: (_slot(()),),                                                                    # no issuers
    lambda: (_slot((_ref("issue_wet", 0),)),),                                               # zero count
    lambda: (_slot((_ref("issue_wet", True),)),),                                            # bool count
    lambda: (_slot((_ref("issue_wet", 4.0),)),),                                             # float count
    lambda: (_slot((_ref("issue_wet", 4), _ref("issue_wet", 4))),),                          # issuer twice
    lambda: (_slot((_ref("issue wet", 4),)),),                                               # bad name
    lambda: (_slot((_ref("issue_wet", 4, module="a..b"),)),),                                # bad module
    lambda: (_slot((_ref("issue_wet", 4, quantity_family=" "),)),),                          # no family
    lambda: (_slot((_ref("issue_wet", 4),), sha=SYNTHETIC_SHA.upper()),),                    # non-canonical sha
    lambda: (_slot((_ref("issue_wet", 4),), handoff_reason_code=""),),                       # no reason code
    lambda: (_slot((_ref("issue_wet", 4),), authority_path=" "),),                           # blank path
    lambda: (RegisteredSourceFamilySlot(                                                     # list, not tuple
        source_sha256=SYNTHETIC_SHA, slot="floor_finish_area", issuers=[_ref("issue_wet", 4)],
        handoff_reason_code="synthetic_handoff",
    ),),
])
def test_malformed_registry_is_rejected_before_any_lookup(bad):
    registry = bad()
    with pytest.raises((ValueError, TypeError)):
        registered_source_family_slots(SYNTHETIC_SHA, registry=registry)
    with pytest.raises((ValueError, TypeError)):
        registered_source_family_slots(OTHER_SHA, registry=registry)


def test_non_registration_entries_raise_type_errors():
    with pytest.raises(TypeError):
        validate_source_family_registry(({"source_sha256": SYNTHETIC_SHA},))
    with pytest.raises(TypeError):
        validate_source_family_registry((_slot(("not-an-issuer",)),))


# --------------------------------------------------------------------------- revision contract (#4599)


def test_preflight_proves_every_registered_receipt_before_decode(synthetic_issuers):
    module, calls = synthetic_issuers
    registry = (
        _slot((_ref("issue_wet", 4), _ref("issue_vinyl", 3))),
        _slot((_ref("issue_tile", 1, "wall_finish_area"),), slot="wall_finish_area"),
    )
    assert [e.slot for e in preflight_registered_source_family_issuers(SYNTHETIC_SHA, registry=registry)] == [
        "floor_finish_area", "wall_finish_area",
    ]
    assert preflight_registered_source_family_issuers(OTHER_SHA, registry=registry) == ()
    assert calls == []                                   # preflight never runs an issuer


@pytest.mark.parametrize("attribute, value", [
    ("REVISION_ID", "3laurel_sha_014e9f68b377bef4fb55"),   # the historical #4599 divergent revision form
    ("REVISION_ID", _revision_id(OTHER_SHA)),
    ("DOCUMENT_ID", _document_id(OTHER_SHA)),
    ("SOURCE_SHA256", OTHER_SHA),
    ("REVISION_ID", None),
])
def test_one_divergent_issuer_revision_fails_the_whole_source_before_decode(synthetic_issuers, attribute, value):
    module, _calls = synthetic_issuers
    setattr(module, attribute, value)
    registry = (_slot((_ref("issue_wet", 4), _ref("issue_vinyl", 3))),)
    with pytest.raises(ValueError, match="revision_mismatch_before_decode"):
        preflight_registered_source_family_issuers(SYNTHETIC_SHA, registry=registry)


def test_runner_reexports_the_same_revision_contract():
    assert handoff.require_source_issuer_revision_contract is require_source_issuer_revision_contract


# --------------------------------------------------------------------------- slot handoff parity


def _legacy_two_issuer_floor_handoff(pdf, *, workspace_id, sha, project, first, second):
    """The pre-registry runner algorithm for a two-issuer floor slot, kept here as the parity reference."""
    vinyl = handoff._verified_source_family_handoff(
        pdf, workspace_id=workspace_id, source_sha256=sha, issuer=second, family="floor_finish_area",
        expected_count=3,
    )
    wet = handoff._verified_source_family_handoff(
        pdf, workspace_id=workspace_id, source_sha256=sha, issuer=first, family="floor_finish_area",
        expected_count=4,
    )
    if vinyl is None or wet is None:
        return None
    sealed = combine_source_closed_runs((wet[1], vinyl[1]), project_id=project)
    quantities = tuple(wet[0]) + tuple(vinyl[0])
    rows = tuple(wet[2]) + tuple(vinyl[2])
    assert handoff._source_family_customers_verified(quantities, sealed, rows, source_sha256=sha, expected_count=7)
    return quantities, sealed, rows


def test_two_issuer_slot_is_byte_identical_to_the_legacy_runner_path(synthetic_issuers, tmp_path):
    module, calls = synthetic_issuers
    pdf = tmp_path / "synthetic.pdf"
    registration = _slot((_ref("issue_wet", 4), _ref("issue_vinyl", 3)))
    new = handoff._registered_source_family_handoff(
        pdf, registration, workspace_id=3, source_sha256=SYNTHETIC_SHA, project_id="synthetic-project",
    )
    legacy = _legacy_two_issuer_floor_handoff(
        pdf, workspace_id=3, sha=SYNTHETIC_SHA, project="synthetic-project",
        first=module.issue_wet, second=module.issue_vinyl,
    )
    assert new is not None and legacy is not None
    assert new[0] == legacy[0]
    assert new[2] == legacy[2]
    assert new[1].to_dict() == legacy[1].to_dict()
    assert (new[1].run_id, new[1].fingerprint) == (legacy[1].run_id, legacy[1].fingerprint)
    assert len(new[0]) == len(new[2]) == 7
    assert {workspace for _name, workspace in calls} == {3}


def test_single_issuer_slot_returns_the_issuers_own_verified_seal(synthetic_issuers, tmp_path):
    module, calls = synthetic_issuers
    registration = _slot((_ref("issue_tile", 1),))
    quantities, sealed, rows = handoff._registered_source_family_handoff(
        tmp_path / "s.pdf", registration, workspace_id=1, source_sha256=SYNTHETIC_SHA, project_id="synthetic-project",
    )
    direct = module.issue_tile(tmp_path / "s.pdf", workspace_id=1)
    assert sealed.to_dict() == direct.sealed_run.to_dict()
    assert quantities == direct.quantities and rows == direct.customer_rows


def test_single_issuer_slot_fails_closed_when_the_caller_project_differs(synthetic_issuers, tmp_path):
    registration = _slot((_ref("issue_tile", 1),))
    assert handoff._registered_source_family_handoff(
        tmp_path / "s.pdf", registration, workspace_id=1,
        source_sha256=SYNTHETIC_SHA, project_id="relabelled",
    ) is None


def test_combined_slot_fails_closed_when_the_caller_project_differs(synthetic_issuers, tmp_path):
    registration = _slot((_ref("issue_wet", 4), _ref("issue_vinyl", 3)))
    assert handoff._registered_source_family_handoff(
        tmp_path / "s.pdf", registration, workspace_id=1, source_sha256=SYNTHETIC_SHA, project_id="relabelled",
    ) is None


@pytest.mark.parametrize("mutation", ["wrong_count", "missing_function", "wrong_family", "wrong_sha", "unsealed"])
def test_any_failing_member_withholds_the_whole_slot(synthetic_issuers, tmp_path, mutation):
    module, calls = synthetic_issuers
    first, second = _ref("issue_wet", 4), _ref("issue_vinyl", 3)
    sha = SYNTHETIC_SHA
    if mutation == "wrong_count":
        second = _ref("issue_vinyl", 2)
    elif mutation == "missing_function":
        second = _ref("issue_absent", 3)
    elif mutation == "wrong_family":
        second = _ref("issue_vinyl", 3, "wall_finish_area")
    elif mutation == "wrong_sha":
        sha = OTHER_SHA
    else:
        module.issue_vinyl = lambda pdf_path, *, workspace_id: types.SimpleNamespace(
            status="ABSTAINED", sealed_run=None, quantities=(), customer_rows=(),
        )
    registration = _slot((first, second), sha=SYNTHETIC_SHA)
    assert handoff._registered_source_family_handoff(
        tmp_path / "s.pdf", registration, workspace_id=1, source_sha256=sha, project_id="synthetic-project",
    ) is None
    if mutation == "wrong_sha":
        assert calls == []                                   # a registration never runs for another source


def test_issuers_run_in_registration_order_and_stop_at_the_first_failure(synthetic_issuers, tmp_path):
    module, calls = synthetic_issuers
    order = _slot((_ref("issue_vinyl", 3), _ref("issue_wet", 4)))
    handoff._registered_source_family_handoff(
        tmp_path / "s.pdf", order, workspace_id=1, source_sha256=SYNTHETIC_SHA, project_id="synthetic-project",
    )
    assert [name for name, _ in calls] == ["vinyl", "wet"]
    calls.clear()
    broken = _slot((_ref("issue_vinyl", 99), _ref("issue_wet", 4)))
    assert handoff._registered_source_family_handoff(
        tmp_path / "s.pdf", broken, workspace_id=1, source_sha256=SYNTHETIC_SHA, project_id="synthetic-project",
    ) is None
    assert [name for name, _ in calls] == ["vinyl"]


# --------------------------------------------------------------------------- no project branch in the shared runner


def test_shared_runner_is_audited_and_has_no_project_or_source_literal():
    assert "tools/run_source_closed_project_handoff.py" in SHARED_PRODUCTION_RULES
    assert audit_paths(ROOT, ("tools/run_source_closed_project_handoff.py",)) == ()


def test_shared_runner_never_compares_the_project_id_to_choose_registered_issuers():
    import ast

    tree = ast.parse((ROOT / "tools/run_source_closed_project_handoff.py").read_text(encoding="utf-8"))
    for node in ast.walk(tree):
        if isinstance(node, ast.Compare):
            names = {n.id for n in ast.walk(node) if isinstance(n, ast.Name)}
            assert "project_id" not in names or not names & {"registered_source_slots", "source_sha256"}, (
                f"project-keyed source branch at line {node.lineno}"
            )


def test_maryborough_retention_registry_preserves_office_and_recovers_pwd():
    from pb_maryborough_customer_authority import MARYBOROUGH_SOURCE_SHA256
    slots = preflight_registered_source_family_issuers(MARYBOROUGH_SOURCE_SHA256)
    assert [(s.slot, s.expected_count) for s in slots] == [("floor_finish_area", 2), ("ceiling_area", 1)]
    assert [i.function for s in slots for i in s.issuers] == [
        "issue_all_original_maryborough_customer_quantities",
        "issue_original_maryborough_pwd_customer_quantities",
        "issue_original_maryborough_ceiling_customer_quantities",
    ]


def test_original_maryborough_registered_handoff_retains_office(tmp_path):
    import os
    from pb_maryborough_customer_authority import MARYBOROUGH_SOURCE_SHA256, MARYBOROUGH_PROJECT_ID
    path = Path(os.environ.get("PLANREADER_ORIGINAL_MARYBOROUGH", "documents/sources/Arch_Combined_Maryborough_Service_Station.pdf"))
    if not path.is_file():
        pytest.skip("private original Maryborough PDF unavailable")
    slots = preflight_registered_source_family_issuers(MARYBOROUGH_SOURCE_SHA256)
    for slot in slots:
        result = handoff._registered_source_family_handoff(path, slot, workspace_id=1,
            source_sha256=MARYBOROUGH_SOURCE_SHA256, project_id=MARYBOROUGH_PROJECT_ID)
        assert result is not None
        quantities, sealed, rows = result
        expected = {"OFFICE": 9.05352}
        if slot.slot == "floor_finish_area":
            expected["PWD"] = 7.854
        assert len(quantities) == len(rows) == len(expected)
        assert {r["location"]: r["quantity"] for r in rows} == expected
        assert len({r["quantity_id"] for r in rows}) == len(expected)
        assert all(r["quantity_status"] == "To review" for r in rows)
        verify_sealed_customer_output(sealed, rows)
