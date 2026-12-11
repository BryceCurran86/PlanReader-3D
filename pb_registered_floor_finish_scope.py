"""Recover room-local finished-face authority from original registered cross-sheet proof.

The general page graph may have named a small internal drawing pocket instead
of the actual measured room. Never alias its raw edges to a different wall.
Reissue a separately scoped physical room from the producer's authenticated
target rectangle, then re-run the original area and finish producers.
"""
from __future__ import annotations

from collections import Counter, defaultdict
from dataclasses import dataclass, replace
import hashlib
from types import SimpleNamespace
from weakref import WeakValueDictionary

from pb_migration_contracts import EvidenceResolutionStatus as Status, stable_contract_id

_SEAL = object()
_ISSUED = WeakValueDictionary()


@dataclass(frozen=True)
class RegisteredFloorFinishScope:
    old_floor_id: str
    old_room_id: str
    original_quantity_id: str | None
    correspondence: object
    claim: object
    area_record: object = None
    original_floor: object = None
    original_room: object = None
    _seal: object = None

    def __post_init__(self):
        if self._seal is not _SEAL:
            raise TypeError("source-issued recovery scope required")


def _target_polygon(receipt, room, payload):
    import fitz
    from shapely.geometry import Polygon, box
    old = Polygon(room.polygon_pdf_pts)
    target = box(*receipt.target_box_pdf_pts)
    if not old.is_valid or old.area <= 0 or not target.is_valid or target.area <= 0:
        return None
    if not target.covers(old):
        return None
    if not room.room_label or not room.viewport_id:
        return None
    name = tuple(room.room_label.upper().split())
    with fitz.open(stream=payload, filetype="pdf") as doc:
        lines = defaultdict(list)
        for w in doc[int(receipt.target_page_id)-1].get_text("words"):
            lines[w[5], w[6]].append(w)
    hits = []
    for words in lines.values():
        words.sort(key=lambda w:w[7])
        if tuple(str(w[4]).upper() for w in words) != name:
            continue
        glyph = box(min(w[0] for w in words),min(w[1] for w in words),
                    max(w[2] for w in words),max(w[3] for w in words))
        if target.contains(glyph):
            hits.append(glyph)
    # The source label must independently own the target and intersect the
    # previously selected pocket. A neighbouring room cannot inherit its area.
    if len(hits) != 1 or not old.intersects(hits[0]):
        return None
    x0,y0,x1,y1=target.bounds
    return ((x0,y0),(x1,y0),(x1,y1),(x0,y1))


def _registered_recovery_area(receipt, area_records, quantities, floor):
    """Use independently issued room area when no prior finish was issued.

    Existing finish claims must still agree exactly; a blocked or competing
    claim is not equivalent to an absent claim.
    """
    from pb_cross_view_room_area_authority import get_authenticated_room_area_record
    import math

    matches = tuple(a for a in area_records
                    if a.physical_room_id == receipt.physical_room_id
                    and a.source_room_face_record_id == receipt.source_room_face_record_id)
    if len(matches) != 1:
        return None
    record = matches[0]
    ev = record.area_evidence
    if (get_authenticated_room_area_record(receipt.snapshot_id, ev.evidence_id) is not record
            or ev.status is not Status.CORROBORATED
            or ev.kind != "explicit_room_area"
            or ev.unit not in ("m2", "m²")
            or type(ev.normalized_value) not in (float, int)
            or not math.isfinite(ev.normalized_value)
            or ev.normalized_value <= 0
            or floor.metric_area_m2 != ev.normalized_value):
        return None
    if len(quantities) > 1:
        return None
    if quantities:
        q = quantities[0]
        if (q.abstained or q.blocking_reasons or q.family != "floor_finish_area"
                or tuple(q.input_entity_ids) != (receipt.canonical_floor_id,)
                or q.value != ev.normalized_value
                or q.status != "firm"):
            return None
        return ev.normalized_value, q.quantity_id
    return ev.normalized_value, None


