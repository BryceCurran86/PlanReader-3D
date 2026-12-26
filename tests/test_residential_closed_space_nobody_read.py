"""A space closed by its walls with a door into it is floor, though no name was read in it."""
import pytest
from shapely.geometry import box

from pb_residential_room_cells import closed_spaces_nobody_read

MM = 25.4 / 72 * 100
PT = 1000 / MM                                 # points to a metre
HOUSE = {"status": "CANDIDATE", "outer_ring_pdf_pts": [[0, 0], [10 * PT, 0], [10 * PT, 8 * PT], [0, 8 * PT]]}
LOUNGE = box(PT, PT, 5 * PT, 5 * PT)
DOOR = {"opening_category": "door", "axis": "vertical", "bounds_pdf_pts": [5 * PT, 2 * PT, 5.1 * PT, 2.8 * PT]}
WORD = (2 * PT, 2 * PT, 3 * PT, 2.2 * PT)


def found(cell=LOUNGE, regions=(), openings=(DOOR,), names=(), words=((*WORD, "Loung"),), house=HOUSE):
    return closed_spaces_nobody_read([cell], house, regions, openings, names, words, mm_per_pt=MM)


def test_it_is_measured_and_left_for_its_name():
    (space,) = found()
    assert space["area_m2"] == pytest.approx(16.0, abs=0.01) and space["role"] == "unclassified_enclosed_region"


@pytest.mark.parametrize("change", [
    {"openings": ()},                                                                     # no way in
    {"openings": ({**DOOR, "opening_category": "window"},)},
    {"words": ((*WORD, "VOID"),)}, {"words": ((*WORD, "COURTYARD"),)},
    {"cell": box(9 * PT, PT, 12 * PT, 5 * PT)},                                           # half of it outside the house
    {"cell": box(4.2 * PT, PT, 5 * PT, 5 * PT)},                                          # a cupboard's depth
    {"regions": ({"polygon_pdf_pts": [[PT, PT], [3 * PT, PT], [3 * PT, 3 * PT], [PT, 3 * PT]]},)},      # part of it is read already
    {"house": {"status": "ABSTAINED"}}])
def test_anything_less_sure_stays_out(change):
    assert found(**change) == []
