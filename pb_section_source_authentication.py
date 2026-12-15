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


def _native_closed_polygon(drawing):
    """Read one actual native closed subpath; never close a stroke by proximity."""
    import math
    items = tuple(drawing.get("items") or ())
    try:
        if len(items) == 1 and items[0][0] == "re":
            r = items[0][1]
            points = [(r.x0,r.y0),(r.x1,r.y0),(r.x1,r.y1),(r.x0,r.y1)]
        elif len(items) >= 3 and all(i[0] == "l" for i in items):
            if any(tuple(a[2]) != tuple(b[1]) for a,b in zip(items,items[1:])):
                return None
            points = [tuple(i[1]) for i in items] + [tuple(items[-1][2])]
            if points[0] != points[-1] and drawing.get("closePath") is not True:
                return None
        else:
            return None
        if not all(math.isfinite(v) for pt in points for v in pt):
            return None
        polygon = Polygon(points)
        return polygon if polygon.is_valid and polygon.area > 0 else None
    except (TypeError, ValueError, AttributeError, IndexError):
        return None


def _recover_closed_material_regions(drawings, words, ownership, parent_ring, *,
                                     role, occurrences, interior_holes=()):
    """Require corroborating native outline AND visible finish paint.

    A polygonized stroke cycle alone is diagnostic, not a finish boundary.
    A unique original material occurrence is independently resolved by the
    caller; a separate coincident filled path must corroborate its outline.
    Reject competing geometry, shared marks and the whole parent extent.
    """
    import math
    from pb_source_room_trace_acceptance_runtime import recover_material_owned_section_candidates
    from pb_gpt1_figured_metric_plane_shadow import OriginalInternalSourceSection
    from pb_migration_contracts import stable_contract_id
    parent = Polygon(parent_ring, holes=interior_holes)
    if not parent.is_valid or parent.area <= 0:
        return ()
    strokes, fills = [], []
    for index, d in enumerate(drawings):
        if d.get("layer"):
            continue
        typ = str(d.get("type", ""))
        try:
            opacity = float(d.get("fill_opacity") or 0)
            paint = tuple(float(v) for v in d.get("fill") or ())
        except (ValueError, TypeError):
            continue
        # White label masks and black structural ink cannot corroborate a finish.
        # Support both separate fill ("f") and combined fill+stroke ("fs") paths.
        fill_ok = ("f" in typ and 0 < opacity <= 1 and bool(paint)
                   and all(math.isfinite(v) and 0 <= v <= 1 for v in paint)
                   and max(paint) > .15 and min(paint) < .95)
        if not fill_ok and "s" not in typ:
            continue
        poly = _native_closed_polygon(d)
        if poly is None or not parent.covers(poly) or poly.equals(parent):
            continue
        if fill_ok:
            fills.append((index,poly))
        if "s" in typ:
            strokes.append((index,poly))
    if not strokes or not fills:
        return ()
    # Preserve original indices, exclude unrelated stroke networks before recovery.
    supported = {i for i,p in strokes if sum(p.equals(f) for _,f in fills)==1}
    if not supported:
        return ()
    scoped = tuple(d if i in supported else {} for i,d in enumerate(drawings))
    output=[]
    for code in sorted({o.code for o in occurrences}):
        sections = recover_material_owned_section_candidates(scoped,ownership,parent_ring,
            family=role,native_words=words,finish_code=code,interior_holes=interior_holes)
        for section in sections:
            poly=Polygon(section.source_pdf_ring)
            marks=[o for o in occurrences if poly.intersects(box(*o.bbox_pdf_pts))]
            if not marks:
                continue
            if any(o.code!=code or not poly.contains(box(*o.bbox_pdf_pts)) for o in marks):
                continue
            def_ids={getattr(o,"definition_record_id",code) for o in marks}
            sem_finishes={getattr(o,"semantic_finish",code) for o in marks}
            if len(def_ids)!=1 or len(sem_finishes)!=1:
                continue
            primary=sorted(marks,key=lambda o:o.record_id)[0]
            outline=[i for i,p in strokes if p.equals(poly)]
            paint=[i for i,p in fills if p.equals(poly)]
            if len(outline)!=1 or len(paint)!=1:
                continue
            if any(p.intersection(poly).area>0 and not p.equals(poly) for _,p in (*strokes,*fills)):
                continue
            receipt=stable_contract_id("native_material_outline_paint", {
                "parent":ownership["physical_room_id"],"family":role,
                "stroke":outline[0],"fill":paint[0],"occurrence":primary.record_id,
                "polygon":section.source_pdf_ring})
            output.append(OriginalInternalSourceSection(section.source_section_id,
                (*section.source_section_boundary_ids,receipt),section.source_pdf_ring,
                section.source_section_mark_receipts))
    # The original polygonizer requires exactly one printed material glyph
    # per region. Repeated marks of the SAME finish are corroboration, not
    # separate surfaces. Recover only an explicit closed native path with
    # one coincident paint path; never infer a region from label positions.
    for index, poly in strokes:
        if any(poly.intersection(Polygon(s.source_pdf_ring)).area > 0 for s in output):
            continue
        marks = [o for o in occurrences if poly.intersects(box(*o.bbox_pdf_pts))]
        if len(marks) < 2 or any(not poly.contains(box(*o.bbox_pdf_pts)) for o in marks):
            continue
        if (len({o.record_id for o in marks}) != len(marks)
                or len({(o.code, getattr(o,"definition_record_id",o.code),
                         getattr(o,"semantic_finish",o.code)) for o in marks}) != 1):
            continue
        code = marks[0].code
        # Every native code glyph within the region must resolve to exactly
        # one retained occurrence and vice versa. Reject crossing glyphs.
        native = [w for w in words if len(w) >= 8
                  and str(w[4]).strip().upper() == str(code).strip().upper()
                  and poly.intersects(box(*w[:4]))]
        if (len(native) != len(marks)
                or len({tuple(w[5:8]) for w in native}) != len(native)
                or any(not poly.contains(box(*w[:4])) for w in native)):
            continue
        if any(sum(box(*w[:4]).equals_exact(box(*o.bbox_pdf_pts), .001)
                   for w in native) != 1 for o in marks):
            continue
        if any(sum(box(*w[:4]).equals_exact(box(*o.bbox_pdf_pts), .001)
                   for o in marks) != 1 for w in native):
            continue
        outlines = [i for i,p in strokes if p.equals(poly)]
        paints = [i for i,p in fills if p.equals(poly)]
        if len(outlines) != 1 or len(paints) != 1:
            continue
        if any(p.intersection(poly).area > 0 and not p.equals(poly)
               for _,p in (*strokes,*fills)):
            continue
        drawing = drawings[index]
        try:
            opacity = float(drawing.get("stroke_opacity") or 0)
            width = float(drawing.get("width") or 0)
            color = tuple(float(v) for v in drawing.get("color") or ())
        except (TypeError, ValueError):
            continue
        if (not 0 < opacity <= 1 or not math.isfinite(width) or width <= 0
                or not color or not all(math.isfinite(v) and 0 <= v <= 1 for v in color)
                or "".join(str(drawing.get("dashes") or "").split()) not in ("", "[]0")):
            continue
        ring = tuple(poly.exterior.coords)[:-1]
        addresses = tuple(sorted(tuple(w[5:8]) for w in native))
        identity = stable_contract_id("native_repeated_material_section", {
            "parent": ownership["physical_room_id"], "family": role,
            "stroke": index, "fill": paints[0], "polygon": ring, "code": code})
        receipt = stable_contract_id("native_repeated_material_outline_paint", {
            "section": identity, "words": addresses,
            "occurrences": tuple(sorted(o.record_id for o in marks))})
        output.append(OriginalInternalSourceSection(identity, (receipt,), ring,
            tuple(stable_contract_id("native_section_finish_occurrence", {
                "parent": ownership["physical_room_id"], "family": role, "word": address})
                for address in addresses)))
    return tuple(output)


