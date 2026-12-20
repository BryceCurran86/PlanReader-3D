"""Cursor MB05/MB06/MB07 shadow assist — never FIRM / commercial.

MB05: classify interior exclusion rings as structural-wall cavity vs
removable fixture vs ABSTAIN (generic geometry + fixture evidence only).
MB06: candidate net physical room area = parent ring minus classified
exclusions; scale only if a caller supplies an already-bound mm/pt factor
from ``bind_viewport_scale`` (this module never resolves scale).
MB07: group open-plan section labels that share one parent ring without a
drawn wall partition between them — candidate section evidence only.

Detection is not measurement. No job-specific room names in production
rules. No edits to Claude ring producers or GPT section/composition files.
"""
from __future__ import annotations

from typing import Any, Mapping, Sequence

_DENY = {
    "wall_authority": False,
    "physical_room_authenticated": False,
    "host_authenticated": False,
    "measurement_authorized": False,
    "commercial_publishable": False,
    "takeoff_eligible": False,
    "prediction_input": False,
    "mutates_canonical_walls_openings_rooms": False,
    "scale_authority": False,
}

_CLASS_STRUCTURAL = "structural_wall_cavity"
_CLASS_FIXTURE = "removable_fixture"
_CLASS_ABSTAIN = "ambiguous_exclusion"

# Compact islands without wall-thickness evidence lean fixture; large
# enclosed voids with wall-path boundary evidence lean structural cavity.
_COMPACT_FIXTURE_AREA_PT2 = 2500.0
_WALL_PATH_HIT_MIN = 2


def _deny(**extra: Any) -> dict[str, Any]:
    out = dict(_DENY)
    out.update(extra)
    return out


def _poly_area(pts: Sequence[Sequence[float]]) -> float:
    if len(pts) < 3:
        return 0.0
    area = 0.0
    n = len(pts)
    for i in range(n):
        x0, y0 = float(pts[i][0]), float(pts[i][1])
        x1, y1 = float(pts[(i + 1) % n][0]), float(pts[(i + 1) % n][1])
        area += x0 * y1 - x1 * y0
    return abs(area) * 0.5


def _bbox(pts: Sequence[Sequence[float]]) -> tuple[float, float, float, float] | None:
    if len(pts) < 2:
        return None
    xs = [float(p[0]) for p in pts]
    ys = [float(p[1]) for p in pts]
    return (min(xs), min(ys), max(xs), max(ys))


def _point_in_bbox(x: float, y: float, box: Sequence[float]) -> bool:
    return box[0] <= x <= box[2] and box[1] <= y <= box[3]


def _bbox_overlap(a: Sequence[float], b: Sequence[float]) -> bool:
    return not (a[2] < b[0] or b[2] < a[0] or a[3] < b[1] or b[3] < a[1])


def _mid(box: Sequence[float]) -> tuple[float, float]:
    return ((float(box[0]) + float(box[2])) * 0.5, (float(box[1]) + float(box[3])) * 0.5)


