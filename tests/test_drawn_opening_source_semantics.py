from types import SimpleNamespace

import pytest

from pb_drawn_opening_publication import _source_opening_kind


@pytest.mark.parametrize("kind,label,leaf,expected", [
    ("door", "870", "hinged", "door"),
    ("door", "870 CSD", "sliding", "door"),
    ("door", "870", None, None),
    ("coded_opening", "2124 CRNR STACK", None, "door"),
    ("coded_opening", "2124 SGD", None, "door"),
    ("coded_opening", "2124 STACK", None, None),
    ("coded_opening", "2124 SLIDER", None, None),
    ("coded_opening", "2124 BIFOLD", None, None),
    ("coded_opening", "2124 CRNR STACK WINDOW", None, None),
])
def test_source_kind_is_not_inferred_from_size(kind, label, leaf, expected):
    assert _source_opening_kind(SimpleNamespace(kind=kind, label=label, leaf=leaf)) == expected
