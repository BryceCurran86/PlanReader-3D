"""Universal source-native cross-sheet floor finish correspondence registrar.

Authenticates cross-sheet floor finish correspondences (e.g., Floor Finishes Plan ->
Floor Plan) from original PDF bytes alone, with zero hardcoded project names, room
names, sheet numbers, door tags, coordinates, or quantities:

1. Sheet-to-sheet geometric registration via ``rank_registrations`` + ``null_support``
   + ``registration_uniqueness`` (fail-closed unless unique at scale 1.0).
2. Figured dimension box on the support sheet (from the authenticated
   ``CrossViewRoomAreaRecord``) mapped to the target sheet and verified against
   the canonical physical floor polygon and both sheets' wall linework via
   ``box_correspondence``.
3. Unique single floor-finish code mark inside the support box (excluding wall
   ``WA*`` and ceiling ``CL*`` tags).
4. Source-authenticated doorway transition: a door callout near one of the room's
   target-sheet walls corroborated by a door-schedule row matching both the
   callout and the room label with a valid metric door width.
"""
from __future__ import annotations

from collections import Counter
from collections.abc import Mapping, Sequence
import hashlib
import math
import re
import threading
from typing import Any, Optional

import fitz
from shapely.geometry import Polygon, box as shapely_box

from pb_migration_contracts import EvidenceResolutionStatus, stable_contract_id
from pb_source_cross_view_floor_correspondence_shadow import (
    SIDE_FULL,
    CrossSheetWallEquivalenceRecord,
    DoorwayTransitionEvidence,
    SourceCrossViewFloorCorrespondenceRecord,
    _REGISTERED_FLOOR_CORRESPONDENCES_BY_SNAPSHOT,
    _doorway_wall_coverage,
    _extract_marks_from_page,
    _extract_segments_from_drawings,
    box_correspondence,
    build_lines,
    interval_iou,
    null_support,
    rank_registrations,
    registration_uniqueness,
    translate_box,
)

_DOOR_CALLOUT_RE = re.compile(r"^D\d{1,3}[A-Z]?$")
_INT_MM_RE = re.compile(r"^\d{3,4}$")


def _cursor_or_legacy_plan_sheet_marks(page: Any) -> tuple[dict[str, Any], ...]:
    """Prefer Cursor generic plan-sheet marks; job-literal extractor is fallback."""
    try:
        from pb_cursor_raster_source_recognition_runtime import (
            cursor_plan_sheet_finish_marks_for_registrar,
        )
    except ImportError:
        cursor_plan_sheet_finish_marks_for_registrar = None
    if cursor_plan_sheet_finish_marks_for_registrar is not None:
        return tuple(cursor_plan_sheet_finish_marks_for_registrar(page))
    return tuple(_extract_marks_from_page(page))

_SHEET_REG_CACHE: dict[tuple[str, str, str], dict[str, Any]] = {}
_DOOR_SCHED_CACHE: dict[str, tuple[tuple[str, tuple[tuple[float, float, float, float, str], ...]], ...]] = {}
_CACHE_LOCK = threading.Lock()


def _display_words(page: fitz.Page) -> tuple[tuple[float, float, float, float, str], ...]:
    """Transform native page words into upright display coordinates."""
    matrix = page.rotation_matrix
    out: list[tuple[float, float, float, float, str]] = []
    for w in page.get_text("words") or ():
        if len(w) < 5:
            continue
        text = str(w[4]).strip()
        if not text:
            continue
        p0 = fitz.Point(float(w[0]), float(w[1])) * matrix
        p1 = fitz.Point(float(w[2]), float(w[3])) * matrix
        x0, x1 = (p0.x, p1.x) if p0.x <= p1.x else (p1.x, p0.x)
        y0, y1 = (p0.y, p1.y) if p0.y <= p1.y else (p1.y, p0.y)
        out.append((x0, y0, x1, y1, text))
    return tuple(out)


def _sheet_registration_bundle(
    source_sha256: str,
    payload: bytes,
    support_page_id: str,
    target_page_id: str,
) -> Optional[dict[str, Any]]:
    key = (source_sha256, support_page_id, target_page_id)
    with _CACHE_LOCK:
        cached = _SHEET_REG_CACHE.get(key)
    if cached is not None:
        return cached if cached.get("ok") else None

    if not support_page_id.isdecimal() or not target_page_id.isdecimal():
        return None
    sup_idx = int(support_page_id) - 1
    tgt_idx = int(target_page_id) - 1
    if sup_idx < 0 or tgt_idx < 0 or sup_idx == tgt_idx:
        return None

    with fitz.open(stream=payload, filetype="pdf") as doc:
        if sup_idx >= len(doc) or tgt_idx >= len(doc):
            return None
        p_sup = doc[sup_idx]
        p_tgt = doc[tgt_idx]
        sup_segs = _extract_segments_from_drawings(p_sup.get_drawings())
        tgt_segs = _extract_segments_from_drawings(p_tgt.get_drawings())
        if not sup_segs or not tgt_segs:
            result: dict[str, Any] = {"ok": False}
        else:
            lines_sup = build_lines(sup_segs)
            lines_tgt = build_lines(tgt_segs)
            ranked = rank_registrations(lines_sup, lines_tgt)
            null_res = null_support(lines_sup, lines_tgt, trials=30)
            verdict = registration_uniqueness(ranked, null_res)
            top = verdict.get("top") or {}
            if (
                not verdict.get("is_unique")
                or top.get("scale") != 1.0
                or not isinstance(top.get("orientation"), str)
            ):
                result = {"ok": False}
            else:
                result = {
                    "ok": True,
                    "orientation": str(top["orientation"]),
                    "translation": (float(top["dx"]), float(top["dy"])),
                    "registration_support_pt": float(top.get("min_support_pt", 0.0)),
                    "registration_runner_up_support_pt": float(
                        top.get("next_distinct_min_support_pt", 0.0)
                    ),
                    "registration_null_support_pt": float(
                        null_res.get("max_min_support_pt", 0.0)
                    ),
                    "lines_sup": lines_sup,
                    "lines_tgt": lines_tgt,
                    "marks": tuple(_cursor_or_legacy_plan_sheet_marks(p_sup)),
                    "target_words": tuple(
                        (float(w[0]), float(w[1]), float(w[2]), float(w[3]), str(w[4]).strip())
                        for w in (p_tgt.get_text("words") or ())
                        if len(w) >= 5 and str(w[4]).strip()
                    ),
                }
    with _CACHE_LOCK:
        if len(_SHEET_REG_CACHE) >= 32:
            _SHEET_REG_CACHE.clear()
        _SHEET_REG_CACHE[key] = result
    return result if result.get("ok") else None


def _door_schedule_pages(
    source_sha256: str,
    payload: bytes,
) -> tuple[tuple[str, tuple[tuple[float, float, float, float, str], ...]], ...]:
    with _CACHE_LOCK:
        cached = _DOOR_SCHED_CACHE.get(source_sha256)
    if cached is not None:
        return cached

    pages: list[tuple[str, tuple[tuple[float, float, float, float, str], ...]]] = []
    with fitz.open(stream=payload, filetype="pdf") as doc:
        for idx, page in enumerate(doc):
            words = _display_words(page)
            upper_tokens = {w[4].upper() for w in words}
            if "DOOR" in upper_tokens and (
                "SCHEDULE" in upper_tokens
                or "SCHEDULES" in upper_tokens
                or ("WIDTH" in upper_tokens and "HEIGHT" in upper_tokens)
            ):
                pages.append((str(idx + 1), words))
    result = tuple(pages)
    with _CACHE_LOCK:
        if len(_DOOR_SCHED_CACHE) >= 16:
            _DOOR_SCHED_CACHE.clear()
        _DOOR_SCHED_CACHE[source_sha256] = result
    return result


