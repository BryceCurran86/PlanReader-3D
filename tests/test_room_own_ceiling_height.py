"""A room is lined to the ceiling height printed in it, and the rest of the storey to the storey's own."""
import pytest

from pb_residential_materials_measurements import compute_independent_residential_measurements
from pb_residential_room_ceiling_heights import printed_height_mm, room_ceiling_heights

MM = 35.2778


def room(rid, name, x0, x1, **more):
    return {"region_id": rid, "display_name": name, "role": "named_region", "holes_pdf_pts": [],
            "polygon_pdf_pts": [[x0, 20.0], [x1, 20.0], [x1, 120.0], [x0, 120.0]], "area_m2": (x1 - x0) * 100 * (MM / 1000) ** 2, **more}


def words(text, x, y, line=0):
    return [(x + 12 * n, y, x + 12 * n + 10, y + 6, t, 1, line, n) for n, t in enumerate(text.split())]


@pytest.mark.parametrize("text,mm", [("[CL 2310]", 2310), ("CH 2700", 2700), ("CH: 2.7m", 2700), ("2,550 CLG", 2550), ("CEILING HEIGHT 2400mm", 2400), ("C.H. 2.55", 2550)])
def test_a_ceiling_height_is_read(text, mm):
    assert printed_height_mm(text) == pytest.approx(mm)


@pytest.mark.parametrize("text", ["[CL 2200 - 2,400]", "[CL 2700 RAKED]", "FCL 2700", "2700", "CL 12.45", "CL 1200", "SILL 2100", "W 2400 x 1800", "CL 5200"])
def test_a_range_a_rake_a_level_or_a_plain_figure_is_not(text):
    assert printed_height_mm(text) is None


def test_each_room_takes_the_one_height_printed_in_it():
    rooms = [room("a", "BED", 20, 120), room("b", "KITCHEN", 130, 230), room("c", "LIVING", 240, 340)]
    notes = [*words("[CL 2310]", 50, 60, 1), *words("CL 2350", 150, 60, 2), *words("CL 2600", 150, 90, 3), *words("CL 2100", 500, 60, 4)]
    assert room_ceiling_heights(rooms, notes) == {"a": 2310.0}


def test_a_note_in_a_robe_is_the_robe_s():
    bed, robe = room("a", "BED", 20, 120), room("r", "ROBE", 20, 50)
    assert room_ceiling_heights([bed, robe], words("CL 2200", 25, 60)) == {"r": 2200.0}


def test_only_that_room_s_walls_change():
    rooms = [room("a", "BED", 20, 120), room("b", "LIVING", 130, 230)]

    def walls(notes, height=2400.0):
        out = compute_independent_residential_measurements(rooms, [], mm_per_pt=MM, wall_height_mm=height, page_words=notes)
        return {r["region_id"]: r for r in out["wall_measurements"]["rooms"]}, out["wall_measurements"]["total_net_wall_area_m2"]

    plain, total = walls([])
    own, lower = walls(words("[CL 2310]", 50, 60))
    assert own["a"]["gross_wall_area_m2"] == pytest.approx(plain["a"]["gross_wall_area_m2"] * 2310 / 2400, abs=1e-3)
    assert own["b"] == plain["b"] and own["a"]["wall_height_basis"] == "printed_in_the_room"
    assert total - lower == pytest.approx(plain["a"]["gross_wall_area_m2"] - own["a"]["gross_wall_area_m2"], abs=1e-3)
    assert walls(words("[CL 2310]", 50, 60), None) == ({}, None)
