"""Detour collapse on two structurally different REAL plans (committed native-vector snapshots).

The Baghau single-classroom floor plan (A3, light-weight pen, round columns drawn as arc chords) and the Dungicha
three-classroom block (A1, heavier pen, long continuous wall runs with sub-millipoint ink steps) are the repository's
committed PyMuPDF ``get_drawings()`` snapshots. Every face of the polygonised wall ink is, by construction, bounded
only by painted wall ink, so the collapse must:

* give the same ring whichever vertex the caller starts at and whichever direction it walks; and
* never collapse a face whose every edge is painted (it does not invent or remove walls).

On the previous main the same faces gave start/direction dependent results (11 of the 15 faces audited here) and
collapsed painted geometry in 12 of them.
"""
from __future__ import annotations

import json
from pathlib import Path

import pytest

shapely = pytest.importorskip("shapely")
from shapely.geometry import LineString  # noqa: E402
from shapely.ops import polygonize, unary_union  # noqa: E402

from pb_source_unsupported_rectangular_detour_shadow import (  # noqa: E402
    _drop_near_duplicate_vertices,
    collapse_unsupported_rectangular_detours,
    wall_ink_segments_from_drawings,
)

_FIXTURES = Path(__file__).resolve().parent / "fixtures" / "hosted_opening_geometry"


class _Pt:
    __slots__ = ("x", "y")

    def __init__(self, x: float, y: float) -> None:
        self.x = float(x)
        self.y = float(y)


def _snapshot_drawings(name: str) -> list[dict]:
    snapshot = json.loads((_FIXTURES / f"{name}.json").read_text(encoding="utf-8"))
    return [
        {
            "color": tuple(row["color"]) if row["color"] is not None else None,
            "fill": tuple(row["fill"]) if row["fill"] is not None else None,
            "width": row["width"],
            "items": [(item[0], *[_Pt(x, y) for x, y in item[1:]]) for item in row["items"]],
        }
        for row in snapshot["drawings"]
    ]


def _painted_faces(name: str):
    segments = wall_ink_segments_from_drawings(_snapshot_drawings(name))
    lines = unary_union(
        [LineString([(s[0], s[1]), (s[2], s[3])]) for s in segments if (s[0], s[1]) != (s[2], s[3])]
    )
    faces = [f for f in polygonize(lines) if f.area >= 400 and len(f.exterior.coords) <= 120]
    faces.sort(key=lambda f: (-f.area, f.bounds))
    return segments, [list(f.exterior.coords)[:-1] for f in faces]


def _canonical(points) -> tuple:
    pts = [(round(x, 3), round(y, 3)) for x, y in points]
    area = sum(pts[i - 1][0] * pts[i][1] - pts[i][0] * pts[i - 1][1] for i in range(len(pts)))
    if area < 0:
        pts = pts[::-1]
    start = min(range(len(pts)), key=lambda i: pts[i])
    return tuple(pts[start:] + pts[:start])


@pytest.mark.parametrize("plan, min_faces", [("baghau_p36", 10), ("dungicha_p134", 3)])
def test_real_painted_faces_are_start_and_direction_invariant_and_never_collapsed(plan, min_faces):
    segments, faces = _painted_faces(plan)
    assert len(faces) >= min_faces
    for ring in faces:
        results = set()
        for walk in (ring, ring[::-1]):
            for start in range(len(walk)):
                receipt = collapse_unsupported_rectangular_detours(walk[start:] + walk[:start], segments)
                assert receipt.collapsed_detour_count == 0, (plan, ring[:4], receipt.reason_codes)
                assert receipt.measurement_authorized is False
                results.add(_canonical(receipt.polygon_pdf_pts))
        assert len(results) == 1, (plan, ring[:4], len(results))


def test_dungicha_sub_millipoint_ink_step_is_merged_wherever_the_ring_starts():
    # Dungicha's wall ink has a 0.0006 pt step; merging it only when it straddled the ring start kept it for some
    # starts and dropped it for others.
    segments, faces = _painted_faces("dungicha_p134")
    ring = max(faces, key=len)
    counts = {
        collapse_unsupported_rectangular_detours(walk[k:] + walk[:k], segments).repaired_vertex_count
        for walk in (ring, ring[::-1])
        for k in range(len(walk))
    }
    assert len(counts) == 1


def test_near_duplicate_merge_keeps_one_order_independent_vertex_per_run():
    ring = [(0.0, 0.0), (10.0, 0.0), (10.0, 0.0004), (10.0005, 0.0009), (10.0, 10.0), (0.0, 10.0), (0.0, 0.0002)]
    expected = None
    for walk in (ring, ring[::-1]):
        for k in range(len(walk)):
            merged = _drop_near_duplicate_vertices(walk[k:] + walk[:k])
            assert len(merged) == 4
            key = frozenset(merged)
            expected = expected or key
            assert key == expected
    assert (10.0, 0.0) in expected and (0.0, 0.0) in expected


def test_near_duplicate_merge_keeps_a_real_short_edge():
    ring = [(0.0, 0.0), (10.0, 0.0), (10.0, 0.002), (10.0, 10.0), (0.0, 10.0)]
    assert _drop_near_duplicate_vertices(ring) == ring


def test_collinear_split_of_a_face_beside_an_arc_is_not_read_as_a_corner_stub():
    # Baghau shape: a room corner meets a round column drawn as short arc chords, and the room's east face is split
    # by a collinear node. Walking one way used to read the split piece as a stub and cut a corner.
    ring = [
        (547.632, 754.071), (519.285, 754.071), (519.285, 768.244), (546.214, 768.244), (546.322, 767.703),
        (546.631, 767.243), (547.09, 766.934), (547.632, 766.827), (547.632, 756.197),
    ]
    segments = [
        (519.285, 754.071, 547.632, 754.071), (519.285, 754.071, 519.285, 768.244),
        (519.285, 768.244, 546.214, 768.244), (546.214, 768.244, 546.322, 767.703),
        (546.322, 767.703, 546.631, 767.243), (546.631, 767.243, 547.09, 766.934),
        (547.09, 766.934, 547.632, 766.827), (547.632, 766.827, 547.632, 751.945),
    ]
    results = {
        _canonical(collapse_unsupported_rectangular_detours(walk[k:] + walk[:k], segments).polygon_pdf_pts)
        for walk in (ring, ring[::-1])
        for k in range(len(walk))
    }
    assert len(results) == 1
