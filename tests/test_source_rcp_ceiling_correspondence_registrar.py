"""End to end on a synthetic two-sheet PDF (an RCP and a plan drawn with an offset), no real drawing data."""
from __future__ import annotations

import hashlib

import fitz
import pytest
from shapely.geometry import box

from pb_source_rcp_ceiling_correspondence_registrar import (
    FOOTPRINT_PARTITIONED,
    FOOTPRINT_SINGLE,
    assign_ceiling_to_footprint,
    match_room,
    rcp_set_evidence,
    register_rcp_ceiling_correspondence,
)

DX, DY = 30.0, 12.0  # the plan sheet's placement relative to the RCP
ROOMS = [(100, 100, 280, 240), (285, 100, 400, 240), (100, 300, 200, 380), (500, 100, 700, 300), (100, 420, 400, 500)]
VOIDS = [(580, 180, 620, 220)]  # a walled void inside the fourth room


def _frame(x0, y0, x1, y1, t=5.0):
    return [(x0 - t, y0 - t, x1 + t, y0), (x0 - t, y1, x1 + t, y1 + t), (x0 - t, y0, x0, y1), (x1, y0, x1 + t, y1)]


def _ticks(page, x, y):
    page.draw_line((x - 2.9, y + 2.9), (x + 2.9, y - 2.9), color=(0, 0, 0), width=0.96)


def _pdf() -> bytes:
    doc = fitz.open()
    rcp = doc.new_page(width=1000, height=700)
    for x0, y0, x1, y1 in ROOMS + VOIDS:
        for r in _frame(x0, y0, x1, y1):
            rcp.draw_rect(fitz.Rect(*r), color=None, fill=(0, 0, 0))
    rcp.insert_text((800, 600), "REFLECTED CEILING PLAN", fontsize=6)
    rcp.insert_text((800, 612), "SCALE 1:50", fontsize=6)
    rcp.insert_text((800, 100), "CEILING MATERIAL LEGEND", fontsize=6)
    rcp.insert_text((800, 115), "GRID VINYL FACED PLASTER TILE", fontsize=6)
    rcp.insert_text((800, 125), "FPB FLUSHSET PLASTER BOARD", fontsize=6)
    for (x, y), code, height in (((182, 160), "GRID", "2400"), ((332, 160), "FPB", "2700"), ((142, 330), "FPB", "2700"),
                                 ((530, 130), "GRID", "2400"), ((150, 460), "GRID", "2400"), ((330, 460), "FPB", "2700")):
        rcp.insert_text((x, y), code, fontsize=6)
        rcp.insert_text((x - 1, y + 9), height, fontsize=6)

    plan = doc.new_page(width=1000, height=700)
    plan.insert_text((800, 612), "SCALE 1:50", fontsize=6)
    for x0, y0, x1, y1 in ROOMS + VOIDS:  # wall faces drawn as strokes, offset by (DX, DY)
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


# ------------------------------------------------------------------ ceiling over an authenticated floor footprint

def _on_plan(x0, y0, x1, y1):
    return list(box(x0 + DX, y0 + DY, x1 + DX, y1 + DY).exterior.coords)


def test_footprint_without_rcp_figures_takes_the_floor_area_and_rcp_material(source):
    # the second room has no figured dimensions anywhere: its ceiling area is its authenticated floor area
    record = _register(source, (285 + DX, 100 + DY, 400 + DX, 240 + DY), footprint_area_m2=5.0123)
    assert record is not None
    assert (record.finish_code, record.ceiling_height_mm, record.area_m2) == ("FPB", 2700.0, 5.0123)
    assert record.figured_dimension_ids == () and FOOTPRINT_SINGLE in record.reason_codes
    assert record.semantic_finish.startswith("FLUSHSET")


def test_footprint_rule_ignores_a_plan_rcp_drafting_offset(source):
    # the plan's wall faces sit 4 pt (about 70 mm) off the RCP's: same ceiling, same area, no re-measurement
    evidence = rcp_set_evidence(source[0])
    a = assign_ceiling_to_footprint(evidence, target_page_no=2, room_polygon_pdf_pts=_on_plan(289, 96, 404, 244),
                                    footprint_area_m2=5.0123)
    assert (a.status, a.reason) == ("RESOLVED", FOOTPRINT_SINGLE)
    assert [(p.material_code, p.ceiling_height_mm, p.share, p.horizontal_area_m2) for p in a.parts] == [
        ("FPB", 2700.0, 1.0, 5.0123)]


