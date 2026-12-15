from types import SimpleNamespace as NS
from dataclasses import replace
import fitz
from pb_new_exterior_wall_preflight import SourceNativeOuterWallAttempt
import pb_geometry_exterior_checkpoint as checkpoint


def _attempt(**kw):
    return SourceNativeOuterWallAttempt("CANDIDATE", "native closed wall ring",
                                        ((0,0),(100,0),(100,80),(0,80)),
                                        (1,2,3,4), **kw)


def _dimension_result(witness="WITNESSED"):
    return NS(status="CANDIDATE", scale={"mm_per_pt":10},
              exterior_role_witness={"status":witness},
              perimeter_registration={"status":"REGISTERED"},
              reference_lines=(), to_dict=lambda:{"figures":[],
                  "exterior_role_witness":{"status":witness}})


def test_native_exterior_must_pass_before_rooms(monkeypatch):
    calls = []
    monkeypatch.setattr(checkpoint, "stage_for_page",
                        lambda *a, **k: calls.append(k) or _dimension_result())
    result = checkpoint.exterior_checkpoint(None, _attempt(), page_index=0,
                                             source_sha256="a"*64)
    assert result["status"] == "CANDIDATE"
    assert result["interior_tracing_allowed"]
    assert calls[0]["rings"] == ()
    assert calls[0]["outer_polygon"] == _attempt().polygon_pdf_pts
    assert not result["physical_exterior_authenticated"]


def test_failed_native_outer_walk_blocks_interior(monkeypatch):
    def fail(*a,**k):
        raise AssertionError("dimension stage cannot run on an invalid exterior")
    monkeypatch.setattr(checkpoint, "stage_for_page", fail)
    attempt = replace(_attempt(), status="ABSTAINED")
    assert not checkpoint.exterior_checkpoint(None, attempt, page_index=0,
                     source_sha256="a"*64)["interior_tracing_allowed"]


def test_partial_exterior_hash_alignment_blocks_interior(monkeypatch):
    monkeypatch.setattr(checkpoint,"stage_for_page",lambda *a,**k:_dimension_result("PARTIAL"))
    result = checkpoint.exterior_checkpoint(None,_attempt(),page_index=0,source_sha256="a"*64)
    assert result["status"] == "PARTIAL"
    assert not result["interior_tracing_allowed"]


def test_longer_porch_dimension_is_not_structural_wall_extent(monkeypatch):
    dims = _dimension_result()
    dims.to_dict = lambda: {"figures":[{"observation_id":"outdoor","value_mm":1100,
                          "endpoints":[[0,-20],[110,-20]]}],
                          "exterior_role_witness":{"status":"WITNESSED"}}
    monkeypatch.setattr(checkpoint,"stage_for_page",lambda *a,**k:dims)
    result = checkpoint.exterior_checkpoint(None,_attempt(),page_index=0,source_sha256="a"*64)
    assert result["endpoint_checked_extents"]["x"] == {
        "drawn_span_mm":1000,"endpoint_aligned_figures_mm":[],
        "longer_nonmatching_figures_mm":[1100]}


def test_original_page_exterior_markout_png():
    with fitz.open() as doc:
        page = doc.new_page(width=200,height=200)
        page.insert_text((10,10),"Native plan")
        png = checkpoint.render_exterior_checkpoint(page,{"polygon_pdf_pts":_attempt().polygon_pdf_pts})
        assert png.startswith(b"\x89PNG")


def test_hosted_native_window_plane_removes_projection_without_erasing_wall(monkeypatch):
    from shapely.geometry import Polygon
    import pb_shared_native_vector_inventory as inventory
    layer = "Enclosure_WallExternal"
    rows = [
        {"layer":layer, "fill":(0.,0.,0.), "rect":fitz.Rect(7,0,10,3)},
        {"layer":layer, "fill":(0.,0.,0.), "rect":fitz.Rect(7,7,10,10)},
        {"layer":layer, "fill":None, "rect":fitz.Rect(10,3,10,7),
         "items":[("l",fitz.Point(10,3),fitz.Point(10,7))]},
    ]
    monkeypatch.setattr(inventory, "shared_native_drawings", lambda page: rows)
    points = [(0,0),(10,0),(10,3),(11,3),(11,7),(10,7),(10,10),(0,10)]
    edge = {"start":[11,3],"end":[11,7],"length_mm":800}
    bridge = {"axis":"v","bounds_pdf_pts":[7,3,10,7],
              "left_host_path_id":0,"right_host_path_id":1,"marker_path_ids":[2]}
    corrected, receipts, unresolved = checkpoint._resolve_hosted_aperture_faces(
        None, points, [edge], {"windows":[bridge]})
    assert not unresolved
    assert receipts[0]["geometry_changed"]
    assert Polygon(corrected).equals(Polygon([(0,0),(10,0),(10,10),(0,10)]))
    # Original structural fill in the putative cut blocks the correction.
    rows.append({"layer":layer,"fill":(0.,0.,0.),"rect":fitz.Rect(10,4,11,6)})
    original, receipts, unresolved = checkpoint._resolve_hosted_aperture_faces(
        None, points, [edge], {"windows":[bridge]})
    assert not receipts and unresolved == [edge]
    assert Polygon(original).equals(Polygon(points))
    # The window receipt is insufficient without a native full-face marker.
    rows.pop()
    rows[2]["items"] = []
    original, receipts, unresolved = checkpoint._resolve_hosted_aperture_faces(
        None, points, [edge], {"windows":[bridge]})
    assert not receipts and unresolved == [edge]
