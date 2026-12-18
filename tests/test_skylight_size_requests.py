"""A skylight with no usable size: ceiling published, flagged, and the estimator asked (owner rule, 18 Dec 2026)."""
import sqlite3
import types
from functools import cache

import fitz
import pytest

import pb_skylight_size_requests as S
from pb_auto_geometry_v1219 import SOURCE_PREFIX, TAKEOFF_ROW_FIELDS, _takeoff_row

FIELDS = list(TAKEOFF_ROW_FIELDS)


@cache
def plan(label, copies):
    """One set of plan bytes per drawing: rebuilding a PDF changes its hash, which is a different plan set."""
    from test_source_chain_bounded_room_shadow import sheet
    with fitz.open(stream=sheet(), filetype="pdf") as doc:
        for n in range(copies):
            doc[0].insert_text((129, 133 + 6 * n), label, fontsize=1.1)
        return doc.tobytes()


def published(label="SKYLIGHT", copies=1):
    from pb_chain_room_ceiling_publication import publish_chain_room_ceilings
    return publish_chain_room_ceilings(plan(label, copies), project_id="p", workspace_id=1)


def the_request(result):
    request, = S.requests_from_reviews(result.not_published)
    return request


def ceiling_row(request):
    return _takeoff_row(workspace_id=1, section="Ceilings", element="x", location=request["location"], substrate="Ceiling",
                        quantity=request["measured_quantity_m2"], status="To review", source_page=request["source_page"],
                        source_reference=f"{SOURCE_PREFIX} · run:{request['quantity_id']}", confidence="Documented",
                        notes="{}", row_role="ceiling_area", preserve_quantity=True)


@pytest.mark.parametrize("label", ["SKYLIGHT", "SKYLIGHT OVER", "SKYLIGHT 1200 X 600 MM DEPTH 200 MM"])
def test_ceiling_is_published_undeducted_says_so_and_asks(label):
    from pb_customer_output_verification import verify_sealed_customer_output
    result = published(label)
    ceiling, = [q for q in result.quantities if q.family == "ceiling_lining"]
    request = the_request(result)
    assert ceiling.value == 5.587 == request["measured_quantity_m2"]
    row, = [r for r in result.customer_rows if r["quantity_id"] == ceiling.quantity_id]
    assert row["element"].startswith(S.NEEDED_PREFIX) and row["quantity_status"] == "To review"
    verify_sealed_customer_output(result.sealed_run, result.customer_rows)


def test_other_unsized_features_are_still_held_back():
    for label in ("BULKHEAD", "ACCESS HATCH", "SKYLIGHT AND BULKHEAD"):
        result = published(label)
        assert not [q for q in result.quantities if q.family == "ceiling_lining"], label
        assert not S.requests_from_reviews(result.not_published)


def test_plain_ceiling_asks_nothing():
    result = published("NOTE")
    ceiling, = [q for q in result.quantities if q.family == "ceiling_lining"]
    assert "SKYLIGHT" not in ceiling.metadata["element"] and not S.requests_from_reviews(result.not_published)


def test_entered_size_deducts_opening_and_adds_only_a_stated_shaft():
    request = the_request(published())
    size = {"width_mm": 1000, "length_mm": 500}
    assert S.resolve(request, {"choice": "enter", "sizes": [size]})["quantity"] == pytest.approx(5.087)
    lined = S.resolve(request, {"choice": "enter", "sizes": [{**size, "shaft_depth_mm": 300}]})
    assert lined["quantity"] == pytest.approx(5.087 + 0.9) and "size entered by you" in lined["element"]
    assert S.resolve(request, {"choice": "keep"})["quantity"] == 5.587


@pytest.mark.parametrize("size", [{"width_mm": 0, "length_mm": 500}, {"width_mm": -1, "length_mm": 5},
                                  {"width_mm": float("nan"), "length_mm": 5}, {"width_mm": 9000, "length_mm": 9000}, {}])
def test_bad_sizes_are_refused(size):
    with pytest.raises(ValueError):
        S.resolve(the_request(published()), {"choice": "enter", "sizes": [size]})


def test_two_labels_need_at_least_one_size_and_skip_a_blank_one():
    request = the_request(published(copies=2))
    assert len(request["skylights"]) == 2
    blank = {"width_mm": 0.0, "length_mm": 0.0, "shaft_depth_mm": 0.0}
    with pytest.raises(ValueError):
        S.resolve(request, {"choice": "enter", "sizes": [blank, blank]})
    one = S.resolve(request, {"choice": "enter", "sizes": [{"width_mm": 1000.0, "length_mm": 500.0}, blank]})
    assert one["quantity"] == pytest.approx(5.087)


