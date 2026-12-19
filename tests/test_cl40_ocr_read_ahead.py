"""CL40: reading sheets ahead gives the reading of exactly the same pixels, once."""
import queue

import numpy as np

import pb_parallel_ocr_reads as ocr


class Engine:
    def __init__(self):
        self.calls = []

    def __call__(self, image):
        self.calls.append(int(image[0, 0]))
        return ("read", int(image[0, 0]), image.shape)


def reader(count=2):
    r = ocr.ParallelReader.__new__(ocr.ParallelReader)
    engine = Engine()
    r._engines, r._idle = [engine] * count, queue.Queue()
    for _ in range(count):
        r._idle.put(engine)
    r._ahead, r._ahead_bytes, r._ahead_workers = {}, 0, None
    return r, engine


def image(value, shape=(4, 6)):
    return np.full(shape, value, dtype=np.uint8)


def test_the_same_pixels_are_read_once():
    r, engine = reader()
    r.begin([image(1), image(2), image(1)])
    assert r.read_all([image(1), image(2), image(3)]) == [("read", v, (4, 6)) for v in (1, 2, 3)]
    assert sorted(engine.calls) == [1, 2, 3]
    assert (r._ahead, r._ahead_bytes) == ({}, 0)


def test_other_pixels_or_shape_get_their_own_reading():
    r, _engine = reader()
    r.begin([image(1)])
    assert r(image(1, (6, 4))) == ("read", 1, (6, 4))
    assert r(image(9)) == ("read", 9, (4, 6))


def test_waiting_images_stay_inside_the_memory_limit(monkeypatch):
    monkeypatch.setattr(ocr, "MAX_AHEAD_BYTES", 30)
    r, engine = reader()
    r.begin([image(1), image(2)])
    assert len(r._ahead) == 1 and r._ahead_bytes == 24
    assert r(image(2)) == ("read", 2, (4, 6))
    r.forget_ahead()
    assert (r._ahead, r._ahead_bytes) == ({}, 0)
