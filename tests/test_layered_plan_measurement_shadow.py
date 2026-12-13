"""Layered CAD plan measurement: walls from named wall layers, openings from printed sizes, rooms from both."""
from pathlib import Path

import fitz
import pytest

from pb_layered_plan_measurement_shadow import dispose_wall_candidates, finish_by_pattern, measure_layered_plan, pair_labels

MM = 72 / 25.4 / 100          # points per real millimetre at 1:100
T = 100.0                     # wall thickness, mm

# two rooms side by side: 4000 x 3000 and 3000 x 3000 clear
#   top wall: windows 1,810 and 1,210; bottom wall: window 1,510; partition: door 870
EXTERNAL = [
    (0, 0, 1000, T), (2810, 0, 5000, T), (6210, 0, 7300, T),
    (0, 3100, 1000, 3200), (2510, 3100, 7300, 3200),
    (0, 0, T, 3200), (7200, 0, 7300, 3200),
]
INTERNAL = [(4100, T, 4200, 1000), (4100, 1950, 4200, 3100)]
LABELS = [("1,200 - 1,810 asw", 1905, 0, -4), ("600 - 1,210 asw", 5605, 0, -4), ("1,200 - 1,510 asw", 1755, 3200, 4)]
NAMES = (("LIVING", 1500, 1500), ("BED", 5500, 1500))


def plan(*, scale=1.0, shift=(100, 100), flip=False, walls=EXTERNAL, partition=INTERNAL, labels=LABELS, door=True, swing=870,
         layers=("A-WALL-EXTR", "A-WALL-INTR"), heights=((2700, 2700),), extra=(), reverse=False, floors=None, names=NAMES):
    k = MM * scale

    def at(x, y):
        return (shift[0] + y * k, shift[1] + x * k) if flip else (shift[0] + x * k, shift[1] + y * k)

    doc = fitz.open()
    page = doc.new_page(width=800, height=800)
    ocgs = [doc.add_ocg(name) if name else 0 for name in layers]
    rows = [(r, ocgs[0]) for r in walls] + [(r, ocgs[1]) for r in partition]
    for (x0, y0, x1, y1), ocg in (reversed(rows) if reverse else rows):
        page.draw_rect(fitz.Rect(*at(x0, y0), *at(x1, y1)).normalize(), color=None, fill=(0, 0, 0), oc=ocg)
    for name, (x0, y0, x1, y1) in extra:
        page.draw_rect(fitz.Rect(*at(x0, y0), *at(x1, y1)).normalize(), color=None, fill=(0, 0, 0), oc=doc.add_ocg(name))
    for text, x, y, off in labels:                           # text keeps its paper size at every scale
        px, py = at(x, y)
        px, py = (px + off, py) if flip else (px, py + off)
        width = fitz.get_text_length(text, fontsize=5)
        page.insert_text((px + 2, py - width / 2) if flip else (px - width / 2, py + 1.5), text, fontsize=5, rotate=270 if flip else 0)
    for text, x, y in names:
        page.insert_text(at(x, y), text, fontsize=8)
    if door:
        px, py = at(4100, 1475)
        page.insert_text((px - 3, py - 5) if flip else (px - 11, py + 1.5), "870", fontsize=5)
        if swing:
            hinge, r, c = (4150, 1040), swing, swing * 0.5523
            x, y = hinge
            page.draw_bezier(at(x, y + r), at(x + c, y + r), at(x + r, y + c), at(x + r, y), color=(0, 0, 0), width=0.1)
    if floors:
        layer = doc.add_ocg("Finish_Floor")
        for name, pattern in floors.items():
            x0, y0, x1, y1 = (90, 90, 4100, 3110) if name == "LIVING" else (4200, 90, 7210, 3110)
            style, pitch = pattern or ("none", 1)
            for n in range(1, int(3000 / pitch)) if pattern else ():
                page.draw_line(at(x0, y0 + n * pitch), at(x1, y0 + n * pitch), color=(.7, .7, .7), width=0.2, oc=layer)
            for n in range(1, int((x1 - x0) / pitch)) if style == "grid" else ():
                page.draw_line(at(x0 + n * pitch, y0), at(x0 + n * pitch, y1), color=(.7, .7, .7), width=0.2, oc=layer)
    for figures in heights:                                  # one section page per entry
        section = doc.new_page(width=600, height=400)
        for i, figure in enumerate(figures):
            x = 100 + 150 * i
            section.draw_line((x, 100), (x, 200), width=0.2)
            section.insert_text((x - 1, 154 + 4), f"{figure:,}", fontsize=8, rotate=90)
            section.insert_text((x + 1, 103), "FCL", fontsize=8)
            section.insert_text((x - 16, 203), "FFL", fontsize=8)
    return doc.tobytes()


