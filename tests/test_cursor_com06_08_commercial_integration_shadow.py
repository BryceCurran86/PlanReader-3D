"""COM06/07/08 Cursor commercial integration — never FIRM."""
from __future__ import annotations

from types import SimpleNamespace

from pb_cursor_com06_08_commercial_integration_shadow import (
    build_com06_08_commercial_integration_packet,
)
from pb_cursor_feature_ceiling_commercial_integration_shadow import (
    integrate_feature_ceiling_measurement_for_commercial,
)
from pb_cursor_flooring_allowance_boundary_shadow import (
    OWNER_FLOORING_ALLOWANCE_MM,
    verify_flooring_allowance_boundaries,
)
from pb_cursor_missing_measurement_recovery_shadow import (
    recover_missing_measurements_for_commercial,
)
from pb_universal_ceiling_feature_measurement import CeilingFeatureKind, CeilingFeatureSpec


def test_com06_feature_ceiling_connects_without_firm():
    packet = integrate_feature_ceiling_measurement_for_commercial(
        host_ceiling_id="host-ceil-1",
        source_sha256="a" * 64,
        revision_id="rev-1",
        host_gross_area_m2=20.0,
        features=(
            CeilingFeatureSpec(
                feature_id="bh-1",
                kind=CeilingFeatureKind.BULKHEAD,
                horizontal_area_m2=2.0,
                exposed_perimeter_m=8.0,
                vertical_drop_or_depth_m=0.3,
                evidence_ids=("e1",),
            ),
        ),
    )
    assert packet["status"] == "CANDIDATE"
    assert packet["measurement_authorized"] is False
    assert packet["commercial_publishable"] is False
    assert packet["feature_receipt"]["host_net_area_m2"] == 18.0
    assert packet["connected_quantity_authority"] is False


def test_com07_verifies_11mm_outward_allowance_and_door_meeting():
    def ring(x0,y0,x1,y1):
        return ((x0,y0),(x1,y0),(x1,y1),(x0,y1),(x0,y0))
    # Two independent finished-face rooms, separated by wall thickness,
    # with flooring extended outwards by 11 mm and meeting in the doorway.
    refs=(ring(11.,11.,39.,89.),ring(61.,11.,89.,89.))
    floors=(ring(0.,0.,50.,100.),ring(50.,0.,100.,100.))
    kw=dict(finished_face_rings_pdf_pts=refs, flooring_rings_pdf_pts=floors,
            finish_ids=("vinyl","tile"), shared_doorway_boxes_pdf_pts=((39.,40.,61.,60.),),
            structural_inside_face_rings_pdf_pts=(ring(0.,0.,100.,100.),),mm_per_pt=1.)
    ok=verify_flooring_allowance_boundaries(**kw)
    assert ok["status"]=="CANDIDATE" and not ok["measurement_authorized"],ok
    assert ok["meeting_rows"][0]["status"]=="CANDIDATE"
    assert OWNER_FLOORING_ALLOWANCE_MM==11.
    assert verify_flooring_allowance_boundaries(**{**kw,"mm_per_pt":None})["status"]=="ABSTAINED"
    assert verify_flooring_allowance_boundaries(**{**kw,"allowance_mm":10.})["status"]=="ABSTAINED"
    assert verify_flooring_allowance_boundaries(**{**kw,"flooring_rings_pdf_pts":()})["reason"]=="independent_flooring_coverage_unavailable"
    assert verify_flooring_allowance_boundaries(**{**kw,"flooring_rings_pdf_pts":refs})["status"]=="ABSTAINED"
    assert verify_flooring_allowance_boundaries(**{**kw,"flooring_rings_pdf_pts":(ring(1.,0.,50.,100.),floors[1])})["status"]=="ABSTAINED"
    assert verify_flooring_allowance_boundaries(**{**kw,"flooring_rings_pdf_pts":(ring(0.,0.,49.,100.),floors[1])})["status"]=="ABSTAINED"
    assert verify_flooring_allowance_boundaries(**{**kw,"flooring_rings_pdf_pts":(ring(0.,0.,51.,100.),floors[1])})["status"]=="ABSTAINED"


