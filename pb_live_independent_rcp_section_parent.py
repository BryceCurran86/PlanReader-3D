"""Independent original-RCP section parent recovery for source-owned grouped rooms.

The architectural room supplies only physical identity and correspondence.
Neither its measured floor area nor a title-block ratio supplies ceiling
extent or metric. The RCP must own the closed boundary, scale bar, native
material definitions and independent section boundaries on its own viewport.
This is a deliberately narrow additive path; unresolved voids and near-match
registrations are not recovered.
"""
from __future__ import annotations

import hashlib
import math
from collections import Counter
from types import MappingProxyType

from shapely.geometry import Polygon, box
from shapely.ops import unary_union

from pb_geometry_takeoff_model import AuthorityStatus, MeasurementAuthorityType
from pb_migration_contracts import EvidenceResolutionStatus as Status, QuantityEvidence, stable_contract_id
from pb_source_closed_run_export import SourceClosedRunConflictError


# Native region coordinates are serialized at 0.001 PDF points; this is only
# representation noise, not the much larger architectural drafting offset.
_COORD_EPS = 0.003


def grouped_rcp_parent_candidates(claim):
    from pb_cross_view_ceiling_quantity_authority import _ceiling_id
    rooms = tuple(getattr(claim, "canonical_rooms", ()))
    counts = Counter(r.canonical_room_id for r in rooms)
    physical_counts = Counter((getattr(r,"document_id",None),getattr(r,"physical_room_id",None)) for r in rooms)
    face_counts = Counter((getattr(r,"document_id",None),getattr(r,"source_room_face_record_id",None)) for r in rooms)
    existing = tuple(getattr(claim, "canonical_ceilings", ()))
    quantities = tuple(getattr(claim, "ceiling_lining_quantity_evidence", ()))
    for room in rooms:
        labels = tuple(getattr(room, "section_labels", ()))
        evidence = tuple(getattr(room, "section_label_evidence_ids", ()))
        if (len(set(labels)) < 2 or not evidence
                or counts[room.canonical_room_id] != 1
                or not room.physical_room_id
                or physical_counts[(room.document_id,room.physical_room_id)] != 1
                or face_counts[(room.document_id,room.source_room_face_record_id)] != 1
                or room.geometry_complete is not True
                or room.wall_relationships_complete is not True
                or not room.viewport_id or not room.source_room_face_record_id
                or getattr(room, "interior_hole_rings_pdf_pts", ())):
            continue
        surface_id = _ceiling_id(room)
        if any(c.room_entity_id == room.canonical_room_id
               or c.canonical_ceiling_id == surface_id for c in existing):
            continue
        owner_ids = {surface_id, room.canonical_room_id, room.physical_room_id}
        if any(owner_ids.intersection(q.input_entity_ids)
               or any(q.metadata.get(k) in owner_ids for k in
                      ("canonical_ceiling_id","parent_surface_id","physical_room_id","canonical_room_id"))
               for q in quantities):
            continue
        yield room


def _same_native_region(mapped, region):
    """Match the entire region, never its bounding rectangle or a clipped part."""
    if getattr(region, "hole_rings_pdf_pts", ()):
        return False
    shape = Polygon(region.ring_pdf_pts)
    if not mapped.is_valid or not shape.is_valid or min(mapped.area, shape.area) <= 0:
        return False
    if mapped.equals(shape):
        return True
    return (mapped.hausdorff_distance(shape) <= _COORD_EPS
            and mapped.symmetric_difference(shape).area
                <= _COORD_EPS * (mapped.length + shape.length))


def _grouped_rcp_feature_review(words, shape):
    """A sectional area is not proof of an uninterrupted feature ceiling."""
    from pb_live_ceiling_feature_source_review import _native_feature_labels
    mentions=tuple({"label":text,"bounds_pdf_pts":tuple(glyph.bounds)}
                   for _,_,glyph,text in _native_feature_labels(words,shape))
    if mentions:
        return {"reason":"grouped_rcp_native_feature_composition_unresolved",
                "feature_mentions":mentions,"measurement_authorized":False,
                "commercial_publishable":False}
    return None


