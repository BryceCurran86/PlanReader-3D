"""Production micro-gap discrimination: a jamb-bounded break shorter than its wall, with no aperture ink and the
wall's own face drawn across it, is not an opening. A clear narrow gap with no face ink across it stays a candidate."""
from __future__ import annotations

from types import SimpleNamespace

import fitz
import pytest

import pb_physical_opening_authority as opening
from pb_migration_contracts import EvidenceResolutionStatus as Status
from pb_source_observation_authority import ObservationSelector
from pb_source_visibility_authority import NATIVE_PDF_VISIBLE_SEGMENT, SourceVisibilityProducer


def _frame(gap, thickness, scale=1.0, turned=False):
    direction, normal = ((0.0, 1.0), (-1.0, 0.0)) if turned else ((1.0, 0.0), (0.0, 1.0))
    return opening._StructureFrame(direction, normal, 100.0 * scale, (100.0 + gap) * scale,
                                   (0.0, thickness * scale), ((), ()))


def _record(name, start, end, scale=1.0, turned=False):
    def point(along, across):
        along, across = along * scale, across * scale
        return (-across, along) if turned else (along, across)

    return SimpleNamespace(observation_id=name, observation_kind=NATIVE_PDF_VISIBLE_SEGMENT,
                           geometry=(*point(*start), *point(*end)), page_id="1")


def _finding(gap, thickness, lines=(), scale=1.0, turned=False):
    records = [_record(name, a, b, scale, turned) for name, a, b in lines]
    return opening._micro_gap_without_opening_ink(_frame(gap, thickness, scale, turned), frozenset(), records,
                                                  require_face_crossing=True)


FACE_THROUGH = ("face", (40.0, 0.0), (160.0, 0.0))     # the wall's own face line runs through the break
FACE_STUB = ("stub", (100.3, 10.0), (101.2, 10.0))     # a face fragment lying strictly inside the break
FACE_PIECES = [("piece_a", (60.0, 10.0), (100.8, 10.0)), ("piece_b", (100.8, 10.0), (140.0, 10.0))]
FACE_PART_WAY = ("part", (60.0, 10.0), (100.9, 10.0))  # reaches only part way into the break (a stop, a frame end)


@pytest.mark.parametrize("scale", [0.1, 1.0, 10.0])
@pytest.mark.parametrize("turned", [False, True])
@pytest.mark.parametrize("crossing", [[FACE_THROUGH], FACE_PIECES], ids=["through", "touching_pieces"])
def test_a_face_drawn_across_a_short_break_is_a_drafting_break_at_any_scale(scale, turned, crossing):
    assert _finding(1.5, 10.0, crossing, scale=scale, turned=turned) == pytest.approx((1.5 * scale, 10.0 * scale))


@pytest.mark.parametrize("scale", [0.1, 1.0, 10.0])
@pytest.mark.parametrize("partial", [FACE_STUB, FACE_PART_WAY], ids=["stub_inside", "part_way"])
def test_face_ink_that_does_not_span_the_break_keeps_the_candidate(scale, partial):
    assert _finding(1.5, 10.0, [partial], scale=scale) is None
    assert _finding(1.5, 10.0, [partial, FACE_PIECES[0]], scale=scale) is None  # still a hole between the pieces


@pytest.mark.parametrize("scale", [0.1, 1.0, 10.0])
def test_a_clear_narrow_gap_stays_a_candidate(scale):
    assert _finding(1.5, 10.0, scale=scale) is None
    assert _finding(7.0, 10.0, scale=scale) is None  # the reviewed 0.5 to 1.0 band with nothing across it


def test_aperture_ink_still_keeps_a_narrow_opening_even_with_a_face_across():
    assert _finding(1.5, 10.0, [FACE_THROUGH, ("glazing", (100.0, 5.0), (101.5, 5.0))]) is None


def test_a_gap_as_wide_as_the_wall_is_never_a_drafting_break():
    assert _finding(10.0, 10.0, [FACE_THROUGH]) is None
    assert _finding(40.0, 10.0, [FACE_THROUGH]) is None


def test_ink_off_the_faces_is_not_crossing_evidence():
    assert _finding(1.5, 10.0, [("far", (40.0, 30.0), (160.0, 30.0))]) is None