def test_com08_packages_recoverable_drawn_openings_and_chain_rooms():
    drawn = (
        SimpleNamespace(
            status="resolved",
            label="870",
            reason="one_drawn_door_gap_of_the_printed_width",
            opening_box=(10.0, 10.0, 40.0, 20.0),
        ),
        SimpleNamespace(
            status="abstained",
            label="870 CSD",
            reason="no_drawn_door_gap_of_the_printed_width",
            opening_box=None,
        ),
    )
    packet = recover_missing_measurements_for_commercial(
        source_sha256="b" * 64,
        page_index=2,
        drawn_openings=drawn,
        existing_opening_boxes_pdf_pts=(),
        chain_room_rows=(
            {
                "physical_room_id": "room-garage",
                "location": "GARAGE",
                "printed_width_mm": 6000,
                "printed_depth_mm": 6580,
                "plan_area_m2": 39.48,
            },
        ),
        existing_room_ids=(),
    )
    assert packet["status"] == "CANDIDATE"
    assert packet["recoverable_opening_count"] == 1
    assert packet["unresolved_opening_count"] == 1
    assert packet["recoverable_room_count"] == 1
    assert packet["commercial_publishable"] is False
    assert packet["invents_openings"] is False


def test_com06_08_packet_aggregates_lanes():
    packet = build_com06_08_commercial_integration_packet(
        source_sha256="c" * 64,
        page_index=0,
        revision_id="rev",
        host_ceiling_id="host",
        host_gross_area_m2=10.0,
        ceiling_features=(
            {
                "feature_id": "sky-1",
                "kind": "SKYLIGHT",
                "horizontal_area_m2": 1.0,
                "exposed_perimeter_m": 4.0,
                "vertical_drop_or_depth_m": 0.5,
                "evidence_ids": ("e",),
            },
        ),
        finished_face_rings_pdf_pts=(
            ((0.0, 0.0), (10.0, 0.0), (10.0, 10.0), (0.0, 10.0), (0.0, 0.0)),
        ),
        mm_per_pt=1.0,
        drawn_openings=(),
    )
    assert packet["lane"] == "cursor_com06_08_commercial_integration"
    assert packet["measurement_authorized"] is False
    assert packet["commercial_publishable"] is False
    assert packet["COM06_feature_ceiling"]["status"] == "CANDIDATE"
    assert packet["cu_overlays"]["CU77"]["status"] == "CANDIDATE"
    assert packet["cu_overlays"]["CU67"]["allowance_mm"] == 11.0



def test_chain_publisher_connects_actual_original_room_recovery_once():
    from test_source_chain_bounded_room_shadow import sheet
    from pb_chain_room_ceiling_publication import publish_chain_room_ceilings
    result=publish_chain_room_ceilings(sheet(finishes=("TILES",)),project_id="p",workspace_id=1)
    review,=result.commercial_recovery_reviews
    assert review["recoverable_room_count"]==1
    assert review["recoverable_rooms"][0]["plan_area_m2"]==5.491
    ceiling,=[q for q in result.quantities if q.family=="ceiling_lining"]
    assert review["recoverable_rooms"][0]["physical_room_id"]==ceiling.input_entity_ids[0]
    assert len(result.customer_rows)==len(result.quantities)==2
    assert not review["commercial_publishable"]


def test_drawn_opening_publisher_connects_actual_detection_without_second_pass(monkeypatch):
    from test_source_chain_bounded_room_shadow import sheet
    import pb_drawn_opening_symbol_shadow as D
    from pb_drawn_opening_publication import publish_drawn_openings
    calls=[]
    def find(page):
        calls.append(1)
        return (D.DrawnOpening(D.CODED,"1210",(15.,15.,20.,20.),D.STATUS_RESOLVED,
                  "unique",1000.,1200.,opening_box=(10.,10.,40.,20.)),)
    monkeypatch.setattr(D,"find_drawn_openings",find)
    result=publish_drawn_openings(sheet(),project_id="p",workspace_id=1,page_indices=(0,))
    assert calls==[1]
    review,=result.commercial_recovery_reviews
    assert review["recoverable_opening_count"]==1
    assert len(result.quantities)==len(result.customer_rows)==1
    assert result.quantities[0].value==1.2
    kept=publish_drawn_openings(sheet(),project_id="p",workspace_id=1,page_indices=(0,),
                                existing_boxes={1:((10.,10.,40.,20.),)})
    assert not kept.quantities and kept.commercial_recovery_reviews[0]["recoverable_opening_count"]==0



