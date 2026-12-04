"""Row-by-row parity between current customer issuers and the generic producers (read-only diagnostic)."""
from __future__ import annotations

from dataclasses import dataclass
from types import SimpleNamespace

import pytest

from tools.compare_customer_rows_with_generic_producers import (
    AMBIGUOUS,
    DIAGNOSTIC_STATUS_LABEL_VALUE_ONLY,
    DIAGNOSTIC_STATUS_MISMATCH,
    DIAGNOSTIC_STATUS_VERIFIED_IDENTITY_PARITY,
    EQUIVALENT,
    FINISH_CONFLICT,
    LABEL_CONTAINED,
    LABEL_DIFFERENT,
    LABEL_MATCH_VALUE_DIFFERS,
    LABEL_SAME,
    LABEL_UNSTATED,
    MISSING,
    SOURCE_IDENTITY_CONFLICT,
    VALUE_MATCH_LABEL_REVIEW,
    compare_customer_rows,
    generic_quantities_from_claim,
    label_relation,
)


def _q(
    qid,
    family,
    value,
    *,
    label=None,
    location=None,
    finish=None,
    source_sha256=None,
    source_page=None,
    physical_room_id=None,
    canonical_floor_id=None,
    source_room_face_record_id=None,
    abstained=False,
    blocking=(),
):
    meta = {}
    if label is not None:
        meta["room_label"] = label
    if location is not None:
        meta["location"] = location
    if finish is not None:
        meta["semantic_finish"] = finish
    if source_sha256 is not None:
        meta["source_sha256"] = source_sha256
    if source_page is not None:
        meta["source_page"] = source_page
    if physical_room_id is not None:
        meta["physical_room_id"] = physical_room_id
    if canonical_floor_id is not None:
        meta["canonical_floor_id"] = canonical_floor_id
    if source_room_face_record_id is not None:
        meta["source_room_face_record_id"] = source_room_face_record_id
    return SimpleNamespace(
        quantity_id=qid, family=family, value=value, metadata=meta, abstained=abstained, blocking_reasons=blocking
    )


def test_label_relation_compares_words_not_spelling():
    assert label_relation(("BED", "2"), ("BED", "2")) == LABEL_SAME
    assert label_relation(("GF", "LIVING"), ("LIVING",)) == LABEL_CONTAINED
    assert label_relation(("LAUNDRY",), ("BATHROOM",)) == LABEL_DIFFERENT
    assert label_relation((), ("LIVING",)) == LABEL_UNSTATED


def test_label_value_match_alone_is_not_source_identity_or_replaceable():
    current = [
        _q("c1", "floor_finish_area", 13.146, location="Media", finish="VINYL"),
        _q("c2", "ceiling_lining", 42.5, location="Garage"),
    ]
    generic = [
        _q("g2", "ceiling_lining", 42.5, label="GARAGE"),
        _q("g1", "floor_finish_area", 13.146, label="MEDIA", finish="vinyl"),
    ]
    report = compare_customer_rows(current, generic)
    assert [row.verdict for row in report.rows] == [EQUIVALENT, EQUIVALENT]
    assert [row.generic_quantity_ids for row in report.rows] == [("g1",), ("g2",)]
    assert report.label_value_equivalent is True
    assert report.source_identity_verified is False
    assert report.replaceable is False
    assert report.diagnostic_status == DIAGNOSTIC_STATUS_LABEL_VALUE_ONLY
    payload = report.to_dict()
    assert payload["diagnostic_only"] is True
    assert payload["measurement_authorized"] is False
    assert payload["commercial_publishable"] is False


def test_independent_source_identity_verification_unlocks_replaceable_diagnostic():
    sha = "a" * 64
    current = [
        _q("c1", "floor_finish_area", 13.146, location="Media", finish="VINYL",
           source_sha256=sha, source_page=2, physical_room_id="room:media"),
        _q("c2", "ceiling_lining", 42.5, location="Garage",
           source_sha256=sha, source_page=2, canonical_floor_id="floor:garage"),
    ]
    generic = [
        _q("g2", "ceiling_lining", 42.5, label="GARAGE",
           source_sha256=sha, source_page=2, canonical_floor_id="floor:garage"),
        _q("g1", "floor_finish_area", 13.146, label="MEDIA", finish="vinyl",
           source_sha256=sha, source_page=2, physical_room_id="room:media"),
    ]
    report = compare_customer_rows(current, generic, source_pdf_sha256=sha)
    assert [row.verdict for row in report.rows] == [EQUIVALENT, EQUIVALENT]
    assert all(row.source_identity_verified for row in report.rows)
    assert report.source_identity_verified is True
    assert report.replaceable is True
    assert report.diagnostic_status == DIAGNOSTIC_STATUS_VERIFIED_IDENTITY_PARITY
    assert report.to_dict()["measurement_authorized"] is False


