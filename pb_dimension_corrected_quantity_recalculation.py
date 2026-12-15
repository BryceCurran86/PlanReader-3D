"""Metric recalculation for corrected geometry, without commercial promotion.

The geometric quantities here are not finish areas or signed takeoff rows.
Independent ceiling planes, finished-face rules, wall heights and vertical
opening placements remain required inputs to their respective calculations.
"""
from math import isfinite, sqrt
from shapely.geometry import Polygon, box
from shapely.ops import unary_union


def room_metrics(shell_mm, holes_mm=()):
    p=Polygon(shell_mm,holes_mm)
    if not p.is_valid or not isfinite(p.area) or p.area<=0:
        raise ValueError("invalid_room")
    return {"plan_area_m2":p.area/1e6,"boundary_length_m":p.length/1000}


def ceiling_plane_area(shell_mm, holes_mm, *, rise_per_run_x, rise_per_run_y):
    """One independently owned ceiling plane, not a room-derived ceiling."""
    if not all(isfinite(v) for v in (rise_per_run_x,rise_per_run_y)):
        raise ValueError("invalid_slope")
    return room_metrics(shell_mm,holes_mm)["plan_area_m2"]*sqrt(
        1+rise_per_run_x**2+rise_per_run_y**2)


def wall_face_metrics(*, length_m, height_m, openings):
    """Rectangular wall elevation and complete local rectangular void inventory.

    Opening tuples are authenticated (u0,u1,z0,z1) in metres in the same
    corrected wall-local frame. Union deductions avoid double counting.
    """
    if not all(isfinite(v) and v>0 for v in (length_m,height_m)):
        raise ValueError("invalid_wall_dimensions")
    voids=[]
    for u0,u1,z0,z1 in openings:
        if (not all(isfinite(v) for v in (u0,u1,z0,z1))
                or not 0<=u0<u1<=length_m or not 0<=z0<z1<=height_m):
            raise ValueError("opening_outside_wall")
        voids.append(box(u0,z0,u1,z1))
    gross=length_m*height_m
    deduction=unary_union(voids).area if voids else 0.0
    return {"gross_m2":gross,"opening_deduction_m2":deduction,
            "net_m2":gross-deduction}


def material_cost(quantity, *, coverage_per_unit, coats, waste_fraction, unit_rate):
    """Unrounded material consumption and cost for independently specified rates."""
    if (not all(isfinite(v) for v in (quantity,coverage_per_unit,coats,waste_fraction,unit_rate))
            or quantity<0 or coverage_per_unit<=0 or coats<=0 or waste_fraction<0 or unit_rate<0):
        raise ValueError("invalid_material_specification")
    units=quantity*coats*(1+waste_fraction)/coverage_per_unit
    return {"material_units":units,"material_cost":units*unit_rate}


def recalculate_receipt_rooms(receipt):
    """Project corrected plan geometry; do not infer finish or ceiling identity."""
    from pb_dimension_corrected_geometry_authority import CorrectedGeometryReceipt
    if type(receipt) is not CorrectedGeometryReceipt:
        raise TypeError("correction receipt required")
    return tuple((rid,room_metrics(shell,holes)) for rid,shell,holes in receipt.room_polygons_mm)


def rebase_opening_interval(a, b, origin, axis, u0_pt, u1_pt, mm_per_pt):
    """Project actual aperture endpoints onto the corrected face, in metres."""
    from math import hypot
    length=hypot(b[0]-a[0],b[1]-a[1])
    if (not all(isfinite(v) for v in (*a,*b,*origin,*axis,u0_pt,u1_pt,mm_per_pt))
            or length<=0 or mm_per_pt<=0 or u1_pt<=u0_pt
            or abs(hypot(*axis)-1)>1e-6):
        raise ValueError("invalid_station_frame")
    direction=((b[0]-a[0])/length,(b[1]-a[1])/length)
    if abs(abs(sum(x*y for x,y in zip(direction,axis)))-1)>1e-6:
        raise ValueError("opening_axis_conflict")
    stations=sorted(sum(((origin[i]+axis[i]*u)*mm_per_pt-a[i])*direction[i]
                        for i in range(2))/1000 for u in (u0_pt,u1_pt))
    if stations[0]<-1e-8 or stations[1]>length/1000+1e-8:
        raise ValueError("opening_outside_corrected_face")
    return max(0,stations[0]),min(length/1000,stations[1])


