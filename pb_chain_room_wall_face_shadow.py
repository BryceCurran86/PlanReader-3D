"""Shadow only: a room's net wall face area from its chain-measured size, its ceiling height and its tagged doors.

For one named door-closed room measured face to face on the dimension chains (``RegisteredRoomDimension``):

* the room must be the rectangle its chains describe: the ring's outer boundary fills its box to 2 % (holes inside the
  room - fixture symbols - do not move a wall face, so they do not count; without the outer boundary the ring's own
  area must agree with width x depth to 2 %);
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
import math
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
REASON_OPENING_GEOMETRY = "room_opening_metric_or_coverage_conflict"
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
    door_record_ids: tuple[str, ...] = ()
    perimeter_basis: str = "figured_rectangle"
    deduction_m2: Optional[float] = None
    net_area_m2: Optional[float] = None
    unresolved_closure_ids: tuple[str, ...] = ()
    height_source_receipt: Optional[Mapping[str, Any]] = None
    schema_version: str = SCHEMA_VERSION
    diagnostic_only: bool = True
    takeoff_eligible: bool = False
    commercial_projection_allowed: bool = False


def _rectangular(room: Any, ring: Any, box: tuple, outer_areas_pt2: Optional[Mapping[str, float]]) -> bool:
    outer = (outer_areas_pt2 or {}).get(ring.record_id)
    if outer is not None:
        box_area = (box[2] - box[0]) * (box[3] - box[1])
        return box_area > 0 and abs(box_area - outer) <= RECTANGLE_AGREEMENT * box_area
    return bool(room.outline_area_m2) and abs(room.outline_area_m2 - room.rectangle_area_m2) <= (
        RECTANGLE_AGREEMENT * room.rectangle_area_m2)


def _inner_edges(polygon: Sequence[tuple[float, float]], box: tuple) -> list:
    """Axis edges of the outer boundary lying more than TAG_MARGIN_PT inside every face of the box."""
    x0, y0, x1, y1 = box
    points = list(polygon)
    edges = []
    for (ax, ay), (bx, by) in zip(points, points[1:] + points[:1]):
        if abs(ay - by) < 1e-6 and y0 + TAG_MARGIN_PT < ay < y1 - TAG_MARGIN_PT:
            edges.append(("h", ay, min(ax, bx), max(ax, bx)))
        elif abs(ax - bx) < 1e-6 and x0 + TAG_MARGIN_PT < ax < x1 - TAG_MARGIN_PT:
            edges.append(("v", ax, min(ay, by), max(ay, by)))
    return edges


def _on_inner_line(bb: tuple, edges: list) -> bool:
    """The tag's centre lies on (within one tag height of) an inner line or its open end."""
    cx, cy = (bb[0] + bb[2]) / 2, (bb[1] + bb[3]) / 2
    reach = max(bb[2] - bb[0], bb[3] - bb[1])
    for kind, at, lo, hi in edges:
        along, across = (cx, cy) if kind == "h" else (cy, cx)
        if abs(across - at) <= reach and lo - reach <= along <= hi + reach:
            return True
    return False


def outer_area_pt2(polygon: Sequence[tuple[float, float]]) -> float:
    """Shoelace area of a ring's outer boundary."""
    points = list(polygon)
    return abs(sum(x0 * y1 - x1 * y0 for (x0, y0), (x1, y1) in zip(points, points[1:] + points[:1]))) / 2.0


def _authenticated_orthogonal_perimeter_mm(room, ring, points):
    """Use the actual closed outer ring, not its bounding rectangle.

    Both figured axes must agree with the independently bound chain ratio.
    The ring must be simple, orthogonal and have the exact registered bounds.
    Interior holes are not promoted to walls by this fallback.
    """
    import math
    from shapely.geometry import Polygon
    try:
        pts = tuple((float(x), float(y)) for x, y in points)
        if len(pts) < 4 or not all(math.isfinite(v) for p in pts for v in p):
            return None
        shape = Polygon(pts)
        bounds = tuple(float(v) for v in room.general_ring_bbox)
        if not shape.is_valid or shape.is_empty or shape.area <= 0 or tuple(shape.bounds) != bounds:
            return None
        x0,y0,x1,y1 = bounds
        sx,sy = float(room.width_mm)/(x1-x0),float(room.depth_mm)/(y1-y0)
        scale = float(room.chain_mm_per_point)
        if (not all(math.isfinite(v) and v > 0 for v in (sx,sy,scale))
                or abs(sx/scale-1) > .01 or abs(sy/scale-1) > .01
                or not room.width_dimension_ids or not room.depth_dimension_ids
                or set(room.width_dimension_ids) & set(room.depth_dimension_ids)):
            return None
        if not math.isclose(shape.area*sx*sy/1e6, float(room.outline_area_m2),
                            rel_tol=1e-6, abs_tol=1e-6):
            return None
        perimeter = 0.0
        for p,q in zip(shape.exterior.coords, list(shape.exterior.coords)[1:]):
            dx,dy = abs(p[0]-q[0]),abs(p[1]-q[1])
            if dx > 1e-6 and dy > 1e-6:
                return None
            perimeter += dx*sx + dy*sy
        return perimeter if math.isfinite(perimeter) and perimeter > 0 else None
    except (AttributeError,TypeError,ValueError,ZeroDivisionError,OverflowError):
        return None



