"""The rise from floor to floor, as the plans and elevations print it."""
from pb_residential_floor_rise import ceiling_is_under, level_of_the_floor, rises_on_elevations, rises_to_the_next_floor

ROOMS = [{"polygon_pdf_pts": [[0, 0], [400, 0], [400, 400], [0, 400]]}]


def words(*lines):
    return [(x + 30 * i, y, x + 30 * i + 28, y + 8, w, 0, n, i) for n, (x, y, text) in enumerate(lines) for i, w in enumerate(text.split())]


def test_the_level_most_rooms_stand_at_and_not_the_ground_outside():
    assert level_of_the_floor(words((10, 10, "FFL 28.700"), (10, 60, "FFL 28.700"), (200, 90, "FFL 28.650"), (900, 10, "RL 27.10")), ROOMS) == 28.7
    assert level_of_the_floor(words((10, 10, "RL 86000")), ROOMS) == 86.0
    assert level_of_the_floor(words((10, 10, "RL 28.70"), (10, 60, "RL 25.10")), ROOMS) is None
    assert level_of_the_floor(words((900, 10, "RL 28.70")), ROOMS) is None


def test_a_rise_is_from_one_storey_to_the_very_next():
    plans = {4: ((0.0, 0.0), 10.0), 5: ((1.0, 1.0), 13.05), 6: ((3.0, 3.0), 19.0), 7: (None, 22.0)}
    assert rises_to_the_next_floor(plans) == {4: 3050.0}
    assert rises_to_the_next_floor({**plans, 8: ((0.0, 0.0), 9.0)}) == {}          # two ground floors: which one is under it is not said


def test_elevations_give_the_rise_of_every_storey_a_plan_is_drawn_for():
    sheets = [{0: 10000.0, 1: 13000.0, 2: 16100.0}, {1: 13000.0, 3: 19100.0}]
    assert rises_on_elevations(sheets, {4: (0.0, 0.0), 5: (1.0, 2.0), 6: (3.0, 3.0), 7: None}) == {4: 3000.0, 5: 3100.0}


def test_a_door_height_follows_only_where_the_ceiling_cannot_be_three_metres():
    assert ceiling_is_under(3050.0, 3000.0) and not ceiling_is_under(3100.0, 3000.0) and not ceiling_is_under(None, 3000.0)