def _admit_disjoint_recovered_sections(existing, recovered):
    """Preserve established boundary owners; admit only disjoint native extras."""
    def describe(section):
        shape = Polygon(section.source_pdf_ring)
        receipts = frozenset(section.source_section_boundary_ids)
        marks = frozenset(section.source_section_mark_receipts)
        if not shape.is_valid or shape.is_empty or shape.area <= 0 or not receipts:
            raise ValueError("invalid native section boundary")
        return (section.source_section_id, shape, receipts, marks)

    def conflicts(a, b):
        return (a[0] == b[0] or bool(a[2] & b[2]) or bool(a[3] & b[3])
                or a[1].intersection(b[1]).area > 0)

    existing = tuple(existing)
    original = tuple(describe(s) for s in existing)
    eligible = []
    for section in recovered:
        description = describe(section)
        if not any(conflicts(description, old) for old in original):
            eligible.append((section, description))
    contested = set()
    for i, (_, left) in enumerate(eligible):
        for j in range(i + 1, len(eligible)):
            if conflicts(left, eligible[j][1]):
                contested.update((i, j))
    return existing + tuple(section for i, (section, _) in enumerate(eligible)
                            if i not in contested)


def authenticate_section_finish_bindings(*, source, parent, parent_ring,
                                         ownership, interior_holes=(), material_producer=None):
    """Recompute explicit native boundaries and bind unique original marks.

    Parent geometry and metric authority must independently be established by
    the canonical producer. Unlayered candidates require independent native paint proof.
    A partial or disputed material inventory cannot issue section bindings.
    """
    if type(source) is not SourceVisibilityProducer:
        raise TypeError("original source producer required")
    from pb_cross_view_ceiling_finish_authority import (
        _source_bytes, _definition_is_ceiling_finish,
    )
    from pb_cross_view_floor_finish_authority import (
        _definition_is_floor_finish,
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
    connected_rcp = connected_floor = False
    if role == "ceiling":
        from pb_section_material_session import resolve_section_rcp_viewport
        viewport_bbox, connected_rcp = resolve_section_rcp_viewport(
            source, revision_id=revision, page_id=page_id, viewport_id=viewport)
    else:
        from pb_section_material_session import resolve_section_floor_viewport
        viewport_bbox, connected_floor = resolve_section_floor_viewport(
            source, revision_id=revision, page_id=page_id, viewport_id=viewport)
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
            contained = [w for w in words if glyph.buffer(0.001).covers(box(*w[:4]))]
            text = " ".join(str(w[4]) for w in contained).upper().split()
            if not text or text != str(row["label"]).upper().split():
                raise ValueError("section label is not original source text")
        drawings = page.get_drawings()
        sections = authenticate_marked_section_boundaries(
            drawings, ownership, parent_ring,
            family=role, interior_holes=interior_holes)
    producer = material_producer
    if producer is None:
        if connected_rcp:
            producer = SourceMaterialSemanticProducer.for_source_connected_original_rcp_plan_shadow(
                source, page_ids=(page_id,))
        elif connected_floor:
            producer = SourceMaterialSemanticProducer.for_physical_plan_view_shadow(
                source, page_ids=(page_id,))
        else:
            producer = SourceMaterialSemanticProducer.from_source_visibility_producer(source)
    elif type(producer) is not SourceMaterialSemanticProducer or producer._source is not source:
        raise ValueError("original material producer required")
    if connected_rcp and page_id not in producer._source_connected_rcp_plan_page_ids:
        raise ValueError("original connected RCP material scope required")
    if connected_floor and page_id not in producer._physical_plan_page_ids:
        raise ValueError("original bounded floor material scope required")
    authority = producer.publish(revision)
    results = producer.published_occurrence_results()
    candidates = []
    for result in results:
        scoped = [o for o in result.records
                  if o.page_id == page_id and o.viewport_id == viewport]
        if scoped and (result.status is not Status.CORROBORATED or not result.scope_complete):
            raise ValueError("section material scope incomplete")
        if scoped and connected_floor and (
                not result.source_viewport_ownership_id
                or result.unresolved_source_text_observation_ids):
            raise ValueError("bounded floor material ownership incomplete")
        candidates.extend(scoped)
    role_gate = _definition_is_ceiling_finish if role == "ceiling" else _definition_is_floor_finish
    role_candidates = []
    definitions_by_occ = {}
    for occurrence in candidates:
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
        if not role_gate(definition):
            continue
        role_candidates.append(occurrence)
        definitions_by_occ[occurrence.record_id] = definition
    # A mixed-layer drawing can have independent painted native regions
    # even when one explicitly layered section was already established.
    # Reuse the existing outline/paint/mark proof, never a guessed divider.
    if role_candidates:
        recovered = _recover_closed_material_regions(drawings, words, ownership, parent_ring,
            role=role, occurrences=role_candidates, interior_holes=interior_holes)
        sections = _admit_disjoint_recovered_sections(sections, recovered) if sections else recovered
    out = []
    for section in sections:
        shape = Polygon(section.source_pdf_ring)
        intersecting = [o for o in role_candidates if shape.intersects(box(*o.bbox_pdf_pts))]
        if not intersecting:
            continue
        if any(not shape.contains(box(*o.bbox_pdf_pts)) for o in intersecting):
            continue
        if (len({o.record_id for o in intersecting}) != len(intersecting)
                or len({(o.code, o.definition_record_id, o.semantic_finish) for o in intersecting}) != 1):
            continue
        ordered_marks = sorted(intersecting, key=lambda o: o.record_id)
        occurrence = ordered_marks[0]
        if len({o.source_evidence_id for o in ordered_marks}) != len(ordered_marks):
            continue
        definition = definitions_by_occ[occurrence.record_id]
        # Preserve only an explicit original label already checked against native
        # words and contained in this exact independently authenticated section.
        labels = [row["label"] for row in ownership["sections"]
                  if row["section_id"] == section.source_section_id
                  and shape.contains(box(*row["label_bounds_pdf_pts"]))]
        section_label = labels[0].strip() if len(labels) == 1 else None
        out.append(SectionFinishBinding(
            metric=SectionMetric(section.source_section_id,
                section.source_section_boundary_ids,section.source_pdf_ring),
            parent_quantity_id=parent.quantity_id,source_sha256=digest,
            revision_id=revision,snapshot_id=snapshot,page_id=page_id,
            viewport_id=viewport,family=family,occurrence_id=occurrence.record_id,
            observation_id=occurrence.source_evidence_id,
            definition_id=definition.record_id,finish_code=occurrence.code,
            semantic_finish=occurrence.semantic_finish,
            authenticated_section_label=section_label,
            additional_mark_pairs=tuple((o.record_id, o.source_evidence_id)
                                        for o in ordered_marks[1:])))
    return tuple(out)
