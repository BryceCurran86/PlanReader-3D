"""Positive source role review for residual exterior bands.

Only a source-proved revision grid can be reclassified as annotation.
Screen tags identify a review group, not a licence to erase column or wall
ink. No coordinate crop, project name, source ID or geometry mutation.
"""
import re


def review_ring_dimension_conflicts(page, report):
    """Nominate dimension ink on a rejected ring without changing wall evidence."""
    import math
    import fitz
    import shapely
    from shapely.geometry import LineString, Point
    from shapely.ops import nearest_points
    from shapely.strtree import STRtree
    from pb_figured_dimension_evidence import classify_dimension_token
    from pb_native_dimension_cap_evidence import compile_native_dimension_cap_components
    from pb_shared_native_vector_inventory import shared_native_drawings

    def result(status, candidates=(), reason=""):
        return {
            "status": status, "reason": reason, "candidates": list(candidates),
            "source_sha256": report.get("source_sha256"), "page_index": report.get("page_index"),
            "native_geometry_changed": False, "acceptance_gate_changed": False,
            "physical_wall_authenticated": False, "quantity_authorized": False,
        }

    digest, page_index = report.get("source_sha256"), report.get("page_index")
    if (not isinstance(digest, str) or not re.fullmatch(r"[0-9a-f]{64}", digest)
            or type(page_index) is not int or page_index != page.number):
        return result("ABSTAINED", reason="source_page_identity_missing_or_mismatched")
    points = report.get("review_only_polygon_pdf_pts") or ()
    if len(points) < 4:
        return result("ABSTAINED", reason="rejected_ring_unavailable")
    ring = LineString(points)
    if ring.is_empty or not ring.is_valid or not ring.is_closed:
        return result("ABSTAINED", reason="invalid_rejected_ring")
    directions = {
        (bi, li): tuple(line.get("dir", (0.0, 0.0)))
        for bi, block in enumerate(page.get_text("dict", flags=fitz.TEXTFLAGS_WORDS)["blocks"])
        for li, line in enumerate(block.get("lines", ()))
    }
    words = []
    for index, word in enumerate(page.get_text("words")):
        if not classify_dimension_token(str(word[4])).is_linear_dimension:
            continue
        axis = directions.get((word[5], word[6]), (0.0, 0.0))
        if len(axis) != 2 or not all(math.isfinite(float(v)) for v in axis) or math.hypot(*axis) == 0:
            continue
        words.append({"id": str(index), "text": str(word[4]), "bbox": tuple(word[:4]), "axis": axis})
    if not words:
        return result("UNRESOLVED", reason="no_readable_dimension_words")

    drawings = shared_native_drawings(page)
    if sum(len(row.get("items") or ()) for row in drawings) > 20_000:
        return result("ABSTAINED", reason="native_primitive_scope_too_large")
    segments, owners, lines = {}, {}, []
    for path_index, row in enumerate(drawings):
        if (not row.get("color") or all(float(c) >= 1.0 for c in row["color"]) or row.get("fill") is not None
                or not row.get("width") or row.get("stroke_opacity") != 1.0):
            continue
        for item_index, item in enumerate(row.get("items") or ()):
            if item[0] != "l":
                continue
            a, b = item[1:3]
            coords = (float(a.x), float(a.y), float(b.x), float(b.y))
            if not all(math.isfinite(v) for v in coords) or coords[:2] == coords[2:]:
                continue
            identifier = f"{path_index}:{item_index}"
            segments[identifier] = coords
            owners[identifier] = (path_index, item_index)
            lines.append((identifier, LineString((coords[:2], coords[2:]))))
            if len(lines) > 20_000:
                return result("ABSTAINED", reason="native_line_scope_too_large")
    if not lines:
        return result("UNRESOLVED", reason="no_eligible_native_lines")
    if len(lines) * len(words) > 5_000_000:
        return result("ABSTAINED", reason="dimension_search_scope_too_large")

    ring_zone = ring.buffer(0.02)
    axes = []
    along_ring = shapely.length(shapely.intersection([line for _, line in lines], ring_zone))
    for (identifier, line), shared in zip(lines, along_ring):
        if shared < 1.0:
            continue
        x0, y0, x1, y1 = segments[identifier]
        dx, dy = x1-x0, y1-y0
        length = math.hypot(dx, dy)
        for word in words:
            wx0, wy0, wx1, wy1 = word["bbox"]
            direction = word["axis"]
            if abs(dx*direction[1] - dy*direction[0]) > length * math.hypot(*direction) * 1e-4:
                continue
            center = Point((wx0+wx1)/2, (wy0+wy1)/2)
            if line.distance(center) <= 1.5 * (abs(wx1-wx0) + abs(wy1-wy0)):
                axes.append((identifier, line))
                if len(axes) > 64:
                    return result("ABSTAINED", reason="dimension_axis_scope_too_large")
                break
    tree = STRtree([line for _, line in lines])
    by_endpoint = {}
    for identifier, coords in segments.items():
        for endpoint in (coords[:2], coords[2:]):
            by_endpoint.setdefault(endpoint, []).append(identifier)
    candidates = set()
    tolerance = 0.002
    for axis_id, axis in axes:
        start = segments[axis_id][:2]
        dx = segments[axis_id][2] - start[0]
        dy = segments[axis_id][3] - start[1]
        length = math.hypot(dx, dy)
        ux, uy = dx/length, dy/length
        members, pending = set(), [axis_id]
        while pending:
            member = pending.pop()
            if member in members:
                continue
            coords = segments[member]
            mx, my = coords[2]-coords[0], coords[3]-coords[1]
            if (abs(ux*my - uy*mx) > 1e-6 * math.hypot(mx, my)
                    or any(abs(ux*(p[1]-start[1]) - uy*(p[0]-start[0])) > 1e-6
                           for p in (coords[:2], coords[2:]))):
                continue
            members.add(member)
            for endpoint in (coords[:2], coords[2:]):
                pending.extend(by_endpoint[endpoint])
        endpoints = [p for member in members for p in (segments[member][:2], segments[member][2:])]
        endpoints.sort(key=lambda p: (p[0]-start[0])*ux + (p[1]-start[1])*uy)
        axis = LineString((endpoints[0], endpoints[-1]))
        nearby = tree.query(axis.buffer(tolerance))
        if len(nearby) > 4000:
            return result("ABSTAINED", reason="dimension_support_scope_too_large")
        compiled = {member: segments[member] for member in members}
        original = {member: member for member in members}
        for position in nearby:
            identifier, line = lines[int(position)]
            if identifier in members or line.distance(axis) > tolerance:
                continue
            intersection = axis.intersection(line)
            if intersection.is_empty:
                intersection = nearest_points(axis, line)[0]
            coords = segments[identifier]
            if (isinstance(intersection, Point)
                    and intersection.distance(Point(coords[:2])) > tolerance
                    and intersection.distance(Point(coords[2:])) > tolerance):
                point = (intersection.x, intersection.y)
                for suffix, endpoints in (("a", (*coords[:2], *point)), ("b", (*point, *coords[2:]))):
                    split_id = f"{identifier}:{suffix}"
                    compiled[split_id] = endpoints
                    original[split_id] = identifier
            else:
                compiled[identifier] = coords
                original[identifier] = identifier
        for axis_ids, word_id, support in compile_native_dimension_cap_components(segments=compiled, words=words):
            if axis_id not in {original[item] for item in axis_ids}:
                continue
            axis_owners = tuple(sorted({owners[original[item]] for item in axis_ids}))
            support_owners = tuple(sorted({owners[original[item]] for item in support}))
            candidates.add((axis_owners, int(word_id), support_owners))
    records = [{
        "native_axis_segments": [list(owner) for owner in axis_owners],
        "native_axis_path_indices": sorted({owner[0] for owner in axis_owners}),
        "native_word_index": word_id,
        "native_support_segments": [list(owner) for owner in support_owners],
        "native_support_path_indices": sorted({owner[0] for owner in support_owners}),
        "text_visibility_authenticated": False,
        "physical_wall_authenticated": False,
        "measurement_authorized": False,
    } for axis_owners, word_id, support_owners in sorted(candidates)]
    return result("REVIEW_CANDIDATE" if records else "UNRESOLVED", records,
                  "" if records else "dimension_conflict_not_established")


