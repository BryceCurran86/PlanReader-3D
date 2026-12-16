"""Correct a dimension-rail detour at a source-proved nested shopfront door.

Diagnostic outline only. Original wall paths, column geometry and the native
exterior veto remain untouched. Never generalise from a rectangular bulge alone.
"""
from shapely.geometry import Polygon, box, Point


def review_nested_entrance_rail(page, report):
    from pb_shared_native_vector_inventory import shared_native_drawings
    points = report.get("review_only_polygon_pdf_pts")
    assemblies = report.get("framed_shopfront_assemblies", ())
    if not points or not assemblies:
        return None
    original = Polygon(points)
    if not original.is_valid or original.is_empty or original.interiors:
        return None
    rows = shared_native_drawings(page)
    polygon = original
    receipts = []
    tol = .35
    for assembly in assemblies:
        along = 1 if assembly.get("axis") == "v" else 0 if assembly.get("axis") == "h" else None
        if along is None:
            continue
        normal = 1-along
        for bay in assembly.get("bays", ()):
            bounds = bay.get("entrance_bounds_pdf_pts")
            ids = bay.get("entrance_path_ids", ())
            if not bounds or not bay.get("entrance_label") or not ids:
                continue
            if any(type(i) is not int or not 0<=i<len(rows) for i in ids):
                continue
            lo,hi = bounds[along],bounds[along+2]
            if hi<=lo:
                continue
            # Source-native straight, dark, unfilled line segments only.
            def segment(i):
                r=rows[i]; items=r.get("items") or ()
                col=r.get("color")
                if r.get("fill") is not None or r.get("layer") or len(items)!=1 or items[0][0]!="l" or not col or max(col)>.1:
                    return None
                return tuple(items[0][1]),tuple(items[0][2])
            for sign in (1,-1):
                plane=bounds[normal+2 if sign==1 else normal]
                # The source frame must span both original jamb stations.
                faces=[]
                for i in ids:
                    s=segment(i)
                    if not s: continue
                    a,b=s
                    if (abs(a[normal]-plane)<=tol and abs(b[normal]-plane)<=tol
                            and abs(min(a[along],b[along])-lo)<=tol
                            and abs(max(a[along],b[along])-hi)<=tol):
                        faces.append((i,(a[normal]+b[normal])/2))
                if not faces or max(x[1] for x in faces)-min(x[1] for x in faces)>.05:
                    continue
                plane=faces[0][1]
                # Locate the exact protruding outline span at these jambs.
                ring=list(polygon.exterior.coords)
                candidates=[]
                for a,b in zip(ring,ring[1:]):
                    if (abs(a[normal]-b[normal])>.01
                            or abs(min(a[along],b[along])-lo)>tol
                            or abs(max(a[along],b[along])-hi)>tol):
                        continue
                    offset=sign*(a[normal]-plane)
                    if 1<offset<40:
                        candidates.append((a,b,offset))
                if len(candidates)!=1:
                    continue
                a,b,offset=candidates[0]; rail=a[normal]
                low,high=sorted((a[along],b[along]))
                rail_ids=[]; ticks={0:[],1:[]}
                for i,r in enumerate(rows):
                    rr=r.get("rect")
                    if rr is None or rr[normal]>max(rail,plane)+tol or rr[normal+2]<min(rail,plane)-tol or rr[along]>hi+offset+tol or rr[along+2]<lo-offset-tol:
                        continue
                    s=segment(i)
                    if not s:continue
                    u,v=s
                    if (abs(u[normal]-rail)<=tol and abs(v[normal]-rail)<=tol
                            and abs(min(u[along],v[along])-low)<=tol
                            and abs(max(u[along],v[along])-high)<=tol):
                        rail_ids.append(i)
                    for k,station in enumerate((low,high)):
                        for x,y in ((u,v),(v,u)):
                            if (abs(x[normal]-rail)<=tol and abs(x[along]-station)<=tol
                                    and abs(y[normal]-plane)<=tol
                                    and abs(abs(y[along]-station)-offset)<=tol):
                                ticks[k].append(i)
                if not rail_ids or not all(ticks.values()):
                    continue
                limits=[0.]*4
                limits[along],limits[along+2]=low,high
                limits[normal],limits[normal+2]=sorted((plane,rail+sign*tol))
                cut=box(*limits)
                # Reject genuine filled wall paint or any identified wall
                # layer in the removed strip, even if the rail looks valid.
                blocked=False
                for r in rows:
                    rr=r.get("rect")
                    if rr is None:continue
                    if not ((r.get("fill") is not None and max(r["fill"][:3])<.3) or "wall" in str(r.get("layer") or "").lower()):
                        continue
                    # Wall-layer strokes can be zero-area; preserve those too.
                    if box(*rr).intersection(cut.buffer(-.01)).area>.05 or ("wall" in str(r.get("layer") or "").lower() and cut.buffer(-.01).intersects(box(*rr))):
                        blocked=True;break
                if blocked:continue
                changed=polygon.difference(cut)
                if changed.geom_type!="Polygon" or not changed.is_valid or changed.is_empty or changed.interiors or changed.area>=polygon.area:
                    continue
                # The new edge must actually lie on the source entrance face.
                start,end=list(a),list(b)
                start[normal]=end[normal]=plane
                if not all(changed.boundary.distance(Point(p))<=.05 for p in (start,end)):
                    continue
                polygon=changed
                receipts.append(dict(window_label=bay["window_label"],entrance_label=bay["entrance_label"],
                    native_frame_path_ids=[i for i,_ in faces],dimension_rail_path_ids=rail_ids,
                    dimension_tick_path_ids=sorted(set(ticks[0]+ticks[1])),
                    original_rail_span_pdf_pts=[list(a),list(b)], corrected_span_pdf_pts=[start,end],
                    frame_plane_pdf_pt=plane,normal_axis=normal,
                    removed_review_area_pdf_pt2=original.area-polygon.area,
                    structural_inventory_changed=False))
                break
    if not receipts:return None
    return dict(status="CANDIDATE",polygon_pdf_pts=list(polygon.exterior.coords)[:-1],
                receipts=receipts,source_outline_unchanged=True,acceptance_gate_changed=False)