def facts(m):
    return (round(m.scale.mm_per_point or 0, 1) if m.scale else None, sorted((o.label_text, o.kind, o.width_mm, o.height_mm) for o in m.openings),
            sorted((r.names, round(r.area_m2, 1)) for r in m.rooms), m.unmatched_labels)


def test_walls_openings_rooms_and_heights_are_measured():
    m = measure_layered_plan(plan(), 1, door_head_mm=2100.0)
    assert m.status == "measured" and not m.commercial_projection_allowed
    assert m.scale.mm_per_point == pytest.approx(35.2778, rel=1e-3)
    assert {o.label_text: (o.kind, o.width_mm, o.height_mm, o.wall_role) for o in m.openings} == {
        "1,200 - 1,810 asw": ("window", 1810, 1200, "external"), "600 - 1,210 asw": ("window", 1210, 600, "external"),
        "1,200 - 1,510 asw": ("window", 1510, 1200, "external"), "870": ("door", 870, 2100, "internal")}
    rooms = {r.names: r for r in m.rooms}
    living, bed = rooms[("LIVING",)], rooms[("BED",)]
    assert living.area_m2 == pytest.approx(12.0, abs=0.06) and bed.area_m2 == pytest.approx(9.0, abs=0.06)
    assert m.ceiling_height_mm == 2700 and m.ceiling_height_pages == (2,)
    # 14 m round, less the 1,810 and 1,510 windows and the door
    assert living.wall_face_net_m2 == pytest.approx(14 * 2.7 - 1.81 * 1.2 - 1.51 * 1.2 - 0.87 * 2.1, abs=0.1)
    assert m.enclosed_m2 == (pytest.approx(7.3 * 3.2, abs=0.05),)
    assert m.outside_face_m == (pytest.approx(21.0, abs=0.05),)
    assert m.wall_run_m["internal"] == {"100": pytest.approx(2.05, abs=0.03)}
    totals = m.totals()
    assert totals["every_printed_size_placed"] and totals["flat_ceiling_m2"] == totals["room_floor_m2"]
    assert totals["openings"]["window"]["count"] == 3


@pytest.mark.parametrize("change", [dict(shift=(300, 250)), dict(scale=2.0), dict(scale=0.5), dict(flip=True), dict(reverse=True)])
def test_moving_turning_scaling_or_reordering_the_drawing_changes_nothing_real(change):
    base, other = (measure_layered_plan(plan(**c), 1, door_head_mm=2100.0) for c in ({}, change))
    assert facts(base)[1:] == facts(other)[1:]
    assert other.scale.mm_per_point == pytest.approx(base.scale.mm_per_point / change.get("scale", 1.0), rel=2e-3)


def test_splitting_a_wall_into_pieces_changes_nothing():
    split = [(0, 0, 400, T), (400, 0, 1000, T), *EXTERNAL[1:]]
    assert facts(measure_layered_plan(plan(walls=split), 1)) == facts(measure_layered_plan(plan(), 1))


def test_ink_on_other_layers_is_not_wall():
    noisy = plan(extra=[("Finish_Floor", (1500, 1500, 3500, 1520)), ("A-WALL-TILE", (4200, 500, 4300, 900)),
                        ("Interior_Joinery", (200, 200, 800, 2000))])
    assert facts(measure_layered_plan(noisy, 1)) == facts(measure_layered_plan(plan(), 1))


@pytest.mark.parametrize("layers", [(None, None), ("Finish_Floor", "Interior_Joinery")])
def test_a_drawing_that_names_no_wall_layer_abstains(layers):
    m = measure_layered_plan(plan(layers=layers), 1)
    assert (m.status, m.rooms, m.openings) == ("abstained", (), ())


