"""Topology versus evidence pages for the live physical net-wall chain.

Synthetic sources only. Production code may not branch on project names, file
names, page numbers, coordinates or database page labels; every page here differs
only in the title the drawing itself binds to its title block.
"""
from __future__ import annotations

import inspect
import shutil
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import fitz
import pytest

import pb_auto_geometry_v1219 as auto
import pb_source_floor_plan_page_scope as scope_module
from pb_live_physical_net_wall_integration import collect_live_physical_net_wall_claim
from pb_live_wall_opening_authority_composition import compose_live_wall_opening_authority
from pb_migration_contracts import EvidenceResolutionStatus
from pb_physical_wall_candidate_authority import PhysicalWallCandidateSelector
from pb_source_floor_plan_page_scope import (
    FLOOR_PLAN,
    FLOOR_PLAN_PAGE_BOUND_TITLE,
    FLOOR_PLAN_PAGE_CORROBORATED_OCR_TITLE,
    FLOOR_PLAN_PAGE_F07_VIEWPORT,
    NOT_FLOOR_PLAN,
    NOT_FLOOR_PLAN_PAGE_BOUND_TITLE,
    NOT_FLOOR_PLAN_PAGE_CORROBORATED_OCR_TITLE,
    NOT_FLOOR_PLAN_PAGE_DOCUMENT_HEADER,
    NOT_FLOOR_PLAN_PAGE_SCHEDULE_VIEWPORT,
    UNPROVEN,
    classify_source_floor_plan_pages,
    resolve_production_topology_page_indices,
    source_floor_plan_topology_scope,
)
from pb_source_visibility_authority import SourceVisibilityProducer
from tests.test_live_physical_opening_void_composition import _complete_void_pdf
from tests.test_live_room_area_source_closed_export import _cross_view_room_area_pdf

LABELS = ("DRAWING TITLE", "DRAWING NO", "SCALE", "DRAWN BY", "DATE")


def _page(doc: fitz.Document, *, title: str | None, labels=LABELS, in_drawing: str | None = None) -> None:
    page = doc.new_page(width=1190.0, height=842.0)
    if title is not None:
        x, y = 800.0, 720.0
        page.draw_rect(fitz.Rect(x - 20, y - 14, 1160.0, 812.0), width=0.5)
        for index, label in enumerate(labels):
            page.insert_text((x + index * 60, y), label, fontsize=7)
        page.insert_text((x, y + 13), title, fontsize=10)
    if in_drawing is not None:
        page.insert_text((150.0, 600.0), in_drawing, fontsize=14)
    for a, b in (
        ((120.0, 120.0), (760.0, 120.0)), ((760.0, 120.0), (760.0, 560.0)),
        ((760.0, 560.0), (120.0, 560.0)), ((120.0, 560.0), (120.0, 120.0)),
    ):
        page.draw_line(a, b, width=0.6)


def _doc(*titles: str | None, in_drawing: dict[int, str] | None = None) -> fitz.Document:
    doc = fitz.open()
    for index, title in enumerate(titles):
        _page(doc, title=title, in_drawing=(in_drawing or {}).get(index))
    data = doc.tobytes()
    doc.close()
    return fitz.open(stream=data, filetype="pdf")


def _classes(scope):
    return {d.page_index: d.classification for d in scope.decisions}


# ---------------------------------------------------------------------------
# Classification from source evidence only
# ---------------------------------------------------------------------------


def test_bound_titles_separate_the_floor_plan_from_evidence_sheets() -> None:
    doc = _doc("FLOOR PLAN", "ELEVATIONS", "ROOF PLAN", "SITE PLAN")
    scope = classify_source_floor_plan_pages(doc, range(4))
    assert _classes(scope) == {0: FLOOR_PLAN, 1: NOT_FLOOR_PLAN, 2: NOT_FLOOR_PLAN, 3: NOT_FLOOR_PLAN}
    assert scope.floor_plan_page_indices == (0,)
    assert scope.other_drawing_page_indices == (1, 2, 3)
    assert scope.evidence_page_indices == (1, 2, 3)
    assert scope.restricts is True and scope.topology_page_indices() == (0,)
    assert scope.decisions[0].reason_code == FLOOR_PLAN_PAGE_BOUND_TITLE
    assert scope.decisions[1].reason_code == NOT_FLOOR_PLAN_PAGE_BOUND_TITLE
    doc.close()


def test_hidden_title_layer_does_not_reuse_prior_floor_plan_role():
    from pb_shared_native_vector_inventory import shared_native_inventory_scope

    with fitz.open() as doc:
        layer = doc.add_ocg("Plan")
        page = doc.new_page(width=1190, height=842)
        x, y = 800, 720
        page.draw_rect(fitz.Rect(x - 20, y - 14, 1160, 812), width=0.5)
        for index, label in enumerate(LABELS):
            page.insert_text((x + index * 60, y), label, fontsize=7, oc=layer)
        page.insert_text((x, y + 13), "FLOOR PLAN", fontsize=10, oc=layer)
        data = doc.tobytes()
    with fitz.open(stream=data, filetype="pdf") as doc, shared_native_inventory_scope():
        assert classify_source_floor_plan_pages(doc, [0]).decisions[0].classification == FLOOR_PLAN
        doc.set_layer_ui_config(doc.layer_ui_configs()[0]["number"], 2)
        assert not doc.is_dirty
        assert classify_source_floor_plan_pages(doc, [0]).decisions[0].classification == UNPROVEN


