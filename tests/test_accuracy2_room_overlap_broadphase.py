"""Source-free checks of canonical room overlap broad-phase parity."""
import pytest
from shapely.geometry import Polygon, box
from pb_canonical_source_trace_runtime import (
    CanonicalSourceTraceRouteError,
    _require_room_geometry_integrity,
)


def _room(poly):
    return {
        "status": "candidate",
        "polygon_pdf_pts": [list(p) for p in poly.exterior.coords],
        "interior_hole_rings_pdf_pts": [
            [list(p) for p in ring.coords] for ring in poly.interiors
        ],
    }


@pytest.mark.parametrize("polygons", [
    [box(0, 0, 2, 2), box(3, 0, 5, 2)],
    [box(0, 0, 2, 2), box(2, 0, 4, 2)],
    [box(0, 0, 2, 2), box(1, 1, 3, 3)],
    [box(0, 0, 8, 8), box(2, 2, 3, 3)],
    [Polygon([(0, 0), (8, 0), (8, 8), (0, 8)],
             holes=[[(2, 2), (6, 2), (6, 6), (2, 6)]]),
     box(3, 3, 4, 4)],
    [box(0, 0, 2, 2), box(0, 3, 2, 5)],
])
def test_exact_overlap_parity(polygons):
    expected = any(a.intersection(b).area > 0 for i, a in enumerate(polygons)
                   for b in polygons[i + 1:])
    if expected:
        with pytest.raises(CanonicalSourceTraceRouteError,
                           match="canonical_trace_room_candidate_overlap"):
            _require_room_geometry_integrity([_room(p) for p in polygons])
    else:
        _require_room_geometry_integrity([_room(p) for p in polygons])


def test_separated_candidates_do_not_invoke_overlay(monkeypatch):
    rooms = [_room(box(i * 3, 0, i * 3 + 1, 1)) for i in range(100)]

    def unexpected_overlay(*args, **kwargs):
        pytest.fail("disjoint boxes require no exact intersection")

    monkeypatch.setattr(Polygon, "intersection", unexpected_overlay)
    _require_room_geometry_integrity(rooms)
