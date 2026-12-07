"""Fixture-cell diagnostics never change the room regions; only positive evidence could, and none is read here.

Pins MAX's P0 order for ``derive_structural_room_regions``: every region is retained absent a positive
fixture witness; the shape test (thin divider, shallow cell, one named host) grants no removal or merge
authority; a cell whose thin contact is not a named room, or whose host is not unique, is not even a
candidate. Two drafting placements are covered (upright and a rotated, scaled sheet in the main module).
"""
from __future__ import annotations

import pytest

import pb_structural_room_region_shadow as rooms
from test_structural_room_region_shadow import _fixture_build, _label


def _geometry(report):
    return sorted((r.region_id, r.polygon, r.hole_count, r.area_pt2, r.boundary_primitive_ids) for r in report.regions)


def test_a_fixture_candidate_leaves_every_region_polygon_byte_identical():
    flagged = _fixture_build()
    unread = _fixture_build(labels=[])           # without printed names the fixture test never runs
    assert len(flagged.fixture_cell_candidates) == 1 and unread.fixture_cell_candidates == ()
    assert _geometry(flagged) == _geometry(unread)
    assert sum(r.area_pt2 for r in flagged.regions) == pytest.approx(sum(r.area_pt2 for r in unread.regions))


@pytest.mark.parametrize("stall_kw", [{}, {"w": 12.0, "h": 30.0}, {"w": 30.0, "h": 40.0}, {"thick": 0.2}])
def test_shape_alone_never_authorizes_removal(stall_kw):
    report = _fixture_build(stall_kw=stall_kw)
    unread = _fixture_build(stall_kw=stall_kw, labels=[])
    assert report.fixture_removal_authorized is False
    # identical regions with or without the fixture test (a tiny cell may be dropped by the area floor in BOTH)
    assert _geometry(report) == _geometry(unread)
    assert report.discarded_fragment_count == unread.discarded_fragment_count
    listed = {r.region_id for r in report.regions}
    assert all(cell in listed and host in listed for cell, host in report.fixture_cell_candidates)


def test_a_cell_whose_thin_neighbour_is_unnamed_is_not_a_candidate():
    # only the far room is named: the cell's thin-divider neighbour has no printed name of its own
    report = _fixture_build(labels=[_label("l2", "BED", 300, 195, 340, 205)])
    assert len(report.regions) == 3 and report.fixture_cell_candidates == ()
    assert report.fixture_removal_authorized is False


def test_the_candidate_names_its_host_by_the_hosts_own_label_not_by_position():
    swapped = _fixture_build(labels=[_label("l1", "ENS", 180, 245, 220, 255), _label("l2", "BED", 300, 195, 340, 205)])
    (cell, host), = swapped.fixture_cell_candidates
    host_region = next(r for r in swapped.regions if r.region_id == host)
    assert [lab.text for lab in host_region.labels] == ["ENS"]
    assert cell != host and not next(r for r in swapped.regions if r.region_id == cell).labels


def test_contact_and_depth_bounds_are_the_documented_constants():
    # guard against silently loosening the diagnostic: a looser bound would widen candidates on real sheets
    assert rooms.FIXTURE_SEPARATION_FRACTION == 0.35
    assert rooms.FIXTURE_MIN_CONTACT_FRACTION == 0.10
    assert rooms.FIXTURE_MAX_INRADIUS_IN_WALLS == 5.0


# --- MAX 7457211134: a fixture witness that conflicts with structural-face ownership never removes the region ----------

from dataclasses import replace                                               # noqa: E402

from pb_structural_room_region_shadow import derive_structural_room_regions   # noqa: E402
from pb_structural_wall_ink_shadow import classify_structural_wall_ink        # noqa: E402
from test_structural_room_region_shadow import GREY, PAGE, T, _stall, augmented, partition, seg, shell  # noqa: E402

SCALE = 1.7


def _turn(s):
    out = dict(s)
    out["x1"], out["y1"] = -s["y1"] * SCALE + 900.0, s["x1"] * SCALE
    out["x2"], out["y2"] = -s["y2"] * SCALE + 900.0, s["x2"] * SCALE
    out["width"] = s["width"] * SCALE
    return out


def _turn_label(lab):
    x0, y0, x1, y1 = lab.bbox
    xs, ys = (-y0 * SCALE + 900.0, -y1 * SCALE + 900.0), (x0 * SCALE, x1 * SCALE)
    return replace(lab, bbox=(min(xs), min(ys), max(xs), max(ys)))


def _witness_ink():
    """Fixture-symbol ink inside the cell: a thin grey bench outline and pan, never wall ink."""
    x0, y0 = 100.0 + T + 4.0, 100.0 + T + 6.0
    return [seg("fx.1", x0, y0, x0 + 12, y0, width=0.18, stroke=GREY), seg("fx.2", x0 + 12, y0, x0 + 12, y0 + 30, width=0.18, stroke=GREY),
            seg("fx.3", x0 + 12, y0 + 30, x0, y0 + 30, width=0.18, stroke=GREY), seg("fx.4", x0, y0 + 30, x0, y0, width=0.18, stroke=GREY)]


def _structural_cell(style, *, witness_ink=False, witness_label=None, trust="not_supplied"):
    """A shallow cell bounded by full-thickness structural wall strips (W4-ownable faces), next to a named BATH."""
    segments = shell() + partition()
    stall, ids = _stall(thick=T)                                              # structural thickness, not glass
    segments += stall + (_witness_ink() if witness_ink else [])
    labels = [_label("l1", "BATH", 180, 245, 220, 255), _label("l2", "BED", 300, 195, 340, 205)]
    if witness_label:
        labels.append(_label("fx", witness_label, 106, 120, 116, 126, trust=trust))
    page = PAGE
    if style == "turned":
        segments, labels, page = [_turn(s) for s in segments], [_turn_label(lab) for lab in labels], (1200.0, 900.0)
    ink = augmented(classify_structural_wall_ink(segments, page_width=page[0], page_height=page[1]), ids)
    return derive_structural_room_regions(segments, ink, None, labels=labels), set(ids)


STYLES = [pytest.param("upright", id="upright"), pytest.param("turned", id="turned-scaled")]


@pytest.mark.parametrize("style", STYLES)
@pytest.mark.parametrize("witness", [
    dict(witness_ink=True),                                                    # fixture symbol ink in the cell
    dict(witness_label="SHR"),                                                 # a fixture term printed in the cell
    dict(witness_label="ROBE", trust="verified"),                              # even a trusted fixture term
    dict(witness_ink=True, witness_label="BENCH"),
])
def test_a_fixture_witness_against_structural_faces_keeps_the_region(style, witness):
    base, stall_ids = _structural_cell(style)
    report, _ = _structural_cell(style, **witness)
    assert report.fixture_removal_authorized is False
    assert len(report.regions) == len(base.regions) == 3
    assert sorted(round(r.area_pt2, 6) for r in report.regions) == sorted(round(r.area_pt2, 6) for r in base.regions)
    cell = min(report.regions, key=lambda r: r.area_pt2)
    assert stall_ids & set(cell.boundary_primitive_ids)                      # the cell is owned by the structural strips
    assert cell.polygon == min(base.regions, key=lambda r: r.area_pt2).polygon
    # the witness may name the cell but never hands it to, or merges it into, the BATH
    bath = next(r for r in report.regions if any(lab.text == "BATH" for lab in r.labels))
    assert bath.region_id != cell.region_id and all(lab.text != "BATH" for lab in cell.labels)
    assert all(cell_id in {r.region_id for r in report.regions} for cell_id, _host in report.fixture_cell_candidates)
