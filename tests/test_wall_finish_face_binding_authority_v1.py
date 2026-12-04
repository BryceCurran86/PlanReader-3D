from __future__ import annotations

from dataclasses import replace
from pathlib import Path
from types import SimpleNamespace

import fitz
import pytest

import pb_wall_finish_face_binding_authority as finish_binding_module
from pb_migration_contracts import EvidenceResolutionStatus, stable_contract_id
from pb_wall_finish_face_binding_authority import (
    FINISH_BINDING_TARGET_CONFLICT,
    FINISH_BINDING_UNAVAILABLE,
    FINISH_SCOPE_PARTIAL,
    FINISH_SCOPE_UNIVERSE_UNAVAILABLE,
    FinishScopeStatus,
    PhysicalFaceRole,
    WallFinishCompleteScopeRecord,
    WallFinishFaceBindingAuthority,
    WallFinishFaceBindingProducer,
    WallFinishFaceBindingRecord,
    WallFinishFaceBindingScopeResult,
    WallFinishFaceBindingScopeSelector,
    _AUTHORITY_SEAL,
    _Line,
    _RECORD_SEAL,
    _Terminator,
    _finish_semantics,
    _leader_paths,
    _partial_scope,
    _semantic_face,
    _target_from_terminator,
    _viewport_owned_lines,
)
from pb_source_visibility_authority import SourceVisibilityProducer
from pb_wall_role_authority import WallRoleClassification


def test_item19b_viewport_set_preserves_resolved_but_rejects_derived_when_siblings_overlap(
    monkeypatch,
) -> None:
    resolved = SimpleNamespace(
        view_id="resolved",
        bounding_box=(0.0, 0.0, 100.0, 100.0),
        status="resolved",
    )
    derived = SimpleNamespace(
        view_id="derived",
        bounding_box=(50.0, 0.0, 150.0, 100.0),
        status="derived",
    )
    monkeypatch.setattr(
        finish_binding_module,
        "segment_page_viewports",
        lambda page, *, page_number: [resolved, derived],
    )
    monkeypatch.setattr(
        finish_binding_module,
        "is_segment_page_viewports_product",
        lambda viewport: True,
    )
    monkeypatch.setattr(
        finish_binding_module,
        "is_authoritative_derived_viewport",
        lambda viewport: viewport is derived,
    )
    monkeypatch.setattr(
        finish_binding_module,
        "validate_non_overlapping_viewports",
        lambda rows: False,
    )

    assert finish_binding_module._authoritative_viewports(object(), 1) == (resolved,)


def _line(obs: str, raw: str, x1: float, y1: float, x2: float, y2: float) -> _Line:
    return _Line(obs, raw, (x1, y1, x2, y2))


def _term(x: float, y: float, size: float = 2.0) -> _Terminator:
    box = (x - size, y - size, x + size, y + size)
    return _Terminator("term-1", box, (x, y))




def test_viewport_owned_leader_lines_are_independent_of_wall_observations() -> None:
    plan = SimpleNamespace(
        view_id="plan",
        bounding_box=(0.0, 0.0, 100.0, 100.0),
    )
    elevation = SimpleNamespace(
        view_id="elevation",
        bounding_box=(120.0, 0.0, 220.0, 100.0),
    )
    leader = _line("leader-obs", "leader-raw", 10.0, 10.0, 90.0, 10.0)
    other = _line("other-obs", "other-raw", 130.0, 10.0, 200.0, 10.0)

    assert _viewport_owned_lines(
        (other, leader),
        plan,
        (plan, elevation),
    ) == (leader,)


def test_viewport_owned_leader_lines_abstain_on_competing_viewport_ownership() -> None:
    first = SimpleNamespace(
        view_id="first",
        bounding_box=(0.0, 0.0, 100.0, 100.0),
    )
    second = SimpleNamespace(
        view_id="second",
        bounding_box=(50.0, 0.0, 150.0, 100.0),
    )
    ambiguous = _line("leader-obs", "leader-raw", 60.0, 10.0, 90.0, 10.0)

    assert _viewport_owned_lines(
        (ambiguous,),
        first,
        (first, second),
    ) == ()


