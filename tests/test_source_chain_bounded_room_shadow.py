"""Rooms sized by printed dimension chains and bounded by drawn walls (pb_source_chain_bounded_room_shadow).

Synthetic sheets at 1:100: a 2890 x 1900 room with 70 mm walls, printed chains above and to the left, and a room tag."""
from decimal import Decimal

import fitz
import pytest

import pb_source_chain_bounded_room_shadow as C
from pb_chain_room_ceiling_publication import publish_chain_room_ceilings

PT = 72.0 / 25.4 / 100.0          # pt per mm at 1:100
W, D, T = 2890.0, 1900.0, 70.0


def sheet(*, shift=(120.0, 120.0), open_side=None, label_on_open=None, divider=False, scale_text="SCALE 1 : 100",
          tag="[FLAT CEILING]", second_width=None, reverse=False, bottom_gap=None, finishes=(),
          neighbour=None, neighbour_door=True, neighbour_closed=True):
    doc = fitz.open()
    page = doc.new_page(width=600, height=500)
    ox, oy = shift

    def at(x, y):
        return ox + x * PT, oy + y * PT

    walls = {"T": (0, 0, W + 2 * T, T), "B": (0, D + T, W + 2 * T, D + 2 * T),
             "L": (0, 0, T, D + 2 * T), "R": (W + T, 0, W + 2 * T, D + 2 * T)}
    if bottom_gap:                     # a run of the bottom wall left out (a shower annex, or a door if labelled)
        g0, g1 = bottom_gap
        x0, y0, x1, y1 = walls.pop("B")
        page.draw_rect(fitz.Rect(*at(x0, y0), *at(g0, y1)), color=None, fill=(0, 0, 0))
        page.draw_rect(fitz.Rect(*at(g1, y0), *at(x1, y1)), color=None, fill=(0, 0, 0))
    for side, (x0, y0, x1, y1) in walls.items():
        if side != open_side:
            page.draw_rect(fitz.Rect(*at(x0, y0), *at(x1, y1)), color=None, fill=(0, 0, 0))
    if divider:
        page.draw_rect(fitz.Rect(*at(T + 1400, T), *at(T + 1470, T + D)), color=None, fill=(0, 0, 0))
    if neighbour is not None:          # a 2500 mm room beside the right wall, closed by its own walls
        nx0, nx1 = W + 2 * T, W + 2 * T + 2500
        sides = [(nx0, 0, nx1, T), (nx0, D + T, nx1, D + 2 * T)] + ([(nx1, 0, nx1 + T, D + 2 * T)] if neighbour_closed else [])
        for x0, y0, x1, y1 in sides:
            page.draw_rect(fitz.Rect(*at(x0, y0), *at(x1, y1)), color=None, fill=(0, 0, 0))
    # horizontal chain above: 70 | 2890 | 70 (each figure centred on its segment)
    pos = 0.0
    figures = [(T, "70"), (W, f"{W:.0f}"), (T, "70")]
    texts = []
    for value, text in figures:
        cx = pos + value / 2
        texts.append((text, at(cx, -700), 0))
        pos += value
    if second_width:
        pos = 0.0
        for value, text in [(T, "70"), (second_width, f"{second_width:.0f}"), (T, "70")]:
            texts.append((text, at(pos + value / 2, -1100), 0))
            pos += value
    pos = 0.0
    for value, text in [(T, "70"), (D, f"{D:.0f}"), (T, "70")]:
        texts.append((text, at(-700, pos + value / 2), 90))
        pos += value
    texts.append((tag, at(T + W / 2, T + D / 2), 0))
    for n, word in enumerate(finishes):
        texts.append((word, at(T + W / 2 - 300, T + D / 2 + 300 + 200 * n), 0))
    for n, word in enumerate(neighbour or ()):
        texts.append((word, at(W + 2 * T + 1600, T + 400 + 250 * n), 0))
    if neighbour is not None and neighbour_door:
        texts.append(("870", at(W + 2 * T + 250, T + D / 2), 0))
    if label_on_open and bottom_gap:
        texts.append((label_on_open, at(sum(bottom_gap) / 2, D - 300), 0))
    elif label_on_open:
        x, y = {"R": (W + 1.5 * T, T + D / 2), "B": (T + W / 2, D + 1.5 * T)}[open_side]
        texts.append((label_on_open, at(x, y), 0))
    texts.append((scale_text, (450, 480), 0))
    for text, (x, y), rot in (reversed(texts) if reverse else texts):
        size = 6
        length = fitz.get_text_length(text, fontsize=size)
        if rot == 90:
            page.insert_text((x + size / 3, y + length / 2), text, fontsize=size, rotate=90)
        else:
            page.insert_text((x - length / 2, y + size / 3), text, fontsize=size)
    return doc.tobytes()


def rooms(pdf):
    with fitz.open(stream=pdf, filetype="pdf") as doc:
        return C.resolve_chain_bounded_rooms(doc[0])


def facts(pdf):
    return [(r.status, r.reason, r.width_mm, r.depth_mm, r.area_m2) for r in rooms(pdf)]


def test_a_walled_room_takes_its_two_printed_clear_sizes():
    assert facts(sheet()) == [(C.STATUS_RESOLVED, "printed_chain_rectangle_bounded_by_walls", W, D, Decimal("5.4910"))]


def test_an_open_corridor_end_without_an_opening_label_abstains():
    assert facts(sheet(open_side="R"))[0][:2] == (C.STATUS_ABSTAINED, "no_chain_rectangle_is_bounded_by_walls")


def test_a_doorway_is_an_open_side_with_its_printed_opening_label():
    assert facts(sheet(open_side="R", label_on_open="870"))[0][0] == C.STATUS_RESOLVED
    assert facts(sheet(open_side="R", label_on_open="NOTE"))[0][0] == C.STATUS_ABSTAINED


def test_a_wall_across_the_inside_means_it_is_not_one_room():
    assert facts(sheet(divider=True))[0][:2] == (C.STATUS_ABSTAINED, "no_chain_rectangle_is_bounded_by_walls")


def test_no_scale_or_a_scale_the_chains_do_not_agree_with_abstains():
    assert facts(sheet(scale_text="NOT TO SCALE"))[0][:2] == (C.STATUS_ABSTAINED, "no_single_scale_makes_the_chains")
    assert facts(sheet(scale_text="SCALE 1 : 50"))[0][:2] == (C.STATUS_ABSTAINED, "no_single_scale_makes_the_chains")


