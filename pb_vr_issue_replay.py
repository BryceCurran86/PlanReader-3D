"""Original-source VR issue diagnosis and candidate replay; no authority promotion.

The existing canonical user-assisted tracer is deliberately a parallel preview.
A mark is never evidence that a wall exists or should be removed. Bind the
old local coordinate frame to fresh source path witnesses before using marks.
"""
from __future__ import annotations
from collections import defaultdict
from dataclasses import asdict
import hashlib
import json
import math
import re
from pathlib import Path
from shapely.geometry import LineString, Point
from pb_vr_review_issue_store import scope_for_manifest

def digest(value):
    return hashlib.sha256(json.dumps(value,sort_keys=True,separators=(",",":"),allow_nan=False).encode()).hexdigest()

def paths_for(obj):
    ref=obj.get("source",{}).get("originalGeometryRef") or ""
    hit=re.search(r":paths\[([0-9,]+)\]$",ref)
    return tuple(sorted(map(int,hit.group(1).split(",")))) if hit else ()

def registration(manifest,extracted):
    """Only unique source-path identity and consistent metric endpoints prove translation."""
    if manifest["scope"]["sourceSha256"]!=extracted.source_sha256 or manifest["coordinateSystem"].get("renderOrigin")!=[0,0,0] or manifest["coordinateSystem"].get("sourceToModelTransform") is not None:
        raise ValueError("original frame or source mismatch")
    if extracted.scale_authority not in ("printed_text","outlined_ocr_agreed") or not math.isfinite(extracted.m_per_pt) or extracted.m_per_pt<=0:
        raise ValueError("source scale unverified")
    old,new=defaultdict(list),defaultdict(list)
    for obj in manifest["objects"]:
        if obj.get("objectType")=="wall" and obj.get("levelId")==extracted.level_id and obj.get("source",{}).get("page")==extracted.page_index+1 and obj.get("geometry") and paths_for(obj):
            old[paths_for(obj)].append(obj)
    for w in extracted.walls:
        if w.native_path_ids:new[tuple(sorted(w.native_path_ids[:16]))].append(w)
    witnesses=[]
    for key,objs in old.items():
        if len(objs)!=1 or len(new[key])!=1:continue
        a,b=objs[0]["geometry"]["start"],objs[0]["geometry"]["end"]
        w=new[key][0]
        for c,d in ((w.start_m,w.end_m),(w.end_m,w.start_m)):
            t=(c[0]-a[0],c[1]-a[1])
            if math.dist((b[0]+t[0],b[1]+t[1]),d)>.005:continue
            if math.dist(a,b)<.3:continue
            witnesses.append((key,t,(b[0]-a[0],b[1]-a[1])))
            break
    if len(witnesses)<3:raise ValueError("fewer than three unique matching native wall path witnesses")
    t=witnesses[0][1]
    if any(math.dist(t,w[1])>.005 for w in witnesses):raise ValueError("conflicting coordinate registration witnesses")
    a=witnesses[0][2]
    if not any(abs(a[0]*b[1]-a[1]*b[0])>.2*math.hypot(*a)*math.hypot(*b) for _,_,b in witnesses):raise ValueError("registration witnesses are parallel")
    return {"registrationVerified":True,"translationM":list(t),"sourceSha256":extracted.source_sha256,"pageIndex":extracted.page_index,"nativeOriginPdfPts":list(extracted.origin_pdf_pts),"metresPerPdfPoint":extracted.m_per_pt,"witnessCount":len(witnesses),"pathWitnesses":[list(k) for k,_,_ in witnesses]}

def mark_native(p,reg,frame):
    t=reg["translationM"];origin=reg["nativeOriginPdfPts"];s=reg["metresPerPdfPoint"]
    q=[origin[0]+(p[0]+t[0])/s,origin[1]+(p[1]+t[1])/s]
    if not 0<=q[0]<=frame.native_width or not 0<=q[1]<=frame.native_height:raise ValueError("mark outside source page")
    return q

def wall_lines(design,level,translation=(0,0)):
    """Opening-aware plan line segments, not quantities."""
    out=[]
    for w in design.get("geometry",{}).get("walls",[]):
        if w.get("levelId")!=level:continue
        a,b=w["start"],w["end"];length=math.dist(a,b)
        if not length:continue
        def at(t):return [a[i]+(b[i]-a[i])*t/length-translation[i] for i in range(2)]
        cursor=0.
        for op in sorted(w.get("openings",[]),key=lambda op:op["offsetM"]):
            x,y=op["offsetM"],op["offsetM"]+op["widthM"]
            if x<cursor or y>length+.005:continue
            if x>cursor:out.append([at(cursor),at(x)])
            cursor=y
        if length>cursor:out.append([at(cursor),at(length)])
    return out