def _transform_line(line: _Line, *, tx=0.0, ty=0.0, scale=1.0, quarter_turns=0) -> _Line:
    def point(x, y):
        x, y = x * scale, y * scale
        for _ in range(quarter_turns % 4):
            x, y = -y, x
        return x + tx, y + ty
    p1 = point(line.geometry[0], line.geometry[1])
    p2 = point(line.geometry[2], line.geometry[3])
    return _Line(line.observation_id, line.raw_id, (*p1, *p2))


def _transform_box(box, *, tx=0.0, ty=0.0, scale=1.0, quarter_turns=0):
    pts = []
    for x, y in ((box[0], box[1]), (box[2], box[1]), (box[2], box[3]), (box[0], box[3])):
        x, y = x * scale, y * scale
        for _ in range(quarter_turns % 4):
            x, y = -y, x
        pts.append((x + tx, y + ty))
    return (min(p[0] for p in pts), min(p[1] for p in pts), max(p[0] for p in pts), max(p[1] for p in pts))


def _write_direct_finish_plan(
    path: Path,
    *,
    note_gap: float = 0.0,
    wall_gap: float = 0.0,
    note: str = "wall key to finish externally",
) -> None:
    doc = fitz.open()
    page = doc.new_page(width=300.0, height=200.0)
    # Production Item 19B now consumes the exact authenticated F.07 viewport
    # wall scope, so the synthetic E2E source includes a real producer-owned
    # viewport rather than monkeypatching caller geometry.
    page.draw_rect(fitz.Rect(20.0, 15.0, 280.0, 185.0), color=(0, 0, 0), width=1)
    page.insert_text((120.0, 178.0), "GROUND FLOOR PLAN", fontsize=9)
    for first, second in (
        ((50.0, 50.0), (250.0, 50.0)),
        ((250.0, 50.0), (250.0, 150.0)),
        ((250.0, 150.0), (50.0, 150.0)),
        ((50.0, 150.0), (50.0, 50.0)),
        ((150.0, 50.0), (150.0, 150.0)),
    ):
        page.draw_line(fitz.Point(*first), fitz.Point(*second), color=(0, 0, 0), width=1)

    # Native finish annotation. With insert_text(), the first word begins at x=80
    # and its source bbox spans the baseline y=100.
    page.insert_text(
        fitz.Point(80.0, 100.0),
        note,
        fontsize=8,
        color=(0, 0, 0),
    )

    # Positive geometry is source contact, not a tolerance search. note_gap moves
    # only the annotation-side endpoint; wall_gap moves the terminator off wall x=50.
    terminator_center_x = 50.0 + wall_gap
    radius = 2.0
    leader_start_x = 80.0 - note_gap
    leader_end_x = terminator_center_x + radius
    # Mark the synthetic callout leader with source drafting metadata that
    # the canonical wall Stage-A filter independently recognizes as non-wall.
    # Item 19B still consumes the exact native visible segment as leader
    # evidence; this avoids making the same primitive both a leader and an
    # authenticated physical-wall candidate in the positive fixture.
    page.draw_line(
        fitz.Point(leader_start_x, 100.0),
        fitz.Point(leader_end_x, 100.0),
        color=(0, 0, 0),
        dashes="[3 2] 0",
        width=0.5,
    )
    page.draw_circle(
        fitz.Point(terminator_center_x, 100.0),
        radius,
        color=(0, 0, 0),
        fill=(0, 0, 0),
        width=0.5,
    )
    doc.save(path)
    doc.close()


def _run_direct_finish_plan(
    path: Path,
    monkeypatch,
):
    source = SourceVisibilityProducer(
        producer_method="item19b-e2e-test",
        producer_version="1.0",
    )
    source.ingest_native_pdf_bytes(
        document_id=f"test:{path.name}",
        source_bytes=path.read_bytes(),
        source_locator=str(path),
    )
    return WallFinishFaceBindingProducer.from_source_visibility_producer(
        source,
        page_ids=("1",),
    )