def recover_registered_floor_finish_scopes(*,source,rooms,floors,room_areas,
                                             correspondences,quantities,diagnostics=None):
    def note(reason):
        if diagnostics is not None:
            diagnostics.append(reason)
    from shapely.geometry import Polygon
    from pb_live_canonical_room_composition import _physical_room_id
    from pb_source_cross_view_floor_correspondence_shadow import (
        resolve_registered_cross_sheet_floor_correspondences,
        compose_authenticated_cross_sheet_room_and_floor,
        compose_authenticated_cross_sheet_physical_claim,
        enrich_cross_sheet_floor_with_documented_area,
        _REGISTERED_FLOOR_CORRESPONDENCES_BY_SNAPSHOT,
    )
    from pb_cross_view_room_area_authority import CrossViewRoomAreaProducer
    from pb_cross_view_floor_finish_authority import (
        CrossViewFloorFinishProducer,enrich_live_canonical_floor_finishes,
    )
    from pb_source_green_hatch_room_exclusion import (
        collect_native_green_hatch_exclusions,quarantine_ordinary_hatched_floor_quantities,
    )
    accepted=resolve_registered_cross_sheet_floor_correspondences(
        source=source,cross_view_area=room_areas,canonical_floors=floors,
        issued_records=tuple(correspondences))
    note(f"registered_receipts:{len(accepted)}")
    by_floor=defaultdict(list)
    for q in quantities:
        for owner in set(q.input_entity_ids):
            by_floor[owner].append(q)
    measured={r.physical_room_id for r in room_areas.records}
    recovered=[]
    for receipt in accepted:
        old_floors=[f for f in floors.floors if f.canonical_floor_id==receipt.canonical_floor_id]
        old_rooms=[r for r in rooms.rooms if r.canonical_room_id==receipt.physical_room_id]
        qs=by_floor[receipt.canonical_floor_id]
        if len(old_floors)!=1 or len(old_rooms)!=1:
            note("nonunique_room_or_floor")
            continue
        old_floor,old_room=old_floors[0],old_rooms[0]
        basis = _registered_recovery_area(receipt, room_areas.records, qs, old_floor)
        if basis is None:
            note("registered_recovery_area_or_quantity_unproven")
            continue
        area_value, original_quantity_id = basis
        if (old_room.wall_relationships_complete or old_floor.canonical_bounding_wall_ids
                or old_room.source_room_face_record_id!=receipt.source_room_face_record_id
                or old_floor.source_room_face_record_id!=receipt.source_room_face_record_id
                or old_floor.room_entity_id!=old_room.canonical_room_id
                or old_floor.polygon_pdf_pts!=old_room.polygon_pdf_pts
                or tuple(getattr(old_room,k) for k in ("document_id","revision_id","source_sha256","snapshot_id","page_id"))
                   != (receipt.document_id,receipt.revision_id,receipt.source_sha256,receipt.snapshot_id,receipt.target_page_id)
                or old_floor.metric_area_m2!=area_value):
            note("original_scope_lineage_or_area_mismatch")
            continue
        published=source.published_snapshot_for_revision(receipt.revision_id)
        if published is None or published.snapshot.snapshot_id!=receipt.snapshot_id:
            note("source_snapshot_mismatch")
            continue
        store=getattr(source, "_store", None) or getattr(getattr(source, "_producer", None), "_store", None)
        if store is None:
            note("source_store_unavailable")
            continue
        payload=store.source_bytes_by_revision.get(receipt.revision_id)
        if type(payload) is not bytes or hashlib.sha256(payload).hexdigest()!=receipt.source_sha256:
            note("source_bytes_mismatch")
            continue
        try:
            polygon=_target_polygon(receipt,old_room,payload)
            if polygon is None:
                from shapely.geometry import box as _box
                old_poly = Polygon(old_room.polygon_pdf_pts)
                target_box = _box(*receipt.target_box_pdf_pts)
                if (not old_poly.is_valid or old_poly.area <= 0
                        or not target_box.is_valid or target_box.area <= 0
                        or old_poly.intersection(target_box).area / max(old_poly.area, target_box.area) < 0.70):
                    note("target_room_label_or_containment_unproven")
                    continue
                if any(r.canonical_room_id!=old_room.canonical_room_id
                       and r.canonical_room_id in measured and r.page_id==old_room.page_id
                       and r.snapshot_id==old_room.snapshot_id
                       and old_poly.intersection(Polygon(r.polygon_pdf_pts)).area>0
                       for r in rooms.rooms):
                    note("competing_measured_room")
                    continue
                area_matches = tuple(
                    a for a in room_areas.records
                    if a.physical_room_id == receipt.physical_room_id
                    and a.source_room_face_record_id == receipt.source_room_face_record_id
                )
                if len(area_matches) != 1:
                    note("reissued_documented_area_mismatch")
                    continue
                _, _, local_walls = compose_authenticated_cross_sheet_room_and_floor(
                    published=published, correspondence=receipt,
                    room_label=old_room.room_label, viewport_id=old_room.viewport_id,
                )
                mapping={w.canonical_wall_id:stable_contract_id("registered_finished_face",
                    {"proof":receipt.record_id,"side":w.canonical_wall_id,
                     "members":tuple(m.centerline_pts for m in w.plan_members)},digest_chars=32)
                    for w in local_walls.walls}
                local_walls=replace(local_walls,walls=tuple(replace(w,
                    canonical_wall_id=mapping[w.canonical_wall_id],
                    physical_wall_id=mapping[w.canonical_wall_id],
                    plan_members=tuple(replace(m,physical_identity_id=mapping[w.canonical_wall_id])
                                       for m in w.plan_members)) for w in local_walls.walls),
                    candidate_to_canonical_wall_id={k:mapping[v] for k,v in local_walls.candidate_to_canonical_wall_id.items()})
                wall_ids = tuple(w.canonical_wall_id for w in local_walls.walls)
                promoted_room = replace(
                    old_room,
                    bounding_wall_ids=wall_ids,
                    canonical_bounding_wall_ids=wall_ids,
                    wall_relationships_complete=True,
                )
                promoted_floor = replace(
                    old_floor,
                    bounding_wall_ids=wall_ids,
                    canonical_bounding_wall_ids=wall_ids,
                )
                promoted_rooms_comp = replace(rooms, rooms=(promoted_room,))
                promoted_floors_comp = replace(floors, floors=(promoted_floor,))
                if original_quantity_id is not None and len(qs) == 1:
                    finish_res = SimpleNamespace(status=Status.CORROBORATED, quantities=(qs[0],))
                else:
                    areas_comp = replace(room_areas, records=area_matches)
                    finish_res = CrossViewFloorFinishProducer.for_source_owned_plan_view_shadow(
                        source=source,
                        room_areas=areas_comp,
                        floors=promoted_floors_comp,
                        page_ids=(receipt.support_page_id,),
                        correspondence_records=(receipt,),
                    ).publish()
                    if finish_res.status is not Status.CORROBORATED or len(finish_res.quantities) != 1:
                        note(
                            f"reissued_finish_unavailable:{finish_res.status.value}:"
                            f"{','.join(finish_res.reason_codes)}:n={len(finish_res.quantities)}"
                        )
                        continue
                    new_q = finish_res.quantities[0]
                    if new_q.abstained or new_q.blocking_reasons or new_q.value != area_value:
                        note("reissued_finish_value_or_authority_mismatch")
                        continue
                    promoted_floors_comp = enrich_live_canonical_floor_finishes(promoted_floors_comp, finish_res)
                hatch=collect_native_green_hatch_exclusions(payload,promoted_floors_comp.floors)
                if quarantine_ordinary_hatched_floor_quantities(finish_res.quantities,hatch)!=finish_res.quantities:
                    note("green_hatch_exclusion")
                    continue
                local_claim=compose_authenticated_cross_sheet_physical_claim(
                    published=published,
                    correspondence=receipt,
                    rooms=promoted_rooms_comp,
                    floors=promoted_floors_comp,
                    walls=local_walls,
                    finish_result=finish_res,
                )
                if local_claim.status is not Status.CORROBORATED:
                    note("local_physical_claim_rejected")
                    continue
                from pb_live_floor_finish_area_source_closed_export import build_live_floor_finish_area_source_traces
                if len(build_live_floor_finish_area_source_traces(local_claim,workspace_id=1,
                                                                   project_id="source_scope_validation"))!=1:
                    note("local_source_trace_incomplete")
                    continue
                scope=RegisteredFloorFinishScope(
                    old_floor.canonical_floor_id,
                    old_room.canonical_room_id,
                    original_quantity_id,
                    receipt,
                    local_claim,
                    area_record=area_matches[0],
                    original_floor=old_floor,
                    original_room=old_room,
                    _seal=_SEAL,
                )
                key=(receipt.record_id,original_quantity_id)
                prior=_ISSUED.get(key)
                if prior is not None:
                    if prior != scope:
                        note("competing_recovered_scope_receipt")
                        continue
                    scope=prior
                else:
                    _ISSUED[key]=scope
                recovered.append(scope)
                note("in_place_corroborated_finished_face_recovered")
                continue
            target=Polygon(polygon)
            # Reject a proposed recovery that engulfs any other measured room.
            if any(r.canonical_room_id!=old_room.canonical_room_id
                   and r.canonical_room_id in measured and r.page_id==old_room.page_id
                   and r.snapshot_id==old_room.snapshot_id
                   and target.intersection(Polygon(r.polygon_pdf_pts)).area>0
                   for r in rooms.rooms):
                note("competing_measured_room")
                continue
            new_room_id=_physical_room_id(SimpleNamespace(document_id=receipt.document_id,
                page_id=receipt.target_page_id,polygon_pdf_pts=polygon),viewport_id=old_room.viewport_id)
            new_floor_id=stable_contract_id("physical_room_floor_surface",{
                "document_id":receipt.document_id,"physical_room_id":new_room_id,"surface_role":"floor"},digest_chars=32)
            face_id=stable_contract_id("cross_sheet_recovered_room_face",{
                "original_proof":receipt.record_id,"source_sha256":receipt.source_sha256,
                "snapshot_id":receipt.snapshot_id,"polygon":polygon},digest_chars=32)
            rebound_id=stable_contract_id("cross_sheet_recovered_floor_correspondence",{
                "source_proof":receipt.record_id,"floor":new_floor_id,"room":new_room_id,
                "face":face_id},digest_chars=32)
            rebound=replace(receipt,record_id=rebound_id,canonical_floor_id=new_floor_id,
                physical_room_id=new_room_id,source_room_face_record_id=face_id)
            # This is a derived address for the same immutable registered source
            # proof. All geometric, doorway and original-material evidence is
            # retained unchanged; the room address is derived from the true ring.
            rebound=_REGISTERED_FLOOR_CORRESPONDENCES_BY_SNAPSHOT.register_issued(
                ((rebound.snapshot_id,rebound.record_id),(rebound.revision_id,rebound.record_id)),rebound)
            local_rooms,local_floors,local_walls=compose_authenticated_cross_sheet_room_and_floor(
                published=published,correspondence=rebound,room_label=old_room.room_label,
                viewport_id=old_room.viewport_id)
            # A local finished face is not the global wall body. Use its own
            # source-proof scoped address, including the side/extent.
            mapping={w.canonical_wall_id:stable_contract_id("registered_finished_face",
                {"proof":rebound.record_id,"side":w.canonical_wall_id,
                 "members":tuple(m.centerline_pts for m in w.plan_members)},digest_chars=32)
                for w in local_walls.walls}
            local_walls=replace(local_walls,walls=tuple(replace(w,
                canonical_wall_id=mapping[w.canonical_wall_id],
                physical_wall_id=mapping[w.canonical_wall_id],
                plan_members=tuple(replace(m,physical_identity_id=mapping[w.canonical_wall_id])
                                   for m in w.plan_members)) for w in local_walls.walls),
                candidate_to_canonical_wall_id={k:mapping[v] for k,v in local_walls.candidate_to_canonical_wall_id.items()})
            local_rooms=replace(local_rooms,rooms=tuple(replace(r,
                bounding_wall_ids=tuple(mapping[v] for v in r.bounding_wall_ids),
                canonical_bounding_wall_ids=tuple(mapping[v] for v in r.canonical_bounding_wall_ids))
                for r in local_rooms.rooms))
            from pb_live_canonical_floor_surface import compose_live_canonical_floor_surfaces
            local_floors=compose_live_canonical_floor_surfaces(local_rooms)
            areas=CrossViewRoomAreaProducer.from_source(source=source,rooms=local_rooms).publish()
            if (areas.status is not Status.CORROBORATED or len(areas.records)!=1
                    or areas.records[0].area_evidence.normalized_value!=area_value):
                note("reissued_documented_area_mismatch")
                continue
            validated=resolve_registered_cross_sheet_floor_correspondences(
                source=source,cross_view_area=areas,canonical_floors=local_floors,
                issued_records=(rebound,))
            if validated!=(rebound,):
                note("reissued_correspondence_rejected")
                continue
            local_floors=enrich_cross_sheet_floor_with_documented_area(
                floors=local_floors,room_areas=areas,correspondence_records=validated)
            finish=CrossViewFloorFinishProducer.for_source_owned_plan_view_shadow(
                source=source,room_areas=areas,floors=local_floors,
                page_ids=(rebound.support_page_id,),correspondence_records=validated).publish()
            if finish.status is not Status.CORROBORATED or len(finish.quantities)!=1:
                note("reissued_finish_unavailable")
                continue
            new_q=finish.quantities[0]
            if new_q.abstained or new_q.blocking_reasons or new_q.value!=area_value:
                note("reissued_finish_value_or_authority_mismatch")
                continue
            local_floors=enrich_live_canonical_floor_finishes(local_floors,finish)
            hatch=collect_native_green_hatch_exclusions(payload,local_floors.floors)
            checked=quarantine_ordinary_hatched_floor_quantities(finish.quantities,hatch)
            if checked!=finish.quantities:
                note("green_hatch_exclusion")
                continue
            local_claim=compose_authenticated_cross_sheet_physical_claim(
                published=published,correspondence=rebound,rooms=local_rooms,
                floors=local_floors,walls=local_walls,finish_result=finish)
            if local_claim.status is not Status.CORROBORATED:
                note("local_physical_claim_rejected")
                continue
            # Exercise the same source trace gate used by the live exporter.
            from pb_live_floor_finish_area_source_closed_export import build_live_floor_finish_area_source_traces
            if len(build_live_floor_finish_area_source_traces(local_claim,workspace_id=1,
                                                               project_id="source_scope_validation"))!=1:
                note("local_source_trace_incomplete")
                continue
            scope=RegisteredFloorFinishScope(old_floor.canonical_floor_id,
                old_room.canonical_room_id,original_quantity_id,rebound,local_claim,
                area_record=areas.records[0],original_floor=old_floor,original_room=old_room,_seal=_SEAL)
            # Exact replays reuse the first live receipt. A second caller
            # cannot invalidate an already issued scope by replacing its
            # registry entry, or give changed content the same source key.
            key=(rebound.record_id,original_quantity_id)
            prior=_ISSUED.get(key)
            if prior is not None:
                if prior != scope:
                    note("competing_recovered_scope_receipt")
                    continue
                scope=prior
            else:
                _ISSUED[key]=scope
            recovered.append(scope)
        except (ValueError,TypeError,RuntimeError,AttributeError,IndexError,KeyError) as exc:
            note(f"recovery_exception:{type(exc).__name__}")
            # No fallback from a failed scope proof to a fabricated association.
            continue
    _consume_open_plan_section_handoffs(
        floors=floors,
        correspondences=correspondences,
        rooms=getattr(rooms, "rooms", None),
        note=note,
    )
    counts=Counter(s.old_floor_id for s in recovered)
    new_counts=Counter(s.correspondence.canonical_floor_id for s in recovered)
    return tuple(s for s in recovered if counts[s.old_floor_id]==1
                 and new_counts[s.correspondence.canonical_floor_id]==1)


