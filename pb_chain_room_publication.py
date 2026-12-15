"""Default-off: customer rows for rooms measured on a finish / partition sheet's dimension chains (12 December 2026).

Owner method (Maryborough A140, 12 December 2026): each room of the general floor plan is matched to the outside
dimension chain of the floor finishes and partitions plan; the ticks of that chain are where the room's walls start
and stop, and a room wider than one figure adds the chain's figures together. ``pb_labelled_chain_room_dimension_shadow``
measures that. This module issues, for each such room the run has not already published:

* its floor area: printed width x printed depth;
* its ceiling: the same area (owner rule, 4 December: the internal ceiling's horizontal area is the room's internal
  floor area) with the material and height of the one reflected ceiling region that covers it
  (``pb_source_rcp_ceiling_correspondence_registrar.assign_ceiling_to_footprint``); none or several, no ceiling row;
* its floor finish: the one floor finish code (``pb_cross_view_floor_finish_authority._definition_is_floor_finish``)
  printed inside the room on the finish sheet, defined by the sheet's own authenticated schedule; none or several,
  no finish row.

A room whose name already has a floor row in the run is left to that row. Nothing here selects a project; a drawing
without a uniquely registered finish sheet whose chains measure a room publishes nothing.
"""
from __future__ import annotations

import hashlib
from dataclasses import dataclass
from typing import Any, Mapping, Optional, Sequence

from pb_migration_contracts import EvidenceResolutionStatus, QuantityEvidence, stable_contract_id

SCHEMA_VERSION = "chain_room_publication/1.0.0"
RUN_NAMES = {"floor_area": "floor_area", "ceiling_lining": "ceiling_area", "floor_finish_area": "floor_finish_area",
             "wall_net_area": "wall_net_area", "wall_gross_area": "wall_gross_area"}
BASIS = ("printed width x printed depth: the room's walls, carried across from the general plan, meet the ticks of the "
         "finish sheet's dimension chain; the figures between them are added together")


@dataclass(frozen=True)
class ChainRoomPublication:
    status: str                       # published | abstained
    reason: str
    quantities: tuple = ()
    family_runs: tuple = ()
    customer_rows: tuple = ()
    not_published: tuple = ()
    sheets: tuple = ()


def _general_page(rows: Sequence[Mapping[str, Any]]) -> tuple[Optional[int], set]:
    """The one page the run's floor rows come from, and the room names they already cover."""
    pages, names = set(), set()
    for row in rows or ():
        quantity = (row.get("commercial_projection_provenance") or {}).get("quantity") or {}
        if quantity.get("family") != "floor_area":
            continue
        meta = quantity.get("metadata") or {}
        page = meta.get("page_no") or meta.get("source_page")
        if page is not None:
            pages.add(int(page))
        if meta.get("location"):
            names.add(str(meta["location"]).strip().upper())
    return (next(iter(pages)) if len(pages) == 1 else None), names


def _locations(rows: Sequence[Mapping[str, Any]], family: str) -> set:
    """Room names the run's rows of one family already cover."""
    out = set()
    for row in rows or ():
        quantity = (row.get("commercial_projection_provenance") or {}).get("quantity") or {}
        location = (quantity.get("metadata") or {}).get("location")
        if quantity.get("family") == family and location:
            out.add(str(location).strip().upper())
    return out


def _owned_floor_matches(rows, digest, page, name, bounds):
    """Only a previously sealed, uniquely located native floor identifies the
    new ceiling recovery target. A repeated label alone is not room identity."""
    from math import isfinite
    from shapely.geometry import box

    matches = []
    for row in rows:
        if row.get("quantity_family") != "floor_area" or row.get("source_sha256") != digest:
            continue
        try:
            q = row["commercial_projection_provenance"]["quantity"]
            if (q["quantity_id"] != row["quantity_id"] or q["family"] != "floor_area"
                    or q["abstained"] or q["blocking_reasons"]
                    or str(row["source_page"]) != str(page)
                    or str(q["metadata"]["location"]).strip().upper() != name
                    or tuple(q["input_entity_ids"]) != tuple(row["canonical_entity_ids"])):
                continue
            prior = tuple(float(v) for v in row["source_bbox"])
            if (len(prior) == 4 and all(isfinite(v) for v in prior)
                    and prior[0] < prior[2] and prior[1] < prior[3]
                    and box(*prior).equals_exact(box(*bounds), 0.001)):
                matches.append(row)
        except (KeyError, TypeError, ValueError, OverflowError):
            continue
    return len(matches) == 1


