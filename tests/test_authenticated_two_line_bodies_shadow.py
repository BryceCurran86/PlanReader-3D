"""Two-line wall bodies with their own evidence, for the default-off bounded release (MAX 7243667456)."""
from __future__ import annotations

import fitz
import pytest

import pb_bounded_wall_equivalence_shadow as bounded
from pb_migration_contracts import EvidenceResolutionStatus
from pb_physical_wall_identity import (
    PhysicalWallIdentity,
    resolve_physical_wall_equivalence,
)
from pb_stacked_band_wall_body_shadow import authenticated_two_line_bodies

BLACK = (0, 0, 0)


class _Sheet:
    def __init__(self, shift=(0.0, 0.0), turned=False):
        self.document = fitz.open()
        self.page = self.document.new_page(width=900, height=900)
        self.shift, self.turned = shift, turned

    def line(self, x0, y0, x1, y1, width=0.48):
        def point(x, y):
            if self.turned:
                x, y = 600 - y, x
            return fitz.Point(x + self.shift[0], y + self.shift[1])

        self.page.draw_line(point(x0, y0), point(x1, y1), color=BLACK, width=width)

    def wall(self, y, thickness=4.0, x0=100.0, x1=300.0, caps=True, stub=True, width=0.48):
        self.line(x0, y, x1, y, width=width)
        self.line(x0, y + thickness, x1, y + thickness, width=width)
        if caps:
            for x in (x0, x1):
                self.line(x, y, x, y + thickness)
        if stub:  # a wall meeting its side
            middle = (x0 + x1) / 2
            self.line(middle, y + thickness, middle, y + thickness + 60)
            self.line(middle + 4, y + thickness, middle + 4, y + thickness + 60)
            self.line(middle, y + thickness + 60, middle + 4, y + thickness + 60)

    def authenticated(self):
        drawings = self.page.get_drawings()
        bodies = bounded.source_wall_bodies(drawings)
        return [b for b in authenticated_two_line_bodies(drawings, bodies)]


def _horizontal(sheet):
    return sorted(round(b.across[0]) for b in sheet.authenticated() if b.horizontal)


@pytest.mark.parametrize("turned,shift", [(False, (0.0, 0.0)), (False, (33.0, 57.0))])
def test_a_joined_two_line_wall_is_authenticated(turned, shift):
    sheet = _Sheet(shift, turned)
    sheet.wall(100.0)
    assert [round(b.thickness) for b in sheet.authenticated() if b.horizontal] == [4]


def test_rotation_keeps_it():
    sheet = _Sheet(turned=True)
    sheet.wall(100.0)
    assert [round(b.thickness) for b in sheet.authenticated() if not b.horizontal] == [4]


@pytest.mark.parametrize("draw", [
    lambda s: s.wall(100.0, thickness=1.2),  # a line drawn twice, not two faces
    lambda s: (s.wall(100.0, thickness=1.5),),  # still within what two drawings of one face can spread
    lambda s: s.wall(100.0, thickness=2.0, width=1.4),  # heavy strokes leaving no clear space
    lambda s: s.wall(100.0, caps=False, stub=False),  # a bare pair
    lambda s: s.wall(100.0, stub=False),  # a closed box joined to nothing
    lambda s: s.wall(100.0, caps=False),  # open ends
    lambda s: [s.wall(y) for y in (100.0, 130.0, 160.0)],  # three at an even pitch: fixtures or stairs
], ids=["double_line", "double_face", "heavy_strokes", "bare", "box", "open_ends", "repeated"])
def test_look_alikes_are_not_authenticated(draw):
    sheet = _Sheet()
    draw(sheet)
    assert _horizontal(sheet) == []


def test_two_parallel_walls_are_not_a_repeat():
    sheet = _Sheet()
    sheet.wall(100.0)
    sheet.wall(200.0)
    assert _horizontal(sheet) == [100, 200]


def test_both_faces_from_one_path_are_not_authenticated():
    sheet = _Sheet()
    shape = sheet.page.new_shape()
    for y in (100.0, 104.0):
        shape.draw_line((100.0, y), (300.0, y))
    for x in (100.0, 300.0):
        shape.draw_line((x, 100.0), (x, 104.0))
    shape.finish(color=BLACK, width=0.48, closePath=False)
    shape.commit()
    for x in (200.0, 204.0):
        sheet.line(x, 104.0, x, 164.0)
    sheet.line(200.0, 164.0, 204.0, 164.0)
    assert _horizontal(sheet) == []