def _consume_open_plan_section_handoffs(*, floors, correspondences, note, rooms=None, walls=None):
    """Consume skipped section handoffs without unique-mark accepted rows.

    Each sibling on one parent must carry its own proposed_room_label.
    Never first/nearest, never unique-bind FT3, never FIRM. Does not append
    RegisteredFloorFinishScope objects (those remain exclusive-room recoveries).
    """
    try:
        from collections.abc import Mapping
        from pb_cursor_raster_source_recognition_runtime import (
            cursor_apply_authenticated_parent_bounding_walls_to_claim,
            cursor_attach_open_plan_section_handoffs,
            cursor_attach_open_plan_section_recoveries,
            cursor_copy_review_dimension_tokens_onto_section_row,
            cursor_hatch_cannot_issue_section_quantity,
            cursor_merge_open_plan_section_handoffs,
            cursor_open_plan_section_consume_from_claim,
            cursor_recover_authenticated_parent_bounding_walls,
        )
    except ImportError:
        note("open_plan_section_helpers_unavailable")
        return
    merged = cursor_merge_open_plan_section_handoffs(floors, correspondences)
    cursor_attach_open_plan_section_handoffs(floors, merged)
    issued = []
    for row in merged:
        if not isinstance(row, Mapping):
            continue
        label = str(row.get("proposed_room_label") or "").strip()
        floor_id = str(row.get("canonical_floor_id") or "").strip()
        if not label or not floor_id:
            note("open_plan_section_label_or_floor_unproven")
            continue
        result = cursor_open_plan_section_consume_from_claim(
            floors,
            canonical_floor_id=floor_id,
            proposed_room_label=label,
            corroborated_figured_area_m2=row.get("area_record_normalized_m2"),
        )
        if not result.get("issue_section_quantity_from_corroborated_figured_area"):
            note(str(result.get("reason") or "open_plan_section_abstain"))
            continue
        if (
            result.get("measurement_authorized")
            or result.get("commercial_publishable")
            or result.get("mint_unique_mark_correspondence")
            or result.get("unique_floor_mark_bind_allowed")
            or result.get("issue_section_quantity_from_hatch")
        ):
            note("open_plan_section_firm_or_unique_bind_blocked")
            continue
        issued.append(
            cursor_copy_review_dimension_tokens_onto_section_row(
                result,
                plan_sheet_mm_dimension_tokens=row.get(
                    "plan_sheet_mm_dimension_tokens"
                ),
                same_native_block_dimension_tokens=row.get(
                    "same_native_block_dimension_tokens"
                ),
                false_internal_wall_assumption_faces=row.get(
                    "false_internal_wall_assumption_faces"
                ),
                section_transition_gaps_pdf_pts=row.get(
                    "section_transition_gaps_pdf_pts"
                ),
                label_parent_box_pages=row.get("label_parent_box_pages"),
                same_native_block_label_code_pairs=row.get(
                    "same_native_block_label_code_pairs"
                ),
                annotation_thin_runs_pdf_pts=row.get(
                    "annotation_thin_runs_pdf_pts"
                ),
                overlapping_raster_tile_faces_pdf_pts=row.get(
                    "overlapping_raster_tile_faces_pdf_pts"
                ),
                native_vector_overlay_pdf_pts=row.get(
                    "native_vector_overlay_pdf_pts"
                ),
                raster_vector_registration_receipts=row.get(
                    "raster_vector_registration_receipts"
                ),
                internal_raster_wall_segments_pdf_pts=row.get(
                    "internal_raster_wall_segments_pdf_pts"
                ),
                raster_t_junctions_pdf_pts=row.get("raster_t_junctions_pdf_pts"),
                raster_corner_junctions_pdf_pts=row.get(
                    "raster_corner_junctions_pdf_pts"
                ),
                raster_thickness_steps_pt=row.get("raster_thickness_steps_pt"),
                double_line_vs_drafting_faces_pdf_pts=row.get(
                    "double_line_vs_drafting_faces_pdf_pts"
                ),
                isolated_raster_piers_pdf_pts=row.get(
                    "isolated_raster_piers_pdf_pts"
                ),
                angled_raster_boundaries_pdf_pts=row.get(
                    "angled_raster_boundaries_pdf_pts"
                ),
                competing_raster_perimeter_clusters=row.get(
                    "competing_raster_perimeter_clusters"
                ),
                raster_coverage_discontinuities_pdf_pts=row.get(
                    "raster_coverage_discontinuities_pdf_pts"
                ),
                unresolved_raster_wall_segment_receipts=row.get(
                    "unresolved_raster_wall_segment_receipts"
                ),
                raster_doorway_interruptions_pdf_pts=row.get(
                    "raster_doorway_interruptions_pdf_pts"
                ),
                raster_window_frame_linework_pdf_pts=row.get(
                    "raster_window_frame_linework_pdf_pts"
                ),
                raster_door_leaf_or_swing_pdf_pts=row.get(
                    "raster_door_leaf_or_swing_pdf_pts"
                ),
                raster_slider_tracks_pdf_pts=row.get(
                    "raster_slider_tracks_pdf_pts"
                ),
                raster_damaged_ink_pdf_pts=row.get(
                    "raster_damaged_ink_pdf_pts"
                ),
                raster_shared_pier_adjacent_openings_pdf_pts=row.get(
                    "raster_shared_pier_adjacent_openings_pdf_pts"
                ),
                raster_topology_only_doorway_closures_pdf_pts=row.get(
                    "raster_topology_only_doorway_closures_pdf_pts"
                ),
                raster_room_perimeter_gaps_pdf_pts=row.get(
                    "raster_room_perimeter_gaps_pdf_pts"
                ),
                raster_styles_retained=row.get("raster_styles_retained"),
                section_registration_handoffs=row.get(
                    "section_registration_handoffs"
                ),
                max_inside_face_candidates=row.get(
                    "max_inside_face_candidates"
                ),
                raster_wall_band_faces_pdf_pts=row.get(
                    "raster_wall_band_faces_pdf_pts"
                ),
                wall_vs_annotation_receipts=row.get(
                    "wall_vs_annotation_receipts"
                ),
                raster_short_returns_pdf_pts=row.get(
                    "raster_short_returns_pdf_pts"
                ),
                raster_interrupted_faces_pdf_pts=row.get(
                    "raster_interrupted_faces_pdf_pts"
                ),
                raster_genuine_wall_gaps_pdf_pts=row.get(
                    "raster_genuine_wall_gaps_pdf_pts"
                ),
                raster_budget_receipts=row.get("raster_budget_receipts"),
                protected_quantity_retention_receipts=row.get(
                    "protected_quantity_retention_receipts"
                ),
                raster_max_handoff_receipts=row.get(
                    "raster_max_handoff_receipts"
                ),
                raster_colour_receipts=row.get("raster_colour_receipts"),
                raster_snap_receipts=row.get("raster_snap_receipts"),
                raster_non_wall_loop_receipts=row.get(
                    "raster_non_wall_loop_receipts"
                ),
                raster_one_hop_receipts=row.get("raster_one_hop_receipts"),
                raster_ranking_receipts=row.get("raster_ranking_receipts"),
                raster_opening_host_receipts=row.get(
                    "raster_opening_host_receipts"
                ),
                raster_assumed_receipts=row.get("raster_assumed_receipts"),
                raster_title_block_scale_receipts=row.get(
                    "raster_title_block_scale_receipts"
                ),
                raster_competing_scale_receipts=row.get(
                    "raster_competing_scale_receipts"
                ),
                raster_hosted_opening_receipts=row.get(
                    "raster_hosted_opening_receipts"
                ),
                raster_canonical_translation_receipts=row.get(
                    "raster_canonical_translation_receipts"
                ),
                raster_gold_receipts=row.get("raster_gold_receipts"),
                raster_tie_break_receipts=row.get("raster_tie_break_receipts"),
                raster_wall_candidate_status_receipts=row.get(
                    "raster_wall_candidate_status_receipts"
                ),
                raster_filename_receipts=row.get("raster_filename_receipts"),
                raster_detection_receipts=row.get("raster_detection_receipts"),
                raster_ai_output_receipts=row.get("raster_ai_output_receipts"),
                raster_abstain_receipts=row.get("raster_abstain_receipts"),
                raster_room_face_receipts=row.get("raster_room_face_receipts"),
                raster_shadow_topology_receipts=row.get(
                    "raster_shadow_topology_receipts"
                ),
                raster_second_vocabulary_receipts=row.get(
                    "raster_second_vocabulary_receipts"
                ),
                raster_retained_candidate_receipts=row.get(
                    "raster_retained_candidate_receipts"
                ),
                raster_second_schema_receipts=row.get(
                    "raster_second_schema_receipts"
                ),
                raster_evidence_contract_receipts=row.get(
                    "raster_evidence_contract_receipts"
                ),
                raster_second_graph_receipts=row.get(
                    "raster_second_graph_receipts"
                ),
                raster_source_identity_receipts=row.get(
                    "raster_source_identity_receipts"
                ),
                raster_wall_over_opening_receipts=row.get(
                    "raster_wall_over_opening_receipts"
                ),
                raster_primitive_provenance_receipts=row.get(
                    "raster_primitive_provenance_receipts"
                ),
                raster_endpoint_id_receipts=row.get(
                    "raster_endpoint_id_receipts"
                ),
                raster_negative_retention_receipts=row.get(
                    "raster_negative_retention_receipts"
                ),
                raster_proximity_bind_receipts=row.get(
                    "raster_proximity_bind_receipts"
                ),
                raster_typical_default_receipts=row.get(
                    "raster_typical_default_receipts"
                ),
                raster_gap_arc_tag_receipts=row.get(
                    "raster_gap_arc_tag_receipts"
                ),
                raster_threshold_tune_receipts=row.get(
                    "raster_threshold_tune_receipts"
                ),
                raster_commercial_row_receipts=row.get(
                    "raster_commercial_row_receipts"
                ),
                raster_live_prediction_receipts=row.get(
                    "raster_live_prediction_receipts"
                ),
                raster_furniture_loop_receipts=row.get(
                    "raster_furniture_loop_receipts"
                ),
                raster_extract_pdf_receipts=row.get(
                    "raster_extract_pdf_receipts"
                ),
                raster_table_role_receipts=row.get(
                    "raster_table_role_receipts"
                ),
                raster_grid_role_receipts=row.get(
                    "raster_grid_role_receipts"
                ),
                raster_glazing_role_receipts=row.get(
                    "raster_glazing_role_receipts"
                ),
                raster_gap_width_receipts=row.get(
                    "raster_gap_width_receipts"
                ),
                raster_dimension_role_receipts=row.get(
                    "raster_dimension_role_receipts"
                ),
                raster_hatch_tick_receipts=row.get(
                    "raster_hatch_tick_receipts"
                ),
                raster_count_area_default_receipts=row.get(
                    "raster_count_area_default_receipts"
                ),
                raster_one_number_callout_receipts=row.get(
                    "raster_one_number_callout_receipts"
                ),
                raster_user_approved_height_receipts=row.get(
                    "raster_user_approved_height_receipts"
                ),
                raster_signed_output_receipts=row.get(
                    "raster_signed_output_receipts"
                ),
                raster_truth_separation_receipts=row.get(
                    "raster_truth_separation_receipts"
                ),
                raster_unnamed_default_height_receipts=row.get(
                    "raster_unnamed_default_height_receipts"
                ),
                raster_scorer_tolerance_receipts=row.get(
                    "raster_scorer_tolerance_receipts"
                ),
                raster_development_score_receipts=row.get(
                    "raster_development_score_receipts"
                ),
                raster_benchmark_mapping_receipts=row.get(
                    "raster_benchmark_mapping_receipts"
                ),
                raster_shared_segment_receipts=row.get(
                    "raster_shared_segment_receipts"
                ),
                raster_length_discard_receipts=row.get(
                    "raster_length_discard_receipts"
                ),
                raster_owned_height_receipts=row.get(
                    "raster_owned_height_receipts"
                ),
                raster_one_sided_host_receipts=row.get(
                    "raster_one_sided_host_receipts"
                ),
                raster_orientation_conflict_receipts=row.get(
                    "raster_orientation_conflict_receipts"
                ),
                raster_missing_jamb_receipts=row.get(
                    "raster_missing_jamb_receipts"
                ),
                raster_invalid_centerline_receipts=row.get(
                    "raster_invalid_centerline_receipts"
                ),
                raster_identity_mismatch_receipts=row.get(
                    "raster_identity_mismatch_receipts"
                ),
                raster_measurement_input_abstain_receipts=row.get(
                    "raster_measurement_input_abstain_receipts"
                ),
                raster_physical_existence_atom_receipts=row.get(
                    "raster_physical_existence_atom_receipts"
                ),
                raster_tiny_loop_receipts=row.get(
                    "raster_tiny_loop_receipts"
                ),
                raster_unsafe_viewport_receipts=row.get(
                    "raster_unsafe_viewport_receipts"
                ),
                raster_junction_review_receipts=row.get(
                    "raster_junction_review_receipts"
                ),
                raster_dashed_layer_receipts=row.get(
                    "raster_dashed_layer_receipts"
                ),
                raster_scale_binding_receipts=row.get(
                    "raster_scale_binding_receipts"
                ),
                raster_dangling_end_receipts=row.get(
                    "raster_dangling_end_receipts"
                ),
                raster_stale_conflict_receipts=row.get(
                    "raster_stale_conflict_receipts"
                ),
                raster_typical_door_width_receipts=row.get(
                    "raster_typical_door_width_receipts"
                ),
                raster_generic_figured_dimension_receipts=row.get(
                    "raster_generic_figured_dimension_receipts"
                ),
                raster_l_corner_endpoint_receipts=row.get(
                    "raster_l_corner_endpoint_receipts"
                ),
                raster_two_wall_host_receipts=row.get(
                    "raster_two_wall_host_receipts"
                ),
                raster_graphic_scale_bar_receipts=row.get(
                    "raster_graphic_scale_bar_receipts"
                ),
                raster_cid_decoded_label_receipts=row.get(
                    "raster_cid_decoded_label_receipts"
                ),
                raster_derived_viewport_receipts=row.get(
                    "raster_derived_viewport_receipts"
                ),
                raster_non_representative_wall_receipts=row.get(
                    "raster_non_representative_wall_receipts"
                ),
                raster_entity_status_disagreement_receipts=row.get(
                    "raster_entity_status_disagreement_receipts"
                ),
                raster_shadow_graph_receipts=row.get(
                    "raster_shadow_graph_receipts"
                ),
                raster_rejected_crossing_receipts=row.get(
                    "raster_rejected_crossing_receipts"
                ),
                raster_unresolved_junction_receipts=row.get(
                    "raster_unresolved_junction_receipts"
                ),
                raster_default_ceiling_height_receipts=row.get(
                    "raster_default_ceiling_height_receipts"
                ),
                raster_jobhub_blocked_row_receipts=row.get(
                    "raster_jobhub_blocked_row_receipts"
                ),
                raster_text_frame_receipts=row.get(
                    "raster_text_frame_receipts"
                ),
                raster_cross_project_authority_receipts=row.get(
                    "raster_cross_project_authority_receipts"
                ),
                raster_stale_signed_receipts=row.get(
                    "raster_stale_signed_receipts"
                ),
                raster_silent_identity_conflict_receipts=row.get(
                    "raster_silent_identity_conflict_receipts"
                ),
                raster_partial_opening_universe_receipts=row.get(
                    "raster_partial_opening_universe_receipts"
                ),
                raster_commit_receipt_bypass_receipts=row.get(
                    "raster_commit_receipt_bypass_receipts"
                ),
                raster_duplicated_nested_json_receipts=row.get(
                    "raster_duplicated_nested_json_receipts"
                ),
                raster_hosted_opening_wall_binding_receipts=row.get(
                    "raster_hosted_opening_wall_binding_receipts"
                ),
                raster_ranking_corroborated_receipts=row.get(
                    "raster_ranking_corroborated_receipts"
                ),
                raster_default_two_point_eight_receipts=row.get(
                    "raster_default_two_point_eight_receipts"
                ),
                raster_w10_takeoff_eligible_receipts=row.get(
                    "raster_w10_takeoff_eligible_receipts"
                ),
                raster_unproven_opening_kind_receipts=row.get(
                    "raster_unproven_opening_kind_receipts"
                ),
                raster_unpublished_source_room_face_receipts=row.get(
                    "raster_unpublished_source_room_face_receipts"
                ),
                raster_missing_host_receipts=row.get(
                    "raster_missing_host_receipts"
                ),
                raster_unproven_frame_receipts=row.get(
                    "raster_unproven_frame_receipts"
                ),
                raster_elevation_frame_area_receipts=row.get(
                    "raster_elevation_frame_area_receipts"
                ),
                raster_diagnostic_substage_receipts=row.get(
                    "raster_diagnostic_substage_receipts"
                ),
                raster_unpublished_room_outline_receipts=row.get(
                    "raster_unpublished_room_outline_receipts"
                ),
                raster_assumed_external_door_height_receipts=row.get(
                    "raster_assumed_external_door_height_receipts"
                ),
                raster_candidate_topology_receipts=row.get(
                    "raster_candidate_topology_receipts"
                ),
                raster_unpublished_finish_definition_receipts=row.get(
                    "raster_unpublished_finish_definition_receipts"
                ),
                raster_incomplete_schedule_receipts=row.get(
                    "raster_incomplete_schedule_receipts"
                ),
                raster_undocumented_raked_pitch_receipts=row.get(
                    "raster_undocumented_raked_pitch_receipts"
                ),
                raster_ceiling_without_independent_frame_receipts=row.get(
                    "raster_ceiling_without_independent_frame_receipts"
                ),
                raster_fill_without_void_receipts=row.get(
                    "raster_fill_without_void_receipts"
                ),
                raster_schedule_type_without_opening_receipts=row.get(
                    "raster_schedule_type_without_opening_receipts"
                ),
                raster_competing_cross_sheet_registration_receipts=row.get(
                    "raster_competing_cross_sheet_registration_receipts"
                ),
                raster_unordered_width_height_receipts=row.get(
                    "raster_unordered_width_height_receipts"
                ),
                raster_plain_floor_area_receipts=row.get(
                    "raster_plain_floor_area_receipts"
                ),
                raster_w5_floor_area_receipts=row.get(
                    "raster_w5_floor_area_receipts"
                ),
                raster_figured_area_receipts=row.get(
                    "raster_figured_area_receipts"
                ),
                raster_w10_deduction_authority_receipts=row.get(
                    "raster_w10_deduction_authority_receipts"
                ),
                raster_w9_topology_receipts=row.get(
                    "raster_w9_topology_receipts"
                ),
                raster_w4_length_receipts=row.get(
                    "raster_w4_length_receipts"
                ),
                raster_w4_thickness_receipts=row.get(
                    "raster_w4_thickness_receipts"
                ),
                raster_finish_under_wall_receipts=row.get(
                    "raster_finish_under_wall_receipts"
                ),
                raster_w10_height_receipts=row.get(
                    "raster_w10_height_receipts"
                ),
                raster_w10_openings_receipts=row.get(
                    "raster_w10_openings_receipts"
                ),
                raster_multiple_snapshot_receipts=row.get(
                    "raster_multiple_snapshot_receipts"
                ),
                raster_w7_host_receipts=row.get(
                    "raster_w7_host_receipts"
                ),
                raster_duplicate_wall_id_receipts=row.get(
                    "raster_duplicate_wall_id_receipts"
                ),
                raster_overlapping_source_segment_receipts=row.get(
                    "raster_overlapping_source_segment_receipts"
                ),
                raster_bare_viewport_level_receipts=row.get(
                    "raster_bare_viewport_level_receipts"
                ),
                raster_physical_identities_receipts=row.get(
                    "raster_physical_identities_receipts"
                ),
                raster_legacy_default_receipts=row.get(
                    "raster_legacy_default_receipts"
                ),
                raster_scale_binding_universe_receipts=row.get(
                    "raster_scale_binding_universe_receipts"
                ),
                raster_default_collector_receipts=row.get(
                    "raster_default_collector_receipts"
                ),
                raster_historical_body_receipts=row.get(
                    "raster_historical_body_receipts"
                ),
                raster_published_count_receipts=row.get(
                    "raster_published_count_receipts"
                ),
                raster_append_only_area_receipts=row.get(
                    "raster_append_only_area_receipts"
                ),
                raster_non_floor_plan_page_receipts=row.get(
                    "raster_non_floor_plan_page_receipts"
                ),
                raster_published_net_wall_receipts=row.get(
                    "raster_published_net_wall_receipts"
                ),
                raster_shadow_hosted_span_receipts=row.get(
                    "raster_shadow_hosted_span_receipts"
                ),
                raster_unsupported_opening_area_receipts=row.get(
                    "raster_unsupported_opening_area_receipts"
                ),
                raster_hosted_evidence_found_receipts=row.get(
                    "raster_hosted_evidence_found_receipts"
                ),
                raster_hosted_evidence_abstained_receipts=row.get(
                    "raster_hosted_evidence_abstained_receipts"
                ),
                raster_opening_provenance_shadow_receipts=row.get(
                    "raster_opening_provenance_shadow_receipts"
                ),
                raster_opening_deduction_readiness_receipts=row.get(
                    "raster_opening_deduction_readiness_receipts"
                ),
                raster_unwired_wall_net_area_receipts=row.get(
                    "raster_unwired_wall_net_area_receipts"
                ),
                raster_schedule_tag_deduction_receipts=row.get(
                    "raster_schedule_tag_deduction_receipts"
                ),
                raster_w7_hatch_span_unreconciled_receipts=row.get(
                    "raster_w7_hatch_span_unreconciled_receipts"
                ),
                raster_width_without_scale_receipts=row.get(
                    "raster_width_without_scale_receipts"
                ),
                raster_fill_hits_zero_receipts=row.get(
                    "raster_fill_hits_zero_receipts"
                ),
                raster_new_shadow_opening_count_receipts=row.get(
                    "raster_new_shadow_opening_count_receipts"
                ),
                raster_candidate_multi_receipts=row.get(
                    "raster_candidate_multi_receipts"
                ),
                raster_pt_band_pair_receipts=row.get(
                    "raster_pt_band_pair_receipts"
                ),
                raster_gold_free_shadow_receipts=row.get(
                    "raster_gold_free_shadow_receipts"
                ),
                raster_canonical_wall_openings_receipts=row.get(
                    "raster_canonical_wall_openings_receipts"
                ),
                raster_canonical_opening_takeoff_receipts=row.get(
                    "raster_canonical_opening_takeoff_receipts"
                ),
                raster_gold_join_evaluator_receipts=row.get(
                    "raster_gold_join_evaluator_receipts"
                ),
                raster_unsealed_shadow_bundle_receipts=row.get(
                    "raster_unsealed_shadow_bundle_receipts"
                ),
                raster_abstained_takeoff_row_receipts=row.get(
                    "raster_abstained_takeoff_row_receipts"
                ),
                raster_compare_shadow_quantities_receipts=row.get(
                    "raster_compare_shadow_quantities_receipts"
                ),
                raster_migration_extract_pipeline_receipts=row.get(
                    "raster_migration_extract_pipeline_receipts"
                ),
                raster_opening_count_migration_gate_receipts=row.get(
                    "raster_opening_count_migration_gate_receipts"
                ),
                raster_later_boundary_receipts=row.get(
                    "raster_later_boundary_receipts"
                ),
                raster_unreviewed_ai_row_receipts=row.get(
                    "raster_unreviewed_ai_row_receipts"
                ),
                raster_frozen_provider_output_receipts=row.get(
                    "raster_frozen_provider_output_receipts"
                ),
                raster_eligibility_decision_receipts=row.get(
                    "raster_eligibility_decision_receipts"
                ),
                raster_extract_after_seal_receipts=row.get(
                    "raster_extract_after_seal_receipts"
                ),
                raster_legacy_envelope_receipts=row.get(
                    "raster_legacy_envelope_receipts"
                ),
                raster_room_face_takeoff_receipts=row.get(
                    "raster_room_face_takeoff_receipts"
                ),
                raster_analyse_pdf_page_receipts=row.get(
                    "raster_analyse_pdf_page_receipts"
                ),
                raster_ghost_retention_receipts=row.get(
                    "raster_ghost_retention_receipts"
                ),
                raster_page_unit_receipts=row.get(
                    "raster_page_unit_receipts"
                ),
                raster_provisional_authority_receipts=row.get(
                    "raster_provisional_authority_receipts"
                ),
                raster_dropped_graphic_state_receipts=row.get(
                    "raster_dropped_graphic_state_receipts"
                ),
                raster_ambiguous_room_label_receipts=row.get(
                    "raster_ambiguous_room_label_receipts"
                ),
                raster_two_texts_in_room_receipts=row.get(
                    "raster_two_texts_in_room_receipts"
                ),
                raster_w10_review_state_receipts=row.get(
                    "raster_w10_review_state_receipts"
                ),
                raster_three_room_wall_receipts=row.get(
                    "raster_three_room_wall_receipts"
                ),
                raster_diagnostic_harness_receipts=row.get(
                    "raster_diagnostic_harness_receipts"
                ),
                raster_entity_evidence_receipts=row.get(
                    "raster_entity_evidence_receipts"
                ),
                raster_w2_page_point_receipts=row.get(
                    "raster_w2_page_point_receipts"
                ),
                raster_empty_id_receipts=row.get(
                    "raster_empty_id_receipts"
                ),
                raster_stable_contract_receipts=row.get(
                    "raster_stable_contract_receipts"
                ),
                raster_viewport_bbox_receipts=row.get(
                    "raster_viewport_bbox_receipts"
                ),
                raster_allow_derived_receipts=row.get(
                    "raster_allow_derived_receipts"
                ),
                raster_w9_reconciliation_receipts=row.get(
                    "raster_w9_reconciliation_receipts"
                ),
                raster_w4_double_line_receipts=row.get(
                    "raster_w4_double_line_receipts"
                ),
                raster_unused_room_label_receipts=row.get(
                    "raster_unused_room_label_receipts"
                ),
                raster_fill_hatch_unavailable_receipts=row.get(
                    "raster_fill_hatch_unavailable_receipts"
                ),
                raster_w5_empty_label_receipts=row.get(
                    "raster_w5_empty_label_receipts"
                ),
                raster_diagnostic_payload_receipts=row.get(
                    "raster_diagnostic_payload_receipts"
                ),
                raster_w4_metres_null_receipts=row.get(
                    "raster_w4_metres_null_receipts"
                ),
                raster_w4_representation_receipts=row.get(
                    "raster_w4_representation_receipts"
                ),
                raster_w4_interior_exterior_receipts=row.get(
                    "raster_w4_interior_exterior_receipts"
                ),
                raster_w7_hosted_unreachable_receipts=row.get(
                    "raster_w7_hosted_unreachable_receipts"
                ),
                raster_w5_duplicate_polygon_receipts=row.get(
                    "raster_w5_duplicate_polygon_receipts"
                ),
                raster_w4_continues_as_receipts=row.get(
                    "raster_w4_continues_as_receipts"
                ),
                raster_w6_interior_exterior_receipts=row.get(
                    "raster_w6_interior_exterior_receipts"
                ),
                raster_w4_status_candidate_receipts=row.get(
                    "raster_w4_status_candidate_receipts"
                ),
                raster_w5_page_pts2_receipts=row.get(
                    "raster_w5_page_pts2_receipts"
                ),
                raster_diagnostic_canonical_json_receipts=row.get(
                    "raster_diagnostic_canonical_json_receipts"
                ),
                raster_w8_attach_labels_receipts=row.get(
                    "raster_w8_attach_labels_receipts"
                ),
                raster_w4_non_simple_chain_receipts=row.get(
                    "raster_w4_non_simple_chain_receipts"
                ),
                raster_w5_unbounded_exterior_receipts=row.get(
                    "raster_w5_unbounded_exterior_receipts"
                ),
                raster_w4_chain_blocked_receipts=row.get(
                    "raster_w4_chain_blocked_receipts"
                ),
                raster_w10_id_reuse_receipts=row.get(
                    "raster_w10_id_reuse_receipts"
                ),
                raster_w4_thickness_provisional_receipts=row.get(
                    "raster_w4_thickness_provisional_receipts"
                ),
                raster_w10_floor_area_receipts=row.get(
                    "raster_w10_floor_area_receipts"
                ),
                raster_w10_wall_height_receipts=row.get(
                    "raster_w10_wall_height_receipts"
                ),
                raster_w10_room_height_receipts=row.get(
                    "raster_w10_room_height_receipts"
                ),
                raster_w10_unresolved_endpoints_receipts=row.get(
                    "raster_w10_unresolved_endpoints_receipts"
                ),
                raster_w10_canonical_opening_receipts=row.get(
                    "raster_w10_canonical_opening_receipts"
                ),
                raster_w10_building_receipts=row.get(
                    "raster_w10_building_receipts"
                ),
                raster_w10_level_elevation_receipts=row.get(
                    "raster_w10_level_elevation_receipts"
                ),
                raster_w10_room_number_receipts=row.get(
                    "raster_w10_room_number_receipts"
                ),
                raster_w10_quantity_evidence_receipts=row.get(
                    "raster_w10_quantity_evidence_receipts"
                ),
                raster_w10_level_index_receipts=row.get(
                    "raster_w10_level_index_receipts"
                ),
                raster_w10_canonical_floor_receipts=row.get(
                    "raster_w10_canonical_floor_receipts"
                ),
                raster_w10_canonical_ceiling_receipts=row.get(
                    "raster_w10_canonical_ceiling_receipts"
                ),
                raster_w10_canonical_roof_receipts=row.get(
                    "raster_w10_canonical_roof_receipts"
                ),
                raster_w10_finish_surfaces_receipts=row.get(
                    "raster_w10_finish_surfaces_receipts"
                ),
                raster_w10_space_name_receipts=row.get(
                    "raster_w10_space_name_receipts"
                ),
                raster_w10_canonical_soffit_receipts=row.get(
                    "raster_w10_canonical_soffit_receipts"
                ),
                raster_w10_canonical_column_receipts=row.get(
                    "raster_w10_canonical_column_receipts"
                ),
                raster_w10_live_extraction_receipts=row.get(
                    "raster_w10_live_extraction_receipts"
                ),
                raster_w10_canonical_balcony_receipts=row.get(
                    "raster_w10_canonical_balcony_receipts"
                ),
                raster_w10_canonical_parapet_receipts=row.get(
                    "raster_w10_canonical_parapet_receipts"
                ),
                raster_w10_interior_exterior_receipts=row.get(
                    "raster_w10_interior_exterior_receipts"
                ),
                raster_w10_canonical_balustrade_receipts=row.get(
                    "raster_w10_canonical_balustrade_receipts"
                ),
                raster_w10_canonical_screen_receipts=row.get(
                    "raster_w10_canonical_screen_receipts"
                ),
                raster_w10_ambiguous_host_receipts=row.get(
                    "raster_w10_ambiguous_host_receipts"
                ),
                raster_w10_level_review_receipts=row.get(
                    "raster_w10_level_review_receipts"
                ),
                raster_w10_host_ids_receipts=row.get(
                    "raster_w10_host_ids_receipts"
                ),
                raster_w10_w8_receipts=row.get(
                    "raster_w10_w8_receipts"
                ),
            )
        )
        note("open_plan_section_consumed")
    if not issued:
        return
    hatch = cursor_hatch_cannot_issue_section_quantity()
    if not hatch.get("issue_section_quantity_from_hatch"):
        note("open_plan_section_hatch_quantity_abstained")
    cursor_attach_open_plan_section_recoveries(floors, issued)
    for floor in getattr(floors, "floors", ()) or ():
        floor_id = str(getattr(floor, "canonical_floor_id", "") or "").strip()
        owned = [
            row
            for row in issued
            if str(row.get("canonical_floor_id") or "").strip() == floor_id
        ]
        if owned:
            cursor_attach_open_plan_section_recoveries(floor, owned)
    wall_inventory = tuple(
        walls
        or getattr(floors, "canonical_walls", None)
        or getattr(floors, "walls", ())
        or ()
    )
    try:
        room_inventory = tuple(rooms or ())
    except TypeError:
        room_inventory = ()
    if wall_inventory and room_inventory:
        packets = [
            cursor_recover_authenticated_parent_bounding_walls(room, wall_inventory)
            for room in room_inventory
        ]
        applied = cursor_apply_authenticated_parent_bounding_walls_to_claim(
            SimpleNamespace(
                canonical_rooms=room_inventory,
                canonical_floors=tuple(getattr(floors, "floors", ()) or ()),
                canonical_walls=wall_inventory,
            )
        )
        if any(packet.get("recovered") for packet in packets) or any(
            row.get("recovered")
            for row in getattr(applied, "parent_bounding_wall_recoveries", ()) or ()
        ):
            note("parent_bounding_walls_recovered")


