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


def test_unowned_green_hatch_rcp_and_motif_retained():
    # Black anonymous hatch motif alone is NOT authenticated → retained.
    hatch = tuple(
        _stroke(layer="", a=(10.0 + i, 10.0), b=(20.0 + i, 20.0), width=0.35)
        for i in range(10)
    )
    green = _stroke(layer="", color=(0.05, 0.55, 0.05), a=(0, 0), b=(40, 0))
    rcp = _stroke(layer="A-RCP-DOWNLIGHT", a=(5, 5), b=(8, 8))
    hatch_layer = _stroke(layer="A-HATCH-PATTERN", a=(1, 1), b=(4, 4))
    wall = _stroke(layer="A-WALL", a=(0, 0), b=(200, 0), width=1.2)
    door = _stroke(layer="A-DOOR", a=(50, 0), b=(50, 20), width=0.8)
    unique_return = _stroke(layer="", a=(100, 100), b=(118, 100), width=0.5)

    original = hatch + (green, rcp, hatch_layer, wall, door, unique_return)
    out, _, counts = m.blank_grouped_nonstructural_paths(original, original, original, [])
    assert len(out) == len(original)
    assert counts.get("authenticated_owner_green_ink", 0) == 0
    assert counts.get("authenticated_rcp_equipment", 0) == 0
    assert counts.get("authenticated_hatch_layer", 0) == 0
    # Uncorroborated black hatch motif must not live-blank.
    assert counts.get("authenticated_corroborated_hatch_motif", 0) == 0
    for i in range(10):
        assert out[i]["items"], "uncorroborated hatch motif retained"
    assert out[10]["items"]  # green alone has no owner
    assert out[11]["items"]  # RCP hint alone
    assert out[12]["items"]  # generic hatch hint
    assert out[13]["items"] and out[13]["layer"] == "A-WALL"
    assert out[14]["items"] and out[14]["layer"] == "A-DOOR"
    assert out[15]["items"]
    assert all(r["items"] for r in original)


def test_green_repetition_does_not_authenticate_itself():
    # Local green hatch family is owner-green authenticated → live blank.
    hatch = tuple(
        _stroke(
            layer="",
            color=(0.05, 0.55, 0.05),
            a=(10.0 + i, 10.0),
            b=(20.0 + i, 20.0),
            width=0.35,
        )
        for i in range(10)
    )
    wall = _stroke(layer="A-WALL", a=(0, 0), b=(200, 0), width=1.2)
    original = hatch + (wall,)
    auth = m.authenticated_live_nonstructural_path_ids(original)
    assert not auth["authenticated_owner_green_ink"]
    assert not auth["authenticated_corroborated_hatch_motif"]
    out, _, counts = m.blank_grouped_nonstructural_paths(original, original, original, [])
    # Green blanks first; corroborated motif may already be empty-item.
    assert counts.get("authenticated_owner_green_ink", 0) == 0
    assert all(out[i]["items"] for i in range(10))
    assert out[10]["items"] and out[10]["layer"] == "A-WALL"


def test_cur_b01_never_blanks_wall_named_green_or_opening():
    wall_green = _stroke(layer="A-WALL", color=(0.05, 0.55, 0.05), a=(0, 0), b=(100, 0))
    opening = _stroke(layer="A-WINDOW", a=(10, 0), b=(10, 30))
    original = (wall_green, opening)
    out, _, counts = m.blank_grouped_nonstructural_paths(original, original, original, [])
    assert out[0]["items"] and out[1]["items"]
    assert counts.get("authenticated_owner_green_ink", 0) == 0


def test_cur_b01_distant_jambs_not_hatch_blanked(monkeypatch):
    monkeypatch.setattr(m, "recover_ticked_dimension_ink", lambda d: set())
    monkeypatch.setattr(m, "recover_native_annotation_leader_paths", lambda d, w: set())
    green = tuple(_stroke(color=(.05, .55, .05), a=(0, y), b=(100, y)) for y in (0, 5))
    jambs = tuple(_stroke(a=(100 * i, 0), b=(100 * i, 10)) for i in range(8))
    ceiling = tuple(_stroke(layer="A-CEILING", a=(0, y), b=(100, y)) for y in (10, 15))
    original = green + jambs + ceiling
    strict, expanded, counts = m.blank_grouped_nonstructural_paths(
        original, original, original, [],
    )
    assert counts.get("authenticated_owner_green_ink", 0) == 0
    assert strict == expanded == original
    assert all(strict[i]["items"] for i in range(2, len(original)))
    assert counts.get("authenticated_corroborated_hatch_motif", 0) == 0
    assert counts.get("authenticated_rcp_equipment", 0) == 0


def test_review_only_keys_cannot_blank_even_if_injected():
    hatch = tuple(
        _stroke(layer="", a=(10.0 + i, 10.0), b=(20.0 + i, 20.0), width=0.35)
        for i in range(10)
    )
    wall = _stroke(layer="A-WALL", a=(0, 0), b=(200, 0), width=1.2)
    original = hatch + (wall,)
    hints = m.grouped_nonstructural_review_path_ids(original)
    out, counts = m.apply_grouped_trace_filter(original, hints)
    assert out == original
    assert all(v == 0 for v in counts.values())
    assert m._REVIEW_ONLY_GROUP_NAMES <= set(hints)
    assert not (m._REVIEW_ONLY_GROUP_NAMES & m._LIVE_BLANK_GROUP_ALLOWLIST)
    injected, _ = m.apply_grouped_trace_filter(original, {"authenticated_owner_green_ink": {0}})
    assert injected == original


def test_review_census_reports_auth_vs_uncorroborated():
    hatch = tuple(
        _stroke(layer="", a=(10.0 + i, 10.0), b=(20.0 + i, 20.0), width=0.35)
        for i in range(10)
    )
    green = _stroke(layer="", color=(0.05, 0.55, 0.05), a=(0, 0), b=(40, 0))
    census = m.grouped_nonstructural_review_census(
        hatch + (green,), page_index=6, source_sha256="a" * 64,
    )
    assert census["review_hints_apply_to_live_wall_mask"] is False
    assert census["applies_to_live_wall_mask"] is False
    assert census["authenticated_live_counts"]["authenticated_owner_green_ink"] == 0
    assert census["uncorroborated_hatch_motif_retained"] == 10
    assert census["wall_authority"] is False
    assert census["commercial_publishable"] is False

def test_independent_equipment_ownership_corroborates_green_without_color_authority():
    original = (_stroke(layer="A-EQUIPMENT", color=(.05,.55,.05)),
                _stroke(color=(.05,.55,.05), a=(0,5), b=(10,5)))
    auth = m.authenticated_live_nonstructural_path_ids(original)
    assert auth["authenticated_owner_green_ink"] == {0}
    strict, expanded, _ = m.blank_grouped_nonstructural_paths(original,original,original,[])
    assert not strict[0]["items"] and strict[1] == original[1]
    assert strict == expanded
