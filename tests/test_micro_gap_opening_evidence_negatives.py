"""Opening evidence beats the micro-gap face-crossing rule, and annotation ink is not a face.

The production rule (``_micro_gap_without_opening_ink`` with ``require_face_crossing``) holds a jamb-bounded break that
is shorter than its wall when the wall's own face is drawn across it. These source-neutral negatives pin what it must
never hold: a narrow vent or glazed slot (ink confined to the aperture), and a clear gap crossed only by annotation ink
off the faces. A clear gap keeps its proven record and identity when a held drafting break is added elsewhere.
Every case runs in two drafting styles: stroked face pairs, and filled vertical wall pieces outlined by their edges.
"""
from __future__ import annotations

import fitz
import pytest

import pb_physical_opening_authority as opening
from pb_migration_contracts import EvidenceResolutionStatus as Status
from pb_source_observation_authority import ObservationSelector
from pb_source_visibility_authority import SourceVisibilityProducer

THICKNESS = 20.0
NARROW = 5.0  # shorter than the wall it interrupts, so the micro-gap rule applies


def _draw(shape, p, gap, thickness, *, at=120.0, filled=False, width=1.0, face_across=False, extra=()):
    left, right = at, at + gap
    if filled:
        for a, b in ((at - 100.0, left), (right, at + gap + 100.0)):
            shape.draw_polyline([p(a, 0.0), p(b, 0.0), p(b, thickness), p(a, thickness), p(a, 0.0)])
        shape.finish(width=width, color=(0, 0, 0), fill=(0.6, 0.6, 0.6), closePath=True)
    else:
        for start, end in (((at - 100.0, 0.0), (left, 0.0)), ((right, 0.0), (at + gap + 100.0, 0.0)),
                           ((at - 100.0, thickness), (left, thickness)),
                           ((right, thickness), (at + gap + 100.0, thickness)),
                           ((left, 0.0), (left, thickness)), ((right, 0.0), (right, thickness))):
            shape.draw_line(p(*start), p(*end))
        shape.finish(width=width)
    if face_across:
        shape.draw_line(p(left - 30.0, thickness), p(right + 30.0, thickness))
        shape.finish(width=width)
    for start, end in extra:
        shape.draw_line(p(left + start[0], start[1]), p(left + end[0], end[1]))
        shape.finish(width=width * 0.5)


def _pdf(walls, *, vertical=False):
    """``walls`` is a sequence of keyword dicts for ``_draw``; the first is the wall under test."""
    def p(along, across):
        return fitz.Point(across + 100.0, along) if vertical else fitz.Point(along, across + 80.0)

    document = fitz.open()
    page = document.new_page(width=520.0, height=520.0)
    shape = page.new_shape()
    for wall in walls:
        _draw(shape, p, **wall)
    shape.commit()
    data = document.tobytes()
    document.close()
    return data


def _prove(data):
    source = SourceVisibilityProducer(producer_method="micro-gap-negatives", producer_version="1")
    published = source.ingest_native_pdf_bytes(document_id="micro-negatives", source_bytes=data,
                                               source_locator="memory://micro-negatives.pdf", page_ids=("1",))
    authority = source.physical_opening_authority()
    results = [authority.prove_existence(ObservationSelector(
        document_id="micro-negatives", revision_id=published.revision.revision_id,
        source_sha256=published.revision.source_sha256, snapshot_id=published.snapshot.snapshot_id,
        observation_id=observation_id)) for observation_id in published.visible_observation_ids]
    return authority, results


def _discovered(results):
    return [r for r in results if r.candidate is not None
            and r.candidate.structural_pattern == opening.JAMB_BOUNDED_TWO_FACE_INTERRUPTION]


def _held(results):
    return [r for r in results if opening.MICRO_GAP_WALL_FACE_CROSSES in r.reason_codes]


STYLES = [dict(), dict(vertical=True, width=2.0, filled=True)]
STYLE_IDS = ["stroked_pairs", "filled_vertical"]

# Aperture-confined ink, in (along from the left jamb, across) coordinates.
VENT_LOUVRES = tuple(((0.6 + i * 1.2, 2.0), (0.6 + i * 1.2, THICKNESS - 2.0)) for i in range(4))
GLAZING = (((0.4, THICKNESS / 2 - 0.5), (NARROW - 0.4, THICKNESS / 2 - 0.5)),
           ((0.4, THICKNESS / 2 + 0.5), (NARROW - 0.4, THICKNESS / 2 + 0.5)))
