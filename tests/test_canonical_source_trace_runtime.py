from __future__ import annotations

import hashlib
from copy import deepcopy

import fitz
import pytest

from pb_canonical_source_trace_runtime import (
    CANONICAL_SOURCE_TRACE_STAGE_ORDER,
    CanonicalSourceTraceRouteError,
    canonical_external_footprint_trace,
    canonical_spatial_review_report,
    trace_canonical_source_bytes,
    trace_canonical_source_page,
    trace_canonical_source_pages,
)


def _plan(path, *, pages: int = 1):
    with fitz.open() as document:
        for page_number in range(pages):
            page = document.new_page(width=500, height=400)
            page.insert_text((30, 30), f"GROUND FLOOR PLAN {page_number + 1}")
            for rect in (
                fitz.Rect(70, 70, 430, 82),
                fitz.Rect(70, 318, 430, 330),
                fitz.Rect(70, 70, 82, 330),
                fitz.Rect(418, 70, 430, 330),
                fitz.Rect(245, 82, 257, 205),
                fitz.Rect(245, 245, 257, 318),
            ):
                page.draw_rect(rect, color=(0, 0, 0), fill=(0, 0, 0))
            page.insert_text((275, 225), "BEDROOM")
        document.save(path)
    return path


def test_canonical_runtime_exposes_stable_candidate_only_model(tmp_path):
    path = _plan(tmp_path / "plan.pdf")
    first = trace_canonical_source_page(path, 0, include_preview_png=False)
    second = trace_canonical_source_page(path, 0, include_preview_png=False)

    assert first.preview_png is None
    assert first.trace_model_id == second.trace_model_id
    assert tuple(first.model["stage_order"]) == CANONICAL_SOURCE_TRACE_STAGE_ORDER
    assert first.model["quantity_authorized"] is False
    assert first.model["commercial_publishable"] is False
    assert first.model["diagnostic_only"] is True
    assert first.model["native_page_frame"] == {
        "rotation": 0,
        "native_width": 500.0,
        "native_height": 400.0,
        "display_width": 500.0,
        "display_height": 400.0,
        "coordinate_space": "native_page_user_space",
        "schema_version": "1.0.0",
    }
    assert [row["trace_wall_id"] for row in first.model["walls"]] == [
        row["trace_wall_id"] for row in second.model["walls"]
    ]
    for kind in ("walls", "openings", "rooms"):
        assert all(row["measurement_authorized"] is False for row in first.model[kind])
        assert all(row["commercial_publishable"] is False for row in first.model[kind])

    tampered = deepcopy(first.model)
    if tampered["walls"]:
        tampered["walls"][0]["native_path_indices"] = [999]
    else:
        tampered["walls"].append({
            "trace_wall_id": "forged-wall",
            "source_sha256": first.source_sha256,
            "page_index": 0,
            "native_path_indices": [999],
            "bounds_pdf_pts": [0.0, 0.0, 1.0, 1.0],
            "source_kind": "wall_strip",
            "physical_wall_authenticated": False,
            "measurement_authorized": False,
            "commercial_publishable": False,
        })
    first.model.clear()
    first.model.update(tampered)
    with pytest.raises(
        CanonicalSourceTraceRouteError,
        match="wall_identity_mismatch",
    ):
        trace_canonical_source_pages(path, [0], cache={
            (
                first.source_sha256,
                0,
                first.model["schema_version"],
                True,
                False,
            ): first,
        })


@pytest.mark.parametrize(
    "field,value,reason",
    [
        ("native_width", float("nan"), "frame_invalid"),
        ("rotation", 180, "frame_invalid"),
        ("native_width", 400.0, "frame_inconsistent"),
    ],
)
def test_canonical_runtime_rejects_invalid_native_page_frame(
    tmp_path, field, value, reason,
):
    path = _plan(tmp_path / "frame.pdf")
    trace = trace_canonical_source_page(path, 0, include_preview_png=False)
    model = deepcopy(trace.model)
    model["native_page_frame"][field] = value
    from pb_canonical_source_trace_runtime import validate_canonical_source_trace_model

    with pytest.raises(CanonicalSourceTraceRouteError, match=reason):
        validate_canonical_source_trace_model(
            model, source_sha256=trace.source_sha256, page_index=0,
        )