def classify_internal_exclusion_rings_shadow(
    *,
    parent_ring_pdf_pts: Sequence[Sequence[float]] | None = None,
    interior_hole_rings_pdf_pts: Sequence[Sequence[Sequence[float]]] | None = None,
    fixture_candidate_bboxes: Sequence[Sequence[float]] | None = None,
    fixture_typed_count: int = 0,
    bounding_wall_path_indices_per_hole: Sequence[Sequence[int]] | None = None,
    page_index: int | None = None,
    source_sha256: str | None = None,
) -> dict[str, Any]:
    """MB05: classify each interior exclusion ring. Never deletes geometry."""
    parent = tuple(tuple(map(float, p)) for p in (parent_ring_pdf_pts or ()))
    holes = tuple(
        tuple(tuple(map(float, p)) for p in hole)
        for hole in (interior_hole_rings_pdf_pts or ())
        if hole
    )
    fixture_boxes = [
        tuple(map(float, b))
        for b in (fixture_candidate_bboxes or ())
        if b is not None and len(b) >= 4
    ]
    wall_hits = list(bounding_wall_path_indices_per_hole or ())

    if not parent or not holes:
        return _deny(
            lane="mb05_internal_exclusion_classification",
            status="ABSTAINED",
            reason="no_parent_ring_or_interior_exclusions",
            classifications=(),
            page_index=page_index,
            source_sha256=source_sha256,
            n=0,
        )

    rows: list[dict[str, Any]] = []
    for i, hole in enumerate(holes):
        area = _poly_area(hole)
        box = _bbox(hole)
        hits = ()
        if i < len(wall_hits) and wall_hits[i] is not None:
            hits = tuple(int(x) for x in wall_hits[i] if type(x) is int or str(x).isdigit())
        fixture_overlap = False
        if box is not None:
            fixture_overlap = any(_bbox_overlap(box, fb) for fb in fixture_boxes)

        structural_votes = 0
        fixture_votes = 0
        reasons: list[str] = []

        if len(hits) >= _WALL_PATH_HIT_MIN:
            structural_votes += 1
            reasons.append("hole_boundary_touches_retained_wall_paths")
        if area >= _COMPACT_FIXTURE_AREA_PT2 and len(hits) >= 1:
            structural_votes += 1
            reasons.append("large_exclusion_with_wall_path_support")
        if fixture_overlap:
            fixture_votes += 1
            reasons.append("overlaps_typed_or_blanked_fixture_bbox")
        if area > 0.0 and area < _COMPACT_FIXTURE_AREA_PT2 and fixture_overlap and len(hits) < _WALL_PATH_HIT_MIN:
            fixture_votes += 1
            reasons.append("compact_island_with_local_fixture_evidence")
        if fixture_typed_count > 0 and fixture_overlap:
            fixture_votes += 1
            reasons.append("fixture_type_evidence_present")

        if structural_votes > 0 and fixture_votes > 0:
            klass = _CLASS_ABSTAIN
            status = "ABSTAINED"
            reason = "conflicting_structural_and_fixture_evidence"
        elif structural_votes > fixture_votes:
            klass = _CLASS_STRUCTURAL
            status = "CANDIDATE"
            reason = "structural_wall_cavity_candidate"
        elif fixture_votes > structural_votes:
            klass = _CLASS_FIXTURE
            status = "CANDIDATE"
            reason = "removable_fixture_exclusion_candidate"
        else:
            klass = _CLASS_ABSTAIN
            status = "ABSTAINED"
            reason = "insufficient_exclusion_classification_evidence"

        rows.append(
            {
                "exclusion_index": i,
                "classification": klass,
                "status": status,
                "reason": reason,
                "evidence_notes": tuple(reasons),
                "area_pt2": area,
                "bbox_pdf_pts": list(box) if box is not None else None,
                "bounding_wall_path_indices": list(hits),
                "wall_authority": False,
                "measurement_authorized": False,
                "commercial_publishable": False,
            }
        )

    classified = [r for r in rows if r["status"] == "CANDIDATE"]
    return _deny(
        lane="mb05_internal_exclusion_classification",
        status="CANDIDATE" if classified else "ABSTAINED",
        reason=(
            "internal_exclusions_classified_as_candidates"
            if classified
            else "all_internal_exclusions_abstained"
        ),
        classifications=tuple(rows),
        n=len(rows),
        structural_wall_cavity_count=sum(
            1 for r in rows if r["classification"] == _CLASS_STRUCTURAL
        ),
        removable_fixture_count=sum(
            1 for r in rows if r["classification"] == _CLASS_FIXTURE
        ),
        ambiguous_count=sum(
            1 for r in rows if r["classification"] == _CLASS_ABSTAIN
        ),
        page_index=page_index,
        source_sha256=source_sha256,
        deletes_exclusion_geometry=False,
    )


