"""Shopfront / curtain-wall glazing runs close the exterior shell (topology only).

Synthetic drawings only: no job names, pages, coordinates or expected values.
Two drafting styles: a two-line glazing band with mullion breaks, and a
four-line frame band (glass + frame faces) with an opening on one track.
"""
from __future__ import annotations

from types import SimpleNamespace

from shapely.geometry import box

from pb_new_exterior_wall_preflight import (
    _has_room_sized_void,
    _hairline_wall_seams,
)
from pb_source_shopfront_glazing_continuity import (
    detect_exterior_shopfront_glazing_bridges,
)

WALL_T = 6.0


def _line(x0, y0, x1, y1, color=(0.0, 0.0, 0.0), width=0.48, dashes="[] 0"):
    return {"items": [("l", (x0, y0), (x1, y1))], "color": color, "width": width, "dashes": dashes}


def _bar(x0, y0, x1, y1, pid):
    return SimpleNamespace(polygon=box(x0, y0, x1, y1), path_index=pid, layer="")


def _panels(axis, coords, lo, hi, panel=60.0, gap=3.0, skip=()):
    rows = []
    for c in coords:
        s = lo
        while s < hi:
            e = min(s + panel, hi)
            if not any(a <= s and e <= b for a, b in skip if c == coords[-1]):
                rows.append(_line(s, c, e, c) if axis == "h" else _line(c, s, c, e))
            s = e + gap
    return rows


def _word(text, x, y):
    return (x - 6, y - 4, x + 6, y + 4, text, 0, 0, 0)


def _horizontal_scene(**kw):
    # Wall bands at both ends of a glazing run along y 100..105.
    bars = [_bar(0, 99, 100, 99 + WALL_T, 1), _bar(400, 99, 500, 99 + WALL_T, 2)]
    rows = _panels("h", (100.0, 104.0), 100.0, 400.0, **kw)
    return rows, bars


def test_two_line_glazing_run_with_mullions_bridges_between_hosts():
    rows, bars = _horizontal_scene()
    out = detect_exterior_shopfront_glazing_bridges(rows, [_word("W01", 250, 120)], wall_bars=bars)
    assert len(out) == 1
    b = out[0]
    assert b.axis == "h" and {b.left_host_path_id, b.right_host_path_id} == {1, 2}
    x0, y0, x1, y1 = b.bounds_pdf_pts
    assert x0 <= 100.5 and x1 >= 399.5 and y0 == 100.0 and y1 == 104.0
    assert b.physical_wall_authenticated is False and b.measurement_authorized is False


def test_vertical_four_track_frame_with_door_on_one_track():
    bars = [_bar(99, 0, 99 + WALL_T + 4, 100, 7), _bar(99, 500, 99 + WALL_T + 4, 600, 8)]
    # Outer track interrupted for a door (200..320); inner tracks continue.
    rows = _panels("v", (100.0, 102.0, 106.0), 100.0, 500.0)
    rows += [r for r in _panels("v", (108.0,), 100.0, 500.0)
             if not (200 <= r["items"][0][1][1] <= 320)]
    out = detect_exterior_shopfront_glazing_bridges(rows, [_word("W02", 125, 300)], wall_bars=bars)
    assert len(out) == 1 and out[0].axis == "v"
    assert {out[0].left_host_path_id, out[0].right_host_path_id} == {7, 8}


def test_no_window_code_beside_run_is_not_bridged():
    rows, bars = _horizontal_scene()
    assert detect_exterior_shopfront_glazing_bridges(rows, [_word("D01", 250, 120)], wall_bars=bars) == ()
    assert detect_exterior_shopfront_glazing_bridges(rows, [_word("W01", 250, 300)], wall_bars=bars) == ()


def test_continuous_double_line_without_mullions_is_not_glazing():
    bars = [_bar(0, 99, 100, 105, 1), _bar(400, 99, 500, 105, 2)]
    rows = [_line(100, 100, 400, 100), _line(100, 104, 400, 104)]
    assert detect_exterior_shopfront_glazing_bridges(rows, [_word("W01", 250, 120)], wall_bars=bars) == ()


def test_run_with_one_open_end_is_not_bridged():
    rows, bars = _horizontal_scene()
    out = detect_exterior_shopfront_glazing_bridges(rows, [_word("W01", 250, 120)], wall_bars=bars[:1])
    assert out == ()


def test_grey_or_dashed_tracks_are_not_glazing():
    bars = [_bar(0, 99, 100, 105, 1), _bar(400, 99, 500, 105, 2)]
    for kw in ({"color": (0.5, 0.5, 0.5)}, {"dashes": "[3 2] 0"}):
        rows = [dict(r, **kw) for r in _panels("h", (100.0, 104.0), 100.0, 400.0)]
        assert detect_exterior_shopfront_glazing_bridges(rows, [_word("W01", 250, 120)], wall_bars=bars) == ()


