"""Regression and metamorphic suite for TC04/H07 live floor & ceiling section pipeline."""
from __future__ import annotations

from dataclasses import replace
import hashlib
from pathlib import Path
from types import SimpleNamespace as NS

import fitz
import pytest

import pb_live_section_ceiling_connection as ceiling_conn
import pb_live_section_customer_output as customer_out
import pb_live_section_discovery as discovery
import pb_live_section_floor_connection as floor_conn
import pb_section_figured_metric_connection as figured_metric
import pb_section_source_authentication as auth
from pb_authenticated_section_metric import SectionMetric
from pb_geometry_takeoff_model import AuthorityStatus, MeasurementAuthorityType
from pb_migration_contracts import EvidenceResolutionStatus as Status
from pb_section_source_closed_export import seal_authenticated_section_finishes
from pb_source_closed_run_export import SourceClosedRunConflictError
from test_commercial_section_quantity import binding, parent, rect
from test_live_section_ceiling_connection import inputs as ceiling_inputs
from test_section_figured_metric_connection import inputs as floor_metric_inputs
from test_section_source_closed_export import seal, trace
from tools.audit_no_job_specific_shared_rules import audit_shared_source


def test_figured_floor_section_accepts_derived_metric_viewport_when_floor_viewport_none(monkeypatch):
    floor, room, q, record = floor_metric_inputs()
    floor.viewport_id = None
    floor.metric_viewport_id = "derived_full_page_vp"
    record.area_evidence.viewport_id = "derived_full_page_vp"
    monkeypatch.setattr(
        figured_metric,
        "get_authenticated_room_area_record",
        lambda snapshot, evidence: record if (snapshot, evidence) == ("snap", "e") else None,
    )
    assert figured_metric.resolve_figured_section_metric_receipt(
        floor=floor, room=room, quantity=q
    ) == "e"

    # Foreign/mismatched atom viewport still fails closed
    record.area_evidence.viewport_id = "other_vp"
    assert figured_metric.resolve_figured_section_metric_receipt(
        floor=floor, room=room, quantity=q
    ) is None

    # Blank or padded metric_viewport_id fails closed
    record.area_evidence.viewport_id = " derived_full_page_vp"
    floor.metric_viewport_id = " derived_full_page_vp"
    assert figured_metric.resolve_figured_section_metric_receipt(
        floor=floor, room=room, quantity=q
    ) is None

    # Non-None floor.viewport_id cannot be overridden by metric_viewport_id
    floor.viewport_id = "primary_vp"
    floor.metric_viewport_id = "derived_full_page_vp"
    record.area_evidence.viewport_id = "derived_full_page_vp"
    assert figured_metric.resolve_figured_section_metric_receipt(
        floor=floor, room=room, quantity=q
    ) is None


def test_ceiling_section_rejects_unproven_interior_holes(monkeypatch):
    c, r, q, record = ceiling_inputs()
    hole = ((2, 2), (4, 2), (4, 4), (2, 4))
    r.interior_hole_rings_pdf_pts = (hole,)
    monkeypatch.setattr(
        ceiling_conn,
        "get_authenticated_room_area_record",
        lambda snapshot, eid: record if (snapshot, eid) == ("s", "e") else None,
    )
    assert ceiling_conn.resolve_ceiling_metric_receipt(c, r, q) is None


