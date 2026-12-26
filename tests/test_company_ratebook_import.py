"""A company's price list goes into its own ratebook and nobody else's, and nothing in the file is guessed."""
import io
import sqlite3

import openpyxl
import pytest

from pb_company_ratebook import (
    changes_from,
    company_ratebook_path,
    import_history,
    price_list_template,
    read_price_list,
    save_price_list,
    save_rates,
)
from pb_residential_ratebook_store import load_saved_ratebook

ONE, ONE_TOO, TWO = ("one", "1", "ann"), ("one", "2", "bo"), ("two", "1", "ann")


def _read(text, **kw):
    return read_price_list(text.encode(), "rates.csv", **kw)


def test_a_company_shares_its_rates_and_no_other_company_sees_any(tmp_path):
    one, two = company_ratebook_path(ONE, base=tmp_path), company_ratebook_path(TWO, base=tmp_path)
    assert one == company_ratebook_path(ONE_TOO, base=tmp_path) and one != two
    before = load_saved_ratebook(db_path=two)
    save_price_list(one, _read("rate_key,rate,waste %,margin %,supplier\nflooring_tiles,111,12,9,Secret Tiles\nmargin,,,22,\n"))
    mine = load_saved_ratebook(db_path=company_ratebook_path(ONE_TOO, base=tmp_path))
    assert mine["rate_overrides"] == {"flooring_tiles": 111.0} and mine["margin_pct"] == 22.0
    assert load_saved_ratebook(db_path=two) == before and import_history(two) == []
    assert "Secret" not in price_list_template(two) and b"Secret" not in two.read_bytes()
    save_price_list(two, _read("rate_key,rate\nflooring_tiles,70\n"))
    assert load_saved_ratebook(db_path=one)["rate_overrides"] == {"flooring_tiles": 111.0}


def test_awkward_company_names_never_meet(tmp_path):
    names = ("one", "One", "one/..", "on", "e", '["one"]', "one ltd")
    assert len({company_ratebook_path((n, "1", "a"), base=tmp_path) for n in names}) == len(names)


def test_no_company_or_someone_elses_file_is_refused(tmp_path):
    for scope in (None, ("", "1", "ann"), ("  ", "1", "ann")):
        with pytest.raises(PermissionError):
            company_ratebook_path(scope, base=tmp_path)
    theirs = company_ratebook_path(TWO, base=tmp_path)
    mine = company_ratebook_path(ONE, base=tmp_path)
    mine.write_bytes(theirs.read_bytes())
    with pytest.raises(PermissionError):
        company_ratebook_path(ONE, base=tmp_path)


def test_rows_that_are_not_clear_are_listed_and_the_rest_goes_in():
    read = _read("My supplier,,,\n,,,\nDescription,UOM,Price,Wastage\nFascia nails,each,4,\nfascia,m2,40,\nskirting_timber,lm,$1 250.50,8%\n"
                 "architraves,lm,lots,\ngutters,lm,-3,\nflooring_tiles,sqm,80,140\nflooring_epoxy,m²,90,\nflooring_epoxy,m²,95,\n")
    assert read["rates"] == {"skirting_timber": {"unit_rate": 1250.5, "waste_pct": 8.0, "markup_pct": None, "labour_rate": None,
                                                 "material_rate": None, "subcontract_rate": None, "supplier": ""}}
    assert [p["Row"] for p in read["problems"]] == [4, 5, 7, 8, 9, 11]


def test_a_blank_keeps_what_is_saved_and_a_new_rate_drops_the_old_split(tmp_path):
    db = company_ratebook_path(ONE, base=tmp_path)
    save_price_list(db, _read("rate_key,labour,material,waste\nflooring_tiles,65,55,10\n"))
    save_price_list(db, _read("rate_key,margin\nflooring_tiles,7\n"))
    row = load_saved_ratebook(db_path=db)["lms_splits"]["flooring_tiles"]
    assert (row["unit_rate"], row["labour_rate"], row["waste_pct"], row["markup_pct"]) == (120.0, 65.0, 10.0, 7.0)
    save_price_list(db, _read("rate_key,rate\nflooring_tiles,130\n"))
    row = load_saved_ratebook(db_path=db)["lms_splits"]["flooring_tiles"]
    assert (row["unit_rate"], row["labour_rate"], row["material_rate"], row["waste_pct"]) == (130.0, None, None, 10.0)
    assert _read("rate_key,rate,labour,material\nflooring_tiles,130,65,55\n")["rates"] == {}


def test_excel_percent_cells_and_the_template_read_back(tmp_path):
    book = openpyxl.Workbook()
    book.active.append(["rate_key", "unit_rate", "waste_pct", "margin"])
    book.active.append(["skirting_timber", 28.5, 0.08, 0.15])
    for cell in ("C2", "D2"):
        book.active[cell].number_format = "0%"
    data = io.BytesIO()
    book.save(data)
    read = read_price_list(data.getvalue(), "Rates.XLSX")
    assert (read["rates"]["skirting_timber"]["waste_pct"], read["rates"]["skirting_timber"]["markup_pct"]) == (8.0, 15.0)
    db = company_ratebook_path(ONE, base=tmp_path)
    save_price_list(db, read)
    again = read_price_list(price_list_template(db).encode(), "company-rates.csv")
    assert not again["problems"] and again["rates"]["skirting_timber"]["unit_rate"] == 28.5
    assert all(c["Rate now"] == c["New rate"] and c["Waste now (%)"] == c["New waste (%)"] for c in changes_from(again, load_saved_ratebook(db_path=db)))


def test_a_file_that_cannot_be_read_says_so_and_a_failed_save_changes_nothing(tmp_path):
    for data, name in ((b"hello", "a.xlsx"), (b"a,b\n1,2\n", "a.csv"), (b"x", "a.pdf"), (b"x" * 5_000_001, "a.csv")):
        with pytest.raises(ValueError):
            read_price_list(data, name)
    db = company_ratebook_path(ONE, base=tmp_path)
    with sqlite3.connect(db) as con:
        con.execute("CREATE TRIGGER stop BEFORE INSERT ON supplier_import_history BEGIN SELECT RAISE(ABORT, 'no'); END")
    con.close()
    with pytest.raises(ValueError):
        save_price_list(db, _read("rate_key,rate\nflooring_tiles,70\n"))
    assert load_saved_ratebook(db_path=db)["rate_overrides"] == {}
    assert save_rates(db, {"flooring_tiles": {"unit_rate": 70}}) == 1