def test_a_sheet_whose_printed_sizes_do_not_prove_a_scale_abstains():
    m = measure_layered_plan(plan(labels=LABELS[:1], door=False), 1)
    assert m.status == "abstained" and m.scale.mm_per_point is None and not m.rooms


def test_an_opening_without_a_size_stays_open_and_joins_its_rooms():
    m = measure_layered_plan(plan(door=False), 1)
    assert [r.names for r in m.rooms] == [("BED", "LIVING")] and m.open_interruptions == 1


def test_a_printed_size_that_is_not_the_gap_is_reported_unplaced():
    m = measure_layered_plan(plan(labels=[*LABELS, ("1,200 - 3,610 asw", 1755, 3200, 9)]), 1)
    assert m.unmatched_labels == ("1,200 - 3,610 asw",) and not m.totals()["every_printed_size_placed"]


def test_a_single_figure_is_a_door_only_with_its_own_swing():
    for swing in (None, 600):
        m = measure_layered_plan(plan(swing=swing), 1, door_head_mm=2100.0)
        opening = next(o for o in m.openings if o.label_text == "870")
        assert opening.kind is None and opening.height_mm is None
        assert all(r.wall_face_net_m2 is None for r in m.rooms)     # no height, so no net wall face


def test_floor_is_split_by_the_finish_printed_in_each_room():
    labels = [*LABELS, ("VINYL", 1500, 1900, 0), ("TILES", 5500, 1900, 0)]
    split = measure_layered_plan(plan(labels=labels), 1).totals()["floor_by_printed_finish_m2"]
    assert split == {"TILES": pytest.approx(9.0, abs=0.05), "VINYL": pytest.approx(12.0, abs=0.05)}
    assert list(measure_layered_plan(plan(labels=labels, door=False), 1).totals()["floor_by_printed_finish_m2"]) == [
        "two_finishes_in_one_region"]


def test_a_door_drawn_part_open_is_a_door():
    import math

    doc = fitz.open(stream=plan(swing=None), filetype="pdf")
    page = doc[0]
    hinge, r = (100 + 4150 * MM, 100 + 1040 * MM), 870 * MM
    points = [(hinge[0] + r * math.sin(math.radians(t)), hinge[1] + r * math.cos(math.radians(t))) for t in (0, 15, 30, 45)]
    c = 4 / 3 * math.tan(math.radians(45) / 4) * r
    page.draw_bezier(points[0], (points[0][0] + c, points[0][1]),
                     (points[3][0] - c * math.cos(math.radians(45)), points[3][1] + c * math.sin(math.radians(45))), points[3],
                     color=(0, 0, 0), width=0.1)
    m = measure_layered_plan(doc.tobytes(), 1, door_head_mm=2100.0)
    assert next(o for o in m.openings if o.label_text == "870").kind == "door"


def test_a_floor_pattern_shared_by_two_finishes_proves_neither():
    assert finish_by_pattern(("grid", 300.0), [(("grid", 301.0), "TILES"), (("lines", 150.0), "VINYL")]) == "TILES"
    assert finish_by_pattern(("grid", 300.0), [(("grid", 301.0), "TILES"), (("grid", 300.0), "VINYL")]) is None
    assert finish_by_pattern(None, [(None, "CONCRETE")]) is None


def test_door_height_is_never_assumed():
    m = measure_layered_plan(plan(), 1)
    assert next(o for o in m.openings if o.label_text == "870").height_mm is None


@pytest.mark.parametrize("heights,expected", [(((2700,), (2700,)), 2700), (((2700,), (2400,)), None), (((2700, 2400),), None), ((), None)])
def test_ceiling_height_needs_every_printed_figure_to_agree(heights, expected):
    m = measure_layered_plan(plan(heights=heights), 1)
    assert m.ceiling_height_mm == expected
    assert all((r.wall_face_gross_m2 is None) == (expected is None) for r in m.rooms)
    assert (m.totals()["flat_ceiling_m2"] is None) == (expected is None)


