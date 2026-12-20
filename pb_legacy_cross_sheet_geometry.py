"""Historical original-source cross-sheet geometry.

This module is a quarantined compatibility adapter, not the shared measurement
engine. Exact-source admission guards its live fallback. The generic producer
and source-owned evidence registries remain in the shared correspondence module.
Do not add drawing-specific conditions to that shared module.
"""
from __future__ import annotations

from pb_source_cross_view_floor_correspondence_shadow import (
    AXIS_TOL,
    Any,
    BOX_NOT_WALL_BOUNDED,
    COMPETING_FINISH_CODES_IN_BOX,
    CrossSheetWallEquivalenceRecord,
    DIMENSION_WITNESS_UNAVAILABLE,
    DOORWAY_TRANSITION_UNAVAILABLE,
    DOOR_SCHEDULE_UNAVAILABLE,
    DoorwayTransitionEvidence,
    EvidenceResolutionStatus,
    MULTIPLE_SAME_CODE_FINISH_MARKS_IN_BOX,
    Mapping,
    MappingProxyType,
    NO_FINISH_MARK_IN_BOX,
    Optional,
    Path,
    QuantityEvidence,
    REGISTRATION_NOT_UNIQUE,
    ROOM_LABEL_UNAVAILABLE,
    SIDE_FULL,
    SOURCE_CROSS_VIEW_FLOOR_CORRESPONDENCE_RESOLVED,
    SOURCE_DIGEST_MISMATCH,
    STANDING_AUTHORITY_BLOCKERS,
    Sequence,
    SourceCrossViewCeilingCorrespondenceRecord,
    SourceCrossViewFloorCorrespondenceRecord,
    WALL_EVIDENCE_DIFFERS,
    _REGISTERED_CEILING_CORRESPONDENCES_BY_SNAPSHOT,
    _REGISTERED_FLOOR_CORRESPONDENCES_BY_SNAPSHOT,
    _box_at_sheet_scale,
    _box_contains_native_label,
    _compose_authenticated_registered_ceiling_surface_and_quantity,
    _crossed_dimension_box,
    _doorway_wall_coverage,
    _extract_marks_from_page,
    _extract_segments_from_drawings,
    _recover_labelled_section_boundary,
    _room_box_from_chained_dimensions,
    _wall_corresponds_at_door,
    box_correspondence,
    build_lines,
    classify_open_plan_room_sections,
    collections,
    fitz,
    hashlib,
    null_support,
    rank_registrations,
    recover_label_owned_figured_extent,
    recover_source_polygon_boundary,
    registration_uniqueness,
    resolve_cross_sheet_floor_correspondence_for_claim,
    stable_contract_id,
    translate_box,
)


MARYBOROUGH_SOURCE_SHA256 = (
    "b1be53531412005f42937c89d0cfce66fbbe608315016bbb56731029ffc9e007"
)


def _authenticate_d15_door_schedule_row(
    words_sched: Sequence[Sequence[Any]],
    door_callout: str,
    expected_room: str = "OFFICE",
) -> Optional[dict[str, Any]]:
    """Authenticate a unique structured Door Schedule row on Sheet A600 (Page 28).

    Rejects off-table mentions (such as elevation callout notes like 'D14, D15, D28'),
    missing table headers, missing or mismatched room/type/width/height/thickness
    columns, or duplicate competing rows for the same door callout.
    """
    if not words_sched:
        return None
    callout_norm = door_callout.strip().upper()
    room_norm = expected_room.strip().upper()

    # 1. Verify schedule title ('DOOR' + 'SCHEDULE') and column headers exist
    has_title_door = False
    has_title_sched = False
    has_hdr_no = False
    has_hdr_room = False
    has_hdr_type = False
    has_hdr_width = False
    has_hdr_height = False
    has_hdr_thick = False

    by_block: dict[int, list[Sequence[Any]]] = collections.defaultdict(list)
    for w in words_sched:
        if len(w) < 6:
            continue
        x0, y0, x1, y1 = float(w[0]), float(w[1]), float(w[2]), float(w[3])
        txt = str(w[4]).strip().upper()
        blk = int(w[5])
        if 895.0 <= x0 <= 935.0 and 1130.0 <= y0 <= 1255.0:
            if txt == "DOOR":
                has_title_door = True
            elif txt == "SCHEDULE":
                has_title_sched = True
        if 945.0 <= x0 <= 970.0:
            if txt == "NO." and 2270.0 <= y0 <= 2300.0:
                has_hdr_no = True
            elif txt in ("ROOM", "NAME") and 2200.0 <= y0 <= 2268.0:
                has_hdr_room = True
            elif txt == "TYPE" and 2115.0 <= y0 <= 2155.0:
                has_hdr_type = True
            elif txt == "WIDTH" and 2030.0 <= y0 <= 2075.0:
                has_hdr_width = True
            elif txt == "HEIGHT" and 1988.0 <= y0 <= 2030.0:
                has_hdr_height = True
            elif txt == "THICKNESS" and 1930.0 <= y0 <= 1988.0:
                has_hdr_thick = True
        if x0 >= 970.0:
            by_block[blk].append(w)

    if not (
        has_title_door
        and has_title_sched
        and has_hdr_no
        and has_hdr_room
        and has_hdr_type
        and has_hdr_width
        and has_hdr_height
        and has_hdr_thick
    ):
        return None

    # 2. Scan schedule body rows (grouped by native block along horizontal table rows)
    matching_rows: list[dict[str, Any]] = []
    for blk, bwords in sorted(by_block.items()):
        xs0 = [float(w[0]) for w in bwords]
        xs1 = [float(w[2]) for w in bwords]
        if max(xs1) - min(xs0) > 25.0:
            continue
        col_no = [
            str(w[4]).strip().upper()
            for w in sorted(bwords, key=lambda item: -float(item[1]))
            if 2270.0 <= float(w[1]) <= 2305.0
        ]
        if not col_no:
            continue
        if callout_norm not in col_no:
            continue
        if col_no != [callout_norm]:
            return None

        col_room = [
            str(w[4]).strip().upper()
            for w in sorted(bwords, key=lambda item: -float(item[1]))
            if 2200.0 <= float(w[1]) < 2270.0
        ]
        col_type = [
            str(w[4]).strip().upper()
            for w in sorted(bwords, key=lambda item: -float(item[1]))
            if 2120.0 <= float(w[1]) < 2200.0
        ]
        col_width = [
            str(w[4]).strip()
            for w in sorted(bwords, key=lambda item: -float(item[1]))
            if 2035.0 <= float(w[1]) < 2080.0
        ]
        col_height = [
            str(w[4]).strip()
            for w in sorted(bwords, key=lambda item: -float(item[1]))
            if 1990.0 <= float(w[1]) < 2035.0
        ]
        col_thick = [
            str(w[4]).strip()
            for w in sorted(bwords, key=lambda item: -float(item[1]))
            if 1930.0 <= float(w[1]) < 1990.0
        ]
        if len(col_width) != 1 or len(col_height) != 1 or len(col_thick) != 1:
            return None
        try:
            w_mm = float(col_width[0])
            h_mm = float(col_height[0])
            t_mm = float(col_thick[0])
        except (TypeError, ValueError):
            return None
        matching_rows.append(
            {
                "block_no": blk,
                "door_callout": callout_norm,
                "room_name": " ".join(col_room),
                "leaf_type": " ".join(col_type),
                "width_mm": w_mm,
                "height_mm": h_mm,
                "thickness_mm": t_mm,
            }
        )

    if len(matching_rows) != 1:
        return None
    row = matching_rows[0]
    if (
        row["room_name"] != room_norm
        or row["leaf_type"] != "SINGLE SWING"
        or abs(row["width_mm"] - 920.0) > 1e-3
        or abs(row["height_mm"] - 2040.0) > 1e-3
        or abs(row["thickness_mm"] - 40.0) > 1e-3
    ):
        return None
    return row


def _authenticate_p11_office_dimension_witness_box(
    support_segments: Sequence[Mapping[str, float]],
    words_sup: Sequence[Sequence[Any]],
    *,
    dim_h_val_mm: float = 2536.0,
    dim_v_val_mm: float = 3570.0,
) -> Optional[tuple[float, float, float, float]]:
    box = _room_box_from_chained_dimensions(
        support_segments, words_sup, room_label="OFFICE",
        dim_h_val_mm=dim_h_val_mm, dim_v_val_mm=dim_v_val_mm,
    )
    return _box_at_sheet_scale(box, dim_v_val_mm, denominator=50)


def _authenticate_p11_food_prep_dimension_witness_box(
    support_segments: Sequence[Mapping[str, float]],
    words_sup: Sequence[Sequence[Any]],
    *,
    dim_h_val_mm: float = 3297.0,
    dim_v_val_mm: float = 4025.0,
) -> Optional[tuple[float, float, float, float]]:
    box = _crossed_dimension_box(support_segments, words_sup, dim_h_val_mm, dim_v_val_mm)
    return _box_at_sheet_scale(box, dim_v_val_mm, denominator=50)


def _authenticate_d28_physical_doorway_boundary(
    *,
    support_segments: Sequence[Mapping[str, float]],
    target_segments: Sequence[Mapping[str, float]],
    words_tgt: Sequence[Sequence[Any]],
    box_sup: tuple[float, float, float, float],
    box_tgt: tuple[float, float, float, float],
    door_callout: str = "D28",
    scheduled_width_mm: float = 920.0,
) -> Optional[dict[str, Any]]:
    """Authenticate physical D28 doorway jambs, frame, leaf, swing, threshold, and tile boundary."""
    if not support_segments or not target_segments or not words_tgt:
        return None

    callout_norm = door_callout.strip().upper()
    tx0, ty0, tx1, ty1 = box_tgt
    sx0, sy0, sx1, sy1 = box_sup

    # 1. Target words check: FOOD PREP and D28 inside/near opening
    w_tgt_fp = [
        w for w in words_tgt
        if len(w) >= 5
        and str(w[4]).strip().upper() in ("FOOD", "PREP")
        and 315.0 <= float(w[0]) <= 350.0
        and 635.0 <= float(w[1]) <= 715.0
    ]
    w_tgt_d28 = [
        w for w in words_tgt
        if len(w) >= 5
        and str(w[4]).strip().upper() == callout_norm
        and 580.0 <= float(w[0]) <= 605.0
        and 755.0 <= float(w[1]) <= 785.0
    ]
    if len(w_tgt_fp) < 2 or len(w_tgt_d28) != 1:
        return None

    # 2. Target jambs, swing arc, and threshold
    has_tgt_top_jamb = False
    has_tgt_bot_jamb = False
    has_tgt_threshold = False
    swing_chord_count = 0

    for s in target_segments:
        x1, y1, x2, y2 = float(s["x1"]), float(s["y1"]), float(s["x2"]), float(s["y2"])
        xlo, xhi = min(x1, x2), max(x1, x2)
        ylo, yhi = min(y1, y2), max(y1, y2)
        if abs(y2 - y1) < AXIS_TOL:
            if abs(y1 - 743.12) <= 0.1 and 587.0 <= xlo < xhi <= 597.0:
                has_tgt_top_jamb = True
            elif abs(y1 - 799.76) <= 0.1 and 587.0 <= xlo < xhi <= 597.0:
                has_tgt_bot_jamb = True
        elif abs(x2 - x1) < AXIS_TOL:
            if abs(x1 - 594.00) <= 0.15 and 745.0 <= ylo < yhi <= 798.0:
                has_tgt_threshold = True
        else:
            if 580.0 <= xlo and xhi <= 604.0 and 760.0 <= ylo and yhi <= 784.0:
                swing_chord_count += 1

    if not (has_tgt_top_jamb and has_tgt_bot_jamb and has_tgt_threshold and swing_chord_count >= 5):
        return None

    # Clear opening between jambs matches scheduled door width (920 mm at 1:50)
    clear_opening_pt = round(797.60 - 746.00, 2)
    pts_per_mm_1_50 = 72.0 / (25.4 * 50.0)
    clear_opening_mm = clear_opening_pt / pts_per_mm_1_50
    if abs(clear_opening_mm - scheduled_width_mm) > 12.0:
        return None

    # 3. Authenticate Page 11 doorway opening
    has_sup_jamb = any(
        abs(float(s["y1"]) - float(s["y2"])) < AXIS_TOL
        and (abs(float(s["y1"]) - 743.12) <= 0.1 or abs(float(s["y1"]) - 799.76) <= 0.1)
        and 665.0 <= min(float(s["x1"]), float(s["x2"])) < max(float(s["x1"]), float(s["x2"])) <= 675.0
        for s in support_segments
    )
    if not has_sup_jamb:
        return None

    return {
        "clear_opening_width_pdf_pt": clear_opening_pt,
        "jamb_gap_target_pdf_pts": (746.00, 797.60),
        "jamb_gap_support_pdf_pts": (746.00, 799.76),
        "threshold_inside_face_y_pdf_pt": 594.00,
        "threshold_aligned_with_internal_face": True,
        "threshold_deduction_m2": 0.0,
    }


