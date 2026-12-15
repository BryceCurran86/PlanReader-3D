"""CL01–CL10: the dimension-referenced stage of the canonical tracer, on synthetic plans only.

Two drafting styles are used: 1:100 with diagonal hash ticks and the wall-thickness figures left unbound (the extractor
prints them but does not bind them), and 1:50 with perpendicular ticks in a coloured dimension layer. Each plan is also
turned through an arbitrary angle: the stage must give the same answers for an angled room.
"""
from __future__ import annotations

import math
from dataclasses import dataclass, field
from types import SimpleNamespace

import fitz
import pytest

import pb_dimension_referenced_room_stage as stage
from pb_dimension_referenced_room_stage import (
    RING_NO_REFERENCE,
    RING_REFERENCE_CLOSED,
    RING_REFERENCE_PARTIAL,
    SCALE_ABSTAINED,
    SCALE_CONFLICT,
    SCALE_CONSENSUS,
    STATUS_FACE_BOUND,
    STATUS_PROJECTED,
    consensus_scale,
    ring_colour,
    run_stage,
)
from pb_new_source_trace_preview import source_native_trace_preview


@dataclass(frozen=True)
class Obs:
    dimension_id: str
    value: float
    endpoints: tuple | None
    bbox: tuple
    raw_text: str = ""
    unit: str = "mm"


@dataclass(frozen=True)
class Seg:
    segment_id: str
    start: tuple
    end: tuple
    stroke_color_rgb: tuple = (0.0, 0.0, 0.0)


@dataclass(frozen=True)
class Binding:
    observation_id: str
    dimension_line_id: str


@dataclass(frozen=True)
class Ring:
    record_id: str
    polygon_pdf_pts: tuple
    area_pt2: float
    status: object = field(default_factory=lambda: SimpleNamespace(value="CANDIDATE"))


def _rot(p, angle, centre=(300.0, 300.0)):
    c, s = math.cos(angle), math.sin(angle)
    x, y = p[0] - centre[0], p[1] - centre[1]
    return (centre[0] + c * x - s * y, centre[1] + s * x + c * y)


def _area(points):
    return abs(sum(points[i][0] * points[(i + 1) % len(points)][1] - points[(i + 1) % len(points)][0] * points[i][1]
                   for i in range(len(points)))) / 2.0


class Plan:
    """A 4000 x 5000 mm room inside 90 mm walls, dimensioned on its top and left sides."""

    def __init__(self, *, mm_per_pt, style, angle=0.0, bind_small=False, colour=(0, 0, 0), extra_text=()):
        self.k = mm_per_pt
        self.angle = angle
        t = 90.0 / mm_per_pt
        w, h = 4000.0 / mm_per_pt, 5000.0 / mm_per_pt
        x0, y0 = 150.0, 150.0
        r = lambda p: _rot(p, angle)
        self.inner = [(x0, y0), (x0 + w, y0), (x0 + w, y0 + h), (x0, y0 + h)]
        rects = {
            "top": [(x0 - t, y0 - t), (x0 + w + t, y0 - t), (x0 + w + t, y0), (x0 - t, y0)],
            "bottom": [(x0 - t, y0 + h), (x0 + w + t, y0 + h), (x0 + w + t, y0 + h + t), (x0 - t, y0 + h + t)],
            "left": [(x0 - t, y0), (x0, y0), (x0, y0 + h), (x0 - t, y0 + h)],
            "right": [(x0 + w, y0), (x0 + w + t, y0), (x0 + w + t, y0 + h), (x0 + w, y0 + h)],
        }
        self.strips = {f"strip:{k}": [r(p) for p in v] for k, v in rects.items()}
        self.outer = [r(p) for p in [(x0 - t, y0 - t), (x0 + w + t, y0 - t), (x0 + w + t, y0 + h + t),
                                     (x0 - t, y0 + h + t)]]
        ring_pts = tuple(r(p) for p in self.inner)
        self.rings = [Ring("ring:room", ring_pts, _area(ring_pts))]
        self.observations, self.segments, self.bindings = [], [], []
        rail_y, rail_x = y0 - t - 30.0, x0 - t - 30.0
        # horizontal chain: 90 | 4000 | 90 and overall 4180 on a second rail
        xs = [x0 - t, x0, x0 + w, x0 + w + t]
        values = [90.0, 4000.0, 90.0]
        self._chain("h", [(x, rail_y) for x in xs], values, bind_small, colour, style, r)
        self._figure("h_all", 4180.0, (x0 - t, rail_y - 15.0), (x0 + w + t, rail_y - 15.0), colour, r)
        ys = [y0 - t, y0, y0 + h, y0 + h + t]
        self._chain("v", [(rail_x, y) for y in ys], [90.0, 5000.0, 90.0], bind_small, colour, style, r)
        self._figure("v_all", 5180.0, (rail_x - 15.0, y0 - t), (rail_x - 15.0, y0 + h + t), colour, r)
        for i, (value, centre) in enumerate(extra_text):
            c = r(centre)
            self.observations.append(Obs(f"extra{i}", value, None, (c[0] - 4, c[1] - 2, c[0] + 4, c[1] + 2)))

    def _tick(self, name, p, style, colour, r, direction):
        if style == "hash":
            a, b = (p[0] - 2.0, p[1] + 2.0), (p[0] + 2.0, p[1] - 2.0)
        elif direction == "h":
            a, b = (p[0], p[1] - 3.0), (p[0], p[1] + 3.0)
        else:
            a, b = (p[0] - 3.0, p[1]), (p[0] + 3.0, p[1])
        self.segments.append(Seg(name, r(a), r(b), colour))

    def _figure(self, name, value, a, b, colour, r, bound=True):
        mid = ((a[0] + b[0]) / 2.0, (a[1] + b[1]) / 2.0)
        c = r((mid[0], mid[1] - 3.0) if a[1] == b[1] else (mid[0] - 3.0, mid[1]))
        bbox = (c[0] - 4, c[1] - 2, c[0] + 4, c[1] + 2)
        if bound:
            self.observations.append(Obs(name, value, (r(a), r(b)), bbox, str(int(value))))
            self.segments.append(Seg(f"line:{name}", r(a), r(b), colour))
            self.bindings.append(Binding(name, f"line:{name}"))
        else:
            self.observations.append(Obs(name, value, None, bbox, str(int(value))))

    def _chain(self, name, points, values, bind_small, colour, style, r):
        for i, p in enumerate(points):
            self._tick(f"tick:{name}{i}", p, style, colour, r, name)
        for i, (value, a, b) in enumerate(zip(values, points, points[1:])):
            self._figure(f"{name}{i}", value, a, b, colour, r, bound=bind_small or value > 400)
        # the rail itself is one drawn line
        self.segments.append(Seg(f"rail:{name}", r(points[0]), r(points[-1]), colour))

    def run(self, **overrides):
        kwargs = dict(observations=self.observations, bindings=self.bindings, segments=self.segments,
                      strips=self.strips, rings=self.rings, outer_polygon=self.outer)
        kwargs.update(overrides)
        return run_stage(**kwargs)


