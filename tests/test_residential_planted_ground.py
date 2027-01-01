import fitz
import pytest

from pb_residential_planted_ground import decks_by_their_own_paving, outline_round_its_lobbies, decks_read_with_a_lobby, decks_without_their_gardens, spaces_parted_at_their_doors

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


def _door(x, y0, y1, **more):
    return {"opening_id": "d", "opening_category": "door", "detector": "drawn_swing_arc", "closed_line_pdf_pts": [[x, y0], [x, y1]], **more}


HALL = [[0, 0], [300, 0], [300, 60], [0, 60]]
NAMES = [("MAIN ENTRY", 250, 30), ("DECK", 30, 30)]


def _parted(openings, names=NAMES, paint=(), name="MAIN ENTRY / DECK"):
    return spaces_parted_at_their_doors([_space(0, 0, 0, 0, name, ring=HALL)], openings, names, _paint(*paint), mm_per_pt=MM)


def test_an_entry_and_a_deck_past_its_door_are_two_spaces():
    out = _parted([_door(100, 2, 58)])
    assert sorted((r["display_name"], round(r["area_m2"])) for r in out) == [("DECK", 7), ("MAIN ENTRY", 15)]
    assert len({r["region_id"] for r in out}) == 2


def test_a_part_with_no_name_is_outdoors_only_with_beds_painted_in_it():
    doors = [_door(100, 2, 58), _door(200, 2, 58)]
    beds = (((100, 0, 200, 25), GREEN),)
    assert {r["display_name"] for r in _parted(doors, paint=beds)} == {"DECK", "MAIN ENTRY", "PATIO (no name on plan)"}
    assert {r["display_name"] for r in _parted(doors)} == {"DECK", "MAIN ENTRY", "MAIN ENTRY / DECK"}


@pytest.mark.parametrize("openings,names,name", [
    ([], NAMES, "MAIN ENTRY / DECK"),
    ([_door(0, 2, 58)], NAMES, "MAIN ENTRY / DECK"),                                   # in the wall at the end
    ([_door(100, 2, 30)], NAMES, "MAIN ENTRY / DECK"),                                 # the space runs on past the door
    ([_door(100, 2, 58, opening_category="open_passage")], NAMES, "MAIN ENTRY / DECK"),
    ([_door(100, 2, 58)], [("MAIN ENTRY", 250, 30), ("DECK", 220, 30)], "MAIN ENTRY / DECK"),
    ([_door(100, 2, 58)], NAMES, "LIVING")])
def test_a_space_no_door_shuts_across_stays_whole(openings, names, name):
    assert [r["display_name"] for r in _parted(openings, names, name=name)] == [name]


def _grid(page, x0, y0, x1, y1, size, color=(0.5, 0.5, 0.5)):
    x, y = x0 + size, y0 + size
    while y < y1 - 1:
        page.draw_line((x0, y), (x1, y), color=color, width=0.3)
        y += size
    while x < x1 - 1:
        page.draw_line((x, y0), (x, y1), color=color, width=0.3)
        x += size


def _lobby_floor(deck=8.5, lobby=17.0, lobby_pen=(0.63, 0.63, 0.64)):
    """A lobby down the left, an unpaved space beside it, and a deck in the far corner, all read as one."""
    page = fitz.open().new_page(width=700, height=700)
    if lobby:
        _grid(page, 0, 0, 90, 500, lobby, lobby_pen)
    if deck:
        _grid(page, 400, 0, 500, 85, deck)
    return page.get_drawings()


MIXED = {"more_than_the_deck": True}
DOORS = [_door(90, 200, 228), _door(90, 300, 328)]


def _paved(drawings, names=(("DECK", 450, 40),), doors=DOORS, **more):
    return decks_by_their_own_paving([_space(0, 0, 0, 0, ring=L_SHAPE, **{**MIXED, **more})], drawings, names, doors, mm_per_pt=MM)


def test_a_deck_is_the_paving_round_its_name_and_the_lobby_is_floor_indoors():
    out = {r["display_name"]: r for r in _paved(_lobby_floor())}
    assert set(out) == {"DECK", "LOBBY (no name on plan)", "Unpaved space beside DECK"}
    assert out["DECK"]["area_m2"] == pytest.approx(100 * 85 * (MM / 1000) ** 2, rel=0.03) and "more_than_the_deck" not in out["DECK"]
    assert out["LOBBY (no name on plan)"]["area_m2"] == pytest.approx(90 * 500 * (MM / 1000) ** 2, rel=0.03)
    assert out["Unpaved space beside DECK"]["role"] == "unclassified_enclosed_region"
    whole = 500 * 90 + 90 * 410
    assert sum(r["area_m2"] for r in out.values()) == pytest.approx(whole * (MM / 1000) ** 2, rel=0.03)


def test_paving_few_doors_open_on_to_is_not_called_a_lobby():
    assert {r["display_name"] for r in _paved(_lobby_floor(), doors=DOORS[:1])} == {"DECK", "Unpaved space beside DECK"}


