"""An L-shaped room is the whole L (owner ruling, 13 December 2026; pb_source_chain_bounded_room_shadow).

Synthetic sheets at 1:100: a 2890 x 1900 room with 70 mm walls and a 1000 mm bay running 70 + 1620 mm down at its right
end, beside a 1820 mm space behind a partition. Chains: 70|2890|70 and 70|1820|70|1000|70 above, 70|1900|70|1620|70 left."""
from decimal import Decimal

import fitz

import pb_source_chain_bounded_room_shadow as C
from pb_chain_room_ceiling_publication import publish_chain_room_ceilings

PT = 72.0 / 25.4 / 100.0
W, D, T, P, B = 2890.0, 1900.0, 70.0, 1820.0, 1620.0


def sheet(*, shift=(120.0, 120.0), join_wall=False, bay_floor=True, tag_in_bay=False, reverse=False, extra=(),
          tag="[RAKED CEILING]"):
    doc = fitz.open()
    page = doc.new_page(width=600, height=600)
    ox, oy = shift

    def at(x, y):
        return ox + x * PT, oy + y * PT

    bottom = D + 2 * T + B                         # top face of the bay's own floor-side wall
    walls = [(0, 0, W + 2 * T, T),                 # top
             (0, 0, T, D + 2 * T),                 # left
             (0, D + T, T + P + T, D + 2 * T),     # bottom of the main room, up to the partition
             (T + P, D + T, T + P + T, bottom + T),  # partition between the bay and the space beside it
             (W + T, 0, W + 2 * T, bottom + T)]    # right, down past the bay
    if bay_floor:
        walls.append((T + P, bottom, W + 2 * T, bottom + T))
    if join_wall:
        walls.append((T + P + T, D + T, W + T, D + 2 * T))
    for x0, y0, x1, y1 in walls:
        page.draw_rect(fitz.Rect(*at(x0, y0), *at(x1, y1)), color=None, fill=(0, 0, 0))
    texts = []

    def chain(values, fixed, horizontal):
        pos = 0.0
        for value in values:
            text = f"{value:.0f}"
            texts.append((text, at(pos + value / 2, fixed) if horizontal else at(fixed, pos + value / 2), 0 if horizontal else 90))
            pos += value

    chain([T, W, T], -900, True)
    chain([T, P, T, W - P - T, T], -500, True)
    chain([T, D, T, B, T], -700, False)
    texts.append((tag, at(T + W / 2, T + D / 2), 0))
    if tag_in_bay:
        texts.append(("[FLAT CEILING]", at(T + P + T + 500, D + 2 * T + B / 2), 0))
    texts.extend(extra)
    texts.append(("SCALE 1 : 100", (450, 580), 0))
    for text, (x, y), rot in (reversed(texts) if reverse else texts):
        size = 6
        length = fitz.get_text_length(text, fontsize=size)
        if rot == 90:
            page.insert_text((x + size / 3, y + length / 2), text, fontsize=size, rotate=90)
        else:
            page.insert_text((x - length / 2, y + size / 3), text, fontsize=size)
    return doc.tobytes()


def rooms(pdf):
    with fitz.open(stream=pdf, filetype="pdf") as doc:
        return C.resolve_chain_bounded_rooms(doc[0])


L_AREA = Decimal("7.1810")                     # 2.890 x 1.900 + 1.000 x (0.070 + 1.620)


def test_an_l_shaped_room_is_its_rectangle_and_its_bay():
    (room,) = rooms(sheet())
    assert (room.status, room.reason) == (C.STATUS_RESOLVED, "printed_chain_l_shape_bounded_by_walls")
    assert (room.width_mm, room.depth_mm, room.area_m2) == (2890.0, 3590.0, L_AREA)
    assert len(room.parts) == 2 and len(room.figure_boxes) == 5
    # Every multiplicative/additive figure in both parts has a source
    # witness, including the wall-thickness span removed by the open join.
    with fitz.open(stream=sheet(), filetype="pdf") as doc:
        words = doc[0].get_text("words")
        figures = sorted(int(w[4]) for w in words if tuple(w[:4]) in room.figure_boxes)
    assert figures == [70, 1000, 1620, 1900, 2890]


