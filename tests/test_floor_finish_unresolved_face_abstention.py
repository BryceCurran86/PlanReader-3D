"""Unresolved bounding faces remain a typed, non-publishable authority failure."""
from dataclasses import replace
from types import SimpleNamespace

import pytest

from pb_live_floor_finish_area_source_closed_export import (
    FloorFinishBoundingWallAuthorityIncompleteError,
    build_live_floor_finish_area_source_traces,
)
from pb_source_closed_run_export import SourceClosedRunConflictError
from test_live_floor_finish_area_source_closed_export import _claim


@pytest.mark.parametrize("role,resolved", [(None, False), ("internal_finished_wall_face", False), ("external", True)])
def test_unresolved_bounding_face_does_not_gain_floor_finish_authority(role, resolved):
    claim = replace(
        _claim(),
        canonical_rooms=(SimpleNamespace(canonical_room_id="room-1", bounding_wall_ids=("w1",)),),
        canonical_walls=(SimpleNamespace(canonical_wall_id="w1", role=role, physical_identity_resolved=resolved),),
    )
    with pytest.raises(FloorFinishBoundingWallAuthorityIncompleteError) as caught:
        build_live_floor_finish_area_source_traces(claim, workspace_id=1, project_id="project-1")
    assert isinstance(caught.value, SourceClosedRunConflictError)
    assert caught.value.quantity_id == "floor-finish-q1"
    assert caught.value.room_entity_id == "room-1"
    assert caught.value.missing_bounding_wall_ids == ()
    assert caught.value.unresolved_finished_face_wall_ids == ("w1",)