def test_canonical_runtime_requires_and_identity_binds_native_page_frame(tmp_path):
    from pb_canonical_source_trace_runtime import validate_canonical_source_trace_model

    path = _plan(tmp_path / "frame-binding.pdf")
    trace = trace_canonical_source_page(
        path, 0, include_preview_png=False,
    )
    missing = deepcopy(trace.model)
    missing.pop("native_page_frame")
    with pytest.raises(CanonicalSourceTraceRouteError, match="frame_invalid"):
        validate_canonical_source_trace_model(
            missing, source_sha256=trace.source_sha256, page_index=0,
        )

    changed = deepcopy(trace.model)
    changed["native_page_frame"]["native_width"] = 501.0
    changed["native_page_frame"]["display_width"] = 501.0
    with pytest.raises(CanonicalSourceTraceRouteError, match="model_identity_mismatch"):
        validate_canonical_source_trace_model(
            changed, source_sha256=trace.source_sha256, page_index=0,
        )


def test_canonical_runtime_rejects_wrong_source_and_orders_batch(tmp_path):
    path = _plan(tmp_path / "two-pages.pdf", pages=2)
    with pytest.raises(
        CanonicalSourceTraceRouteError,
        match="expected_source_mismatch",
    ):
        trace_canonical_source_page(
            path,
            0,
            expected_source_sha256="0" * 64,
        )

    source_sha = hashlib.sha256(path.read_bytes()).hexdigest()
    cache = {}
    traces = trace_canonical_source_pages(
        path,
        [1, 0, 1],
        expected_source_sha256=source_sha,
        cache=cache,
    )
    assert [trace.page_index for trace in traces] == [0, 1]
    assert len(cache) == 2
    assert all(trace.source_sha256 == source_sha for trace in traces)


def test_canonical_bytes_adapter_reuses_native_exterior_candidate(tmp_path):
    path = _plan(tmp_path / "bytes-plan.pdf")
    payload = path.read_bytes()
    source_sha = hashlib.sha256(payload).hexdigest()

    trace = trace_canonical_source_bytes(
        payload,
        0,
        expected_source_sha256=source_sha,
    )
    exterior = canonical_external_footprint_trace(trace)

    assert exterior.source_sha256 == source_sha
    assert exterior.page_index == 0
    assert exterior.measurement_authorized is False
    assert exterior.commercial_publishable is False
    assert exterior.page_derotation_matrix is None
    assert exterior.polygon_pdf_pts == tuple(
        tuple(point) for point in trace.model["exterior"]["polygon_pdf_pts"]
    )
    with pytest.raises(
        CanonicalSourceTraceRouteError,
        match="expected_source_mismatch",
    ):
        trace_canonical_source_bytes(
            payload,
            0,
            expected_source_sha256="0" * 64,
        )


def test_live_spatial_review_reuses_canonical_candidate_identities(tmp_path):
    path = _plan(tmp_path / "spatial-review.pdf")
    trace = trace_canonical_source_page(path, 0, include_preview_png=False)

    report = canonical_spatial_review_report(
        trace.summary,
        source_sha256=trace.source_sha256,
        page_index=0,
    )

    expected = [
        room["trace_room_id"]
        for room in trace.model["rooms"]
    ]
    assert [row["region_id"] for row in report["regions"]] == expected
    assert report["canonical_trace_model_id"] == trace.trace_model_id
    assert report["canonical_room_content_receipt"] == trace.model["content_receipts"]["rooms"]
    assert report["total_region_count"] == len(expected)
    assert report["canonical_room_record_count"] == len(expected)
    assert report["unverified_enclosed_count"] + report["unresolved_space_count"] == len(expected)
    assert report["physical_space_authenticated"] is False
    assert report["measurement_authorized"] is False
    assert report["commercial_publishable"] is False
    assert report["official_frozen120_score_change"] == 0
    assert all(
        row["measurement_authorized"] is False
        and row["commercial_publishable"] is False
        for row in report["regions"]
    )

    tampered = deepcopy(trace.summary)
    tampered["canonical_source_trace_model"]["trace_model_id"] = "forged"
    with pytest.raises(
        CanonicalSourceTraceRouteError,
        match="model_identity_mismatch",
    ):
        canonical_spatial_review_report(
            tampered,
            source_sha256=trace.source_sha256,
            page_index=0,
        )

