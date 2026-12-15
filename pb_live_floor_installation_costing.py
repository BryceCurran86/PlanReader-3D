"""Actual Analyse flooring work-row connection.

Keep clear floor references intact. A separate pricing review row is allowed
only for independently sourced installed coverage, structural host and exact
closed-door seam geometry. Never infer installation from clear area, supply a
rate, or promote a topology candidate to a signed floor quantity.
"""
from __future__ import annotations

import hashlib
import math
from collections import defaultdict
from shapely.geometry import Polygon, box, LineString
from shapely.ops import unary_union
from pb_migration_contracts import EvidenceResolutionStatus, stable_contract_id
from pb_cursor_flooring_allowance_boundary_shadow import derive_flooring_installation_coverage
from pb_section_source_authentication import _native_closed_polygon
from pb_source_layer_roles import layer_words, is_floor_finish_layer


def _visible_finish_fill(row):
    """Visible non-white/non-black paint — matches section unlayered fill proof."""
    typ=str(row.get("type",""))
    try:
        opacity=float(row.get("fill_opacity") or 0)
        paint=tuple(float(v) for v in (row.get("fill") or ()))
    except (TypeError,ValueError):
        return False
    return ("f" in typ and 0<opacity<=1 and bool(paint)
            and all(math.isfinite(v) and 0<=v<=1 for v in paint)
            and max(paint)>.15 and min(paint)<.95)


def _visible_host_stroke(row):
    """Solid stroked closed outline that can host installation (slab / floor shell)."""
    typ=str(row.get("type",""))
    try:
        return ("s" in typ and row.get("color") is not None
                and 0<float(row.get("stroke_opacity") or 0)<=1
                and float(row.get("width") or 0)>0
                and "".join(str(row.get("dashes") or "").split()) in ("","[]0"))
    except (TypeError,ValueError):
        return False


def _native_installation_shapes(drawings, viewport):
    """Closed original installation paint and structural host.

    Layered CAD keeps named slab / floor-finish roles. Unlayered native plans
    (empty layer) use the same closed-path paint proof as section material
    recovery: unique non-white/non-black fills plus one covering host stroke.
    Never invents a host or finish from clear-area geometry alone.
    """
    layered_hosts,layered_finishes=[],[]
    unlayered_hosts,unlayered_finishes=[],[]
    for index,row in enumerate(drawings):
        shape=_native_closed_polygon(row)
        if shape is None or not viewport.covers(shape) or shape.interiors:
            continue
        words=set(layer_words(row.get("layer")))
        if words:
            typ=str(row.get("type",""))
            try:
                visible_fill=("f" in typ and row.get("fill") is not None
                              and 0<float(row.get("fill_opacity") or 0)<=1)
            except (TypeError,ValueError):
                continue
            slab=("slab" in words and bool(words & {"structure","structural","concrete"})
                  and not words & {"annotation","anno","note","notes","text","dimension","dimensions",
                                   "footing","rebate","opening","void","reinforcement","hatch"})
            finish=is_floor_finish_layer(row.get("layer")) and visible_fill
            if slab and _visible_host_stroke(row):
                layered_hosts.append((index,shape,str(row.get("layer"))))
            elif finish:
                layered_finishes.append((index,shape,str(row.get("layer"))))
            continue
        # Unlayered: independent native paint / stroke only (no CAD layer role).
        if _visible_finish_fill(row):
            unlayered_finishes.append((index,shape,""))
        elif _visible_host_stroke(row):
            unlayered_hosts.append((index,shape,""))
    if layered_finishes or layered_hosts:
        return layered_hosts,layered_finishes
    return unlayered_hosts,unlayered_finishes