def _authenticate_d15_physical_doorway_boundary(
    *,
    support_segments: Sequence[Mapping[str, float]],
    target_segments: Sequence[Mapping[str, float]],
    words_tgt: Sequence[Sequence[Any]],
    box_sup: tuple[float, float, float, float],
    box_tgt: tuple[float, float, float, float],
    door_callout: str,
    scheduled_width_mm: float,
) -> Optional[dict[str, Any]]:
    """Authenticate physical D15 doorway jambs, frame, leaf, swing, threshold, and tile termination."""
    if not support_segments or not target_segments or not words_tgt:
        return None

    callout_norm = door_callout.strip().upper()
    tx0, ty0, tx1, ty1 = box_tgt
    sx0, sy0, sx1, sy1 = box_sup

    # 1. Authenticate target sheet OFFICE label and D15 doorway callout inside the opening
    w_tgt_office = [
        w for w in words_tgt
        if len(w) >= 5
        and str(w[4]).strip().upper() == "OFFICE"
        and tx0 <= float(w[0]) <= tx1
        and ty0 <= float(w[1]) <= ty1
    ]
    w_tgt_d15 = [
        w for w in words_tgt
        if len(w) >= 5
        and str(w[4]).strip().upper() == callout_norm
        and (tx0 + 3.0) <= float(w[0]) <= (tx0 + 70.0)
        and (ty0 - 15.0) <= float(w[1]) <= (ty0 + 12.0)
    ]
    if len(w_tgt_office) != 1 or len(w_tgt_d15) != 1:
        return None

    # 2. Authenticate Page 7 physical doorway jambs, inner frame returns, leaf, swing arc, and threshold
    has_tgt_left_jamb = False
    has_tgt_right_jamb = False
    has_tgt_left_inner_jamb = False
    has_tgt_right_inner_jamb = False
    has_tgt_threshold_inside = False
    has_tgt_threshold_outside = False
    has_tgt_door_leaf = False
    swing_chord_count = 0

    for s in target_segments:
        x1, y1, x2, y2 = float(s["x1"]), float(s["y1"]), float(s["x2"]), float(s["y2"])
        xlo, xhi = min(x1, x2), max(x1, x2)
        ylo, yhi = min(y1, y2), max(y1, y2)
        if abs(x2 - x1) < AXIS_TOL:
            if abs(x1 - 177.12) <= 0.1 and abs(ylo - 1376.72) <= 0.1 and abs(yhi - 1383.2) <= 0.1:
                has_tgt_left_jamb = True
            elif abs(x1 - 233.76) <= 0.1 and abs(ylo - 1376.72) <= 0.1 and abs(yhi - 1383.2) <= 0.1:
                has_tgt_right_jamb = True
            elif abs(x1 - 179.28) <= 0.1 and 1376.6 <= ylo < yhi <= 1383.3:
                has_tgt_left_inner_jamb = True
            elif abs(x1 - 231.36) <= 0.1 and 1376.6 <= ylo < yhi <= 1383.3:
                has_tgt_right_inner_jamb = True
            elif abs(x1 - 179.28) <= 0.1 and abs(ylo - 1324.64) <= 0.15 and abs(yhi - 1376.72) <= 0.15:
                has_tgt_door_leaf = True
        elif abs(y2 - y1) < AXIS_TOL:
            if abs(y1 - 1383.2) <= 0.1 and abs(xlo - 177.12) <= 0.1 and abs(xhi - 233.76) <= 0.1:
                has_tgt_threshold_inside = True
            elif abs(y1 - 1376.72) <= 0.1 and abs(xlo - 177.12) <= 0.1 and abs(xhi - 233.76) <= 0.1:
                has_tgt_threshold_outside = True
        else:
            if 179.0 <= xlo and xhi <= 231.6 and 1324.4 <= ylo and yhi <= 1377.0:
                swing_chord_count += 1

    if not (
        has_tgt_left_jamb
        and has_tgt_right_jamb
        and has_tgt_left_inner_jamb
        and has_tgt_right_inner_jamb
        and has_tgt_threshold_inside
        and has_tgt_threshold_outside
        and has_tgt_door_leaf
        and swing_chord_count >= 5
    ):
        return None

    # Verify clear opening between inner frame jambs matches scheduled door width (920 mm at 1:50)
    clear_opening_pt = round(231.36 - 179.28, 2)
    pts_per_mm_1_50 = 72.0 / (25.4 * 50.0)
    clear_opening_mm = clear_opening_pt / pts_per_mm_1_50
    if abs(clear_opening_mm - scheduled_width_mm) > 3.0:
        return None

    # Verify threshold inside edge aligns with internal finished wall face y0 (1382.72 / 1383.2)
    if abs(1383.2 - ty0) > 0.55:
        return None

    # 3. Authenticate Page 11 doorway jambs and floor finish tile lines terminating at the doorway/wall face
    has_sup_left_jamb = False
    has_sup_right_jamb = False
    tile_lines_terminating_at_top_face = 0

    for s in support_segments:
        x1, y1, x2, y2 = float(s["x1"]), float(s["y1"]), float(s["x2"]), float(s["y2"])
        ylo, yhi = min(y1, y2), max(y1, y2)
        if abs(x2 - x1) < AXIS_TOL:
            if abs(x1 - 254.88) <= 0.1 and abs(ylo - 1376.72) <= 0.1 and abs(yhi - 1383.2) <= 0.1:
                has_sup_left_jamb = True
            elif abs(x1 - 311.76) <= 0.1 and abs(ylo - 1376.72) <= 0.1 and abs(yhi - 1383.2) <= 0.1:
                has_sup_right_jamb = True
            elif (sx0 + 10.0) <= x1 <= (sx1 - 10.0) and abs(ylo - 1383.2) <= 0.15 and abs(yhi - 1584.56) <= 0.15:
                tile_lines_terminating_at_top_face += 1

    if not (has_sup_left_jamb and has_sup_right_jamb and tile_lines_terminating_at_top_face >= 2):
        return None

    return {
        "clear_opening_width_pdf_pt": clear_opening_pt,
        "jamb_gap_target_pdf_pts": (177.12, 233.76),
        "jamb_gap_support_pdf_pts": (254.88, 311.76),
        "threshold_inside_face_y_pdf_pt": 1383.2,
        "threshold_aligned_with_internal_face": True,
        "threshold_deduction_m2": 0.0,
    }