def test_canonical_candidate_boundary_rejects_foreign_lineage_and_authority(tmp_path):
    from pb_canonical_source_trace_runtime import validate_canonical_source_trace_model
    trace = trace_canonical_source_page(_plan(tmp_path / "lineage.pdf"), 0, include_preview_png=False)
    def validate(model):
        return validate_canonical_source_trace_model(model, source_sha256=trace.source_sha256, page_index=0)
    validate(trace.model)
    for kind, flag in (("openings", "physical_opening_authenticated"), ("rooms", "physical_room_authenticated")):
        key = {"openings": "trace_opening_id", "rooms": "trace_room_id"}[kind]
        model = deepcopy(trace.model)
        row = {key: "synthetic", "source_sha256": "f"*64, "page_index": 0,
               "measurement_authorized": False, "commercial_publishable": False,
               flag: False, "metric_area_issued": False}
        model[kind] = [row]
        with pytest.raises(CanonicalSourceTraceRouteError, match="lineage_mismatch"):
            validate(model)
        row["source_sha256"] = trace.source_sha256
        row[flag] = True
        with pytest.raises(CanonicalSourceTraceRouteError, match="authority_leak"):
            validate(model)
    model = deepcopy(trace.model)
    model["exterior"]["page_index"] = 1
    with pytest.raises(CanonicalSourceTraceRouteError, match="exterior_lineage_mismatch"):
        validate(model)
    model = deepcopy(trace.model)
    model["rooms"] = [{"trace_room_id": "synthetic", "source_sha256": trace.source_sha256,
                       "page_index": 0, "measurement_authorized": False, "commercial_publishable": False,
                       "physical_room_authenticated": False, "metric_area_issued": False,
                       "bounding_closure_ids": ["foreign"]}]
    with pytest.raises(CanonicalSourceTraceRouteError, match="room_closure_lineage_mismatch"):
        validate(model)


@pytest.mark.parametrize("title,expected", [
    ("FLOOR PLAN", True), ("UPPER FLOOR PLAN", True), ("ELEVATIONS", False),
    ("ROOF PLAN", False), ("DOOR SCHEDULE", False), ("SECTIONS", False),
    ("REFLECTED CEILING PLAN", False), (None, False),
    ("FLOOR PLAN & ELEVATIONS", True),
])
def test_dimension_reference_stage_runs_only_on_source_classified_floor_plans(tmp_path, monkeypatch, title, expected):
    from tests.test_source_floor_plan_page_scope import _doc
    import pb_dimension_referenced_room_stage as stage
    path = tmp_path / "classified.pdf"
    with _doc(title) as doc:
        doc.save(path)
    calls = []
    def record(*args, **kwargs):
        calls.append(kwargs["page_index"])
        class Receipt:
            def to_dict(self):
                return {"status": "TEST", "diagnostic_only": True, "takeoff_eligible": False}
        return Receipt()
    monkeypatch.setattr(stage, "stage_for_page", record)
    trace = trace_canonical_source_page(path, 0, include_preview_png=False)
    assert bool(calls) is expected
    assert ("dimension_reference_stage" in trace.summary) is expected


