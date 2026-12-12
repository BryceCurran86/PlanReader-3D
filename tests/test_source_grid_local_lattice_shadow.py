"""Shadow switch: judge each floor-tile lattice by its own overlapping lines (default off, 12 December 2026).

One sheet can carry several tile lattices in the same graphic state at different spacings, one per room. Pooled, a
line of one lattice can sit between two lines of another, so its pooled neighbours are not at its spacing and the
composite-room grid sidecar did not nominate it. With the switch on a line's neighbours are only the parallel
same-style lines whose extent overlaps it.
"""
from __future__ import annotations

import random

import pytest

from pb_wall_room_topology_stage_a import build_wall_graph_for_viewport
from pb_wall_room_topology_typed_negative_evidence import (
    KIND_GRID,
    collect_source_lineage_grid_evidence,
    collect_typed_semantic_evidence,
    source_grid_local_lattice_shadow,
)


def _line(name, x1, y1, x2, y2, index, *, width=0.24, layer=""):
    return {"id": name, "kind": "line", "x1": x1, "y1": y1, "x2": x2, "y2": y2, "path_index": index, "width": width,
            "stroke": (0.5, 0.5, 0.5), "fill": None, "layer": layer, "dashes": "[] 0"}


def lattice(tag, x0, x1, xs, y0, y1, ys, start, transform=lambda x, y: (x, y)):
    rows, index = [], start
    for n, y in enumerate(ys):
        rows.append(_line(f"{tag}-h{n}", *transform(x0, y), *transform(x1, y), index))
        index += 1
    for n, x in enumerate(xs):
        rows.append(_line(f"{tag}-v{n}", *transform(x, y0), *transform(x, y1), index))
        index += 1
    return rows


def sheet(transform=lambda x, y: (x, y), b_rows=(7.0, 17.0, 27.0, 37.0, 47.0, 57.0)):
    """Room A: 15 pt tiles at x 0-60. Room B: 10 pt tiles at x 100-200 whose rows fall between room A's rows."""
    a = lattice("a", 0.0, 60.0, (0.0, 15.0, 30.0, 45.0, 60.0), 0.0, 60.0, (0.0, 15.0, 30.0, 45.0, 60.0), 1000, transform)
    b = lattice("b", 100.0, 200.0, (100.0, 110.0, 120.0, 130.0, 140.0, 150.0), b_rows[0], b_rows[-1], b_rows, 2000,
                transform)
    thick = _line("wall", *transform(300.0, 300.0), *transform(340.0, 300.0), 3000, width=0.5, layer="WALL")
    thick["stroke"] = (0, 0, 0)
    return a + b + [thick]


def nominated(segments, on):
    graph = build_wall_graph_for_viewport(segments)
    with source_grid_local_lattice_shadow(on):
        atoms = collect_source_lineage_grid_evidence(graph, document_id="doc", page_id="page_1", viewport_id="vp1")
    by_edge = {edge["id"]: edge for edge in graph["edges"]}
    sources = set()
    for atom in atoms:
        edge = by_edge[atom.metadata["target_edge_id"]]
        lineage = edge.get("primitive_lineage") or {}
        sources.update(str(r.get("id")) for r in lineage.get("source_records") or ())
        assert atom.kind == KIND_GRID and atom.metadata["polarity"] == "opposing"
    return sources, atoms


def a_rows(sources):
    return {name for name in sources if name.startswith("a-h")}


def test_off_by_default_and_a_room_grid_between_another_rooms_rows_is_missed():
    segments = sheet()
    graph = build_wall_graph_for_viewport(segments)
    default = collect_source_lineage_grid_evidence(graph, document_id="doc", page_id="page_1", viewport_id="vp1")
    off, off_atoms = nominated(segments, False)
    assert [a.to_dict() for a in default] == [a.to_dict() for a in off_atoms]
    assert a_rows(off) != {f"a-h{n}" for n in range(5)}


def test_switch_on_nominates_every_row_of_both_rooms():
    on, _ = nominated(sheet(), True)
    assert {f"a-h{n}" for n in range(5)} <= on
    assert {f"b-h{n}" for n in range(6)} <= on


def test_one_regular_lattice_is_the_same_with_the_switch_on_or_off():
    one = lattice("a", 0.0, 60.0, (0.0, 15.0, 30.0, 45.0, 60.0), 0.0, 60.0, (0.0, 15.0, 30.0, 45.0, 60.0), 1000)
    wall = _line("wall", 300.0, 300.0, 340.0, 300.0, 3000, width=0.5, layer="WALL")
    off, off_atoms = nominated(one + [wall], False)
    on, on_atoms = nominated(one + [wall], True)
    assert off == on and [a.to_dict() for a in off_atoms] == [a.to_dict() for a in on_atoms]


def test_irregular_rows_stay_unproven_with_the_switch_on():
    irregular = lattice("a", 0.0, 60.0, (0.0, 15.0, 30.0, 45.0, 60.0), 0.0, 60.0, (0.0, 7.0, 19.0, 34.0, 55.0), 1000)
    wall = _line("wall", 300.0, 300.0, 340.0, 300.0, 3000, width=0.5, layer="WALL")
    on, _ = nominated(irregular + [wall], True)
    assert not a_rows(on)


def test_a_lone_same_style_line_with_no_overlapping_partner_is_not_grid():
    segments = sheet() + [_line("lone", 400.0, 22.5, 460.0, 22.5, 4000)]
    on, _ = nominated(segments, True)
    assert "lone" not in on