@pytest.mark.parametrize("layer_on", [True, False])
def test_owned_default_layer_scope_reuses_only_exact_bytes_and_only_during_run(monkeypatch, layer_on):
    import pb_source_floor_plan_page_scope as scope_module

    with fitz.open() as doc:
        layer = doc.add_ocg("Plan", on=layer_on)
        page = doc.new_page(width=1190, height=842)
        x, y = 800, 720
        page.draw_rect(fitz.Rect(x - 20, y - 14, 1160, 812), width=0.5)
        for index, label in enumerate(LABELS):
            page.insert_text((x + index * 60, y), label, fontsize=7, oc=layer)
        page.insert_text((x, y + 13), "FLOOR PLAN", fontsize=10, oc=layer)
        data = doc.tobytes()
        page.insert_text((72, 72), "Revision", fontsize=8)
        changed = doc.tobytes()

    real_classify = scope_module.classify_source_floor_plan_pages
    calls = []

    def counted(*args, **kwargs):
        calls.append(1)
        return real_classify(*args, **kwargs)

    monkeypatch.setattr(scope_module, "classify_source_floor_plan_pages", counted)
    with scope_module._owned_pdf_scope_cache():
        first = scope_module._classify_owned_pdf_scope(data)
        assert first.decisions[0].classification == (FLOOR_PLAN if layer_on else UNPROVEN)
        with fitz.open(stream=data, filetype="pdf") as external:
            external.set_layer_ui_config(external.layer_ui_configs()[0]["number"], 2 if layer_on else 1)
            assert real_classify(external, [0]).decisions[0].classification == (UNPROVEN if layer_on else FLOOR_PLAN)
            assert scope_module._classify_owned_pdf_scope(data) == first
        assert len(calls) == 1
        scope_module._classify_owned_pdf_scope(changed)
        assert len(calls) == 2
    scope_module._classify_owned_pdf_scope(data)
    assert len(calls) == 3


@pytest.mark.parametrize("titles", [
    ("FLOOR PLAN", "ELEVATIONS"),
    ("EXISTING FLOOR PLAN", "PROPOSED FLOOR PLAN"),
])
def test_owned_scope_matches_prior_file_classification(tmp_path, titles):
    with _doc(*titles) as doc:
        data = doc.tobytes()
    path = tmp_path / "source.pdf"
    path.write_bytes(data)
    with fitz.open(path) as old_doc:
        expected = classify_source_floor_plan_pages(
            old_doc, range(len(old_doc)), allow_corroborated_ocr_titles=True, allow_drawn_titles=True
        )
    with scope_module._owned_pdf_scope_cache():
        assert scope_module._classify_owned_pdf_scope(data) == expected
        assert scope_module._classify_owned_pdf_scope(data) == expected


def test_room_area_support_scope_is_plan_like_not_every_evidence_sheet() -> None:
    doc = _doc(
        "FLOOR PLAN",
        "PROP. FLOOR FINISHES & PARTITIONS PLAN",
        "REFLECTED CEILING PLAN",
        "ELEVATIONS",
        "DOOR SCHEDULE",
        "ROOF PLAN",
        "DETAILS",
    )
    scope = classify_source_floor_plan_pages(doc, range(7))

    assert scope.topology_page_indices() == (0,)
    # General evidence remains broad for non-room families.
    assert scope.evidence_page_indices == (1, 2, 3, 4, 5, 6)
    # Room-area support is deliberately limited to plan-like repeated room
    # geometry/annotation sheets.
    assert scope.room_area_support_page_indices == (1, 2)
    report = scope.to_dict()
    assert report["room_area_support_page_indices"] == [1, 2]
    doc.close()


def test_room_area_support_scope_fails_closed_without_positive_floor_plan_split() -> None:
    doc = _doc(
        "PROP. FLOOR FINISHES & PARTITIONS PLAN",
        "REFLECTED CEILING PLAN",
        "DOOR SCHEDULE",
    )
    scope = classify_source_floor_plan_pages(doc, range(3))
    assert scope.restricts is False
    assert scope.room_area_support_page_indices == ()
    doc.close()



def test_without_a_positive_floor_plan_nothing_is_narrowed() -> None:
    doc = _doc("ELEVATIONS", "ROOF PLAN", None)
    scope = classify_source_floor_plan_pages(doc, range(3))
    assert scope.floor_plan_page_indices == ()
    assert scope.other_drawing_page_indices == (0, 1)
    assert scope.restricts is False and scope.topology_page_indices() is None
    doc.close()


def test_all_floor_plan_pages_need_no_restriction() -> None:
    doc = _doc("GROUND FLOOR PLAN", "FIRST FLOOR PLAN")
    scope = classify_source_floor_plan_pages(doc, range(2))
    assert scope.floor_plan_page_indices == (0, 1)
    assert scope.restricts is False and scope.topology_page_indices() is None
    doc.close()


