"""Diagonal hatching over a floor is not a wing whose walls stand at an angle."""
import math

from pb_residential_angled_walls import angled_faces, wall_directions

MM = 35.28


def stroke(a, b):
    return {"color": (0, 0, 0), "width": 0.96, "items": [("l", a, b)]}


def parallels(offsets_mm, deg=45.0, long_mm=4000.0, at=(300.0, 300.0)):
    t = math.radians(deg)
    c, s = math.cos(t), math.sin(t)
    out = []
    for off in offsets_mm:
        x, y = at[0] - s * off / MM, at[1] + c * off / MM
        out.append(stroke((x, y), (x + c * long_mm / MM, y + s * long_mm / MM)))
    return out


def test_evenly_spaced_lines_are_hatching():
    hatch = parallels([150.0 * k for k in range(25)])
    assert wall_directions(hatch, mm_per_pt=MM, weight=0.7) == []
    assert angled_faces(hatch, [], mm_per_pt=MM, weight=0.7) == []


def test_the_two_faces_of_each_wall_stay():
    walls = parallels([0.0, 90.0, 3200.0, 3440.0, 7100.0, 7190.0])
    assert len(wall_directions(walls, mm_per_pt=MM, weight=0.7)) == 1
    assert len(angled_faces(walls, [], mm_per_pt=MM, weight=0.7)) == 6


def test_a_wall_beside_hatching_stays():
    both = parallels([0.0, 90.0, 3200.0, 3440.0]) + parallels([400.0 + 137.0 * k for k in range(12)])
    assert len(angled_faces(both, [], mm_per_pt=MM, weight=0.7)) == 4


def test_a_folding_shower_screen_and_a_roof_line_are_no_walls():
    walls = parallels([0.0, 90.0, 3200.0, 3440.0])
    screen = parallels([1500.0, 1525.0], long_mm=1100.0)
    hip = parallels([2300.0], long_mm=6000.0)
    assert len(angled_faces(walls + screen + hip, [], mm_per_pt=MM, weight=0.7)) == 4


def test_an_angled_shower_screen_leaves_the_room_whole():
    from shapely.geometry import Point

    from pb_residential_room_cells import wall_cells

    def line(*pts):
        return [stroke((a[0] / MM, a[1] / MM), (b[0] / MM, b[1] / MM)) for a, b in zip(pts, pts[1:])]

    room = line((0, 0), (2100, 0), (2100, 1800), (0, 1800), (0, 0))
    screen = line((900, 0), (0, 900)) + line((1150, 0), (0, 1150))             # the screen, and the edge of the tray beside it
    wing = [d for k in (0, 130) for d in line((6000 + k, 0), (9000 + k, 3000))]
    got = [c for c in wall_cells(room + screen + wing, [], mm_per_pt=MM, wall_stroke_pt=0.96, names=[("ENS", 1500 / MM, 1300 / MM)])
           if c.contains(Point(1500 / MM, 1300 / MM))]
    assert len(got) == 1 and abs(got[0].area * (MM / 1000) ** 2 - 3.78) < 0.02
    kept = [c for c in wall_cells(room + screen + wing, [], mm_per_pt=MM, wall_stroke_pt=0.96, names=[("ENS", 1500 / MM, 1300 / MM), ("LINEN", 200 / MM, 200 / MM)])
            if c.contains(Point(1500 / MM, 1300 / MM))]
    assert all(c.area * (MM / 1000) ** 2 < 3.5 for c in kept), "a corner with a name of its own is another room"