def test_a_title_scale_beside_an_unrelated_ratio_still_finds_the_chain_scale():
    # a "1:80 FALL" note is a ratio on the page, not the drawing's scale; only 1:100 makes the chains
    assert facts(sheet(scale_text="FALL 1:80 SCALE 1:100"))[0][0] == C.STATUS_RESOLVED


def test_two_printed_widths_that_both_fit_abstain_with_both_kept():
    got = rooms(sheet(second_width=2850.0))[0]                 # 40 mm apart: the drawing cannot tell them apart
    assert (got.status, got.reason) == (C.STATUS_ABSTAINED, "several_chain_rectangles_fit")
    assert got.alternatives == ((2850.0, 1900.0), (2890.0, 1900.0))
    # a printed width whose far side has no wall behind it is not the room
    assert facts(sheet(second_width=1500.0))[0][2:4] == (W, D)


def test_moving_the_drawing_or_reordering_its_text_keeps_the_same_room():
    here = facts(sheet())
    assert facts(sheet(shift=(200.0, 160.0))) == here
    assert facts(sheet(reverse=True)) == here


def test_no_tag_means_no_room_and_the_reader_does_not_change_its_inputs():
    pdf = sheet(tag="BEDROOM")
    assert rooms(pdf) == ()
    with fitz.open(stream=sheet(), filetype="pdf") as doc:
        words = doc[0].get_text("words")
        before = list(words)
        C.resolve_chain_bounded_rooms(doc[0], words=words)
        assert words == before


def test_a_two_line_tag_is_one_tag():
    lines = [(0, 10, 20, 15, "[RAKED", 1, 0, 0), (1, 16, 21, 21, "CEILING]", 2, 0, 0)]
    assert [t for t, _b in C.room_tags(lines)] == ["[RAKED CEILING]"]
    far = [(0, 10, 20, 15, "[RAKED", 1, 0, 0), (100, 16, 121, 21, "CEILING]", 2, 0, 0)]
    assert C.room_tags(far) == []


def test_the_raked_pitch_is_the_one_printed_over_the_raked_ceiling_note():
    words = lambda *ws: [(x0, y0, x1, y0 + 8, t, b, 0, i) for b, (x0, y0, x1, t) in enumerate(ws) for i in (0,)]
    note = [(461, 138, 487, "Raked", 9, 0, 0), (489, 138, 515, "ceiling", 9, 0, 1), (517, 138, 535, "over", 9, 0, 2)]
    note = [(x0, y0, x1, y0 + 10, t, b, l, i) for x0, y0, x1, t, b, l, i in note]
    over = (515, 88, 544, 104, "12.00°", 11, 0, 0)
    aside = (698, 107, 721, 120, "5.00°", 12, 0, 0)
    assert C.raked_pitch_degrees([[*note, over, aside]]) == 12.0
    assert C.raked_pitch_degrees([[*note, aside]]) is None                       # no pitch over the note
    both = (470, 80, 500, 96, "5.00°", 13, 0, 0)
    assert C.raked_pitch_degrees([[*note, over, both]]) is None                  # two pitches over it: abstain
    assert C.raked_pitch_degrees([[*note, over], [*note, (515, 88, 544, 104, "15.00°", 1, 0, 0)]]) is None
    assert words  # helper kept for readability


def test_ceiling_rows_carry_the_printed_area_the_pitch_and_the_owner_allowance():
    pdf = sheet()
    got = publish_chain_room_ceilings(pdf, project_id="p", workspace_id=1)
    ceilings = [x for x in got.quantities if x.family == "ceiling_lining"]
    assert got.status == "published" and len(ceilings) == 1 and len(got.customer_rows) == len(got.quantities) == 2
    q = ceilings[0]
    perimeter = 2 * (W + D) / 1000.0
    assert q.family == "ceiling_lining" and q.authority == "figured_dimension"
    assert q.value == pytest.approx(5.491 + perimeter * 0.01, abs=1e-3)
    assert q.metadata["measured_area_m2"] == pytest.approx(5.491) and q.metadata["ceiling_profile"] == "flat"
    assert {row["quantity_status"] for row in got.customer_rows} == {"To review"}
    # a raked tag with no section pitch is listed, not filled in
    raked = publish_chain_room_ceilings(sheet(tag="[RAKED CEILING]"), project_id="p", workspace_id=1)
    assert not [x for x in raked.quantities if x.family == "ceiling_lining"]
    assert any(m["reason"].startswith("no single roof pitch") for m in raked.not_published)
    # replay gives the same ids
    again = publish_chain_room_ceilings(pdf, project_id="p", workspace_id=1)
    assert [x.quantity_id for x in again.quantities] == [x.quantity_id for x in got.quantities]


def test_raked_area_is_the_plan_area_over_the_cosine_of_the_pitch():
    assert C.raked_area_m2(Decimal("5.4910"), 12.0) == Decimal("5.614")
    assert C.raked_area_m2(Decimal("5.4910"), 0.0) == Decimal("5.491")


def test_the_handoff_adds_chain_ceilings_beside_the_run_and_never_over_its_own_ceilings(tmp_path):
    import hashlib

    from tools import run_source_closed_project_handoff as handoff

    pdf = sheet()
    source = tmp_path / "plan.pdf"
    source.write_bytes(pdf)
    sha = hashlib.sha256(pdf).hexdigest()
    summary: dict = {}
    added = handoff._add_chain_room_ceilings(summary, pdf_path=source, output_dir=tmp_path, project_id="p",
                                             workspace_id=1, source_sha256=sha, family_runs=[], customer_rows=())
    runs, merged, rows, ceiling_rows, floor_rows = added
    assert [name for name, _run in runs] == ["ceiling_area", "floor_area"] and len(ceiling_rows) == 1 and floor_rows is None
    assert len(rows) == len(merged.quantities) == 2
    assert summary["chain_room_ceilings"]["added"] is True
    # a run that already has ceiling rows keeps them
    kept = handoff._add_chain_room_ceilings({}, pdf_path=source, output_dir=tmp_path, project_id="p", workspace_id=1,
                                            source_sha256=sha, family_runs=runs, customer_rows=rows)
    assert kept is None
    # a changed source is refused, and the run keeps what it has
    refused: dict = {}
    assert handoff._add_chain_room_ceilings(refused, pdf_path=source, output_dir=tmp_path, project_id="p", workspace_id=1,
                                            source_sha256="0" * 64, family_runs=[], customer_rows=()) is None
    assert refused["chain_room_ceilings"]["reason"].startswith("chain_room_ceilings_failed")