def authenticate_original_finished_face_boundaries(faces,finishes,doorways):
    """Prove each finished-face ring is covered by exactly one native finish paint.

    Faces must be simple, non-overlapping, and wholly covered (apart from shared
    doorway apertures) by independently painted installation. ABSTAIN on rivals.
    """
    if not faces:
        return None,"independent_finished_face_inventory_empty"
    originals={i:Polygon(faces[i]) for i in faces}
    if any(not p.is_valid or p.area<=0 or p.interiors for p in originals.values()):
        return None,"independent_finished_face_invalid"
    if any(a.intersection(b).area>1e-9 for j,a in enumerate(originals.values())
           for b in list(originals.values())[j+1:]):
        return None,"competing_finished_face_ownership"
    aperture_union=unary_union([Polygon(d["aperture_ring_pdf_pts"]) for d in doorways]) if doorways else Polygon()
    owned={}
    used=set()
    for i,face in originals.items():
        candidates=[(idx,p,layer) for idx,p,layer in finishes if p.intersection(face).area>1e-9]
        if len(candidates)!=1:
            return None,"independent_native_installation_coverage_missing_or_competing"
        idx,shape,layer=candidates[0]
        clear=face.difference(aperture_union) if not aperture_union.is_empty else face
        if idx in used or not shape.buffer(1e-9).covers(clear):
            return None,"native_installation_coverage_not_whole_floor"
        used.add(idx)
        owned[i]=(idx,shape,layer)
    in_scope={idx for idx,p,_ in finishes
              if any(p.intersection(face).area>1e-9 for face in originals.values())}
    if used!=in_scope:
        return None,"native_installation_finish_inventory_incomplete"
    return owned,"original_finished_face_boundaries_authenticated"


def authenticate_original_doorway_transitions(doorways,owned,installed):
    """Prove closed-door seams meet adjacent finishes without gap or overlap."""
    for d in doorways:
        ids=tuple(d["finish_ids"])
        if len(ids)!=2 or ids[0]==ids[1] or any(i not in owned for i in ids):
            return "source_door_adjacent_finish_ownership_unavailable"
        aperture=Polygon(d["aperture_ring_pdf_pts"])
        line=LineString(d["closed_leaf_line_pdf_pts"])
        if (not aperture.is_valid or aperture.area<=0 or line.is_empty
                or not line.is_valid or line.length<=0 or not aperture.covers(line)):
            return "original_doorway_transition_geometry_invalid"
        a,b=(owned[i][1] for i in ids)
        # The designated adjacent surfaces, not the union of all floor paint,
        # must own the full aperture. A third finish cannot hide a missing
        # strip, and touching the leaf does not prove disjoint coverage.
        if (not a.union(b).buffer(1e-9).covers(aperture)
                or a.intersection(b).intersection(aperture).area>1e-9
                or any(i not in ids and item[1].intersection(aperture).area>1e-9
                       for i,item in owned.items())):
            return "original_installation_closed_leaf_seam_conflict"
        common=a.boundary.intersection(b.boundary).intersection(aperture)
        shared=(common.intersection(line) if aperture.boundary.covers(line)
                else common.difference(aperture.boundary))
        if (not installed.buffer(1e-9).covers(aperture)
                or not shared.buffer(1e-9).covers(line)
                or shared.difference(line.buffer(1e-9)).length>1e-8):
            return "original_installation_closed_leaf_seam_conflict"
    return None


