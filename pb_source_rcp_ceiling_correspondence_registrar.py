"""Generic RCP ceiling correspondence registrar (boundary B → registered ceiling consumer).

Mints ``SourceCrossViewCeilingCorrespondenceRecord`` receipts for the registered ceiling consumer from the original
source bytes alone, with no named job, room, page, coordinate or value:

1. every sheet of the set that qualifies as a reflected ceiling plan yields closed ceiling regions and figured bays
   (``pb_source_rcp_closed_ceiling_region_producer``), each with one legend-defined material and height;
2. every other sheet is registered to that RCP by its own linework (and its own authenticated scale), and the RCP
   regions take figured width and depth from dimension lines ending on their faces;
3. a room offered by the caller (its rectangle on its own plan page) receives a receipt only when that page is one
   of the registered sheets and the room's rectangle coincides, side by side within the accepted plan/RCP drafting
   offset, with exactly one figured RCP extent mapped onto that page.

The receipt's area is the figured width x depth; the floor area of the room is never read. Nothing here publishes a
quantity: the consumer decides. Returned receipts are held weakly by the registry, so the caller keeps them alive.
"""
from __future__ import annotations

import hashlib
import math
import threading
from dataclasses import dataclass, field
from pathlib import Path

from pb_migration_contracts import EvidenceResolutionStatus, stable_contract_id
from pb_source_rcp_closed_ceiling_region_producer import (
    _PLAN_RCP_OFFSET_MAX_MM,
    MM_PER_PT_AT_FULL_SIZE,
    STATUS_ABSTAINED,
    STATUS_RESOLVED,
    FiguredCeilingExtent,
    OtherSheet,
    RcpCeilingRegion,
    _is_external,
    bind_figured_extents,
    defined_codes,
    discover_rcp_ceiling_regions,
    drawing_scale,
    reference_datums,
    register_sheet,
    tick_dimension_segments,
    to_display_space,
)
from pb_source_run_workers import MISSING, read_apart

RESOLVED_REASON = "source_rcp_ceiling_correspondence_resolved"


@dataclass(frozen=True)
class _Mapped:
    extent: FiguredCeilingExtent
    rcp_page_no: int
    rcp_native_box: tuple[float, float, float, float]
    target_native_box: tuple[float, float, float, float]
    material_description: str
    target_mm_per_pt: float


@dataclass(frozen=True)
class _Registered:
    """A plan page registered to an RCP: RCP display = target display * k + (dx, dy)."""
    rcp_page_no: int
    dx: float
    dy: float
    k: float
    target_matrix: tuple[float, ...]
    regions: tuple[RcpCeilingRegion, ...]
    codes: dict
    rcp_mm_per_pt: float


@dataclass(frozen=True)
class RcpSetEvidence:
    source_sha256: str
    rcp_pages: tuple[int, ...]
    by_target_page: dict  # target page no -> tuple[_Mapped, ...]
    registered: dict = field(default_factory=dict)  # target page no -> tuple[_Registered, ...]


_CACHE: dict[str, RcpSetEvidence] = {}
_LOCK = threading.Lock()


def _native_box(display_box, matrix) -> tuple[float, float, float, float]:
    import fitz

    inv = ~fitz.Matrix(matrix)
    x0, y0, x1, y1 = display_box
    pts = [fitz.Point(x, y) * inv for x, y in ((x0, y0), (x1, y1))]
    return (round(min(p.x for p in pts), 3), round(min(p.y for p in pts), 3),
            round(max(p.x for p in pts), 3), round(max(p.y for p in pts), 3))


RCP_SET_EVIDENCE_APART = f"{__name__}:rcp_set_evidence_of_file"


def rcp_set_evidence_of_file(pdf_path) -> RcpSetEvidence:
    """``rcp_set_evidence`` for a process of its own."""
    return rcp_set_evidence(Path(pdf_path).read_bytes())


