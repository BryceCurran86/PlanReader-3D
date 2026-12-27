"""A slit between two drawn lines inside a room is no wall; a pier is."""
import pytest

from pb_residential_room_cells import without_wall_slits

MM = 35.28


def ring(x, y, w_mm, d_mm):
    w, d = w_mm / MM, d_mm / MM
    return [[x, y], [x + w, y], [x + w, y + d], [x, y + d]]


def room(*holes):
    return {"display_name": "LIVING", "area_m2": 20.0, "polygon_pdf_pts": ring(0, 0, 5000, 4000), "interior_hole_rings_pdf_pts": list(holes)}


def test_a_slit_goes_and_its_floor_comes_back():
    [r] = without_wall_slits([room(ring(30, 30, 20, 250))], mm_per_pt=MM)
    assert r["interior_hole_rings_pdf_pts"] == [] and r["area_m2"] == pytest.approx(20.005, abs=0.001)


def test_a_pier_and_a_thin_wall_stay():
    keep = [ring(30, 30, 350, 350), ring(60, 60, 70, 900)]
    assert without_wall_slits([room(*keep)], mm_per_pt=MM) == [room(*keep)]