def make_app(path, request, answers=None):
    def connect():
        return sqlite3.connect(path)

    def query(sql, params=()):
        conn = connect(); conn.row_factory = sqlite3.Row
        try:
            return [dict(r) for r in conn.execute(sql, params)]
        finally:
            conn.close()

    def execute(sql, params=()):
        conn = connect()
        try:
            conn.execute(sql, params); conn.commit()
        finally:
            conn.close()
    app = types.SimpleNamespace(local_connect=connect, lquery=query, lexecute=execute, now_stamp=lambda: "t")
    if request is None:
        return app
    execute("CREATE TABLE workspace_settings(workspace_id INTEGER,key TEXT,value TEXT,updated_at TEXT,PRIMARY KEY(workspace_id,key))")
    execute(f"CREATE TABLE takeoff_rows(id INTEGER PRIMARY KEY,{','.join(FIELDS)})")
    rows, live = S.apply_to_rows([ceiling_row(request)], [request, request], {}, FIELDS)
    assert live == [request]
    execute(f"INSERT INTO takeoff_rows({','.join(FIELDS)}) VALUES({','.join('?' * len(FIELDS))})", rows[0])
    S.store_requests(app, 1, live)
    return app


def test_answer_updates_the_row_survives_a_reread_and_can_be_reopened(tmp_path):
    request = the_request(published())
    app = make_app(tmp_path / "a.db", request)
    row = lambda: app.lquery("SELECT quantity, element FROM takeoff_rows")[0]
    assert row()["element"].startswith(S.NEEDED_PREFIX) and S.outstanding(app, 1)
    answer = {"choice": "enter", "sizes": [{"width_mm": 1000.0, "length_mm": 500.0, "shaft_depth_mm": 0.0}]}
    S.save_answer(app, 1, request["request_id"], answer)
    assert row()["quantity"] == pytest.approx(5.087) and not S.outstanding(app, 1)
    # Reading the same plans again gives the same request, so the saved size is applied again.
    again = the_request(published())
    rows, _ = S.apply_to_rows([ceiling_row(again)], [again], S.load_answers(app, 1), FIELDS)
    assert rows[0][FIELDS.index("quantity")] == pytest.approx(5.087)
    S.save_answer(app, 1, request["request_id"], None)
    assert row()["quantity"] == 5.587 and S.outstanding(app, 1)


def test_a_hand_edited_ceiling_is_never_overwritten(tmp_path):
    request = the_request(published())
    app = make_app(tmp_path / "a.db", request)
    app.lexecute("UPDATE takeoff_rows SET quantity=6.25")
    with pytest.raises(ValueError, match="changed by hand"):
        S.save_answer(app, 1, request["request_id"], {"choice": "keep"})
    assert app.lquery("SELECT quantity FROM takeoff_rows")[0]["quantity"] == 6.25 and not S.load_answers(app, 1)


def test_request_without_its_own_published_row_is_dropped():
    request = the_request(published())
    assert S.apply_to_rows([], [request], {}, FIELDS) == ([], [])


def _page(path):
    import sys
    sys.path[:0] = ["tests"]
    import streamlit as st
    from test_skylight_size_requests import make_app

    import pb_skylight_size_requests as panel
    app = make_app(path, None)
    app.st, app.hero = st, lambda workspace=None: st.title("Job")
    panel.apply(app)
    app.hero({"id": 1})


def test_form_asks_saves_and_reopens(tmp_path, monkeypatch):
    from streamlit.testing.v1 import AppTest

    import pb_premier_takeoff_v1225 as commercial
    rebuilt = []
    monkeypatch.setattr(commercial, "_setting_get", lambda app, w: {"rows": []})
    monkeypatch.setattr(commercial, "refresh_pb_takeoff", lambda app, w: rebuilt.append(w))
    path = str(tmp_path / "a.db")
    app = make_app(path, the_request(published()))
    page = AppTest.from_function(_page, args=(path,), default_timeout=60).run()
    assert not page.exception and "Skylight size needed" in page.warning[0].value
    page.button[0].click().run()  # Save with no numbers typed
    assert "Not saved" in page.error[0].value and S.outstanding(app, 1) and not rebuilt
    page.number_input[0].set_value(1000.0); page.number_input[1].set_value(500.0)
    page.button[0].click().run()
    assert not page.exception and not page.warning
    assert app.lquery("SELECT quantity FROM takeoff_rows")[0]["quantity"] == pytest.approx(5.087)
    assert rebuilt == [1]  # the commercial table is a saved copy, so it is rebuilt with the new area
    page.button[2].click().run()  # Put back in review
    assert page.warning and app.lquery("SELECT quantity FROM takeoff_rows")[0]["quantity"] == 5.587
    page.button[1].click().run()  # Keep without deducting
    assert not page.warning and "your choice" in app.lquery("SELECT element FROM takeoff_rows")[0]["element"]
