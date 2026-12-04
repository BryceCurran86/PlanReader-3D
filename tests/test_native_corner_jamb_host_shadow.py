"""Report-only native corner-jamb host candidates (default off; MAX 7244721804)."""
from __future__ import annotations

import inspect
import math
from types import SimpleNamespace

import pytest

import pb_opening_host_binding_authority as host
from pb_migration_contracts import EvidenceResolutionStatus as Status
from pb_physical_wall_identity import (
    PhysicalWallIdentity,
    resolve_physical_wall_equivalence,
)

LENGTH, THICK = 30.0, 4.0


class Plan:
    """Walls in opening-local (along, across) coordinates; the opening runs 0..30 with faces at -2 and +2."""

    def __init__(self, angle=0.0, shift=(0.0, 0.0), mirrored=False):
        self.axis = (math.cos(angle), math.sin(angle))
        self.normal = (-self.axis[1], self.axis[0])
        self.shift, self.mirrored = shift, mirrored
        self.records = []

    def point(self, along, across):
        if self.mirrored:
            along = LENGTH - along
        return (self.shift[0] + along * self.axis[0] + across * self.normal[0],
                self.shift[1] + along * self.axis[1] + across * self.normal[1])

    def wall(self, name, start, end, prims=None, reasons=()):
        identity = PhysicalWallIdentity(
            wall_candidate_id=name, viewport_id="v", candidate_identity_id="id-" + name,
            path_fingerprint=(self.point(*start), self.point(*end)),
            source_primitive_ids=tuple(prims) if prims is not None else ("src-" + name,), edge_ids=(name,),
            status=Status.CORROBORATED)
        self.records.append(SimpleNamespace(
            wall_candidate_id=name, physical_identity=identity,
            wall_candidate=SimpleNamespace(centerline_pts=(self.point(*start), self.point(*end)), is_curved=False,
                                           reason_codes=reasons)))

    def corner(self, cross_far=4.0, cross_span=(-40.0, 40.0), **face_kw):
        """Two faces ending at the opening start, a cross wall on the far jamb."""
        self.wall("f1", (-50.0, -2.0), (0.0, -2.0), **face_kw)
        self.wall("f2", (-50.0, 2.0), (0.0, 2.0))
        self.wall("c1", (LENGTH, cross_span[0]), (LENGTH, cross_span[1]))
        self.wall("c2", (LENGTH + cross_far, cross_span[0]), (LENGTH + cross_far, cross_span[1]))

    def resolve(self, length=LENGTH):
        # The opening's origin is its start along the unmirrored axis.
        origin = self.point(LENGTH, 0.0) if self.mirrored else self.point(0.0, 0.0)
        opening = host._OpeningGeometry(origin, self.axis, self.normal, length, THICK)
        equivalence = resolve_physical_wall_equivalence([r.physical_identity for r in self.records])
        return host.resolve_native_corner_jamb_host_candidate(self.records, opening, equivalence)


def _candidate(plan):
    result = plan.resolve()
    assert result.status is Status.CANDIDATE, result.reason_codes
    assert result.reason_codes == (host.NATIVE_CORNER_JAMB_HOST_CANDIDATE,)
    return result


@pytest.mark.parametrize("angle,shift", [(0.0, (0.0, 0.0)), (math.pi / 2, (50.0, 90.0)), (math.pi, (7.0, -3.0))])
def test_a_door_at_a_corner_is_a_candidate_with_its_faces_and_cross_wall(angle, shift):
    plan = Plan(angle, shift)
    plan.corner()
    result = _candidate(plan)
    assert result.face_wall_ids == ("f1", "f2") and result.cross_wall_ids == ("c1", "c2")
    assert result.present_side == "left"


def test_the_mirrored_corner_finds_the_faces_on_the_other_side():
    plan = Plan(mirrored=True)
    plan.corner()
    assert _candidate(plan).present_side == "right"


def test_record_order_does_not_change_the_candidate():
    plan = Plan()
    plan.corner()
    plan.records.reverse()
    assert _candidate(plan).face_wall_ids == ("f1", "f2")


def _reasons(plan):
    result = plan.resolve()
    assert result.status is Status.ABSTAINED and result.face_wall_ids == () and result.cross_wall_ids == ()
    return result.reason_codes


def test_walls_on_both_sides_are_not_a_corner():
    plan = Plan()
    plan.corner()
    plan.wall("g1", (LENGTH, -2.0), (80.0, -2.0))
    assert _reasons(plan) == ("corner_needs_wall_faces_on_exactly_one_side",)


@pytest.mark.parametrize("build,reason", [
    (lambda p: (p.wall("f1", (-50.0, -2.0), (0.0, -2.0)), p.wall("c1", (LENGTH, -40.0), (LENGTH, 40.0)),
                p.wall("c2", (LENGTH + 4, -40.0), (LENGTH + 4, 40.0))), "corner_face_pair_not_unique"),
    (lambda p: (p.wall("f1", (-50.0, -5.0), (0.0, -5.0)), p.wall("f2", (-50.0, 5.0), (0.0, 5.0))),
     "corner_face_pair_not_unique"),
    (lambda p: (p.wall("f1", (-50.0, 6.0), (0.0, 6.0)), p.wall("f2", (-50.0, 10.0), (0.0, 10.0))),
     "corner_face_pair_not_unique"),
], ids=["one_face", "wrong_spacing", "off_centre"])
def test_the_wall_side_must_be_one_face_pair(build, reason):
    plan = Plan()
    build(plan)
    assert _reasons(plan) == (reason,)


