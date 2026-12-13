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


@pytest.mark.parametrize("issued,expected", [
    ((425.3, 192.0, 425.3, 223.7), "accepted"),
    ((425.3, 192.0, 425.3, 223.6), "accepted"),
    ((426.0, 223.7, 426.0, 247.7), "kept"),
    ((426.0, 230.0, 426.0, 240.0), "ambiguous"),
    ((500.0, 223.7, 500.0, 247.7), "accepted"),
])
def test_issued_aperture_endpoint_and_coverage(issued, expected):
    from pb_drawn_opening_publication import _arbitrate_new_openings
    item = SimpleNamespace(
        label="870", axis="vertical",
        opening_box=(425.3, 223.7, 427.7, 247.7),
    )
    accepted, kept, missing = _arbitrate_new_openings([(3, item)], {3: [issued]})
    assert bool(accepted) == (expected == "accepted")
    assert bool(kept) == (expected == "kept")
    assert bool(missing) == (expected == "ambiguous")


def test_horizontal_aperture_endpoint_is_not_duplicate():
    from pb_drawn_opening_publication import _arbitrate_new_openings
    item = SimpleNamespace(label="870", axis="horizontal",
                           opening_box=(100., 20., 125., 23.))
    accepted, kept, missing = _arbitrate_new_openings(
        [(3, item)], {3: [(75., 21., 100., 21.)]})
    assert accepted == [(3, item)] and not kept and not missing