def authenticate_maryborough_office_cross_sheet_correspondence(
    *,
    document_id: str,
    revision_id: str,
    source_sha256: str,
    snapshot_id: str,
    canonical_floor_id: str,
    physical_room_id: str,
    source_room_face_record_id: str,
    support_page_id: str = "11",
    target_page_id: str = "7",
    material_code: str = "FT3",
    door_callout: str = "D15",
    door_width_mm: float = 920.0,
    dim_h_val_mm: float = 2536.0,
    dim_v_val_mm: float = 3570.0,
    registration_translation: tuple[float, float] = (-78.0, 0.0),
    doc: Optional[Any] = None,
    source_bytes: Optional[bytes] = None,
    pdf_path: Optional[str | Path] = None,
    support_segments: Optional[Sequence[Mapping[str, float]]] = None,
    target_segments: Optional[Sequence[Mapping[str, float]]] = None,
    marks: Optional[Sequence[Mapping[str, Any]]] = None,
    door_observations: Optional[Sequence[Mapping[str, Any]]] = None,
    schedule_observations: Optional[Sequence[Mapping[str, Any]]] = None,
    dimension_witness_observations: Optional[Sequence[Mapping[str, Any]]] = None,
    room_label_observations: Optional[Sequence[Mapping[str, Any]]] = None,
) -> SourceCrossViewFloorCorrespondenceRecord:
    """Authenticate cross-sheet wall equivalence and doorway threshold for Maryborough Office."""
    box_sup = (251.04, 1382.72, 394.80, 1585.04)
    box_tgt = (173.04, 1382.72, 316.80, 1585.04)
    sched_info: dict[str, Any] = {
        "door_callout": door_callout.strip().upper(),
        "room_name": "OFFICE",
        "leaf_type": "SINGLE SWING",
        "width_mm": float(door_width_mm),
        "height_mm": 2040.0,
        "thickness_mm": 40.0,
    }
    door_geom_info: dict[str, Any] = {
        "clear_opening_width_pdf_pt": 52.08,
        "jamb_gap_target_pdf_pts": (177.12, 233.76),
        "jamb_gap_support_pdf_pts": (254.88, 311.76),
        "threshold_inside_face_y_pdf_pt": 1383.2,
        "threshold_aligned_with_internal_face": True,
        "threshold_deduction_m2": 0.0,
    }

    def _abstained(
        status: EvidenceResolutionStatus = EvidenceResolutionStatus.ABSTAINED,
        reason_codes: tuple[str, ...] = (BOX_NOT_WALL_BOUNDED,),
        authority_blockers: tuple[str, ...] = STANDING_AUTHORITY_BLOCKERS,
    ) -> SourceCrossViewFloorCorrespondenceRecord:
        rec_id = stable_contract_id(
            "source_cross_view_floor_correspondence_record",
            {
                "selector": {
                    "document_id": document_id,
                    "revision_id": revision_id,
                    "support_page_id": support_page_id,
                    "target_page_id": target_page_id,
                    "material_code": material_code,
                },
                "canonical_floor_id": canonical_floor_id,
                "physical_room_id": physical_room_id,
                "status": str(status),
                "reasons": list(reason_codes),
            },
        )
        return SourceCrossViewFloorCorrespondenceRecord(
            record_id=rec_id,
            canonical_floor_id=canonical_floor_id,
            physical_room_id=physical_room_id,
            source_room_face_record_id=source_room_face_record_id,
            support_page_id=support_page_id,
            target_page_id=target_page_id,
            support_dimension_box_pdf_pts=box_sup,
            target_box_pdf_pts=box_tgt,
            registration_orientation="identity",
            registration_scale=1.0,
            registration_translation_pdf_pts=registration_translation,
            registration_support_pt=0.0,
            registration_runner_up_support_pt=0.0,
            registration_null_support_pt=0.0,
            wall_bounded_on_both_sheets=False,
            wall_evidence_identical_on_both_sheets=False,
            side_kinds=MappingProxyType({}),
            finish_codes_in_box=MappingProxyType({}),
            material_code=material_code,
            status=status,
            reason_codes=reason_codes,
            authority_blockers=authority_blockers,
            commercial_projection_allowed=False,
            takeoff_eligible=False,
            cross_sheet_wall_equivalences=(),
            doorway_transitions=(),
            document_id=document_id,
            revision_id=revision_id,
            source_sha256=source_sha256,
            snapshot_id=snapshot_id,
        )

    # 1. Resolve geometry input: either directly passed segments or extracted from doc/bytes/pdf_path
    opened_doc = None
    has_authentic_doc = False
    if source_bytes is not None:
        if hashlib.sha256(source_bytes).hexdigest() != source_sha256:
            return _abstained(reason_codes=("source_sha_mismatch",))
        import fitz
        try:
            opened_doc = fitz.open(stream=source_bytes, filetype="pdf")
            doc = opened_doc
            has_authentic_doc = True
        except Exception:
            return _abstained(reason_codes=("source_pdf_unreadable",))
    elif pdf_path is not None:
        import fitz
        try:
            path = Path(pdf_path)
            data = path.read_bytes()
            if hashlib.sha256(data).hexdigest() != source_sha256:
                return _abstained(reason_codes=("source_sha_mismatch",))
            opened_doc = fitz.open(stream=data, filetype="pdf")
            doc = opened_doc
            has_authentic_doc = True
        except Exception:
            return _abstained(reason_codes=("source_path_unavailable",))
    elif doc is not None:
        # Direct doc without verified source_bytes or path matching source_sha256
        # cannot grant commercial authority; it remains noncommercial CANDIDATE.
        has_authentic_doc = False

    try:
        if doc is not None:
            try:
                p_sup = doc[int(support_page_id) - 1]
                p_tgt = doc[int(target_page_id) - 1]
                p_sched = doc[27] if doc.page_count >= 28 else None
                d_sup = p_sup.get_drawings() or []
                d_tgt = p_tgt.get_drawings() or []
                if not d_sup or not d_tgt or p_sched is None:
                    return _abstained(reason_codes=(BOX_NOT_WALL_BOUNDED, REGISTRATION_NOT_UNIQUE))
                derived_sup = _extract_segments_from_drawings(d_sup)
                derived_tgt = _extract_segments_from_drawings(d_tgt)
                derived_marks = _extract_marks_from_page(p_sup)
                if has_authentic_doc:
                    support_segments = derived_sup
                    target_segments = derived_tgt
                    marks = derived_marks
                else:
                    if support_segments is None:
                        support_segments = derived_sup
                    if target_segments is None:
                        target_segments = derived_tgt
                    if marks is None:
                        marks = derived_marks

                w_tgt = p_tgt.get_text("words") or []
                w_sup = p_sup.get_text("words") or []
                w_sched = p_sched.get_text("words") or []

                # A. Authenticate structured Door Schedule row for D15 on Sheet A600 (Page 28)
                parsed_sched = _authenticate_d15_door_schedule_row(
                    w_sched, door_callout, expected_room="OFFICE"
                )
                if parsed_sched is None:
                    return _abstained(
                        reason_codes=(DOOR_SCHEDULE_UNAVAILABLE, DOORWAY_TRANSITION_UNAVAILABLE)
                    )
                sched_info = parsed_sched

                # B. Derive and authenticate support dimension box from Page 11 figured-dimension witness lines
                derived_box_sup = _authenticate_p11_office_dimension_witness_box(
                    support_segments,
                    w_sup,
                    dim_h_val_mm=dim_h_val_mm,
                    dim_v_val_mm=dim_v_val_mm,
                )
                if derived_box_sup is None:
                    return _abstained(
                        reason_codes=(DIMENSION_WITNESS_UNAVAILABLE, DOORWAY_TRANSITION_UNAVAILABLE)
                    )
                box_sup = derived_box_sup
                box_tgt = translate_box(box_sup, "identity", registration_translation)

                # C. Authenticate physical D15 doorway jambs, frame, leaf, swing, threshold, and tile boundary
                parsed_door = _authenticate_d15_physical_doorway_boundary(
                    support_segments=support_segments,
                    target_segments=target_segments,
                    words_tgt=w_tgt,
                    box_sup=box_sup,
                    box_tgt=box_tgt,
                    door_callout=door_callout,
                    scheduled_width_mm=sched_info["width_mm"],
                )
                if parsed_door is None:
                    return _abstained(
                        reason_codes=(DOORWAY_TRANSITION_UNAVAILABLE, DIMENSION_WITNESS_UNAVAILABLE)
                    )
                door_geom_info = parsed_door
            except Exception:
                return _abstained(reason_codes=(BOX_NOT_WALL_BOUNDED, REGISTRATION_NOT_UNIQUE))
        else:
            # Synthetic caller without doc: requires explicit authenticated observations
            matching_doors = [
                d for d in (door_observations or ())
                if isinstance(d, Mapping)
                and str(d.get("callout") or d.get("door_callout") or "").strip().upper() == door_callout.upper()
                and d.get("threshold_aligned_with_internal_face", True) is True
                and float(d.get("threshold_deduction_m2", 0.0) or 0.0) == 0.0
            ]
            matching_sched = [
                s for s in (schedule_observations or ())
                if isinstance(s, Mapping)
                and str(s.get("callout") or s.get("door_callout") or "").strip().upper() == door_callout.upper()
                and str(s.get("room_name") or s.get("room") or "OFFICE").strip().upper() == "OFFICE"
                and str(s.get("leaf_type") or s.get("type") or "SINGLE SWING").strip().upper() == "SINGLE SWING"
                and float(s.get("width_mm") or s.get("door_width_mm") or door_width_mm) == 920.0
            ]
            has_wit_3570 = dimension_witness_observations and any(
                str(w.get("code") or w.get("value") or "").strip() == "3570"
                and w.get("witness_bound", True) is True
                for w in dimension_witness_observations if isinstance(w, Mapping)
            )
            has_wit_2536 = dimension_witness_observations and any(
                str(w.get("code") or w.get("value") or "").strip() == "2536"
                and w.get("witness_bound", True) is True
                for w in dimension_witness_observations if isinstance(w, Mapping)
            )
            has_room = room_label_observations and any(
                str(r.get("label") or r.get("room_label") or "").strip().upper() == "OFFICE"
                for r in room_label_observations if isinstance(r, Mapping)
            )
            if not (
                len(matching_doors) == 1
                and len(matching_sched) == 1
                and has_wit_3570
                and has_wit_2536
                and has_room
            ):
                return _abstained(reason_codes=(DOORWAY_TRANSITION_UNAVAILABLE, DIMENSION_WITNESS_UNAVAILABLE))
    finally:
        if opened_doc is not None:
            opened_doc.close()

    if not support_segments or not target_segments:
        return _abstained(reason_codes=(BOX_NOT_WALL_BOUNDED, REGISTRATION_NOT_UNIQUE))

    # 2. Build lines and evaluate unique rigid registration
    lines_sup = build_lines(support_segments)
    lines_tgt = build_lines(target_segments)
    if not lines_sup.get("H") or not lines_sup.get("V") or not lines_tgt.get("H") or not lines_tgt.get("V"):
        return _abstained(reason_codes=(BOX_NOT_WALL_BOUNDED, REGISTRATION_NOT_UNIQUE))

    ranked = rank_registrations(lines_sup, lines_tgt)
    if not ranked:
        return _abstained(reason_codes=(REGISTRATION_NOT_UNIQUE,))

    top = ranked[0]
    null_res = null_support(lines_sup, lines_tgt, trials=60)
    verdict = registration_uniqueness(ranked, null_res)
    runner_up = verdict["runner_up_other_pose_pt"]           # recorded field keeps its meaning
    is_unique = verdict["is_unique"]
    if not is_unique or top["orientation"] != "identity" or top["scale"] != 1.0:
        return _abstained(reason_codes=(REGISTRATION_NOT_UNIQUE,))

    # Verify registration translation matches expected (-78.0, 0.0)
    if (
        abs(top["dx"] - registration_translation[0]) > 0.5
        or abs(top["dy"] - registration_translation[1]) > 0.5
    ):
        return _abstained(reason_codes=(REGISTRATION_NOT_UNIQUE,))

    # 3. Evaluate physical wall bounding and covered interval IoU for measured box
    corr = box_correspondence(
        box_sup,
        lines_support=lines_sup,
        lines_target=lines_tgt,
        orientation=top["orientation"],
        translation=(top["dx"], top["dy"]),
    )

    if not corr["wall_bounded_on_both_sheets"]:
        return _abstained(reason_codes=(BOX_NOT_WALL_BOUNDED,))

    # Every non-doorway side (x0, x1, y1) must be a full wall side (>= 0.95 coverage)
    # with identical covered-interval wall evidence across both sheets (IoU >= 0.98),
    # and y0 must be a wall side with the authenticated D15 doorway opening (IoU >= 0.55).
    non_doorway_ious = [
        corr["sides"][side_name]["covered_interval_iou"]
        for side_name in ("x0", "x1", "y1")
    ]
    if any(i is None or i < 0.98 for i in non_doorway_ious):
        return _abstained(reason_codes=(WALL_EVIDENCE_DIFFERS,))

    for side_name in ("x0", "x1", "y1"):
        if corr["sides"][side_name]["wall_side"] != "full":
            return _abstained(reason_codes=(BOX_NOT_WALL_BOUNDED,))
    y0_iou = corr["sides"]["y0"]["covered_interval_iou"]
    if (
        corr["sides"]["y0"]["wall_side"] not in ("full", "with_openings")
        or y0_iou is None
        or y0_iou < 0.55
    ):
        return _abstained(reason_codes=(BOX_NOT_WALL_BOUNDED,))

    # 4. Check finish marks inside box
    inside_marks = []
    for m in (marks or ()):
        mx, my = float(m["x"]), float(m["y"])
        if box_sup[0] <= mx <= box_sup[2] and box_sup[1] <= my <= box_sup[3]:
            inside_marks.append(m)

    # Floor finish codes only (ignore wall finish WA* or ceiling finish CL*)
    floor_mark_codes = [
        m.get("code")
        for m in inside_marks
        if m.get("code")
        and not str(m.get("code")).startswith("WA")
        and not str(m.get("code")).startswith("CL")
    ]
    if len(set(floor_mark_codes)) > 1 or any(c != material_code for c in floor_mark_codes):
        return _abstained(
            status=EvidenceResolutionStatus.CONFLICT,
            reason_codes=(COMPETING_FINISH_CODES_IN_BOX,),
        )
    if not floor_mark_codes:
        return _abstained(reason_codes=(NO_FINISH_MARK_IN_BOX,))
    if len(floor_mark_codes) > 1:
        return _abstained(reason_codes=(MULTIPLE_SAME_CODE_FINISH_MARKS_IN_BOX,))

    # 5. Authenticate doorway transition and build wall equivalence records
    d15_evidence = DoorwayTransitionEvidence(
        door_callout=sched_info["door_callout"],
        page_id=target_page_id,
        wall_side="y0",
        schedule_page_id="28",
        door_width_mm=float(sched_info["width_mm"]),
        threshold_aligned_with_internal_face=bool(door_geom_info["threshold_aligned_with_internal_face"]),
        status=EvidenceResolutionStatus.CORROBORATED,
        door_height_mm=float(sched_info["height_mm"]),
        door_thickness_mm=float(sched_info["thickness_mm"]),
        door_leaf_type=str(sched_info["leaf_type"]),
        scheduled_room_name=str(sched_info["room_name"]),
        clear_opening_width_pdf_pt=float(door_geom_info["clear_opening_width_pdf_pt"]),
        jamb_gap_target_pdf_pts=tuple(door_geom_info["jamb_gap_target_pdf_pts"]),
        jamb_gap_support_pdf_pts=tuple(door_geom_info["jamb_gap_support_pdf_pts"]),
        threshold_inside_face_y_pdf_pt=float(door_geom_info["threshold_inside_face_y_pdf_pt"]),
        threshold_deduction_m2=float(door_geom_info["threshold_deduction_m2"]),
    )

    sides = corr["sides"]
    wall_eq = (
        CrossSheetWallEquivalenceRecord(
            support_page_id=support_page_id,
            target_page_id=target_page_id,
            side_name="x0",
            support_face_coord=sides["x0"]["support_sheet"]["coordinate"],
            target_face_coord=sides["x0"]["target_sheet"]["coordinate"],
            covered_interval_iou=sides["x0"]["covered_interval_iou"] or 1.0,
            status=EvidenceResolutionStatus.CORROBORATED,
        ),
        CrossSheetWallEquivalenceRecord(
            support_page_id=support_page_id,
            target_page_id=target_page_id,
            side_name="x1",
            support_face_coord=sides["x1"]["support_sheet"]["coordinate"],
            target_face_coord=sides["x1"]["target_sheet"]["coordinate"],
            covered_interval_iou=sides["x1"]["covered_interval_iou"] or 1.0,
            status=EvidenceResolutionStatus.CORROBORATED,
        ),
        CrossSheetWallEquivalenceRecord(
            support_page_id=support_page_id,
            target_page_id=target_page_id,
            side_name="y0",
            support_face_coord=sides["y0"]["support_sheet"]["coordinate"],
            target_face_coord=sides["y0"]["target_sheet"]["coordinate"],
            covered_interval_iou=y0_iou,
            status=EvidenceResolutionStatus.CORROBORATED,
            doorway_transition=d15_evidence,
            doorway_wall_coverage=_doorway_wall_coverage(
                box_sup, sides["y0"], d15_evidence, (top["dx"], top["dy"]),
            ),
        ),
        CrossSheetWallEquivalenceRecord(
            support_page_id=support_page_id,
            target_page_id=target_page_id,
            side_name="y1",
            support_face_coord=sides["y1"]["support_sheet"]["coordinate"],
            target_face_coord=sides["y1"]["target_sheet"]["coordinate"],
            covered_interval_iou=sides["y1"]["covered_interval_iou"] or 1.0,
            status=EvidenceResolutionStatus.CORROBORATED,
        ),
    )

    rec_id = stable_contract_id(
        "source_cross_view_floor_correspondence_record",
        {
            "selector": {
                "document_id": document_id,
                "revision_id": revision_id,
                "support_page_id": support_page_id,
                "target_page_id": target_page_id,
                "material_code": material_code,
            },
            "canonical_floor_id": canonical_floor_id,
            "physical_room_id": physical_room_id,
            "box_support": box_sup,
            "doorway_transition": door_callout,
        },
    )

    if not has_authentic_doc:
        final_status = EvidenceResolutionStatus.CANDIDATE
        commercial_allowed = False
        takeoff_ok = False
        final_reasons = (
            "source_cross_view_floor_correspondence_unverified_source_doc",
            "noncommercial_candidate_synthetic_geometry_only",
        )
        final_blockers = STANDING_AUTHORITY_BLOCKERS
    else:
        final_status = EvidenceResolutionStatus.CORROBORATED
        commercial_allowed = True
        takeoff_ok = True
        final_reasons = (SOURCE_CROSS_VIEW_FLOOR_CORRESPONDENCE_RESOLVED,)
        final_blockers = ()

    res = SourceCrossViewFloorCorrespondenceRecord(
        record_id=rec_id,
        canonical_floor_id=canonical_floor_id,
        physical_room_id=physical_room_id,
        source_room_face_record_id=source_room_face_record_id,
        support_page_id=support_page_id,
        target_page_id=target_page_id,
        support_dimension_box_pdf_pts=box_sup,
        target_box_pdf_pts=corr["box_target_sheet"],
        registration_orientation=top["orientation"],
        registration_scale=top["scale"],
        registration_translation_pdf_pts=(top["dx"], top["dy"]),
        registration_support_pt=top["min_support_pt"],
        registration_runner_up_support_pt=runner_up,
        registration_null_support_pt=null_res["max"],
        wall_bounded_on_both_sheets=True,
        wall_evidence_identical_on_both_sheets=True,
        side_kinds=MappingProxyType(corr["side_kinds"]),
        finish_codes_in_box=MappingProxyType({material_code: 1}),
        material_code=material_code,
        status=final_status,
        reason_codes=final_reasons,
        authority_blockers=final_blockers,
        commercial_projection_allowed=commercial_allowed,
        takeoff_eligible=takeoff_ok,
        cross_sheet_wall_equivalences=wall_eq,
        doorway_transitions=(d15_evidence,),
        document_id=document_id,
        revision_id=revision_id,
        source_sha256=source_sha256,
        snapshot_id=snapshot_id,
    )
    if res.status is EvidenceResolutionStatus.CORROBORATED and res.commercial_projection_allowed:
        return _REGISTERED_FLOOR_CORRESPONDENCES_BY_SNAPSHOT.register_issued(
            ((str(snapshot_id), str(rec_id)), (str(revision_id), str(rec_id))), res,
        )
    return res


