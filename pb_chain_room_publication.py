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
RUN_NAMES = {"floor_area": "floor_area", "ceiling_lining": "ceiling_area", "floor_finish_area": "floor_finish_area"}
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


def publish_chain_rooms(source_bytes: bytes, *, project_id: str, workspace_id: int,
                        existing_rows: Sequence[Mapping[str, Any]]) -> ChainRoomPublication:
    from pb_customer_output_verification import verify_sealed_customer_output
    from pb_labelled_chain_room_dimension_shadow import measure_registered_sheet
    from pb_quantity_takeoff_adapter import (
        CommercialMeasurementAuthority, CommercialTakeoffSourceTrace, quantities_to_takeoff_output_rows,
    )
    from pb_source_closed_run_export import seal_source_closed_run
    from pb_source_rcp_ceiling_correspondence_registrar import (
        STATUS_RESOLVED, assign_ceiling_to_footprint, rcp_set_evidence,
    )

    digest = hashlib.sha256(source_bytes).hexdigest()
    general_page_no, covered = _general_page(existing_rows)
    if general_page_no is None:
        return ChainRoomPublication("abstained", "run_has_no_single_floor_plan_page")
    general = general_page_no - 1
    sheets = _finish_sheet_pages(source_bytes, digest, general)
    measured: dict[tuple, list] = {}
    for sheet in sheets:
        for record in measure_registered_sheet(source_bytes, source_sha256=digest, general_page_index=general,
                                               sheet_page_index=sheet):
            measured.setdefault((record.room_name, record.general_ring_bbox), []).append((sheet, record))
    if not measured:
        return ChainRoomPublication("abstained", "no_finish_sheet_room_measures", sheets=sheets)
    measured = {key: readings for key, readings in measured.items() if key[0] not in covered}
    if not measured:
        return ChainRoomPublication("abstained", "every_measured_room_is_already_published", sheets=sheets)

    document_id = f"live-source:{digest[:32]}"
    revision_id = stable_contract_id("source_revision", {"document_id": document_id, "source_sha256": digest},
                                     digest_chars=32)
    quantities, traces, authorities, missing = [], {}, {}, []
    ceilings = rcp_set_evidence(source_bytes)
    finish_codes = {sheet: _floor_finish_codes(source_bytes, digest, sheet) for sheet in sheets}

    def issue(family, entity, value, *, page, where, element, location, section, semantic, figured, **meta):
        evidence = tuple(sorted(set(figured)))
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
        authorities[qid] = CommercialMeasurementAuthority(method="figured_dimension", figured_dimension_ids=evidence)

    for (name, ring_box), readings in sorted(measured.items()):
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
        issue("floor_area", entity, area, element="Floor area", section="Floors",
              semantic=f"floor_area:{entity}", **common)
        x0, y0, x1, y1 = ring_box
        ceiling = assign_ceiling_to_footprint(ceilings, target_page_no=general_page_no,
                                              room_polygon_pdf_pts=((x0, y0), (x1, y0), (x1, y1), (x0, y1)),
                                              footprint_area_m2=area)
        if ceiling.status == STATUS_RESOLVED and len(ceiling.parts) == 1:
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


__all__ = ["ChainRoomPublication", "publish_chain_rooms"]
