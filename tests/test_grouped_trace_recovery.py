import pb_source_grouped_trace_filter as m


def _stroke(layer="", color=(0.0, 0.0, 0.0), width=0.4, a=(0, 0), b=(10, 0)):
    return dict(
        layer=layer,
        type="s",
        fill=None,
        width=width,
        color=color,
        items=(("l", a, b),),
    )


def test_grouped_masks_preserve_source_and_named_wall(monkeypatch):
    def row(layer):
        return dict(layer=layer, type="s", fill=None, width=.4, color=(0., 0., 0.), items=(("l", (0, 0), (10, 0)),))
    original = (row("A-WALL"), row(""), row("A-EQUIPMENT"), row("A-DOOR-EQUIPMENT"))
    monkeypatch.setattr(m, "recover_ticked_dimension_ink", lambda d: {0, 1})
    monkeypatch.setattr(m, "recover_native_annotation_leader_paths", lambda d, w: {3})
    a, b, counts = m.blank_grouped_nonstructural_paths(original, original, original, [])
    assert a == b and len(a) == len(original)
    assert a[0] == original[0] and a[3] == original[3]
    assert not a[1]["items"] and not a[2]["items"]
    assert all(r["items"] for r in original)
    assert counts["dimension_ink"] == 1 and counts["equipment_layer"] == 1


def test_unaligned_masks_abstain():
    assert m.blank_grouped_nonstructural_paths(({},), (), (), []) == ((), (), {})


def test_cur_b01_hatch_green_rcp_review_only_walls_openings_retained():
    # 10 identical short anonymous hatch strokes (review-only motif)
    hatch = tuple(
        _stroke(layer="", a=(10.0 + i, 10.0), b=(20.0 + i, 20.0), width=0.35)
        for i in range(10)
    )
    green = _stroke(layer="", color=(0.05, 0.55, 0.05), a=(0, 0), b=(40, 0))
    rcp = _stroke(layer="A-RCP-DOWNLIGHT", a=(5, 5), b=(8, 8))
    hatch_layer = _stroke(layer="A-HATCH-PATTERN", a=(1, 1), b=(4, 4))
    wall = _stroke(layer="A-WALL", a=(0, 0), b=(200, 0), width=1.2)
    door = _stroke(layer="A-DOOR", a=(50, 0), b=(50, 20), width=0.8)
    # Unique short return — not a hatch family member
    unique_return = _stroke(layer="", a=(100, 100), b=(118, 100), width=0.5)

    original = hatch + (green, rcp, hatch_layer, wall, door, unique_return)
    out, _, counts = m.blank_grouped_nonstructural_paths(original, original, original, [])
    assert len(out) == len(original)
    hints = m.grouped_nonstructural_review_path_ids(original)
    assert len(hints["repeated_hatch_motif"]) == 10
    assert hints["owner_excluded_green_ink"] == {10}
    assert hints["rcp_equipment_layer"] == {11}
    assert hints["explicit_hatch_layer"] == {12}
    assert all(r["items"] for r in out)
    direct, _ = m.apply_grouped_trace_filter(original, hints)
    assert direct == original
    # Structural / opening retained
    wall_i = len(hatch) + 3
    door_i = len(hatch) + 4
    ret_i = len(hatch) + 5
    assert out[wall_i]["items"] and out[wall_i]["layer"] == "A-WALL"
    assert out[door_i]["items"] and out[door_i]["layer"] == "A-DOOR"
    assert out[ret_i]["items"], "unique short return must not be hatch-blanked"
    # Original immutable
    assert all(r["items"] for r in original)


def test_cur_b01_never_blanks_wall_named_green_or_hatch_layer_mislabel():
    # Explicit wall layer wins even if paint is green or name contains hatch token noise
    wall_green = _stroke(layer="A-WALL", color=(0.05, 0.55, 0.05), a=(0, 0), b=(100, 0))
    opening = _stroke(layer="A-WINDOW", a=(10, 0), b=(10, 30))
    original = (wall_green, opening)
    out, _, counts = m.blank_grouped_nonstructural_paths(original, original, original, [])
    assert out[0]["items"] and out[1]["items"]
    assert counts.get("owner_excluded_green_ink", 0) == 0

def test_cur_b01_ambiguous_structural_paths_retained(monkeypatch):
    monkeypatch.setattr(m,"recover_ticked_dimension_ink",lambda d:set())
    monkeypatch.setattr(m,"recover_native_annotation_leader_paths",lambda d,w:set())
    green = tuple(_stroke(color=(.05,.55,.05),a=(0,y),b=(100,y)) for y in (0,5))
    jambs = tuple(_stroke(a=(100*i,0),b=(100*i,10)) for i in range(8))
    ceiling = tuple(_stroke(layer="A-CEILING",a=(0,y),b=(100,y)) for y in (10,15))
    original = green + jambs + ceiling
    strict, expanded, _ = m.blank_grouped_nonstructural_paths(original,original,original,[])
    assert strict == expanded == original
    hints = m.grouped_nonstructural_review_path_ids(original)
    assert hints["owner_excluded_green_ink"] == {0,1}
    assert not hints["repeated_hatch_motif"]
    assert not hints["rcp_equipment_layer"]


def test_review_only_keys_cannot_blank_even_if_injected():
    hatch = tuple(
        _stroke(layer="", a=(10.0 + i, 10.0), b=(20.0 + i, 20.0), width=0.35)
        for i in range(10)
    )
    wall = _stroke(layer="A-WALL", a=(0, 0), b=(200, 0), width=1.2)
    original = hatch + (wall,)
    hints = m.grouped_nonstructural_review_path_ids(original)
    # Even if a caller merges review hints into apply_grouped_trace_filter,
    # nothing is blanked.
    out, counts = m.apply_grouped_trace_filter(original, hints)
    assert out == original
    assert all(v == 0 for v in counts.values())
    assert m._REVIEW_ONLY_GROUP_NAMES <= set(hints)
    assert not (m._REVIEW_ONLY_GROUP_NAMES & m._LIVE_BLANK_GROUP_ALLOWLIST)


def test_review_census_never_authorizes_live_mask():
    hatch = tuple(
        _stroke(layer="", a=(10.0 + i, 10.0), b=(20.0 + i, 20.0), width=0.35)
        for i in range(10)
    )
    census = m.grouped_nonstructural_review_census(
        hatch, page_index=6, source_sha256="a" * 64,
    )
    assert census["applies_to_live_wall_mask"] is False
    assert census["wall_authority"] is False
    assert census["measurement_authorized"] is False
    assert census["commercial_publishable"] is False
    assert census["mutates_canonical_walls_openings_rooms"] is False
    assert census["counts"]["repeated_hatch_motif"] == 10
    assert census["status"] == "CANDIDATE"
