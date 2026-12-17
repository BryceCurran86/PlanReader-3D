"""Residential evidence handoff after the locked ordered geometry review.

The AG donor extraction/calculation routines never authenticate topology or
publish a quantity. The controls here bind evidence to the accepted original,
keep raw projected candidate areas distinct from finished installation areas,
and leave unresolved wall/ceiling/finish ownership explicit.
"""
from __future__ import annotations

from hashlib import sha256
from pathlib import Path
import math

import fitz

from pb_residential_cross_sheet_registration import (
    audit_dimension_chain_authority, register_residential_drawing_set,
)
from pb_residential_heights_ceilings import (
    extract_floor_and_ceiling_heights, extract_ceiling_pitches_and_features,
)
from pb_residential_materials_measurements import (
    compute_independent_residential_measurements, identify_wall_finishes_across_sheets,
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
from pb_residential_roof_exterior_costing import (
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

_REVIEW_ROLES = frozenset(("named_region", "circulation_candidate", "fixture_supported_wc_candidate"))
REVIEW_EVIDENCE_STAGES = (
    "companion_sheet_evidence_collected",
    "dimension_consensus_and_jamb_candidates_reviewed",
    "height_pitch_and_finish_observations_collected",
    "raw_region_area_candidates_calculated",
)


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


def collect_candidate_evidence(source, digest, result, dimension_stage, registration, *, progress=lambda _:None):
    """Read-only sidecar for a completed, identity-bound candidate page."""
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
                         if l.get("target_role") in ("elevation","section")})
    roof_pages={l["target_page_index"] for l in links if l.get("target_role")=="roof_plan"}
    finish_pages=sorted({page_index}|{l["target_page_index"] for l in links
                        if l.get("target_role") in ("elevation","internal_elevation")})
    done("companion_sheet_evidence_collected")
    with fitz.open(source) as doc:
        words=tuple(doc[page_index].get_text("words"))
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
    consolidated_regions, fixture_consolidation = consolidate_fixture_split_subregions(
        result.get("regions", ()),
        result.get("openings", ()),
        mm_per_pt=scale,
        nominal_wall_thickness_mm=structural_auth.get("nominal_wall_thickness_mm"),
    )
    space_accounting=audit_complete_space_accounting(
        consolidated_regions,
        mm_per_pt=scale,
    )
    multi_sheet_alignment=authenticate_multi_sheet_alignment(
        registration,
        floor_plan_page_index=page_index,
    )
    openings=build_opening_completeness_audit(
        result.get("openings",()),result.get("rejected_openings",()),
        mm_per_pt=scale,default_head_height_mm=None,wall_height_mm=None,
        page_words=words,regions=consolidated_regions,
    )
    openings["physical_opening_authority"]=False
    done("dimension_consensus_and_jamb_candidates_reviewed")
    heights=extract_floor_and_ceiling_heights(source,evidence_page_indices=height_pages).to_dict()
    # Keep printed TP/JL datums but reject a nominal top plate as a universal
    # finished ceiling height. No document-wide height becomes a wall-face owner.
    if heights.get("ceiling_height_basis")=="nominal_datum_difference_TP_minus_floor":
        heights["nominal_plate_based_ceiling_mm"]=heights.get("ceiling_height_mm")
        heights["ceiling_height_mm"]=None
    heights["source_extraction_status"]=heights.get("status")
    heights["status"]="REVIEW_CANDIDATE" if heights.get("source_extraction_status")=="AUTHENTICATED" else "ABSTAINED"
    heights["physical_height_assignment_authenticated"]=False
    openings["nominal_joinery_head_observation_mm"]=heights.get("joinery_head_height_mm")
    features=extract_ceiling_pitches_and_features(source,page_indices=sorted({page_index}|set(height_pages)|roof_pages))
    features["room_pitch_assignment_authenticated"]=False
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
    nine_trade_takeoff=build_unified_nine_trade_takeoff(
        regions=included,
        openings=openings["openings"],
        rejected_openings=result.get("rejected_openings", ()),
        mm_per_pt=scale,
        wall_height_mm=heights.get("ceiling_height_mm") or heights.get("plate_height_mm"),
        joinery_head_height_mm=heights.get("joinery_head_height_mm"),
        dominant_pitch_degrees=features.get("dominant_pitch_degrees"),
        page_words=words,
        space_accounting=space_accounting,
        ceiling_features=features,
        wall_finishes=finishes,
        internal_elevation_cabinetry=internal_elev_cabinetry,
        companion_framing_specs=framing_sheet_specs,
        source_sha256=digest,
    )
    nine_trade_takeoff["internal_elevation_cabinetry"]=internal_elev_cabinetry
    nine_trade_takeoff["companion_framing_specs"]=framing_sheet_specs
    wall_m_nt=(nine_trade_takeoff.get("measurements") or {}).get("wall_measurements") or {}
    roof_exterior=extract_and_measure_roof_exterior_envelope(
        source,
        regions=included,
        mm_per_pt=scale,
        wall_height_mm=heights.get("ceiling_height_mm") or heights.get("plate_height_mm"),
        dominant_pitch_degrees=features.get("dominant_pitch_degrees"),
        registration=registration,
        floor_plan_page_index=page_index,
        external_wall_net_area_m2=wall_m_nt.get("external_wall_net_area_m2"),
        external_wall_gross_area_m2=wall_m_nt.get("external_wall_gross_area_m2"),
        exterior_perimeter_m=wall_m_nt.get("exterior_perimeter_m"),
    )
    rd=roof_exterior["roof_and_drainage"]
    cj=roof_exterior["ceiling_wall_junctions"]
    ef=roof_exterior["external_finishes"]
    nine_trade_takeoff["roof_and_exterior"]=roof_exterior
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
    nine_trade_takeoff["total_trades"]=len(nine_trade_takeoff["trade_ledger"])
    nine_trade_takeoff["trades_acknowledged_count"]=sum(1 for row in nine_trade_takeoff["trade_ledger"] if row.get("acknowledged"))
    live_trade_costing=compute_live_trade_costing(nine_trade_takeoff, roof_exterior=roof_exterior)
    nine_trade_takeoff["live_trade_costing"]=live_trade_costing
    nine_trade_takeoff["canonical_provisional_rows"]=emit_canonical_takeoff_rows(
        nine_trade_takeoff, source_page=f"PDF page {page_index+1}",
    )
    done("raw_region_area_candidates_calculated")
    if sha256(source.read_bytes()).hexdigest()!=digest:
        raise ValueError("residential_source_changed_during_candidate_review")
    payload=dict(
        status="CANDIDATE_ONLY",source_sha256=digest,page_index=page_index,
        source_format=sheet,dimension_authority=dimension,
        structural_authentication=structural_auth,
        wall_face_reconciliation=wall_face_reconciliation,
        space_accounting=space_accounting,
        fixture_subregion_consolidation=fixture_consolidation,
        multi_sheet_alignment=multi_sheet_alignment,
        heights_evidence=heights,ceiling_features=features,wall_finishes=finishes,
        opening_completeness_audit=openings,measurements=measured,
        unified_nine_trade_takeoff=nine_trade_takeoff,
        roof_and_exterior=roof_exterior,
        live_trade_costing=live_trade_costing,
        completed_review_evidence_stages=stages,
        next_stage="independent_physical_geometry_and_quantity_authentication",
        quantity_authorized=False,commercial_publishable=False,
    )
    payload["discrepancy_review_checklist"]=build_discrepancy_review_checklist(payload)
    payload["vr_scene_handoff"]=build_vr_scene_handoff_from_ordered_geometry(result, evidence=payload)
    return payload