def _pdf(gap, thickness, *, crossing, vertical=False, width=1.0, filled=False):
    """Style A: stroked face pairs. Style B (filled): filled wall pieces outlined by their own edges, vertical."""
    def p(along, across):
        return fitz.Point(across + 100.0, along) if vertical else fitz.Point(along, across + 80.0)

    document = fitz.open()
    page = document.new_page(width=320.0, height=320.0)
    shape = page.new_shape()
    left, right = 120.0, 120.0 + gap
    if filled:
        for a, b in ((20.0, left), (right, 280.0)):
            shape.draw_polyline([p(a, 0.0), p(b, 0.0), p(b, thickness), p(a, thickness), p(a, 0.0)])
        shape.finish(width=width, color=(0, 0, 0), fill=(0.6, 0.6, 0.6), closePath=True)
    else:
        for start, end in (((20.0, 0.0), (left, 0.0)), ((right, 0.0), (280.0, 0.0)),
                           ((20.0, thickness), (left, thickness)), ((right, thickness), (280.0, thickness)),
                           ((left, 0.0), (left, thickness)), ((right, 0.0), (right, thickness))):
            shape.draw_line(p(*start), p(*end))
        shape.finish(width=width)
    if crossing:
        shape.draw_line(p(left - 30.0, thickness), p(right + 30.0, thickness))  # the face drawn on across the break
        shape.finish(width=width)
    shape.commit()
    data = document.tobytes()
    document.close()
    return data


def _prove(data):
    source = SourceVisibilityProducer(producer_method="micro-gap-face-test", producer_version="1")
    published = source.ingest_native_pdf_bytes(document_id="micro", source_bytes=data,
                                               source_locator="memory://micro.pdf", page_ids=("1",))
    authority = source.physical_opening_authority()
    results = [authority.prove_existence(ObservationSelector(
        document_id="micro", revision_id=published.revision.revision_id, source_sha256=published.revision.source_sha256,
        snapshot_id=published.snapshot.snapshot_id, observation_id=observation_id))
        for observation_id in published.visible_observation_ids]
    return authority, results


STYLES = [dict(), dict(vertical=True, width=2.0, filled=True)]
STYLE_IDS = ["stroked_pairs", "filled_vertical"]


def _discovered(results):
    return [r for r in results if r.candidate is not None
            and r.candidate.structural_pattern == opening.JAMB_BOUNDED_TWO_FACE_INTERRUPTION]


@pytest.mark.parametrize("style", STYLES, ids=STYLE_IDS)
def test_production_holds_a_break_with_the_face_drawn_across(style):
    authority, results = _prove(_pdf(5.0, 20.0, crossing=True, **style))
    candidates = _discovered(results)
    if not candidates:
        pytest.skip("drafting style yields no jamb-bounded candidate")
    assert not any(r.status is Status.CORROBORATED for r in candidates)
    held = [r for r in candidates if opening.MICRO_GAP_WALL_FACE_CROSSES in r.reason_codes]
    assert held and all(r.status is Status.ABSTAINED and r.candidate is not None for r in held)
    assert all(opening.MICRO_GAP_SHORTER_THAN_WALL in r.reason_codes for r in held)
    assert authority.micro_gap_findings()


@pytest.mark.parametrize("style", STYLES, ids=STYLE_IDS)
def test_production_keeps_a_clear_narrow_gap(style):
    authority, results = _prove(_pdf(5.0, 20.0, crossing=False, **style))
    assert any(r.status is Status.CORROBORATED for r in _discovered(results))
    assert not any(opening.MICRO_GAP_WALL_FACE_CROSSES in r.reason_codes for r in results)
    assert authority.micro_gap_findings() == {}


@pytest.mark.parametrize("style", STYLES, ids=STYLE_IDS)
def test_a_doorway_with_a_line_across_is_unchanged(style):
    _a, without = _prove(_pdf(40.0, 20.0, crossing=False, **style))
    authority, with_line = _prove(_pdf(40.0, 20.0, crossing=True, **style))
    assert not any(opening.MICRO_GAP_WALL_FACE_CROSSES in r.reason_codes for r in with_line)
    assert any(r.status is Status.CORROBORATED for r in _discovered(with_line))
    assert authority.micro_gap_findings() == {}
