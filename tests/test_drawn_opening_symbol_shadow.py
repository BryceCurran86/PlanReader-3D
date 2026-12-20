"""Openings drawn as plan symbols at a printed size (pb_drawn_opening_symbol_shadow, pb_drawn_opening_publication).

Synthetic sheets at 1:100 with 70 mm walls: a horizontal wall with one doorway, a door width label in the doorway's span,
the door's leaf drawn (or not), a printed dimension chain that proves the 1:100, and optional coded frames."""
import fitz
import pytest
from dataclasses import replace
from itertools import permutations

import pb_drawn_opening_symbol_shadow as S
from pb_drawn_opening_publication import publish_drawn_openings

PT = 72.0 / 25.4 / 100.0          # pt per mm at 1:100
T = 70.0
HEAD = (2100.0, "document_joinery_head_height_test")


def sheet(*, shift=(80.0, 160.0), gap=(1500.0, 2400.0), label="870", label_at=None, leaf="hinged", second_gap=None,
          frame=None, frame_label="2124 CRNR STACK", chain_label_copy=False, extra_text=(), reverse=False,
          parallel=False):
    """A 6000 mm wall with a doorway ``gap`` (mm from the wall's left end); the label sits 400 mm below the gap's middle."""
    doc = fitz.open()
    page = doc.new_page(width=900, height=600)
    ox, oy = shift

    def at(x, y):
        return ox + x * PT, oy + y * PT

    def wall(x0, y0, x1, y1):
        page.draw_rect(fitz.Rect(*at(x0, y0), *at(x1, y1)), color=None, fill=(0, 0, 0))

    cuts = sorted([gap] + ([second_gap] if second_gap else []))
    x = 0.0
    for g0, g1 in cuts:
        wall(x, 0, g0, T)
        x = g1
    wall(x, 0, 6000.0, T)
    wall(0, T, T, 3000.0)                                # side walls, so the band reads as a wall plan
    wall(6000.0 - T, T, 6000.0, 3000.0)
    g0, g1 = gap
    if leaf == "hinged":                                 # leaf drawn open, square to the wall from the left jamb
        page.draw_line(fitz.Point(*at(g0 + 15, T)), fitz.Point(*at(g0 + 15, T + 870)), color=(0, 0, 0), width=0.6)
    elif leaf == "sliding":                              # leaf along the wall, in the doorway
        page.draw_line(fitz.Point(*at(g0, T / 2)), fitz.Point(*at(g0 + 870, T / 2)), color=(0, 0, 0), width=0.6)
    if parallel:                                         # a second wall 1000 mm below with the same doorway and leaf
        wall(T, 1000.0, g0, 1000.0 + T)
        wall(g1, 1000.0, 6000.0 - T, 1000.0 + T)
        page.draw_line(fitz.Point(*at(g0 + 15, 1000.0 + T)), fitz.Point(*at(g0 + 15, 1000.0 + T + 870)),
                       color=(0, 0, 0), width=0.6)
    if second_gap:
        s0, _s1 = second_gap
        page.draw_line(fitz.Point(*at(s0 + 15, T)), fitz.Point(*at(s0 + 15, T + 870)), color=(0, 0, 0), width=0.6)
    if frame:                                            # two frame lines 90 mm apart, closed by walls at both ends
        f0, f1, fy = frame
        wall(f0 - 300, fy, f0, fy + 90)
        wall(f1, fy, f1 + 300, fy + 90)
        for y in (fy + 5, fy + 85):
            page.draw_line(fitz.Point(*at(f0, y)), fitz.Point(*at(f1, y)), color=(0, 0, 0), width=0.6)
    texts = []
    pos = 0.0                                            # horizontal chain above the wall: 70 | 1430 | 900 | 3530 | 70
    for value in (T, g0 - T, g1 - g0, 6000.0 - T - g1, T):
        texts.append((f"{value:.0f}", at(pos + value / 2, -700)))
        pos += value
    lx, ly = label_at if label_at is not None else ((g0 + g1) / 2, T + 400)
    if label:
        texts.append((label, at(lx, ly)))
    if frame:
        f0, f1, fy = frame
        texts.append((frame_label, at((f0 + f1) / 2, fy - 250)))
    if chain_label_copy:                                 # the label's text is also a chain figure (it is not a door)
        texts = [t for t in texts if t[0] != label]
    texts.extend(extra_text)
    texts.append(("SCALE 1:100", (700, 580)))
    for text, (x, y) in (reversed(texts) if reverse else texts):
        size = 6
        length = fitz.get_text_length(text, fontsize=size)
        page.insert_text((x - length / 2, y + size / 3), text, fontsize=size)
    return doc.tobytes()