STYLES = [
    pytest.param(dict(mm_per_pt=100 * 25.4 / 72, style="hash"), id="1to100_hash_unbound_thickness"),
    pytest.param(dict(mm_per_pt=50 * 25.4 / 72, style="tick", bind_small=True, colour=(0.8, 0.1, 0.1)),
                 id="1to50_perpendicular_red_layer"),
]
ANGLES = [0.0, math.radians(30.0)]


@pytest.mark.parametrize("plan_kwargs", STYLES)
@pytest.mark.parametrize("angle", ANGLES, ids=["upright", "angled_30deg"])
def test_scale_references_thickness_and_closed_ring(plan_kwargs, angle):
    plan = Plan(angle=angle, **plan_kwargs)
    result = plan.run()
    assert result.scale["status"] == SCALE_CONSENSUS
    assert result.scale["mm_per_pt"] == pytest.approx(plan.k, rel=1e-4)
    # CL02/CL04: every reference line of a figure lands on a traced face
    assert result.reference_lines and all(l.status == STATUS_FACE_BOUND for l in result.reference_lines)
    # CL07: each 90 is thickness evidence on one strip, never a room dimension
    thick = [w for w in result.wall_thickness_evidence if w["value_mm"] == 90.0]
    assert len(thick) == 4
    assert all(w["status"] == "AUTHENTICATED_THICKNESS" and len(w["strip_keys"]) == 1 and not w["room_dimension"]
               for w in thick)
    # CL01: the outer faces are referenced on both axes and the overall figures equal the outer extent
    reg = result.perimeter_registration
    if angle == 0.0:
        assert reg["status"] == "REGISTERED"
        assert all(axis["overall_figure_matches_extent"] for axis in reg["axes"].values())
    else:
        assert reg["outer_bound_reference_lines"] >= 4
    # CL08/CL09: the room is closed by reference lines, the 4000 and 5000 span its own edges, area agrees
    (ring,) = result.rings
    assert ring["status"] == RING_REFERENCE_CLOSED
    assert sorted(s["value_mm"] for s in ring["figured_spans"]) == [4000.0, 5000.0]
    assert ring["reference_area_m2_review"] == pytest.approx(20.0, abs=0.01)
    assert ring["tracer_area_m2_review"] == pytest.approx(20.0, abs=0.01)
    assert len(ring["reference_corners"]) == 4
    assert ring["geometry_of_record"] == "tracer_ring" and ring["takeoff_eligible"] is False


def test_unbound_thickness_figures_are_recovered_from_rail_gaps():
    plan = Plan(mm_per_pt=100 * 25.4 / 72, style="hash")
    result = plan.run()
    recovered = sorted(f["value_mm"] for f in result.figures if f["recovered_from_rail_gap"])
    assert recovered == [90.0, 90.0, 90.0, 90.0]


def test_rail_gap_with_two_candidate_figures_recovers_nothing():
    k = 100 * 25.4 / 72
    t = 90.0 / k
    # a second "90" printed over the same left-hand gap of the top rail
    plan = Plan(mm_per_pt=k, style="hash",
                extra_text=[(90.0, (150.0 - t / 2.0, 150.0 - t - 30.0 - 3.0))])
    result = plan.run()
    rec = [f for f in result.figures if f["recovered_from_rail_gap"]]
    assert len(rec) == 3   # the ambiguous gap is left unread; the other three still are


def test_tick_in_another_colour_is_not_a_reference_point():
    k = 50 * 25.4 / 72
    plan = Plan(mm_per_pt=k, style="tick", colour=(0.8, 0.1, 0.1))   # the 90s are unbound in this variant
    recoloured = [Seg(s.segment_id, s.start, s.end, (0, 0, 0)) if s.segment_id.startswith("tick:") else s
                  for s in plan.segments]
    result = plan.run(segments=recoloured)
    assert not [f for f in result.figures if f["recovered_from_rail_gap"]]
    assert not [w for w in result.wall_thickness_evidence if w["value_mm"] == 90.0]


def test_figure_disagreeing_with_the_page_scale_is_dropped():
    plan = Plan(mm_per_pt=100 * 25.4 / 72, style="hash")
    a, b = (500.0, 500.0), (600.0, 500.0)
    bad = Obs("bad", 1234.0, (a, b), (545, 495, 555, 499))
    result = plan.run(observations=plan.observations + [bad])
    assert "bad" not in {f["observation_id"] for f in result.figures}
    assert not [l for l in result.reference_lines if "bad" in l.observation_ids]


def test_scale_abstains_and_conflicts():
    few = [Obs("a", 4000.0, ((0, 0), (113.4, 0)), (0, 0, 1, 1))]
    assert consensus_scale(few)[0]["status"] == SCALE_ABSTAINED
    two_scales = [Obs(f"a{i}", 4000.0, ((0, 0), (113.39, 0)), (0, 0, 1, 1)) for i in range(3)] + \
                 [Obs(f"b{i}", 4000.0, ((0, 0), (226.77, 0)), (0, 0, 1, 1)) for i in range(3)]
    status, accepted = consensus_scale(two_scales)
    assert status["status"] == SCALE_CONFLICT and accepted == []
    plan = Plan(mm_per_pt=100 * 25.4 / 72, style="hash")
    result = plan.run(observations=few)
    assert result.status == "ABSTAINED" and result.reference_lines == [] and result.rings == []


def test_projected_line_without_a_traced_face_is_never_a_wall():
    """CL04/CL18: a bench drawn in the room is not a strip; a figure to its edge stays projected only."""
    k = 100 * 25.4 / 72
    plan = Plan(mm_per_pt=k, style="hash")
    bench_edge = 150.0 + 600.0 / k
    a, b = (150.0, 260.0), (bench_edge, 260.0)
    bench_figure = Obs("bench", 600.0, (a, b), (160, 255, 170, 258))
    strips_before = {k_: list(v) for k_, v in plan.strips.items()}
    result = plan.run(observations=plan.observations + [bench_figure])
    bench_lines = [l for l in result.reference_lines if l.observation_ids == ("bench",)]
    assert bench_lines and all(l.status == STATUS_PROJECTED and not l.bound_strip_keys for l in bench_lines)
    assert all(l.to_dict()["physical_wall_authenticated"] is False for l in result.reference_lines)
    assert plan.strips == strips_before     # the stage adds no wall
    (ring,) = result.rings
    assert ring["status"] == RING_REFERENCE_CLOSED   # the bench does not cut or reshape the room


def test_small_figure_over_a_fixture_is_not_wall_thickness():
    k = 100 * 25.4 / 72
    plan = Plan(mm_per_pt=k, style="tick", bind_small=True)
    a, b = (200.0, 220.0), (200.0 + 90.0 / k, 220.0)   # a 90 across a fixture, no strip there
    fixture = Obs("fixture90", 90.0, (a, b), (199, 215, 204, 218))
    result = plan.run(observations=plan.observations + [fixture])
    row = next(w for w in result.wall_thickness_evidence if w["observation_id"] == "fixture90")
    assert row["status"] == "UNBOUND_SMALL_FIGURE" and row["strip_keys"] == []


