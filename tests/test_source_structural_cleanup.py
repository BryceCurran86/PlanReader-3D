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
