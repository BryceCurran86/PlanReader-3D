"""Room names plans print that the app did not know, and names printed short."""
import pytest

from pb_residential_ingestion_suite import _OUTLINED_ROOM_RE
from pb_residential_room_cells import printed_room_names, spelled_out


@pytest.mark.parametrize("name", ["ENTERTAINMENT", "OFFICE", "RECEPTION", "BATHRM", "W/C", "BALC"])
def test_the_name_is_a_room(name):
    assert _OUTLINED_ROOM_RE.search(name)


@pytest.mark.parametrize("label", ["ENTERTAINMENT UNIT", "OFFICE DESK", "BALCONIES OVER", "OFFICE USE ONLY"])
def test_joinery_and_notes_are_not_rooms(label):
    assert not _OUTLINED_ROOM_RE.search(label)


def test_a_short_name_is_kept_in_full():
    assert [spelled_out(n) for n in ("ACCESS. W/C", "BATHRM 2", "BALC", "BALCONY", "WC")] == ["ACCESS. WC", "BATHROOM 2", "BALCONY", "BALCONY", "WC"]
    assert printed_room_names([(10, 10, 40, 18, "W/C", 0, 0, 0)], _OUTLINED_ROOM_RE)[0][0] == "WC"
