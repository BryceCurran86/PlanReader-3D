"""Shadow only: a room's net wall face area from its chain-measured size, its ceiling height and its tagged doors.

For one named door-closed room measured face to face on the dimension chains (``RegisteredRoomDimension``):

* the room must be the rectangle its chains describe: the ring's own drawn area agrees with width x depth to 2 %;
* every doorway closure that closes the room's ring must belong to a door tag bound to it
  (``pb_doorway_tag_opening_shadow``) - one opening the run cannot name or size holds the whole room back;
* every opening tag printed on the room's wall line (within ``TAG_MARGIN_PT`` of its outline box) must be one of
  those bound doors, and a ring that closes no doorway at all is held back (every room has a way in);
* the wall height is the one reflected ceiling region's printed ceiling height over the room.

Gross face area = 2 x (width + depth) x height; net = gross minus each bound door's scheduled width x height.
Windows are not deducted here: a room whose ring is closed across a window opening holds back with the unresolved
closure. Diagnostic only: no customer row.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping, Optional, Sequence

from pb_migration_contracts import EvidenceResolutionStatus, stable_contract_id

SCHEMA_VERSION = "chain_room_wall_face_shadow/1.0.0"
RECTANGLE_AGREEMENT = 0.02
REASON_OK = "rectangular_room_every_opening_tagged"
REASON_SIZE = "room_size_not_measured"
REASON_SHAPE = "room_not_the_rectangle_of_its_chains"
REASON_RING = "room_ring_not_found_once"
REASON_OPENING = "room_has_an_opening_without_a_bound_door"
REASON_HEIGHT = "ceiling_height_not_resolved"
REASON_NO_DOORWAY = "room_ring_closes_no_doorway"
TAG_MARGIN_PT = 12.0   # an opening tag printed on the room's wall line, inside or just outside its face


@dataclass(frozen=True)
class ChainRoomWallFace:
    record_id: str
    room_name: str
    general_ring_bbox: tuple[float, float, float, float]
    status: EvidenceResolutionStatus
    reason_code: str
    perimeter_mm: Optional[float] = None
    height_mm: Optional[float] = None
    gross_area_m2: Optional[float] = None
    door_marks: tuple[str, ...] = ()
    deduction_m2: Optional[float] = None
    net_area_m2: Optional[float] = None
    unresolved_closure_ids: tuple[str, ...] = ()
    schema_version: str = SCHEMA_VERSION
    diagnostic_only: bool = True
    takeoff_eligible: bool = False
    commercial_projection_allowed: bool = False


def measure_wall_faces(rooms: Sequence[Any], rings: Sequence[Any], doors: Sequence[Any],
                       ceiling_heights_mm: Mapping[str, Optional[float]], *, source_sha256: str,
                       opening_tags: Sequence[tuple[str, tuple]] = ()) -> tuple[ChainRoomWallFace, ...]:
    """``rooms``: chain records; ``rings``: ring bindings; ``doors``: doorway tag records;
    ``ceiling_heights_mm``: chain record id -> the one covering ceiling region's height (None when unresolved);
    ``opening_tags``: (text, bbox) of every opening mark printed on the plan, scheduled or not (windows included)."""
    tags = sorted({(str(t).strip().upper(), tuple(b)) for t, b in opening_tags}
                  | {(d.mark, tuple(d.tag_bbox)) for d in doors})
    bound = [d for d in doors if d.status is EvidenceResolutionStatus.CANDIDATE]
    out = []
    for room in rooms:
        box = tuple(room.general_ring_bbox)
        fields: dict = {}
        matching = [r for r in rings if tuple(r.ring_bbox_pdf_pts) == box and r.room_names == (room.room_name,)]
        height = ceiling_heights_mm.get(room.record_id)
        if room.status is not EvidenceResolutionStatus.CANDIDATE or not room.width_mm or not room.depth_mm:
            reason = REASON_SIZE
        elif not room.outline_area_m2 or abs(room.outline_area_m2 - room.rectangle_area_m2) > (
                RECTANGLE_AGREEMENT * room.rectangle_area_m2):
            reason = REASON_SHAPE
        elif len(matching) != 1:
            reason = REASON_RING
        else:
            ring = matching[0]
            mine = [d for d in bound if ring.record_id in d.ring_record_ids]
            covered = {c for d in mine for c in str(d.closure_id).split("+")}
            open_ids = tuple(sorted(set(ring.bounding_closure_ids) - covered))
            x0, y0, x1, y1 = box
            own = {(d.mark, tuple(d.tag_bbox)) for d in mine}
            stray = sorted(mark for mark, bb in tags if (mark, bb) not in own and (
                x0 - TAG_MARGIN_PT <= (bb[0] + bb[2]) / 2 <= x1 + TAG_MARGIN_PT
                and y0 - TAG_MARGIN_PT <= (bb[1] + bb[3]) / 2 <= y1 + TAG_MARGIN_PT))
            open_ids += tuple(f"tag:{mark}" for mark in stray)
            perimeter = 2.0 * (float(room.width_mm) + float(room.depth_mm))
            fields.update(perimeter_mm=perimeter, door_marks=tuple(sorted(d.mark for d in mine)),
                          unresolved_closure_ids=open_ids)
            if not ring.bounding_closure_ids:
                reason = REASON_NO_DOORWAY
            elif open_ids:
                reason = REASON_OPENING
            elif not height or height <= 0:
                reason = REASON_HEIGHT
            else:
                gross = round(perimeter * float(height) / 1e6, 4)
                deduction = round(sum(float(d.width_mm) * float(d.height_mm) for d in mine) / 1e6, 4)
                fields.update(height_mm=float(height), gross_area_m2=gross, deduction_m2=deduction,
                              net_area_m2=round(gross - deduction, 4))
                reason = REASON_OK
        status = EvidenceResolutionStatus.CANDIDATE if reason == REASON_OK else EvidenceResolutionStatus.ABSTAINED
        record_id = stable_contract_id("chain_room_wall_face", {
            "source_sha256": source_sha256, "room": room.record_id, "reason": reason,
            "doors": list(fields.get("door_marks", ())), "height": fields.get("height_mm")})
        out.append(ChainRoomWallFace(record_id, room.room_name, box, status, reason, **fields))
    return tuple(sorted(out, key=lambda r: (r.room_name, r.general_ring_bbox)))




def opening_tags_on_page(words: Sequence[Any]) -> tuple[tuple[str, tuple], ...]:
    """Every word of a page that reads as an opening mark (the general schedule reader's own mark test)."""
    from pb_opening_schedule_v171 import _is_opening_mark

    return tuple(sorted((str(w[4]).strip().upper(), tuple(float(v) for v in w[:4])) for w in words
                        if _is_opening_mark(str(w[4]))))


__all__ = ["ChainRoomWallFace", "measure_wall_faces", "opening_tags_on_page"]