def test_a_room_that_goes_on_through_an_unlabelled_gap_is_not_this_rectangle():
    gap = (T + 1700, T + 2700)                      # 1000 mm of the bottom wall missing, mostly still walled
    assert facts(sheet(bottom_gap=gap))[0][:2] == (C.STATUS_ABSTAINED, "no_chain_rectangle_is_bounded_by_walls")
    assert facts(sheet(bottom_gap=gap, label_on_open="870"))[0][0] == C.STATUS_RESOLVED      # a labelled doorway
    assert facts(sheet(bottom_gap=(T + 1700, T + 1900)))[0][0] == C.STATUS_RESOLVED          # 200 mm: a joint, not a gap


def test_wall_mask_morphology_is_scipy_square_closing_and_opening():
    import numpy as np

    from pb_source_chain_bounded_room_shadow import _square

    a = np.zeros((9, 9), dtype=bool)
    a[4, 4] = True
    assert _square(a, 3, "any").sum() == 9 and _square(_square(a, 3, "any"), 3, "all").sum() == 1
    ndimage = pytest.importorskip("scipy.ndimage")
    rng = np.random.default_rng(7)
    for n in range(3, 14):
        for share in (0.1, 0.5, 0.9):
            m = rng.random((41, 37)) < share
            square = np.ones((n, n), dtype=bool)
            assert (_square(_square(m, n, "any"), n, "all") == ndimage.binary_closing(m, square)).all()
            assert (_square(_square(m, n, "all"), n, "any") == ndimage.binary_opening(m, square)).all()


def _floor_rows(pdf):
    from pb_chain_room_ceiling_publication import publish_chain_room_ceilings

    result = publish_chain_room_ceilings(pdf, project_id="p", workspace_id=1)
    return result, [q for q in result.quantities if q.family == "floor_finish_area"]


def test_one_printed_finish_word_inside_the_room_gives_one_floor_row_of_the_printed_size():
    result, floors = _floor_rows(sheet(finishes=("VINYL",)))
    assert [(q.value, q.metadata["finish_code"]) for q in floors] == [(5.491, "VINYL")]  # 2890 x 1900, no allowance
    assert [name for name, _run in result.family_runs] == ["ceiling_area", "floor_finish_area"]
    assert len(result.customer_rows) == 2


def test_no_finish_label_or_two_finishes_give_a_plain_floor_area_row_and_say_why():
    for finishes, why in (((), "no finish printed in the room and no labelled doorway"),
                          (("VINYL", "TILES"), "TILES and VINYL printed in the room"),
                          (("VINYL 4.5mm",), "no finish printed in the room and no labelled doorway")):
        result, floors = _floor_rows(sheet(finishes=finishes))
        plain = [q for q in result.quantities if q.family == "floor_area"]
        assert floors == [] and [q.value for q in plain] == [5.491]                 # one floor row, never two
        assert any(m["reason"].startswith(why) for m in result.not_published)
        assert [name for name, _run in result.family_runs] == ["ceiling_area", "floor_area"]


def test_the_floor_row_moves_with_the_drawing_and_keeps_its_id():
    pdf = sheet(finishes=("TILES",))
    _r, a = _floor_rows(pdf)
    _r, b = _floor_rows(pdf)
    _r, moved = _floor_rows(sheet(finishes=("TILES",), shift=(160.0, 140.0)))
    assert [q.quantity_id for q in a] == [q.quantity_id for q in b]
    assert [q.value for q in moved] == [q.value for q in a] and moved[0].quantity_id != a[0].quantity_id


def test_the_handoff_adds_the_floor_rows_beside_an_existing_floor_family(tmp_path):
    import hashlib

    from tools import run_source_closed_project_handoff as handoff

    pdf = sheet(finishes=("VINYL",))
    source = tmp_path / "plan.pdf"
    source.write_bytes(pdf)
    sha = hashlib.sha256(pdf).hexdigest()
    runs, merged, rows, ceilings, floors = handoff._add_chain_room_ceilings(
        {}, pdf_path=source, output_dir=tmp_path, project_id="p", workspace_id=1, source_sha256=sha,
        family_runs=[], customer_rows=())
    assert sorted(name for name, _run in runs) == ["ceiling_area", "floor_finish_area"]
    assert len(ceilings) == len(floors) == 1 and len(rows) == len(merged.quantities) == 2


def _floor(pdf):
    result = publish_chain_room_ceilings(pdf, project_id="p", workspace_id=1)
    rows = [q for q in result.quantities if q.family in ("floor_finish_area", "floor_area")]
    assert len(rows) == 1                                   # one floor row per room, never two
    return rows[0], result


def test_a_room_with_no_finish_takes_the_finish_of_the_room_its_doorway_opens_into():
    row, _r = _floor(sheet(neighbour=("VINYL",)))
    assert (row.family, row.metadata["finish_code"], row.value) == ("floor_finish_area", "VINYL", 5.491)
    assert "the room it opens off prints VINYL" in row.metadata["measurement_basis"]


@pytest.mark.parametrize("shift", [(120.0, 120.0), (200.0, 160.0)])
@pytest.mark.parametrize("non_door_label", ["NICHE", "0906"])
def test_non_door_opening_label_is_not_a_doorway_to_an_adjacent_finish(shift, non_door_label):
    with fitz.open(stream=sheet(shift=shift, neighbour=("VINYL",)), filetype="pdf") as doc:
        page = doc[0]
        room = C.resolve_chain_bounded_rooms(page)[0]
        x0, y0, x1, y1 = room.rect_pdf_pts
        page.insert_text((x0 + (x1-x0)/2, y0 + 8), non_door_label, fontsize=6)
        words = page.get_text("words")
        assert C.doorway_neighbour_finish_words(page, words, room) == (("R", ("VINYL",)),)


def test_the_room_s_own_printed_finish_wins_even_with_no_customer_row():
    row, result = _floor(sheet(neighbour=("VINYL",), finishes=("EPOXY",)))
    assert row.family == "floor_area"
    assert any("EPOXY printed in the room (no customer finish row)" in m["reason"] for m in result.not_published)


def test_no_doorway_two_finishes_next_door_or_an_open_space_next_door_give_a_plain_floor_area():
    for kwargs, why in ((dict(neighbour=("VINYL",), neighbour_door=False), "no labelled doorway"),
                        (dict(neighbour=("VINYL", "TILES")), "the rooms it opens off print TILES and VINYL"),
                        (dict(neighbour=("VINYL",), neighbour_closed=False), "could not be closed off")):
        row, result = _floor(sheet(**kwargs))
        assert row.family == "floor_area", kwargs
        assert any(why in m["reason"] for m in result.not_published), (kwargs, result.not_published)