def found(pdf):
    with fitz.open(stream=pdf, filetype="pdf") as doc:
        return S.find_drawn_openings(doc[0])


def doors(pdf):
    return [o for o in found(pdf) if o.kind == S.DOOR]


def test_a_hinged_door_is_the_one_wall_gap_of_its_printed_width_with_its_leaf_drawn():
    (door,) = doors(sheet())
    assert (door.status, door.leaf, door.axis, door.width_mm) == (S.STATUS_RESOLVED, "hinged", "horizontal", 870.0)
    x0, y0, x1, y1 = door.opening_box
    assert (x1 - x0) / PT == pytest.approx(900.0, abs=40) and (y1 - y0) / PT == pytest.approx(T, abs=30)


def test_a_sliding_door_has_its_leaf_along_the_wall():
    (door,) = doors(sheet(leaf="sliding", label="870 CSD"))
    assert (door.status, door.leaf, door.label) == (S.STATUS_RESOLVED, "sliding", "870 CSD")


def test_look_alikes_abstain_no_leaf_wrong_width_label_out_of_span_and_chain_figures():
    assert doors(sheet(leaf=None))[0].reason == "no_drawn_door_gap_of_the_printed_width"          # a plain gap
    assert doors(sheet(gap=(1500.0, 3200.0)))[0].status == S.STATUS_ABSTAINED                   # 1700 mm: not an 870 door
    assert doors(sheet(label_at=(4500.0, 400.0)))[0].status == S.STATUS_ABSTAINED                # label beside a solid wall
    assert doors(sheet(label_at=(1950.0, 2000.0)))[0].status == S.STATUS_ABSTAINED               # label far from the wall
    assert doors(sheet(label="900", chain_label_copy=True)) == []                                # a chain figure is no door
    assert doors(sheet(label="2400")) == []                                                      # not a door width


def test_two_drawn_doors_that_both_hold_the_label_tie_and_keep_both():
    """The label sits between two parallel walls, each with an 870 doorway under it: nearest is never chosen."""
    pdf = sheet(parallel=True, label_at=(1950.0, 535.0))
    (door,) = doors(pdf)
    assert (door.status, door.reason, len(door.candidates)) == (S.STATUS_ABSTAINED, "several_drawn_door_gaps_tie", 2)


def test_a_coded_opening_is_its_drawn_frame_of_the_coded_width():
    pdf = sheet(frame=(3000.0, 5400.0, 1500.0))
    (coded,) = [o for o in found(pdf) if o.kind == S.CODED]
    assert (coded.status, coded.width_mm, coded.height_mm) == (S.STATUS_RESOLVED, 2400.0, 2100.0)
    wrong = sheet(frame=(3000.0, 4500.0, 1500.0))                                                 # 1500 mm frame
    assert [o.status for o in found(wrong) if o.kind == S.CODED] == [S.STATUS_ABSTAINED]
    not_a_code = sheet(frame=(3000.0, 5400.0, 1500.0), frame_label="2124 NOTE")
    assert [o for o in found(not_a_code) if o.kind == S.CODED] == []