# Annotation crossing the gap off the faces: a diagonal leader and a dimension line, both running past the jambs.
LEADER = (((-25.0, -12.0), (NARROW + 25.0, THICKNESS + 12.0)),)
DIMENSION = (((-40.0, THICKNESS / 2), (NARROW + 40.0, THICKNESS / 2)),)


def _style(style):
    return {k: v for k, v in style.items() if k != "vertical"}, bool(style.get("vertical"))


@pytest.mark.parametrize("style", STYLES, ids=STYLE_IDS)
@pytest.mark.parametrize("ink", [VENT_LOUVRES, GLAZING], ids=["narrow_vent", "glazed_slot"])
def test_a_narrow_vent_or_glazed_slot_is_never_held_even_with_the_face_drawn_across(style, ink):
    wall_style, vertical = _style(style)
    authority, results = _prove(_pdf([dict(gap=NARROW, thickness=THICKNESS, face_across=True, extra=ink,
                                           **wall_style)], vertical=vertical))
    if not _discovered(results):
        pytest.skip("drafting style yields no jamb-bounded candidate")
    assert not _held(results)
    assert authority.micro_gap_findings() == {}


@pytest.mark.parametrize("style", STYLES, ids=STYLE_IDS)
@pytest.mark.parametrize("ink", [LEADER, DIMENSION], ids=["diagonal_leader", "dimension_line"])
def test_annotation_crossing_a_clear_narrow_gap_off_the_faces_is_not_a_wall_face(style, ink):
    wall_style, vertical = _style(style)
    authority, results = _prove(_pdf([dict(gap=NARROW, thickness=THICKNESS, extra=ink, **wall_style)],
                                     vertical=vertical))
    assert not _held(results)
    assert authority.micro_gap_findings() == {}
    assert any(r.status is Status.CORROBORATED for r in _discovered(results))


@pytest.mark.parametrize("style", STYLES, ids=STYLE_IDS)
def test_the_same_break_with_only_its_face_across_is_still_held(style):
    """The positive control for the negatives above: no aperture ink, the face continues across."""
    wall_style, vertical = _style(style)
    authority, results = _prove(_pdf([dict(gap=NARROW, thickness=THICKNESS, face_across=True, **wall_style)],
                                     vertical=vertical))
    if not _discovered(results):
        pytest.skip("drafting style yields no jamb-bounded candidate")
    assert _held(results) and authority.micro_gap_findings()
    assert not any(r.status is Status.CORROBORATED for r in _held(results))


@pytest.mark.parametrize("style", STYLES, ids=STYLE_IDS)
def test_holding_a_break_leaves_every_other_proven_record_and_identity_unchanged(style, monkeypatch):
    """On one source, the rule only withholds the held break: the clear gap's proven record, its identity and its
    source supports are exactly those proven with the rule switched off. Observation identities derive from the source
    bytes, so stability is asserted on the same document, never across edited ones."""
    wall_style, vertical = _style(style)
    data = _pdf([dict(gap=NARROW, thickness=THICKNESS, **wall_style),
                 dict(gap=NARROW, thickness=THICKNESS, at=380.0, face_across=True, **wall_style)], vertical=vertical)
    authority, with_rule = _prove(data)
    held = _held(with_rule)
    if not held:
        pytest.skip("drafting style yields no held break")
    monkeypatch.setattr(opening, "_micro_gap_without_opening_ink", lambda *a, **k: None)
    _b, without_rule = _prove(data)

    def proven(results):
        return {r.existence_record.record_id: tuple(r.existence_record.source_observation_ids) for r in results
                if r.status is Status.CORROBORATED and r.existence_record is not None}

    kept, everything = proven(with_rule), proven(without_rule)
    held_supports = {frozenset(r.candidate.source_observation_ids) for r in held}
    assert kept and all(everything.get(record_id) == supports for record_id, supports in kept.items())
    withheld = {record_id for record_id in everything if record_id not in kept}
    assert withheld and all(frozenset(everything[record_id]) in held_supports for record_id in withheld)
    assert set(authority.micro_gap_findings()) == {r.candidate.candidate_id for r in held}