def _source_installation_geometry(*,drawings,viewport,faces,mm_per_pt,doorways):
    """Use the real source coverage, not the buffer itself, as the measured quantity."""
    if not faces or type(mm_per_pt) not in (int,float) or not math.isfinite(mm_per_pt) or mm_per_pt<=0:
        return None,"independent_installation_metric_unavailable"
    ids=tuple(faces)
    hosts,finishes=_native_installation_shapes(drawings,viewport)
    owned,why=authenticate_original_finished_face_boundaries(faces,finishes,doorways)
    if owned is None:
        return None,why
    installed=unary_union([p for _,p,_ in owned.values()])
    possible_hosts=[(idx,p,layer) for idx,p,layer in hosts if p.intersects(installed)]
    if len(possible_hosts)!=1 or not possible_hosts[0][1].covers(installed):
        return None,"independent_structural_installation_host_unavailable"
    host_idx,host,host_layer=possible_hosts[0]
    minimum=derive_flooring_installation_coverage(
        finished_face_rings_pdf_pts=tuple(faces.values()),finish_ids=ids,
        mm_per_pt=mm_per_pt,allowed_installation_rings_pdf_pts=(tuple(host.exterior.coords),),
        closed_door_thresholds=doorways)
    if minimum.get("status")!="CANDIDATE":
        return None,str(minimum.get("reason"))
    for j,i in enumerate(ids):
        actual=owned[i][1]
        needed=Polygon(minimum["flooring_rings_pdf_pts"][j])
        if not actual.buffer(1e-9).covers(needed):
            return None,"original_installation_does_not_cover_owner_allowance"
        if any(actual.intersection(owned[k][1]).area>1e-9 for k in ids[j+1:]):
            return None,"competing_installation_coverage"
    seam=authenticate_original_doorway_transitions(doorways,owned,installed)
    if seam is not None:
        return None,seam
    originals={i:Polygon(faces[i]) for i in ids}
    return {i:{"installed_area_m2":owned[i][1].area*mm_per_pt**2/1e6,
               "clear_area_m2":originals[i].area*mm_per_pt**2/1e6,
               "installed_polygon_pdf_pts":tuple(owned[i][1].exterior.coords),
               "finished_face_polygon_pdf_pts":tuple(originals[i].exterior.coords),
               "native_finish_path_index":owned[i][0],"native_finish_layer":owned[i][2],
               "native_host_path_index":host_idx,"native_host_layer":host_layer,
               "native_host_polygon_pdf_pts":tuple(host.exterior.coords),
               "closed_door_thresholds":tuple(d for d in doorways if i in d["finish_ids"]),
               "allowance_mm":11.0,
               "finished_face_authenticated":True,
               "doorway_transitions_authenticated":bool(doorways),
               "installation_layer_mode":("layered" if any(
                   layer_words(layer) for _,_,layer in (*hosts,*finishes)) else "unlayered")}
            for i in ids},"original_installation_coverage_verified"


def _bounds(raw):
    try:
        p=tuple(float(v) for v in raw)
        if len(p)==4 and all(map(math.isfinite,p)) and p[0]<p[2] and p[1]<p[3]:
            return p
    except (TypeError,ValueError):
        pass
    return None