def _existing_family_scope_clear(rows, family, digest, page, bounds):
    """Conservative admission on a common native plan plane only."""
    from math import isfinite
    from shapely.geometry import box
    proposed = box(*bounds)
    for row in rows:
        if row.get("quantity_family") != family:
            continue
        if row.get("source_sha256") != digest:
            continue
        if str(row.get("source_page")) != str(page):
            return False
        try:
            prior = tuple(float(v) for v in row["source_bbox"])
            if (len(prior) != 4 or not all(isfinite(v) for v in prior)
                    or prior[0] >= prior[2] or prior[1] >= prior[3]
                    or box(*prior).intersection(proposed).area > 0):
                return False
        except (KeyError, TypeError, ValueError, OverflowError):
            return False
    return True


def _finish_sheet_pages(source_bytes: bytes, source_sha256: str, skip: int) -> tuple[int, ...]:
    """Pages holding a floor finish plan view (the source producer's own plan-view classification)."""
    import fitz

    from pb_drawing_evidence_binding import DrawingViewType
    from pb_source_visibility_authority import SourceVisibilityProducer
    from pb_viewport_segmentation import segment_source_page_viewports

    with fitz.open(stream=source_bytes, filetype="pdf") as document:
        titled = [i for i in range(document.page_count) if i != skip
                  and "FLOOR FINISH" in " ".join(document[i].get_text("text").upper().split())]
    pages = []
    for index in titled:
        source = SourceVisibilityProducer(producer_method="chain-room-publication", producer_version="1")
        published = source.ingest_native_pdf_bytes(document_id=f"sha256:{source_sha256}", source_bytes=source_bytes,
                                                   source_locator=f"sha256:{source_sha256}",
                                                   page_ids=(str(index + 1),))
        views = segment_source_page_viewports(source, revision_id=published.revision.revision_id,
                                              page_id=str(index + 1), physical_plan_view_shadow=True)
        if any(v.view_type == DrawingViewType.FLOOR_FINISH_PLAN.value for v in views):
            pages.append(index)
    return tuple(pages)


def _floor_finish_codes(source_bytes: bytes, source_sha256: str, page_index: int) -> tuple[tuple, ...]:
    """(code, centre, definition record, occurrence record) of every floor finish code on the sheet's floor finish
    plan view whose definition is a floor finish."""
    from pb_cross_view_floor_finish_authority import _definition_is_floor_finish
    from pb_drawing_evidence_binding import DrawingViewType
    from pb_source_material_semantic_authority import (
        SourceMaterialDefinitionSelector, SourceMaterialOccurrenceSelector, SourceMaterialSemanticProducer,
    )
    from pb_source_visibility_authority import SourceVisibilityProducer

    page_id = str(page_index + 1)
    document_id = f"sha256:{source_sha256}"
    source = SourceVisibilityProducer(producer_method="chain-room-publication", producer_version="1")
    published = source.ingest_native_pdf_bytes(document_id=document_id, source_bytes=source_bytes,
                                               source_locator=document_id, page_ids=(page_id,))
    revision, snapshot = published.revision.revision_id, published.snapshot.snapshot_id
    producer = SourceMaterialSemanticProducer.for_physical_plan_view_shadow(source, page_ids=(page_id,))
    authority = producer.publish(revision)
    out = []
    for view in producer.published_plan_viewports():
        if view.view_type != DrawingViewType.FLOOR_FINISH_PLAN.value:
            continue
        scope = authority.resolve_occurrences(SourceMaterialOccurrenceSelector(
            document_id=document_id, revision_id=revision, source_sha256=source_sha256, snapshot_id=snapshot,
            page_id=page_id, viewport_id=view.view_id))
        for occurrence in scope.records:
            definition = authority.resolve_definition(SourceMaterialDefinitionSelector(
                document_id=document_id, revision_id=revision, source_sha256=source_sha256, snapshot_id=snapshot,
                code=occurrence.code))
            if definition.status is not EvidenceResolutionStatus.CORROBORATED or definition.record is None:
                continue
            if not _definition_is_floor_finish(definition.record):
                continue
            x0, y0, x1, y1 = occurrence.bbox_pdf_pts
            out.append((occurrence.code, ((x0 + x1) / 2.0, (y0 + y1) / 2.0), definition.record, occurrence))
    return tuple(sorted(out, key=lambda item: (item[0], item[1], item[3].record_id)))


