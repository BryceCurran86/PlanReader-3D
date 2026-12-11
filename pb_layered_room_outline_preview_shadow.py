"""Room outlines for the canonical preview from the layered dark-painted builder, when the room tracer formed none (opt-in shadow).

The preview's own room tracer reads fewer wall faces than the layered builder. On a page where it encloses nothing, this block reports
what the layered builder encloses on the very rows the preview scoped. It is a separate, additive record: it never enters the preview's
rooms, walls, closures, exterior or trace model, and it carries no scale, area in metres, quantity or publication.
"""
from __future__ import annotations

from typing import Any, Mapping, Sequence

from pb_layered_wall_doorway_room_ring_shadow import build_layered_wall_doorway_room_rings

SCHEMA_VERSION = "1.0.0"
PRODUCER = "pb_layered_wall_doorway_room_ring_shadow.build_layered_wall_doorway_room_rings(wall_outline_continuity=True)"


def layered_room_outlines(
    rows: Sequence[Mapping[str, Any]], *, source_sha256: str, page_index: int, preview_room_count: int, native_vector_rows: bool,
) -> dict[str, Any]:
    """The block. ``builder_called`` is False, with a reason, when the preview already has rooms or the page is a raster underlay."""
    block: dict[str, Any] = {
        "schema_version": SCHEMA_VERSION, "producer": PRODUCER, "source_sha256": source_sha256, "page_index": page_index,
        "builder_called": False, "reason": "", "candidate_count": 0, "unresolved_count": 0, "outlines": [], "enclosed_wall_outlines": [],
        "applied_to_preview_topology": False, "quantity_authorized": False, "commercial_publishable": False,
    }
    if preview_room_count:
        return {**block, "reason": "preview_already_has_room_candidates"}
    if not native_vector_rows:
        return {**block, "reason": "no_native_vector_wall_rows"}
    result = build_layered_wall_doorway_room_rings(
        rows, source_sha256=source_sha256, page_index=page_index, dark_painted_wall_source=True, door_jamb_returns=True,
        jamb_caps_must_be_wall_ends=True, wall_mounted_symbol_exclusion=True, sliding_leaf_frame_closure=True,
        aperture_complete_closures=True, wall_end_stroke_closures=True, wall_outline_continuity=True)
    outlines = [{
        "outline_id": ring.record_id, "status": ring.status.value, "reason_codes": list(ring.reason_codes),
        "polygon_pdf_pts": [list(point) for point in ring.polygon_pdf_pts],
        "interior_hole_rings_pdf_pts": [[list(point) for point in hole] for hole in ring.interior_hole_rings_pdf_pts],
        "source_wall_path_indices": list(ring.bounding_wall_path_indices), "doorway_closure_ids": list(ring.bounding_closure_ids),
        "metric_area_issued": False,
    } for ring in result.rings]
    candidates = sum(outline["status"] == "candidate" for outline in outlines)
    return {**block, "builder_called": True, "reason": result.reason_codes[0], "candidate_count": candidates,
            "unresolved_count": len(outlines) - candidates, "outlines": outlines,
            "enclosed_wall_outlines": [{key: list(value) if isinstance(value, tuple) else value for key, value in row.items()}
                                       for row in result.enclosed_wall_outlines]}


__all__ = ["PRODUCER", "SCHEMA_VERSION", "layered_room_outlines"]