def test_conflicting_source_identity_is_rejected_even_when_label_and_value_match():
    report = compare_customer_rows(
        [_q("c1", "floor_finish_area", 12.0, location="Bed 2",
            source_sha256="a" * 64, physical_room_id="room:bed2")],
        [_q("g1", "floor_finish_area", 12.0, label="BED 2",
            source_sha256="b" * 64, physical_room_id="room:bed2")],
    )
    assert report.rows[0].verdict == SOURCE_IDENTITY_CONFLICT
    assert "source_sha256_differs" in report.rows[0].reasons
    assert report.source_identity_verified is False
    assert report.replaceable is False
    assert report.diagnostic_status == DIAGNOSTIC_STATUS_MISMATCH

    page_conflict = compare_customer_rows(
        [_q("c1", "floor_finish_area", 12.0, location="Bed 2",
            source_sha256="a" * 64, source_page=2, physical_room_id="room:bed2")],
        [_q("g1", "floor_finish_area", 12.0, label="BED 2",
            source_sha256="a" * 64, source_page=5, physical_room_id="room:bed2")],
    )
    assert page_conflict.rows[0].verdict == SOURCE_IDENTITY_CONFLICT
    assert "source_page_differs" in page_conflict.rows[0].reasons

    room_conflict = compare_customer_rows(
        [_q("c1", "floor_finish_area", 12.0, location="Bed 2",
            source_sha256="a" * 64, physical_room_id="room:bed2")],
        [_q("g1", "floor_finish_area", 12.0, label="BED 2",
            source_sha256="a" * 64, physical_room_id="room:bed3")],
    )
    assert room_conflict.rows[0].verdict == SOURCE_IDENTITY_CONFLICT
    assert "physical_room_id_differs" in room_conflict.rows[0].reasons


def test_value_equal_but_storey_prefixed_label_needs_review_not_acceptance():
    report = compare_customer_rows(
        [_q("c", "ceiling_lining", 30.0, location="GF Living")], [_q("g", "ceiling_lining", 30.0, label="LIVING")]
    )
    (row,) = report.rows
    assert row.verdict == VALUE_MATCH_LABEL_REVIEW and row.label_relation == LABEL_CONTAINED
    assert report.replaceable is False


def test_same_label_different_value_reports_the_exact_delta():
    report = compare_customer_rows(
        [_q("c", "floor_finish_area", 12.6, location="Bed 2")], [_q("g", "floor_finish_area", 12.0, label="BED 2")]
    )
    (row,) = report.rows
    assert row.verdict == LABEL_MATCH_VALUE_DIFFERS
    assert abs(row.delta - (12.0 - 12.6)) < 1e-12


def test_there_is_no_measurement_tolerance():
    report = compare_customer_rows(
        [_q("c", "floor_finish_area", 12.6, location="Bed 2")],
        [_q("g", "floor_finish_area", 12.6 + 1e-6, label="BED 2")],
    )
    assert report.rows[0].verdict == LABEL_MATCH_VALUE_DIFFERS


def test_conflicting_finish_is_not_equivalent():
    report = compare_customer_rows(
        [_q("c", "floor_finish_area", 5.0, location="WC", finish="TILED")],
        [_q("g", "floor_finish_area", 5.0, label="WC", finish="VINYL")],
    )
    assert report.rows[0].verdict == FINISH_CONFLICT


def test_two_same_value_generic_rows_are_ambiguous_never_nearest():
    report = compare_customer_rows(
        [_q("c", "floor_finish_area", 12.6, location="Bed 2")],
        [_q("g1", "floor_finish_area", 12.6, label="BED 2"), _q("g2", "floor_finish_area", 12.6, label="BED 3")],
    )
    assert report.rows[0].verdict == AMBIGUOUS
    assert report.rows[0].generic_quantity_ids == ("g1", "g2")


def test_one_generic_row_claimed_by_two_current_rows_is_ambiguous_for_both():
    report = compare_customer_rows(
        [
            _q("c1", "floor_finish_area", 12.6, location="Bed 2"),
            _q("c2", "floor_finish_area", 12.6, location="Bed 2"),
        ],
        [_q("g", "floor_finish_area", 12.6, label="BED 2")],
    )
    assert [row.verdict for row in report.rows] == [AMBIGUOUS, AMBIGUOUS]
    assert report.replaceable is False


def test_missing_family_and_generic_only_rows_are_reported():
    report = compare_customer_rows(
        [_q("c", "wall_finish_area", 4.2, location="Laundry")],
        [_q("g", "floor_finish_area", 9.0, label="LAUNDRY")],
    )
    assert report.rows[0].verdict == MISSING
    assert report.rows[0].reasons == ("no_generic_row_of_this_family",)
    assert report.generic_only_quantity_ids == ("g",)


def test_abstained_or_blocked_rows_never_match_and_block_replacement():
    report = compare_customer_rows(
        [_q("c", "floor_finish_area", 1.0, location="Hall"), _q("x", "floor_finish_area", None, location="Hall")],
        [_q("g", "floor_finish_area", 1.0, label="HALL", blocking=("unproven",))],
    )
    assert report.rows[0].verdict == MISSING
    assert report.unusable_current_quantity_ids == ("x",)
    assert report.replaceable is False