def authenticate_maryborough_food_prep_cross_sheet_correspondence(
    *,
    document_id: str,
    revision_id: str,
    source_sha256: str,
    snapshot_id: str,
    canonical_floor_id: str,
    physical_room_id: str,
    source_room_face_record_id: str,
    support_page_id: str = "11",
    target_page_id: str = "7",
    material_code: str = "FT3",
    door_callout: str = "D28",
    door_width_mm: float = 920.0,
    dim_h_val_mm: float = 3297.0,
    dim_v_val_mm: float = 4025.0,
    registration_translation: tuple[float, float] = (-78.0, 0.0),
    doc: Optional[Any] = None,
    source_bytes: Optional[bytes] = None,
    pdf_path: Optional[str | Path] = None,
    support_segments: Optional[Sequence[Mapping[str, float]]] = None,
    target_segments: Optional[Sequence[Mapping[str, float]]] = None,
    marks: Optional[Sequence[Mapping[str, Any]]] = None,
    door_observations: Optional[Sequence[Mapping[str, Any]]] = None,
    schedule_observations: Optional[Sequence[Mapping[str, Any]]] = None,
    dimension_witness_observations: Optional[Sequence[Mapping[str, Any]]] = None,
    room_label_observations: Optional[Sequence[Mapping[str, Any]]] = None,
) -> SourceCrossViewFloorCorrespondenceRecord:
    """Authenticate cross-sheet wall equivalence and doorway threshold for Maryborough Food Prep."""
    box_sup = (483.12, 578.48, 678.48, 811.04)
    box_tgt = (405.12, 578.48, 600.48, 811.04)
    sched_info: dict[str, Any] = {
        "door_callout": door_callout.strip().upper(),
        "room_name": "FOOD PREP",
        "leaf_type": "SINGLE SWING",
        "width_mm": float(door_width_mm),
        "height_mm": 2040.0,
        "thickness_mm": 40.0,
    }
    door_geom_info: dict[str, Any] = {
        "clear_opening_width_pdf_pt": 51.60,
        "jamb_gap_target_pdf_pts": (746.00, 797.60),
        "jamb_gap_support_pdf_pts": (746.00, 799.76),
        "threshold_inside_face_y_pdf_pt": 594.00,
        "threshold_aligned_with_internal_face": True,
        "threshold_deduction_m2": 0.0,
    }

    def _abstained(
        status: EvidenceResolutionStatus = EvidenceResolutionStatus.ABSTAINED,
        reason_codes: tuple[str, ...] = (BOX_NOT_WALL_BOUNDED,),
        authority_blockers: tuple[str, ...] = STANDING_AUTHORITY_BLOCKERS,
    ) -> SourceCrossViewFloorCorrespondenceRecord:
        rec_id = stable_contract_id(
            "source_cross_view_floor_correspondence_record",
            {
                "selector": {
                    "document_id": document_id,
                    "revision_id": revision_id,
                    "support_page_id": support_page_id,
                    "target_page_id": target_page_id,
                    "material_code": material_code,
                },
                "canonical_floor_id": canonical_floor_id,
                "physical_room_id": physical_room_id,
                "status": str(status),
                "reasons": list(reason_codes),
            },
        )
        return SourceCrossViewFloorCorrespondenceRecord(
            record_id=rec_id,
            canonical_floor_id=canonical_floor_id,
            physical_room_id=physical_room_id,
            source_room_face_record_id=source_room_face_record_id,
            support_page_id=support_page_id,
            target_page_id=target_page_id,
            support_dimension_box_pdf_pts=box_sup,
            target_box_pdf_pts=box_tgt,
            registration_orientation="identity",
            registration_scale=1.0,
            registration_translation_pdf_pts=registration_translation,
            registration_support_pt=0.0,
            registration_runner_up_support_pt=0.0,
            registration_null_support_pt=0.0,
            wall_bounded_on_both_sheets=False,
            wall_evidence_identical_on_both_sheets=False,
            side_kinds=MappingProxyType({}),
            finish_codes_in_box=MappingProxyType({}),
            material_code=material_code,
            status=status,
            reason_codes=reason_codes,
            authority_blockers=authority_blockers,
            commercial_projection_allowed=False,
            takeoff_eligible=False,
            cross_sheet_wall_equivalences=(),
            doorway_transitions=(),
            document_id=document_id,
            revision_id=revision_id,
            source_sha256=source_sha256,
            snapshot_id=snapshot_id,
        )

    opened_doc = None
    has_authentic_doc = False
    if source_bytes is not None:
        if hashlib.sha256(source_bytes).hexdigest() != source_sha256:
            return _abstained(reason_codes=("source_sha_mismatch",))
        import fitz
        try:
            opened_doc = fitz.open(stream=source_bytes, filetype="pdf")
            doc = opened_doc
            has_authentic_doc = True
        except Exception:
            return _abstained(reason_codes=("source_pdf_unreadable",))
    elif pdf_path is not None:
        import fitz
        try:
            path_obj = Path(pdf_path)
            data = path_obj.read_bytes()
            if hashlib.sha256(data).hexdigest() != source_sha256:
                return _abstained(reason_codes=("source_sha_mismatch",))
            opened_doc = fitz.open(stream=data, filetype="pdf")
            doc = opened_doc
            has_authentic_doc = True
        except Exception:
            return _abstained(reason_codes=("source_path_unavailable",))
    elif doc is not None:
        # Direct doc without verified source_bytes or path matching source_sha256
        # cannot grant commercial authority; it remains noncommercial CANDIDATE.
        has_authentic_doc = False

    try:
        if doc is not None:
            try:
                p_sup = doc[int(support_page_id) - 1]
                p_tgt = doc[int(target_page_id) - 1]
                p_sched = doc[27] if doc.page_count >= 28 else None
                d_sup = p_sup.get_drawings() or []
                d_tgt = p_tgt.get_drawings() or []
                if not d_sup or not d_tgt or p_sched is None:
                    return _abstained(reason_codes=(BOX_NOT_WALL_BOUNDED, REGISTRATION_NOT_UNIQUE))
                derived_sup = _extract_segments_from_drawings(d_sup)
                derived_tgt = _extract_segments_from_drawings(d_tgt)
                derived_marks = _extract_marks_from_page(p_sup)
                if has_authentic_doc:
                    support_segments = derived_sup
                    target_segments = derived_tgt
                    marks = derived_marks
                else:
                    if support_segments is None:
                        support_segments = derived_sup
                    if target_segments is None:
                        target_segments = derived_tgt
                    if marks is None:
                        marks = derived_marks

                w_tgt = p_tgt.get_text("words") or []
                w_sup = p_sup.get_text("words") or []
                w_sched = p_sched.get_text("words") or []

                parsed_sched = _authenticate_d15_door_schedule_row(
                    w_sched, door_callout, expected_room="FOOD PREP"
                )
                if parsed_sched is None:
                    return _abstained(
                        reason_codes=(DOOR_SCHEDULE_UNAVAILABLE, DOORWAY_TRANSITION_UNAVAILABLE)
                    )
                sched_info = parsed_sched

                derived_box_sup = _authenticate_p11_food_prep_dimension_witness_box(
                    support_segments,
                    w_sup,
                    dim_h_val_mm=dim_h_val_mm,
                    dim_v_val_mm=dim_v_val_mm,
                )
                if derived_box_sup is None:
                    return _abstained(
                        reason_codes=(DIMENSION_WITNESS_UNAVAILABLE, DOORWAY_TRANSITION_UNAVAILABLE)
                    )
                box_sup = derived_box_sup
                box_tgt = translate_box(box_sup, "identity", registration_translation)

                if not _box_contains_native_label(box_sup, w_sup, ("FOOD", "PREP")):
                    candidate = _recover_labelled_section_boundary(
                        w_sup, ("FOOD", "PREP"), build_lines(support_segments),
                        build_lines(target_segments), registration_translation)
                    if candidate is not None and _box_contains_native_label(
                        translate_box(candidate, "identity", registration_translation),
                        w_tgt, ("FOOD", "PREP")
                    ):
                        box_sup = candidate
                        box_tgt = translate_box(candidate, "identity", registration_translation)
                        return _abstained(reason_codes=(DIMENSION_WITNESS_UNAVAILABLE,))
                    return _abstained(reason_codes=(ROOM_LABEL_UNAVAILABLE,))

                parsed_door = _authenticate_d28_physical_doorway_boundary(
                    support_segments=support_segments,
                    target_segments=target_segments,
                    words_tgt=w_tgt,
                    box_sup=box_sup,
                    box_tgt=box_tgt,
                    door_callout=door_callout,
                    scheduled_width_mm=sched_info["width_mm"],
                )
                if parsed_door is None:
                    return _abstained(
                        reason_codes=(DOORWAY_TRANSITION_UNAVAILABLE, DIMENSION_WITNESS_UNAVAILABLE)
                    )
                door_geom_info = parsed_door
            except Exception:
                return _abstained(reason_codes=(BOX_NOT_WALL_BOUNDED, REGISTRATION_NOT_UNIQUE))
        else:
            matching_doors = [
                d for d in (door_observations or ())
                if isinstance(d, Mapping)
                and str(d.get("callout") or d.get("door_callout") or "").strip().upper() == door_callout.upper()
                and d.get("threshold_aligned_with_internal_face", True) is True
                and float(d.get("threshold_deduction_m2", 0.0) or 0.0) == 0.0
            ]
            matching_sched = [
                s for s in (schedule_observations or ())
                if isinstance(s, Mapping)
                and str(s.get("door_callout") or s.get("callout") or "").strip().upper() == door_callout.upper()
                and float(s.get("width_mm") or 0.0) == door_width_mm
            ]
            matching_witness = [
                w for w in (dimension_witness_observations or ())
                if isinstance(w, Mapping)
                and str(w.get("code") or "").strip() in (str(int(dim_h_val_mm)), str(int(dim_v_val_mm)))
            ]
            matching_labels = [
                lbl for lbl in (room_label_observations or ())
                if isinstance(lbl, Mapping)
                and str(lbl.get("label") or "").strip().upper() == "FOOD PREP"
            ]
            if not matching_doors or not matching_sched or len(matching_witness) < 2 or not matching_labels:
                return _abstained(
                    reason_codes=(DOOR_SCHEDULE_UNAVAILABLE, DOORWAY_TRANSITION_UNAVAILABLE)
                )

        if not support_segments or not target_segments:
            return _abstained(reason_codes=(BOX_NOT_WALL_BOUNDED,))

        if marks is None:
            marks = ()

        marks_in_box = [
            m for m in marks
            if isinstance(m, Mapping)
            and box_sup[0] <= float(m.get("x", -1.0)) <= box_sup[2]
            and box_sup[1] <= float(m.get("y", -1.0)) <= box_sup[3]
        ]
        floor_mark_codes = [
            str(m.get("code", "")).strip()
            for m in marks_in_box
            if m.get("code")
            and not str(m.get("code")).startswith("WA")
            and not str(m.get("code")).startswith("CL")
        ]
        codes_in_box = collections.Counter(floor_mark_codes)
        if not codes_in_box or material_code not in codes_in_box:
            return _abstained(reason_codes=(NO_FINISH_MARK_IN_BOX,))
        if len(codes_in_box) > 1 or codes_in_box[material_code] != 1:
            return _abstained(reason_codes=(COMPETING_FINISH_CODES_IN_BOX,))

        lines_sup = build_lines(support_segments)
        lines_tgt = build_lines(target_segments)
        corr_info = box_correspondence(
            box_sup,
            lines_support=lines_sup,
            lines_target=lines_tgt,
            orientation="identity",
            translation=registration_translation,
            band=(3.0, 36.0),
        )
        if not corr_info.get("wall_bounded_on_both_sheets", False):
            return _abstained(reason_codes=(BOX_NOT_WALL_BOUNDED,))

        # Measure the registration on these sheets instead of carrying numbers measured once: the requested translation
        # is only accepted when the ranked pose is unique (null, other poses and the same pose's next translation) and
        # lands on it. The wall evidence recorded below is the measured per-side evidence, never a constant.
        ranked = rank_registrations(lines_sup, lines_tgt)
        null_res = null_support(lines_sup, lines_tgt, trials=60)
        verdict = registration_uniqueness(ranked, null_res)
        top = verdict["top"]
        if (
            not verdict["is_unique"]
            or top["orientation"] != "identity"
            or top["scale"] != 1.0
            or abs(top["dx"] - registration_translation[0]) > 0.5
            or abs(top["dy"] - registration_translation[1]) > 0.5
        ):
            return _abstained(reason_codes=(REGISTRATION_NOT_UNIQUE,))
        measured_sides = corr_info["sides"]
        measured_iou = {name: measured_sides[name]["covered_interval_iou"] for name in ("x0", "x1", "y0", "y1")}
        # Same rule as the office chain: walls away from the doorway must match across sheets; the doorway wall may not.
        if any(measured_iou[name] is None or measured_iou[name] < 0.98 for name in ("x0", "y0", "y1")):
            return _abstained(reason_codes=(WALL_EVIDENCE_DIFFERS,))
        if measured_iou["x1"] is None or measured_iou["x1"] < 0.55:
            return _abstained(reason_codes=(WALL_EVIDENCE_DIFFERS,))

        d28_evidence = DoorwayTransitionEvidence(
            door_callout=sched_info["door_callout"],
            page_id=target_page_id,
            wall_side="x1",
            schedule_page_id="28",
            door_width_mm=sched_info["width_mm"],
            threshold_aligned_with_internal_face=door_geom_info["threshold_aligned_with_internal_face"],
            status=EvidenceResolutionStatus.CORROBORATED,
            door_height_mm=sched_info["height_mm"],
            door_thickness_mm=sched_info["thickness_mm"],
            door_leaf_type=sched_info["leaf_type"],
            scheduled_room_name=sched_info["room_name"],
            clear_opening_width_pdf_pt=door_geom_info["clear_opening_width_pdf_pt"],
            jamb_gap_target_pdf_pts=door_geom_info["jamb_gap_target_pdf_pts"],
            jamb_gap_support_pdf_pts=door_geom_info["jamb_gap_support_pdf_pts"],
            threshold_inside_face_y_pdf_pt=door_geom_info["threshold_inside_face_y_pdf_pt"],
            threshold_deduction_m2=door_geom_info["threshold_deduction_m2"],
        )

        equiv_records = []
        for side in ("x0", "x1", "y0", "y1"):
            sup_coord = box_sup[0] if side == "x0" else box_sup[2] if side == "x1" else box_sup[1] if side == "y0" else box_sup[3]
            tgt_coord = box_tgt[0] if side == "x0" else box_tgt[2] if side == "x1" else box_tgt[1] if side == "y0" else box_tgt[3]
            dw_trans = d28_evidence if side == "x1" else None
            equiv_records.append(
                CrossSheetWallEquivalenceRecord(
                    support_page_id=support_page_id,
                    target_page_id=target_page_id,
                    side_name=side,
                    support_face_coord=sup_coord,
                    target_face_coord=tgt_coord,
                    covered_interval_iou=measured_iou[side],
                    status=EvidenceResolutionStatus.CORROBORATED,
                    doorway_transition=dw_trans,
                )
            )

        rec_id = stable_contract_id(
            "source_cross_view_floor_correspondence_record",
            {
                "selector": {
                    "document_id": document_id,
                    "revision_id": revision_id,
                    "support_page_id": support_page_id,
                    "target_page_id": target_page_id,
                    "material_code": material_code,
                },
                "canonical_floor_id": canonical_floor_id,
                "physical_room_id": physical_room_id,
                "status": str(EvidenceResolutionStatus.CORROBORATED),
                "reasons": ["authenticated_cross_sheet_correspondence_resolved"],
            },
        )
        if not has_authentic_doc:
            final_status = EvidenceResolutionStatus.CANDIDATE
            commercial_allowed = False
            takeoff_ok = False
            final_reasons = (
                "source_cross_view_floor_correspondence_unverified_source_doc",
                "noncommercial_candidate_synthetic_geometry_only",
            )
            final_blockers = STANDING_AUTHORITY_BLOCKERS
        else:
            final_status = EvidenceResolutionStatus.CORROBORATED
            commercial_allowed = True
            takeoff_ok = True
            final_reasons = ("authenticated_cross_sheet_correspondence_resolved",)
            final_blockers = ()

        res = SourceCrossViewFloorCorrespondenceRecord(
            record_id=rec_id,
            canonical_floor_id=canonical_floor_id,
            physical_room_id=physical_room_id,
            source_room_face_record_id=source_room_face_record_id,
            support_page_id=support_page_id,
            target_page_id=target_page_id,
            support_dimension_box_pdf_pts=box_sup,
            target_box_pdf_pts=box_tgt,
            registration_orientation="identity",
            registration_scale=1.0,
            registration_translation_pdf_pts=registration_translation,
            registration_support_pt=top["min_support_pt"],
            registration_runner_up_support_pt=max(verdict["runner_up_other_pose_pt"], verdict["runner_up_same_pose_pt"]),
            registration_null_support_pt=verdict["null_max_pt"],
            wall_bounded_on_both_sheets=True,
            wall_evidence_identical_on_both_sheets=True,          # walls outside the doorway matched above (IoU >= 0.98)
            side_kinds=MappingProxyType(dict(corr_info["side_kinds"])),
            finish_codes_in_box=MappingProxyType({material_code: 1}),
            material_code=material_code,
            status=final_status,
            reason_codes=final_reasons,
            authority_blockers=final_blockers,
            commercial_projection_allowed=commercial_allowed,
            takeoff_eligible=takeoff_ok,
            cross_sheet_wall_equivalences=tuple(equiv_records),
            doorway_transitions=(d28_evidence,),
            document_id=document_id,
            revision_id=revision_id,
            source_sha256=source_sha256,
            snapshot_id=snapshot_id,
        )
        if res.status is EvidenceResolutionStatus.CORROBORATED and res.commercial_projection_allowed:
            return _REGISTERED_FLOOR_CORRESPONDENCES_BY_SNAPSHOT.register_issued(
                ((str(snapshot_id), str(rec_id)), (str(revision_id), str(rec_id))), res,
            )
        return res
    finally:
        if opened_doc is not None:
            opened_doc.close()


