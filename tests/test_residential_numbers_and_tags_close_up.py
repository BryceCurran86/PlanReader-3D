"""Small numbers and tags the whole sheet's reading missed are found close up, and only when they are read surely and once."""
from types import SimpleNamespace

import fitz
import pytest

from pb_residential_room_cells import rooms_named_from_the_key
from pb_residential_tags_close_up import tags_read_close_up

KEY = {"3": "LIVING", "6": "KITCHEN", "7": "MEALS", "13": "WINTER COURT"}


def _reader(marks, sure=1.0):
    """Reads the coloured dots drawn on the page: each colour stands for one piece of text."""
    def read(image):
        texts, boxes = [], []
        for text, red in marks.items():
            ys, xs = ((image[:, :, 0] == red) & (image[:, :, 1] == 0)).nonzero()
            if len(xs):
                texts.append(text)
                boxes.append([(xs.min(), ys.min()), (xs.max(), ys.min()), (xs.max(), ys.max()), (xs.min(), ys.max())])
        return SimpleNamespace(txts=texts, boxes=boxes, scores=[sure] * len(texts))
    return read


@pytest.fixture
def page():
    with fitz.open() as doc:
        yield doc.new_page(width=600, height=400)


def _dot(page, x, y, red):
    page.draw_rect(fitz.Rect(x - 4, y - 4, x + 4, y + 4), color=(red / 255, 0, 0), fill=(red / 255, 0, 0))


def _room(name, x0, y0, x1, y1, area):
    return {"region_id": name, "display_name": name, "labels": [name], "role": "named_region", "area_m2": area,
            "polygon_pdf_pts": [[x0, y0], [x1, y0], [x1, y1], [x0, y1]]}


def test_an_open_plan_gets_the_names_of_its_missed_numbers(page):
    _dot(page, 150, 200, 51)
    _dot(page, 400, 200, 102)
    rooms = [_room("LIVING", 50, 100, 500, 300, 70.0), _room("WINTER COURT", 50, 310, 500, 390, 25.0)]
    out = rooms_named_from_the_key(page, rooms, KEY, _reader({"6": 51, "7": 102}))
    assert out[0]["labels"][0] == "LIVING" and set(out[0]["labels"]) == {"LIVING", "KITCHEN", "MEALS"}
    assert out[1]["labels"] == ["WINTER COURT"]


def test_a_small_room_an_unsure_reading_or_a_known_name_adds_nothing(page):
    _dot(page, 150, 200, 51)
    big, small = _room("LIVING", 50, 100, 500, 300, 70.0), _room("LIVING", 50, 100, 500, 300, 9.0)
    assert rooms_named_from_the_key(page, [small], KEY, _reader({"6": 51}))[0]["labels"] == ["LIVING"]
    assert rooms_named_from_the_key(page, [big], KEY, _reader({"6": 51}, sure=0.7))[0]["labels"] == ["LIVING"]
    assert rooms_named_from_the_key(page, [big], KEY, _reader({"6": 51}), read_already=["Kitchen"])[0]["labels"] == ["LIVING"]


def _window(x, label=None):
    return {"opening_category": "window", "label": label, "bounds_pdf_pts": [x, 100, x + 40, 104]}


def test_a_missed_tag_is_read_beside_its_window(page):
    _dot(page, 320, 116, 51)
    tagged = [_window(60 * i, f"W{i}") for i in range(3)]
    found = tags_read_close_up(page, [*tagged, _window(300)], [], _reader({"SD5": 51}), mm_per_pt=35.0)
    assert [w[4] for w in found] == ["SD5"] and abs((found[0][0] + found[0][2]) / 2 - 320) < 1
    known = [(0, 0, 1, 1, "SD5")]
    assert tags_read_close_up(page, [*tagged, _window(300)], known, _reader({"SD5": 51}), mm_per_pt=35.0) == []
    assert tags_read_close_up(page, [_window(300)], [], _reader({"SD5": 51}), mm_per_pt=35.0) == []     # the sheet does not tag its windows


def test_a_window_placed_off_the_sheet_does_not_stop_the_reading(page):
    tagged = [_window(60 * i, f"W{i}") for i in range(3)]
    away = {**_window(300), "bounds_pdf_pts": [-5000.0, -5000.0, -4980.0, -4990.0]}
    assert tags_read_close_up(page, [*tagged, away], [], _reader({"SD5": 51}), mm_per_pt=35.0) == []


def test_a_door_numbered_with_the_windows_is_not_a_missed_window():
    from pb_residential_wall_gap_openings import printed_tag_shortfall

    door = {"opening_category": "door", "kind": "hinged_door", "bounds_pdf_pts": [100, 50, 124, 57]}
    beside, away = [(103, 40, 121, 50, "W10")], [(160, 40, 178, 50, "W10")]
    assert printed_tag_shortfall(beside, [door]) == []
    assert [r["kind"] for r in printed_tag_shortfall(away, [door])] == ["window"]
    assert [r["kind"] for r in printed_tag_shortfall(beside, [{**door, "label": "D4"}])] == ["window"]