def nearby(lines,point,radius):
    return [line for line in lines if LineString(line).distance(Point(point))<=radius][:100]

def opening_positions(design,level,translation=(0,0)):
    out=[]
    for w in design.get("geometry",{}).get("walls",[]):
        if w.get("levelId")!=level:continue
        a,b=w["start"],w["end"];length=math.dist(a,b)
        if length<=0:continue
        for op in w.get("openings",[]):
            u=(op["offsetM"]+op["widthM"]/2)/length
            out.append((op,[a[i]+(b[i]-a[i])*u-translation[i] for i in range(2)],w["proposalId"]))
    return out

def overlapping_openings(design,level,target):
    """Detect a separate collinear wall overlapping a hosted aperture; not deletion authority."""
    if not target:return []
    a,b=target["start"],target["end"];length=math.dist(a,b)
    if length<.05:return []
    ux,uz=(b[0]-a[0])/length,(b[1]-a[1])/length
    found=[]
    for host in design["geometry"]["walls"]:
        if host["proposalId"]==target["proposalId"] or host["levelId"]!=level:continue
        p,q=host["start"],host["end"];span=math.dist(p,q)
        if span<.05:continue
        dist=max(abs((v[0]-a[0])*uz-(v[1]-a[1])*ux) for v in (p,q))
        if dist>.06:continue
        for op in host.get("openings",[]):
            start=op["offsetM"]/span;end=(op["offsetM"]+op["widthM"])/span
            coords=[[p[i]+(q[i]-p[i])*t for i in range(2)] for t in (start,end)]
            lo,hi=sorted((v[0]-a[0])*ux+(v[1]-a[1])*uz for v in coords)
            overlap=max(0.,min(hi,length)-max(lo,0.))
            if overlap>.05:found.append({"hostId":host["proposalId"],"openingId":op["openingId"],"overlapM":round(overlap,4),"offsetM":round(dist,4)})
    return found

def diagnose(flag,before,after,extracted,reg,frame):
    f=flag;level=f["levelId"];kind=f["kind"];issue=f["issueType"];mark=f.get("mark")
    center=[f["center"][0],f["center"][2]];t=reg["translationM"]
    base={"sourceSha256":reg["sourceSha256"],"registrationVerified":True,"outcome":"needs_source_review","reason":"source evidence not yet sufficient for a verified geometry correction","commercialAuthority":False,"autoApplied":False,"before":nearby(wall_lines(before,level),center,max(1.,f["radiusM"])),"after":nearby(wall_lines(after,level,t),center,max(1.,f["radiusM"])),"evidence":[f"Original page {extracted.page_index+1}; {reg['witnessCount']} unique native path registration witnesses"],"nativeMarkPdfPts":[]}
    if not mark or level!=extracted.level_id:return base,None
    try:base["nativeMarkPdfPts"]=[mark_native([p[0],p[2]],reg,frame) for p in mark["points"]]
    except ValueError as e:base["reason"]=str(e);return base,None
    target=next((w for w in before["geometry"]["walls"] if w["proposalId"]==f.get("targetId") and w["levelId"]==level),None)
    correction=None
    overlaps=overlapping_openings(before,level,target)
    if overlaps:
        base["overlapCandidates"]=overlaps
        base["evidence"].extend([f"Separate wall overlaps {o['openingId']} on {o['hostId']} by {o['overlapM']}m; source reconciliation required" for o in overlaps[:10]])
    if kind=="wall" and issue=="extra" and target and mark["kind"]=="object-box":
        a,b=target["start"],target["end"];length=math.dist(a,b)
        if length>0:
            nx,nz=-(b[1]-a[1])/length,(b[0]-a[0])/length
            center=[(a[0]+b[0])/2,(a[1]+b[1])/2]
            half=target.get("assembly",{}).get("thicknessMm",100)/2000+.025
            line=[[center[0]-nx*half,center[1]-nz*half],[center[0]+nx*half,center[1]+nz*half]]
            lo,hi=mark["points"]
            if lo[0]-.05<=center[0]<=hi[0]+.05 and lo[2]-.05<=center[1]<=hi[2]+.05:
                try:
                    correction={"correction_id":f["id"],"category":"reject_candidate","kind":"line","native_points_pdf_pts":[mark_native(p,reg,frame) for p in line],"authority":"user_selected_geometry"}
                    base["reason"]="targeted wall rejection submitted to canonical user-assisted topology; no automatic deletion"
                    base["evidence"].append("Marked target "+target["proposalId"])
                except ValueError:pass
    elif kind=="wall" and issue=="missing" and mark["kind"]=="plan-line":
        correction={"correction_id":f["id"],"category":"internal_wall","kind":"line","native_points_pdf_pts":base["nativeMarkPdfPts"],"authority":"user_selected_geometry"}
        base["reason"]="user-marked wall line submitted as temporary topology, not authenticated wall"
    elif kind=="opening":
        p=(center[0]+t[0],center[1]+t[1])
        found=[o for o in extracted.openings if math.dist(o.center_m,p)<=.35]
        base["evidence"].extend([f"{o.opening_id}: {o.family}; width {o.width_m:.3f}m; physical witness {o.physical_opening_authenticated}" for o in found[:10]])
        old=opening_positions(before,level);new=opening_positions(after,level,t)
        old_near=[o[0]["openingId"] for o in old if math.dist(o[1],center)<=.35];new_near=[o[0]["openingId"] for o in new if math.dist(o[1],center)<=.35]
        base["reason"]=f"Nearby hosted openings before {len(old_near)}, regenerated {len(new_near)}; source candidates {len(found)}"
        base["openingCandidates"]={"before":old_near,"after":new_near,"source":[o.opening_id for o in found]}
        # A point alone never supplies a chord; only a unique physically authenticated candidate may suggest one.
        if issue=="missing" and len(found)==1 and found[0].physical_opening_authenticated and found[0].native_path_ids:
            o=found[0];cx,cz=o.center_m;cx-=t[0];cz-=t[1];dx=o.width_m/2 if o.horizontal else 0;dz=0 if o.horizontal else o.width_m/2
            try:correction={"correction_id":f["id"],"category":"opening","kind":"line","native_points_pdf_pts":[mark_native([cx-dx,cz-dz],reg,frame),mark_native([cx+dx,cz+dz],reg,frame)],"authority":"user_selected_geometry"}
            except ValueError:pass
    return base,correction

