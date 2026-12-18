"""Opt-in customer rows from a measured layered plan and the drawing set's own detail sheets.

The owner approved these rows as the normal customer list of a whole-project run on 11 December 2026
(``publish_whole_project``). It adds no new measurement. It takes

* ``pb_layered_plan_measurement_shadow``: openings, regions, ceilings and wall faces of one floor plan page;
* ``pb_source_wall_bounded_room_dimension_shadow``: rooms whose two printed sizes span facing walls;
* ``pb_source_elevation_wall_tile_shadow``: tiled zones of the interior elevations (niches and windows deducted);
* ``pb_source_tiled_face``: the tiled faces those zones leave out, as they are drawn (skirtings broken by a door,
  splashbacks, tiles beside a window);
* ``pb_native_balanced_area_table``: the plan's own areas for open spaces such as porches, which no walls enclose;

and issues them as sealed quantities with commercial rows through the existing sealer, adapter and verifier. Every row
is "To review". Values read from printed figures say ``figured_dimension``; values measured on the drawing at the scale
proven by its printed opening sizes say ``scaled_geometry`` and name the wall face they run to. Nothing is issued when
the plan did not measure, and whatever is missing is listed in ``not_published`` instead of being filled in.

With ``building_ceiling_totals`` (off by default, owner request of 12 December 2026) the flat ceiling rows of the rooms
of one closed building outline become one row for that building, the sum of the same room areas, so a whole-building
ceiling is one quantity. A room named GARAGE keeps its own row. If any room is not inside exactly one building outline,
every room keeps its own row. With the switch on, every ceiling row also carries the owner's allowance of 10 mm past each
wall face (perimeter x 10 mm, owner ruling of 12 December 2026), with the measured area beside it in the row.
The same switch also issues each measured surface once: a room whose floor finish row already carries its frame
measurement gets no separate floor area row (the finish row names the room's floor id), and an open space such as a porch
gets a ceiling row, the area of the plan's own table, only when the plan prints "<SPACE> CEILING LINED" for it.
"""
from __future__ import annotations

from dataclasses import asdict, dataclass, replace
from hashlib import sha256
from math import fsum, isfinite
from typing import Optional

from pb_migration_contracts import QuantityEvidence, stable_contract_id

SCHEMA_VERSION = "1.0.0"
FRAME_BASIS = "measured to the wall bodies drawn on the plan; wall linings not deducted"
_PLAN_FINISH = {"VINYL": ("VINYL", "VINYL", "Vinyl"), "TILES": ("TILES", "TILED", "Tiles"), "TILE": ("TILES", "TILED", "Tiles"),
                "CONCRETE": ("CONCRETE", "CONCRETE", "CONCRETE")}
_LINING_MM = 100.0
OWNER_CEILING_ALLOWANCE_MM = 10.0                    # owner ruling, 12 December 2026 (revised from 40 mm): a ceiling runs 10 mm past the wall face
ALLOWANCE_BASIS = (f"; plus {OWNER_CEILING_ALLOWANCE_MM:.0f} mm past every wall face (room perimeter x "
                   f"{OWNER_CEILING_ALLOWANCE_MM:.0f} mm), owner allowance of 12 December 2026")
_RAKED_SCOPE_REASON = "explicit_raked_scope_requires_independent_issuer"
_CEILING_SCOPE_REASON = "independent_ceiling_scope_unavailable"
# quantity family -> the handoff family run that carries it, where the names differ
_RUN_NAMES = {"ceiling_lining": "ceiling_area", "opening_width": "opening_metric_axes", "opening_height": "opening_metric_axes"}


@dataclass(frozen=True)
class LayeredPlanPublication:
    status: str                                      # published | abstained
    reason: str
    quantities: tuple[QuantityEvidence, ...] = ()
    sealed_run: Optional[object] = None
    customer_rows: tuple[dict, ...] = ()
    not_published: tuple[dict, ...] = ()
    measurement: Optional[object] = None
    family_runs: tuple[tuple[str, object], ...] = ()  # the same quantities, sealed per handoff family run
    # Original producer recovery census, never a second source of quantities.
    commercial_recovery_reviews: tuple[dict, ...] = ()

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
    """(detail rooms, tile zones, tiled faces, splashback pages without a tile) over the whole set, by page number."""
    from pb_figured_dimension_evidence import extract_dimension_evidence_bundle
    from pb_shared_native_vector_inventory import page_text, shared_native_drawings
    from pb_source_elevation_wall_tile_shadow import (
        KIND_BAND, niche_width_from_set, resolve_elevation_wall_tiles, window_sizes_from_set,
    )
    from pb_source_tiled_face import read_tiled_faces
    from pb_source_wall_bounded_room_dimension_shadow import resolve_wall_bounded_rooms

    words = [page_text(page, "words") for page in doc]
    niche = niche_width_from_set(words)
    windows = window_sizes_from_set([[b[4] for b in page_text(page, "blocks")] for page in doc])
    rooms, zones, faces, unnamed = [], [], [], []
    for number, page in enumerate(doc, 1):
        drawings = list(shared_native_drawings(page))
        rooms += [(number, r) for r in resolve_wall_bounded_rooms(words[number - 1], drawings)]
        # dimension lines are only needed for tile bands, which a sheet names in its own words
        said = [str(w[4]).upper().strip(".:") for w in words[number - 1]]
        splash = any(w == "SPLASHBACK" and (i == 0 or said[i - 1] != "NO") for i, w in enumerate(said))
        tiled = "TILES" in said or splash
        observations = extract_dimension_evidence_bundle(page, page_num=number).observations if tiled else ()
        found = resolve_elevation_wall_tiles(
            words[number - 1], drawings, ceiling_height_mm=ceiling_height_mm, niche_width_mm=niche, window_sizes_mm=windows,
            dimension_observations=observations)
        zones += [(number, z if z.kind != KIND_BAND or z.status != "RESOLVED" or band_is_drawn(z.zone_pdf_pts, drawings)
                   else replace(z, status="ABSTAINED", reason="skirting_not_drawn_along_the_whole_wall")) for z in found]
        faces += [(number, f) for f in read_tiled_faces(words[number - 1], drawings, observations).faces] if tiled else []
        if splash and "TILES" not in said and not any(n == number for n, _f in faces):
            unnamed.append(number)
    return rooms, zones, faces, unnamed


