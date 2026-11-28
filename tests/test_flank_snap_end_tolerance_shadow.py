"""Default-off end-distance slack for the mixed-scope raster flank step: positives, look-alikes, defaults."""
from __future__ import annotations

import inspect
import math
from types import SimpleNamespace

import pytest

import pb_live_wall_opening_authority_composition as composition
import pb_opening_host_binding_authority as host
from pb_migration_contracts import EvidenceResolutionStatus as Status

SNAP = host.DEFAULT_GAP_SNAP_TOLERANCE_PT
LENGTH = 23.76
ON = {"flank_snap_end_tolerance_shadow": True}


def _opening(origin=(0.0, 0.0), angle=0.0, length=LENGTH):
    axis = (math.cos(angle), math.sin(angle))
    return host._OpeningGeometry(origin=origin, axis=axis, normal=(-axis[1], axis[0]), length=length, thickness=2.4)


def _wall(name, *along, cross=0.0, opening=None):
    """A wall through the given positions along the opening axis, at one offset (or one per point)."""
    opening = opening or _opening()
    crosses = cross if isinstance(cross, (list, tuple)) else [cross] * len(along)
    points = tuple((opening.origin[0] + a * opening.axis[0] + c * opening.normal[0],
                    opening.origin[1] + a * opening.axis[1] + c * opening.normal[1])
                   for a, c in zip(along, crosses))
    return SimpleNamespace(wall_candidate_id=name,
                           wall_candidate=SimpleNamespace(centerline_pts=points, is_curved=False, reason_codes=()),
                           physical_identity=SimpleNamespace(candidate_identity_id="id_" + name))


def _roles(record, opening=None, slack=True):
    options = {"end_tolerance": SNAP + host._COORD_TOL} if slack else {}
    return host._candidate_host_roles(record, opening or _opening(), **options)


@pytest.mark.parametrize("overshoot", [0.58, 1.5, 2.48, SNAP, -2.0])
def test_a_flank_end_within_snap_distance_is_a_flank_only_with_the_option(overshoot):
    left = _wall("l", -31.0, overshoot)
    right = _wall("r", LENGTH - overshoot, LENGTH + 23.0)
    assert _roles(left) == ("left",) and _roles(right) == ("right",)
    assert _roles(left, slack=False) == () and _roles(right, slack=False) == ()


@pytest.mark.parametrize("overshoot", [SNAP + 0.1, 6.0, -SNAP - 0.1])
def test_a_flank_end_beyond_snap_distance_stays_unmapped(overshoot):
    assert _roles(_wall("l", -31.0, overshoot)) == ()
    assert _roles(_wall("r", LENGTH - overshoot, LENGTH + 23.0)) == ()


def test_the_exact_end_is_a_flank_with_and_without_the_option():
    for slack in (True, False):
        assert _roles(_wall("l", -4.8, 0.0), slack=slack) == ("left",)
        assert _roles(_wall("r", LENGTH, LENGTH + 4.8), slack=slack) == ("right",)


def test_extension_beyond_the_opening_keeps_the_old_tolerance():
    # A short return piece still counts; a piece that does not leave the opening never does.
    assert _roles(_wall("l", -1.0, 0.0)) == ("left",)
    assert _roles(_wall("stub", -0.4, 2.0)) == ()
    assert _roles(_wall("inside", 0.3, 2.0)) == ()
    assert _roles(_wall("stub_r", LENGTH - 2.0, LENGTH + 0.4)) == ()


def test_walls_through_the_opening_crossing_or_far_off_axis_stay_unmapped():
    assert _roles(_wall("through", -20.0, LENGTH + 20.0)) == ()
    assert _roles(_wall("crossing", 0.0, 0.5, cross=(-12.0, 12.0))) == ()
    assert _roles(_wall("far", -31.0, 0.6, cross=80.0)) == ()
    jogged = _wall("jog", LENGTH, LENGTH + 1.0, LENGTH + 1.2, LENGTH + 40.0, cross=(0.0, 0.0, 0.3, 0.3))
    assert _roles(jogged) == ()  # the straight-wall test is not relaxed


@pytest.mark.parametrize("angle,origin", [(0.0, (0.0, 0.0)), (math.pi / 2, (100.0, -40.0)), (math.pi, (7.0, 9.0))])
def test_translation_and_rotation_do_not_change_roles(angle, origin):
    opening = _opening(origin, angle)
    assert _roles(_wall("l", -31.0, 0.58, opening=opening), opening) == ("left",)
    assert _roles(_wall("r", LENGTH - 2.48, LENGTH + 23.0, opening=opening), opening) == ("right",)


