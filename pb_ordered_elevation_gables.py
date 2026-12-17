"""Independent elevation-gable review using existing source roof evidence (AG19).

Each viewport is kept separate: a second drawing of the same elevation is not
proof of a second physical end. Scale and gable cladding ownership still need
registration before quantities may be published.
"""
from __future__ import annotations

import math
import re
import fitz

from pb_source_roof_covering_authority import (
    extract_elevation_segments_from_page,
    extract_roof_material_annotations,
    get_elevation_viewport_search_bbox,
    resolve_gable_apex_in_viewport,
)
from pb_viewport_segmentation import segment_page_viewports

_PAGE_SCALE_RE = re.compile(r"\b1\s*[:/]\s*(50|75|100|125|150|200)\b")


def _detect_page_scale_denominator(page: fitz.Page) -> float | None:
    txt = page.get_text("text") or ""
    m = _PAGE_SCALE_RE.search(txt)
    if m:
        return float(int(m.group(1)))
    return None


def collect_elevation_gable_candidates(pdf_path, page_indices):
    """Extract independent gable end triangles directly from architectural elevation drawings."""
    items = []
    scanned_viewports = 0
    with fitz.open(pdf_path) as doc:
        for idx in sorted(set(page_indices)):
            if not isinstance(idx, int) or not 0 <= idx < len(doc):
                continue
            page = doc[idx]
            page_scale = _detect_page_scale_denominator(page)
            viewports = segment_page_viewports(page, page_number=idx + 1)
            elev_vps = [vp for vp in viewports if vp.view_type == "elevation"]

            if elev_vps:
                for vp in elev_vps:
                    scanned_viewports += 1
                    bbox = get_elevation_viewport_search_bbox(vp, viewports, page.rect)
                    diagonals, verticals = extract_elevation_segments_from_page(page, bbox)
                    scale_den = vp.scale_denominator or page_scale
                    ev, _ = resolve_gable_apex_in_viewport(
                        diagonals,
                        verticals,
                        source_viewport_id=vp.view_id,
                        source_page=idx + 1,
                        source_scale_denominator=scale_den,
                        material_annotations=extract_roof_material_annotations(page, bbox),
                    )
                    if ev is None:
                        continue
                    a, b, c = ev.left_support_xy, ev.apex_xy, ev.right_support_xy
                    area_pt2 = abs((b[0] - a[0]) * (c[1] - a[1]) - (b[1] - a[1]) * (c[0] - a[0])) / 2.0
                    span_pt = math.hypot(c[0] - a[0], c[1] - a[1])
                    rise_pt = (2.0 * area_pt2 / span_pt) if span_pt > 1e-6 else 0.0
                    scale = ev.source_scale_denominator
                    area = None
                    span_m = None
                    rise_m = None
                    if isinstance(scale, (float, int)) and math.isfinite(scale) and scale > 0:
                        m_per_pt = scale * 0.0254 / 72.0
                        area = round(area_pt2 * (m_per_pt ** 2), 4)
                        span_m = round(span_pt * m_per_pt, 3)
                        rise_m = round(rise_pt * m_per_pt, 3)
                    items.append(
                        dict(
                            source_page=idx + 1,
                            source_viewport_id=vp.view_id,
                            structural_support_triangle=[list(a), list(b), list(c)],
                            pitch_deg=ev.pitch_deg,
                            span_m=span_m,
                            rise_m=rise_m,
                            projected_area_candidate_m2=area,
                            kept_separate_from_roof_sheeting=True,
                            quantity_authorized=False,
                            reason="elevation_scale_and_physical_gable_wall_ownership_require_registration",
                        )
                    )
            else:
                # Fallback when viewport title blocks weren't segmented: scan upper/lower halves of elevation sheet
                r = page.rect
                halves = [
                    (f"p{idx+1}_upper_elevation", fitz.Rect(r.x0, r.y0, r.x1, 0.5 * (r.y0 + r.y1))),
                    (f"p{idx+1}_lower_elevation", fitz.Rect(r.x0, 0.5 * (r.y0 + r.y1), r.x1, r.y1)),
                ]
                for vid, bbox in halves:
                    scanned_viewports += 1
                    diagonals, verticals = extract_elevation_segments_from_page(page, bbox)
                    if len(diagonals) < 2:
                        continue
                    ev, _ = resolve_gable_apex_in_viewport(
                        diagonals,
                        verticals,
                        source_viewport_id=vid,
                        source_page=idx + 1,
                        source_scale_denominator=page_scale,
                        material_annotations=extract_roof_material_annotations(page, bbox),
                    )
                    if ev is None:
                        continue
                    a, b, c = ev.left_support_xy, ev.apex_xy, ev.right_support_xy
                    area_pt2 = abs((b[0] - a[0]) * (c[1] - a[1]) - (b[1] - a[1]) * (c[0] - a[0])) / 2.0
                    span_pt = math.hypot(c[0] - a[0], c[1] - a[1])
                    rise_pt = (2.0 * area_pt2 / span_pt) if span_pt > 1e-6 else 0.0
                    area = None
                    span_m = None
                    rise_m = None
                    if isinstance(page_scale, (float, int)) and math.isfinite(page_scale) and page_scale > 0:
                        m_per_pt = page_scale * 0.0254 / 72.0
                        area = round(area_pt2 * (m_per_pt ** 2), 4)
                        span_m = round(span_pt * m_per_pt, 3)
                        rise_m = round(rise_pt * m_per_pt, 3)
                    items.append(
                        dict(
                            source_page=idx + 1,
                            source_viewport_id=vid,
                            structural_support_triangle=[list(a), list(b), list(c)],
                            pitch_deg=ev.pitch_deg,
                            span_m=span_m,
                            rise_m=rise_m,
                            projected_area_candidate_m2=area,
                            kept_separate_from_roof_sheeting=True,
                            quantity_authorized=False,
                            reason="elevation_scale_and_physical_gable_wall_ownership_require_registration",
                        )
                    )

    total_candidate_m2 = round(
        sum(float(it["projected_area_candidate_m2"]) for it in items if isinstance(it.get("projected_area_candidate_m2"), (int, float))),
        4,
    ) if items else 0.0
    return dict(
        status="REVIEW_CANDIDATES" if items else "ABSTAINED_NO_ELEVATION_GABLE",
        scanned_elevation_viewports=scanned_viewports,
        candidates=items,
        candidate_gable_wall_area_subtotal_m2=total_candidate_m2 if items else None,
        total_gable_wall_area_m2=None,
        kept_separate_from_roof_sheeting=True,
        commercial_publishable=False,
        exact_complex_roof_status="UNRESOLVED_ROOF_SECTION_REGISTRATION",
    )
