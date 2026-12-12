"""Shadow: rooms of the general plan measured on a registered finish / partition sheet's dimension chains."""
from __future__ import annotations

import random
from dataclasses import dataclass

import pytest

from pb_layered_ring_room_label_binding_shadow import SourceRoomName
from pb_labelled_chain_room_dimension_shadow import (
    GapFigure,
    chain_runs,
    measure_registered_rooms,
    measure_rooms,
)
from pb_migration_contracts import EvidenceResolutionStatus

MM_PER_PT = 20.0


@dataclass(frozen=True)
class Dim:
    dimension_id: str
    orientation: str
    value_mm: float
    endpoints_pt: tuple


@dataclass(frozen=True)
class Ring:
    room_names: tuple
    ring_bbox_pdf_pts: tuple
    ring_area_pt2: float
    status: EvidenceResolutionStatus = EvidenceResolutionStatus.CANDIDATE


def h(i, x0, x1, y, value=None):
    return Dim(i, "horizontal", float(value if value is not None else (x1 - x0) * MM_PER_PT), ((x0, y), (x1, y)))


def v(i, y0, y1, x, value=None):
    return Dim(i, "vertical", float(value if value is not None else (y1 - y0) * MM_PER_PT), ((x, y0), (x, y1)))


def ring(name, x0, y0, x1, y1):
    return Ring((name,), (x0, y0, x1, y1), (x1 - x0) * (y1 - y0))


def run(rings, dims, names=(), gaps=(), translation=(0.0, 0.0)):
    return measure_registered_rooms(rings, dims, names, translation=translation, page_id="2", general_page_index=0,
                                    sheet_page_index=1, source_sha256="a" * 64, gap_figures=gaps)


# A room 81 x 146.75 pt at (100, 100): chains outside it at y = 300 (widths) and x = 50 (depths).
ROOM = ring("WC & SHOWER", 100.0, 100.0, 181.0, 246.75)
WIDTH = h("w", 100.0, 181.0, 300.0)
DEPTH = v("d", 100.0, 246.75, 50.0)


def test_one_figure_each_way_measures_the_room():
    [record] = run([ROOM], [WIDTH, DEPTH])
    assert record.status is EvidenceResolutionStatus.CANDIDATE
    assert (record.width_mm, record.depth_mm) == (1620.0, 2935.0)
    assert record.rectangle_area_m2 == pytest.approx(4.7547)
    assert record.diagnostic_only and not record.takeoff_eligible and not record.commercial_projection_allowed


def test_a_room_wider_than_one_figure_adds_the_chain_including_short_wall_figures_in_its_gaps():
    # 1620 | 92 | 1620 | 92 | 1620: the 92 figures are printed but not bound to a line
    pieces = [h("a", 100.0, 181.0, 300.0), h("b", 185.6, 266.6, 300.0), h("c", 271.2, 352.2, 300.0)]
    gaps = [GapFigure("g1", 92.0, (181.5, 302.0, 185.0, 308.0)), GapFigure("g2", 92.0, (267.0, 302.0, 270.8, 308.0))]
    corridor = ring("AIRLOCK", 100.0, 100.0, 352.2, 176.0)
    depth = v("d", 100.0, 176.0, 50.0)
    [record] = run([corridor], [*pieces, depth], gaps=gaps)
    assert record.status is EvidenceResolutionStatus.CANDIDATE
    assert record.width_mm == 1620 * 3 + 92 * 2
    assert record.width_dimension_ids == ("a", "g1", "b", "g2", "c")


def test_a_gap_figure_that_does_not_fit_its_gap_breaks_the_chain():
    pieces = [h("a", 100.0, 181.0, 300.0), h("b", 185.6, 266.6, 300.0)]
    gaps = [GapFigure("g1", 300.0, (181.5, 302.0, 185.0, 308.0))]   # 300 mm is 15 pt, the gap is 4.6 pt
    record, = run([ring("AIRLOCK", 100.0, 100.0, 266.6, 176.0)], [*pieces, v("d", 100.0, 176.0, 50.0)], gaps=gaps)
    assert record.status is EvidenceResolutionStatus.ABSTAINED
    assert record.width_mm is None


def test_a_gap_of_several_figures_lays_them_end_to_end_and_a_face_can_meet_an_inner_tick():
    # chain 1655 | 92 | 1520 | 92 | 2935 down the side; the room is the 1520 between the two 92s
    top = v("t", 0.0, 82.75, 50.0)
    room = ring("AIRLOCK", 100.0, 87.35, 181.0, 163.35)
    gaps = [GapFigure("g1", 92.0, (44.0, 83.0, 48.0, 87.0)), GapFigure("g2", 1520.0, (44.0, 120.0, 48.0, 130.0)),
            GapFigure("g3", 92.0, (44.0, 164.0, 48.0, 168.0))]
    bottom = v("u", 168.55, 315.3, 50.0)
    runs = chain_runs(87.35, 163.35, "vertical", [top, bottom], gap_figures=gaps)
    assert [value for value, _ in runs] == [1520.0]
    [record] = run([room], [top, bottom, WIDTH], gaps=gaps)
    assert record.depth_mm == 1520.0 and record.depth_dimension_ids == ("g2",)


def test_a_single_figure_printed_beside_another_rooms_name_is_not_this_rooms():
    names = [SourceRoomName("OFFICE", (130.0, 302.0, 150.0, 308.0), ("w:1",)),
             SourceRoomName("WC & SHOWER", (130.0, 160.0, 150.0, 170.0), ("w:2",))]
    [record] = run([ROOM], [WIDTH, DEPTH], names=names)
    assert record.status is EvidenceResolutionStatus.ABSTAINED and record.width_mm is None


