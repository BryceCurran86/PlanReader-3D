"""Opt-in ceiling rows for rooms sized by the plan's own dimension chains (``pb_source_chain_bounded_room_shadow``).

For drawings whose walls are only pixels (no named wall layers to measure), a room tagged ``[FLAT CEILING]`` or
``[RAKED CEILING]`` gets one ceiling row when its two printed clear sizes are proven by the walls drawn around them:

* flat: printed width x printed depth;
* raked: the same plan area over the cosine of the one roof pitch a section prints over its ``Raked ceiling`` note;
  with no such pitch, the raked room is listed in ``not_published``;

each plus the owner's allowance of 40 mm past every wall face (perimeter x 40 mm, owner ruling of 12 December 2026),
the measured area kept beside it. Rows are sealed and verified through the same sealer, adapter and verifier as the
layered plan rows, and every row is "To review". Off unless the caller asks (``--layered-building-ceiling-totals``).
"""
from __future__ import annotations

from decimal import Decimal
from hashlib import sha256
from math import cos, radians

from pb_layered_plan_publication import ALLOWANCE_BASIS, OWNER_CEILING_ALLOWANCE_MM, LayeredPlanPublication
from pb_migration_contracts import QuantityEvidence, stable_contract_id

CHAIN_BASIS = "printed clear width x printed clear depth from the plan's dimension chains, walls drawn on all sides"


def publish_chain_room_ceilings(pdf_bytes: bytes, *, project_id: str, workspace_id: int,
                                room_page_indices=None, pitch_page_indices=None) -> LayeredPlanPublication:
    import fitz

    from pb_customer_output_verification import verify_sealed_customer_output
    from pb_quantity_takeoff_adapter import (
        CommercialMeasurementAuthority, CommercialTakeoffSourceTrace, quantities_to_takeoff_output_rows,
    )
    from pb_source_chain_bounded_room_shadow import STATUS_RESOLVED, raked_pitch_degrees, resolve_chain_bounded_rooms
    from pb_source_closed_run_export import seal_source_closed_run

    digest = sha256(pdf_bytes).hexdigest()
    document_id = f"live-source:{digest[:32]}"
    revision_id = stable_contract_id("source_revision", {"document_id": document_id, "source_sha256": digest}, digest_chars=32)
    quantities, traces, authorities, missing = [], {}, {}, []
    with fitz.open(stream=pdf_bytes, filetype="pdf") as doc:
        def scope(indices):
            if indices is None:
                return tuple(range(len(doc)))
            indices = tuple(indices)
            if any(type(i) is not int or not 0 <= i < len(doc) for i in indices):
                raise ValueError("invalid chain room source page scope")
            return tuple(sorted(set(indices)))

        pitch = raked_pitch_degrees([doc[i].get_text("words") for i in scope(pitch_page_indices)])
        found = [(i + 1, room) for i in scope(room_page_indices) for room in resolve_chain_bounded_rooms(doc[i])]
    for page_no, room in found:
        raked = room.tag.startswith("[RAKED")
        if room.status != STATUS_RESOLVED:
            missing.append({"item": f"{room.tag} on page {page_no}", "reason": room.reason})
            continue
        if raked and pitch is None:
            missing.append({"item": f"{room.tag} on page {page_no}", "reason": "no single roof pitch over a raked ceiling note"})
            continue
        plan_m2 = room.area_m2
        measured = (plan_m2 / Decimal(str(cos(radians(pitch))))) if raked else plan_m2
        perimeter_m = 2.0 * (room.width_mm + room.depth_mm) / 1000.0
        allowance = perimeter_m * OWNER_CEILING_ALLOWANCE_MM / 1000.0
        value = round(float(measured) + allowance, 3)
        box = [round(v, 2) for v in room.rect_pdf_pts]
        entity = stable_contract_id("chain_room", {"source": digest, "page": page_no, "box": box}, digest_chars=32)
        figures = tuple(stable_contract_id("chain_room_figure", {"source": digest, "page": page_no,
                                                                 "box": [round(v, 2) for v in b]}, digest_chars=32)
                        for b in room.figure_boxes)
        kind = "raked" if raked else "flat"
        semantic = f"ceiling_lining:{entity}:{kind}"
        qid = stable_contract_id("chain_room_ceiling_lining", {"entity": entity, "semantic": semantic, "value": value},
                                 digest_chars=32)
        location = " / ".join(room.names) or f"{room.tag} room"
        basis = CHAIN_BASIS + (f"; raked at the {pitch:g} degree roof pitch printed over the section's raked ceiling note"
                               if raked else "") + ALLOWANCE_BASIS
        quantities.append(QuantityEvidence(
            quantity_id=qid, family="ceiling_lining", semantic_key=semantic, value=value, unit="m2",
            input_entity_ids=(entity,), evidence_ids=figures, authority="figured_dimension", status="corroborated",
            confidence=1.0, abstained=False, metadata={
                "document_id": document_id, "revision_id": revision_id, "project_id": project_id, "source_sha256": digest,
                "workspace_id": workspace_id, "source_page": str(page_no), "commercial_projection_allowed": True,
                "section": "Ceilings", "element": f"{kind.capitalize()} ceiling area (printed sizes, plus allowance)",
                "location": location, "measurement_basis": basis, "ceiling_profile": kind,
                "printed_width_mm": room.width_mm, "printed_depth_mm": room.depth_mm, "plan_area_m2": float(plan_m2),
                "roof_pitch_degrees": pitch if raked else None, "measured_area_m2": round(float(measured), 3),
                "owner_allowance_mm": OWNER_CEILING_ALLOWANCE_MM, "allowance_m2": round(allowance, 3),
                "perimeter_m": round(perimeter_m, 3)}))
        traces[qid] = CommercialTakeoffSourceTrace(
            workspace_id=workspace_id, project_id=project_id, document_id=document_id, source_sha256=digest,
            source_page=str(page_no), viewport_id=f"page-{page_no}", revision_id=revision_id,
            current_revision_id=revision_id, canonical_entity_ids=(entity,), evidence_ids=figures,
            source_bbox=tuple(float(v) for v in room.rect_pdf_pts))
        authorities[qid] = CommercialMeasurementAuthority(method="figured_dimension", figured_dimension_ids=figures)
    if not quantities:
        return LayeredPlanPublication("abstained", "no_chain_bounded_room", not_published=tuple(missing))
    sealed = seal_source_closed_run(tuple(quantities), project_id=project_id, traces_by_quantity_id=traces)
    rows = tuple(quantities_to_takeoff_output_rows(
        tuple(quantities), traces_by_quantity_id=traces, authorities_by_quantity_id=authorities))
    checked = verify_sealed_customer_output(sealed, rows)
    if set(checked.verified_quantity_ids) != {q.quantity_id for q in quantities} or len(rows) != len(quantities):
        raise RuntimeError("sealed quantities and customer rows do not match one to one")
    return LayeredPlanPublication("published", "chain_bounded_room_ceilings", tuple(quantities), sealed, rows,
                                  tuple(missing), None, (("ceiling_area", sealed),))