def _positive_metric(value):
    return (type(value) in (int, float) and math.isfinite(value) and value > 0)


def _valid_door_roster(mine, ring, perimeter, height, source_sha256):
    """Deduct a physical opening once, never a negative or over-height void.

    A source doorway can have several closure fragments (and two adjacent
    faces). Different door records must not share any of those fragments.
    """
    from pb_doorway_tag_opening_shadow import REASON_FACE
    from pb_chain_wall_native_jamb_gap import valid_native_gap_receipt
    claimed = set()
    ring_closures = set(ring.bounding_closure_ids)
    for d in mine:
        if (not _positive_metric(d.width_mm) or not _positive_metric(d.height_mm)
                or d.height_mm > height or d.width_mm > perimeter
                or type(d.closure_id) is not str):
            return False
        closures = d.closure_id.split("+")
        if (not all(closures) or len(set(closures)) != len(closures)
                or claimed.intersection(closures)
                or (not ring_closures.intersection(closures)
                    and getattr(d, "reason_code", None) != REASON_FACE
                    and not valid_native_gap_receipt(d,ring,source_sha256))):
            return False
        claimed.update(closures)
    return math.fsum(d.width_mm for d in mine) <= perimeter

def measure_wall_faces(rooms: Sequence[Any], rings: Sequence[Any], doors: Sequence[Any],
                       ceiling_heights_mm: Mapping[str, Optional[float]], *, source_sha256: str,
                       opening_tags: Sequence[tuple[str, tuple]] = (),
                       ring_polygons: Optional[Mapping[str, Sequence[tuple[float, float]]]] = None,
                       ceiling_height_receipts: Optional[Mapping[str, Mapping[str, Any]]] = None,
                       ) -> tuple[ChainRoomWallFace, ...]:
    """``rooms``: chain records; ``rings``: ring bindings; ``doors``: doorway tag records;
    ``ceiling_heights_mm``: chain record id -> the one covering ceiling region's height (None when unresolved);
    ``opening_tags``: (text, bbox) of every opening mark printed on the plan, scheduled or not (windows included);
    ``ring_polygons``: ring binding record id -> the ring's outer boundary (holes not removed). With it, the rectangle
    test uses the outer boundary, and an opening tag lying on an inner line of that boundary (a partition the ring
    traces inside the room, more than ``TAG_MARGIN_PT`` from every face) is that partition's, not a wall opening."""
    outer_areas_pt2 = {k: outer_area_pt2(v) for k, v in (ring_polygons or {}).items()}
    tags = sorted({(str(t).strip().upper(), tuple(b)) for t, b in opening_tags}
                  | {(d.mark, tuple(d.tag_bbox)) for d in doors})
    bound = [d for d in doors if d.status is EvidenceResolutionStatus.CANDIDATE]
    out = []
    for room in rooms:
        box = tuple(room.general_ring_bbox)
        fields: dict = {}
        matching = [r for r in rings if tuple(r.ring_bbox_pdf_pts) == box and r.room_names == (room.room_name,)]
        height = ceiling_heights_mm.get(room.record_id)
        nonrect_perimeter = None
        if len(matching) == 1 and not _rectangular(room, matching[0], box, outer_areas_pt2):
            nonrect_perimeter = _authenticated_orthogonal_perimeter_mm(
                room, matching[0], (ring_polygons or {}).get(matching[0].record_id, ()))
        if (room.status is not EvidenceResolutionStatus.CANDIDATE
                or not _positive_metric(room.width_mm) or not _positive_metric(room.depth_mm)):
            reason = REASON_SIZE
        elif len(matching) != 1:
            reason = REASON_RING
        elif not _rectangular(room, matching[0], box, outer_areas_pt2) and nonrect_perimeter is None:
            reason = REASON_SHAPE
        else:
            ring = matching[0]
            mine = [d for d in bound if ring.record_id in d.ring_record_ids]
            covered = {c for d in mine for c in str(d.closure_id).split("+")}
            open_ids = tuple(sorted(set(ring.bounding_closure_ids) - covered))
            x0, y0, x1, y1 = box
            own = {(d.mark, tuple(d.tag_bbox)) for d in mine}
            ring_points = (ring_polygons or {}).get(ring.record_id, ())
            inner = _inner_edges(ring_points, box)
            if nonrect_perimeter is not None:
                from shapely.geometry import Polygon, box as tag_box
                # Only the independently authenticated ring is the host.
                # A tag in a missing corner belongs to this room's possible
                # opening roster only if it reaches the actual ring margin.
                shape = Polygon(ring_points)
                stray = sorted(mark for mark, bb in tags
                               if (mark, bb) not in own
                               and shape.distance(tag_box(*bb)) <= TAG_MARGIN_PT)
            else:
                stray = sorted(mark for mark, bb in tags if (mark, bb) not in own and (
                    x0 - TAG_MARGIN_PT <= (bb[0] + bb[2]) / 2 <= x1 + TAG_MARGIN_PT
                    and y0 - TAG_MARGIN_PT <= (bb[1] + bb[3]) / 2 <= y1 + TAG_MARGIN_PT)
                    and not _on_inner_line(bb, inner))
            open_ids += tuple(f"tag:{mark}" for mark in stray)
            perimeter = (nonrect_perimeter if nonrect_perimeter is not None
                         else 2.0 * (float(room.width_mm) + float(room.depth_mm)))
            fields.update(perimeter_mm=perimeter,
                          perimeter_basis="orthogonal_native_ring" if nonrect_perimeter is not None else "figured_rectangle",
                          door_marks=tuple(sorted(d.mark for d in mine)),
                          door_record_ids=tuple(sorted(d.record_id for d in mine)),
                          unresolved_closure_ids=open_ids)
            # Gross perimeter × independent ceiling height is not a net
            # measurement. Preserve it as diagnostic even when an opening is
            # unresolved, but never publish gross as net or force a deduction.
            gross = None
            if _positive_metric(height) and _positive_metric(perimeter):
                gross = round(perimeter * float(height) / 1e6, 4)
                if _positive_metric(gross):
                    fields.update(height_mm=float(height), gross_area_m2=gross)
                    proof = (ceiling_height_receipts or {}).get(room.record_id)
                    if (isinstance(proof, Mapping)
                            and proof.get("source_sha256")==source_sha256
                            and proof.get("chain_record_id")==room.record_id
                            and proof.get("ceiling_height_mm")==float(height)):
                        fields["height_source_receipt"] = dict(proof)
            from pb_chain_wall_native_jamb_gap import valid_native_gap_receipt
            native_gap_owned = bool(mine) and all(valid_native_gap_receipt(d,ring,source_sha256) for d in mine)
            if not ring.bounding_closure_ids and not native_gap_owned:
                reason = REASON_NO_DOORWAY
            elif open_ids or len({d.record_id for d in mine}) != len(mine):
                reason = REASON_OPENING
            elif not _positive_metric(gross):
                reason = REASON_HEIGHT
            elif not _valid_door_roster(mine, ring, perimeter, height, source_sha256):
                reason = REASON_OPENING_GEOMETRY
            else:
                deduction = round(sum(float(d.width_mm) * float(d.height_mm) for d in mine) / 1e6, 4)
                net = round(gross - deduction, 4)
                if not math.isfinite(deduction) or deduction < 0 or net <= 0:
                    reason = REASON_OPENING_GEOMETRY
                else:
                    fields.update(deduction_m2=deduction, net_area_m2=net)
                    reason = REASON_OK
        status = EvidenceResolutionStatus.CANDIDATE if reason == REASON_OK else EvidenceResolutionStatus.ABSTAINED
        record_id = stable_contract_id("chain_room_wall_face", {
            "source_sha256": source_sha256, "room": room.record_id, "reason": reason,
            "doors": list(fields.get("door_marks", ())),
            "height": fields.get("height_mm") if reason == REASON_OK else None,
            **({"perimeter_basis": "orthogonal_native_ring",
                "perimeter_mm": fields.get("perimeter_mm"),
                "ring_record_id": matching[0].ring_record_id,
                "door_record_ids": fields.get("door_record_ids", ())}
               if fields.get("perimeter_basis") == "orthogonal_native_ring" else {})})
        out.append(ChainRoomWallFace(record_id, room.room_name, box, status, reason, **fields))
    return tuple(sorted(out, key=lambda r: (r.room_name, r.general_ring_bbox)))