def _binding(**changes) -> WallFinishFaceBindingRecord:
    base = dict(
        binding_id="bind-1",
        document_id="doc",
        revision_id="r1",
        source_sha256="a" * 64,
        snapshot_id="snap",
        page_id="54",
        viewport_id="vp",
        decision_scope_id="finish-callout:vp",
        physical_wall_id="wall-1",
        physical_face_id="face-1",
        physical_face_role=PhysicalFaceRole.EXTERIOR_FACE,
        source_face_segment_ids=("wall-seg",),
        trade_scope_id="external_key_pointing",
        finish_material="key_pointing",
        annotation_observation_ids=("ann",),
        leader_path_ids=("lead-1", "lead-2"),
        terminator_primitive_ids=("term-1",),
        wall_role_record_id="role-1",
        wall_role=WallRoleClassification.EXTERNAL,
        source_evidence_ids=("ann", "lead-1", "lead-2", "term-1", "role-1"),
        source_evidence_kind="native_direct_finish_callout",
        decision_scope_complete=False,
        status=EvidenceResolutionStatus.CORROBORATED,
        reason_codes=("wall_finish_face_binding_resolved",),
        _seal=_RECORD_SEAL,
    )
    base.update(changes)
    return WallFinishFaceBindingRecord(**base)


def test_producer_end_to_end_binds_native_callout_to_exact_external_face(
    tmp_path: Path,
    monkeypatch,
) -> None:
    path = tmp_path / "direct-finish-positive.pdf"
    _write_direct_finish_plan(path)

    producer = _run_direct_finish_plan(path, monkeypatch)
    bindings = [
        record
        for result in producer.published_results()
        for record in result.bindings
    ]

    assert bindings
    assert all(record.status is EvidenceResolutionStatus.CORROBORATED for record in bindings)
    assert any(
        record.wall_role is WallRoleClassification.EXTERNAL
        and record.physical_face_role is PhysicalFaceRole.EXTERIOR_FACE
        and record.trade_scope_id == "external_key_pointing"
        and record.finish_material == "key_pointing"
        and record.decision_scope_complete is False
        for record in bindings
    )


def test_producer_end_to_end_authenticated_viewport_replay_preserves_binding_identity(
    tmp_path: Path,
    monkeypatch,
) -> None:
    path = tmp_path / "direct-finish-viewport-replay.pdf"
    _write_direct_finish_plan(path)

    first = _run_direct_finish_plan(path, monkeypatch)
    second = _run_direct_finish_plan(path, monkeypatch)

    first_bindings = [
        record
        for result in first.published_results()
        for record in result.bindings
        if record.trade_scope_id == "external_key_pointing"
    ]
    second_bindings = [
        record
        for result in second.published_results()
        for record in result.bindings
        if record.trade_scope_id == "external_key_pointing"
    ]

    assert len(first_bindings) == 1
    assert len(second_bindings) == 1
    assert first_bindings[0].viewport_id == second_bindings[0].viewport_id
    assert first_bindings[0].physical_wall_decision_scope_id == second_bindings[0].physical_wall_decision_scope_id
    assert first_bindings[0].physical_face_id == second_bindings[0].physical_face_id
    assert first_bindings[0].binding_id == second_bindings[0].binding_id


def test_producer_end_to_end_near_text_gap_abstains(
    tmp_path: Path,
    monkeypatch,
) -> None:
    path = tmp_path / "direct-finish-note-gap.pdf"
    # 0.005pt would have been accepted by the old epsilon-expanded path.
    _write_direct_finish_plan(path, note_gap=0.005)

    producer = _run_direct_finish_plan(path, monkeypatch)

    assert not [
        record
        for result in producer.published_results()
        for record in result.bindings
    ]


def test_producer_end_to_end_near_wall_gap_abstains(
    tmp_path: Path,
    monkeypatch,
) -> None:
    path = tmp_path / "direct-finish-wall-gap.pdf"
    # Circle radius is 2pt, so center x=52.005 leaves a 0.005pt gap to wall x=50.
    _write_direct_finish_plan(path, wall_gap=2.005)

    producer = _run_direct_finish_plan(path, monkeypatch)

    assert not [
        record
        for result in producer.published_results()
        for record in result.bindings
    ]