@pytest.mark.parametrize("case", [dict(drawings=_lobby_floor(deck=None)), dict(drawings=[]), dict(drawings=_lobby_floor(), names=()),
                                  dict(drawings=_lobby_floor(), names=(("DECK", 250, 40),)), dict(drawings=_lobby_floor(), more_than_the_deck=False)])
def test_with_no_paving_round_the_name_the_space_stays_as_read(case):
    out = _paved(**case)
    assert [r["display_name"] for r in out] == ["DECK"] and out[0]["polygon_pdf_pts"] == L_SHAPE


def test_a_lift_shaft_left_beside_the_paving_is_not_turned_into_a_room():
    from pb_residential_candidate_review import _bind_native_room_labels_to_unclassified_regions as bind
    spaces = _paved(_lobby_floor())
    words = [(200, 30, 220, 40, "LIFT", 0, 0, 0)]
    assert [r["display_name"] for r in bind(spaces, words)] == [r["display_name"] for r in spaces]
    plain = [{**r, "room_basis": "x"} for r in spaces]
    assert "LIFT" in [r["display_name"] for r in bind(plain, words)]


def test_an_outline_that_misses_the_lobby_says_so():
    from pb_residential_takeoff_schedule import house_outside_the_wall
    wall = {"status": "CANDIDATE", "outer_ring_pdf_pts": [[600, 600], [900, 600], [900, 900], [600, 900]]}
    assert house_outside_the_wall(wall, _paved(_lobby_floor()), (), MM) == ["LOBBY (no name on plan)"]


LOBBY_ROW = {"display_name": "LOBBY (no name on plan)", "room_basis": "its_own_paving"}
LEFT_ROW = {"display_name": "Unpaved space beside DECK", "room_basis": "left_beside_paving", "role": "unclassified_enclosed_region"}


def _box(x0, y0, x1, y1):
    return [[x0, y0], [x1, y0], [x1, y1], [x0, y1], [x0, y0]]


def _house(*rings):
    return {"status": "CANDIDATE", "basis": "traced", "outer_ring_pdf_pts": rings[0], "other_outer_rings_pdf_pts": list(rings[1:]), "perimeter_m": 99.0}


def _has(envelope, x, y):
    from shapely.geometry import Point
    from pb_residential_wall_envelope import outline_shape
    return outline_shape(envelope).contains(Point(x, y))


# two flats either side of a lobby, 6 pt of wall between; a lift let into the left flat; an open void past the lobby's far end
FLATS = [[[0, 0], [200, 0], [200, 100], [140, 100], [140, 160], [200, 160], [200, 300], [0, 300], [0, 0]], _box(306, 0, 500, 300)]
LOBBY = {**LOBBY_ROW, "polygon_pdf_pts": _box(206, 0, 300, 300)}
LIFT = {**LEFT_ROW, "polygon_pdf_pts": _box(146, 106, 200, 154)}
VOID = {**LEFT_ROW, "polygon_pdf_pts": _box(206, 306, 300, 420)}


def test_the_outline_takes_in_the_lobby_and_the_lift_but_not_the_open_void():
    out = outline_round_its_lobbies(_house(*FLATS), [LOBBY, LIFT, VOID], mm_per_pt=MM)
    assert _has(out, 250, 150) and _has(out, 170, 130) and not _has(out, 250, 380)
    assert "other_outer_rings_pdf_pts" not in out and out["detached_part_count"] == 0
    assert out["footprint_area_m2"] == pytest.approx(500 * 300 * (MM / 1000) ** 2, rel=0.01)
    assert out["perimeter_m"] == pytest.approx(1600 * MM / 1000, rel=0.01) and out["traced_perimeter_m"] == 99.0


def test_the_wall_two_flats_share_is_not_outside():
    slit = [[0, 0], [99, 0], [99, 200], [102, 200], [102, 0], [200, 0], [200, 300], [0, 300], [0, 0]]
    out = outline_round_its_lobbies(_house(slit), [{**LOBBY_ROW, "polygon_pdf_pts": _box(206, 0, 300, 300)}], mm_per_pt=MM)
    assert _has(out, 100.5, 100)


@pytest.mark.parametrize("rows", [[], [VOID], [{**LOBBY, "display_name": "MAIN ENTRY"}], [{**LOBBY, "polygon_pdf_pts": _box(800, 0, 900, 300)}],
                                  [{**LOBBY, "polygon_pdf_pts": _box(20, 20, 100, 80)}]])
def test_with_no_lobby_beside_the_building_the_outline_is_untouched(rows):
    house = _house(*FLATS)
    assert outline_round_its_lobbies(house, rows, mm_per_pt=MM) == house


def test_an_outline_never_traced_stays_so():
    assert outline_round_its_lobbies({"status": "ABSTAINED"}, [LOBBY], mm_per_pt=MM) == {"status": "ABSTAINED"}