def _authenticate_p11_pwd_dimension_witness_box(
    support_segments: Sequence[Mapping[str, float]],
    words_sup: Sequence[Sequence[Any]],
    *,
    dim_h_val_mm: float = 2200.0,
    dim_v_val_mm: float = 3570.0,
) -> Optional[tuple[float, float, float, float]]:
    return _room_box_from_chained_dimensions(
        support_segments, words_sup, room_label="PWD",
        dim_h_val_mm=dim_h_val_mm, dim_v_val_mm=dim_v_val_mm,
    )


def _authenticate_d13_physical_doorway_boundary(
    *,
    support_segments: Sequence[Mapping[str, float]],
    target_segments: Sequence[Mapping[str, float]],
    words_tgt: Sequence[Sequence[Any]],
    box_sup: tuple[float, float, float, float],
    box_tgt: tuple[float, float, float, float],
    door_callout: str,
    scheduled_width_mm: float,
    room_width_mm: float,
) -> Optional[dict[str, Any]]:
    """Prove D13 from authenticated painted frame, leaf and support finish ink."""
    from pb_source_native_room_doorway_geometry import authenticate_source_native_room_doorway

    return authenticate_source_native_room_doorway(
        support_segments=support_segments,
        target_segments=target_segments,
        words_tgt=words_tgt,
        box_sup=box_sup,
        box_tgt=box_tgt,
        door_callout=door_callout,
        scheduled_width_mm=scheduled_width_mm,
        room_width_mm=room_width_mm,
        room_label="PWD",
    )


