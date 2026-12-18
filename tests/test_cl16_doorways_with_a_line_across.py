"""CL16: swing doors whose threshold or face line runs across the doorway, and tagged doors drawn without a swing."""
from test_cl16_tagged_windows_in_drawn_walls import MM, frame, jamb, line, tag, wall

from pb_residential_wall_gap_openings import detect_drawn_plan_openings
import math


def swing(x, y, r=82.0, far_face=0.0):
    """Hinge at the left jamb, leaf open downwards; the arc may run on to the wall's far face."""
    pts = [(x + r * math.cos(t * math.pi / 24), y + r * math.sin(t * math.pi / 24)) for t in range(13)]
    if far_face:
        pts = [(x + r, y - far_face), *pts]
    arc = {**line(pts[0], pts[-1], 0.18), "items": [("l", a, b) for a, b in zip(pts, pts[1:])]}
    return [arc, line((x, y), (x, y + r), 0.18)]


def doorway(far_line=True):
    """A light wall, broken between 200 and 282 on its near face; the far face line runs across when asked."""
    far = [line((0, 100), (900, 100))] if far_line else [line((0, 100), (200, 100)), line((282, 100), (900, 100))]
    return far + [line((0, 109), (200, 109)), line((282, 109), (900, 109)), line((200, 100), (200, 109)), line((282, 100), (282, 109))]


def read(drawings, words=()):
    return detect_drawn_plan_openings(drawings, mm_per_pt=MM, words=words)


def test_swing_between_two_jambs_is_a_door_though_a_line_crosses_it():
    r = read(doorway() + swing(200, 109))
    assert [(o["opening_category"], o["bounds_pdf_pts"], o["measured_leaf_width_mm"]) for o in r["openings"]] \
        == [("door", [200, 100, 282, 109], 820.0)]
    assert r["abstained_arcs"] == []


def test_the_same_doorway_without_a_swing_is_not_reported():
    assert read(doorway())["openings"] == []


def test_swing_against_unbroken_wall_is_left_unresolved():
    solid = [line((0, 100), (900, 100)), line((0, 109), (900, 109)), line((200, 100), (200, 109)), line((282, 100), (282, 109))]
    r = read(solid + swing(200, 109))
    assert r["openings"] == [] and len(r["abstained_arcs"]) == 1


def test_swing_on_a_cupboard_with_no_wall_past_it_is_left_unresolved():
    box = [line((200, 100), (282, 100)), line((200, 160), (282, 160)), line((200, 100), (200, 160)), line((282, 100), (282, 160))]
    r = read(box + swing(200, 160))
    assert r["openings"] == [] and len(r["abstained_arcs"]) == 1


def test_tagged_frame_without_a_swing_is_a_door():
    r = read(wall() + [jamb(200), jamb(350)] + frame(203, 347), [tag(275, "D02")])
    assert [(o["opening_category"], o["label"], o["gap_width_mm"]) for o in r["openings"]] == [("door", "D02", 1500.0)]


def test_a_tag_already_beside_a_door_does_not_name_a_second_opening():
    niche = [line((215, y), (265, y)) for y in (20, 44)] + [jamb_at(x) for x in (218, 262)]
    plan = doorway() + swing(200, 109) + [line((0, 20), (900, 20)), line((0, 44), (900, 44))] + niche + frame(220, 260, (28, 31, 34))
    r = read(plan, [tag(240, "D1", y=80)])
    assert [o["opening_category"] for o in r["openings"]] == ["door"]


def jamb_at(x):
    return line((x, 20), (x, 44))