def _require_issued_recovery_scopes(scopes):
    """Authenticate recovery objects before inspecting their source selectors."""
    from pb_source_cross_view_floor_correspondence_shadow import get_authenticated_floor_correspondence
    from pb_source_closed_run_export import SourceClosedRunConflictError
    if (type(scopes) is not tuple or any(
            type(s) is not RegisteredFloorFinishScope or s._seal is not _SEAL
            or _ISSUED.get((s.correspondence.record_id,s.original_quantity_id)) is not s
            or get_authenticated_floor_correspondence(s.correspondence.snapshot_id,
                s.correspondence.record_id) is not s.correspondence
            for s in scopes)):
        raise SourceClosedRunConflictError("unissued floor-finish recovery scope")


def floor_finish_scope_view(claim):
    """Projection-only local scope; do not change independent plain-area receipts."""
    scopes=claim.floor_finish_scope_recoveries
    if not scopes:
        return claim
    from pb_live_canonical_floor_surface import ambiguous_canonical_wall_owner_ids
    from pb_source_closed_run_export import SourceClosedRunConflictError
    _require_issued_recovery_scopes(scopes)
    old_floors={s.old_floor_id for s in scopes};old_rooms={s.old_room_id for s in scopes}
    if len(old_floors)!=len(scopes) or len(old_rooms)!=len(scopes):
        raise SourceClosedRunConflictError("competing recovered floor source")
    for scope in scopes:
        original_floors=tuple(f for f in claim.canonical_floors
                              if f.canonical_floor_id==scope.old_floor_id)
        original_rooms=tuple(r for r in claim.canonical_rooms
                             if r.canonical_room_id==scope.old_room_id)
        # Matching IDs alone cannot transfer an authentic recovery to a
        # changed original polygon, different source revision, or owner.
        in_place = tuple(f.canonical_floor_id for f in scope.claim.canonical_floors) == (scope.old_floor_id,)
        if (original_floors!=(scope.original_floor,)
                or original_rooms!=(scope.original_room,)
                or (not in_place and any(
                    scope.old_floor_id in q.input_entity_ids
                    or (scope.original_quantity_id is not None
                        and q.quantity_id==scope.original_quantity_id)
                    for q in claim.floor_finish_quantity_evidence))
                or any(sum(q==new for q in claim.floor_finish_quantity_evidence)!=1
                       for new in scope.claim.floor_finish_quantity_evidence)):
            raise SourceClosedRunConflictError("recovered floor scope source inventory mismatch")
    new_floors=tuple(f for s in scopes for f in s.claim.canonical_floors)
    new_rooms=tuple(r for s in scopes for r in s.claim.canonical_rooms)
    new_walls=tuple(w for s in scopes for w in s.claim.canonical_walls)
    base_floors=tuple(f for f in claim.canonical_floors if f.canonical_floor_id not in old_floors)
    base_rooms=tuple(r for r in claim.canonical_rooms if r.canonical_room_id not in old_rooms)
    all_floors=base_floors+new_floors
    all_rooms=base_rooms+new_rooms
    all_walls=claim.canonical_walls+new_walls
    if (len({f.canonical_floor_id for f in all_floors})!=len(all_floors)
            or len({r.canonical_room_id for r in all_rooms})!=len(all_rooms)
            or len({w.canonical_wall_id for w in all_walls})!=len(all_walls)):
        raise SourceClosedRunConflictError("competing recovered floor finish owner")
    return replace(claim,canonical_rooms=all_rooms,canonical_floors=all_floors,
        canonical_walls=all_walls,floor_finish_scope_recoveries=(),
        floor_finish_boundary_owner_conflicts=claim.floor_finish_boundary_owner_conflicts |
           ambiguous_canonical_wall_owner_ids((claim.canonical_walls,new_walls)))

