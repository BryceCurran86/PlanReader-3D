"""Conservative graphical site-plan review extractor, not cadastral authority.
Native vector paths only. Uses distinct dimension witnesses on every edge and
a unique rigid match to an existing metric dwelling outline. No named controls
or numbered traverse required. Unsupported drawings abstain.
"""
from __future__ import annotations
import hashlib
import math
import re
from pb_vr_site_boundary import BoundaryLeg, reconstruct_site_boundary
from pb_vr_site_registration import SiteControl, register_dwelling

_DIM = re.compile(r"^(\d{1,6}(?:\.\d{1,4})?)\s*(mm|m)?$",re.I)
def _point(p):
    return (float(p.x),float(p.y))

def _rings(page):
    out=[]
    segments=[]
    for path in page.get_drawings():
        if path.get("type") not in ("s","fs") or path.get("color") is None:
            continue
        for item in path["items"]:
            if item[0]=="l":
                a,b=map(_point,item[1:3])
                if math.dist(a,b)>=2:segments.append((a,b))
        pts=[]
        for item in path["items"]:
            if item[0]=="re" and len(path["items"])==1:
                r=item[1]
                pts=[(r.x0,r.y0),(r.x1,r.y0),(r.x1,r.y1),(r.x0,r.y1)]
                break
            # A closed four-corner outline can arrive as one quad item.
            if item[0]=="qu" and len(path["items"])==1:
                q=item[1]
                pts=[_point(q.ul),_point(q.ur),_point(q.lr),_point(q.ll)]
                break
            if item[0]!="l":
                pts=[];break
            a,b=map(_point,item[1:3])
            if not pts:pts=[a,b]
            elif math.dist(pts[-1],a)<.2:pts.append(b)
            else:pts=[];break
        if len(pts)>2 and math.dist(pts[0],pts[-1])<.2:pts.pop()
        elif not path.get("closePath") and not (len(path["items"])==1 and path["items"][0][0] in ("re","qu")):continue
        if not 3<=len(pts)<=40 or min(math.dist(a,b) for a,b in zip(pts,pts[1:]+pts[:1]))<2:continue
        if abs(_area(pts))<100:continue
        if not any(len(old)==len(pts) and all(any(math.dist(a,b)<.2 for b in old) for a in pts) for old in out):out.append(pts)
        if len(out)>200:raise ValueError("site_graphical_candidate_cap")
    # Recover independently drawn edge segments only when they form closed
    # degree-two components. Branches and open gaps are not invented.
    if len(segments)<=6000:
        graph={}
        for a,b in segments:
            u,v=(tuple(round(x,1) for x in p) for p in (a,b))
            if u==v:continue
            graph.setdefault(u,set()).add(v);graph.setdefault(v,set()).add(u)
        visited=set()
        for root in graph:
            if root in visited:continue
            component=set();todo=[root]
            while todo:
                p=todo.pop()
                if p in component:continue
                component.add(p);todo.extend(graph[p]-component)
            visited.update(component)
            if not 3<=len(component)<=40 or any(len(graph[p])!=2 for p in component):continue
            ring=[root];last=None;cur=root
            while True:
                nxt=min(graph[cur]-({last} if last is not None else set()))
                if nxt==root:break
                ring.append(nxt);last,cur=cur,nxt
            if len(ring)!=len(component) or abs(_area(ring))<100:continue
            if not any(len(old)==len(ring) and all(any(math.dist(a,b)<.2 for b in old) for a in ring) for old in out):out.append(ring)
            if len(out)>200:raise ValueError("site_graphical_candidate_cap")
    return out

def _area(p):
    return sum(a[0]*b[1]-b[0]*a[1] for a,b in zip(p,p[1:]+p[:1]))/2

def _inside(p,ring):
    x,y=p;inside=False
    for a,b in zip(ring,ring[1:]+ring[:1]):
        if (a[1]>y)!=(b[1]>y) and x<(b[0]-a[0])*(y-a[1])/(b[1]-a[1])+a[0]:inside=not inside
    return inside

def _dimensions(page):
    result=[]
    for i,w in enumerate(page.get_text("words")):
        token=w[4]
        m=_DIM.fullmatch(token)
        if not m:continue
        value=float(m[1]);unit=m[2]
        # Explicit units or conventional integer millimetres / decimal metres.
        if unit and unit.lower()=="mm" or not unit and "." not in m[1] and value>=1000:value/=1000
        elif not unit and "." not in m[1]:continue
        if 1<=value<=1000:result.append((i,((w[0]+w[2])/2,(w[1]+w[3])/2),value,token))
    return result

