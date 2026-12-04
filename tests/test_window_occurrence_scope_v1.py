from types import SimpleNamespace

import pytest

from pb_source_window_footprint_continuity import (
    _compatible_window_owners,
    _window_label_already_covered,
)


@pytest.mark.parametrize("axis, aperture, near, remote", [
    ("h", (10, 20, 50, 24), (26, 26, 34, 30), (126, 26, 134, 30)),
    ("v", (20, 10, 24, 50), (26, 26, 30, 34), (26, 126, 30, 134)),
])
def test_repeated_window_codes_resolve_by_occurrence(axis, aperture, near, remote):
    existing = [SimpleNamespace(label_text="ASW", axis=axis, bounds_pdf_pts=aperture)]
    assert _window_label_already_covered(" asw ", near, existing)
    assert not _window_label_already_covered("ASW", remote, existing)
    assert not _window_label_already_covered("SGW", near, existing)


@pytest.mark.parametrize("rows, ids, expected", [
    ([{"viewport_id": "a"}, {"source_viewport_id": "a"}, {}], (0, 1, 2), True),
    ([{"viewport_id": "a"}, {"source_viewport_id": "b"}], (0, 1), False),
    ([{}, {}], (0, 1), True),
    ([{}], (0, -1), False),
    ([{}], (0, 1), False),
    ([{}], (True,), False),
    ([{}, None], (0, 1), False),
])
def test_window_owner_scope(rows, ids, expected):
    assert _compatible_window_owners(rows, ids) is expected
