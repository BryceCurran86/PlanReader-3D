"""CL03: the scale in use must agree with at least three drawn dimension chains."""
import pytest

from pb_residential_scale_chains import check_scale_against_chains, reconcile_sub_chains
from pb_unified_building_takeoff import build_discrepancy_review_checklist

MM = 35.2778


def plan(rows, columns=(), scale=MM):
    """Chains of printed sizes drawn at ``scale`` with a witness line at every tick."""
    lines, tokens = [], []

    def line(a, b):
        lines.append({"items": [("l", a, b)]})
    for n, values in enumerate(rows):
        y, x = 40.0 + 30 * n, 50.0
        line((x, y), (x + sum(values) / scale, y))
        line((x, y - 5), (x, y + 5))
        for v in values:
            end = x + v / scale
            line((end, y - 5), (end, y + 5))
            m = (x + end) / 2
            tokens.append((str(v), (m - 9, y - 9, m + 9, y - 2)))
            x = end
    for n, values in enumerate(columns):
        x, y = 600.0 + 30 * n, 300.0
        line((x, y), (x, y + sum(values) / scale))
        line((x - 5, y), (x + 5, y))
        for v in values:
            end = y + v / scale
            line((x - 5, end), (x + 5, end))
            m = (y + end) / 2
            tokens.append((str(v), (x - 9, m - 9, x - 2, m + 9)))
            y = end
    return tokens, lines


ROWS, COLUMNS = [(2400, 3600, 1800), (4200, 3600), (7800,)], [(3000, 2700), (5700,)]


def test_agreeing_chains_verify_the_scale():
    r = check_scale_against_chains(*plan(ROWS, COLUMNS), MM)
    assert r["status"] == "VERIFIED" and r["agreeing_chains"] == {"h": 3, "v": 2}
    assert r["agreeing_intervals"] == r["intervals_measured"] == 9
    assert abs(r["relative_error"]) < 0.001


@pytest.mark.parametrize("error", [0.01, -0.03, 1.0])
def test_wrong_scale_is_contradicted(error):
    r = check_scale_against_chains(*plan(ROWS, COLUMNS), MM * (1 + error))
    assert r["status"] == "MISMATCH"
    assert r["chains_scale_mm_per_pt"] == pytest.approx(MM, rel=0.001)


def test_one_direction_or_two_chains_are_not_enough():
    assert check_scale_against_chains(*plan(ROWS), MM)["status"] == "UNVERIFIED"
    assert check_scale_against_chains(*plan(ROWS[:1], COLUMNS[:1]), MM)["status"] == "UNVERIFIED"


def test_loose_numbers_prove_nothing():
    tokens, lines = plan(ROWS, COLUMNS)
    loose = [(t, (x0, y0 + 200, x1, y1 + 200)) for t, (x0, y0, x1, y1) in tokens[:3]]
    assert check_scale_against_chains(loose, lines[:4], MM)["status"] == "UNAVAILABLE"


@pytest.mark.parametrize("status, category", [
    ("MISMATCH", "scale_contradicted_by_dimension_chains"), ("UNAVAILABLE", "scale_rests_on_printed_scale_only"),
    ("UNVERIFIED", "scale_not_verified_against_dimension_chains")])
def test_unproven_scale_is_listed_and_blocks_sign_off(status, category):
    out = build_discrepancy_review_checklist({"scale_chain_check": {"status": status}})
    assert [i["category"] for i in out["items"]] == [category] and out["signoff_ready"] is False


def test_verified_scale_is_not_called_unverified_when_outside_walls_differ():
    out = build_discrepancy_review_checklist({"scale_chain_check": {"status": "VERIFIED"}, "scale_cross_check": {
        "status": "UNVERIFIED", "axes": {"width": {"verified": False}}}})
    assert [i["category"] for i in out["items"]] == ["outside_walls_differ_from_printed_overalls"]


def chain_sums(rows, drop=(), reprint=None):
    tokens, lines = plan(rows)
    tokens = [((reprint or {}).get(t, t), b) for t, b in tokens if t not in drop]
    return reconcile_sub_chains(tokens, lines, MM)


WALLED = [(90, 3600, 70, 2400, 90), (6250,)]


def test_run_with_wall_thicknesses_adds_up_to_its_overall():
    r = chain_sums(WALLED)
    assert r["status"] == "RECONCILED" and (r["closed_count"], r["open_count"], r["gap_count"]) == (1, 0, 0)
    assert r["closed"][0]["sizes_mm"] == [90, 3600, 70, 2400, 90]


def test_misprinted_size_is_reported_with_its_difference():
    r = chain_sums(WALLED, reprint={"2400": "2420"})
    assert r["status"] == "DISAGREES" and r["open"][0]["difference_mm"] == 20
    out = build_discrepancy_review_checklist({"dimension_chain_sums": r})
    assert [i["category"] for i in out["items"]] == ["dimensions_do_not_add_up"] and out["signoff_ready"] is False


def test_unprinted_part_is_a_gap_and_never_filled_from_the_drawing():
    r = chain_sums(WALLED, drop=("70",))
    assert (r["closed_count"], r["open_count"], r["gap_count"]) == (0, 0, 1)
    assert abs(r["gaps"][0]["unprinted_mm"] - 70) <= 2 and 70 not in r["gaps"][0]["sizes_mm"]
    assert "dimension_runs_with_an_unread_part" in {
        i["category"] for i in build_discrepancy_review_checklist({"dimension_chain_sums": r})["items"]}


def test_run_that_starts_at_a_thicker_wall_is_not_called_wrong():
    # 100 + 3590 + 90 and 90 + 3600 + 90 are both 3780: the rooms differ by the wall, not by an error
    tokens, lines = plan([(90, 3600, 90), (100, 1900, 70, 1620, 90)])
    r = reconcile_sub_chains(tokens, lines, MM)
    assert r["open_count"] == 0
