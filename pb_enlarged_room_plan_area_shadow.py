"""Shadow only: room areas from an enlarged room plan's own figured width and depth (12 December 2026).

Some sets draw a room twice: small on the general floor plan, and again as an enlarged plan beside its internal
elevations, where the room's width and depth are figured (Maryborough A500-A503). The general plan may carry no
usable scale, so its rooms cannot be measured there. This module measures a named room on the enlarged plan with
the rules the same-view room-area authority already uses for layered doorway rings:

* the room outline is a CANDIDATE layered doorway ring bound to exactly one whole-line source room name
  (``pb_layered_ring_room_label_binding_shadow``);
* the dimensions are the source-owned native figured dimensions of that page
  (``pb_cross_view_room_area_authority._trusted_native_dimensions_for_page``);
* a (width, depth) pair counts only when its witness box equals the ring's box
  (``figured_box_pair_count`` = 1, the layered-ring tolerance) and the two spans imply one drawing ratio
  (``_figured_pair_scale_consistent``); pairs are deduplicated by span identity;
* exactly one pair measures the room. A rectangle's area is width x depth; any other ring is its own polygon
  scaled by each axis's own figured ratio (``_face_polygon_area_m2_from_figured_pair``).

No pair, or two different pairs, abstains with a reason. A room is linked to a room of the general plan only when
its name occurs exactly once on both sheets. Every record is diagnostic only; nothing reaches a customer row.
"""
from __future__ import annotations

import hashlib
from dataclasses import dataclass
from typing import Any, Mapping, Optional, Sequence

from pb_migration_contracts import EvidenceResolutionStatus, stable_contract_id

SCHEMA_VERSION = "enlarged_room_plan_area_shadow/1.0.0"
REASON_MEASURED = "enlarged_plan_one_figured_pair"
REASON_NO_PAIR = "enlarged_plan_no_figured_pair_on_ring_box"
REASON_MANY_PAIRS = "enlarged_plan_several_figured_pairs"
REASON_AREA_INVALID = "enlarged_plan_area_invalid"
LINK_UNIQUE_NAME = "general_plan_name_unique_on_both_sheets"
LINK_NAME_NOT_UNIQUE = "general_plan_name_not_unique"
LINK_NAME_ABSENT = "general_plan_name_absent"


@dataclass(frozen=True)
class EnlargedRoomArea:
    record_id: str
    page_index: int
    room_name: str
    ring_record_id: str
    status: EvidenceResolutionStatus
    reason_code: str
    width_mm: Optional[float]
    depth_mm: Optional[float]
    area_m2: Optional[float]
    rectangle: bool
    general_plan_link: str = ""
    general_plan_ring_record_id: str = ""
    schema_version: str = SCHEMA_VERSION
    diagnostic_only: bool = True
    takeoff_eligible: bool = False
    commercial_projection_allowed: bool = False

    def to_dict(self) -> dict:
        return {k: (v.value if isinstance(v, EvidenceResolutionStatus) else v) for k, v in self.__dict__.items()}


def _is_rectangle(polygon: Sequence[Sequence[float]], bbox: Sequence[float]) -> bool:
    from shapely.geometry import Polygon

    box_area = (float(bbox[2]) - float(bbox[0])) * (float(bbox[3]) - float(bbox[1]))
    return box_area > 0 and abs(Polygon(polygon).area - box_area) <= 1e-6 * box_area


def measure_named_rings(rings: Sequence[Any], bindings: Sequence[Any], dimensions: Sequence[Any], *,
                        page_id: str, page_index: int, source_sha256: str) -> tuple[EnlargedRoomArea, ...]:
    """One record per CANDIDATE named ring. ``dimensions`` are the page's trusted native figured dimensions."""
    from pb_cross_view_room_area_authority import _figured_pair_scale_consistent
    from pb_layered_wall_doorway_room_face_scope_shadow import RING_FIGURED_BOX_TOLERANCE_PT, figured_box_pair_count
    from pb_same_view_room_area_authority import _face_polygon_area_m2_from_figured_pair, _figured_pair_span_identity

    by_id = {ring.record_id: ring for ring in rings}
    horizontals = [d for d in dimensions if d.orientation == "horizontal"]
    verticals = [d for d in dimensions if d.orientation == "vertical"]
    out = []
    for binding in bindings:
        if binding.status is not EvidenceResolutionStatus.CANDIDATE or len(binding.room_names) != 1:
            continue
        ring = by_id[binding.ring_record_id]
        pairs = {}
        for h in horizontals:
            for v in verticals:
                if (figured_box_pair_count(ring.bbox_pdf_pts, (h, v), tolerance_pt=RING_FIGURED_BOX_TOLERANCE_PT,
                                           face_polygon=ring.polygon_pdf_pts) == 1
                        and _figured_pair_scale_consistent(page_id=page_id, horizontal=h, vertical=v)):
                    pairs.setdefault(_figured_pair_span_identity(h, v), (h, v))
        rectangle = _is_rectangle(ring.polygon_pdf_pts, ring.bbox_pdf_pts)
        width = depth = area = None
        if not pairs:
            status, reason = EvidenceResolutionStatus.ABSTAINED, REASON_NO_PAIR
        elif len(pairs) > 1:
            status, reason = EvidenceResolutionStatus.CONFLICT, REASON_MANY_PAIRS
        else:
            h, v = next(iter(pairs.values()))
            width, depth = float(h.value_mm), float(v.value_mm)
            area = (round(width * depth / 1_000_000.0, 6) if rectangle
                    else _face_polygon_area_m2_from_figured_pair(ring.polygon_pdf_pts, h, v))
            status, reason = ((EvidenceResolutionStatus.CANDIDATE, REASON_MEASURED) if area
                              else (EvidenceResolutionStatus.ABSTAINED, REASON_AREA_INVALID))
        name = binding.room_names[0]
        record_id = stable_contract_id("enlarged_room_plan_area", {
            "source_sha256": source_sha256, "page_index": page_index, "ring": ring.record_id, "name": name,
            "pairs": sorted(repr(key) for key in pairs), "reason": reason})
        out.append(EnlargedRoomArea(record_id, page_index, name, ring.record_id, status, reason, width, depth, area,
                                    rectangle))
    return tuple(sorted(out, key=lambda r: (r.page_index, r.room_name, r.ring_record_id)))


