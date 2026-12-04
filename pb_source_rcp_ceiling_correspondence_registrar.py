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
import threading
from dataclasses import dataclass

from pb_migration_contracts import EvidenceResolutionStatus, stable_contract_id
from pb_source_rcp_closed_ceiling_region_producer import (
    _PLAN_RCP_OFFSET_MAX_MM,
    MM_PER_PT_AT_FULL_SIZE,
    STATUS_RESOLVED,
    FiguredCeilingExtent,
    OtherSheet,
    bind_figured_extents,
    defined_codes,
    discover_rcp_ceiling_regions,
    drawing_scale,
    reference_datums,
    register_sheet,
    tick_dimension_segments,
    to_display_space,
)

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
class RcpSetEvidence:
    source_sha256: str
    rcp_pages: tuple[int, ...]
    by_target_page: dict  # target page no -> tuple[_Mapped, ...]


_CACHE: dict[str, RcpSetEvidence] = {}
_LOCK = threading.Lock()


def _native_box(display_box, matrix) -> tuple[float, float, float, float]:
    import fitz

    inv = ~fitz.Matrix(matrix)
    x0, y0, x1, y1 = display_box
    pts = [fitz.Point(x, y) * inv for x, y in ((x0, y0), (x1, y1))]
    return (round(min(p.x for p in pts), 3), round(min(p.y for p in pts), 3),
            round(max(p.x for p in pts), 3), round(max(p.y for p in pts), 3))


def rcp_set_evidence(source_bytes: bytes) -> RcpSetEvidence:
    """Figured RCP ceiling extents of a whole source set, keyed by the plan page they map onto (cached by SHA)."""
    import fitz

    from pb_figured_dimension_evidence import extract_dimension_evidence_bundle

    sha = hashlib.sha256(source_bytes).hexdigest()
    with _LOCK:
        if sha in _CACHE:
            return _CACHE[sha]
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
                    for e in extents:
                        x0, y0, x1, y1 = e.figured_box_pdf_pts
                        on_sheet = ((x0 - reg.dx) / reg.k, (y0 - reg.dy) / reg.k,
                                    (x1 - reg.dx) / reg.k, (y1 - reg.dy) / reg.k)
                        by_target.setdefault(no, []).append(_Mapped(
                            e, rcp_no, _native_box(e.figured_box_pdf_pts, rcp_matrix), _native_box(on_sheet, matrix),
                            codes.get(e.region.material_code or "", ""),
                            MM_PER_PT_AT_FULL_SIZE * e.region.scale * reg.k))
        evidence = RcpSetEvidence(sha, tuple(r[0] for r in rcp), {k: tuple(v) for k, v in by_target.items()})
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
    if len(pts) != 4:
        return None
    xs, ys = sorted({round(x, 3) for x, _ in pts}), sorted({round(y, 3) for _, y in pts})
    if len(xs) != 2 or len(ys) != 2:
        return None
    return (xs[0], ys[0], xs[1], ys[1])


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
):
    """Mint and register the correspondence receipt for one room, or return None (no unique figured RCP extent
    coincides with the room's rectangle, or the bytes are not the named source)."""
    from pb_source_cross_view_floor_correspondence_shadow import (
        _REGISTERED_CEILING_CORRESPONDENCES_BY_SNAPSHOT,
        SourceCrossViewCeilingCorrespondenceRecord,
    )

    if type(source_bytes) is not bytes or hashlib.sha256(source_bytes).hexdigest() != source_sha256:
        return None
    room_box = _rect(room_polygon_pdf_pts)
    if room_box is None:
        return None
    hit = match_room(rcp_set_evidence(source_bytes), target_page_no=int(target_page_id),
                     room_polygon_pdf_pts=room_polygon_pdf_pts)
    if hit is None:
        return None
    e, region = hit.extent, hit.extent.region
    code = str(region.material_code)
    support_page_id = str(hit.rcp_page_no)
    ring_key = [list(p) for p in region.ring_pdf_pts]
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
    rx0, ry0 = hit.rcp_native_box[:2]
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
        support_dimension_box_pdf_pts=hit.rcp_native_box,
        target_box_pdf_pts=room_box,
        registration_translation_pdf_pts=(round(rx0 - tx0, 3), round(ry0 - ty0, 3)),
        finish_code=code,
        semantic_finish=hit.material_description,
        ceiling_height_mm=float(region.ceiling_height_mm),
        area_m2=float(e.figured_area_m2),
        # The consumer's contract names a figured axis by its value alias (``dim_<mm>``); the drawing's own
        # dimension records are kept as lineage in the reason codes.
        figured_dimension_ids=tuple(sorted({f"dim_{round(e.width_mm)}", f"dim_{round(e.depth_mm)}"})),
        status=EvidenceResolutionStatus.CORROBORATED,
        reason_codes=(RESOLVED_REASON, e.reason, *(f"figure_source:{i}" for i in e.dimension_ids)),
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
