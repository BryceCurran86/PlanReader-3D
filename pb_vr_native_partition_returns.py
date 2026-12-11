"""Conservative recovery of source-drawn short partition returns for VR.
Only explicitly layered dark wall polygons, corroborated by two independent
wall ends, are eligible. Never invent a closure from endpoint proximity alone.
This does not grant commercial measurement authority.
"""
from __future__ import annotations

import math
from dataclasses import replace
from shapely.geometry import LineString, Polygon, box
from shapely.ops import unary_union


def recover_native_partition_returns(walls, drawings, to_m, m_per_pt, openings, *, bounds_pt, canonical_path_ids):
    from pb_layered_wall_doorway_room_ring_shadow import is_explicit_wall_layer_name
    if not math.isfinite(m_per_pt) or m_per_pt <= 0 or len(walls) > 1000:
        return tuple(walls)
    eligible = [w for w in walls if w.role == "internal" and w.native_path_ids and w.length_m >= .35]
    if len(eligible) < 2:
        return tuple(walls)
    solids = [(w, LineString([w.start_m, w.end_m]).buffer(w.thickness_m / 2, cap_style=2)) for w in walls if w.length_m > .02]
    union = unary_union([p for _, p in solids])
    out = []
    for pid in sorted(canonical_path_ids):
        if type(pid) is not int or not 0 <= pid < len(drawings):
            continue
        drawing = drawings[pid]
        layer = str(drawing.get("layer") or "")
        if not is_explicit_wall_layer_name(layer) or "internal" not in layer.lower():
            continue
        fill = drawing.get("fill")
        if not fill or len(fill) < 3 or max(fill) > .12:
            continue
        rect = drawing.get("rect")
        if rect is None:
            continue
        x0, y0, x1, y1 = map(float, rect)
        if x0 < bounds_pt[0] or y0 < bounds_pt[1] or x1 > bounds_pt[2] or y1 > bounds_pt[3]:
            continue
        w, h = (x1-x0)*m_per_pt, (y1-y0)*m_per_pt
        long, thick = max(w,h), min(w,h)
        if not (.05 <= thick <= .16 and .12 <= long <= .45 and 1.5 <= long/thick <= 3.8):
            continue
        # Native closed line loop, not bbox of a stroke, arc or disconnected drawing.
        pts = []
        for item in drawing.get("items", ()):
            if item[0] != "l":
                pts = []
                break
            a, b = tuple(item[1]), tuple(item[2])
            if pts and math.dist(pts[-1], a) > .02:
                pts = []
                break
            if not pts:
                pts.append(a)
            pts.append(b)
        if len(pts) < 4 or math.dist(pts[0],pts[-1]) > .02:
            continue
        poly = Polygon([to_m(*p) for p in pts])
        if not poly.is_valid or poly.area < long*thick*.68:
            continue
        if poly.difference(union).area < .30*poly.area:
            continue
        horizontal = w >= h
        a,b = (to_m(x0,(y0+y1)/2),to_m(x1,(y0+y1)/2)) if horizontal else (to_m((x0+x1)/2,y0),to_m((x0+x1)/2,y1))
        axis = 0 if horizontal else 1
        # An endpoint must be embedded in a different, perpendicular wall's
        # physical band. Require near an actual wall end, not arbitrary crossing.
        def witnesses(p):
            hits = []
            for host in eligible:
                if abs(host.end_m[axis]-host.start_m[axis]) > .035*host.length_m:
                    continue
                if min(math.dist(p,host.start_m),math.dist(p,host.end_m)) <= max(.075,host.thickness_m/2+.025):
                    hits.append(host)
            return hits
        left,right = witnesses(a),witnesses(b)
        if len(left)!=1 or len(right)!=1 or left[0].wall_id==right[0].wall_id:
            continue
        # Both perpendicular hosts must have different native lineage.
        if set(left[0].native_path_ids)&set(right[0].native_path_ids):
            continue
        # Protect every registered opening, including topology-only marks.
        blocked = False
        for o in openings:
            if not math.isfinite(o.width_m) or o.width_m <= 0:
                continue
            x,y = o.center_m
            half = o.width_m/2
            aperture = box(x-half,y-.10,x+half,y+.10) if o.horizontal else box(x-.10,y-half,x+.10,y+half)
            if poly.intersection(aperture).area > .0005:
                blocked = True
                break
        if blocked:
            continue
        # Use the native band midpoint line, inset at each host centre so the
        # new return overlaps solid host faces rather than extending beyond.
        ax = list(a);bx = list(b)
        ax[axis] += thick/2;bx[axis] -= thick/2
        # Keep exact native length whenever shortening would erase the return.
        if math.dist(ax,bx)<.08:
            ax,bx=list(a),list(b)
        candidate=replace(left[0],wall_id=f"native-short-return-{pid}",start_m=tuple(round(v,4) for v in ax),end_m=tuple(round(v,4) for v in bx),thickness_m=round(thick,4),native_path_ids=(pid,),layer_name=layer,thickness_authority="")
        out.append(candidate)
        union=unary_union([union,poly])
        if len(out)>=32:
            break
    return tuple(walls)+tuple(out)

