from types import SimpleNamespace as NS
from shapely.geometry import box
from pb_migration_contracts import EvidenceResolutionStatus as Status
from pb_geometry_shared_room_recovery import group_scoped_native_sections, review_hash_polygons

def ring(key,x,status=Status.CANDIDATE):
    return NS(record_id=key,source_sha256="a"*64,page_index=0,
        polygon_pdf_pts=((x,0),(x+10,0),(x+10,10),(x,10)),
        interior_hole_rings_pdf_pts=(),hole_count=0,
        edge_owner_ids=(("wall",),)*4,status=status,reason_codes=())

def words(x,block):
    return [(x+1,1,x+3,2,"LIVING",block,0,0),
            (x+5,4,x+8,5,"KIT",block,1,0)]

def test_repeated_native_labels_are_scoped_per_dwelling():
    a,b=ring("a",0),ring("b",20)
    accepted,pending=group_scoped_native_sections([a,b],words(0,0)+words(20,1),
        box(-1,-1,31,11),source_sha256="a"*64,page_index=0)
    assert len(accepted)==2 and not pending
    assert all(set(r["section_labels"])=={"LIVING","KIT"} for r in accepted)
    assert all(r["physical_room_count"]==1 and not r["invented_partition"] for r in accepted)

def test_unresolved_shared_perimeter_is_never_promoted():
    a=ring("a",0,Status.ABSTAINED)
    accepted,pending=group_scoped_native_sections([a],words(0,0),
        box(-1,-1,31,11),source_sha256="a"*64,page_index=0)
    assert not accepted and pending[0]["physical_room_count"] is None

def test_hash_status_without_polygon_is_not_a_closure():
    a,b,c=ring("a",0),ring("b",20,Status.ABSTAINED),ring("c",40)
    rows=[dict(ring_record_id=r.record_id,room_names=[],status="REFERENCE_CLOSED",
          reference_polygon_pdf_pts=points,referenced_perimeter_fraction=1)
          for r,points in [(a,a.polygon_pdf_pts),(b,b.polygon_pdf_pts),(c,None)]]
    out=review_hash_polygons({"rings":rows},[a,b,c])
    assert out["counts"]=={"hash_polygon_native_candidate":1,
        "hash_polygon_native_room_unresolved":1,"reference_closed_without_valid_polygon":1}
    assert not any(r["independent_room_closure_proven"] for r in out["records"])
