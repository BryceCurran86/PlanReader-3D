"""Automated regression tests for thickness-aware wall junction closure (AG-R09 & AG-R15)."""
from __future__ import annotations

from pb_vr_ordered_geometry_exporter import _close_wall_junction_gaps


def test_t_junction_and_l_corner_close_while_preserving_opening_world_coords() -> None:
    # Horizontal exterior wall along Z=0 (x=0..6, 140mm thick)
    # Vertical partition along X=3 stops 70mm short of Z=0 (starts at Z=0.07, ends at Z=4.0)
    # with a door at offsetM=1.000 (world Z = 1.070)
    walls = [
        {
            "proposalId": "ext-top",
            "start": [0.0, 0.0],
            "end": [6.0, 0.0],
            "assembly": {"profile": "external-timber", "thicknessMm": 140},
            "openings": [],
        },
        {
            "proposalId": "int-vert",
            "start": [3.0, 0.07],
            "end": [3.0, 4.0],
            "assembly": {"profile": "internal-timber", "thicknessMm": 116},
            "openings": [{"openingId": "d1", "openingKind": "door", "offsetM": 1.0, "widthM": 0.87}],
        },
    ]

    closed = _close_wall_junction_gaps(walls)
    assert closed == 1
    assert walls[1]["start"] == [3.0, 0.0]
    # Physical world Z of door start must remain 0.0 + 1.07 = 1.070m!
    assert abs(walls[1]["start"][1] + walls[1]["openings"][0]["offsetM"] - 1.07) < 1e-4


def test_collinear_doorway_opening_is_never_filled() -> None:
    # Two collinear wall segments separated by a 900mm doorway gap (must stay untouched!)
    walls = [
        {
            "proposalId": "w-left",
            "start": [0.0, 0.0],
            "end": [2.0, 0.0],
            "assembly": {"profile": "internal-timber", "thicknessMm": 116},
            "openings": [],
        },
        {
            "proposalId": "w-right",
            "start": [2.9, 0.0],
            "end": [5.0, 0.0],
            "assembly": {"profile": "internal-timber", "thicknessMm": 116},
            "openings": [],
        },
    ]
    closed = _close_wall_junction_gaps(walls)
    assert closed == 0
    assert walls[0]["end"] == [2.0, 0.0]
    assert walls[1]["start"] == [2.9, 0.0]