def test_producer_api_rejects_caller_both_faces(tmp_path: Path) -> None:
    path = tmp_path / "direct-finish-both-faces.pdf"
    _write_direct_finish_plan(path)
    source = SourceVisibilityProducer(
        producer_method="item19b-both-faces-rejection-test",
        producer_version="1.0",
    )
    source.ingest_native_pdf_bytes(
        document_id="test:both-faces",
        source_bytes=path.read_bytes(),
        source_locator=str(path),
    )

    with pytest.raises(TypeError):
        WallFinishFaceBindingProducer.from_source_visibility_producer(
            source,
            page_ids=("1",),
            both_faces=True,
        )


def test_producer_rejects_mismatched_exact_wall_role_lineage(
    tmp_path: Path,
    monkeypatch,
) -> None:
    path = tmp_path / "direct-finish-wall-role-lineage-mismatch.pdf"
    _write_direct_finish_plan(path)

    class _WrongWallRoleProducer:
        def publish(self, selector):
            return SimpleNamespace(
                status=EvidenceResolutionStatus.CORROBORATED,
                record=SimpleNamespace(
                    document_id=selector.document_id,
                    revision_id=selector.revision_id,
                    source_sha256=selector.source_sha256,
                    snapshot_id=selector.snapshot_id,
                    page_id=selector.page_id,
                    decision_scope_id=selector.decision_scope_id,
                    physical_wall_id="different-physical-wall",
                    role=WallRoleClassification.EXTERNAL,
                    record_id="wrong-wall-role-record",
                ),
            )

    monkeypatch.setattr(
        finish_binding_module.WallRoleProducer,
        "from_source_topology",
        lambda **kwargs: _WrongWallRoleProducer(),
    )

    producer = _run_direct_finish_plan(path, monkeypatch)

    assert not [
        record
        for result in producer.published_results()
        for record in result.bindings
    ]


def test_direct_leader_and_filled_terminator_connectivity_positive() -> None:
    annotation = (20.0, 8.0, 30.0, 12.0)
    lines = (
        _line("lead-a", "raw-a", 30.0, 10.0, 15.0, 10.0),
        _line("lead-b", "raw-b", 15.0, 10.0, 7.0, 10.0),
    )
    paths = _leader_paths(annotation, lines, (_term(5.0, 10.0),), 0.01)
    assert paths
    assert paths[0][0] == ("lead-a", "lead-b")


def test_two_possible_physical_walls_abstain_as_ambiguous_ownership() -> None:
    lines = (
        _line("w1", "raw-w1", 4.0, 0.0, 4.0, 20.0),
        _line("w2", "raw-w2", 6.0, 0.0, 6.0, 20.0),
    )
    rec1 = SimpleNamespace(
        wall_candidate_id="wall-1",
        physical_identity=SimpleNamespace(source_primitive_ids=("raw-w1",)),
    )
    rec2 = SimpleNamespace(
        wall_candidate_id="wall-2",
        physical_identity=SimpleNamespace(source_primitive_ids=("raw-w2",)),
    )
    scope = SimpleNamespace(records=(rec1, rec2), equivalence=SimpleNamespace(equivalence_groups=()))
    target, raw_hits, status = _target_from_terminator(_term(5.0, 10.0), lines, scope, 0.01)
    assert target is None
    assert raw_hits == ("raw-w1", "raw-w2")
    assert status is EvidenceResolutionStatus.ABSTAINED


def test_proven_same_wall_faces_collapse_to_one_terminator_owner() -> None:
    lines = (
        _line("w1", "raw-w1", 4.0, 0.0, 4.0, 20.0),
        _line("w2", "raw-w2", 6.0, 0.0, 6.0, 20.0),
    )
    rec1 = SimpleNamespace(
        wall_candidate_id="wall-1",
        physical_identity=SimpleNamespace(source_primitive_ids=("raw-w1",)),
    )
    rec2 = SimpleNamespace(
        wall_candidate_id="wall-2",
        physical_identity=SimpleNamespace(source_primitive_ids=("raw-w2",)),
    )
    scope = SimpleNamespace(
        records=(rec1, rec2),
        equivalence=SimpleNamespace(
            equivalence_groups=(("wall-1", "wall-2"),)
        ),
    )

    target, source_segments, status = _target_from_terminator(
        _term(5.0, 10.0),
        lines,
        scope,
    )

    assert target is rec1
    assert status is EvidenceResolutionStatus.CORROBORATED
    assert source_segments == ("raw-w1", "raw-w2")


