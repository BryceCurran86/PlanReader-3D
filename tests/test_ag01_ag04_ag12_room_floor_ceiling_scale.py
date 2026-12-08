"""Regression tests for AG01 (room-to-floor), AG04 (RCP heights/materials), AG12 (floor/ceiling scale)."""
from __future__ import annotations

from dataclasses import replace
from pathlib import Path
from types import SimpleNamespace

import pytest
from shapely.geometry import Polygon

from pb_geometry_takeoff_model import AuthorityStatus, MeasurementAuthorityType
from pb_live_canonical_floor_surface import (
    LiveCanonicalFloorSurfaceComposition,
    _valid_metric_area_quantity,
    enrich_live_canonical_floor_metric_areas,
)
from pb_live_ceiling_area_quantity_publication import publish_live_ceiling_area_quantities
from pb_live_floor_area_quantity_publication import (
    publish_live_canonical_room_area_quantities,
    publish_live_floor_area_quantities,
)
from pb_migration_contracts import EvidenceResolutionStatus
from pb_source_rcp_closed_ceiling_region_producer import (
    _marks_in,
    defined_codes,
    drawing_scale,
)
from pb_source_rcp_height_material_evidence import _height_mm
from tests.test_live_floor_area_quantity_publication_integrity import (
    _claim_with,
    _claim_with_canonical_room,
    _source_area,
)
from tests.test_live_floor_finish_area_source_closed_export import _floor
from tools.audit_no_job_specific_shared_rules import audit_shared_source


def test_ag01_floor_to_dict_includes_metric_viewport_and_rejects_incomplete_geometry():
    floor = replace(_floor(), metric_viewport_id="derived_vp")
    assert floor.to_dict()["metric_viewport_id"] == "derived_vp"

    incomplete = replace(floor, geometry_complete=False)
    entity = SimpleNamespace(
        status=EvidenceResolutionStatus.CORROBORATED,
        candidate_entity_id="source-room-1",
        evidence_ids=(floor.source_room_face_record_id,),
        metadata={},
    )
    assert _valid_metric_area_quantity(incomplete, _source_area(), source_room_entity=entity) is False

    # Floor with geometry_complete=False must not publish FIRM floor_area
    claim = replace(_claim_with(_source_area()), canonical_floors=(incomplete,))
    assert publish_live_floor_area_quantities(claim) == ()


def test_ag01_multiple_bridge_entities_for_same_room_face_raise_conflict():
    from pb_source_room_area_bridge import SourceRoomAreaBridgeResult
    floor = replace(_floor(), metric_viewport_id="vp-1")
    comp = LiveCanonicalFloorSurfaceComposition(
        status=EvidenceResolutionStatus.CORROBORATED,
        reason_codes=("ok",),
        floors=(floor,),
        source_pages=(1,),
    )
    ent1 = SimpleNamespace(candidate_entity_id="r1", evidence_ids=(floor.source_room_face_record_id,))
    ent2 = SimpleNamespace(candidate_entity_id="r2", evidence_ids=(floor.source_room_face_record_id,))
    bridge = object.__new__(SourceRoomAreaBridgeResult)
    bridge.__dict__.update(entities=(ent1, ent2), quantities=())
    res = enrich_live_canonical_floor_metric_areas(comp, bridge)
    assert res.status is EvidenceResolutionStatus.CONFLICT
    assert res.floors[0].metric_area_m2 is None
    assert res.floors[0].metric_viewport_id is None


def test_ag12_canonical_room_reissue_does_not_leak_unverified_pdf_scaled_metadata():
    source = replace(
        _source_area(),
        authority=MeasurementAuthorityType.PDF_SCALED.value,
        metadata={
            **_source_area().metadata,
            "resolved_scale_id": "forged-scale",
            "scale_status": "resolved",
            "scale_conflicts": (),
            "scale_fingerprint": "forged-fp",
        },
    )
    floor = replace(_floor(), metric_area_authority=MeasurementAuthorityType.PDF_SCALED.value)
    claim = replace(_claim_with_canonical_room(source), canonical_floors=(floor,))
    floor_qs = publish_live_floor_area_quantities(claim)
    assert len(floor_qs) == 1
    for forbidden in ("resolved_scale_id", "scale_status", "scale_conflicts", "scale_fingerprint"):
        assert forbidden not in floor_qs[0].metadata
    room_qs = publish_live_canonical_room_area_quantities(claim)
    assert len(room_qs) == 1
    for forbidden in ("resolved_scale_id", "scale_status", "scale_conflicts", "scale_fingerprint"):
        assert forbidden not in room_qs[0].metadata

    # Room with geometry_complete=False must not publish canonical room_area
    bad_room = replace(claim.canonical_rooms[0], geometry_complete=False)
    assert publish_live_canonical_room_area_quantities(replace(claim, canonical_rooms=(bad_room,))) == ()