def test_canonical_room_preserves_native_interior_wall_island(tmp_path):
    from shapely.geometry import Polygon
    from pb_next_wall_ring_preview import build_layered_wall_doorway_room_rings
    from pb_migration_contracts import EvidenceResolutionStatus

    path = tmp_path / "wall-island.pdf"
    with fitz.open() as doc:
        page = doc.new_page(width=500, height=400)
        for rect in (
            (100, 100, 400, 106), (100, 244, 400, 250),
            (100, 106, 106, 244), (394, 106, 400, 244),
            (200, 140, 206, 210),
        ):
            page.draw_rect(fitz.Rect(*rect), color=None, fill=(0, 0, 0))
        doc.save(path)
    data = path.read_bytes()
    sha = hashlib.sha256(data).hexdigest()
    with fitz.open(path) as doc:
        result = build_layered_wall_doorway_room_rings(
            doc[0].get_drawings(), source_sha256=sha, page_index=0, stroke_pair_wall_faces=True,
        )
    room, = [r for r in result.rings if r.status is EvidenceResolutionStatus.CANDIDATE]
    assert room.hole_count == len(room.interior_hole_rings_pdf_pts) == 1
    assert Polygon(room.polygon_pdf_pts, room.interior_hole_rings_pdf_pts).area == pytest.approx(room.area_pt2)
    trace = trace_canonical_source_page(path, 0, include_preview_png=False)
    canonical, = [r for r in trace.model["rooms"] if r["status"] == "candidate"]
    assert len(canonical["interior_hole_rings_pdf_pts"]) == 1
    polygon = Polygon(canonical["polygon_pdf_pts"], canonical["interior_hole_rings_pdf_pts"])
    assert polygon.area == pytest.approx(canonical["area_pt2"])
    assert not canonical["measurement_authorized"] and not canonical["commercial_publishable"]
    report = canonical_spatial_review_report(trace.summary, source_sha256=sha, page_index=0)
    region, = [row for row in report["regions"] if row["region_id"] == canonical["trace_room_id"]]
    assert region["interior_hole_rings_pdf_pts"] == canonical["interior_hole_rings_pdf_pts"]
    assert region["area_pdf_pts"] == pytest.approx(polygon.area)
    assert region["interior_hole_ring_count"] == 1
    assert report["interior_hole_ring_count"] >= 1
    assert not region["is_hole_in_building"]
    assert report["courtyard_hole_count"] == 0
    from pb_source_spatial_candidate_overlay import render_unverified_enclosures
    with fitz.open(path) as doc:
        assert render_unverified_enclosures(doc[0], report)


def test_headless_trace_does_not_build_overlay_and_keeps_exact_summary(tmp_path, monkeypatch):
    import pb_new_source_trace_preview as preview
    path = _plan(tmp_path / "headless.pdf")
    full = trace_canonical_source_page(path, 0, include_preview_png=True)
    assert full.preview_png
    def no_canvas(*args, **kwargs):
        raise AssertionError("headless trace must not construct an overlay canvas")
    monkeypatch.setattr(preview, "_new_native_frame_canvas", no_canvas)
    headless = trace_canonical_source_page(path, 0, include_preview_png=False)
    assert headless.preview_png is None
    assert headless.model == full.model
    assert headless.summary == full.summary


def test_run_scoped_headless_candidate_cache_is_exact_and_private(tmp_path, monkeypatch):
    import pb_new_source_trace_preview as preview
    from pb_canonical_source_trace_runtime import canonical_trace_reuse_scope
    path = _plan(tmp_path / "reuse.pdf")
    calls = []
    real = preview.source_native_trace_preview
    def counted(*args, **kwargs):
        calls.append(1)
        return real(*args, **kwargs)
    monkeypatch.setattr(preview, "source_native_trace_preview", counted)
    with canonical_trace_reuse_scope():
        first = trace_canonical_source_page(path, 0, include_preview_png=False)
        second = trace_canonical_source_page(path, 0, include_preview_png=False)
        assert first.summary == second.summary and len(calls) == 1
        second.summary["mutation"] = True
        third = trace_canonical_source_page(path, 0, include_preview_png=False)
        assert "mutation" not in third.summary
        assert first.model == third.model and len(calls) == 1
        monkeypatch.setenv("PB_TEST_CHANGED_RUNTIME_OPTION", "1")
        assert trace_canonical_source_page(path, 0, include_preview_png=False).summary == first.summary
        assert len(calls) == 2
    with canonical_trace_reuse_scope():
        assert trace_canonical_source_page(path, 0, include_preview_png=False).summary == first.summary
    assert len(calls) == 3