def _mixed(monkeypatch, ordinary, supplemental, **options):
    seen = {}

    def band(authority, record, records, opening, equivalence, source_ids):
        seen["records"] = tuple(r.wall_candidate_id for r in records)
        if len(records) < 2:
            return host._HostBandResolution(Status.CORROBORATED, (), ("raster_source_band_left_source_primitive_unmapped",))
        return host._HostBandResolution(
            Status.CORROBORATED, (SimpleNamespace(member_ids=tuple(r.wall_candidate_id for r in records)),))

    monkeypatch.setattr(host, "resolve_physical_wall_equivalence", lambda identities: "equivalence")
    monkeypatch.setattr(host, "_resolve_raster_source_band_host", band)
    resolution = host._resolve_opening_local_mixed_scope_source_band(
        None, None, _opening(), ordinary, supplemental, ("o",), ("s",), **options)
    return resolution, seen.get("records")


def test_the_combining_step_binds_the_overshooting_flank_only_with_the_option(monkeypatch):
    ordinary = (_wall("ordinary_left", -31.0, 0.58), _wall("unrelated", 5.0, 5.0, cross=(-30.0, -20.0)))
    supplemental = (_wall("piece_right", LENGTH, LENGTH + 4.8),)
    off, records_off = _mixed(monkeypatch, ordinary, supplemental)
    assert not off.bands and records_off == ("piece_right",)
    on, records_on = _mixed(monkeypatch, ordinary, supplemental, **ON)
    assert on.bands and records_on == ("ordinary_left", "piece_right")
    reordered, records_reordered = _mixed(monkeypatch, tuple(reversed(ordinary)), supplemental, **ON)
    assert records_reordered == records_on and reordered.reason_codes == on.reason_codes


def test_the_combining_step_still_rejects_an_end_beyond_snap_distance(monkeypatch):
    resolution, records = _mixed(monkeypatch, (_wall("ordinary_left", -31.0, SNAP + 0.1),),
                                 (_wall("piece_right", LENGTH, LENGTH + 4.8),), **ON)
    assert not resolution.bands and records == ("piece_right",)


def test_the_final_whole_wall_check_uses_the_same_end_distance(monkeypatch):
    # Source-fragment roles can nominate a wall the whole-wall check then rejects; the option must not skip it.
    through = _wall("through", LENGTH, LENGTH + 30.0, LENGTH + 30.0, cross=(0.0, 0.0, 30.0))
    resolution, records = _mixed(monkeypatch, (_wall("left", -31.0, 0.58),), (through,),
                                 source_fragment_roles_shadow=True, **ON)
    assert records == ("left", "through")
    assert not resolution.bands
    assert resolution.reason_codes == (host.OPENING_LOCAL_SUPPLEMENTAL_WHOLE_CANDIDATE_ROLE_UNMAPPED,)


def test_default_off_everywhere_and_booleans_only():
    for function in (host._resolve_opening_local_mixed_scope_source_band, host.OpeningHostBindingProducer.__init__,
                     host.OpeningHostBindingProducer.from_authorities,
                     composition.compose_live_wall_opening_authority):
        assert inspect.signature(function).parameters["flank_snap_end_tolerance_shadow"].default is False
    for function in (host._candidate_host_roles, host._host_roles_from_axis_data):
        assert inspect.signature(function).parameters["end_tolerance"].default is None
    with pytest.raises(TypeError, match="flank snap end tolerance"):
        host._resolve_opening_local_mixed_scope_source_band(
            None, None, _opening(), (), (), (), (), flank_snap_end_tolerance_shadow=1)
    with pytest.raises(TypeError, match="flank snap end tolerance"):
        composition.compose_live_wall_opening_authority(
            source_visibility_producer=object.__new__(composition.SourceVisibilityProducer),
            revision_id="r", page_ids=("1",), flank_snap_end_tolerance_shadow="yes")


def test_inputs_are_not_mutated(monkeypatch):
    ordinary = (_wall("l", -31.0, 0.58),)
    before = ordinary[0].wall_candidate.centerline_pts
    _mixed(monkeypatch, ordinary, (_wall("r", LENGTH, LENGTH + 4.8),), **ON)
    assert ordinary[0].wall_candidate.centerline_pts == before


JOG = {"flank_source_straight_shadow": True}


def _jogged(name="jog", points=((0.1, -0.38), (6.4, -0.08), (21.6, -0.38), (60.1, -0.38), (62.6, -0.08), (78.6, -0.38)),
            prims=("p1",), reasons=()):
    """A right flank whose chain jogs 0.3 pt where endpoints snapped, like a raster wall line crossing junctions."""
    pts = tuple((LENGTH + a, c) for a, c in points)
    return SimpleNamespace(wall_candidate_id=name,
                           wall_candidate=SimpleNamespace(centerline_pts=pts, is_curved=False, reason_codes=reasons),
                           physical_identity=SimpleNamespace(candidate_identity_id="id_" + name,
                                                             source_primitive_ids=prims))