def test_wall_named_and_single_width_families_stay_unproven():
    named = [dict(s, layer="A-WALL-PARTITION") if s["id"].startswith(("a-", "b-")) else s for s in sheet()]
    assert not nominated(named, True)[0]
    single = [s for s in sheet() if s["id"] != "wall"]
    assert not nominated(single, True)[0]


def test_input_order_does_not_change_the_result():
    base, _ = nominated(sheet(), True)
    for seed in (1, 2, 3):
        shuffled = sheet()
        random.Random(seed).shuffle(shuffled)
        assert nominated(shuffled, True)[0] == base


@pytest.mark.parametrize("transform", [
    lambda x, y: (x + 500.0, y - 250.0),
    lambda x, y: (3.0 * x, 3.0 * y),
    lambda x, y: (-y, x),
])
def test_shift_scale_and_quarter_turn_do_not_change_which_lines_are_grid(transform):
    assert nominated(sheet(transform), True)[0] == nominated(sheet(), True)[0]


def test_replay_is_identical_and_the_graph_is_not_changed():
    segments = sheet()
    graph = build_wall_graph_for_viewport(segments)
    import copy
    before = copy.deepcopy(graph)
    with source_grid_local_lattice_shadow():
        first = collect_source_lineage_grid_evidence(graph, document_id="doc", page_id="page_1", viewport_id="vp1")
        second = collect_source_lineage_grid_evidence(graph, document_id="doc", page_id="page_1", viewport_id="vp1")
    assert graph == before
    assert [a.to_dict() for a in first] == [a.to_dict() for a in second]


def test_the_full_u2_classifier_is_not_changed_by_the_switch():
    graph = build_wall_graph_for_viewport(sheet())
    off = collect_typed_semantic_evidence(graph, document_id="doc", page_id="page_1", viewport_id="vp1")
    with source_grid_local_lattice_shadow():
        on = collect_typed_semantic_evidence(graph, document_id="doc", page_id="page_1", viewport_id="vp1")
    assert [a.to_dict() for a in off] == [a.to_dict() for a in on]


def test_the_switch_resets_and_needs_a_boolean():
    from pb_wall_room_topology_typed_negative_evidence import _LOCAL_LATTICE_SHADOW
    with source_grid_local_lattice_shadow():
        assert _LOCAL_LATTICE_SHADOW.get() is True
    assert _LOCAL_LATTICE_SHADOW.get() is False
    with pytest.raises(TypeError):
        with source_grid_local_lattice_shadow(1):
            pass


def test_a_short_piece_continuing_a_grid_row_across_a_small_break_is_grid():
    segments = sheet()
    row = next(s for s in segments if s["id"] == "a-h2")
    row["x2"] = 50.0
    stub = _line("a-h2-stub", 52.0, 30.0, 60.0, 30.0, 5000)       # 2 pt break, crosses only one vertical
    far = _line("a-h2-far", 66.0, 30.0, 70.0, 30.0, 5001)        # 6 pt past the stub: not a continuation
    off, _ = nominated(segments + [stub, far], False)
    on, atoms = nominated(segments + [stub, far], True)
    assert "a-h2-stub" not in off
    assert "a-h2-stub" in on and "a-h2-far" not in on
    assert any(row.get("collinear_continuation_of") == "a-h2"
               for a in atoms for row in a.metadata["feature_basis"]["source_lineage_grid_proof"]
               if row["source_primitive_id"] == "a-h2-stub")


def test_a_piece_on_another_row_coordinate_is_not_a_continuation():
    segments = sheet() + [_line("offset-stub", 61.0, 30.3, 66.0, 30.3, 5000)]
    on, _ = nominated(segments, True)
    assert "offset-stub" not in on


def test_the_handoff_and_the_all_roles_runner_pass_the_switch_only_when_asked(tmp_path, monkeypatch):
    import inspect
    import tools.run_source_closed_project_handoff as handoff
    from test_gpt3_owner_all_source_role_handoff import _fake_sources, module

    for function in (handoff.generate_project_handoff, handoff._generate_project_handoff_locked):
        assert inspect.signature(function).parameters["source_grid_local_lattice_shadow"].default is False
    seen = []
    monkeypatch.setattr(handoff, "_generate_project_handoff_locked", lambda **kwargs: seen.append(kwargs) or {})
    pdf = tmp_path / "plan.pdf"
    pdf.write_bytes(b"%PDF-1.4")
    for on in (False, True):
        handoff.generate_project_handoff(pdf_path=pdf, output_dir=tmp_path / f"out{on}", project_id="p", workspace_id=1,
                                         **({"source_grid_local_lattice_shadow": True} if on else {}))
    assert [("source_grid_local_lattice_shadow" in k) for k in seen] == [False, True]

    project, root, _docs = _fake_sources(tmp_path, monkeypatch)
    for on in (False, True):
        calls = []
        monkeypatch.setattr(module, "run_logged", lambda command, *a, calls=calls, **k: (calls.append(command), (1, "failed", {}))[1])
        module.produce_all_source_roles(project_id=project, source_dir=root, output_dir=tmp_path / f"replay{on}",
                                        **({"source_grid_local_lattice_shadow": True} if on else {}))
        assert calls and all(("--source-grid-local-lattice-shadow" in c) is on for c in calls)