def test_section_discovery_role_filter_excludes_cross_trade_marks(monkeypatch):
    import pb_cross_view_ceiling_finish_authority as ceiling_auth
    import pb_cross_view_floor_finish_authority as floor_auth

    ring = ((0, 0), (20, 0), (20, 20), (0, 20))
    source = NS(
        published_snapshot_for_revision=lambda rev: NS(
            snapshot=NS(snapshot_id="s"), revision=NS(document_id="doc",source_sha256="a"*64),
            coverage=NS(decoded_pages=("1",),failed_pages=())
        ) if rev == "r" else None
    )
    floor_mark = NS(
        document_id="doc", source_sha256="a" * 64, page_id="1", viewport_id="v",
        revision_id="r", snapshot_id="s", record_id="occ_floor", raw_text="FT1",
        code="FT1", definition_record_id="def_ft1", semantic_finish="tile",
        bbox_pdf_pts=(2, 2, 4, 4),
    )
    wall_mark = NS(
        document_id="doc", source_sha256="a" * 64, page_id="1", viewport_id="v",
        revision_id="r", snapshot_id="s", record_id="occ_wall", raw_text="WT1",
        code="WT1", definition_record_id="def_wt1", semantic_finish="wall_tile",
        bbox_pdf_pts=(6, 6, 8, 8),
    )
    ceil_mark = NS(
        document_id="doc", source_sha256="a" * 64, page_id="1", viewport_id="v",
        revision_id="r", snapshot_id="s", record_id="occ_ceil", raw_text="FPB",
        code="FPB", definition_record_id="def_fpb", semantic_finish="plasterboard",
        bbox_pdf_pts=(10, 10, 12, 12),
    )
    defs = {
        "FT1": NS(record_id="def_ft1", semantic_finish="tile", role="floor"),
        "WT1": NS(record_id="def_wt1", semantic_finish="wall_tile", role="wall"),
        "FPB": NS(record_id="def_fpb", semantic_finish="plasterboard", role="ceiling"),
    }

    class Producer:
        def __init__(self):
            self._source = source

        @classmethod
        def from_source_visibility_producer(cls, actual):
            assert actual is source
            return cls()

        def publish(self, rev):
            assert rev == "r"
            return NS(
                resolve_definition=lambda sel: NS(
                    status=Status.CORROBORATED, record=defs.get(sel.code)
                ),
                resolve_occurrences=lambda sel: NS(
                    records=(floor_mark, wall_mark, ceil_mark),
                    status=Status.CORROBORATED,scope_complete=True)
            )

    monkeypatch.setattr(discovery, "SourceMaterialSemanticProducer", Producer)
    monkeypatch.setattr(floor_auth, "_definition_is_floor_finish", lambda d: d.role == "floor")
    monkeypatch.setattr(ceiling_auth, "_definition_is_ceiling_finish", lambda d: d.role == "ceiling")

    floor_res = discovery.discover_native_section_ownership(
        source=source, revision_id="r", snapshot_id="s", page_id="1",
        viewport_id="v", physical_room_id="room", parent_ring=ring, family="floor",
    )
    assert [s["section_id"] for s in floor_res["sections"]] == ["occ_floor"]

    ceil_res = discovery.discover_native_section_ownership(
        source=source, revision_id="r", snapshot_id="s", page_id="1",
        viewport_id="v", physical_room_id="room", parent_ring=ring, family="ceiling",
    )
    assert [s["section_id"] for s in ceil_res["sections"]] == ["occ_ceil"]

    with pytest.raises(ValueError, match="unsupported section discovery family"):
        discovery.discover_native_section_ownership(
            source=source, revision_id="r", snapshot_id="s", page_id="1",
            viewport_id="v", physical_room_id="room", parent_ring=ring, family="wall",
        )


@pytest.mark.parametrize("role,family,parent_family", [
    ("floor", "floor_finish_area", "floor_area"),
    ("ceiling", "ceiling_lining", "ceiling_area"),
])
def test_combined_fs_path_and_repeated_identical_marks_recover_and_reject_negatives(
    monkeypatch, role, family, parent_family
):
    ring = rect(0, 0, 10, 10)
    owner = {"physical_room_id": "shared", "sections": ({"section_id": "room", "label_bounds_pdf_pts": (1, 1, 2, 2)},)}
    native = fitz.Rect(4, 0, 10, 10)
    combined_fs = dict(
        type="fs", stroke_opacity=1.0, fill_opacity=1.0,
        width=0.5, color=(0, 0, 0), fill=(0.4, 0.6, 0.8),
        items=[("re", native, 1)],
    )
    words = ((5, 3, 6, 4, "F1", 2, 0, 0), (7, 6, 8, 7, "F1", 3, 0, 0))
    mark_a = NS(code="F1", bbox_pdf_pts=words[0][:4], record_id="occ-a", definition_record_id="def-1", semantic_finish="tile")
    mark_b = NS(code="F1", bbox_pdf_pts=words[1][:4], record_id="occ-b", definition_record_id="def-1", semantic_finish="tile")

    # Style B: combined fill+stroke ("fs") with single mark
    single_words = (words[0],)
    r_single = auth._recover_closed_material_regions(
        [combined_fs], single_words, owner, ring, role=role, occurrences=(mark_a,)
    )
    assert len(r_single) == 1
    b = replace(
        binding(family=family),
        metric=SectionMetric(
            r_single[0].source_section_id,
            r_single[0].source_section_boundary_ids,
            r_single[0].source_pdf_ring,
        ),
    )
    rows, traces, sealed, remainder = seal(monkeypatch, (b,), p=parent(parent_family))
    assert len(rows) == 1 and rows[0].value == pytest.approx(12.0)
    assert remainder == pytest.approx(8.0) and sealed.quantities[0].lineage_ok

    # Repeated identical marks of same definition inside one finish polygon -> deterministic single section
    r_rep_ab = auth._recover_closed_material_regions(
        [combined_fs], single_words, owner, ring, role=role, occurrences=(mark_a, mark_b)
    )
    r_rep_ba = auth._recover_closed_material_regions(
        [combined_fs], single_words, owner, ring, role=role, occurrences=(mark_b, mark_a)
    )
    assert len(r_rep_ab) == 1
    assert r_rep_ab == r_rep_ba

    # Competing definition for same code or competing code must abstain
    competing_def = NS(code="F1", bbox_pdf_pts=words[1][:4], record_id="occ-c", definition_record_id="def-2", semantic_finish="vinyl")
    assert not auth._recover_closed_material_regions(
        [combined_fs], single_words, owner, ring, role=role, occurrences=(mark_a, competing_def)
    )
    competing_code = NS(code="F2", bbox_pdf_pts=words[1][:4], record_id="occ-d", definition_record_id="def-2", semantic_finish="vinyl")
    assert not auth._recover_closed_material_regions(
        [combined_fs], single_words, owner, ring, role=role, occurrences=(mark_a, competing_code)
    )

    # Look-alike negatives on combined "fs"
    assert not auth._recover_closed_material_regions(
        [dict(combined_fs, fill=(1.0, 1.0, 1.0))], single_words, owner, ring, role=role, occurrences=(mark_a,)
    )
    assert not auth._recover_closed_material_regions(
        [dict(combined_fs, fill=(0.0, 0.0, 0.0))], single_words, owner, ring, role=role, occurrences=(mark_a,)
    )
    assert not auth._recover_closed_material_regions(
        [dict(combined_fs, layer="Equipment")], single_words, owner, ring, role=role, occurrences=(mark_a,)
    )
    assert not auth._recover_closed_material_regions(
        [combined_fs, combined_fs], single_words, owner, ring, role=role, occurrences=(mark_a,)
    )


