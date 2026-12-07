"""Open-passage evidence read from the page's own text through build_from_pdf_bytes (opt-in), on real PDF bytes.

Upright and rotated pages: drawings and text lines come from the same page object, so their frames agree.
"""
import hashlib

import fitz
import pytest

from pb_layered_wall_doorway_room_ring_shadow import (
    EvidenceResolutionStatus,
    build_from_pdf_bytes,
    source_opening_words_from_page,
)

WALL_LAYER = "Enclosure_WallInternal"


def _pdf(text=None, rotation=0, text_at=(50.0, 50.0), vertical=False):
    doc = fitz.open()
    page = doc.new_page(width=200, height=200)
    ocg = doc.add_ocg(WALL_LAYER)
    rects = [(0, 0, 100, 2), (0, 98, 100, 100), (0, 2, 2, 98), (98, 2, 100, 98),  # closed 100 x 100 room
             (49, 2, 51, 30), (49, 70, 51, 98)]                                     # partition cut y 30..70
    for r in rects:
        page.draw_rect(fitz.Rect(*r), color=(0, 0, 0), fill=(0, 0, 0), oc=ocg)
    if text:
        x, y = text_at
        if vertical:
            page.insert_text(fitz.Point(x + 1.5, y + 14), text, fontsize=4, rotate=90)
        else:
            page.insert_text(fitz.Point(x - 12, y + 1.5), text, fontsize=4)
    if rotation:
        page.set_rotation(rotation)
    data = doc.tobytes()
    doc.close()
    return data, hashlib.sha256(data).hexdigest()


def _candidates(data, sha, **kw):
    result = build_from_pdf_bytes(data, source_sha256=sha, page_index=0, **kw)
    return [r for r in result.rings if r.status is EvidenceResolutionStatus.CANDIDATE]


@pytest.mark.parametrize("rotation", [0, 90])
def test_printed_opening_note_on_the_cut_makes_one_room_only_when_asked_to_read_it(rotation):
    data, sha = _pdf("OPENING", rotation=rotation)
    assert _candidates(data, sha) == []                                      # default: text is not read
    assert len(_candidates(data, sha, read_source_opening_text=True)) == 1


@pytest.mark.parametrize("rotation", [0, 90])
def test_vertical_square_set_note_is_read(rotation):
    data, sha = _pdf("2110 SQ. SET OPENING", rotation=rotation, vertical=True)
    assert len(_candidates(data, sha, read_source_opening_text=True)) == 1


@pytest.mark.parametrize("text,at", [("KITCHEN", (50.0, 50.0)), (None, (50.0, 50.0)), ("OPENING", (80.0, 50.0))])
def test_no_opening_note_on_the_cut_keeps_baseline_abstention(text, at):
    data, sha = _pdf(text, text_at=at)
    assert _candidates(data, sha, read_source_opening_text=True) == []


def test_words_are_bound_to_the_page_they_were_read_from():
    data, sha = _pdf("OPENING")
    doc = fitz.open(stream=data, filetype="pdf")
    words = source_opening_words_from_page(doc[0], source_sha256=sha, page_index=0)
    doc.close()
    assert [(w.text, w.source_sha256, w.page_index) for w in words] == [("OPENING", sha, 0)]


def test_wrong_digest_still_abstains_before_any_text_is_read():
    data, _sha = _pdf("OPENING")
    result = build_from_pdf_bytes(data, source_sha256="00" * 32, page_index=0, read_source_opening_text=True)
    assert result.status is EvidenceResolutionStatus.ABSTAINED and not result.rings


def _two_cut_pdf(horizontal_bands, notes):
    """A 100 x 100 room with two parallel partitions, each cut over a 16 pt span; ``notes`` are (point, text, size, lh)."""
    doc = fitz.open()
    page = doc.new_page(width=200, height=200)
    ocg = doc.add_ocg(WALL_LAYER)
    rects = [(0, 0, 100, 2), (0, 98, 100, 100), (0, 2, 2, 98), (98, 2, 100, 98)]
    for c in (39, 57):
        if horizontal_bands:
            rects += [(2, c, 42, c + 2), (58, c, 98, c + 2)]
        else:
            rects += [(c, 2, c + 2, 42), (c, 58, c + 2, 98)]
    for r in rects:
        page.draw_rect(fitz.Rect(*r), color=(0, 0, 0), fill=(0, 0, 0), oc=ocg)
    for (x, y), text, size, lh in notes:
        page.insert_text(fitz.Point(x, y), text, fontsize=size, lineheight=lh)
    data = doc.tobytes()
    doc.close()
    return data, hashlib.sha256(data).hexdigest()


def _blocks(data):
    doc = fitz.open(stream=data, filetype="pdf")
    try:
        return [[" ".join(s["text"] for s in line["spans"]) for line in b.get("lines", ())]
                for b in doc[0].get_text("dict")["blocks"] if b.get("lines")]
    finally:
        doc.close()


def test_one_note_wrapped_over_two_lines_and_two_cuts_vouches_for_neither():
    # tightly wrapped: "OPENING" reads as over the upper cut and "NO DOOR" over the lower one, but it is one note
    data, sha = _two_cut_pdf(True, [((42.0, 48.0), "OPENING\nNO DOOR", 4, 1.2)])
    assert _blocks(data) == [["OPENING", "NO DOOR"]]
    assert _candidates(data, sha, read_source_opening_text=True) == []


def test_a_single_line_note_reaching_two_cuts_vouches_for_neither():
    # a long note centred near the left cut but whose box reaches the right cut; the right cut has its own note
    long_note = ((30.0, 51.5), "CASED OPENING", 4, 1.0)
    right = ((55.5, 51.5), "ARCH", 2.5, 1.0)
    data, sha = _two_cut_pdf(False, [long_note, right])
    assert _candidates(data, sha, read_source_opening_text=True) == []


def test_one_short_note_on_each_cut_opens_both():
    data, sha = _two_cut_pdf(False, [((37.5, 51.0), "ARCH", 2.5, 1.0), ((55.5, 51.0), "ARCH", 2.5, 1.0)])
    assert len(_candidates(data, sha, read_source_opening_text=True)) == 1
    assert _candidates(data, sha) == []