def test_non_rectangular_ring_is_never_squared():
    """CL09: an L-shaped ring keeps its six vertices; only edges on reference lines are referenced."""
    k = 100 * 25.4 / 72
    plan = Plan(mm_per_pt=k, style="hash")
    x0, y0 = 150.0, 150.0
    w, h = 4000.0 / k, 5000.0 / k
    notch = [(x0, y0), (x0 + w, y0), (x0 + w, y0 + h / 2), (x0 + w / 2, y0 + h / 2), (x0 + w / 2, y0 + h),
             (x0, y0 + h)]
    ring = Ring("ring:L", tuple(notch), _area(notch))
    result = plan.run(rings=[ring])
    (row,) = result.rings
    assert row["vertex_count"] == 6 and row["rectangular"] is False
    assert row["status"] == RING_REFERENCE_PARTIAL
    assert row["reference_polygon_pdf_pts"] is None
    assert [e["start"] for e in row["edges"]] == [[round(x, 3), round(y, 3)] for x, y in notch]


def test_ring_far_from_every_reference_line_has_none():
    plan = Plan(mm_per_pt=100 * 25.4 / 72, style="hash")
    far = ((600.0, 600.0), (640.0, 600.0), (640.0, 650.0), (600.0, 650.0))
    (row,) = plan.run(rings=[Ring("ring:far", far, _area(far))]).rings
    assert row["status"] == RING_NO_REFERENCE and row["figured_spans"] == []


def test_ring_colour_is_stable_and_distinct():
    assert ring_colour("ring:a") == ring_colour("ring:a")
    assert ring_colour("ring:a") != ring_colour("ring:b")
    assert all(0.0 <= c <= 1.0 for c in ring_colour("ring:a"))


def test_stage_records_are_diagnostic_only():
    payload = Plan(mm_per_pt=100 * 25.4 / 72, style="hash").run().to_dict()
    assert payload["diagnostic_only"] is True
    assert payload["takeoff_eligible"] is False
    assert payload["commercial_projection_allowed"] is False
    assert payload["physical_room_identity_issued"] is False
    assert payload["tracer_geometry_changed"] is False


def test_stage_draws_on_a_canvas():
    result = Plan(mm_per_pt=100 * 25.4 / 72, style="hash").run()
    with fitz.open() as doc:
        canvas = doc.new_page(width=700, height=700)
        stage.draw_stage(canvas, result)
        assert canvas.get_drawings()


# ------------------------------------------------------------------------------- inside the canonical tracer
ROOM = ((160, 300, 165, 480), (530, 300, 535, 480), (165, 300, 530, 305), (165, 475, 530, 480))


def _pdf(tmp_path):
    path = tmp_path / "plan.pdf"
    with fitz.open() as doc:
        page = doc.new_page(width=700, height=700)
        for rect in ROOM:
            page.draw_rect(fitz.Rect(*rect), color=None, fill=(0, 0, 0))
        doc.save(path)
    return path


@pytest.fixture
def classified_floor_plan(monkeypatch):
    import pb_source_floor_plan_page_scope as scope
    monkeypatch.setattr(scope, "classify_source_floor_plan_pages", lambda doc, indices, **kw:
        SimpleNamespace(decisions=[SimpleNamespace(page_index=i, classification=scope.FLOOR_PLAN,
                                                   is_mixed_sheet=False) for i in indices]))


def test_tracer_default_enables_stage_without_changing_geometry(tmp_path, classified_floor_plan):
    path = _pdf(tmp_path)
    default_summary, default_png = source_native_trace_preview(path, 0, dimension_reference_stage=False)
    staged_summary, staged_png = source_native_trace_preview(path, 0)
    assert "dimension_reference_stage" not in default_summary
    block = staged_summary.pop("dimension_reference_stage")
    assert block["diagnostic_only"] is True and block["takeoff_eligible"] is False
    assert staged_summary == default_summary
    assert staged_png == default_png


def test_tracer_reports_the_stage_snapshot_only_when_enabled(tmp_path, classified_floor_plan):
    path = _pdf(tmp_path)
    stages_off, stages_on = [], []
    source_native_trace_preview(path, 0, dimension_reference_stage=False, progress_callback=lambda p: stages_off.append(p["stage"]))
    source_native_trace_preview(path, 0,
                                progress_callback=lambda p: stages_on.append(p["stage"]))
    names = [name for name, _ in stage.ANIMATION_FRAMES]
    assert not set(names).intersection(stages_off)
    assert [s for s in stages_on if s in names] == names
    assert [s for s in stages_on if s not in names] == stages_off


def test_tracer_stage_failure_is_contained(tmp_path, monkeypatch, classified_floor_plan):
    path = _pdf(tmp_path)

    def boom(*args, **kwargs):
        raise RuntimeError("stage failed")

    monkeypatch.setattr(stage, "stage_for_page", boom)
    default_summary, _ = source_native_trace_preview(path, 0, dimension_reference_stage=False)
    summary, _ = source_native_trace_preview(path, 0)
    block = summary.pop("dimension_reference_stage")
    assert block["status"] == "ERROR" and block["takeoff_eligible"] is False
    assert summary == default_summary


# ------------------------------------------------------------------------------- CL11: exterior-role witness
@pytest.mark.parametrize("plan_kwargs", STYLES)
def test_outer_faces_dimensioned_from_outside_are_witnessed(plan_kwargs):
    witness = Plan(**plan_kwargs).run().exterior_role_witness
    assert witness["status"] == "WITNESSED" and witness["witnessed_length_fraction"] == 1.0
    assert witness["counted_edges"] == 4 and witness["exterior_role_authenticated_here"] is False


def test_outer_face_no_figure_reaches_is_unwitnessed():
    k = 100 * 25.4 / 72
    plan = Plan(mm_per_pt=k, style="hash")
    t = 90.0 / k
    x0, y0, w, h = 150.0, 150.0, 4000.0 / k, 5000.0 / k
    # the right-hand wall steps out 1000 mm over its lower half; no figure dimensions the step
    step = 1000.0 / k
    outer = [(x0 - t, y0 - t), (x0 + w + t, y0 - t), (x0 + w + t, y0 + h / 2), (x0 + w + t + step, y0 + h / 2),
             (x0 + w + t + step, y0 + h + t), (x0 - t, y0 + h + t)]
    witness = plan.run(outer_polygon=outer).exterior_role_witness
    assert witness["status"] == "PARTIAL"
    assert {(e["start"][0], e["end"][0]) for e in witness["unwitnessed_edges"]} >= {
        (round(x0 + w + t + step, 3), round(x0 + w + t + step, 3))}


def test_figures_inside_the_building_do_not_witness_its_exterior():
    k = 100 * 25.4 / 72
    plan = Plan(mm_per_pt=k, style="hash")
    inside_only = [o for o in plan.observations if o.endpoints is None]   # drop every outside, bound figure
    t = 90.0 / k
    x0, y0, w, h = 150.0, 150.0, 4000.0 / k, 5000.0 / k
    inner = [Obs(f"in{i}", v, (a, b), (0, 0, 1, 1)) for i, (v, a, b) in enumerate([
        (4000.0, (x0, y0 + 20), (x0 + w, y0 + 20)), (4000.0, (x0, y0 + 40), (x0 + w, y0 + 40)),
        (5000.0, (x0 + 20, y0), (x0 + 20, y0 + h))])]
    witness = plan.run(observations=inside_only + inner).exterior_role_witness
    assert witness["status"] == "UNWITNESSED" and witness["outside_figures"] == 0