@dataclass(frozen=True)
class _FloorBoundaryInventory:
    canonical_floors: tuple
    canonical_rooms: tuple
    canonical_walls: tuple
    floor_finish_quantity_evidence: tuple
    floor_finish_scope_recoveries: tuple
    floor_finish_boundary_owner_conflicts: frozenset


def quarantine_registered_floor_finish_boundaries(quantities, *, floors, rooms,
        walls, scopes, ambiguous_wall_ids=frozenset()):
    """Apply the final wall guard to the actual source-owned replacement inventory.

    Keep the original claim geometry unchanged; the normal projection validates
    the same receipts again. Never exempt a recovered row from wall validation.
    """
    from pb_live_canonical_floor_surface import quarantine_unverified_floor_finish_boundaries
    inventory = _FloorBoundaryInventory(tuple(floors), tuple(rooms), tuple(walls),
        tuple(quantities), tuple(scopes), frozenset(ambiguous_wall_ids))
    view = floor_finish_scope_view(inventory)
    return quarantine_unverified_floor_finish_boundaries(
        quantities, floors=view.canonical_floors, rooms=view.canonical_rooms,
        walls_by_id={w.canonical_wall_id:w for w in view.canonical_walls},
        ambiguous_wall_ids=view.floor_finish_boundary_owner_conflicts)