def test_live_chain_ceiling_fallback_scopes_rows_and_preserves_existing(tmp_path):
    from hashlib import sha256
    from pb_chain_room_ceiling_publication import project_scoped_chain_ceiling_rows
    from pb_source_floor_plan_page_scope import SourceFloorPlanPageScope, SourceFloorPlanPageDecision, FLOOR_PLAN, NOT_FLOOR_PLAN
    with fitz.open(stream=sheet(), filetype="pdf") as doc, fitz.open(stream=sheet(shift=(160, 140)), filetype="pdf") as extra:
        doc.insert_pdf(extra)
        payload = doc.tobytes()
    path = tmp_path / "source.pdf"
    path.write_bytes(payload)
    scope = SourceFloorPlanPageScope((SourceFloorPlanPageDecision(0, FLOOR_PLAN, "bound", sheet_role="floor_plan"),
                                      SourceFloorPlanPageDecision(1, NOT_FLOOR_PLAN, "bound", sheet_role="detail")),
                                     (0, 1), (0,), (1,))
    kw = dict(source_sha256=sha256(payload).hexdigest(), source_scope=scope, selected_page_indices=(0, 1),
              project_id="p", workspace_id=1, existing_rows=())
    rows = project_scoped_chain_ceiling_rows(path, **kw)
    assert len(rows) == 1 and str(rows[0]["source_page"]) == "1"
    assert rows[0]["quantity_status"] == "To review" and rows[0]["quantity_family"] == "ceiling_lining"
    assert project_scoped_chain_ceiling_rows(path, **{**kw, "existing_rows": rows}) == ()
    assert project_scoped_chain_ceiling_rows(path, **{**kw, "source_sha256": "0" * 64}) == ()
    assert project_scoped_chain_ceiling_rows(path, **{**kw, "selected_page_indices": (1,)}) == ()
    assert project_scoped_chain_ceiling_rows(path, **{**kw, "source_scope": None}) == ()

    from dataclasses import replace
    floor, detail = scope.decisions
    legend_scope = replace(scope, decisions=(replace(floor, view_types=("floor_plan",), viewport_types=("legend",), is_mixed_sheet=True), detail))
    assert project_scoped_chain_ceiling_rows(path, **{**kw, "source_scope": legend_scope}) == rows
    mixed_scope = replace(scope, decisions=(replace(floor, view_types=("floor_plan", "elevation"), is_mixed_sheet=True), detail))
    assert project_scoped_chain_ceiling_rows(path, **{**kw, "source_scope": mixed_scope}) == ()


def test_pattern_finish_requires_independent_labelled_grids_and_never_inherits_conflicting_vinyl():
    from pb_chain_room_ceiling_publication import _floor_choice
    def sample(labels):
        with fitz.open(stream=sheet(neighbour=("VINYL",)),filetype="pdf") as doc:
            page=doc[0]
            room=C.resolve_chain_bounded_rooms(page)[0]
            def grid(bounds,pitch):
                a,b,c,d=bounds
                for x in range(1,int((c-a)/pitch)):
                    page.draw_line((a+x*pitch,b),(a+x*pitch,d),color=(.65,.65,.65),width=.35)
                for y in range(1,int((d-b)/pitch)):
                    page.draw_line((a,b+y*pitch),(c,b+y*pitch),color=(.65,.65,.65),width=.35)
            a,b,c,d=room.rect_pdf_pts
            grid((a+2,b+2,c-2,d-2),12)
            for (x,y),label in zip(((360,100),(360,290),(510,390)),labels):
                grid((x-44,y-44,x+44,y+44),12)
                page.insert_text((x-8,y+2),label,fontsize=6)
            words=page.get_text("words")
            return C.room_pattern_finish(page,words,room)
    actual=sample(("TILES","TILES"))
    assert actual and actual[0]=="TILES",actual
    assert len(actual[2])==2
    assert _floor_choice(((),(("R",("VINYL",)),),actual))[0][0]=="TILES"
    for labels in (("TILES",),("TILES","VINYL"),("TILES","TILES","VINYL")):
        ambiguous=sample(labels)
        assert ambiguous and ambiguous[0]=="",(labels,ambiguous)
        assert _floor_choice(((),(("R",("VINYL",)),),ambiguous))[0] is None
    # Existing explicitly printed finish still takes precedence.
    assert _floor_choice((("VINYL",),(),actual))[0][0]=="VINYL"


def test_original_lot16_ensuite_pattern_seals_once_without_changing_wir():
    import os,hashlib
    from pathlib import Path
    path=Path(os.environ.get("PLANREADER_LOT16_ORIGINAL_PDF", "documents/sources/1. Construction Plans - Lot 16 Power (REV E).pdf"))
    if not path.is_file():
        if "PLANREADER_LOT16_ORIGINAL_PDF" in os.environ:
            pytest.fail("explicit original source missing")
        pytest.skip("original private PDF unavailable; not a source acceptance pass")
    payload=path.read_bytes()
    assert hashlib.sha256(payload).hexdigest()=="10109b4b6e85e6e27af81f6399ce4b92abfdba80f87dc69dd5887bd6f3a65844"
    r=publish_chain_room_ceilings(payload,project_id="lot16-finish-source",workspace_id=1,
                                  room_page_indices=(2,),pitch_page_indices=(6,))
    ens=[q for q in r.quantities if q.metadata.get("location")=="ENS" and q.family in ("floor_area","floor_finish_area")]
    assert len(ens)==1 and ens[0].family=="floor_finish_area" and ens[0].metadata["finish_code"]=="TILES"
    assert ens[0].value==pytest.approx(7.181)
    proof=ens[0].metadata["source_floor_pattern_evidence"]
    assert len(proof["room_grids"])==2 and len(proof["labelled_grids"])>=2
    assert ens[0].metadata["source_floor_pattern_evidence_id"] in ens[0].evidence_ids
    assert [(q.value,q.metadata["finish_code"]) for q in r.quantities if q.family=="floor_finish_area" and q.metadata.get("location")=="WIR"]==[(2.948,"VINYL")]
    assert len([q for q in r.customer_rows if q["quantity_id"]==ens[0].quantity_id])==1
    from pb_chain_room_ceiling_publication import admit_disjoint_chain_floor_rows
    admitted = admit_disjoint_chain_floor_rows(r.customer_rows, ())
    assert [(x["quantity"], x["location"]) for x in admitted if x["location"] in ("ENS", "WIR")] == [(7.181,"ENS"),(2.948,"WIR")]
    assert len([x for x in admitted if x["location"]=="WIR"]) == 1


