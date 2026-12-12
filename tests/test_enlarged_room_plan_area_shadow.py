"""Shadow: room areas from an enlarged room plan's own figured width and depth."""
from __future__ import annotations

import copy
import random
from dataclasses import dataclass

import pytest

from pb_enlarged_room_plan_area_shadow import (
    LINK_NAME_ABSENT,
    LINK_NAME_NOT_UNIQUE,
    LINK_UNIQUE_NAME,
    REASON_MANY_PAIRS,
    REASON_MEASURED,
    REASON_NO_PAIR,
    link_to_general_plan,
    measure_enlarged_plans,
    measure_named_rings,
)
from pb_layered_ring_room_label_binding_shadow import bind_ring_room_names, source_room_names
from pb_migration_contracts import EvidenceResolutionStatus as S

SCALE = 8.8  # mm per point on the synthetic enlarged sheet (about 1:25)


@dataclass(frozen=True)
class Ring:
    record_id: str
    polygon_pdf_pts: tuple
    area_pt2: float
    bbox_pdf_pts: tuple
    status: S = S.CANDIDATE
    bounding_closure_ids: tuple = ()
    interior_hole_rings_pdf_pts: tuple = ()


@dataclass(frozen=True)
class Dim:
    dimension_id: str
    orientation: str
    value_mm: float
    endpoints_pt: tuple


def rect_ring(name, x0, y0, x1, y1):
    pts = ((x0, y0), (x1, y0), (x1, y1), (x0, y1))
    return Ring(name, pts, (x1 - x0) * (y1 - y0), (x0, y0, x1, y1))


def l_ring(name, x0, y0, x1, y1, notch):
    pts = ((x0, y0), (x1, y0), (x1, y1 - notch), (x1 - notch, y1 - notch), (x1 - notch, y1), (x0, y1))
    from shapely.geometry import Polygon
    return Ring(name, pts, Polygon(pts).area, (x0, y0, x1, y1))


def hdim(name, x0, x1, y, mm=None):
    return Dim(name, "horizontal", mm if mm is not None else round((x1 - x0) * SCALE), ((x0, y), (x1, y)))


def vdim(name, y0, y1, x, mm=None):
    return Dim(name, "vertical", mm if mm is not None else round((y1 - y0) * SCALE), ((x, y0), (x, y1)))


def words(*rows):
    out = []
    for block, (text, x, y) in enumerate(rows):
        for n, part in enumerate(text.split()):
            out.append((x + 12 * n, y, x + 12 * n + 10, y + 5, part, block, 0, n))
    return out


def sheet():
    rings = [rect_ring("laundry", 100, 100, 400, 200), l_ring("pwd", 500, 100, 700, 400, 40),
             rect_ring("store", 800, 100, 900, 200)]
    dims = [hdim("h-laundry", 100, 400, 90), vdim("v-laundry", 100, 200, 90),
            hdim("h-pwd", 500, 700, 90), vdim("v-pwd", 100, 400, 490)]
    text = words(("LAUNDRY", 200, 150), ("PWD", 550, 200), ("DRY STORE", 820, 150))
    return rings, dims, text


def measure(rings, dims, text, page_index=24):
    bindings = bind_ring_room_names(rings, source_room_names(text), source_sha256="sha", page_index=page_index)
    return measure_named_rings(rings, bindings, dims, page_id=str(page_index + 1), page_index=page_index,
                               source_sha256="sha")


def by_name(records):
    return {r.room_name: r for r in records}


def test_a_rectangle_is_width_times_depth_and_a_notched_room_is_its_own_polygon():
    got = by_name(measure(*sheet()))
    laundry, pwd, store = got["LAUNDRY"], got["PWD"], got["DRY STORE"]
    assert (laundry.status, laundry.reason_code, laundry.rectangle) == (S.CANDIDATE, REASON_MEASURED, True)
    assert laundry.area_m2 == pytest.approx(2640 * 880 / 1e6)
    assert (pwd.status, pwd.rectangle) == (S.CANDIDATE, False)
    assert pwd.area_m2 == pytest.approx((200 * 300 - 40 * 40) * SCALE * SCALE / 1e6, rel=1e-6)
    assert (store.status, store.reason_code, store.area_m2) == (S.ABSTAINED, REASON_NO_PAIR, None)
    for record in got.values():
        assert record.diagnostic_only and not record.takeoff_eligible and not record.commercial_projection_allowed