def test_authenticate_section_bindings_ignores_cross_trade_mark_and_handles_repeated_same_code(monkeypatch):
    import pb_cross_view_ceiling_finish_authority as ceiling_auth
    import pb_cross_view_floor_finish_authority as floor_auth

    with fitz.open() as doc:
        page = doc.new_page(width=100, height=100)
        r = fitz.Rect(40, 5, 95, 95)
        # Combined fill+stroke ("fs") drafting style
        page.draw_rect(r, color=(0, 0, 0), fill=(0.4, 0.6, 0.8), width=0.5)
        page.insert_text((55, 30), "FT1", fontsize=8)
        page.insert_text((55, 60), "WT1", fontsize=8)
        page.insert_text((5, 30), "ROOM", fontsize=8)
        payload = doc.tobytes()
    with fitz.open(stream=payload, filetype="pdf") as doc:
        words = doc[0].get_text("words")
    glyph_ft1 = next(w for w in words if w[4] == "FT1")[:4]
    glyph_wt1 = next(w for w in words if w[4] == "WT1")[:4]
    room = next(w for w in words if w[4] == "ROOM")[:4]
    # Add 0.0005pt float32 jitter to room label bounds to verify tolerance
    jittered_room = (room[0] + 0.0004, room[1] + 0.0004, room[2] - 0.0004, room[3] - 0.0004)
    digest = hashlib.sha256(payload).hexdigest()
    p = replace(parent("floor_area"), metadata={**parent("floor_area").metadata, "source_sha256": digest})
    source = object.__new__(auth.SourceVisibilityProducer)
    published = NS(
        snapshot=NS(snapshot_id="snap"),
        revision=NS(revision_id="rev", source_sha256=digest),
        coverage=NS(decoded_pages=(1,)),
    )
    monkeypatch.setattr(auth.SourceVisibilityProducer, "published_snapshot_for_revision", lambda self, rev: published)
    monkeypatch.setattr(ceiling_auth, "_source_bytes", lambda *a: payload)
    monkeypatch.setattr(floor_auth, "_floor_finish_viewports", lambda *a, **k: {("1", "v"): (0, 0, 100, 100)})
    monkeypatch.setattr(floor_auth, "_definition_is_floor_finish", lambda d: d.role == "floor")

    occ_floor = NS(
        code="FT1", bbox_pdf_pts=glyph_ft1, record_id="occ_f1", page_id="1", viewport_id="v",
        revision_id="rev", source_sha256=digest, snapshot_id="snap", document_id="doc",
        definition_record_id="def_ft1", semantic_finish="tile", source_evidence_id="obs_f1",
    )
    # Second identical FT1 occurrence inside the same section polygon
    occ_floor_dup = NS(
        code="FT1", bbox_pdf_pts=(glyph_ft1[0] + 1.0, glyph_ft1[1] + 10.0, glyph_ft1[2] + 1.0, glyph_ft1[3] + 10.0),
        record_id="occ_f2", page_id="1", viewport_id="v", revision_id="rev", source_sha256=digest,
        snapshot_id="snap", document_id="doc", definition_record_id="def_ft1",
        semantic_finish="tile", source_evidence_id="obs_f2",
    )
    # Coexisting wall tile mark WT1 inside the same floor zone (must NOT poison floor binding)
    occ_wall = NS(
        code="WT1", bbox_pdf_pts=glyph_wt1, record_id="occ_w1", page_id="1", viewport_id="v",
        revision_id="rev", source_sha256=digest, snapshot_id="snap", document_id="doc",
        definition_record_id="def_wt1", semantic_finish="wall_tile", source_evidence_id="obs_w1",
    )
    defs = {
        "FT1": NS(record_id="def_ft1", semantic_finish="tile", role="floor"),
        "WT1": NS(record_id="def_wt1", semantic_finish="wall_tile", role="wall"),
    }
    producer = NS(
        publish=lambda rev: NS(
            resolve_definition=lambda sel: NS(status=Status.CORROBORATED, record=defs.get(sel.code))
        ),
        published_occurrence_results=lambda: (
            NS(records=(occ_floor_dup, occ_wall, occ_floor), status=Status.CORROBORATED, scope_complete=True),
        ),
    )
    monkeypatch.setattr(auth.SourceMaterialSemanticProducer, "from_source_visibility_producer", lambda src: producer)
    owner = {"physical_room_id": "shared", "sections": ({"section_id": "room", "label": "ROOM", "label_bounds_pdf_pts": jittered_room},)}
    rows, traces, sealed, remainder = seal_authenticated_section_finishes(
        source=source, parent=p, parent_trace=replace(trace(p), source_bbox=(0, 0, 100, 100)),
        parent_ring=rect(0, 0, 100, 100), ownership=owner,
        parent_metric_receipt_id="metric", existing_finish_quantities=(),
    )
    assert len(rows) == len(traces) == len(sealed.quantities) == 1
    assert rows[0].value == pytest.approx(9.9)
    assert rows[0].metadata["finish_occurrence_record_id"] == "occ_f1"
    assert remainder == pytest.approx(10.1)
    assert sealed.quantities[0].lineage_ok


