"""Positive source role review for residual exterior bands.

Only a source-proved revision grid can be reclassified as annotation.
Screen tags identify a review group, not a licence to erase column or wall
ink. No coordinate crop, project name, source ID or geometry mutation.
"""
import re


def review_exterior_band_roles(page, report):
    import fitz
    from shapely.geometry import Polygon, box
    from pb_shared_native_vector_inventory import shared_native_drawings
    from pb_source_site_element_witness import legend_definitions, _legend_block_ids
    raw = report.get("outside_band_reviews", ())
    if not raw:
        return None
    points = report.get("polygon_pdf_pts") or report.get("review_only_polygon_pdf_pts")
    if not points:
        return None
    outer = Polygon(points)
    if not outer.is_valid or outer.is_empty:
        return None
    rows = shared_native_drawings(page)
    words = page.get_text("words")
    rotation = page.rotation_matrix
    def display(bounds):
        return tuple(fitz.Rect(bounds) * rotation)
    native_words = [(str(w[4]),display(w[:4])) for w in words]
    required = {"REV","DATE","DRN","DESCRIPTION","APPR"}
    # Group only full-width row bands belonging to the same exact native grid.
    # Quarter-point tolerance is PDF coordinate rounding, not wall snapping.
    groups = []
    for b in raw:
        if b.get("disposition") != "unresolved_veto":
            continue
        q = display(b["bounds_pdf_pts"])
        if q[2]-q[0] <= 4*(q[3]-q[1]) or outer.intersects(box(*b["bounds_pdf_pts"])):
            continue
        matches=[g for g in groups if abs(g[0][1][0]-q[0])<=.35 and abs(g[0][1][2]-q[2])<=.35]
        if len(matches)==1:
            matches[0].append((b,q))
        elif not matches:
            groups.append([(b,q)])
    proven = {}
    for group in groups:
        group.sort(key=lambda v:v[1][1])
        if len(group)<4:
            continue
        first,last=group[0][1],group[-1][1]
        x0,y0,x1,y1=first[0],first[1],first[2],last[3]
        if any(abs(q[0]-x0)>.35 or abs(q[2]-x1)>.35 or q[3]-q[1]<=0 for _,q in group):
            continue
        if any(abs(a[1][3]-b[1][1])>.35 for a,b in zip(group,group[1:])):
            continue
        def inside(w,q):
            return w[0]>=q[0]-.35 and w[1]>=q[1]-.35 and w[2]<=q[2]+.35 and w[3]<=q[3]+.35
        headers=[(t.upper().strip(" ."),w) for t,w in native_words if inside(w,first)]
        if not required <= {t for t,_ in headers}:
            continue
        date_headers=[w for t,w in headers if t=="DATE"]
        if len(date_headers)!=1:
            continue
        date_x=(date_headers[0][0]+date_headers[0][2])/2
        dated=sum(any(re.fullmatch(r"\d{1,2}[./-]\d{1,2}[./-]\d{2,4}",t)
                      and inside(w,q) and w[0]<=date_x<=w[2] for t,w in native_words)
                  for _,q in group[1:])
        if dated<2:
            continue
        # Every owner of every band must itself be a thin, dark, unfilled
        # horizontal table rule exactly on an observed row boundary.
        valid=True
        for band,q in group:
            ids=band.get("native_path_ids",())
            if not ids:
                valid=False;break
            for i in ids:
                if type(i) is not int or not 0<=i<len(rows):
                    valid=False;break
                r=rows[i]; items=r.get("items") or ()
                color=r.get("color")
                if (r.get("layer") or r.get("fill") is not None or
                    len(items)!=1 or items[0][0]!="l" or
                    not 0<(r.get("width") or 0)<=.5 or not color or max(color)>.1):
                    valid=False;break
                a,z=(fitz.Point(p)*rotation for p in items[0][1:3])
                if (abs(a.y-z.y)>.05 or min(abs(a.y-q[1]),abs(a.y-q[3]))>.35
                        or min(a.x,z.x)<q[0]-.35 or max(a.x,z.x)>q[2]+.35):
                    valid=False;break
            if not valid:break
        if valid:
            for band,q in group:
                proven[band["band_index"]]={"role":"source_revision_grid_annotation",
                    "dated_rows":dated,"header_tokens":sorted(required),
                    "geometry_removed":False,"outside_envelope_review_only":True}
    defs=legend_definitions(words)
    screen_codes={code for code,meanings in defs.items() if any(
        "SCREENING" in t.upper() and ("SLAT" in t.upper() or "LOUVRE" in t.upper())
        for t in meanings)}
    legend_blocks=_legend_block_ids(words)
    records=[]
    for band in raw:
        bid=band["band_index"]
        row=dict(band)
        if bid in proven:
            row.update(proven[bid])
            row["review_disposition"]="annotation_not_building_wall"
        else:
            q=box(*band["bounds_pdf_pts"]).buffer(20)
            tags={w[4] for w in words if w[5] not in legend_blocks and w[4] in screen_codes
                  and q.intersects(box(*w[:4]))}
            if tags:
                row.update(role="screening_or_column_assembly_review",source_screen_codes=sorted(tags),
                           review_disposition="retain_separate_structure_pending_native_host_separation")
            else:
                row["review_disposition"]="unresolved_keep"
        records.append(row)
    return {"records":records,"original_band_count":len(raw),
            "source_proven_annotation_count":len(proven),
            "remaining_structural_review_count":len(raw)-len(proven),
            "native_geometry_changed":False,"acceptance_gate_changed":False}