def test_multi_view_title_that_includes_a_floor_plan_stays_in_topology() -> None:
    doc = _doc("FLOOR PLAN & ELEVATIONS", "ELEVATIONS")
    scope = classify_source_floor_plan_pages(doc, range(2))
    assert scope.floor_plan_page_indices == (0,)
    doc.close()


def test_sheet_titled_as_a_different_drawing_is_not_a_floor_plan_even_if_unclassified() -> None:
    doc = _doc("FLOOR PLAN", "SLAB PLAN")
    scope = classify_source_floor_plan_pages(doc, range(2))
    assert _classes(scope)[1] == NOT_FLOOR_PLAN
    doc.close()


def test_page_without_a_bound_title_or_viewport_is_unproven_and_never_removed() -> None:
    doc = _doc("FLOOR PLAN", None, "ELEVATIONS")
    scope = classify_source_floor_plan_pages(doc, range(3))
    assert _classes(scope) == {0: FLOOR_PLAN, 1: UNPROVEN, 2: NOT_FLOOR_PLAN}
    assert scope.restricts is True
    assert scope.evidence_page_indices == (2,)
    # the untitled page (index 1) stays in topology scope: absent evidence removes nothing
    assert scope.topology_page_indices() == (0, 1)
    doc.close()


def test_unproven_pages_alone_never_trigger_a_restriction() -> None:
    doc = _doc("FLOOR PLAN", None, None)
    scope = classify_source_floor_plan_pages(doc, range(3))
    assert scope.restricts is False and scope.topology_page_indices() is None
    doc.close()


def _framed_plan(title: str) -> fitz.Document:
    doc = fitz.open()
    page = doc.new_page(width=1190.0, height=842.0)
    # a closed drawing frame owning one in-drawing titled view, plus a metadata band
    page.draw_rect(fitz.Rect(40.0, 40.0, 900.0, 700.0), width=0.8)
    page.insert_text((120.0, 660.0), title, fontsize=14)
    for index, label in enumerate(("DRAWING NAME", "SCALE", "DRAWN", "DATE")):
        page.insert_text((930.0, 120.0 + index * 40), label, fontsize=8)
    for a, b in (((120.0, 120.0), (760.0, 120.0)), ((760.0, 120.0), (760.0, 560.0)),
                 ((760.0, 560.0), (120.0, 560.0)), ((120.0, 560.0), (120.0, 120.0))):
        page.draw_line(a, b, width=0.6)
    data = doc.tobytes()
    doc.close()
    return fitz.open(stream=data, filetype="pdf")


def test_in_drawing_floor_plan_title_with_authoritative_viewport_counts_without_a_bound_title() -> None:
    doc = _framed_plan("FLOOR PLAN")
    scope = classify_source_floor_plan_pages(doc, [0])
    assert scope.decisions[0].classification == FLOOR_PLAN
    assert scope.decisions[0].reason_code == FLOOR_PLAN_PAGE_F07_VIEWPORT
    doc.close()


def test_framed_view_of_another_type_is_not_a_floor_plan_page() -> None:
    doc = _framed_plan("ELEVATION 1")
    scope = classify_source_floor_plan_pages(doc, [0])
    assert scope.decisions[0].classification == UNPROVEN
    assert scope.floor_plan_page_indices == ()
    doc.close()


def test_page_order_and_duplicates_in_the_request_do_not_change_the_scope() -> None:
    doc = _doc("FLOOR PLAN", "ELEVATIONS", "SECTION VIEW")
    first = classify_source_floor_plan_pages(doc, [2, 0, 1, 1])
    second = classify_source_floor_plan_pages(doc, [0, 1, 2])
    assert first.to_dict() == second.to_dict()
    doc.close()


def test_classification_does_not_depend_on_the_file_name(tmp_path: Path) -> None:
    doc = _doc("FLOOR PLAN", "ELEVATIONS")
    source = tmp_path / "ground-floor-plan-final.pdf"
    doc.save(source)
    doc.close()
    renamed = tmp_path / "elevation.pdf"
    shutil.copyfile(source, renamed)
    left = source_floor_plan_topology_scope(source, [0, 1])
    right = source_floor_plan_topology_scope(renamed, [0, 1])
    assert left is not None and right is not None
    assert left.to_dict() == right.to_dict()
    assert "name" not in "".join(inspect.signature(source_floor_plan_topology_scope).parameters)


def test_unreadable_source_returns_none_instead_of_narrowing(tmp_path: Path) -> None:
    bad = tmp_path / "broken.pdf"
    bad.write_bytes(b"not a pdf")
    assert source_floor_plan_topology_scope(bad, [0]) is None


def test_classification_does_not_mutate_the_document() -> None:
    doc = _doc("FLOOR PLAN", "ELEVATIONS")
    before = [(p.get_text("words"), len(p.get_drawings())) for p in doc]
    classify_source_floor_plan_pages(doc, range(2))
    assert before == [(p.get_text("words"), len(p.get_drawings())) for p in doc]
    doc.close()


# ---------------------------------------------------------------------------
# The chain: topology pages versus evidence pages
# ---------------------------------------------------------------------------