def test_painted_bodies_are_not_returned_here():
    sheet = _Sheet()
    sheet.page.draw_rect(fitz.Rect(100, 100, 300, 106), color=None, fill=BLACK, width=0)
    drawings = sheet.page.get_drawings()
    bodies = bounded.source_wall_bodies(drawings)
    assert any(b.painted for b in bodies)
    assert authenticated_two_line_bodies(drawings, bodies) == ()


def _bodies_with_wall(sheet, y=100.0):
    drawings = sheet.page.get_drawings()
    bodies = list(bounded.source_wall_bodies(drawings))
    index = next(i for i, b in enumerate(bodies) if b.horizontal and abs(b.across[0] - y) < 0.1)
    return drawings, bodies, index


@pytest.mark.parametrize("change", [{"painted": True}, {"path_indices": frozenset({0})}], ids=["painted", "one_path"])
def test_painted_or_single_path_bodies_are_left_alone(change):
    from dataclasses import replace

    sheet = _Sheet()
    sheet.wall(100.0)
    drawings, bodies, index = _bodies_with_wall(sheet)
    assert bodies[index] in authenticated_two_line_bodies(drawings, bodies)
    bodies[index] = replace(bodies[index], **change)
    assert bodies[index] not in authenticated_two_line_bodies(drawings, bodies)


def test_a_copy_of_the_same_body_is_not_a_repeat():
    from dataclasses import replace

    sheet = _Sheet()
    sheet.wall(100.0)
    drawings, bodies, index = _bodies_with_wall(sheet)
    body = bodies[index]
    nudged = replace(body, across=(body.across[0] + 0.4, body.across[1] + 0.4))
    assert body in authenticated_two_line_bodies(drawings, [*bodies, nudged])


def test_order_and_repeat_calls_give_the_same_bodies():
    first, second = _Sheet(), _Sheet()
    first.wall(100.0)
    first.wall(200.0)
    second.wall(200.0)
    second.wall(100.0)
    assert [(b.across, b.along) for b in first.authenticated()] == [(b.across, b.along) for b in second.authenticated()]


def _identity(name, y, path):
    return PhysicalWallIdentity(
        wall_candidate_id=name, viewport_id="v1", candidate_identity_id="id-" + name,
        path_fingerprint=((0.0, y), (100.0, y)), source_primitive_ids=(f"d{path}i0",), edge_ids=(name,),
        status=EvidenceResolutionStatus.CORROBORATED)


def test_only_walls_of_releasable_bodies_release_and_others_still_compete():
    identities = [_identity("a", 0.0, 1), _identity("c", 200.0, 3)]
    bodies = [bounded.SourceWallBody(True, (0.0, 100.0), (0.0, 3.0), frozenset({1})),
              bounded.SourceWallBody(True, (0.0, 100.0), (200.0, 203.0), frozenset({3}))]
    equivalence = resolve_physical_wall_equivalence([*identities, _identity("b", 6.0, 2)])
    identities.append(_identity("b", 6.0, 2))
    _result, counts, released = bounded.release_bounded_equivalence(
        identities, equivalence, bodies, releasable_bodies={bodies[1]})
    assert released == ("c",) and counts[bounded.KEPT_UNAUTHENTICATED] == 1
    _result, counts, released = bounded.release_bounded_equivalence(identities, equivalence, bodies,
                                                                    releasable_bodies=set())
    assert released == () and counts[bounded.KEPT_UNAUTHENTICATED] == 2


def test_the_default_off_option_limits_releases_to_painted_or_authenticated_bodies(monkeypatch):
    import pb_physical_wall_candidate_authority as authority

    sheet = _Sheet()
    sheet.wall(100.0)
    sheet.wall(300.0, thickness=1.2)
    sheet.page.draw_rect(fitz.Rect(100, 500, 300, 506), color=None, fill=BLACK, width=0)
    seen = {}

    def release(identities, equivalence, bodies, **kwargs):
        seen["bodies"], seen["releasable"] = bodies, kwargs["releasable_bodies"]
        return equivalence, {}, {}

    monkeypatch.setattr(bounded, "release_bounded_equivalence", release)
    assert authority._bounded_wall_equivalence("equivalence", (), (), sheet.document.tobytes(), "1") == "equivalence"
    horizontal = {round(b.across[0]): b in seen["releasable"] for b in seen["bodies"] if b.horizontal}
    assert horizontal[100] and horizontal[500] and not horizontal[300]
