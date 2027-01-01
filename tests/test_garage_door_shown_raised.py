"""A box drawn inside a garage against its outside wall, as wide and deep as a raised door, is the garage door."""
import fitz

from pb_residential_garage_door_boxes import garage_doors_shown_raised

MM = 35.278
ROOM = [(0, 0), (160, 0), (160, 170), (0, 170)]
WALL = {"status": "CANDIDATE", "outer_ring_pdf_pts": [(-7, -7), (167, -7), (167, 177), (-7, 177)]}


def drawn(*lines, name="GARAGE", openings=(), wall=WALL):
    ink = [{"color": (0, 0, 0), "type": "s", "items": [("l", fitz.Point(a), fitz.Point(b)) for a, b in lines]}]
    return garage_doors_shown_raised(ink, [{"display_name": name, "polygon_pdf_pts": ROOM}], openings, wall, mm_per_pt=MM)


def dashes(a, b, n=9):
    step = lambda k: (a[0] + (b[0] - a[0]) * k, a[1] + (b[1] - a[1]) * k)
    return [(step(k / n), step((k + 0.55) / n)) for k in range(n - 1)] + [(step((n - 1) / n), b)]


BOX = [((20, 110), (140, 110)), ((20, 110), (20, 170)), ((140, 110), (140, 170))]


def test_a_solid_or_dashed_box_gives_the_door_in_the_wall_it_stands_against():
    for lines in (BOX, [piece for side in BOX for piece in dashes(*side)]):
        (door,) = drawn(*lines)
        assert door["opening_category"] == "garage_door" and abs(door["gap_width_mm"] - 120 * MM) < 60
        assert door["bounds_pdf_pts"] == [20, 170, 140, 177]


def test_nothing_else_is_a_garage_door():
    assert drawn(*BOX, name="LIVING") == []
    assert drawn(*BOX, openings=[{"bounds_pdf_pts": [20, 170, 140, 177]}]) == []                 # read already
    assert drawn(BOX[0], BOX[1]) == []                                                           # one side is missing
    shelf = [((20, 150), (140, 150)), ((20, 150), (20, 170)), ((140, 150), (140, 170))]
    assert drawn(*shelf) == []                                                                   # a bench is not as deep as a door is high
    middle = [(tuple((x, y - 60)) for x, y in side) for side in BOX]
    assert drawn(*[tuple(side) for side in middle]) == []                                        # away from every wall
    assert drawn(*BOX, wall=dict(WALL, outer_ring_pdf_pts=[(-7, -7), (167, -7), (167, 400), (-7, 400)])) == []      # an inside wall


def test_a_room_edge_running_out_through_the_doorway_still_gives_the_door():
    ink = [{"color": (0, 0, 0), "type": "s", "items": [("l", fitz.Point(a), fitz.Point(b)) for a, b in BOX]}]
    room = [(0, 0), (160, 0), (160, 170), (140, 170), (140, 177), (20, 177), (20, 170), (0, 170)]
    (door,) = garage_doors_shown_raised(ink, [{"display_name": "GARAGE", "polygon_pdf_pts": room}], [], WALL, mm_per_pt=MM)
    assert door["bounds_pdf_pts"] == [20, 170, 140, 177]
    past = [BOX[0], ((20, 110), (20, 177)), ((140, 110), (140, 177))]
    ink = [{"color": (0, 0, 0), "type": "s", "items": [("l", fitz.Point(a), fitz.Point(b)) for a, b in past]}]
    (door,) = garage_doors_shown_raised(ink, [{"display_name": "GARAGE", "polygon_pdf_pts": room}], [], WALL, mm_per_pt=MM)
    assert door["bounds_pdf_pts"][3] == 177 and door["wall_thickness_mm"] == 200


def test_a_gap_read_with_no_door_takes_the_raised_door_drawn_behind_it():
    gap = {"opening_id": "gap-1", "opening_category": "open_passage", "gap_width_mm": 120 * MM, "bounds_pdf_pts": [20, 170, 140, 177]}
    (door,) = drawn(*BOX, openings=[gap])
    assert door["opening_id"] == "gap-1" and door["opening_category"] == "garage_door"
    assert drawn(*BOX, openings=[dict(gap, gap_width_mm=900.0)]) == [] and drawn(*BOX, openings=[dict(gap, opening_category="window")]) == []