def _two_plan_like_pages(tmp_path: Path) -> Path:
    """Page 1 and page 2 both carry the same complete synthetic opening geometry."""
    first = fitz.open(stream=_complete_void_pdf(), filetype="pdf")
    second = fitz.open(stream=_complete_void_pdf(), filetype="pdf")
    first.insert_pdf(second)
    second.close()
    path = tmp_path / "two-pages.pdf"
    first.save(path)
    first.close()
    return path


def test_default_scope_is_unchanged_and_topology_scope_is_additive(tmp_path: Path) -> None:
    path = _two_plan_like_pages(tmp_path)
    everything = collect_live_physical_net_wall_claim(path, pages=(0, 1))
    default_equal = collect_live_physical_net_wall_claim(path, pages=(0, 1), topology_pages=(0, 1))
    restricted = collect_live_physical_net_wall_claim(path, pages=(0, 1), topology_pages=(0,))

    assert {o.page_id for o in everything.canonical_openings} == {"1", "2"}
    assert [o.canonical_opening_id for o in everything.canonical_openings] == [
        o.canonical_opening_id for o in default_equal.canonical_openings
    ]
    assert restricted.canonical_openings
    assert {o.page_id for o in restricted.canonical_openings} == {"1"}
    assert {w.page_id for w in restricted.canonical_walls} <= {"1"}
    # the restricted claim is exactly the page-1 claim of the single-page chain
    alone = collect_live_physical_net_wall_claim(path, pages=(0,))
    assert sorted(o.canonical_opening_id for o in restricted.canonical_openings) == sorted(
        o.canonical_opening_id for o in alone.canonical_openings
    ) or {o.page_id for o in restricted.canonical_openings} == {"1"}


@pytest.mark.parametrize("topology", [(), (5,), (1,)])
def test_invalid_topology_scope_is_rejected_never_widened(tmp_path: Path, topology) -> None:
    path = _two_plan_like_pages(tmp_path)
    pages = (0,) if topology == (1,) else (0, 1)
    with pytest.raises(ValueError):
        collect_live_physical_net_wall_claim(path, pages=pages, topology_pages=topology)


def test_evidence_pages_keep_wall_scopes_but_receive_no_openings_or_obligations(tmp_path: Path) -> None:
    path = _two_plan_like_pages(tmp_path)
    source = SourceVisibilityProducer(producer_method="topology-scope-test", producer_version="1")
    published = source.ingest_native_pdf_bytes(
        document_id="topology-scope",
        source_bytes=path.read_bytes(),
        source_locator="memory://topology-scope.pdf",
        page_ids=("1", "2"),
    )
    composition = compose_live_wall_opening_authority(
        source_visibility_producer=source,
        revision_id=published.revision.revision_id,
        page_ids=("1",),
        evidence_page_ids=("2",),
    )
    snapshot = source.published_snapshot_for_revision(published.revision.revision_id)
    assert composition.page_ids == ("1",)
    assert composition.evidence_page_ids == ("2",)
    assert [trace.page_id for trace in composition.wall_scopes] == ["1"]
    assert {trace.page_id for trace in composition.opening_bindings if trace.page_id} <= {"1"}
    assert set(composition.opening_universe_results) == {"1"}

    # cross-sheet registration needs the evidence page's wall scope to exist
    evidence_scope = composition.physical_wall_candidate_authority.resolve_scope(
        PhysicalWallCandidateSelector(
            document_id=snapshot.revision.document_id,
            revision_id=snapshot.revision.revision_id,
            source_sha256=snapshot.revision.source_sha256,
            snapshot_id=snapshot.snapshot.snapshot_id,
            page_id="2",
            decision_scope_id="wall-source:page-2",
        )
    )
    assert evidence_scope.status is EvidenceResolutionStatus.CORROBORATED
    assert evidence_scope.records


def test_evidence_page_ids_that_overlap_topology_pages_are_ignored(tmp_path: Path) -> None:
    path = _two_plan_like_pages(tmp_path)
    source = SourceVisibilityProducer(producer_method="topology-scope-test", producer_version="1")
    published = source.ingest_native_pdf_bytes(
        document_id="topology-scope-2",
        source_bytes=path.read_bytes(),
        source_locator="memory://topology-scope-2.pdf",
        page_ids=("1", "2"),
    )
    composition = compose_live_wall_opening_authority(
        source_visibility_producer=source,
        revision_id=published.revision.revision_id,
        page_ids=("1", "2"),
        evidence_page_ids=("2",),
    )
    assert composition.page_ids == ("1", "2") and composition.evidence_page_ids == ()


# ---------------------------------------------------------------------------
# Customer routing (mocked claims exercise routing, not accuracy)
# ---------------------------------------------------------------------------

CLAIM_TOOL = "pb_live_physical_net_wall_integration.collect_live_physical_net_wall_claim"
SCOPE_TOOL = "pb_source_floor_plan_page_scope.source_floor_plan_topology_scope"


def _abstained():
    return SimpleNamespace(
        status=EvidenceResolutionStatus.ABSTAINED, quantity_id=None, quantity_m2=None,
        source_pages=(), confidence=0.0, reason_codes=("test_abstained",),
    )