def corrected_room_wall_faces(receipt, canonical_walls):
    """Recalculate owned full wall faces, rebasing real opening stations.

    Original edge must span the independently authenticated whole wall.
    Corrected stationing is projected from the retained host frame, not
    proportionally stretched. This remains a review quantity.
    """
    from pb_dimension_corrected_geometry_authority import CorrectedGeometryReceipt
    from math import hypot, isclose
    if type(receipt) is not CorrectedGeometryReceipt:
        raise TypeError("correction receipt required")
    owners=dict(receipt.room_edge_owners)
    originals=dict(receipt.original_room_polygons_mm)
    frames={row[0]:row[1:] for row in receipt.opening_plan_frames}
    result=[]
    for rid,shell,holes in receipt.room_polygons_mm:
        edges=owners.get(rid,())
        old=originals.get(rid,())
        if holes or len(edges)!=len(shell) or len(old)!=len(shell):
            continue
        for index,(a,b,owner) in enumerate(zip(shell,shell[1:]+shell[:1],edges)):
            length=hypot(b[0]-a[0],b[1]-a[1])/1000
            oa,ob=old[index],old[(index+1)%len(old)]
            original_length=hypot(ob[0]-oa[0],ob[1]-oa[1])/1000
            matches=[w for w in canonical_walls
                     if (w.document_id,w.revision_id,w.source_sha256,w.snapshot_id,
                         str(w.page_id),w.decision_scope_id)==receipt.scope
                     and tuple(w.member_wall_candidate_ids)==(owner,)]
            if len(matches)!=1:
                continue
            w=matches[0]
            if (not w.quantity_complete or not w.metric_geometry_complete
                    or not w.gross_geometry_record_id or not w.whole_wall_role_record_id
                    or w.length_m is None or not isclose(original_length,w.length_m,rel_tol=0,abs_tol=1e-8)
                    or len(w.plan_members)!=1):
                continue
            member=w.plan_members[0]
            if len(member.centerline_pts)!=2 or member.is_curved:
                continue
            # Both original endpoints must coincide longitudinally with the
            # source member, not merely have the same length.
            axis=0 if abs(oa[0]-ob[0])>=abs(oa[1]-ob[1]) else 1
            old_stations=sorted((oa[axis],ob[axis]))
            source_stations=sorted(p[axis]*receipt.mm_per_pt for p in member.centerline_pts)
            if any(abs(x-y)>1e-5 for x,y in zip(old_stations,source_stations)):
                continue
            voids=tuple(w.opening_voids)
            ids={v.opening_identity_id for v in voids}
            if (len(ids)!=len(voids) or ids!=set(w.opening_identity_ids)
                    or not ids<=set(frames)
                    or any(v.coordinate_unit!="m" or v.profile_kind!="rectangle"
                           or v.wall_local_frame_id!=w.wall_local_frame_id
                           or not v.physical_void_record_id for v in voids)):
                continue
            rebased=[]
            try:
                for v in voids:
                    members,origin,direction,u0,u1=frames[v.opening_identity_id]
                    if tuple(members)!=(owner,) or not isclose(
                            (u1-u0)*receipt.mm_per_pt/1000,v.u1-v.u0,rel_tol=0,abs_tol=1e-6):
                        raise ValueError("opening_width_or_host_conflict")
                    lo,hi=rebase_opening_interval(a,b,origin,direction,u0,u1,receipt.mm_per_pt)
                    rebased.append((lo,hi,v.z0,v.z1))
                metrics=wall_face_metrics(length_m=length,height_m=w.height_m,openings=rebased)
            except (ValueError,TypeError):
                continue
            result.append({"room_face_record_id":rid,"edge_index":index,
                           "wall_candidate_id":owner,"canonical_wall_id":w.canonical_wall_id,
                           "correction_receipt_id":receipt.record_id,
                           "gross_geometry_record_id":w.gross_geometry_record_id,
                           "opening_void_record_ids":tuple(v.physical_void_record_id for v in voids),
                           "original_length_m":original_length,"length_m":length,
                           "rebased_openings_m":tuple(rebased),**metrics,
                           "commercial_projection_allowed":False})
    return tuple(result)