# ------------------------------------------------------------------------------- CL25/MAX05: wall-width pockets
def test_room_is_not_a_wall_width_pocket_but_a_post_cavity_is():
    k = 100 * 25.4 / 72
    plan = Plan(mm_per_pt=k, style="hash")
    t = 90.0 / k
    # a 90 x 90 mm void between two strips: a pocket, not a room
    px, py = 300.0, 300.0
    pocket = ((px, py), (px + t, py), (px + t, py + t), (px, py + t))
    strips = dict(plan.strips)
    strips["strip:pa"] = [(px - t, py - 20), (px, py - 20), (px, py + 20), (px - t, py + 20)]
    strips["strip:pb"] = [(px + t, py - 20), (px + 2 * t, py - 20), (px + 2 * t, py + 20), (px + t, py + 20)]
    rows = plan.run(strips=strips, rings=plan.rings + [Ring("ring:pocket", pocket, _area(pocket))]).rings
    by_id = {r["ring_record_id"]: r for r in rows}
    assert by_id["ring:room"]["wall_width_pocket"] is False
    assert by_id["ring:pocket"]["wall_width_pocket"] is True


def test_pocket_needs_a_touching_strip_to_decide():
    plan = Plan(mm_per_pt=100 * 25.4 / 72, style="hash")
    far = ((600.0, 600.0), (601.0, 600.0), (601.0, 601.0), (600.0, 601.0))
    (row,) = plan.run(rings=[Ring("ring:far", far, _area(far))]).rings
    assert row["wall_width_pocket"] is None


# ------------------------------------------------------------------------------- CL15: shared wall identities
def test_shared_wall_lists_both_rooms_and_a_door_is_not_a_wall():
    a = Ring("ring:a", ((0, 0), (10, 0), (10, 10), (0, 10)), 100.0)
    b = Ring("ring:b", ((12, 0), (22, 0), (22, 10), (12, 10)), 100.0)
    a = SimpleNamespace(**{**a.__dict__, "edge_owner_ids": (("wall:1",), ("wall:9",), ("wall:2",), ("wall:3",))})
    b = SimpleNamespace(**{**b.__dict__, "edge_owner_ids": (("wall:4",), ("wall:5",), ("wall:6",),
                                                           ("wall:9", "closure:door7"))})
    rows = {r["owner_id"]: r for r in stage.shared_wall_identities([a, b], {"ring:a": ["BED 1"], "ring:b": ["HALL"]})}
    assert rows["wall:9"]["kind"] == "shared_internal_wall"
    assert rows["wall:9"]["room_names"] == [["BED 1"], ["HALL"]]
    assert rows["closure:door7"]["kind"] == "doorway_closure"
    assert rows["wall:1"]["kind"] == "single_room_face"


# ------------------------------------------------------------------------------- CL14: open boundary gaps
def _partitioned(gap_mm, *, split_ring=False):
    k = 100 * 25.4 / 72
    plan = Plan(mm_per_pt=k, style="hash")
    t = 90.0 / k
    x0, y0, w, h = 150.0, 150.0, 4000.0 / k, 5000.0 / k
    xp = x0 + 2000.0 / k
    a = (h - gap_mm / k) / 2.0
    strips = dict(plan.strips)
    strips["strip:pa"] = [(xp, y0), (xp + t, y0), (xp + t, y0 + a), (xp, y0 + a)]
    strips["strip:pb"] = [(xp, y0 + h - a), (xp + t, y0 + h - a), (xp + t, y0 + h), (xp, y0 + h)]
    figure = Obs("to_partition", 2000.0, ((x0, y0 - t - 60.0), (xp, y0 - t - 60.0)), (0, 0, 1, 1))
    rings = plan.rings
    if split_ring:   # a doorway closure across the gap splits the space into two rings
        left = ((x0, y0), (xp, y0), (xp, y0 + h), (x0, y0 + h))
        right = ((xp + t, y0), (x0 + w, y0), (x0 + w, y0 + h), (xp + t, y0 + h))
        rings = [Ring("ring:left", left, _area(left)), Ring("ring:right", right, _area(right))]
    return plan.run(strips=strips, observations=plan.observations + [figure], rings=rings)


def test_gap_between_collinear_wall_faces_inside_a_ring_is_reported_not_closed():
    result = _partitioned(900.0)
    gaps = [g for g in result.boundary_gaps if g["gap_mm"] == pytest.approx(900.0, abs=1.0)]
    assert len(gaps) == 1
    (gap,) = gaps
    assert gap["ring_record_ids"] == ["ring:room"]
    assert gap["status"] == "OPEN_GAP_ON_REFERENCE_LINE"
    assert gap["physical_wall_authenticated"] is False and gap["closed_here"] is False
    assert gap["strip_keys_either_side"] == [["strip:pa"], ["strip:pb"]]


def test_wide_open_plan_connection_is_not_a_missing_segment():
    assert not [g for g in _partitioned(3500.0).boundary_gaps if g["gap_mm"] > 3000.0]
    assert not _partitioned(3500.0).boundary_gaps


def test_gap_already_closed_by_a_doorway_is_not_reported():
    assert _partitioned(900.0, split_ring=True).boundary_gaps == []


# ------------------------------------------------------------------------------- floor-plan pages only (owner)
def _titled_page(doc, title):
    """A sheet with a drawing-title block, the layout the existing page-role scope reads."""
    from tests.test_source_floor_plan_page_scope import _page

    _page(doc, title=title)
    return doc[-1]


@pytest.mark.parametrize("title", ["ELEVATIONS", "SITE PLAN", "ROOF PLAN"])
def test_stage_does_not_read_dimensions_off_a_floor_plan(title, monkeypatch):
    import pb_figured_dimension_evidence

    called = []
    monkeypatch.setattr(pb_figured_dimension_evidence, "extract_dimension_evidence_bundle",
                        lambda *a, **k: called.append(1))
    with fitz.open() as doc:
        page = _titled_page(doc, title)
        result = stage.stage_for_page(page, page_index=0, strips={}, rings=[])
    assert called == []
    # a horizontal sheet of another role is a companion: read only by registration onto its floor plan, never here
    assert result.status == "ABSTAINED" and result.reason_codes in ([stage.REASON_NOT_FLOOR_PLAN],
                                                                    [stage.REASON_COMPANION_PAGE])
    assert result.to_dict()["page_role"]["classification"] != "floor_plan"


def test_stage_runs_on_a_floor_plan_page():
    with fitz.open() as doc:
        page = _titled_page(doc, "FLOOR PLAN")
        result = stage.stage_for_page(page, page_index=0, strips={}, rings=[])
    assert result.to_dict()["page_role"]["classification"] == "floor_plan"
    assert stage.REASON_NOT_FLOOR_PLAN not in result.reason_codes