def rcp_set_evidence(source_bytes: bytes) -> RcpSetEvidence:
    """Figured RCP ceiling extents of a whole source set, keyed by the plan page they map onto (cached by SHA)."""
    import fitz

    from pb_figured_dimension_evidence import extract_dimension_evidence_bundle

    sha = hashlib.sha256(source_bytes).hexdigest()
    with _LOCK:
        if sha in _CACHE:
            return _CACHE[sha]
    read = read_apart(RCP_SET_EVIDENCE_APART, sha)
    if read is not MISSING:
        with _LOCK:
            return _CACHE.setdefault(sha, read)
    doc = fitz.open(stream=source_bytes, filetype="pdf")
    try:
        pages = []
        for i, page in enumerate(doc):
            matrix = page.rotation_matrix
            words, drawings = to_display_space(page.get_text("words"), page.get_drawings(), matrix)
            pages.append((i + 1, page, matrix, words, drawings))
        rcp = []
        for no, _page, matrix, words, drawings in pages:
            regions = discover_rcp_ceiling_regions(words, drawings)
            if regions:
                rcp.append((no, matrix, words, drawings, regions))
        by_target: dict[int, list[_Mapped]] = {}
        registered: dict[int, list[_Registered]] = {}
        if rcp:
            sheets = {}
            for no, page, matrix, words, drawings in pages:
                obs = []
                for o in extract_dimension_evidence_bundle(page, page_num=no).observations:
                    if o.endpoints and o.value is not None:
                        ends = tuple(tuple(fitz.Point(*e) * matrix) for e in o.endpoints)
                        obs.append(_Obs(float(o.value), ends, str(o.dimension_id)))
                obs += list(tick_dimension_segments(words, drawings))
                sheets[no] = (OtherSheet(f"page:{no}", drawings, tuple(obs), drawing_scale(words), tuple(words)), matrix)
            for rcp_no, rcp_matrix, rcp_words, rcp_drawings, regions in rcp:
                others = [sheet for no, (sheet, _m) in sheets.items() if no != rcp_no]
                codes = defined_codes(rcp_words)
                extents = [e for e in bind_figured_extents(regions, others, reference_datums(rcp_words, rcp_drawings))
                           if e.status == STATUS_RESOLVED and e.figured_box_pdf_pts is not None]
                for no, (sheet, matrix) in sheets.items():
                    if no == rcp_no:
                        continue
                    reg = register_sheet(regions, sheet)
                    if reg is None:
                        continue
                    registered.setdefault(no, []).append(_Registered(
                        rcp_no, reg.dx, reg.dy, reg.k, tuple(matrix), tuple(regions), dict(codes),
                        MM_PER_PT_AT_FULL_SIZE * regions[0].scale))
                    for e in extents:
                        x0, y0, x1, y1 = e.figured_box_pdf_pts
                        on_sheet = ((x0 - reg.dx) / reg.k, (y0 - reg.dy) / reg.k,
                                    (x1 - reg.dx) / reg.k, (y1 - reg.dy) / reg.k)
                        by_target.setdefault(no, []).append(_Mapped(
                            e, rcp_no, _native_box(e.figured_box_pdf_pts, rcp_matrix), _native_box(on_sheet, matrix),
                            codes.get(e.region.material_code or "", ""),
                            MM_PER_PT_AT_FULL_SIZE * e.region.scale * reg.k))
        evidence = RcpSetEvidence(sha, tuple(r[0] for r in rcp), {k: tuple(v) for k, v in by_target.items()},
                                  {k: tuple(v) for k, v in registered.items()})
    finally:
        doc.close()
    with _LOCK:
        return _CACHE.setdefault(sha, evidence)


@dataclass(frozen=True)
class _Obs:
    value: float
    endpoints: tuple
    dimension_id: str


def _rect(polygon_pdf_pts) -> tuple[float, float, float, float] | None:
    pts = [(float(x), float(y)) for x, y in polygon_pdf_pts]
    if len(pts) > 4 and pts[0] == pts[-1]:
        pts = pts[:-1]
    if len(pts) < 4:
        return None
    if len(pts) == 4:
        xs, ys = sorted({round(x, 3) for x, _ in pts}), sorted({round(y, 3) for _, y in pts})
        if len(xs) != 2 or len(ys) != 2:
            return None
        return (xs[0], ys[0], xs[1], ys[1])
    from shapely.geometry import Polygon, box as shapely_box
    poly = Polygon(pts)
    if not poly.is_valid or poly.area <= 0:
        return None
    bounds = poly.bounds
    if not poly.equals(shapely_box(*bounds)):
        return None
    return tuple(round(float(v), 3) for v in bounds)