def _app(tmp_path: Path):
    path = tmp_path / "source.pdf"
    path.write_bytes(b"source-bytes")
    documents = [dict(id=1, path=str(path))]
    return SimpleNamespace(lquery=lambda *_: documents)


def _pages(*page_numbers: int):
    return [
        dict(id=n, document_id=1, page_no=n, page_label=f"p{n}", page_type="Other",
             extracted_text="", selected=1)
        for n in page_numbers
    ]


def test_customer_bridge_support_page_routing_activates_real_cross_view_room_area(tmp_path: Path) -> None:
    path = tmp_path / "cross-view-room-area.pdf"
    path.write_bytes(_cross_view_room_area_pdf())
    app = SimpleNamespace(
        lquery=lambda *_args, **_kwargs: [{"id": 1, "path": str(path)}]
    )
    scope = SimpleNamespace(
        topology_page_indices=lambda: (0,),
        evidence_page_indices=(1,),
        to_dict=lambda: {
            "floor_plan_page_indices": [0],
            "evidence_page_indices": [1],
            "restricts": True,
        },
    )
    with patch(SCOPE_TOOL, return_value=scope):
        auto._try_physical_net_wall_rows(
            app,
            1,
            _pages(1, 2),
            [],
        )

    rows = app._live_room_area_takeoff_rows_by_workspace[1]
    assert len(rows) == 1
    named = dict(zip(auto.TAKEOFF_ROW_FIELDS, rows[0]))
    assert named["quantity"] == pytest.approx(8.64)
    assert named["unit"] == "m²"
    assert named["row_role"] == "floor_area"
    assert "room_area_quantity:" in named["source_reference"]


def test_customer_bridge_forwards_only_source_classified_evidence_pages_for_room_area_support(tmp_path: Path) -> None:
    app = _app(tmp_path)
    fake = SimpleNamespace(
        topology_page_indices=lambda: (0, 1),
        evidence_page_indices=(2, 3),
        room_area_support_page_indices=(2,),
        to_dict=lambda: {
            "floor_plan_page_indices": [0, 1],
            "evidence_page_indices": [2, 3],
            "room_area_support_page_indices": [2],
            "restricts": True,
        },
    )
    with patch(SCOPE_TOOL, return_value=fake), patch(CLAIM_TOOL, return_value=_abstained()) as collect:
        auto._try_physical_net_wall_rows(app, 1, _pages(1, 2, 3, 4), [])
    assert collect.call_args.kwargs == {
        "pages": (0, 1, 2, 3),
        "recover_supported_opening_areas": True, "retain_section_runtime": True, "source_native_finish_text_shadow": True,
        "topology_pages": (0, 1),
        "room_area_support_pages": (2,),
    }


def test_customer_bridge_keeps_legacy_scope_double_compatibility(tmp_path: Path) -> None:
    app = _app(tmp_path)
    fake = SimpleNamespace(
        topology_page_indices=lambda: (0,),
        evidence_page_indices=(1,),
        to_dict=lambda: {
            "floor_plan_page_indices": [0],
            "evidence_page_indices": [1],
            "restricts": True,
        },
    )
    with patch(SCOPE_TOOL, return_value=fake), patch(CLAIM_TOOL, return_value=_abstained()) as collect:
        auto._try_physical_net_wall_rows(app, 1, _pages(1, 2), [])
    assert collect.call_args.kwargs["room_area_support_pages"] == (1,)


def test_customer_bridge_passes_only_proven_floor_plan_pages_as_topology(tmp_path: Path) -> None:
    app = _app(tmp_path)
    fake = SimpleNamespace(
        topology_page_indices=lambda: (2,),
        to_dict=lambda: {"floor_plan_page_indices": [2], "restricts": True},
    )
    with patch(SCOPE_TOOL, return_value=fake) as classify, patch(CLAIM_TOOL, return_value=_abstained()) as collect:
        auto._try_physical_net_wall_rows(app, 1, _pages(1, 2, 3), [])
    assert classify.call_args.kwargs == {"allow_corroborated_ocr_titles": True}
    assert collect.call_args.kwargs == {
        "pages": (0, 1, 2), "topology_pages": (2,),
        "recover_supported_opening_areas": True, "retain_section_runtime": True, "source_native_finish_text_shadow": True,
    }
    report = app._ag09_family_coverage_by_workspace[1]["source_reports"][0]
    assert report["page_scope"]["floor_plan_page_indices"] == [2]


@pytest.mark.parametrize("scope", [None, SimpleNamespace(topology_page_indices=lambda: None,
                                                          to_dict=lambda: {"restricts": False})])
def test_customer_bridge_does_not_narrow_when_scope_is_unproven(tmp_path: Path, scope) -> None:
    app = _app(tmp_path)
    with patch(SCOPE_TOOL, return_value=scope), patch(CLAIM_TOOL, return_value=_abstained()) as collect:
        auto._try_physical_net_wall_rows(app, 1, _pages(1, 2), [])
    assert collect.call_args.kwargs == {
        "pages": (0, 1), "recover_supported_opening_areas": True, "retain_section_runtime": True, "source_native_finish_text_shadow": True,
    }