def test_positive_target_provenance_excludes_non_wall_terminator_hits() -> None:
    lines = (
        _line("leader", "raw-leader", 3.0, 10.0, 5.0, 10.0),
        _line("wall", "raw-wall", 5.0, 0.0, 5.0, 20.0),
    )
    record = SimpleNamespace(
        wall_candidate_id="wall-1",
        physical_identity=SimpleNamespace(source_primitive_ids=("raw-wall",)),
    )
    scope = SimpleNamespace(
        records=(record,),
        equivalence=SimpleNamespace(equivalence_groups=()),
    )

    target, source_face_segments, status = _target_from_terminator(
        _term(5.0, 10.0),
        lines,
        scope,
    )

    assert target is record
    assert status is EvidenceResolutionStatus.CORROBORATED
    assert source_face_segments == ("raw-wall",)


def test_no_terminator_abstains_from_connectivity() -> None:
    annotation = (20.0, 8.0, 30.0, 12.0)
    lines = (_line("lead", "raw", 30.0, 10.0, 5.0, 10.0),)
    assert _leader_paths(annotation, lines, (), 0.01) == ()


def test_page_wide_keyword_does_not_create_finish_semantics() -> None:
    assert _finish_semantics("PLASTER AND PAINT") == ()
    assert _finish_semantics("KEY TO FINISH EXTERNALLY") == ()


def test_leader_endpoint_binary32_roundoff_from_text_bbox_still_binds() -> None:
    annotation = (680.0, 8.0, 700.0, 12.0)
    # Real PDF text/vector APIs can surface the same source coordinate a few
    # binary32 roundoff units apart. This 0.00025pt gap is within that bound at
    # page coordinate ~700 and must not sever an otherwise exact leader chain.
    lines = (_line("roundoff", "raw", 700.00025, 10.0, 5.0, 10.0),)
    assert _leader_paths(annotation, lines, (_term(5.0, 10.0),), 0.01)


def test_leader_endpoint_merely_near_text_does_not_bind() -> None:
    annotation = (20.0, 8.0, 30.0, 12.0)
    # The 0.005pt gap is smaller than the legacy epsilon but is still a gap.
    lines = (_line("nearby", "raw", 30.005, 10.0, 5.0, 10.0),)
    assert _leader_paths(annotation, lines, (_term(5.0, 10.0),), 0.01) == ()


def test_terminator_merely_near_wall_does_not_bind() -> None:
    wall = _line("wall", "raw-wall", 5.405, 0.0, 5.405, 20.0)
    record = SimpleNamespace(
        wall_candidate_id="wall-1",
        physical_identity=SimpleNamespace(source_primitive_ids=("raw-wall",)),
    )
    scope = SimpleNamespace(records=(record,), equivalence=SimpleNamespace(equivalence_groups=()))
    # Terminator bbox ends at x=5.4, leaving a real 0.005pt gap. The supplied
    # epsilon must not expand the terminator into the wall.
    target, raw_hits, status = _target_from_terminator(
        _term(5.0, 10.0, size=0.4),
        (wall,),
        scope,
        0.01,
    )
    assert target is None
    assert raw_hits == ()
    assert status is EvidenceResolutionStatus.ABSTAINED


def test_external_wording_on_external_wall_resolves_exterior_face() -> None:
    assert _semantic_face(WallRoleClassification.EXTERNAL, "externally") is PhysicalFaceRole.EXTERIOR_FACE


def test_internal_wording_on_external_wall_resolves_room_face() -> None:
    assert _semantic_face(WallRoleClassification.EXTERNAL, "internally") is PhysicalFaceRole.ROOM_FACING_INTERIOR_FACE