def project_scoped_chain_ceiling_rows(source_path, *, source_sha256, source_scope,
                                       selected_page_indices, existing_rows, project_id, workspace_id):
    """Append-only application fallback; never replace an existing ceiling.

    Only one positively classified floor plan with no competing drawing view is measured.
    Pitch evidence is restricted to positively classified section sheets.
    The exact original bytes and the producer's sealed row bijection must
    agree before the rows may enter the existing customer review route.
    """
    from pathlib import Path
    from pb_source_floor_plan_page_scope import FLOOR_PLAN, NOT_FLOOR_PLAN, SourceFloorPlanPageScope
    from pb_customer_output_verification import verify_sealed_customer_output

    if existing_rows or not isinstance(source_scope, SourceFloorPlanPageScope):
        return ()
    selected = tuple(selected_page_indices)
    if selected != source_scope.selected_page_indices:
        return ()
    floors = tuple(d.page_index for d in source_scope.decisions if d.classification == FLOOR_PLAN)
    if len(floors) != 1:
        return ()
    floor = next(d for d in source_scope.decisions if d.page_index == floors[0])
    # A legend is annotation, not another geometric view. Retain a plan
    # with a legend but refuse mixed elevations, details and sections.
    view_types = set(floor.view_types) | set(floor.viewport_types)
    if view_types - {"floor_plan", "legend"} or (floor.is_mixed_sheet and "legend" not in view_types):
        return ()
    sections = tuple(d.page_index for d in source_scope.decisions
                     if d.classification == NOT_FLOOR_PLAN and d.sheet_role == "section" and not d.is_mixed_sheet)
    if not set(floors + sections) <= set(selected):
        return ()
    payload = Path(source_path).read_bytes()
    if sha256(payload).hexdigest() != source_sha256:
        return ()
    result = publish_chain_room_ceilings(payload, project_id=project_id, workspace_id=workspace_id,
                                        room_page_indices=floors, pitch_page_indices=sections)
    if result.status != "published" or result.sealed_run is None:
        return ()
    checked = verify_sealed_customer_output(result.sealed_run, result.customer_rows)
    if (set(result.sealed_run.source_sha256s) != {source_sha256}
            or set(checked.verified_quantity_ids) != {q.quantity_id for q in result.quantities}
            or checked.customer_row_count != len(result.quantities)
            or any(row.get("quantity_family") != "ceiling_lining"
                   or row.get("quantity_status") != "To review"
                   or str(row.get("source_page")) != str(floors[0] + 1)
                   for row in result.customer_rows)):
        raise RuntimeError("chain ceiling application review scope mismatch")
    return tuple(result.customer_rows)


__all__ = ["CHAIN_BASIS", "publish_chain_room_ceilings", "project_scoped_chain_ceiling_rows"]
