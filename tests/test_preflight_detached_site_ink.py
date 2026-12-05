"""Detached, unlabelled minor site ink never blocks the building outline.

Synthetic drawings only (no job names, pages or coordinates). Two drafting
styles: filled poché walls on a named wall layer, and unlayered stroke-pair
walls. Kerb lines, bay-line rows and bollards outside the loop are proven
site ink; a detached outbuilding-sized structure, a labelled structure or
anything touching the loop keeps the ABSTAIN.
"""
from __future__ import annotations

from types import SimpleNamespace

from shapely.geometry import Polygon, box

from pb_new_exterior_wall_preflight import (
    _detached_minor_site_bars,
    attempt_source_native_outer_wall_first,
)

T = 10.0


class _Rect(tuple):
    def __new__(cls, x0, y0, x1, y1):
        obj = super().__new__(cls, (x0, y0, x1, y1))
        obj.x0, obj.y0, obj.x1, obj.y1 = x0, y0, x1, y1
        obj.width, obj.height = x1 - x0, y1 - y0
        return obj


def _filled(bounds, layer="Enclosure_WallExternal"):
    x0, y0, x1, y1 = bounds
    return {"layer": layer, "fill": (0.0, 0.0, 0.0), "color": None, "rect": bounds,
            "items": (("re", _Rect(x0, y0, x1, y1)),)}


def _house():
    return [
        _filled((100, 100, 700, 100 + T)), _filled((100, 590, 700, 600)),
        _filled((100, 100, 100 + T, 600)), _filled((690, 100, 700, 600)),
    ]


def _site_strip(bounds):
    # Unlabelled, unlayered site ink drawn in the same fill style as walls.
    return _filled(bounds, layer="")


def _attempt(drawings, words=()):
    return attempt_source_native_outer_wall_first(
        drawings, source_ink_already_scoped=True, source_words=words,
    )


def test_filled_style_kerb_and_bollard_row_do_not_block_the_outline():
    baseline = _attempt(_house())
    site = [_site_strip((760, 120, 769, 400))]  # kerb line along part of one face
    site += [_site_strip((800, 120 + 60 * i, 806, 126 + 60 * i)) for i in range(7)]  # bollards
    attempt = _attempt(_house() + site)
    assert attempt.status == baseline.status
    assert attempt.reason == baseline.reason
    assert attempt.reason != "source_exterior_other_wall_ink_outside_candidate"
    assert attempt.measurement_authorized is False


def test_kerb_longer_than_the_hull_limit_still_abstains():
    attempt = _attempt(_house() + [_site_strip((760, 100, 769, 600))])
    assert attempt.status == "ABSTAINED"
    assert attempt.reason == "source_exterior_other_wall_ink_outside_candidate"


def test_detached_outbuilding_sized_structure_still_abstains():
    # An open-fronted shed / carport: three joined walls, hull well above 1%.
    shed = [
        _filled((800, 150, 900, 150 + T)), _filled((800, 290, 900, 300)),
        _filled((890, 150, 900, 300)),
    ]
    attempt = _attempt(_house() + shed)
    assert attempt.status == "ABSTAINED"
    assert attempt.reason == "source_exterior_other_wall_ink_outside_candidate"


def test_small_band_on_an_authenticated_wall_layer_still_abstains():
    attempt = _attempt(_house() + [_filled((760, 120, 769, 400))])
    assert attempt.status == "ABSTAINED"
    assert attempt.reason == "source_exterior_other_wall_ink_outside_candidate"


def test_labelled_small_structure_still_abstains():
    attempt = _attempt(
        _house() + [_site_strip((780, 190, 990, 193))],
        words=((800, 189, 850, 194, "GARAGE"),),
    )
    assert attempt.status == "ABSTAINED"
    assert attempt.reason == "source_exterior_other_wall_ink_outside_candidate"


# --- helper-level checks on stroke-pair style bars (unlayered, unfilled) ---

def _bar(bounds, pid):
    return SimpleNamespace(polygon=box(*bounds), path_index=pid, layer="",
                           native_path_indices=lambda pid=pid: (pid,))


def _stroke_pair_loop():
    ring = Polygon(
        [(0, 0), (600, 0), (600, 500), (0, 500)],
        [[(6, 6), (594, 6), (594, 494), (6, 494)]],
    )
    return ring


def test_stroke_style_bay_line_row_is_detached_site_ink():
    outer = _stroke_pair_loop()
    row = [_bar((700, 20 + 50 * i, 706, 50 + 50 * i), i) for i in range(8)]
    proven = _detached_minor_site_bars(outer, row)
    assert proven == {id(b) for b in row}


def test_stroke_style_band_touching_the_loop_is_not_site_ink():
    outer = _stroke_pair_loop()
    stub = [_bar((600, 200, 680, 206), 1)]
    assert _detached_minor_site_bars(outer, stub) == set()


def test_large_detached_component_is_not_site_ink():
    outer = _stroke_pair_loop()
    # A long L of joined bands enclosing a large hull (a wing or boundary wall).
    wing = [_bar((700, 0, 706, 500), 1), _bar((700, 494, 1000, 500), 2)]
    assert _detached_minor_site_bars(outer, wing) == set()
