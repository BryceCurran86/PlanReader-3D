"""Two windows in one piece of wall, one over the other: the plan can show only one, the elevation shows both."""
from shapely.geometry import Polygon

from pb_residential_opening_rules import build_opening_completeness_audit
from pb_residential_stacked_windows import further_windows, stacked_windows

MM = 35.0
RING = Polygon([(0, 0), (400, 0), (400, 300), (0, 300)])
W = 2100 / MM


def _op(oid, x0, width_mm, kind="window", **more):
    return {"opening_id": oid, "opening_category": kind, "bounds_pdf_pts": [x0, 298, x0 + width_mm / MM, 302], **more}


def _frame(x0, width_mm, sill_mm, high_mm, floor=700.0, move=50.0):
    return (x0 + move, floor - (sill_mm + high_mm) / MM, x0 + move + width_mm / MM, floor - sill_mm / MM)


def _plan(*ops):
    return [{"page_index": 2, "mm_per_pt": MM, "ring": RING, "openings": list(ops)}]


def _sheet(*frames, named=True):
    return [{"page_index": 5, "named": named, "frames": list(frames), "tokens": ()}]


def _wall(*extra):
    return _plan(_op("w", 100, 2100), _op("d", 250, 900, "door")), _sheet(_frame(100, 2100, 1500, 600), _frame(250, 900, 0, 2100), *extra)


def test_the_lower_window_is_found_at_its_own_height():
    plan, sheet = _wall(_frame(100, 2100, 600, 600))
    (low,) = stacked_windows(plan, sheet, {(2, "w"): 600.0})[(2, "w")]
    assert low["below"] and low["height_mm"] == 600.0 and abs(low["sill_height_mm"] - 600.0) < 1 and abs(low["lower_by_mm"] - 900.0) < 1


def test_one_window_stays_one():
    plan, sheet = _wall()
    assert stacked_windows(plan, sheet, {(2, "w"): 600.0}) == {}


def test_panes_with_only_a_bar_between_are_one_window():
    plan, sheet = _wall(_frame(100, 2100, 850, 600))              # 50 mm between
    assert stacked_windows(plan, sheet, {(2, "w"): 600.0}) == {}


def test_the_window_of_another_storey_is_not_taken():
    plan, sheet = _wall(_frame(100, 2100, 3900, 600))
    assert stacked_windows(plan, sheet, {(2, "w"): 600.0}) == {}


def test_a_wall_that_fits_two_elevations_settles_nothing():
    plan, sheet = _wall(_frame(100, 2100, 600, 600))
    assert stacked_windows(plan, [*sheet, dict(sheet[0], page_index=6)], {(2, "w"): 600.0}) == {}


def test_a_printed_size_neither_frame_has_settles_nothing():
    plan, sheet = _wall(_frame(100, 2100, 600, 600))
    assert stacked_windows(plan, sheet, {(2, "w"): 1200.0}) == {}


def test_the_only_window_of_its_size_needs_no_neighbour():
    plan, frames = _plan(_op("w", 100, 2100), _op("x", 250, 1200)), [_frame(300, 2100, 1500, 600), _frame(300, 2100, 600, 600)]
    (low,) = stacked_windows(plan, _sheet(*frames), {(2, "w"): 600.0})[(2, "w")]
    assert low["below"] and low["sill_height_mm"] is None and abs(low["lower_by_mm"] - 900.0) < 1
    twin = _plan(_op("w", 100, 2100), _op("x", 250, 2100))
    assert stacked_windows(twin, _sheet(*frames), {(2, "w"): 600.0}) == {}
    assert stacked_windows(plan, _sheet(*frames, named=False), {(2, "w"): 600.0}) == {}


def test_it_is_counted_with_its_own_sill_and_the_plan_does_not_drop_it_as_a_double():
    op = _op("w", 100, 2100, height_mm=600.0)
    rows = {o["opening_id"]: o for o in build_opening_completeness_audit([op], mm_per_pt=MM)["openings"]}
    over = {"w": [{"below": True, "height_mm": 600.0, "lower_by_mm": 900.0, "sill_height_mm": None, "height_page_index": 3, "height_frame_pdf_pts": [0, 0, 1, 1]}]}
    (low,) = further_windows([op], rows, over, head_mm=2100.0)
    assert (low["opening_id"], low["sill_height_mm"], low["head_height_mm"], low["stacked_with"]) == ("w-under", 600.0, 1200.0, "w")
    audit = build_opening_completeness_audit([op, low], mm_per_pt=MM)
    assert audit["counts_by_category"] == {"window": 2} and audit["duplicate_suppressed_count"] == 0
    assert [o["opening_area_m2"] for o in audit["openings"]] == [1.26, 1.26] and audit["openings"][1]["sill_height_mm"] == 600.0
    again = build_opening_completeness_audit([op, dict(op, opening_id="copy")], mm_per_pt=MM)
    assert again["duplicate_suppressed_count"] == 1
