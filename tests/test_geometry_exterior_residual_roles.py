from copy import deepcopy
from types import SimpleNamespace
import fitz
import pb_shared_native_vector_inventory as inventory
from pb_geometry_exterior_residual_roles import review_exterior_band_roles


def fixture(monkeypatch):
    rows=[dict(items=[("l",fitz.Point(100,y),fitz.Point(300,y))],
               color=(0,0,0),fill=None,width=.24,layer="") for y in range(100,150,10)]
    words=[(x,101,x+8,108,t,0,0,i) for i,(x,t) in enumerate(
        zip((105,130,160,190,260),("REV","DATE","DRN","DESCRIPTION","APPR")))]
    words += [(128,y+1,140,y+8,"1.2.2026",i+1,0,0) for i,y in enumerate((110,120))]
    page=SimpleNamespace(rotation_matrix=fitz.Matrix(1,1),get_text=lambda _:words)
    monkeypatch.setattr(inventory,"shared_native_drawings",lambda _:rows)
    report=dict(review_only_polygon_pdf_pts=[(0,0),(80,0),(80,80),(0,80)],
                outside_band_reviews=[dict(band_index=i,native_path_ids=[i,i+1],
                    bounds_pdf_pts=[100,y,300,y+10],disposition="unresolved_veto")
                    for i,y in enumerate(range(100,140,10))])
    return page,rows,words,report


def test_revision_grid_retained_but_role_reclassified(monkeypatch):
    page,rows,words,report=fixture(monkeypatch)
    before=deepcopy(report)
    result=review_exterior_band_roles(page,report)
    assert result["source_proven_annotation_count"]==4
    assert result["remaining_structural_review_count"]==0
    assert not result["native_geometry_changed"] and not result["acceptance_gate_changed"]
    assert report==before
    assert all(r["native_path_ids"]==report["outside_band_reviews"][i]["native_path_ids"]
               for i,r in enumerate(result["records"]))


def test_missing_header_or_dates_or_real_wall_preserves_entire_grid(monkeypatch):
    page,rows,words,report=fixture(monkeypatch)
    for mutation in ("header","dates","wall","layer","contact"):
        p,r,w,receipt=fixture(monkeypatch)
        if mutation=="header": w.pop(0)
        elif mutation=="dates": del w[5:]
        elif mutation=="wall": r[2]["fill"]=(0,0,0)
        elif mutation=="layer": r[2]["layer"]="Enclosure_WallExternal"
        else: receipt["review_only_polygon_pdf_pts"]=[(0,0),(200,0),(200,115),(0,115)]
        result=review_exterior_band_roles(p,receipt)
        assert result["source_proven_annotation_count"]==0,mutation
        assert result["remaining_structural_review_count"]==4


def test_screen_panel_rail_owners_keep_kerb_and_column_paths():
    from shapely.geometry import box
    from pb_geometry_exterior_residual_roles import review_screen_panel_rails
    def line(a,b,**kw):
        return dict({"items":[("l",fitz.Point(*a),fitz.Point(*b))],
                     "color":(0,0,0),"fill":None,"layer":""},**kw)
    rows=[line((x,20),(x,80)) for x in (100,100,101,102,103,103)]
    rows.extend([line((106,0),(106,120)),line((100,18),(103,18))])
    words=[(92,45,98,55,"SES",1,0,0)]
    bands=[dict(band_index=0,native_path_ids=list(range(8)))]
    def run(outer=box(0,0,80,100),tags=words,codes={"SES"}):
        return review_screen_panel_rails(rows,tags,bands,outer,codes,set())
    result=run()
    assert len(result)==1 and result[0]["native_path_ids"]==list(range(6))
    assert not result[0]["geometry_removed"]
    assert not run(tags=[]) and not run(codes=set())
    assert not run(outer=box(0,0,102,100))
    rows[0]["layer"]="Enclosure_WallExternal"
    assert not run()