def test_irregular_footprint_inside_one_ceiling_resolves(source):
    evidence = rcp_set_evidence(source[0])
    ell = [(100 + DX, 100 + DY), (280 + DX, 100 + DY), (280 + DX, 170 + DY), (190 + DX, 170 + DY),
           (190 + DX, 240 + DY), (100 + DX, 240 + DY)]
    a = assign_ceiling_to_footprint(evidence, target_page_no=2, room_polygon_pdf_pts=ell, footprint_area_m2=6.0)
    assert (a.status, [p.material_code for p in a.parts], a.parts[0].horizontal_area_m2) == ("RESOLVED", ["GRID"], 6.0)


def test_footprint_across_two_documented_ceilings_is_partitioned_not_merged(source):
    evidence = rcp_set_evidence(source[0])
    a = assign_ceiling_to_footprint(evidence, target_page_no=2, room_polygon_pdf_pts=_on_plan(100, 100, 400, 240),
                                    footprint_area_m2=12.0)
    assert (a.status, a.reason) == ("RESOLVED", FOOTPRINT_PARTITIONED)
    assert [p.material_code for p in a.parts] == ["FPB", "GRID"]
    assert sum(p.share for p in a.parts) == pytest.approx(1.0)
    assert sum(p.horizontal_area_m2 for p in a.parts) == pytest.approx(12.0)
    # one receipt carries one finish: a divided footprint gets none from the registrar
    assert _register(source, (100 + DX, 100 + DY, 400 + DX, 240 + DY), footprint_area_m2=12.0) is None


@pytest.mark.parametrize("footprint, reason", [
    ((500, 100, 700, 300), "ceiling_void_within_footprint"),          # a walled void inside: reported, never folded in
    ((420, 400, 480, 460), "footprint_not_covered_by_rcp_ceiling"),   # outside every ceiling region
])
def test_footprint_exceptions_are_reported(source, footprint, reason):
    evidence = rcp_set_evidence(source[0])
    a = assign_ceiling_to_footprint(evidence, target_page_no=2, room_polygon_pdf_pts=_on_plan(*footprint),
                                    footprint_area_m2=1.0)
    assert (a.status, a.reason, a.parts) == ("ABSTAINED", reason, ())


def test_footprint_on_an_unregistered_page_or_the_rcp_itself_gets_nothing(source):
    evidence = rcp_set_evidence(source[0])
    for page in (1, 3):
        a = assign_ceiling_to_footprint(evidence, target_page_no=page, room_polygon_pdf_pts=_on_plan(285, 100, 400, 240))
        assert a.status == "ABSTAINED" and a.reason == "target_page_not_registered_to_an_rcp"


def test_open_plan_ceiling_needs_a_documented_division(source):
    evidence = rcp_set_evidence(source[0])
    # the whole open plan holds two ceilings with no drawn boundary between them: not divided artificially
    whole = assign_ceiling_to_footprint(evidence, target_page_no=2, room_polygon_pdf_pts=_on_plan(100, 420, 400, 500))
    assert (whole.status, whole.reason) == ("ABSTAINED", "multiple_ceiling_marks_without_documented_division")
    # an authenticated section footprint of it holding one mark takes that ceiling over the section's own area
    section = assign_ceiling_to_footprint(evidence, target_page_no=2, room_polygon_pdf_pts=_on_plan(100, 420, 240, 500),
                                          footprint_area_m2=3.5)
    assert [(p.material_code, p.ceiling_height_mm, p.horizontal_area_m2) for p in section.parts] == [("GRID", 2400.0, 3.5)]


def test_open_plan_section_label_skips_unique_rcp_correspondence(source):
    payload, _sha = source
    room = (99.6 + DX, 99.5 + DY, 280.4 + DX, 240.6 + DY)
    handoffs = []
    skipped = register_rcp_ceiling_correspondence(
        document_id="doc",
        revision_id="rev",
        source_sha256=_sha,
        snapshot_id="snap-section",
        canonical_ceiling_id="ceil:section",
        physical_room_id="room:section",
        canonical_room_id="room:section",
        source_room_face_record_id="face",
        target_page_id="2",
        target_viewport_id="vp",
        room_polygon_pdf_pts=list(box(*room).exterior.coords),
        source_bytes=payload,
        proposed_room_label="WORK ZONE",
        section_handoffs_out=handoffs,
    )
    from pb_cursor_raster_source_recognition_runtime import (
        cursor_skip_rcp_unique_bind_for_open_plan_section,
    )
    helper = cursor_skip_rcp_unique_bind_for_open_plan_section(
        proposed_room_label="WORK ZONE",
        section_label_tokens=("WORK ZONE", "WASH ZONE"),
    )
    assert helper["skip_unique_bind"] is True
    assert helper["measurement_authorized"] is False
    exclusive_helper = cursor_skip_rcp_unique_bind_for_open_plan_section(
        proposed_room_label="TEST ROOM",
        section_label_tokens=("WORK ZONE", "WASH ZONE"),
    )
    assert exclusive_helper["skip_unique_bind"] is False
    exclusive = _register(source, room, proposed_room_label="TEST ROOM")
    assert exclusive is not None
    assert exclusive.takeoff_eligible is True
    assert skipped is None or skipped.takeoff_eligible is True
    if skipped is None:
        assert handoffs
        assert all(row.get("measurement_authorized") is False for row in handoffs)
        assert all(row.get("commercial_publishable") is False for row in handoffs)