def _wall_face_evidence(source_bytes, digest, general, general_page_no, every_room, ceilings,
                        include_native_jamb_reference=False):
    """Doors and wall faces of every chain-measured room (``pb_chain_room_wall_face_shadow``), built once."""
    from pb_chain_room_wall_face_shadow import wall_faces_for_page
    from pb_source_rcp_ceiling_correspondence_registrar import STATUS_RESOLVED, assign_ceiling_to_footprint

    records, sheet_of = [], {}
    for (name, _box), readings in sorted(every_room.items()):
        good = [(sheet, r) for sheet, r in readings if r.status is EvidenceResolutionStatus.CANDIDATE]
        if good and len({(r.width_mm, r.depth_mm) for _s, r in good}) == 1:
            records.append(good[0][1])
            sheet_of[good[0][1].record_id] = good[0][0]
    heights, height_receipts = {}, {}
    def resolve_height(polygon, footprint_area_m2=None):
        ceiling = assign_ceiling_to_footprint(
            ceilings,target_page_no=general_page_no,room_polygon_pdf_pts=polygon,
            footprint_area_m2=footprint_area_m2)
        if (ceiling.status != STATUS_RESOLVED or len(ceiling.parts)!=1
                or getattr(ceilings,"source_sha256",None)!=digest
                or type(ceiling.rcp_page_no) is not int or ceiling.rcp_page_no<=0):
            return None,None
        part = ceiling.parts[0]
        height = float(part.ceiling_height_mm)
        import math
        if not math.isfinite(height) or height<=0:
            return None,None
        return height, {"source_sha256":digest,"source_plan_page":str(general_page_no),
                       "rcp_page":str(ceiling.rcp_page_no),"ceiling_height_mm":height,
                       "room_polygon_pdf_pts":tuple(polygon),"ceiling_part_polygon_pdf_pts":part.polygon_pdf_pts,
                       "material_code":part.material_code,"material_description":part.material_description,
                       "correspondence_reason":ceiling.reason}

    for record in records:
        x0,y0,x1,y1=record.general_ring_bbox
        height, proof = resolve_height(((x0,y0),(x1,y0),(x1,y1),(x0,y1)),float(record.rectangle_area_m2))
        heights[record.record_id] = height
        if proof is not None:
            height_receipts[record.record_id] = {**proof,"chain_record_id":record.record_id}

    doors, faces = wall_faces_for_page(source_bytes,source_sha256=digest,general_page_index=general,
                                       chain_records=records,ceiling_heights_mm=heights,
                                       nonrectangular_height_resolver=resolve_height,
                                       ceiling_height_receipts=height_receipts,
                                       include_native_jamb_reference=include_native_jamb_reference)
    return records, sheet_of, doors, faces


NOT_RECTANGLE = ("room_not_the_rectangle_of_its_chains", "room_ring_not_found_once")