def test_caller_page_role_overrides_and_is_typed():
    with fitz.open() as doc:
        page = _titled_page(doc, "FLOOR PLAN")
        assert stage.stage_for_page(page, page_index=0, strips={}, rings=[],
                                    floor_plan_page=False).reason_codes == [stage.REASON_NOT_FLOOR_PLAN]
        with pytest.raises(TypeError):
            stage.stage_for_page(page, page_index=0, strips={}, rings=[], floor_plan_page="yes")


# ------------------------------------------------------------------------------- CL13/CL15/CL16/CL17/CL18/CL19
WALL_OWNERS = (("layered_wall_strip:1",), ("layered_wall_strip:2",), ("layered_wall_strip:3",),
               ("layered_wall_strip:4",))


def _owned(ring, owners, **extra):
    return SimpleNamespace(record_id=ring.record_id, polygon_pdf_pts=ring.polygon_pdf_pts, area_pt2=ring.area_pt2,
                           status=ring.status, edge_owner_ids=owners, **extra)


def _tuple_keyed(plan):
    """The recorder's real key shape: (path_index, x0, y0, x1, y1)."""
    order = {"strip:top": 1, "strip:right": 2, "strip:bottom": 3, "strip:left": 4}
    out = {}
    for key, poly in plan.strips.items():
        xs, ys = [p[0] for p in poly], [p[1] for p in poly]
        out[(order[key], min(xs), min(ys), max(xs), max(ys))] = poly
    return out


@pytest.mark.parametrize("angle", ANGLES, ids=["upright", "angled_30deg"])
def test_cl13_every_room_corner_is_an_authenticated_wall_junction(angle):
    plan = Plan(mm_per_pt=100 * 25.4 / 72, style="hash", angle=angle)
    (row,) = plan.run(rings=[_owned(plan.rings[0], WALL_OWNERS)]).rings
    junctions = row["wall_junctions"]
    assert len(junctions) == 4
    assert all(j["status"] == "JUNCTION_AUTHENTICATED" and j["junction_kind"] == "two_wall_junction"
               for j in junctions)
    assert all(abs(abs(j["turn_deg"]) - 90.0) < 0.01 for j in junctions)


def test_cl13_doorway_corner_is_a_jamb_and_unreferenced_corner_is_not_authenticated():
    plan = Plan(mm_per_pt=100 * 25.4 / 72, style="hash")
    owners = (("layered_wall_strip:1",), ("layered_doorway_closure:d1",), ("layered_wall_strip:3",),
              ("layered_wall_strip:4",))
    (row,) = plan.run(rings=[_owned(plan.rings[0], owners)]).rings
    statuses = [j["status"] for j in row["wall_junctions"]]
    assert statuses.count("DOORWAY_JAMB") == 2 and statuses.count("JUNCTION_AUTHENTICATED") == 2
    far = ((600.0, 600.0), (640.0, 600.0), (640.0, 650.0), (600.0, 650.0))
    (far_row,) = plan.run(rings=[_owned(Ring("ring:far", far, _area(far)), WALL_OWNERS)]).rings
    assert {j["status"] for j in far_row["wall_junctions"]} == {"WALL_JUNCTION_UNREFERENCED"}


def test_cl15_shared_wall_carries_both_rooms_and_its_authenticated_thickness():
    plan = Plan(mm_per_pt=100 * 25.4 / 72, style="hash")
    strips = _tuple_keyed(plan)
    result = plan.run(strips=strips, rings=[_owned(plan.rings[0], WALL_OWNERS)])
    rows = {r["owner_id"]: r for r in result.shared_walls}
    assert rows["layered_wall_strip:1"]["authenticated_thickness_mm"] == [90.0]
    a = Ring("ring:a", ((0, 0), (10, 0), (10, 10), (0, 10)), 100.0)
    b = Ring("ring:b", ((12, 0), (22, 0), (22, 10), (12, 10)), 100.0)
    a = _owned(a, (("layered_wall_strip:1",), ("layered_wall_strip:9",), ("layered_wall_strip:2",),
                   ("layered_wall_strip:3",)))
    b = _owned(b, (("layered_wall_strip:4",), ("layered_wall_strip:5",), ("layered_wall_strip:6",),
                   ("layered_wall_strip:9",)))
    thick = [{"status": "AUTHENTICATED_THICKNESS", "value_mm": 90.0, "strip_keys": [str((9, 1.0, 2.0, 3.0, 4.0))]}]
    (row,) = [r for r in stage.shared_wall_identities([a, b], {"ring:a": ["BED 1"], "ring:b": ["HALL"]}, thick)
              if r["owner_id"] == "layered_wall_strip:9"]
    assert row["kind"] == "shared_internal_wall" and row["both_room_identities_named"] is True
    assert row["room_names"] == [["BED 1"], ["HALL"]] and row["authenticated_thickness_mm"] == [90.0]


def test_cl16_open_plan_room_stays_one_parent_with_named_sections():
    rows = [{"ring_record_id": "ring:open", "room_names": ["KITCHEN", "DINING", "KITCHEN"]},
            {"ring_record_id": "ring:bed", "room_names": ["BED 1"]}]
    gaps = [{"ring_record_ids": ["ring:open"], "gap_mm": 900.0}]
    links = [{"closure_id": "layered_doorway_closure:d1", "ring_record_ids": ["ring:bed", "ring:open"]}]
    (room,) = stage.open_plan_rooms(rows, gaps, links)
    assert room["physical_parent_ring_id"] == "ring:open"
    assert room["section_names"] == ["KITCHEN", "DINING"] and room["section_label_count"] == 3
    assert room["section_boundary_gap_candidates"] == gaps
    assert room["doorway_closure_ids"] == ["layered_doorway_closure:d1"]
    assert room["dividing_wall_created"] is False and room["sections_split_here"] is False


def test_cl17_door_is_tied_to_the_edge_it_forms_on_each_room_polygon():
    k = 100 * 25.4 / 72
    door = 820.0 / k
    left = Ring("ring:left", ((0, 0), (50, 0), (50, 20), (50, 20 + door), (50, 60), (0, 60)), 3000.0)
    right = Ring("ring:right", ((50, 0), (100, 0), (100, 60), (50, 60), (50, 20 + door), (50, 20)), 3000.0)
    closure = "layered_doorway_closure:d7"
    left = _owned(left, (("layered_wall_strip:1",), ("layered_wall_strip:2",), (closure,),
                         ("layered_wall_strip:2",), ("layered_wall_strip:3",), ("layered_wall_strip:4",)))
    right = _owned(right, (("layered_wall_strip:1",), ("layered_wall_strip:5",), ("layered_wall_strip:3",),
                           ("layered_wall_strip:2",), (closure,), ("layered_wall_strip:2",)))
    rows = [stage.ring_references(r, [], [], k) for r in (left, right)]
    (link,) = stage.doorway_room_links([left, right], rows, {"ring:left": ["BED 1"], "ring:right": ["HALL"]}, k)
    assert link["kind"] == "door_between_two_rooms"
    assert link["chord_width_mm"] == pytest.approx(820.0, abs=0.5)
    assert {(e["ring_record_id"], e["edge_index"]) for e in link["polygon_edges"]} == {("ring:left", 2),
                                                                                       ("ring:right", 4)}
    assert link["room_names"] == [["BED 1"], ["HALL"]] and link["closure_created_here"] is False


