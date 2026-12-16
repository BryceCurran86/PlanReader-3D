"""Private, read-only original-source comparison for the ordered residential review.

Do not use this as a geometry producer or a quantity issuer. A scale-consistent
dimension and long projected boundary support identify a reference *candidate*,
not an authorised wall position. Exact printed m² labels are independent source
claims; neither an enclosing room polygon nor a label establishes finish scope.
"""
from __future__ import annotations

import argparse
from collections import defaultdict
from hashlib import sha256
import json
import math
from pathlib import Path
import re

import fitz
from shapely.geometry import Polygon, box
from pb_dimension_referenced_room_stage import SCALE_TOLERANCE, SCALE_ABS_TOLERANCE_PT

# Restrictive diagnostic tolerances, never used to snap a wall. At 1:100,
# one PDF point is ~35 mm; report the actual endpoint disagreement.
FACE_REVIEW_PT = 1.25
MIN_FACE_SUPPORT = .8
MIN_RECTANGULAR_SHARE = .98
_AREA_LINE = re.compile(r"([0-9]+(?:\.[0-9]{1,4})?)\s*(?:m²|m\s*2)", re.I)


def _polygon(row):
    try:
        p = Polygon(row["polygon_pdf_pts"], row.get("interior_hole_rings_pdf_pts", ()))
    except (ValueError, TypeError, KeyError):
        return None
    return p if p.is_valid and not p.is_empty and p.area > 0 else None


def _coverage(polygon, axis, coordinate):
    """Union projected spans of parallel exterior segments near the endpoint."""
    other = 1-axis
    bounds = polygon.bounds
    full = bounds[other+2]-bounds[other]
    spans = []
    for a, b in zip(polygon.exterior.coords, list(polygon.exterior.coords)[1:]):
        if abs(a[axis]-b[axis]) > .05:
            continue
        if max(abs(a[axis]-coordinate), abs(b[axis]-coordinate)) > FACE_REVIEW_PT:
            continue
        lo, hi = sorted((a[other], b[other]))
        if hi > lo:
            spans.append((lo,hi))
    total = 0.
    end = -math.inf
    for lo, hi in sorted(spans):
        total += max(0., hi-max(lo,end))
        end = max(end,hi)
    return min(1.,total/full) if full > 0 else 0.


def _dimension_candidates(polygon, stage, scale, page_index):
    result = {0:[],1:[]}
    for f in stage.get("figures", ()):
        if f.get("companion_page_index") not in (None,page_index) or f.get("small_figure"):
            continue
        ident = f.get("observation_id")
        try:
            v = float(f["value_mm"])
            a,b = f["endpoints"]
            a,b = tuple(map(float,a)),tuple(map(float,b))
            if not all(math.isfinite(x) for x in (*a,*b,v)) or v <= 0 or not ident:
                continue
        except (ValueError,TypeError,KeyError):
            continue
        axis = 0 if abs(b[0]-a[0]) > abs(b[1]-a[1]) else 1
        other = 1-axis
        if abs(a[other]-b[other]) > .05:
            continue
        lo,hi = sorted((a[axis], b[axis]))
        if abs((hi-lo)-v/scale) > max(SCALE_ABS_TOLERANCE_PT,SCALE_TOLERANCE*v/scale):
            continue
        bounds = polygon.bounds
        # Only an exterior chain reference; an internal joinery/fixture
        # dimension cannot become a room span merely by matching length.
        if bounds[other] <= a[other] <= bounds[other+2]:
            continue
        if max(abs(lo-bounds[axis]),abs(hi-bounds[axis+2])) > FACE_REVIEW_PT:
            continue
        # Both figure endpoints need their own source reference line. The
        # upstream stage may have grouped equivalent rails; compare the
        # projected axis coordinate, not the rail's perpendicular position.
        refs=[]
        for coordinate in (lo,hi):
            matched=[]
            for r in stage.get("reference_lines", ()):
                if ident not in r.get("observation_ids", ()):
                    continue
                try:
                    direction=r["direction"]; point=r["point"]
                    if abs(direction[axis]) <= .02 and abs(direction[other]) >= .98 and abs(point[axis]-coordinate)<=.5:
                        matched.append(r["line_id"])
                except (KeyError,IndexError,TypeError):
                    continue
            refs.append(sorted(set(matched)))
        if not all(refs) or set(refs[0]) & set(refs[1]):
            continue
        support = [_coverage(polygon,axis,x) for x in (lo,hi)]
        if min(support) < MIN_FACE_SUPPORT:
            continue
        result[axis].append({
            "observation_id":ident,"printed_mm":v,
            "projected_endpoints_pdf_pts":[lo,hi],
            "source_reference_ids":refs,
            "boundary_support_fraction":[round(x,4) for x in support],
            "envelope_inset_mm":[round((bounds[axis]-lo)*scale,2),
                                 round((hi-bounds[axis+2])*scale,2)],
            "rail_pdf_pts":a[other],
        })
    return result


def _unique_span(rows):
    """Equal repeated rails corroborate; different values/endpoint pairs abstain."""
    if not rows:
        return None
    first = rows[0]
    if any(r["printed_mm"]!=first["printed_mm"] or
           max(abs(a-b) for a,b in zip(r["projected_endpoints_pdf_pts"],
                                     first["projected_endpoints_pdf_pts"]))>.5
           for r in rows):
        return None
    return {"printed_mm":first["printed_mm"],"witnesses":rows}


