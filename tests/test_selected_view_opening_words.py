"""Open-passage notes reach the ring builder only from the section's own floor-plan viewport (generated PDF, two views)."""
import hashlib
from types import SimpleNamespace

import fitz
import pytest

import pb_hosted_opening_instance_adapter as viewports_mod
import pb_layered_wall_doorway_room_ring_shadow as rings_mod
from pb_source_room_trace_acceptance_runtime import review_original_section_quantity, selected_view_opening_words

WALL_LAYER = "Enclosure_WallInternal"
VIEW_A = (0.0, 0.0, 110.0, 110.0)
VIEW_B = (120.0, 0.0, 230.0, 110.0)


def _sheet(note_in_a=False, note_in_b=False, label_in=("a",)):
    doc = fitz.open()
    page = doc.new_page(width=240, height=120)
    ocg = doc.add_ocg(WALL_LAYER)
    for ox in (0.0, 120.0):                                   # the same plan drawn twice: two viewports
        for x0, y0, x1, y1 in [(0, 0, 100, 2), (0, 98, 100, 100), (0, 2, 2, 98), (98, 2, 100, 98),
                               (49, 2, 51, 30), (49, 70, 51, 98)]:
            page.draw_rect(fitz.Rect(x0 + ox, y0, x1 + ox, y1), color=(0, 0, 0), fill=(0, 0, 0), oc=ocg)
    for view in label_in:
        ox = 0.0 if view == "a" else 120.0
        page.insert_text(fitz.Point(15 + ox, 20), "KITCHEN", fontsize=5)
    if note_in_a:
        page.insert_text(fitz.Point(38, 51.5), "OPENING", fontsize=4)
    if note_in_b:
        page.insert_text(fitz.Point(158, 51.5), "OPENING", fontsize=4)
    data = doc.tobytes()
    doc.close()
    return data, hashlib.sha256(data).hexdigest()


def _words(data, sha, boxes=(VIEW_A, VIEW_B)):
    doc = fitz.open(stream=data, filetype="pdf")
    try:
        page = doc[0]
        return selected_view_opening_words(page, page.get_text("words"), "KITCHEN", source_sha256=sha,
                                           page_index=0, viewport_boxes=list(boxes))
    finally:
        doc.close()


def test_a_note_in_the_sections_own_view_is_admitted_and_bound():
    data, sha = _sheet(note_in_a=True)
    words = _words(data, sha)
    assert [(w.text, w.source_sha256, w.page_index) for w in words] == [("OPENING", sha, 0)]
    assert VIEW_A[0] <= words[0].bbox_pdf_pts[0] and words[0].bbox_pdf_pts[2] <= VIEW_A[2]


def test_a_note_only_in_another_view_on_the_same_sheet_is_not_admitted():
    data, sha = _sheet(note_in_b=True)
    assert _words(data, sha) == ()


def test_notes_in_both_views_admit_only_the_sections_own():
    data, sha = _sheet(note_in_a=True, note_in_b=True)
    words = _words(data, sha)
    assert len(words) == 1 and words[0].bbox_pdf_pts[2] <= VIEW_A[2]


@pytest.mark.parametrize("label_in,boxes", [
    (("a", "b"), (VIEW_A, VIEW_B)),                    # the label is printed in both views: not one section
    (("a",), ()),                                      # no authoritative floor-plan viewport
    (("a",), (VIEW_A, (0.0, 0.0, 240.0, 120.0))),      # two viewports both hold the label
    ((), (VIEW_A, VIEW_B)),                            # the label is absent
])
def test_an_unresolved_view_admits_nothing(label_in, boxes):
    data, sha = _sheet(note_in_a=True, label_in=label_in)
    assert _words(data, sha, boxes) == ()


def test_without_any_note_no_viewport_is_resolved(monkeypatch):
    calls = []
    monkeypatch.setattr(viewports_mod, "authoritative_floor_plan_viewports", lambda *a, **k: calls.append(1) or [])
    data, sha = _sheet()
    doc = fitz.open(stream=data, filetype="pdf")
    try:
        page = doc[0]
        assert selected_view_opening_words(page, page.get_text("words"), "KITCHEN", source_sha256=sha, page_index=0) == ()
    finally:
        doc.close()
    assert calls == []


def _review(monkeypatch, data, sha):
    seen = []
    real = rings_mod.build_layered_wall_doorway_room_rings

    def spy(*args, **kwargs):
        seen.append(tuple(kwargs.get("source_opening_words", ())))
        return real(*args, **kwargs)

    monkeypatch.setattr(rings_mod, "build_layered_wall_doorway_room_rings", spy)
    monkeypatch.setattr(viewports_mod, "authoritative_floor_plan_viewports",
                        lambda page, page_number: [SimpleNamespace(bounding_box=VIEW_A),
                                                   SimpleNamespace(bounding_box=VIEW_B)])
    doc = fitz.open(stream=data, filetype="pdf")
    try:
        review_original_section_quantity(doc, source_sha256=sha, page_id="1", room_label="KITCHEN", family="floor")
    finally:
        doc.close()
    return seen


def test_runtime_passes_the_sections_own_view_notes_to_the_ring_builder(monkeypatch):
    data, sha = _sheet(note_in_a=True, note_in_b=True)
    seen = _review(monkeypatch, data, sha)
    # the runtime's own ring build carries exactly view A's note; no build anywhere carries view B's
    assert len(seen[0]) == 1 and seen[0][0].bbox_pdf_pts[2] <= VIEW_A[2]
    assert all(word.bbox_pdf_pts[0] < VIEW_B[0] for words in seen for word in words)


@pytest.mark.parametrize("note_in_b", [False, True])
def test_runtime_rings_are_unchanged_without_evidence_in_the_sections_view(monkeypatch, note_in_b):
    data, sha = _sheet(note_in_b=note_in_b)
    seen = _review(monkeypatch, data, sha)
    assert seen and all(words == () for words in seen)
    baseline = rings_mod.build_layered_wall_doorway_room_rings  # spy still active: compare with a direct call
    doc = fitz.open(stream=data, filetype="pdf")
    try:
        drawings = doc[0].get_drawings()
    finally:
        doc.close()
    a = baseline(drawings, source_sha256=sha, page_index=0)
    b = baseline(drawings, source_sha256=sha, page_index=0, source_opening_words=())
    assert [(r.status, r.bbox_pdf_pts, r.reason_codes) for r in a.rings] == [(r.status, r.bbox_pdf_pts, r.reason_codes) for r in b.rings]
