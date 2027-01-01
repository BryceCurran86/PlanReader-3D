"""Sheets lettered in lines, whose title block calls them by a storey alone ("Drawing Title: Upper Floor")."""
from types import SimpleNamespace

import fitz
import pytest

import pb_source_floor_plan_page_scope as scope


def _read(monkeypatch, titles, source="label", confidence=90):
    doc = fitz.open()
    for _ in titles:
        doc.new_page()
    monkeypatch.setattr(scope.title_authority, "analyse_page", lambda page, number: number)
    monkeypatch.setattr(scope.title_authority, "resolve_document", lambda found: [
        SimpleNamespace(page_no=n, title=titles[n - 1], source=source, confidence=confidence) for n in found])
    pages = tuple(range(len(titles)))
    blank = tuple(scope.SourceFloorPlanPageDecision(i, scope.UNPROVEN, scope.UNPROVEN_FLOOR_PLAN_PAGE) for i in pages)
    return [d.classification for d in scope._apply_corroborated_ocr_title_fallback(doc, pages, blank)]


@pytest.mark.parametrize("title", ["Upper Floor", "Lower Floor", "GROUND FLOOR", "Proposed First Floor"])
def test_a_sheet_titled_by_its_storey_alone_is_that_storeys_plan(monkeypatch, title):
    assert _read(monkeypatch, [title]) == [scope.FLOOR_PLAN]


@pytest.mark.parametrize("title", ["Upper Floor Electrical", "Upper Floor Finishes", "Cover Sheet", "Upper", "Level 1", "Floor", "Floor Levels", "Shed Slab Plan", "Shed Roof Plan"])
def test_any_other_word_in_the_title_leaves_the_sheet_unproven(monkeypatch, title):
    assert scope.FLOOR_PLAN not in _read(monkeypatch, [title])


def test_a_title_not_read_off_a_labelled_title_block_proves_nothing(monkeypatch):
    assert _read(monkeypatch, ["Upper Floor"], source="heading") == [scope.UNPROVEN]
    assert _read(monkeypatch, ["Upper Floor"], confidence=10) == [scope.UNPROVEN]