def test_cl18_cabinetry_on_a_wall_face_line_is_never_a_wall_anywhere_in_the_output():
    """A bench/cabinet outline collinear with a dimensioned wall face is not a traced strip, so no output uses it."""
    k = 100 * 25.4 / 72
    plan = Plan(mm_per_pt=k, style="hash")
    x0, y0 = 150.0, 150.0
    cabinet = [(x0, y0 + 40.0), (x0 + 600.0 / k, y0 + 40.0), (x0 + 600.0 / k, y0 + 60.0), (x0, y0 + 60.0)]
    bench = Obs("bench", 600.0, ((x0, y0 + 30.0), (x0 + 600.0 / k, y0 + 30.0)), (0, 0, 1, 1))
    result = plan.run(observations=plan.observations + [bench], rings=[_owned(plan.rings[0], WALL_OWNERS)])
    keys = set(plan.strips)
    assert all(set(l.bound_strip_keys) <= keys for l in result.reference_lines)
    assert all(set(w["strip_keys"]) <= keys for w in result.wall_thickness_evidence)
    assert all(set(sum(g["strip_keys_either_side"], [])) <= keys for g in result.boundary_gaps)
    bench_lines = [l for l in result.reference_lines if "bench" in l.observation_ids]
    assert any(l.status == STATUS_PROJECTED for l in bench_lines)   # the cabinet's far edge is not a wall
    (row,) = result.rings
    assert row["status"] == RING_REFERENCE_CLOSED and row["vertex_count"] == 4
    assert {j["status"] for j in row["wall_junctions"]} == {"JUNCTION_AUTHENTICATED"}
    assert cabinet   # drawn on the page, never passed to the stage as a wall


def test_cl19_animation_frames_are_ordered_and_each_draws():
    names = [n for n, _ in stage.ANIMATION_FRAMES]
    fractions = [f for _, f in stage.ANIMATION_FRAMES]
    assert fractions == sorted(fractions) and fractions[0] >= .56 and fractions[-1] < .6
    assert len(set(names)) == len(names) == 5
    plan = Plan(mm_per_pt=100 * 25.4 / 72, style="hash")
    result = _partitioned(900.0)
    result.rings[0]["wall_junctions"] = [{"vertex": [150.0, 150.0], "status": "JUNCTION_AUTHENTICATED"}]
    counts = []
    for name in names:
        with fitz.open() as doc:
            canvas = doc.new_page(width=700, height=700)
            stage.draw_stage_frame(canvas, result, name)
            counts.append(len(canvas.get_drawings()))
    assert all(c > 0 for c in counts)
    assert counts[-1] > counts[0]
    with fitz.open() as doc, pytest.raises(ValueError):
        stage.draw_stage_frame(doc.new_page(), result, "nope")
    assert plan


# ------------------------------------------------------------------------------- companion plans (owner, 12 Dec)
from pb_dimension_referenced_room_stage import (  # noqa: E402
    CompanionPlan,
    SCOPE_COMPANION,
    SCOPE_EXCLUDED,
    SCOPE_STRUCTURAL,
    SCOPE_UNPROVEN,
    dimension_page_scope,
    register_companion,
)

K100 = 100 * 25.4 / 72


def _decision(classification="floor_plan", sheet_role="floor_plan", mixed=False, viewport_types=(), title=""):
    return SimpleNamespace(page_index=0, classification=classification, reason_code="test", sheet_role=sheet_role,
                           is_mixed_sheet=mixed, viewport_types=viewport_types, title=title)


@pytest.mark.parametrize("decision, scope", [
    (_decision(), SCOPE_STRUCTURAL),
    (_decision("floor_plan", "mixed_floor_plan", mixed=True), SCOPE_STRUCTURAL),
    (_decision("not_floor_plan", "other_drawing"), SCOPE_COMPANION),       # e.g. a finishes & partitions plan
    (_decision("not_floor_plan", "setout"), SCOPE_COMPANION),
    (_decision("not_floor_plan", "reflected_ceiling_plan"), SCOPE_COMPANION),
    (_decision("not_floor_plan", "elevation"), SCOPE_EXCLUDED),
    (_decision("not_floor_plan", "section"), SCOPE_EXCLUDED),
    (_decision("not_floor_plan", "detail"), SCOPE_EXCLUDED),
    (_decision("not_floor_plan", "roof_plan"), SCOPE_EXCLUDED),
    (_decision("not_floor_plan", "schedule"), SCOPE_EXCLUDED),
    (_decision("unproven", "unproven"), SCOPE_UNPROVEN),
    (None, SCOPE_UNPROVEN),
])
def test_dimension_scope_comes_from_the_existing_page_role(decision, scope):
    assert dimension_page_scope(decision) == scope


def _inverse(p, k, ratio, t):
    """Companion-sheet coordinates of a structural point under p_s = rot_k(p_c * ratio) + t."""
    x, y = p[0] - t[0], p[1] - t[1]
    for _ in range(k % 4):
        x, y = y, -x
    return (x / ratio, y / ratio)


SHARED_LINES = tuple(((160.0 + 9.0 * i, 160.0), (160.0 + 9.0 * i, 260.0)) for i in range(10)) + \
    tuple(((160.0, 165.0 + 11.0 * i), (250.0, 165.0 + 11.0 * i)) for i in range(4))


def _structural_linework(plan):
    lines = list(SHARED_LINES)
    for poly in plan.strips.values():
        for a, b in zip(poly, poly[1:] + poly[:1]):
            if math.dist(a, b) >= 20.0:
                lines.append((a, b))
    return lines


def _companion(plan, *, k=0, ratio=1.0, t=(-60.0, -40.0), page_index=7, extra_figures=(), linework=None):
    """The plan's dimensioning drawn again on another sheet, moved by the inverse of (k, ratio, t)."""
    inv = lambda p: _inverse(p, k, ratio, t)
    obs = [Obs(o.dimension_id + "@c", o.value, tuple(inv(e) for e in o.endpoints) if o.endpoints else None,
               o.bbox, o.raw_text) for o in plan.observations] + list(extra_figures)
    segs = [Seg(s.segment_id + "@c", inv(s.start), inv(s.end), s.stroke_color_rgb) for s in plan.segments]
    binds = [Binding(b.observation_id + "@c", b.dimension_line_id + "@c") for b in plan.bindings]
    scale, accepted = consensus_scale(obs)
    figs = stage._attach_dimension_lines(accepted, binds)
    ticks, rec = stage.recover_rail_points(figs, obs, segs, float(scale["mm_per_pt"]))
    figs = [stage.AcceptedFigure(f.observation_id, f.raw_text, f.value_mm, f.endpoints, f.drawn_pt,
                                 f.dimension_line_id, f.small, f.recovered, page_index) for f in figs + rec]
    if linework is None:
        linework = tuple((inv(a), inv(b)) for a, b in _structural_linework(plan))
    return CompanionPlan(page_index, "FLOOR FINISHES & PARTITIONS", "other_drawing", scale, tuple(figs),
                         tuple(ticks), tuple(linework))