def _overlap(a, b) -> float:
    """The share of ``a`` that ``b`` covers."""
    w, h = min(a[2], b[2]) - max(a[0], b[0]), min(a[3], b[3]) - max(a[1], b[1])
    size = (a[2] - a[0]) * (a[3] - a[1])
    return w * h / size if w > 0 and h > 0 and size > 0 else 0.0


def faces_left_out(zones, faces):
    """(faces to add, zones they answer) on one page: every drawn tile area that no measured zone carries already.

    A measured zone carries the face of its own printed size, and whatever is drawn inside that face (a niche). When no one
    face has that size it carries everything in its outline. A face that holds a zone and runs past it keeps the rest of
    its area. Pieces of one strip in one elevation come back as one entry: (title, boxes, area, height, what it is).

    A zone's row deducts its niche. When the niche's back is itself drawn with tile joints, at the size that was deducted,
    it is tiled and comes back as an entry of its own. Its four sides follow when the sheet draws how deep it is."""
    done = [z for z in zones if z.status == "RESOLVED"]
    carried, loose, niches = [], [], []
    for z in done:
        inside = [f for f in faces if _overlap(f.box, z.zone_pdf_pts) >= 0.9]
        own = [f for f in inside if abs(f.width_mm - z.width_mm) <= 0.02 * z.width_mm
               and abs(f.height_mm - z.height_mm) <= 0.02 * z.height_mm]
        carried += own if len(own) == 1 else inside
        loose += [] if len(own) == 1 else [z]
        for size in sorted(set(z.deduction_mm)):
            backs = [f for f in inside if f not in own and abs(f.width_mm - size[0]) <= 0.02 * size[0]
                     and abs(f.height_mm - size[1]) <= 0.02 * size[1]]
            if len(own) == 1 and len(backs) == 1 and z.deduction_mm.count(size) == 1:
                niches += [f for f in backs if f not in niches]
    left, unsure = [], []
    # Different finish heights on the same elevation must remain independent
    # when their native face bounds are disjoint. Partial competing outlines
    # cannot be added simply because neither covers 90% of the other.
    # Preserve the established exact-zone/niche ownership above; quarantine
    # unallocated crossing outlines rather than choosing a larger one.
    unallocated = [f for f in faces
                   if not any(_overlap(f.box, prior.box) >= 0.9 for prior in carried)]
    crossing = set()
    for i, a in enumerate(unallocated):
        for j in range(i+1,len(unallocated)):
            b = unallocated[j]
            ab, ba = _overlap(a.box,b.box), _overlap(b.box,a.box)
            if 0 < ab < 0.9 and 0 < ba < 0.9:
                crossing.update((id(a),id(b)))
    for face in sorted(faces, key=lambda f: (-f.area_m2, f.box)):
        if id(face) in crossing:
            unsure.append(face)
            continue
        if any(_overlap(face.box, f.box) >= 0.9 for f in carried + [f for f, _a, _p in left]):
            continue
        within = [z for z in done if _overlap(z.zone_pdf_pts, face.box) >= 0.9]
        if any(z.deduction_mm for z in within) or any(
                z not in within and _overlap(face.box, z.zone_pdf_pts) > 0.02 for z in loose):
            unsure.append(face)                          # the zone's openings may lie in either part, or they share an area
            continue
        area = face.area_m2 - sum(float(z.area_m2) for z in within)
        if area > 0:
            left.append((face, area, bool(within)))
    strips: dict = {}
    for face, area, part in sorted(left, key=lambda p: p[0].box):
        strips.setdefault((face.floor, round(face.box[1], 1), round(face.box[3], 1)), []).append((face, area, part))
    entries = [(own[0][0].title, tuple(f.box for f, _a, _p in own), round(sum(a for _f, a, _p in own), 4), own[0][0].height_mm,
                "rest of the wall" if own[0][2] else "" if own[0][0].on_floor else "above bench") for _key, own in sorted(strips.items())]
    entries += [(f.title, (f.box,), f.area_m2, f.height_mm, "niche back") for f in sorted(niches, key=lambda f: f.box)]
    entries += [(f.title, (f.box,), round(2 * (f.width_mm + f.height_mm) * f.recess_mm / 1e6, 4), f.height_mm, "niche sides")
                for f in sorted(niches, key=lambda f: f.box) if f.recess_mm]
    used = [f for f, _a, _p in left] + carried
    answered = [z for z in zones if z.status != "RESOLVED" and any(
        max(_overlap(f.box, z.zone_pdf_pts), _overlap(z.zone_pdf_pts, f.box)) >= 0.5
        or any(_overlap(z.zone_pdf_pts, t) >= 0.5 for t in f.tag_boxes) for f in used)]
    return entries, answered, unsure


def ceiling_allowance_from_perimeter_m(perimeter_m: float) -> float:
    """The one owner-approved 10 mm allowance, from authenticated perimeter."""
    if not isfinite(perimeter_m) or perimeter_m <= 0:
        raise ValueError("ceiling perimeter must be a positive source measurement")
    return perimeter_m * OWNER_CEILING_ALLOWANCE_MM / 1000.0


def ceiling_allowance_m2(room) -> float:
    """Apply the allowance once to the room's own wall-face perimeter."""
    return ceiling_allowance_from_perimeter_m(room.perimeter_m)


def _scope_polygon(rings):
    from shapely.geometry import Polygon

    if not rings or any(len(ring) < 4 or ring[0] != ring[-1]
                        or any(len(p) != 2 or not all(isfinite(v) for v in p) for p in ring)
                        for ring in rings):
        return None
    shape = Polygon(rings[0], rings[1:])
    return shape if shape.is_valid and not shape.is_empty and shape.area > 0 else None