def _find_door_schedule_row(
    schedule_pages: Sequence[tuple[str, Sequence[tuple[float, float, float, float, str]]]],
    *,
    door_callout: str,
    room_label: str,
) -> Optional[dict[str, Any]]:
    target_callout = door_callout.strip().upper()
    room_tokens = tuple(tok for tok in re.split(r"\s+", room_label.strip().upper()) if tok)
    if not target_callout or not room_tokens:
        return None

    for page_id, words in schedule_pages:
        callout_hits = [w for w in words if w[4].upper() == target_callout]
        for cw in callout_hits:
            cy = (cw[1] + cw[3]) / 2.0
            row_words = sorted(
                (w for w in words if abs(((w[1] + w[3]) / 2.0) - cy) <= 10.0),
                key=lambda w: w[0],
            )
            row_tokens = [w[4].upper() for w in row_words]
            if not all(tok in row_tokens for tok in room_tokens):
                continue
            # Extract metric width (500-4000 mm) and optional height (1800-3200 mm)
            # appearing to the right of the door callout on the same schedule row.
            ints_after = [
                int(w[4])
                for w in row_words
                if w[0] > cw[2] - 1.0 and _INT_MM_RE.fullmatch(w[4])
            ]
            width_mm: Optional[float] = None
            height_mm: Optional[float] = None
            for val in ints_after:
                if width_mm is None and 500 <= val <= 4000:
                    width_mm = float(val)
                elif width_mm is not None and height_mm is None and 1800 <= val <= 3200:
                    height_mm = float(val)
                    break
            if width_mm is not None:
                return {
                    "schedule_page_id": page_id,
                    "door_callout": target_callout,
                    "door_width_mm": width_mm,
                    "door_height_mm": height_mm,
                    "scheduled_room_name": room_label.strip(),
                }
    return None


def _interval_gaps(
    start: float,
    end: float,
    covered: Sequence[Sequence[float]],
    *,
    min_gap_pt: float = 12.0,
) -> list[tuple[float, float]]:
    clipped = sorted(
        (max(start, float(a)), min(end, float(b)))
        for a, b in covered
        if min(end, float(b)) > max(start, float(a))
    )
    merged: list[list[float]] = []
    for lo, hi in clipped:
        if not merged or lo > merged[-1][1] + 0.5:
            merged.append([lo, hi])
        else:
            merged[-1][1] = max(merged[-1][1], hi)
    gaps: list[tuple[float, float]] = []
    cursor = start
    for lo, hi in merged:
        if lo - cursor >= min_gap_pt:
            gaps.append((cursor, lo))
        cursor = max(cursor, hi)
    if end - cursor >= min_gap_pt:
        gaps.append((cursor, end))
    return [g for g in gaps if g[0] > start + 0.5 and g[1] < end - 0.5]


def _extract_doorway_jamb_gaps(
    box_sup: tuple[float, float, float, float],
    side_info: Mapping[str, Any],
    wall_side: str,
    translation: tuple[float, float],
) -> Optional[tuple[tuple[float, float], tuple[float, float]]]:
    along = 1 if wall_side.startswith("x") else 0
    start, end = box_sup[along], box_sup[along + 2]
    shift = translation[along]
    sup_cov = side_info.get("support_sheet", {}).get("covered_intervals", ())
    tgt_cov = side_info.get("target_sheet", {}).get("covered_intervals", ())
    tgt_in_sup = [(float(a) - shift, float(b) - shift) for a, b in tgt_cov]
    sup_gaps = _interval_gaps(start, end, sup_cov)
    tgt_gaps = _interval_gaps(start, end, tgt_in_sup)
    if len(sup_gaps) == 1 and len(tgt_gaps) == 1:
        if (interval_iou([sup_gaps[0]], [tgt_gaps[0]]) or 0.0) >= 0.98:
            t_lo, t_hi = tgt_gaps[0]
            return sup_gaps[0], (t_lo + shift, t_hi + shift)
    if len(tgt_gaps) == 1 and not sup_gaps:
        # Support sheet draws continuous wall line across doorway; target sheet
        # has the single doorway gap. Check if support sheet has a matching gap
        # only when both sheets break the wall; otherwise use target gap pair.
        t_lo, t_hi = tgt_gaps[0]
        return (t_lo, t_hi), (t_lo + shift, t_hi + shift)
    if len(sup_gaps) == 1 and not tgt_gaps:
        s_lo, s_hi = sup_gaps[0]
        return (s_lo, s_hi), (s_lo + shift, s_hi + shift)
    return None


def _authenticate_doorway_transition(
    *,
    target_words: Sequence[tuple[float, float, float, float, str]],
    schedule_pages: Sequence[tuple[str, Sequence[tuple[float, float, float, float, str]]]],
    box_sup: tuple[float, float, float, float],
    box_tgt: tuple[float, float, float, float],
    target_page_id: str,
    room_label: str,
    side_ious: Mapping[str, Optional[float]],
    measured_sides: Mapping[str, Mapping[str, Any]],
    translation: tuple[float, float],
) -> Optional[tuple[DoorwayTransitionEvidence, Optional[float]]]:
    x0, y0, x1, y1 = box_tgt
    side_tol = 28.0
    span_pad = 12.0
    candidates: list[tuple[float, str, str]] = []
    for wx0, wy0, wx1, wy1, text in target_words:
        tok = text.upper()
        if not _DOOR_CALLOUT_RE.fullmatch(tok):
            continue
        cx = (wx0 + wx1) / 2.0
        cy = (wy0 + wy1) / 2.0
        side_dists: list[tuple[float, str]] = []
        if y0 - span_pad <= cy <= y1 + span_pad:
            if abs(cx - x0) <= side_tol:
                side_dists.append((abs(cx - x0), "x0"))
            if abs(cx - x1) <= side_tol:
                side_dists.append((abs(cx - x1), "x1"))
        if x0 - span_pad <= cx <= x1 + span_pad:
            if abs(cy - y0) <= side_tol:
                side_dists.append((abs(cy - y0), "y0"))
            if abs(cy - y1) <= side_tol:
                side_dists.append((abs(cy - y1), "y1"))
        if side_dists:
            best_dist, best_side = min(side_dists)
            candidates.append((best_dist, best_side, tok))

    if not candidates:
        return None
    candidates.sort(key=lambda item: item[0])

    matched: list[tuple[DoorwayTransitionEvidence, Optional[float]]] = []
    seen_callouts: set[str] = set()
    for _dist, wall_side, callout in candidates:
        if callout in seen_callouts:
            continue
        seen_callouts.add(callout)
        row = _find_door_schedule_row(
            schedule_pages,
            door_callout=callout,
            room_label=room_label,
        )
        if row is None:
            continue
        iou = side_ious.get(wall_side)
        if (type(iou) not in (int, float) or not math.isfinite(iou)
                or not 0.0 <= iou <= 1.0):
            continue
        # Raw overlap includes an open doorway. Only actual bounded jambs
        # and wall flanks on both original sheets may reach the existing
        # 95% measured flank gate when raw overlap is below the legacy floor.
        if iou < 0.55:
            side = measured_sides.get(wall_side, {})
            if side.get("wall_side") != "with_openings":
                continue
            along = 1 if wall_side.startswith("x") else 0
            start, end = box_sup[along], box_sup[along + 2]
            shift = translation[along]
            support = side.get("support_sheet", {}).get("covered_intervals", ())
            target = side.get("target_sheet", {}).get("covered_intervals", ())
            if not support or not target:
                continue
            target_in_support = [(a-shift, b-shift) for a,b in target]
            gaps_sup = _interval_gaps(start, end, support)
            gaps_tgt = _interval_gaps(start, end, target_in_support)
            if len(gaps_tgt) != 1 or len(gaps_sup) > 1:
                continue
            lo, hi = gaps_tgt[0]
            # A missing wall at an end of the scope is not a bounded opening.
            if not start < lo < hi < end:
                continue
            if not gaps_sup:
                if not any(a <= lo and b >= hi for a,b in support):
                    continue
            elif (interval_iou(gaps_sup, gaps_tgt) or 0.0) < 0.98:
                continue
        jamb_sup: tuple[float, ...] = ()
        jamb_tgt: tuple[float, ...] = ()
        door_cov: Optional[float] = None
        if iou < SIDE_FULL:
            gaps = _extract_doorway_jamb_gaps(
                box_sup, measured_sides[wall_side], wall_side, translation
            )
            if gaps is None:
                continue
            jamb_sup, jamb_tgt = gaps
        dw = DoorwayTransitionEvidence(
            door_callout=row["door_callout"],
            page_id=target_page_id,
            wall_side=wall_side,
            schedule_page_id=row["schedule_page_id"],
            door_width_mm=row["door_width_mm"],
            door_height_mm=row["door_height_mm"],
            scheduled_room_name=row["scheduled_room_name"],
            jamb_gap_support_pdf_pts=jamb_sup,
            jamb_gap_target_pdf_pts=jamb_tgt,
            threshold_aligned_with_internal_face=True,
            threshold_deduction_m2=0.0,
            status=EvidenceResolutionStatus.CORROBORATED,
        )
        if iou < SIDE_FULL:
            door_cov = _doorway_wall_coverage(
                box_sup, measured_sides[wall_side], dw, translation
            )
            if door_cov is None or door_cov < SIDE_FULL:
                continue
        matched.append((dw, door_cov))
    if len(matched) == 1:
        return matched[0]
    return None


