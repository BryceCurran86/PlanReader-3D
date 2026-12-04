"""Local competitor evidence for painted wall bodies (default off; MAX 7242315489): what still vetoes, what does not."""
from __future__ import annotations

from itertools import pairwise

import fitz
import pytest

import pb_bounded_wall_equivalence_shadow as bounded
from pb_migration_contracts import EvidenceResolutionStatus
from pb_physical_wall_identity import (
    PhysicalWallIdentity,
    resolve_physical_wall_equivalence,
)


def identity(name, points, prims, viewport="v1"):
    return PhysicalWallIdentity(
        wall_candidate_id=name, viewport_id=viewport, candidate_identity_id=f"id-{name}",
        path_fingerprint=tuple(points), source_primitive_ids=tuple(prims), edge_ids=(name,),
        status=EvidenceResolutionStatus.CORROBORATED,
    )


class Case:
    """Our wall along y=0 inside a painted 0..4 body made of paths 1 (wall), 2 (other face) and 3 (fill)."""

    def __init__(self, turned=False, painted=True):
        self.turned = turned
        self.lines = {}
        self.wall = self.add("wall", [(0.0, 0.0), (100.0, 0.0)], [1])
        self.body = bounded.SourceWallBody(not turned, (0.0, 100.0), (0.0, 4.0), frozenset({1, 2, 3}), painted)

    def point(self, p):
        return (p[1], p[0]) if self.turned else p

    def add(self, name, points, paths, lines=None, **kw):
        """A candidate through ``points``; each path's source line defaults to the matching chain segment."""
        points = [self.point(p) for p in points]
        segments = lines if lines is not None else list(pairwise(points))
        prims = []
        for path, segment in zip(paths, segments):
            pid = f"d{path}i{len(self.lines)}"
            if lines is not None:
                segment = (self.point(segment[0]), self.point(segment[1]))
            self.lines[pid] = (path, *segment[0], *segment[1])
            prims.append(pid)
        return identity(name, points, prims, **kw)

    def rival(self, other, published=(), local=True):
        return bounded._direct(self.wall, self.body, other, None, (self.lines, set(published)) if local else None)


def bent_away(case):
    """A chain that starts on a perpendicular beside the wall and turns far away: it never runs alongside."""
    return case.add("bent", [(50.0, -3.0), (50.0, 60.0), (160.0, 60.0)], [9, 9])


@pytest.mark.parametrize("turned", [False, True])
def test_a_bent_chain_that_never_runs_beside_the_wall_is_no_rival(turned):
    case = Case(turned)
    other = bent_away(case)
    assert case.rival(other, local=False)  # today every bent chain is a rival
    assert not case.rival(other)


@pytest.mark.parametrize("turned", [False, True])
def test_a_bent_chain_with_a_foreign_run_beside_the_wall_stays_a_rival(turned):
    case = Case(turned)
    other = case.add("bent", [(10.0, 6.0), (80.0, 6.0), (80.0, 60.0)], [9, 9])
    assert case.rival(other)


@pytest.mark.parametrize("position", [-5.0, 2.0, 7.0])
def test_foreign_ink_alongside_inside_or_outside_the_body_stays_a_rival(position):
    case = Case()
    assert case.rival(case.add("line", [(0.0, position), (100.0, position)], [9]))


def test_a_chain_of_the_bodys_own_ink_beside_the_wall_is_no_rival_unless_published():
    case = Case()
    own = case.add("face", [(0.0, 4.0), (100.0, 4.0), (100.0, 60.0)], [2, 8])
    assert not case.rival(own)
    assert case.rival(own, published={"face"})
    assert case.rival(own, local=False)


def test_own_paths_outside_the_body_thickness_are_not_the_walls_ink():
    case = Case()
    assert case.rival(case.add("far", [(0.0, 7.0), (100.0, 7.0)], [2]))


def test_own_ink_must_explain_the_stretch_the_chain_claims():
    case = Case()
    # The chain runs beside the wall, but only a short own source line is known there.
    other = case.add("gappy", [(0.0, 4.0), (100.0, 4.0)], [2], lines=[((0.0, 4.0), (30.0, 4.0))])
    assert case.rival(other)


def test_unknown_or_leaning_source_ink_stays_a_rival():
    case = Case()
    unknown = identity("unknown", [(50.0, -3.0), (50.0, 60.0), (160.0, 60.0)], ["raster:1", "d9i99"])
    assert case.rival(unknown)
    leaning = case.add("leaning", [(50.0, -3.0), (50.0, 60.0), (160.0, 60.0)], [2],
                       lines=[((10.0, 1.0), (60.0, 5.0))])  # even the body's own path, if it leans
    assert case.rival(leaning)
    slanted_chain = case.add("slant", [(10.0, 1.0), (60.0, 5.0), (60.0, 60.0)], [9, 9],
                             lines=[((60.0, 5.0), (60.0, 60.0)), ((60.0, 60.0), (60.0, 61.0))])
    assert case.rival(slanted_chain)


def test_a_source_line_alongside_vetoes_even_when_the_chain_shape_does_not():
    case = Case()
    hidden = case.add("hidden", [(50.0, -3.0), (50.0, 60.0), (160.0, 60.0)], [9],
                      lines=[((0.0, 6.0), (100.0, 6.0))])
    assert case.rival(hidden)