def test_wall_band_lines_inside_a_bar_are_never_a_glazing_run():
    # Panelled face lines drawn ON a wall band (inside the bar) are wall, not glass.
    bars = [_bar(0, 99, 500, 105, 1)]
    rows = _panels("h", (100.0, 104.0), 100.0, 400.0)
    assert detect_exterior_shopfront_glazing_bridges(rows, [_word("W01", 250, 120)], wall_bars=bars) == ()


def test_hairline_seam_joins_two_abutting_bands_only():
    a, b = _bar(0, 0, 100, 6, 1), _bar(100.3, 0, 200, 6, 2)
    far = _bar(0, 50, 100, 56, 3)
    seams = _hairline_wall_seams([a, b, far])
    assert len(seams) == 1
    from shapely.ops import unary_union
    joined = unary_union([a.polygon, b.polygon, *seams])
    assert joined.geom_type == "Polygon"
    gap = _bar(0, 0, 100, 6, 4), _bar(101.0, 0, 200, 6, 5)
    assert _hairline_wall_seams(list(gap)) == []


def test_room_sized_void_versus_pinholes():
    from shapely.ops import unary_union
    ring = [_bar(0, 0, 200, 6, 1), _bar(0, 194, 200, 200, 2), _bar(0, 0, 6, 200, 3), _bar(194, 0, 200, 200, 4)]
    union = unary_union([b.polygon for b in ring])
    assert _has_room_sized_void(union, ring)
    pin = box(0, 0, 20, 20).difference(box(9, 9, 11, 11))
    bars = [SimpleNamespace(polygon=box(0, 0, 100, 6), path_index=1)]
    assert not _has_room_sized_void(pin, bars)


def test_structural_grid_line_pair_is_not_glazing():
    # Coloured dash-dot grid lines (one per axis line, panel-broken by the
    # dash pattern) between two walls never form a glazing band.
    bars = [_bar(0, 99, 100, 105, 1), _bar(400, 99, 500, 105, 2)]
    red = (0.8, 0.0, 0.0)
    rows = [dict(r, color=red, dashes="[12 3 2 3] 0") for r in _panels("h", (100.0, 104.0), 100.0, 400.0, panel=12.0)]
    assert detect_exterior_shopfront_glazing_bridges(rows, [_word("W01", 250, 120)], wall_bars=bars) == ()


def test_fixture_bench_band_hosted_at_one_end_is_not_glazing():
    # A panelled bench/cabinet run leaving a wall into the room: one host only.
    bars = [_bar(0, 99, 100, 105, 1)]
    rows = _panels("h", (100.0, 104.0), 100.0, 260.0, panel=40.0)
    assert detect_exterior_shopfront_glazing_bridges(rows, [_word("W01", 180, 120)], wall_bars=bars) == ()


def test_one_tag_claimed_by_two_parallel_bands_is_ambiguous():
    # Two panelled bands both spanning the same pair of wall bands, with one
    # tag between them: neither band is named by it, so nothing is emitted.
    bars = [_bar(0, 99, 100, 140, 1), _bar(400, 99, 500, 140, 2)]
    rows = _panels("h", (100.0, 104.0), 100.0, 400.0) + _panels("h", (130.0, 134.0), 100.0, 400.0)
    assert detect_exterior_shopfront_glazing_bridges(rows, [_word("W01", 250, 117)], wall_bars=bars) == ()
    # A tag reachable from only one band still bridges that band.
    out = detect_exterior_shopfront_glazing_bridges(rows, [_word("W01", 250, 70)], wall_bars=bars)
    assert len(out) == 1 and out[0].bounds_pdf_pts[1] == 100.0


def _three_pane_window(move=lambda x, y: (x, y), axis="h", middle=True):
    """Two hosts, three panes of two close glass lines, and the middle pane read by the collectors as a wall band."""
    def put(x0, y0, x1, y1):
        a, b = move(x0, y0), move(x1, y1)
        pts = (*a, *b) if axis == "h" else (a[1], a[0], b[1], b[0])
        return min(pts[0], pts[2]), min(pts[1], pts[3]), max(pts[0], pts[2]), max(pts[1], pts[3])

    rows = []
    for lo, hi in ((100, 164), (167, 232), (235, 300)):
        rows += [_line(*put(lo, y, hi, y)) for y in (102.0, 104.0)]
    bars = [_bar(*put(0, 99, 100, 107), 1), _bar(*put(300, 99, 400, 107), 2)]
    if middle:
        bars.append(_bar(*put(167, 101, 232, 107), 3))
    x0, y0, x1, y1 = put(195, 118, 205, 122)
    return rows, bars, [_word("W01", (x0 + x1) / 2, (y0 + y1) / 2)]


