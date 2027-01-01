import fitz
import pytest

from pb_residential_planted_ground import decks_read_with_a_lobby, decks_without_their_gardens

MM = 35.2778          # 1:100
GREEN, WHITE = (0.76, 0.85, 0.68), (1, 1, 1)


def _space(x0, y0, x1, y1, name="DECK", ring=None, **more):
    ring = ring or [[x0, y0], [x1, y0], [x1, y1], [x0, y1]]
    from shapely.geometry import Polygon
    return {"region_id": "r1", "display_name": name, "labels": [name], "role": "named_region", "polygon_pdf_pts": ring,
            "area_m2": Polygon(ring).area * (MM / 1000) ** 2, "interior_hole_rings_pdf_pts": [], **more}


def _paint(*patches):
    page = fitz.open().new_page(width=800, height=800)
    for box, colour in patches:
        page.draw_rect(fitz.Rect(*box), color=None, fill=colour)
    return page.get_drawings()


def test_a_deck_read_with_the_garden_beside_it_keeps_only_its_deck():
    out = decks_without_their_gardens([_space(100, 100, 300, 300)], _paint(((50, 50, 400, 400), GREEN), ((240, 90, 310, 310), WHITE)), mm_per_pt=MM)
    deck, ground = out
    assert deck["display_name"] == "DECK" and deck["region_id"] == "r1"
    assert deck["area_m2"] == pytest.approx(60 * 200 * (MM / 1000) ** 2, rel=0.03)
    assert ground["role"] == "unclassified_enclosed_region" and ground["labels"] == []
    assert deck["area_m2"] + ground["area_m2"] == pytest.approx(200 * 200 * (MM / 1000) ** 2, rel=0.01)


@pytest.mark.parametrize("patches", [(), (((0, 0, 500, 500), WHITE),), (((0, 0, 500, 500), GREEN), ((90, 90, 310, 310), WHITE)),
                                     (((0, 0, 500, 500), (0.9, 0.9, 1.0)),), (((100, 100, 120, 300), GREEN),)])
def test_a_deck_with_no_ground_painted_on_it_is_left_alone(patches):
    space = _space(100, 100, 300, 300)
    assert decks_without_their_gardens([space], _paint(*patches), mm_per_pt=MM) == [space]


def test_a_green_room_indoors_is_still_a_room():
    space = _space(100, 100, 300, 300, "LIVING")
    assert decks_without_their_gardens([space], _paint(((50, 50, 400, 400), GREEN)), mm_per_pt=MM) == [space]


def test_a_space_that_is_all_garden_is_no_deck():
    out = decks_without_their_gardens([_space(100, 100, 300, 300)], _paint(((50, 50, 400, 400), GREEN)), mm_per_pt=MM)
    assert [r["role"] for r in out] == ["unclassified_enclosed_region"]


L_SHAPE = [[0, 0], [500, 0], [500, 90], [90, 90], [90, 500], [0, 500]]


def test_a_large_deck_holding_the_lift_is_more_than_a_deck():
    lift = [(40, 300, 60, 310, "LIFT")]
    assert decks_read_with_a_lobby([_space(0, 0, 0, 0, ring=L_SHAPE)], lift)[0]["more_than_the_deck"]
    assert decks_read_with_a_lobby([_space(0, 0, 0, 0, "MAIN ENTRY / DECK", ring=L_SHAPE)], [])[0]["more_than_the_deck"]
    assert "more_than_the_deck" not in decks_read_with_a_lobby([_space(0, 0, 0, 0, "VERANDAH", ring=L_SHAPE)], [])[0]      # a verandah round two sides of a house
    assert "more_than_the_deck" not in decks_read_with_a_lobby([_space(0, 0, 300, 300)], lift)[0]