def _issue_wall_faces(evidence, general_page_no, walled, issue, missing, *, entity_of,
                      physical_reference_only=False) -> None:
    """Net wall faces of every measured room the run has no wall row for."""
    records, sheet_of, doors, faces = evidence
    by_owner = {}
    for r in records:
        by_owner.setdefault((r.room_name,tuple(r.general_ring_bbox)),[]).append(r)
    # A schedule mark can occur at several physical doorways. Resolve the
    # exact opening roster for this room, not the last occurrence of a mark.
    import math
    door_by_id = {}
    for d in doors:
        if d.status is EvidenceResolutionStatus.CANDIDATE:
            door_by_id.setdefault(d.record_id,[]).append(d)
    for face in faces:
        if face.room_name in walled:
            continue
        matched = by_owner.get((face.room_name,face.general_ring_bbox), ())
        # Gross is an independent perimeter/height fact. A complete original
        # RCP-height receipt can support a NONBILLABLE gross reference even
        # when net opening coverage has abstained.
        proof = getattr(face,"height_source_receipt",None)
        height_meta = {}
        height_evidence = ()
        if (len(matched)==1 and isinstance(proof,Mapping)
                and proof.get("chain_record_id")==matched[0].record_id
                and proof.get("source_plan_page")==str(general_page_no)
                and proof.get("ceiling_height_mm")==getattr(face,"height_mm",None)):
            height_id=stable_contract_id("chain_room_rcp_wall_height",proof,digest_chars=32)
            height_meta={"source_rcp_height_evidence":dict(proof),"source_rcp_height_evidence_id":height_id}
            height_evidence=(height_id,)
        if (physical_reference_only and height_evidence and len(matched)==1
                and all(type(v) in (int,float) and math.isfinite(v) and v>0
                        for v in (face.gross_area_m2,face.height_mm,face.perimeter_mm))
                and math.isclose(face.perimeter_mm*face.height_mm/1e6,face.gross_area_m2,
                                 abs_tol=0.000051,rel_tol=0)):
            record=matched[0]
            entity=entity_of(face.general_ring_bbox)
            issue("wall_gross_area", entity, float(face.gross_area_m2),page=general_page_no,
                  where=face.general_ring_bbox,element="Gross wall faces inside room",
                  location=face.room_name,section="Walls",semantic=f"wall_gross_area:{entity}",
                  figured=(*record.width_dimension_ids,*record.depth_dimension_ids),
                  additional_evidence_ids=height_evidence,
                  perimeter_mm=face.perimeter_mm,ceiling_height_mm=face.height_mm,
                  perimeter_basis=face.perimeter_basis,wall_face_record_id=face.record_id,
                  chain_record_id=record.record_id,finish_sheet_page=str(sheet_of[record.record_id]+1),
                  inclusion_status="EXCLUSION",row_role="reference_only",commercial_finish_permission=False,
                  measurement_basis="original room perimeter x independently registered RCP height",**height_meta)
        if face.status is not EvidenceResolutionStatus.CANDIDATE:
            missing.append({"item": f"{face.room_name}: wall faces", "reason": face.reason_code,
                            "unresolved": list(face.unresolved_closure_ids)})
            continue
        door_groups = [door_by_id.get(key,()) for key in getattr(face, "door_record_ids", ())]
        owned = [items[0] for items in door_groups if len(items)==1]
        if (len(matched)!=1 or not owned or len(owned)!=len(door_groups)
                or any(type(v) not in (int,float) or not math.isfinite(v) or v <= 0
                       for v in (face.gross_area_m2, face.net_area_m2, face.height_mm, face.perimeter_mm, face.deduction_m2))
                or len({d.record_id for d in owned}) != len(owned)
                or tuple(sorted(d.mark for d in owned)) != face.door_marks
                or not math.isclose(sum(float(d.width_mm)*float(d.height_mm) for d in owned)/1e6,
                                    face.deduction_m2, abs_tol=0.000051, rel_tol=0)
                or not math.isclose(face.gross_area_m2-face.deduction_m2, face.net_area_m2,
                                    abs_tol=0.00011, rel_tol=0)
                or not math.isclose(face.perimeter_mm*face.height_mm/1e6, face.gross_area_m2,
                                    abs_tol=0.000051, rel_tol=0)):
            missing.append({"item": f"{face.room_name}: wall faces",
                            "reason": "exact_room_opening_roster_unresolved"})
            continue
        record = matched[0]
        entity = entity_of(face.general_ring_bbox)
        native_gap_evidence=tuple(d.record_id for d in owned if getattr(d,"native_gap_proof",None))
        issue("wall_net_area", entity, float(face.net_area_m2), page=general_page_no, where=face.general_ring_bbox,
              element="Net wall faces inside room", location=face.room_name, section="Walls",
              semantic=f"wall_net_area:{entity}",
              figured=(*record.width_dimension_ids, *record.depth_dimension_ids),
              **({"additional_evidence_ids":(*height_evidence,*native_gap_evidence),**height_meta} if physical_reference_only and height_evidence else {}),
              width_mm=record.width_mm, depth_mm=record.depth_mm, perimeter_mm=face.perimeter_mm,
              ceiling_height_mm=face.height_mm, gross_area_m2=face.gross_area_m2, deduction_m2=face.deduction_m2,
              perimeter_basis=face.perimeter_basis,
              **({"inclusion_status":"EXCLUSION", "row_role":"reference_only",
                  "commercial_finish_permission":False,
                  "measurement_basis":("original orthogonal ring perimeter x RCP height less exact door roster"
                                      if face.perimeter_basis=="orthogonal_native_ring"
                                      else "original figured room perimeter x RCP height less exact door roster")}
                 if physical_reference_only else {}),
              door_marks=list(face.door_marks),
              doors=[{"mark": d.mark, "record_id": d.record_id, "width_mm": d.width_mm,
                      "height_mm": d.height_mm, "gap_mm": d.gap_mm,
                      **({"source_native_jamb_gap":dict(d.native_gap_proof)}
                         if getattr(d,"native_gap_proof",None) else {})} for d in owned],
              finish_sheet_page=str(sheet_of[record.record_id] + 1), chain_record_id=record.record_id,
              wall_face_record_id=face.record_id)