def net_physical_room_area_candidate_shadow(
    *,
    parent_ring_pdf_pts: Sequence[Sequence[float]] | None = None,
    exclusion_classifications: Sequence[Mapping[str, Any]] | None = None,
    bound_mm_per_pt: float | None = None,
    page_index: int | None = None,
    source_sha256: str | None = None,
) -> dict[str, Any]:
    """MB06: candidate net area. Never grants measurement authority."""
    parent = tuple(tuple(map(float, p)) for p in (parent_ring_pdf_pts or ()))
    gross = _poly_area(parent)
    if gross <= 0.0:
        return _deny(
            lane="mb06_net_physical_room_area",
            status="ABSTAINED",
            reason="parent_ring_area_unavailable",
            page_index=page_index,
            source_sha256=source_sha256,
        )

    structural_pt2 = 0.0
    fixture_pt2 = 0.0
    ambiguous_pt2 = 0.0
    for row in exclusion_classifications or ():
        if not isinstance(row, Mapping):
            continue
        area = float(row.get("area_pt2") or 0.0)
        if area <= 0.0:
            continue
        klass = str(row.get("classification") or "")
        if klass == _CLASS_STRUCTURAL:
            structural_pt2 += area
        elif klass == _CLASS_FIXTURE:
            fixture_pt2 += area
        else:
            ambiguous_pt2 += area

    # Removable fixture ink is not a void in the physical room. Restore
    # those footprints to the net surface; only structural exclusions deduct.
    # Unresolved holes prevent authorization, not an invented deduction.
    net_pt2 = max(0.0, gross - structural_pt2)
    has_ambiguous = ambiguous_pt2 > 0.0
    status = "ABSTAINED" if has_ambiguous else "CANDIDATE"
    reason = (
        "ambiguous_exclusions_block_net_area"
        if has_ambiguous
        else "net_physical_room_area_candidate_only"
    )

    mm_per_pt = None
    if bound_mm_per_pt is not None:
        try:
            value = float(bound_mm_per_pt)
        except (TypeError, ValueError):
            value = float("nan")
        import math
        if value > 0.0 and math.isfinite(value):
            mm_per_pt = value

    net_m2 = None
    if mm_per_pt is not None:
        # pt -> mm -> m: (pt * mm_per_pt / 1000)^2
        net_m2 = (net_pt2 ** 0.5 * mm_per_pt / 1000.0) ** 2 if net_pt2 > 0 else 0.0
        # Prefer direct area scale: (mm_per_pt/1000)^2 * pt2
        net_m2 = net_pt2 * ((mm_per_pt / 1000.0) ** 2)

    return _deny(
        lane="mb06_net_physical_room_area",
        status=status,
        reason=reason,
        gross_area_pt2=gross,
        structural_exclusion_pt2=structural_pt2,
        removable_fixture_exclusion_pt2=fixture_pt2,
        ambiguous_exclusion_pt2=ambiguous_pt2,
        net_area_pt2=net_pt2,
        net_area_m2_candidate=net_m2,
        bound_mm_per_pt_supplied=mm_per_pt is not None,
        scale_authority=False,
        measurement_authorized=False,
        page_index=page_index,
        source_sha256=source_sha256,
        invents_parent_ring=False,
    )


