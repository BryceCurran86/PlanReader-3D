
"""Source-native dimension spans with filled CAD terminators.

No expected metric or room size is used to select a span. The numeric reading
must come from the caller's authenticated source glyph/word inventory.
"""
from __future__ import annotations
import math
from collections import defaultdict
from shapely.geometry import Polygon, Point
from shapely.ops import unary_union
from pb_source_same_page_figured_scale_shadow import OrthogonalFiguredSpanWitness


def recover_filled_dimension_spans(drawings, readings, *, source_sha256,
                                   page_number, viewport_id):
    # A rail is a native straight stroke; a perpendicular crossing and actual
    # opaque filled ink must independently identify each end.
    rails = {"x": [], "y": []}
    fills = []
    for i, d in enumerate(drawings):
        if d.get("type") in ("f", "fs") and tuple(d.get("fill") or ()) == (0.,0.,0.) and d.get("fill_opacity", 1) == 1:
            r = d.get("rect")
            if r is not None and 0 < r.width <= 4 and 0 < r.height <= 4:
                items = d.get("items", ())
                if len(items) >= 3 and all(it[0] == "l" for it in items):
                    poly = Polygon([tuple(it[1]) for it in items])
                    if poly.is_valid and poly.area > 0:
                        fills.append((i, poly))
        if d.get("type") not in ("s","fs") or tuple(d.get("color") or ()) != (0.,0.,0.) or d.get("stroke_opacity",1) != 1:
            continue
        if not isinstance(d.get("width"), (int,float)) or not 0 < d["width"] <= 1:
            continue
        for it in d.get("items", ()):
            if it[0] != "l":
                continue
            x,y = it[1]; X,Y = it[2]
            if abs(y-Y) < .01 and abs(x-X)>1:
                rails["x"].append((i,(y+Y)/2,min(x,X),max(x,X)))
            elif abs(x-X)<.01 and abs(y-Y)>1:
                rails["y"].append((i,(x+X)/2,min(y,Y),max(y,Y)))
    # Spatial index keeps filled marker lookups bounded.
    bins=defaultdict(list)
    for i, poly in fills:
        x0,y0,x1,y1=poly.bounds
        for x in range(math.floor(x0/4),math.floor(x1/4)+1):
            for y in range(math.floor(y0/4),math.floor(y1/4)+1):
                bins[x,y].append((i,poly))
    def marker(x,y):
        q=Point(x,y)
        nearby=[(i,p) for i,p in bins[math.floor(x/4),math.floor(y/4)] if p.distance(q)<=.03]
        if len(nearby)<2:
            return ()
        ink=unary_union([p for _,p in nearby])
        # A filled centre, not a nearby decorative glyph.
        if ink.intersection(q.buffer(.35)).area < .8*q.buffer(.35).area:
            return ()
        return tuple(i for i,_ in nearby)
    result=[]
    for axis, mm, box, glyph_ids in readings:
        if axis not in rails or not math.isfinite(mm) or mm<=0:
            continue
        x0,y0,x1,y1=box
        lo,hi,across0,across1=(x0,x1,y0,y1) if axis=="x" else (y0,y1,x0,x1)
        mid=(lo+hi)/2
        h=across1-across0
        other="y" if axis=="x" else "x"
        candidates={}
        for ri, at, a,b in rails[axis]:
            if not a<=mid<=b or min(abs(at-across0),abs(at-across1))>h or across0<=at<=across1:
                continue
            if b-a < hi-lo:
                continue
            ends=[]
            for end in (a,b):
                options={}
                for ci, cross, c,d in rails[other]:
                    if ci==ri or abs(cross-end)>4 or not c+.1<at<d-.1 or d-c<2*h:
                        continue
                    if (end==a and cross>a+.05) or (end==b and cross<b-.05):
                        continue
                    xy=(cross,at) if axis=="x" else (at,cross)
                    ids=marker(*xy)
                    if ids:
                        options.setdefault(round(cross,3),set()).update((ci,*ids))
                ends.append(options)
            if len(ends[0])!=1 or len(ends[1])!=1:
                continue
            start,stop=next(iter(ends[0])),next(iter(ends[1]))
            if not start<=lo<hi<=stop or abs((start+stop)/2-mid)>max(1.,h*.3):
                continue
            ids=set(glyph_ids)|{ri}|ends[0][start]|ends[1][stop]
            key=(round(at,3),start,stop)
            candidates.setdefault(key,set()).update(ids)
        if len(candidates)!=1:
            continue
        (at,a,b),ids=next(iter(candidates.items()))
        bbox=(min(a,x0),min(at,y0),max(b,x1),max(at,y1)) if axis=="x" else (min(at,x0),min(a,y0),max(at,x1),max(b,y1))
        result.append(OrthogonalFiguredSpanWitness(
            "filled-span:"+":".join(map(str,sorted(glyph_ids))),source_sha256,
            page_number,viewport_id,axis,float(mm),b-a,tuple(sorted(ids)),bbox))
    return tuple(result)