@pytest.mark.parametrize("finish", ["TILES", "CARPET"])
def test_application_consumes_one_verified_chain_run_for_floor_and_ceiling(tmp_path, monkeypatch, finish):
    from types import SimpleNamespace
    from pb_migration_contracts import EvidenceResolutionStatus as Status
    from pb_source_floor_plan_page_scope import SourceFloorPlanPageScope, SourceFloorPlanPageDecision, FLOOR_PLAN
    import pb_auto_geometry_v1219 as auto
    import pb_chain_room_ceiling_publication as chain
    import pb_live_physical_net_wall_integration as live
    import pb_live_floor_area_customer_projection as floor_customer
    import pb_live_floor_area_quantity_publication as floor_quantities
    import pb_live_floor_finish_customer_projection as finish_customer
    import pb_live_ceiling_customer_projection as ceiling_customer
    import pb_live_ceiling_lining_integration as legacy
    import pb_source_floor_plan_page_scope as scopes
    path=tmp_path/'plan.pdf';path.write_bytes(sheet(finishes=(finish,)))
    scope=SourceFloorPlanPageScope((SourceFloorPlanPageDecision(0,FLOOR_PLAN,"bound",sheet_role="floor_plan"),),(0,),(0,),())
    claim=SimpleNamespace(status=Status.ABSTAINED,quantity_id=None,quantity_m2=None,source_pages=(),confidence=0.,reason_codes=("unresolved",))
    monkeypatch.setattr(scopes,"source_floor_plan_topology_scope",lambda *a,**k:scope)
    monkeypatch.setattr(live,"collect_live_physical_net_wall_claim",lambda *a,**k:claim)
    monkeypatch.setattr(floor_customer,"project_live_floor_area_customer_rows",lambda *a,**k:())
    monkeypatch.setattr(floor_quantities,"publish_live_floor_area_quantities",lambda *a,**k:())
    monkeypatch.setattr(floor_quantities,"publish_live_canonical_room_area_quantities",lambda *a,**k:())
    monkeypatch.setattr(finish_customer,"project_live_floor_finish_customer_rows",lambda *a,**k:())
    monkeypatch.setattr(ceiling_customer,"project_live_ceiling_customer_rows",lambda *a,**k:())
    monkeypatch.setattr(legacy,"collect_live_ceiling_lining_claims",lambda *a,**k:legacy.LiveCeilingLiningResult(Status.ABSTAINED,(),()))
    calls=[];original=chain.project_scoped_chain_surface_rows
    def counted(*a,**k):
        calls.append(1);return original(*a,**k)
    monkeypatch.setattr(chain,"project_scoped_chain_surface_rows",counted)
    app=SimpleNamespace(lquery=lambda *_:[dict(id=1,path=str(path))])
    pages=[dict(id=1,document_id=1,page_no=1,page_label="p1",page_type="Other",extracted_text="",selected=1)]
    auto._try_physical_net_wall_rows(app,1,pages,[])
    coverage=app._ag09_family_coverage_by_workspace[1]
    floors=[dict(zip(auto.TAKEOFF_ROW_FIELDS,r)) for r in app._live_floor_finish_takeoff_rows_by_workspace[1]]
    ceilings=[dict(zip(auto.TAKEOFF_ROW_FIELDS,r)) for r in app._live_ceiling_takeoff_rows_by_workspace[1]]
    areas=[dict(zip(auto.TAKEOFF_ROW_FIELDS,r)) for r in app._live_room_area_takeoff_rows_by_workspace[1]]
    assert len(ceilings)==1,coverage
    assert calls==[1]
    if finish=="TILES":
        assert len(floors)==1 and not areas,coverage
        assert floors[0]["finish_system"]=="Tiles"
        assert "chain_room_floor_finish_area_" in floors[0]["source_reference"]
        floor=floors[0]
    else:
        assert len(areas)==1 and not floors,coverage
        assert "chain_room_floor_area_" in areas[0]["source_reference"]
        floor=areas[0]
    assert floor["quantity"]==pytest.approx(5.491)
    assert floor["quantity_status"]=="To review" and floor["row_role"]=="floor_area"
    assert ceilings[0]["quantity"]==pytest.approx(5.587) and ceilings[0]["row_role"]=="ceiling_area"
    assert ceilings[0]["inclusion_status"]=="PROVISIONAL"
    auto._validate_auto_rows((*app._live_room_area_takeoff_rows_by_workspace[1],
                              *app._live_floor_finish_takeoff_rows_by_workspace[1],
                              *app._live_ceiling_takeoff_rows_by_workspace[1]),1)
    assert not coverage["family_gaps"].get("floor_finish") and not coverage["family_gaps"].get("ceiling")
    # Native floor evidence takes precedence: no duplicate chain floor output.
    native_floor={"origin":"AI","quantity_status":"To review","row_role":"floor_area",
        "quantity_family":"floor_area","section":"Floors","element":"Native floor area",
        "location":"Existing room","substrate":"Floor","quantity_id":"retained-native-floor",
        "source_reference":"native-floor-source","source_page":"1","quantity":5.4,"unit":"m2"}
    monkeypatch.setattr(floor_customer,"project_live_floor_area_customer_rows",lambda *a,**k:(native_floor,))
    auto._try_physical_net_wall_rows(app,1,pages,[])
    assert not app._live_floor_finish_takeoff_rows_by_workspace[1]
    assert len(app._live_room_area_takeoff_rows_by_workspace[1])==1
    assert len(app._live_ceiling_takeoff_rows_by_workspace[1])==1
    assert calls==[1,1]
    # Valid same-page disjoint native coverage must not suppress another
    # independently sealed chain floor. Keep the old row exactly.
    import hashlib
    native_scoped = {**native_floor, "source_sha256": hashlib.sha256(path.read_bytes()).hexdigest(),
                     "source_bbox": (1, 1, 2, 2)}
    monkeypatch.setattr(floor_customer,"project_live_floor_area_customer_rows",lambda *a,**k:(native_scoped,))
    auto._try_physical_net_wall_rows(app,1,pages,[])
    restored_areas=[dict(zip(auto.TAKEOFF_ROW_FIELDS,r)) for r in app._live_room_area_takeoff_rows_by_workspace[1]]
    restored_finishes=[dict(zip(auto.TAKEOFF_ROW_FIELDS,r)) for r in app._live_floor_finish_takeoff_rows_by_workspace[1]]
    assert restored_areas[0]["quantity"]==5.4
    assert len(restored_areas)+len(restored_finishes)==2
    assert (restored_finishes if finish=="TILES" else restored_areas[1:])[0]["quantity"]==pytest.approx(5.491)
    assert calls==[1,1,1]
    # A retained native finish also wins, and the ordinary row builder retains
    # its original finish system and inclusion status instead of raising TypeError.
    monkeypatch.setattr(floor_customer,"project_live_floor_area_customer_rows",lambda *a,**k:())
    native_finish={**native_floor,"quantity_family":"floor_finish_area","quantity_id":"retained-native-finish",
                   "finish_system":"Vinyl","inclusion_status":"INCLUSION"}
    monkeypatch.setattr(finish_customer,"project_live_floor_finish_customer_rows",lambda *a,**k:(native_finish,))
    auto._try_physical_net_wall_rows(app,1,pages,[])
    retained=[dict(zip(auto.TAKEOFF_ROW_FIELDS,r)) for r in app._live_floor_finish_takeoff_rows_by_workspace[1]]
    assert len(retained)==1 and retained[0]["finish_system"]=="Vinyl" and retained[0]["quantity"]==5.4
    assert len(app._live_ceiling_takeoff_rows_by_workspace[1])==1
    assert not app._live_room_area_takeoff_rows_by_workspace[1]
    assert calls==[1,1,1,1]
    assert "original_installation_claim_unavailable" in app._ag09_family_coverage_by_workspace[1]["floor_installation_costing_gaps"]
    # Exercise the actual Analyse row insertion seam with a producer result.
    # Geometry and independent source coverage are tested in the dedicated
    # native-PDF tests, not manufactured by this caller.
    import pb_live_floor_installation_costing as install
    def priced(**kw):
        assert kw["verified_native_rows"]==(native_finish,)
        return ({"quantity":5.612,"location":"Existing room","finish_system":"Vinyl",
                 "source_page":"1","receipt_id":"installation-test-receipt",
                 "proof":{"clear_quantity_id":"retained-native-finish"}},),()
    monkeypatch.setattr(install,"project_live_floor_installation_work",priced)
    auto._try_physical_net_wall_rows(app,1,pages,[])
    final=[dict(zip(auto.TAKEOFF_ROW_FIELDS,r)) for r in app._live_floor_finish_takeoff_rows_by_workspace[1]]
    assert len(final)==2
    assert final[0]["quantity"]==5.4 and final[0]["row_role"]=="floor_area"
    assert final[1]["quantity"]==5.612 and final[1]["row_role"]==""
    assert final[1]["quantity_status"]=="To review" and final[1]["rate_per_unit"]==0
    assert final[1]["inclusion_status"]=="PROVISIONAL"
    auto._validate_auto_rows(app._live_floor_finish_takeoff_rows_by_workspace[1],1)

    def duplicate(**kw):
        work, gaps = priced(**kw)
        return work + work, gaps
    monkeypatch.setattr(install, "project_live_floor_installation_work", duplicate)
    auto._try_physical_net_wall_rows(app,1,pages,[])
    retained=[dict(zip(auto.TAKEOFF_ROW_FIELDS,r)) for r in app._live_floor_finish_takeoff_rows_by_workspace[1]]
    assert len(retained)==1 and retained[0]["row_role"]=="floor_area"
    coverage=app._ag09_family_coverage_by_workspace[1]
    assert not coverage.get("floor_installation_costing_reviews")
    assert "floor_installation_costing_projection_failed:ValueError" in coverage["floor_installation_costing_gaps"]

    native_ceiling={**native_scoped, "quantity_family":"ceiling_lining",
        "quantity_id":"retained-native-ceiling", "row_role":"ceiling_area",
        "element":"Native ceiling lining", "substrate":"Ceiling", "quantity":3.2}
    monkeypatch.setattr(ceiling_customer,"project_live_ceiling_customer_rows",lambda *a,**k:(native_ceiling,))
    auto._try_physical_net_wall_rows(app,1,pages,[])
    ceilings=[dict(zip(auto.TAKEOFF_ROW_FIELDS,r)) for r in app._live_ceiling_takeoff_rows_by_workspace[1]]
    assert len(ceilings)==2
    assert sorted(r["quantity"] for r in ceilings)==pytest.approx([3.2,5.587])
    monkeypatch.setattr(ceiling_customer,"project_live_ceiling_customer_rows",
                        lambda *a,**k:(dict(native_ceiling,source_page="2"),))
    auto._try_physical_net_wall_rows(app,1,pages,[])
    ceilings=[dict(zip(auto.TAKEOFF_ROW_FIELDS,r)) for r in app._live_ceiling_takeoff_rows_by_workspace[1]]
    assert len(ceilings)==1 and ceilings[0]["quantity"]==3.2

    # A verified layered issuer is only reached after all native and chain
    # ceiling routes are empty. The producer-level seal is exercised in
    # test_scoped_workspace_ceiling_reuses_one_plan_and_the_same_sealed_issuer.
    import pb_layered_plan_publication as layered
    layered_calls=[]
    layered_row={**native_ceiling,"quantity_id":"layered-ceiling-receipt",
                 "source_reference":"layered-ceiling-receipt","quantity":12.3,
                 "element":"Flat ceiling area, whole building (frame, plus allowance)","row_role":""}
    def layered_fallback(*a,**k):
        layered_calls.append(k["selected_page_indices"])
        return (layered_row,)
    monkeypatch.setattr(layered,"project_scoped_layered_ceiling_rows",layered_fallback)
    monkeypatch.setattr(chain,"project_scoped_chain_surface_rows",lambda *a,**k:())
    monkeypatch.setattr(ceiling_customer,"project_live_ceiling_customer_rows",lambda *a,**k:())
    auto._try_physical_net_wall_rows(app,1,pages,[])
    ceilings=[dict(zip(auto.TAKEOFF_ROW_FIELDS,r)) for r in app._live_ceiling_takeoff_rows_by_workspace[1]]
    assert len(ceilings)==1 and ceilings[0]["quantity"]==12.3 and ceilings[0]["quantity_status"]=="To review"
    assert len(layered_calls)==1
    monkeypatch.setattr(ceiling_customer,"project_live_ceiling_customer_rows",lambda *a,**k:(native_ceiling,))
    auto._try_physical_net_wall_rows(app,1,pages,[])
    ceilings=[dict(zip(auto.TAKEOFF_ROW_FIELDS,r)) for r in app._live_ceiling_takeoff_rows_by_workspace[1]]
    assert len(ceilings)==1 and ceilings[0]["quantity"]==3.2 and len(layered_calls)==1

    # A resolved gross host with unresolved feature geometry is not an
    # invitation to substitute a flat whole-building fallback.
    def unresolved_feature(*a,**k):
        k["review_sink"].append({"reason":"native_ceiling_feature_present_but_composition_unresolved",
            "source_ceiling_review":{"source_sha256":hashlib.sha256(path.read_bytes()).hexdigest(),
                                     "measurement_authorized":False}})
        return ()
    monkeypatch.setattr(chain,"project_scoped_chain_surface_rows",unresolved_feature)
    monkeypatch.setattr(ceiling_customer,"project_live_ceiling_customer_rows",lambda *a,**k:())
    auto._try_physical_net_wall_rows(app,1,pages,[])
    assert not app._live_ceiling_takeoff_rows_by_workspace[1]
    assert len(layered_calls)==1
    assert "native_ceiling_feature_present_but_composition_unresolved" in app._ag09_family_coverage_by_workspace[1]["family_gaps"]["ceiling"]


