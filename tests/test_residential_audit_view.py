"""What is lit up on the drawing is the shape that was measured, in the right place on turned sheets too."""
import fitz
import pytest

from pb_residential_audit_view import audit_items, draw_item

ROOM = [[100, 100], [200, 100], [200, 180], [100, 180], [100, 100]]
PAGE = {
    "mm_per_pt": 50.0, "regions": [{"region_id": "r1", "area_m2": 20.0, "polygon_pdf_pts": ROOM, "interior_hole_rings_pdf_pts": []}],
    "exterior_wall_envelope": {"perimeter_m": 18.0, "outer_ring_pdf_pts": [[100, 100], [150, 100], [200, 100], [200, 180], [100, 180]]},
    "residential_review": {"unified_nine_trade_takeoff": {
        "measurements": {
            "floor_measurements": [{"region_id": "r1", "display_name": "BED 1", "finished_installation_area_m2": 20.2}, {"region_id": "gone"}],
            "ceiling_measurements": [{"region_id": "r1", "display_name": "BED 1", "measured_ceiling_area_m2": 20.0, "ceiling_profile": "flat"}],
            "wall_measurements": {"rooms": [{"region_id": "r1", "display_name": "BED 1", "net_wall_area_m2": 44.0, "wall_perimeter_m": 18.0,
                                             "wall_height_m": 2.7, "deducted_opening_ids": ["w1"]}]}},
        "openings": [{"opening_id": "w1", "opening_category": "window", "label": "W01", "bounds_pdf_pts": [120, 98, 150, 102],
                      "takeoff_width_mm": 1500, "opening_height_mm": None}, {"opening_id": "w2"}]}}}


def test_every_measured_thing_with_a_place_is_listed_with_its_figure():
    found = {i["id"]: i for i in audit_items(PAGE)}
    assert found["Floors:r1"]["measured"] == "20.20 m²" and found["Ceilings:r1"]["measured"] == "20.00 m²"
    assert found["Walls inside rooms:r1"]["measured"] == "44.00 m²" and found["Outside wall:all"]["measured"] == "18.00 m"
    assert [found[f"Outside wall:{n}"]["measured"] for n in (1, 2, 3, 4)] == ["5.00 m", "4.00 m", "5.00 m", "4.00 m"]
    assert found["Doors and windows:w1"]["name"] == "Window W01" and "height not read" in found["Doors and windows:w1"]["measured"]
    assert len(found) == 9
    assert audit_items({}) == []


@pytest.mark.parametrize("turn", [0, 90, 180, 270])
def test_only_the_picked_item_is_lit_up(turn):
    with fitz.open() as doc:
        page = doc.new_page(width=400, height=300)
        page.set_rotation(turn)
        item = next(i for i in audit_items(PAGE) if i["id"] == "Floors:r1")
        picture = fitz.Pixmap(draw_item(page, item, close_up=False))
        zoom = picture.width / page.rect.width

        def seen(x, y):
            at = fitz.Point(x, y) * page.rotation_matrix
            return picture.pixel(int(at.x * zoom), int(at.y * zoom))

        assert seen(150, 140) != (255, 255, 255) and seen(300, 250) == (255, 255, 255) and seen(90, 90) == (255, 255, 255)
        near = fitz.Pixmap(draw_item(page, item))
        assert near.width / near.height != pytest.approx(picture.width / picture.height, abs=0.01)
