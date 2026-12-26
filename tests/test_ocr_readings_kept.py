"""A text reading is kept by the image's own pixels, comes back exactly, and is only kept once the app asks for it."""
from types import SimpleNamespace

import numpy as np
import pytest

import pb_ocr_readings_kept as kept


@pytest.fixture
def folder(tmp_path, monkeypatch):
    monkeypatch.setattr(kept, "_reader_identity", lambda: "models-1")
    kept.keep_in(tmp_path / "readings")
    yield tmp_path / "readings"
    kept.keep_in(None)


class Engine:
    def __init__(self, found=True):
        self.reads, self.found = 0, found

    def __call__(self, image):
        self.reads += 1
        if not self.found:
            return SimpleNamespace(boxes=None, txts=None, scores=None)
        return SimpleNamespace(boxes=np.array([[[0.5, 1], [9, 1], [9, 7], [0.5, 7]]], dtype=np.float32), txts=("22.5° ROOF",), scores=(0.98765432,))


IMAGE = np.zeros((20, 30, 3), dtype=np.uint8)


def test_the_same_image_is_read_once_and_comes_back_exactly(folder):
    engine = Engine()
    first, again = kept.read(engine, IMAGE, "a"), kept.read(engine, IMAGE.copy(), "a")
    assert engine.reads == 1 and again.txts == first.txts and again.scores == first.scores
    assert again.boxes.dtype == first.boxes.dtype and np.array_equal(again.boxes, first.boxes)


def test_one_pixel_other_settings_or_new_models_are_read_afresh(folder, monkeypatch):
    engine, other = Engine(), IMAGE.copy()
    other[3, 3] = 1
    kept.read(engine, IMAGE, "a")
    kept.read(engine, other, "a")
    kept.read(engine, IMAGE, "b")
    monkeypatch.setattr(kept, "_reader_identity", lambda: "models-2")
    kept.read(engine, IMAGE, "a")
    assert engine.reads == 4


def test_an_empty_sheet_is_kept_as_empty_and_a_damaged_file_is_read_again(folder):
    engine = Engine(found=False)
    kept.read(engine, IMAGE, "a")
    assert kept.read(engine, IMAGE, "a").txts is None and engine.reads == 1
    next(folder.glob("*.npz")).write_bytes(b"broken")
    assert kept.read(engine, IMAGE, "a").txts is None and engine.reads == 2


def test_nothing_is_kept_until_the_app_asks_and_the_folder_stays_small(tmp_path, monkeypatch):
    engine = Engine()
    kept.keep_in(None)
    kept.read(engine, IMAGE, "a")
    kept.read(engine, IMAGE, "a")
    assert engine.reads == 2
    monkeypatch.setattr(kept, "_reader_identity", lambda: "models-1")
    monkeypatch.setattr(kept, "MOST_BYTES", 1500)
    kept.keep_in(tmp_path / "r")
    try:
        for i in range(6):
            kept.read(engine, np.full((4, 4, 3), i, dtype=np.uint8), "a")
        assert 1 <= len(list((tmp_path / "r").glob("*.npz"))) < 6
    finally:
        kept.keep_in(None)
