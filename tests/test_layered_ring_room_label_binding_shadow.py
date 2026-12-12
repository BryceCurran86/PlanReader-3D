"""Shadow: name layered doorway rings from the page's own whole-line room names."""
from __future__ import annotations

import copy
import random
from dataclasses import dataclass

import pytest

from pb_layered_ring_room_label_binding_shadow import (
    REASON_BOUND,
    REASON_MANY_NAMES,
    REASON_NAME_SHARED,
    REASON_NO_NAME,
    REASON_RING_NOT_CANDIDATE,
    bind_ring_room_names,
    source_room_names,
)
from pb_migration_contracts import EvidenceResolutionStatus as S


@dataclass(frozen=True)
class Ring:
    record_id: str
    polygon_pdf_pts: tuple
    area_pt2: float
    bbox_pdf_pts: tuple
    status: S = S.CANDIDATE
    bounding_closure_ids: tuple = ()
    interior_hole_rings_pdf_pts: tuple = ()


def ring(name, x0, y0, x1, y1, status=S.CANDIDATE, closures=("c1",), transform=lambda x, y: (x, y)):
    pts = tuple(transform(x, y) for x, y in ((x0, y0), (x1, y0), (x1, y1), (x0, y1)))
    xs, ys = [p[0] for p in pts], [p[1] for p in pts]
    return Ring(name, pts, float(abs((x1 - x0) * (y1 - y0))), (min(xs), min(ys), max(xs), max(ys)), status, closures)


def words(*rows, transform=lambda x, y: (x, y)):
    """rows: (text, x, y, block, line). Each word is 10 pt wide and 5 pt tall."""
    out, counters = [], {}
    for text, x, y, block, line in rows:
        n = counters.get((block, line), 0)
        counters[(block, line)] = n + 1
        (ax, ay), (bx, by) = transform(x, y), transform(x + 10, y + 5)
        out.append((min(ax, bx), min(ay, by), max(ax, bx), max(ay, by), text, block, line, n))
    return out


def plan(transform=lambda x, y: (x, y)):
    rings = [ring("r-office", 0, 0, 100, 80, transform=transform),
             ring("r-wc", 110, 0, 160, 80, transform=transform),
             ring("r-store", 170, 0, 260, 80, transform=transform),
             ring("r-open", 0, 90, 260, 200, status=S.ABSTAINED, transform=transform)]
    text = words(("OFFICE", 40, 40, 1, 0), ("WC", 115, 40, 2, 0), ("&", 126, 40, 2, 0), ("SHOWER", 137, 40, 2, 0),
                 ("BENCH", 200, 20, 3, 0), ("DRY", 180, 60, 4, 0), ("STORE", 191, 60, 4, 0),
                 ("SALES", 100, 150, 5, 0), transform=transform)
    return rings, text


def bound(rings, text, **kw):
    out = bind_ring_room_names(rings, source_room_names(text), source_sha256="sha", page_index=6, **kw)
    return {b.ring_record_id: (b.status, b.reason_code, b.room_names) for b in out}, out


def test_one_name_per_ring_is_bound_and_everything_stays_diagnostic():
    got, out = bound(*plan())
    assert got["r-office"] == (S.CANDIDATE, REASON_BOUND, ("OFFICE",))
    assert got["r-wc"] == (S.CANDIDATE, REASON_BOUND, ("WC & SHOWER",))
    assert got["r-store"] == (S.CANDIDATE, REASON_BOUND, ("DRY STORE",))
    assert got["r-open"][1] == REASON_RING_NOT_CANDIDATE
    for b in out:
        d = b.to_dict()
        assert d["diagnostic_only"] and not d["takeoff_eligible"] and not d["commercial_projection_allowed"]
        assert not d["physical_room_identity_issued"] and d["review_area_m2"] is None


def test_a_note_word_or_part_of_a_line_never_names_a_room():
    rings, _ = plan()
    text = words(("OFFICE", 40, 40, 1, 0), ("SUPPLY", 51, 40, 1, 0), ("BENCH", 200, 20, 3, 0))
    got, _ = bound(rings, text)
    assert got["r-office"][1] == REASON_NO_NAME
    assert got["r-store"][1] == REASON_NO_NAME


def test_two_names_in_one_ring_are_ambiguous():
    rings, text = plan()
    text = text + words(("PWD", 60, 10, 9, 0))
    got, _ = bound(rings, text)
    assert got["r-office"][:2] == (S.CONFLICT, REASON_MANY_NAMES)


def test_a_name_inside_two_overlapping_rings_binds_neither():
    rings, text = plan()
    rings = rings + [ring("r-overlap", 30, 30, 60, 60)]
    got, _ = bound(rings, text)
    assert got["r-office"][:2] == (S.CONFLICT, REASON_NAME_SHARED)
    assert got["r-overlap"][:2] == (S.CONFLICT, REASON_NAME_SHARED)


def test_a_review_area_needs_a_scale_the_caller_owns():
    rings, text = plan()
    _, out = bound(rings, text, mm_per_point=20.0)
    office = next(b for b in out if b.ring_record_id == "r-office")
    assert office.review_area_m2 == pytest.approx(8000 * 0.02 ** 2)
    assert next(b for b in out if b.ring_record_id == "r-open").review_area_m2 is None
    for bad in (0.0, -1.0, 20):
        with pytest.raises(ValueError):
            bound(rings, text, mm_per_point=bad)


def test_input_order_does_not_change_the_result():
    rings, text = plan()
    base = [b.to_dict() for b in bound(rings, text)[1]]
    for seed in (1, 2, 3):
        r, t = list(rings), list(text)
        random.Random(seed).shuffle(r)
        random.Random(seed + 9).shuffle(t)
        assert [b.to_dict() for b in bound(r, t)[1]] == base


@pytest.mark.parametrize("transform", [lambda x, y: (x + 400.0, y - 90.0), lambda x, y: (3 * x, 3 * y),
                                       lambda x, y: (-y, x)])
def test_shift_scale_and_quarter_turn_keep_the_same_names(transform):
    base, _ = bound(*plan())
    moved, _ = bound(*plan(transform))
    assert moved == base


def test_unrelated_text_and_rings_elsewhere_do_not_change_the_bindings():
    rings, text = plan()
    base, _ = bound(rings, text)
    more, _ = bound(rings + [ring("r-far", 900, 900, 950, 950)],
                    text + words(("SALES", 2000, 2000, 7, 0), ("GENERAL", 905, 905, 8, 0)))
    assert {k: v for k, v in more.items() if k != "r-far"} == base


def test_replay_is_identical_and_inputs_are_not_changed():
    rings, text = plan()
    before = copy.deepcopy((rings, text))
    first = [b.to_dict() for b in bound(rings, text)[1]]
    assert (rings, text) == before
    assert first == [b.to_dict() for b in bound(rings, text)[1]]
    assert len({b["record_id"] for b in first}) == len(first)


def test_bind_page_refuses_bytes_that_do_not_match_the_declared_hash():
    from pb_layered_ring_room_label_binding_shadow import bind_page
    assert bind_page(b"%PDF-1.4", source_sha256="0" * 64, page_index=0) == ()
