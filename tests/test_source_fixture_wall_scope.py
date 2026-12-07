from pb_source_fixture_wall_scope import blank_legend_fixture_paths
import pb_source_fixture_wall_scope as scope


def test_fixture_paths_masked_without_erasing_mask_or_wall(monkeypatch):
    rows = ({'fill':(1,1,1),'items':('mask',)}, {'fill':None,'items':('fixture',)}, {'fill':None,'items':('wall',),'layer':'Enclosure_WallInternal'})
    monkeypatch.setattr(scope,'classify_architectural_symbol_holes',lambda *a,**k: ({'source_path_ids':(0,1)}, {'source_path_ids':(1,2)}))
    out, ids = blank_legend_fixture_paths(rows,rows,(),())
    assert ids == (1,)
    assert out[0] == rows[0] and out[2] == rows[2]
    assert not out[1]['items'] and len(out)==len(rows)


def test_unaligned_source_indices_never_mask_unrelated_paths():
    rows=({"items":("wall",)},)
    assert blank_legend_fixture_paths((),rows,(),())==(rows,())