def _room_scope_geometry(plan):
    """Verify the producer's own room rings against its scale and metrics."""
    if (not plan.rooms or len(plan.rooms) != len(plan.room_rings_pdf_pts)
            or len({room.box for room in plan.rooms}) != len(plan.rooms)
            or plan.scale is None or plan.scale.mm_per_point is None
            or plan.scale.scope_key != f"page:{plan.page_no}"
            or not isfinite(plan.scale.mm_per_point) or plan.scale.mm_per_point <= 0
            or not plan.scale.witness_ids):
        return None
    mm = plan.scale.mm_per_point
    try:
        rooms = tuple(_scope_polygon(rings) for rings in plan.room_rings_pdf_pts)
        if any(p is None for p in rooms):
            return None
        square_metres = (mm / 1000.0) ** 2
        # These metrics were serialized at 0.001 m² / m. Compare the
        # unrounded geometry with that representation, not a new tolerance
        # on source measurements or benchmark values.
        for room, region in zip(plan.rooms, rooms):
            if (tuple(round(v, 2) for v in region.bounds) != room.box
                    or not isfinite(room.area_m2) or room.area_m2 <= 0
                    or not isfinite(room.perimeter_m) or room.perimeter_m <= 0
                    or abs(region.area * square_metres - room.area_m2) > 0.000500001
                    or abs(region.length * mm / 1000.0 - room.perimeter_m) > 0.000500001):
                return None
        if any(a.intersection(b).area > 0 for i, a in enumerate(rooms) for b in rooms[i + 1:]):
            return None
        return rooms
    except (TypeError, ValueError, OverflowError):
        return None


def _building_scope_geometry(plan, rooms=None):
    """A centre point or a building index alone cannot own the whole room."""
    from pb_layered_plan_measurement_shadow import _unique_building_membership

    rooms = _room_scope_geometry(plan) if rooms is None else rooms
    if (rooms is None or len(plan.rooms) != len(plan.room_buildings)
            or len(plan.enclosed_m2) != len(plan.building_rings_pdf_pts)):
        return None
    try:
        buildings = tuple(_scope_polygon(rings) for rings in plan.building_rings_pdf_pts)
        square_metres = (plan.scale.mm_per_point / 1000.0) ** 2
        if any(p is None or p.interiors or not isfinite(area)
               or abs(p.area * square_metres - area) > 0.000500001
               for p, area in zip(buildings, plan.enclosed_m2)):
            return None
        if any(type(owner) is not int or not 0 <= owner < len(buildings)
               or _unique_building_membership(region, buildings) != owner
               for region, owner in zip(rooms, plan.room_buildings)):
            return None
        return rooms, buildings
    except (TypeError, ValueError, OverflowError):
        return None


def building_ceiling_rooms(plan) -> dict[int, int]:
    """{id(room): building outline index} of the rooms whose flat ceilings make one whole-building row.

    Empty unless every room lies inside exactly one closed building outline. A room named GARAGE is left out: it keeps
    its own row, as a garage ceiling is often not the house's ceiling."""
    return _owned_building_ceiling_rooms(plan, _room_scope_geometry(plan))


def _owned_building_ceiling_rooms(plan, room_shapes):
    if room_shapes is None or _building_scope_geometry(plan, rooms=room_shapes) is None:
        return {}
    return {id(r): b for r, b in zip(plan.rooms, plan.room_buildings) if not any("GARAGE" in n.upper().split() for n in r.names)}


def _explicit_raked_rooms(plan, words, room_shapes):
    """Do not turn a source-tagged raked surface into a flat building total."""
    from shapely.geometry import Point
    from pb_source_chain_bounded_room_shadow import room_tags

    blocked = set()
    for tag, bounds in room_tags(words):
        if tag not in ("[RAKED CEILING]", "[PITCHED CEILING]"):
            continue
        centre = Point((bounds[0] + bounds[2]) / 2, (bounds[1] + bounds[3]) / 2)
        owners = [id(room) for room, shape in zip(plan.rooms, room_shapes or ()) if shape.covers(centre)]
        if len(owners) != 1:
            # An unowned explicit profile cannot establish a flat rollup for
            # any building on that sheet until the scope is resolved.
            return {id(room) for room in plan.rooms}
        blocked.add(owners[0])
    return blocked


def _alone(word, words) -> bool:
    """The word is its whole line, so it labels a space; it is not part of a note."""
    return sum(1 for w in words if w[5] == word[5] and w[6] == word[6]) == 1


def open_spaces(table_rows, words, rooms):
    """[(table row, finish word)] of open spaces, such as porches, whose floor area only the plan's own table gives.

    The plan names the space with its finish straight under the name, outside every enclosed room. There must be as many
    such spaces as the table has rows of that name, all with one finish; then it does not matter which is which."""
    outside = [(str(w[4]).upper(), w) for w in words
               if not any(q[0] <= (w[0] + w[2]) / 2 <= q[2] and q[1] <= (w[1] + w[3]) / 2 <= q[3] for q in rooms)]
    finishes = [(text, w) for text, w in outside if text in _PLAN_FINISH and _alone(w, words)]
    by_name: dict[str, list] = {}
    for row in table_rows:
        name = [part for part in row.label.upper().split() if part != "AREA"][-1:]
        if name:
            by_name.setdefault(name[0], []).append(row)
    out = []
    for name, rows in sorted(by_name.items()):
        found = []
        for text, w in outside:
            if text == name:
                under = {f for f, u in finishes if -2.0 <= u[1] - w[3] <= w[3] - w[1] and w[0] <= (u[0] + u[2]) / 2 <= w[2]}
                if under:
                    found.append(under)
        if found and len(found) == len(rows) and len(set.union(*found)) == 1:
            out += [(row, next(iter(found[0]))) for row in rows]
    return out


def open_space_name(label: str) -> str:
    """The space a table row names: its last word that is not AREA ("GF PORCH AREA" -> "PORCH")."""
    parts = [part for part in label.upper().split() if part != "AREA"]
    return parts[-1] if parts else ""


