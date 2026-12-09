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


def recover_native_partition_returns(walls, drawings, to_m, m_per_pt, openings, *, bounds_pt):
    from pb_layered_wall_doorway_room_ring_shadow import is_explicit_wall_layer_name
    if not math.isfinite(m_per_pt) or m_per_pt <= 0 or len(walls) > 1000:
        return tuple(walls)
    eligible = [w for w in walls if w.role == "internal" and w.native_path_ids and w.length_m >= .35]
    if len(eligible) < 2:
        return tuple(walls)
    solids = [(w, LineString([w.start_m, w.end_m]).buffer(w.thickness_m / 2, cap_style=2)) for w in walls if w.length_m > .02]
    union = unary_union([p for _, p in solids])
    out = []
    for pid, drawing in enumerate(drawings):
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