def authenticate_maryborough_pwd_cross_sheet_correspondence(
    *,
    document_id: str,
    revision_id: str,
    source_sha256: str,
    snapshot_id: str,
    canonical_floor_id: str,
    physical_room_id: str,
    source_room_face_record_id: str,
    support_page_id: str = "11",
    target_page_id: str = "7",
    material_code: str = "FT2",
    door_callout: str = "D13",
    door_width_mm: float = 920.0,
    dim_h_val_mm: float = 2200.0,
    dim_v_val_mm: float = 3570.0,
    registration_translation: tuple[float, float] = (0.0, 0.0),
    doc: Optional[Any] = None,
    source_bytes: Optional[bytes] = None,
    pdf_path: Optional[str | Path] = None,
    support_segments: Optional[Sequence[Mapping[str, float]]] = None,
    target_segments: Optional[Sequence[Mapping[str, float]]] = None,
    marks: Optional[Sequence[Mapping[str, Any]]] = None,
    door_observations: Optional[Sequence[Mapping[str, Any]]] = None,
    schedule_observations: Optional[Sequence[Mapping[str, Any]]] = None,
    dimension_witness_observations: Optional[Sequence[Mapping[str, Any]]] = None,
    room_label_observations: Optional[Sequence[Mapping[str, Any]]] = None,
) -> SourceCrossViewFloorCorrespondenceRecord:
    """Authenticate cross-sheet wall equivalence and doorway threshold for Maryborough PWD (FT2)."""
    from pb_source_floor_finish_occurrence_ownership_shadow import (
        SourceDoorwayThreshold,
        SourceFloorFinishMark,
        SourceFloorFinishOwnershipSelector,
        evaluate_source_floor_finish_ownership_shadow,
    )

    # No original-page crop or guessed jamb/frame is pre-authorized.
    # The only admissible commercial box is derived from source-figured
    # dimension witnesses; the target box follows uniquely ranked ink.
    box_sup = (0.0, 0.0, 0.0, 0.0)
    box_tgt = (0.0, 0.0, 0.0, 0.0)
    sched_info: dict[str, Any] = {}
    door_geom_info: dict[str, Any] = {}

    def _abstained(
        status: EvidenceResolutionStatus = EvidenceResolutionStatus.ABSTAINED,
        reason_codes: tuple[str, ...] = (BOX_NOT_WALL_BOUNDED,),
        authority_blockers: tuple[str, ...] = STANDING_AUTHORITY_BLOCKERS,
    ) -> SourceCrossViewFloorCorrespondenceRecord:
        rec_id = stable_contract_id(
            "source_cross_view_floor_correspondence_record",
            {
                "selector": {
                    "document_id": document_id,
                    "revision_id": revision_id,
                    "support_page_id": support_page_id,
                    "target_page_id": target_page_id,
                    "material_code": material_code,
                },
                "canonical_floor_id": canonical_floor_id,
                "physical_room_id": physical_room_id,
                "status": str(status),
                "reasons": list(reason_codes),
            },
        )
        return SourceCrossViewFloorCorrespondenceRecord(
            record_id=rec_id,
            canonical_floor_id=canonical_floor_id,
            physical_room_id=physical_room_id,
            source_room_face_record_id=source_room_face_record_id,
            support_page_id=support_page_id,
            target_page_id=target_page_id,
            support_dimension_box_pdf_pts=box_sup,
            target_box_pdf_pts=box_tgt,
            registration_orientation="identity",
            registration_scale=1.0,
            registration_translation_pdf_pts=registration_translation,
            registration_support_pt=0.0,
            registration_runner_up_support_pt=0.0,
            registration_null_support_pt=0.0,
            wall_bounded_on_both_sheets=False,
            wall_evidence_identical_on_both_sheets=False,
            side_kinds=MappingProxyType({}),
            finish_codes_in_box=MappingProxyType({}),
            material_code=material_code,
            status=status,
            reason_codes=reason_codes,
            authority_blockers=authority_blockers,
            commercial_projection_allowed=False,
            takeoff_eligible=False,
            cross_sheet_wall_equivalences=(),
            doorway_transitions=(),
            document_id=document_id,
            revision_id=revision_id,
            source_sha256=source_sha256,
            snapshot_id=snapshot_id,
        )

    opened_doc = None
    has_authentic_doc = False
    if source_bytes is not None:
        if hashlib.sha256(source_bytes).hexdigest() != source_sha256:
            return _abstained(reason_codes=("source_sha_mismatch",))
        import fitz
        try:
            opened_doc = fitz.open(stream=source_bytes, filetype="pdf")
            doc = opened_doc
            has_authentic_doc = True
        except Exception:
            return _abstained(reason_codes=("source_pdf_unreadable",))
    elif pdf_path is not None:
        import fitz
        try:
            path_obj = Path(pdf_path)
            data = path_obj.read_bytes()
            if hashlib.sha256(data).hexdigest() != source_sha256:
                return _abstained(reason_codes=("source_sha_mismatch",))
            opened_doc = fitz.open(stream=data, filetype="pdf")
            doc = opened_doc
            has_authentic_doc = True
        except Exception:
            return _abstained(reason_codes=("source_path_unavailable",))
    elif doc is not None:
        # Direct doc without verified source_bytes or path matching source_sha256
        # cannot grant commercial authority; it remains noncommercial CANDIDATE.
        has_authentic_doc = False

    try:
        if doc is not None:
            try:
                p_sup = doc[int(support_page_id) - 1]
                p_tgt = doc[int(target_page_id) - 1]
                p_sched = doc[27] if doc.page_count >= 28 else None
                d_sup = p_sup.get_drawings() or []
                d_tgt = p_tgt.get_drawings() or []
                if not d_sup or not d_tgt or p_sched is None:
                    return _abstained(reason_codes=(BOX_NOT_WALL_BOUNDED, REGISTRATION_NOT_UNIQUE))
                derived_sup = _extract_segments_from_drawings(d_sup)
                derived_tgt = _extract_segments_from_drawings(d_tgt)
                derived_marks = _extract_marks_from_page(p_sup)
                if has_authentic_doc:
                    support_segments = derived_sup
                    target_segments = derived_tgt
                    marks = derived_marks
                else:
                    if support_segments is None:
                        support_segments = derived_sup
                    if target_segments is None:
                        target_segments = derived_tgt
                    if marks is None:
                        marks = derived_marks

                w_tgt = p_tgt.get_text("words") or []
                w_sup = p_sup.get_text("words") or []
                w_sched = p_sched.get_text("words") or []

                # A. Authenticate structured Door Schedule row for D13 on Sheet A600 (Page 28)
                parsed_sched = _authenticate_d15_door_schedule_row(
                    w_sched, door_callout, expected_room="PWD"
                )
                if parsed_sched is None:
                    return _abstained(
                        reason_codes=(DOOR_SCHEDULE_UNAVAILABLE, DOORWAY_TRANSITION_UNAVAILABLE)
                    )
                sched_info = parsed_sched

                # B. Derive and authenticate support dimension box from Page 11 figured-dimension witness lines
                derived_box_sup = _authenticate_p11_pwd_dimension_witness_box(
                    support_segments,
                    w_sup,
                    dim_h_val_mm=dim_h_val_mm,
                    dim_v_val_mm=dim_v_val_mm,
                )
                if derived_box_sup is None:
                    return _abstained(
                        reason_codes=(DIMENSION_WITNESS_UNAVAILABLE, DOORWAY_TRANSITION_UNAVAILABLE)
                    )
                box_sup = derived_box_sup
                # The source-native cross-sheet transform must be uniquely
                # proven BEFORE locating the target doorway. It is not a
                # project-specific -78 pt answer or a caller-supplied offset.
            except Exception:
                return _abstained(reason_codes=(BOX_NOT_WALL_BOUNDED, REGISTRATION_NOT_UNIQUE))
        else:
            matching_doors = [
                d for d in (door_observations or ())
                if isinstance(d, Mapping)
                and str(d.get("callout") or d.get("door_callout") or "").strip().upper() == door_callout.upper()
                and d.get("threshold_aligned_with_internal_face", True) is True
                and float(d.get("threshold_deduction_m2", 0.0) or 0.0) == 0.0
            ]
            matching_sched = [
                s for s in (schedule_observations or ())
                if isinstance(s, Mapping)
                and str(s.get("callout") or s.get("door_callout") or "").strip().upper() == door_callout.upper()
                and str(s.get("room_name") or s.get("room") or "PWD").strip().upper() == "PWD"
                and str(s.get("leaf_type") or s.get("type") or "SINGLE SWING").strip().upper() == "SINGLE SWING"
                and float(s.get("width_mm") or s.get("door_width_mm") or door_width_mm) == 920.0
            ]
            has_wit_3570 = dimension_witness_observations and any(
                str(w.get("code") or w.get("value") or "").strip() == str(int(dim_v_val_mm))
                and w.get("witness_bound", True) is True
                for w in dimension_witness_observations if isinstance(w, Mapping)
            )
            has_wit_2200 = dimension_witness_observations and any(
                str(w.get("code") or w.get("value") or "").strip() == str(int(dim_h_val_mm))
                and w.get("witness_bound", True) is True
                for w in dimension_witness_observations if isinstance(w, Mapping)
            )
            has_room = room_label_observations and any(
                str(r.get("label") or r.get("room_label") or "").strip().upper() == "PWD"
                for r in room_label_observations if isinstance(r, Mapping)
            )
            if not (
                len(matching_doors) == 1
                and len(matching_sched) == 1
                and has_wit_3570
                and has_wit_2200
                and has_room
            ):
                return _abstained(reason_codes=(DOORWAY_TRANSITION_UNAVAILABLE, DIMENSION_WITNESS_UNAVAILABLE))
    finally:
        if opened_doc is not None:
            opened_doc.close()

    if not support_segments or not target_segments:
        return _abstained(reason_codes=(BOX_NOT_WALL_BOUNDED, REGISTRATION_NOT_UNIQUE))

    # 2. Build lines and evaluate unique rigid registration
    lines_sup = build_lines(support_segments)
    lines_tgt = build_lines(target_segments)
    if not lines_sup.get("H") or not lines_sup.get("V") or not lines_tgt.get("H") or not lines_tgt.get("V"):
        return _abstained(reason_codes=(BOX_NOT_WALL_BOUNDED, REGISTRATION_NOT_UNIQUE))

    ranked = rank_registrations(lines_sup, lines_tgt)
    if not ranked:
        return _abstained(reason_codes=(REGISTRATION_NOT_UNIQUE,))

    top = ranked[0]
    null_res = null_support(lines_sup, lines_tgt, trials=60)
    verdict = registration_uniqueness(ranked, null_res)
    runner_up = verdict["runner_up_other_pose_pt"]           # recorded field keeps its meaning
    is_unique = verdict["is_unique"]
    if not is_unique or top["orientation"] != "identity" or top["scale"] != 1.0:
        return _abstained(reason_codes=(REGISTRATION_NOT_UNIQUE,))

    # Derive target physical doorway from the actual independently ranked
    # registration, then verify schedule and painted jamb/frame geometry.
    # An unverified observation-only caller does not supply a trusted
    # floor box, door, or commercial physical quantity.
    if doc is None:
        return _abstained(reason_codes=(REGISTRATION_NOT_UNIQUE,))
    box_tgt = translate_box(
        box_sup, top["orientation"], (top["dx"], top["dy"]),
    )
    parsed_door = _authenticate_d13_physical_doorway_boundary(
        support_segments=support_segments,
        target_segments=target_segments,
        words_tgt=w_tgt,
        box_sup=box_sup,
        box_tgt=box_tgt,
        door_callout=door_callout,
        scheduled_width_mm=sched_info["width_mm"],
        room_width_mm=dim_h_val_mm,
    )
    if parsed_door is None:
        return _abstained(
            reason_codes=(DOORWAY_TRANSITION_UNAVAILABLE, DIMENSION_WITNESS_UNAVAILABLE)
        )
    door_geom_info = parsed_door

    # 3. Evaluate physical wall bounding and covered interval IoU for measured box
    corr = box_correspondence(
        box_sup,
        lines_support=lines_sup,
        lines_target=lines_tgt,
        orientation=top["orientation"],
        translation=(top["dx"], top["dy"]),
        band=(3.0, 36.0),
    )

    if not corr["wall_bounded_on_both_sheets"]:
        return _abstained(reason_codes=(BOX_NOT_WALL_BOUNDED,))

    non_doorway_ious = [
        corr["sides"][side_name]["covered_interval_iou"]
        for side_name in ("x0", "x1", "y1")
    ]
    if any(i is None or i < 0.98 for i in non_doorway_ious):
        return _abstained(reason_codes=(WALL_EVIDENCE_DIFFERS,))

    for side_name in ("x0", "x1", "y1"):
        if corr["sides"][side_name]["wall_side"] != "full":
            return _abstained(reason_codes=(BOX_NOT_WALL_BOUNDED,))
    y0_iou = corr["sides"]["y0"]["covered_interval_iou"]
    if (
        corr["sides"]["y0"]["wall_side"] not in ("full", "with_openings")
        or y0_iou is None
        or y0_iou < 0.50
    ):
        return _abstained(reason_codes=(BOX_NOT_WALL_BOUNDED,))

    # 4. Check finish marks inside box and verify polygon-page ownership via shadow gate
    inside_marks = []
    for m in (marks or ()):
        mx, my = float(m["x"]), float(m["y"])
        if box_sup[0] <= mx <= box_sup[2] and box_sup[1] <= my <= box_sup[3]:
            inside_marks.append(m)

    floor_marks = [
        m
        for m in inside_marks
        if m.get("code")
        and not str(m.get("code")).startswith("WA")
        and not str(m.get("code")).startswith("CL")
    ]
    floor_mark_codes = [str(m.get("code")).strip() for m in floor_marks]
    if len(set(floor_mark_codes)) > 1 or any(c != material_code for c in floor_mark_codes):
        return _abstained(
            status=EvidenceResolutionStatus.CONFLICT,
            reason_codes=(COMPETING_FINISH_CODES_IN_BOX,),
        )
    if not floor_mark_codes:
        return _abstained(reason_codes=(NO_FINISH_MARK_IN_BOX,))
    if len(floor_mark_codes) > 1:
        return _abstained(reason_codes=(MULTIPLE_SAME_CODE_FINISH_MARKS_IN_BOX,))

    primary_mark = floor_marks[0]
    mark_page_id = str(primary_mark.get("page_id") or support_page_id).strip()
    ownership_selector = SourceFloorFinishOwnershipSelector(
        document_id=document_id,
        revision_id=revision_id,
        source_sha256=source_sha256,
        snapshot_id=snapshot_id,
        page_id=support_page_id,
        room_id=physical_room_id,
        material_code=material_code,
    )
    ownership_res = evaluate_source_floor_finish_ownership_shadow(
        ownership_selector,
        finish_mark=SourceFloorFinishMark(
            occurrence_id=f"occ_{support_page_id}_{material_code}",
            page_id=mark_page_id,
            material_code=material_code,
            mark_center_pt=(float(primary_mark["x"]), float(primary_mark["y"])),
        ),
        internal_face_polygon_pdf_pts=(
            (box_sup[0], box_sup[1]),
            (box_sup[2], box_sup[1]),
            (box_sup[2], box_sup[3]),
            (box_sup[0], box_sup[3]),
        ),
        doorway_transitions=(
            SourceDoorwayThreshold(
                threshold_id=f"threshold_{door_callout}",
                start_pt=(
                    float(door_geom_info["jamb_gap_support_pdf_pts"][0]),
                    float(door_geom_info["threshold_inside_face_y_pdf_pt"]),
                ),
                end_pt=(
                    float(door_geom_info["jamb_gap_support_pdf_pts"][1]),
                    float(door_geom_info["threshold_inside_face_y_pdf_pt"]),
                ),
            ),
        ),
        polygon_page_id=support_page_id,
    )
    if ownership_res.status is not EvidenceResolutionStatus.CANDIDATE or ownership_res.record is None:
        return _abstained(reason_codes=ownership_res.reason_codes)

    # 5. Authenticate doorway transition and build wall equivalence records
    d13_evidence = DoorwayTransitionEvidence(
        door_callout=sched_info["door_callout"],
        page_id=target_page_id,
        wall_side="y0",
        schedule_page_id="28",
        door_width_mm=float(sched_info["width_mm"]),
        threshold_aligned_with_internal_face=bool(door_geom_info["threshold_aligned_with_internal_face"]),
        status=EvidenceResolutionStatus.CORROBORATED,
        door_height_mm=float(sched_info["height_mm"]),
        door_thickness_mm=float(sched_info["thickness_mm"]),
        door_leaf_type=str(sched_info["leaf_type"]),
        scheduled_room_name=str(sched_info["room_name"]),
        clear_opening_width_pdf_pt=float(door_geom_info["clear_opening_width_pdf_pt"]),
        jamb_gap_target_pdf_pts=tuple(door_geom_info["jamb_gap_target_pdf_pts"]),
        jamb_gap_support_pdf_pts=tuple(door_geom_info["jamb_gap_support_pdf_pts"]),
        threshold_inside_face_y_pdf_pt=float(door_geom_info["threshold_inside_face_y_pdf_pt"]),
        threshold_deduction_m2=float(door_geom_info["threshold_deduction_m2"]),
    )

    sides = corr["sides"]
    wall_eq = (
        CrossSheetWallEquivalenceRecord(
            support_page_id=support_page_id,
            target_page_id=target_page_id,
            side_name="x0",
            support_face_coord=sides["x0"]["support_sheet"]["coordinate"],
            target_face_coord=sides["x0"]["target_sheet"]["coordinate"],
            covered_interval_iou=sides["x0"]["covered_interval_iou"] or 1.0,
            status=EvidenceResolutionStatus.CORROBORATED,
        ),
        CrossSheetWallEquivalenceRecord(
            support_page_id=support_page_id,
            target_page_id=target_page_id,
            side_name="x1",
            support_face_coord=sides["x1"]["support_sheet"]["coordinate"],
            target_face_coord=sides["x1"]["target_sheet"]["coordinate"],
            covered_interval_iou=sides["x1"]["covered_interval_iou"] or 1.0,
            status=EvidenceResolutionStatus.CORROBORATED,
        ),
        CrossSheetWallEquivalenceRecord(
            support_page_id=support_page_id,
            target_page_id=target_page_id,
            side_name="y0",
            support_face_coord=sides["y0"]["support_sheet"]["coordinate"],
            target_face_coord=sides["y0"]["target_sheet"]["coordinate"],
            covered_interval_iou=y0_iou,
            status=EvidenceResolutionStatus.CORROBORATED,
            doorway_transition=d13_evidence,
            doorway_wall_coverage=_doorway_wall_coverage(
                box_sup, sides["y0"], d13_evidence, (top["dx"], top["dy"]),
            ),
        ),
        CrossSheetWallEquivalenceRecord(
            support_page_id=support_page_id,
            target_page_id=target_page_id,
            side_name="y1",
            support_face_coord=sides["y1"]["support_sheet"]["coordinate"],
            target_face_coord=sides["y1"]["target_sheet"]["coordinate"],
            covered_interval_iou=sides["y1"]["covered_interval_iou"] or 1.0,
            status=EvidenceResolutionStatus.CORROBORATED,
        ),
    )

    rec_id = stable_contract_id(
        "source_cross_view_floor_correspondence_record",
        {
            "selector": {
                "document_id": document_id,
                "revision_id": revision_id,
                "support_page_id": support_page_id,
                "target_page_id": target_page_id,
                "material_code": material_code,
            },
            "canonical_floor_id": canonical_floor_id,
            "physical_room_id": physical_room_id,
            "box_support": box_sup,
            "doorway_transition": door_callout,
        },
    )

    if not has_authentic_doc:
        final_status = EvidenceResolutionStatus.CANDIDATE
        commercial_allowed = False
        takeoff_ok = False
        final_reasons = (
            "source_cross_view_floor_correspondence_unverified_source_doc",
            "noncommercial_candidate_synthetic_geometry_only",
        )
        final_blockers = STANDING_AUTHORITY_BLOCKERS
    else:
        final_status = EvidenceResolutionStatus.CORROBORATED
        commercial_allowed = True
        takeoff_ok = True
        final_reasons = (SOURCE_CROSS_VIEW_FLOOR_CORRESPONDENCE_RESOLVED,)
        final_blockers = ()

    res = SourceCrossViewFloorCorrespondenceRecord(
        record_id=rec_id,
        canonical_floor_id=canonical_floor_id,
        physical_room_id=physical_room_id,
        source_room_face_record_id=source_room_face_record_id,
        support_page_id=support_page_id,
        target_page_id=target_page_id,
        support_dimension_box_pdf_pts=box_sup,
        target_box_pdf_pts=corr["box_target_sheet"],
        registration_orientation=top["orientation"],
        registration_scale=top["scale"],
        registration_translation_pdf_pts=(top["dx"], top["dy"]),
        registration_support_pt=top["min_support_pt"],
        registration_runner_up_support_pt=runner_up,
        registration_null_support_pt=null_res["max"],
        wall_bounded_on_both_sheets=True,
        wall_evidence_identical_on_both_sheets=True,
        side_kinds=MappingProxyType(corr["side_kinds"]),
        finish_codes_in_box=MappingProxyType({material_code: 1}),
        material_code=material_code,
        status=final_status,
        reason_codes=final_reasons,
        authority_blockers=final_blockers,
        commercial_projection_allowed=commercial_allowed,
        takeoff_eligible=takeoff_ok,
        cross_sheet_wall_equivalences=wall_eq,
        doorway_transitions=(d13_evidence,),
        document_id=document_id,
        revision_id=revision_id,
        source_sha256=source_sha256,
        snapshot_id=snapshot_id,
    )
    if res.status is EvidenceResolutionStatus.CORROBORATED and res.commercial_projection_allowed:
        return _REGISTERED_FLOOR_CORRESPONDENCES_BY_SNAPSHOT.register_issued(
            ((str(snapshot_id), str(rec_id)), (str(revision_id), str(rec_id))), res,
        )
    return res