def grouped_open_plan_section_floor_evidence_shadow(
    *,
    section_labels: Sequence[Mapping[str, Any]] | None = None,
    parent_ring_pdf_pts: Sequence[Sequence[float]] | None = None,
    wall_segment_bboxes: Sequence[Sequence[float]] | None = None,
    shared_finish_codes: Sequence[str] | None = None,
    page_index: int | None = None,
    source_sha256: str | None = None,
) -> dict[str, Any]:
    """MB07: group section labels inside one parent without inventing walls.

    Labels must sit inside the parent ring bbox. A wall segment bbox that
    separates two label midpoints (crosses the segment between them) blocks
    grouping for that pair. Shared finish codes are corroboration only.
    """
    parent = tuple(tuple(map(float, p)) for p in (parent_ring_pdf_pts or ()))
    parent_box = _bbox(parent) if parent else None
    labels_in: list[dict[str, Any]] = []
    for raw in section_labels or ():
        if not isinstance(raw, Mapping):
            continue
        box = raw.get("bbox") or raw.get("label_bbox") or raw.get("bbox_pdf_pts")
        if box is None or len(box) < 4:
            continue
        box_t = tuple(map(float, box[:4]))
        mx, my = _mid(box_t)
        if parent_box is not None and not _point_in_bbox(mx, my, parent_box):
            continue
        text = str(raw.get("text") or raw.get("label") or "").strip()
        if not text:
            continue
        # Without a parent ring, only accept rows already marked as open-plan
        # section evidence (or carrying a finish code). Raw OCR/page words are
        # not section authority by themselves.
        if parent_box is None:
            marked = bool(raw.get("open_plan_section") or raw.get("is_section_label"))
            has_finish = bool(str(raw.get("finish_code") or raw.get("code") or "").strip())
            if not (marked or has_finish):
                continue
        labels_in.append(
            {
                "text": text,
                "bbox_pdf_pts": list(box_t),
                "midpoint": (mx, my),
                "finish_code": str(raw.get("finish_code") or raw.get("code") or "").strip().upper() or None,
            }
        )

    if len(labels_in) < 2:
        return _deny(
            lane="mb07_grouped_open_plan_section_floor",
            status="ABSTAINED",
            reason="fewer_than_two_section_labels_inside_parent",
            section_labels=tuple(labels_in),
            page_index=page_index,
            source_sha256=source_sha256,
            invents_section_walls=False,
            invents_section_polygons=False,
        )

    walls = [
        tuple(map(float, b[:4]))
        for b in (wall_segment_bboxes or ())
        if b is not None and len(b) >= 4
    ]

    def _segment_blocked(a: tuple[float, float], b: tuple[float, float]) -> bool:
        # Axis-aligned separator heuristic: a wall bbox intersects the
        # axis-aligned band between the two label midpoints.
        lo_x, hi_x = (a[0], b[0]) if a[0] <= b[0] else (b[0], a[0])
        lo_y, hi_y = (a[1], b[1]) if a[1] <= b[1] else (b[1], a[1])
        band = (lo_x, lo_y, hi_x, hi_y)
        # Ignore degenerate / touching endpoints by requiring a positive span.
        if hi_x - lo_x < 1.0 and hi_y - lo_y < 1.0:
            return False
        for wb in walls:
            if not _bbox_overlap(band, wb):
                continue
            # Require the wall box to sit strictly between the midpoints on at
            # least one axis so a shared outer wall does not block grouping.
            between_x = wb[0] > lo_x + 0.5 and wb[2] < hi_x - 0.5
            between_y = wb[1] > lo_y + 0.5 and wb[3] < hi_y - 0.5
            if between_x or between_y:
                return True
        return False

    blocked_pairs = 0
    for i in range(len(labels_in)):
        for j in range(i + 1, len(labels_in)):
            if _segment_blocked(labels_in[i]["midpoint"], labels_in[j]["midpoint"]):
                blocked_pairs += 1

    finish_codes = {
        str(c).strip().upper()
        for c in (shared_finish_codes or ())
        if str(c).strip()
    }
    for row in labels_in:
        if row.get("finish_code"):
            finish_codes.add(str(row["finish_code"]))

    if blocked_pairs:
        return _deny(
            lane="mb07_grouped_open_plan_section_floor",
            status="ABSTAINED",
            reason="drawn_wall_evidence_separates_section_labels",
            section_labels=tuple(
                {k: v for k, v in row.items() if k != "midpoint"} for row in labels_in
            ),
            blocked_pair_count=blocked_pairs,
            shared_finish_codes=tuple(sorted(finish_codes)),
            page_index=page_index,
            source_sha256=source_sha256,
            invents_section_walls=False,
            invents_section_polygons=False,
            physical_parent_grouped=False,
        )

    from pb_cursor_raster_source_recognition_runtime import (
        cursor_parent_box_from_open_plan_section_labels,
    )

    parent_hint = cursor_parent_box_from_open_plan_section_labels(
        [{"bbox": row["bbox_pdf_pts"], "page_index": page_index} for row in labels_in]
    )

    return _deny(
        lane="mb07_grouped_open_plan_section_floor",
        status="CANDIDATE",
        reason="open_plan_section_labels_share_parent_without_drawn_partition",
        section_labels=tuple(
            {k: v for k, v in row.items() if k != "midpoint"} for row in labels_in
        ),
        section_count=len(labels_in),
        blocked_pair_count=0,
        shared_finish_codes=tuple(sorted(finish_codes)),
        parent_box_hint=parent_hint,
        page_index=page_index,
        source_sha256=source_sha256,
        invents_section_walls=False,
        invents_section_polygons=False,
        physical_parent_grouped=True,
        physical_room_authenticated=False,
        floor_measurement_complete=False,
    )