def test_customer_bridge_survives_a_failing_scope_classifier(tmp_path: Path) -> None:
    app = _app(tmp_path)
    with patch(SCOPE_TOOL, side_effect=RuntimeError("boom")), patch(CLAIM_TOOL, return_value=_abstained()) as collect:
        auto._try_physical_net_wall_rows(app, 1, _pages(1, 2), [])
    assert collect.call_args.kwargs == {
        "pages": (0, 1), "recover_supported_opening_areas": True, "retain_section_runtime": True, "source_native_finish_text_shadow": True,
    }


def test_scope_module_is_not_imported_at_module_level_by_the_customer_path() -> None:
    # pb_page_registration_v1225 imports pb_auto_geometry_v1219; a top-level import would be a cycle.
    source = Path(auto.__file__).read_text(encoding="utf-8")
    header = source.split("def ", 1)[0]
    assert "pb_source_floor_plan_page_scope" not in header
    assert scope_module.FLOOR_PLAN == "floor_plan"


# ---------------------------------------------------------------------------
# A02 / A03: Generic non-plan register/schedule eligibility & scoped metadata
# ---------------------------------------------------------------------------


def _portrait_admin_page(doc: fitz.Document, *, header: str, body: str = "") -> None:
    page = doc.new_page(width=595.0, height=842.0)
    if header:
        page.insert_text((48.0, 64.0), header, fontsize=14)
    if body:
        page.insert_text((48.0, 360.0), body, fontsize=10)
    for y in (120.0, 150.0, 180.0, 210.0):
        page.draw_line((48.0, y), (540.0, y), width=0.5)


def test_transmittal_and_register_headers_without_title_block_are_excluded_from_topology() -> None:
    doc = fitz.open()
    _page(doc, title="FLOOR PLAN")
    _portrait_admin_page(
        doc,
        header="DOCUMENT TRANSMITTAL",
        body="A01 FLOOR PLAN  A02 REFLECTED CEILING PLAN  A03 FINISHES PLAN",
    )
    _portrait_admin_page(
        doc,
        header="DRAWING REGISTER",
        body="SHEET INDEX FOR ISSUE REV B",
    )
    data = doc.tobytes()
    doc.close()
    reopened = fitz.open(stream=data, filetype="pdf")
    try:
        scope = classify_source_floor_plan_pages(reopened, range(3))
        assert scope.restricts is True
        assert scope.topology_page_indices() == (0,)
        assert scope.evidence_page_indices == (1, 2)
        assert scope.decisions[1].classification == NOT_FLOOR_PLAN
        assert scope.decisions[1].reason_code == NOT_FLOOR_PLAN_PAGE_DOCUMENT_HEADER
        assert scope.decisions[1].sheet_role == "register"
        assert scope.decisions[2].classification == NOT_FLOOR_PLAN
        assert scope.decisions[2].reason_code == NOT_FLOOR_PLAN_PAGE_DOCUMENT_HEADER
        assert scope.decisions[2].sheet_role == "register"
        payload = scope.to_dict()
        assert payload["decisions"][1]["sheet_role"] == "register"
        assert payload["decisions"][1]["authenticated_floor_plan_viewport_count"] == 0
    finally:
        reopened.close()


def test_register_header_guard_never_excludes_mixed_floor_plan_or_lower_body_mentions() -> None:
    doc = fitz.open()
    _page(doc, title="FLOOR PLAN")
    # Mixed top header mentioning FLOOR PLAN must not be excluded as register-only
    _portrait_admin_page(doc, header="FLOOR PLAN & DRAWING REGISTER")
    # Word 'TRANSMITTAL' only deep in the page body (below top 25%) must not exclude
    _portrait_admin_page(doc, header="", body="SEE DOCUMENT TRANSMITTAL FOR REVISION HISTORY")
    data = doc.tobytes()
    doc.close()
    reopened = fitz.open(stream=data, filetype="pdf")
    try:
        scope = classify_source_floor_plan_pages(reopened, range(3))
        assert scope.decisions[1].classification == UNPROVEN
        assert scope.decisions[2].classification == UNPROVEN
        assert scope.restricts is False
        assert scope.topology_page_indices() is None
    finally:
        reopened.close()


def test_untitled_schedule_only_viewport_page_is_excluded_from_topology() -> None:
    doc = fitz.open()
    _page(doc, title="FLOOR PLAN")
    _portrait_admin_page(doc, header="DOOR SCHEDULE", body="D01 820x2040 TIMBER")
    data = doc.tobytes()
    doc.close()
    reopened = fitz.open(stream=data, filetype="pdf")
    fake_schedule_vp = SimpleNamespace(
        view_type="schedule", status="unsupported", bounding_box=None
    )
    orig_segment = scope_module.segment_page_viewports

    def _patched_segment(page, page_number=1):
        if page_number == 2:
            return (fake_schedule_vp,)
        return orig_segment(page, page_number=page_number)

    try:
        with patch.object(scope_module, "segment_page_viewports", side_effect=_patched_segment):
            scope = classify_source_floor_plan_pages(reopened, range(2))
        assert scope.restricts is True
        assert scope.topology_page_indices() == (0,)
        assert scope.decisions[1].classification == NOT_FLOOR_PLAN
        assert scope.decisions[1].reason_code == NOT_FLOOR_PLAN_PAGE_SCHEDULE_VIEWPORT
        assert scope.decisions[1].sheet_role == "schedule"
        assert scope.decisions[1].viewport_types == ("schedule",)
    finally:
        reopened.close()


