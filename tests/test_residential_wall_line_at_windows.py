"""The outer wall runs straight past a window whose sill stands proud or whose glass stands back; a deck is not slab."""
from shapely.geometry import Polygon

from pb_residential_complete_trades import only_a_deck
from pb_residential_wall_envelope import _level_at_openings

MM = 35.0


def ring(step):
    return Polygon([(0, 0), (100, 0), (100, -step), (150, -step), (150, 0), (300, 0), (300, 200), (0, 200)])


def test_a_step_the_length_of_the_window_goes_both_ways():
    for step, box in ((1.0, (100, -1, 150, 3)), (-2.7, (100, 2.7, 150, 4.2))):
        out = _level_at_openings(ring(step), [box], MM)
        assert len(out.exterior.coords) == 5 and out.area == 60000


def test_a_deeper_step_or_one_with_no_window_stays():
    assert _level_at_openings(ring(10.0), [(100, -10, 150, 0)], MM).area == 60500              # 350 mm: a bay
    assert _level_at_openings(ring(1.0), [], MM).area == 60050
    assert _level_at_openings(ring(1.0), [(100, -1, 220, 3)], MM).area == 60050                # another length


def testonly_a_deck_is_left_out_of_the_slab():
    assert only_a_deck("DECK") and only_a_deck("TIMBER DECK")
    assert not any(map(only_a_deck, ("DECK / PORCH", "MAIN ENTRY / DECK", "ALFRESCO", "CONCRETE DECK", "PATIO")))


def test_two_windows_side_by_side_share_one_step():
    assert _level_at_openings(ring(1.0), [(100, -1, 125, 3), (125, -1, 150, 3)], MM).area == 60000
    assert _level_at_openings(ring(1.0), [(100, -1, 110, 3), (140, -1, 150, 3)], MM).area == 60050          # a gap between them is wall


def test_a_deck_outside_the_walls_is_in_the_roof_outline_but_not_the_slab():
    from pb_residential_storey_footprints import storey_footprint

    walls = {"status": "CANDIDATE", "outer_ring_pdf_pts": [[0, 0], [300, 0], [300, 200], [0, 200], [0, 0]]}
    outside = {"role": "named_region", "polygon_pdf_pts": [[300, 0], [360, 0], [360, 100], [300, 100]]}
    for name, less in (("DECK", 6000), ("PORCH", 0)):
        spaces = [{**outside, "display_name": name}]
        whole, bare = (storey_footprint(walls, spaces, MM, with_decks=w).area for w in (True, False))
        assert round(whole) == 66000 and round(whole - bare) == less
    flats = [{**outside, "display_name": "DECK"}, *({"role": "named_region", "display_name": "KITCHEN / LIVING", "polygon_pdf_pts": [[9, 9], [20, 9], [20, 20]]},) * 4]
    assert storey_footprint(walls, flats, MM, with_decks=False).area == storey_footprint(walls, flats, MM).area