def _exact_native_wall_support(region, drawings):
    """Re-prove every RCP boundary edge from visible original solid wall bodies."""
    from pb_source_rcp_closed_ceiling_region_producer import _wall_bodies
    from pb_source_fixture_layer_scope import explicit_equipment_layer

    shape = Polygon(region.ring_pdf_pts)
    if not shape.is_valid or shape.area <= 0 or not region.edge_source_ids:
        return ()
    bodies = dict(_wall_bodies(drawings))
    ids = tuple(region.edge_source_ids)
    if len(set(ids)) != len(ids):
        return ()
    support = []
    for native_id in ids:
        if (type(native_id) is not str or not native_id.startswith("drawing:")
                or not native_id[8:].isascii() or not native_id[8:].isdecimal()):
            return ()
        index = int(native_id[8:])
        if index not in bodies:
            return ()
        row = drawings[index]
        if (row.get("fill_opacity") != 1 or row.get("scissor") is not None
                or explicit_equipment_layer(row)):
            return ()
        body = box(*bodies[index])
        # A source body cannot fill the alleged clear ceiling surface.
        if body.intersection(shape).area > _COORD_EPS * body.length:
            return ()
        support.append(body.boundary)
    covered = unary_union(support).buffer(_COORD_EPS)
    return ids if shape.boundary.difference(covered).length <= 1e-8 else ()


def _unique_rcp_view(source, revision, page, native_shape):
    from pb_viewport_segmentation import (
        segment_page_viewports, is_segment_page_viewports_product,
        validate_non_overlapping_viewports,
    )
    from pb_section_material_session import resolve_section_rcp_viewport

    options = dict(page_number=page.number+1)
    views = tuple(segment_page_viewports(page, **options))
    connected = tuple(segment_page_viewports(page, **options,
        source_connected_table_cell_shadow=True,
        source_native_multipath_semantic_frame_shadow=True,
        source_connected_text_cell_plan_frame_shadow=True))
    matches = {}
    for inventory in (views, connected):
        if (not inventory or not all(is_segment_page_viewports_product(v) for v in inventory)
                or not validate_non_overlapping_viewports(inventory)):
            continue
        for view in inventory:
            if view.view_type != "reflected_ceiling_plan" or view.bounding_box is None:
                continue
            bounds, use_connected = resolve_section_rcp_viewport(
                source, revision_id=revision, page_id=str(page.number+1),
                viewport_id=view.view_id)
            if bounds is not None and box(*bounds).covers(native_shape):
                matches[view.view_id] = use_connected
    return next(iter(matches.items())) if len(matches)==1 else None


def _rcp_page_source(*, original, claim, room, page_id, payload):
    """Keep geometry ownership and independent semantic snapshot ownership distinct.

    The live collector can decode RCP support sheets in a second producer.
    That producer may own a different snapshot of the SAME original revision.
    Never relabel its scale, section marks or quantity trace with the floor
    snapshot, and never accept a foreign document or failed page.
    """
    from pb_cross_view_ceiling_finish_authority import _source_bytes
    from pb_source_visibility_authority import SourceVisibilityProducer

    def eligible(candidate):
        if type(candidate) is not SourceVisibilityProducer:
            return None
        published = candidate.published_snapshot_for_revision(room.revision_id)
        if (published is None
                or (published.revision.document_id, published.revision.revision_id,
                    published.revision.source_sha256) !=
                   (room.document_id, room.revision_id, room.source_sha256)
                or page_id not in {str(p) for p in published.coverage.decoded_pages}
                or page_id in {str(p) for p in published.coverage.failed_pages}
                or candidate._producer.current_revision_id(room.document_id) != room.revision_id
                or _source_bytes(candidate, room.revision_id) != payload):
            return None
        return published.snapshot.snapshot_id

    # Retain the original room's producer when it independently covers the
    # target RCP. Otherwise require exactly one retained support producer.
    snapshot = eligible(original)
    if snapshot is not None:
        return original, snapshot
    candidates = []
    seen = {id(original)}
    for candidate in (getattr(claim, "section_source_runtime", None),
                      getattr(claim, "section_geometry_source_runtime", None)):
        if id(candidate) in seen:
            continue
        seen.add(id(candidate))
        snapshot = eligible(candidate)
        if snapshot is not None:
            candidates.append((candidate, snapshot))
    return candidates[0] if len(candidates) == 1 else None


