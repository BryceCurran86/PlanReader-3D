"""Commercial entry point for source-authenticated section quantities.

Use the live producer while its original metric registry is available. Never
replace existing customer quantities; reject any duplicate source occurrence,
competing parent or overlap across separately recovered parents.
"""
from __future__ import annotations

from dataclasses import replace
from shapely.geometry import Polygon

from pb_geometry_takeoff_model import MeasurementAuthorityType
from pb_live_floor_finish_customer_projection import _measurement_authority
from pb_live_section_floor_connection import seal_live_floor_sections
from pb_live_section_ceiling_connection import seal_live_ceiling_sections
from pb_quantity_takeoff_adapter import quantities_to_takeoff_output_rows
from pb_source_closed_run_export import SourceClosedRunConflictError, combine_source_closed_runs
from pb_customer_output_verification import verify_sealed_customer_output
from pb_commercial_section_quantity import finish_metadata_marks


def _cursor_section_review(claim, *, accepted=None):
    """Consume Cursor's live handoff using only independently registered areas.

    Review receipts never authorize quantity publication or modify source seals.
    The ordinary section exporter still independently proves material and bounds.
    """
    from pb_cursor_raster_source_recognition_runtime import (
        cursor_open_plan_section_consume_from_claim,
        cursor_open_plan_section_recoveries_from_floors,
    )
    from pb_cross_view_room_area_authority import get_authenticated_room_area_record
    from pb_migration_contracts import EvidenceResolutionStatus
    import math
    recoveries = cursor_open_plan_section_recoveries_from_floors(claim)
    diagnostics = []
    for row in recoveries:
        floor_id = row.get("canonical_floor_id")
        label = row.get("proposed_room_label")
        floors = [f for f in claim.canonical_floors if f.canonical_floor_id == floor_id]
        area = None
        if len(floors) == 1 and isinstance(label, str) and label.strip():
            floor = floors[0]
            rooms = [r for r in getattr(claim, "canonical_rooms", ())
                     if r.canonical_room_id == floor.room_entity_id]
            records = []
            if len(rooms) == 1:
                for result in getattr(claim, "section_metric_runtime", ()):
                    for record in getattr(result, "records", ()):
                        atom = record.area_evidence
                        if (get_authenticated_room_area_record(floor.snapshot_id, atom.evidence_id) is record
                                and atom.status is EvidenceResolutionStatus.CORROBORATED
                                and record.physical_room_id == rooms[0].physical_room_id
                                and record.source_room_face_record_id == floor.source_room_face_record_id
                                and atom.document_id == floor.document_id
                                and atom.metadata.get("source_sha256") == floor.source_sha256
                                and atom.metadata.get("room_revision_id") == floor.revision_id
                                and atom.metadata.get("room_snapshot_id") == floor.snapshot_id
                                and isinstance(record.room_label, str)
                                and record.room_label.upper().split() == label.upper().split()
                                and type(atom.normalized_value) in (int, float)
                                and math.isfinite(atom.normalized_value) and atom.normalized_value > 0):
                            if not any(record is prior for prior in records):
                                records.append(record)
            if len(records) == 1:
                area = records[0].area_evidence.normalized_value
        consumed = cursor_open_plan_section_consume_from_claim(
            claim, canonical_floor_id=floor_id, proposed_room_label=label,
            corroborated_figured_area_m2=area)
        diagnostics.append((str(floor_id), "cursor_section_review:" + consumed["reason"]))
        if (accepted is not None and area is not None
                and consumed.get("issue_section_quantity_from_corroborated_figured_area") is True
                and consumed.get("scope_kind") == "open_plan_section"
                and consumed.get("measurement_authorized") is False
                and consumed.get("commercial_publishable") is False
                and consumed.get("unique_floor_mark_bind_allowed") is False):
            accepted.setdefault(floor_id, []).append((label, area))
    return tuple(diagnostics)


