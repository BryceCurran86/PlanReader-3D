"""Synthetic regression fixtures, not original drawing acceptance."""
from dataclasses import replace
from types import SimpleNamespace
import pytest
from shapely.geometry import box, Polygon, LineString
from pb_dimension_corrected_geometry_authority import CorrectedGeometryReceipt, _SEAL
from pb_live_floor_installation_costing import (
    _reconcile_corrected_doorways,
    authenticate_original_doorway_transitions,
)
from pb_cursor_flooring_allowance_boundary_shadow import derive_flooring_installation_coverage


def ring(x0,y0,x1,y1):
    return tuple(box(x0,y0,x1,y1).exterior.coords)


def fixture(delta=2.0, reverse=False):
    receipt=CorrectedGeometryReceipt(
        record_id="correction",scope=("doc","rev","sha","snap","1","scope"),
        face_receipt_ids=("face",),dimension_ids=("dim",),
        original_room_ids=("L","R"),original_opening_frame_ids=("frame",),
        wall_positions_mm=(("wall",(49+delta,71+delta)),),
        room_polygons_mm=(),opening_origins_pt=(),mm_per_pt=1.,
        room_edge_owners=(),wall_translations_mm=(("wall",delta),),
        original_room_polygons_mm=(),
        opening_plan_frames=(("physical",("wall",),
            (60+delta,70 if reverse else 50),
            (0,-1 if reverse else 1),0.,20.),),_seal=_SEAL)
    door={"opening_id":"door","finish_ids":("L","R"),
          "aperture_ring_pdf_pts":ring(49,50,71,70),
          "closed_leaf_line_pdf_pts":((56,50),(56,70)),
          "source_evidence_ids":("leaf","frame")}
    openings=(SimpleNamespace(canonical_opening_id="door",physical_opening_id="physical"),)
    faces={"L":ring(21,21,49+delta,99),"R":ring(71+delta,21,99,99)}
    return receipt,door,openings,faces


@pytest.mark.parametrize("delta,reverse",[(2.,False),(-2.,False),(0.,False),(2.,True)])
def test_corrected_door_preserves_width_and_offcentre_leaf(delta,reverse):
    c,d,o,f=fixture(delta,reverse)
    rows,why=_reconcile_corrected_doorways(c,(d,),o,f)
    assert rows is not None,why
    row=rows[0]
    assert Polygon(row["aperture_ring_pdf_pts"]).bounds==(49+delta,50,71+delta,70)
    assert row["closed_leaf_line_pdf_pts"]==((56+delta,50),(56+delta,70))
    assert LineString(row["closed_leaf_line_pdf_pts"]).length==20
    assert row["original_closed_leaf_line_pdf_pts"]==d["closed_leaf_line_pdf_pts"]
    assert row["source_evidence_ids"]==("leaf","frame","correction")
    assert d["closed_leaf_line_pdf_pts"]==((56,50),(56,70))


def test_corrected_door_feeds_historical_allowance_engine():
    c,d,o,f=fixture()
    rows,why=_reconcile_corrected_doorways(c,(d,),o,f)
    assert rows is not None,why
    result=derive_flooring_installation_coverage(
        finished_face_rings_pdf_pts=tuple(f.values()),finish_ids=tuple(f),
        mm_per_pt=1.,allowed_installation_rings_pdf_pts=(ring(0,0,120,120),),
        closed_door_thresholds=rows)
    assert result["status"]=="CANDIDATE",result
    a,b=map(Polygon,result["flooring_rings_pdf_pts"])
    aperture=Polygon(rows[0]["aperture_ring_pdf_pts"])
    leaf=LineString(rows[0]["closed_leaf_line_pdf_pts"])
    assert a.intersection(b).area<1e-8
    assert a.union(b).buffer(1e-8).covers(aperture)
    assert a.boundary.intersection(b.boundary).buffer(1e-8).covers(leaf)


@pytest.mark.parametrize("case,reason",[
    ("missing_frame","corrected_door_frame_missing"),
    ("missing_host","corrected_door_host_missing"),
    ("conflicting_hosts","corrected_door_host_translation_conflict"),
    ("wrong_axis","corrected_door_axis_unresolved"),
    ("wrong_width","corrected_door_aperture_station_conflict"),
    ("wrong_owners","corrected_door_adjacent_finish_conflict"),
    ("leaf_outside","corrected_door_geometry_invalid"),
])
def test_corrected_door_rejects_conflicts(case,reason):
    c,d,o,f=fixture()
    if case=="missing_frame":
        c=replace(c,opening_plan_frames=())
    elif case=="missing_host":
        c=replace(c,wall_translations_mm=())
    elif case=="conflicting_hosts":
        c=replace(c,wall_translations_mm=(("wall",2.),("other",3.)),
                  wall_positions_mm=(("wall",(51,73)),("other",(51,73))),
                  opening_plan_frames=(("physical",("wall","other"),(62,50),(0,1),0,20),))
    elif case=="wrong_axis":
        c=replace(c,opening_plan_frames=(("physical",("wall",),(62,50),(.6,.8),0,20),))
    elif case=="wrong_width":
        c=replace(c,opening_plan_frames=(("physical",("wall",),(62,50),(0,1),0,19),))
    elif case=="wrong_owners":
        f={"L":f["L"],"unrelated":f["R"]}
    elif case=="leaf_outside":
        d={**d,"closed_leaf_line_pdf_pts":((40,50),(40,70))}
    rows,why=_reconcile_corrected_doorways(c,(d,),o,f)
    assert rows is None
    assert why==reason


def test_original_paint_cannot_prove_a_stale_seam_after_wall_moves():
    c,d,o,f=fixture()
    rows,why=_reconcile_corrected_doorways(c,(d,),o,f)
    assert rows is not None,why
    old_left=box(0,0,56,120)
    old_right=box(56,0,120,120)
    owned={"L":(1,old_left,"tiles"),"R":(2,old_right,"vinyl")}
    assert authenticate_original_doorway_transitions(rows,owned,old_left.union(old_right)) is not None


def test_native_seam_must_cover_entire_corrected_aperture():
    c,d,o,f=fixture()
    rows,why=_reconcile_corrected_doorways(c,(d,),o,f)
    assert rows is not None,why
    left=box(0,0,58,120)
    right=box(58,0,120,120)
    owned={"L":(1,left,"tiles"),"R":(2,right,"vinyl")}
    assert authenticate_original_doorway_transitions(rows,owned,left.union(right)) is None
    assert authenticate_original_doorway_transitions(rows,owned,left.union(right).difference(box(60,55,61,56))) is not None
