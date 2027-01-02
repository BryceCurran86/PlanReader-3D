"""Residential evidence handoff after the locked ordered geometry review.

The AG donor extraction/calculation routines never authenticate topology or
publish a quantity. The controls here bind evidence to the accepted original,
keep raw projected candidate areas distinct from finished installation areas,
and leave unresolved wall/ceiling/finish ownership explicit.
"""
from __future__ import annotations

from hashlib import sha256
from pathlib import Path
from typing import Any
import logging
import math
import re

import fitz

from pb_residential_cross_sheet_registration import (
    audit_dimension_chain_authority, register_residential_drawing_set,
)
from pb_residential_heights_ceilings import (
    extract_floor_and_ceiling_heights, extract_ceiling_pitches_and_features, extract_rcp_ceiling_evidence,
    ocr_eave_widths_of_outlined_pages, ocr_text_of_outlined_pages, ocr_words_on_a_roof_sheet,
)
from pb_residential_storey_footprints import basement_past_the_floor_above_m2, floor_above_past_this_one_m2, garage_to_the_outside, storey_footprint
from pb_residential_materials_measurements import (
    classify_dwelling_wings_and_ceiling_planes,
    compute_independent_residential_measurements,
    extract_figured_rooms_and_elevation_tiling,
    identify_wall_finishes_across_sheets,
    _polygon_from_region,
)
from pb_residential_opening_rules import build_opening_completeness_audit
from pb_residential_room_geometry import (
    audit_complete_space_accounting,
    authenticate_multi_sheet_alignment,
    consolidate_fixture_split_subregions,
    reconcile_wall_faces,
)
from pb_residential_structural_authentication import authenticate_residential_structure
from pb_residential_title_block import extract_title_block_metadata
from pb_residential_complete_trades import (
    compute_detailed_cabinetry_measurements,
    compute_ncc_waterproofing_takeoff,
    compute_wall_tiling_painting_and_cladding_split,
    extract_and_measure_bracing_and_steel,
    extract_and_measure_roof_details_and_insulation,
    extract_and_measure_slab_and_siteworks,
    extract_electrical_and_plumbing_fixtures,
)
from pb_residential_ratebook_store import load_saved_ratebook
from pb_residential_roof_exterior_costing import (
    apply_costing_review_holds,
    compute_live_trade_costing,
    extract_and_measure_roof_exterior_envelope,
)
from pb_unified_building_takeoff import (
    build_discrepancy_review_checklist,
    build_unified_nine_trade_takeoff,
    build_vr_scene_handoff_from_ordered_geometry,
    emit_canonical_takeoff_rows,
    extract_cabinetry_from_internal_elevations,
    extract_framing_specs_from_sheets,
)
from pb_shared_native_vector_inventory import page_text

_REVIEW_ROLES = frozenset(("named_region", "circulation_candidate", "fixture_supported_wc_candidate"))
REVIEW_EVIDENCE_STAGES = (
    "companion_sheet_evidence_collected",
    "dimension_consensus_and_jamb_candidates_reviewed",
    "height_pitch_and_finish_observations_collected",
    "raw_region_area_candidates_calculated",
)


def _what_sheets_say(registration):
    """Each sheet with its role and the first thing its own title calls it."""
    return [(int(s["page_index"]), f"{s.get('sheet_role') or s.get('role') or ''} {next(iter(s.get('page_kinds') or ()), '')}".lower())
            for s in (registration or {}).get("sheets") or () if isinstance(s.get("page_index"), int)]


def register_candidate_evidence(source, digest, scope):
    registration=register_residential_drawing_set(
        source,expected_source_sha256=digest,source_scope=scope,
    )
    if registration.get("source_sha256")!=digest:
        raise ValueError("residential_registration_source_identity_mismatch")
    # Document-level labels and shared codes are not spatial/level registration.
    registration["registration_status"] = (
        "REVIEW_CANDIDATE" if registration.get("cross_sheet_links") else "ABSTAINED")
    registration["physical_cross_sheet_alignment_authenticated"]=False
    for link in registration.get("cross_sheet_links",()):
        link["alignment_status"]="CANDIDATE"
    registration.update(quantity_authorized=False,commercial_publishable=False)
    return registration


_HEIGHT_OCR: list[Any] = []


def _height_ocr_engine() -> Any:
    """One RapidOCR engine per process for height sheets (model load is ~4 s)."""
    if not _HEIGHT_OCR:
        try:
            from pb_parallel_ocr_reads import shared_reader
            _HEIGHT_OCR.append(shared_reader())
        except (ImportError, RuntimeError, OSError):
            return None
    return _HEIGHT_OCR[0]


_NATIVE_ROOM_TOKEN_RE = re.compile(
    r"^(?:BED(?:ROOM)?|BATH(?:ROOM)?|ENS(?:UITE)?|WC|TOILET|POWDER|KITCHEN|LIVING|DINING|LOUNGE|FAMILY|"
    r"LAUNDRY|LDRY|GARAGE|CARPORT|BALCONY|PATIO|PORCH|VERANDAH|ALFRESCO|ENTRY|FOYER|HALL(?:WAY)?|LOBBY|"
    r"STUDY|OFFICE|MEDIA|RUMPUS|ROBE|WIR|WIP|PANTRY|STORE|STORAGE|LINEN|UNIT|APARTMENT|LIFT|STAIR(?:S)?)$",
    re.IGNORECASE,
)


def _bind_native_room_labels_to_unclassified_regions(
    regions: Any,
    words: Any,
) -> list[dict[str, Any]]:
    """Bind printed native PDF room/unit labels inside unclassified enclosed regions.

    Handles rotated architectural sheets (e.g. A3 portrait-mediabox rotated 90°
    to landscape) where OCR-based outlined tracing left real enclosed rooms
    unlabelled despite native PDF text sitting directly inside each room polygon.
    """
    if not regions or not words:
        return [dict(r) for r in (regions or ())]
    from shapely.geometry import Point

    word_pts: list[tuple[Point, str, Any, Any, Any]] = []
    for w in words:
        if len(w) >= 8:
            tok = str(w[4]).strip()
            if tok:
                word_pts.append((Point((float(w[0]) + float(w[2])) / 2.0, (float(w[1]) + float(w[3])) / 2.0), tok, w[5], w[6], w[7]))
    out: list[dict[str, Any]] = []
    for reg in regions:
        row = dict(reg)
        # a lift shaft or planter left over beside a paved deck stays in no total, whatever is lettered in it
        if row.get("role") != "unclassified_enclosed_region" or row.get("room_basis") == "left_beside_paving":
            out.append(row)
            continue
        poly = _polygon_from_region(row)
        if poly is None or poly.is_empty:
            out.append(row)
            continue
        inside = [item for item in word_pts if poly.contains(item[0])]
        if not inside:
            out.append(row)
            continue
        # Group by (block, line) so "UNIT 1" stays together
        by_line: dict[tuple[Any, Any], list[tuple[Any, str]]] = {}
        for _, tok, blk, ln, wn in inside:
            by_line.setdefault((blk, ln), []).append((wn, tok))
        labels: list[str] = []
        for ws in by_line.values():
            toks = [t for _, t in sorted(ws, key=lambda x: x[0])]
            matched_toks = [t.upper() for t in toks if _NATIVE_ROOM_TOKEN_RE.fullmatch(t)]
            if matched_toks:
                line_txt = " ".join(toks).upper()
                if re.match(r"^(?:UNIT|APARTMENT|BED|BEDROOM)\s+\d+$", line_txt):
                    lbl = line_txt
                else:
                    lbl = " ".join(matched_toks)
                if lbl not in labels:
                    labels.append(lbl)
        if labels:
            row["role"] = "named_region"
            row["labels"] = labels
            row["display_name"] = " / ".join(labels)
            row["label_binding_source"] = "native_pdf_words_containment"
        out.append(row)
    return out