def cursor_mb05_mb06_mb07_packet(
    *,
    rings: Sequence[Any] | None = None,
    fixture_restore_evidence: Mapping[str, Any] | None = None,
    section_labels: Sequence[Mapping[str, Any]] | None = None,
    wall_segment_bboxes: Sequence[Sequence[float]] | None = None,
    shared_finish_codes: Sequence[str] | None = None,
    bound_mm_per_pt: float | None = None,
    page_index: int | None = None,
    source_sha256: str | None = None,
) -> dict[str, Any]:
    """Compose MB05→MB06→MB07 shadow packet from preview rings + fixture evidence."""
    ring_rows = list(rings or ())
    if not ring_rows:
        # MB07 can still emit open-plan section grouping from labels alone.
        # MB05/MB06 require a parent ring and correctly ABSTAIN without one.
        mb07_only = grouped_open_plan_section_floor_evidence_shadow(
            section_labels=section_labels,
            parent_ring_pdf_pts=None,
            wall_segment_bboxes=wall_segment_bboxes,
            shared_finish_codes=shared_finish_codes,
            page_index=page_index,
            source_sha256=source_sha256,
        )
        return _deny(
            lane="cursor_mb05_mb06_mb07",
            status=mb07_only.get("status") or "ABSTAINED",
            reason="no_candidate_room_rings_mb07_label_assist_only",
            mb05=classify_internal_exclusion_rings_shadow(
                page_index=page_index, source_sha256=source_sha256
            ),
            mb06=net_physical_room_area_candidate_shadow(
                page_index=page_index, source_sha256=source_sha256
            ),
            mb07=mb07_only,
            first_failing_gate="layered_room_rings_unavailable_open_to_exterior_or_empty",
            parent_hole_count=0,
            page_index=page_index,
            source_sha256=source_sha256,
        )

    # Prefer the largest candidate ring as physical parent assist (not a winner
    # for authentication — report all rings' hole classifications).
    def _ring_poly(ring: Any) -> tuple[tuple[float, float], ...]:
        if isinstance(ring, Mapping):
            pts = ring.get("polygon_pdf_pts") or ()
        else:
            pts = getattr(ring, "polygon_pdf_pts", ()) or ()
        return tuple((float(p[0]), float(p[1])) for p in pts)

    def _ring_holes(ring: Any) -> tuple[tuple[tuple[float, float], ...], ...]:
        if isinstance(ring, Mapping):
            holes = ring.get("interior_hole_rings_pdf_pts") or ()
        else:
            holes = getattr(ring, "interior_hole_rings_pdf_pts", ()) or ()
        out = []
        for hole in holes:
            out.append(tuple((float(p[0]), float(p[1])) for p in hole))
        return tuple(out)

    def _ring_wall_hits(ring: Any) -> tuple[tuple[int, ...], ...]:
        holes = _ring_holes(ring)
        if not holes:
            return ()
        if isinstance(ring, Mapping):
            raw = ring.get("bounding_wall_path_indices") or ()
        else:
            raw = getattr(ring, "bounding_wall_path_indices", ()) or ()
        # The exterior boundary inventory says nothing about any particular
        # interior hole. Only explicitly per-hole evidence is admissible.
        if isinstance(ring, Mapping):
            local = ring.get("bounding_wall_path_indices_per_hole") or ()
        else:
            local = getattr(ring, "bounding_wall_path_indices_per_hole", ()) or ()
        if len(local) != len(holes):
            return tuple(() for _ in holes)
        return tuple(tuple(int(x) for x in hit if type(x) is int and x >= 0)
                     for hit in local)

    ranked = sorted(ring_rows, key=lambda r: _poly_area(_ring_poly(r)), reverse=True)
    parent = ranked[0]
    parent_poly = _ring_poly(parent)
    holes = _ring_holes(parent)

    fixture_boxes: list[Sequence[float]] = []
    fixture_typed = 0
    fx = fixture_restore_evidence or {}
    if isinstance(fx, Mapping):
        fx02 = fx.get("fx02_typed_fixture_identity_candidates") or {}
        if isinstance(fx02, Mapping):
            fixture_typed = int(fx02.get("typed_count") or fx02.get("n") or 0)
            for cand in fx02.get("candidates") or ():
                if not isinstance(cand, Mapping):
                    continue
                box = cand.get("bbox_pdf_pts")
                if box is not None and len(box) >= 4:
                    fixture_boxes.append(box)
        fx01 = fx.get("fx01_immutable_blanked_fixture_receipts") or {}
        if isinstance(fx01, Mapping):
            for rec in fx01.get("receipts") or ():
                if not isinstance(rec, Mapping):
                    continue
                box = rec.get("bbox_pdf_pts")
                if box is not None and len(box) >= 4:
                    fixture_boxes.append(box)

    mb05 = classify_internal_exclusion_rings_shadow(
        parent_ring_pdf_pts=parent_poly,
        interior_hole_rings_pdf_pts=holes,
        fixture_candidate_bboxes=fixture_boxes,
        fixture_typed_count=fixture_typed,
        bounding_wall_path_indices_per_hole=_ring_wall_hits(parent),
        page_index=page_index,
        source_sha256=source_sha256,
    )
    mb06 = net_physical_room_area_candidate_shadow(
        parent_ring_pdf_pts=parent_poly,
        exclusion_classifications=mb05.get("classifications") or (),
        bound_mm_per_pt=bound_mm_per_pt,
        page_index=page_index,
        source_sha256=source_sha256,
    )
    mb07 = grouped_open_plan_section_floor_evidence_shadow(
        section_labels=section_labels,
        parent_ring_pdf_pts=parent_poly,
        wall_segment_bboxes=wall_segment_bboxes,
        shared_finish_codes=shared_finish_codes,
        page_index=page_index,
        source_sha256=source_sha256,
    )

    statuses = {mb05["status"], mb06["status"], mb07["status"]}
    overall = "CANDIDATE" if "CANDIDATE" in statuses else "ABSTAINED"
    return _deny(
        lane="cursor_mb05_mb06_mb07",
        status=overall,
        reason="cursor_mb05_mb06_mb07_shadow_packet",
        mb05=mb05,
        mb06=mb06,
        mb07=mb07,
        parent_ring_area_pt2=_poly_area(parent_poly),
        parent_hole_count=len(holes),
        page_index=page_index,
        source_sha256=source_sha256,
    )