def publish_chain_rooms(source_bytes: bytes, *, project_id: str, workspace_id: int,
                        existing_rows: Sequence[Mapping[str, Any]],
                        registered_ceiling_only: bool = False,
                        allowed_support_pages: Optional[Sequence[int]] = None,
                        include_orthogonal_wall_review: bool = False,
                        registered_wall_plan_page: Optional[int] = None,
                        admitted_finish_support_pages: Sequence[int] = ()) -> ChainRoomPublication:
    from pb_customer_output_verification import verify_sealed_customer_output
    from pb_labelled_chain_room_dimension_shadow import measure_registered_sheet
    from pb_quantity_takeoff_adapter import (
        CommercialMeasurementAuthority, CommercialTakeoffSourceTrace, quantities_to_takeoff_output_rows,
    )
    from pb_source_closed_run_export import seal_source_closed_run
    from pb_source_rcp_ceiling_correspondence_registrar import (
        STATUS_RESOLVED, assign_ceiling_to_footprint, rcp_set_evidence, match_room,
    )

    digest = hashlib.sha256(source_bytes).hexdigest()
    general_page_no, covered = _general_page(existing_rows)
    # The independently scoped source-plan wall review must not depend on a
    # commercial floor row. Only the review-only lane may carry a page from
    # the original document scope; never grant floor/ceiling authority here.
    independent_wall_scope = (
        registered_ceiling_only and include_orthogonal_wall_review
        and type(registered_wall_plan_page) is int and registered_wall_plan_page>0
    )
    if independent_wall_scope and general_page_no != registered_wall_plan_page:
        general_page_no, covered = registered_wall_plan_page, set()
    if general_page_no is None:
        return ChainRoomPublication("abstained", "run_has_no_single_floor_plan_page")
    general = general_page_no - 1
    sheets = _finish_sheet_pages(source_bytes, digest, general)
    if registered_ceiling_only:
        # Positive plan-like support titles are only candidate-page admission.
        # The existing registered dimension producer below must still prove
        # cross-sheet geometry, legitimate figured axes and named ring owners.
        sheets = tuple(sorted(set(sheets) | {p for p in admitted_finish_support_pages
                                             if type(p) is int and p>=0 and p!=general}))
    if allowed_support_pages is not None:
        sheets = tuple(s for s in sheets if s in allowed_support_pages)
    measured: dict[tuple, list] = {}
    for sheet in sheets:
        for record in measure_registered_sheet(source_bytes, source_sha256=digest, general_page_index=general,
                                               sheet_page_index=sheet):
            measured.setdefault((record.room_name, record.general_ring_bbox), []).append((sheet, record))
    if not measured:
        return ChainRoomPublication("abstained", "no_finish_sheet_room_measures", sheets=sheets)
    walled = _locations(existing_rows, "wall_net_area")
    every_room = dict(measured)
    ceiling_covered = _locations(existing_rows, "ceiling_lining")
    finish_covered = _locations(existing_rows, "floor_finish_area")
    measured = {key: readings for key, readings in measured.items()
                if ((not registered_ceiling_only and key[0] not in covered)
                    or (key[0] in covered and key[0] not in ceiling_covered
                        and _owned_floor_matches(existing_rows, digest, general_page_no, *key)))}
    if not measured and not include_orthogonal_wall_review and (
            registered_ceiling_only or all(key[0] in walled for key in every_room)):
        return ChainRoomPublication("abstained", "every_measured_room_is_already_published", sheets=sheets)

    document_id = f"live-source:{digest[:32]}"
    revision_id = stable_contract_id("source_revision", {"document_id": document_id, "source_sha256": digest},
                                     digest_chars=32)
    quantities, traces, authorities, missing = [], {}, {}, []
    ceilings = rcp_set_evidence(source_bytes)
    finish_codes = ({} if registered_ceiling_only else
                    {sheet: _floor_finish_codes(source_bytes, digest, sheet) for sheet in sheets})

    def issue(family, entity, value, *, page, where, element, location, section, semantic, figured,
              additional_evidence_ids=(), **meta):
        figured_ids = tuple(sorted(set(figured)))
        evidence = tuple(sorted(set((*figured_ids,*additional_evidence_ids))))
        qid = stable_contract_id(f"chain_room_{family}", {"entity": entity, "semantic": semantic, "value": value},
                                 digest_chars=32)
        quantities.append(QuantityEvidence(
            quantity_id=qid, family=family, semantic_key=semantic, value=value, unit="m2", input_entity_ids=(entity,),
            evidence_ids=evidence, authority="figured_dimension", status="corroborated", confidence=1.0,
            abstained=False, metadata={
                "document_id": document_id, "revision_id": revision_id, "project_id": project_id,
                "source_sha256": digest, "workspace_id": workspace_id, "source_page": str(page),
                "commercial_projection_allowed": True, "section": section, "element": element, "location": location,
                "measurement_basis": BASIS, "schema_version": SCHEMA_VERSION, **meta}))
        traces[qid] = CommercialTakeoffSourceTrace(
            workspace_id=workspace_id, project_id=project_id, document_id=document_id, source_sha256=digest,
            source_page=str(page), viewport_id=f"page-{page}", revision_id=revision_id,
            current_revision_id=revision_id, canonical_entity_ids=(entity,), evidence_ids=evidence,
            source_bbox=tuple(float(v) for v in where))
        authorities[qid] = CommercialMeasurementAuthority(method="figured_dimension", figured_dimension_ids=figured_ids)

    wall_evidence = _wall_face_evidence(source_bytes, digest, general, general_page_no, every_room, ceilings,
        independent_wall_scope)
    # width x depth is the room's area only when the room is that rectangle (outer boundary, holes aside)
    not_rectangle = {face.general_ring_bbox for face in wall_evidence[3]
                     if face.reason_code in NOT_RECTANGLE
                     or getattr(face, "perimeter_basis", "") == "orthogonal_native_ring"}
    for (name, ring_box), readings in sorted(measured.items()):
        if tuple(ring_box) in not_rectangle:
            missing.append({"item": name, "reason": "room_not_the_rectangle_of_its_chains"})
            continue
        good = [(sheet, r) for sheet, r in readings if r.status is EvidenceResolutionStatus.CANDIDATE]
        if not good:
            missing.append({"item": name, "reason": readings[0][1].reason_code})
            continue
        if len({(r.width_mm, r.depth_mm) for _s, r in good}) != 1:
            missing.append({"item": name, "reason": "finish_sheets_disagree_on_the_room_size"})
            continue
        sheet, record = good[0]
        area = float(record.rectangle_area_m2)
        figured = (*record.width_dimension_ids, *record.depth_dimension_ids)
        entity = stable_contract_id("chain_room", {"source": digest, "page": general_page_no,
                                                   "ring": [round(v, 2) for v in ring_box]}, digest_chars=32)
        where = tuple(ring_box)
        common = dict(page=general_page_no, where=where, location=name, figured=figured,
                      width_mm=record.width_mm, depth_mm=record.depth_mm, finish_sheet_page=str(sheet + 1),
                      chain_record_id=record.record_id, outline_area_m2=record.outline_area_m2)
        if name in covered:
            # A previously issued floor does not grant a ceiling area. Recover
            # only an independent figured RCP extent, and only if no existing
            # ceiling owns or could own the same native plan footprint.
            if name in ceiling_covered or not _existing_family_scope_clear(
                    existing_rows, "ceiling_lining", digest, general_page_no, ring_box):
                continue
            x0, y0, x1, y1 = ring_box
            hit = match_room(ceilings, target_page_no=general_page_no,
                             room_polygon_pdf_pts=((x0,y0),(x1,y0),(x1,y1),(x0,y1)))
            if (hit is None or not hit.extent.dimension_ids
                    or (allowed_support_pages is not None
                        and hit.rcp_page_no - 1 not in allowed_support_pages)):
                missing.append({"item": f"{name}: ceiling",
                                "reason": "independent_figured_rcp_extent_unavailable"})
                continue
            region = hit.extent.region
            import math
            value = float(hit.extent.figured_area_m2)
            if (not region.material_code or not hit.material_description
                    or not region.ceiling_height_mm
                    or not math.isfinite(value) or value <= 0
                    or not math.isclose(value, area, abs_tol=0.0001, rel_tol=0)):
                missing.append({"item": f"{name}: ceiling",
                                "reason": "independent_rcp_metric_or_material_conflict"})
                continue
            issue("ceiling_lining", entity, value,
                  element=f"Ceiling lining area ({region.material_code})", section="Ceilings",
                  semantic=f"ceiling_lining:{entity}:{region.material_code}:{hit.material_description}",
                  canonical_ceiling_id=entity, finish_code=region.material_code,
                  finish_system=hit.material_description, semantic_finish=hit.material_description,
                  ceiling_height_mm=region.ceiling_height_mm, rcp_page_no=str(hit.rcp_page_no),
                  **{**common, "figured": tuple(hit.extent.dimension_ids),
                     "measurement_basis": "independent registered figured RCP extent"})
            continue
        issue("floor_area", entity, area, element="Floor area", section="Floors",
              semantic=f"floor_area:{entity}", **common)
        x0, y0, x1, y1 = ring_box
        ceiling = assign_ceiling_to_footprint(ceilings, target_page_no=general_page_no,
                                              room_polygon_pdf_pts=((x0, y0), (x1, y0), (x1, y1), (x0, y1)),
                                              footprint_area_m2=area)
        if name in ceiling_covered or not _existing_family_scope_clear(
                existing_rows, "ceiling_lining", digest, general_page_no, ring_box):
            missing.append({"item": f"{name}: ceiling", "reason": "existing_ceiling_owner_preserved"})
        elif ceiling.status == STATUS_RESOLVED and len(ceiling.parts) == 1:
            part = ceiling.parts[0]
            issue("ceiling_lining", entity, area, element=f"Ceiling lining area ({part.material_code})",
                  section="Ceilings",
                  semantic=f"ceiling_lining:{entity}:{part.material_code}:{part.material_description}",
                  canonical_ceiling_id=entity, finish_code=part.material_code,
                  finish_system=part.material_description,
                  semantic_finish=part.material_description, ceiling_height_mm=part.ceiling_height_mm,
                  rcp_page_no=str(ceiling.rcp_page_no), **common)
        else:
            missing.append({"item": f"{name}: ceiling", "reason": ceiling.reason})
        if name in finish_covered or not _existing_family_scope_clear(
                existing_rows, "floor_finish_area", digest, general_page_no, ring_box):
            missing.append({"item": f"{name}: floor finish", "reason": "existing_finish_owner_preserved"})
            continue
        dx, dy = record.sheet_translation_pt
        inside = {(code, definition.record_id): (definition, occurrence)
                  for code, (cx, cy), definition, occurrence in finish_codes.get(sheet, ())
                  if x0 + dx <= cx <= x1 + dx and y0 + dy <= cy <= y1 + dy}
        if len({code for code, _d in inside}) == 1:
            (code, _rid), (definition, occurrence) = next(iter(sorted(inside.items())))
            issue("floor_finish_area", entity, area, element=f"Floor finish area ({code})", section="Floor finishes",
                  semantic=f"floor_finish_area:{entity}:{code}:{definition.semantic_finish}",
                  canonical_floor_id=entity, finish_code=code, semantic_finish=definition.semantic_finish,
                  finish_system=definition.semantic_finish, finish_description=definition.description,
                  finish_definition_record_id=definition.record_id, finish_occurrence_record_id=occurrence.record_id,
                  finish_occurrence_bbox_pdf_pts=list(occurrence.bbox_pdf_pts), **common)
        else:
            missing.append({"item": f"{name}: floor finish",
                            "reason": "no_floor_finish_code_inside_the_room" if not inside
                            else "several_floor_finish_codes_inside_the_room"})
    if not registered_ceiling_only:
        _issue_wall_faces(wall_evidence, general_page_no, walled, issue, missing,
                          entity_of=lambda box: stable_contract_id("chain_room", {
                              "source": digest, "page": general_page_no, "ring": [round(v, 2) for v in box]},
                              digest_chars=32))
    if registered_ceiling_only and include_orthogonal_wall_review:
        # Do not introduce a second billable wall/finish quantity into the app.
        # These independently sealed physical references are separate from
        # existing partition length, wall lining and finish quantities.
        records, sheet_of, doors, faces = wall_evidence
        from collections import Counter
        physical_roster = Counter(tuple(r.general_ring_bbox) for r in records)
        own = tuple(f for f in faces if f.perimeter_basis in ("orthogonal_native_ring", "figured_rectangle")
                    and physical_roster[tuple(f.general_ring_bbox)]==1
                    and (_owned_floor_matches(existing_rows,digest,general_page_no,
                                              f.room_name,f.general_ring_bbox)
                         or (independent_wall_scope
                             and isinstance(f.height_source_receipt, Mapping)
                             and f.height_source_receipt.get("source_sha256")==digest))
                    and _existing_family_scope_clear(existing_rows,"wall_net_area",
                                                     digest,general_page_no,f.general_ring_bbox)
                    and _existing_family_scope_clear(existing_rows,"wall_gross_area",
                                                     digest,general_page_no,f.general_ring_bbox))
        _issue_wall_faces((records,sheet_of,doors,own),general_page_no,walled,issue,missing,
                          physical_reference_only=True,
                          entity_of=lambda box: stable_contract_id("chain_room", {
                              "source":digest,"page":general_page_no,
                              "ring":[round(v,2) for v in box]},digest_chars=32))
    if not quantities:
        return ChainRoomPublication("abstained", "every_measured_room_is_already_published",
                                    not_published=tuple(missing), sheets=sheets)
    sealed = seal_source_closed_run(tuple(quantities), project_id=project_id, traces_by_quantity_id=traces)
    by_run: dict[str, list] = {}
    for quantity in quantities:
        by_run.setdefault(RUN_NAMES[quantity.family], []).append(quantity)
    family_runs = tuple((name, seal_source_closed_run(tuple(own), project_id=project_id, traces_by_quantity_id=traces))
                        for name, own in sorted(by_run.items()))
    rows = tuple(quantities_to_takeoff_output_rows(tuple(quantities), traces_by_quantity_id=traces,
                                                   authorities_by_quantity_id=authorities))
    checked = verify_sealed_customer_output(sealed, rows)
    if set(checked.verified_quantity_ids) != {q.quantity_id for q in quantities} or len(rows) != len(quantities):
        raise RuntimeError("sealed quantities and customer rows do not match one to one")
    return ChainRoomPublication("published", "owner_chain_room_method", tuple(quantities), family_runs, rows,
                                tuple(missing), sheets)


