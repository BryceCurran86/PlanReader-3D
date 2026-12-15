"""Review display must show unverified source geometry without editing PDF."""
from io import BytesIO
import fitz
from PIL import Image
from pb_source_spatial_candidate_overlay import render_unverified_enclosures


def _record(path, polygon):
    return {
        "kind": "unverified_enclosed_candidate",
        "bounding_native_path_ids": [path],
        "polygon_pdf_pts": polygon,
        "status": "abstained",
        "measurement_authorized": False,
    }


def test_source_held_review_polygons_render_in_distinct_colours():
    doc = fitz.open()
    page = doc.new_page(width=300, height=200)
    initial_drawings = page.get_drawings()
    report = {"regions": [
        _record(7, [(20, 20), (120, 20), (120, 100), (20, 100)]),
        _record(8, [(170, 20), (270, 20), (270, 100), (170, 100)]),
    ]}
    payload = render_unverified_enclosures(page, report)
    assert payload and payload.startswith(bytes([137, 80, 78, 71]))
    image = Image.open(BytesIO(payload)).convert("RGB")
    assert image.getpixel((65, 50)) != image.getpixel((215, 50))
    assert image.getpixel((65, 50)) != (255, 255, 255)
    assert page.get_drawings() == initial_drawings


def test_unowned_and_unverified_non_candidate_geometry_not_drawn():
    doc = fitz.open()
    page = doc.new_page(width=300, height=200)
    unowned = _record(None, [(20, 20), (120, 20), (120, 100), (20, 100)])
    unowned["bounding_native_path_ids"] = []
    assert render_unverified_enclosures(page, {"regions": [unowned]}) is None
    assert render_unverified_enclosures(page, {"regions": [
        {"kind": "interior_enclosed_room", "bounding_native_path_ids": [1]}
    ]}) is None
    page.set_rotation(90)
    assert render_unverified_enclosures(page, {"regions": [_record(1, [(0, 0), (10, 0), (10, 10)])]}) is None


def test_hole_ring_not_filled_and_child_candidate_not_erased():
    with fitz.open() as doc:
        page = doc.new_page(width=300, height=200)
        parent = _record(7, [(20,20),(180,20),(180,160),(20,160)])
        parent["interior_hole_rings_pdf_pts"] = [[(60,60),(140,60),(140,120),(60,120)]]
        # At 1.5x, pixels (150,135) correspond to native (100,90).
        # Outside the hole is filled; the centre remains original white.
        image = Image.open(BytesIO(render_unverified_enclosures(page, {"regions":[parent]}))).convert("RGB")
        assert image.getpixel((150,135)) == (255,255,255)
        assert image.getpixel((45,45)) != (255,255,255)
        assert image.getpixel((90,135)) != (255,255,255)  # outlined hole edge
        child = _record(8, [(80,75),(120,75),(120,105),(80,105)])
        for regions in ([parent,child],[child,parent]):
            nested = Image.open(BytesIO(render_unverified_enclosures(page, {"regions":regions}))).convert("RGB")
            assert nested.getpixel((150,135)) != (255,255,255)
            assert nested.getpixel((105,135)) == (255,255,255)


def test_unresolved_canonical_space_drawn_outline_only_never_filled():
    with fitz.open() as doc:
        page = doc.new_page(width=300, height=200)
        row = _record(7, [(20,20),(120,20),(120,100),(20,100)])
        row.update(kind="unresolved_space_candidate",region_id="canonical-room-1",
                   bounding_native_path_ids=[],commercial_publishable=False,
                   physical_space_authenticated=False)
        # Only explicitly accounted canonical unresolved spaces get an outline.
        assert render_unverified_enclosures(page, {"regions":[row]}) is None
        report = {"canonical_trace_model_id":"canonical-review","regions":[row]}
        image = Image.open(BytesIO(render_unverified_enclosures(page,report))).convert("RGB")
        assert image.getpixel((90,90)) == (255,255,255)
        assert image.getpixel((30,90)) != (255,255,255)
        row["commercial_publishable"] = True
        assert render_unverified_enclosures(page,report) is None


def test_invalid_hole_coordinates_cannot_fall_back_to_gross_fill():
    with fitz.open() as doc:
        page = doc.new_page(width=300,height=200)
        row = _record(7, [(20,20),(120,20),(120,100),(20,100)])
        row["interior_hole_rings_pdf_pts"] = [[(30,30),(40,float("nan")),(50,50)]]
        assert render_unverified_enclosures(page, {"regions":[row]}) is None