def _vertical_only(plan):
    """The structural sheet keeps its vertical chain and overall width: the inner horizontal figures are only on the
    companion, so the room's two side faces are referenced only through it."""
    return [o for o in plan.observations if o.dimension_id.startswith("v") or o.dimension_id == "h_all"]


@pytest.mark.parametrize("k, ratio", [(0, 1.0), (1, 0.5), (2, 1.0), (3, 1.0)],
                         ids=["same_scale", "quarter_turn_enlarged_1to50", "half_turn", "three_quarter_turn"])
def test_companion_sheet_registers_and_places_its_figures_on_traced_faces(k, ratio):
    plan = Plan(mm_per_pt=K100, style="tick", bind_small=True)
    companion = _companion(plan, k=k, ratio=ratio)
    alone = plan.run(observations=_vertical_only(plan))
    assert alone.rings[0]["status"] != RING_REFERENCE_CLOSED
    result = plan.run(observations=_vertical_only(plan), companions=[companion],
                      structural_linework=_structural_linework(plan))
    (reg,) = result.companion_registrations
    assert reg["status"] == "REGISTERED" and reg["quarter_turns"] == k
    assert reg["translation_pt"] == pytest.approx([-60.0, -40.0], abs=REG_TOL)
    assert reg["scale_ratio"] == pytest.approx(ratio, rel=1e-3)
    assert reg["linework"]["corroborated"]
    from_companion = [l for l in result.reference_lines if l.companion_page_indices == (7,)]
    assert from_companion and all(l.status == STATUS_FACE_BOUND for l in from_companion)
    assert result.rings[0]["status"] == RING_REFERENCE_CLOSED
    assert any(f["companion_page_index"] == 7 for f in result.figures)
    assert all(not l.to_dict()["physical_wall_authenticated"] for l in result.reference_lines)


REG_TOL = stage.REG_BIN_PT * 1.01


def test_companion_without_shared_linework_is_not_registered():
    plan = Plan(mm_per_pt=K100, style="tick", bind_small=True)
    stray = tuple(((400.0 + 7.0 * i, 500.0), (400.0 + 7.0 * i, 560.0)) for i in range(20))
    companion = _companion(plan, linework=stray)
    result = plan.run(observations=_vertical_only(plan), companions=[companion],
                      structural_linework=_structural_linework(plan))
    (reg,) = result.companion_registrations
    assert reg["status"] == "ABSTAINED" and reg["reason"] == "registration_not_corroborated_by_linework"
    assert not any(l.companion_page_indices for l in result.reference_lines)


def test_companion_figure_that_lands_on_no_traced_face_is_dropped():
    plan = Plan(mm_per_pt=K100, style="tick", bind_small=True)
    # an elevation-style figure elsewhere on the companion sheet: its lines meet no wall here
    stray = Obs("elev@c", 2400.0, ((700.0, 700.0), (700.0, 700.0 + 2400.0 / K100)), (0, 0, 1, 1), "2400")
    companion = _companion(plan, extra_figures=[stray])
    result = plan.run(observations=_vertical_only(plan), companions=[companion],
                      structural_linework=_structural_linework(plan))
    assert result.companion_registrations[0]["status"] == "REGISTERED"
    assert "elev@c" not in {f["observation_id"] for f in result.figures}


def test_periodic_walls_make_registration_ambiguous():
    """Equal bays: every bay fits the companion's figures equally, so no offset is unique."""
    k = K100
    bay = 4000.0 / k
    strips = {f"bay{i}": [(100.0 + i * bay, 100.0), (102.0 + i * bay, 100.0), (102.0 + i * bay, 400.0),
                          (100.0 + i * bay, 400.0)] for i in range(8)}
    strips.update({f"row{j}": [(100.0, 100.0 + j * bay), (100.0 + 7 * bay, 100.0 + j * bay),
                               (100.0 + 7 * bay, 102.0 + j * bay), (100.0, 102.0 + j * bay)] for j in range(3)})
    obs = []
    for i in range(3):
        obs.append(Obs(f"h{i}", 4000.0, ((1000.0 + i * bay, 50.0), (1000.0 + (i + 1) * bay, 50.0)), (0, 0, 1, 1)))
        obs.append(Obs(f"v{i}", 4000.0, ((50.0, 1000.0 + i * bay), (50.0, 1000.0 + (i + 1) * bay)), (0, 0, 1, 1)))
    scale, accepted = consensus_scale(obs)
    companion = CompanionPlan(3, "", "other_drawing", scale, tuple(accepted), (), ())
    reg = register_companion(companion, strips, k, ())
    assert reg["status"] == "ABSTAINED" and reg["reason"] == "registration_offset_not_unique"


def test_companion_page_itself_abstains_without_reading_dimensions(monkeypatch):
    import pb_figured_dimension_evidence

    called = []
    monkeypatch.setattr(pb_figured_dimension_evidence, "extract_dimension_evidence_bundle",
                        lambda *a, **k: called.append(1))
    with fitz.open() as doc:
        page = doc.new_page()
        result = stage.stage_for_page(page, page_index=0, strips={}, rings=[],
                                      page_role=_decision("not_floor_plan", "other_drawing"))
    assert called == [] and result.reason_codes == [stage.REASON_COMPANION_PAGE]
    assert result.to_dict()["page_role"]["dimension_scope"] == SCOPE_COMPANION


def test_mixed_floor_plan_with_another_drawing_view_needs_an_isolated_plan_viewport(monkeypatch):
    import pb_figured_dimension_evidence
    import pb_source_floor_plan_page_scope

    called = []
    monkeypatch.setattr(pb_figured_dimension_evidence, "extract_dimension_evidence_bundle",
                        lambda *a, **k: called.append(1))
    monkeypatch.setattr(pb_source_floor_plan_page_scope, "segment_page_viewports", lambda *a, **k: [])
    mixed = _decision("floor_plan", "mixed_floor_plan", mixed=True, viewport_types=("floor_plan", "elevation"))
    with fitz.open() as doc:
        page = doc.new_page()
        result = stage.stage_for_page(page, page_index=0, strips={}, rings=[], page_role=mixed, companion_plans=())
    assert called == [] and result.reason_codes == [stage.REASON_MIXED_UNISOLATED]


def test_mixed_sheet_reads_only_inside_its_plan_viewport_and_outside_its_legend(monkeypatch):
    import pb_source_floor_plan_page_scope

    vp = lambda t, box: SimpleNamespace(view_type=t, status="resolved", bounding_box=box)
    monkeypatch.setattr(pb_source_floor_plan_page_scope, "segment_page_viewports",
                        lambda *a, **k: [vp("floor_plan", (0, 0, 500, 500)), vp("elevation", (600, 0, 900, 500)),
                                         vp("legend", (0, 400, 200, 500))])
    mixed = _decision("floor_plan", "mixed_floor_plan", mixed=True,
                      viewport_types=("elevation", "floor_plan", "legend"))
    usable, box, excluded = stage.plan_view_isolation(None, 0, mixed, SCOPE_STRUCTURAL)
    assert usable and box == (0.0, 0.0, 500.0, 500.0) and excluded == [(0.0, 400.0, 200.0, 500.0)]
    keep = Obs("plan", 1000.0, ((10.0, 10.0), (100.0, 10.0)), (0, 0, 1, 1))
    elevation = Obs("elev", 1000.0, ((610.0, 10.0), (700.0, 10.0)), (0, 0, 1, 1))
    legend = Obs("legend", 1000.0, ((10.0, 450.0), (100.0, 450.0)), (0, 0, 1, 1))
    assert [o.dimension_id for o in stage.isolate_observations([keep, elevation, legend], box, excluded)] == ["plan"]
    # a legend-only companion view needs no isolation at all
    legend_only = _decision("floor_plan", "mixed_floor_plan", mixed=True, viewport_types=("floor_plan", "legend"))
    assert stage.plan_view_isolation(None, 0, legend_only, SCOPE_STRUCTURAL)[:2] == (True, None)


