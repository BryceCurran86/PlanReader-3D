"""Room numbers read from their own drawn shapes, and the reader left as it was found."""
from types import SimpleNamespace

import fitz
import pytest

from pb_parallel_ocr_reads import ParallelReader, read_without_looking_for_text
from pb_residential_key_numbers import numbers_from_their_shapes

RED, BLACK = (0.9, 0, 0), (0, 0, 0)
KEY = {"1": "ENTRY", "2": "STUDY", "3": "KITCHEN", "6": "BEDROOM 2", "12": "GARAGE"}
AT = {"1": (60, 60), "2": (120, 60), "3": (180, 60), "6": (240, 60), "12": (300, 60)}


class Reader:
    """Reads a figure by how wide its shape is; like the real one, it keeps the steps it is called with."""

    def __init__(self, sure=1.0):
        self.use_det = self.use_cls = self.use_rec = True
        self.sure = sure

    def __call__(self, image, use_det=None, use_cls=None, use_rec=None):
        for name, value in (("use_det", use_det), ("use_cls", use_cls), ("use_rec", use_rec)):
            if value is not None:
                setattr(self, name, value)
        red = (image[:, :, 0] > 150) & (image[:, :, 1] < 100)
        wide, tall = red.any(axis=0).sum(), red.any(axis=1).sum()
        figure = {2: "1", 3: "2", 4: "3", 5: "6"}.get(round(7 * wide / max(1, tall)), "?")
        return SimpleNamespace(txts=(figure,), scores=(self.sure,))


def sheet(fill=RED):
    page = fitz.open().new_page(width=400, height=200)
    wide = {"1": 2, "2": 3, "3": 4, "6": 5}
    for text, (x, y) in AT.items():
        for k, digit in enumerate(text):
            page.draw_rect(fitz.Rect(x + 5 * k, y, x + 5 * k + wide[digit], y + 7), color=None, fill=fill)
    page.draw_rect(fitz.Rect(20, 100, 24, 107), color=None, fill=BLACK)           # lettering in another colour
    return page


def read(page, engine, known=("1", "2", "3")):
    seen = [(KEY[k], AT[k][0] + 1, AT[k][1] + 3) for k in known]
    return numbers_from_their_shapes(page, page.get_drawings(), seen, KEY, engine)


def test_the_numbers_missed_are_read_one_figure_at_a_time():
    out = {name: (round(x), round(y)) for name, x, y in read(sheet(), Reader())}
    assert set(out) == {"BEDROOM 2", "GARAGE"} and out["BEDROOM 2"] == (242, 64)


def test_unsure_figures_and_too_few_known_numbers_say_nothing():
    assert read(sheet(), Reader(sure=0.8)) == []
    assert read(sheet(), Reader(), known=("1", "2")) == []


@pytest.mark.parametrize("wrapped", [False, True])
def test_the_reader_looks_for_text_again_afterwards(wrapped):
    engine = Reader()
    if wrapped:
        pool = ParallelReader.__new__(ParallelReader)
        import queue
        pool._idle = queue.Queue()
        pool._idle.put(engine)
    page = sheet()
    pix = page.get_pixmap(clip=fitz.Rect(238, 58, 247, 69), alpha=False)
    import numpy as np
    read_without_looking_for_text(pool if wrapped else engine, np.frombuffer(pix.samples, dtype=np.uint8).reshape(pix.height, pix.width, pix.n))
    assert (engine.use_det, engine.use_cls, engine.use_rec) == (True, True, True)


def test_the_list_of_rooms_beside_the_plan_is_not_the_plan():
    page = sheet()
    listed = [(name, 20 + i % 2, 120 + 8 * i) for i, name in enumerate(KEY.values())]
    seen = [*listed, *((KEY[k], AT[k][0] + 1, AT[k][1] + 3) for k in ("1", "2", "3"))]
    out = numbers_from_their_shapes(page, page.get_drawings(), seen, KEY, Reader())
    assert {name for name, _x, _y in out} == {"BEDROOM 2", "GARAGE"}


def test_a_number_read_twice_is_kept_where_its_own_figure_says_it():
    from pb_residential_key_numbers import without_misread_twins
    page = sheet()
    places = [(KEY[k], AT[k][0] + 1, AT[k][1] + 3) for k in ("1", "2", "3")]
    wrong = (KEY["1"], AT["6"][0] + 1, AT["6"][1] + 3)                 # the 6 read as a 1
    out = without_misread_twins(page, page.get_drawings(), [*places, wrong], KEY, Reader())
    assert out == places
    unsure = without_misread_twins(page, page.get_drawings(), [*places, wrong], KEY, Reader(sure=0.8))
    assert unsure == [*places, wrong]
