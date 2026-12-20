import pytest

from pb_source_structural_cleanup import blank_named_nonstructural_paths

def test_named_nonstructural_paths_are_removed_without_shifting_wall_opening_owners():
    layers=("Furniture", "Plumbing fixtures", "Grid", "Wall", "Structural grid wall", "Window glazing", "Door", "", "Joinery")
    rows=tuple({"layer":layer,"items":(("l",(0,0),(1,1)),)} for layer in layers)
    kept,count=blank_named_nonstructural_paths(rows,rows)
    assert len(kept)==len(rows)
    assert count==4
    assert [i for i,r in enumerate(kept) if r["items"]]==[3,4,5,6,7]



def test_compacted_mask_cannot_erase_wrong_original_path():
    rows = ({"layer": "Furniture", "items": (("l", (0, 0), (1, 1)),)},
            {"layer": "Wall", "items": (("l", (1, 1), (2, 2)),)})
    with pytest.raises(ValueError, match="source path identity mismatch"):
        blank_named_nonstructural_paths(rows, rows[1:])
    assert all(row["items"] for row in rows)

def test_physical_wall_role_excludes_slab_services_but_protects_enclosure_context():
    from pb_source_structural_cleanup import explicitly_nonwall_layer
    layers=("Structure_Slab","Service_StormwaterGeneral","Service_Gas.Bottled","Enclosure_Roof","Finish_Ceiling.Bulkhead","Structural grid wall","Slab edge wall","Service access door","", "Structure_Column")
    rows=tuple({"layer":layer,"items":(("l",(0,0),(1,1)),)} for layer in layers)
    kept,count=blank_named_nonstructural_paths(rows,rows)
    assert [i for i,layer in enumerate(layers) if explicitly_nonwall_layer(layer)]==[0,1,2,3,4]
    assert count==0
    assert len(kept)==len(rows)
    assert all(r["items"] for r in rows)


def test_camel_case_fixture_layer_removed_without_erasing_typed_post():
    original = tuple({"layer": layer, "items": (("l", (0, 0), (1, 1)),)}
                     for layer in ("PlumbingFixtures", "Furniture", "WallHatching", ""))
    candidates = list(original)
    candidates[1] = dict(candidates[1], layer="Structure_Column")
    kept, count = blank_named_nonstructural_paths(original, candidates)
    assert count == 1
    assert not kept[0]["items"]
    assert kept[1:] == tuple(candidates[1:])
    assert all(row["items"] for row in original)