def test_pairing_settles_only_what_the_drawing_settles():
    same = [(870.0,)] * 3
    assert pair_labels([(0, 0), (1, 0), (1, 1)], [(1.0,), (2.0,)]) == {0: 0, 1: 1}                  # one settles the next
    assert pair_labels([(0, 0), (1, 0)], same) == {}                                               # both need one gap
    assert pair_labels([(0, 0), (0, 1), (1, 0), (1, 1)], same) == {0: 0, 1: 1}                     # twins
    assert pair_labels([(0, 0), (0, 1), (1, 0), (1, 1)], [(870.0,), (820.0,)]) == {}               # different sizes
    assert pair_labels([(0, 0), (0, 1)], same) == {}                                               # one label, two gaps


def walls_of(m):
    return sorted((w.role, round(w.length_m, 1), w.openings, w.opening_only, round(w.net_face_m2, 1)) for w in m.walls)


def test_each_straight_wall_is_one_wall_through_its_openings():
    m = measure_layered_plan(plan(), 1, door_head_mm=2100.0)
    assert walls_of(m) == sorted([
        ("external", 7.3, ("1,200 - 1,810 asw", "600 - 1,210 asw"), False, round(7.3 * 2.7 - 2.172 - 0.726, 1)),
        ("external", 7.3, ("1,200 - 1,510 asw",), False, round(7.3 * 2.7 - 1.812, 1)),
        ("external", 3.2, (), False, 8.6), ("external", 3.2, (), False, 8.6),
        ("internal", 3.0, ("870",), False, round(3 * 2.7 - 1.827, 1))])
    # slivers at a junction, as CAD exports draw them, do not split a wall or add one
    chopped = [(0, 0, 400, T), (400, 0, 430, T), (430, 0, 1000, T), *EXTERNAL[1:]]
    assert walls_of(measure_layered_plan(plan(walls=chopped), 1, door_head_mm=2100.0)) == walls_of(m)


def test_a_real_break_in_a_wall_makes_two_walls_and_a_doorway_between_walls_is_only_its_head():
    broken = measure_layered_plan(plan(door=False), 1)
    assert sum(w.role == "internal" for w in broken.walls) == 2
    nibs = [(4100, T, 4200, 130), (4100, 3070, 4200, 3100)]
    between = measure_layered_plan(plan(partition=nibs, door=False, labels=[*LABELS, ("2,100 x 2,940", 3600, 1600, 0)]), 1)
    head = next(w for w in between.walls if w.role == "internal")
    assert head.opening_only and head.net_face_m2 == pytest.approx(2.94 * (2.7 - 2.1), abs=0.02)
    assert len(between.rooms) == 2


def test_wall_candidates_are_each_given_an_answer_and_none_is_dropped():
    pdf = plan(extra=[("Finish_Floor", (1500, 1500, 3500, 1520))])

    def line(*mm):
        return [(100 + x * MM, 100 + y * MM) for x, y in mm]

    rows = [{"id": "wall", "line": line((0, 50), (1000, 50)), "primitives": ["d0i0"]},
            {"id": "face", "line": line((2810, 100), (5000, 100)), "primitives": []},
            {"id": "tile", "line": line((1500, 1510), (3500, 1510)), "primitives": [f"d{len(EXTERNAL) + len(INTERNAL)}i0"]},
            {"id": "half", "line": line((500, 50), (1500, 50)), "primitives": []},
            {"id": "nowhere"}]
    out = dispose_wall_candidates(pdf, 1, rows)
    assert {r["id"]: r["answer"] for r in out["rows"]} == {
        "wall": "lies_on_a_named_wall", "face": "lies_on_a_named_wall", "tile": "lies_on_no_named_wall",
        "half": "partly_on_a_named_wall", "nowhere": "not_locatable"}
    assert out["layers_of_candidates_on_no_named_wall"] == {"Finish_Floor": 1}
    assert out == dispose_wall_candidates(pdf, 1, rows[::-1])
    walls = measure_layered_plan(pdf, 1).walls
    tied = {r["id"]: r["wall_ids"] for r in dispose_wall_candidates(pdf, 1, rows, walls)["rows"]}
    top = next(w.wall_id for w in walls if "600 - 1,210 asw" in w.openings)
    assert tied == {"wall": [top], "face": [top], "tile": [], "half": [top], "nowhere": []}
    assert dispose_wall_candidates(plan(layers=(None, None)), 1, rows)["status"] == "abstained"