def _metric_boundary(ring,dims):
    edges=list(zip(ring,ring[1:]+ring[:1]));choices=[]
    for a,b in edges:
        dx,dy=b[0]-a[0],b[1]-a[1];length=math.hypot(dx,dy)
        matches=[]
        for i,(x,y),v,label in dims:
            t=((x-a[0])*dx+(y-a[1])*dy)/length**2
            dist=abs(dx*(y-a[1])-dy*(x-a[0]))/length
            if .12<=t<=.88 and dist<=min(35,length*.18):matches.append((i,v/length,label))
        if not matches:return None
        choices.append(matches)
    candidates=[]
    for _,scale,_ in choices[0]:
        selected=[]
        for opts in choices:
            fit=[r for r in opts if abs(r[1]/scale-1)<=.008]
            if len(fit)!=1:break
            selected.append(fit[0])
        if len(selected)==len(edges) and len({r[0] for r in selected})==len(edges):
            candidates.append(selected)
    if len(candidates)!=1:return None
    selected=candidates[0];scale=sum(r[1] for r in selected)/len(selected)
    return scale,[r[2] for r in selected]

def extract_graphical_site_pdf(pdf_bytes:bytes,*,expected_sha256:str,dwelling_outline_xz:list,site_page:int|None=None)->dict:
    """Use an existing metric dwelling perimeter in the model coordinate frame.
    Matches cyclic vertices of a contained native outline; rejects symmetry
    and repeated alternatives rather than arbitrarily choosing a rotation.
    """
    import fitz
    sha=hashlib.sha256(pdf_bytes).hexdigest()
    if sha!=expected_sha256.lower():raise ValueError("site_boundary_source_sha_mismatch")
    target=[tuple(p) for p in dwelling_outline_xz]
    if not 3<=len(target)<=40 or any(len(p)!=2 or not all(math.isfinite(x) for x in p) for p in target):raise ValueError("invalid_dwelling_outline")
    found=[]
    with fitz.open(stream=pdf_bytes,filetype="pdf") as doc:
        pages=range(len(doc)) if site_page is None else (site_page,)
        for i in pages:
            if not 0<=i<len(doc):raise ValueError("site_page_invalid")
            page=doc[i]
            if not re.search(r"\b(?:site plan|site layout|survey plan)\b",page.get_text(),re.I):continue
            rings=_rings(page);dims=_dimensions(page)
            for boundary in rings:
                metric=_metric_boundary(boundary,dims)
                if not metric:continue
                scale,labels=metric
                for house in rings:
                    if house is boundary or len(house)!=len(target) or not all(_inside(p,boundary) for p in house):continue
                    metric_house=[(x*scale,z*scale) for x,z in house]
                    for seq in (metric_house,metric_house[::-1]):
                        for k in range(len(seq)):
                            ordered=seq[k:]+seq[:k]
                            try:fit=register_dwelling(tuple(SiteControl(str(j),p,q) for j,(p,q) in enumerate(zip(ordered,target))),tolerance_m=.05)
                            except ValueError:continue
                            theta=math.radians(fit["north_rotation_deg"]);co,si=math.cos(theta),math.sin(theta);tx,tz=fit["origin_xz"]
                            vertices=[(co*x*scale-si*z*scale+tx,si*x*scale+co*z*scale+tz) for x,z in boundary]
                            legs=tuple(BoundaryLeg(math.dist(a,b),math.degrees(math.atan2(b[0]-a[0],a[1]-b[1]))%360) for a,b in zip(vertices,vertices[1:]+vertices[:1]))
                            try:result=reconstruct_site_boundary(legs,origin_xz=vertices[0])
                            except ValueError:continue
                            found.append({**result,"sourceSha256":sha,"pageIndex":i,"method":"graphical_native_dimensioned_polygon","registration":"matched_dwelling_outline_review","registrationEvidence":fit,"edgeLabels":labels,"status":"review_only"})
                            if len(found)>1:raise ValueError("site_graphical_registration_ambiguous")
    if len(found)!=1:raise ValueError("site_graphical_no_unique_candidate")
    return found[0]


def dwelling_outline_from_review_scene(manifest:dict)->list:
    """Recover a single closed footprint from existing metric wall faces.
    No convex hull or buffered envelope: incomplete or multilevel models abstain.
    """
    from shapely.geometry import LineString
    from shapely.ops import polygonize, unary_union
    walls=[o for o in manifest["objects"] if o["objectType"]=="wall" and o["geometry"]]
    if not 3<=len(walls)<=2000 or len({o["levelId"] for o in walls})!=1:
        raise ValueError("site_dwelling_level_or_wall_scope_unresolved")
    lines=[LineString((o["geometry"]["start"],o["geometry"]["end"])) for o in walls]
    faces=list(polygonize(unary_union(lines)))
    if not faces:raise ValueError("site_dwelling_outline_open")
    footprint=unary_union(faces)
    if footprint.geom_type!="Polygon" or footprint.interiors or not footprint.is_valid:
        raise ValueError("site_dwelling_outline_ambiguous")
    p=list(footprint.simplify(0.001,preserve_topology=True).exterior.coords)[:-1]
    if not 3<=len(p)<=40:raise ValueError("site_dwelling_outline_complex")
    return p