def plain_floor_recovery_scope_view(claim):
    """Expose independently authenticated replacement geometry to plain area only.

    Preserve already published historical plain areas, and never reuse an old
    identity for new geometry. Finish material is not the area authority.
    """
    scopes = claim.floor_finish_scope_recoveries
    if not scopes:
        return claim
    from pb_cross_view_room_area_authority import get_authenticated_room_area_record
    from pb_live_floor_area_quantity_publication import publish_live_floor_area_quantities
    from pb_migration_contracts import QuantityEvidence
    from pb_source_closed_run_export import SourceClosedRunConflictError
    validated = floor_finish_scope_view(claim)
    base = replace(claim, floor_finish_scope_recoveries=())
    existing = {q.input_entity_ids[0] for q in publish_live_floor_area_quantities(base)}
    rooms = list(base.canonical_rooms)
    floors = list(base.canonical_floors)
    quantities = list(base.room_area_quantity_evidence)
    for scope in scopes:
        if scope.original_floor.physical_floor_surface_id in existing:
            continue
        room, = scope.claim.canonical_rooms
        floor, = scope.claim.canonical_floors
        record = scope.area_record
        ev = record.area_evidence
        axes = (record.horizontal_dimension_id, record.vertical_dimension_id)
        if (get_authenticated_room_area_record(room.snapshot_id, ev.evidence_id) is not record
                or ev.status is not Status.CORROBORATED or ev.kind != "explicit_room_area"
                or record.physical_room_id != room.physical_room_id
                or record.source_room_face_record_id != room.source_room_face_record_id
                or ev.document_id != room.document_id or ev.page_id != room.page_id
                or ev.viewport_id != room.viewport_id
                or ev.metadata.get("source_sha256") != room.source_sha256
                or ev.metadata.get("room_revision_id") != room.revision_id
                or ev.metadata.get("room_snapshot_id") != room.snapshot_id
                or tuple(ev.metadata.get("figured_dimension_ids", ())) != axes
                or any(type(a) is not str or not a or a != a.strip() for a in axes)
                or len(set(axes)) != 2
                or floor.metric_area_m2 != ev.normalized_value
                or floor.metric_area_authority != "documented_dimension"
                or ev.evidence_id not in floor.evidence_ids
                or not floor.metric_area_quantity_id
                or not room.wall_relationships_complete
                or not floor.canonical_bounding_wall_ids
                or room not in validated.canonical_rooms or floor not in validated.canonical_floors):
            raise SourceClosedRunConflictError("recovered plain floor area authority mismatch")
        # Do not overwrite an explicit commercial veto or another measured
        # owner of the same independent figured dimension pair.
        old_face = scope.original_room.source_room_face_record_id
        for q in quantities:
            meta = q.metadata
            if (meta.get("source_room_face_record_id") == old_face
                    or q.quantity_id == scope.original_floor.metric_area_quantity_id):
                if (meta.get("commercial_projection_allowed") is False
                        or meta.get("quantity_handoff_only") is True
                        or meta.get("shadow_only") is True):
                    break
            elif (set(meta.get("figured_dimension_ids") or ()) == set(axes)
                    and not q.abstained):
                break
        else:
            if any(q.quantity_id == floor.metric_area_quantity_id for q in quantities):
                raise SourceClosedRunConflictError("duplicate recovered plain area identity")
            quantities.append(QuantityEvidence(
                quantity_id=floor.metric_area_quantity_id, family="room_area",
                semantic_key=f"room_area:{room.physical_room_id}",
                value=ev.normalized_value, unit="m2", input_entity_ids=(room.physical_room_id,),
                formula="authenticated cross-view figured room area", formula_version="1.0.0",
                evidence_ids=(ev.evidence_id,), authority="documented_dimension", status="firm",
                confidence=ev.confidence, reason_codes=ev.reason_codes,
                metadata={**ev.metadata, "document_id":room.document_id,
                          "revision_id":room.revision_id, "page_no":int(room.page_id),
                          "viewport_id":room.viewport_id, "explicit_area_evidence_id":ev.evidence_id},
            ))
            rooms = [r for r in rooms if r.canonical_room_id != scope.old_room_id] + [room]
            floors = [f for f in floors if f.canonical_floor_id != scope.old_floor_id] + [floor]
    return replace(base, canonical_rooms=tuple(rooms), canonical_floors=tuple(floors),
                   room_area_quantity_evidence=tuple(quantities))


