"""The normal finish issuer must consume existing source-owned wall links."""
from dataclasses import replace
from types import SimpleNamespace

import pytest

from pb_live_canonical_floor_surface import (
    LiveCanonicalFloorSurfaceComposition, quarantine_unverified_floor_finish_boundaries,
)
from pb_live_canonical_room_composition import LiveCanonicalRoomComposition
from pb_live_physical_net_wall_integration import _recover_finished_face_links_before_quarantine
from pb_live_floor_finish_area_source_closed_export import seal_live_floor_finish_area_run
from pb_live_floor_finish_customer_projection import project_live_floor_finish_customer_rows
from pb_customer_output_verification import verify_sealed_customer_output
from pb_migration_contracts import EvidenceResolutionStatus as Status
from tests.test_live_floor_finish_area_source_closed_export import _floor, _quantity, _claim, _finish_rooms, _finished_wall


def _scene():
    floor = _floor()
    room, = _finish_rooms((floor,))
    room = replace(room, bounding_wall_ids=floor.bounding_wall_ids,
                   canonical_bounding_wall_ids=(), wall_relationships_complete=False,
                   section_labels=('WORK ZONE', 'WASH ZONE', 'STORE ZONE'))
    walls = []
    for raw in floor.bounding_wall_ids:
        wall = _finished_wall('canonical-' + raw)
        wall.member_wall_candidate_ids = (raw,)
        walls.append(wall)
    return (LiveCanonicalRoomComposition(Status.CANDIDATE, ('partial',), (room,), (1,)),
            LiveCanonicalFloorSurfaceComposition(Status.CANDIDATE, ('partial',), (floor,), (1,)),
            tuple(walls))


def _recover(rooms, floors, walls, **kw):
    return _recover_finished_face_links_before_quarantine(
        rooms, floors, walls, **{'candidate_map': {}, 'unresolved': (), 'ambiguous': (), **kw})


def test_exact_existing_wall_links_reach_ordinary_signed_finish():
    rooms, floors, walls = _scene()
    q = _quantity()
    by_id = {w.canonical_wall_id:w for w in walls}
    before = quarantine_unverified_floor_finish_boundaries((q,), floors=floors.floors,
        rooms=rooms.rooms, walls_by_id=by_id)
    assert before[0].abstained
    new_rooms, new_floors = _recover(rooms, floors, walls)
    parent, = new_rooms.rooms
    floor, = new_floors.floors
    assert parent.wall_relationships_complete
    assert parent.canonical_bounding_wall_ids == floor.canonical_bounding_wall_ids == tuple(by_id)
    assert parent.section_labels == rooms.rooms[0].section_labels
    assert parent.polygon_pdf_pts == rooms.rooms[0].polygon_pdf_pts
    assert parent.physical_room_id == rooms.rooms[0].physical_room_id
    assert not rooms.rooms[0].wall_relationships_complete
    assert floors.floors[0].canonical_bounding_wall_ids == ()
    quantities = quarantine_unverified_floor_finish_boundaries((q,), floors=new_floors.floors,
        rooms=new_rooms.rooms, walls_by_id=by_id)
    assert quantities == (q,)
    claim = replace(_claim(floor), canonical_rooms=new_rooms.rooms,
                    canonical_walls=walls, floor_finish_quantity_evidence=quantities)
    run = seal_live_floor_finish_area_run(claim, workspace_id=1, project_id='source-owned')
    rows = project_live_floor_finish_customer_rows(claim, workspace_id=1, project_id='source-owned')
    assert verify_sealed_customer_output(run, rows).verified_quantity_ids == (q.quantity_id,)
    assert _recover(new_rooms, new_floors, walls) == (new_rooms, new_floors)


@pytest.mark.parametrize('blocker', ('missing', 'competing', 'unresolved', 'ambiguous', 'foreign', 'unfinished',
    'partial_conflict', 'duplicate_room', 'duplicate_floor', 'wrong_polygon', 'existing_link'))
def test_prequarantine_recovery_never_repairs_conflicting_source_owner(blocker):
    rooms, floors, walls = _scene()
    opts = {}
    if blocker == 'missing': walls = walls[:-1]
    elif blocker == 'competing':
        wall = _finished_wall('other'); wall.member_wall_candidate_ids = ('w1',); walls += (wall,)
    elif blocker == 'unresolved': opts['unresolved'] = ('w1',)
    elif blocker == 'ambiguous': opts['ambiguous'] = ('canonical-w1',)
    elif blocker == 'foreign': walls[0].snapshot_id = 'different'
    elif blocker == 'unfinished': walls[0].role = 'wall_centerline'
    elif blocker == 'partial_conflict': rooms = replace(rooms, rooms=(replace(rooms.rooms[0], partial_boundary_wall_links=(('w1','other'),)),))
    elif blocker == 'duplicate_room': rooms = replace(rooms, rooms=rooms.rooms*2)
    elif blocker == 'duplicate_floor': floors = replace(floors, floors=floors.floors*2)
    elif blocker == 'wrong_polygon': floors = replace(floors, floors=(replace(floors.floors[0], polygon_pdf_pts=((0,0),(1,0),(1,1),(0,1))),))
    elif blocker == 'existing_link': rooms = replace(rooms, rooms=(replace(rooms.rooms[0], canonical_bounding_wall_ids=('other',)),))
    assert _recover(rooms, floors, walls, **opts) == (rooms, floors)