def match_room(evidence: RcpSetEvidence, *, target_page_no: int, room_polygon_pdf_pts) -> _Mapped | None:
    """The one figured RCP extent whose rectangle coincides with the room's rectangle on its own page: every side
    within the accepted plan/RCP drafting offset (owner ruling, 4 Dec: the figured plan size governs)."""
    room = _rect(room_polygon_pdf_pts)
    if room is None:
        return None
    hits = [m for m in evidence.by_target_page.get(int(target_page_no), ())
            if all(abs(a - b) <= _PLAN_RCP_OFFSET_MAX_MM / m.target_mm_per_pt
                   for a, b in zip(m.target_native_box, room, strict=True))]
    keys = {(m.rcp_page_no, m.extent.figured_box_pdf_pts) for m in hits}
    return hits[0] if len(keys) == 1 else None


# --------------------------------------------------------------------------- ceiling over an authenticated footprint
#
# Owner rule (4 Dec): the internal ceiling's horizontal area is the internal floor area of the same room or section.
# The caller supplies the room's authenticated finished-wall-face footprint (its polygon on its own plan page and,
# optionally, its authenticated area); the RCP is not re-measured for extent. The RCP supplies the ceiling material,
# height and its documented exceptions: a ceiling region boundary dividing the footprint between different
# ceilings, or a void (a hole in a ceiling region). Plan/RCP drafting differences up to the accepted offset are
# ignored: they are judged on the footprint shrunk by that offset.

FOOTPRINT_SINGLE = "ceiling_follows_authenticated_floor_footprint"
FOOTPRINT_PARTITIONED = "ceiling_partitioned_by_documented_rcp_regions"
_MIN_PART_M2 = 0.1
_MIN_COVERAGE = 0.98


@dataclass(frozen=True)
class CeilingPart:
    material_code: str
    material_description: str
    ceiling_height_mm: float
    polygon_pdf_pts: tuple[tuple[float, float], ...]  # on the footprint's own page (native coordinates)
    share: float  # of the footprint's horizontal area
    horizontal_area_m2: float | None  # share x the caller's authenticated footprint area, when given


@dataclass(frozen=True)
class FootprintCeilingAssignment:
    status: str
    reason: str
    rcp_page_no: int | None = None
    parts: tuple[CeilingPart, ...] = ()
    footprint_area_m2: float | None = None
    detail: tuple[str, ...] = ()


def _to_rcp(reg: _Registered, polygon_pdf_pts):
    import fitz
    from shapely.geometry import Polygon

    m = fitz.Matrix(reg.target_matrix)
    pts = []
    for x, y in polygon_pdf_pts:
        p = fitz.Point(float(x), float(y)) * m
        pts.append((p.x * reg.k + reg.dx, p.y * reg.k + reg.dy))
    return Polygon(pts)


def _from_rcp(reg: _Registered, geom) -> tuple[tuple[float, float], ...]:
    import fitz

    inv = ~fitz.Matrix(reg.target_matrix)
    out = []
    for x, y in list(geom.exterior.coords)[:-1]:
        p = fitz.Point((x - reg.dx) / reg.k, (y - reg.dy) / reg.k) * inv
        out.append((round(p.x, 3), round(p.y, 3)))
    return tuple(out)


