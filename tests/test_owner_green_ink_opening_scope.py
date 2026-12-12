"""Owner rule: anything drawn in the owner-excluded green ink is outside the work, openings included.

A jamb-bounded candidate whose every support line is that green ink (cold-room/display doors, counters, benches) is
not a building opening and abstains. One black support line, or black ink beside green hatch, keeps it."""
from __future__ import annotations

import fitz
import pytest

import pb_physical_opening_authority as opening
from pb_migration_contracts import EvidenceResolutionStatus as Status
from pb_source_observation_authority import ObservationSelector
from pb_source_visibility_authority import SourceVisibilityProducer

GREEN = (0.0, 0.5, 0.0)
PALE_GREEN = (0.47, 0.73, 0.47)
BLACK = (0.0, 0.0, 0.0)
GREY_GREEN = (0.5, 0.55, 0.5)  # not chromatic enough to be the owner's green


def _pdf(face_colour, jamb_colour, *, vertical=False, width=1.0, gap=40.0, hatch=False):
    def p(along, across):
        return fitz.Point(across + 100.0, along) if vertical else fitz.Point(along, across + 80.0)

    document = fitz.open()
    page = document.new_page(width=320.0, height=320.0)
    left, right, t = 120.0, 120.0 + gap, 20.0
    shape = page.new_shape()
    for start, end in (((20.0, 0.0), (left, 0.0)), ((right, 0.0), (280.0, 0.0)),
                       ((20.0, t), (left, t)), ((right, t), (280.0, t))):
        shape.draw_line(p(*start), p(*end))
    shape.finish(width=width, color=face_colour)
    for start, end in (((left, 0.0), (left, t)), ((right, 0.0), (right, t))):
        shape.draw_line(p(*start), p(*end))
    shape.finish(width=width, color=jamb_colour)
    if hatch:  # green hatch of an excluded area beside a black wall
        for k in range(12):
            shape.draw_line(p(30.0 + 20 * k, t + 4.0), p(40.0 + 20 * k, t + 40.0))
        shape.finish(width=0.5, color=GREEN)
    shape.commit()
    data = document.tobytes()
    document.close()
    return data


def _prove(data):
    source = SourceVisibilityProducer(producer_method="green-ink-test", producer_version="1")
    published = source.ingest_native_pdf_bytes(document_id="green", source_bytes=data,
                                               source_locator="memory://green.pdf", page_ids=("1",))
    authority = source.physical_opening_authority()
    return [authority.prove_existence(ObservationSelector(
        document_id="green", revision_id=published.revision.revision_id,
        source_sha256=published.revision.source_sha256, snapshot_id=published.snapshot.snapshot_id,
        observation_id=observation_id)) for observation_id in published.visible_observation_ids]


STYLES = [dict(), dict(vertical=True, width=2.0)]
IDS = ["stroked_horizontal", "heavy_vertical"]


def _jamb(results):
    return [r for r in results if r.candidate is not None
            and r.candidate.structural_pattern == opening.JAMB_BOUNDED_TWO_FACE_INTERRUPTION]


@pytest.mark.parametrize("style", STYLES, ids=IDS)
@pytest.mark.parametrize("green", [GREEN, PALE_GREEN], ids=["green", "pale_green"])
def test_an_opening_drawn_wholly_in_owner_green_is_excluded(style, green):
    results = _jamb(_prove(_pdf(green, green, **style)))
    assert results
    assert not any(r.status is Status.CORROBORATED for r in results)
    assert all(opening.OWNER_EXCLUDED_GREEN_INK_OPENING in r.reason_codes for r in results)
    assert all(r.candidate is not None for r in results)  # retained as a hypothesis, nothing deleted


@pytest.mark.parametrize("style", STYLES, ids=IDS)
def test_a_black_doorway_is_unchanged(style):
    results = _jamb(_prove(_pdf(BLACK, BLACK, **style)))
    assert any(r.status is Status.CORROBORATED for r in results)
    assert not any(opening.OWNER_EXCLUDED_GREEN_INK_OPENING in r.reason_codes for r in results)


@pytest.mark.parametrize("style", STYLES, ids=IDS)
@pytest.mark.parametrize("faces,jambs", [(GREEN, BLACK), (BLACK, GREEN)], ids=["black_jambs", "black_faces"])
def test_one_black_support_line_keeps_the_opening(style, faces, jambs):
    results = _jamb(_prove(_pdf(faces, jambs, **style)))
    assert not any(opening.OWNER_EXCLUDED_GREEN_INK_OPENING in r.reason_codes for r in results)


@pytest.mark.parametrize("style", STYLES, ids=IDS)
def test_a_black_door_beside_green_hatch_is_kept(style):
    results = _jamb(_prove(_pdf(BLACK, BLACK, hatch=True, **style)))
    assert any(r.status is Status.CORROBORATED for r in results)
    assert not any(opening.OWNER_EXCLUDED_GREEN_INK_OPENING in r.reason_codes for r in results)


def test_a_neutral_grey_green_is_not_the_owners_green():
    results = _jamb(_prove(_pdf(GREY_GREEN, GREY_GREEN)))
    assert not any(opening.OWNER_EXCLUDED_GREEN_INK_OPENING in r.reason_codes for r in results)