def test_a_dimension_that_does_not_reach_the_room_faces_measures_nothing():
    rings, dims, text = sheet()
    dims = [hdim("h-short", 120, 400, 90), vdim("v-laundry", 100, 200, 90)]
    assert by_name(measure(rings, dims, text))["LAUNDRY"].reason_code == REASON_NO_PAIR


def test_two_different_figured_pairs_for_one_room_conflict():
    rings, dims, text = sheet()
    dims = dims + [hdim("h-laundry-2", 100, 400, 60, mm=2600)]
    assert by_name(measure(rings, dims, text))["LAUNDRY"].status is S.CONFLICT
    assert by_name(measure(rings, dims, text))["LAUNDRY"].reason_code == REASON_MANY_PAIRS


def test_the_same_figure_printed_twice_is_one_pair():
    rings, dims, text = sheet()
    dims = dims + [hdim("h-laundry-copy", 100, 400, 60)]
    assert by_name(measure(rings, dims, text))["LAUNDRY"].reason_code == REASON_MEASURED


def test_a_pair_whose_two_figures_imply_different_scales_is_refused():
    rings, dims, text = sheet()
    dims = [hdim("h-laundry", 100, 400, 90), vdim("v-laundry", 100, 200, 90, mm=2000)]
    assert by_name(measure(rings, dims, text))["LAUNDRY"].reason_code == REASON_NO_PAIR


def test_an_unnamed_or_ambiguous_ring_is_not_measured():
    rings, dims, _ = sheet()
    text = words(("LAUNDRY", 200, 150), ("OFFICE", 300, 150))
    assert "LAUNDRY" not in by_name(measure(rings, dims, text))


def test_input_order_does_not_change_the_records():
    rings, dims, text = sheet()
    base = [r.to_dict() for r in measure(rings, dims, text)]
    for seed in (1, 2, 3):
        r, d, t = list(rings), list(dims), list(text)
        for items in (r, d, t):
            random.Random(seed).shuffle(items)
        assert [x.to_dict() for x in measure(r, d, t)] == base


def test_moving_the_whole_sheet_keeps_the_same_areas():
    rings, dims, text = sheet()
    dx, dy = 333.0, -77.0
    moved_rings = [Ring(r.record_id, tuple((x + dx, y + dy) for x, y in r.polygon_pdf_pts), r.area_pt2,
                        (r.bbox_pdf_pts[0] + dx, r.bbox_pdf_pts[1] + dy, r.bbox_pdf_pts[2] + dx, r.bbox_pdf_pts[3] + dy))
                   for r in rings]
    moved_dims = [Dim(d.dimension_id, d.orientation, d.value_mm,
                      tuple((x + dx, y + dy) for x, y in d.endpoints_pt)) for d in dims]
    moved_text = [(w[0] + dx, w[1] + dy, w[2] + dx, w[3] + dy, *w[4:]) for w in text]
    base = {k: v.area_m2 for k, v in by_name(measure(rings, dims, text)).items()}
    assert {k: v.area_m2 for k, v in by_name(measure(moved_rings, moved_dims, moved_text)).items()} == base


def test_replay_is_identical_and_inputs_are_not_changed():
    rings, dims, text = sheet()
    before = copy.deepcopy((rings, dims, text))
    first = [r.to_dict() for r in measure(rings, dims, text)]
    assert (rings, dims, text) == before
    assert first == [r.to_dict() for r in measure(rings, dims, text)]


def test_links_to_the_general_plan_only_through_a_name_unique_on_both_sheets():
    records = measure(*sheet())
    general_rings = [rect_ring("g-laundry", 0, 0, 50, 20), rect_ring("g-pwd-a", 60, 0, 90, 40),
                     rect_ring("g-pwd-b", 100, 0, 130, 40)]
    general_text = words(("LAUNDRY", 20, 10), ("PWD", 70, 20), ("PWD", 110, 20))
    general = bind_ring_room_names(general_rings, source_room_names(general_text), source_sha256="sha", page_index=6)
    linked = by_name(link_to_general_plan(records, general))
    assert (linked["LAUNDRY"].general_plan_link, linked["LAUNDRY"].general_plan_ring_record_id) == (
        LINK_UNIQUE_NAME, "g-laundry")
    assert linked["PWD"].general_plan_link == LINK_NAME_NOT_UNIQUE
    assert linked["DRY STORE"].general_plan_link == LINK_NAME_ABSENT


def test_bytes_that_do_not_match_the_declared_hash_are_refused():
    assert measure_enlarged_plans(b"%PDF-1.4", source_sha256="0" * 64, enlarged_page_indices=(0,),
                                  general_page_index=0) == ()