def review_screen_panel_rails(rows, words, bands, outer, screen_codes, legend_blocks):
    """Identify panel rail owners, not whole mixed outside-band polygons.

    Require a uniquely associated native legend tag, four parallel coextensive
    rails with duplicate outer faces and source linework wholly outside the
    main enclosure. Other owners (including columns and kerbs) stay unresolved.
    """
    from collections import defaultdict
    from shapely.geometry import box
    groups=defaultdict(list)
    ids={i for b in bands for i in b.get('native_path_ids',())}
    for i in sorted(ids):
        if type(i) is not int or not 0<=i<len(rows): continue
        row=rows[i]; items=row.get('items') or (); col=row.get('color')
        if (row.get('layer') or row.get('fill') is not None or not col or max(col)>.1
                or len(items)!=1 or items[0][0]!='l'): continue
        a,b=map(tuple,items[0][1:3]); n=0 if abs(a[0]-b[0])<.01 else 1 if abs(a[1]-b[1])<.01 else None
        if n is None: continue
        lo,hi=sorted((a[1-n],b[1-n])); c=(a[n]+b[n])/2
        if hi-lo<10: continue
        groups[(n,round(lo,2),round(hi,2))].append((round(c,2),i))
    candidates=[]
    for (n,lo,hi), lines in groups.items():
        rails=defaultdict(list)
        for c,i in lines: rails[c].append(i)
        coords=sorted(rails)
        if len(coords)!=4: continue
        l,h=coords[0],coords[-1]; thickness=h-l
        if not 0<thickness<=(hi-lo)/8 or min(len(rails[l]),len(rails[h]))<2: continue
        bounds=(l,lo,h,hi) if n==0 else (lo,l,hi,h); p=box(*bounds)
        if outer.intersects(p): continue
        tags=[]
        for w in words:
            if w[5] in legend_blocks or w[4] not in screen_codes: continue
            q=box(*w[:4]); mid=q.centroid.coords[0][1-n]
            if lo<=mid<=hi and q.distance(p)<=4*thickness: tags.append(w)
        if len(tags)!=1: continue
        tag=tags[0]; owners=sorted(i for _,i in lines)
        candidates.append(dict(role='source_tagged_screen_panel_rails',source_code=tag[4],
            tag_bounds_pdf_pts=list(tag[:4]),bounds_pdf_pts=list(bounds),native_path_ids=owners,
            owning_band_indices=sorted(b['band_index'] for b in bands if set(owners).intersection(b.get('native_path_ids',()))),
            geometry_removed=False,physical_wall_authenticated=False))
    # A tag cannot be used to claim competing panels.
    return [c for c in candidates if sum(v['tag_bounds_pdf_pts']==c['tag_bounds_pdf_pts'] for v in candidates)==1]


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
    panels=review_screen_panel_rails(rows,words,raw,outer,screen_codes,legend_blocks) if screen_codes else []
    result={"records":records,"original_band_count":len(raw),
            "source_proven_annotation_count":len(proven),
            "remaining_structural_review_count":len(raw)-len(proven),
            "native_geometry_changed":False,"acceptance_gate_changed":False}
    if panels:
        result["source_screen_panels"]=panels
        owners={i for p in panels for i in p["native_path_ids"]}
        for record in records:
            matched=sorted(owners.intersection(record["native_path_ids"]))
            if matched:
                record["screen_rail_path_ids"]=matched
                record["remaining_mixed_owner_path_ids"]=sorted(set(record["native_path_ids"])-owners)
    return result