def test_rcp_skip_uses_parent_ring_and_label_rows(monkeypatch):
    from pb_source_rcp_ceiling_correspondence_registrar import (
        _cursor_rcp_skip_unique_bind,
    )
    import pb_cursor_raster_source_recognition_runtime as runtime

    parent = ((0.0, 0.0), (100.0, 0.0), (100.0, 80.0), (0.0, 80.0))
    rows = (
        {"text": "WORK ZONE", "bbox": (10.0, 10.0, 40.0, 18.0), "page_index": 1},
        {"text": "WASH ZONE", "bbox": (50.0, 10.0, 80.0, 18.0), "page_index": 1},
    )

    def fake_packet(_bytes, extra_codes=None):
        return {
            "label_rows": rows,
            "title_strip_room_names": (),
            "open_plan_section_names": (),
        }

    monkeypatch.setattr(
        runtime, "cursor_finish_scope_packet_from_pdf_bytes", fake_packet
    )
    handoffs = []
    skip = _cursor_rcp_skip_unique_bind(
        source_bytes=b"%PDF-1.4",
        proposed_room_label="WORK ZONE",
        target_page_id="2",
        section_handoffs_out=handoffs,
        room_polygon_pdf_pts=parent,
    )
    assert skip is True
    assert handoffs
    assert all(row.get("measurement_authorized") is False for row in handoffs)
    assert all(row.get("commercial_publishable") is False for row in handoffs)
    exclusive = _cursor_rcp_skip_unique_bind(
        source_bytes=b"%PDF-1.4",
        proposed_room_label="TEST ROOM",
        target_page_id="2",
        section_handoffs_out=[],
        room_polygon_pdf_pts=parent,
    )
    assert exclusive is False


def test_uniform_ceiling_uses_one_physical_footprint_across_repeated_patches(source):
    from dataclasses import replace
    evidence = rcp_set_evidence(source[0])
    reg = evidence.registered[2][0]
    # Model two same-specification RCP patches separated by a thin drafting
    # band. The caller supplies ONE physical room, not two named sections.
    first = next(r for r in reg.regions if r.material_code == "GRID" and r.ceiling_height_mm == 2400)
    left = replace(first, ring_pdf_pts=((100,100),(189.95,100),(189.95,240),(100,240)),
                   hole_rings_pdf_pts=())
    right = replace(first, ring_pdf_pts=((190.05,100),(280,100),(280,240),(190.05,240)),
                    hole_rings_pdf_pts=())
    split = replace(evidence, registered={2: (replace(reg, regions=(left,right)),)})
    a = assign_ceiling_to_footprint(split, target_page_no=2,
                                    room_polygon_pdf_pts=_on_plan(100,100,280,240),
                                    footprint_area_m2=7.9112)
    assert (a.status, a.reason) == ("RESOLVED", FOOTPRINT_SINGLE)
    assert len(a.parts) == 1
    assert a.parts[0].horizontal_area_m2 == 7.9112
    from shapely.geometry import Polygon
    assert Polygon(a.parts[0].polygon_pdf_pts).equals(Polygon(_on_plan(100,100,280,240)))


def test_uniform_ceiling_does_not_override_missing_coverage(source):
    from dataclasses import replace
    evidence = rcp_set_evidence(source[0])
    reg = evidence.registered[2][0]
    first = next(r for r in reg.regions if r.material_code == "GRID" and r.ceiling_height_mm == 2400)
    patch = replace(first, ring_pdf_pts=((100,100),(140,100),(140,240),(100,240)),
                    hole_rings_pdf_pts=())
    incomplete = replace(evidence, registered={2:(replace(reg, regions=(patch,)),)})
    a = assign_ceiling_to_footprint(incomplete, target_page_no=2,
                                    room_polygon_pdf_pts=_on_plan(100,100,280,240),
                                    footprint_area_m2=7.9112)
    assert a.status == "ABSTAINED"
    assert a.reason == "footprint_not_covered_by_rcp_ceiling"