def test_empty_comparison_is_never_replaceable():
    assert compare_customer_rows([], []).replaceable is False


def test_generic_quantities_are_collected_from_every_quantity_evidence_field():
    @dataclass(frozen=True)
    class Claim:
        floor_finish_quantity_evidence: tuple = ()
        ceiling_lining_quantity_evidence: tuple = ()
        canonical_rooms: tuple = ()

    a, b, c = object(), object(), object()
    claim = Claim(floor_finish_quantity_evidence=(a,), ceiling_lining_quantity_evidence=(b,), canonical_rooms=(c,))
    collected = generic_quantities_from_claim(claim)
    assert set(map(id, collected)) == {id(a), id(b)}


def test_cli_runs_issuers_and_live_claim_and_writes_a_report(tmp_path, monkeypatch):
    import json
    import sys
    import types

    import pb_live_physical_net_wall_integration as live
    from tools import compare_customer_rows_with_generic_producers as tool

    pdf = tmp_path / "original.pdf"
    pdf.write_bytes(b"%PDF-1.4\n")
    issuer_module = types.ModuleType("fake_row_issuer")
    seen = {}

    def issue(path, *, workspace_id):
        seen["args"] = (path, workspace_id)
        return SimpleNamespace(status="FIRM", quantities=(_q("c", "floor_finish_area", 7.5, location="Study"),))

    issuer_module.issue = issue
    monkeypatch.setitem(sys.modules, "fake_row_issuer", issuer_module)

    @dataclass(frozen=True)
    class Claim:
        floor_finish_quantity_evidence: tuple = ()

    def fake_claim(path, **kwargs):
        seen["claim_kwargs"] = kwargs
        return Claim(floor_finish_quantity_evidence=(_q("g", "floor_finish_area", 7.5, label="STUDY"),))

    monkeypatch.setattr(live, "collect_live_physical_net_wall_claim", fake_claim)
    out = tmp_path / "report.json"
    assert tool.main(["--pdf", str(pdf), "--issuer", "fake_row_issuer:issue", "--out", str(out),
                      "--claim-flag", "layered_doorway_room_rings"]) == 0
    report = json.loads(out.read_text())
    assert report["diagnostic_only"] is True
    assert report["diagnostic_status"] == DIAGNOSTIC_STATUS_LABEL_VALUE_ONLY
    assert report["label_value_equivalent"] is True
    assert report["source_identity_verified"] is False
    assert report["replaceable"] is False
    assert report["counts"] == {"EQUIVALENT": 1}
    assert seen["args"] == (str(pdf), 1)
    assert seen["claim_kwargs"] == {"include_surface_finishes": True, "layered_doorway_room_rings": True}


def test_cli_refuses_to_overwrite_existing_output_input_pdf_or_frozen_holdout(tmp_path, monkeypatch):
    import sys
    import types

    import pb_live_physical_net_wall_integration as live
    from tools import compare_customer_rows_with_generic_producers as tool

    pdf = tmp_path / "original.pdf"
    pdf_bytes = b"%PDF-1.4\noriginal-bytes\n"
    pdf.write_bytes(pdf_bytes)

    called = {"issuer": 0}
    issuer_module = types.ModuleType("fake_row_issuer_guard")

    def issue(path, *, workspace_id):
        called["issuer"] += 1
        return SimpleNamespace(status="FIRM", quantities=())

    issuer_module.issue = issue
    monkeypatch.setitem(sys.modules, "fake_row_issuer_guard", issuer_module)
    monkeypatch.setattr(live, "collect_live_physical_net_wall_claim", lambda *a, **k: SimpleNamespace())

    # 1. Existing output file must never be overwritten (preflight fails before running issuer).
    existing = tmp_path / "existing.json"
    existing.write_text("KEEP-ME", encoding="utf-8")
    with pytest.raises(FileExistsError):
        tool.main(["--pdf", str(pdf), "--issuer", "fake_row_issuer_guard:issue", "--out", str(existing)])
    assert existing.read_text(encoding="utf-8") == "KEEP-ME"
    assert called["issuer"] == 0

    # 2. Output pointing at the input PDF itself must be rejected.
    with pytest.raises(ValueError, match="protected evidence"):
        tool.main(["--pdf", str(pdf), "--issuer", "fake_row_issuer_guard:issue", "--out", str(pdf)])
    assert pdf.read_bytes() == pdf_bytes
    assert called["issuer"] == 0

    # 3. Output inside frozen holdout root must be rejected.
    frozen_target = tool._FROZEN_ROOT / "should_not_create.json"
    with pytest.raises(ValueError, match="protected evidence"):
        tool.main(["--pdf", str(pdf), "--issuer", "fake_row_issuer_guard:issue", "--out", str(frozen_target)])
    assert not frozen_target.exists()
    assert called["issuer"] == 0
