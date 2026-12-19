"""CL16/CL18: garage and roller doors are read where the plan names one beside a wide opening, and nowhere else."""
from pb_residential_garage_doors import garage_door_names, garage_doors_between_jambs, name_garage_doors

MM = 35.0


def word(text, x, y, size=4.0):
    return (x - 2 * size, y - size / 2, x + 2 * size, y + size / 2, text)


def wall(p=100.0, q=180.0, through=()):
    """A 245 mm wall with a doorway p..q and the door drawn across it."""
    faces = [(0, y, a, b) for y in (200.0, 207.0) for a, b in ((50.0, p), (q, 260.0))]
    return [*faces, (1, p, 200.0, 207.0), (1, q, 200.0, 207.0), (0, 206.0, p, q), *[(0, y, 50.0, 260.0) for y in through]]


def test_the_plan_must_name_it():
    assert [n[0] for n in garage_door_names([word("SECTIONAL", 0, 0), word("RD2", 50, 0), word("GARAGE", 90, 0)])] == ["SECTIONAL", "RD2"]
    assert [n[0] for n in garage_door_names([word("Panel", 0, 0), word("Lift", 17, 0)])] == ["PANEL"]
    assert garage_door_names([word("PANEL", 0, 0), word("LIFT", 90, 0), word("ROAD", 5, 5)]) == []


def test_a_doorway_between_facing_wall_ends():
    rows = garage_doors_between_jambs(wall(), [("SECTIONAL", 140.0, 230.0)], mm_per_pt=MM)
    assert [(r["opening_category"], r["gap_width_mm"], r["wall_thickness_mm"], r["label"]) for r in rows] == [("garage_door", 2800.0, 245.0, None)]
    assert garage_doors_between_jambs(wall(), [("RD1", 140.0, 230.0)], mm_per_pt=MM)[0]["label"] == "RD1"


def test_a_lintel_line_may_cross_but_both_wall_faces_may_not():
    assert garage_doors_between_jambs(wall(through=(203.0,)), [("SECTIONAL", 140.0, 230.0)], mm_per_pt=MM)
    assert not garage_doors_between_jambs(wall(through=(200.0, 207.0)), [("SECTIONAL", 140.0, 230.0)], mm_per_pt=MM)


def test_not_past_the_end_not_far_off_not_narrow_and_not_twice():
    for at in ((190.0, 230.0), (140.0, 300.0)):
        assert garage_doors_between_jambs(wall(), [("SECTIONAL", *at)], mm_per_pt=MM) == []
    narrow = wall(100.0, 130.0)
    assert garage_doors_between_jambs(narrow, [("SECTIONAL", 115.0, 230.0)], mm_per_pt=MM) == []
    assert garage_doors_between_jambs(narrow, [("RD2", 115.0, 230.0)], mm_per_pt=MM)[0]["gap_width_mm"] == 1050.0
    assert garage_doors_between_jambs(wall(), [("SECTIONAL", 140.0, 230.0)], mm_per_pt=MM, taken=[(120, 199, 150, 208)]) == []


def opening(label=None, category="window", wide=2800.0):
    return {"axis": "horizontal", "bounds_pdf_pts": [100, 200, 180, 207], "gap_width_mm": wide, "label": label, "opening_category": category}


def test_an_opening_already_read_is_renamed_but_not_a_tagged_window():
    o = opening()
    assert name_garage_doors([o], [("PANEL", 140.0, 204.0)], mm_per_pt=MM) == [] and o["opening_category"] == "garage_door"
    for other in (opening("W-09"), opening(wide=1200.0)):
        assert len(name_garage_doors([other], [("PANEL", 140.0, 204.0)], mm_per_pt=MM)) == 1 and other["opening_category"] == "window"