def test_ag12_ceiling_pdf_scaled_rejects_padded_scale_id():
    from tests.test_live_ceiling_area_quantity_publication import _ceiling, _result
    padded = _ceiling(
        authority=MeasurementAuthorityType.PDF_SCALED.value,
        physical_scale_record_id="  physical-scale-1 ",
        figured_dimension_ids=(),
    )
    assert publish_live_ceiling_area_quantities(_result(ceiling=padded)) == ()


def test_ag04_rcp_height_parses_metres_commas_and_prefixes_and_rejects_out_of_range():
    assert _height_mm("2700") == 2700
    assert _height_mm("2,700mm") == 2700
    assert _height_mm("2.7m") == 2700
    assert _height_mm("2.75m") == 2750
    assert _height_mm("CH 3000") == 3000
    assert _height_mm("2400 AFFL") == 2400
    assert _height_mm("900mm") is None
    assert _height_mm("8.5m") is None


def test_ag04_ag12_rcp_closed_producer_rejects_slope_ratios_conflicting_legends_and_ambiguous_heights():
    # FALL 1:100 must NOT pollute sheet drawing scale 1:50
    words_scale = (
        (10, 10, 40, 20, "FALL", 0, 0, 0),
        (42, 10, 70, 20, "1:100", 0, 0, 1),
        (10, 80, 40, 90, "SCALE", 1, 0, 0),
        (42, 80, 70, 90, "1:50", 1, 0, 1),
    )
    assert drawing_scale(words_scale) == 50

    # Conflicting legend definitions for the same code must fail closed (never first-writer-wins)
    words_legend = (
        (10, 10, 60, 20, "LEGEND", 0, 0, 0),
        (10, 25, 30, 35, "FPB", 0, 1, 0),
        (35, 25, 90, 35, "FLUSH", 0, 1, 1),
        (95, 25, 160, 35, "PLASTERBOARD", 0, 1, 2),
        (10, 40, 30, 50, "FPB", 0, 2, 0),
        (35, 40, 90, 50, "ACOUSTIC", 0, 2, 1),
        (95, 40, 160, 50, "GRID", 0, 2, 2),
        (10, 55, 30, 65, "CL01", 0, 3, 0),
        (35, 55, 90, 65, "SUSPENDED", 0, 3, 1),
        (95, 55, 160, 65, "CEILING", 0, 3, 2),
    )
    codes = defined_codes(words_legend)
    assert "FPB" not in codes
    assert codes["CL01"] == "SUSPENDED CEILING"

    # Metre height parsing and order-invariant competing-code abstention in _marks_in
    poly = Polygon([(0, 0), (200, 0), (200, 200), (0, 200)])
    # Single code + metre height
    w_ok = (
        (50, 50, 70, 60, "FPB", 0, 0, 0),
        (50, 65, 70, 75, "2.7m", 0, 1, 0),
    )
    marks = _marks_in(poly, w_ok, {"FPB": "FLUSH PLASTERBOARD"})
    assert len(marks) == 1 and marks[0].height_mm == pytest.approx(2700.0)

    # Two codes competing for the same single height -> both abstain deterministically
    w_ambig = (
        (50, 50, 70, 60, "FPB", 0, 0, 0),
        (52, 52, 72, 62, "GRID", 0, 1, 0),
        (51, 66, 71, 76, "2700", 0, 2, 0),
    )
    assert _marks_in(poly, w_ambig, {"FPB": "FLUSH PLASTERBOARD", "GRID": "CEILING GRID"}) == []


def test_ag01_ag04_ag12_modules_pass_zero_job_specific_audit():
    root = Path(__file__).resolve().parents[1]
    for name in (
        "pb_live_canonical_floor_surface.py",
        "pb_live_floor_area_quantity_publication.py",
        "pb_live_floor_area_scale_provenance.py",
        "pb_live_ceiling_area_quantity_publication.py",
        "pb_source_rcp_height_material_evidence.py",
        "pb_source_rcp_closed_ceiling_region_producer.py",
    ):
        assert audit_shared_source((root / name).read_text(encoding="utf-8"), filename=name) == ()
