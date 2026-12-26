"""Walls in the title-block strip that join the building, wall faces drawn a hair apart, and corners open by a nick."""
from shapely.geometry import box
from shapely.ops import polygonize, unary_union

from pb_residential_ingestion_suite import _OUTLINED_ROOM_RE, _walls_joined_on
from pb_residential_room_cells import spelled_out
from pb_residential_wall_envelope import (
    _face_lines,
    _gaps_closed,
    _nicks_closed,
    indoor_name_points,
    named_rooms_just_outside,
    takes_the_named_rooms_in,
)

MM = 35.277778


def heavy(*lines):
    return [{"color": (0, 0, 0), "width": 1.0, "items": [("l", (x0, y0), (x1, y1)) for x0, y0, x1, y1 in lines]}]


def spaces(lines):
    return sorted(round(c.area) for c in polygonize(unary_union(lines)))


def test_a_wall_in_the_title_strip_comes_back_only_when_it_joins_the_building():
    house = [box(100, 100, 1000, 107)]
    first, second, title_block = box(1000, 100, 1120, 107), box(1113, 107, 1120, 400), box(1150, 20, 1153, 800)
    assert _walls_joined_on(house, [second, title_block, first], MM) == [first, second]
    assert _walls_joined_on(house, [title_block], MM) == []


def test_the_borders_of_a_note_box_are_not_walls_of_the_building():
    house, note, more = [box(100, 100, 900, 107)], box(1155, 20, 1159, 65), box(1155, 65, 1159, 145)
    assert _walls_joined_on([*house, note], [more], MM) == []


def test_pieces_of_one_face_drawn_a_hair_apart_still_close_the_room():
    room = heavy((0, 0, 100, 0), (100, 0, 100, 80), (100, 80, 50, 80), (50, 80.0003, 0, 80.0003), (0, 80, 0, 0))
    assert spaces(_face_lines(room, None, 0.7)) == [8000]


def test_two_faces_of_a_thin_wall_are_never_put_on_one_level():
    levels = {line.coords[0][1] for line in _face_lines(heavy((0, 0, 100, 0), (0, 2.5, 100, 2.5)), None, 0.7)}
    assert levels == {0, 2.5}


def test_a_corner_open_by_a_nick_is_closed_and_a_real_gap_is_not():
    def outline(gap):
        return _face_lines(heavy((0, 0, 200, 0), (200, 0, 200, 100), (200, 100, 0, 100), (0, 100, 0, gap)), None, 0.7)
    assert spaces(_gaps_closed(outline(2.8), 0.0, MM)) == [20000]
    assert _nicks_closed(outline(20.0), MM) == []


def test_a_short_line_is_not_carried_on():
    assert _nicks_closed(_face_lines(heavy((0, 0, 200, 0), (50, 3, 50, 20)), None, 0.7), MM) == []


def test_toilets_halls_and_plain_rooms_are_indoors():
    words = [(0, 0, 10, 10, t) for t in ("TOI.", "ROOM", "HALL", "WC", "NOTE", "DECK")]
    assert len(indoor_name_points(words)) == 4
    assert _OUTLINED_ROOM_RE.search("EX. TOI.") and not _OUTLINED_ROOM_RE.search("TOITLE")
    assert "TOILET" in spelled_out("TOI")


def test_a_second_storey_on_the_sheet_keeps_its_own_edge():
    upper, lower, edge = box(100, 100, 600, 107), box(800, 100, 1030, 107), box(1030, 100, 1130, 107)
    assert _walls_joined_on([upper, lower], [edge], MM) == [edge]


def ring(x1):
    return {"status": "CANDIDATE", "outer_ring_pdf_pts": [(0, 0), (x1, 0), (x1, 200), (0, 200), (0, 0)]}


def test_an_outline_that_runs_behind_a_named_room_gives_way_to_one_round_it():
    names = [("BEDROOM 2", 250, 100), ("BALCONY", 260, 50), ("KITCHEN", 100, 100), ("STUDY", 900, 100)]
    left = named_rooms_just_outside(ring(200), names, mm_per_pt=MM)
    assert [n for n, _x, _y in left] == ["BEDROOM 2"]
    assert takes_the_named_rooms_in(ring(320), left, ring(200))
    assert not takes_the_named_rooms_in(ring(210), left, ring(200))


def test_a_nick_indoors_is_left_open(monkeypatch):
    import pb_residential_room_cells as cells
    import pb_residential_wall_envelope as env
    from shapely.geometry import LineString

    asked = {}

    def nicks(faces, mm_per_pt):
        return [LineString([(2, 100), (4, 100)]), LineString([(150, 100), (152, 100)])]     # one in the outside wall, one at a bench

    monkeypatch.setattr(env, "_nicks_closed", nicks)
    import shapely.ops
    union = shapely.ops.unary_union
    monkeypatch.setattr(shapely.ops, "unary_union", lambda shapes: (asked.setdefault("first", list(shapes)), union(shapes))[1])
    room = {"region_id": "a", "role": "named_region", "labels": ["LIVING"], "display_name": "LIVING", "area_m2": 60.0,
            "polygon_pdf_pts": [(5, 5), (295, 5), (295, 195), (5, 195)]}
    wall = {"status": "CANDIDATE", "outer_ring_pdf_pts": [(0, 0), (300, 0), (300, 200), (0, 200), (0, 0)]}
    cells.floor_given_to_its_rooms(wall, [room], [], heavy((0, 0, 300, 0), (0, 200, 300, 200)), [], mm_per_pt=MM, wall_stroke_pt=0.7)
    ends = [tuple(g.coords[0]) for g in asked["first"] if g.geom_type == "LineString"]
    assert (2.0, 100.0) in ends and (150.0, 100.0) not in ends