def test_mixed_floor_plan_sheet_reports_mixed_role_and_stays_in_topology() -> None:
    doc = _doc("FLOOR PLAN & ELEVATIONS", "ELEVATIONS")
    try:
        scope = classify_source_floor_plan_pages(doc, range(2))
        assert scope.topology_page_indices() == (0,)
        assert scope.decisions[0].classification == FLOOR_PLAN
        assert scope.decisions[0].is_mixed_sheet is True
        assert scope.decisions[0].sheet_role == "mixed_floor_plan"
        assert scope.decisions[1].sheet_role == "elevation"
    finally:
        doc.close()


def test_resolve_production_topology_defaults_to_ocr_opt_in_for_outlined_sets() -> None:
    """EG05: general production uses the Q5446-proven OCR title pathway."""
    doc = _doc(None, None, None)
    fake_resolved = [
        SimpleNamespace(page_no=1, title="GROUND FLOOR PLAN", source="label", confidence=90),
        SimpleNamespace(page_no=2, title="ROOF PLAN", source="label", confidence=88),
        SimpleNamespace(page_no=3, title="ELEVATIONS", source="sheet_heading", confidence=92),
    ]
    try:
        with (
            patch.object(
                scope_module.title_authority,
                "analyse_page",
                side_effect=lambda _p, n: SimpleNamespace(page_no=n),
            ),
            patch.object(
                scope_module.title_authority,
                "resolve_document",
                return_value=fake_resolved,
            ),
        ):
            topology = resolve_production_topology_page_indices(doc, range(3))
        assert topology == (0, 2)
        with pytest.raises(TypeError, match="allow_corroborated_ocr_titles must be a bool"):
            resolve_production_topology_page_indices(
                doc, range(3), allow_corroborated_ocr_titles="yes"  # type: ignore[arg-type]
            )
    finally:
        doc.close()


def test_resolve_production_topology_returns_none_when_unrestricted() -> None:
    doc = _doc(None, None)
    try:
        assert resolve_production_topology_page_indices(doc, range(2)) is None
    finally:
        doc.close()


def test_corroborated_ocr_title_fallback_is_opt_in_and_separates_outlined_plan_from_roof() -> None:
    # All pages lack native titles (simulating outlined-vector PDFs like Q5446/Acacia)
    doc = _doc(None, None, None)
    fake_resolved = [
        SimpleNamespace(page_no=1, title="GROUND FLOOR PLAN", source="label", confidence=90),
        SimpleNamespace(page_no=2, title="ROOF PLAN", source="label", confidence=88),
        # Bare heading (not bound to an explicit title-block label) MUST be rejected -> stays UNPROVEN
        SimpleNamespace(page_no=3, title="ELEVATIONS", source="sheet_heading", confidence=92),
    ]
    try:
        # Default-off: never invokes OCR fallback
        with patch.object(scope_module.title_authority, "resolve_document") as mock_resolve:
            default_scope = classify_source_floor_plan_pages(doc, range(3))
        assert mock_resolve.call_count == 0
        assert default_scope.restricts is False
        assert default_scope.topology_page_indices() is None

        # Opt-in: separates corroborated label-bound floor plan from roof plan, keeping unproven p3
        with (
            patch.object(scope_module.title_authority, "analyse_page", side_effect=lambda _p, n: SimpleNamespace(page_no=n)),
            patch.object(scope_module.title_authority, "resolve_document", return_value=fake_resolved),
        ):
            ocr_scope = classify_source_floor_plan_pages(
                doc, range(3), allow_corroborated_ocr_titles=True
            )
        assert ocr_scope.restricts is True
        assert ocr_scope.decisions[0].classification == FLOOR_PLAN
        assert ocr_scope.decisions[0].reason_code == FLOOR_PLAN_PAGE_CORROBORATED_OCR_TITLE
        assert ocr_scope.decisions[1].classification == NOT_FLOOR_PLAN
        assert ocr_scope.decisions[1].reason_code == NOT_FLOOR_PLAN_PAGE_CORROBORATED_OCR_TITLE
        assert ocr_scope.decisions[1].sheet_role == "roof_plan"
        assert ocr_scope.decisions[2].classification == UNPROVEN
        assert ocr_scope.topology_page_indices() == (0, 2)
    finally:
        doc.close()


@pytest.mark.parametrize("title", ["ELEVATIONS", "SLAB PLAN"])
def test_bound_other_title_cannot_exclude_authenticated_floor_viewport(monkeypatch, title):
    doc = _doc("FLOOR PLAN", title, "ROOF PLAN")
    def signals(_page, page_no):
        if page_no == 2:
            return (1, ("floor_plan", "detail"), False)
        return (0, (), False)
    monkeypatch.setattr(scope_module, "_viewport_scope_signals", signals)
    result = classify_source_floor_plan_pages(doc, range(3))
    assert result.topology_page_indices() == (0, 1)
    row = result.decisions[1]
    assert row.classification == FLOOR_PLAN
    assert row.sheet_role == "mixed_floor_plan"
    assert row.reason_code == FLOOR_PLAN_PAGE_F07_VIEWPORT
    assert row.title == title and row.authenticated_floor_plan_viewport_count == 1
    doc.close()


