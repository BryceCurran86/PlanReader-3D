"""CL08: the face a plan's sizes run to. CL11/CL15: every printed size is tied to walls and openings, or listed."""
import pytest

from pb_residential_dimension_owners import own_printed_dimensions
from pb_residential_materials_measurements import read_dimension_face_basis
from pb_unified_building_takeoff import build_unified_nine_trade_takeoff

MM = 35.0


def line(a, b):
    return {"items": [("l", a, b)]}


def words(text):
    return [(i * 10.0, 0.0, i * 10.0 + 8, 8.0, w, 0, 0, i) for i, w in enumerate(text.split())]


ROOMS = [{"region_id": n, "display_name": n, "role": "named_region", "polygon_pdf_pts": [(a, 100), (b, 100), (b, 200), (a, 200)]}
         for n, a, b in (("BED 1", 100, 200), ("BED 2", 202.571, 302.571))]


def chain(stops, sizes, y=80.0):
    """A dimension line with a tick at every stop and each size printed over its middle."""
    drawn = [line((stops[0], y), (stops[-1], y))] + [line((s, y - 3), (s, y + 3)) for s in stops]
    half = lambda t: 2.5 * len(t)
    toks = [(t, ((a + b) / 2 - half(t), y - 9, (a + b) / 2 + half(t), y - 2)) for a, b, t in zip(stops, stops[1:], sizes)]
    return toks, drawn


def test_sizes_are_owned_by_the_faces_at_both_ends_and_a_post_is_listed_not_guessed():
    toks, drawn = chain([100, 200, 202.571, 302.571, 345.0], ["3500", "90", "3500", "1485"])
    got = own_printed_dimensions(toks, drawn, mm_per_pt=MM, regions=ROOMS)
    assert [s["status"] for s in got["sizes"]] == ["OWNED", "OWNED", "ONE_END_OWNED"]
    assert got["every_size_accounted_for"] and [s["value_mm"] for s in got["open_sizes"]] == [1485.0]
    assert got["open_sizes"][0]["to"] is None


def test_the_far_side_of_a_wall_is_owned_only_through_its_printed_thickness():
    for small, status in (("90", "OWNED"), ("X", "ONE_END_OWNED")):
        toks, drawn = chain([100, 200, 202.571, 260.0], ["3500", small, "2010"])
        room = [ROOMS[0]]
        toks = toks[:2] + [("2010", toks[2][1])]
        got = own_printed_dimensions(toks + [("3590", (140, 50, 160, 57))], drawn + [line((100, 60), (202.571, 60)), line((100, 57), (100, 63)), line((202.571, 57), (202.571, 63))],
                                     mm_per_pt=MM, regions=room)
        last = next(s for s in got["sizes"] if s["value_mm"] == 2010)
        assert (last["from"] is not None) == (status == "OWNED")


@pytest.mark.parametrize("note,basis", [
    ("ALL DIMENSIONS ARE FRAME DIMENSIONS", "wall_frame"),
    ("ALL DIMENSIONS ARE TO STRUCTURAL FRAMES", "wall_frame"),
    ("ALL DIMENSIONS ARE TO STUD WALL ONLY.", "wall_frame"),
    ("Dimensions shown are from the outside of the plasterboard and not from frame.", "finished_lining"),
    ("ALL DIMENSIONS SHOWN ARE CLEAR INTERNAL U.N.O.", "finished_lining"),
    ("ALL OVERHANGS ARE DIMENSIONED FROM OUTSIDE OF TIMBER FRAME", "not_printed"),
    ("Window dimensions are the finished frames", "not_printed"),
    ("ALL DIMENSIONS TO BE CHECKED ON SITE", "not_printed"),
])
def test_printed_dimension_face(note, basis):
    assert read_dimension_face_basis(words(note))["basis"] == basis


def test_frame_sizes_lose_the_lining_and_only_when_the_plan_says_so():
    def floor(note):
        t = build_unified_nine_trade_takeoff(regions=ROOMS[:1], openings=[], mm_per_pt=MM, wall_height_mm=2400, joinery_head_height_mm=2100, page_words=words(note))
        return t["measurements"]["floor_measurements"][0]["finished_installation_area_m2"], t["dimension_face_basis"]["basis"]
    plain, framed = floor("BED 1"), floor("ALL DIMENSIONS ARE FRAME DIMENSIONS")
    assert plain[1] == "not_printed" and framed[1] == "wall_frame"
    assert plain[0] - framed[0] == pytest.approx(14.0 * 0.010, abs=0.001)