def test_two_chains_with_different_values_conflict():
    other = h("w2", 100.0, 181.0, 330.0, value=1700.0)
    [record] = run([ROOM], [WIDTH, other, DEPTH])
    assert record.status is EvidenceResolutionStatus.CONFLICT


def test_two_chains_that_agree_are_one_value():
    again = h("w2", 100.0, 181.0, 330.0)
    [record] = run([ROOM], [WIDTH, again, DEPTH])
    assert record.status is EvidenceResolutionStatus.CANDIDATE and record.width_mm == 1620.0


def test_a_line_inside_the_room_is_not_one_of_its_chains():
    stray = h("s", 100.0, 181.0, 150.0, value=70.0)      # a wall face inside the room carrying a stray figure
    [record] = run([ROOM], [WIDTH, stray, DEPTH])
    assert record.status is EvidenceResolutionStatus.CANDIDATE and record.width_mm == 1620.0


def test_two_ticks_near_one_face_abstain():
    near = [h("a", 100.0, 181.0, 300.0), h("b", 98.5, 140.0, 300.0)]
    [record] = run([ROOM], [*near, DEPTH])
    assert record.width_mm is None and record.status is EvidenceResolutionStatus.ABSTAINED


def test_a_face_off_every_tick_abstains():
    [record] = run([ring("FREEZER", 105.2, 100.0, 181.0, 246.75)], [WIDTH, DEPTH])
    assert record.status is EvidenceResolutionStatus.ABSTAINED and record.width_mm is None


def test_rings_without_one_name_or_not_candidates_are_skipped():
    rings = [Ring(("A", "B"), (100.0, 100.0, 181.0, 246.75), 1.0),
             Ring(("A",), (100.0, 100.0, 181.0, 246.75), 1.0, EvidenceResolutionStatus.ABSTAINED)]
    assert run(rings, [WIDTH, DEPTH]) == ()


@pytest.mark.parametrize("shift", [(0.0, 0.0), (37.5, -12.25), (-200.0, 410.0)])
def test_moving_the_sheet_with_its_registration_changes_nothing_but_the_translation(shift):
    dx, dy = shift
    moved = [h("w", 100.0 + dx, 181.0 + dx, 300.0 + dy), v("d", 100.0 + dy, 246.75 + dy, 50.0 + dx)]
    [record] = run([ROOM], moved, translation=shift)
    assert (record.width_mm, record.depth_mm) == (1620.0, 2935.0)


def test_input_order_and_replay_do_not_change_records():
    pieces = [h("a", 100.0, 181.0, 300.0), h("b", 185.6, 266.6, 300.0), v("d", 100.0, 176.0, 50.0), WIDTH, DEPTH]
    gaps = [GapFigure("g1", 92.0, (181.5, 302.0, 185.0, 308.0))]
    rings = [ROOM, ring("AIRLOCK", 100.0, 100.0, 266.6, 176.0)]
    first = run(rings, pieces, gaps=gaps)
    for seed in range(5):
        shuffled = pieces[:]
        random.Random(seed).shuffle(shuffled)
        again = run(list(reversed(rings)), shuffled, gaps=gaps)
        assert [r.to_dict() for r in again] == [r.to_dict() for r in first]


def test_inputs_are_not_mutated():
    dims = [WIDTH, DEPTH]
    before = list(dims)
    run([ROOM], dims)
    assert dims == before


# ---- names printed on the chain itself ---------------------------------------------------------------------------
def test_a_room_takes_the_figure_printed_beside_its_own_name_and_shares_an_unnamed_depth_with_its_twins():
    dims = [h("w1", 100.0, 181.0, 300.0), h("w2", 185.6, 266.6, 300.0), v("d", 100.0, 246.75, 50.0)]
    names = [SourceRoomName("WC & SHOWER", (130.0, 302.0, 150.0, 308.0), ("c1",)),
             SourceRoomName("WC & SHOWER", (215.0, 302.0, 235.0, 308.0), ("c2",)),
             SourceRoomName("WC & SHOWER", (135.0, 160.0, 145.0, 180.0), ("p1",)),
             SourceRoomName("WC & SHOWER", (220.0, 160.0, 230.0, 180.0), ("p2",))]
    records = measure_rooms(names, dims, page_id="2", page_index=1, source_sha256="a" * 64)
    assert [(r.width_mm, r.depth_mm) for r in records] == [(1620.0, 2935.0), (1620.0, 2935.0)]


def test_an_unnamed_figure_across_rooms_of_different_names_is_not_bound():
    dims = [h("w1", 100.0, 181.0, 300.0), h("w2", 185.6, 266.6, 300.0), v("d", 100.0, 246.75, 50.0)]
    names = [SourceRoomName("WC & SHOWER", (130.0, 302.0, 150.0, 308.0), ("c1",)),
             SourceRoomName("WC & SHOWER", (135.0, 160.0, 145.0, 180.0), ("p1",)),
             SourceRoomName("LAUNDRY", (220.0, 160.0, 230.0, 180.0), ("p2",))]
    records = {r.room_name: r for r in measure_rooms(names, dims, page_id="2", page_index=1, source_sha256="a" * 64)}
    assert records["WC & SHOWER"].depth_mm is None
