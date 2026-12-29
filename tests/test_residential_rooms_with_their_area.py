"""A name over a printed area that agrees with the space measured names it; an area that disagrees, or no area, does not."""
import pytest

from pb_residential_rooms_with_their_area import rooms_with_their_area_printed

SPACE = {"region_id": "r1", "role": "unclassified_enclosed_region", "labels": [], "display_name": "Unlabelled region 1", "area_m2": 48.0,
         "polygon_pdf_pts": [[100, 100], [900, 100], [900, 700], [100, 700]]}          # 48 m2 at 10 mm to the point


def words(name, area):
    return [(400 + 60 * i, 300, 455 + 60 * i, 312, w) for i, w in enumerate(name.split())] + [(410 + 30 * i, 316, 435 + 30 * i, 328, w) for i, w in enumerate(area.split())]


def named(name, area):
    (r,) = rooms_with_their_area_printed([SPACE], words(name, area), mm_per_pt=10.0)
    return r["display_name"] if r["role"] == "named_region" else None


def test_the_name_over_an_area_that_agrees():
    assert named("PLANT", "48 m²") == "PLANT" and named("PLANT", "48m2") == "PLANT"
    assert named("SERVICES", "48 m²") == "SERVICES ROOM"


@pytest.mark.parametrize("name,area", [("PLANT", "52 m²"), ("PLANT", "48"), ("PLANT", ""), ("VOID", "48 m²"), ("BALCONY", "48 m²"), ("ADDITION", "48 m²")])
def test_nothing_else_names_it(name, area):
    assert named(name, area) is None


def test_a_room_with_its_own_name_is_left_alone():
    room = {**SPACE, "role": "named_region", "display_name": "GYM", "labels": ["GYM"]}
    assert rooms_with_their_area_printed([room], words("PLANT", "48 m²"), mm_per_pt=10.0) == [room]
