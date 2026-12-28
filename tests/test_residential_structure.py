"""Members, posts, bracing, mesh, bricks and lintels from what a set prints and what was measured."""
import fitz
import pytest

from pb_residential_structure import add_structure_rows, lintels_by_width, structure_said


def _set(pages):
    doc = fitz.open()
    for texts in pages:
        page = doc.new_page(width=800, height=600)
        for x, y, t in texts:
            page.insert_text((x, y), t, fontsize=8)
    return doc


def test_a_mark_is_sized_by_the_schedule_and_counted_on_the_plans():
    doc = _set([[(100, 100, "B1"), (300, 100, "B1"), (200, 200, "B2"), (400, 90, "75x75 SHS POST"), (100, 400, "B7")],
                [(100, 50, "MEMBER SCHEDULE"), (100, 80, "B1"), (150, 80, "200PFC"), (100, 100, "B2"), (150, 100, "240x45 LVL")]])
    said = structure_said(doc, 0)
    assert [(m["mark"], m["size"], m["count"]) for m in said["members"]] == [("B1", "200PFC", 2), ("B2", "240x45 LVL", 1)]
    assert said["posts"] == {"75 x 75 SHS": 1}


def test_bracing_and_one_printed_mesh_are_read_and_two_meshes_are_not_chosen_between():
    doc = _set([[(50, 50, "N3 BRACING SCHEDULE A - RESISTENCE REQUIRED = 93.71kN"), (50, 80, "SLAB REINF'T SL72"), (50, 100, "3-L11TM")]])
    said = structure_said(doc, 0)
    assert said["bracing_kn"] == {"A": 93.71} and said["slab_mesh"] == "SL72" and said["trench_mesh"] == [(3, 11)]
    assert structure_said(_set([[(50, 50, "SLAB SL72 OR SL82")]]), 0)["slab_mesh"] is None


def test_lintel_bands_add_up_to_the_order():
    got = lintels_by_width([{"clear_span_lm": 0.82, "order_length_lm": 1.12}, {"clear_span_lm": 1.2, "order_length_lm": 1.5}, {"clear_span_lm": 4.8, "order_length_lm": 5.1}])
    assert [(b["width"], b["count"], b["length_lm"]) for b in got] == [("up to 1,200 mm", 2, 2.62), ("over 3,600 mm", 1, 5.1)]


@pytest.mark.parametrize("high, rows", [(2400, 1), (2700, 1), (2740, 2), (1300, 0)])
def test_noggings_follow_the_wall_height_and_bricks_need_an_all_brick_house(high, rows):
    said = {}
    add = lambda key, section, item, q, unit, trades, **more: said.update({key: q})
    add_structure_rows(add, {"framing": {"estimated_wall_frame_run_lm": 100.0}}, {"structure": {"slab_mesh": "SL72"}}, wall_height_mm=high, outer_wall_m2=100.0,
                       cladding=("brick_veneer",), slab_m2=200.0, slab_edge_lm=60.0, on_ground=True, estimate="E", measured="M")
    assert said.get("noggings", 0) == 100.0 * rows and said["bricks"] == 4850 and said["slab_mesh"] == pytest.approx(230.0)
    said.clear()
    add_structure_rows(add, {}, {}, wall_height_mm=None, outer_wall_m2=100.0, cladding=("brick_veneer", "weatherboard"), slab_m2=None, slab_edge_lm=None, on_ground=False, estimate="E", measured="M")
    assert said == {}