def assign_ceiling_to_footprint(evidence: RcpSetEvidence, *, target_page_no: int, room_polygon_pdf_pts,
                                footprint_area_m2: float | None = None) -> FootprintCeilingAssignment:
    """Ceiling material(s) and height(s) over one authenticated room/section footprint.

    * The footprint's page must register to exactly one RCP of the set (wall-stroke registration).
    * The footprint, mapped onto the RCP and shrunk by the accepted drafting offset (its core), must lie inside
      the RCP's closed ceiling regions (at least 98 %); a hole of a region inside the core is a documented void
      and is reported, never silently included or deducted.
    * Every region the core enters (by at least 0.1 m2) gives one material and height: its own single mark, or,
      in an open region with several marks, the one distinct internal mark inside the footprint. Several marks
      inside the footprint without a drawn region boundary between them are not divided artificially.
    * One ceiling: the whole footprint, share 1 (its area is the caller's footprint area). Several: the footprint
      is partitioned along the RCP region boundaries; parts are disjoint and their shares sum to 1.
    """
    from shapely.geometry import Point, Polygon
    from shapely.ops import unary_union

    if footprint_area_m2 is not None and (
        type(footprint_area_m2) not in (int, float)
        or not math.isfinite(footprint_area_m2)
        or footprint_area_m2 <= 0
    ):
        return FootprintCeilingAssignment(STATUS_ABSTAINED, "invalid_footprint_area_m2")
    regs = evidence.registered.get(int(target_page_no), ())
    if len(regs) != 1:
        return FootprintCeilingAssignment(
            STATUS_ABSTAINED, "target_page_not_registered_to_an_rcp" if not regs else "target_page_registers_to_several_rcps")
    reg = regs[0]
    try:
        foot = _to_rcp(reg, room_polygon_pdf_pts)
    except (TypeError, ValueError):
        return FootprintCeilingAssignment(STATUS_ABSTAINED, "footprint_polygon_invalid", reg.rcp_page_no)
    if not foot.is_valid or foot.area <= 0:
        return FootprintCeilingAssignment(STATUS_ABSTAINED, "footprint_polygon_invalid", reg.rcp_page_no)
    pt_m2 = (reg.rcp_mm_per_pt / 1000.0) ** 2
    offset_pt = _PLAN_RCP_OFFSET_MAX_MM / reg.rcp_mm_per_pt
    core = foot.buffer(-offset_pt, join_style=2)
    if core.is_empty or core.area * pt_m2 < _MIN_PART_M2:
        core = foot  # too small to shrink: judge the footprint itself
    shells = [(r, Polygon(r.ring_pdf_pts), [Polygon(h) for h in r.hole_rings_pdf_pts]) for r in reg.regions]
    for _r, _shell, holes in shells:
        for hole in holes:
            if hole.intersection(core).area * pt_m2 >= _MIN_PART_M2:
                return FootprintCeilingAssignment(STATUS_ABSTAINED, "ceiling_void_within_footprint", reg.rcp_page_no,
                                                  detail=(f"void_m2:{round(hole.intersection(foot).area * pt_m2, 4)}",))
    covered = unary_union([shell for _r, shell, _h in shells]).intersection(core).area
    if covered < _MIN_COVERAGE * core.area:
        return FootprintCeilingAssignment(STATUS_ABSTAINED, "footprint_not_covered_by_rcp_ceiling", reg.rcp_page_no,
                                          detail=(f"coverage:{round(covered / core.area, 4)}",))
    pieces: dict[tuple[str, float], list] = {}
    for region, shell, _holes in shells:
        if shell.intersection(core).area * pt_m2 < _MIN_PART_M2:
            continue  # a drafting sliver of a neighbouring region
        piece = shell.intersection(foot)
        if region.status == STATUS_RESOLVED and region.material_code:
            key = (region.material_code, float(region.ceiling_height_mm))
        else:
            inside = {(m.code, m.height_mm) for m in region.marks
                      if piece.contains(Point((m.code_bbox[0] + m.code_bbox[2]) / 2, (m.code_bbox[1] + m.code_bbox[3]) / 2))
                      and not _is_external(reg.codes.get(m.code, ""))}
            if len(inside) != 1:
                return FootprintCeilingAssignment(
                    STATUS_ABSTAINED, "no_ceiling_mark_for_footprint_part" if not inside
                    else "multiple_ceiling_marks_without_documented_division", reg.rcp_page_no)
            key = next(iter(inside))
        pieces.setdefault(key, []).append(piece)
    if not pieces:
        return FootprintCeilingAssignment(STATUS_ABSTAINED, "footprint_not_covered_by_rcp_ceiling", reg.rcp_page_no)
    # One physical footprint with one ceiling specification is one ceiling.
    # RCP ink may subdivide its presentation into separate patches (e.g.
    # repeated labels or structural drafting bands). Do not require a new
    # internal dividing line or a connected union of those patches. The
    # coverage, void and conflicting-mark checks above still apply.
    if len(pieces) == 1:
        code, height = next(iter(pieces))
        description = reg.codes.get(code, "")
        if not description or _is_external(description) or not math.isfinite(height) or height <= 0:
            return FootprintCeilingAssignment(STATUS_ABSTAINED, "invalid_ceiling_specification", reg.rcp_page_no)
        part = CeilingPart(code, description, float(height), _from_rcp(reg, foot),
                           1.0, None if footprint_area_m2 is None else float(footprint_area_m2))
        return FootprintCeilingAssignment(STATUS_RESOLVED, FOOTPRINT_SINGLE,
                                          reg.rcp_page_no, (part,),
                                          None if footprint_area_m2 is None else float(footprint_area_m2))
    merged = {k: unary_union(v) for k, v in pieces.items()}
    total = sum(g.area for g in merged.values())
    if not math.isfinite(total) or total <= 0:
        return FootprintCeilingAssignment(STATUS_ABSTAINED, "footprint_not_covered_by_rcp_ceiling", reg.rcp_page_no)
    if abs(unary_union(list(merged.values())).area - total) > 1e-6 * max(total, 1.0):
        return FootprintCeilingAssignment(STATUS_ABSTAINED, "ceiling_parts_overlap", reg.rcp_page_no)
    parts = []
    for (code, height), geom in sorted(merged.items()):
        if geom.geom_type != "Polygon":
            return FootprintCeilingAssignment(STATUS_ABSTAINED, "ceiling_part_not_a_single_polygon", reg.rcp_page_no)
        share = geom.area / total
        area = None if footprint_area_m2 is None else (float(footprint_area_m2) if len(merged) == 1
                                                         else round(float(footprint_area_m2) * share, 6))
        parts.append(CeilingPart(code, reg.codes.get(code, ""), float(height), _from_rcp(reg, geom),
                                 1.0 if len(merged) == 1 else share, area))
    return FootprintCeilingAssignment(STATUS_RESOLVED, FOOTPRINT_SINGLE if len(parts) == 1 else FOOTPRINT_PARTITIONED,
                                      reg.rcp_page_no, tuple(parts),
                                      None if footprint_area_m2 is None else float(footprint_area_m2))