def _source_doorways(claim, floors, reviews, sha, page, viewport):
    """Exact existing opening ownership and leaf receipt; no nearest-box election."""
    ids={f.canonical_floor_id:f for f in floors}
    faces={i:Polygon(f.polygon_pdf_pts) for i,f in ids.items()}
    # Resolve native member IDs per floor, not just in the global census.
    # Two rooms can reference different members of the same proven wall.
    # Never let an alias shared by competing walls establish ownership.
    wall_aliases=defaultdict(set)
    aliases_by_wall={}
    for wall in claim.canonical_walls:
        if (getattr(wall,"source_sha256",sha)!=sha or
                getattr(wall,"page_id",page)!=page):
            continue
        canonical=wall.canonical_wall_id
        if canonical in aliases_by_wall:
            return None,"source_door_wall_ownership_conflict"
        aliases={canonical}|{m.wall_candidate_id for m in wall.plan_members}
        aliases_by_wall[canonical]=aliases
        for alias in aliases:
            wall_aliases[alias].add(canonical)
    floor_wall_ids={}
    for i,f in ids.items():
        direct=set(f.bounding_wall_ids)|set(f.canonical_bounding_wall_ids)
        expanded=set(direct)
        for alias in direct:
            candidates=wall_aliases.get(alias,set())
            if len(candidates)>1:
                return None,"source_door_wall_ownership_conflict"
            if candidates:
                canonical=next(iter(candidates))
                if canonical not in f.canonical_bounding_wall_ids:
                    return None,"source_door_wall_ownership_conflict"
                for member in aliases_by_wall[canonical]:
                    if len(wall_aliases[member])!=1:
                        return None,"source_door_wall_ownership_conflict"
                    expanded.add(member)
        floor_wall_ids[i]=expanded
    wall_ids=set().union(*floor_wall_ids.values())
    native=[o for o in claim.canonical_openings if o.source_sha256==sha and o.page_id==page
            and o.viewport_id==viewport and o.host_wall_id in wall_ids]
    # Also check declared opening identities on all owned walls. A lost
    # canonical opening cannot silently make a doorway disappear.
    native_ids={x for o in native for x in (o.canonical_opening_id,o.physical_opening_id)}
    declared={oid for w in claim.canonical_walls if w.canonical_wall_id in wall_ids for oid in w.opening_identity_ids}
    if not declared<=native_ids:
        return None,"opening_inventory_incomplete"
    matching=[r for r in reviews if r.get("source_sha256")==sha and r.get("page_index")==int(page)-1]
    if len(matching)>1:
        # chain-room review also shares this page, but has no opening census
        matching=[r for r in matching if r.get("recoverable_openings") or r.get("unresolved_openings")]
    records=[x for r in matching for key in ("recoverable_openings","unresolved_openings") for x in r.get(key,())]
    doors=[]
    used=set()
    for o in native:
        if o.opening_kind=="window":
            continue
        if (o.opening_kind!="door" or not o.geometry_complete or not o.host_binding_record_id
                or not o.host_frame_record_id):
            return None,"source_door_host_or_kind_unresolved"
        bounds={b for raw in o.source_geometries if (b:=_bounds(raw)) is not None}
        hits=[x for x in records if _bounds(x.get("opening_box_pdf_pts")) in bounds
              and x.get("closed_leaf_source_evidence_id")]
        if len(hits)!=1:
            return None,"source_closed_leaf_exact_opening_correspondence_unavailable"
        x=hits[0];proof=x.get("closed_leaf_source_evidence");eid=x["closed_leaf_source_evidence_id"]
        if (not isinstance(proof,dict) or proof.get("source_sha256")!=sha or proof.get("page_index")!=int(page)-1
                or stable_contract_id("source_drawn_closed_leaf",proof,digest_chars=32)!=eid
                or eid in used):
            return None,"source_closed_leaf_receipt_conflict"
        # A valid receipt for another aperture on this sheet is not a valid
        # receipt for this opening. Bind the original swing/pocket proof to
        # the exact same aperture already matched to canonical geometry.
        swing=proof.get("source_swing")
        aperture_bounds=_bounds(x.get("opening_box_pdf_pts"))
        if (not isinstance(swing,dict) or aperture_bounds is None
                or _bounds(swing.get("aperture_bbox_pdf_pts"))!=aperture_bounds):
            return None,"source_closed_leaf_receipt_conflict"
        try:
            line=tuple(tuple(p) for p in x["closed_leaf_line_pdf_pts"])
            original_line=tuple(tuple(p) for p in swing["closed_leaf_line_pdf_pts"])
            if (line!=original_line or len(line)!=2
                    or any(len(p)!=2 or any(type(v) not in (int,float)
                           or not math.isfinite(v) for v in p) for p in line)):
                return None,"source_closed_leaf_receipt_conflict"
            leaf=LineString(line)
        except (KeyError,TypeError,ValueError):
            return None,"source_closed_leaf_receipt_conflict"
        aperture=box(*aperture_bounds)
        if not leaf.is_valid or leaf.length<=0 or not aperture.covers(leaf):
            return None,"source_closed_leaf_receipt_conflict"
        owners=tuple(i for i,p in faces.items() if p.boundary.intersection(aperture.boundary).length>1e-8)
        if (len(owners)!=2 or any(o.host_wall_id not in floor_wall_ids[i] for i in owners)):
            return None,"source_door_adjacent_finish_ownership_unavailable"
        doors.append({"opening_id":o.canonical_opening_id,"finish_ids":owners,
                      "aperture_ring_pdf_pts":tuple(aperture.exterior.coords),
                      "closed_leaf_line_pdf_pts":line,
                      "source_evidence_ids":(eid,o.host_frame_record_id,o.host_binding_record_id)})
        used.add(eid)
    for x in records:
        b=_bounds(x.get("opening_box_pdf_pts"))
        if b is None:
            # Unknown label location cannot prove complete doorway ownership.
            if x.get("status")=="ABSTAINED":
                return None,"source_opening_inventory_unresolved"
            continue
        if any(p.boundary.intersects(box(*b)) for p in faces.values()):
            if x.get("closed_leaf_source_evidence_id"):
                if x["closed_leaf_source_evidence_id"] not in used:
                    return None,"source_door_canonical_owner_unresolved"
            else:
                # The source review can see an opening even when canonical
                # tracing omitted it. Absence of a closed-leaf receipt is
                # not evidence of absence. Only an exact already-resolved
                # door aperture or source-owned window can discharge it.
                known_doors = [d for d in doors
                               if tuple(Polygon(d["aperture_ring_pdf_pts"]).bounds)==b]
                known_windows = [o for o in native if o.opening_kind=="window"
                                 and o.geometry_complete and o.host_frame_record_id
                                 and o.host_binding_record_id
                                 and b in {_bounds(raw) for raw in o.source_geometries}]
                if len(known_doors)+len(known_windows)!=1:
                    return None,"source_opening_inventory_unresolved"
    # Preserve the canonical tracer's unresolved closure inventory as a
    # negative gate. A missing physical opening cannot become a proof of
    # absence merely because the commercial opening publisher abstained.
    traces=[tr for tr in claim.canonical_source_traces if tr.source_sha256==sha
            and tr.page_index==int(page)-1]
    if len(traces)!=1 or not traces[0].model.get("rooms"):
        return None,"original_closure_inventory_unavailable"
    windows=[box(*b) for o in native if o.opening_kind=="window" and o.geometry_complete
             and o.host_frame_record_id and o.host_binding_record_id
             for raw in o.source_geometries if (b:=_bounds(raw)) is not None]
    apertures=[Polygon(d["aperture_ring_pdf_pts"]) for d in doors]
    for candidate in traces[0].model.get("openings",()):
        b=_bounds(candidate.get("bounds_pdf_pts"))
        if b is None:
            return None,"canonical_closure_geometry_unresolved"
        closure=box(*b)
        if any(p.intersects(closure) for p in faces.values()):
            if sum(p.buffer(1e-6).covers(closure) for p in (*apertures,*windows))!=1:
                return None,"canonical_closure_without_exact_flooring_owner"
    return tuple(doors),"source_doorway_inventory_resolved"