def test_a_pane_misread_as_a_wall_band_does_not_cut_the_window():
    for axis in ("h", "v"):
        for move in (lambda x, y: (x, y), lambda x, y: (500 - x, y), lambda x, y: (x + 37.3, y + 11.9)):
            rows, bars, words = _three_pane_window(move, axis)
            before = repr((rows, words))
            found, = detect_exterior_shopfront_glazing_bridges(rows, words, wall_bars=bars)
            assert {found.left_host_path_id, found.right_host_path_id} == {1, 2}
            again, = detect_exterior_shopfront_glazing_bridges(rows, words, wall_bars=bars[::-1])
            assert again.bounds_pdf_pts == found.bounds_pdf_pts and repr((rows, words)) == before
            plain_rows, plain_bars, _ = _three_pane_window(move, axis, middle=False)
            plain, = detect_exterior_shopfront_glazing_bridges(plain_rows, words, wall_bars=plain_bars)
            assert plain.bounds_pdf_pts == found.bounds_pdf_pts


def test_a_real_wall_between_two_windows_still_cuts_the_run():
    rows, bars, words = _three_pane_window()
    # the same band, but the two lines are its own faces: nothing is drawn inside it
    solid = [*bars[:2], _bar(167, 102, 232, 104, 3)]
    assert detect_exterior_shopfront_glazing_bridges(rows, words, wall_bars=solid) == ()
    # a wall longer than the pane, so the glass lines do not stop with it
    longer = [*bars[:2], _bar(160, 101, 240, 107, 3)]
    assert detect_exterior_shopfront_glazing_bridges(rows, words, wall_bars=longer) == ()
    # the neighbours are further away than a mullion
    apart = [r for r in rows if r["items"][0][1][0] == 167] + [
        _line(lo, y, hi, y) for y in (102.0, 104.0) for lo, hi in ((100, 160), (239, 300))]
    assert detect_exterior_shopfront_glazing_bridges(apart, words, wall_bars=bars) == ()


def test_nonfinite_glazing_stroke_metadata_is_not_evidence():
    rows, bars = _horizontal_scene()
    for field, value in (("width", float("nan")), ("width", None),
                         ("width", 10 ** 10000),
                         ("color", (float("nan"), 0, 0)),
                         ("color", (10 ** 10000, 0, 0))):
        corrupt = [dict(row, **{field: value}) for row in rows]
        assert not detect_exterior_shopfront_glazing_bridges(
            corrupt, [_word("W01", 250, 120)], wall_bars=bars)


def test_equidistant_competing_structural_hosts_abstain():
    rows, bars = _horizontal_scene()
    bars.append(_bar(0, 98, 100, 106, 3))
    for candidates in (bars, bars[::-1]):
        assert not detect_exterior_shopfront_glazing_bridges(
            rows, [_word("W01", 250, 120)], wall_bars=candidates)


def test_same_source_path_cannot_own_both_glazing_hosts():
    rows, bars = _horizontal_scene()
    bars[1].path_index = bars[0].path_index
    assert not detect_exterior_shopfront_glazing_bridges(
        rows, [_word("W01", 250, 120)], wall_bars=bars)


def test_overlapping_composite_host_path_ownership_abstains():
    rows, bars = _horizontal_scene()
    bars[0].native_path_indices = lambda: (1, 7)
    bars[1].native_path_indices = lambda: (2, 7)
    assert not detect_exterior_shopfront_glazing_bridges(
        rows, [_word("W01", 250, 120)], wall_bars=bars)


def test_invalid_composite_host_path_abstains():
    rows, bars = _horizontal_scene()
    bars[0].native_path_indices = lambda: (1, -1)
    assert not detect_exterior_shopfront_glazing_bridges(
        rows, [_word("W01", 250, 120)], wall_bars=bars)


def test_shared_frontage_run_does_not_claim_the_first_window_or_absorb_door():
    rows, bars = _horizontal_scene()
    first = _word("W01", 180, 120)
    second = _word("W02", 320, 120)
    entrance = _word("D01", 250, 82)
    for labels in ([first, second], [second, first],
                   [first, entrance], [entrance, first]):
        assert not detect_exterior_shopfront_glazing_bridges(rows, labels, wall_bars=bars)
    # A duplicated extraction of the exact same native word is harmless.
    assert len(detect_exterior_shopfront_glazing_bridges(rows, [first, first], wall_bars=bars)) == 1
    # A different opening beyond the run cannot veto this unique assembly.
    assert len(detect_exterior_shopfront_glazing_bridges(
        rows, [first, _word("D01", 470, 120)], wall_bars=bars)) == 1


def test_two_independently_hosted_panel_runs_keep_separate_window_tags():
    # A true solid wall separates the two source-defined glazing runs.
    rows = _panels("v", (102., 106.), 100., 400.) + _panels("v", (102., 106.), 450., 750.)
    bars = [_bar(100, 0, 108, 100, 40), _bar(100, 400, 108, 450, 41),
            _bar(100, 750, 108, 850, 42)]
    tags = [_word("W01", 125, 250), _word("W02", 125, 600)]
    for words in (tags, tags[::-1]):
        bridges = detect_exterior_shopfront_glazing_bridges(rows, words, wall_bars=bars)
        assert {b.label_text for b in bridges} == {"W01", "W02"}
        assert all(not b.physical_wall_authenticated and not b.measurement_authorized for b in bridges)
