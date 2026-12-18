"""CL25: thin glazing frame lines on a wall's own faces close a room; fixture lines do not."""
from __future__ import annotations

from types import SimpleNamespace as P

from shapely.geometry import box

from pb_residential_ingestion_suite import _thin_wall_face_frame_lines

DARK = (0.1, 0.1, 0.1)


def _line(x0, y0, x1, y1, width=0.24, color=DARK):
    return {"color": color, "width": width, "dashes": "[] 0", "items": [("l", P(x=x0, y=y0), P(x=x1, y=y1))]}


# A vertical wall 4.2 pt thick: faces at x=100 and x=104.2, running y=0..50.
BARS = [box(100.0, 0.0, 104.2, 50.0), box(100.0, 150.0, 104.2, 200.0)]


def test_paired_frame_lines_on_wall_faces_are_admitted():
    drw = [_line(100.0, 50.0, 100.0, 150.0), _line(104.2, 50.0, 104.2, 150.0)]
    assert _thin_wall_face_frame_lines(drw, BARS) == {(0, 0), (1, 0)}


def test_unpaired_or_off_face_or_light_lines_are_rejected():
    drw = [
        _line(100.0, 50.0, 100.0, 150.0),               # on face but no partner
        _line(130.0, 50.0, 130.0, 150.0),               # bench front: not on a wall face
        _line(134.2, 50.0, 134.2, 150.0),               # its "partner" is also off-face
        _line(104.2, 60.0, 104.2, 140.0, color=(0.5, 0.5, 0.5)),  # grey furniture line
        _line(104.2, 60.0, 104.2, 140.0, width=0.12),   # hairline
    ]
    assert _thin_wall_face_frame_lines(drw, BARS) == set()