def test_own_ink_does_not_excuse_a_foreign_line_beside_the_same_stretch():
    case = Case()
    assert not case.rival(case.add("own", [(0.0, 4.0), (100.0, 4.0)], [2]))  # straight own ink is no rival
    mixed = case.add("mixed", [(0.0, 4.0), (100.0, 4.0)], [2, 9], lines=[((0.0, 4.0), (100.0, 4.0)),
                                                                        ((20.0, 6.0), (60.0, 6.0))])
    assert case.rival(mixed)


def test_a_band_joined_from_painted_and_two_line_stretches_is_not_painted():
    document = fitz.open()
    page = document.new_page(width=600, height=600)
    page.draw_rect(fitz.Rect(100, 100, 200, 106), color=None, fill=(0, 0, 0), width=0)
    for y in (100.0, 106.0):
        page.draw_line((200, y), (300, y), color=(0, 0, 0), width=0.48)
    bodies = [b for b in bounded.source_wall_bodies(page.get_drawings()) if b.horizontal]
    joined = [b for b in bodies if b.along[0] <= 101 and b.along[1] >= 299]
    assert joined and not any(b.painted for b in joined)


def test_two_lines_without_paint_keep_the_earlier_rule():
    case = Case(painted=False)
    assert case.rival(bent_away(case))
    own = case.add("face", [(0.0, 4.0), (100.0, 4.0)], [2])
    assert case.rival(own)


def test_other_viewport_and_shared_primitives_still_veto():
    case = Case()
    other = bent_away(case)
    moved = identity("elsewhere", other.path_fingerprint, other.source_primitive_ids, viewport="v2")
    assert case.rival(moved)
    sharing = identity("sharing", other.path_fingerprint, case.wall.source_primitive_ids)
    assert case.rival(sharing)


def test_source_primitive_lines_reads_lines_and_rectangle_edges_only():
    document = fitz.open()
    page = document.new_page()
    page.draw_line((10, 20), (110, 20), color=(0, 0, 0))
    page.draw_rect(fitz.Rect(10, 30, 110, 34), color=None, fill=(1, 1, 1), width=0)
    drawings = page.get_drawings()
    lines = bounded.source_primitive_lines(drawings, ["d0i0", "d1i0e0", "d1i0e2", "d1i0", "d0i0e1", "d7i0", "d0i5",
                                                      "raster:abc"])
    assert set(lines) == {"d0i0", "d1i0e0", "d1i0e2"}
    assert lines["d0i0"] == pytest.approx((0, 10, 20, 110, 20))
    assert lines["d1i0e0"] == pytest.approx((1, 10, 30, 110, 30))
    assert lines["d1i0e2"] == pytest.approx((1, 110, 34, 10, 34))


def test_painted_flag_comes_from_filled_strips_only():
    document = fitz.open()
    page = document.new_page(width=600, height=600)
    page.draw_rect(fitz.Rect(100, 100, 300, 106), color=None, fill=(0, 0, 0), width=0)
    for y in (200.0, 204.0):
        page.draw_line((100, y), (300, y), color=(0, 0, 0), width=0.48)
    bodies = bounded.source_wall_bodies(page.get_drawings())
    painted = {round(b.across[0]): b.painted for b in bodies if b.horizontal}
    assert painted[100] is True and painted[200] is False


def _release(with_lines):
    case = Case()
    free = case.add("free", [(0.0, 0.0), (100.0, 0.0)], [1])
    chain = case.add("chain", [(50.0, -3.0), (50.0, 60.0), (160.0, 60.0)], [9, 9])
    near = case.add("twin", [(0.0, 2.0), (100.0, 2.0)], [2])
    identities = [free, chain, near]
    equivalence = resolve_physical_wall_equivalence(identities)
    result, _counts, released = bounded.release_bounded_equivalence(
        identities, equivalence, [case.body], primitive_lines=case.lines if with_lines else None)
    return equivalence, result, released


def test_the_release_uses_the_local_rule_only_when_given_source_lines():
    equivalence, _result, released = _release(False)
    assert "ambiguous_physical_equivalence" in {c for _a, _b, c in equivalence.pair_classifications}
    assert released == ()
    _equivalence, result, released = _release(True)
    assert released == ("free",) and "twin" not in result.representative_wall_ids


def test_the_default_off_option_gives_the_release_the_source_lines(monkeypatch):
    import pb_physical_wall_candidate_authority as authority

    document = fitz.open()
    page = document.new_page()
    page.draw_line((10, 20), (110, 20), color=(0, 0, 0))
    seen = {}

    def release(identities, equivalence, bodies, **kwargs):
        seen.update(kwargs)
        return equivalence, {}, {}

    monkeypatch.setattr(bounded, "release_bounded_equivalence", release)
    line = identity("line", [(10.0, 20.0), (110.0, 20.0)], ["d0i0"])
    assert authority._bounded_wall_equivalence("equivalence", (line,), (), document.tobytes(), "1") == "equivalence"
    assert set(seen["primitive_lines"]) == {"d0i0"}
