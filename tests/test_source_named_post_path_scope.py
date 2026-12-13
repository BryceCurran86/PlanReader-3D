from pb_source_named_post_path_scope import mark_source_named_post_paths, source_named_post_path_ids


def _line(a, b, *, layer="Annotation_FloorPlan"):
    return {"layer": layer, "type": "s", "fill": None, "color": (0.0, 0.0, 0.0),
            "width": 0.34, "items": (("l", a, b),),
            "rect": (min(a[0], b[0]), min(a[1], b[1]), max(a[0], b[0]), max(a[1], b[1]))}


def _square(x=48.0, y=98.0, *, layer="Enclosure_WallExternal"):
    return {"layer": layer, "type": "f", "fill": (0.0, 0.0, 0.0), "color": None,
            "items": (("re", (x, y, x + 4.0, y + 4.0)),), "rect": (x, y, x + 4.0, y + 4.0)}


def _word(text, x=55.0, y=48.0):
    return (x, y, x + 20.0, y + 8.0, text, 0, 0, 0)


def test_typed_post_callout_uniquely_owns_compact_wall_path():
    drawings = (_line((50.0, 55.0), (50.0, 95.0)), _square())
    words = (_word("140x140", y=30.0), _word("TIMBER", y=39.0), _word("POST"))
    assert source_named_post_path_ids(drawings, words) == frozenset({1})
    marked, count = mark_source_named_post_paths(drawings, drawings, words)
    assert count == 1 and marked[1]["source_typed_role"] == "post"
    assert marked[1]["items"] == drawings[1]["items"] and marked[0] == drawings[0]


def test_compact_wall_path_without_typed_leader_is_retained():
    drawings = (_line((50.0, 55.0), (50.0, 95.0)), _square())
    assert source_named_post_path_ids(drawings, (_word("WALL"),)) == frozenset()
    assert source_named_post_path_ids((_square(),), (_word("POST"),)) == frozenset()


def test_ambiguous_two_compact_targets_abstain():
    drawings = (_line((50.0, 55.0), (50.0, 95.0)), _square(46.0, 98.0), _square(52.0, 98.0))
    assert source_named_post_path_ids(drawings, (_word("POST"),)) == frozenset()


def test_structural_line_is_not_admitted_as_an_annotation_leader():
    drawings = (_line((50.0, 55.0), (50.0, 95.0), layer="Enclosure_WallExternal"), _square())
    assert source_named_post_path_ids(drawings, (_word("POST"),)) == frozenset()