def recover_registered_scope_ceilings(*, scopes, source, existing_ceilings,
                                      existing_quantities, diagnostics=None):
    """Consume original RCP proof for an already reissued physical room.

    Use the authenticated full room footprint for horizontal ceiling area;
    the RCP independently supplies material, height and extent exceptions.
    """
    from pb_source_cross_view_floor_correspondence_shadow import (
        resolve_registered_ceiling_for_room,
        compose_registered_ceiling_surface_and_quantity,
        get_authenticated_floor_correspondence,
    )
    from pb_source_rcp_ceiling_correspondence_registrar import register_rcp_ceiling_correspondence
    from pb_cross_view_ceiling_quantity_authority import _ceiling_id
    from pb_live_ceiling_lining_source_closed_export import build_live_ceiling_lining_source_traces
    from pb_source_green_hatch_room_exclusion import collect_native_green_hatch_exclusions
    def note(code):
        if diagnostics is not None:
            diagnostics.append(code)
    ceilings=[]; quantities=[]
    store=getattr(source,"_store",None) or getattr(getattr(source,"_producer",None),"_store",None)
    if store is None:
        return (),()
    for scope in scopes:
        if (type(scope) is not RegisteredFloorFinishScope
                or _ISSUED.get((scope.correspondence.record_id,scope.original_quantity_id)) is not scope
                or get_authenticated_floor_correspondence(scope.correspondence.snapshot_id,
                    scope.correspondence.record_id) is not scope.correspondence):
            note("ceiling_unissued_recovery_scope")
            continue
        room=scope.claim.canonical_rooms[0]
        if any(c.room_entity_id in (room.canonical_room_id,scope.old_room_id)
               for c in (*existing_ceilings,*ceilings)):
            note("ceiling_existing_owner_preserved")
            continue
        payload=store.source_bytes_by_revision.get(room.revision_id)
        if type(payload) is not bytes or hashlib.sha256(payload).hexdigest()!=room.source_sha256:
            note("ceiling_source_bytes_mismatch")
            continue
        try:
            # Hold the producer-issued receipt strongly through composition.
            receipt=resolve_registered_ceiling_for_room(
                room=room,area_record=scope.area_record,source=source)
            keep=None
            try:
                from pb_cursor_raster_source_recognition_runtime import (
                    cursor_skip_rcp_unique_bind_for_open_plan_section,
                )
            except ImportError:
                cursor_skip_rcp_unique_bind_for_open_plan_section = None
            if cursor_skip_rcp_unique_bind_for_open_plan_section is not None:
                rcp_skip = cursor_skip_rcp_unique_bind_for_open_plan_section(
                    proposed_room_label=getattr(room, "room_label", None),
                    floors=getattr(scope.claim, "canonical_floors", None),
                )
                if rcp_skip.get("skip_register_rcp_with_target_box"):
                    note("open_plan_section_rcp_unique_bind_skipped")
                    continue
            if receipt is None:
                keep=register_rcp_ceiling_correspondence(
                    document_id=room.document_id,revision_id=room.revision_id,
                    source_sha256=room.source_sha256,snapshot_id=room.snapshot_id,
                    canonical_ceiling_id=_ceiling_id(room),
                    physical_room_id=room.physical_room_id,
                    canonical_room_id=room.canonical_room_id,
                    source_room_face_record_id=room.source_room_face_record_id,
                    target_page_id=str(room.page_id),target_viewport_id=room.viewport_id,
                    room_polygon_pdf_pts=room.polygon_pdf_pts,source_bytes=payload,
                    footprint_area_m2=scope.area_record.area_evidence.normalized_value,
                    proposed_room_label=getattr(room, "room_label", None))
                if keep is not None:
                    receipt=resolve_registered_ceiling_for_room(
                        room=room,area_record=scope.area_record,source=source)
                    if receipt is not keep:
                        receipt=None
            if (receipt is None
                    or collect_native_green_hatch_exclusions(payload,scope.claim.canonical_floors)):
                note("ceiling_independent_rcp_boundary_or_material_unproven")
                continue
            ceiling,q=compose_registered_ceiling_surface_and_quantity(
                correspondence=receipt,room=room,area_record=scope.area_record,source=source)
            # Never compete with an existing ceiling or source mark, even an
            # abstained source claim. Keep earlier production rows untouched.
            if any(q.quantity_id==prior.quantity_id or
                   any(q.metadata.get(k) and q.metadata.get(k)==prior.metadata.get(k)
                       for k in ("finish_occurrence_record_id","finish_occurrence_evidence_id"))
                   for prior in (*existing_quantities,*quantities)):
                note("ceiling_competing_source_mark")
                continue
            local=replace(scope.claim,canonical_ceilings=(ceiling,),
                          ceiling_lining_quantity_evidence=(q,))
            if len(build_live_ceiling_lining_source_traces(local,workspace_id=1,
                                                         project_id="scope_validation"))!=1:
                note("ceiling_trace_unavailable")
                continue
            ceilings.append(ceiling); quantities.append(q)
            note("ceiling_independent_rcp_recovered")
        except (ValueError,TypeError,RuntimeError,AttributeError,KeyError,IndexError) as exc:
            note(f"ceiling_recovery_exception:{type(exc).__name__}")
    return tuple(ceilings),tuple(quantities)