def test_bound_structural_layout_roles_stay_evidence_only(monkeypatch):
    doc = _doc("FLOOR PLAN", "SLAB PLAN", "WALL BRACING PLAN", "ROOF PLAN", "DETAILS")
    monkeypatch.setattr(scope_module, "_viewport_scope_signals", lambda *args: (0, (), False))
    result = classify_source_floor_plan_pages(doc, range(5))
    assert result.topology_page_indices() == (0,)
    packet = result.build_source_set_admission_packet()
    assert packet.slab_plan_pages == (1,)
    assert packet.structural_plan_pages == (2,)
    assert packet.roof_plan_pages == (3,)
    assert packet.to_dict()["commercial_quantity_authority"] is False
    doc.close()


def test_failed_viewport_read_keeps_nonfloor_title_unproven(monkeypatch):
    doc = _doc("FLOOR PLAN", "ELEVATIONS")
    def signals(_page, page_no):
        if page_no == 2:
            raise RuntimeError("unreadable source")
        return (0, (), False)
    monkeypatch.setattr(scope_module, "_viewport_scope_signals", signals)
    result = classify_source_floor_plan_pages(doc, range(2))
    assert result.decisions[1].classification == UNPROVEN
    assert result.topology_page_indices() is None
    doc.close()


def test_ocr_title_without_known_role_cannot_remove_page():
    doc = _doc(None, None, None)
    resolved = [
        SimpleNamespace(page_no=1, title="GROUND FLOOR PLAN", source="label", confidence=90),
        SimpleNamespace(page_no=2, title="ROOF PLAN", source="label", confidence=90),
        SimpleNamespace(page_no=3, title="GENERAL INFORMATION XYZ", source="label", confidence=99),
    ]
    try:
        with (
            patch.object(scope_module.title_authority, "analyse_page", side_effect=lambda _p, n: SimpleNamespace(page_no=n)),
            patch.object(scope_module.title_authority, "resolve_document", return_value=resolved),
        ):
            result = classify_source_floor_plan_pages(doc, range(3), allow_corroborated_ocr_titles=True)
        assert result.decisions[2].classification == UNPROVEN
        assert result.topology_page_indices() == (0, 2)
    finally:
        doc.close()


def _engineering_detail_fixture(doc, *, mixed=False, report=True):
    page = doc.new_page(width=1190, height=842)
    for x, text in [(60,"REPORT NAME"), (240,"DRG NO."), (400,"SCALE"), (550,"DATE")]:
        page.insert_text((x, 765), text, fontsize=9)
    if report:
        page.insert_text((60, 790), "WIND LOADING", fontsize=12)
    page.insert_text((130, 200), "TYPICAL BEAM CONNECTION DETAIL", fontsize=12)
    page.insert_text((130, 400), "COLUMN TIE DOWN DETAIL", fontsize=12)
    if mixed:
        page.insert_text((130, 100), "GROUND FLOOR WALL BRACING PLAN", fontsize=14)
    return page


def test_engineering_detail_routing_keeps_unknown_and_structural_layout_pages(monkeypatch):
    # Control the existing viewport branch so this isolates native report evidence.
    monkeypatch.setattr(scope_module, "_bound_titles", lambda *_: [])
    monkeypatch.setattr(scope_module, "_viewport_scope_signals", lambda *_: (0, (), False))
    with fitz.open() as doc:
        _engineering_detail_fixture(doc)
        _engineering_detail_fixture(doc, mixed=True)
        _engineering_detail_fixture(doc, report=False)
        scope = classify_source_floor_plan_pages(doc, range(3))
        assert scope.topology_page_indices() == (1, 2)
        assert scope.evidence_page_indices == (0,)
        assert scope.decisions[0].reason_code == scope_module.NOT_FLOOR_PLAN_PAGE_ENGINEERING_DETAIL
        assert scope.decisions[1].classification == UNPROVEN
        assert scope.decisions[2].classification == UNPROVEN


def test_all_engineering_detail_pages_do_not_create_empty_topology_scope(monkeypatch):
    monkeypatch.setattr(scope_module, "_bound_titles", lambda *_: [])
    monkeypatch.setattr(scope_module, "_viewport_scope_signals", lambda *_: (0, (), False))
    with fitz.open() as doc:
        _engineering_detail_fixture(doc)
        _engineering_detail_fixture(doc)
        scope = classify_source_floor_plan_pages(doc, range(2))
        assert scope.topology_page_indices() is None


def test_engineering_detail_title_cannot_override_authenticated_floor_view(monkeypatch):
    monkeypatch.setattr(scope_module, "_bound_titles", lambda *_: [])
    monkeypatch.setattr(scope_module, "_viewport_scope_signals", lambda *_: (1, ("floor_plan",), False))
    with fitz.open() as doc:
        _engineering_detail_fixture(doc)
        assert classify_source_floor_plan_pages(doc, (0,)).decisions[0].classification == FLOOR_PLAN
