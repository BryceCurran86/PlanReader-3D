"""Source-closed export entry point for independently bounded finish sections.

The caller must supply an independently validated canonical parent quantity,
native parent geometry and physical metric-plane proof. This entry point
re-authenticates section source bindings before issuing any rows. It is not
an automatic live claim hook and must not be combined with full-parent
finish rows for the same surface.
"""
from __future__ import annotations

from dataclasses import replace
from types import MappingProxyType

from shapely.geometry import Polygon

from pb_commercial_section_quantity import (build_commercial_section_quantities,
    section_binding_marks, finish_metadata_marks)
from pb_section_source_authentication import authenticate_section_finish_bindings
from pb_quantity_takeoff_adapter import CommercialTakeoffSourceTrace
from pb_source_closed_run_export import (
    SourceClosedRunConflictError, seal_source_closed_run,
)


def seal_authenticated_section_finishes(*, source, parent, parent_trace,
                                        parent_ring, ownership,
                                        parent_metric_receipt_id,
                                        existing_finish_quantities,
                                        interior_holes=(), material_producer=None):
    """Reissue independently authenticated sections using the existing seal.

    Refuse any existing parent or section finish owner or reused material
    occurrence. The parent trace is required to come from its ordinary
    canonical source exporter. This function alone does not authenticate
    the parent metric plane or grant customer release permission.
    """
    if type(parent_trace) is not CommercialTakeoffSourceTrace:
        raise TypeError("canonical parent trace required")
    from pb_source_closed_run_export import seal_source_closed_quantity
    parent_seal = seal_source_closed_quantity(parent, trace=parent_trace)
    if (not parent_seal.lineage_ok or parent.abstained
            or len(parent.input_entity_ids)!=1
            or parent.family not in ("floor_area","ceiling_area")):
        raise SourceClosedRunConflictError("invalid parent source seal")
    meta = parent.metadata
    expected = {"source_sha256":parent_trace.source_sha256,
                "revision_id":parent_trace.revision_id,
                "page_id":parent_trace.source_page,
                "viewport_id":parent_trace.viewport_id}
    if any(meta.get(k)!=v for k,v in expected.items()):
        raise SourceClosedRunConflictError("parent source trace scope mismatch")
    polygon = Polygon(parent_ring, holes=interior_holes)
    if (not polygon.is_valid or polygon.area<=0
            or parent_trace.source_bbox is None
            or tuple(polygon.bounds)!=tuple(parent_trace.source_bbox)):
        raise SourceClosedRunConflictError("parent source bounds mismatch")
    parent_id = parent.input_entity_ids[0]
    family = "floor_finish_area" if parent.family=="floor_area" else "ceiling_lining"
    existing = tuple(q for q in existing_finish_quantities if q.family==family)
    if any(parent_id in q.input_entity_ids or
           q.metadata.get("parent_surface_id")==parent_id
           for q in existing):
        raise SourceClosedRunConflictError("existing finish owner contests section issuance")
    bindings = authenticate_section_finish_bindings(
        source=source,parent=parent,parent_ring=parent_ring,
        ownership=ownership,interior_holes=interior_holes,
        **({"material_producer":material_producer} if material_producer is not None else {}))
    by_id = {b.metric.section_id:b for b in bindings}
    if len(by_id)!=len(bindings):
        raise SourceClosedRunConflictError("duplicate native section identity")
    for binding in bindings:
        owned_marks = {(kind, value) for pair in section_binding_marks(binding)
                       for kind, value in zip(("occurrence", "observation"), pair)}
        if any(owned_marks & finish_metadata_marks(q.metadata) for q in existing):
            raise SourceClosedRunConflictError("existing material occurrence contests section issuance")
    from pb_open_plan_finish_group_authority import resolve_open_plan_finish_groups
    groups, group_remainder = resolve_open_plan_finish_groups(
        parent=parent,parent_ring=parent_ring,bindings=bindings,
        resolve_binding=by_id.get,interior_holes=interior_holes)
    rows, remaining = build_commercial_section_quantities(
        parent=parent,parent_ring=parent_ring,bindings=bindings,
        resolve_binding=by_id.get,interior_holes=interior_holes,
        parent_metric_receipt_id=parent_metric_receipt_id)
    # Ensure grouped finish coverage and per-section output agree exactly.
    # Preserve distinct sectional identities for customer retention; a group
    # is never itself an additional billable quantity.
    import math
    if (not math.isclose(group_remainder, remaining, rel_tol=1e-9, abs_tol=1e-9)
            or not math.isclose(math.fsum(g.area_m2 for g in groups),
                                math.fsum(q.value for q in rows), rel_tol=1e-9, abs_tol=1e-9)):
        raise SourceClosedRunConflictError("open-plan group allocation disagreement")
    traces = {}
    for row in rows:
        shape = Polygon(row.metadata["section_polygon_pdf_pts"])
        traces[row.quantity_id] = CommercialTakeoffSourceTrace(
            workspace_id=parent_trace.workspace_id,
            project_id=parent_trace.project_id,document_id=parent_trace.document_id,
            source_sha256=parent_trace.source_sha256,
            source_page=parent_trace.source_page,viewport_id=parent_trace.viewport_id,
            revision_id=parent_trace.revision_id,
            current_revision_id=parent_trace.current_revision_id,
            evidence_ids=row.evidence_ids,
            canonical_entity_ids=row.input_entity_ids,
            source_bbox=tuple(shape.bounds),
            metadata={"snapshot_id":meta["snapshot_id"],"family":family,
                      "parent_surface_id":parent_id,
                      "parent_quantity_id":parent.quantity_id})
    sealed = seal_source_closed_run(rows,project_id=parent_trace.project_id,
                                    traces_by_quantity_id=traces)
    if any(not row.lineage_ok for row in sealed.quantities):
        raise SourceClosedRunConflictError("section source seal failed")
    return rows, MappingProxyType(traces), sealed, remaining