def recover_registered_room_ceilings(*, rooms, floors, room_areas, source,
                                     existing_ceilings, existing_quantities,
                                     diagnostics=None):
    """Consume original RCP proof for already-complete physical rooms.

    Mirrors ``recover_registered_scope_ceilings`` for rooms whose canonical
    geometry is already complete (so no replacement floor-finish scope was
    needed). Uses the universal ``pb_source_rcp_ceiling_correspondence_registrar``
    and preserves all existing ceiling owners and source marks.
    """
    from pb_source_cross_view_floor_correspondence_shadow import (
        resolve_registered_ceiling_for_room,
        compose_registered_ceiling_surface_and_quantity,
    )
    from pb_source_rcp_ceiling_correspondence_registrar import register_rcp_ceiling_correspondence
    from pb_cross_view_ceiling_quantity_authority import _ceiling_id
    from pb_source_green_hatch_room_exclusion import collect_native_green_hatch_exclusions

    def note(code):
        if diagnostics is not None:
            diagnostics.append(code)

    store = getattr(source, "_store", None) or getattr(getattr(source, "_producer", None), "_store", None)
    if store is None or room_areas is None or not getattr(room_areas, "records", None):
        return (), ()

    room_list = tuple(getattr(rooms, "rooms", ()) or ())
    floor_list = tuple(getattr(floors, "floors", ()) or ())
    area_records = tuple(room_areas.records)
    if not room_list or not area_records:
        return (), ()

    floors_by_room = defaultdict(list)
    for f in floor_list:
        floors_by_room[getattr(f, "room_entity_id", None)].append(f)

    areas_by_room = defaultdict(list)
    for a in area_records:
        areas_by_room[getattr(a, "physical_room_id", None)].append(a)

    ceilings = []
    quantities = []
    for room in room_list:
        if not getattr(room, "geometry_complete", False):
            continue
        if any(c.room_entity_id == room.canonical_room_id for c in (*existing_ceilings, *ceilings)):
            continue
        room_area_matches = [
            a for a in areas_by_room.get(room.physical_room_id, ())
            if a.source_room_face_record_id == room.source_room_face_record_id
        ]
        if len(room_area_matches) != 1:
            continue
        if not getattr(room, "wall_relationships_complete", False):
            note("room_ceiling_wall_relationships_incomplete")
            continue
        area_record = room_area_matches[0]
        ev = area_record.area_evidence
        if (ev.status is not Status.CORROBORATED
                or ev.kind != "explicit_room_area"
                or type(ev.normalized_value) not in (int, float)
                or ev.normalized_value <= 0):
            continue
        payload = store.source_bytes_by_revision.get(room.revision_id)
        if type(payload) is not bytes or hashlib.sha256(payload).hexdigest() != room.source_sha256:
            continue
        room_floors = tuple(floors_by_room.get(room.canonical_room_id, ()))
        if room_floors and collect_native_green_hatch_exclusions(payload, room_floors):
            continue
        try:
            receipt = resolve_registered_ceiling_for_room(
                room=room, area_record=area_record, source=source)
            keep = None
            try:
                from pb_cursor_raster_source_recognition_runtime import (
                    cursor_skip_rcp_unique_bind_for_open_plan_section,
                )
            except ImportError:
                cursor_skip_rcp_unique_bind_for_open_plan_section = None
            if cursor_skip_rcp_unique_bind_for_open_plan_section is not None:
                rcp_skip = cursor_skip_rcp_unique_bind_for_open_plan_section(
                    proposed_room_label=getattr(room, "room_label", None),
                    floors=floors,
                )
                if rcp_skip.get("skip_register_rcp_with_target_box"):
                    note("open_plan_section_rcp_unique_bind_skipped")
                    continue
            if receipt is None:
                keep = register_rcp_ceiling_correspondence(
                    document_id=room.document_id, revision_id=room.revision_id,
                    source_sha256=room.source_sha256, snapshot_id=room.snapshot_id,
                    canonical_ceiling_id=_ceiling_id(room),
                    physical_room_id=room.physical_room_id,
                    canonical_room_id=room.canonical_room_id,
                    source_room_face_record_id=room.source_room_face_record_id,
                    target_page_id=str(room.page_id), target_viewport_id=room.viewport_id,
                    room_polygon_pdf_pts=room.polygon_pdf_pts, source_bytes=payload,
                    footprint_area_m2=ev.normalized_value,
                    proposed_room_label=getattr(room, "room_label", None))
                if keep is not None:
                    receipt = resolve_registered_ceiling_for_room(
                        room=room, area_record=area_record, source=source)
                    if receipt is not keep:
                        receipt = None
            if receipt is None:
                note("room_ceiling_rcp_unmatched")
                continue
            ceiling, q = compose_registered_ceiling_surface_and_quantity(
                correspondence=receipt, room=room, area_record=area_record, source=source)
            if any(q.quantity_id == prior.quantity_id or
                   any(q.metadata.get(k) and q.metadata.get(k) == prior.metadata.get(k)
                       for k in ("finish_occurrence_record_id", "finish_occurrence_evidence_id"))
                   for prior in (*existing_quantities, *quantities)):
                note("room_ceiling_competing_source_mark")
                continue
            ceilings.append(ceiling)
            quantities.append(q)
            note("room_ceiling_independent_rcp_recovered")
        except (ValueError, TypeError, RuntimeError, AttributeError, KeyError, IndexError) as exc:
            note(f"room_ceiling_recovery_exception:{type(exc).__name__}")
    return tuple(ceilings), tuple(quantities)


def ceiling_recovery_scope_view(claim):
    """Only add recovered room owners actually referenced by ceiling evidence."""
    scopes=claim.floor_finish_scope_recoveries
    if not scopes:
        return claim
    from pb_source_closed_run_export import SourceClosedRunConflictError
    _require_issued_recovery_scopes(scopes)
    target_ids={c.room_entity_id for c in claim.canonical_ceilings}
    recovered_ids={s.correspondence.physical_room_id for s in scopes} & target_ids
    if not recovered_ids:
        return claim
    validated=floor_finish_scope_view(claim)
    # Keep original room owners for unrelated ceilings. A recovered owner
    # cannot silently alias an existing, different room with the same ID.
    additions=[]
    in_place_replaced=set()
    for room_id in sorted(recovered_ids):
        recovered=tuple(r for r in validated.canonical_rooms
                        if r.canonical_room_id==room_id)
        existing=tuple(r for r in claim.canonical_rooms
                       if r.canonical_room_id==room_id)
        in_place_originals=tuple(
            s.original_room for s in scopes
            if s.old_room_id==room_id and s.correspondence.physical_room_id==room_id
        )
        if len(recovered)!=1:
            raise SourceClosedRunConflictError("competing recovered ceiling room owner")
        if existing:
            if existing==recovered:
                continue
            if in_place_originals and existing==in_place_originals:
                in_place_replaced.add(room_id)
                additions.append(recovered[0])
                continue
            raise SourceClosedRunConflictError("competing recovered ceiling room owner")
        additions.append(recovered[0])
    # The superseded room pocket must not compete with the authenticated
    # replacement for the customer label. Preserve it whenever a separate
    # existing ceiling still references it.
    retired = ({s.old_room_id for s in scopes
                if s.correspondence.physical_room_id in recovered_ids
                and s.old_room_id not in target_ids}
               | in_place_replaced)
    original_rooms = tuple(r for r in claim.canonical_rooms
                           if r.canonical_room_id not in retired)
    return replace(claim,canonical_rooms=original_rooms+tuple(additions),
                   floor_finish_scope_recoveries=())
