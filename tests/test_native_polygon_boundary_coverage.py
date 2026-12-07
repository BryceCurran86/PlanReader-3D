import fitz
from pb_source_native_tiled_room_face_authority import native_polygon_boundary_coverage


def test_full_native_rectangle_and_split_face():
    points=((0,0),(10,0),(10,8),(0,8))
    paths=[{"items":[("re",fitz.Rect(0,0,10,8),1)]}]
    assert native_polygon_boundary_coverage(points,paths,(0,))
    lines=[((0,0),(5,0)),((5,0),(10,0)),((10,0),(10,8)),((10,8),(0,8)),((0,8),(0,0))]
    paths=[{"items":[("l",fitz.Point(*a),fitz.Point(*b))]} for a,b in lines]
    assert native_polygon_boundary_coverage(points,paths,tuple(range(5)))
    assert not native_polygon_boundary_coverage(points,paths,(0,2,3,4))


def test_transverse_crossing_and_foreign_path_do_not_close_face():
    points=((0,0),(10,0),(10,8),(0,8))
    paths=[{"items":[("re",fitz.Rect(0,0,10,8),1)]}]
    assert not native_polygon_boundary_coverage(points,paths,(1,))
    paths=[{"items":[("l",fitz.Point(5,-5),fitz.Point(5,15))]}]
    assert not native_polygon_boundary_coverage(points,paths,(0,))
