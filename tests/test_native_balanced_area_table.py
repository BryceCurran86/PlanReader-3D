"""The area table reader trusts one thing: every printed row adds up to the printed total."""
from decimal import Decimal
from hashlib import sha256

import fitz
import pytest

from pb_gpt1_native_architectural_area_schedule import issue_native_scheduled_areas
from pb_native_balanced_area_table import ABSENT, BALANCED, CONFLICT, read_balanced_area_table

ROWS = [("HOUSE AREA:", "151.25m2"), ("CARPORT AREA:", "32.50m2"), ("DECK AREA:", "16.25m2")]
TOTAL = ("TOTAL FLOOR AREA:", "200.00m2")


def _doc(rows=ROWS, total=TOTAL, *, at=(300, 300), size=9, pitch=12, gap=150, rotate=None, extra=(), order=None, **paint):
    doc = fitz.open()
    page = doc.new_page(width=1190, height=842)
    lines = [*rows, *([total] if total else [])]
    items = []
    for index, (label, amount) in enumerate(lines):
        y = at[1] + index * pitch
        items += [((at[0], y), label), ((at[0] + gap, y), amount)]
    for point, text in (items if order is None else order(items)):
        page.insert_text(point, text, fontsize=size, **paint,
                         **({"morph": (fitz.Point(*at), fitz.Matrix(rotate))} if rotate else {}))
    for point, text in extra:
        page.insert_text(point, text, fontsize=size)
    return fitz.open(stream=doc.tobytes(), filetype="pdf")


def _read(**kwargs):
    with _doc(**kwargs) as doc:
        return read_balanced_area_table(doc[0], 1)


def test_balanced_rows_are_read_with_their_word_receipts():
    reading = _read()
    assert reading.status == BALANCED
    assert [(row.label, row.amount_m2) for row in reading.rows] == [
        ("HOUSE AREA", Decimal("151.25")), ("CARPORT AREA", Decimal("32.50")), ("DECK AREA", Decimal("16.25"))]
    assert reading.total_m2 == Decimal("200.00")
    ids = [word for row in reading.rows for word in row.word_ids]
    assert ids and len(ids) == len(set(ids))


@pytest.mark.parametrize("change", [
    dict(at=(60, 90)), dict(at=(800, 700)), dict(size=6, pitch=8, gap=110), dict(size=14, pitch=20, gap=260),
    dict(rotate=0.1), dict(order=lambda items: list(reversed(items))),
    dict(extra=[((60, 60), "LIVING"), ((700, 500), "4,200 MEDIA"), ((700, 520), "12.50m2")]),
])
def test_position_size_small_tilt_paint_order_and_unrelated_text_do_not_matter(change):
    base, moved = _read(), _read(**change)
    assert moved.status == BALANCED
    assert [(r.label, r.amount_m2) for r in moved.rows] == [(r.label, r.amount_m2) for r in base.rows]


@pytest.mark.parametrize("change", [
    dict(total=("TOTAL FLOOR AREA:", "200.01m2")),                     # off by a cent
    dict(rows=[*ROWS, ("SHED AREA:", "9.00m2")]),                      # a subset balances; all rows do not
    dict(rows=[("HOUSE AREA:", "100.00m2"), ("HOUSE AREA:", "100.00m2")]),  # one label twice
    dict(render_mode=3),                                               # invisible text layer
])
def test_disputed_tables_are_conflicts_not_absent(change):
    assert _read(**change).status == CONFLICT


def test_second_balanced_table_on_the_page_is_ambiguous():
    second = [((700, 300), "UNIT A:"), ((850, 300), "50.00m2"), ((700, 312), "UNIT B:"), ((850, 312), "50.00m2"),
              ((700, 324), "TOTAL AREA:"), ((850, 324), "100.00m2")]
    assert _read(extra=second).status == CONFLICT


@pytest.mark.parametrize("change", [
    dict(total=None),                                                  # rows but no total
    dict(rows=ROWS[:1], total=("TOTAL AREA:", "151.25m2")),            # one row proves nothing
    dict(rows=[], total=TOTAL),                                        # a lone total
    dict(pitch=40),                                                    # scattered figures are not one table
    dict(rotate=90),                                                   # sideways text
])
def test_no_self_proving_table_is_absent(change):
    assert _read(**change).status == ABSENT


def _issue(raw):
    return issue_native_scheduled_areas(raw, expected_sha256=sha256(raw).hexdigest(), project_id="neutral", workspace_id=1)


def _pages(*docs):
    out = fitz.open()
    for doc in docs:
        out.insert_pdf(doc)
    return out.tobytes()


def test_issuer_uses_it_only_when_no_titled_schedule_exists_and_grants_no_floor_or_customer_authority():
    report = _issue(_pages(_doc(), _doc()))
    assert report.status == "SOURCE_FIRM_HANDOFF_ONLY", report.reason_codes
    assert [float(q.value) for q in report.quantities] == [151.25, 32.5, 16.25]
    assert report.repeated_source_pages == (1, 2)
    assert report.customer_release_allowed is False and report.canonical_physical_floor_bound is False
    assert {q.family for q in report.quantities} == {"architectural_scheduled_area"}
    assert all(q.metadata["commercial_projection_allowed"] is False for q in report.quantities)


def test_issuer_rejects_tables_that_disagree_between_sheets_and_any_unbalanced_sheet():
    other = _doc(rows=[("HOUSE AREA:", "150.00m2"), ("DECK AREA:", "50.00m2")])
    assert _issue(_pages(_doc(), other)).reason_codes == ("repeated_area_schedule_source_conflict",)
    broken = _doc(total=("TOTAL FLOOR AREA:", "199.00m2"))
    assert _issue(_pages(_doc(), broken)).reason_codes == ("original_area_schedule_missing_or_ambiguous",)