def lined_ceiling_names(words) -> frozenset[str]:
    """Names of spaces whose ceiling a note on the plan says is lined: "<NAME> CEILING LINED" on one text line."""
    lines: dict[tuple, list] = {}
    for w in words:
        lines.setdefault((w[5], w[6]), []).append(w)
    out = set()
    for line in lines.values():
        text = [str(w[4]).upper() for w in sorted(line, key=lambda w: w[7])]
        out.update(text[i - 1] for i in range(1, len(text) - 1) if text[i] == "CEILING" and text[i + 1] == "LINED")
    return frozenset(out)


def pair_detail_rooms(plan_sides, detail_sides) -> dict[int, int]:
    """{detail: plan} rooms whose two sides agree: the finished side is the plan's framed side less 0 to 100 mm of lining.

    A detail room that fits two plan rooms, or a plan room that two detail rooms fit, is left out."""
    fits = [(d, p) for d, finished in enumerate(detail_sides) for p, framed in enumerate(plan_sides)
            if all(-1.0 <= f - s <= _LINING_MM for s, f in zip(finished, framed))]
    return {d: p for d, p in fits if sum(d == e for e, _q in fits) == 1 and sum(p == q for _e, q in fits) == 1}


LAYERED_PAGES_APART = f"{__name__}:measure_pages_of_file"


def measure_pages_of_file(pdf_path) -> tuple:
    """``_measure_pages`` for a process of its own."""
    from pathlib import Path

    return _measure_pages(Path(pdf_path).read_bytes())


def _measure_pages(pdf_bytes: bytes) -> tuple:
    """The pages that measure by themselves, in page order."""
    import fitz

    from pb_layered_plan_measurement_shadow import measure_layered_plan

    with fitz.open(stream=pdf_bytes, filetype="pdf") as doc:
        pages = range(1, doc.page_count + 1)
    return tuple(m for m in (measure_layered_plan(pdf_bytes, n) for n in pages) if m.status == "measured")


def publish_whole_project(pdf_bytes: bytes, *, project_id: str, workspace_id: int,
                          building_ceiling_totals: bool = False) -> LayeredPlanPublication:
    """The customer list of the one page that measures, when the drawing itself confirms the measurement.

    Anything less keeps the caller's own result: no page or several pages that measure, a printed opening size without
    its gap, or no outline that agrees with the sheet's printed area table."""
    import hashlib

    from pb_document_door_head import document_door_head_mm
    from pb_source_run_workers import MISSING, read_apart

    measured = read_apart(LAYERED_PAGES_APART, hashlib.sha256(pdf_bytes).hexdigest())
    if measured is MISSING:
        measured = _measure_pages(pdf_bytes)
    if len(measured) != 1:
        return LayeredPlanPublication("abstained", "several_pages_measure" if measured else "no_page_measures")
    plan = measured[0]
    if plan.unmatched_labels:
        return LayeredPlanPublication("abstained", "printed_opening_sizes_not_all_placed", measurement=plan)
    if not any(check["agrees"] for check in plan.printed_area_checks):
        return LayeredPlanPublication("abstained", "no_printed_area_agrees", measurement=plan)
    result = publish_layered_plan(pdf_bytes, plan.page_no, project_id=project_id, workspace_id=workspace_id,
                                  door_head_mm=document_door_head_mm(pdf_bytes),
                                  building_ceiling_totals=building_ceiling_totals)
    # The whole-project adopter replaces its prior complete customer list.
    # A partial flat-only result is not a replacement for a mixed profile.
    if building_ceiling_totals:
        incomplete = {n.get("code") for n in result.not_published}
        for reason in (_RAKED_SCOPE_REASON, _CEILING_SCOPE_REASON):
            if reason in incomplete:
                return LayeredPlanPublication("abstained", reason,
                                              not_published=result.not_published, measurement=result.measurement)
    return result


def publish_layered_plan(pdf_bytes: bytes, page_no: int, *, project_id: str, workspace_id: int,
                         door_head_mm: Optional[float] = None,
                         building_ceiling_totals: bool = False) -> LayeredPlanPublication:
    from pb_layered_plan_measurement_shadow import measure_layered_plan

    plan = measure_layered_plan(pdf_bytes, page_no, door_head_mm=door_head_mm)
    return _publish_measured_layered_plan(pdf_bytes, plan, project_id=project_id, workspace_id=workspace_id,
                                         building_ceiling_totals=building_ceiling_totals)