def _cursor_rcp_skip_unique_bind(
    *,
    source_bytes: bytes,
    proposed_room_label: str | None,
    target_page_id: str,
    section_handoffs_out: list | None,
    room_polygon_pdf_pts=None,
) -> bool:
    """Cursor bind gate before unique figured-extent / unique-mark mint.

    Open-plan section labels skip exclusive-room correspondence when the
    parent wall-bounded ring and label_rows share this head. Exclusive
    rooms with no matching section label are unchanged. Never FIRM.
    """
    try:
        from pb_cursor_raster_source_recognition_runtime import (
            cursor_corroborated_figured_area_section_handoff,
            cursor_finish_scope_packet_from_pdf_bytes,
            cursor_section_not_room_bind_gate,
            cursor_skip_rcp_unique_bind_for_open_plan_section,
        )
    except ImportError:
        return False
    pkt = cursor_finish_scope_packet_from_pdf_bytes(source_bytes) or {}
    if not isinstance(pkt, dict):
        pkt = {}
    tokens = tuple(
        str(tok or "").strip()
        for tok in (
            *(pkt.get("title_strip_room_names") or ()),
            *(pkt.get("open_plan_section_names") or ()),
        )
        if str(tok or "").strip()
    )
    rcp_skip = cursor_skip_rcp_unique_bind_for_open_plan_section(
        proposed_room_label=proposed_room_label,
        section_label_tokens=tokens,
    )
    gate = cursor_section_not_room_bind_gate(
        proposed_room_label=proposed_room_label,
        section_label_tokens=tokens,
        title_strip_label_tokens=pkt.get("title_strip_room_names") or (),
        wall_bounded_polygon_pdf_pts=room_polygon_pdf_pts,
        label_rows=pkt.get("label_rows") or (),
        parent_page_id=str(target_page_id),
        hatch_tick_regions=pkt.get("hatch_tick_regions") or (),
        white_background_fill_receipts=pkt.get("white_background_fill_receipts") or (),
    )
    skip = bool(
        rcp_skip.get("skip_unique_bind") or gate.get("skip_unique_bind")
    )
    if skip and section_handoffs_out is not None:
        section = {}
        if cursor_corroborated_figured_area_section_handoff is not None:
            section = cursor_corroborated_figured_area_section_handoff(gate=gate) or {}
        if isinstance(section, dict):
            section_handoffs_out.append(
                {
                    "proposed_room_label": proposed_room_label,
                    **dict(section),
                    "skip_unique_bind": True,
                    "unique_floor_mark_bind_allowed": False,
                    "measurement_authorized": False,
                    "commercial_publishable": False,
                }
            )
    return skip


