"""One printed size, one drawn gap: repeats and borrowed sizes are named, and only the opt-in withdraws an area."""
from dataclasses import replace
from itertools import permutations

import pytest

from pb_opening_label_aperture_reconciliation import (
    CONTESTED, MEASURED, NO_PRINTED_SIZE, NO_SCALE, OTHER_GAP, REPEAT, SIZE_UNCONFIRMED,
    OpeningGap, PrintedLabel, apply_opening_reconciliation, reconcile_opening_gaps,
)

S = 35.277778                                    # mm per point at 1:100


def gap(name, x, mm, figures=(), *, label=None, y=0.0, depth=2.5, kind="window", area=None, scale=S):
    span = mm / scale
    if figures and area is None:
        area = figures[0] * figures[1] / 1e6 if len(figures) == 2 else None
    return OpeningGap(name, "page", (x, x + span), (x, y, x + span, y + depth),
                      (label or name,) if figures else (), tuple(map(float, figures)), name if figures else "", kind, area)


SHEET = [gap("a", 0, 1810, (1200, 1810)), gap("b", 100, 2410, (1800, 2410)), gap("c", 200, 910, (1800, 910)),
         gap("d", 300, 1510, (600, 1510))]


def answer(extra, sheet=SHEET):
    result = reconcile_opening_gaps([*sheet, *extra])
    return {d.opening_id: d for d in result.dispositions}


def test_scale_width_and_height_come_from_the_printed_sizes_alone():
    result = reconcile_opening_gaps(SHEET)
    assert result.scales[0].mm_per_point == pytest.approx(S, rel=1e-3)
    assert {d.opening_id: (d.disposition, d.width_mm, d.height_mm) for d in result.dispositions} == {
        "a": (MEASURED, 1810, 1200), "b": (MEASURED, 2410, 1800), "c": (MEASURED, 910, 1800), "d": (MEASURED, 1510, 600)}
    assert not any(d.withdraw_area for d in result.dispositions)


def test_inner_frame_line_is_a_repeat_and_a_sliver_borrows_the_size():
    got = answer([gap("a_inner", 0.8, 1750, (1200, 1810), label="a", y=1.0), gap("a_sliver", 60, 10, (1200, 1810), label="a")])
    assert (got["a"].disposition, got["a_inner"].disposition, got["a_sliver"].disposition) == (MEASURED, REPEAT, OTHER_GAP)
    assert [got[k].withdraw_area for k in ("a", "a_inner", "a_sliver")] == [False, True, True]
    assert got["a_inner"].measured_by == got["a_sliver"].measured_by == "a"


def test_an_area_is_kept_when_the_fitting_record_has_none():
    got = answer([replace(gap("e", 400, 1210, (600, 1210)), published_area_m2=None),
                  gap("e_other", 500, 300, (600, 1210), label="e")])
    assert got["e_other"].disposition == OTHER_GAP and not got["e_other"].withdraw_area


def test_two_separate_gaps_that_both_fit_are_contested_and_nothing_is_withdrawn():
    got = answer([gap("a_twin", 600, 1810, (1200, 1810), label="a")])
    assert {got["a"].disposition, got["a_twin"].disposition} == {CONTESTED}
    assert not got["a"].withdraw_area and not got["a_twin"].withdraw_area


def test_two_labels_on_one_gap_are_contested():
    assert answer([gap("rival", 0, 1810, (900, 1810))])["a"].disposition == CONTESTED


def test_a_size_found_in_no_gap_is_kept_and_said_so():
    got = answer([gap("far", 700, 400, (1200, 3010))])["far"]
    assert got.disposition == SIZE_UNCONFIRMED and not got.withdraw_area
    assert (got.width_mm, got.height_mm) == (3010, 1200)                # the sheet's own proven order, not the gap


def test_no_printed_size():
    assert answer([gap("bare", 800, 900)])["bare"].disposition == NO_PRINTED_SIZE


def test_both_figures_fit_only_the_sheet_order_decides():
    near = gap("near", 900, 2130, (2100, 2150))
    got = answer([near])["near"]
    assert (got.width_mm, got.height_mm) == (2150, 2100)
    mixed = [*SHEET[:3], gap("d", 300, 600, (600, 1510))]               # one label prints its width first
    got = answer([near], mixed)["near"]
    assert got.disposition == MEASURED and got.width_mm is None and got.height_mm is None


def test_without_enough_agreeing_sizes_there_is_no_scale():
    assert {d.disposition for d in reconcile_opening_gaps(SHEET[:2]).dispositions} == {NO_SCALE}