def _review_fixture_summary(trace, rooms):
    """Construct a valid transport fixture, not claims about the source PDF."""
    from pb_migration_contracts import layered_room_ring_identity, stable_contract_id
    from pb_new_source_trace_preview import canonical_trace_content_receipts
    summary = deepcopy(trace.summary)
    model = summary["canonical_source_trace_model"]
    model["rooms"] = rooms
    for room in rooms:
        room["trace_room_id"] = layered_room_ring_identity(
            source_sha256=room["source_sha256"], page_index=room["page_index"],
            polygon=room["polygon_pdf_pts"], closures=room["bounding_closure_ids"],
            reasons=room["reason_codes"], owners=room["edge_owner_ids"],
            interior_hole_rings=room["interior_hole_rings_pdf_pts"],
            interior_wall_paths=room.get("bounding_wall_path_indices_per_hole"),
        )
    model["trace_model_id"] = stable_contract_id("canonical_source_trace", {
        "source_sha256": trace.source_sha256, "page_index": 0,
        "producer": model["producer"], "native_page_frame": model["native_page_frame"],
        "exterior": {k:model["exterior"][k] for k in (
            "source_sha256", "page_index", "native_path_indices", "polygon_pdf_pts")},
        "wall_ids": [w["trace_wall_id"] for w in model["walls"]],
        "opening_ids": [o["trace_opening_id"] for o in model["openings"]],
        "room_ids": [r["trace_room_id"] for r in rooms],
    }, digest_chars=32)
    model["content_receipts"] = canonical_trace_content_receipts(model)
    return summary


@pytest.mark.parametrize("all_unresolved", [False, True])
def test_spatial_review_accounts_for_unowned_and_abstained_spaces_without_authority(tmp_path, all_unresolved):
    from shapely.geometry import Polygon

    trace = trace_canonical_source_page(_plan(tmp_path / "space-accounting.pdf"), 0, include_preview_png=False)
    def candidate(x, *, owned, status, hole_receipt=False):
        shell = [[x, 10.],[x+30., 10.],[x+30.,40.],[x,40.]]
        holes = [[[x+5.,15.],[x+10.,15.],[x+10.,20.],[x+5.,20.]]] if owned else []
        return {
            "source_sha256":trace.source_sha256, "page_index":0,
            "polygon_pdf_pts":shell, "interior_hole_rings_pdf_pts":holes,
            "area_pt2":Polygon(shell, holes).area,
            "bounding_wall_path_indices":[1,2] if owned else [],
            "bounding_closure_ids":[],
            "edge_owner_ids":[["layered_wall_strip:1"] for _ in shell] if owned else [[] for _ in shell],
            "status":status, "reason_codes":["fixture_unresolved" if status=="abstained" else "fixture_candidate"],
            "physical_room_authenticated":False, "metric_area_issued":False,
            "measurement_authorized":False, "commercial_publishable":False,
            **({"bounding_wall_path_indices_per_hole":[[2]]} if hole_receipt else {}),
        }
    owned = candidate(10., owned=True, status="abstained" if all_unresolved else "candidate", hole_receipt=True)
    unowned = candidate(60., owned=False, status="abstained")
    incomplete_hole = candidate(110., owned=True, status="abstained")
    summary = _review_fixture_summary(trace, [owned, unowned, incomplete_hole])
    immutable = deepcopy(summary)
    report = canonical_spatial_review_report(summary, source_sha256=trace.source_sha256, page_index=0)
    assert summary == immutable
    assert report["total_region_count"] == report["canonical_room_record_count"] == 3
    assert report["unowned_space_count"] == 1
    assert report["unresolved_space_count"] == (3 if all_unresolved else 2)
    assert report["unverified_enclosed_count"] == (0 if all_unresolved else 1)
    assert report["status"] == ("abstained" if all_unresolved else "candidate")
    assert report["interior_hole_ring_count"] == 2
    assert report["unresolved_interior_hole_ring_count"] == 1
    rows = report["regions"]
    assert [row["region_id"] for row in rows] == [room["trace_room_id"] for room in (owned,unowned,incomplete_hole)]
    assert rows[0]["bounding_wall_path_indices_per_hole"] == [[2]]
    assert rows[0]["interior_hole_rings_pdf_pts"] == owned["interior_hole_rings_pdf_pts"]
    assert rows[1]["kind"] == "unresolved_space_candidate"
    assert rows[1]["reason"] == "canonical_source_space_wall_owners_missing"
    assert rows[1]["bounding_native_path_ids"] == []
    assert rows[1]["canonical_room_reason_codes"] == ["fixture_unresolved"]
    assert rows[2]["reason"] == "canonical_source_space_status_unresolved"
    assert "bounding_wall_path_indices_per_hole" not in rows[2]
    assert all(not row["physical_space_authenticated"] and not row["measurement_authorized"]
               and not row["commercial_publishable"] for row in rows)