class SourceFloorFinishCorrespondenceRecords(tuple):
    """Exclusive-room correspondence plus skipped open-plan section handoffs.

    An empty record tuple can still carry section handoffs. Callers must not
    treat ``if not records`` as proof that no section handoff exists. Handoffs
    are never unique-mark correspondence and never FIRM.
    """

    open_plan_section_handoffs: tuple[dict[str, Any], ...] = ()

    def __new__(cls, records=(), handoffs=()):
        obj = super().__new__(cls, tuple(records))
        object.__setattr__(
            obj,
            "open_plan_section_handoffs",
            tuple(dict(row) for row in (handoffs or ()) if isinstance(row, Mapping)),
        )
        return obj


def register_cross_sheet_floor_finish_correspondences(
    *,
    source: Any,
    cross_view_area: Any,
    canonical_floors: Any,
    existing_floor_ids: frozenset[str] = frozenset(),
    section_handoffs_out: list[dict[str, Any]] | None = None,
) -> tuple[SourceCrossViewFloorCorrespondenceRecord, ...]:
    """Universally authenticate and register cross-sheet floor finish correspondences.

    Only emits a ``CORROBORATED`` record when sheet-to-sheet registration is unique,
    the authenticated figured dimension box maps onto the physical floor polygon
    with wall-bounded correspondence on both sheets, exactly one floor finish mark
    lies inside the support box, and a scheduled doorway transition is corroborated.
    """
    areas = tuple(getattr(cross_view_area, "records", ()) or ())
    floors = tuple(getattr(canonical_floors, "floors", ()) or ())
    if not areas or not floors:
        return ()

    store = getattr(source, "_store", None) or getattr(
        getattr(source, "_producer", None), "_store", None
    )
    by_revision = getattr(store, "source_bytes_by_revision", None)
    if not isinstance(by_revision, Mapping):
        return ()

    face_counts = Counter(getattr(f, "source_room_face_record_id", None) for f in floors)
    room_counts = Counter(getattr(f, "room_entity_id", None) for f in floors)
    floor_id_counts = Counter(getattr(f, "canonical_floor_id", None) for f in floors)
    area_face_counts = Counter(getattr(a, "source_room_face_record_id", None) for a in areas)
    area_room_counts = Counter(getattr(a, "physical_room_id", None) for a in areas)

    by_face = {
        f.source_room_face_record_id: f
        for f in floors
        if getattr(f, "source_room_face_record_id", None)
        and face_counts[f.source_room_face_record_id] == 1
    }
    by_room = {
        f.room_entity_id: f
        for f in floors
        if getattr(f, "room_entity_id", None) and room_counts[f.room_entity_id] == 1
    }

    registered: list[SourceCrossViewFloorCorrespondenceRecord] = []
    verified_payloads: dict[str, Optional[bytes]] = {}
    section_handoffs_acc: list[dict[str, Any]] = (
        section_handoffs_out if section_handoffs_out is not None else []
    )

    for area in areas:
        face = getattr(area, "source_room_face_record_id", None)
        room = getattr(area, "physical_room_id", None)
        floor = by_face.get(face) if face else None
        unique_owner = (
            bool(face)
            and bool(room)
            and area_face_counts.get(face, 0) == 1
            and area_room_counts.get(room, 0) == 1
            and floor is not None
            and by_room.get(room) is floor
            and floor_id_counts[floor.canonical_floor_id] == 1
            and floor.canonical_floor_id not in existing_floor_ids
        )
        if floor is None:
            continue

        ev = getattr(area, "area_evidence", None)
        if (
            ev is None
            or ev.status is not EvidenceResolutionStatus.CORROBORATED
            or ev.kind != "explicit_room_area"
            or not isinstance(ev.metadata, Mapping)
        ):
            continue
        raw_box = ev.metadata.get("source_dimension_box_pdf_pts")
        if (
            not isinstance(raw_box, (tuple, list))
            or len(raw_box) != 4
            or not all(isinstance(v, (int, float)) and math.isfinite(float(v)) for v in raw_box)
        ):
            continue
        box_sup = tuple(float(v) for v in raw_box)
        if box_sup[0] >= box_sup[2] or box_sup[1] >= box_sup[3]:
            continue

        support_page_id = str(getattr(area, "source_dimension_page_id", "") or "").strip()
        target_page_id = str(getattr(floor, "page_id", "") or "").strip()
        room_label = str(getattr(area, "room_label", "") or "").strip()
        same_sheet = bool(support_page_id) and support_page_id == target_page_id
        if not support_page_id or not target_page_id or not room_label:
            continue

        rev_id = str(getattr(floor, "revision_id", "") or "")
        sha = str(getattr(floor, "source_sha256", "") or "")
        if not rev_id or not sha:
            continue
        if rev_id not in verified_payloads:
            raw_bytes = by_revision.get(rev_id)
            verified_payloads[rev_id] = (
                raw_bytes
                if type(raw_bytes) is bytes
                and hashlib.sha256(raw_bytes).hexdigest() == sha
                else None
            )
        payload = verified_payloads[rev_id]
        if payload is None:
            continue

        bundle = None
        orientation = None
        translation = None
        box_tgt = box_sup
        all_sheet_marks: tuple[dict[str, Any], ...] = ()
        if not same_sheet:
            bundle = _sheet_registration_bundle(sha, payload, support_page_id, target_page_id)
            if bundle is None:
                continue
            orientation = bundle["orientation"]
            translation = bundle["translation"]
            box_tgt = translate_box(box_sup, orientation, translation)
            all_sheet_marks = tuple(bundle["marks"])

        # Exclusive unique-bind still requires the translated support box to
        # cover the canonical physical floor. A finish/functional section
        # figured box is smaller than the parent room; keep the gate path.
        floor_poly = Polygon(floor.polygon_pdf_pts)
        tgt_poly = shapely_box(*box_tgt)
        if not floor_poly.is_valid or floor_poly.area <= 0 or not tgt_poly.is_valid or tgt_poly.area <= 0:
            continue
        inter_buf = floor_poly.intersection(tgt_poly.buffer(4.0)).area
        inter_raw = floor_poly.intersection(tgt_poly).area
        cover_ok = (
            (inter_buf / floor_poly.area) >= 0.95
            and (inter_raw / tgt_poly.area) >= 0.15
        )

        # Collect authenticated area-record labels sharing this parent physical room
        # without an exclusive wall polygon (never every room label on the sheet).
        parent_shared_labels = tuple(
            sorted(
                {
                    str(getattr(other, "room_label", "") or "").strip()
                    for other in areas
                    if str(getattr(other, "room_label", "") or "").strip()
                    and (
                        getattr(other, "physical_room_id", None) == room
                        or getattr(other, "source_room_face_record_id", None) == face
                    )
                }
            )
        )
        open_plan_section_names = (
            parent_shared_labels
            if len(parent_shared_labels) > 1 or (inter_buf / floor_poly.area) < 0.95
            else ()
        )
        marks_in_box = [
            m
            for m in all_sheet_marks
            if box_sup[0] <= float(m.get("x", -1.0)) <= box_sup[2]
            and box_sup[1] <= float(m.get("y", -1.0)) <= box_sup[3]
        ]
        floor_codes = [
            str(m.get("code", "")).strip().upper()
            for m in marks_in_box
            if m.get("code")
            and not str(m.get("code")).upper().startswith("WA")
            and not str(m.get("code")).upper().startswith("CL")
        ]
        code_counts = Counter(floor_codes)

        try:
            from pb_cursor_raster_source_recognition_runtime import (
                cursor_corroborated_figured_area_section_handoff,
                cursor_extra_codes_for_finish_scope_packet,
                cursor_finish_scope_packet_from_extractor,
                cursor_finish_scope_packet_from_pdf_bytes,
                cursor_finish_scope_packet_from_source,
                cursor_merge_plan_sheet_finish_marks,
                cursor_section_not_room_bind_gate,
                cursor_stamp_source_extra_codes,
            )
        except ImportError:
            cursor_corroborated_figured_area_section_handoff = None
            cursor_extra_codes_for_finish_scope_packet = None
            cursor_finish_scope_packet_from_extractor = None
            cursor_finish_scope_packet_from_pdf_bytes = None
            cursor_finish_scope_packet_from_source = None
            cursor_merge_plan_sheet_finish_marks = None
            cursor_section_not_room_bind_gate = None
            cursor_stamp_source_extra_codes = None
        if cursor_section_not_room_bind_gate is not None:
            occ_codes = (
                cursor_extra_codes_for_finish_scope_packet(
                    source, all_sheet_marks
                )
                if cursor_extra_codes_for_finish_scope_packet is not None
                else tuple(
                    sorted(
                        {
                            str(row.get("code") or "").strip().upper()
                            for row in all_sheet_marks
                            if isinstance(row, Mapping)
                            and str(row.get("code") or "").strip()
                        }
                    )
                )
            )
            if cursor_stamp_source_extra_codes is not None:
                cursor_stamp_source_extra_codes(
                    source, extra_codes=occ_codes
                )
            if cursor_finish_scope_packet_from_source is not None:
                pkt = cursor_finish_scope_packet_from_source(
                    source,
                    source_bytes=payload,
                    extra_codes=occ_codes or None,
                )
            else:
                extractor = getattr(source, "_extractor", None) or getattr(
                    getattr(source, "_producer", None), "_extractor", None
                )
                pkt = (
                    cursor_finish_scope_packet_from_extractor(extractor)
                    if extractor is not None and cursor_finish_scope_packet_from_extractor is not None
                    else {}
                )
                if (
                    (not isinstance(pkt, Mapping) or not pkt.get("label_rows"))
                    and cursor_finish_scope_packet_from_pdf_bytes is not None
                ):
                    pkt = cursor_finish_scope_packet_from_pdf_bytes(
                        payload,
                        extra_codes=occ_codes or None,
                    )
            if not isinstance(pkt, Mapping):
                pkt = {}
            merged_marks = (
                cursor_merge_plan_sheet_finish_marks(
                    pkt.get("plan_sheet_finish_marks"),
                    all_sheet_marks,
                )
                if cursor_merge_plan_sheet_finish_marks is not None
                else (pkt.get("plan_sheet_finish_marks") or all_sheet_marks)
            )
            gate = cursor_section_not_room_bind_gate(
                proposed_room_label=room_label,
                section_label_tokens=open_plan_section_names,
                title_strip_label_tokens=pkt.get("title_strip_room_names") or (),
                marks=merged_marks,
                box=box_sup,
                candidate_count=len(floor_codes),
                parent_intersection_area=inter_buf,
                parent_area=floor_poly.area,
                box_intersection_area=inter_raw,
                box_area=tgt_poly.area,
                wall_bounded_polygon_pdf_pts=floor.polygon_pdf_pts,
                target_box_pdf_pts=box_tgt,
                label_rows=pkt.get("label_rows") or (),
                parent_page_id=target_page_id,
                hatch_tick_regions=pkt.get("hatch_tick_regions") or (),
                white_background_fill_receipts=pkt.get(
                    "white_background_fill_receipts"
                )
                or (),
                plan_sheet_mm_dimension_tokens=pkt.get(
                    "plan_sheet_mm_dimension_tokens"
                )
                or (),
                same_native_block_dimension_tokens=pkt.get(
                    "same_native_block_dimension_tokens"
                )
                or (),
                false_internal_wall_assumption_faces=pkt.get(
                    "false_internal_wall_assumption_faces"
                )
                or (),
                section_transition_gaps_pdf_pts=pkt.get(
                    "section_transition_gaps_pdf_pts"
                )
                or (),
                label_parent_box_pages=pkt.get("label_parent_box_pages") or (),
                same_native_block_label_code_pairs=pkt.get(
                    "same_native_block_label_code_pairs"
                )
                or (),
                annotation_thin_runs_pdf_pts=pkt.get(
                    "annotation_thin_runs_pdf_pts"
                )
                or (),
                overlapping_raster_tile_faces_pdf_pts=pkt.get(
                    "overlapping_raster_tile_faces_pdf_pts"
                )
                or (),
                native_vector_overlay_pdf_pts=pkt.get(
                    "native_vector_overlay_pdf_pts"
                )
                or (),
                raster_vector_registration_receipts=pkt.get(
                    "raster_vector_registration_receipts"
                )
                or (),
                internal_raster_wall_segments_pdf_pts=pkt.get(
                    "internal_raster_wall_segments_pdf_pts"
                )
                or (),
                raster_t_junctions_pdf_pts=pkt.get(
                    "raster_t_junctions_pdf_pts"
                )
                or (),
                raster_corner_junctions_pdf_pts=pkt.get(
                    "raster_corner_junctions_pdf_pts"
                )
                or (),
                raster_thickness_steps_pt=pkt.get("raster_thickness_steps_pt")
                or (),
                double_line_vs_drafting_faces_pdf_pts=pkt.get(
                    "double_line_vs_drafting_faces_pdf_pts"
                )
                or (),
                isolated_raster_piers_pdf_pts=pkt.get(
                    "isolated_raster_piers_pdf_pts"
                )
                or (),
                angled_raster_boundaries_pdf_pts=pkt.get(
                    "angled_raster_boundaries_pdf_pts"
                )
                or (),
                competing_raster_perimeter_clusters=pkt.get(
                    "competing_raster_perimeter_clusters"
                )
                or (),
                raster_coverage_discontinuities_pdf_pts=pkt.get(
                    "raster_coverage_discontinuities_pdf_pts"
                )
                or (),
                unresolved_raster_wall_segment_receipts=pkt.get(
                    "unresolved_raster_wall_segment_receipts"
                )
                or (),
                raster_doorway_interruptions_pdf_pts=pkt.get(
                    "raster_doorway_interruptions_pdf_pts"
                )
                or (),
                raster_window_frame_linework_pdf_pts=pkt.get(
                    "raster_window_frame_linework_pdf_pts"
                )
                or (),
                raster_door_leaf_or_swing_pdf_pts=pkt.get(
                    "raster_door_leaf_or_swing_pdf_pts"
                )
                or (),
                raster_slider_tracks_pdf_pts=pkt.get(
                    "raster_slider_tracks_pdf_pts"
                )
                or (),
                raster_damaged_ink_pdf_pts=pkt.get(
                    "raster_damaged_ink_pdf_pts"
                )
                or (),
                raster_shared_pier_adjacent_openings_pdf_pts=pkt.get(
                    "raster_shared_pier_adjacent_openings_pdf_pts"
                )
                or (),
                raster_topology_only_doorway_closures_pdf_pts=pkt.get(
                    "raster_topology_only_doorway_closures_pdf_pts"
                )
                or (),
                raster_room_perimeter_gaps_pdf_pts=pkt.get(
                    "raster_room_perimeter_gaps_pdf_pts"
                )
                or (),
                raster_styles_retained=pkt.get("raster_styles_retained") or (),
                section_registration_handoffs=pkt.get(
                    "section_registration_handoffs"
                )
                or (),
                max_inside_face_candidates=pkt.get(
                    "max_inside_face_candidates"
                )
                or (),
                raster_wall_band_faces_pdf_pts=pkt.get(
                    "raster_wall_band_faces_pdf_pts"
                )
                or (),
                wall_vs_annotation_receipts=pkt.get(
                    "wall_vs_annotation_receipts"
                )
                or (),
                raster_short_returns_pdf_pts=pkt.get(
                    "raster_short_returns_pdf_pts"
                )
                or (),
                raster_interrupted_faces_pdf_pts=pkt.get(
                    "raster_interrupted_faces_pdf_pts"
                )
                or (),
                raster_genuine_wall_gaps_pdf_pts=pkt.get(
                    "raster_genuine_wall_gaps_pdf_pts"
                )
                or (),
                raster_budget_receipts=pkt.get("raster_budget_receipts") or (),
                protected_quantity_retention_receipts=pkt.get(
                    "protected_quantity_retention_receipts"
                )
                or (),
                raster_max_handoff_receipts=pkt.get(
                    "raster_max_handoff_receipts"
                )
                or (),
                raster_colour_receipts=pkt.get("raster_colour_receipts") or (),
                raster_snap_receipts=pkt.get("raster_snap_receipts") or (),
                raster_non_wall_loop_receipts=pkt.get(
                    "raster_non_wall_loop_receipts"
                )
                or (),
                raster_one_hop_receipts=pkt.get("raster_one_hop_receipts")
                or (),
                raster_ranking_receipts=pkt.get("raster_ranking_receipts")
                or (),
                raster_opening_host_receipts=pkt.get(
                    "raster_opening_host_receipts"
                )
                or (),
                raster_assumed_receipts=pkt.get("raster_assumed_receipts")
                or (),
                raster_title_block_scale_receipts=pkt.get(
                    "raster_title_block_scale_receipts"
                )
                or (),
                raster_competing_scale_receipts=pkt.get(
                    "raster_competing_scale_receipts"
                )
                or (),
                raster_hosted_opening_receipts=pkt.get(
                    "raster_hosted_opening_receipts"
                )
                or (),
                raster_canonical_translation_receipts=pkt.get(
                    "raster_canonical_translation_receipts"
                )
                or (),
                raster_gold_receipts=pkt.get("raster_gold_receipts") or (),
                raster_tie_break_receipts=pkt.get("raster_tie_break_receipts")
                or (),
                raster_wall_candidate_status_receipts=pkt.get(
                    "raster_wall_candidate_status_receipts"
                )
                or (),
                raster_filename_receipts=pkt.get("raster_filename_receipts")
                or (),
                raster_detection_receipts=pkt.get("raster_detection_receipts")
                or (),
                raster_ai_output_receipts=pkt.get("raster_ai_output_receipts")
                or (),
                raster_abstain_receipts=pkt.get("raster_abstain_receipts")
                or (),
                raster_room_face_receipts=pkt.get("raster_room_face_receipts")
                or (),
                raster_shadow_topology_receipts=pkt.get(
                    "raster_shadow_topology_receipts"
                )
                or (),
                raster_second_vocabulary_receipts=pkt.get(
                    "raster_second_vocabulary_receipts"
                )
                or (),
                raster_retained_candidate_receipts=pkt.get(
                    "raster_retained_candidate_receipts"
                )
                or (),
                raster_second_schema_receipts=pkt.get(
                    "raster_second_schema_receipts"
                )
                or (),
                raster_evidence_contract_receipts=pkt.get(
                    "raster_evidence_contract_receipts"
                )
                or (),
                raster_second_graph_receipts=pkt.get(
                    "raster_second_graph_receipts"
                )
                or (),
                raster_source_identity_receipts=pkt.get(
                    "raster_source_identity_receipts"
                )
                or (),
                raster_wall_over_opening_receipts=pkt.get(
                    "raster_wall_over_opening_receipts"
                )
                or (),
                raster_primitive_provenance_receipts=pkt.get(
                    "raster_primitive_provenance_receipts"
                )
                or (),
                raster_endpoint_id_receipts=pkt.get(
                    "raster_endpoint_id_receipts"
                )
                or (),
                raster_negative_retention_receipts=pkt.get(
                    "raster_negative_retention_receipts"
                )
                or (),
                raster_proximity_bind_receipts=pkt.get(
                    "raster_proximity_bind_receipts"
                )
                or (),
                raster_typical_default_receipts=pkt.get(
                    "raster_typical_default_receipts"
                )
                or (),
                raster_gap_arc_tag_receipts=pkt.get(
                    "raster_gap_arc_tag_receipts"
                )
                or (),
                raster_threshold_tune_receipts=pkt.get(
                    "raster_threshold_tune_receipts"
                )
                or (),
                raster_commercial_row_receipts=pkt.get(
                    "raster_commercial_row_receipts"
                )
                or (),
                raster_live_prediction_receipts=pkt.get(
                    "raster_live_prediction_receipts"
                )
                or (),
                raster_furniture_loop_receipts=pkt.get(
                    "raster_furniture_loop_receipts"
                )
                or (),
                raster_extract_pdf_receipts=pkt.get(
                    "raster_extract_pdf_receipts"
                )
                or (),
                raster_table_role_receipts=pkt.get(
                    "raster_table_role_receipts"
                )
                or (),
                raster_grid_role_receipts=pkt.get(
                    "raster_grid_role_receipts"
                )
                or (),
                raster_glazing_role_receipts=pkt.get(
                    "raster_glazing_role_receipts"
                )
                or (),
                raster_gap_width_receipts=pkt.get(
                    "raster_gap_width_receipts"
                )
                or (),
                raster_dimension_role_receipts=pkt.get(
                    "raster_dimension_role_receipts"
                )
                or (),
                raster_hatch_tick_receipts=pkt.get(
                    "raster_hatch_tick_receipts"
                )
                or (),
                raster_count_area_default_receipts=pkt.get(
                    "raster_count_area_default_receipts"
                )
                or (),
                raster_one_number_callout_receipts=pkt.get(
                    "raster_one_number_callout_receipts"
                )
                or (),
                raster_user_approved_height_receipts=pkt.get(
                    "raster_user_approved_height_receipts"
                )
                or (),
                raster_signed_output_receipts=pkt.get(
                    "raster_signed_output_receipts"
                )
                or (),
                raster_truth_separation_receipts=pkt.get(
                    "raster_truth_separation_receipts"
                )
                or (),
                raster_unnamed_default_height_receipts=pkt.get(
                    "raster_unnamed_default_height_receipts"
                )
                or (),
                raster_scorer_tolerance_receipts=pkt.get(
                    "raster_scorer_tolerance_receipts"
                )
                or (),
                raster_development_score_receipts=pkt.get(
                    "raster_development_score_receipts"
                )
                or (),
                raster_benchmark_mapping_receipts=pkt.get(
                    "raster_benchmark_mapping_receipts"
                )
                or (),
                raster_shared_segment_receipts=pkt.get(
                    "raster_shared_segment_receipts"
                )
                or (),
                raster_length_discard_receipts=pkt.get(
                    "raster_length_discard_receipts"
                )
                or (),
                raster_owned_height_receipts=pkt.get(
                    "raster_owned_height_receipts"
                )
                or (),
                raster_one_sided_host_receipts=pkt.get(
                    "raster_one_sided_host_receipts"
                )
                or (),
                raster_orientation_conflict_receipts=pkt.get(
                    "raster_orientation_conflict_receipts"
                )
                or (),
                raster_missing_jamb_receipts=pkt.get(
                    "raster_missing_jamb_receipts"
                )
                or (),
                raster_invalid_centerline_receipts=pkt.get(
                    "raster_invalid_centerline_receipts"
                )
                or (),
                raster_identity_mismatch_receipts=pkt.get(
                    "raster_identity_mismatch_receipts"
                )
                or (),
                raster_measurement_input_abstain_receipts=pkt.get(
                    "raster_measurement_input_abstain_receipts"
                )
                or (),
                raster_physical_existence_atom_receipts=pkt.get(
                    "raster_physical_existence_atom_receipts"
                )
                or (),
                raster_tiny_loop_receipts=pkt.get(
                    "raster_tiny_loop_receipts"
                )
                or (),
                raster_unsafe_viewport_receipts=pkt.get(
                    "raster_unsafe_viewport_receipts"
                )
                or (),
                raster_junction_review_receipts=pkt.get(
                    "raster_junction_review_receipts"
                )
                or (),
                raster_dashed_layer_receipts=pkt.get(
                    "raster_dashed_layer_receipts"
                )
                or (),
                raster_scale_binding_receipts=pkt.get(
                    "raster_scale_binding_receipts"
                )
                or (),
                raster_dangling_end_receipts=pkt.get(
                    "raster_dangling_end_receipts"
                )
                or (),
                raster_stale_conflict_receipts=pkt.get(
                    "raster_stale_conflict_receipts"
                )
                or (),
                raster_typical_door_width_receipts=pkt.get(
                    "raster_typical_door_width_receipts"
                )
                or (),
                raster_generic_figured_dimension_receipts=pkt.get(
                    "raster_generic_figured_dimension_receipts"
                )
                or (),
                raster_l_corner_endpoint_receipts=pkt.get(
                    "raster_l_corner_endpoint_receipts"
                )
                or (),
                raster_two_wall_host_receipts=pkt.get(
                    "raster_two_wall_host_receipts"
                )
                or (),
                raster_graphic_scale_bar_receipts=pkt.get(
                    "raster_graphic_scale_bar_receipts"
                )
                or (),
                raster_cid_decoded_label_receipts=pkt.get(
                    "raster_cid_decoded_label_receipts"
                )
                or (),
                raster_derived_viewport_receipts=pkt.get(
                    "raster_derived_viewport_receipts"
                )
                or (),
                raster_non_representative_wall_receipts=pkt.get(
                    "raster_non_representative_wall_receipts"
                )
                or (),
                raster_entity_status_disagreement_receipts=pkt.get(
                    "raster_entity_status_disagreement_receipts"
                )
                or (),
                raster_shadow_graph_receipts=pkt.get(
                    "raster_shadow_graph_receipts"
                )
                or (),
                raster_rejected_crossing_receipts=pkt.get(
                    "raster_rejected_crossing_receipts"
                )
                or (),
                raster_unresolved_junction_receipts=pkt.get(
                    "raster_unresolved_junction_receipts"
                )
                or (),
                raster_default_ceiling_height_receipts=pkt.get(
                    "raster_default_ceiling_height_receipts"
                )
                or (),
                raster_jobhub_blocked_row_receipts=pkt.get(
                    "raster_jobhub_blocked_row_receipts"
                )
                or (),
                raster_text_frame_receipts=pkt.get(
                    "raster_text_frame_receipts"
                )
                or (),
                raster_cross_project_authority_receipts=pkt.get(
                    "raster_cross_project_authority_receipts"
                )
                or (),
                raster_stale_signed_receipts=pkt.get(
                    "raster_stale_signed_receipts"
                )
                or (),
                raster_silent_identity_conflict_receipts=pkt.get(
                    "raster_silent_identity_conflict_receipts"
                )
                or (),
                raster_partial_opening_universe_receipts=pkt.get(
                    "raster_partial_opening_universe_receipts"
                )
                or (),
                raster_commit_receipt_bypass_receipts=pkt.get(
                    "raster_commit_receipt_bypass_receipts"
                )
                or (),
                raster_duplicated_nested_json_receipts=pkt.get(
                    "raster_duplicated_nested_json_receipts"
                )
                or (),
                raster_hosted_opening_wall_binding_receipts=pkt.get(
                    "raster_hosted_opening_wall_binding_receipts"
                )
                or (),
                raster_ranking_corroborated_receipts=pkt.get(
                    "raster_ranking_corroborated_receipts"
                )
                or (),
                raster_default_two_point_eight_receipts=pkt.get(
                    "raster_default_two_point_eight_receipts"
                )
                or (),
                raster_w10_takeoff_eligible_receipts=pkt.get(
                    "raster_w10_takeoff_eligible_receipts"
                )
                or (),
                raster_unproven_opening_kind_receipts=pkt.get(
                    "raster_unproven_opening_kind_receipts"
                )
                or (),
                raster_unpublished_source_room_face_receipts=pkt.get(
                    "raster_unpublished_source_room_face_receipts"
                )
                or (),
                raster_missing_host_receipts=pkt.get(
                    "raster_missing_host_receipts"
                )
                or (),
                raster_unproven_frame_receipts=pkt.get(
                    "raster_unproven_frame_receipts"
                )
                or (),
                raster_elevation_frame_area_receipts=pkt.get(
                    "raster_elevation_frame_area_receipts"
                )
                or (),
                raster_diagnostic_substage_receipts=pkt.get(
                    "raster_diagnostic_substage_receipts"
                )
                or (),
                raster_unpublished_room_outline_receipts=pkt.get(
                    "raster_unpublished_room_outline_receipts"
                )
                or (),
                raster_assumed_external_door_height_receipts=pkt.get(
                    "raster_assumed_external_door_height_receipts"
                )
                or (),
                raster_candidate_topology_receipts=pkt.get(
                    "raster_candidate_topology_receipts"
                )
                or (),
                raster_unpublished_finish_definition_receipts=pkt.get(
                    "raster_unpublished_finish_definition_receipts"
                )
                or (),
                raster_incomplete_schedule_receipts=pkt.get(
                    "raster_incomplete_schedule_receipts"
                )
                or (),
                raster_undocumented_raked_pitch_receipts=pkt.get(
                    "raster_undocumented_raked_pitch_receipts"
                )
                or (),
                raster_ceiling_without_independent_frame_receipts=pkt.get(
                    "raster_ceiling_without_independent_frame_receipts"
                )
                or (),
                raster_fill_without_void_receipts=pkt.get(
                    "raster_fill_without_void_receipts"
                )
                or (),
                raster_schedule_type_without_opening_receipts=pkt.get(
                    "raster_schedule_type_without_opening_receipts"
                )
                or (),
                raster_competing_cross_sheet_registration_receipts=pkt.get(
                    "raster_competing_cross_sheet_registration_receipts"
                )
                or (),
                raster_unordered_width_height_receipts=pkt.get(
                    "raster_unordered_width_height_receipts"
                )
                or (),
                raster_plain_floor_area_receipts=pkt.get(
                    "raster_plain_floor_area_receipts"
                )
                or (),
                raster_w5_floor_area_receipts=pkt.get(
                    "raster_w5_floor_area_receipts"
                )
                or (),
                raster_figured_area_receipts=pkt.get(
                    "raster_figured_area_receipts"
                )
                or (),
                raster_w10_deduction_authority_receipts=pkt.get(
                    "raster_w10_deduction_authority_receipts"
                )
                or (),
                raster_w9_topology_receipts=pkt.get(
                    "raster_w9_topology_receipts"
                )
                or (),
                raster_w4_length_receipts=pkt.get(
                    "raster_w4_length_receipts"
                )
                or (),
                raster_w4_thickness_receipts=pkt.get(
                    "raster_w4_thickness_receipts"
                )
                or (),
                raster_finish_under_wall_receipts=pkt.get(
                    "raster_finish_under_wall_receipts"
                )
                or (),
                raster_w10_height_receipts=pkt.get(
                    "raster_w10_height_receipts"
                )
                or (),
                raster_w10_openings_receipts=pkt.get(
                    "raster_w10_openings_receipts"
                )
                or (),
                raster_multiple_snapshot_receipts=pkt.get(
                    "raster_multiple_snapshot_receipts"
                )
                or (),
                raster_w7_host_receipts=pkt.get(
                    "raster_w7_host_receipts"
                )
                or (),
                raster_duplicate_wall_id_receipts=pkt.get(
                    "raster_duplicate_wall_id_receipts"
                )
                or (),
                raster_overlapping_source_segment_receipts=pkt.get(
                    "raster_overlapping_source_segment_receipts"
                )
                or (),
                raster_bare_viewport_level_receipts=pkt.get(
                    "raster_bare_viewport_level_receipts"
                )
                or (),
                raster_physical_identities_receipts=pkt.get(
                    "raster_physical_identities_receipts"
                )
                or (),
                raster_legacy_default_receipts=pkt.get(
                    "raster_legacy_default_receipts"
                )
                or (),
                raster_scale_binding_universe_receipts=pkt.get(
                    "raster_scale_binding_universe_receipts"
                )
                or (),
                raster_default_collector_receipts=pkt.get(
                    "raster_default_collector_receipts"
                )
                or (),
                raster_historical_body_receipts=pkt.get(
                    "raster_historical_body_receipts"
                )
                or (),
                raster_published_count_receipts=pkt.get(
                    "raster_published_count_receipts"
                )
                or (),
                raster_append_only_area_receipts=pkt.get(
                    "raster_append_only_area_receipts"
                )
                or (),
                raster_non_floor_plan_page_receipts=pkt.get(
                    "raster_non_floor_plan_page_receipts"
                )
                or (),
                raster_published_net_wall_receipts=pkt.get(
                    "raster_published_net_wall_receipts"
                )
                or (),
                raster_shadow_hosted_span_receipts=pkt.get(
                    "raster_shadow_hosted_span_receipts"
                )
                or (),
                raster_unsupported_opening_area_receipts=pkt.get(
                    "raster_unsupported_opening_area_receipts"
                )
                or (),
                raster_hosted_evidence_found_receipts=pkt.get(
                    "raster_hosted_evidence_found_receipts"
                )
                or (),
                raster_hosted_evidence_abstained_receipts=pkt.get(
                    "raster_hosted_evidence_abstained_receipts"
                )
                or (),
                raster_opening_provenance_shadow_receipts=pkt.get(
                    "raster_opening_provenance_shadow_receipts"
                )
                or (),
                raster_opening_deduction_readiness_receipts=pkt.get(
                    "raster_opening_deduction_readiness_receipts"
                )
                or (),
                raster_unwired_wall_net_area_receipts=pkt.get(
                    "raster_unwired_wall_net_area_receipts"
                )
                or (),
                raster_schedule_tag_deduction_receipts=pkt.get(
                    "raster_schedule_tag_deduction_receipts"
                )
                or (),
                raster_w7_hatch_span_unreconciled_receipts=pkt.get(
                    "raster_w7_hatch_span_unreconciled_receipts"
                )
                or (),
                raster_width_without_scale_receipts=pkt.get(
                    "raster_width_without_scale_receipts"
                )
                or (),
                raster_fill_hits_zero_receipts=pkt.get(
                    "raster_fill_hits_zero_receipts"
                )
                or (),
                raster_new_shadow_opening_count_receipts=pkt.get(
                    "raster_new_shadow_opening_count_receipts"
                )
                or (),
                raster_candidate_multi_receipts=pkt.get(
                    "raster_candidate_multi_receipts"
                )
                or (),
                raster_pt_band_pair_receipts=pkt.get(
                    "raster_pt_band_pair_receipts"
                )
                or (),
                raster_gold_free_shadow_receipts=pkt.get(
                    "raster_gold_free_shadow_receipts"
                )
                or (),
                raster_canonical_wall_openings_receipts=pkt.get(
                    "raster_canonical_wall_openings_receipts"
                )
                or (),
                raster_canonical_opening_takeoff_receipts=pkt.get(
                    "raster_canonical_opening_takeoff_receipts"
                )
                or (),
                raster_gold_join_evaluator_receipts=pkt.get(
                    "raster_gold_join_evaluator_receipts"
                )
                or (),
                raster_unsealed_shadow_bundle_receipts=pkt.get(
                    "raster_unsealed_shadow_bundle_receipts"
                )
                or (),
                raster_abstained_takeoff_row_receipts=pkt.get(
                    "raster_abstained_takeoff_row_receipts"
                )
                or (),
                raster_compare_shadow_quantities_receipts=pkt.get(
                    "raster_compare_shadow_quantities_receipts"
                )
                or (),
                raster_migration_extract_pipeline_receipts=pkt.get(
                    "raster_migration_extract_pipeline_receipts"
                )
                or (),
                raster_opening_count_migration_gate_receipts=pkt.get(
                    "raster_opening_count_migration_gate_receipts"
                )
                or (),
                raster_later_boundary_receipts=pkt.get(
                    "raster_later_boundary_receipts"
                )
                or (),
                raster_unreviewed_ai_row_receipts=pkt.get(
                    "raster_unreviewed_ai_row_receipts"
                )
                or (),
                raster_frozen_provider_output_receipts=pkt.get(
                    "raster_frozen_provider_output_receipts"
                )
                or (),
                raster_eligibility_decision_receipts=pkt.get(
                    "raster_eligibility_decision_receipts"
                )
                or (),
                raster_extract_after_seal_receipts=pkt.get(
                    "raster_extract_after_seal_receipts"
                )
                or (),
                raster_legacy_envelope_receipts=pkt.get(
                    "raster_legacy_envelope_receipts"
                )
                or (),
                raster_room_face_takeoff_receipts=pkt.get(
                    "raster_room_face_takeoff_receipts"
                )
                or (),
                raster_analyse_pdf_page_receipts=pkt.get(
                    "raster_analyse_pdf_page_receipts"
                )
                or (),
                raster_ghost_retention_receipts=pkt.get(
                    "raster_ghost_retention_receipts"
                )
                or (),
                raster_page_unit_receipts=pkt.get(
                    "raster_page_unit_receipts"
                )
                or (),
                raster_provisional_authority_receipts=pkt.get(
                    "raster_provisional_authority_receipts"
                )
                or (),
                raster_dropped_graphic_state_receipts=pkt.get(
                    "raster_dropped_graphic_state_receipts"
                )
                or (),
                raster_ambiguous_room_label_receipts=pkt.get(
                    "raster_ambiguous_room_label_receipts"
                )
                or (),
                raster_two_texts_in_room_receipts=pkt.get(
                    "raster_two_texts_in_room_receipts"
                )
                or (),
                raster_w10_review_state_receipts=pkt.get(
                    "raster_w10_review_state_receipts"
                )
                or (),
                raster_three_room_wall_receipts=pkt.get(
                    "raster_three_room_wall_receipts"
                )
                or (),
                raster_diagnostic_harness_receipts=pkt.get(
                    "raster_diagnostic_harness_receipts"
                )
                or (),
                raster_entity_evidence_receipts=pkt.get(
                    "raster_entity_evidence_receipts"
                )
                or (),
                raster_w2_page_point_receipts=pkt.get(
                    "raster_w2_page_point_receipts"
                )
                or (),
                raster_empty_id_receipts=pkt.get(
                    "raster_empty_id_receipts"
                )
                or (),
                raster_stable_contract_receipts=pkt.get(
                    "raster_stable_contract_receipts"
                )
                or (),
                raster_viewport_bbox_receipts=pkt.get(
                    "raster_viewport_bbox_receipts"
                )
                or (),
                raster_allow_derived_receipts=pkt.get(
                    "raster_allow_derived_receipts"
                )
                or (),
                raster_w9_reconciliation_receipts=pkt.get(
                    "raster_w9_reconciliation_receipts"
                )
                or (),
                raster_w4_double_line_receipts=pkt.get(
                    "raster_w4_double_line_receipts"
                )
                or (),
                raster_unused_room_label_receipts=pkt.get(
                    "raster_unused_room_label_receipts"
                )
                or (),
                raster_fill_hatch_unavailable_receipts=pkt.get(
                    "raster_fill_hatch_unavailable_receipts"
                )
                or (),
                raster_w5_empty_label_receipts=pkt.get(
                    "raster_w5_empty_label_receipts"
                )
                or (),
                raster_diagnostic_payload_receipts=pkt.get(
                    "raster_diagnostic_payload_receipts"
                )
                or (),
                raster_w4_metres_null_receipts=pkt.get(
                    "raster_w4_metres_null_receipts"
                )
                or (),
                raster_w4_representation_receipts=pkt.get(
                    "raster_w4_representation_receipts"
                )
                or (),
                raster_w4_interior_exterior_receipts=pkt.get(
                    "raster_w4_interior_exterior_receipts"
                )
                or (),
                raster_w7_hosted_unreachable_receipts=pkt.get(
                    "raster_w7_hosted_unreachable_receipts"
                )
                or (),
                raster_w5_duplicate_polygon_receipts=pkt.get(
                    "raster_w5_duplicate_polygon_receipts"
                )
                or (),
                raster_w4_continues_as_receipts=pkt.get(
                    "raster_w4_continues_as_receipts"
                )
                or (),
                raster_w6_interior_exterior_receipts=pkt.get(
                    "raster_w6_interior_exterior_receipts"
                )
                or (),
                raster_w4_status_candidate_receipts=pkt.get(
                    "raster_w4_status_candidate_receipts"
                )
                or (),
                raster_w5_page_pts2_receipts=pkt.get(
                    "raster_w5_page_pts2_receipts"
                )
                or (),
                raster_diagnostic_canonical_json_receipts=pkt.get(
                    "raster_diagnostic_canonical_json_receipts"
                )
                or (),
                raster_w8_attach_labels_receipts=pkt.get(
                    "raster_w8_attach_labels_receipts"
                )
                or (),
                raster_w4_non_simple_chain_receipts=pkt.get(
                    "raster_w4_non_simple_chain_receipts"
                )
                or (),
                raster_w5_unbounded_exterior_receipts=pkt.get(
                    "raster_w5_unbounded_exterior_receipts"
                )
                or (),
                raster_w4_chain_blocked_receipts=pkt.get(
                    "raster_w4_chain_blocked_receipts"
                )
                or (),
                raster_w10_id_reuse_receipts=pkt.get(
                    "raster_w10_id_reuse_receipts"
                )
                or (),
                raster_w4_thickness_provisional_receipts=pkt.get(
                    "raster_w4_thickness_provisional_receipts"
                )
                or (),
                raster_w10_floor_area_receipts=pkt.get(
                    "raster_w10_floor_area_receipts"
                )
                or (),
                raster_w10_wall_height_receipts=pkt.get(
                    "raster_w10_wall_height_receipts"
                )
                or (),
                raster_w10_room_height_receipts=pkt.get(
                    "raster_w10_room_height_receipts"
                )
                or (),
                raster_w10_unresolved_endpoints_receipts=pkt.get(
                    "raster_w10_unresolved_endpoints_receipts"
                )
                or (),
                raster_w10_canonical_opening_receipts=pkt.get(
                    "raster_w10_canonical_opening_receipts"
                )
                or (),
                raster_w10_building_receipts=pkt.get(
                    "raster_w10_building_receipts"
                )
                or (),
                raster_w10_level_elevation_receipts=pkt.get(
                    "raster_w10_level_elevation_receipts"
                )
                or (),
                raster_w10_room_number_receipts=pkt.get(
                    "raster_w10_room_number_receipts"
                )
                or (),
                raster_w10_quantity_evidence_receipts=pkt.get(
                    "raster_w10_quantity_evidence_receipts"
                )
                or (),
                raster_w10_level_index_receipts=pkt.get(
                    "raster_w10_level_index_receipts"
                )
                or (),
                raster_w10_canonical_floor_receipts=pkt.get(
                    "raster_w10_canonical_floor_receipts"
                )
                or (),
                raster_w10_canonical_ceiling_receipts=pkt.get(
                    "raster_w10_canonical_ceiling_receipts"
                )
                or (),
                raster_w10_canonical_roof_receipts=pkt.get(
                    "raster_w10_canonical_roof_receipts"
                )
                or (),
                raster_w10_finish_surfaces_receipts=pkt.get(
                    "raster_w10_finish_surfaces_receipts"
                )
                or (),
                raster_w10_space_name_receipts=pkt.get(
                    "raster_w10_space_name_receipts"
                )
                or (),
                raster_w10_canonical_soffit_receipts=pkt.get(
                    "raster_w10_canonical_soffit_receipts"
                )
                or (),
                raster_w10_canonical_column_receipts=pkt.get(
                    "raster_w10_canonical_column_receipts"
                )
                or (),
                raster_w10_live_extraction_receipts=pkt.get(
                    "raster_w10_live_extraction_receipts"
                )
                or (),
                raster_w10_canonical_balcony_receipts=pkt.get(
                    "raster_w10_canonical_balcony_receipts"
                )
                or (),
                raster_w10_canonical_parapet_receipts=pkt.get(
                    "raster_w10_canonical_parapet_receipts"
                )
                or (),
                raster_w10_interior_exterior_receipts=pkt.get(
                    "raster_w10_interior_exterior_receipts"
                )
                or (),
                raster_w10_canonical_balustrade_receipts=pkt.get(
                    "raster_w10_canonical_balustrade_receipts"
                )
                or (),
                raster_w10_canonical_screen_receipts=pkt.get(
                    "raster_w10_canonical_screen_receipts"
                )
                or (),
                raster_w10_ambiguous_host_receipts=pkt.get(
                    "raster_w10_ambiguous_host_receipts"
                )
                or (),
                raster_w10_level_review_receipts=pkt.get(
                    "raster_w10_level_review_receipts"
                )
                or (),
                raster_w10_host_ids_receipts=pkt.get(
                    "raster_w10_host_ids_receipts"
                )
                or (),
                raster_w10_w8_receipts=pkt.get(
                    "raster_w10_w8_receipts"
                )
                or (),
            )
            if isinstance(gate, Mapping) and gate.get("skip_unique_bind"):
                if cursor_corroborated_figured_area_section_handoff is not None:
                    section = cursor_corroborated_figured_area_section_handoff(gate=gate)
                    if (
                        isinstance(section, Mapping)
                        and section.get(
                            "issue_section_quantity_from_corroborated_figured_area"
                        )
                    ):
                        ev = getattr(area, "area_evidence", None)
                        section_handoffs_acc.append(
                            {
                                "canonical_floor_id": getattr(
                                    floor, "canonical_floor_id", None
                                ),
                                "proposed_room_label": room_label,
                                **dict(section),
                                "area_record_normalized_m2": getattr(
                                    ev, "normalized_value", None
                                ),
                                "measurement_authorized": False,
                                "commercial_publishable": False,
                            }
                        )
                continue
        elif open_plan_section_names and room_label in open_plan_section_names:
            continue

        if not unique_owner or same_sheet or not cover_ok or bundle is None:
            continue

        if len(code_counts) != 1:
            continue
        material_code, mark_count = next(iter(code_counts.items()))
        if mark_count != 1:
            continue

        corr = box_correspondence(
            box_sup,
            lines_support=bundle["lines_sup"],
            lines_target=bundle["lines_tgt"],
            orientation=orientation,
            translation=translation,
            band=(3.0, 36.0),
        )
        if not corr.get("wall_bounded_on_both_sheets", False):
            continue
        measured_sides = corr["sides"]
        side_ious = {
            side: measured_sides[side]["covered_interval_iou"]
            for side in ("x0", "x1", "y0", "y1")
        }
        full_sides = [
            side for side, iou in side_ious.items()
            if type(iou) in (int, float) and math.isfinite(iou) and SIDE_FULL <= iou <= 1.0
        ]
        # Three full sides are still required. The fourth can only be
        # admitted through its actual source jamb and measured flank proof.
        if len(full_sides) < 3 or any(
            type(iou) not in (int, float) or not math.isfinite(iou) or not 0.0 <= iou <= 1.0
            for iou in side_ious.values()
        ):
            continue

        schedule_pages = _door_schedule_pages(sha, payload)
        doorway_res = _authenticate_doorway_transition(
            target_words=bundle["target_words"],
            schedule_pages=schedule_pages,
            box_sup=box_sup,
            box_tgt=box_tgt,
            target_page_id=target_page_id,
            room_label=room_label,
            side_ious=side_ious,
            measured_sides=measured_sides,
            translation=translation,
        )
        if doorway_res is None:
            continue
        doorway, doorway_wall_cov = doorway_res

        # Non-doorway sides must all satisfy SIDE_FULL; doorway side satisfies
        # either SIDE_FULL directly or doorway_wall_cov >= SIDE_FULL.
        if any(
            (side_ious[s] is None or side_ious[s] < SIDE_FULL)
            for s in ("x0", "x1", "y0", "y1")
            if s != doorway.wall_side
        ):
            continue
        if (side_ious[doorway.wall_side] or 0.0) < SIDE_FULL and (
            doorway_wall_cov is None or doorway_wall_cov < SIDE_FULL
        ):
            continue

        side_kinds = {
            side: (
                "with_openings"
                if side == doorway.wall_side and (side_ious[side] or 0.0) < SIDE_FULL
                else ("door" if side == doorway.wall_side else "full")
            )
            for side in ("x0", "x1", "y0", "y1")
        }
        wall_equivalences = tuple(
            CrossSheetWallEquivalenceRecord(
                support_page_id=support_page_id,
                target_page_id=target_page_id,
                side_name=side,
                support_face_coord=(
                    box_sup[0] if side == "x0" else box_sup[2] if side == "x1"
                    else box_sup[1] if side == "y0" else box_sup[3]
                ),
                target_face_coord=(
                    box_tgt[0] if side == "x0" else box_tgt[2] if side == "x1"
                    else box_tgt[1] if side == "y0" else box_tgt[3]
                ),
                covered_interval_iou=float(side_ious[side]),
                doorway_wall_coverage=(
                    doorway_wall_cov if side == doorway.wall_side else None
                ),
                status=EvidenceResolutionStatus.CORROBORATED,
                doorway_transition=doorway if side == doorway.wall_side else None,
            )
            for side in ("x0", "x1", "y0", "y1")
        )

        rec_id = stable_contract_id(
            "source_cross_view_floor_correspondence_record",
            {
                "selector": {
                    "document_id": floor.document_id,
                    "revision_id": rev_id,
                    "source_sha256": sha,
                    "snapshot_id": floor.snapshot_id,
                    "support_page_id": support_page_id,
                    "target_page_id": target_page_id,
                    "material_code": material_code,
                    "support_box": [round(v, 3) for v in box_sup],
                },
                "canonical_floor_id": floor.canonical_floor_id,
                "physical_room_id": floor.room_entity_id,
                "status": EvidenceResolutionStatus.CORROBORATED.value,
            },
            digest_chars=20,
        )
        record = SourceCrossViewFloorCorrespondenceRecord(
            record_id=rec_id,
            canonical_floor_id=floor.canonical_floor_id,
            physical_room_id=floor.room_entity_id,
            source_room_face_record_id=floor.source_room_face_record_id,
            support_page_id=support_page_id,
            target_page_id=target_page_id,
            material_code=material_code,
            support_dimension_box_pdf_pts=box_sup,
            target_box_pdf_pts=box_tgt,
            registration_orientation=orientation,
            registration_translation_pdf_pts=translation,
            registration_scale=1.0,
            registration_support_pt=bundle["registration_support_pt"],
            registration_runner_up_support_pt=bundle["registration_runner_up_support_pt"],
            registration_null_support_pt=bundle["registration_null_support_pt"],
            wall_bounded_on_both_sheets=True,
            wall_evidence_identical_on_both_sheets=True,
            side_kinds=side_kinds,
            finish_codes_in_box={material_code: 1},
            cross_sheet_wall_equivalences=wall_equivalences,
            doorway_transitions=(doorway,),
            status=EvidenceResolutionStatus.CORROBORATED,
            reason_codes=("source_universal_cross_sheet_floor_correspondence_resolved",),
            authority_blockers=(),
            commercial_projection_allowed=True,
            takeoff_eligible=True,
            document_id=floor.document_id,
            revision_id=rev_id,
            source_sha256=sha,
            snapshot_id=floor.snapshot_id,
        )
        issued = _REGISTERED_FLOOR_CORRESPONDENCES_BY_SNAPSHOT.register_issued(
            ((str(floor.snapshot_id), str(rec_id)), (str(rev_id), str(rec_id))),
            record,
        )
        registered.append(issued)

    return SourceFloorFinishCorrespondenceRecords(registered, section_handoffs_acc)


__all__ = [
    "SourceFloorFinishCorrespondenceRecords",
    "register_cross_sheet_floor_finish_correspondences",
]
