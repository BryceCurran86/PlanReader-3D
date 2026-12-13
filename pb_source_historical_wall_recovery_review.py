"""Recover original native wall-face/jamb candidates; not wall or room authority."""
from __future__ import annotations

from hashlib import sha256

from pb_layered_wall_doorway_room_ring_shadow import (
    _collect_merged_collinear_dark_face_strips,
    _collect_door_jamb_return_strips,
    _without_door_owned_paths,
)
from pb_next_wall_ring_preview import (
    _clip_drawing_items, _entry_primitive_count, _collect_stroke_pair_strips,
)
from pb_source_segmented_door_swing_shadow import collect_source_black_segmented_door_swings
from pb_source_native_wall_role_and_junction_shadow import classify_native_path_role


def _receipt(strip, rows, *, independent_jamb_support=False):
    ids = strip.native_path_indices()
    return {
        "native_path_indices": list(ids),
        "bounds_pdf_pts": [float(v) for v in strip.polygon.bounds],
        "source_path_roles": [classify_native_path_role(rows[i], i) for i in ids],
        "independent_paired_jamb_support": independent_jamb_support,
        "physical_wall_authenticated": False,
        "measurement_authorized": False,
        "commercial_publishable": False,
    }


def review_scoped_historical_wall_candidates(rows, *, viewport):
    """Original filtered rows in an independently resolved native plan extent.

    Keep all source ordinals. The old face collector can find drafting or
    equipment contours, so no recovered band is inserted into wall barriers.
    Jamb support derived from a speculative merged face is kept distinct
    from a return that is supported by the existing paired-face collector.
    """
    scoped = _clip_drawing_items(rows, viewport)
    if _entry_primitive_count(scoped) > 20000:
        return None
    witnesses = collect_source_black_segmented_door_swings(scoped)
    wall_ink = _without_door_owned_paths(scoped, witnesses)
    paired = _collect_stroke_pair_strips(wall_ink)
    merged = _collect_merged_collinear_dark_face_strips(wall_ink)
    jambs = _collect_door_jamb_return_strips(scoped, witnesses, paired + merged)
    independent = _collect_door_jamb_return_strips(scoped, witnesses, paired)
    def key(strip):
        return strip.native_path_indices(), tuple(strip.polygon.bounds)
    independently_supported = {key(s) for s in independent}
    return {
        "merged_face_candidates": [_receipt(s, scoped) for s in merged],
        "door_jamb_candidates": [
            _receipt(s, scoped, independent_jamb_support=key(s) in independently_supported)
            for s in jambs
        ],
        "existing_paired_face_count": len(paired),
        "merged_face_candidate_count": len(merged),
        "door_jamb_candidate_count": len(jambs),
        "independent_paired_jamb_candidate_count": len(independently_supported),
    }


def recover_historical_wall_candidate_review(source_bytes, rows, *, source_sha256, page_index):
    """Resolve the actual original plan view before inspecting historical ink.

    A missing/ambiguous source view never licenses an assumed page crop.
    The caller receives evidence for review only; no canonical barrier or
    commercial quantity is created by this recovery.
    """
    packet = {
        "source_sha256": source_sha256, "page_index": page_index,
        "status": "ABSTAINED", "topology_only": True,
        "applies_to_canonical_barriers": False,
        "physical_wall_authenticated": False,
        "measurement_authorized": False, "commercial_publishable": False,
    }
    if sha256(source_bytes).hexdigest() != source_sha256:
        return dict(packet, reason="source_digest_mismatch")
    from pb_source_visibility_authority import SourceVisibilityProducer
    from pb_viewport_segmentation import segment_source_page_viewports, is_authoritative_derived_viewport
    source = SourceVisibilityProducer(producer_method="live-physical-net-wall", producer_version="1")
    page_id = str(page_index + 1)
    published = source.ingest_native_pdf_bytes(
        document_id="live-source:" + source_sha256[:32],
        source_bytes=source_bytes, source_locator="memory://original-source-wall-review.pdf",
        page_ids=(page_id,),
    )
    if published is None:
        return dict(packet, reason="source_page_unavailable")
    views = [
        v for v in segment_source_page_viewports(
            source, revision_id=published.revision.revision_id,
            page_id=page_id, physical_plan_view_shadow=True)
        if v.view_type == "floor_plan" and v.bounding_box is not None
        and (v.status == "resolved" or is_authoritative_derived_viewport(v))
    ]
    if len(views) != 1:
        return dict(packet, reason="unique_original_floor_plan_view_unresolved")
    view = views[0]
    evidence = review_scoped_historical_wall_candidates(rows, viewport=tuple(view.bounding_box))
    if evidence is None:
        return dict(packet, reason="source_structural_primitive_cap")
    return dict(packet, status="CANDIDATE", reason="historical_source_candidates_recovered_for_review",
                viewport_id=view.view_id, viewport_pdf_pts=list(view.bounding_box), **evidence)