def test_spatial_review_cannot_admit_invalid_unowned_candidate(tmp_path):
    trace = trace_canonical_source_page(_plan(tmp_path / "invalid-space.pdf"), 0, include_preview_png=False)
    room = {
        "source_sha256":trace.source_sha256, "page_index":0,
        "polygon_pdf_pts":[[0.,0.],[10.,0.],[10.,10.],[0.,10.]],
        "interior_hole_rings_pdf_pts":[], "area_pt2":100.,
        "bounding_wall_path_indices":[], "bounding_closure_ids":[],
        "edge_owner_ids":[[],[],[],[]], "status":"candidate", "reason_codes":["fixture_invalid"],
        "physical_room_authenticated":False, "metric_area_issued":False,
        "measurement_authorized":False, "commercial_publishable":False,
    }
    summary = _review_fixture_summary(trace,[room])
    with pytest.raises(CanonicalSourceTraceRouteError, match="room_edge_owner_invalid"):
        canonical_spatial_review_report(summary,source_sha256=trace.source_sha256,page_index=0)


def test_closure_only_canonical_candidate_is_accounted_for_but_not_a_room(tmp_path):
    from dataclasses import replace
    from pb_migration_contracts import stable_contract_id

    trace = trace_canonical_source_page(_plan(tmp_path / "closure-only.pdf"),0,include_preview_png=False)
    summary = deepcopy(trace.summary)
    model = summary["canonical_source_trace_model"]
    opening_payload = {
        "source_sha256":trace.source_sha256, "page_index":0,
        "kind":"source_owned_doorway_chord", "horizontal":True, "band":[2.,4.],
        "gap":[1.,3.], "native":[1],
    }
    closure_id = stable_contract_id("layered_doorway_closure", opening_payload,digest_chars=24)
    model["openings"] = [{
        "trace_opening_id":closure_id, "source_sha256":trace.source_sha256,
        "page_index":0, "kind":"source_owned_doorway_chord","horizontal":True,
        "bounds_pdf_pts":[1.,2.,3.,4.],"native_word_refs":[],"native_path_indices":[1],
        "wall_path_indices":[],"physical_opening_authenticated":False,
        "measurement_authorized":False,"commercial_publishable":False,
    }]
    room = {
        "source_sha256":trace.source_sha256, "page_index":0,
        "polygon_pdf_pts":[[0.,0.],[10.,0.],[10.,10.],[0.,10.]],
        "interior_hole_rings_pdf_pts":[], "area_pt2":100.,
        "bounding_wall_path_indices":[], "bounding_closure_ids":[closure_id],
        "edge_owner_ids":[[f"layered_doorway_closure:{closure_id}"] for _ in range(4)],
        "status":"candidate", "reason_codes":["fixture_closure_only"],
        "physical_room_authenticated":False,"metric_area_issued":False,
        "measurement_authorized":False,"commercial_publishable":False,
    }
    report = canonical_spatial_review_report(
        _review_fixture_summary(replace(trace,summary=summary),[room]),
        source_sha256=trace.source_sha256,page_index=0)
    assert report["total_region_count"] == report["unresolved_space_count"] == 1
    assert report["unowned_space_count"] == 1
    row, = report["regions"]
    assert row["canonical_room_status"] == "candidate"
    assert row["status"] == "abstained"
    assert row["bounding_closure_ids"] == [closure_id]
    assert row["edge_owner_ids"] == room["edge_owner_ids"]
    assert not row["measurement_authorized"]