def test_live_floor_allowance_audits_actual_sealed_coverage_without_expanding():
    from types import SimpleNamespace as NS
    from pb_live_section_floor_connection import review_sealed_floor_allowance
    ring=((0.,0.),(100.,0.),(100.,100.),(0.,100.))
    floor=NS(polygon_pdf_pts=ring,canonical_floor_id="floor",source_sha256="a"*64,page_id="1")
    quantity=NS(family="floor_finish_area",metadata={"section_polygon_pdf_pts":ring})
    result=review_sealed_floor_allowance(floor=floor,metric_id="scale",mm_per_pt=1.,quantities=(quantity,))
    assert result["status"]=="ABSTAINED"
    assert result["reason"]=="flooring_outward_allowance_unresolved"
    assert result["metric_receipt_id"]=="scale"
    assert result["closed_door_finish_meetings_authenticated"] is False
    assert quantity.metadata["section_polygon_pdf_pts"]==ring
    unknown=review_sealed_floor_allowance(floor=floor,metric_id="figures",mm_per_pt=None,quantities=(quantity,))
    assert unknown["reason"]=="independent_scale_mm_per_pt_unavailable"


def test_installation_geometry_uses_actual_offcentre_closed_leaf_and_fills_aperture():
    from pb_cursor_flooring_allowance_boundary_shadow import derive_flooring_installation_coverage
    from shapely.geometry import Polygon,box,LineString
    def ring(x0,y0,x1,y1):return tuple(box(x0,y0,x1,y1).exterior.coords)
    refs=(ring(11,11,39,89),ring(61,11,89,89))
    door=dict(opening_id="d",finish_ids=("a","b"),aperture_ring_pdf_pts=ring(39,40,61,60),
              closed_leaf_line_pdf_pts=((46,40),(46,60)),source_evidence_ids=("source-leaf","source-frame"))
    kw=dict(finished_face_rings_pdf_pts=refs,finish_ids=("a","b"),mm_per_pt=1.,
            allowed_installation_rings_pdf_pts=(ring(0,0,100,100),),closed_door_thresholds=(door,))
    result=derive_flooring_installation_coverage(**kw)
    assert result["status"]=="CANDIDATE",result
    a,b=map(Polygon,result["flooring_rings_pdf_pts"])
    assert a.intersection(b).area==0
    assert a.union(b).covers(box(39,40,61,60))
    aperture=box(39,40,61,60)
    assert a.boundary.intersection(b.boundary).intersection(aperture).difference(aperture.boundary).equals(LineString(((46,40),(46,60))))
    assert result["installed_area_m2"][0]>result["clear_area_m2"][0]
    assert not result["commercial_publishable"]
    assert derive_flooring_installation_coverage(**{**kw,"closed_door_thresholds":({**door,"source_evidence_ids":()},)})["status"]=="ABSTAINED"
    assert derive_flooring_installation_coverage(**{**kw,"allowed_installation_rings_pdf_pts":refs})["status"]=="ABSTAINED"


def test_installation_geometry_accepts_actual_flush_closed_leaf():
    from pb_cursor_flooring_allowance_boundary_shadow import derive_flooring_installation_coverage
    from shapely.geometry import Polygon,box,LineString
    def ring(x0,y0,x1,y1):return tuple(box(x0,y0,x1,y1).exterior.coords)
    refs=(ring(11,11,39,89),ring(61,11,89,89))
    aperture=box(39,40,61,60)
    door=dict(opening_id="d",finish_ids=("a","b"),aperture_ring_pdf_pts=tuple(aperture.exterior.coords),
              closed_leaf_line_pdf_pts=((39,40),(39,60)),source_evidence_ids=("source-leaf","source-frame"))
    result=derive_flooring_installation_coverage(finished_face_rings_pdf_pts=refs,finish_ids=("a","b"),mm_per_pt=1.,
            allowed_installation_rings_pdf_pts=(ring(0,0,100,100),),closed_door_thresholds=(door,))
    assert result["status"]=="CANDIDATE",result
    a,b=map(Polygon,result["flooring_rings_pdf_pts"])
    assert b.covers(aperture)
    assert a.intersection(aperture).area==0
    assert a.intersection(b).area==0
    assert a.boundary.intersection(b.boundary).covers(LineString(((39,40),(39,60))))