def test_unresolved_wall_role_abstains() -> None:
    assert _semantic_face(WallRoleClassification.UNRESOLVED, "externally") is None


def test_internal_partition_two_sided_direction_is_ambiguous() -> None:
    assert _semantic_face(WallRoleClassification.INTERNAL, "internally") is None


def test_duplicate_binding_collapses_deterministically_by_id() -> None:
    first = _binding(binding_id="a")
    duplicate = _binding(binding_id="a")
    collapsed = {record.binding_id: record for record in (duplicate, first)}
    assert tuple(collapsed) == ("a",)
    assert collapsed["a"] == first


def test_conflicting_finishes_same_face_are_detectable() -> None:
    key = _binding(binding_id="a", finish_material="key_pointing")
    paint = _binding(binding_id="b", finish_material="paint")
    materials = {}
    for record in (key, paint):
        materials.setdefault((record.physical_face_id, record.trade_scope_id), set()).add(record.finish_material)
    assert any(len(values) > 1 for values in materials.values())


@pytest.mark.parametrize(
    "field,value",
    [
        ("source_sha256", "b" * 64),
        ("revision_id", "r2"),
        ("snapshot_id", "stale"),
        ("viewport_id", "other-vp"),
    ],
)
def test_stale_lineage_or_changed_viewport_rejected(field: str, value: str) -> None:
    selector = WallFinishFaceBindingScopeSelector(
        document_id="doc", revision_id="r1", source_sha256="a" * 64,
        snapshot_id="snap", page_id="54", viewport_id="vp",
        decision_scope_id="finish-callout:vp",
    )
    result = WallFinishFaceBindingScopeResult(
        status=EvidenceResolutionStatus.CORROBORATED,
        reason_codes=("ok",),
        bindings=(_binding(),),
    )
    authority = WallFinishFaceBindingAuthority({selector.key: result}, _seal=_AUTHORITY_SEAL)
    kwargs = dict(selector.__dict__)
    kwargs[field] = value
    stale = WallFinishFaceBindingScopeSelector(**kwargs)
    rejected = authority.resolve_scope(stale)
    assert rejected.status is EvidenceResolutionStatus.ABSTAINED
    assert rejected.reason_codes == (FINISH_BINDING_UNAVAILABLE,)


def test_segment_splitting_preserves_connectivity() -> None:
    annotation = (20.0, 8.0, 30.0, 12.0)
    whole = (_line("whole", "raw-whole", 30.0, 10.0, 7.0, 10.0),)
    split = (
        _line("a", "raw-a", 30.0, 10.0, 15.0, 10.0),
        _line("b", "raw-b", 15.0, 10.0, 7.0, 10.0),
    )
    term = (_term(5.0, 10.0),)
    assert _leader_paths(annotation, whole, term, 0.01)
    assert _leader_paths(annotation, split, term, 0.01)


@pytest.mark.parametrize(
    "tx,ty,scale,turns",
    [(100.0, -50.0, 1.0, 0), (0.0, 0.0, 1.0, 1), (0.0, 0.0, 3.5, 0)],
)
def test_translation_rotation_uniform_scale_metamorphic(tx, ty, scale, turns) -> None:
    annotation = (20.0, 8.0, 30.0, 12.0)
    lines = (
        _line("a", "raw-a", 30.0, 10.0, 15.0, 10.0),
        _line("b", "raw-b", 15.0, 10.0, 7.0, 10.0),
    )
    term = _term(5.0, 10.0)
    a2 = _transform_box(annotation, tx=tx, ty=ty, scale=scale, quarter_turns=turns)
    l2 = tuple(_transform_line(line, tx=tx, ty=ty, scale=scale, quarter_turns=turns) for line in lines)
    tbox = _transform_box(term.bbox, tx=tx, ty=ty, scale=scale, quarter_turns=turns)
    center = ((tbox[0] + tbox[2]) / 2, (tbox[1] + tbox[3]) / 2)
    t2 = _Terminator(term.primitive_id, tbox, center)
    assert _leader_paths(a2, l2, (t2,), max(0.01, 0.01 * scale))


