"""Detached, unlabelled minor site ink never blocks the building outline.

Synthetic drawings only (no job names, pages or coordinates). Two drafting
styles: filled poché walls on a named wall layer, and unlayered stroke-pair
walls. Outside ink is proven site ink only with a POSITIVE native witness (a printed
site term, or a code the page legend defines as a site element). Unlabelled,
ambiguous, outbuilding-sized, labelled or loop-touching ink keeps the ABSTAIN.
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


# Legend block: code alone on the first line, definition on the next line.
_LEGEND = (
    (1000, 100, 1012, 108, "KY", 90, 0, 0),
    (1000, 110, 1040, 118, "CONCRETE", 90, 1, 0),
    (1042, 110, 1070, 118, "KERB", 90, 1, 1),
    (1000, 130, 1012, 138, "WS", 91, 0, 0),
    (1000, 140, 1040, 148, "WHEEL", 91, 1, 0),
    (1042, 140, 1070, 148, "STOP", 91, 1, 1),
)


def _code(text, x, y, block):
    return (x, y, x + 10, y + 6, text, block, 0, 0)


def test_filled_style_kerb_and_wheel_stop_row_do_not_block_the_outline():
    baseline = _attempt(_house())
    site = [_site_strip((760, 120, 769, 400))]  # kerb line along part of one face
    site += [_site_strip((800, 120 + 60 * i, 806, 126 + 60 * i)) for i in range(7)]  # wheel stops
    words = _LEGEND + (_code("KY", 772, 250, 200),) + tuple(
        _code("WS", 810, 120 + 60 * i, 300 + i) for i in range(7)
    )
    attempt = _attempt(_house() + site, words)
    assert attempt.status == baseline.status
    assert attempt.reason == baseline.reason
    assert attempt.reason != "source_exterior_other_wall_ink_outside_candidate"
    assert attempt.measurement_authorized is False


def test_unlabelled_detached_small_ink_still_abstains():
    # Same geometry as the positive case, but no native site witness.
    site = [_site_strip((760, 120, 769, 400))]
    attempt = _attempt(_house() + site, _LEGEND)
    assert attempt.status == "ABSTAINED"
    assert attempt.reason == "source_exterior_other_wall_ink_outside_candidate"


def test_small_unlabelled_detached_enclosure_still_abstains():
    hut = [
        _site_strip((800, 150, 830, 153)), _site_strip((800, 177, 830, 180)),
        _site_strip((800, 150, 803, 180)), _site_strip((827, 150, 830, 180)),
    ]
    attempt = _attempt(_house() + hut, _LEGEND)
    assert attempt.status == "ABSTAINED"


def test_short_structural_wall_beside_a_kerb_code_is_ambiguous():
    words = _LEGEND + (_code("KY", 772, 250, 200), (772, 270, 812, 276, "WALL", 201, 0, 0))
    attempt = _attempt(_house() + [_site_strip((760, 240, 769, 300))], words)
    assert attempt.status == "ABSTAINED"
    assert attempt.reason == "source_exterior_other_wall_ink_outside_candidate"


def test_kerb_longer_than_the_hull_limit_still_abstains():
    words = _LEGEND + (_code("KY", 772, 250, 200),)
    attempt = _attempt(_house() + [_site_strip((760, 100, 769, 600))], words)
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


def test_stroke_style_wheel_stop_row_is_detached_site_ink():
    outer = _stroke_pair_loop()
    row = [_bar((700, 20 + 50 * i, 706, 50 + 50 * i), i) for i in range(8)]
    words = _LEGEND + tuple(_code("WS", 712, 30 + 50 * i, 400 + i) for i in range(8))
    assert _detached_minor_site_bars(outer, row, (), words) == {id(b) for b in row}
    # Without the witness the same row is not proven.
    assert _detached_minor_site_bars(outer, row, (), _LEGEND) == set()


def test_stroke_style_column_code_makes_the_component_ambiguous():
    outer = _stroke_pair_loop()
    row = [_bar((700, 20, 706, 50), 1)]
    words = _LEGEND + (
        _code("WS", 712, 30, 400),
        (712, 40, 722, 46, "COL", 401, 0, 0), (712, 60, 760, 66, "COLUMN", 401, 1, 0),
    )
    assert _detached_minor_site_bars(outer, row, (), words) == set()


def test_legend_definitions_two_layouts():
    from pb_source_site_element_witness import legend_definitions

    same_line = ((0, 0, 10, 6, "KY", 1, 0, 0), (12, 0, 40, 6, "KERB", 1, 0, 1))
    defs = legend_definitions(_LEGEND + same_line)
    assert any("KERB" in d for d in defs["KY"])
    assert any("WHEEL STOP" in d for d in defs["WS"])


def test_stroke_style_band_touching_the_loop_is_not_site_ink():
    outer = _stroke_pair_loop()
    stub = [_bar((600, 200, 680, 206), 1)]
    words = _LEGEND + (_code("KY", 640, 210, 500),)
    assert _detached_minor_site_bars(outer, stub, (), words) == set()


def test_large_detached_component_is_not_site_ink():
    outer = _stroke_pair_loop()
    # A long L of joined bands enclosing a large hull (a wing or boundary wall).
    wing = [_bar((700, 0, 706, 500), 1), _bar((700, 494, 1000, 500), 2)]
    words = _LEGEND + (_code("KY", 712, 250, 500),)
    assert _detached_minor_site_bars(outer, wing, (), words) == set()


# ---- paint inheritance, external-service vocabulary and legend-table words ----

_KERB_PAINT = (0.98, 0.86, 0.08)
_GREY = (0.8, 0.8, 0.8)


def _paint(bounds, colour):
    x0, y0, x1, y1 = bounds
    return {"layer": "", "fill": colour, "color": None, "rect": _Rect(x0, y0, x1, y1),
            "items": (("re", _Rect(x0, y0, x1, y1)),)}


def _kerb_and_ramp_piece(colour=_KERB_PAINT, ramp_label=()):
    """A named kerb run and an unnamed ramp-edge piece 120 pt away, both on the same kerb paint."""
    kerb = _bar((700, 20, 706, 200), 1)
    piece = _bar((700, 330, 720, 336), 2)
    words = _LEGEND + (_code("KY", 712, 100, 500),) + tuple(ramp_label)
    paint = [_paint((694, 20, 712, 200), colour), _paint((694, 320, 730, 345), colour)]
    return kerb, piece, words, paint


def test_an_unnamed_piece_on_the_named_kerbs_own_paint_is_site_ink():
    outer = _stroke_pair_loop()
    kerb, piece, words, paint = _kerb_and_ramp_piece()
    assert _detached_minor_site_bars(outer, [kerb, piece], (), words) == {id(kerb)}  # no paint given: unnamed stays
    assert _detached_minor_site_bars(outer, [kerb, piece], (), words, paint) == {id(kerb), id(piece)}


def test_filled_style_kerb_paint_inheritance_through_the_full_attempt():
    site_kerb = _site_strip((760, 120, 769, 300))
    piece = _site_strip((760, 400, 769, 520))
    paint = [_paint((754, 120, 775, 300), _KERB_PAINT), _paint((754, 395, 775, 525), _KERB_PAINT)]
    words = _LEGEND + (_code("KY", 772, 200, 200),)
    without = _attempt(_house() + [site_kerb, piece], words)
    assert without.reason == "source_exterior_other_wall_ink_outside_candidate"
    attempt = _attempt(_house() + [site_kerb, piece] + paint, words)
    assert attempt.reason != "source_exterior_other_wall_ink_outside_candidate"
    assert attempt.measurement_authorized is False


def test_neutral_grey_paint_is_never_a_site_code():
    outer = _stroke_pair_loop()
    kerb, piece, words, paint = _kerb_and_ramp_piece(colour=_GREY)
    assert _detached_minor_site_bars(outer, [kerb, piece], (), words, paint) == {id(kerb)}


def test_paint_used_mainly_on_the_building_is_not_inherited():
    outer = _stroke_pair_loop()
    kerb, piece, words, paint = _kerb_and_ramp_piece()
    building_paint = [_paint((10, 10, 590, 490), _KERB_PAINT)]  # same colour floods the building
    assert _detached_minor_site_bars(outer, [kerb, piece], (), words, paint + building_paint) == {id(kerb)}


def test_an_ambiguous_piece_never_inherits_paint():
    outer = _stroke_pair_loop()
    kerb, piece, words, paint = _kerb_and_ramp_piece(
        ramp_label=((722, 330, 760, 336, "COLUMN", 600, 0, 0),))
    assert _detached_minor_site_bars(outer, [kerb, piece], (), words, paint) == {id(kerb)}


def test_paint_alone_without_a_named_site_element_proves_nothing():
    outer = _stroke_pair_loop()
    _kerb, piece, _words, paint = _kerb_and_ramp_piece()
    assert _detached_minor_site_bars(outer, [piece], (), _LEGEND, paint) == set()


def test_a_legend_defined_external_service_is_site_ink():
    outer = _stroke_pair_loop()
    pit = [_bar((700, 20, 720, 40), 1)]
    legend = ((1000, 200, 1012, 208, "BT", 92, 0, 0), (1000, 210, 1060, 218, "BUCKET", 92, 1, 0),
              (1062, 210, 1090, 218, "TRAP", 92, 1, 1))
    assert _detached_minor_site_bars(outer, pit, (), legend + (_code("BT", 724, 30, 700),)) == {id(pit[0])}
    assert _detached_minor_site_bars(outer, pit, (), legend) == set()


def test_the_legend_tables_own_entries_do_not_label_a_band_beside_it():
    outer = _stroke_pair_loop()
    band = [_bar((990, 120, 1015, 126), 1)]  # drawn right under the legend table's KY/WS entries
    assert _detached_minor_site_bars(outer, band, (), _LEGEND) == set()


# ---- a detached genuine outbuilding is never site ink, whatever is printed beside it ----

def _hut(make, x=800, y=150, side=30, t=3):
    return [make((x, y, x + side, y + t), 0), make((x, y + side - t, x + side, y + side), 1),
            make((x, y, x + t, y + side), 2), make((x + side - t, y, x + side, y + side), 3)]


def test_filled_style_small_enclosure_beside_a_kerb_code_still_abstains():
    # A bin store or meter hut: four joined walls around a space wider than a wall, under the 1% hull limit,
    # with a kerb code printed within reach. The code witnesses a kerb, not the enclosure.
    hut = _hut(lambda b, _i: _site_strip(b))
    words = _LEGEND + (_code("KY", 835, 160, 200),)
    attempt = _attempt(_house() + hut, words)
    # End to end, a closed painted enclosure already fails the unique-perimeter gate before the site-ink helper;
    # the helper-level guard below covers enclosures that reach it.
    assert attempt.status == "ABSTAINED"
    assert attempt.measurement_authorized is False


def test_stroke_style_small_enclosure_beside_site_codes_is_not_site_ink():
    outer = _stroke_pair_loop()
    hut = _hut(_bar, x=700, y=20)
    words = _LEGEND + (_code("KY", 735, 30, 500), _code("WS", 735, 45, 501))
    assert _detached_minor_site_bars(outer, hut, (), words) == set()
    # The same bars laid end to end as an open kerb run, same code, are site ink.
    run = [_bar((700 + 30 * i, 20, 730 + 30 * i, 23), i) for i in range(4)]
    assert _detached_minor_site_bars(outer, run, (), _LEGEND + (_code("KY", 735, 30, 500),)) == {id(b) for b in run}


def test_an_enclosure_never_inherits_site_paint():
    from types import SimpleNamespace as NS
    outer = _stroke_pair_loop()
    kerb = [_bar((700, 300, 706, 400), 10)]
    hut = _hut(_bar, x=760, y=320)
    paint = [{"fill": (0.9, 0.2, 0.2), "rect": (690, 290, 800, 410),
              "items": (("re", NS(x0=690, y0=290, x1=800, y1=410)),)}]
    words = _LEGEND + (_code("KY", 712, 350, 500),)
    proven = _detached_minor_site_bars(outer, kerb + hut, (), words, paint)
    assert proven == {id(b) for b in kerb}


# ---- near-touch and rotated geometry: a band drafted against the building stays attached ----

def _rot(shape, deg=30.0):
    from shapely import affinity
    return affinity.rotate(shape, deg, origin=(300, 250))


def _rbar(shape, pid):
    return SimpleNamespace(polygon=shape, path_index=pid, layer="",
                           native_path_indices=lambda pid=pid: (pid,))


def test_stroke_style_band_stopping_a_seam_short_of_the_loop_is_attached():
    outer = _stroke_pair_loop()
    for gap in (0.5, 2.0, 5.9):                                        # within one wall band (6) of the loop
        stub = [_bar((600 + gap, 200, 680, 206), 1)]
        words = _LEGEND + (_code("KY", 640, 210, 500),)
        assert _detached_minor_site_bars(outer, stub, (), words) == set(), gap


def test_stroke_style_band_beyond_one_wall_band_is_still_proven():
    outer = _stroke_pair_loop()
    kerb = [_bar((630, 200, 700, 206), 1)]                             # 30 clear of the loop: a genuine detached kerb
    words = _LEGEND + (_code("KY", 660, 210, 500),)
    assert _detached_minor_site_bars(outer, kerb, (), words) == {id(kerb[0])}


def test_rotated_plan_near_touch_band_is_attached_and_detached_row_is_proven():
    outer = _rot(_stroke_pair_loop())
    stub = [_rbar(_rot(box(602, 200, 680, 206)), 1)]                   # a 2-unit seam, rotated with the plan
    bx0, by0, bx1, by1 = stub[0].polygon.bounds
    words = _LEGEND + (_code("KY", (bx0 + bx1) / 2, (by0 + by1) / 2, 500),)
    assert _detached_minor_site_bars(outer, stub, (), words) == set()
    row = [_rbar(_rot(box(700, 20 + 50 * i, 706, 50 + 50 * i)), i) for i in range(8)]
    codes = []
    for i, b in enumerate(row):
        x0, y0, x1, y1 = b.polygon.bounds
        codes.append(_code("WS", x1 + 2, (y0 + y1) / 2 - 3, 400 + i))
    assert _detached_minor_site_bars(outer, row, (), _LEGEND + tuple(codes)) == {id(b) for b in row}


def test_filled_style_band_a_seam_off_the_house_keeps_the_abstain():
    # A wall drafted against the house with a hairline seam, beside a kerb code: still structural, still blocks.
    house = _house()
    base = _attempt(house)
    stub = _site_strip((701, 300, 780, 300 + T))
    words = _LEGEND + (_code("KY", 740, 300 + T + 2, 500),)
    near = _attempt(house + [stub], words)
    assert base.status == "CANDIDATE"
    assert near.status == "ABSTAINED" and near.reason == "source_exterior_other_wall_ink_outside_candidate"
    far = _attempt(house + [_site_strip((760, 300, 840, 300 + T))], _LEGEND + (_code("KY", 800, 300 + T + 2, 500),))
    assert (far.status, far.reason) == (base.status, base.reason)