def test_replay_is_identical_and_the_module_names_no_project():
    pdf = plan()
    assert measure_layered_plan(pdf, 1).to_dict() == measure_layered_plan(pdf, 1).to_dict()
    source = Path("pb_layered_plan_measurement_shadow.py").read_text(encoding="utf8").lower()
    assert not any(word in source for word in ("3laurel", "laurel", "lot16", "maryborough", "enclosure_wall", "sha256"))


def test_no_live_module_imports_it():
    name = "pb_layered_plan_measurement_shadow"
    users = [p.name for p in Path(".").glob("*.py")
             if p.stem != name and name in p.read_text(encoding="utf8", errors="ignore")]
    assert users == ["pb_layered_plan_publication.py"]      # the owner-approved publisher only


def test_handoff_report_answers_every_unresolved_candidate_and_publishes_nothing(tmp_path):
    import inspect
    import json
    from types import SimpleNamespace as N

    from tools import run_source_closed_project_handoff as handoff

    assert inspect.signature(handoff.generate_project_handoff).parameters["layered_plan_measurement"].default is False
    pdf = tmp_path / "plan.pdf"
    pdf.write_bytes(plan())

    def member(name, *points):
        return N(wall_candidate_id=name, source_primitive_ids=(), centerline_pts=tuple((100 + x * MM, 100 + y * MM) for x, y in points))

    claim = N(unresolved_wall_candidate_ids=("w", "t", "gone"), canonical_walls=(
        N(page_id="1", plan_members=(member("w", (0, 50), (1000, 50)), member("t", (1500, 1500), (3000, 1500)),
                                     member("resolved", (0, 50), (900, 50)))),))
    summary = {}
    assert handoff._run_layered_plan_measurement(summary, claim, pdf, tmp_path) is None
    report = json.loads((tmp_path / "layered_plan_measurement_REVIEW_ONLY.json").read_text(encoding="utf8"))
    assert {r["id"]: r["answer"] for r in report["pages"][0]["unresolved_wall_candidates"]["rows"]} == {
        "w": "lies_on_a_named_wall", "t": "lies_on_no_named_wall"}
    assert report["unresolved_wall_candidates_without_geometry"] == ["gone"]
    assert summary["layered_plan_measurement"]["published"] is False
    assert report["document_joinery_head_mm"] is None

@pytest.mark.parametrize("swing, expected", [(870, "door"), (600, None), (None, None)])
def test_paired_opening_figures_require_own_swing(swing, expected):
    doc = fitz.open(stream=plan(swing=swing), filetype="pdf")
    page = doc[0]
    word = next(w for w in page.get_text("words") if w[4] == "870")
    rect = fitz.Rect(word[:4])
    page.add_redact_annot(rect, fill=False)
    page.apply_redactions(images=0, graphics=0)
    page.insert_text((rect.x0 - 8, rect.y1 - 1), "2,100 x 870", fontsize=5)
    m = measure_layered_plan(doc.tobytes(), 1)
    opening = next(o for o in m.openings if o.width_mm == 870)
    assert opening.kind == expected
    assert opening.height_mm == 2100

@pytest.mark.parametrize("style, expected", [("paired", True), ("single", False),
    ("offset", False), ("track", False), ("floor", False)])
@pytest.mark.parametrize("flip", [False, True])
def test_passage_head_requires_matching_native_wall_faces(style, expected, flip):
    from pb_layered_plan_measurement_shadow import _paired_passage_head
    doc = fitz.open()
    page = doc.new_page()
    layer = doc.add_ocg("Finish_Floor" if style == "floor" else "A-WALL-INTR")
    def pt(x, y):
        return (y, x) if flip else (x, y)
    for y in ([10] if style == "single" else [10, 12]):
        for n in range(5):
            a, b = n * 6, min(n * 6 + 3, 27)
            if y == 12 and style == "offset" and n == 2:
                a += 1
            page.draw_line(pt(a, y), pt(b, y), oc=layer)
    if style == "track":
        page.draw_line(pt(0, 11), pt(27, 11), oc=layer)
    gap = (10, 0, 12, 27) if flip else (0, 10, 27, 12)
    assert _paired_passage_head(gap, page.get_drawings()) is expected