def _reconcile_corrected_doorways(receipt, doors, openings, faces):
    """Carry the original closed leaf with its rigidly translated host.

    Original native paint is NOT translated. The existing installation
    authority must subsequently verify the corrected seam against that paint.
    """
    from pb_dimension_corrected_geometry_authority import CorrectedGeometryReceipt
    if type(receipt) is not CorrectedGeometryReceipt:
        return None,"corrected_door_receipt_unavailable"
    translated=dict(receipt.wall_translations_mm)
    positions=dict(receipt.wall_positions_mm)
    frames={row[0]:row[1:] for row in receipt.opening_plan_frames}
    by_id={o.canonical_opening_id:o for o in openings}
    if len(by_id)!=len(openings):
        return None,"corrected_door_identity_conflict"
    out=[]
    for d in doors:
        o=by_id.get(d["opening_id"])
        frame=frames.get(o.physical_opening_id) if o is not None else None
        if frame is None or not d.get("source_evidence_ids"):
            return None,"corrected_door_frame_missing"
        members,origin,axis,u0,u1=frame
        if not members or any(w not in translated or w not in positions for w in members):
            return None,"corrected_door_host_missing"
        offsets=[translated[w]/receipt.mm_per_pt for w in members]
        if any(not math.isfinite(v) or abs(v-offsets[0])>1e-8 for v in offsets):
            return None,"corrected_door_host_translation_conflict"
        # Wall solver translations are signed global x or y displacements.
        if abs(axis[0])<1e-8 and abs(abs(axis[1])-1)<1e-8:
            dx,dy=offsets[0],0.0
        elif abs(axis[1])<1e-8 and abs(abs(axis[0])-1)<1e-8:
            dx,dy=0.0,offsets[0]
        else:
            return None,"corrected_door_axis_unresolved"
        aperture=tuple((x+dx,y+dy) for x,y in d["aperture_ring_pdf_pts"])
        leaf=tuple((x+dx,y+dy) for x,y in d["closed_leaf_line_pdf_pts"])
        p=Polygon(aperture);line=LineString(leaf)
        if not p.is_valid or p.area<=0 or not p.buffer(1e-8).covers(line) or line.length<=0:
            return None,"corrected_door_geometry_invalid"
        # Match actual aperture station endpoints to the corrected host frame.
        stations=[sum((q[i]-origin[i])*axis[i] for i in range(2)) for q in aperture]
        if abs(min(stations)-u0)>1e-6 or abs(max(stations)-u1)>1e-6:
            return None,"corrected_door_aperture_station_conflict"
        owners=tuple(i for i,ring in faces.items()
                     if Polygon(ring).boundary.intersection(p.boundary).length>1e-8)
        if len(owners)!=2 or set(owners)!=set(d["finish_ids"]):
            return None,"corrected_door_adjacent_finish_conflict"
        out.append({**d,"aperture_ring_pdf_pts":aperture,"closed_leaf_line_pdf_pts":leaf,
                    "source_evidence_ids":(*d["source_evidence_ids"],receipt.record_id),
                    "original_aperture_ring_pdf_pts":d["aperture_ring_pdf_pts"],
                    "original_closed_leaf_line_pdf_pts":d["closed_leaf_line_pdf_pts"],
                    "host_translation_pdf_pts":(dx,dy),
                    "corrected_geometry_receipt_id":receipt.record_id})
    return tuple(out),"corrected_doorway_inventory_resolved"