def collect_candidate_evidence(source, digest, result, dimension_stage, registration, *, progress=lambda _:None, storey=None, opening_heights=None):
    """Read-only sidecar for a completed, identity-bound candidate page.

    ``storey`` (see :func:`stacked_storeys`) says which storeys stand above and below this one.
    """
    source=Path(source)
    if (result.get("status")!="CANDIDATE" or result.get("source_sha256")!=digest
            or result.get("quantity_authorized") is not False or
            result.get("commercial_publishable") is not False or
            registration.get("source_sha256")!=digest or
            sha256(source.read_bytes()).hexdigest()!=digest):
        raise ValueError("residential_candidate_evidence_identity_or_authority_mismatch")
    page_index=result["page_index"]
    stages=[]
    def done(stage):
        if stage!=REVIEW_EVIDENCE_STAGES[len(stages)]:
            raise ValueError("residential_review_evidence_stage_out_of_order")
        stages.append(stage);progress(stage)
    entries={s["page_index"]:s for s in registration.get("sheets",())}
    sheet=entries.get(page_index)
    links=[l for l in registration.get("cross_sheet_links",())
           if l.get("floor_plan_page_index")==page_index]
    height_pages=sorted({l["target_page_index"] for l in links
                         if l.get("target_role") in ("elevation","section","schedule")})
    roof_pages={l["target_page_index"] for l in links if l.get("target_role")=="roof_plan"}
    finish_pages=sorted({page_index}|{l["target_page_index"] for l in links
                        if l.get("target_role") in ("elevation","internal_elevation")})
    done("companion_sheet_evidence_collected")
    with fitz.open(source) as doc:
        words=tuple(page_text(doc[page_index], "words"))
        page_w, page_h = doc[page_index].rect.width, doc[page_index].rect.height
    if len(words) < 20 and result.get("ocr_words"):
        words = tuple(tuple(w) for w in result["ocr_words"])
    title_block = extract_title_block_metadata(words, page_width=page_w, page_height=page_h)
    dims=audit_dimension_chain_authority(page_index,dimension_stage,page_words=words)
    # The upstream dimension-reference stage is itself diagnostic and does not
    # authenticate every printed figure or every physical wall.
    dimension=dims.to_dict()
    dimension.update(scale_consensus_review=dims.authority_status=="AUTHENTICATED",
                     source_extraction_status=dims.authority_status,
                     authority_status="REVIEW_CANDIDATE" if dims.authority_status=="AUTHENTICATED" else dims.authority_status,
                     physical_dimension_authority=False,quantity_authorized=False)
    scale=dims.mm_per_pt if dims.authority_status=="AUTHENTICATED" else None
    if scale is not None and (not math.isfinite(scale) or scale<=0):
        scale=None
    structural_auth=authenticate_residential_structure(
        result,
        dimension_stage=dimension_stage,
        baseline=result.get("baseline"),
        mm_per_pt=scale,
    ).to_dict()
    wall_face_reconciliation=reconcile_wall_faces(
        nominal_internal_thickness_mm=structural_auth.get("nominal_wall_thickness_mm"),
        nominal_external_thickness_mm=structural_auth.get("external_wall_thickness_mm"),
        wall_inventory_sha256=structural_auth.get("wall_inventory_sha256"),
    )
    if result.get("trace_method")!="outlined_vector_cad_review":
        # that route reads the estimator's corrections as it traces; here they are put on the finished trace
        from pb_residential_plan_corrections import corrected_openings, corrected_rooms, corrections_for
        from pb_shared_native_vector_inventory import shared_native_drawings as _drawings
        def _drawn_lines():
            with fitz.open(source) as doc:
                return [((float(i[1].x),float(i[1].y)),(float(i[2].x),float(i[2].y))) for d in _drawings(doc[page_index]) for i in d.get("items") or () if i[0]=="l"]
        if corrections_for(page_index):
            result["openings"]=corrected_openings(result.get("openings",()),page_index,scale,_drawn_lines)
            result["regions"]=corrected_rooms(result.get("regions",()),page_index,scale)
    # what the door and window schedules say of each tag besides its size
    from pb_residential_opening_schedule import listed_tags, say_on_openings, schedule_for
    from pb_residential_opening_takeoff import LOWEST_DOOR_MM, doors_by_their_schedule, note_frames_side_by_side, schedule_against_plan, windows_listed_and_not_read
    plan_sheets=tuple(int(s["page_index"]) for s in (registration or {}).get("sheets") or () if s.get("classification")=="floor_plan")
    opening_schedule=schedule_for(source,page_index,plan_sheets)
    if opening_schedule: result["openings"]=doors_by_their_schedule(result.get("openings") or (),opening_schedule)
    raw_regions = _bind_native_room_labels_to_unclassified_regions(
        result.get("regions", ()),
        words,
    )
    consolidated_regions, fixture_consolidation = consolidate_fixture_split_subregions(
        raw_regions,
        result.get("openings", ()),
        mm_per_pt=scale,
        nominal_wall_thickness_mm=structural_auth.get("nominal_wall_thickness_mm"),
    )
    printed_space_names=list((result.get("key_legend_map") or {}).values())+[
        str(u.get("text") or u.get("label") or "") if isinstance(u,dict) else str(u)
        for u in (result.get("unbound_labels") or ())]
    space_accounting=audit_complete_space_accounting(
        consolidated_regions,
        mm_per_pt=scale,
        printed_space_names=printed_space_names,
    )
    # CL10: a route that does not trace the outer wall gets it here, when a printed overall size agrees with it.
    outer_wall=result.get("exterior_wall_envelope")
    if outer_wall is None and scale is not None:
        from pb_residential_wall_envelope import outer_wall_proved_by_printed_size
        from pb_shared_native_vector_inventory import shared_native_drawings
        with fitz.open(source) as doc:
            outer_wall=outer_wall_proved_by_printed_size(
                shared_native_drawings(doc[page_index]),words,mm_per_pt=scale,
                openings=result.get("openings",()),regions=consolidated_regions)
    from pb_residential_plan_corrections import corrected_outer_wall
    traced_wall,outer_wall=outer_wall,corrected_outer_wall(outer_wall,page_index,scale)
    if outer_wall is not traced_wall: result["exterior_wall_envelope"]=outer_wall
    multi_sheet_alignment=authenticate_multi_sheet_alignment(
        registration,
        floor_plan_page_index=page_index,
    )
    # CL26: outlined-text CAD sets print heights as glyph outlines; read their
    # height sheets with OCR (label-paired figures only, never a default).
    height_ocr=_height_ocr_engine() if result.get("trace_method")=="outlined_vector_cad_review" else None
    heights=extract_floor_and_ceiling_heights(source,evidence_page_indices=height_pages,ocr_engine=height_ocr,floor_plan_page_index=page_index).to_dict()
    if heights.get("ceiling_height_mm") is None and heights.get("plate_height_mm") is None and not heights.get("evidence_notes"):
        from pb_residential_heights_ceilings import ceiling_height_lettered_as_lines
        lettered,lettered_on=ceiling_height_lettered_as_lines(source,_height_ocr_engine())
        if lettered is not None:
            heights.update(status="AUTHENTICATED",ceiling_height_mm=lettered,ceiling_height_basis="ceiling_height_lettered_on_the_elevations",
                           evidence_pages=tuple(sorted({*heights.get("evidence_pages",()),*lettered_on})))
    def _audit_openings(found):
        return build_opening_completeness_audit(
            found,result.get("rejected_openings",()),
            mm_per_pt=scale,default_head_height_mm=None,wall_height_mm=None,
            page_words=words,regions=consolidated_regions,
            exterior_wall_envelope=outer_wall,
        )
    openings=_audit_openings(result.get("openings",()))
    # a home's windows are in its outside walls: what is still called a window between two rooms is something else
    from pb_residential_wall_envelope import outline_shape
    from pb_residential_windows_inside import windows_between_rooms_settled
    still_windows={str(o.get("opening_id")) for o in openings["openings"] if o.get("opening_category")=="window" and not o.get("schedule_tag")}
    settled,not_windows=windows_between_rooms_settled(
        [o for o in result.get("openings") or () if str(o.get("opening_id")) in still_windows],consolidated_regions,words,
        mm_per_pt=scale or result.get("mm_per_pt"),outline=outline_shape(outer_wall))
    named={str(o.get("opening_id")):o for o in settled if o.get("opening_category")!="window"}
    if named or not_windows:
        gone={str(o["opening_id"]) for o in not_windows}
        result["openings"]=[named.get(str(o.get("opening_id")),o) for o in result.get("openings") or () if str(o.get("opening_id")) not in gone]
        if not_windows: result["drawn_opening_audit"]=dict(result.get("drawn_opening_audit") or {},gaps_between_rooms_not_windows=not_windows)
        openings=_audit_openings(result["openings"])
    from pb_residential_opening_heights import is_a_framed_leaf
    standing_open={str(o.get("opening_id")) for o in openings["openings"] if is_a_framed_leaf(o)}
    if standing_open:
        result["openings"]=[dict(o,opening_category="door",named_by="leaf_width_printed_in_a_wider_frame") if str(o.get("opening_id")) in standing_open else o
                            for o in result.get("openings",())]
        openings=_audit_openings(result["openings"])
    # CL14/CL19: a height the plan does not print is read from the elevation or schedule that shows the opening.
    read_heights=opening_heights(page_index,openings["openings"],words) if opening_heights is not None else {}
    # nobody walks through a door this low: the figure or the outline belongs to something else
    kinds={str(o.get("opening_id")):str(o.get("opening_category")) for o in openings["openings"]}
    read_heights={k:v for k,v in read_heights.items() if kinds.get(k)=="window" or not v.get("height_mm") or v["height_mm"]>=LOWEST_DOOR_MM}
    from pb_residential_opening_heights import garage_door_heights_printed_beside
    read_heights={**read_heights,**garage_door_heights_printed_beside([o for o in openings["openings"] if not o.get("opening_height_mm")],words,page_index=page_index)}
    from pb_residential_heights_ceilings import entered_opening_heights, opening_height_kind
    typed_openings=entered_opening_heights()
    if typed_openings:
        read_heights={**{str(o.get("opening_id")):{"height_mm":typed_openings[opening_height_kind(o.get("opening_category"))],"height_source":"entered_by_the_estimator"}
                         for o in openings["openings"] if not o.get("opening_height_mm") and opening_height_kind(o.get("opening_category")) in typed_openings},**read_heights}
    # a door the plans give no height takes the standard height for its ceiling: 2,040 mm, or 2,340 mm under a ceiling of 3,000 mm or more
    from pb_residential_heights_ceilings import (
        STANDARD_DOOR_SOURCE, STANDARD_GARAGE_DOOR_HEIGHT_MM, STANDARD_GARAGE_DOOR_SOURCE, entered_wall_height as _entered_wall, standard_door_height_mm)
    door_mm=standard_door_height_mm(heights.get("ceiling_height_mm") or result.get("authenticated_ceiling_height_mm") or heights.get("plate_height_mm")
                                     or _entered_wall(page_index))
    if not door_mm:                       # the owner's rule: 2,040 mm where the plans give no ceiling height either
        from pb_residential_heights_ceilings import STANDARD_DOOR_HEIGHT_MM
        door_mm=STANDARD_DOOR_HEIGHT_MM
    if door_mm and not (heights.get("joinery_head_height_mm") or result.get("authenticated_door_height_mm")):    # a head height the plans print wins
        read_heights={**{str(o.get("opening_id")):{"height_mm":door_mm,"height_source":STANDARD_DOOR_SOURCE}
                         for o in openings["openings"] if not o.get("opening_height_mm") and opening_height_kind(o.get("opening_category"))=="door"},**read_heights}
    # a garage door the plans give no height is 2,400 mm
    read_heights={**{str(o.get("opening_id")):{"height_mm":STANDARD_GARAGE_DOOR_HEIGHT_MM,"height_source":STANDARD_GARAGE_DOOR_SOURCE}
                     for o in openings["openings"] if not o.get("opening_height_mm") and opening_height_kind(o.get("opening_category"))=="garage_door"},**read_heights}
    # the owner's rule: a window the plans give no height is 1,500 mm, and what rests on it is an estimate
    from pb_residential_heights_ceilings import STANDARD_WINDOW_HEIGHT_MM, STANDARD_WINDOW_SOURCE, window_height_is_assumed
    read_heights={**{str(o.get("opening_id")):{"height_mm":STANDARD_WINDOW_HEIGHT_MM,"height_source":STANDARD_WINDOW_SOURCE}
                     for o in openings["openings"] if not o.get("opening_height_mm") and opening_height_kind(o.get("opening_category"))=="window"},**read_heights}
    if read_heights:
        openings=_audit_openings([
            dict(o,**{k:read_heights[str(o.get("opening_id"))][k] for k in ("height_mm","sill_height_mm","head_height_mm","opening_category")
                      if read_heights[str(o.get("opening_id"))].get(k) is not None})
            if str(o.get("opening_id")) in read_heights else o for o in result.get("openings",())])
        for row in openings["openings"]:
            if str(row.get("opening_id")) in read_heights:
                row["height_evidence"]=read_heights[str(row["opening_id"])]
    # CL14/CL19: a plan is cut at one height, so of two windows one over the other it shows one. The elevation shows both.
    if hasattr(opening_heights,"stacked"):
        # a standard height proves nothing about which window on the elevation is this one
        rows={str(o.get("opening_id")):{k:v for k,v in o.items() if k not in ("opening_height_mm","sill_height_mm","head_height_mm")} if window_height_is_assumed(o) else o
              for o in openings["openings"]}
        over=opening_heights.stacked(page_index,{k:o.get("opening_height_mm") for k,o in rows.items()})
        if over:
            from pb_residential_stacked_windows import further_windows
            read=[dict(o,**{k:read_heights[str(o.get("opening_id"))][k] for k in ("height_mm","sill_height_mm","head_height_mm","opening_category")
                            if read_heights[str(o.get("opening_id"))].get(k) is not None}) if str(o.get("opening_id")) in read_heights else o for o in result.get("openings",())]
            more=further_windows(read,rows,over,head_mm=heights.get("joinery_head_height_mm") or result.get("authenticated_door_height_mm"))
            evidence={str(o["opening_id"]):o.get("height_evidence") for o in openings["openings"] if o.get("height_evidence")}
            openings=_audit_openings([*read,*more])
            said={m["opening_id"]:m for m in more}
            for row in openings["openings"]:
                oid=str(row.get("opening_id"))
                if oid in evidence: row["height_evidence"]=evidence[oid]
                if oid in said: row.update(stacked_with=said[oid]["stacked_with"],height_evidence=said[oid]["height_evidence"])
    openings["physical_opening_authority"]=False
    done("dimension_consensus_and_jamb_candidates_reviewed")
    # Keep printed TP/JL datums but reject a nominal top plate as a universal
    # finished ceiling height. No document-wide height becomes a wall-face owner.
    if heights.get("ceiling_height_basis")=="nominal_datum_difference_TP_minus_floor":
        heights["nominal_plate_based_ceiling_mm"]=heights.get("ceiling_height_mm")
        heights["ceiling_height_mm"]=None
    from pb_residential_heights_ceilings import entered_wall_height
    typed_height=None
    if not (heights.get("ceiling_height_mm") or heights.get("plate_height_mm") or result.get("authenticated_ceiling_height_mm")):
        typed_height=entered_wall_height(page_index)
        if typed_height:
            heights["ceiling_height_mm"],heights["ceiling_height_basis"]=typed_height,"entered_by_the_estimator"
    heights["source_extraction_status"]=heights.get("status")
    heights["status"]="REVIEW_CANDIDATE" if heights.get("source_extraction_status")=="AUTHENTICATED" else "ABSTAINED"
    heights["physical_height_assignment_authenticated"]=False
    openings["nominal_joinery_head_observation_mm"]=heights.get("joinery_head_height_mm")
    features=extract_ceiling_pitches_and_features(source,page_indices=sorted({page_index}|set(height_pages)|roof_pages))
    try:
        rcp_pages = [
            int(r["page_index"])
            for r in ((registration or {}).get("sheets") or ())
            if any(k in str(r.get("sheet_role") or r.get("drawing_type") or "").lower() for k in ("rcp", "ceiling"))
        ]
        features["rcp_evidence"] = extract_rcp_ceiling_evidence(
            source, rcp_page_indices=rcp_pages or None, ocr_engine=None
        )
    except Exception:
        features["rcp_evidence"] = {"status": "NOT_PRESENT_IN_SET", "rcp_page_indices": []}
    features["room_pitch_assignment_authenticated"]=False
    # CL28: bulkheads the plan shows by a keyed hatch. The key is often outlined text, so it needs the OCR words.
    from pb_residential_bulkhead_hatch import find_keyed_bulkheads, page_text_reader
    from pb_shared_native_vector_inventory import shared_native_drawings
    with fitz.open(source) as doc:
        features["keyed_bulkheads"]=find_keyed_bulkheads(
            shared_native_drawings(doc[page_index]),words,scale,
            page_text_reader(doc[page_index],height_ocr) if height_ocr is not None else None)
        # CL03: the scale in use against every printed size drawn between two ticks.
        from pb_residential_scale_chains import check_scale_against_chains, reconcile_sub_chains
        figures=[(str(w[4]),tuple(float(v) for v in w[:4])) for w in words]
        drawn=shared_native_drawings(doc[page_index])
        scale_chain_check=check_scale_against_chains(figures,drawn,scale)
        # CL12: sub-dimensions added up against the overall printed over the same length.
        dimension_chain_sums=reconcile_sub_chains(figures,drawn,scale)
        # CL11/CL15: what each printed size runs between; an end that meets no wall or opening is listed, not guessed.
        from pb_residential_dimension_owners import own_printed_dimensions
        outer_rings=[ring for ring in (
            (outer_wall or {}).get("outer_ring_pdf_pts"),*((outer_wall or {}).get("other_outer_rings_pdf_pts") or ()),
            (result.get("exterior") or {}).get("polygon_pdf_pts"),
            ((result.get("baseline") or {}).get("approved_exterior") or {}).get("polygon_pdf_pts")) if ring]
        dimension_ownership=own_printed_dimensions(
            figures,drawn,mm_per_pt=scale,regions=consolidated_regions,outer_wall_rings=outer_rings,
            wall_segments=result.get("structural_wall_segments_pdf_pts") or (),openings=result.get("openings") or ()) if scale else None
    if dimension_ownership and dimension_ownership["printed_sizes"]:
        dimension["unmatched_dimension_hashes"]=[
            {"value_mm":s["value_mm"],"axis":s["axis"],"level_pt":s["level_pt"],"from_pt":s["from_pt"],"to_pt":s["to_pt"],
             "unowned_ends":[k for k in ("from","to") if s[k] is None],"reason":"no_traced_wall_or_opening_at_this_end"}
            for s in dimension_ownership["sizes"] if s["status"]!="OWNED"]
        dimension["unmatched_dimension_hash_count"]=len(dimension["unmatched_dimension_hashes"])
    if features["keyed_bulkheads"]["bulkheads"]:
        features["feature_counts"]["bulkhead"]=max(
            features["feature_counts"].get("bulkhead",0),len(features["keyed_bulkheads"]["bulkheads"]))
    finishes=identify_wall_finishes_across_sheets(source,page_indices=finish_pages,default_wall_height_mm=None)
    finishes["physical_face_assignment_authenticated"]=False
    done("height_pitch_and_finish_observations_collected")
    included=[];unmeasured=[]
    for r in consolidated_regions:
        p=_polygon_from_region(r)
        if r.get("role") in _REVIEW_ROLES and p is not None:
            included.append(r)
        else:
            unmeasured.append({
                "region_id":r.get("region_id"),"display_name":r.get("display_name"),
                "role":r.get("role"),
                "raw_polygon_area_m2":round(p.area*(scale/1000)**2,4) if p is not None and scale else None,
                "reason":"unresolved_region_role_or_geometry",
            })
    # No generic perimeter deduction on a candidate inside-face polygon, no
    # invented half doorway area, no universal roof pitch or plate height.
    measured=compute_independent_residential_measurements(
        included,openings["openings"],mm_per_pt=scale,wall_height_mm=None,
        page_words=words,dominant_pitch_degrees=None,source_sha256=digest,
        apply_plasterboard_allowance=False,apply_doorway_extensions=False,
        require_explicit_ceiling_profile=True,
    )
    measured["calculation_status"]=measured.get("status")
    measured["status"]="REVIEW_CANDIDATE" if measured.get("status")=="COMPUTED" else "ABSTAINED"
    measured["unmeasured_regions"]=unmeasured
    measured["floor_boundary_authority"]="raw_projected_candidate_polygon_only"
    measured["floor_installation_area_authenticated"]=False
    measured["doorway_finish_assignment_authenticated"]=False
    measured["physical_ceiling_authority"]=False
    measured["physical_wall_authority"]=False
    measured["quantity_authorized"]=False
    measured["commercial_publishable"]=False
    # Do not expose raw projections under a finished takeoff label.
    for row in measured.get("floor_measurements",()):
        row["finished_installation_area_m2"]=None
    measured["raw_floor_candidate_totals_by_finish_m2"]=measured.pop("floor_totals_by_finish_m2",{})
    measured["floor_totals_by_finish_m2"]=None
    measured["raw_floor_candidate_total_m2"]=round(sum(r["raw_polygon_area_m2"] for r in measured.get("floor_measurements",())),4) if scale else None
    internal_elev_pages=sorted({l["target_page_index"] for l in links
                                if l.get("target_role") in ("internal_elevation", "detail")})
    structural_pages=sorted({s["page_index"] for s in registration.get("sheets",()) if isinstance(s.get("page_index"), int)}) or [page_index]
    internal_elev_cabinetry=extract_cabinetry_from_internal_elevations(source, page_indices=internal_elev_pages)
    framing_sheet_specs=extract_framing_specs_from_sheets(source, page_indices=structural_pages)
    is_raster_route = str((sheet or {}).get("source_route") or "").lower() == "tiled_raster_underlay" or bool(
        result.get("trace_method") == "raster_ordered_review"
        or any(str(r.get("region_id") or "").startswith("raster-") for r in included)
    )
    is_outlined_route = result.get("trace_method") == "outlined_vector_cad_review"
    resolved_wall_h_mm = heights.get("ceiling_height_mm") or heights.get("plate_height_mm") or result.get("authenticated_ceiling_height_mm")
    resolved_joinery_h_mm = heights.get("joinery_head_height_mm") or result.get("authenticated_door_height_mm")
    if resolved_joinery_h_mm is None:
        try:
            from pb_document_door_head import document_door_head_mm
            with fitz.open(source) as _doc_dh:
                dh_res = document_door_head_mm(_doc_dh)
                if getattr(dh_res, "height_mm", None):
                    resolved_joinery_h_mm = float(dh_res.height_mm)
                    openings["nominal_joinery_head_observation_mm"] = resolved_joinery_h_mm
        except Exception:
            pass
    if is_outlined_route:
        figured_and_tiling = {
            "figured_room_matches": dict(result.get("figured_room_matches") or {}),
            "elevation_wall_tile_faces": [],
            "raked_pitch_witness_degrees": None,
            "detail_room_count": len(result.get("figured_room_matches") or {}),
            "wall_tile_face_count": 0,
        }
    else:
        figured_and_tiling = extract_figured_rooms_and_elevation_tiling(
            source,
            floor_plan_page_index=page_index,
            regions=included,
            mm_per_pt=scale,
            ceiling_height_mm=resolved_wall_h_mm,
            is_raster=is_raster_route,
            openings=openings["openings"],
        )
    resolved_raked_pitch = (
        figured_and_tiling.get("raked_pitch_witness_degrees")
        or features.get("printed_ceiling_pitch_degrees")
        or features.get("dominant_pitch_degrees")
    )
    nine_trade_takeoff=build_unified_nine_trade_takeoff(
        regions=included,
        openings=openings["openings"],
        rejected_openings=result.get("rejected_openings", ()),
        mm_per_pt=scale,
        wall_height_mm=resolved_wall_h_mm,
        joinery_head_height_mm=resolved_joinery_h_mm,
        dominant_pitch_degrees=resolved_raked_pitch,
        page_words=words,
        space_accounting=space_accounting,
        ceiling_features=features,
        wall_finishes=finishes,
        internal_elevation_cabinetry=internal_elev_cabinetry,
        companion_framing_specs=framing_sheet_specs,
        figured_room_matches=figured_and_tiling.get("figured_room_matches"),
        exterior_wall_envelope=outer_wall,
        source_sha256=digest,
        floor_to_floor_mm=(storey or {}).get("rise_to_next_floor_mm"),
    )
    # AG09 + AG15: distinguish main-house vs secondary/granny-flat wings & independent ceiling planes
    dwelling_wings = classify_dwelling_wings_and_ceiling_planes(
        source,
        floor_plan_page_index=page_index,
        regions=included,
        ceiling_rows=(nine_trade_takeoff.get("measurements") or {}).get("ceiling_measurements") or (),
        exterior_receipt=result.get("exterior"),
        baseline=result.get("baseline"),
        mm_per_pt=scale,
        page_words=words,
    )
    room_wings_map = dwelling_wings.get("room_wings") or {}
    for row in (nine_trade_takeoff.get("measurements") or {}).get("floor_measurements") or ():
        row["dwelling_wing"] = room_wings_map.get(str(row.get("region_id") or ""), "main_house")
    for row in (nine_trade_takeoff.get("measurements") or {}).get("ceiling_measurements") or ():
        row["dwelling_wing"] = room_wings_map.get(str(row.get("region_id") or ""), "main_house")
    nine_trade_takeoff["dwelling_wings_and_ceilings"] = dwelling_wings
    nine_trade_takeoff["elevation_wall_tile_faces"] = figured_and_tiling.get("elevation_wall_tile_faces") or []
    nine_trade_takeoff["figured_room_matches"] = figured_and_tiling.get("figured_room_matches") or {}
    nine_trade_takeoff["internal_elevation_cabinetry"]=internal_elev_cabinetry
    nine_trade_takeoff["companion_framing_specs"]=framing_sheet_specs
    wall_m_nt=(nine_trade_takeoff.get("measurements") or {}).get("wall_measurements") or {}
    # cornice follows the lined walls: zones inside an open-plan room and outdoor spaces have none of their own
    bare=[str(row["region_id"]) for row in wall_m_nt.get("spaces_without_internal_lining") or ()]
    bare_footprint=storey_footprint(outer_wall, result.get("regions") or (), scale, with_decks=False)
    whole_footprint=storey_footprint(outer_wall, result.get("regions") or (), scale)
    from pb_residential_storeys_on_one_sheet import standing_over
    beside,beside_bare=standing_over(result,whole_footprint),standing_over(result,bare_footprint)      # two storeys drawn beside each other
    if beside and beside_bare:
        whole_footprint,bare_footprint=beside[0].union(beside[1]),beside_bare[0].union(beside_bare[1])
    roof_exterior=extract_and_measure_roof_exterior_envelope(
        source,
        regions=included,
        region_ids_without_cornice=bare,
        mm_per_pt=scale,
        wall_height_mm=heights.get("ceiling_height_mm") or heights.get("plate_height_mm"),
        dominant_pitch_degrees=features.get("dominant_pitch_degrees"),
        registration=registration,
        floor_plan_page_index=page_index,
        ocr_page_text=ocr_text_of_outlined_pages(source, height_pages, height_ocr) if height_ocr is not None else None,
        read_picture=lambda sheet: ocr_words_on_a_roof_sheet(source, sheet, height_ocr or _height_ocr_engine()),
        external_wall_net_area_m2=wall_m_nt.get("external_wall_net_area_m2"),
        external_wall_gross_area_m2=wall_m_nt.get("external_wall_gross_area_m2"),
        exterior_perimeter_m=wall_m_nt.get("exterior_perimeter_m"),
        ocr_eave_widths_mm=ocr_eave_widths_of_outlined_pages(source, height_pages, height_ocr) if height_ocr is not None else (),
        footprint=whole_footprint,
        footprint_without_decks=bare_footprint,
        storey=storey,
        outer_wall_unread=wall_m_nt.get("exterior_perimeter_basis") == "outer_wall_line_not_traced",
    )
    rd=roof_exterior["roof_and_drainage"]
    from pb_ordered_elevation_gables import collect_elevation_gable_candidates
    rd["independent_elevation_gable_review"] = collect_elevation_gable_candidates(source, height_pages)
    rd["geometry_authority"] = "PROVISIONAL_ENVELOPE_ESTIMATE"
    cj=roof_exterior["ceiling_wall_junctions"]
    ef=roof_exterior["external_finishes"]
    nine_trade_takeoff["roof_and_exterior"]=roof_exterior
    from pb_residential_high_windows import HIGH_RE, read_high_windows
    if any(HIGH_RE.search(str(w[4])) for w in words) and scale:
        with fitz.open(source) as doc:
            sheets = [page_text(doc[i], "words") for i in range(len(doc)) if i != page_index]
        nine_trade_takeoff["high_windows"] = read_high_windows(words, included, mm_per_pt=float(scale), other_sheets=sheets)
    nine_trade_takeoff["trade_ledger"].extend([
        {
            "trade": "10_roof_gables_fascia_gutters",
            "acknowledged": rd["acknowledged"],
            "status": rd["status"],
            "primary_quantity": rd.get("sloped_main_roof_sheeting_area_m2"),
            "unit": "m²",
            "notes": (
                f"material={rd.get('roof_material')}, pitch={rd.get('main_pitch_degrees')}°, "
                f"eave={rd.get('eave_overhang_mm')}mm, soffit={rd.get('eaves_soffit_area_m2')} m², "
                f"soffit_beading={rd.get('external_soffit_beading_lm')} lm ({rd.get('external_soffit_beading_spec')}), "
                f"fascia={rd.get('fascia_lm')} lm, gutter={rd.get('gutter_lm')} lm, "
                f"DP={rd.get('downpipe_count')}, patio_roof={rd.get('secondary_patio_roof_sheeting_area_m2')} m², "
                f"gables={rd['gables']['status']}"
            ),
        },
        {
            "trade": "11_external_finishes",
            "acknowledged": ef["acknowledged"],
            "status": ef["status"],
            "primary_quantity": ef.get("external_wall_net_area_m2"),
            "unit": "m²",
            "notes": (
                f"cladding={ef.get('primary_cladding_system')}, "
                f"systems={ef.get('all_detected_cladding_systems')}, "
                f"soffit={ef.get('eaves_soffit_area_m2')} m², soffit_beading={ef.get('external_soffit_beading_lm')} lm, fascia/gutter={ef.get('fascia_lm')} lm"
            ),
        },
        {
            "trade": "12_cornice_squareset_junctions",
            "acknowledged": cj["acknowledged"],
            "status": cj["status"],
            "primary_quantity": cj.get("total_ceiling_junction_lm"),
            "unit": "lm",
            "notes": (
                f"square_set={cj.get('square_set_lm')} lm (rooms={cj.get('square_set_target_rooms_detected')}), "
                f"shadowline={cj.get('shadowline_lm')} lm, "
                f"cornice={cj.get('cornice_lm')} lm (style={cj.get('primary_cornice_style')})"
            ),
        },
    ])
    # Complete residential trades (Items #1-#7): slab, roof capping/insulation, wall tiling/painting split,
    # detailed cabinetry benchtop m2, NCC waterproofing, bracing/steel/studs, electrical & plumbing fixtures
    garage_ceil_m2 = sum(
        float(c.get("measured_ceiling_area_m2") or 0.0)
        for c in ((nine_trade_takeoff.get("measurements") or {}).get("ceiling_measurements") or ())
        if "GARAGE" in str(c.get("display_name") or "").upper()
    )
    on_ground=not (storey or {}).get("storey_below")
    slab_under = rd.get("building_envelope_plan_m2")
    if slab_under and bare_footprint is not None:
        slab_under = float(slab_under) - storey_footprint(outer_wall, result.get("regions") or (), scale).difference(bare_footprint).area * (float(scale) / 1000.0) ** 2
    slab_edge_m = wall_m_nt.get("exterior_perimeter_m")
    if beside and beside_bare:          # the slab is under the lower one
        slab_under = beside_bare[0].area * (float(scale) / 1000.0) ** 2
        slab_edge_m = round(beside_bare[0].length * float(scale) / 1000.0, 3)
    slab_sw = extract_and_measure_slab_and_siteworks(
        source,
        building_envelope_plan_m2=slab_under if on_ground else None,
        exterior_perimeter_m=slab_edge_m if on_ground else None,
        outdoor_covered_zones_m2=rd.get("outdoor_covered_zones_m2"),
        garage=None if on_ground else garage_to_the_outside(storey_footprint(outer_wall,result.get("regions") or (),scale),result.get("regions") or (),scale),
    )
    if not on_ground and not slab_sw["garage_slab_only"]:
        slab_sw["status"] = "NOT_APPLICABLE_STOREY_BELOW"
    roof_ins = extract_and_measure_roof_details_and_insulation(
        source,
        regions=included,
        mm_per_pt=scale,
        dominant_pitch_degrees=rd.get("main_pitch_degrees"),
        sloped_main_roof_m2=rd.get("sloped_main_roof_sheeting_area_m2"),
        secondary_patio_roof_m2=rd.get("secondary_patio_roof_sheeting_area_m2"),
        total_ceiling_m2=(nine_trade_takeoff.get("measurements") or {}).get("total_ceiling_area_m2"),
        garage_ceiling_m2=garage_ceil_m2,
        external_wall_net_m2=wall_m_nt.get("external_wall_net_area_m2"),
        gable_evidenced=bool((rd.get("gables") or {}).get("gable_evidenced")) or (rd.get("roof_entered") or {}).get("shape")=="gable",
        one_plane=(rd.get("roof_entered") or {}).get("shape") in ("skillion","flat"),
        roof_parts=rd.get("roof_pieces"),
    )
    wt_split = compute_wall_tiling_painting_and_cladding_split(
        source,
        wall_measurements=wall_m_nt,
        wall_height_mm=heights.get("ceiling_height_mm") or heights.get("plate_height_mm"),
        external_finishes=ef,
        page_index=page_index,
        regions=included,
        openings=openings["openings"],
        mm_per_pt=scale,
    )
    fixtures_on_plan = None                          # the fittings the plan draws, read once for the take-off and the 3D view
    fitted: dict[str, Any] = {}
    robes: list[dict[str, Any]] = []
    rooms_read = consolidated_regions or result.get("regions") or []
    if result.get("mm_per_pt") or scale:
        from pb_residential_fitted_rooms import fitted_rooms, robe_shelving
        from pb_residential_source_fixtures import fixtures_drawn_on
        plan_mm = float(result.get("mm_per_pt") or scale)
        try:
            with fitz.open(source) as _plan_doc:
                if result.get("structural_wall_segments_pdf_pts"):           # looked at again now that the rooms are settled: what stands inside one may be its furniture
                    from pb_residential_wall_segments import without_furniture
                    from pb_shared_native_vector_inventory import shared_native_drawings
                    result["structural_wall_segments_pdf_pts"] = without_furniture(
                        result["structural_wall_segments_pdf_pts"], rooms_read, result.get("exterior_wall_envelope"), plan_mm, shared_native_drawings(_plan_doc[page_index]))
                fixtures_on_plan = fixtures_drawn_on(_plan_doc[page_index], rooms_read, plan_mm, result.get("structural_wall_segments_pdf_pts"), result.get("ocr_words"))
        except Exception:
            logging.getLogger(__name__).exception("the fittings drawn on sheet %s were not read", page_index + 1)
        fitted = fitted_rooms(fixtures_on_plan or (), included, openings["openings"], plan_mm)
        robes = robe_shelving(included, plan_mm)
    cab_detail = compute_detailed_cabinetry_measurements(
        source,
        regions=included,
        cabinetry_takeoff=nine_trade_takeoff.get("cabinetry") or {},
        mm_per_pt=scale,
        fitted=fitted,
    )
    wp_takeoff = compute_ncc_waterproofing_takeoff(
        included,
        openings["openings"],
        mm_per_pt=scale,
        space_accounting=space_accounting,
        drawn_wall_tiles=wt_split.get("wall_tiling_drawn"),
        fitted=fitted,
    )
    # Source review is account-neutral; authorised scoped pricing is applied in the UI.
    saved_rb: dict[str, Any] = {}
    fr_nt = nine_trade_takeoff.get("framing") or {}
    bracing_steel = extract_and_measure_bracing_and_steel(
        source,
        wall_frame_run_lm=fr_nt.get("estimated_wall_frame_run_lm"),
        wall_height_mm=heights.get("ceiling_height_mm") or heights.get("plate_height_mm"),
        source_stud_spacing_mm=fr_nt.get("source_stud_spacing_mm"),
        builder_stud_spacing_override_mm=saved_rb.get("stud_spacing_override_mm"),
        spacing_by_wall_mm=framing_sheet_specs.get("stud_spacing_by_wall_mm"),
        run_by_wall_lm={"external":fr_nt.get("exterior_wall_frame_run_lm"),"internal":fr_nt.get("internal_wall_frame_run_lm")},
    )
    elec_plumb = extract_electrical_and_plumbing_fixtures(
        source,
        registration=registration,
        floor_plan_page_index=page_index,
        regions=consolidated_regions or result.get("regions") or (),
        mm_per_pt=result.get("mm_per_pt") or scale,
    )
    complete_trades = {
        "slab_and_siteworks": slab_sw,
        "roof_details_and_insulation": roof_ins,
        "wall_tiling_and_painting_split": wt_split,
        "detailed_cabinetry": cab_detail,
        "waterproofing": wp_takeoff,
        "bracing_and_steel": bracing_steel,
        "electrical_and_plumbing": elec_plumb,
        "fitted_rooms": fitted,
        "robe_shelving": robes,
    }
    try:
        from pb_residential_structure import structure_said
        with fitz.open(source) as _set:
            complete_trades["structure"] = structure_said(_set, page_index, included)
        complete_trades["structure"]["wall_height_mm"] = heights.get("ceiling_height_mm") or heights.get("plate_height_mm")
    except Exception:
        logging.getLogger(__name__).exception("the structural notes for sheet %s were not read", page_index + 1)
    try:
        from pb_residential_services import services_said
        site_pages = [i for i, said in _what_sheets_say(registration) if "site" in said]
        with fitz.open(source) as _set:
            complete_trades["services"] = services_said(_set, page_index, included, elec_plumb["electrical"], fitted, mm_per_pt=result.get("mm_per_pt") or scale, site_pages=site_pages,
                                                         words=_set[page_index].get_text("words") or result.get("ocr_words") or ())
    except Exception:
        logging.getLogger(__name__).exception("the services on sheet %s were not read", page_index + 1)
    try:
        from pb_residential_outside_works import outside_works_said
        sheet_roles = _what_sheets_say(registration)
        with fitz.open(source) as _set:
            complete_trades["outside_works"] = outside_works_said(_set, [i for i, r in sheet_roles if "site" in r] + [i for i, r in sheet_roles if "landscape" in r], [i for i, r in sheet_roles if "elevation" in r and "internal" not in r])
    except Exception:
        logging.getLogger(__name__).exception("the outside works for sheet %s were not read", page_index + 1)
    try:
        from pb_residential_fitted_rooms import overheads_said, printed_tile_size, tall_units, tiles_by_room
        with fitz.open(source) as _set:
            _texts = [page_text(pg, "text") or "" for pg in _set]
            complete_trades["tall_units"] = tall_units(_set[page_index].get_text("words") or result.get("ocr_words") or (), included)
        cab_detail["overheads_named"] = overheads_said(_texts)
        complete_trades["tiles_by_room"] = tiles_by_room(wp_takeoff.get("rooms") or (), wt_split, wall_m_nt.get("rooms") or (),
                                                         (nine_trade_takeoff.get("measurements") or {}).get("floor_measurements") or (), printed_tile_size(_texts))
    except Exception:
        logging.getLogger(__name__).exception("the wet rooms on sheet %s were not listed one by one", page_index + 1)
    nine_trade_takeoff["complete_trades"] = complete_trades
    ins_info = roof_ins["insulation"]
    rcap_info = roof_ins["roof_capping"]
    el_info = elec_plumb["electrical"]
    pl_info = elec_plumb["plumbing"]
    nine_trade_takeoff["trade_ledger"].extend([
        {
            "trade": "13_slab_footings_siteworks",
            "acknowledged": slab_sw["acknowledged"],
            "status": slab_sw["status"],
            "primary_quantity": slab_sw.get("total_slab_area_m2"),
            "unit": "m²",
            "notes": (
                f"system={slab_sw.get('slab_system')}, edge={slab_sw.get('slab_edge_perimeter_lm')} lm, "
                f"thick={slab_sw.get('documented_concrete_thickness_mm')} mm, vol={slab_sw.get('slab_topping_concrete_volume_m3')} m³, "
                f"pod={slab_sw.get('documented_waffle_pod_void_mm')} mm, siteworks={slab_sw.get('siteworks_detected')}"
            ),
        },
        {
            "trade": "14_insulation_and_roof_capping",
            "acknowledged": ins_info["acknowledged"] or (rcap_info.get("total_ridge_and_hip_lm") is not None),
            "status": ins_info["status"],
            "primary_quantity": ins_info.get("ceiling_batts_area_m2"),
            "unit": "m²",
            "notes": (
                f"ceil={ins_info.get('ceiling_batts_spec')} ({ins_info.get('ceiling_batts_area_m2')} m²), "
                f"wall={ins_info.get('external_wall_batts_spec')} ({ins_info.get('external_wall_batts_area_m2')} m²), "
                f"sarking={ins_info.get('roof_blanket_sarking_spec')} ({ins_info.get('roof_blanket_sarking_area_m2')} m²), "
                f"ridge_hip={rcap_info.get('total_ridge_and_hip_lm')} lm"
            ),
        },
        {
            "trade": "15_waterproofing_membrane",
            "acknowledged": wp_takeoff["acknowledged"],
            "status": wp_takeoff["status"],
            "primary_quantity": wp_takeoff.get("total_waterproofing_membrane_m2"),
            "unit": "m²",
            "notes": (
                f"floor={wp_takeoff.get('floor_membrane_m2')} m², shower_walls={wp_takeoff.get('shower_wall_membrane_m2')} m², "
                f"upturn={wp_takeoff.get('wall_floor_upturn_150mm_lm')} lm, waterstops={wp_takeoff.get('doorway_waterstop_angles_lm')} lm, "
                f"shower_basis={wp_takeoff.get('shower_wall_basis')}"
                + (f", not measured: {'; '.join(wp_takeoff['unresolved_wet_rooms'])}" if wp_takeoff.get("unresolved_wet_rooms") else "")
                + (f", unclosed wet rooms: {'; '.join(wp_takeoff['unclosed_wet_rooms'])}" if wp_takeoff.get("unclosed_wet_rooms") else "")
            ),
        },
        {
            "trade": "16_electrical_fixtures",
            "acknowledged": el_info["acknowledged"],
            "status": el_info["status"],
            "primary_quantity": el_info.get("total_fixture_count"),
            "unit": "No.",
            "notes": f"pages={el_info.get('source_pages')}, counts={el_info.get('counts_by_type')}",
        },
        {
            "trade": "17_plumbing_fixtures",
            "acknowledged": pl_info["acknowledged"],
            "status": pl_info["status"],
            "primary_quantity": pl_info.get("total_fixture_count"),
            "unit": "No.",
            "notes": f"page={pl_info.get('source_page')}, counts={pl_info.get('counts_by_type')}",
        },
    ])
    nine_trade_takeoff["total_trades"]=len(nine_trade_takeoff["trade_ledger"])
    nine_trade_takeoff["trades_acknowledged_count"]=sum(1 for row in nine_trade_takeoff["trade_ledger"] if row.get("acknowledged"))
    from pb_residential_stair_takeoff import stairs_on_this_floor
    from pb_residential_takeoff_schedule import upper_slab_to_price
    from pb_residential_upper_slabs import slab_of_this_floor
    slab_sw["upper_slab"]=slab_of_this_floor(outer_wall,consolidated_regions,result.get("stair_wells") or (),scale,slab_sw.get("upper_slab_thickness"),
        [r["region_id"] for r in (nine_trade_takeoff.get("measurements") or {}).get("floor_measurements") or () if r.get("void_to_below") and r.get("region_id")],
        stairs_from_below=(storey or {}).get("stairs_from_below") or (),words=words)
    slab_sw["upper_slab_to_price_m2"]=upper_slab_to_price(slab_sw,stands_on_a_storey=bool((storey or {}).get("storey_below")),
                                                          storeys=int((storey or {}).get("storeys_in_building") or 0))
    nine_trade_takeoff["stairs"]=stairs_on_this_floor(result.get("stair_wells") or (),words,scale,storey=storey)
    from pb_residential_homes import homes_on_this_floor
    from pb_residential_outdoor_edges import outdoors_with_printed_areas
    nine_trade_takeoff["homes"]=homes_on_this_floor(consolidated_regions,result.get("openings") or (),words,scale,result.get("stair_wells") or ())
    live_trade_costing=compute_live_trade_costing(
        nine_trade_takeoff,
        roof_exterior=roof_exterior,
        complete_trades=complete_trades,
        rate_overrides=saved_rb.get("rate_overrides"),
        lms_splits=saved_rb.get("lms_splits"),
        margin_pct=saved_rb.get("margin_pct", 0.0),
        gst_pct=saved_rb.get("gst_pct", 10.0),
    )
    nine_trade_takeoff["live_trade_costing"]=live_trade_costing
    from pb_residential_takeoff_schedule import (
        build_takeoff_schedule,
        floor_only_partly_read,
        openings_seen_but_not_placed, rooms_with_a_door_not_placed,
        levels_on_one_plan,
        niches_on_the_plan,
        printed_floor_area,
    )
    note_frames_side_by_side(nine_trade_takeoff.get("openings") or (),scale)
    types_drawn=opening_heights.types_drawn(page_index) if hasattr(opening_heights,"types_drawn") else {}
    if types_drawn:
        tags_read={oid:row.get("schedule_tag") for oid,row in read_heights.items()}
        say_on_openings(nine_trade_takeoff.get("openings") or (),types_drawn,tags_read)
    if opening_schedule:
        say_on_openings(nine_trade_takeoff.get("openings") or (),opening_schedule)
        nine_trade_takeoff["opening_schedule_check"]=schedule_against_plan(
            nine_trade_takeoff.get("openings") or (),*listed_tags(source,page_index,plan_sheets))
    nine_trade_takeoff["schedule"]=build_takeoff_schedule(nine_trade_takeoff,regions=consolidated_regions,outer_wall=outer_wall,stairs=result.get("stair_wells") or (),unread_rooms=result.get("room_names_without_a_room") or (),entered_wall_height_mm=typed_height,
        printed_floor_area_m2=printed_floor_area(" ".join(str(w[4]) for w in words)),
        openings_left_out=openings_seen_but_not_placed(result.get("drawn_opening_audit"), len(result.get("openings") or ())),
        windows_short=windows_listed_and_not_read(nine_trade_takeoff.get("openings") or (), " ".join(str(w[4]) for w in words)),
        doors_not_placed=rooms_with_a_door_not_placed(result.get("drawn_opening_audit"), result.get("regions") or (), scale),
        partly_read=floor_only_partly_read(words, consolidated_regions, (outer_wall or {}).get("footprint_area_m2") if (outer_wall or {}).get("status") == "CANDIDATE" else None),
        scale_unconfirmed="scale_confirmed_by" in result and not result["scale_confirmed_by"],
        openings=result.get("openings") or (),
        storeys_may_overlap=bool((storey or {}).get("may_count_twice")),
        tags_not_read=(result.get("drawn_opening_audit") or {}).get("printed_tags_exceed_openings") or (),
        stands_on_a_storey=bool((storey or {}).get("storey_below")),
        bulkheads=features.get("keyed_bulkheads"),niches=niches_on_the_plan(words),
        printed_outdoors=outdoors_with_printed_areas(words,consolidated_regions,outer_wall,mm_per_pt=scale),stands_on_the_ground=on_ground,
        floor_above_past_m2=floor_above_past_this_one_m2(beside[0],{"outline_above":beside[1]},scale) if beside and beside_bare else
            floor_above_past_this_one_m2(storey_footprint(outer_wall,result.get("regions") or (),scale),storey,scale),
        storeys_in_building=int((storey or {}).get("storeys_in_building") or 0),
        basement_past_the_floor_above_m2=basement_past_the_floor_above_m2(storey_footprint(outer_wall,result.get("regions") or (),scale),storey,scale),
        under_ground=bool((storey or {}).get("under_ground")))
    from pb_residential_scan_redraw import as_read_from_a_scan, read_from_a_scan
    if read_from_a_scan(page_index): as_read_from_a_scan(nine_trade_takeoff["schedule"])
    apply_costing_review_holds(live_trade_costing,nine_trade_takeoff)
    with fitz.open(source) as plan_doc:
        levels=levels_on_one_plan((page_text(plan_doc[page_index],"text") or "").splitlines())
    if levels: nine_trade_takeoff["schedule"]["levels_on_this_plan"]=list(levels)
    nine_trade_takeoff["canonical_provisional_rows"]=emit_canonical_takeoff_rows(
        nine_trade_takeoff, source_page=f"PDF page {page_index+1}",
    )
    # Phase B (T49-T58) deep trades & Phase A (T44) tabular schedules (strictly read-only over locked geometry)
    deep_trades: dict[str, Any] = {}
    tabular_schedules: dict[str, Any] = {}
    try:
        import fitz as _fitz
        from pb_residential_deep_trades import (
            bind_raked_ceilings_and_skylights_to_rooms,
            build_framing_cutting_list,
            build_hardware_and_screens_schedule,
            compute_material_purchasing_packs,
            detect_graphic_electrical_plumbing_symbols,
            extract_detailed_cabinetry_elevations,
            extract_siteworks_takeoff,
            extract_structural_engineering_schedule,
            extract_wet_tiling_heights_and_splashbacks,
            trace_roof_plan_lines,
        )
        from pb_residential_ingestion_suite import (
            cross_check_schedules_against_openings,
            parse_tabular_schedules,
        )
        with _fitz.open(str(source)) as _doc_deep:
            raked_bound = bind_raked_ceilings_and_skylights_to_rooms(
                _doc_deep, page_index, included,
                dominant_pitch_degrees=features.get("dominant_pitch_degrees"),
                mm_per_pt=scale,
            )
            roof_trace = trace_roof_plan_lines(_doc_deep, registration, mm_per_pt=scale)
            struct_sched = extract_structural_engineering_schedule(_doc_deep)
            framing_cut = build_framing_cutting_list(
                ext_wall_run_lm=float(wall_m_nt.get("exterior_perimeter_m") or 0.0),
                int_wall_run_lm=float(wall_m_nt.get("internal_wall_frame_run_lm") or 0.0),
                wall_height_mm=heights.get("ceiling_height_mm") or heights.get("plate_height_mm"),
                openings=openings["openings"],
                stud_spacing_mm=saved_rb.get("stud_spacing_override_mm") or fr_nt.get("source_stud_spacing_mm"),
                room_count=len(included),
            )
            wet_tile_detail = extract_wet_tiling_heights_and_splashbacks(
                _doc_deep, registration, cabinetry_detail=cab_detail,
                wall_height_mm=heights.get("ceiling_height_mm") or heights.get("plate_height_mm"),
            )
            cab_elev = extract_detailed_cabinetry_elevations(_doc_deep, cab_detail)
            graphic_ep = detect_graphic_electrical_plumbing_symbols(_doc_deep, registration)
            siteworks_detail = extract_siteworks_takeoff(_doc_deep, registration)
            purchasing_packs = compute_material_purchasing_packs(
                nine_trade_takeoff, complete_trades, framing_cutting_list=framing_cut,
            )
            hardware_sched = build_hardware_and_screens_schedule(
                nine_trade_takeoff.get("openings") or openings["openings"], hardware_annotations=openings.get("hardware_annotations") or (),
            )
            tabular_schedules = parse_tabular_schedules(_doc_deep)
            tabular_schedules["cross_check"] = cross_check_schedules_against_openings(
                tabular_schedules, openings["openings"],
            )
            deep_trades = {
                "raked_and_skylights_by_room": raked_bound,
                "roof_plan_vector_trace": roof_trace,
                "structural_engineering_schedule": struct_sched,
                "framing_cutting_list": framing_cut,
                "wet_tiling_and_splashbacks": wet_tile_detail,
                "cabinetry_elevations": cab_elev,
                "graphic_electrical_symbols": graphic_ep,
                "siteworks_takeoff": siteworks_detail,
                "material_purchasing_packs": purchasing_packs,
                "hardware_and_screens": hardware_sched,
            }
    except Exception:
        pass
    nine_trade_takeoff["deep_trades"] = deep_trades
    done("raw_region_area_candidates_calculated")
    if sha256(source.read_bytes()).hexdigest()!=digest:
        raise ValueError("residential_source_changed_during_candidate_review")
    # Source-evidenced cabinetry, plumbing fixture & electrical ceiling coordinates (PDF pts)
    source_fixtures_and_electrical: dict[str, Any] = {}
    try:
        from pb_residential_source_fixtures import extract_source_fixtures_and_electrical
        _elec_idx = None
        for _row in ((registration or {}).get("sheets") or ()):
            _role = str(_row.get("sheet_role") or _row.get("drawing_type") or "").lower()
            _pi = int(_row.get("page_index", -1))
            if "electrical" in _role and _pi >= 0 and _pi != int(page_index):
                _elec_idx = _pi
                break
        if _elec_idx is None:
            for _ep in (el_info.get("source_pages") or []):
                try:
                    _pi = int(_ep) - 1          # these are printed page numbers
                    if _pi >= 0 and _pi != int(page_index):
                        _elec_idx = _pi
                        break
                except Exception:
                    pass
        _pt_to_m = float(result.get("mm_per_pt") or (25.4 / 72.0 * 100.0)) / 1000.0
        source_fixtures_and_electrical = extract_source_fixtures_and_electrical(
            str(source),
            floor_page_index=int(page_index),
            pt_to_m=_pt_to_m,
            resolved_regions=consolidated_regions or (result.get("regions") or []),
            structural_wall_segments_pdf_pts=result.get("structural_wall_segments_pdf_pts") or [],
            electrical_page_index=_elec_idx,
            ocr_words=result.get("ocr_words") or [],
            drawn=fixtures_on_plan if result.get("mm_per_pt") else None,
        )
        from pb_residential_services_in_place import no_more_than_counted, services_in_place
        from shapely.geometry import Polygon as _Polygon
        from shapely.ops import unary_union as _union
        _rooms = [_Polygon(r["polygon_pdf_pts"]).buffer(0) for r in result.get("regions") or () if len(r.get("polygon_pdf_pts") or ()) >= 3]
        if _rooms:
            with fitz.open(source) as _doc:
                _placed = services_in_place(_doc, int(page_index), el_info, _union(_rooms))
            if _placed:
                source_fixtures_and_electrical["ceiling_fixtures"] = [p for p in _placed if p["target"] == "ceiling"]
                source_fixtures_and_electrical["wall_services"] = [p for p in _placed if p["target"] == "wall"]
            else:
                source_fixtures_and_electrical["ceiling_fixtures"] = no_more_than_counted(source_fixtures_and_electrical.get("ceiling_fixtures") or (), el_info)
    except Exception:
        source_fixtures_and_electrical = {}
    payload=dict(
        status="CANDIDATE_ONLY",source_sha256=digest,page_index=page_index,
        source_format=sheet,dimension_authority=dimension,
        structural_authentication=structural_auth,
        wall_face_reconciliation=wall_face_reconciliation,
        space_accounting=space_accounting,
        title_block=title_block,
        scale_cross_check=result.get("scale_cross_check"),
        scale_chain_check=scale_chain_check,
        scale_set_by_dimensions=result.get("scale_set_by_dimensions"),
        storeys_not_stacked=bool((storey or {}).get("stacking_unproven")),drawn_opening_audit=result.get("drawn_opening_audit"),
        dimension_chain_sums=dimension_chain_sums,
        dimension_ownership=dimension_ownership,
        fixture_subregion_consolidation=fixture_consolidation,
        resolved_regions=consolidated_regions,
        multi_sheet_alignment=multi_sheet_alignment,
        heights_evidence=heights,ceiling_features=features,wall_finishes=finishes,
        opening_completeness_audit=openings,measurements=measured,
        unified_nine_trade_takeoff=nine_trade_takeoff,
        roof_and_exterior=roof_exterior,
        complete_trades=complete_trades,
        deep_trades=deep_trades,
        source_fixtures_and_electrical=source_fixtures_and_electrical,
        tabular_schedules=tabular_schedules,
        live_trade_costing=live_trade_costing,
        completed_review_evidence_stages=stages,
        next_stage="independent_physical_geometry_and_quantity_authentication",
        quantity_authorized=False,commercial_publishable=False,
    )
    payload["discrepancy_review_checklist"]=build_discrepancy_review_checklist(payload)
    if source_fixtures_and_electrical and isinstance(result, dict):
        result["source_fixtures_and_electrical"] = source_fixtures_and_electrical
    payload["vr_scene_handoff"]=build_vr_scene_handoff_from_ordered_geometry(result, evidence=payload)
    return payload
