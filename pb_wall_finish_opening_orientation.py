"""Resolve wall-local elevation handedness from the complete canonical void roster.

Only marked original elevation frames from the existing frame authority can
vote. No nearest frame, equal-size-only match or arbitrary PDF rectangle.
The metric host and floor datum must already be independently resolved.
"""
from shapely.geometry import box
from shapely.affinity import affine_transform
from shapely.ops import unary_union
import math

from pb_migration_contracts import EvidenceResolutionStatus as S
from pb_live_physical_opening_void_composition import LivePhysicalOpeningVoidComposition
from pb_opening_elevation_frame_area_authority import (
    OpeningElevationFrameAreaAuthority, OpeningElevationFrameAreaSelector,
    OPENING_ELEVATION_FRAME_AREA_RESOLVED,
)
from pb_physical_opening_void_authority import PHYSICAL_OPENING_VOID_RESOLVED

_EPS = 1e-9


def _unique_orientation(*, host, gross, net, pairs, metres_per_point):
    """Each pair is an independently identified elevation and canonical void."""
    pairs=tuple(pairs)
    if not pairs:
        return None
    x0,y0,x1,y1=host.bounds
    gx0,gy0,gx1,gy1=gross.bounds
    s=metres_per_point
    if (not math.isfinite(s) or s<=0 or
            not math.isclose((x1-x0)*s,gx1-gx0,rel_tol=0,abs_tol=_EPS) or
            not math.isclose((y1-y0)*s,gy1-gy0,rel_tol=0,abs_tol=_EPS)):
        raise ValueError("orientation_host_metric_conflict")
    if any(not host.covers(a) or not gross.covers(b) or a.area<=0 or b.area<=0
           for a,b in pairs):
        raise ValueError("orientation_opening_outside_host")
    expected=gross.difference(net)
    if unary_union([b for _,b in pairs]).symmetric_difference(expected).area>_EPS:
        raise ValueError("orientation_opening_roster_incomplete")
    candidates=[]
    for name,frame in (("left",(s,0,0,-s,gx0-s*x0,gy1+s*y0)),
                       ("right",(-s,0,0,-s,gx1+s*x0,gy1+s*y0))):
        if all(affine_transform(a,frame).symmetric_difference(b).area<=_EPS
               for a,b in pairs):
            candidates.append(name)
    if not candidates:
        raise ValueError("original_elevation_opening_positions_conflict")
    return candidates[0] if len(candidates)==1 else None


def resolve_opening_frame_orientation(*, face, gross_record, net_record,
                                      host, gross, net, metres_per_point,
                                      opening_void_composition, frame_authority,
                                      page_rotation):
    """Return (orientation, evidence IDs) or abstain when witnesses are missing.

    The frame producer currently reports source-page coordinates; rotated
    pages are not silently treated as unrotated. Original conflicting
    complete frame/void evidence is a hard failure, not a fallback.
    """
    if (type(opening_void_composition) is not LivePhysicalOpeningVoidComposition
            or type(frame_authority) is not OpeningElevationFrameAreaAuthority):
        raise TypeError("producer-owned opening authorities required")
    if page_rotation!=0 or opening_void_composition.revision_id!=face.revision_id:
        return None,()
    required=tuple(net_record.physical_void_record_ids)
    if not required or len(set(required))!=len(required):
        return None,()
    root=("document_id","revision_id","source_sha256","snapshot_id")
    openings=[o for o in opening_void_composition.canonical_openings
              if o.opening_void_record_id in required]
    if (len(openings)!=len(required)
            or {o.opening_void_record_id for o in openings}!=set(required)):
        return None,()
    marks=set(); frames=set(); pairs=[]; evidence=[]
    for o in openings:
        if (not o.geometry_complete or not o.type_mark or not o.tag_observation_id
                or o.type_mark in marks or o.host_wall_id!=gross_record.physical_wall_id
                or o.page_id!=face.source_page_id
                or any(getattr(o,k)!=getattr(face,k) for k in root)):
            return None,()
        marks.add(o.type_mark)
        selector=opening_void_composition.void_selectors.get(o.physical_opening_id)
        authority=opening_void_composition.physical_opening_void_authorities.get(o.page_id)
        if selector is None or authority is None:
            return None,()
        vr=authority.resolve(selector)
        v=vr.record
        if (vr.status is not S.CORROBORATED or v is None
                or PHYSICAL_OPENING_VOID_RESOLVED not in vr.reason_codes
                or v.record_id!=o.opening_void_record_id
                or v.opening_identity_id!=o.physical_opening_id
                or v.host_wall_id!=gross_record.physical_wall_id
                or v.page_id!=face.source_page_id
                or v.decision_scope_id!=face.physical_wall_decision_scope_id
                or v.wall_local_frame_id!=gross_record.wall_local_frame_id
                or v.opening_universe_record_id!=net_record.opening_universe_record_id
                or v.coordinate_unit!="metre"
                or any(getattr(v,k)!=getattr(face,k) for k in root)):
            return None,()
        fr=frame_authority.resolve(OpeningElevationFrameAreaSelector(
            face.document_id,face.revision_id,face.source_sha256,face.snapshot_id,o.type_mark))
        f=fr.record
        if (fr.status is not S.CORROBORATED or f is None
                or OPENING_ELEVATION_FRAME_AREA_RESOLVED not in fr.reason_codes
                or f.page_id!=face.target_page_id or f.record_id in frames
                or f.opening_kind!=o.opening_kind
                or not f.frame_geometry_ids or not f.dimension_observation_ids
                or any(getattr(f,k)!=getattr(face,k) for k in root)):
            return None,()
        a=box(*f.frame_bbox); b=box(v.u0,v.z0,v.u1,v.z1)
        if not host.covers(a):
            return None,()
        if (not math.isclose((a.bounds[2]-a.bounds[0])*metres_per_point,
                             f.axis_x_mm/1000,rel_tol=0,abs_tol=_EPS)
                or not math.isclose((a.bounds[3]-a.bounds[1])*metres_per_point,
                                    f.axis_y_mm/1000,rel_tol=0,abs_tol=_EPS)):
            return None,()
        frames.add(f.record_id); pairs.append((a,b))
        evidence.extend((f.record_id,v.record_id,o.tag_observation_id))
    orientation=_unique_orientation(host=host,gross=gross,net=net,pairs=pairs,
                                    metres_per_point=metres_per_point)
    return orientation,tuple(sorted(set(evidence))) if orientation else ()