@pytest.mark.parametrize("kwargs", [
    {"cross_span": (1.0, 40.0)}, {"cross_span": (5.0, 40.0)}, {"cross_far": 18.0},
], ids=["partial_span", "beside", "too_thick"])
def test_the_other_jamb_needs_a_real_cross_wall(kwargs):
    plan = Plan()
    plan.corner(**kwargs)
    assert _reasons(plan) == ("corner_cross_wall_not_unique",)


def test_a_cross_wall_ending_within_snap_of_the_band_still_spans_it():
    plan = Plan()
    plan.corner(cross_span=(-1.0, 40.0))
    _candidate(plan)


def test_two_lines_drawn_on_the_jamb_are_not_a_cross_wall():
    plan = Plan()
    plan.corner(cross_far=0.4)
    assert _reasons(plan)  # ambiguous or not unique, never a candidate


def test_two_possible_face_pairs_abstain():
    plan = Plan()
    for name, offset in (("a", -3.0), ("b", -1.0), ("c", 1.0), ("d", 3.0)):
        plan.wall(name, (-50.0, offset), (0.0, offset))
    plan.wall("c1", (LENGTH, -40.0), (LENGTH, 40.0))
    plan.wall("c2", (LENGTH + 4.0, -40.0), (LENGTH + 4.0, 40.0))
    assert _reasons(plan) == ("corner_face_pair_not_unique",)


def test_no_cross_wall_at_all():
    plan = Plan()
    plan.wall("f1", (-50.0, -2.0), (0.0, -2.0))
    plan.wall("f2", (-50.0, 2.0), (0.0, 2.0))
    assert _reasons(plan) == ("corner_cross_wall_not_unique",)


def test_two_possible_far_faces_abstain():
    plan = Plan()
    plan.corner()
    plan.wall("c3", (LENGTH + 9.0, -40.0), (LENGTH + 9.0, 40.0))
    assert _reasons(plan) == ("corner_cross_wall_not_unique",)


@pytest.mark.parametrize("extra,reason", [
    (((5.0, 2.0), (25.0, 2.0)), "corner_aperture_crossed_by_wall"),
    (((-5.0, -2.0), (40.0, -2.0)), "corner_needs_wall_faces_on_exactly_one_side"),
    (((15.0, -30.0), (15.0, 30.0)), "corner_second_wall_crosses_aperture"),
], ids=["wall_in_aperture", "wall_running_through", "second_cross_wall"])
def test_foreign_walls_in_the_aperture_reject(extra, reason):
    plan = Plan()
    plan.corner()
    plan.wall("x", *extra)
    result = plan.resolve()
    assert result.status is Status.ABSTAINED
    assert result.reason_codes in ((reason,), ("corner_aperture_crossed_by_wall",))


@pytest.mark.parametrize("prims", [("src-c1",), ()], ids=["shared_with_cross", "none"])
def test_faces_must_have_their_own_source_primitives(prims):
    plan = Plan()
    plan.corner(prims=prims)
    assert _reasons(plan) == ("corner_faces_share_or_lack_source_primitives",)


def test_a_short_parallel_detail_far_from_the_band_does_not_matter():
    plan = Plan()
    plan.corner()
    plan.wall("trim", (5.0, 20.0), (25.0, 20.0))
    _candidate(plan)


def test_default_off_everywhere_and_booleans_only():
    for function in (host.OpeningHostBindingProducer.__init__, host.OpeningHostBindingProducer.from_authorities):
        assert inspect.signature(function).parameters["native_corner_jamb_shadow"].default is False


def test_inputs_are_not_mutated():
    plan = Plan()
    plan.corner()
    before = [(r.wall_candidate_id, r.wall_candidate.centerline_pts) for r in plan.records]
    plan.resolve()
    assert [(r.wall_candidate_id, r.wall_candidate.centerline_pts) for r in plan.records] == before


def test_the_producer_records_candidates_only_with_the_option():
    source = inspect.getsource(host.OpeningHostBindingProducer.publish)
    assert "if self._native_corner_jamb_shadow and opening.structural_pattern not in RASTER_WALL_BAND_HOST_PATTERNS" in source
    assert source.count("_corner_jamb_candidates") == 1  # written beside the result, never into it


def test_a_hairline_break_is_not_a_doorway():
    plan = Plan()
    plan.corner()
    result = plan.resolve(length=0.3)
    assert result.reason_codes == ("corner_gap_shorter_than_wall_thickness",)
    assert plan.resolve(length=THICK - 0.1).reason_codes == ("corner_gap_shorter_than_wall_thickness",)