def _publish_measured_layered_plan(pdf_bytes, plan, *, project_id, workspace_id,
                                   building_ceiling_totals, ceiling_only=False):
    """One issuer for the full handoff and the scoped ceiling-only fallback."""
    import fitz
    from shapely.geometry import box

    from pb_customer_output_verification import verify_sealed_customer_output
    from pb_native_balanced_area_table import BALANCED, read_balanced_area_table
    from pb_quantity_takeoff_adapter import (
        CommercialMeasurementAuthority, CommercialTakeoffSourceTrace, quantities_to_takeoff_output_rows,
    )
    from pb_source_closed_run_export import seal_source_closed_run

    if plan.status != "measured":
        return LayeredPlanPublication("abstained", plan.reason, measurement=plan)
    page_no = plan.page_no
    with fitz.open(stream=pdf_bytes, filetype="pdf") as doc:
        # The workspace needs only ceiling quantities here. Avoid running
        # every elevation tile/detail reader or a second plan measurement.
        detail_rooms, zones, faces, unnamed_splashbacks = (
            ((), (), (), ()) if ceiling_only else _detail_readings(doc, plan.ceiling_height_mm))
        plan_words = doc[page_no - 1].get_text("words")
        finish_words = [(str(w[4]).upper(), (w[0] + w[2]) / 2, (w[1] + w[3]) / 2) for w in plan_words
                        if str(w[4]).upper() in _PLAN_FINISH and _alone(w, plan_words)]
        table = read_balanced_area_table(doc[page_no - 1], page_no)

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

    def issue(family, entity, value, unit, *, page, where, element, location, section, semantic, figured=(), basis="",
              scale=scale_id, extra_evidence=(), **meta):
        evidence = tuple(sorted((set(figured) or {scale}) | set(extra_evidence)))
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
        authorities[qid] = (CommercialMeasurementAuthority(method="figured_dimension", figured_dimension_ids=tuple(sorted(set(figured)))) if figured
                            else CommercialMeasurementAuthority(method="scaled_geometry", resolved_scale_id=scale,
                                                                scale_status="resolved"))

    def note(item, why):
        missing.append({"item": item, "reason": why})

    # ---- openings
    for o in plan.openings if not ceiling_only else ():
        entity = ident("opening", page_no, o.box)
        label = ident("opening_label", page_no, (*o.box, o.width_mm, o.height_mm or 0))
        kind = o.kind or "opening"
        base = dict(page=page_no, where=o.box, section="Openings", location=f"{o.label_text} ({o.wall_role} wall)",
                    figured=(label,), opening_kind=o.kind, basis=("printed opening size and paired interrupted wall-head faces"
                    if o.kind == "passage" else "printed opening size, found at one drawn gap"))
        name = kind.capitalize()
        issue("opening_count", entity, 1.0, "ea", element=f"{name} count", semantic=f"{kind}_count:{entity}", **base)
        issue("opening_width", entity, o.width_mm / 1000.0, "m", element=f"{name} width", semantic=f"{kind}_width:{entity}", **base)
        if o.height_mm is None:
            note(f"opening {o.label_text}: height, area", "no height is printed for it and it has no door swing")
            continue
        issue("opening_height", entity, o.height_mm / 1000.0, "m", element=f"{name} height", semantic=f"{kind}_height:{entity}", **base)
        issue("opening_area", entity, round(o.width_mm * o.height_mm / 1e6, 4), "m2", element=f"{name} area",
              semantic=f"{kind}_area:{entity}", **base)
    for text in plan.unmatched_labels if not ceiling_only else ():
        note(f"opening {text}", "printed size not found at exactly one gap")

    # ---- regions: floor, flat ceiling, wall faces
    tiled_details = [(n, r) for n, r in detail_rooms if n != page_no and r.status == "RESOLVED" and r.floor_finish == "TILES"]
    tiled_plan = [r for r in plan.rooms if _PLAN_FINISH.get(r.floor_finish, "?")[0] == "TILES"]
    mm = plan.scale.mm_per_point
    detail_of = pair_detail_rooms([((r.box[2] - r.box[0]) * mm, (r.box[3] - r.box[1]) * mm) for r in tiled_plan],
                                  [(d.width_mm, d.depth_mm) for _n, d in tiled_details])
    page_rooms = [r for n, r in detail_rooms if n == page_no and r.status == "RESOLVED"]
    height_witnesses = tuple({**asdict(w), "source_sha256": digest, "source_page": str(w.page_no)}
                             for w in plan.ceiling_height_witnesses)
    owned_height = (bool(height_witnesses) and {w["height_mm"] for w in height_witnesses} == {plan.ceiling_height_mm}
                    and {w["page_no"] for w in height_witnesses} == set(plan.ceiling_height_pages))
    room_shapes = _room_scope_geometry(plan) if building_ceiling_totals else None
    raked_rooms = _explicit_raked_rooms(plan, plan_words, room_shapes) if building_ceiling_totals else set()
    in_building = (_owned_building_ceiling_rooms(plan, room_shapes) if building_ceiling_totals and owned_height
                   and not raked_rooms else {})
    if building_ceiling_totals and not in_building:
        if raked_rooms:
            missing.append({"item": "whole-building ceilings", "code": _RAKED_SCOPE_REASON,
                            "reason": "an explicitly raked ceiling requires independent profile measurement"})
        elif plan.ceiling_height_mm is not None and (not owned_height or room_shapes is None):
            missing.append({"item": "whole-building ceilings", "code": _CEILING_SCOPE_REASON,
                            "reason": "independent height or room-boundary witness unavailable"})
        else:
            note("whole-building ceilings", "a room is not inside exactly one closed building outline, so each room keeps its own row")

    room_indices = {id(r): i for i, r in enumerate(plan.rooms)}

    def room_scope(r):
        index = room_indices[id(r)]
        return {"room_entity_id": ident("room", page_no, r.box), "source_bbox_pdf_pts": r.box,
                "wall_face_rings_pdf_pts": plan.room_rings_pdf_pts[index],
                "measured_area_m2": r.area_m2, "perimeter_m": r.perimeter_m,
                "allowance_m2": ceiling_allowance_m2(r)}

    def ceiling_receipt(members, *, building=None, excluded=()):
        """The exact source member surfaces and calculation inputs, not values from another floor total."""
        proof = {"source_sha256": digest, "source_page": str(page_no), "document_id": document_id,
                 "revision_id": revision_id, "viewport_id": f"page-{page_no}",
                 "source_scale_id": scale_id, "scale_witness_ids": plan.scale.witness_ids,
                 "mm_per_point": plan.scale.mm_per_point, "ceiling_height_mm": plan.ceiling_height_mm,
                 "source_height_witnesses": height_witnesses,
                 "owner_allowance_mm": OWNER_CEILING_ALLOWANCE_MM,
                 "members": tuple(sorted((room_scope(r) for r in members), key=lambda item: item["room_entity_id"]))}
        if building is not None:
            proof.update(outline_rings_pdf_pts=plan.building_rings_pdf_pts[building],
                         measured_outline_area_m2=plan.enclosed_m2[building],
                         printed_outline_area_check=(plan.printed_area_checks[building]
                                                     if len(plan.printed_area_checks) == len(plan.enclosed_m2) else None),
                         separately_measured_members=tuple(sorted((room_scope(r) for r in excluded),
                                                                  key=lambda item: item["room_entity_id"])))
        return proof, stable_contract_id("layered_ceiling_source_scope", proof, digest_chars=32)

    for r in plan.rooms:
        entity = ident("room", page_no, r.box)
        where = r.where
        base = dict(page=page_no, where=r.box, location=where, basis=FRAME_BASIS)
        if not building_ceiling_totals and not ceiling_only:
            issue("floor_area", entity, r.area_m2, "m2", element="Floor area (frame)", section="Floors",
                  semantic=f"floor_area:{entity}", **base)
        if plan.ceiling_height_mm is None:
            note(f"{where}: ceiling" if ceiling_only else f"{where}: ceiling, wall faces",
                 "the set prints no single ceiling height")
        else:
            if not building_ceiling_totals:
                issue("ceiling_lining", entity, r.area_m2, "m2", element="Flat ceiling area (frame)", section="Ceilings",
                      semantic=f"ceiling_lining:{entity}", ceiling_height_mm=plan.ceiling_height_mm, **base)
            elif id(r) in raked_rooms:
                note(f"{where}: ceiling", "source expressly marks a raked ceiling; independent pitch and profile required")
            elif not owned_height or room_shapes is None:
                note(f"{where}: ceiling", "independent height or room-boundary witness unavailable")
            elif id(r) not in in_building:
                extra = ceiling_allowance_m2(r)
                proof, proof_id = ceiling_receipt((r,))
                issue("ceiling_lining", entity, round(r.area_m2 + extra, 3), "m2",
                      element="Flat ceiling area (frame, plus allowance)", section="Ceilings",
                      semantic=f"ceiling_lining:{entity}", ceiling_height_mm=plan.ceiling_height_mm,
                      **{**base, "basis": FRAME_BASIS + ALLOWANCE_BASIS}, measured_area_m2=r.area_m2,
                      owner_allowance_mm=OWNER_CEILING_ALLOWANCE_MM, allowance_m2=round(extra, 3), perimeter_m=r.perimeter_m,
                      source_layered_ceiling_scope=proof, source_layered_ceiling_scope_id=proof_id, extra_evidence=(proof_id,))
            if ceiling_only:
                continue
            if r.wall_face_net_m2 is None:
                note(f"{where}: net wall faces", "an opening in this room has no height")
            else:
                issue("wall_net_area", entity, r.wall_face_net_m2, "m2", element="Net wall faces inside room (frame)",
                      section="Walls", semantic=f"wall_net_area:{entity}", ceiling_height_mm=plan.ceiling_height_mm, **base)

    def finish(entity, value, code, *, page, where, location, figured=(), basis, **meta):
        issue("floor_finish_area", entity, value, "m2", page=page, where=where,
              element="Floor finish area" if figured and code[0] in ("VINYL", "TILES") else f"Floor finish area ({code[0]})",
              location=location, section="Floor finishes", figured=figured, basis=basis,
              semantic=f"floor_finish_area:{entity}:{code[0]}:{code[1]}", canonical_floor_id=entity, finish_code=code[0],
              semantic_finish=code[1], finish_system=code[2] if figured else code[1], **meta)

    # printed finished sizes first; each stands for its room and for the cupboards of the same finish inside its rectangle
    covered: set = set()
    floor_in_finish: set = set()
    for d, p in sorted(detail_of.items()):
        n, detail = tiled_details[d]
        room = tiled_plan[p]
        inside = [q for q in tiled_plan if box(*room.box).buffer(0.5).contains(box(*q.box))]
        covered.update(q.box for q in inside)
        finish(ident("floor_finish", n, detail.room_rect_pdf_pts), float(detail.area_m2), _PLAN_FINISH["TILES"], page=n,
               where=detail.room_rect_pdf_pts, location=room.where + (" (cupboard included)" if len(inside) > 1 else ""),
               figured=(ident("figured_room", n, detail.room_rect_pdf_pts),), basis="printed finished room size")
    for d, (n, detail) in enumerate(tiled_details):
        if d not in detail_of:
            note(f"tiled room {detail.width_mm:.0f} x {detail.depth_mm:.0f} (page {n}): printed size",
                 "does not fit exactly one tiled room of the plan; the plan's own measurement is used")
    for d in page_rooms:
        rect = box(*d.room_rect_pdf_pts)
        inside = [q for q in plan.rooms if rect.buffer(0.5).contains(box(*q.box))]
        named = [q for q in inside if q.floor_finishes]
        if (len(inside) > 1 and len(named) == 1 and not covered & {q.box for q in inside}
                and {q.floor_finish for q in inside} <= {named[0].floor_finish, None} and named[0].floor_finish in _PLAN_FINISH
                and abs(float(d.area_m2) / sum(q.area_m2 for q in inside) - 1) <= 0.03):
            covered.update(q.box for q in inside)
            finish(ident("floor_finish", page_no, named[0].box), float(d.area_m2), _PLAN_FINISH[named[0].floor_finish],
                   page=page_no, where=d.room_rect_pdf_pts, location=f"{named[0].where} (robe or cupboard included)",
                   figured=(ident("figured_room", page_no, d.room_rect_pdf_pts),), basis="printed room size, cupboards included")
    for r in plan.rooms if not ceiling_only else ():
        if r.box in covered:
            continue
        code = _PLAN_FINISH.get(r.floor_finish)
        if code is None:
            note(f"{r.where} {r.area_m2:.2f} m2: floor finish",
                 "two finishes are printed in one open region" if len(r.floor_finishes) > 1
                 else f"{r.floor_finish.lower()} has no customer finish row" if r.floor_finish
                 else "no finish is printed in it and its floor pattern matches no labelled room")
            continue
        printed = r.sides_mm is not None and r.sides_printed
        finish(ident("floor_finish", page_no, r.box), r.area_m2, code, page=page_no, where=r.box, location=r.where,
               figured=(ident("figured_room", page_no, r.box),) if printed else (),
               basis=("both sides are printed on the plan" if printed else FRAME_BASIS)
               + ("" if r.floor_finishes else f"; finish read from the floor pattern shared by every {code[0]} room")
               + ("; this row is also the room's floor area (one row per measured surface)" if building_ceiling_totals else ""),
               **({"floor_area_entity_id": ident("room", page_no, r.box)} if building_ceiling_totals else {}))
        floor_in_finish.add(r.box)
    # one row per measured surface (with the switch on): a room's floor area is issued on its own only when no floor
    # finish row already carries the same measurement of the same room
    for r in plan.rooms if building_ceiling_totals and not ceiling_only else ():
        # The detail and combined-room branches have already issued the
        # finished surface for their exact plan-room membership in covered.
        # The original frame remains in plan.rooms for geometry and wall/
        # ceiling calculations; do not sell a second floor measurement.
        if r.box not in floor_in_finish and r.box not in covered:
            issue("floor_area", ident("room", page_no, r.box), r.area_m2, "m2", element="Floor area (frame)",
                  section="Floors", semantic=f"floor_area:{ident('room', page_no, r.box)}", page=page_no, where=r.box,
                  location=r.where, basis=FRAME_BASIS)

    spaces = open_spaces(table.rows if table.status == BALANCED else (), plan_words, [q.box for q in plan.rooms])
    buildings = sorted(set(in_building.values()))
    for number in buildings if plan.ceiling_height_mm is not None else ():
        members = [r for r in plan.rooms if in_building.get(id(r)) == number]
        own = sorted(ident("room", page_no, r.box) for r in members)
        entity = stable_contract_id("layered_plan_building_ceiling", {"source": digest, "page": page_no, "rooms": own},
                                    digest_chars=32)
        where = (min(r.box[0] for r in members), min(r.box[1] for r in members),
                 max(r.box[2] for r in members), max(r.box[3] for r in members))
        kept = [r for r, b in zip(plan.rooms, plan.room_buildings) if b == number and id(r) not in in_building]
        location = (f"Building {number + 1} of {len(plan.enclosed_m2)}, {len(members)} room{'' if len(members) == 1 else 's'}"
                    + (", " + ", ".join(sorted(r.where for r in kept)) + " left out" if kept else ""))
        measured = fsum(r.area_m2 for r in members)
        extra = fsum(ceiling_allowance_m2(r) for r in members)
        proof, proof_id = ceiling_receipt(members, building=number, excluded=kept)
        issue("ceiling_lining", entity, round(measured + extra, 3), "m2",
              element="Flat ceiling area, whole building (frame, plus allowance)", section="Ceilings",
              semantic=f"ceiling_lining:{entity}", page=page_no, where=where, location=location,
              ceiling_height_mm=plan.ceiling_height_mm,
              basis=FRAME_BASIS + "; the sum of the rooms inside one closed building outline" + ALLOWANCE_BASIS,
              member_room_entity_ids=own, member_rooms=sorted(r.where for r in members), measured_area_m2=round(measured, 3),
              owner_allowance_mm=OWNER_CEILING_ALLOWANCE_MM, allowance_m2=round(extra, 3),
              perimeter_m=round(fsum(r.perimeter_m for r in members), 3),
              source_layered_ceiling_scope=proof, source_layered_ceiling_scope_id=proof_id, extra_evidence=(proof_id,))

    placed = {f"p{page_no}:b{int(w[5])}:l{int(w[6])}:w{int(w[7])}": w for w in plan_words}
    for row, word in spaces if not ceiling_only else ():
        own = [placed[i] for i in row.word_ids]
        where = (min(w[0] for w in own), min(w[1] for w in own), max(w[2] for w in own), max(w[3] for w in own))
        finish(ident("open_floor", page_no, where), float(row.amount_m2), _PLAN_FINISH[word], page=page_no, where=where,
               location=row.label.removesuffix(" AREA").capitalize(), figured=(ident("area_table_row", page_no, where),),
               basis="area printed in the plan's own area table; finish printed under the space's name")
    # open spaces whose ceiling the plan says is lined ("ALFRESCO CEILING LINED WITH ..."): with the switch on, the
    # ceiling is the same printed area as the floor, as only the table measures a space no walls enclose
    lined = lined_ceiling_names(plan_words) if building_ceiling_totals else frozenset()
    for row, _word in spaces:
        name = open_space_name(row.label)
        if name not in lined:
            if building_ceiling_totals:
                note(f"{row.label.removesuffix(' AREA').capitalize()}: ceiling", "the plan prints no lined-ceiling note for this space")
            continue
        own = [placed[i] for i in row.word_ids]
        where = (min(w[0] for w in own), min(w[1] for w in own), max(w[2] for w in own), max(w[3] for w in own))
        entity = ident("open_ceiling", page_no, where)
        issue("ceiling_lining", entity, float(row.amount_m2), "m2", element="Ceiling area (open space)", section="Ceilings",
              semantic=f"ceiling_lining:{entity}", page=page_no, where=where,
              location=row.label.removesuffix(" AREA").capitalize(), figured=(ident("area_table_row", page_no, where),),
              basis=f"area printed in the plan's own area table; the plan prints '{name} CEILING LINED'; no wall-face "
                    "allowance, as no walls enclose the space")
    outside = sorted(word for word, x, y in finish_words
                     if not any(q.box[0] <= x <= q.box[2] and q.box[1] <= y <= q.box[3] for q in plan.rooms))
    if not ceiling_only and len(outside) > len(spaces):
        note(f"{len(outside)} floor finish words outside every enclosed room ({', '.join(sorted(set(outside))).lower()}), "
             f"{len(spaces)} of them measured",
             "open areas such as porches have no enclosing walls to measure to, and the plan's area table does not settle them")
    # ---- wall tiles
    answered_by_face = set()
    for n in sorted({n for n, _f in faces}):
        entries, answered, unsure = faces_left_out([z for m, z in zones if m == n], [f for m, f in faces if m == n])
        answered_by_face.update((n, z) for z in answered)
        for title, boxes, area, height_mm, what in entries:
            where = (min(b[0] for b in boxes), min(b[1] for b in boxes), max(b[2] for b in boxes), max(b[3] for b in boxes))
            sides = what == "niche sides"
            entity = ident("niche_sides" if sides else "tiled_face", n, where)
            issue("wall_finish_area", entity, area, "m2", page=n, where=where, element="Wall tile area",
                  location=f"{title or f'page {n}'} ({what})" if what in ("rest of the wall", "niche back", "niche sides") else
                  f"{title or f'page {n}'} ({what + ', ' if what else ''}{height_mm:.0f} high)",
                  section="Wall finishes", semantic=f"wall_finish_area:{entity}:TILES:TILED",
                  scale=ident("tile_sheet_scale", n, (next(f for m, f in faces if m == n).scale,)),
                  basis="distance round the niche x its depth as drawn in section and on plan" if sides else
                  "the tiled face as drawn, at the sheet scale its printed lengths prove; doors, cabinets and windows left out",
                  finish_code="TILES", semantic_finish="TILED", finish_system="TILED")
        for face in unsure:
            note(f"wall tiles, {face.title or 'sheet'} (page {n})", "drawn tiles share their area with a measured zone and cannot be told apart")
    for n in unnamed_splashbacks:
        note(f"splashback (page {n})", "a splashback is marked but the sheet does not say what it is made of")
    for n, z in zones:
        if (n, z) in answered_by_face:
            continue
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

    if not quantities:
        return LayeredPlanPublication("abstained", "no_measured_layered_quantities",
                                      not_published=tuple(missing), measurement=plan)
    sealed = seal_source_closed_run(tuple(quantities), project_id=project_id, traces_by_quantity_id=traces)
    by_run: dict[str, list[QuantityEvidence]] = {}
    for quantity in quantities:
        by_run.setdefault(_RUN_NAMES.get(quantity.family, quantity.family), []).append(quantity)
    family_runs = tuple((name, seal_source_closed_run(tuple(own), project_id=project_id, traces_by_quantity_id=traces))
                        for name, own in sorted(by_run.items()))
    rows = tuple(quantities_to_takeoff_output_rows(
        tuple(quantities), traces_by_quantity_id=traces, authorities_by_quantity_id=authorities))
    checked = verify_sealed_customer_output(sealed, rows)
    if set(checked.verified_quantity_ids) != {q.quantity_id for q in quantities} or len(rows) != len(quantities):
        raise RuntimeError("sealed quantities and customer rows do not match one to one")
    return LayeredPlanPublication("published", "owner_requested_publication", tuple(quantities), sealed, rows,
                                  tuple(missing), plan, family_runs)


