"""Production review bridge: authenticated opening inputs, never quantity authority."""
from dataclasses import replace
from collections import Counter
from types import MappingProxyType

from pb_migration_contracts import EvidenceResolutionStatus as Status
from pb_source_external_glazing_reconciliation_shadow import (
    GlazingLineageRef, PhysicalGlazingApertureWitness, GlazingScheduleRowWitness,
    GlazingElevationWitness, reconcile_external_glazing_evidence_shadow,
)


def collect_glazing_review_inputs(*, existence, frame_result, scale, schedule,
                                  elevation, mark, host_wall_id, host_frame_id,
                                  viewport_id, tag_unique):
    frame = frame_result.evidence
    if frame_result.status is not Status.CORROBORATED or frame is None or not tag_unique:
        return None
    fields = ("document_id", "revision_id", "source_sha256", "snapshot_id", "page_id")
    def same(record, names):
        return all(getattr(record, key, None) == getattr(existence, key, None) for key in names)
    if (not same(frame.selector, fields) or not same(scale.selector, fields)
            or frame.opening_identity_id != existence.record_id
            or frame.host_wall_id != host_wall_id or frame.record_id != host_frame_id
            or frame.coordinate_unit != "pdf_point"
            or scale.viewport_id != existence.viewport_id):
        return None
    if schedule is not None and not same(schedule, fields):
        return None
    if elevation is not None and not same(elevation, fields[:-1]):
        return None
    def lineage(page, viewport):
        return GlazingLineageRef(existence.document_id, existence.revision_id,
                                 existence.source_sha256, str(page), str(viewport))
    aperture = PhysicalGlazingApertureWitness(
        existence.record_id, lineage(existence.page_id, viewport_id), host_wall_id,
        frame.u1_pt - frame.u0_pt, scale.mm_per_point, mark,
        is_exterior_opening=False)
    rows = ()
    if schedule is not None:
        basis = {"frame": "frame_dimension", "structural": "structural_opening",
                 "rough": "rough_opening", "clear": "clear_opening"}.get(
                     schedule.schedule_row_dimension_basis, "unknown_basis")
        rows = (GlazingScheduleRowWitness(
            schedule.record_id, lineage(schedule.schedule_page_id, f"page:{schedule.schedule_page_id}"),
            schedule.tag_mark, schedule.schedule_row_width_mm,
            schedule.schedule_row_height_mm, basis,
            schedule.schedule_row_description or ""),)
    elevations = ()
    if elevation is not None and elevation.opening_kind == "window" and elevation.type_mark == mark:
        elevations = (GlazingElevationWitness(
            elevation.record_id, lineage(elevation.page_id, f"page:{elevation.page_id}"),
            mark, existence.record_id, elevation.axis_x_mm, elevation.axis_y_mm),)
    return aperture, rows, elevations, frame.record_id, scale.record_id


def apply_live_external_glazing_review(composition, roles):
    """Run recovered reconciliation only on unique, exterior-role-owned windows.

    Store review receipts without modifying existing quantities or authority IDs.
    """
    from pb_live_opening_external_door_height_estimate_publication import _external_wall_role_record_ids
    if composition.revision_id != roles.revision_id:
        return composition
    external, blocked = _external_wall_role_record_ids(roles)
    counts = Counter(o.physical_opening_id for o in composition.canonical_openings)
    input_counts = Counter(i[0].opening_id for i in composition.glazing_review_inputs)
    by_id = {i[0].opening_id: i for i in composition.glazing_review_inputs}
    updated = []
    for opening in composition.canonical_openings:
        inputs = by_id.get(opening.physical_opening_id)
        keys = {(opening.page_id, wall) for wall in
                (opening.host_wall_id, opening.wall_local_frame_id) if wall}
        role_ids = {external[k] for k in keys if k in external}
        if (inputs is None or opening.opening_kind != "window"
                or opening.revision_id != composition.revision_id
                or counts[opening.physical_opening_id] != 1
                or input_counts[opening.physical_opening_id] != 1
                or keys & blocked or len(role_ids) != 1):
            updated.append(opening)
            continue
        aperture, rows, elevations, frame_id, scale_id = inputs
        if (aperture.host_wall_id != opening.host_wall_id
                or frame_id != opening.host_frame_record_id
                or scale_id != opening.scale_record_id
                or aperture.lineage.doc_rev_sha() != (opening.document_id, opening.revision_id,
                                                       opening.source_sha256.lower())):
            updated.append(opening)
            continue
        review = reconcile_external_glazing_evidence_shadow(
            replace(aperture, is_exterior_opening=True),
            schedule_rows=rows, elevation_witnesses=elevations).to_dict()
        review["external_role_record_id"] = next(iter(role_ids))
        review["host_frame_record_id"] = frame_id
        review["scale_record_id"] = scale_id
        review["three_way_evidence_available"] = bool(rows and elevations)
        updated.append(replace(opening, external_glazing_review=MappingProxyType(review)))
    return replace(composition, canonical_openings=tuple(updated), glazing_review_inputs=())