def test_a_wall_across_the_join_leaves_the_plain_rectangle():
    (room,) = rooms(sheet(join_wall=True))
    assert (room.reason, room.area_m2) == ("printed_chain_rectangle_bounded_by_walls", Decimal("5.4910")) and not room.parts


def test_a_bay_with_no_wall_at_its_far_end_abstains():
    (room,) = rooms(sheet(bay_floor=False))
    assert (room.status, room.reason) == (C.STATUS_ABSTAINED, "no_chain_rectangle_is_bounded_by_walls")


def test_another_room_tag_in_the_bay_means_the_bay_is_not_this_room():
    room = rooms(sheet(tag_in_bay=True))[0]
    assert room.status == C.STATUS_ABSTAINED


def test_moving_the_drawing_or_reordering_its_text_keeps_the_same_l():
    base = rooms(sheet())[0]
    for pdf in (sheet(shift=(60.0, 90.0)), sheet(reverse=True)):
        room = rooms(pdf)[0]
        assert (room.reason, room.width_mm, room.depth_mm, room.area_m2) == (base.reason, base.width_mm, base.depth_mm,
                                                                             base.area_m2)


def test_equal_dimension_l_candidates_with_different_source_bays_are_not_one_room(monkeypatch):
    original = C._l_shaped_fits

    def competing(*args, **kwargs):
        fits = original(*args, **kwargs)
        assert len(fits) == 1
        key, boxes = next(iter(fits.items()))
        a, b, side, c, d, primary, bay = key
        other_bay = (bay[0] + 1, bay[1], bay[2] + 1, bay[3])
        return {key: boxes, (a, b, side, c, d, primary, other_bay): boxes}

    monkeypatch.setattr(C, "_l_shaped_fits", competing)
    room, = rooms(sheet())
    assert room.status == C.STATUS_ABSTAINED
    assert room.reason == "several_chain_l_shapes_fit"
    assert len(room.alternatives) == 2
    assert room.alternatives[0][:4] == room.alternatives[1][:4]
    assert room.alternatives[0] != room.alternatives[1]


def test_the_l_s_ceiling_and_floor_rows_carry_its_whole_area():
    from pb_layered_plan_publication import OWNER_CEILING_ALLOWANCE_MM

    pdf = sheet(tag="[FLAT CEILING]", extra=(("TILES", (120.0 + (T + 600) * PT, 120.0 + (T + 400) * PT), 0),))
    once, again = (publish_chain_room_ceilings(pdf, project_id="p", workspace_id=1) for _ in range(2))
    rows = {q.family: q for q in once.quantities}
    assert rows["floor_finish_area"].value == float(L_AREA)
    ceiling = rows["ceiling_lining"]
    profile = ceiling.metadata["source_ceiling_profile_evidence"]
    assert len(profile["figure_boxes"]) == 5
    assert len(profile["room_parts"]) == 2
    perimeter = 2 * (2.890 + 3.590)
    assert ceiling.metadata["perimeter_m"] == round(perimeter, 3)
    assert abs(ceiling.value - (float(L_AREA) + perimeter * OWNER_CEILING_ALLOWANCE_MM / 1000.0)) < 0.002
    assert [q.quantity_id for q in once.quantities] == [q.quantity_id for q in again.quantities]


def test_finish_words_count_only_inside_the_l_not_in_its_bounding_box():
    outside = (("VINYL", (120.0 + (T + 600) * PT, 120.0 + (D + 2 * T + 800) * PT), 0),)   # beside the bay, behind the partition
    (room,) = rooms(sheet(extra=outside))
    with fitz.open(stream=sheet(extra=outside), filetype="pdf") as doc:
        assert C.room_finish_words(doc[0].get_text("words"), room) == ()