def project_live_section_customer_output(*,claim,workspace_id,project_id,source=None,
                                         families=("floor_finish_area", "ceiling_lining")):
    explicit_source=source is not None
    if source is None:
        source=getattr(claim,"section_source_runtime",None) or getattr(claim,"section_geometry_source_runtime",None)
    if source is None:
        return None,(),(("source","original section source unavailable"),)
    try:
        from pb_cursor_raster_source_recognition_runtime import (
            cursor_apply_authenticated_parent_bounding_walls_to_claim,
        )
    except ImportError:
        cursor_apply_authenticated_parent_bounding_walls_to_claim = None
    from pb_section_material_session import SectionMaterialSession
    with SectionMaterialSession() as material_session:
        if cursor_apply_authenticated_parent_bounding_walls_to_claim is not None:
            claim = material_session.prepare_parent_walls(claim, cursor_apply_authenticated_parent_bounding_walls_to_claim)
        # Authenticate all parent batches before admitting any of them.
        # An overlap discovered later must quarantine BOTH owners, not grant
        # authority to whichever room happened to be enumerated first.
        batches=[]
        diagnostics=[]
        allowed=set(families)
        if not allowed <= {"floor_finish_area", "ceiling_lining"}:
            raise ValueError("unsupported section customer family")
        floor_claim = claim
        if "floor_finish_area" in allowed and getattr(claim, "floor_finish_scope_recoveries", ()):
            from pb_registered_floor_finish_scope import plain_floor_recovery_scope_view
            floor_claim = plain_floor_recovery_scope_view(claim)
        cursor_sections = {}
        if "floor_finish_area" in allowed:
            diagnostics.extend(_cursor_section_review(floor_claim, accepted=cursor_sections))
        # Independently measured RCP parents may not yet have a canonical
        # ceiling object, since the existing whole-room finish publisher
        # requires a unique whole-room finish. Only source-owned grouped
        # physical rooms enter this narrower recovery; existing ceiling
        # owners, including abstentions, are never replaced.
        independent_rcp_parents = ()
        if "ceiling_lining" in allowed:
            from pb_live_independent_rcp_section_parent import (
                grouped_rcp_parent_candidates, seal_independent_rcp_sections,
            )
            independent_rcp_parents = tuple(
                (r.canonical_room_id, seal_independent_rcp_sections, "rcp_room_id", r)
                for r in grouped_rcp_parent_candidates(claim))
        candidates=(
            *((f.canonical_floor_id,seal_live_floor_sections,"floor_id",f) for f in floor_claim.canonical_floors
              if "floor_finish_area" in allowed),
            *((c.canonical_ceiling_id,seal_live_ceiling_sections,"ceiling_id",c) for c in claim.canonical_ceilings
              if "ceiling_lining" in allowed),
            *independent_rcp_parents,
        )
        for entity_id,export,key,parent in candidates:
            selected_source=source
            # A support-page decode may have a different original snapshot. Use
            # only a producer that independently owns the canonical parent's
            # original snapshot; never repair the parent with a foreign snapshot.
            if not explicit_source and hasattr(parent,"snapshot_id"):
                matching=[]
                for candidate in (source,getattr(claim,"section_geometry_source_runtime",None)):
                    if candidate is None or any(candidate is prior for prior in matching):
                        continue
                    published=candidate.published_snapshot_for_revision(parent.revision_id)
                    if (published is not None
                            and published.snapshot.snapshot_id==parent.snapshot_id
                            and published.revision.source_sha256==parent.source_sha256
                            and published.revision.document_id==parent.document_id):
                        matching.append(candidate)
                if len(matching)!=1:
                    diagnostics.append((entity_id,"original parent snapshot unavailable or ambiguous"))
                    continue
                selected_source=matching[0]
            feature_reviews=[]
            allowance_reviews=[]
            try:
                quantities,traces,sealed,remaining=export(source=selected_source,
                    claim=floor_claim if key == "floor_id" else claim,
                    workspace_id=workspace_id,project_id=project_id,material_session=material_session,
                    **({"allowance_review_sink":allowance_reviews} if key=="floor_id"
                       else {"feature_review_sink":feature_reviews}),**{key:entity_id})
            except (SourceClosedRunConflictError, ValueError) as exc:
                diagnostics.append((entity_id,str(exc)))
                continue
            for review in feature_reviews:
                if review.get("reason")!="no_explicit_native_feature":
                    diagnostics.append((entity_id,"COM06:"+str(review.get("reason"))))
            for review in allowance_reviews:
                diagnostics.append((entity_id,"COM07:"+str(review.get("reason"))))
            if not quantities:
                diagnostics.append((entity_id,"no authenticated bounded section quantities"))
                continue
            # Existing partial-section seals remain valid. For a grouped
            # physical room, separately expose the unallocated parent area
            # so a partial finish schedule cannot masquerade as coverage.
            grouped = key == "rcp_room_id" or len(set(getattr(parent,"section_labels",()))) >= 2
            if not grouped and key == "floor_id":
                grouped = any(
                    r.canonical_room_id == getattr(parent,"room_entity_id",None)
                    and len(set(getattr(r,"section_labels",()))) >= 2
                    for r in getattr(floor_claim,"canonical_rooms",()))
            if grouped:
                import math
                if not math.isfinite(float(remaining)) or float(remaining)<0:
                    diagnostics.append((entity_id,"invalid grouped finish remainder"))
                    continue
                if not math.isclose(float(remaining),0,rel_tol=0,abs_tol=1e-9):
                    diagnostics.append((entity_id,"grouped finish coverage incomplete"))
            pending=[]
            marks=set()
            batch_ids=set()
            batch_surfaces=set()
            projected=[]
            authorities={}
            for q in quantities:
                meta=dict(q.metadata)
                expected_family = "floor_finish_area" if key == "floor_id" else "ceiling_lining"
                surface_id = meta.get("section_surface_id")
                if (q.family != expected_family or q.family not in allowed
                        or type(q.quantity_id) is not str or not q.quantity_id.strip()
                        or q.quantity_id != q.quantity_id.strip()
                        or q.quantity_id in batch_ids
                        or type(surface_id) is not str or not surface_id.strip()
                        or surface_id != surface_id.strip()
                        or tuple(q.input_entity_ids) != (surface_id,)
                        or surface_id in batch_surfaces):
                    raise SourceClosedRunConflictError("competing section quantity or surface identity")
                batch_ids.add(q.quantity_id)
                batch_surfaces.add(surface_id)
                scope=(q.family,meta["source_sha256"],meta["revision_id"],meta["page_id"],meta["viewport_id"])
                shape=Polygon(meta["section_polygon_pdf_pts"])
                row_marks = {(q.family, *mark) for mark in finish_metadata_marks(meta)}
                if row_marks & marks or any(
                        scope==s and shape.intersection(p).area>0 for s,p in pending):
                    raise SourceClosedRunConflictError("competing section material ownership")
                marks.update(row_marks)
                pending.append((scope,shape))
                is_floor=q.family=="floor_finish_area"
                meta.update(section="Internal",
                    element=("Floor finish area" if is_floor else "Ceiling lining area")+f' ({meta["finish_code"]})',
                    location=meta["section_id"],substrate="Floor" if is_floor else "Ceiling",
                    finish_system=meta["semantic_finish"],inclusion_status="INCLUSION",
                    row_role="floor_area" if is_floor else "ceiling_area",
                    commercial_projection_allowed=True)
                customer=replace(q,metadata=meta)
                authorities[q.quantity_id]=_measurement_authority(customer)
                projected.append(customer)
            rows=tuple(quantities_to_takeoff_output_rows(projected,
                traces_by_quantity_id=traces,authorities_by_quantity_id=authorities))
            verify_sealed_customer_output(sealed,rows)
            # Corroboration is diagnostic only, after source seal verification.
            if key == "floor_id" and entity_id in cursor_sections:
                from pb_live_section_floor_connection import corroborate_cursor_section_issuance
                diagnostics.extend((entity_id, reason) for reason in
                    corroborate_cursor_section_issuance(quantities, cursor_sections[entity_id]))
            batches.append((entity_id,sealed,rows,batch_ids,batch_surfaces,marks,pending))
    # A source-sealed batch may still compete with a second source-sealed
    # parent. Reject every participant in each conflict, including transitive
    # conflict chains. Independently verified and disjoint batches remain
    # eligible for ordinary existing-row admission and customer verification.
    conflicted=set()
    for i, (entity,_,_,ids,surfaces,marks,regions) in enumerate(batches):
        for j in range(i+1,len(batches)):
            other,_,_,other_ids,other_surfaces,other_marks,other_regions=batches[j]
            if (ids & other_ids or surfaces & other_surfaces or marks & other_marks
                    or any(scope==other_scope and shape.intersection(other_shape).area>0
                           for scope,shape in regions for other_scope,other_shape in other_regions)):
                conflicted.update((i,j))
                diagnostics.append((entity,"competing sealed section parent: "+other))
                diagnostics.append((other,"competing sealed section parent: "+entity))
    runs=[]
    output=[]
    for i, (_,sealed,rows,*_) in enumerate(batches):
        if i not in conflicted:
            runs.append(sealed)
            output.extend(rows)
    if not runs:
        return None,(),tuple(diagnostics)
    combined=combine_source_closed_runs(tuple(runs),project_id=project_id)
    verify_sealed_customer_output(combined,output)
    return combined,tuple(output),tuple(diagnostics)