def opening_tags_on_page(words: Sequence[Any]) -> tuple[tuple[str, tuple], ...]:
    """Every word of a page that reads as an opening mark (the general schedule reader's own mark test)."""
    from pb_opening_schedule_v171 import _is_opening_mark

    return tuple(sorted((str(w[4]).strip().upper(), tuple(float(v) for v in w[:4])) for w in words
                        if _is_opening_mark(str(w[4]))))


def opening_schedule(source_bytes: bytes) -> tuple:
    """Every opening schedule row of the set (general two-level reader, each page whose text names a schedule);
    repeated marks with the same dimensions and dimension basis are one row;
    contradictory sizes or leaf/frame/opening bases remain separate candidates."""
    import fitz

    from pb_opening_schedule_v171 import parse_schedule_page

    rows = {}
    with fitz.open(stream=source_bytes, filetype="pdf") as document:
        for index in range(document.page_count):
            if "SCHEDULE" not in document[index].get_text("text").upper():
                continue
            for entry in parse_schedule_page(document[index], index + 1, two_level_header=True):
                key = (str(entry.type_mark).strip().upper(), entry.width_mm, entry.height_mm,
                       str(entry.dimension_basis or ""))
                rows.setdefault(key, entry)
    return tuple(rows[key] for key in sorted(rows, key=lambda k: (k[0], k[1] or 0, k[2] or 0, k[3])))


