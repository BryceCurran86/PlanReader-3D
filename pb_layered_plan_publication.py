"""Opt-in customer rows from a measured layered plan and the drawing set's own detail sheets.

Publication is an explicit owner decision: nothing calls this by default. It adds no new measurement. It takes

* ``pb_layered_plan_measurement_shadow``: openings, regions, ceilings and wall faces of one floor plan page;
* ``pb_source_wall_bounded_room_dimension_shadow``: rooms whose two printed sizes span facing walls;
* ``pb_source_elevation_wall_tile_shadow``: tiled zones of the interior elevations (niches and windows deducted);

and issues them as sealed quantities with commercial rows through the existing sealer, adapter and verifier. Every row
is "To review". Values read from printed figures say ``figured_dimension``; values measured on the drawing at the scale
proven by its printed opening sizes say ``scaled_geometry`` and name the wall face they run to. Nothing is issued when
the plan did not measure, and whatever is missing is listed in ``not_published`` instead of being filled in.
"""
from __future__ import annotations

from dataclasses import dataclass, replace
from hashlib import sha256
from typing import Optional

from pb_migration_contracts import QuantityEvidence, stable_contract_id

SCHEMA_VERSION = "1.0.0"
FRAME_BASIS = "measured to the wall bodies drawn on the plan; wall linings not deducted"
_PLAN_FINISH = {"VINYL": ("VINYL", "VINYL", "Vinyl"), "TILES": ("TILES", "TILED", "Tiles"), "TILE": ("TILES", "TILED", "Tiles")}


@dataclass(frozen=True)
class LayeredPlanPublication:
    status: str                                      # published | abstained
    reason: str
    quantities: tuple[QuantityEvidence, ...] = ()
    sealed_run: Optional[object] = None
    customer_rows: tuple[dict, ...] = ()
    not_published: tuple[dict, ...] = ()
    measurement: Optional[object] = None

    def totals(self) -> dict:
        out: dict[str, dict] = {}
        for q in self.quantities:
            row = out.setdefault(q.family, {"rows": 0, "total": 0.0, "unit": q.unit})
            row["rows"] += 1
            row["total"] = round(row["total"] + q.value, 4)
        return dict(sorted(out.items()))


def band_is_drawn(zone, drawings) -> bool:
    """The skirting's top edge is drawn along at least 95 % of it. A door or cabinet in front breaks that line."""
    spans = []
    for row in drawings:
        if row.get("color") is None:
            continue
        for item in row["items"]:
            if item[0] == "l" and abs(item[1].y - item[2].y) < 0.1 and abs(item[1].y - zone[1]) <= 0.7:
                spans.append((max(zone[0], min(item[1].x, item[2].x)), min(zone[2], max(item[1].x, item[2].x))))
            elif item[0] == "re" and abs(item[1].y0 - zone[1]) <= 0.7:
                spans.append((max(zone[0], item[1].x0), min(zone[2], item[1].x1)))
    covered, reach = 0.0, zone[0]
    for a, b in sorted(span for span in spans if span[1] > span[0]):
        covered += max(0.0, b - max(a, reach))
        reach = max(reach, b)
    return covered >= 0.95 * (zone[2] - zone[0])


def _detail_readings(doc, ceiling_height_mm):
    """(detail rooms, tile zones) as (page number, reading) over the whole set."""
    from pb_figured_dimension_evidence import extract_dimension_evidence_bundle
    from pb_source_elevation_wall_tile_shadow import (
        KIND_BAND, niche_width_from_set, resolve_elevation_wall_tiles, window_sizes_from_set,
    )
    from pb_source_wall_bounded_room_dimension_shadow import resolve_wall_bounded_rooms

    words = [page.get_text("words") for page in doc]
    niche = niche_width_from_set(words)
    windows = window_sizes_from_set([[b[4] for b in page.get_text("blocks")] for page in doc])
    rooms, zones = [], []
    for number, page in enumerate(doc, 1):
        drawings = page.get_drawings()
        rooms += [(number, r) for r in resolve_wall_bounded_rooms(words[number - 1], drawings)]
        # dimension lines are only needed for tile bands, which a sheet names in its own words
        tiled = any(str(w[4]).upper().strip(".:") == "TILES" for w in words[number - 1])
        found = resolve_elevation_wall_tiles(
            words[number - 1], drawings, ceiling_height_mm=ceiling_height_mm, niche_width_mm=niche, window_sizes_mm=windows,
            dimension_observations=extract_dimension_evidence_bundle(page, page_num=number).observations if tiled else ())
        zones += [(number, z if z.kind != KIND_BAND or z.status != "RESOLVED" or band_is_drawn(z.zone_pdf_pts, drawings)
                   else replace(z, status="ABSTAINED", reason="skirting_not_drawn_along_the_whole_wall")) for z in found]
    return rooms, zones


