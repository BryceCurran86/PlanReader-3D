"""Source-owned wheel-stop outlines, not a generic small-object filter."""
from collections import defaultdict
import math
from shapely.geometry import box, LineString
from shapely.strtree import STRtree
from pb_source_site_element_witness import legend_definitions, _rows, _legend_block_ids, _has

def wheel_stop_outline_paths(drawings, words):
    definitions = legend_definitions(words)
    codes = {code for code, defs in definitions.items()
             if any(_has(d, ("WHEEL STOP", "WHEELSTOP")) for d in defs)
             and all(_has(d, ("WHEEL STOP", "WHEELSTOP")) or
                     all(t == code for t in d.split()) for d in defs)}
    legend = _legend_block_ids(words)
    labels = [box(x,y,X,Y) for x,y,X,Y,text,key in _rows(words)
              if text in codes and key[0] not in legend]
    if not labels:
        return frozenset()
    segments=[]
    for i,r in enumerate(drawings):
        if r.get("fill") is not None or tuple(r.get("color") or ()) != (0.,0.,0.):
            continue
        if r.get("layer") and "wall" in str(r["layer"]).lower():
            continue
        items=r.get("items") or ()
        if len(items)!=1 or items[0][0]!="l": continue
        a,b=(tuple(float(v) for v in p) for p in items[0][1:3])
        if math.dist(a,b)>.1: segments.append((i,a,b,LineString((a,b))))
    if not segments: return frozenset()
    tree=STRtree([s[3] for s in segments])
    proved=set()
    for label in labels:
        local=[segments[int(i)] for i in tree.query(label.buffer(120),predicate="intersects")]
        candidates={}
        for axis in (0,1):
            cross=1-axis
            long=[]
            for i,a,b,line in local:
                lo,hi=sorted((a[axis],b[axis]))
                if abs(a[cross]-b[cross])<.05 and 25<=hi-lo<=120:
                    long.append((i,(a[cross]+b[cross])/2,lo,hi))
            for i,t,lo,hi in long:
                for j,u,low,high in long:
                    width=u-t
                    if not 2<=width<=14 or (hi-lo)/width<5: continue
                    if abs(lo-low)>width*.5 or abs(hi-high)>width*.5: continue
                    l,h=min(lo,low),max(hi,high)
                    rect=box(l,t,h,u) if axis==0 else box(t,l,u,h)
                    if rect.distance(label)>width*2.5: continue
                    center=label.centroid.coords[0][axis]
                    if not l+(h-l)*.2<=center<=h-(h-l)*.2: continue
                    # Exact transverse cap and two opposed bevels at a native end.
                    cap_proofs=[]
                    for end,sgn in ((l,1),(h,-1)):
                        caps=[]; left=[]; right=[]
                        for k,a,b,line in local:
                            if not rect.buffer(.06).covers(line): continue
                            if abs(a[axis]-end)<.06 and abs(b[axis]-end)<.06 and abs(min(a[cross],b[cross])-t)<.06 and abs(max(a[cross],b[cross])-u)<.06:
                                caps.append(k)
                            for p,q in ((a,b),(b,a)):
                                if abs(p[axis]-end)>.06 or not .15*width<=sgn*(q[axis]-end)<=.6*width: continue
                                if abs(p[cross]-t)<.06 and .1*width<=q[cross]-t<=.45*width: left.append((k,q[axis],q[cross]))
                                if abs(p[cross]-u)<.06 and .1*width<=u-q[cross]<=.45*width: right.append((k,q[axis],q[cross]))
                        if caps:
                            for a,station,v in left:
                                for b,other,w in right:
                                    if abs(station-other)>.06: continue
                                    ties=[k for k,p,q,line in local if abs(p[axis]-station)<.06 and abs(q[axis]-station)<.06 and abs(min(p[cross],q[cross])-v)<.06 and abs(max(p[cross],q[cross])-w)<.06]
                                    if ties: cap_proofs.append(set(caps)|{a,b}|set(ties))
                    if not cap_proofs: continue
                    # Own only the proved perimeter/return strokes, not an
                    # arbitrary coincident line somewhere inside the box.
                    owners=set().union(*cap_proofs)
                    for k,a,b,line in local:
                        if not rect.buffer(.06).covers(line): continue
                        start,finish=sorted((a[axis],b[axis]))
                        cross_low,cross_high=sorted((a[cross],b[cross]))
                        if (cross_high-cross_low<.06
                                and min(abs(cross_low-t),abs(cross_low-u))<.06
                                and finish-start>=.8*(h-l)):
                            owners.add(k)
                        elif (finish-start<.06 and abs(cross_low-t)<.06
                              and abs(cross_high-u)<.06
                              and min(abs(start-l),abs(start-h))<.06):
                            owners.add(k)
                        elif (cross_high-cross_low<.06 and finish-start>=.8*(h-l)
                              and t+.1*width<=cross_low<=u-.1*width
                              and any(any(math.dist(p,q)<.06 for p in (a,b)
                                          for q in (v,w)) for n,v,w,_ in local
                                      if n in owners and abs(v[axis]-w[axis])>.06
                                      and abs(v[cross]-w[cross])>.06)):
                            owners.add(k)
                    # Refuse nearby competing labels/overlapping distinct shapes.
                    if any(other is not label and rect.distance(other)<=width*2.5 for other in labels): continue
                    candidates.setdefault(tuple(round(v,2) for v in rect.bounds),set()).update(owners)
        # Prefer no ambiguous geometry; nested bevel rectangle cannot match the
        # outer cap proof, so only its enclosing outline is selected.
        if len(candidates)==1: proved.update(next(iter(candidates.values())))
    return frozenset(proved)

def blank_wheel_stop_outline_paths(drawings, words):
    ids=wheel_stop_outline_paths(drawings,words)
    blank={"layer":"","fill":None,"color":None,"items":()}
    return tuple(blank if i in ids else r for i,r in enumerate(drawings)),ids