def test_flat_and_raked_ceiling_seals_keep_original_profile_and_section_witnesses():
    import hashlib
    from pb_migration_contracts import stable_contract_id
    with fitz.open(stream=sheet(tag="[RAKED CEILING]"), filetype="pdf") as doc:
        section = doc.new_page(width=600,height=500)
        section.insert_text((200,120),"Raked ceiling over",fontsize=10)
        section.insert_text((210,80),"12.00°",fontsize=10)
        section.insert_text((420,80),"5.00°",fontsize=10)
        payload = doc.tobytes()
    result = publish_chain_room_ceilings(payload,project_id="p",workspace_id=1,
                                         room_page_indices=(0,),pitch_page_indices=(1,))
    q, = [q for q in result.quantities if q.family=="ceiling_lining"]
    assert q.metadata["roof_pitch_degrees"]==12
    proof, = q.metadata["source_section_pitch_evidence"]
    assert proof["source_page"]=="2"
    assert proof["source_sha256"]==hashlib.sha256(payload).hexdigest()
    assert proof["pitch_word"][4]=="12.00°"
    pid, = q.metadata["source_section_pitch_evidence_ids"]
    assert pid==stable_contract_id("chain_ceiling_section_pitch",proof,digest_chars=32)
    assert pid in q.evidence_ids
    profile=q.metadata["source_ceiling_profile_evidence"]
    assert profile["source_page"]=="1" and profile["tag"]=="[RAKED CEILING]"
    assert q.metadata["source_ceiling_profile_evidence_id"] in q.evidence_ids
    assert not [q for q in publish_chain_room_ceilings(payload,project_id="p",workspace_id=1,
                 room_page_indices=(0,),pitch_page_indices=()).quantities if q.family=="ceiling_lining"]
    flat=publish_chain_room_ceilings(sheet(),project_id="p",workspace_id=1)
    q, = [q for q in flat.quantities if q.family=="ceiling_lining"]
    assert q.metadata["source_ceiling_profile_evidence"]["tag"]=="[FLAT CEILING]"
    assert q.metadata["source_section_pitch_evidence"]==()
    assert q.metadata["source_ceiling_profile_evidence_id"] in q.evidence_ids