def _printed_area_labels(page, polygons):
    bound=defaultdict(list)
    unbound=[]
    for block in page.get_text("dict")["blocks"]:
        for line in block.get("lines",()):
            value=" ".join("".join(s["text"] for s in line["spans"]).split())
            m=_AREA_LINE.fullmatch(value)
            if not m:
                continue
            area=float(m.group(1))
            if not math.isfinite(area) or area<=0:
                continue
            label_box=box(*line["bbox"])
            owners=[rid for rid,p in polygons.items() if p.covers(label_box)]
            record={"printed_text":value,"area_m2":area,"bbox_pdf_pts":list(line["bbox"])}
            if len(owners)==1:
                bound[owners[0]].append(record)
            else:
                unbound.append(dict(record,reason="no_unique_containing_region"))
    return bound,unbound


def audit_page(page, result, stage):
    """Audit without altering any input dict, topology or gate."""
    scale=(stage or {}).get("scale",{}).get("mm_per_pt")
    if ((stage or {}).get("scale",{}).get("status")!="CONSENSUS"
        or not isinstance(scale,(int,float)) or not math.isfinite(scale) or scale<=0):
        raise ValueError("reference_review_scale_unresolved")
    polys={}
    for r in result["regions"]:
        rid=r["region_id"]
        if rid in polys:
            raise ValueError("reference_review_duplicate_region")
        p=_polygon(r)
        if p is None:
            raise ValueError("reference_review_invalid_region")
        polys[rid]=p
    printed,unbound=_printed_area_labels(page,polys)
    rows=[]
    for r in result["regions"]:
        rid=r["region_id"]; p=polys[rid]
        area=p.area*(scale/1000)**2
        share=p.area/p.envelope.area
        candidate_spans=_dimension_candidates(p,stage,scale,result["page_index"])
        x,y=(_unique_span(candidate_spans[axis]) for axis in (0,1))
        rect=x["printed_mm"]*y["printed_mm"]/1e6 if x and y and share>=MIN_RECTANGULAR_SHARE and not p.interiors else None
        labels=printed.get(rid,[])
        distinct={l["area_m2"] for l in labels}
        claim=next(iter(distinct)) if len(distinct)==1 else None
        rows.append({
            "region_id":rid,"display_name":r.get("display_name"),"role":r.get("role"),
            "raw_candidate_m2":round(area,4),"envelope_share":round(share,6),
            "printed_area_claims":labels,"unique_printed_area_m2":claim,
            "printed_area_delta_m2":round(area-claim,4) if claim is not None else None,
            "span_candidates_x":candidate_spans[0],"span_candidates_y":candidate_spans[1],
            "rectangle_reference_candidate_m2":round(rect,4) if rect is not None else None,
            "rectangle_delta_m2":round(area-rect,4) if rect is not None else None,
            "rectangle_review_status":("CANDIDATE" if rect is not None else
                "ABSTAIN_NON_RECTANGULAR_OR_HOLES" if share<MIN_RECTANGULAR_SHARE or p.interiors else
                "ABSTAIN_NO_UNIQUE_FOUR_FACE_REFERENCE"),
            "physical_boundary_authenticated":False,"finish_scope_authenticated":False,
        })
    return {"status":"REVIEW_ONLY","page_index":result["page_index"],
            "source_sha256":result["source_sha256"],"wall_inventory_sha256":result["wall_inventory_sha256"],
            "mm_per_pt":scale,"regions":rows,"unbound_printed_area_claims":unbound,
            "quantity_authorized":False,"commercial_publishable":False}


def review_pdf_report(pdf_path, report):
    digest=sha256(Path(pdf_path).read_bytes()).hexdigest()
    if digest!=report.get("source_sha256") or report.get("quantity_authorized") is not False:
        raise ValueError("reference_review_source_identity_mismatch")
    pages=[]
    with fitz.open(pdf_path) as doc:
        for row in report["pages"]:
            if row.get("status")!="CANDIDATE":
                continue
            if row.get("source_sha256")!=digest or row.get("quantity_authorized") is not False:
                raise ValueError("reference_review_page_identity_mismatch")
            page_index=row["page_index"]
            stage=row.get("baseline",{}).get("dimension_reference_stage")
            if stage is None:
                # Reuse the exact canonical source producer for the raster
                # dimension chain, and require identical reviewed geometry.
                from pb_new_source_trace_preview import source_native_trace_preview
                trace,_=source_native_trace_preview(pdf_path,page_index,include_preview_png=False,raster_ordered_review=True)
                replay=trace.get("raster_ordered_geometry_review") or {}
                if (trace.get("source_sha256")!=digest
                    or replay.get("wall_inventory_sha256")!=row["wall_inventory_sha256"]
                    or json.dumps(replay.get("regions"),sort_keys=True)!=json.dumps(row["regions"],sort_keys=True)
                    or json.dumps(replay.get("openings"),sort_keys=True)!=json.dumps(row["openings"],sort_keys=True)):
                    raise ValueError("reference_review_source_replay_retention_mismatch")
                stage=trace.get("dimension_reference_stage")
            pages.append(audit_page(doc[page_index],row,stage))
    if sha256(Path(pdf_path).read_bytes()).hexdigest()!=digest:
        raise ValueError("reference_review_source_changed")
    return {"source_sha256":digest,"pages":pages,"quantity_authorized":False,"commercial_publishable":False}


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("pdf")
    parser.add_argument("report")
    parser.add_argument("output")
    args=parser.parse_args()
    review=review_pdf_report(args.pdf,json.loads(Path(args.report).read_text(encoding="utf-8")))
    Path(args.output).write_text(json.dumps(review,indent=2,allow_nan=False),encoding="utf-8")


if __name__=="__main__":
    main()
