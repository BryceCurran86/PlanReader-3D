import sqlite3
import pytest
from pb_takeoff_row_contract import COMMERCIAL_FIELDS
from pb_ordered_review_schedule import replace_ordered_review_rows
from pb_takeoff_authority_v164 import takeoff_row_pricing_authority
from pb_ordered_review_security import review_scope, scoped_ratebook_path, review_fingerprint


def _db():
    conn = sqlite3.connect(":memory:")
    conn.row_factory = sqlite3.Row
    conn.execute("CREATE TABLE documents (id INTEGER, workspace_id INTEGER)")
    conn.executemany("INSERT INTO documents VALUES (?,?)", [(1, 1), (2, 1), (3, 2)])
    conn.execute("CREATE TABLE takeoff_rows (id INTEGER PRIMARY KEY, " + ", ".join(COMMERCIAL_FIELDS) + ")")
    conn.commit()
    return conn


def _cost(n=2):
    return {"lines": [{"rate_key": "paint", "item": "Painting", "quantity": n, "unit_rate": 10, "unit": "m2"}]}


def test_atomic_rollback_and_document_scope():
    conn = _db()
    replace_ordered_review_rows(conn, 1, 1, 1, _cost(), "now")
    replace_ordered_review_rows(conn, 1, 2, 1, _cost(3), "now")
    conn.execute(
        "CREATE TRIGGER reject_insert BEFORE INSERT ON takeoff_rows WHEN NEW.quantity=5 "
        "BEGIN SELECT RAISE(ABORT,'failure'); END"
    )
    with pytest.raises(sqlite3.IntegrityError):
        replace_ordered_review_rows(conn, 1, 1, 1, _cost(5), "later")
    assert [r[0] for r in conn.execute("SELECT quantity FROM takeoff_rows ORDER BY id")] == [2, 3]
    replace_ordered_review_rows(conn, 1, 1, 1, _cost(4), "later")
    assert sorted(r[0] for r in conn.execute("SELECT quantity FROM takeoff_rows")) == [3, 4]
    with pytest.raises(ValueError):
        replace_ordered_review_rows(conn, 1, 3, 1, _cost(), "later")
    row = dict(conn.execute("SELECT * FROM takeoff_rows LIMIT 1").fetchone())
    row.update(inclusion_status="Included", quantity_status="Measured")
    assert takeoff_row_pricing_authority(row) == (False, "ORDERED_REVIEW_ONLY")


def test_invalid_or_duplicate_rows_do_not_delete_existing():
    conn = _db()
    replace_ordered_review_rows(conn, 1, 1, 1, _cost(), "now")
    for payload in ({"lines": []}, _cost(float("nan")), {"lines": _cost()["lines"] * 2}):
        with pytest.raises(ValueError):
            replace_ordered_review_rows(conn, 1, 1, 1, payload, "next")
    assert conn.execute("SELECT COUNT(*) FROM takeoff_rows").fetchone()[0] == 1


def test_ratebook_scope_and_fingerprint(tmp_path):
    assert review_scope({"username": "local", "role": "admin"}, configured_company="one") is None
    assert review_scope({"username": "bob", "role": "employee", "company_id": "one"}) is None
    a = review_scope({"username": "a", "id": 1, "role": "estimator", "company_id": "one"})
    b = review_scope({"username": "a", "id": 1, "role": "estimator", "company_id": "two"})
    c = review_scope({"username": "b", "id": 2, "role": "estimator", "company_id": "one"})
    assert len({scoped_ratebook_path(x, base=tmp_path) for x in (a, b, c)}) == 3
    kw = dict(document_id=1, workspace_id=1, page_index=0, source_sha="a" * 64, wall_sha="b" * 64, costing=_cost())
    assert review_fingerprint(**kw) != review_fingerprint(**dict(kw, costing=_cost(3)))
    assert review_fingerprint(**kw) != review_fingerprint(**dict(kw, workspace_id=2))


def test_the_measured_take_off_replaces_first_look_drafts_but_never_a_reviewed_row():
    from pb_ordered_review_schedule import drop_superseded_drafts
    conn = _db()
    for wid, ref, who in ((1, "PB Auto Geometry v1.2.19 · Page 2", ""), (1, "PB Commercial Takeoff v1.2.25 · item:1", None),
                          (1, "PB Auto Geometry v1.2.19 · Page 3", "estimator"), (1, "Entered by hand", ""), (2, "PB Auto Geometry v1.2.19 · Page 2", "")):
        conn.execute("INSERT INTO takeoff_rows (workspace_id, source_reference, commercial_authority_reviewed_by) VALUES (?,?,?)", (wid, ref, who))
    assert drop_superseded_drafts(conn, 1) == 0
    replace_ordered_review_rows(conn, 1, 1, 4, _cost(), "now")
    left = [(r[0], r[1]) for r in conn.execute("SELECT workspace_id, source_reference FROM takeoff_rows ORDER BY id")]
    assert left == [(1, "PB Auto Geometry v1.2.19 · Page 3"), (1, "Entered by hand"), (2, "PB Auto Geometry v1.2.19 · Page 2"),
                    (1, "Ordered Geometry Engine (Review) document=1 page=4")]
