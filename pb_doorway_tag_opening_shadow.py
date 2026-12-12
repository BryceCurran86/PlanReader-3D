"""Shadow only: door instances from schedule tags printed in a doorway between two named rooms (12 December 2026).

A door tag (a word equal to one mark of the opening schedule) printed inside the gap of one layered doorway closure is
that doorway's door. The closure's host is the wall of the named door-closed ring(s) it closes: one (a door to the
outside or to an unnamed space) or two (a door between rooms); three or more is not one doorway. The schedule row gives the door's width and height; the closure's own gap, at the sheet ratio the
finish sheet's dimension chains prove, must agree with the scheduled width, or the door conflicts.

A tag in no closure gap or in two, a closure bounding fewer or more than two named rooms, a mark scheduled twice or
without both sizes, and a sheet without a proven ratio all abstain. Diagnostic only: nothing reaches a customer row.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Optional, Sequence

from pb_migration_contracts import EvidenceResolutionStatus, stable_contract_id

SCHEMA_VERSION = "doorway_tag_opening_shadow/1.0.0"
WIDTH_AGREEMENT = 0.10          # one closure gap within 10 % of the scheduled leaf width (the leaf's own opening)
FRAME_ALLOWANCE = 0.20          # other closures of the doorway (frame to frame, jambs included) up to 20 % wider
FACE_CONTACT_PT = 3.0           # a doorway lying against a room's face: the leaf drawn shut closes the room's ring
TAG_REACH = 1.0                 # a tag sits on its closure when its centre is within one tag height of the band
REASON_BOUND = "door_tag_in_doorway_of_named_room"
REASON_FACE = "door_tag_in_doorway_against_named_room_face"
REASON_NO_CLOSURE = "door_tag_not_in_one_doorway"
REASON_ROOMS = "doorway_closes_no_named_room_or_more_than_two"
REASON_SCHEDULE = "door_mark_not_scheduled_once_with_width_and_height"
REASON_WIDTH = "doorway_gap_disagrees_with_scheduled_width"
REASON_RATIO = "sheet_ratio_unproven"


@dataclass(frozen=True)
class DoorwayTagOpening:
    record_id: str
    mark: str
    tag_bbox: tuple[float, float, float, float]
    status: EvidenceResolutionStatus
    reason_code: str
    closure_id: Optional[str] = None
    room_names: tuple[str, ...] = ()
    ring_record_ids: tuple[str, ...] = ()
    gap_mm: Optional[float] = None
    width_mm: Optional[float] = None
    height_mm: Optional[float] = None
    dimension_basis: str = ""
    schema_version: str = SCHEMA_VERSION
    diagnostic_only: bool = True
    takeoff_eligible: bool = False
    commercial_projection_allowed: bool = False

    def to_dict(self) -> dict:
        return {k: (v.value if isinstance(v, EvidenceResolutionStatus) else v) for k, v in self.__dict__.items()}


def _on_closure(tag_bbox, closure) -> bool:
    x0, y0, x1, y1 = tag_bbox
    cx, cy = (x0 + x1) / 2.0, (y0 + y1) / 2.0
    lo, hi = sorted(closure.gap_interval)
    b0, b1 = sorted(closure.band)
    if closure.horizontal:
        along, across, reach = cx, cy, (y1 - y0) * TAG_REACH
    else:
        along, across, reach = cy, cx, (x1 - x0) * TAG_REACH
    return lo <= along <= hi and b0 - reach <= across <= b1 + reach


SAME_DOORWAY_OVERLAP = 0.8      # closures of one doorway (each wall face, each closing method) cover one gap


def _one_doorway(hits: Sequence[Any]) -> bool:
    """Every closure under the tag closes the same gap: one orientation, gap intervals overlapping each other."""
    if not hits or len({bool(c.horizontal) for c in hits}) != 1:
        return False
    for a in hits:
        for b in hits:
            lo = max(min(a.gap_interval), min(b.gap_interval))
            hi = min(max(a.gap_interval), max(b.gap_interval))
            span = max(max(a.gap_interval), max(b.gap_interval)) - min(min(a.gap_interval), min(b.gap_interval))
            if span <= 0 or (hi - lo) / span < SAME_DOORWAY_OVERLAP:
                return False
    return True


def _against_face(closure: Any, box: Sequence[float]) -> bool:
    """The closure lies on one face of the room's box (within FACE_CONTACT_PT, outside or inside) and its gap lies
    within that face's span."""
    x0, y0, x1, y1 = box
    b0, b1 = sorted(closure.band)
    lo, hi = sorted(closure.gap_interval)
    if closure.horizontal:   # band is a y, gap runs along x
        faces, span = (y0, y1), (x0, x1)
    else:
        faces, span = (x0, x1), (y0, y1)
    near = any(min(abs(b0 - f), abs(b1 - f), 0.0 if b0 <= f <= b1 else 1e9) <= FACE_CONTACT_PT for f in faces)
    return near and span[0] - FACE_CONTACT_PT <= lo and hi <= span[1] + FACE_CONTACT_PT