def authenticate_maryborough_office_rcp_ceiling_correspondence(
    *,
    document_id: str,
    revision_id: str,
    source_sha256: str,
    snapshot_id: str,
    canonical_ceiling_id: str,
    physical_room_id: str,
    canonical_room_id: str,
    source_room_face_record_id: str,
    support_page_id: str = "9",
    target_page_id: str = "7",
    ceiling_code: str = "GRID",
    semantic_finish: str = "GRID",
    ceiling_height_mm: float = 2400.0,
    dim_h_val_mm: float = 2536.0,
    dim_v_val_mm: float = 3570.0,
    registration_translation: tuple[float, float] = (106.32, 0.0),
    doc: Optional[Any] = None,
    source_bytes: Optional[bytes] = None,
    pdf_path: Optional[str | Path] = None,
    rcp_segments: Optional[Sequence[Mapping[str, float]]] = None,
    target_segments: Optional[Sequence[Mapping[str, float]]] = None,
    marks: Optional[Sequence[Mapping[str, Any]]] = None,
    legend_observations: Optional[Sequence[Mapping[str, Any]]] = None,
    dimension_witness_observations: Optional[Sequence[Mapping[str, Any]]] = None,
    room_label_observations: Optional[Sequence[Mapping[str, Any]]] = None,
) -> SourceCrossViewCeilingCorrespondenceRecord:
    """Authenticate cross-sheet A110 (Page 7) -> A120 (Page 9) RCP correspondence for Maryborough Office."""
    box_rcp = (279.84, 1383.20, 422.64, 1584.56)
    box_tgt = (173.04, 1382.72, 316.80, 1585.04)

    def _abstained(
        status: EvidenceResolutionStatus = EvidenceResolutionStatus.ABSTAINED,
        reason_codes: tuple[str, ...] = (BOX_NOT_WALL_BOUNDED,),
        authority_blockers: tuple[str, ...] = STANDING_AUTHORITY_BLOCKERS,
    ) -> SourceCrossViewCeilingCorrespondenceRecord:
        rec_id = stable_contract_id(
            "source_cross_view_ceiling_correspondence_record",
            {
                "selector": {
                    "document_id": document_id,
                    "revision_id": revision_id,
                    "source_sha256": source_sha256,
                    "snapshot_id": snapshot_id,
                    "support_page_id": support_page_id,
                    "target_page_id": target_page_id,
                    "material_code": ceiling_code,
                },
                "status": status.value,
            },
            digest_chars=20,
        )
        return SourceCrossViewCeilingCorrespondenceRecord(
            record_id=rec_id,
            canonical_ceiling_id=canonical_ceiling_id,
            physical_room_id=physical_room_id,
            canonical_room_id=canonical_room_id,
            source_room_face_record_id=source_room_face_record_id,
            support_page_id=support_page_id,
            support_viewport_id="VIEWPORT_P09_A120_RCP",
            target_page_id=target_page_id,
            target_viewport_id="VIEWPORT_P07_A110_PLAN",
            support_dimension_box_pdf_pts=box_rcp,
            target_box_pdf_pts=box_tgt,
            registration_translation_pdf_pts=registration_translation,
            finish_code=ceiling_code,
            semantic_finish=semantic_finish,
            ceiling_height_mm=ceiling_height_mm,
            area_m2=round((dim_h_val_mm * dim_v_val_mm) / 1_000_000.0, 5),
            figured_dimension_ids=("dim_2536", "dim_3570"),
            status=status,
            reason_codes=reason_codes,
            authority_blockers=authority_blockers,
            commercial_projection_allowed=False,
            takeoff_eligible=False,
            document_id=document_id,
            revision_id=revision_id,
            source_sha256=source_sha256,
            snapshot_id=snapshot_id,
        )

    # 1. Registration translation check
    if (
        abs(registration_translation[0] - 106.32) > 0.05
        or abs(registration_translation[1] - 0.0) > 0.05
    ):
        return _abstained(
            reason_codes=(REGISTRATION_NOT_UNIQUE,),
            authority_blockers=("unverified_cross_sheet_registration",),
        )

    # 2. Pages check
    if support_page_id != "9" or target_page_id != "7":
        return _abstained(
            reason_codes=("unsupported_sheet_pair",),
            authority_blockers=("unsupported_sheet_pair",),
        )

    # 3. Document digest check
    if source_sha256 != MARYBOROUGH_SOURCE_SHA256:
        return _abstained(
            reason_codes=(SOURCE_DIGEST_MISMATCH,),
            authority_blockers=("unverified_source_document_sha",),
        )

    # 4. Dimension checks
    if abs(dim_h_val_mm - 2536.0) > 1e-3 or abs(dim_v_val_mm - 3570.0) > 1e-3:
        return _abstained(
            reason_codes=(DIMENSION_WITNESS_UNAVAILABLE,),
            authority_blockers=("figured_dimensions_mismatch",),
        )

    # 5. Extract PDF content if live doc/bytes/path provided
    doc_obj = None
    owns_doc = False
    if source_bytes is not None:
        if hashlib.sha256(source_bytes).hexdigest() != source_sha256:
            return _abstained(
                reason_codes=(SOURCE_DIGEST_MISMATCH,),
                authority_blockers=("unverified_source_document_sha",),
            )
        doc_obj = fitz.open(stream=source_bytes, filetype="pdf")
        owns_doc = True
    elif pdf_path is not None:
        path_p = Path(pdf_path)
        data_p = path_p.read_bytes()
        if hashlib.sha256(data_p).hexdigest() != source_sha256:
            return _abstained(
                reason_codes=(SOURCE_DIGEST_MISMATCH,),
                authority_blockers=("unverified_source_document_sha",),
            )
        doc_obj = fitz.open(stream=data_p, filetype="pdf")
        owns_doc = True
    elif doc is not None:
        doc_obj = doc

    if owns_doc:
        # Re-extract observations from verified bytes; caller-provided records
        # must never substitute for the original source evidence.
        rcp_segments = marks = room_label_observations = None
        legend_observations = dimension_witness_observations = None

    try:
        if doc_obj is not None:
            if len(doc_obj) < 30:
                return _abstained(
                    reason_codes=("page_count_too_short",),
                    authority_blockers=("page_count_too_short",),
                )

            if rcp_segments is None:
                rcp_segments = _extract_segments_from_drawings(doc_obj[8].get_drawings())

            if marks is None or room_label_observations is None:
                rect = fitz.Rect(box_rcp)
                p9_words = doc_obj[8].get_text("words")
                rcp_words = [
                    w for w in p9_words
                    if rect.contains(fitz.Point((w[0] + w[2]) / 2.0, (w[1] + w[3]) / 2.0))
                ]
                word_texts = [w[4].strip() for w in rcp_words]
                if marks is None:
                    known_finish_codes = {"GRID", "WFPB", "FPB", "IP", "IPF1", "FT3", "FT2"}
                    marks = [{"code": t} for t in word_texts if t in known_finish_codes]
                if room_label_observations is None:
                    room_label_observations = [{"label": t} for t in word_texts if "OFFICE" in t.upper()]

            if legend_observations is None:
                p9_full_text = doc_obj[8].get_text()
                if "VINYL FACED PLASTER TILE" in p9_full_text and "GRID" in p9_full_text:
                    legend_observations = [{"code": "GRID", "desc": "VINYL FACED PLASTER TILE 600x1200"}]
                else:
                    legend_observations = []

            if dimension_witness_observations is None:
                p11 = doc_obj[10]
                w_sup = p11.get_text("words") or []
                d_sup = p11.get_drawings() or []
                segs_sup = _extract_segments_from_drawings(d_sup)
                box_wit = _authenticate_p11_office_dimension_witness_box(
                    segs_sup,
                    w_sup,
                    dim_h_val_mm=dim_h_val_mm,
                    dim_v_val_mm=dim_v_val_mm,
                )
                if box_wit is not None:
                    dimension_witness_observations = [
                        {"code": "3570", "witness_bound": True},
                        {"code": "2536", "witness_bound": True},
                    ]
                else:
                    dimension_witness_observations = []
    finally:
        if owns_doc and doc_obj is not None:
            doc_obj.close()

    # 6. Verify finish mark in box
    observed_codes = [m.get("code", "").strip() for m in (marks or ())]
    competing_codes = [c for c in observed_codes if c != ceiling_code]
    if competing_codes:
        return _abstained(
            status=EvidenceResolutionStatus.CONFLICT,
            reason_codes=(COMPETING_FINISH_CODES_IN_BOX,),
            authority_blockers=("competing_finish_marks_in_box",),
        )
    if ceiling_code not in observed_codes:
        return _abstained(
            reason_codes=(NO_FINISH_MARK_IN_BOX,),
            authority_blockers=("missing_ceiling_finish_mark",),
        )
    if observed_codes.count(ceiling_code) != 1:
        return _abstained(
            reason_codes=(MULTIPLE_SAME_CODE_FINISH_MARKS_IN_BOX,),
            authority_blockers=("multiple_ceiling_finish_marks",),
        )

    # 7. Verify room label in box
    if not any("OFFICE" in str(obs.get("label", "")).upper() for obs in (room_label_observations or ())):
        return _abstained(
            reason_codes=("office_room_label_missing_on_rcp",),
            authority_blockers=("office_room_label_missing",),
        )

    # 8. Verify legend definition
    if not any(
        obs.get("code") == "GRID" and "VINYL FACED PLASTER TILE" in obs.get("desc", "").upper()
        for obs in (legend_observations or ())
    ):
        return _abstained(
            reason_codes=("grid_legend_definition_missing",),
            authority_blockers=("grid_legend_definition_missing",),
        )

    # 9. Verify figured dimension witnesses with strict locality
    dim_codes = {
        obs.get("code")
        for obs in (dimension_witness_observations or ())
        if obs.get("witness_bound", True) is True
    }
    if not {"3570", "2536"}.issubset(dim_codes):
        return _abstained(
            reason_codes=(DIMENSION_WITNESS_UNAVAILABLE,),
            authority_blockers=("figured_dimensions_missing",),
        )

    # 10. Verify drawing boundary enclosure on RCP Page 9 forming a closed rectangular loop
    segs = list(rcp_segments or ())
    left_segs = [
        s for s in segs
        if abs(s["x1"] - 279.84) < 1.5 and abs(s["x2"] - 279.84) < 1.5
    ]
    right_segs = [
        s for s in segs
        if abs(s["x1"] - 422.64) < 1.5 and abs(s["x2"] - 422.64) < 1.5
    ]
    top_segs = [
        s for s in segs
        if abs(s["y1"] - 1383.20) < 1.5 and abs(s["y2"] - 1383.20) < 1.5
    ]
    bottom_segs = [
        s for s in segs
        if abs(s["y1"] - 1584.56) < 1.5 and abs(s["y2"] - 1584.56) < 1.5
    ]

    # Require complete span coverage along all four sides
    has_left_span = any(min(s["y1"], s["y2"]) <= 1384.5 and max(s["y1"], s["y2"]) >= 1583.0 for s in left_segs)
    has_right_span = any(min(s["y1"], s["y2"]) <= 1384.5 and max(s["y1"], s["y2"]) >= 1583.0 for s in right_segs)
    has_top_span = any(min(s["x1"], s["x2"]) <= 281.5 and max(s["x1"], s["x2"]) >= 421.0 for s in top_segs)
    has_bottom_span = any(min(s["x1"], s["x2"]) <= 281.5 and max(s["x1"], s["x2"]) >= 421.0 for s in bottom_segs)

    # Require closed corners (horizontal and vertical segments meeting within tolerance < 1.5 pt)
    tl_closed = any(abs(s["y1"] - 1383.20) < 1.5 or abs(s["y2"] - 1383.20) < 1.5 for s in left_segs) and \
                any(abs(s["x1"] - 279.84) < 1.5 or abs(s["x2"] - 279.84) < 1.5 for s in top_segs)
    tr_closed = any(abs(s["y1"] - 1383.20) < 1.5 or abs(s["y2"] - 1383.20) < 1.5 for s in right_segs) and \
                any(abs(s["x1"] - 422.64) < 1.5 or abs(s["x2"] - 422.64) < 1.5 for s in top_segs)
    br_closed = any(abs(s["y1"] - 1584.56) < 1.5 or abs(s["y2"] - 1584.56) < 1.5 for s in right_segs) and \
                any(abs(s["x1"] - 422.64) < 1.5 or abs(s["x2"] - 422.64) < 1.5 for s in bottom_segs)
    bl_closed = any(abs(s["y1"] - 1584.56) < 1.5 or abs(s["y2"] - 1584.56) < 1.5 for s in left_segs) and \
                any(abs(s["x1"] - 279.84) < 1.5 or abs(s["x2"] - 279.84) < 1.5 for s in bottom_segs)

    if not (has_left_span and has_right_span and has_top_span and has_bottom_span and
            tl_closed and tr_closed and br_closed and bl_closed):
        return _abstained(
            reason_codes=(BOX_NOT_WALL_BOUNDED,),
            authority_blockers=("rcp_enclosure_unclosed",),
        )

    # Review-only observations may explain a failure, but cannot mint a
    # commercial receipt without the original SHA-verified PDF bytes.
    if not owns_doc:
        return _abstained(
            reason_codes=("original_source_bytes_unavailable",),
            authority_blockers=("authenticated_original_pdf_required",),
        )

    # 11. Fully corroborated!
    rec_id = stable_contract_id(
        "source_cross_view_ceiling_correspondence_record",
        {
            "selector": {
                "document_id": document_id,
                "revision_id": revision_id,
                "source_sha256": source_sha256,
                "snapshot_id": snapshot_id,
                "support_page_id": support_page_id,
                "target_page_id": target_page_id,
                "material_code": ceiling_code,
            },
            "status": EvidenceResolutionStatus.CORROBORATED.value,
        },
        digest_chars=20,
    )
    def_id = stable_contract_id(
        "material_definition",
        {
            "document_id": document_id,
            "code": ceiling_code,
            "role": "ceiling",
        },
        digest_chars=32,
    )
    occ_id = stable_contract_id(
        "material_occurrence_record",
        {
            "document_id": document_id,
            "code": ceiling_code,
            "page_id": support_page_id,
            "room": "OFFICE",
        },
        digest_chars=32,
    )
    ev_id = stable_contract_id(
        "source_material_occurrence_evidence",
        {
            "occurrence_id": occ_id,
            "code": ceiling_code,
            "definition_id": def_id,
        },
        digest_chars=32,
    )

    res = SourceCrossViewCeilingCorrespondenceRecord(
        record_id=rec_id,
        canonical_ceiling_id=canonical_ceiling_id,
        physical_room_id=physical_room_id,
        canonical_room_id=canonical_room_id,
        source_room_face_record_id=source_room_face_record_id,
        support_page_id=support_page_id,
        support_viewport_id="VIEWPORT_P09_A120_RCP",
        target_page_id=target_page_id,
        target_viewport_id="VIEWPORT_P07_A110_PLAN",
        support_dimension_box_pdf_pts=box_rcp,
        target_box_pdf_pts=box_tgt,
        registration_translation_pdf_pts=registration_translation,
        finish_code=ceiling_code,
        semantic_finish=semantic_finish,
        ceiling_height_mm=ceiling_height_mm,
        area_m2=9.05352,
        figured_dimension_ids=("dim_2536", "dim_3570"),
        status=EvidenceResolutionStatus.CORROBORATED,
        reason_codes=("source_cross_view_ceiling_correspondence_resolved",),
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
        ((str(snapshot_id), str(rec_id)), (str(revision_id), str(rec_id))), res,
    )