def _registered_rcp_disjoint(old, incoming, section_shape):
    """Compare an existing registered figured ceiling on the incoming RCP.

    Distinct room IDs on different sheets are not sufficient. Only an exact
    producer-owned figured correspondence with native support geometry can
    establish separation. Shared-footprint/display-space receipts, missing
    registries, ambiguous matches and overlaps retain the original veto.
    """
    from math import isfinite, isclose
    from shapely.geometry import box
    from pb_migration_contracts import EvidenceResolutionStatus
    from pb_source_cross_view_floor_correspondence_shadow import (
        SourceCrossViewCeilingCorrespondenceRecord,
        _REGISTERED_CEILING_CORRESPONDENCES_BY_SNAPSHOT,
        get_authenticated_ceiling_correspondence,
    )
    try:
        q = old["commercial_projection_provenance"]["quantity"]
        meta = q["metadata"]
        snapshot = meta["snapshot_id"]
        if (q["quantity_id"] != old["quantity_id"]
                or q["family"] != "ceiling_lining"
                or q["status"] != "firm" or q["abstained"] or q["blocking_reasons"]
                or old["document_id"] != incoming["document_id"]
                or old["revision_id"] != incoming["revision_id"]
                or old["source_sha256"] != incoming["source_sha256"]):
            return False
        matches = {}
        for (key_snapshot, _), rec in tuple(_REGISTERED_CEILING_CORRESPONDENCES_BY_SNAPSHOT.items()):
            if (key_snapshot == snapshot
                    and type(rec) is SourceCrossViewCeilingCorrespondenceRecord
                    and rec.canonical_ceiling_id == meta["canonical_ceiling_id"]):
                matches[id(rec)] = rec
        if len(matches) != 1:
            return False
        rec = next(iter(matches.values()))
        if (get_authenticated_ceiling_correspondence(snapshot, rec.record_id) is not rec
                or rec.status is not EvidenceResolutionStatus.CORROBORATED
                or rec.commercial_projection_allowed is not True
                or rec.takeoff_eligible is not True or rec.authority_blockers
                or not rec.figured_dimension_ids
                or "source_rcp_ceiling_correspondence_resolved" not in rec.reason_codes
                or not any(reason.startswith("figure_source:") for reason in rec.reason_codes)
                or "ceiling_follows_authenticated_floor_footprint" in rec.reason_codes
                or rec.snapshot_id != snapshot
                or rec.document_id != old["document_id"]
                or rec.revision_id != old["revision_id"]
                or rec.source_sha256 != old["source_sha256"]
                or rec.target_page_id != str(old["source_page"])
                or rec.target_viewport_id != old["viewport_id"]
                or rec.support_page_id != str(incoming["source_page"])
                or rec.support_page_id != str(meta["support_page_id"])
                or rec.support_viewport_id != meta["support_viewport_id"]
                or rec.physical_room_id != meta["physical_room_id"]
                or rec.canonical_room_id != meta["canonical_room_id"]
                or rec.source_room_face_record_id != meta["source_room_face_record_id"]
                or rec.occurrence_record_id != meta["finish_occurrence_record_id"]
                or rec.occurrence_evidence_id != meta["finish_occurrence_evidence_id"]
                or rec.definition_record_id != meta["finish_definition_record_id"]
                or rec.finish_code != meta["finish_code"]
                or rec.occurrence_evidence_id not in q["evidence_ids"]
                or tuple(q["input_entity_ids"]) != (rec.canonical_ceiling_id,)
                or tuple(old["canonical_entity_ids"]) != (rec.canonical_ceiling_id,)
                or not isclose(float(q["value"]), rec.area_m2, rel_tol=0, abs_tol=1e-6)
                or not isclose(float(old["quantity"]), rec.area_m2, rel_tol=0, abs_tol=1e-6)):
            return False
        target = tuple(float(v) for v in rec.target_box_pdf_pts)
        prior = tuple(float(v) for v in old["source_bbox"])
        support = tuple(float(v) for v in rec.support_dimension_box_pdf_pts)
        if (len(target) != 4 or len(support) != 4 or prior != target
                or not all(isfinite(v) for v in (*target, *support))
                or support[0] >= support[2] or support[1] >= support[3]):
            return False
        # Require strictly separated geometry, not just touching bounds.
        return box(*support).disjoint(section_shape)
    except (AttributeError, KeyError, TypeError, ValueError, OverflowError):
        return False


