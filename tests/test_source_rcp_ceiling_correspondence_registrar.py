"""End to end on a synthetic two-sheet PDF (an RCP and a plan drawn with an offset), no real drawing data."""
from __future__ import annotations

import hashlib

import fitz
import pytest
from shapely.geometry import box

from pb_source_rcp_ceiling_correspondence_registrar import (
    match_room,
    rcp_set_evidence,
    register_rcp_ceiling_correspondence,
)

DX, DY = 30.0, 12.0  # the plan sheet's placement relative to the RCP
ROOMS = [(100, 100, 280, 240), (285, 100, 400, 240), (100, 300, 200, 380)]


def _frame(x0, y0, x1, y1, t=5.0):
    return [(x0 - t, y0 - t, x1 + t, y0), (x0 - t, y1, x1 + t, y1 + t), (x0 - t, y0, x0, y1), (x1, y0, x1 + t, y1)]


def _ticks(page, x, y):
    page.draw_line((x - 2.9, y + 2.9), (x + 2.9, y - 2.9), color=(0, 0, 0), width=0.96)


def _pdf() -> bytes:
    doc = fitz.open()
    rcp = doc.new_page(width=1000, height=700)
    for x0, y0, x1, y1 in ROOMS:
        for r in _frame(x0, y0, x1, y1):
            rcp.draw_rect(fitz.Rect(*r), color=None, fill=(0, 0, 0))
    rcp.insert_text((800, 600), "REFLECTED CEILING PLAN", fontsize=6)
    rcp.insert_text((800, 612), "SCALE 1:50", fontsize=6)
    rcp.insert_text((800, 100), "CEILING MATERIAL LEGEND", fontsize=6)
    rcp.insert_text((800, 115), "GRID VINYL FACED PLASTER TILE", fontsize=6)
    rcp.insert_text((800, 125), "FPB FLUSHSET PLASTER BOARD", fontsize=6)
    for (x, y), code, height in (((182, 160), "GRID", "2400"), ((332, 160), "FPB", "2700"), ((142, 330), "FPB", "2700")):
        rcp.insert_text((x, y), code, fontsize=6)
        rcp.insert_text((x - 1, y + 9), height, fontsize=6)

    plan = doc.new_page(width=1000, height=700)
    plan.insert_text((800, 612), "SCALE 1:50", fontsize=6)
    for x0, y0, x1, y1 in ROOMS:  # wall faces drawn as strokes, offset by (DX, DY)
        for a, b in (((x0, y0), (x1, y0)), ((x1, y0), (x1, y1)), ((x1, y1), (x0, y1)), ((x0, y1), (x0, y0))):
            plan.draw_line((a[0] + DX, a[1] + DY), (b[0] + DX, b[1] + DY), color=(0, 0, 0), width=0.48)
    # figured chain for the first room: 3190 across, 2480 down (each within 1 % of its drawn span)
    y = 260 + DY
    plan.draw_line((99.6 + DX, y), (280.4 + DX, y), color=(0, 0, 0), width=0.48)
    _ticks(plan, 99.6 + DX, y)
    _ticks(plan, 280.4 + DX, y)
    plan.insert_text((180 + DX, y - 2), "3190", fontsize=6)
    x = 60 + DX
    plan.draw_line((x, 99.5 + DY), (x, 240.6 + DY), color=(0, 0, 0), width=0.48)
    _ticks(plan, x, 99.5 + DY)
    _ticks(plan, x, 240.6 + DY)
    plan.insert_text((x - 2, 180 + DY), "2480", fontsize=6, rotate=90)
    return doc.tobytes()


@pytest.fixture(scope="module")
def source():
    payload = _pdf()
    return payload, hashlib.sha256(payload).hexdigest()


def _register(source, room_box, page="2", **kw):
    payload, sha = source
    args = {"document_id": "doc", "revision_id": "rev", "source_sha256": sha, "snapshot_id": "snap",
                "canonical_ceiling_id": f"ceil:{room_box}", "physical_room_id": f"room:{room_box}",
                "canonical_room_id": f"room:{room_box}", "source_room_face_record_id": "face", "target_page_id": page,
                "target_viewport_id": "vp", "room_polygon_pdf_pts": list(box(*room_box).exterior.coords), "source_bytes": payload}
    args.update(kw)
    return register_rcp_ceiling_correspondence(**args)


def test_set_evidence_maps_the_figured_rcp_extent_onto_the_registered_plan(source):
    evidence = rcp_set_evidence(source[0])
    assert evidence.rcp_pages == (1,)
    mapped = evidence.by_target_page[2]
    assert len(mapped) == 1 and mapped[0].extent.region.material_code == "GRID"


def test_room_on_the_plan_receives_a_receipt_with_rcp_material_and_figured_area(source):
    room = (99.6 + DX, 99.5 + DY, 280.4 + DX, 240.6 + DY)
    record = _register(source, room)
    assert record is not None
    assert (record.finish_code, record.ceiling_height_mm, record.area_m2) == ("GRID", 2400.0, 7.9112)
    assert record.target_box_pdf_pts == pytest.approx(room) and record.support_page_id == "1"
    assert record.semantic_finish.startswith("VINYL FACED")
    assert record.authority_blockers == () and record.takeoff_eligible is True
    assert record.figured_dimension_ids == ("dim_2480", "dim_3190")
    assert any(code.startswith("figure_source:tick_dim:") for code in record.reason_codes)
    assert _register(source, room) is record  # a replay reuses the first issuance


@pytest.mark.parametrize("room, page", [
    ((99.6 + DX + 20, 99.5 + DY, 280.4 + DX + 20, 240.6 + DY), "2"),  # 20 pt (350 mm) off: beyond the offset
    ((99.6 + DX, 99.5 + DY, 280.4 + DX, 240.6 + DY), "1"),            # the RCP itself is not a target plan
    ((285 + DX, 100 + DY, 400 + DX, 240 + DY), "2"),                  # a room with no figured extent
])
def test_room_without_a_unique_figured_rcp_extent_gets_nothing(source, room, page):
    assert _register(source, room, page) is None


def test_bytes_must_be_the_named_source(source):
    room = (99.6 + DX, 99.5 + DY, 280.4 + DX, 240.6 + DY)
    assert _register(source, room, source_sha256="0" * 64) is None


def test_non_rectangular_room_polygon_is_not_matched(source):
    evidence = rcp_set_evidence(source[0])
    assert match_room(evidence, target_page_no=2, room_polygon_pdf_pts=[(0, 0), (10, 0), (10, 10), (5, 15), (0, 10)]) is None