def bind_door_tags(tags: Sequence[tuple[str, tuple]], closures: Sequence[Any], rings: Sequence[Any],
                   schedule: Sequence[Any], *, mm_per_point: Optional[float],
                   source_sha256: str, page_index: int) -> tuple[DoorwayTagOpening, ...]:
    """``tags``: (text, bbox) of every word equal to a schedule mark. ``rings``: ring/room bindings."""
    rows: dict[str, list] = {}
    for entry in schedule:
        rows.setdefault(str(entry.type_mark).strip().upper(), []).append(entry)
    named = [r for r in rings if r.status is EvidenceResolutionStatus.CANDIDATE and len(r.room_names) == 1]
    out = []
    for text, bbox in tags:
        mark = str(text).strip().upper()
        hits = [c for c in closures if _on_closure(bbox, c)]
        fields: dict = {}
        if not _one_doorway(hits):
            reason = REASON_NO_CLOSURE
        else:
            ids = {c.closure_id for c in hits}
            joined = sorted((r for r in named if ids & set(r.bounding_closure_ids)), key=lambda r: r.record_id)
            against = False
            if not joined:
                # one doorway (already proven): its nearest trace lies on the face, the others across the wall
                joined = sorted((r for r in named if any(_against_face(c, r.ring_bbox_pdf_pts) for c in hits)),
                                key=lambda r: r.record_id)
                against = len(joined) == 1
                if len(joined) != 1:
                    joined = []
            fields.update(closure_id="+".join(sorted(ids)))
            entries = rows.get(mark, [])
            if len(joined) not in (1, 2):
                reason = REASON_ROOMS
            elif len(entries) != 1 or not entries[0].width_mm or not entries[0].height_mm:
                reason = REASON_SCHEDULE
            elif not mm_per_point or mm_per_point <= 0:
                reason = REASON_RATIO
            else:
                entry = entries[0]
                gaps = [round((max(c.gap_interval) - min(c.gap_interval)) * mm_per_point, 1) for c in hits]
                gap_mm = min(gaps, key=lambda g: (abs(g - entry.width_mm), g))
                fields.update(room_names=tuple(r.room_names[0] for r in joined),
                              ring_record_ids=tuple(r.record_id for r in joined), gap_mm=gap_mm,
                              width_mm=float(entry.width_mm), height_mm=float(entry.height_mm),
                              dimension_basis=str(entry.dimension_basis or ""))
                leaf = float(entry.width_mm)
                fits = (any(abs(g - leaf) <= WIDTH_AGREEMENT * leaf for g in gaps)
                        and all(leaf * (1 - WIDTH_AGREEMENT) <= g <= leaf * (1 + FRAME_ALLOWANCE) for g in gaps))
                reason = (REASON_FACE if against else REASON_BOUND) if fits else REASON_WIDTH
        status = (EvidenceResolutionStatus.CANDIDATE if reason in (REASON_BOUND, REASON_FACE)
                  else EvidenceResolutionStatus.CONFLICT if reason == REASON_WIDTH
                  else EvidenceResolutionStatus.ABSTAINED)
        record_id = stable_contract_id("doorway_tag_opening", {
            "source_sha256": source_sha256, "page_index": page_index, "mark": mark,
            "tag": [round(v, 3) for v in bbox], "closure": fields.get("closure_id"), "reason": reason})
        out.append(DoorwayTagOpening(record_id, mark, tuple(bbox), status, reason, **fields))
    # one closure, one door: a doorway claimed by two tags keeps neither
    claimed: dict[str, int] = {}
    for record in out:
        if record.status is EvidenceResolutionStatus.CANDIDATE:
            claimed[record.closure_id] = claimed.get(record.closure_id, 0) + 1
    out = [r if r.status is not EvidenceResolutionStatus.CANDIDATE or claimed[r.closure_id] == 1
           else DoorwayTagOpening(r.record_id, r.mark, r.tag_bbox, EvidenceResolutionStatus.CONFLICT,
                                  "doorway_claimed_by_several_tags", r.closure_id, r.room_names, r.ring_record_ids,
                                  r.gap_mm, r.width_mm, r.height_mm, r.dimension_basis)
           for r in out]
    return tuple(sorted(out, key=lambda r: (r.mark, r.tag_bbox)))


def sheet_ratio(chain_records: Sequence[Any]) -> Optional[float]:
    """mm per point of the general plan: the figured chains of a sheet registered to it at scale 1 (identity
    registration), each figure's value over its own drawn length, all agreeing to 1 %."""
    ratios = [r.chain_mm_per_point for r in chain_records
              if r.status is EvidenceResolutionStatus.CANDIDATE and r.chain_mm_per_point]
    if not ratios or max(ratios) > min(ratios) * 1.01:
        return None
    return sum(ratios) / len(ratios)


def bind_page(source_bytes: bytes, *, source_sha256: str, general_page_index: int, schedule_page_indices: Sequence[int],
              chain_records: Sequence[Any]) -> tuple[DoorwayTagOpening, ...]:
    import hashlib

    if hashlib.sha256(source_bytes).hexdigest() != source_sha256:
        return ()
    import fitz

    from pb_layered_ring_room_label_binding_shadow import RING_FLAGS, bind_ring_room_names, source_room_names
    from pb_layered_wall_doorway_room_ring_shadow import build_from_pdf_bytes
    from pb_opening_schedule_v171 import parse_schedule_page

    with fitz.open(stream=source_bytes, filetype="pdf") as document:
        schedule = [entry for index in schedule_page_indices
                    for entry in parse_schedule_page(document[index], index + 1, two_level_header=True)]
        words = document[general_page_index].get_text("words")
    marks = {str(e.type_mark).strip().upper() for e in schedule}
    tags = sorted((str(w[4]).upper(), tuple(float(v) for v in w[:4])) for w in words
                  if str(w[4]).strip().upper() in marks)
    built = build_from_pdf_bytes(source_bytes, source_sha256=source_sha256, page_index=general_page_index,
                                 **RING_FLAGS)
    rings = bind_ring_room_names(built.rings, source_room_names(words), source_sha256=source_sha256,
                                 page_index=general_page_index)
    return bind_door_tags(tags, built.closures, rings, schedule, mm_per_point=sheet_ratio(chain_records),
                          source_sha256=source_sha256, page_index=general_page_index)


__all__ = ["DoorwayTagOpening", "bind_door_tags", "bind_page", "sheet_ratio"]
