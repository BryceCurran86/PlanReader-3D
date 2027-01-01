"""A roof pitch is read however the degree sign was typed."""
import pytest

from pb_residential_roof_exterior_costing import _ROOF_PITCH_RE


def pitches(text):
    return [float(m.group(1) or m.group(2)) for m in _ROOF_PITCH_RE.finditer(text)]


@pytest.mark.parametrize("text,pitch", [("Roof @ 3o Pitch", 3), ("30\u00b0 initial pitch", 30), ("ROOF PITCH 22.5\u00b0", 22.5), ("25 DEG ROOF PITCH", 25), ("PITCH: 5\u00ba", 5), ("ROOF SHEETING @ 10\u00b0", 10)])
def test_read(text, pitch):
    assert pitches(text) == [pitch]


@pytest.mark.parametrize("text", ["3o", "95\u00b0", "1000 pitch", "Roof @ 300 centres", "2o bedrooms"])
def test_not_a_pitch(text):
    assert pitches(text) == []