# ------------------------------------------------------------------ owner item 6: raster plans (image-backed pages)
def test_raster_segment_strips_keep_long_axis_candidates_only():
    k = 25.4 * 100 / 72
    rows = [(10, 20, 10 + 1000 / k, 20),        # 1000 mm horizontal: kept
            (50, 10, 50, 10 + 400 / k),         # 400 mm vertical: too short
            (0, 0, 30, 30),                     # slanted: dropped
            ("x", 1, 2, 3),                     # malformed: dropped
            (70, 5, 70, 5 + 2000 / k)]          # 2000 mm vertical: kept
    out = stage.raster_segment_strips(rows, k)
    assert sorted(out) == ["raster_line:0", "raster_line:4"]
    assert out["raster_line:0"] == [(10.0, 20.0), (10 + 1000 / k, 20.0)]


def test_figured_line_binds_to_a_raster_candidate_but_never_authenticates_a_wall():
    k = 25.4 * 100 / 72
    line = stage.ReferenceLine("ref_a", (100.0, 0.0), (0.0, 1.0), "rail_end", ("obs1",))
    strips = stage.raster_segment_strips([(100.4, 50, 100.4, 50 + 3000 / k)], k)
    (bound,) = stage.bind_reference_lines([line], strips)
    assert bound.status == stage.STATUS_FACE_BOUND
    assert bound.bound_strip_keys == ("raster_line:0",)
    assert bound.to_dict()["physical_wall_authenticated"] is False
    (missed,) = stage.bind_reference_lines([line], stage.raster_segment_strips([(104.0, 50, 104.0, 50 + 3000 / k)], k))
    assert missed.status == stage.STATUS_PROJECTED


def test_small_figure_needs_two_opposite_faces_not_one_line_between_its_ends():
    k = 25.4 * 100 / 72
    drawn = 70 / k                                   # a 70 mm figure, about 2 pt long, drawn horizontally
    fig = stage.AcceptedFigure("obs70", "70", 70.0, ((100.0, 300.0), (100.0 + drawn, 300.0)), drawn, None, True)
    one_line = stage.raster_segment_strips([(100.0 + drawn / 2, 200, 100.0 + drawn / 2, 200 + 3000 / k)], k)
    (row,) = stage.wall_thickness_evidence([fig], [], one_line, k)
    assert row["status"] == "UNBOUND_SMALL_FIGURE"
    two_lines = stage.raster_segment_strips([(100.0, 200, 100.0, 200 + 3000 / k),
                                             (100.0 + drawn, 200, 100.0 + drawn, 200 + 3000 / k)], k)
    (row,) = stage.wall_thickness_evidence([fig], [], two_lines, k)
    assert row["status"] == "AUTHENTICATED_THICKNESS"
    assert row["strip_keys"] == ["raster_line:0", "raster_line:1"]
    # two raster lines the right distance apart but not side by side are not one wall
    apart = stage.raster_segment_strips([(100.0, 200, 100.0, 200 + 3000 / k),
                                         (100.0 + drawn, 400, 100.0 + drawn, 400 + 3000 / k)], k)
    (row,) = stage.wall_thickness_evidence([fig], [], apart, k)
    assert row["status"] == "UNBOUND_SMALL_FIGURE"


def test_rail_continuation_is_order_independent_and_rejects_foreign_colour():
    black = (0., 0., 0.)
    red = (1., 0., 0.)
    fig = stage.AcceptedFigure("f", "1000", 1000., ((0., 0.), (100., 0.)),
                               100., "rail", False)
    segments = [
        Seg("rail", (0., 0.), (100., 0.), black),
        Seg("extension_far", (120., 0.), (140., 0.), black),
        Seg("extension_near", (100., 0.), (120., 0.), black),
        Seg("foreign", (140., 0.), (180., 0.), red),
        Seg("legitimate_hash", (139., -2.), (141., 2.), black),
        Seg("foreign_rail_hash", (169., -2.), (171., 2.), black),
    ]
    for order in (segments, list(reversed(segments))):
        ticks, recovered = stage.recover_rail_points([fig], [], order, 10.)
        assert [p for p, _, _ in ticks] == [(140., 0.)]
        assert not recovered


def test_dimensionless_structural_page_uses_registered_same_scale_companion():
    plan = Plan(mm_per_pt=K100, style="tick", bind_small=True)
    companion = _companion(plan)
    result = plan.run(observations=[], bindings=[], segments=[], companions=[companion],
                      structural_linework=_structural_linework(plan))
    assert result.scale["scale_source"] == "same_scale_registered_companion"
    assert result.scale["source_page_indices"] == [7]
    assert result.companion_registrations[0]["status"] == "REGISTERED"
    assert result.rings[0]["status"] == RING_REFERENCE_CLOSED
    assert all(line.status == STATUS_FACE_BOUND for line in result.reference_lines)
    assert not result.to_dict()["tracer_geometry_changed"]


def test_dimensionless_page_does_not_borrow_unregistered_companion_scale():
    plan = Plan(mm_per_pt=K100, style="tick", bind_small=True)
    result = plan.run(observations=[], bindings=[], segments=[],
                      companions=[_companion(plan, linework=())],
                      structural_linework=_structural_linework(plan))
    assert result.status == "ABSTAINED"
    assert result.scale["status"] == SCALE_ABSTAINED
    assert not result.reference_lines


def test_exterior_first_registration_does_not_bind_to_reviewed_polygon(monkeypatch):
    plan = Plan(mm_per_pt=K100, style="tick", bind_small=True)
    companion = _companion(plan)
    registered = register_companion(companion, plan.strips, K100, _structural_linework(plan))
    assert registered["status"] == "REGISTERED"
    calls = []
    def exterior_registration(candidate, strips, factor, linework):
        calls.append(strips)
        assert strips == {"exterior": plan.outer}
        return dict(registered)
    monkeypatch.setattr(stage, "register_companion", exterior_registration)
    result = plan.run(observations=_vertical_only(plan), companions=[companion],
                      structural_linework=_structural_linework(plan),
                      register_on_exterior_first=True)
    assert len(calls) == 1
    assert result.companion_registrations[0]["registration_datum"] == "reviewed_exterior"
    companion_lines = [line for line in result.reference_lines if line.companion_page_indices]
    assert companion_lines
    assert all(line.status == STATUS_FACE_BOUND and
               set(line.bound_strip_keys) <= set(plan.strips) for line in companion_lines)