def recover_native_wall_end_contacts(walls, drawings, traced_walls, to_m, openings):
    """Extend a native wall end only over independently recorded solid wall ink.

    Same-page canonical geometry is the admission authority. Native path
    polygons must be opaque black explicit wall-layer fills; topology-only
    closure strokes and inferred bands cannot supply missing physical ink.
    No new wall, opening, or measurement authority is manufactured.
    """
    from shapely.geometry import Point
    from shapely.strtree import STRtree
    from pb_layered_wall_doorway_room_ring_shadow import (
        is_explicit_wall_layer_name, _polygon_of_closed_line_path, _rect_of_item,
        _is_black,
    )
    walls = tuple(walls)
    if not walls or len(walls) > 1000:
        return walls
    native_ids = {pid for row in traced_walls for pid in row.get("native_path_indices", ())
                  if type(pid) is int and 0 <= pid < len(drawings)}
    evidence = []
    for pid in sorted(native_ids):
        row = drawings[pid]
        if not is_explicit_wall_layer_name(str(row.get("layer") or "")) or not _is_black(row.get("fill")):
            continue
        try:
            opacity = float(row.get("fill_opacity", 1))
        except (TypeError, ValueError):
            continue
        if not math.isfinite(opacity) or opacity < .995:
            continue
        items = row.get("items", ())
        polys = [box(*r) for it in items if (r := _rect_of_item(it)) is not None]
        if not polys:
            poly = _polygon_of_closed_line_path(items)
            if poly is not None:
                polys = [poly]
        for poly in polys:
            if poly.is_empty or not poly.is_valid or poly.interiors:
                continue
            metric = Polygon([to_m(*p) for p in poly.exterior.coords])
            if metric.is_valid and metric.area > 1e-7:
                evidence.append((pid, metric))
    if not evidence:
        return walls
    shapes = [p for _, p in evidence]
    tree = STRtree(shapes)
    bodies = [LineString([w.start_m, w.end_m]).buffer(w.thickness_m/2, cap_style=2)
              for w in walls]
    apertures = []
    for op in openings:
        if not math.isfinite(op.width_m) or op.width_m <= 0:
            continue
        x,y = op.center_m
        half = op.width_m/2
        apertures.append(box(x-half,y-.15,x+half,y+.15) if op.horizontal
                         else box(x-.15,y-half,x+.15,y+half))
    out = []
    for i,w in enumerate(walls):
        if w.role != "internal" or not set(w.native_path_ids)&native_ids or w.length_m < .20:
            out.append(w)
            continue
        ends = [w.start_m,w.end_m]
        for k in (0,1):
            p,q = ends[k],ends[1-k]
            length = math.dist(p,q)
            if length < .20:
                continue
            u = ((p[0]-q[0])/length,(p[1]-q[1])/length)
            if min(abs(u[0]),abs(u[1])) > .01:
                continue
            probe = LineString([p,(p[0]+.12*u[0],p[1]+.12*u[1])])
            hits = []
            for j,host in enumerate(walls):
                if i==j or host.length_m < .20 or host.role not in ("internal","exterior","party_wall"):
                    continue
                if bodies[j].distance(Point(p)) <= .001:
                    continue
                v = ((host.end_m[0]-host.start_m[0])/host.length_m,
                     (host.end_m[1]-host.start_m[1])/host.length_m)
                if abs(u[0]*v[0]+u[1]*v[1]) > .02:
                    continue
                crossing = probe.intersection(bodies[j])
                if crossing.geom_type != "LineString" or crossing.length < .002:
                    continue
                d = min(probe.project(Point(pt)) for pt in crossing.coords)
                if .003 <= d <= .115:
                    hits.append((d,j))
            if len(hits) != 1:
                continue
            distance,j = hits[0]
            new = (round(p[0]+(distance+.002)*u[0],4),round(p[1]+(distance+.002)*u[1],4))
            addition = LineString([p,new]).buffer(w.thickness_m/2,cap_style=2)
            if addition.area < 1e-7 or any(addition.intersection(a).area > .00005 for a in apertures):
                continue
            near = [int(idx) for idx in tree.query(addition,predicate="intersects")]
            if not near:
                continue
            supported = unary_union([shapes[n] for n in near])
            # Require actual ink across the added wall width, not a nearby
            # thin dimension stroke or simply the presence of a host.
            if addition.difference(supported.buffer(.0005)).area > .005*addition.area:
                continue
            if not any(evidence[n][0] in w.native_path_ids and shapes[n].distance(Point(p)) <= .002
                       for n in near):
                continue
            ends[k]=new
        out.append(replace(w,start_m=ends[0],end_m=ends[1]) if tuple(ends)!=(w.start_m,w.end_m) else w)
    return tuple(out)