def link_to_general_plan(records: Sequence[EnlargedRoomArea], general_bindings: Sequence[Any]
                         ) -> tuple[EnlargedRoomArea, ...]:
    """Name links only: a name that occurs once among the enlarged sheets and once on the general plan."""
    from dataclasses import replace

    general = {}
    for binding in general_bindings:
        if binding.status is EvidenceResolutionStatus.CANDIDATE and len(binding.room_names) == 1:
            general.setdefault(binding.room_names[0], []).append(binding.ring_record_id)
    enlarged_counts: Mapping[str, int] = {}
    for record in records:
        enlarged_counts[record.room_name] = enlarged_counts.get(record.room_name, 0) + 1
    out = []
    for record in records:
        rings = general.get(record.room_name, [])
        if not rings:
            out.append(replace(record, general_plan_link=LINK_NAME_ABSENT))
        elif len(rings) != 1 or enlarged_counts[record.room_name] != 1:
            out.append(replace(record, general_plan_link=LINK_NAME_NOT_UNIQUE))
        else:
            out.append(replace(record, general_plan_link=LINK_UNIQUE_NAME, general_plan_ring_record_id=rings[0]))
    return tuple(out)


def measure_enlarged_plans(source_bytes: bytes, *, source_sha256: str, enlarged_page_indices: Sequence[int],
                           general_page_index: int) -> tuple[EnlargedRoomArea, ...]:
    """Original bytes in, diagnostic records out. Pages are 0-based."""
    if hashlib.sha256(source_bytes).hexdigest() != source_sha256:
        return ()
    import fitz
    from pb_cross_view_room_area_authority import _trusted_native_dimensions_for_page
    from pb_layered_ring_room_label_binding_shadow import RING_FLAGS, bind_ring_room_names, source_room_names
    from pb_layered_wall_doorway_room_ring_shadow import build_from_pdf_bytes
    from pb_source_visibility_authority import SourceVisibilityProducer

    page_ids = tuple(str(index + 1) for index in enlarged_page_indices)
    source = SourceVisibilityProducer(producer_method="enlarged-room-plan-area-shadow", producer_version="1")
    published = source.ingest_native_pdf_bytes(document_id=f"sha256:{source_sha256}", source_bytes=source_bytes,
                                               source_locator=f"sha256:{source_sha256}", page_ids=page_ids)
    with fitz.open(stream=source_bytes, filetype="pdf") as document:
        words = {index: document[index].get_text("words")
                 for index in (*enlarged_page_indices, general_page_index)}
    records = []
    for index in enlarged_page_indices:
        result = build_from_pdf_bytes(source_bytes, source_sha256=source_sha256, page_index=index, **RING_FLAGS)
        bindings = bind_ring_room_names(result.rings, source_room_names(words[index]), source_sha256=source_sha256,
                                        page_index=index)
        dimensions = _trusted_native_dimensions_for_page(source, revision_id=published.revision.revision_id,
                                                         page_id=str(index + 1))
        records.extend(measure_named_rings(result.rings, bindings, dimensions, page_id=str(index + 1),
                                           page_index=index, source_sha256=source_sha256))
    general = build_from_pdf_bytes(source_bytes, source_sha256=source_sha256, page_index=general_page_index,
                                   **RING_FLAGS)
    general_bindings = bind_ring_room_names(general.rings, source_room_names(words[general_page_index]),
                                            source_sha256=source_sha256, page_index=general_page_index)
    return link_to_general_plan(records, general_bindings)


__all__ = ["EnlargedRoomArea", "link_to_general_plan", "measure_enlarged_plans", "measure_named_rings"]