def test_the_result_moves_with_the_drawing_and_ignores_text_order_and_unrelated_text():
    base = doors(sheet())[0]
    moved = doors(sheet(shift=(130.0, 200.0)))[0]
    assert moved.status == base.status and moved.leaf == base.leaf
    assert [round(a - b, 1) for a, b in zip(moved.opening_box, base.opening_box)] == pytest.approx(
        [50.0, 40.0, 50.0, 40.0], abs=0.6)
    assert doors(sheet(reverse=True))[0] == base
    noisy = sheet(extra_text=(("KITCHEN", (500.0, 400.0)), ("1200", (600.0, 500.0))))
    assert [d for d in doors(noisy) if d.label == "870"][0] == base


def test_replay_is_identical_and_the_page_is_not_changed():
    pdf = sheet()
    with fitz.open(stream=pdf, filetype="pdf") as doc:
        before = doc[0].get_text("words")
        first, second = S.find_drawn_openings(doc[0]), S.find_drawn_openings(doc[0])
        assert first == second and doc[0].get_text("words") == before


@pytest.mark.parametrize("frame_label,element,opening_kind", [
    ("2124 STACK", "Opening (coded size)", "window or door (coded)"),
    ("2124 CRNR STACK", "Door", "door"),
])
def test_publication_issues_door_area_at_the_document_head_and_keeps_issued_openings(
        frame_label, element, opening_kind):
    # A generic coded frame must remain unclassified; the compound corner
    # stacker designation is the new source-owned door semantic. In either
    # case the original geometry and numeric area must be unchanged.
    pdf = sheet(frame=(3000.0, 5400.0, 1500.0), frame_label=frame_label)
    result = publish_drawn_openings(pdf, project_id="p", workspace_id=1, head_height=HEAD)
    values = sorted((q.metadata["element"], q.value) for q in result.quantities)
    assert values == [("Door", 1.827), (element, 5.04)]
    assert all(q.family == "opening_area" and q.metadata["commercial_projection_allowed"] for q in result.quantities)
    assert len(result.customer_rows) == 2 and result.family_runs[0][0] == "opening_area"
    door = next(q for q in result.quantities if q.metadata["label"] == "870")
    frame = next(q for q in result.quantities if q.metadata["label"] == frame_label)
    assert door.metadata["opening_kind"] == "door"
    assert frame.metadata["opening_kind"] == opening_kind
    assert door.quantity_id != frame.quantity_id
    kept = publish_drawn_openings(pdf, project_id="p", workspace_id=1, head_height=HEAD,
                                  existing_boxes={1: [door.metadata["opening_box_pt"]]})
    assert [q.metadata["element"] for q in kept.quantities] == [element]
    assert [q.quantity_id for q in kept.quantities] == [frame.quantity_id]
    assert [q.value for q in kept.quantities] == [5.04]
    assert any("an issued opening is drawn here" in m["reason"] for m in kept.not_published)
    again = publish_drawn_openings(pdf, project_id="p", workspace_id=1, head_height=HEAD)
    assert [q.quantity_id for q in again.quantities] == [q.quantity_id for q in result.quantities]


def test_without_a_corroborated_head_height_the_door_is_not_issued(monkeypatch):
    import pb_drawn_opening_publication as P

    monkeypatch.setattr(P, "document_head_height", lambda _pdf: None)
    result = publish_drawn_openings(sheet(), project_id="p", workspace_id=1)
    assert result.status == "abstained"
    assert any("no corroborated joinery head height" in m["reason"] for m in result.not_published)


def test_publication_quarantines_all_competing_opening_claims_independent_of_order(monkeypatch):
    from pb_drawn_opening_publication import _arbitrate_new_openings

    first = S.DrawnOpening(S.DOOR, "800", (1., 3., 4., 5.), S.STATUS_RESOLVED,
                           "source proof", 800., axis="horizontal", opening_box=(1., 1., 10., 2.), leaf="hinged")
    conflict = replace(first, label="900", label_box=(5., 3., 8., 5.), width_mm=900.)
    independent = replace(first, label_box=(31., 3., 34., 5.), opening_box=(30., 1., 40., 2.))
    for claims in permutations((first, conflict, first, independent)):
        accepted, kept, missing = _arbitrate_new_openings([(1, item) for item in claims], {})
        assert accepted == [(1, independent)]
        assert len(missing) == 2 and len(kept) == 1
    # Actual live publication uses the same arbitration before sealing rows.
    monkeypatch.setattr(S, "find_drawn_openings", lambda _: (first, conflict, independent))
    result = publish_drawn_openings(sheet(), project_id="p", workspace_id=1, head_height=HEAD)
    assert len(result.quantities) == 1
    assert result.quantities[0].metadata["opening_box_pt"] == list(independent.opening_box)
    assert len(result.not_published) == 2