def seal_independent_rcp_sections(*, source, claim, rcp_room_id, workspace_id,
                                  project_id, material_session, feature_review_sink=None):
    """Seal independently measured RCP sections through the existing issuer."""
    import fitz
    from pb_cross_view_ceiling_finish_authority import _source_bytes
    from pb_cross_view_ceiling_quantity_authority import _ceiling_id
    from pb_live_section_discovery import discover_native_section_ownership
    from pb_physical_scale_authority import PhysicalScaleProducer, PhysicalScaleSelector
    from pb_quantity_takeoff_adapter import CommercialTakeoffSourceTrace
    from pb_section_source_closed_export import seal_authenticated_section_finishes
    from pb_source_rcp_ceiling_correspondence_registrar import rcp_set_evidence, _to_rcp
    from pb_source_rcp_closed_ceiling_region_producer import to_display_space
    from pb_source_visibility_authority import SourceVisibilityProducer

    if type(source) is not SourceVisibilityProducer:
        raise SourceClosedRunConflictError("independent RCP requires original source producer")
    matches = [r for r in grouped_rcp_parent_candidates(claim)
               if r.canonical_room_id == rcp_room_id]
    if len(matches) != 1:
        raise SourceClosedRunConflictError("independent grouped RCP room ownership unavailable")
    room = matches[0]
    source_shape = Polygon(room.polygon_pdf_pts)
    if not source_shape.is_valid or source_shape.area <= 0:
        raise SourceClosedRunConflictError("invalid source physical parent")
    for other in claim.canonical_rooms:
        if (other is not room and (other.source_sha256, other.revision_id,
                other.page_id, other.viewport_id) ==
                (room.source_sha256, room.revision_id, room.page_id, room.viewport_id)
                and source_shape.intersection(Polygon(other.polygon_pdf_pts)).area > 0):
            raise SourceClosedRunConflictError("competing physical parent on source plan")
    published = source.published_snapshot_for_revision(room.revision_id)
    payload = _source_bytes(source, room.revision_id)
    if (published is None or type(payload) is not bytes
            or hashlib.sha256(payload).hexdigest() != room.source_sha256
            or published.snapshot.snapshot_id != room.snapshot_id
            or published.revision.document_id != room.document_id
            or published.revision.source_sha256 != room.source_sha256
            or published.revision.revision_id != room.revision_id
            or str(room.page_id) not in {str(p) for p in published.coverage.decoded_pages}
            or str(room.page_id) in {str(p) for p in published.coverage.failed_pages}
            or source._producer.current_revision_id(room.document_id) != room.revision_id):
        raise SourceClosedRunConflictError("independent RCP original lineage unavailable")

    evidence = rcp_set_evidence(payload)
    if evidence.source_sha256 != room.source_sha256:
        raise SourceClosedRunConflictError("independent RCP source digest mismatch")
    registrations = evidence.registered.get(int(room.page_id), ())
    if len(registrations) != 1:
        raise SourceClosedRunConflictError("independent RCP registration ambiguous")
    registration = registrations[0]
    page_id = str(registration.rcp_page_no)
    if page_id == str(room.page_id):
        raise SourceClosedRunConflictError("independent RCP cannot reuse the floor page")
    rcp_owner = _rcp_page_source(original=source, claim=claim, room=room,
                                 page_id=page_id, payload=payload)
    if rcp_owner is None:
        raise SourceClosedRunConflictError("independent RCP page not owned by retained source")
    source, rcp_snapshot = rcp_owner
    mapped = _to_rcp(registration, room.polygon_pdf_pts)
    regions = [r for r in registration.regions if _same_native_region(mapped,r)]
    if len(regions) != 1 or not regions[0].marks:
        raise SourceClosedRunConflictError("independent closed RCP parent not uniquely established")
    region = regions[0]
    with fitz.open(stream=payload,filetype="pdf") as document:
        page = document[int(page_id)-1]
        _, drawings = to_display_space(page.get_text("words"),page.get_drawings(),page.rotation_matrix)
        support = _exact_native_wall_support(region,drawings)
        if not support:
            raise SourceClosedRunConflictError("independent RCP original boundary incomplete")
        inv = page.derotation_matrix
        native_ring = tuple(tuple(fitz.Point(x,y)*inv) for x,y in region.ring_pdf_pts)
        native_shape = Polygon(native_ring)
        if not native_shape.is_valid or native_shape.area <= 0:
            raise SourceClosedRunConflictError("independent RCP native parent invalid")
        feature_review = _grouped_rcp_feature_review(page.get_text("words"),native_shape)
        if feature_review is not None:
            if feature_review_sink is not None:
                feature_review_sink.append(feature_review)
            raise SourceClosedRunConflictError(feature_review["reason"])
        view = _unique_rcp_view(source,room.revision_id,page,native_shape)
    if view is None:
        raise SourceClosedRunConflictError("independent RCP native viewport unavailable")
    viewport, connected = view
    selector = PhysicalScaleSelector(
        document_id=room.document_id, revision_id=room.revision_id,
        source_sha256=room.source_sha256, snapshot_id=rcp_snapshot,
        page_id=page_id, viewport_id=viewport)
    scales = PhysicalScaleProducer.from_source_visibility_producer(source)
    result = scales.publish_scope(selector)
    scale = result.evidence
    if (result.status is not Status.CORROBORATED or scale is None
            or scale.selector != selector or scale.source_kind != "native_graphic_scale_bar"
            or not scale.source_text_observation_ids or not scale.source_segment_observation_ids
            or scales.authority().resolve(selector).evidence != scale
            or not math.isfinite(scale.mm_per_point) or scale.mm_per_point <= 0):
        raise SourceClosedRunConflictError("independent RCP metric scale unavailable")
    value = round(native_shape.area*(scale.mm_per_point/1000)**2,6)
    if not math.isfinite(value) or value <= 0:
        raise SourceClosedRunConflictError("independent RCP metric invalid")
    receipt_id = stable_contract_id("independent_rcp_grouped_parent",{
        "source_sha256":room.source_sha256,"snapshot":rcp_snapshot,
        "geometry_snapshot":room.snapshot_id,
        "room":room.physical_room_id,"face":room.source_room_face_record_id,
        "page":page_id,"viewport":viewport,"native_ring":native_ring,
        "native_boundary_paths":support,"scale":scale.record_id},digest_chars=32)
    ceiling_id = _ceiling_id(room)
    evidence_ids = (receipt_id, room.source_room_face_record_id, scale.record_id)
    parent = QuantityEvidence(
        quantity_id=stable_contract_id("qty_independent_rcp_parent",{
            "surface":ceiling_id,"receipt":receipt_id,"area":value},digest_chars=32),
        family="ceiling_area",semantic_key="ceiling_area:"+ceiling_id,
        value=value,unit="m2",input_entity_ids=(ceiling_id,),
        formula="original_rcp_polygon_area * original_rcp_mm_per_point^2 / 1000000",
        formula_version="independent_rcp_grouped_parent_v1",
        evidence_ids=evidence_ids,authority=MeasurementAuthorityType.PDF_SCALED.value,
        status=AuthorityStatus.FIRM.value,confidence=1.0,
        metadata=MappingProxyType({
            "document_id":room.document_id,"source_sha256":room.source_sha256,
            "revision_id":room.revision_id,"snapshot_id":rcp_snapshot,
            "geometry_snapshot_id":room.snapshot_id,
            "page_id":page_id,"viewport_id":viewport,
            "resolved_scale_id":scale.record_id,"scale_status":"resolved","scale_conflicts":(),
            "physical_room_id":room.physical_room_id,
            "source_room_face_record_id":room.source_room_face_record_id,
            "independent_rcp_parent_receipt_id":receipt_id}))
    trace = CommercialTakeoffSourceTrace(
        workspace_id=workspace_id,project_id=project_id,document_id=room.document_id,
        source_sha256=room.source_sha256,source_page=page_id,viewport_id=viewport,
        revision_id=room.revision_id,current_revision_id=room.revision_id,
        evidence_ids=evidence_ids,canonical_entity_ids=(ceiling_id,),
        source_bbox=tuple(native_shape.bounds),
        metadata={"snapshot_id":rcp_snapshot,"family":"ceiling_area"})
    producer = material_session.producer_for(source,room.revision_id,rcp_snapshot,
        **({"rcp_page_id":page_id} if connected else {}))
    ownership = discover_native_section_ownership(source=source,
        revision_id=room.revision_id,snapshot_id=rcp_snapshot,
        page_id=page_id,viewport_id=viewport,physical_room_id=room.physical_room_id,
        parent_ring=native_ring,material_producer=producer,family="ceiling")
    return seal_authenticated_section_finishes(source=source,parent=parent,parent_trace=trace,
        parent_ring=native_ring,ownership=ownership,parent_metric_receipt_id=scale.record_id,
        existing_finish_quantities=claim.ceiling_lining_quantity_evidence,
        material_producer=producer)