def test_nonphysical_pitch_is_not_a_ceiling_measurement():
    note=((10,40,30,48,"Raked",1,0,0),(31,40,60,48,"ceiling",1,0,1))
    for word in ("0°","90°","99°"):
        assert C.raked_pitch_witnesses(((1,(*note,(15,20,32,28,word,2,0,0))),))==()


def test_original_lot16_flat_and_raked_seals_have_independent_source_witnesses():
    import os,hashlib
    from pathlib import Path
    path=Path(os.environ.get("PLANREADER_LOT16_ORIGINAL_PDF","documents/sources/1. Construction Plans - Lot 16 Power (REV E).pdf"))
    if not path.is_file():
        if "PLANREADER_LOT16_ORIGINAL_PDF" in os.environ:
            pytest.fail("explicit original source missing")
        pytest.skip("original private source unavailable")
    payload=path.read_bytes()
    assert hashlib.sha256(payload).hexdigest()=="10109b4b6e85e6e27af81f6399ce4b92abfdba80f87dc69dd5887bd6f3a65844"
    result=publish_chain_room_ceilings(payload,project_id="p",workspace_id=1,
                                        room_page_indices=(2,),pitch_page_indices=(6,))
    rows=[q for q in result.quantities if q.family=="ceiling_lining"]
    assert {q.metadata["ceiling_profile"] for q in rows}=={"flat","raked"}
    for q in rows:
        p=q.metadata["source_ceiling_profile_evidence"]
        assert p["source_page"]=="3" and p["source_sha256"]==hashlib.sha256(payload).hexdigest()
        assert q.metadata["source_ceiling_profile_evidence_id"] in q.evidence_ids
        if q.metadata["ceiling_profile"]=="raked":
            assert q.metadata["roof_pitch_degrees"]==12
            assert all(w["source_page"]=="7" and w["degrees"]==12 for w in q.metadata["source_section_pitch_evidence"])
            assert q.metadata["source_section_pitch_evidence_ids"]
        else:
            assert q.metadata["source_section_pitch_evidence"]==()
    ens,=[q for q in rows if q.metadata["location"]=="ENS"]
    assert ens.value==pytest.approx(7.471)

def test_chain_partial_floor_overlap_unknown_scope_and_unrepresented_evidence_veto():
    from types import SimpleNamespace
    from pb_chain_room_ceiling_publication import admit_disjoint_chain_floor_rows
    old = dict(quantity_id="old", quantity_family="floor_area", source_sha256="a"*64,
               source_page="1", source_bbox=(0,0,10,10), canonical_entity_ids=("old-room",))
    candidate = dict(old, quantity_id="new", quantity_family="floor_finish_area",
                     source_bbox=(10,0,20,10), canonical_entity_ids=("new-room",))
    assert admit_disjoint_chain_floor_rows((candidate,), (old,)) == (candidate,)
    for bad in (dict(old,source_bbox=None), dict(old,source_page="2"),
                dict(old,source_sha256="b"*64), dict(old,source_bbox=(9,0,11,10)),
                dict(old,canonical_entity_ids=("new-room",))):
        assert not admit_disjoint_chain_floor_rows((candidate,), (bad,))
    q = SimpleNamespace(abstained=False, blocking_reasons=(), quantity_id="unrepresented",
                        input_entity_ids=("unknown",))
    assert not admit_disjoint_chain_floor_rows((candidate,), (old,), source_evidence=(q,))
    q.input_entity_ids=("old-room",)
    assert admit_disjoint_chain_floor_rows((candidate,), (old,), source_evidence=(q,)) == (candidate,)
    q.blocking_reasons=("conflict",)
    assert not admit_disjoint_chain_floor_rows((candidate,), (old,), source_evidence=(q,))