def test_two_rival_scales_mean_no_scale():
    rival = [replace(gap(n, x, mm, f, scale=S * 1.7), scope_key="page") for n, x, mm, f in (
        ("e", 1000, 1330, (700, 1330)), ("f", 1100, 2650, (750, 2650)), ("g", 1200, 1990, (810, 1990)))]
    result = reconcile_opening_gaps([*SHEET, *rival])
    assert result.scales[0].mm_per_point is None and {d.disposition for d in result.dispositions} == {NO_SCALE}


def test_order_position_and_drawing_scale_do_not_matter():
    rows = [*SHEET, gap("a_inner", 0.8, 1750, (1200, 1810), label="a", y=1.0)]
    base = reconcile_opening_gaps(rows)
    for order in list(permutations(rows))[::17]:
        assert reconcile_opening_gaps(order) == base
    facts = [(d.opening_id, d.disposition, d.width_mm, d.height_mm, d.withdraw_area) for d in base.dispositions]

    def moved(g, k, dx, turn):
        x0, y0, x1, y1 = (v * k for v in g.box)
        box = (y0 + dx, x0 + dx, y1 + dx, x1 + dx) if turn else (x0 + dx, y0 + dx, x1 + dx, y1 + dx)
        return replace(g, along=tuple(v * k + dx for v in g.along), box=box)

    for k, dx, turn in ((1, 50, False), (2, 0, False), (0.5, 9, True), (1, 0, True)):
        other = reconcile_opening_gaps([moved(g, k, dx, turn) for g in rows])
        assert [(d.opening_id, d.disposition, d.width_mm, d.height_mm, d.withdraw_area) for d in other.dispositions] == facts


def test_unrelated_pages_do_not_influence_each_other():
    other = [replace(gap(f"z{i}", i * 90, 700 + i * 130, (900 + i, 700 + i * 130), scale=S / 2), scope_key="page-2") for i in range(4)]
    both = reconcile_opening_gaps([*SHEET, *other])
    assert [d for d in both.dispositions if d.opening_id in "abcd"] == list(reconcile_opening_gaps(SHEET).dispositions)


def test_printed_labels_are_matched_by_their_own_words():
    labels = [PrintedLabel("page", ("a",), "1,200 - 1,810 asw", "window"), PrintedLabel("page", ("cs", "missing"), "720 cs", "door")]
    report = reconcile_opening_gaps(SHEET, labels).to_dict()
    assert report["printed_labels"] == {"door": {"printed": 1, "measured_at_one_gap": 0},
                                        "window": {"printed": 1, "measured_at_one_gap": 1}}
    assert [l["text"] for l in report["unmeasured_printed_labels"]] == ["720 cs"]


@pytest.mark.parametrize("bad", [[SHEET[0], SHEET[0]], [replace(SHEET[0], along=(5, 5))], [replace(SHEET[0], figures_mm=(-1.0,))]])
def test_bad_input_is_refused(bad):
    with pytest.raises(ValueError):
        reconcile_opening_gaps(bad)


def test_apply_needs_this_modules_own_result():
    with pytest.raises(TypeError):
        apply_opening_reconciliation(object(), {"dispositions": []})


def test_handoff_default_is_off_and_modes_are_checked(tmp_path):
    import inspect

    from tools import run_source_closed_project_handoff as handoff

    entry = handoff.generate_project_handoff
    assert inspect.signature(entry).parameters["opening_reconciliation"].default == "off"
    pdf = tmp_path / "a.pdf"
    pdf.write_bytes(b"%PDF-1.4")
    with pytest.raises(ValueError):
        entry(pdf_path=pdf, project_id="p", workspace_id=1, output_dir=tmp_path / "o", opening_reconciliation="always")


def test_apply_without_dimensions_only_withdraws_and_never_mutates():
    from dataclasses import dataclass
    from types import SimpleNamespace as N

    @dataclass(frozen=True)
    class Claim:
        canonical_openings: tuple
        opening_quantity_evidence: tuple
        opening_count_quantity_evidence: tuple = ()
        opening_dimension_quantity_evidence: tuple = ()

    rows = [*SHEET, gap("a_inner", 0.8, 1750, (1200, 1810), label="a", y=1.0)]
    openings = tuple(N(canonical_opening_id=g.opening_id, snapshot_id="s") for g in rows)
    areas = tuple(N(input_entity_ids=(g.opening_id,), abstained=False) for g in rows)
    claim = Claim(openings, areas)
    applied = apply_opening_reconciliation(claim, reconcile_opening_gaps(rows), publish_dimensions=False)
    assert applied.canonical_openings is openings and claim.opening_quantity_evidence is areas
    assert applied.opening_quantity_evidence == areas[:4] and applied.opening_dimension_quantity_evidence == ()
    counted = replace(claim, opening_count_quantity_evidence=(N(),))     # an existing count keeps its own openings
    assert apply_opening_reconciliation(counted, reconcile_opening_gaps(rows), publish_dimensions=False) is counted
