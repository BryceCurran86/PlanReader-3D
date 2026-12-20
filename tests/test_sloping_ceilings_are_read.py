"""A ceiling printed "SLOPING CEILING ... DN" is measured on the slope, and falls the way its arrow points."""
import math

from pb_residential_heights_ceilings import _CEILING_PITCH_RE, ceiling_falls
from pb_residential_materials_measurements import compute_independent_residential_measurements

# printed up the page, as on a plan: SLOPING, CEILING, then DN at the arrow head above them
NOTE = [(98, 150, 102, 167, "SLOPING", 1, 0, 0), (98, 130, 102, 147, "CEILING", 1, 0, 1), (98, 118, 102, 124, "DN", 2, 0, 0)]
ROOM = {"region_id": "r1", "role": "named_region", "display_name": "MEDIA", "area_m2": 49.8, "polygon_pdf_pts": [[0, 0], [200, 0], [200, 200], [0, 200]]}


def test_the_arrow_says_which_way_it_falls():
    assert [way for *_p, way in ceiling_falls(NOTE)] == ["top"]
    assert ceiling_falls(NOTE[:2]) == []
    assert ceiling_falls([*NOTE[:2], (300, 118, 304, 124, "DN", 2, 0, 0)]) == []        # a stair's DN elsewhere


def test_a_sloping_ceiling_is_measured_on_the_slope():
    got = compute_independent_residential_measurements([ROOM], [], mm_per_pt=35.277778, wall_height_mm=2440, page_words=NOTE, dominant_pitch_degrees=15.0)
    row = got["ceiling_measurements"][0]
    assert row["ceiling_profile"] == "raked" and row["falls_towards"] == "top"
    assert abs(row["measured_ceiling_area_m2"] - row["flat_footprint_m2"] / math.cos(math.radians(15))) < 0.01


def test_the_pitch_printed_on_the_ceiling_is_read():
    assert _CEILING_PITCH_RE.search("RAKED PLASTERBOARD CEILING @ 15º").group(1) == "15"
    assert _CEILING_PITCH_RE.search("ROOF @ 22º") is None


def test_walls_under_a_sloping_ceiling_are_not_called_fully_measured():
    from pb_residential_takeoff_schedule import walls_above_the_low_side

    row = {"region_id": "r1", "display_name": "MEDIA", "ceiling_profile": "raked", "pitch_degrees": 15.0, "falls_towards": "top"}
    names, extra = walls_above_the_low_side([row], [ROOM], 1000.0 / 50)                     # a 4 m square room
    assert names == ["MEDIA"] and abs(extra - 2 * 4 * 4 * math.tan(math.radians(15))) < 0.01
    assert walls_above_the_low_side([{**row, "falls_towards": None}], [ROOM], 20.0) == (["MEDIA"], None)
    assert walls_above_the_low_side([], [ROOM], 20.0)[0] == []


def test_two_printed_pitches_make_a_split_roof_only_where_the_ceilings_say_so():
    from pb_vr_ordered_geometry_exporter import _split_roof

    ring = [(0, 0), (12, 0), (12, 10), (0, 10)]
    rise = round(6 * math.tan(math.radians(15)), 3)
    room = {"polygon": [[1, 0], [8, 0], [8, 6], [1, 6]], "profile": {"kind": "raked", "axis": "z", "riseM": rise, "highSide": "max"}}
    got = _split_roof([room], ring, [10.0, 15.0], 2.4)
    near, far = got["sections"]
    assert (near["kind"], near["z"], near["depth"], near["pitch"]) == ("skillion", 0, 6.2, 15.0)                          # it runs 200 mm over the high wall
    assert (far["kind"], far["z"], far["depth"], far["pitch"]) == ("gable", 2.4, 7.6, 10.0)          # its front half is hidden under the near slope
    assert max(v[1] for g in got["gables"] for v in g["vertices"]) < 2.4 + 0.2 + rise + 0.07
    assert _split_roof([room], ring, [15.0], 2.4) is None
    assert _split_roof([], ring, [10.0, 15.0], 2.4) is None
    assert _split_roof([{**room, "profile": {**room["profile"], "highSide": "min"}}], ring, [10.0, 15.0], 2.4) is None


def test_walls_rise_with_the_raked_ceiling_beside_them_and_are_cut_where_the_room_ends():
    from pb_vr_ordered_geometry_exporter import _walls_up_to_raked_ceilings

    ceiling = {"start": [0, 0], "end": [5, 4], "heightM": 2.4, "polygon": [[0, 0], [5, 0], [5, 4], [0, 4]],
               "profile": {"kind": "raked", "axis": "z", "riseM": 1.0, "highSide": "max"}}
    wall = lambda name, a, b, openings=(): {"proposalId": name, "start": a, "end": b, "heightM": 2.4, "openings": list(openings)}
    door = {"openingId": "d", "offsetM": 7.0, "widthM": 0.9}
    out = {w["proposalId"]: w for w in _walls_up_to_raked_ceilings(
        [wall("side", [-0.05, 0], [-0.05, 4]), wall("high", [0, 4.05], [10, 4.05], [door]), wall("far", [8, 0], [8, 4])], [ceiling])}
    assert (out["side"]["heightM"], out["side"]["endHeightM"]) == (2.4, 3.4)
    assert out["high"]["heightM"] == 3.4 and abs(out["high"]["end"][0] - 5.1) < 0.02 and out["high"]["openings"] == []
    assert out["high-r1"]["heightM"] == 2.4 and abs(out["high-r1"]["openings"][0]["offsetM"] - 1.9) < 0.02
    assert out["far"] == wall("far", [8, 0], [8, 4])