def wall_faces_for_page(source_bytes: bytes, *, source_sha256: str, general_page_index: int,
                        chain_records: Sequence[Any], ceiling_heights_mm: Mapping[str, Optional[float]],
                        nonrectangular_height_resolver=None, ceiling_height_receipts=None,
                        include_native_jamb_reference=False):
    """Doors and wall faces of one general plan, building its rings once. Returns (door records, wall faces)."""
    import hashlib

    if hashlib.sha256(source_bytes).hexdigest() != source_sha256:
        return (), ()
    import fitz

    from pb_doorway_tag_opening_shadow import bind_door_tags, sheet_ratio
    from pb_layered_ring_room_label_binding_shadow import RING_FLAGS, bind_ring_room_names, source_room_names
    from pb_layered_wall_doorway_room_ring_shadow import build_from_pdf_bytes

    schedule = opening_schedule(source_bytes)
    with fitz.open(stream=source_bytes, filetype="pdf") as document:
        words = document[general_page_index].get_text("words")
        drawings = document[general_page_index].get_drawings() if include_native_jamb_reference else ()
    marks = {str(e.type_mark).strip().upper() for e in schedule}
    tags = sorted((str(w[4]).strip().upper(), tuple(float(v) for v in w[:4])) for w in words
                  if str(w[4]).strip().upper() in marks)
    built = build_from_pdf_bytes(source_bytes, source_sha256=source_sha256, page_index=general_page_index,
                                 **RING_FLAGS)
    rings = bind_ring_room_names(built.rings, source_room_names(words), source_sha256=source_sha256,
                                 page_index=general_page_index)
    doors = bind_door_tags(tags, built.closures, rings, schedule, mm_per_point=sheet_ratio(chain_records),
                           source_sha256=source_sha256, page_index=general_page_index)
    polygons = {r.record_id: g.polygon_pdf_pts for r in rings for g in built.rings if g.record_id == r.ring_record_id}
    if include_native_jamb_reference:
        from pb_chain_wall_native_jamb_gap import recover_closed_ring_native_gaps
        recovered=recover_closed_ring_native_gaps(drawings,tags,rings,schedule,doors,
            source_sha256=source_sha256,page_index=general_page_index,
            mm_per_point=sheet_ratio(chain_records),ring_polygons=polygons)
        recovered_keys={(d.mark,d.tag_bbox) for d in recovered}
        doors=tuple(d for d in doors if (d.mark,d.tag_bbox) not in recovered_keys)+recovered
    heights = dict(ceiling_heights_mm)
    height_receipts = dict(ceiling_height_receipts or {})
    if nonrectangular_height_resolver is not None:
        for record in chain_records:
            own = [r for r in rings if tuple(r.ring_bbox_pdf_pts)==tuple(record.general_ring_bbox)
                   and r.room_names==(record.room_name,)]
            if len(own)!=1:
                continue
            polygon = polygons.get(own[0].record_id, ())
            if polygon and not _rectangular(record, own[0], record.general_ring_bbox,
                                             {own[0].record_id: outer_area_pt2(polygon)}):
                resolved = nonrectangular_height_resolver(polygon)
                height_receipts.pop(record.record_id,None)
                if isinstance(resolved, tuple) and len(resolved)==2:
                    heights[record.record_id], proof = resolved
                    if proof is not None:
                        height_receipts[record.record_id] = {**proof,"chain_record_id":record.record_id}
                else:
                    heights[record.record_id] = resolved
    faces = measure_wall_faces(chain_records, rings, doors, heights, source_sha256=source_sha256,
                               opening_tags=opening_tags_on_page(words), ring_polygons=polygons,
                               ceiling_height_receipts=height_receipts)
    return doors, faces


__all__ = ["ChainRoomWallFace", "measure_wall_faces", "opening_schedule", "opening_tags_on_page", "outer_area_pt2",
           "wall_faces_for_page"]