@pytest.mark.parametrize("tx,ty,scale", [(0.0, 0.0, 1.0), (125.0, -40.0, 1.0), (15.0, 30.0, 2.5)])
def test_metamorphic_translation_and_scale_invariance_on_combined_fs_section(monkeypatch, tx, ty, scale):
    ring = rect(tx, ty, tx + 10 * scale, ty + 10 * scale)
    owner = {
        "physical_room_id": "shared",
        "sections": ({"section_id": "room", "label_bounds_pdf_pts": (tx + scale, ty + scale, tx + 2 * scale, ty + 2 * scale)},),
    }
    native = fitz.Rect(tx + 4 * scale, ty, tx + 10 * scale, ty + 10 * scale)
    combined_fs = dict(
        type="fs", stroke_opacity=1.0, fill_opacity=1.0,
        width=0.5, color=(0, 0, 0), fill=(0.4, 0.6, 0.8),
        items=[("re", native, 1)],
    )
    w_box = (tx + 5 * scale, ty + 3 * scale, tx + 6 * scale, ty + 4 * scale)
    words = ((*w_box, "F1", 2, 0, 0),)
    mark = NS(code="F1", bbox_pdf_pts=w_box, record_id="occ-a", definition_record_id="def-1", semantic_finish="tile")
    res = auth._recover_closed_material_regions([combined_fs], words, owner, ring, role="floor", occurrences=(mark,))
    assert len(res) == 1
    from shapely.geometry import Polygon
    share = Polygon(res[0].source_pdf_ring).area / Polygon(ring).area
    assert share == pytest.approx(0.6)


def test_edited_tc04_h07_modules_pass_zero_job_specific_audit():
    root = Path(__file__).resolve().parents[1]
    for name in (
        "pb_live_section_floor_connection.py",
        "pb_section_figured_metric_connection.py",
        "pb_live_section_ceiling_connection.py",
        "pb_live_section_discovery.py",
        "pb_section_source_authentication.py",
        "pb_live_section_customer_output.py",
    ):
        findings = audit_shared_source((root / name).read_text(encoding="utf-8"), filename=name)
        assert findings == (), f"{name} had job-specific findings: {findings}"
