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
                                and sorted(record.room_label.upper().split()) == sorted(label.upper().split())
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
        runs=[]
        output=[]
        occupied=[]
        occurrences=set()
        quantity_ids=set()
        surface_ids=set()
        diagnostics=[]
        allowed=set(families)
        if not allowed <= {"floor_finish_area", "ceiling_lining"}:
            raise ValueError("unsupported section customer family")
        cursor_sections = {}
        if "floor_finish_area" in allowed:
            diagnostics.extend(_cursor_section_review(claim, accepted=cursor_sections))
        floor_claim = claim
        if "floor_finish_area" in allowed and getattr(claim, "floor_finish_scope_recoveries", ()):
            from pb_registered_floor_finish_scope import plain_floor_recovery_scope_view
            floor_claim = plain_floor_recovery_scope_view(claim)
        candidates=(
            *((f.canonical_floor_id,seal_live_floor_sections,"floor_id",f) for f in floor_claim.canonical_floors
              if "floor_finish_area" in allowed),
            *((c.canonical_ceiling_id,seal_live_ceiling_sections,"ceiling_id",c) for c in claim.canonical_ceilings
              if "ceiling_lining" in allowed),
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
            try:
                quantities,traces,sealed,_=export(source=selected_source,
                    claim=floor_claim if key == "floor_id" else claim,
                    workspace_id=workspace_id,project_id=project_id,material_session=material_session,**{key:entity_id})
            except (SourceClosedRunConflictError, ValueError) as exc:
                diagnostics.append((entity_id,str(exc)))
                continue
            if not quantities:
                continue
            if key == "floor_id" and entity_id in cursor_sections:
                # A matching independently sealed quantity may corroborate the
                # candidate. Never create a quantity from a sidecar or infer
                # section identity from equal area alone.
                from pb_live_section_floor_connection import corroborate_cursor_section_issuance
                diagnostics.extend((entity_id, reason) for reason in
                    corroborate_cursor_section_issuance(
                        quantities, cursor_sections[entity_id]))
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
                        or q.quantity_id in quantity_ids or q.quantity_id in batch_ids
                        or type(surface_id) is not str or not surface_id.strip()
                        or surface_id != surface_id.strip()
                        or tuple(q.input_entity_ids) != (surface_id,)
                        or surface_id in surface_ids or surface_id in batch_surfaces):
                    raise SourceClosedRunConflictError("competing section quantity or surface identity")
                batch_ids.add(q.quantity_id)
                batch_surfaces.add(surface_id)
                scope=(q.family,meta["source_sha256"],meta["revision_id"],meta["page_id"],meta["viewport_id"])
                shape=Polygon(meta["section_polygon_pdf_pts"])
                mark=(q.family,meta["finish_occurrence_record_id"])
                if mark in occurrences or mark in marks or any(
                        scope==s and shape.intersection(p).area>0 for s,p in (*occupied,*pending)):
                    raise SourceClosedRunConflictError("competing section material ownership")
                marks.add(mark)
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
            occupied.extend(pending)
            occurrences.update(marks)
            quantity_ids.update(batch_ids)
            surface_ids.update(batch_surfaces)
            output.extend(rows)
            runs.append(sealed)
    if not runs:
        return None,(),tuple(diagnostics)
    combined=combine_source_closed_runs(tuple(runs),project_id=project_id)
    verify_sealed_customer_output(combined,output)
    return combined,tuple(output),tuple(diagnostics)


def admit_nonoverlapping_section_rows(section_run, section_rows, existing_rows):
    """Preserve all existing rows; only admit independently sealed, disjoint finishes.

    Bounding boxes are a conservative overlap veto, not measurement authority.
    Missing same-document geometry blocks admission rather than guessing.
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
                    or any(meta.get(k) and meta.get(k)==old_meta.get(k) for k in
                           ("finish_occurrence_record_id","finish_occurrence_evidence_id"))):
                conflict=True; break
            if str(old.get("source_page")) != str(row.get("source_page")):
                # Cross-view whole-ceiling rows may own the same physical room.
                # Without a common plane or independent room proof, keep the old row.
                if row.get("quantity_family")=="ceiling_lining":
                    conflict=True; break
                continue
            a,b=old.get("source_bbox"),row.get("source_bbox")
            if not a or not b or len(a)!=4 or len(b)!=4:
                conflict=True; break
            from shapely.geometry import box
            if box(*a).intersection(box(*b)).area>0:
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
