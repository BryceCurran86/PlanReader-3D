from pb_residential_room_cells import shared_once_named


def _room(key, name, x0, x1, area, **more):
    return {"region_id": key, "display_name": name, "role": "named_region", "area_m2": area, "polygon_pdf_pts": [[x0, 0], [x1, 0], [x1, 10], [x0, 10]], **more}


def _plan():
    return [_room("bed", "BEDROOM", 0, 10, 10.0, name_basis="pdf_text_inside_the_space"), _room("hall", "HALL (no name on plan)", 30, 35, 5.0, name_basis="a_door_opens_into_it"),
            _room("x", "Unlabelled region — review", 10, 18, 8.0, role="unclassified_enclosed_region"), _room("y", "Unlabelled region — review", 35, 38, 3.0, role="unclassified_enclosed_region")]


def _share(regions):
    return [_room("bed", "BEDROOM", 0, 18, 18.0), _room("hall", "HALL (no name on plan)", 30, 38, 8.0)]


def test_a_hall_named_by_its_door_takes_its_cupboard_and_a_bedroom_takes_no_bathroom():
    done = {r["region_id"]: r["area_m2"] for r in shared_once_named(_plan(), _share)}
    assert done == {"bed": 10.0, "hall": 8.0, "x": 8.0}


def test_lifts_and_ducts_between_painted_walls_are_given_to_nobody():
    plan = _plan()
    assert shared_once_named(plan, _share, lifts=[[[0, 0], [1, 0], [1, 1]]]) == plan
    plan[0]["room_basis"] = "closed_by_the_painted_walls_and_their_openings"
    assert shared_once_named(plan, _share) == plan