def test_invalid_legacy_floor_quarantine_is_source_scoped_and_preserves_valid_rows():
    import json
    from pb_chain_room_ceiling_publication import quarantine_invalid_legacy_floor_rows
    fields=("row_role","quantity_status","source_reference","location","source_page","quantity","notes")
    qid="chain_room_floor_finish_area_example"
    invalid=("floor_area","Review","PB RoomFace v2","WIR","3",0.7,"")
    valid=("floor_area","Review","PB RoomFace v2","WIR","3",2.9,"")
    sealed=("floor_area","To review",qid,"WIR","3",2.948,json.dumps({"quantity":{"quantity_id":qid,"abstained":False},"source_trace":{"source_sha256":"a"*64,"source_page":"3"}}))
    coverage={"source_reports":[{"document_ids":[1],"page_indices":[2],"source_sha256":"a"*64}]}
    rows, _ = quarantine_invalid_legacy_floor_rows([invalid,valid],[],[sealed],[(invalid,1)],coverage,fields)
    assert rows==[valid] and coverage["invalid_legacy_floor_quarantine"][0]["rejected_quantity"]==0.7
    for records in ([],[(invalid,2)]):
        assert quarantine_invalid_legacy_floor_rows([invalid,valid],[],[sealed],records,coverage,fields)[0]==[invalid,valid]
    assert quarantine_invalid_legacy_floor_rows([invalid,valid],[],[],[(invalid,1)],coverage,fields)[0]==[invalid,valid]


def test_explicit_pitched_ceiling_has_own_section_pitch_and_sealed_surface():
    import math
    from pb_customer_output_verification import verify_sealed_customer_output
    with fitz.open(stream=sheet(tag="[PITCHED CEILING]"), filetype="pdf") as doc:
        section = doc.new_page(width=600,height=500)
        section.insert_text((200,120),"Pitched ceiling over",fontsize=10)
        section.insert_text((210,80),"20.00°",fontsize=10)
        # Explicitly different raked plane must not be borrowed.
        section.insert_text((400,120),"Raked ceiling over",fontsize=10)
        section.insert_text((410,80),"12.00°",fontsize=10)
        payload=doc.tobytes()
    got=publish_chain_room_ceilings(payload,project_id="p",workspace_id=1,
                                   room_page_indices=(0,),pitch_page_indices=(1,))
    q,=[q for q in got.quantities if q.family=="ceiling_lining"]
    assert q.metadata["ceiling_profile"]=="pitched"
    assert q.metadata["roof_pitch_degrees"]==20
    assert q.value==pytest.approx(5.491/math.cos(math.radians(20))+(2*(W+D)/1000)*.01, abs=.001)
    assert q.metadata["source_section_pitch_evidence"][0]["note_words"][0][4]=="Pitched"
    verify_sealed_customer_output(got.sealed_run,got.customer_rows)
    for pitch_pages in ((),):
        withheld=publish_chain_room_ceilings(payload,project_id="p",workspace_id=1,
                                   room_page_indices=(0,),pitch_page_indices=pitch_pages)
        assert not [q for q in withheld.quantities if q.family=="ceiling_lining"]
        assert [q for q in withheld.quantities if q.family=="floor_area"]


def test_pitched_ceiling_requires_own_exact_note_and_no_competing_angles():
    note=((10,40,30,48,"Pitched",1,0,0),(31,40,60,48,"ceiling",1,0,1))
    angle=(15,20,32,28,"20°",2,0,0)
    competing=(32,20,50,28,"15°",3,0,0)
    assert C.ceiling_pitch_witnesses(((1,(*note,angle)),),profile="pitched")[0].degrees==20
    assert not C.raked_pitch_witnesses(((1,(*note,angle)),))
    assert not C.ceiling_pitch_witnesses(((1,(*note,angle,competing)),),profile="pitched")
    lines=[(0,10,20,15,"[PITCHED",1,0,0),(1,16,21,21,"CEILING]",2,0,0)]
    assert [tag for tag,_ in C.room_tags(lines)]==["[PITCHED CEILING]"]


def test_original_lot16_skylight_retains_gross_host_review_without_false_net():
    import os,hashlib
    from pathlib import Path
    path=Path(os.environ.get("PLANREADER_LOT16_ORIGINAL_PDF","documents/sources/1. Construction Plans - Lot 16 Power (REV E).pdf"))
    if not path.is_file():
        if "PLANREADER_LOT16_ORIGINAL_PDF" in os.environ:
            pytest.fail("explicit original source missing")
        pytest.skip("original private source unavailable")
    payload=path.read_bytes()
    assert hashlib.sha256(payload).hexdigest()=="10109b4b6e85e6e27af81f6399ce4b92abfdba80f87dc69dd5887bd6f3a65844"
    result=publish_chain_room_ceilings(payload,project_id="p",workspace_id=1,
                                        room_page_indices=(2,),pitch_page_indices=(6,))
    review,=[m["source_ceiling_review"] for m in result.not_published
             if m.get("source_ceiling_review",{}).get("location")=="ENS"]
    assert review["ceiling_profile"]=="raked" and review["pitch_degrees"]==12
    assert review["gross_host_with_allowance_m2"]==pytest.approx(7.471)
    assert review["feature_mentions"][0]["label"]=="SKYLIGHT"
    assert not review["commercial_publishable"] and not review["measurement_authorized"]
    assert not [q for q in result.quantities if q.family=="ceiling_lining" and q.metadata.get("location")=="ENS"]
    from pb_source_closed_run_export import sealed_source_closed_run_from_dict
    from pb_customer_output_verification import verify_sealed_customer_output
    gross=review["gross_reference_row"]
    assert gross["quantity_family"]=="ceiling_gross_area" and gross["quantity"]==pytest.approx(7.471)
    assert gross["row_role"]=="reference_only" and gross["inclusion_status"]=="EXCLUSION"
    assert verify_sealed_customer_output(sealed_source_closed_run_from_dict(review["gross_reference_seal"]),
                                         (gross,)).verified_quantity_ids==(gross["quantity_id"],)
