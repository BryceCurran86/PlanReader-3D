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
                quantities,traces,sealed,_=export(source=selected_source,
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
                # Cross-view whole-ceiling rows may own the same physical room.
                # Without a common plane or independent room proof, keep the old row.
                if row.get("quantity_family")=="ceiling_lining":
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