def project_live_floor_installation_work(*,claim,verified_native_rows,opening_reviews,workspace_id,project_id):
    """Produce pricing review work items only from the actual source-closed floor route.

    The existing floor finish projection verified the entire native inventory.
    Recheck its seal and metric authority before reading independent original
    installation geometry. Clear areas and signed identities are not modified.
    """
    from pb_live_physical_net_wall_integration import LivePhysicalNetWallClaim
    from pb_live_floor_finish_area_source_closed_export import seal_live_floor_finish_area_run
    from pb_customer_output_verification import verify_sealed_customer_output
    from pb_live_floor_area_scale_provenance import validated_floor_scale_metadata
    from pb_cross_view_ceiling_finish_authority import _source_bytes
    from pb_section_material_session import resolve_section_floor_viewport
    from pb_geometry_takeoff_model import MeasurementAuthorityType
    import fitz
    if not verified_native_rows:
        return (),()
    if type(claim) is not LivePhysicalNetWallClaim:
        return (),("original_installation_claim_unavailable",)
    if any(getattr(claim,k)!=EvidenceResolutionStatus.CORROBORATED for k in
           ("canonical_floor_status","canonical_room_status","canonical_wall_status")):
        return (),("original_installation_finished_face_inventory_incomplete",)
    seal=seal_live_floor_finish_area_run(claim,workspace_id=workspace_id,project_id=project_id)
    verify_sealed_customer_output(seal,verified_native_rows)
    q_by_id={q.quantity_id:q for q in claim.floor_finish_quantity_evidence}
    owned={}
    for row in verified_native_rows:
        q=q_by_id[row["quantity_id"]]
        if len(q.input_entity_ids)!=1 or q.input_entity_ids[0] in owned:
            return (),("competing_installation_finish_ownership",)
        owned[q.input_entity_ids[0]]=(row,q)
    scopes=defaultdict(list)
    for f in claim.canonical_floors:
        scopes[(f.source_sha256,f.revision_id,f.snapshot_id,f.page_id,f.viewport_id)].append(f)
    work=[];diagnostics=[]
    for (sha,rev,snap,page,viewport),floors in scopes.items():
        if not any(f.canonical_floor_id in owned for f in floors):
            continue
        if not viewport or any(f.canonical_floor_id not in owned for f in floors):
            diagnostics.append("installation_adjacent_finish_inventory_incomplete");continue
        # Every canonical physical room in this source scope needs an exact floor.
        room_ids={f.room_entity_id for f in floors}
        original_rooms=[rm for rm in claim.canonical_rooms if
                        (rm.source_sha256,rm.revision_id,rm.snapshot_id,rm.page_id,rm.viewport_id)==(sha,rev,snap,page,viewport)]
        if {rm.canonical_room_id for rm in original_rooms}!=room_ids or len(original_rooms)!=len(floors):
            diagnostics.append("installation_room_inventory_incomplete");continue
        scales=[];metric_ids=[]
        for f in floors:
            upstream=[q for q in claim.room_area_quantity_evidence if q.quantity_id==f.metric_area_quantity_id]
            receipts=[x for x in claim.source_owned_floor_scale_receipts if x.canonical_floor_id==f.canonical_floor_id]
            if (f.metric_area_authority!=MeasurementAuthorityType.PDF_SCALED.value or len(upstream)!=1 or len(receipts)!=1
                    or not validated_floor_scale_metadata(receipts[0],floor=f,source=upstream[0])):
                break
            scale=receipts[0].physical_scale_evidence.mm_per_point
            area=Polygon(f.polygon_pdf_pts).area*scale**2/1e6
            if not math.isclose(area,float(owned[f.canonical_floor_id][1].value),rel_tol=1e-8,abs_tol=1e-8):
                break
            scales.append(scale);metric_ids.append(receipts[0].physical_scale_evidence.record_id)
        if len(scales)!=len(floors) or not all(math.isclose(x,scales[0],rel_tol=1e-12) for x in scales):
            diagnostics.append("installation_independent_native_scale_unavailable");continue
        sources=[]
        for source in (claim.section_source_runtime,claim.section_geometry_source_runtime):
            if source is None or any(source is x for x in sources):
                continue
            pub=source.published_snapshot_for_revision(rev)
            if pub is not None and pub.snapshot.snapshot_id==snap and pub.revision.source_sha256==sha:
                sources.append(source)
        if len(sources)!=1:
            diagnostics.append("installation_original_snapshot_unavailable");continue
        source=sources[0]
        payload=_source_bytes(source,rev)
        bounds,_=resolve_section_floor_viewport(source,revision_id=rev,page_id=page,viewport_id=viewport)
        if payload is None or hashlib.sha256(payload).hexdigest()!=sha or bounds is None:
            diagnostics.append("installation_original_source_view_unavailable");continue
        doors,why=_source_doorways(claim,floors,opening_reviews,sha,page,viewport)
        if doors is None:
            diagnostics.append(why);continue
        faces={f.canonical_floor_id:f.polygon_pdf_pts for f in floors}
        correction_id=None
        corrections=[c for c in getattr(claim,"dimension_corrected_geometry_receipts",())
                     if c.scope[1:5]==(rev,sha,snap,str(page))]
        if corrections:
            if len(corrections)!=1:
                diagnostics.append("competing_corrected_installation_scopes");continue
            c=corrections[0]
            if not math.isclose(c.mm_per_pt,scales[0],rel_tol=1e-12):
                diagnostics.append("corrected_installation_scale_conflict");continue
            room_map={rm.canonical_room_id:rm.source_room_face_record_id for rm in original_rooms}
            rings={rid:(shell,holes) for rid,shell,holes in c.room_polygons_mm}
            original_rings=dict(c.original_room_polygons_mm)
            new_faces={}
            for f in floors:
                rid=room_map.get(f.room_entity_id)
                if rid not in rings or rid not in original_rings:
                    break
                shell,holes=rings[rid]
                old=Polygon([(x/c.mm_per_pt,y/c.mm_per_pt) for x,y in original_rings[rid]])
                if holes or old.symmetric_difference(Polygon(f.polygon_pdf_pts)).area>1e-8:
                    break
                new_faces[f.canonical_floor_id]=tuple((x/c.mm_per_pt,y/c.mm_per_pt) for x,y in shell)
            if len(new_faces)!=len(floors) or set(room_map.values())!=set(rings):
                diagnostics.append("corrected_installation_finished_face_binding_incomplete");continue
            doors,why=_reconcile_corrected_doorways(c,doors,claim.canonical_openings,new_faces)
            if doors is None:
                diagnostics.append(why);continue
            faces=new_faces
            correction_id=c.record_id
        with fitz.open(stream=payload,filetype="pdf") as doc:
            geometry,why=_source_installation_geometry(
                drawings=doc[int(page)-1].get_drawings(),viewport=box(*bounds),
                faces=faces,
                mm_per_pt=scales[0],doorways=doors)
        if geometry is None:
            diagnostics.append(why);continue
        for f,metric in zip(floors,metric_ids):
            row,q=owned[f.canonical_floor_id]
            proof={**geometry[f.canonical_floor_id],"source_sha256":sha,"source_page":page,
                   "revision_id":rev,"snapshot_id":snap,"viewport_id":viewport,"metric_record_id":metric,
                   "clear_quantity_id":q.quantity_id,"floor_id":f.canonical_floor_id}
            if correction_id is not None:
                proof["corrected_geometry_receipt_id"]=correction_id
            proof_id=stable_contract_id("floor_installation_cost_review",proof,digest_chars=32)
            work.append({"quantity":proof["installed_area_m2"],"location":row["location"],
                         "finish_system":row["finish_system"],"source_page":page,
                         "receipt_id":proof_id,"proof":proof})
    return tuple(work),tuple(diagnostics)