def test_drawn_opening_arbitration_keeps_existing_rows_and_exact_duplicates():
    from pb_drawn_opening_publication import _arbitrate_new_openings

    item = S.DrawnOpening(S.DOOR, "800", (1., 3., 4., 5.), S.STATUS_RESOLVED,
                          "source proof", 800., axis="horizontal", opening_box=(1., 1., 10., 2.), leaf="hinged")
    accepted, kept, missing = _arbitrate_new_openings([(1, item), (1, item), (2, item)], {2: [item.opening_box]})
    assert accepted == [(1, item)] and len(kept) == 2 and not missing
    # Equal label, size and box are not exact observations if wall orientation differs.
    accepted, _, missing = _arbitrate_new_openings([(1, item), (1, replace(item, axis="vertical"))], {})
    assert not accepted and len(missing) == 2


def test_live_drawn_opening_bridge_preserves_issued_area_and_source_scope(tmp_path, monkeypatch):
    from hashlib import sha256
    from types import SimpleNamespace
    import pb_drawn_opening_publication as publication
    from pb_live_drawn_opening_customer_projection import project_live_drawn_opening_rows
    from pb_source_floor_plan_page_scope import SourceFloorPlanPageDecision, FLOOR_PLAN, NOT_FLOOR_PLAN

    payload = sheet(frame=(3000.0, 5400.0, 1500.0))
    path = tmp_path / "drawn.pdf"
    path.write_bytes(payload)
    digest = sha256(payload).hexdigest()
    monkeypatch.setattr(publication, "document_head_height", lambda _: HEAD)
    scope = SimpleNamespace(decisions=(SourceFloorPlanPageDecision(0, FLOOR_PLAN, "test"),))
    claim = SimpleNamespace(opening_quantity_evidence=(), canonical_openings=())
    kwargs = dict(source_path=path, source_sha256=digest, source_scope=scope,
                  selected_page_indices=(0,), claim=claim, existing_rows=(), workspace_id=1, project_id="p")
    rows = project_live_drawn_opening_rows(**kwargs)
    assert sorted(row["quantity"] for row in rows) == [1.827, 5.04]
    assert all(row["quantity_status"] == "To review" for row in rows)
    q = next(q for q in publication.publish_drawn_openings(payload, project_id="p", workspace_id=1).quantities
             if q.value == 1.827)
    old = SimpleNamespace(quantity_id="original-area", input_entity_ids=("original-door",))
    opening = SimpleNamespace(canonical_opening_id="original-door", source_sha256=digest, page_id="1",
                              source_geometries=(q.metadata["opening_box_pt"],))
    claim.opening_quantity_evidence = (old,)
    claim.canonical_openings = (opening,)
    kwargs["existing_rows"] = ({"quantity_id": "original-area", "quantity_family": "opening_area"},)
    assert [r["quantity"] for r in project_live_drawn_opening_rows(**kwargs)] == [5.04]
    opening.source_geometries = ()
    assert project_live_drawn_opening_rows(**kwargs) == ()
    kwargs["source_scope"] = SimpleNamespace(decisions=(SourceFloorPlanPageDecision(0, NOT_FLOOR_PLAN, "test"),))
    assert project_live_drawn_opening_rows(**kwargs) == ()
    kwargs["source_sha256"] = "0" * 64
    with pytest.raises(ValueError, match="digest mismatch"):
        project_live_drawn_opening_rows(**kwargs)