def admit_nonoverlapping_section_rows(section_run, section_rows, existing_rows):
    """Preserve all existing rows; only admit independently sealed, disjoint finishes.

    Keep the existing row's conservative bbox. The incoming section's exact
    sealed polygon can establish disjointness even when its enclosing bbox
    overlaps that existing bbox. Missing or inconsistent geometry fails closed.
    """
    if section_run is None:
        if section_rows:
            raise SourceClosedRunConflictError("section rows without source seal")
        return ()
    verify_sealed_customer_output(section_run, section_rows)
    admitted=[]
    for row in section_rows:
        q = row["commercial_projection_provenance"]["quantity"]
        meta=q["metadata"]
        # The verified quantity owns this ring; never accept an arbitrary
        # caller-provided replacement or trust an old row's unsealed polygon.
        from math import isfinite
        try:
            ring = meta["section_polygon_pdf_pts"]
            bounds = tuple(float(v) for v in row["source_bbox"])
            if len(bounds) != 4 or not all(isfinite(v) for v in bounds):
                continue
            if any(len(point) != 2 or not all(isfinite(float(v)) for v in point)
                   for point in ring):
                continue
            section_shape = Polygon(ring)
            if (not section_shape.is_valid or section_shape.is_empty
                    or section_shape.area <= 0 or tuple(section_shape.bounds) != bounds):
                continue
        except (KeyError, TypeError, ValueError, OverflowError):
            continue
        conflict=False
        for old in existing_rows:
            if old.get("quantity_family") != row.get("quantity_family"):
                continue
            if old.get("quantity_id") == row.get("quantity_id"):
                conflict=True; break
            if old.get("source_sha256") != row.get("source_sha256"):
                continue
            old_meta=old.get("commercial_projection_provenance",{}).get("quantity",{}).get("metadata",{})
            if (meta.get("parent_surface_id") in old.get("canonical_entity_ids",())
                    or finish_metadata_marks(meta) & finish_metadata_marks(old_meta)):
                conflict=True; break
            if str(old.get("source_page")) != str(row.get("source_page")):
                # A previously sealed section on another sheet can own the
                # same physical parent without exposing that parent in its
                # canonical_entity_ids (which identify the section itself).
                # Page-local polygons cannot establish cross-view separation.
                parent_id = meta.get("parent_surface_id")
                if parent_id and parent_id == old_meta.get("parent_surface_id"):
                    conflict=True; break
                # Cross-view whole-ceiling rows may own the same physical room.
                # Without a common plane or independent room proof, keep the old row.
                if row.get("quantity_family")=="ceiling_lining":
                    if not _registered_rcp_disjoint(old, row, section_shape):
                        conflict=True; break
                continue
            a,b=old.get("source_bbox"),row.get("source_bbox")
            if not a or not b or len(a)!=4 or len(b)!=4:
                conflict=True; break
            from shapely.geometry import box
            try:
                old_bounds = tuple(float(v) for v in a)
                if (not all(isfinite(v) for v in old_bounds)
                        or old_bounds[0] >= old_bounds[2]
                        or old_bounds[1] >= old_bounds[3]):
                    conflict=True; break
                if box(*old_bounds).intersection(section_shape).area > 0:
                    conflict=True; break
            except (TypeError, ValueError, OverflowError):
                conflict=True; break
        if not conflict:
            admitted.append(row)
    return tuple(admitted)


def admitted_section_family(section_run, section_rows, existing_rows, *, family):
    """Return exact producer evidence and sealed family subset for handoff."""
    from pb_migration_contracts import QuantityEvidence
    from pb_source_closed_run_export import _build_sealed_run
    accepted=tuple(r for r in admit_nonoverlapping_section_rows(section_run, section_rows, existing_rows)
                   if r["quantity_family"]==family)
    if not accepted:
        return (),None,()
    ids={r["quantity_id"] for r in accepted}
    quantities=[]
    for row in accepted:
        payload=dict(row["commercial_projection_provenance"]["quantity"])
        for key in ("input_entity_ids","evidence_ids","blocking_reasons","reason_codes"):
            payload[key]=tuple(payload[key])
        quantities.append(QuantityEvidence(**payload))
    run=_build_sealed_run(tuple(q for q in section_run.quantities if q.quantity_id in ids),
                          project_id=section_run.project_id)
    verify_sealed_customer_output(run,accepted)
    return tuple(quantities),run,accepted