def project_scoped_registered_chain_ceilings(source_path, *, source_sha256, source_scope,
                                            selected_page_indices, project_id, workspace_id,
                                            existing_rows, wall_review_sink=None):
    """Application connection to the same independent figured RCP issuer.

    Only selected, positively classified original support sheets may issue
    this supplemental family. Do not run the older floor-derived ceiling
    branch or mint another floor or wall quantity from this adapter.
    """
    from pathlib import Path
    from pb_source_floor_plan_page_scope import SourceFloorPlanPageScope, NOT_FLOOR_PLAN
    from pb_customer_output_verification import verify_sealed_customer_output

    if not isinstance(source_scope, SourceFloorPlanPageScope) or (not existing_rows and wall_review_sink is None):
        return ()
    if tuple(selected_page_indices) != source_scope.selected_page_indices:
        return ()
    packet = source_scope.build_source_set_admission_packet()
    floors = tuple(packet.floor_plan_pages)
    # The scope's existing plan-like support census also recognizes
    # finishes-and-partitions sheets with a legend/schedule, even when the
    # narrower viewport-role classifier leaves the sheet as other_drawing.
    # Do not treat title/role alone as a dimension or room authority.
    finish_support = tuple(sorted(set(packet.floor_finish_plan_pages) | {
        d.page_index for d in source_scope.decisions
        if d.page_index in source_scope.room_area_support_page_indices
        and d.classification==NOT_FLOOR_PLAN
        and ("finish" in str(d.title or "").casefold() or "partition" in str(d.title or "").casefold())
        and not ((set(d.view_types)|set(d.viewport_types)) -
                 {"floor_finish_plan","setting_out_plan","partition_plan","legend","schedule"})
    }))
    support = tuple(sorted(set(finish_support) | set(packet.rcp_pages)))
    if (len(floors) != 1 or not finish_support or not packet.rcp_pages
            or not set((*floors, *support)).issubset(selected_page_indices)):
        return ()
    plan = next((d for d in source_scope.decisions if d.page_index == floors[0]), None)
    if plan is None or (set(plan.view_types) | set(plan.viewport_types)) - {"floor_plan", "legend"}:
        return ()
    page, _ = _general_page(existing_rows)
    payload = Path(source_path).read_bytes()
    if hashlib.sha256(payload).hexdigest() != source_sha256:
        return ()
    # Door schedules and height evidence may be on support sheets. The
    # internal wall reference path is allowed only for a complete selection.
    import fitz
    with fitz.open(stream=payload,filetype="pdf") as doc:
        full_selection = set(selected_page_indices)==set(range(len(doc)))
    independent_wall_scope = wall_review_sink is not None and full_selection
    if page != floors[0] + 1 and not independent_wall_scope:
        return ()
    result = publish_chain_rooms(payload, project_id=project_id, workspace_id=workspace_id,
        existing_rows=existing_rows, registered_ceiling_only=True, allowed_support_pages=support,
        include_orthogonal_wall_review=independent_wall_scope,
        registered_wall_plan_page=floors[0]+1 if independent_wall_scope else None,
        admitted_finish_support_pages=finish_support)
    if result.status != "published":
        return ()
    runs = dict(result.family_runs)
    if len(runs)!=len(result.family_runs) or set(runs)-{"ceiling_area","wall_net_area","wall_gross_area"}:
        raise ValueError("registered chain surface family conflict")
    output = {}
    verified_ids = set()
    for key,family in (("ceiling_area","ceiling_lining"),("wall_net_area","wall_net_area"),
                       ("wall_gross_area","wall_gross_area")):
        rows = tuple(r for r in result.customer_rows if r.get("quantity_family")==family)
        quantities = tuple(q for q in result.quantities if q.family==family)
        if key not in runs:
            if rows or quantities:
                raise ValueError("registered chain surface seal missing")
            continue
        run = runs[key]
        checked = verify_sealed_customer_output(run,rows)
        ids = {q.quantity_id for q in quantities}
        if (set(run.source_sha256s)!={source_sha256} or set(checked.verified_quantity_ids)!=ids
                or checked.customer_row_count!=len(quantities) or verified_ids & ids):
            raise ValueError("registered chain surface projection scope mismatch")
        if family=="ceiling_lining":
            if any(q.metadata.get("measurement_basis")!="independent registered figured RCP extent"
                   for q in quantities):
                raise ValueError("registered chain ceiling is not independently measured")
        else:
            if (wall_review_sink is None or not full_selection
                    or any(q.metadata.get("perimeter_basis") not in ("orthogonal_native_ring", "figured_rectangle")
                           or q.metadata.get("commercial_finish_permission") is not False
                           or q.metadata.get("inclusion_status")!="EXCLUSION" for q in quantities)
                    or any(r.get("inclusion_status")!="EXCLUSION"
                           or r.get("row_role")!="reference_only" for r in rows)):
                raise ValueError("registered chain wall is not a physical reference")
        verified_ids.update(ids)
        output[family]=rows
    if verified_ids!={q.quantity_id for q in result.quantities} or sum(map(len,output.values()))!=len(result.customer_rows):
        raise ValueError("registered chain surface inventory incomplete")
    if wall_review_sink is not None:
        wall_review_sink.extend((*output.get("wall_net_area",()), *output.get("wall_gross_area",())))
    return output.get("ceiling_lining",())


__all__ = ["ChainRoomPublication", "publish_chain_rooms", "project_scoped_registered_chain_ceilings"]
