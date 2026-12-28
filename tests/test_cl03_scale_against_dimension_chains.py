"""CL03: the scale in use must agree with at least three drawn dimension chains."""
import pytest

from pb_residential_scale_chains import check_scale_against_chains, reconcile_sub_chains, scale_from_chains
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


def competing_plans(other_scale):
    rows = [(2400, 3600, 1800)] * 3
    columns = [(3000, 2700)] * 2
    first_tokens, first_lines = plan(rows, columns, MM)
    second_tokens, second_lines = plan(rows, columns, other_scale)
    second_tokens = [(value, (x0 + 1500, y0 + 1500, x1 + 1500, y1 + 1500))
                     for value, (x0, y0, x1, y1) in second_tokens]
    second_lines = [{"items": [("l", (a[0] + 1500, a[1] + 1500),
                                  (b[0] + 1500, b[1] + 1500))]}
                    for line in second_lines for _, a, b in line["items"]]
    return first_tokens, second_tokens, first_lines + second_lines


@pytest.mark.parametrize("other_scale", [MM * 1.5, MM * 2])
def test_equally_supported_different_scales_abstain_independent_of_input_order(other_scale):
    first_tokens, second_tokens, lines = competing_plans(other_scale)
    for tokens, drawings in ((first_tokens + second_tokens, lines),
                             (second_tokens + first_tokens, list(reversed(lines))),
                             (first_tokens + first_tokens + second_tokens, lines)):
        assert scale_from_chains(tokens, drawings) is None
        check = check_scale_against_chains(tokens, drawings, MM)
        assert check["status"] == "UNVERIFIED"
        assert check["reason"] == "conflicting_dimension_chain_scales"
        assert check["intervals_measured"] == 26
        checklist = build_discrepancy_review_checklist({"scale_chain_check": check})
        assert checklist["signoff_ready"] is False
        assert "conflicting scales" in checklist["items"][0]["detail"]


def test_compatible_rounded_chains_share_one_review_scale():
    first, second, lines = competing_plans(MM * 1.008)
    forward = scale_from_chains(first + second, lines)
    reversed_input = scale_from_chains(second + first, list(reversed(lines)))
    assert forward == reversed_input
    assert forward["agreeing_intervals"] == 26
    assert check_scale_against_chains(first + second, lines, forward["mm_per_pt"])["status"] == "VERIFIED"


def test_equivalent_scale_groups_keep_common_support_despite_opposite_outliers(monkeypatch):
    import pb_residential_scale_chains as chains

    scales = [35.0] * 12 + [35.0 * factor for factor in (0.997, 1.003, 0.993, 1.007)]
    intervals = []
    for index, scale in enumerate(scales):
        length = 10000 / scale
        intervals.append({"value_mm": 10000.0, "axis": "h" if index % 2 == 0 else "v",
                          "drawn_pt": length, "level_pt": 100.0 + 20 * index,
                          "from_pt": 100.0, "to_pt": 100.0 + length, "mm_per_pt": scale})
    results = []
    for values in (intervals, list(reversed(intervals))):
        monkeypatch.setattr(chains, "dimension_intervals", lambda *_args, values=values: values)
        results.append(scale_from_chains([], []))
        assert check_scale_against_chains([], [], 35.0)["status"] == "VERIFIED"
    assert results[0] == results[1]
    assert results[0]["agreeing_intervals"] == 14
    assert results[0]["mm_per_pt"] == pytest.approx(35.0, rel=0.001)


@pytest.mark.parametrize("fallback", ["printed", "second_read", "graphic_bar"])
def test_candidate_tracer_does_not_fall_back_to_a_scale_when_chains_conflict(tmp_path, monkeypatch, fallback):
    from types import SimpleNamespace
    import fitz
    import pb_geometry_fixed_wall_pipeline as fixed
    import pb_new_source_modality_router as router
    import pb_parallel_ocr_reads as ocr
    import pb_residential_ingestion_suite as ingestion
    import pb_shared_native_vector_inventory as inventory
    import pb_source_floor_plan_page_scope as scope

    path = tmp_path / "source.pdf"
    with fitz.open() as doc:
        doc.new_page(width=3000, height=3000)
        doc.save(path)
    first, second, lines = competing_plans(MM * 2)
    words = [(*bbox, text, 0, 0, index) for index, (text, bbox) in enumerate(first + second)]
    monkeypatch.setattr(ingestion, "page_text", lambda _page, kind: words if kind == "words" else "SCALE 1:100")
    monkeypatch.setattr(ingestion, "_printed_plan_scale", lambda *_: None if fallback == "graphic_bar" else 100)
    monkeypatch.setattr(ingestion, "calibrate_scale_from_graphic_bar", lambda *_: {"mm_per_pt": MM})
    monkeypatch.setattr(ingestion, "plan_sheet_images", lambda *_args, **_kwargs: [])
    monkeypatch.setattr(inventory, "shared_native_drawings", lambda _page: lines)
    result = ingestion.trace_outlined_vector_floor_plan(
        path, 0, ocr_engine=object(), read_at_mm_per_pt=MM * 2 if fallback == "second_read" else None,
    )
    assert result["status"] == "ABSTAINED"
    assert result["reason"] == "outlined_vector_scale_conflicting_dimension_chains"
    assert result["quantity_authorized"] is False
    assert result["commercial_publishable"] is False
    decision = SimpleNamespace(page_index=0, classification=scope.FLOOR_PLAN, is_mixed_sheet=False)
    monkeypatch.setattr(scope, "classify_source_floor_plan_pages", lambda *_a, **_kw: SimpleNamespace(decisions=[decision]))
    monkeypatch.setattr(router, "classify_source_page_modality", lambda *_a, **_kw: SimpleNamespace(route="outlined_vector_cad"))
    monkeypatch.setattr(ocr, "shared_reader", lambda: object())
    report = fixed._run_upright_geometry(path)
    page = report["pages"][0]
    assert page["status"] == "ABSTAINED"
    assert page["reason"] == "outlined_vector_scale_conflicting_dimension_chains"
    assert page["pipeline_receipt"]["accepted_candidate"] is False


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


def test_the_ticks_of_a_short_dimension_are_no_box_round_its_number():
    from pb_residential_scale_chains import dimension_intervals

    line = lambda a, b: {"items": [("l", a, b)]}
    ticks = [line((90, 105), (117, 105)), line((95, 98), (95, 112)), line((112, 98), (112, 112))]
    word = [("600", (97.0, 100.0, 110.0, 108.0))]
    assert [round(i["drawn_pt"], 1) for i in dimension_intervals(word, ticks)] == [17.0]
    boxed = [*ticks, line((95, 98), (112, 98)), line((95, 112), (112, 112))]
    assert [round(i["drawn_pt"], 1) for i in dimension_intervals(word, boxed)] == [27.0]


def test_a_sheet_on_the_paper_it_names_keeps_its_printed_scale():
    from pb_residential_scale_chains import paper_confirms_scale

    a3, mm = (1190.55, 841.89), 100 * 25.4 / 72
    assert paper_confirms_scale("Scale: 1:100 Paper size: A3", a3, mm) and paper_confirms_scale("SCALE 1:100 @ A3", (841.89, 1190.55), mm)
    assert not paper_confirms_scale("Scale: 1:100 Paper size: A1", a3, mm)             # saved smaller than it was drawn for
    assert not paper_confirms_scale("Scale: 1:100", a3, mm)
    assert not paper_confirms_scale("1:100 1:50 Paper size A3", a3, mm)                # which of them is the plan's is not said
    assert not paper_confirms_scale("1:200 @ A3", a3, mm)