def register_rcp_ceiling_correspondence(
    *,
    document_id: str,
    revision_id: str,
    source_sha256: str,
    snapshot_id: str,
    canonical_ceiling_id: str,
    physical_room_id: str,
    canonical_room_id: str,
    source_room_face_record_id: str,
    target_page_id: str,
    target_viewport_id: str,
    room_polygon_pdf_pts,
    source_bytes: bytes,
    footprint_area_m2: float | None = None,
    proposed_room_label: str | None = None,
    section_handoffs_out: list | None = None,
):
    """Mint and register the correspondence receipt for one room, or return None.

    First choice: a unique figured RCP extent coincides with the room's rectangle (area = figured width x depth).
    Otherwise, when the caller passes the room's authenticated floor footprint area, the owner rule applies: the
    ceiling's horizontal area is that footprint area, and the RCP supplies one material and height over it
    (``assign_ceiling_to_footprint``; a footprint divided between several ceilings, or holding a void, gets no
    single receipt). None also when the bytes are not the named source."""
    from pb_source_cross_view_floor_correspondence_shadow import (
        _REGISTERED_CEILING_CORRESPONDENCES_BY_SNAPSHOT,
        SourceCrossViewCeilingCorrespondenceRecord,
    )

    if (
        type(source_bytes) is not bytes
        or type(source_sha256) is not str
        or len(source_sha256) != 64
        or hashlib.sha256(source_bytes).hexdigest() != source_sha256.lower()
    ):
        return None
    for tok in (
        document_id,
        revision_id,
        snapshot_id,
        canonical_ceiling_id,
        physical_room_id,
        canonical_room_id,
        source_room_face_record_id,
        target_viewport_id,
    ):
        if type(tok) is not str or not tok or tok != tok.strip():
            return None
    try:
        if type(target_page_id) is bool:
            return None
        target_page_no = int(target_page_id)
    except (TypeError, ValueError):
        return None
    if target_page_no <= 0:
        return None
    if footprint_area_m2 is not None and (
        type(footprint_area_m2) not in (int, float)
        or not math.isfinite(footprint_area_m2)
        or footprint_area_m2 <= 0
    ):
        return None
    evidence = rcp_set_evidence(source_bytes)
    if _cursor_rcp_skip_unique_bind(
        source_bytes=source_bytes,
        proposed_room_label=proposed_room_label,
        target_page_id=str(target_page_id),
        section_handoffs_out=section_handoffs_out,
        room_polygon_pdf_pts=room_polygon_pdf_pts,
    ):
        return None
    room_box = _rect(room_polygon_pdf_pts)
    hit = None if room_box is None else match_room(evidence, target_page_no=target_page_no,
                                                   room_polygon_pdf_pts=room_polygon_pdf_pts)
    if hit is not None:
        e, region = hit.extent, hit.extent.region
        code, height, description = str(region.material_code), float(region.ceiling_height_mm), hit.material_description
        rcp_page_no, ring, support_box = hit.rcp_page_no, region.ring_pdf_pts, hit.rcp_native_box
        area = float(e.figured_area_m2)
        w_mm, d_mm = round(e.width_mm), round(e.depth_mm)
        if w_mm == d_mm:
            dims = (f"dim_h_{w_mm}", f"dim_v_{d_mm}")
        else:
            dims = tuple(sorted({f"dim_{w_mm}", f"dim_{d_mm}"}))
        reasons = (RESOLVED_REASON, e.reason, *(f"figure_source:{i}" for i in e.dimension_ids))
    else:
        if footprint_area_m2 is None:
            return None
        assignment = assign_ceiling_to_footprint(evidence, target_page_no=target_page_no,
                                                 room_polygon_pdf_pts=room_polygon_pdf_pts,
                                                 footprint_area_m2=footprint_area_m2)
        if assignment.status != STATUS_RESOLVED or len(assignment.parts) != 1:
            return None
        part = assignment.parts[0]
        reg = evidence.registered[target_page_no][0]
        code, height, description = part.material_code, part.ceiling_height_mm, part.material_description
        rcp_page_no = reg.rcp_page_no
        mapped = _to_rcp(reg, room_polygon_pdf_pts)
        ring = tuple((round(x, 3), round(y, 3)) for x, y in list(mapped.exterior.coords)[:-1])
        support_box = tuple(round(v, 3) for v in mapped.bounds)
        area, dims = float(footprint_area_m2), ()
        reasons = (RESOLVED_REASON, FOOTPRINT_SINGLE)
        xs = [float(x) for x, _ in room_polygon_pdf_pts]
        ys = [float(y) for _, y in room_polygon_pdf_pts]
        room_box = (min(xs), min(ys), max(xs), max(ys))
    support_page_id = str(rcp_page_no)
    ring_key = [list(p) for p in ring]
    rec_id = stable_contract_id("source_cross_view_ceiling_correspondence_record", {
        "selector": {"document_id": document_id, "revision_id": revision_id, "source_sha256": source_sha256,
                     "snapshot_id": snapshot_id, "support_page_id": support_page_id,
                     "target_page_id": str(target_page_id), "material_code": code,
                     "support_ring_pdf_pts": ring_key, "canonical_ceiling_id": canonical_ceiling_id},
        "status": EvidenceResolutionStatus.CORROBORATED.value,
    }, digest_chars=20)
    def_id = stable_contract_id("material_definition", {"document_id": document_id, "code": code, "role": "ceiling"},
                                digest_chars=32)
    occ_id = stable_contract_id("material_occurrence_record", {
        "document_id": document_id, "code": code, "page_id": support_page_id, "ring_pdf_pts": ring_key,
    }, digest_chars=32)
    ev_id = stable_contract_id("source_material_occurrence_evidence",
                               {"occurrence_id": occ_id, "code": code, "definition_id": def_id}, digest_chars=32)
    rx0, ry0 = support_box[:2]
    tx0, ty0 = room_box[:2]
    record = SourceCrossViewCeilingCorrespondenceRecord(
        record_id=rec_id,
        canonical_ceiling_id=canonical_ceiling_id,
        physical_room_id=physical_room_id,
        canonical_room_id=canonical_room_id,
        source_room_face_record_id=source_room_face_record_id,
        support_page_id=support_page_id,
        support_viewport_id=f"source_rcp_page:{support_page_id}",
        target_page_id=str(target_page_id),
        target_viewport_id=str(target_viewport_id),
        support_dimension_box_pdf_pts=support_box,
        target_box_pdf_pts=room_box,
        registration_translation_pdf_pts=(round(rx0 - tx0, 3), round(ry0 - ty0, 3)),
        finish_code=code,
        semantic_finish=description,
        ceiling_height_mm=height,
        area_m2=area,
        # The consumer's contract names a figured axis by its value alias (``dim_<mm>``); the drawing's own
        # dimension records are kept as lineage in the reason codes.
        figured_dimension_ids=dims,
        status=EvidenceResolutionStatus.CORROBORATED,
        reason_codes=reasons,
        authority_blockers=(),
        commercial_projection_allowed=True,
        takeoff_eligible=True,
        definition_record_id=def_id,
        occurrence_record_id=occ_id,
        occurrence_evidence_id=ev_id,
        document_id=document_id,
        revision_id=revision_id,
        source_sha256=source_sha256,
        snapshot_id=snapshot_id,
    )
    return _REGISTERED_CEILING_CORRESPONDENCES_BY_SNAPSHOT.register_issued(
        ((str(snapshot_id), str(rec_id)), (str(revision_id), str(rec_id))), record)