def pair_tiled_floors(plan_areas, detail_areas) -> bool:
    """The detail sheets draw exactly the tiled floors of the plan: equal in number and, by size order, within 25 %.

    Only then do their printed finished sizes replace the plan's measured ones."""
    plan, detail = sorted(plan_areas), sorted(detail_areas)
    return bool(plan) and len(plan) == len(detail) and all(0.8 <= d / p <= 1.25 for p, d in zip(plan, detail))


def publish_layered_plan(pdf_bytes: bytes, page_no: int, *, project_id: str, workspace_id: int,
                         door_head_mm: Optional[float] = None) -> LayeredPlanPublication:
    import fitz
    from shapely.geometry import box

    from pb_customer_output_verification import verify_sealed_customer_output
    from pb_layered_plan_measurement_shadow import measure_layered_plan
    from pb_quantity_takeoff_adapter import (
        CommercialMeasurementAuthority, CommercialTakeoffSourceTrace, quantities_to_takeoff_output_rows,
    )
    from pb_source_closed_run_export import seal_source_closed_run

    plan = measure_layered_plan(pdf_bytes, page_no, door_head_mm=door_head_mm)
    if plan.status != "measured":
        return LayeredPlanPublication("abstained", plan.reason, measurement=plan)
    with fitz.open(stream=pdf_bytes, filetype="pdf") as doc:
        detail_rooms, zones = _detail_readings(doc, plan.ceiling_height_mm)

    digest = sha256(pdf_bytes).hexdigest()
    document_id = f"live-source:{digest[:32]}"
    revision_id = stable_contract_id("source_revision", {"document_id": document_id, "source_sha256": digest}, digest_chars=32)
    scale_id = stable_contract_id("layered_plan_scale", {
        "source": digest, "page": page_no, "mm_per_point": plan.scale.mm_per_point, "witnesses": plan.scale.witness_ids},
        digest_chars=32)
    quantities, traces, authorities, missing = [], {}, {}, []

    def ident(kind, page, where):
        return stable_contract_id(f"layered_plan_{kind}", {"source": digest, "page": page, "box": [round(v, 2) for v in where]},
                                  digest_chars=32)

    def issue(family, entity, value, unit, *, page, where, element, location, section, semantic, figured=(), basis="", **meta):
        evidence = tuple(sorted(set(figured) or {scale_id}))
        qid = stable_contract_id(f"layered_plan_{family}", {"entity": entity, "semantic": semantic, "value": value}, digest_chars=32)
        quantities.append(QuantityEvidence(
            quantity_id=qid, family=family, semantic_key=semantic, value=value, unit=unit, input_entity_ids=(entity,),
            evidence_ids=evidence, authority="figured_dimension" if figured else "scaled_geometry", status="corroborated",
            confidence=1.0, abstained=False, metadata={
                "document_id": document_id, "revision_id": revision_id, "project_id": project_id, "source_sha256": digest,
                "workspace_id": workspace_id, "source_page": str(page), "commercial_projection_allowed": True,
                "section": section, "element": element, "location": location, "measurement_basis": basis, **meta}))
        traces[qid] = CommercialTakeoffSourceTrace(
            workspace_id=workspace_id, project_id=project_id, document_id=document_id, source_sha256=digest,
            source_page=str(page), viewport_id=f"page-{page}", revision_id=revision_id, current_revision_id=revision_id,
            canonical_entity_ids=(entity,), evidence_ids=evidence, source_bbox=tuple(float(v) for v in where))
        authorities[qid] = (CommercialMeasurementAuthority(method="figured_dimension", figured_dimension_ids=evidence) if figured
                            else CommercialMeasurementAuthority(method="scaled_geometry", resolved_scale_id=scale_id,
                                                                scale_status="resolved"))

    def note(item, why):
        missing.append({"item": item, "reason": why})

    # ---- openings
    for o in plan.openings:
        entity = ident("opening", page_no, o.box)
        label = ident("opening_label", page_no, (*o.box, o.width_mm, o.height_mm or 0))
        kind = o.kind or "opening"
        base = dict(page=page_no, where=o.box, section="Openings", location=f"{o.label_text} ({o.wall_role} wall)",
                    figured=(label,), opening_kind=o.kind, basis="printed opening size, found at one drawn gap")
        name = kind.capitalize()
        issue("opening_count", entity, 1.0, "ea", element=f"{name} count", semantic=f"{kind}_count:{entity}", **base)
        issue("opening_width", entity, o.width_mm / 1000.0, "m", element=f"{name} width", semantic=f"{kind}_width:{entity}", **base)
        if o.height_mm is None:
            note(f"opening {o.label_text}: height, area", "no height is printed for it and it has no door swing")
            continue
        issue("opening_height", entity, o.height_mm / 1000.0, "m", element=f"{name} height", semantic=f"{kind}_height:{entity}", **base)
        issue("opening_area", entity, round(o.width_mm * o.height_mm / 1e6, 4), "m2", element=f"{name} area",
              semantic=f"{kind}_area:{entity}", **base)
    for text in plan.unmatched_labels:
        note(f"opening {text}", "printed size not found at exactly one gap")

    # ---- regions: floor, flat ceiling, wall faces
    tiled_details = [(n, r) for n, r in detail_rooms if n != page_no and r.status == "RESOLVED" and r.floor_finish == "TILES"]
    tiled_plan = [r for r in plan.rooms if r.floor_finishes in (("TILES",), ("TILE",))]
    details_cover_tiles = pair_tiled_floors([r.area_m2 for r in tiled_plan], [float(d.area_m2) for _n, d in tiled_details])
    page_rooms = [r for n, r in detail_rooms if n == page_no and r.status == "RESOLVED"]
    absorbed = set()
    for r in plan.rooms:
        entity = ident("room", page_no, r.box)
        where = " / ".join(r.names) or "Unnamed space"
        base = dict(page=page_no, where=r.box, location=where, basis=FRAME_BASIS)
        issue("floor_area", entity, r.area_m2, "m2", element="Floor area (frame)", section="Floors",
              semantic=f"floor_area:{entity}", **base)
        if plan.ceiling_height_mm is None:
            note(f"{where}: ceiling, wall faces", "the set prints no single ceiling height")
        else:
            issue("ceiling_lining", entity, r.area_m2, "m2", element="Flat ceiling area (frame)", section="Ceilings",
                  semantic=f"ceiling_lining:{entity}", ceiling_height_mm=plan.ceiling_height_mm, **base)
            if r.wall_face_net_m2 is None:
                note(f"{where}: net wall faces", "an opening in this room has no height")
            else:
                issue("wall_net_area", entity, r.wall_face_net_m2, "m2", element="Net wall faces inside room (frame)",
                      section="Walls", semantic=f"wall_net_area:{entity}", ceiling_height_mm=plan.ceiling_height_mm, **base)

    def finish(entity, value, code, *, page, where, location, figured=(), basis):
        issue("floor_finish_area", entity, value, "m2", page=page, where=where,
              element="Floor finish area" if figured else f"Floor finish area ({code[0]})",
              location=location, section="Floor finishes", figured=figured, basis=basis,
              semantic=f"floor_finish_area:{entity}:{code[0]}:{code[1]}", canonical_floor_id=entity, finish_code=code[0],
              semantic_finish=code[1], finish_system=code[2] if figured else code[1])

    for r in plan.rooms:
        code = _PLAN_FINISH.get(r.floor_finishes[0]) if len(r.floor_finishes) == 1 else None
        where = " / ".join(r.names) or "Unnamed space"
        if code is None:
            continue
        if code[0] == "TILES" and details_cover_tiles:
            continue
        entity, value, figured, basis = ident("floor_finish", page_no, r.box), r.area_m2, (), FRAME_BASIS
        # a printed room size that takes in this room and its own cupboards (one finish between them) is the floor's size
        for d in page_rooms:
            rect = box(*d.room_rect_pdf_pts)
            inside = [q for q in plan.rooms if rect.buffer(0.5).contains(box(*q.box))]
            if (len(inside) > 1 and r in inside and sum(bool(q.floor_finishes) for q in inside) == 1
                    and abs(float(d.area_m2) / sum(q.area_m2 for q in inside) - 1) <= 0.03):
                value, basis = float(d.area_m2), "printed room size, cupboards included"
                figured = (ident("figured_room", page_no, d.room_rect_pdf_pts),)
                absorbed.update(q.box for q in inside)
        if not figured and r.sides_mm is not None and r.sides_printed:
            figured, basis = (ident("figured_room", page_no, r.box),), "both sides are printed on the plan"
        finish(entity, round(value, 4), code, page=page_no, where=r.box, location=where, figured=figured, basis=basis)
    if details_cover_tiles:
        for n, d in tiled_details:
            finish(ident("floor_finish", n, d.room_rect_pdf_pts), float(d.area_m2), _PLAN_FINISH["TILES"], page=n,
                   where=d.room_rect_pdf_pts, location=f"Tiled room, sheet page {n}",
                   figured=(ident("figured_room", n, d.room_rect_pdf_pts),), basis="printed finished room size")
    for r in plan.rooms:
        if not r.floor_finishes and r.box not in absorbed:
            note(f"{' / '.join(r.names) or 'Unnamed space'} {r.area_m2:.2f} m2: floor finish", "no finish is printed in it")
        elif len(r.floor_finishes) > 1:
            note(f"{' / '.join(r.names)}: floor finish", "two finishes are printed in one open region")
        elif r.floor_finishes and r.floor_finishes[0] not in _PLAN_FINISH:
            note(f"{' / '.join(r.names)}: floor finish", f"{r.floor_finishes[0].lower()} has no customer finish row")

    # ---- wall tiles
    for n, z in zones:
        if z.status != "RESOLVED":
            note(f"wall tiles, {z.title or 'sheet'} (page {n})", z.reason)
            continue
        entity = ident("wall_tile", n, z.zone_pdf_pts)
        issue("wall_finish_area", entity, float(z.area_m2), "m2", page=n, where=z.zone_pdf_pts, element="Wall tile area",
              location=z.title or f"page {n}", section="Wall finishes", semantic=f"wall_finish_area:{entity}:TILES:TILED",
              figured=tuple(ident("figured_tile", n, b) for b in z.figure_bboxes) or (entity,),
              basis="printed width x printed height, niches and windows deducted", finish_code="TILES",
              semantic_finish="TILED", finish_system="Tiles",
              deductions_mm=[list(d) for d in z.deduction_mm])

    sealed = seal_source_closed_run(tuple(quantities), project_id=project_id, traces_by_quantity_id=traces)
    rows = tuple(quantities_to_takeoff_output_rows(
        tuple(quantities), traces_by_quantity_id=traces, authorities_by_quantity_id=authorities))
    checked = verify_sealed_customer_output(sealed, rows)
    if set(checked.verified_quantity_ids) != {q.quantity_id for q in quantities} or len(rows) != len(quantities):
        raise RuntimeError("sealed quantities and customer rows do not match one to one")
    return LayeredPlanPublication("published", "owner_requested_publication", tuple(quantities), sealed, rows,
                                  tuple(missing), plan)


__all__ = ["FRAME_BASIS", "LayeredPlanPublication", "pair_tiled_floors", "publish_layered_plan"]