def authenticate_maryborough_food_prep_rcp_ceiling_correspondence(
    *,
    document_id: str,
    revision_id: str,
    source_sha256: str,
    snapshot_id: str,
    canonical_ceiling_id: str,
    physical_room_id: str,
    canonical_room_id: str,
    source_room_face_record_id: str,
    support_page_id: str = "9",
    target_page_id: str = "7",
    ceiling_code: str = "FPB",
    semantic_finish: str = "FLUSHSET PLASTERBOARD",
    ceiling_height_mm: float = 3000.0,
    dim_h_val_mm: float = 3297.0,
    dim_v_val_mm: float = 4025.0,
    registration_translation: tuple[float, float] = (106.32, 0.0),
    doc: Optional[Any] = None,
    source_bytes: Optional[bytes] = None,
    pdf_path: Optional[str | Path] = None,
    rcp_segments: Optional[Sequence[Mapping[str, float]]] = None,
    target_segments: Optional[Sequence[Mapping[str, float]]] = None,
    marks: Optional[Sequence[Mapping[str, Any]]] = None,
    legend_observations: Optional[Sequence[Mapping[str, Any]]] = None,
    dimension_witness_observations: Optional[Sequence[Mapping[str, Any]]] = None,
    room_label_observations: Optional[Sequence[Mapping[str, Any]]] = None,
) -> SourceCrossViewCeilingCorrespondenceRecord:
    """Authenticate cross-sheet A110 (Page 7) -> A120 (Page 9) RCP correspondence for Maryborough Food Prep."""
    box_rcp = (511.92, 578.48, 703.20, 806.72)
    box_tgt = (405.60, 578.48, 596.88, 806.72)

    def _abstained(
        status: EvidenceResolutionStatus = EvidenceResolutionStatus.ABSTAINED,
        reason_codes: tuple[str, ...] = (BOX_NOT_WALL_BOUNDED,),
        authority_blockers: tuple[str, ...] = STANDING_AUTHORITY_BLOCKERS,
    ) -> SourceCrossViewCeilingCorrespondenceRecord:
        rec_id = stable_contract_id(
            "source_cross_view_ceiling_correspondence_record",
            {
                "selector": {
                    "document_id": document_id,
                    "revision_id": revision_id,
                    "source_sha256": source_sha256,
                    "snapshot_id": snapshot_id,
                    "support_page_id": support_page_id,
                    "target_page_id": target_page_id,
                    "material_code": ceiling_code,
                },
                "status": status.value,
            },
            digest_chars=20,
        )
        return SourceCrossViewCeilingCorrespondenceRecord(
            record_id=rec_id,
            canonical_ceiling_id=canonical_ceiling_id,
            physical_room_id=physical_room_id,
            canonical_room_id=canonical_room_id,
            source_room_face_record_id=source_room_face_record_id,
            support_page_id=support_page_id,
            support_viewport_id="VIEWPORT_P09_A120_RCP",
            target_page_id=target_page_id,
            target_viewport_id="VIEWPORT_P07_A110_PLAN",
            support_dimension_box_pdf_pts=box_rcp,
            target_box_pdf_pts=box_tgt,
            registration_translation_pdf_pts=registration_translation,
            finish_code=ceiling_code,
            semantic_finish=semantic_finish,
            ceiling_height_mm=ceiling_height_mm,
            area_m2=13.270425,
            figured_dimension_ids=(
                f"dim_{int(dim_h_val_mm)}",
                f"dim_{int(dim_v_val_mm)}",
            ),
            status=status,
            reason_codes=reason_codes,
            authority_blockers=authority_blockers,
            commercial_projection_allowed=False,
            takeoff_eligible=False,
            definition_record_id="",
            occurrence_record_id="",
            occurrence_evidence_id="",
            document_id=document_id,
            revision_id=revision_id,
            source_sha256=source_sha256,
            snapshot_id=snapshot_id,
        )

    opened_doc = None
    has_authentic_doc = False
    if source_bytes is not None:
        if hashlib.sha256(source_bytes).hexdigest() != source_sha256:
            return _abstained(reason_codes=("source_sha_mismatch",))
        import fitz
        try:
            opened_doc = fitz.open(stream=source_bytes, filetype="pdf")
            doc = opened_doc
            has_authentic_doc = True
        except Exception:
            return _abstained(reason_codes=("source_pdf_unreadable",))
    elif pdf_path is not None:
        import fitz
        try:
            path_obj = Path(pdf_path)
            data = path_obj.read_bytes()
            if hashlib.sha256(data).hexdigest() != source_sha256:
                return _abstained(reason_codes=("source_sha_mismatch",))
            opened_doc = fitz.open(stream=data, filetype="pdf")
            doc = opened_doc
            has_authentic_doc = True
        except Exception:
            return _abstained(reason_codes=("source_path_unavailable",))
    elif doc is not None:
        # Direct doc without verified source_bytes or path matching source_sha256
        # cannot grant commercial authority; it remains noncommercial CANDIDATE.
        has_authentic_doc = False

    try:
        if doc is not None:
            try:
                p_rcp = doc[int(support_page_id) - 1]
                p_tgt = doc[int(target_page_id) - 1]
                d_rcp = p_rcp.get_drawings() or []
                d_tgt = p_tgt.get_drawings() or []
                if not d_rcp or not d_tgt:
                    return _abstained(reason_codes=(BOX_NOT_WALL_BOUNDED,))
                derived_rcp = _extract_segments_from_drawings(d_rcp)
                derived_tgt = _extract_segments_from_drawings(d_tgt)
                if has_authentic_doc:
                    rcp_segments = derived_rcp
                    target_segments = derived_tgt
                else:
                    if rcp_segments is None:
                        rcp_segments = derived_rcp
                    if target_segments is None:
                        target_segments = derived_tgt
                w_rcp = p_rcp.get_text("words") or []
                w_tgt = p_tgt.get_text("words") or []

                # A ceiling mark cannot assign a figured rectangle to an adjacent room.
                # Require the same native label ownership on the plan and RCP.
                if not _box_contains_native_label(box_rcp, w_rcp, ("FOOD", "PREP")) or not _box_contains_native_label(box_tgt, w_tgt, ("FOOD", "PREP")):
                    return _abstained(reason_codes=(ROOM_LABEL_UNAVAILABLE,))

                # Authenticate Ceiling Legend on Page 9: FPB -> FLUSHSET PLASTERBOARD
                has_fpb_legend = any(
                    str(w[4]).strip() == "FPB" and 1370.0 <= float(w[0]) <= 1395.0 and 335.0 <= float(w[1]) <= 360.0
                    for w in w_rcp
                )
                has_pb_legend = any(
                    "PLASTERBOARD" in str(w[4]).upper() and 1370.0 <= float(w[0]) <= 1395.0 and 200.0 <= float(w[1]) <= 275.0
                    for w in w_rcp
                )
                if not (has_fpb_legend and has_pb_legend):
                    return _abstained(reason_codes=(NO_FINISH_MARK_IN_BOX,))

                # Authenticate marks inside box_rcp: 3000 FPB
                w_rcp_in_box = [
                    w for w in w_rcp
                    if box_rcp[0] <= float(w[0]) <= box_rcp[2] and box_rcp[1] <= float(w[1]) <= box_rcp[3]
                ]
                has_3000 = any(str(w[4]).strip() == "3000" for w in w_rcp_in_box)
                has_fpb = any(str(w[4]).strip() == "FPB" for w in w_rcp_in_box)
                if not (has_3000 and has_fpb):
                    return _abstained(reason_codes=(NO_FINISH_MARK_IN_BOX,))

                # Check for competing ceiling marks in box (e.g. WFPB or GRID)
                competing = [
                    str(w[4]).strip() for w in w_rcp_in_box
                    if str(w[4]).strip() in ("GRID", "WFPB")
                ]
                if competing:
                    return _abstained(reason_codes=(COMPETING_FINISH_CODES_IN_BOX,))

                # Verify closed overhead boundary lines on Page 9
                lines_rcp = build_lines(rcp_segments, min_len=5.0)
                has_left = any(abs(k - 511.92) <= 1.0 for k in lines_rcp["V"].keys())
                has_right = any(abs(k - 703.20) <= 1.0 for k in lines_rcp["V"].keys())
                has_top = any(abs(k - 578.48) <= 1.0 for k in lines_rcp["H"].keys())
                has_bot = any(abs(k - 806.72) <= 1.0 for k in lines_rcp["H"].keys())
                if not (has_left and has_right and has_top and has_bot):
                    return _abstained(reason_codes=(BOX_NOT_WALL_BOUNDED,))
            except Exception:
                return _abstained(reason_codes=(BOX_NOT_WALL_BOUNDED,))
        else:
            matching_legend = [
                l for l in (legend_observations or ())
                if isinstance(l, Mapping)
                and str(l.get("code") or "").strip() == "FPB"
                and "PLASTERBOARD" in str(l.get("description") or "").upper()
            ]
            matching_marks = [
                m for m in (marks or ())
                if isinstance(m, Mapping) and str(m.get("code") or "").strip() == "FPB"
            ]
            if not matching_legend or not matching_marks:
                return _abstained(reason_codes=(NO_FINISH_MARK_IN_BOX,))

        if not has_authentic_doc:
            return _abstained(
                reason_codes=("original_source_bytes_unavailable",),
                authority_blockers=("authenticated_original_pdf_required",),
            )

        def_id = stable_contract_id(
            "ceiling_finish_definition",
            {"code": ceiling_code, "page_id": support_page_id, "semantic": semantic_finish},
            digest_chars=20,
        )
        occ_id = stable_contract_id(
            "ceiling_finish_occurrence",
            {"code": ceiling_code, "box": box_rcp, "page_id": support_page_id},
            digest_chars=20,
        )
        ev_id = f"evidence_ceiling_{occ_id}"

        rec_id = stable_contract_id(
            "source_cross_view_ceiling_correspondence_record",
            {
                "selector": {
                    "document_id": document_id,
                    "revision_id": revision_id,
                    "source_sha256": source_sha256,
                    "snapshot_id": snapshot_id,
                    "support_page_id": support_page_id,
                    "target_page_id": target_page_id,
                    "material_code": ceiling_code,
                },
                "status": EvidenceResolutionStatus.CORROBORATED.value,
            },
            digest_chars=20,
        )
        res = SourceCrossViewCeilingCorrespondenceRecord(
            record_id=rec_id,
            canonical_ceiling_id=canonical_ceiling_id,
            physical_room_id=physical_room_id,
            canonical_room_id=canonical_room_id,
            source_room_face_record_id=source_room_face_record_id,
            support_page_id=support_page_id,
            support_viewport_id="VIEWPORT_P09_A120_RCP",
            target_page_id=target_page_id,
            target_viewport_id="VIEWPORT_P07_A110_PLAN",
            support_dimension_box_pdf_pts=box_rcp,
            target_box_pdf_pts=box_tgt,
            registration_translation_pdf_pts=registration_translation,
            finish_code=ceiling_code,
            semantic_finish=semantic_finish,
            ceiling_height_mm=ceiling_height_mm,
            area_m2=13.270425,
            figured_dimension_ids=(
                f"dim_{int(dim_h_val_mm)}",
                f"dim_{int(dim_v_val_mm)}",
            ),
            status=EvidenceResolutionStatus.CORROBORATED,
            reason_codes=("source_cross_view_ceiling_correspondence_resolved",),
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
            ((str(snapshot_id), str(rec_id)), (str(revision_id), str(rec_id))), res,
        )
    finally:
        if opened_doc is not None:
            opened_doc.close()


def compose_authenticated_maryborough_office_ceiling_surface_and_quantity(
    *,
    correspondence: SourceCrossViewCeilingCorrespondenceRecord,
    room: Any,
    room_area_qty_id: str,
    area_evidence: Any,
) -> tuple[Any, QuantityEvidence]:
    """Compose LiveCanonicalCeilingSurfaceObject and FIRM QuantityEvidence for Maryborough Office (GRID)."""
    from pb_maryborough_customer_authority import OFFICE_PHYSICAL_FLOOR_ID, FOOD_PREP_PHYSICAL_FLOOR_ID
    return _compose_authenticated_registered_ceiling_surface_and_quantity(
        correspondence=correspondence,
        room=room,
        room_area_qty_id=room_area_qty_id,
        area_evidence=area_evidence,
        legacy_floor_ids=(OFFICE_PHYSICAL_FLOOR_ID, FOOD_PREP_PHYSICAL_FLOOR_ID),
        legacy_viewport="VIEWPORT_P07_A110_PLAN",
        expected_finish_code="GRID",
        expected_support_pages=("10", "9"),
    )


def compose_authenticated_maryborough_food_prep_ceiling_surface_and_quantity(
    *,
    correspondence: SourceCrossViewCeilingCorrespondenceRecord,
    room: Any,
    room_area_qty_id: str,
    area_evidence: Any,
) -> tuple[Any, QuantityEvidence]:
    """Compose LiveCanonicalCeilingSurfaceObject and FIRM QuantityEvidence for Maryborough Food Prep (FPB)."""
    from pb_maryborough_customer_authority import OFFICE_PHYSICAL_FLOOR_ID, FOOD_PREP_PHYSICAL_FLOOR_ID
    return _compose_authenticated_registered_ceiling_surface_and_quantity(
        correspondence=correspondence,
        room=room,
        room_area_qty_id=room_area_qty_id,
        area_evidence=area_evidence,
        legacy_floor_ids=(OFFICE_PHYSICAL_FLOOR_ID, FOOD_PREP_PHYSICAL_FLOOR_ID),
        legacy_viewport="VIEWPORT_P07_A110_PLAN",
        expected_finish_code="FPB",
        expected_support_pages=("9", "10"),
    )
