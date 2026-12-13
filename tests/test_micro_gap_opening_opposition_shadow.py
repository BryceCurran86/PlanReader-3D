"""Default-off micro-gap discrimination in opening existence (MAX 7245213898): wall-relative, never a fixed point size."""
from __future__ import annotations

import inspect
from types import SimpleNamespace

import fitz
import pytest

import pb_live_wall_opening_authority_composition as composition
import pb_physical_opening_authority as opening
from pb_migration_contracts import EvidenceResolutionStatus as Status
from pb_source_observation_authority import ObservationSelector
from pb_source_visibility_authority import (
    NATIVE_PDF_VISIBLE_SEGMENT,
    SourceVisibilityProducer,
)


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


def _finding(gap, thickness, lines=(), scale=1.0, turned=False, members=frozenset()):
    records = [_record(name, a, b, scale, turned) for name, a, b in lines]
    return opening._micro_gap_without_opening_ink(_frame(gap, thickness, scale, turned), members, records)


@pytest.mark.parametrize("scale", [0.1, 1.0, 10.0])
@pytest.mark.parametrize("turned", [False, True])
def test_the_verdict_is_a_share_of_the_wall_at_any_drawing_scale(scale, turned):
    assert _finding(1.5, 10.0, scale=scale, turned=turned) == pytest.approx((1.5 * scale, 10.0 * scale))
    assert _finding(10.0, 10.0, scale=scale, turned=turned) is None  # as wide as the wall: not micro
    assert _finding(30.0, 10.0, scale=scale, turned=turned) is None


@pytest.mark.parametrize("line", [
    ("glazing", (100.0, 5.0), (101.5, 5.0)),
    ("leaf", (99.0, 3.0), (102.0, 3.0)),  # reaching within a quarter of the wall past each jamb
    ("mullion", (100.7, 0.0), (100.7, 10.0)),
], ids=["glazing", "leaf", "mullion"])
def test_ink_drawn_only_inside_the_gap_keeps_a_narrow_opening(line):
    assert _finding(1.5, 10.0, [line]) is None


@pytest.mark.parametrize("line", [
    ("lining", (40.0, 5.0), (160.0, 5.0)),  # wall ink running through the break
    ("far", (100.0, 30.0), (101.5, 30.0)),  # outside the wall band
    ("jamb", (100.0, 0.0), (100.0, 10.0)),  # a return on the jamb station
], ids=["lining", "outside", "jamb_line"])
def test_wall_or_outside_ink_is_not_opening_evidence(line):
    assert _finding(1.5, 10.0, [line]) is not None


def test_the_openings_own_lines_are_not_evidence():
    assert _finding(1.5, 10.0, [("m", (100.0, 5.0), (101.5, 5.0))], members=frozenset({"m"})) is not None


def _pdf(gap):
    document = fitz.open()
    page = document.new_page(width=320.0, height=240.0)
    shape = page.new_shape()
    left, right = 120.0, 120.0 + gap
    for start, end in (((20.0, 80.0), (left, 80.0)), ((right, 80.0), (280.0, 80.0)),
                       ((20.0, 100.0), (left, 100.0)), ((right, 100.0), (280.0, 100.0)),
                       ((left, 80.0), (left, 100.0)), ((right, 80.0), (right, 100.0))):
        shape.draw_line(fitz.Point(*start), fitz.Point(*end))
    shape.finish(width=1.0)
    shape.commit()
    data = document.tobytes()
    document.close()
    return data


def _prove(gap, enabled):
    source = SourceVisibilityProducer(producer_method="micro-gap-test", producer_version="1")
    published = source.ingest_native_pdf_bytes(document_id="micro", source_bytes=_pdf(gap),
                                               source_locator="memory://micro.pdf", page_ids=("1",))
    authority = source.physical_opening_authority()
    if enabled:
        authority.enable_micro_gap_opposition_shadow()
    results = [authority.prove_existence(ObservationSelector(
        document_id="micro", revision_id=published.revision.revision_id, source_sha256=published.revision.source_sha256,
        snapshot_id=published.snapshot.snapshot_id, observation_id=observation_id))
        for observation_id in published.visible_observation_ids]
    return authority, results


def test_a_micro_gap_stays_a_candidate_only_with_the_option():
    _authority, before = _prove(5.0, enabled=False)
    proven = [r for r in before if r.status is Status.CORROBORATED]
    assert proven, [r.reason_codes for r in before]
    authority, after = _prove(5.0, enabled=True)
    assert not any(r.status is Status.CORROBORATED for r in after)
    held = [r for r in after if opening.MICRO_GAP_SHORTER_THAN_WALL in r.reason_codes]
    assert held and all(r.status is Status.ABSTAINED and r.candidate is not None for r in held)
    (gap, thickness), = set(authority.micro_gap_findings().values())
    assert gap == pytest.approx(5.0, abs=0.01) and thickness == pytest.approx(20.0, abs=0.01)


def test_a_real_doorway_is_unchanged_by_the_option():
    _authority, before = _prove(40.0, enabled=False)
    authority, after = _prove(40.0, enabled=True)
    def verdicts(results):
        return sorted((r.status.value, tuple(r.reason_codes)) for r in results)

    assert verdicts(before) == verdicts(after)
    assert any(r.status is Status.CORROBORATED for r in after)
    assert authority.micro_gap_findings() == {}


def test_enabling_after_a_proof_is_refused_and_the_option_is_default_off():
    authority, _results = _prove(40.0, enabled=False)
    with pytest.raises(RuntimeError):
        authority.enable_micro_gap_opposition_shadow()
    parameter = inspect.signature(composition.compose_live_wall_opening_authority).parameters
    assert parameter["micro_gap_opening_opposition_shadow"].default is False
    with pytest.raises(TypeError, match="micro gap"):
        composition.compose_live_wall_opening_authority(
            source_visibility_producer=object.__new__(composition.SourceVisibilityProducer),
            revision_id="r", page_ids=("1",), micro_gap_opening_opposition_shadow=1)


def test_enabling_again_is_harmless_once_the_policy_is_in_force():
    authority, results = _prove(5.0, enabled=True)
    authority.enable_micro_gap_opposition_shadow()
    assert authority.micro_gap_findings()
    assert not any(r.status is Status.CORROBORATED for r in results)


@pytest.mark.parametrize("gap,held", [(5.0, True), (40.0, False)], ids=["micro", "doorway"])
def test_the_live_composition_accepts_the_option_twice_on_one_producer(gap, held):
    source = SourceVisibilityProducer(producer_method="micro-compose", producer_version="1")
    published = source.ingest_native_pdf_bytes(document_id="micro", source_bytes=_pdf(gap),
                                               source_locator="memory://micro.pdf", page_ids=("1",))
    for _round in range(2):  # the live claim composes one producer twice
        composed = composition.compose_live_wall_opening_authority(
            source_visibility_producer=source, revision_id=published.revision.revision_id, page_ids=("1",),
            micro_gap_opening_opposition_shadow=True)
    assert bool(composed.physical_opening_authority.micro_gap_findings()) is held
    assert bool(composed.opening_bindings) is not held


def test_production_live_callers_do_not_force_enable_unreviewed_micro_gap_shadow():
    """Promotion note kept this default-off; live collectors must not hardcode True."""
    from pathlib import Path

    live = Path(__file__).resolve().parents[1] / "pb_live_physical_net_wall_integration.py"
    append = Path(__file__).resolve().parents[1] / "pb_live_append_only_opening_area_composition.py"
    for path in (live, append):
        text = path.read_text(encoding="utf-8")
        assert "micro_gap_opening_opposition_shadow=True" not in text, path.name