SOURCE = {"p1": (LENGTH + 0.1, -0.38, LENGTH + 78.6, -0.38)}


def _straight_data(record, lines=SOURCE):
    return host._source_straight_axis_data(record, _opening(), lines)


def test_a_snap_jogged_chain_takes_its_straight_source_lines_offset():
    assert host._candidate_axis_data(_jogged(), _opening()) is None  # today: one short jog leans too far
    data = _straight_data(_jogged())
    assert data == pytest.approx((LENGTH + 0.1, LENGTH + 78.6, -0.38))
    assert host._host_roles_from_axis_data(data, _opening()) == ("right",)


@pytest.mark.parametrize("record,lines", [
    (_jogged(prims=("p1", "p2")), {**SOURCE, "p2": SOURCE["p1"]}),  # two source lines
    (_jogged(), {}),  # no authenticated line
    (_jogged(), {"p1": (LENGTH + 0.1, -0.38, LENGTH + 40.0, -0.38)}),  # the line does not cover the wall
    (_jogged(), {"p1": (LENGTH + 30.0, -0.38, LENGTH + 78.6, -0.38)}),
    (_jogged(), {"p1": (LENGTH + 0.1, -0.38, LENGTH + 78.6, 12.0)}),  # a leaning source line
    (_jogged(points=((0.1, -0.38), (30.0, 2.4), (78.6, -0.38))), SOURCE),  # strays beyond snap distance
    (_jogged(points=((0.1, -0.38), (40.0, -0.38), (20.0, -0.08), (78.6, -0.38))), SOURCE),  # folds back
    (_jogged(reasons=("non_simple_chain_topology_fallback_ordering",)), SOURCE),
], ids=["two_lines", "no_line", "short_end", "short_start", "leaning", "stray", "folds", "non_simple"])
def test_look_alikes_get_no_source_straight_axis(record, lines):
    assert _straight_data(record, lines) is None


def test_the_combining_step_uses_the_source_line_only_with_the_option(monkeypatch):
    left = _wall("left", -31.0, 0.0)
    left.physical_identity.source_primitive_ids = ("pl",)
    monkeypatch.setattr(host, "_authenticated_raster_source_lines", lambda *_: SOURCE)
    record = SimpleNamespace(source_observation_ids=())
    off, records_off = _mixed_with(monkeypatch, record, (_jogged(),), (left,))
    assert records_off == ("left",) and not off.bands
    on, records_on = _mixed_with(monkeypatch, record, (_jogged(),), (left,), **JOG)
    assert records_on == ("jog", "left") and on.bands


def _mixed_with(monkeypatch, record, ordinary, supplemental, **options):
    seen = {}

    def band(authority, opening_record, records, opening, equivalence, source_ids):
        seen["records"] = tuple(r.wall_candidate_id for r in records)
        if len(records) < 2:
            return host._HostBandResolution(Status.CORROBORATED, (), ("raster_source_band_right_source_primitive_unmapped",))
        return host._HostBandResolution(
            Status.CORROBORATED, (SimpleNamespace(member_ids=tuple(r.wall_candidate_id for r in records)),))

    monkeypatch.setattr(host, "resolve_physical_wall_equivalence", lambda identities: "equivalence")
    monkeypatch.setattr(host, "_resolve_raster_source_band_host", band)
    resolution = host._resolve_opening_local_mixed_scope_source_band(
        None, record, _opening(), ordinary, supplemental, ("o",), ("s",), **options)
    return resolution, seen.get("records")


def test_source_straight_is_default_off_and_boolean_only():
    for function in (host._resolve_opening_local_mixed_scope_source_band, host.OpeningHostBindingProducer.__init__,
                     host.OpeningHostBindingProducer.from_authorities,
                     composition.compose_live_wall_opening_authority):
        assert inspect.signature(function).parameters["flank_source_straight_shadow"].default is False
    with pytest.raises(TypeError, match="flank source straight"):
        host._resolve_opening_local_mixed_scope_source_band(
            None, None, _opening(), (), (), (), (), flank_source_straight_shadow=1)
    with pytest.raises(TypeError, match="flank source straight"):
        composition.compose_live_wall_opening_authority(
            source_visibility_producer=object.__new__(composition.SourceVisibilityProducer),
            revision_id="r", page_ids=("1",), flank_source_straight_shadow="yes")
