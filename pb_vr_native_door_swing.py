"""Native quarter-arc door handing for local review drafts, not commercial authority."""
import math

def native_quarter_arcs(drawings, origin, m_per_pt):
    out=[]
    lines=[]
    for d in drawings:
        for item in d.get("items",()):
            if item[0]=="l":
                lines.append(tuple((float(p.x),float(p.y)) for p in item[1:]))
    for index,d in enumerate(drawings):
        if len(d.get("items",()))!=1 or d.get("fill") is not None:
            continue
        item=d["items"][0]
        if item[0]!="c" or len(item)!=5: continue
        a,b,c,e=[(float(p.x),float(p.y)) for p in item[1:]]
        # Center = intersection of the radial normals to endpoint tangents.
        t=(b[0]-a[0],b[1]-a[1]);u=(c[0]-e[0],c[1]-e[1])
        n=(-t[1],t[0]);v=(-u[1],u[0])
        cross=lambda x,y:x[0]*y[1]-x[1]*y[0]
        det=cross(n,v)
        if abs(det)<1e-8:continue
        dxy=(e[0]-a[0],e[1]-a[1])
        k=cross(dxy,v)/det
        h=(a[0]+k*n[0],a[1]+k*n[1])
        ra,re=math.dist(h,a),math.dist(h,e);r=(ra+re)/2
        if not .45<=r*m_per_pt<=1.5 or abs(ra-re)>max(.12,r*.008):continue
        av=(a[0]-h[0],a[1]-h[1]);ev=(e[0]-h[0],e[1]-h[1])
        theta=math.acos(max(-1,min(1,(av[0]*ev[0]+av[1]*ev[1])/(ra*re))))
        if not math.radians(40)<=theta<=math.radians(91):continue
        handle=4/3*math.tan(theta/4)*r
        if any(abs(math.dist(i,j)-handle)>max(.12,r*.025) for i,j in ((a,b),(c,e))):continue
        if sum((b[i]-a[i])*(e[i]-a[i]) for i in (0,1))<=0:continue
        if sum((c[i]-e[i])*(a[i]-e[i]) for i in (0,1))<=0:continue
        # A partial swing needs its independently painted leaf, not just
        # a piece of a decorative circle.
        if theta<math.radians(85):
            tol=max(.12,r*.015)
            if not any((math.dist(x,h)<tol and min(math.dist(y,a),math.dist(y,e))<tol) or
                       (math.dist(y,h)<tol and min(math.dist(x,a),math.dist(x,e))<tol) for x,y in lines):continue
        conv=lambda p:tuple((p[i]-origin[i])*m_per_pt for i in (0,1))
        out.append((index,conv(h),conv(a),conv(e),r*m_per_pt))
    return tuple(out)

def apply_source_door_swings(walls,arcs):
    """A unique locally matching arc supplies leaf width, hinge and swing side.
    Never use a host length or a nearby dimension string as leaf width."""
    matches=[]
    for w in walls:
        a,b=w["start"],w["end"]
        l=math.dist(a,b)
        if l<.05:continue
        ux,uz=(b[0]-a[0])/l,(b[1]-a[1])/l
        def xy(q):return ((q[0]-a[0])*ux+(q[1]-a[1])*uz,-(q[0]-a[0])*uz+(q[1]-a[1])*ux)
        for o in w.get("openings",()):
            if o["openingKind"]!="door" or o.get("doorMechanism") not in ("swing",None):continue
            options=[]
            # Imported candidate without a declared swing must not become one
            # merely because its local renderer has a hinged-door default.
            o["doorSwingUnverified"]=True
            if o.get("doorMechanism")!="swing":continue
            off,width=o["offsetM"],o["widthM"]
            for idx,h,p,q,r in arcs:
                if abs(r-width)>.17 or r>width+.001:continue
                hx,hy=xy(h)
                if abs(hy)>.15:continue
                for closed,opened in ((p,q),(q,p)):
                    cx,cy=xy(closed);ox,oy=xy(opened)
                    if abs(cy-hy)>.015 or abs(oy-hy)<r*.60:continue
                    end="start" if cx>hx else "end"
                    expected=off if end=="start" else off+width
                    if abs(hx-expected)>.16 or abs((hx+cx)/2-(off+width/2))>.15:continue
                    side="left" if oy>hy else "right"
                    options.append((idx,end,side,round(r,3)))
            if len(options)==1:matches.append((o,options[0]))
    counts={}
    for _,opt in matches:counts[opt[0]]=counts.get(opt[0],0)+1
    verified=[]
    for o,(idx,end,side,r) in matches:
        if counts[idx]!=1:continue
        o.update(doorHingeEnd=end,doorSwingSide=side,doorLeafWidthM=r,doorSwingUnverified=False)
        verified.append((o["openingId"],idx,end,side,r))
    return verified
