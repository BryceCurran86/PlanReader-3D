import io
import zipfile

import fitz
import pytest

import pb_page_traces_kept as traces
import pb_residential_whole_building as W
from pb_residential_plan_corrections import room_edit
from pb_whole_building_ui import ReadingProgress


def _page(n, *, floor=20.0, note="", status="Measured", levels=(), total=1000.0):
    def row(key, q, item, unit="m²"):
        return {"key": key, "section": "Floors", "item": item, "quantity": q, "unit": unit, "kind": "total", "of": None, "status": status, "trades": ["Flooring"], "note": note}
    line = {"rate_key": "flooring_standard", "item": "Flooring", "quantity": floor, "effective_quantity": floor, "unit": "m²", "unit_rate": total / floor, "line_total": total, "subcontract_rate": total / floor}
    if note:
        line["check_first"] = note
    room = {"region_id": "a", "display_name": "BED 1", "role": "named_region", "area_m2": floor, "polygon_pdf_pts": [[50, 50], [150, 50], [150, 150], [50, 150]]}
    take = {"schedule": {"rows": [row("floor", floor, "Total floor area")], "levels_on_this_plan": list(levels)}, "live_trade_costing": {"lines": [line], "margin_pct": 10.0, "gst_pct": 10.0},
            "measurements": {"floor_measurements": [{"region_id": "a", "display_name": "BED 1", "flooring_finish": "carpet", "finished_installation_area_m2": floor}], "ceiling_measurements": [], "wall_measurements": {"rooms": []}},
            "openings": [{"opening_id": "w", "opening_category": "window", "adjacent_room_ids": ["a"], "bounds_pdf_pts": [50, 80, 54, 100]}], "skirting": {"rooms": [{"region_id": "a", "net_skirting_lm": 17.2}]}}
    return {"page_index": n, "mm_per_pt": 35.28, "regions": [room], "exterior_wall_envelope": {"outer_ring_pdf_pts": [[45, 45], [155, 45], [155, 155], [45, 155]], "perimeter_m": 15.5},
            "residential_review": {"unified_nine_trade_takeoff": take}}


def test_the_dearest_check_comes_first_and_storeys_are_one_line():
    report = {"pages": [_page(0, note="Choose the finish"), _page(1, floor=30.0, total=1500.0)]}
    cost = W.whole_cost(report)
    assert len(cost["lines"]) == 1 and cost["lines"][0]["quantity"] == 50.0
    assert cost["subtotal_ex_gst"] == 2500.0 and cost["grand_total_inc_gst"] == pytest.approx(3025.0)
    assert W.work_queue(report)[0]["Priced at ($)"] == 2500.0


def test_a_plan_drawn_for_three_levels_counts_three_times_and_a_repeat_not_at_all():
    report = {"pages": [_page(0, levels=(1, 2, 3)), {**_page(1), "already_drawn_on": {"page_index": 0, "reason": "another_version"}}]}
    assert W.whole_cost(report)["lines"][0]["quantity"] == 60.0


def test_what_changed_between_two_issues(tmp_path):
    W.keep_version(tmp_path, "7", {"pages": [_page(0)]}, "a" * 64, "Rev A")
    W.keep_version(tmp_path, "7", {"pages": [_page(0, floor=25.0)]}, "b" * 64, "Rev B")
    a, b = sorted(W.versions_kept(tmp_path, "7"), key=lambda v: v["name"])
    (row,) = W.what_changed(a, b)
    assert (row["Before"], row["After"], row["Change"], row["What happened"]) == (20.0, 25.0, 5.0, "Changed")
    assert W.what_changed(a, a) == []


def test_room_by_room():
    (room,) = W.takeoff_by_room(_page(0))
    assert (room["Room"], room["Floor m²"], room["Skirting m"], room["Windows"], room["Doors and openings"]) == ("BED 1", 20.0, 17.2, 1, 0)


def test_the_job_pack_holds_everything():
    with fitz.open() as doc:
        doc.new_page(width=300, height=300)
        pdf = doc.tobytes()
    report = {"pages": [_page(0, note="Choose the finish")]}
    with zipfile.ZipFile(io.BytesIO(W.job_pack(pdf, report, project_meta={"project_name": "Test"}))) as pack:
        names = pack.namelist()
        assert {"1_client_quote.pdf", "4_marked_up_plans.pdf", "5_take_off_by_trade.csv", "6_take_off_by_room.csv", "7_what_to_check_first.csv"} <= set(names)
        asked = pack.read("2_trade_price_requests/Flooring.csv").decode("utf-8-sig")
        assert "20.0" in asked and "1000" not in asked and "50.0" not in asked          # none of our own prices
        with fitz.open(stream=pack.read("1_client_quote.pdf"), filetype="pdf") as quote:
            said = " ".join(p.get_text() for p in quote)
            assert "Allowances, to be confirmed" in said and "What is not included" in said
        with fitz.open(stream=pack.read("4_marked_up_plans.pdf"), filetype="pdf") as plans:
            assert "20.00 m2" in plans[0].get_text()


def _rooms():
    return [{"region_id": "a", "polygon_pdf_pts": [[0, 0], [100, 0], [100, 100], [0, 100]]}, {"region_id": "b", "polygon_pdf_pts": [[103, 0], [200, 0], [200, 100], [103, 100]]},
            {"region_id": "c", "polygon_pdf_pts": [[300, 0], [400, 0], [400, 100], [300, 100]]}]


def test_rooms_are_renamed_joined_and_split():
    assert room_edit(_rooms(), "rename", ["a"], 35.28, name="Study")[0]["name"] == "Study"
    (whole,) = room_edit(_rooms(), "join", ["a", "b"], 35.28, name="Living")
    xs = [p[0] for p in whole["points"]]
    assert min(xs) == pytest.approx(0, abs=0.1) and max(xs) == pytest.approx(200, abs=0.1)
    one, two = room_edit(_rooms(), "split", ["a"], 35.28, name="Bed", other_name="Robe", across=False, share=0.7)
    assert (one["name"], two["name"]) == ("Bed", "Robe") and max(p[0] for p in one["points"]) == pytest.approx(70)
    with pytest.raises(ValueError, match="do not touch"):
        room_edit(_rooms(), "join", ["a", "c"], 35.28)


def test_kept_traces_name_the_copy_in_use_and_are_off_by_default():
    assert traces.find("k", "x") is None
    traces.keep("k", "old", {"source": "old", "n": (1, "old")})
    assert traces.find("k", "new") == {"source": "new", "n": (1, "new")}
    traces.forget()
    with fitz.open() as doc:
        doc.new_page()
        with traces.tracing("d"):
            assert traces.key_for(doc, 0, "native_vector") is None


def test_progress_is_page_by_page():
    class Slot:
        def info(self, text): said.append(text)
        def dataframe(self, rows, **_k): said.append(rows)
        def empty(self): said.append("cleared")
    class St:
        def empty(self): return Slot()
        def button(self, label, key): said.append(label)
    said = []
    live = ReadingProgress(St(), "k")
    live("Page 3: native_wall_inventory_and_hashes_locked")
    assert said[0] == "Stop reading" and said[1].startswith("Page 3: Tracing the walls") and said[2] == [{"PDF page": 3, "Now": "Tracing the walls"}]
    live.done()
    assert said[-1] == "cleared"