def review_packet(reg,frame,corrections):
    packet={"schema_version":1,"status":"USER_CORRECTIONS_PENDING_CONSUMER","scope":{"source_sha256":reg["sourceSha256"],"pdf_page":reg["pageIndex"]+1},"coordinate_frame":asdict(frame),"review_revision":1,"corrections":corrections,"automatic_source_verified":False,"commercial_projection_allowed":False,"frozen_benchmark_allowed":False,"topology_recalculated":False}
    return {**packet,"packet_sha256":digest(packet)}

def run_replay(pdf,manifest,before,flags,progress=lambda stage:None):
    """Replay source once per level; exact source bytes and mark registration are mandatory."""
    import fitz
    from pb_native_page_frame import native_page_frame
    from pb_vr_source_plan_scene_builder import extract_source_plan_geometry,export_source_plan_review_scene,build_editable_vr_design_copy
    from pb_canonical_source_trace_runtime import trace_canonical_source_page
    scope=scope_for_manifest(manifest);source_sha=manifest["scope"]["sourceSha256"]
    if hashlib.sha256(Path(pdf).read_bytes()).hexdigest()!=source_sha or before.get("sourceKey")!=scope:raise ValueError("wrong source or draft")
    if any(f["scope"]!=scope for f in flags):raise ValueError("foreign issue")
    levels={f["levelId"] for f in flags}
    if len(levels)!=1 or None in levels:raise ValueError("run one registered storey at a time")
    level=next(iter(levels))
    pages={o["source"]["page"] for o in manifest["objects"] if o.get("levelId")==level and o.get("objectType")=="wall" and isinstance(o.get("source",{}).get("page"),int)}
    if len(pages)!=1:raise ValueError("ambiguous source page")
    page=next(iter(pages))-1
    progress("Extracting original architectural page")
    extracted=extract_source_plan_geometry(pdf,page_index=page,level_id=level)
    progress("Registering original model to source native paths")
    reg=registration(manifest,extracted)
    with fitz.open(pdf) as doc:frame=native_page_frame(doc[page])
    m=manifest["scope"]
    candidate_manifest=export_source_plan_review_scene(extracted,workspace_id=int(m["workspaceId"]),document_id=int(m["documentId"]),project_id=m["projectId"],level_id=level)
    candidate=build_editable_vr_design_copy(candidate_manifest,extracted,level_id=level)
    # Candidate uses its own snapshot. Retain original revision identity, not any made-up measurements.
    candidate_manifest["scope"].update(revisionId=m["revisionId"],snapshotId="vr-replay:"+digest(candidate)[:32],modelRevision=m["modelRevision"]+1)
    child=scope_for_manifest(candidate_manifest)
    candidate.update(source=candidate_manifest["scope"],sourceKey=child)
    for group in ("walls","ceilings"):
        for row in candidate["geometry"].get(group,[]):row["scopeKey"]=child
    reports={};corrections=[]
    for flag in flags:
        row,corr=diagnose(flag,before,candidate,extracted,reg,frame)
        reports[flag["id"]]=row
        if corr:corrections.append(corr)
    packet=review_packet(reg,frame,corrections)
    progress(f"Canonical replay of {len(corrections)} source-registered guided marks")
    trace=trace_canonical_source_page(pdf,page,expected_source_sha256=source_sha,review_packet=packet,include_preview_png=False)
    assisted=trace.summary.get("user_assisted_review",{})
    outcomes={row["correction_id"]:row for row in assisted.get("marks",[])}
    candidate_sha=digest(candidate)
    progress("Comparing canonical automatic and user-assisted room topology")
    def room_lines(rooms):
        lines=[];origin=reg["nativeOriginPdfPts"];scale=reg["metresPerPdfPoint"];t=reg["translationM"]
        for room in rooms:
            poly=room.get("polygon_pdf_pts",[])
            if len(poly)<3:continue
            coords=[[round((p[i]-origin[i])*scale-t[i],4) for i in range(2)] for p in poly]
            lines.extend([[p,coords[(i+1)%len(coords)]] for i,p in enumerate(coords)])
        return lines
    automatic_lines=room_lines(trace.model["rooms"]);assisted_lines=room_lines(assisted.get("rooms",[]))
    preview_sha=digest({"candidateSha256":candidate_sha,"traceModelId":trace.trace_model_id,"assisted":assisted})
    for f in flags:
        r=reports[f["id"]];out=outcomes.get(f["id"],{});r.update(candidateSha256=candidate_sha,previewSha256=preview_sha,traceModelId=trace.trace_model_id,traceOutcome=out.get("outcome","not_bound_to_topology"),sourcePage=page+1)
        # Attach canonical native candidates at the exact registered issue location.
        try:pt=mark_native([f["center"][0],f["center"][2]],reg,frame)
        except ValueError:continue
        radius=max(.35,min(2.,f["radiusM"]))/reg["metresPerPdfPoint"]
        from shapely.geometry import box
        candidates=[]
        for kind,items in (("wall",trace.model["walls"]),("opening",trace.model["openings"])):
            for item in items:
                bounds=item.get("bounds_pdf_pts")
                if isinstance(bounds,(tuple,list)) and len(bounds)==4 and box(*bounds).distance(Point(pt))<=radius:
                    identity=item.get("trace_wall_id") or item.get("trace_opening_id")
                    candidates.append({"kind":kind,"id":identity,"nativePathIndices":item.get("native_path_indices",[])})
        r["canonicalCandidates"]=candidates[:50]
        r["evidence"].append(f"Canonical candidates in marked region: {len(candidates)}; not physical measurement authority")
        if out.get("outcome")=="applied" and assisted_lines:
            center=[f["center"][0],f["center"][2]];radius=max(1.,f["radiusM"])
            old,new=nearby(automatic_lines,center,radius),nearby(assisted_lines,center,radius)
            if old!=new:
                r.update(before=old,after=new,comparisonKind="canonical_user_assisted_room_topology",outcome="tested_preview")
                r["reason"]+="; canonical guided topology changed and is available for preview acceptance, not a physical repair"
    # Metric previews are not issued quantities. The existing measurement authority
    # must independently reprove any real structural changes before commercial use.
    inventory=extracted.inventory_summary()
    metrics={"sourceCandidateInventory":{k:inventory.get(k) for k in ("gross_footprint_m2","internal_room_area_m2","wall_union_m2","opening_count","wall_count","room_count")},"automaticProjectedRoomAreaM2":round(sum(r.get("area_pt2",0) for r in trace.model["rooms"])*reg["metresPerPdfPoint"]**2,4),"assistedProjectedRoomAreaM2":round(sum(r.get("area_pt2",0) for r in assisted.get("rooms",[]))*reg["metresPerPdfPoint"]**2,4),"commercialAuthority":False,"requiresIndependentMetricReissue":True}
    return {"previewMetrics":metrics,"scope":scope,"childScope":child,"registration":reg,"traceReceipt":trace.receipt(),"assisted":assisted,"reports":reports,"candidateManifest":candidate_manifest,"candidateDesign":candidate,"candidateSha256":candidate_sha,"commercialAuthority":False,"autoApplied":False}