def test_input_order_and_unrelated_content_do_not_change_positive_path() -> None:
    annotation = (20.0, 8.0, 30.0, 12.0)
    base = (
        _line("a", "raw-a", 30.0, 10.0, 15.0, 10.0),
        _line("b", "raw-b", 15.0, 10.0, 7.0, 10.0),
    )
    unrelated = _line("noise", "raw-noise", 100.0, 100.0, 120.0, 100.0)
    p1 = _leader_paths(annotation, base, (_term(5.0, 10.0),), 0.01)
    p2 = _leader_paths(annotation, (unrelated, *reversed(base)), (_term(5.0, 10.0),), 0.01)

    def signatures(paths):
        return {
            (frozenset(leader_ids), terminator.primitive_id)
            for leader_ids, terminator in paths
        }

    assert signatures(p1)
    assert signatures(p1) == signatures(p2)


def test_scope_is_partial_without_independent_target_face_universe() -> None:
    scope = _partial_scope((_binding(),))
    assert scope.scope_status is FinishScopeStatus.PARTIAL
    assert scope.decision_scope_complete is False
    assert scope.target_face_ids == ()
    assert scope.covered_face_ids == ("face-1",)
    assert FINISH_SCOPE_PARTIAL in scope.reason_codes
    assert FINISH_SCOPE_UNIVERSE_UNAVAILABLE in scope.reason_codes


def test_complete_scope_record_requires_exact_universe_coverage() -> None:
    with pytest.raises(ValueError, match="enumerated fully-covered"):
        WallFinishCompleteScopeRecord(
            scope_id="s", document_id="d", revision_id="r", source_sha256="a" * 64,
            snapshot_id="snap", page_id="1", viewport_id="vp", decision_scope_id="scope",
            trade_scope_id="trade", finish_material="paint",
            target_face_ids=("f1", "f2"), covered_face_ids=("f1",), binding_ids=("b1",),
            decision_scope_complete=True, scope_status=FinishScopeStatus.COMPLETE,
            status=EvidenceResolutionStatus.CORROBORATED, reason_codes=(),
            _seal=_RECORD_SEAL,
        )


def test_public_record_and_authority_construction_is_sealed() -> None:
    with pytest.raises(TypeError, match="producer-owned"):
        replace(_binding(), _seal=None)
    with pytest.raises(TypeError, match="producer-owned"):
        WallFinishFaceBindingAuthority({})


def test_stable_id_and_no_input_mutation() -> None:
    payload = {
        "wall": "wall-1", "face": "exterior_face",
        "trade": "external_key_pointing", "material": "key_pointing",
    }
    before = dict(payload)
    first = stable_contract_id("wall_finish_face_binding", payload, digest_chars=32)
    second = stable_contract_id("wall_finish_face_binding", payload, digest_chars=32)
    assert first == second
    assert payload == before


@pytest.mark.parametrize("note,trade,material,face", [
    ("internal wall finish: tiles", "internal_tile", "tile", PhysicalFaceRole.ROOM_FACING_INTERIOR_FACE),
    ("external wall finish: cladding", "external_cladding", "cladding", PhysicalFaceRole.EXTERIOR_FACE),
    ("internal wall lining: plasterboard", "internal_plaster", "plasterboard", PhysicalFaceRole.ROOM_FACING_INTERIOR_FACE),
])
def test_explicit_finish_material_native_callout_retains_face_ownership(tmp_path, monkeypatch, note, trade, material, face):
    path = tmp_path / "material-note.pdf"
    _write_direct_finish_plan(path, note=note)
    records = [r for result in _run_direct_finish_plan(path, monkeypatch).published_results() for r in result.bindings]
    assert any(r.trade_scope_id == trade and r.finish_material == material
               and r.physical_face_role is face and not r.decision_scope_complete for r in records)


@pytest.mark.parametrize("note", ["tiled wall to ceiling", "wall cladding", "internal wall finish: refer schedule",
                                  "internal wall finish: tile or paint", "internal wall finish: no tiles"])
def test_new_finish_vocabulary_does_not_infer_missing_side_or_material(note):
    assert _finish_semantics(note) == ()
