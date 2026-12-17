"""Independent elevation-gable review using existing source roof evidence.

Each viewport is kept separate: a second drawing of the same elevation is not
proof of a second physical end. Scale and gable cladding ownership still need
registration before quantities may be published.
"""
from __future__ import annotations
import math
import fitz
from pb_source_roof_covering_authority import (extract_elevation_segments_from_page, extract_roof_material_annotations, get_elevation_viewport_search_bbox, resolve_gable_apex_in_viewport)
from pb_viewport_segmentation import segment_page_viewports

def collect_elevation_gable_candidates(pdf_path, page_indices):
    items=[]
    with fitz.open(pdf_path) as doc:
        for idx in sorted(set(page_indices)):
            if not isinstance(idx,int) or not 0<=idx<len(doc):
                continue
            page=doc[idx]
            viewports=segment_page_viewports(page,page_number=idx+1)
            for vp in viewports:
                if vp.view_type != "elevation":
                    continue
                bbox=get_elevation_viewport_search_bbox(vp,viewports,page.rect)
                diagonals,verticals=extract_elevation_segments_from_page(page,bbox)
                ev,_=resolve_gable_apex_in_viewport(diagonals,verticals,source_viewport_id=vp.view_id,source_page=idx+1,
                    source_scale_denominator=vp.scale_denominator,material_annotations=extract_roof_material_annotations(page,bbox))
                if ev is None:
                    continue
                a,b,c=ev.left_support_xy,ev.apex_xy,ev.right_support_xy
                # Structural support triangle, not roof overhang or roof sheeting.
                area_pt2=abs((b[0]-a[0])*(c[1]-a[1])-(b[1]-a[1])*(c[0]-a[0]))/2
                scale=ev.source_scale_denominator
                area=None
                if isinstance(scale,(float,int)) and math.isfinite(scale) and scale>0:
                    area=round(area_pt2*(scale*0.0254/72)**2,4)
                items.append(dict(source_page=idx+1,source_viewport_id=vp.view_id,structural_support_triangle=[a,b,c],
                    pitch_deg=ev.pitch_deg,projected_area_candidate_m2=area,quantity_authorized=False,
                    reason="elevation_scale_and_physical_gable_wall_ownership_require_registration"))
    return dict(status="REVIEW_CANDIDATES" if items else "ABSTAINED_NO_ELEVATION_GABLE", candidates=items,
                total_gable_wall_area_m2=None, commercial_publishable=False,
                exact_complex_roof_status="UNRESOLVED_ROOF_SECTION_REGISTRATION")
