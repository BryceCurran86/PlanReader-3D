import fitz
from types import SimpleNamespace
from shapely.geometry import Polygon
import pb_shared_native_vector_inventory as inventory
from pb_geometry_nested_entrance_rail_review import review_nested_entrance_rail


def test_nested_frame_with_dimension_rail_only_reclassifies_review(monkeypatch):
    def line(a,b):
        return dict(items=[("l",fitz.Point(*a),fitz.Point(*b))],rect=fitz.Rect(
            min(a[0],b[0]),min(a[1],b[1]),max(a[0],b[0]),max(a[1],b[1])),
            color=(0,0,0),fill=None,layer="")
    rows=[line((100,20),(100,60)),line((110,20),(110,60)),
          line((100,10),(110,20)),line((110,60),(100,70))]
    monkeypatch.setattr(inventory,"shared_native_drawings",lambda _:rows)
    report=dict(review_only_polygon_pdf_pts=[(0,0),(100,0),(100,20),
        (110,20),(110,60),(100,60),(100,100),(0,100)],
        framed_shopfront_assemblies=[dict(axis="v",bays=[dict(
            window_label="W01",entrance_label="D01",entrance_path_ids=[0],
            entrance_bounds_pdf_pts=[95,20,100,60])])])
    result=review_nested_entrance_rail(None,report)
    assert result is not None
    assert Polygon(result["polygon_pdf_pts"]).area==10000
    assert result["receipts"][0]["corrected_span_pdf_pts"]==[[100,20],[100,60]]
    assert result["source_outline_unchanged"] and not result["acceptance_gate_changed"]
    rows.pop()
    assert review_nested_entrance_rail(None,report) is None
    rows.append(line((110,60),(100,70)))
    rows.append(dict(rect=fitz.Rect(102,25,108,35),fill=(0,0,0),layer=""))
    assert review_nested_entrance_rail(None,report) is None
    rows.pop()
    wall=line((105,30),(105,50)); wall["layer"]="Enclosure_WallExternal";rows.append(wall)
    assert review_nested_entrance_rail(None,report) is None


def test_no_compound_entrance_leaves_other_plans_unchanged():
    assert review_nested_entrance_rail(None,{"review_only_polygon_pdf_pts":[(0,0),(10,0),(10,10),(0,10)]}) is None
