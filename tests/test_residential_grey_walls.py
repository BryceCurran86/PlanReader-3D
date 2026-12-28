"""An old house drawn in grey beside new walls in black."""
import fitz

from pb_residential_grey_walls import grey_wall_tone, old_walls_in_black

MM = 35.277778
M = 1000.0 / MM


def _drawings(grey=(0.47, 0.47, 0.47), grey_width=0.99, black_width=0.99, apart=0.1, dashes=None):
    page = fitz.open().new_page(width=900, height=700)

    def wall(x0, y0, x1, y1, color, width, gap=0.1, dash=None):
        dx, dy = (0.0, gap) if y0 == y1 else (gap, 0.0)
        for k in (0, 1):
            page.draw_line(fitz.Point(100 + (x0 + k * dx) * M, 100 + (y0 + k * dy) * M), fitz.Point(100 + (x1 + k * dx) * M, 100 + (y1 + k * dy) * M),
                           color=color, width=width, dashes=dash)

    for a in ((0, 0, 6, 0), (6, 0, 6, 8), (0, 8, 6, 8)):
        wall(*a, (0, 0, 0), black_width)
    for a in ((6, 0, 14, 0), (14, 0, 14, 8), (6, 8, 14, 8), (10, 0, 10, 8)):
        wall(*a, grey, grey_width, apart, dashes)
    return page.get_drawings()


def test_a_long_run_of_grey_walls_as_heavy_as_the_black_ones_is_wall():
    drawn = _drawings()
    assert grey_wall_tone(drawn, MM) == 0.47
    black = old_walls_in_black(drawn, MM)
    assert all(d["color"] == (0.0, 0.0, 0.0) for d in black) and any(d["color"] != (0.0, 0.0, 0.0) for d in drawn)


def test_lighter_coloured_dashed_or_single_grey_lines_are_not():
    for other in ({"grey_width": 0.3}, {"grey": (0.8, 0.8, 0.8)}, {"grey": (0.6, 0.3, 0.3)}, {"apart": 0.9}, {"dashes": "[3 3] 0"}):
        assert grey_wall_tone(_drawings(**other), MM) is None, other
        drawn = _drawings(**other)
        assert old_walls_in_black(drawn, MM) == drawn


def test_a_room_named_by_itself_just_past_the_wall_is_said_to_be_missed():
    from pb_residential_ingestion_suite import _OUTLINED_ROOM_RE
    from pb_residential_room_cells import room_names_without_a_room

    side = 10.0 * M
    square = [[100, 100], [100 + side, 100], [100 + side, 100 + side], [100, 100 + side]]
    wall = {"status": "CANDIDATE", "outer_ring_pdf_pts": square}
    rooms = [{"role": "named_region", "display_name": "LIVING", "polygon_pdf_pts": square}]
    read = lambda names: room_names_without_a_room(rooms, names, _OUTLINED_ROOM_RE, mm_per_pt=MM, outer_wall=wall)
    past = 100 + side + 1.5 * M
    assert read([("LIVING", 200, 200), ("SUNROOM", 300, past)]) == ["SUNROOM"]
    assert read([("SUNROOM", 300, 100 + side + 5 * M)]) == []                                # the house next door
    assert read([("SUNROOM", 300, past), ("BED 1", 200, past)]) == []                        # names along a dimension line
    assert read([("LIVING", 300, past), ("PATIO", 200, past + 20)]) == []
    rooms.append({"role": "named_region", "display_name": "ENSUITE", "polygon_pdf_pts": [[100, 100], [150, 100], [150, 150], [100, 150]]})
    assert read([("ENS.", 300, past)]) == [] and read([("L'DRY", 300, past)]) == ["L'DRY"]
