from types import SimpleNamespace as NS
import pytest
from pb_live_canonical_floor_surface import floor_finish_boundary_wall_failure

@pytest.mark.parametrize("field", ("document_id", "revision_id", "source_sha256", "snapshot_id", "page_id"))
def test_section_finished_wall_must_belong_to_same_source_plane(field):
    lineage = dict(document_id="doc", revision_id="rev", source_sha256="a"*64,
                   snapshot_id="snap", page_id="1")
    room = NS(**lineage, canonical_bounding_wall_ids=("wall",), wall_relationships_complete=True)
    wall = NS(**lineage, canonical_wall_id="wall", role="internal_finished_wall_face",
              physical_identity_resolved=True)
    assert floor_finish_boundary_wall_failure(room, {"wall":wall}, quantity_id="q") is None
    setattr(wall, field, "foreign")
    result = floor_finish_boundary_wall_failure(room, {"wall":wall}, quantity_id="q")
    assert result[0] == "floor_finish_bounding_wall_source_lineage_mismatch"
