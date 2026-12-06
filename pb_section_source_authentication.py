"""Source-backed same-view section material binding.

This adapter independently rereads original PDF bytes and material producer
output. It does not turn an unproven parent or metric plane into authority.
"""
from __future__ import annotations

import hashlib

from shapely.geometry import Polygon, box

from pb_authenticated_section_metric import SectionMetric
from pb_commercial_section_quantity import SectionFinishBinding
from pb_migration_contracts import EvidenceResolutionStatus as Status
from pb_source_material_semantic_authority import (
    SourceMaterialSemanticProducer, SourceMaterialDefinitionSelector,
)
from pb_source_visibility_authority import SourceVisibilityProducer
from pb_source_room_trace_acceptance_runtime import authenticate_marked_section_boundaries


def authenticate_section_finish_bindings(*, source, parent, parent_ring,
                                         ownership, interior_holes=(), material_producer=None):
    """Recompute explicit native boundaries and bind unique original marks.

    Parent geometry and metric authority must independently be established by
    the canonical producer. No unlayered shadow candidate is accepted here.
    A partial or disputed material inventory cannot issue section bindings.
    """
    if type(source) is not SourceVisibilityProducer:
        raise TypeError("original source producer required")
    from pb_cross_view_ceiling_finish_authority import (
        _source_bytes, _rcp_viewports, _definition_is_ceiling_finish,
    )
    from pb_cross_view_floor_finish_authority import (
        _definition_is_floor_finish, _floor_finish_viewports,
    )
    import fitz

    if not ownership.get("sections"):
        return ()
    meta = parent.metadata
    revision = meta["revision_id"]
    digest = meta["source_sha256"]
    snapshot = meta["snapshot_id"]
    page_id = meta["page_id"]
    viewport = meta["viewport_id"]
    published = source.published_snapshot_for_revision(revision)
    payload = _source_bytes(source, revision)
    if (published is None or type(payload) is not bytes
            or hashlib.sha256(payload).hexdigest() != digest
            or published.snapshot.snapshot_id != snapshot
            or published.revision.revision_id != revision
            or published.revision.source_sha256 != digest):
        raise ValueError("original section source lineage mismatch")
    if parent.family not in ("floor_area", "ceiling_area"):
        raise ValueError("unsupported parent family")
    role = "floor" if parent.family == "floor_area" else "ceiling"
    family = "floor_finish_area" if role == "floor" else "ceiling_lining"
    if (type(page_id) is not str or not page_id.isascii()
            or not page_id.isdecimal() or page_id.startswith("0")
            or int(page_id) not in {int(p) for p in published.coverage.decoded_pages}):
        raise ValueError("invalid source page")
    viewports = (_rcp_viewports if role == "ceiling" else _floor_finish_viewports)(
        source, revision_id=revision)
    viewport_bbox = viewports.get((page_id, viewport))
    shape = Polygon(parent_ring, holes=interior_holes)
    if viewport_bbox is None or not shape.is_valid or not box(*viewport_bbox).covers(shape):
        raise ValueError("parent outside authenticated finish viewport")
    with fitz.open(stream=payload,filetype="pdf") as doc:
        if int(page_id) > doc.page_count:
            raise ValueError("source page outside original document")
        page = doc[int(page_id)-1]
        # Verify every section label against the actual native word boxes.
        words = page.get_text("words")
        seen = set()
        for row in ownership["sections"]:
            section_id = row["section_id"]
            if type(section_id) is not str or not section_id or section_id in seen:
                raise ValueError("duplicate or invalid source section identity")
            seen.add(section_id)
            glyph = box(*row["label_bounds_pdf_pts"])
            if glyph.is_empty or glyph.area <= 0 or not shape.contains(glyph):
                raise ValueError("section label outside canonical parent")
            contained = [w for w in words if glyph.covers(box(*w[:4]))]
            text = " ".join(str(w[4]) for w in contained).upper().split()
            if not text or text != str(row["label"]).upper().split():
                raise ValueError("section label is not original source text")
        sections = authenticate_marked_section_boundaries(
            page.get_drawings(), ownership, parent_ring,
            family=role, interior_holes=interior_holes)
    if not sections:
        return ()
    producer = material_producer
    if producer is None:
        producer = SourceMaterialSemanticProducer.from_source_visibility_producer(source)
    elif type(producer) is not SourceMaterialSemanticProducer or producer._source is not source:
        raise ValueError("original material producer required")
    authority = producer.publish(revision)
    results = producer.published_occurrence_results()
    candidates = []
    for result in results:
        scoped = [o for o in result.records
                  if o.page_id == page_id and o.viewport_id == viewport]
        if scoped and (result.status is not Status.CORROBORATED or not result.scope_complete):
            raise ValueError("section material scope incomplete")
        candidates.extend(scoped)
    out = []
    for section in sections:
        shape = Polygon(section.source_pdf_ring)
        intersecting = [o for o in candidates if shape.intersects(box(*o.bbox_pdf_pts))]
        if len(intersecting)!=1 or not shape.contains(box(*intersecting[0].bbox_pdf_pts)):
            continue
        occurrence = intersecting[0]
        if (occurrence.revision_id,occurrence.source_sha256,occurrence.snapshot_id)!=(
                revision,digest,snapshot):
            raise ValueError("section occurrence lineage mismatch")
        result = authority.resolve_definition(SourceMaterialDefinitionSelector(
            document_id=occurrence.document_id,revision_id=revision,
            source_sha256=digest,snapshot_id=snapshot,code=occurrence.code))
        definition = result.record
        if (result.status is not Status.CORROBORATED or definition is None
                or definition.record_id != occurrence.definition_record_id
                or definition.semantic_finish != occurrence.semantic_finish):
            continue
        role_gate = _definition_is_ceiling_finish if role == "ceiling" else _definition_is_floor_finish
        if not role_gate(definition):
            continue
        out.append(SectionFinishBinding(
            metric=SectionMetric(section.source_section_id,
                section.source_section_boundary_ids,section.source_pdf_ring),
            parent_quantity_id=parent.quantity_id,source_sha256=digest,
            revision_id=revision,snapshot_id=snapshot,page_id=page_id,
            viewport_id=viewport,family=family,occurrence_id=occurrence.record_id,
            observation_id=occurrence.source_evidence_id,
            definition_id=definition.record_id,finish_code=occurrence.code,
            semantic_finish=occurrence.semantic_finish))
    return tuple(out)