def project_scoped_layered_ceiling_rows(source_path, *, source_sha256, source_scope,
                                        selected_page_indices, project_id, workspace_id):
    """Recover the same automatic building ceiling totals for workspace review.

    Only the positively admitted floor-plan page is measured. The caller must
    be the empty-ceiling fallback; this function cannot replace another source
    authority. Every returned row is from the same existing sealed issuer.
    """
    from pathlib import Path
    from pb_customer_output_verification import verify_sealed_customer_output
    from pb_document_door_head import document_door_head_mm
    from pb_layered_plan_measurement_shadow import measure_layered_plan
    from pb_source_floor_plan_page_scope import FLOOR_PLAN, NOT_FLOOR_PLAN, SourceFloorPlanPageScope

    if not isinstance(source_scope, SourceFloorPlanPageScope):
        return ()
    selected = tuple(selected_page_indices)
    if selected != source_scope.selected_page_indices:
        return ()
    floors = tuple(d for d in source_scope.decisions if d.classification == FLOOR_PLAN)
    if len(floors) != 1 or tuple(source_scope.floor_plan_page_indices) != (floors[0].page_index,):
        return ()
    floor = floors[0]
    views = set(floor.view_types) | set(floor.viewport_types)
    if (floor.page_index not in selected or views - {"floor_plan", "legend"}
            or (floor.is_mixed_sheet and "legend" not in views)):
        return ()
    payload = Path(source_path).read_bytes()
    if sha256(payload).hexdigest() != source_sha256:
        return ()
    plan = measure_layered_plan(payload, floor.page_index + 1, door_head_mm=document_door_head_mm(payload))
    vertical_pages = {d.page_index + 1 for d in source_scope.decisions
                      if d.classification == NOT_FLOOR_PLAN and d.page_index in selected
                      and d.sheet_role in {"elevation", "section"}
                      and not ((set(d.view_types) | set(d.viewport_types)) - {"elevation", "section", "legend"})}
    if (plan.status != "measured" or plan.page_no != floor.page_index + 1 or plan.unmatched_labels
            or not any(c["agrees"] for c in plan.printed_area_checks) or not plan.ceiling_height_witnesses
            or not set(plan.ceiling_height_pages) <= vertical_pages):
        return ()
    result = _publish_measured_layered_plan(payload, plan, project_id=project_id, workspace_id=workspace_id,
                                           building_ceiling_totals=True, ceiling_only=True)
    if (result.status != "published" or result.sealed_run is None
            or any(n.get("code") in (_RAKED_SCOPE_REASON, _CEILING_SCOPE_REASON) for n in result.not_published)):
        return ()
    checked = verify_sealed_customer_output(result.sealed_run, result.customer_rows)
    if (set(result.sealed_run.source_sha256s) != {source_sha256}
            or set(checked.verified_quantity_ids) != {q.quantity_id for q in result.quantities}
            or checked.customer_row_count != len(result.quantities)
            or any(q.family != "ceiling_lining" for q in result.quantities)
            or any(row.get("quantity_status") != "To review" or row.get("quantity_family") != "ceiling_lining"
                   or str(row.get("source_page")) != str(floor.page_index + 1) for row in result.customer_rows)):
        raise RuntimeError("layered ceiling application review scope mismatch")
    return tuple(result.customer_rows)


__all__ = ["FRAME_BASIS", "LayeredPlanPublication", "pair_tiled_floors", "publish_layered_plan",
           "publish_whole_project", "project_scoped_layered_ceiling_rows"]
