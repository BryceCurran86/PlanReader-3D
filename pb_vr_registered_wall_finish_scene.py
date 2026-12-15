"""Read-only, revision-bound wall finish review delivery to the VR manifest.

The trusted workspace loader must bind the canonical wall-local frame to the
model endpoints and physical face side. A review record never becomes a
source witness or a commercial quantity. Ambiguous/missing placement blocks
only the overlay; an independently reconciled area can still be reviewed.
"""
from dataclasses import dataclass
from typing import Mapping
import math

from shapely import wkb, constrained_delaunay_triangles
from shapely.geometry import box
from shapely.ops import unary_union

from pb_wall_finish_review_delivery import project_registered_finish_review


@dataclass(frozen=True)
class RegisteredWallFinishSceneReview:
    canonical_object_id: str
    physical_face_id: str
    wall_local_frame_id: str
    object_revision: str
    original_geometry_ref: str
    review: Mapping
    # Only trusted server-side source registration may populate these fields.
    origin_at_start: bool | None = None
    face_side: int | None = None
    placement_evidence_ids: tuple[str, ...] = ()


def _triangles(shape):
    faces=tuple(constrained_delaunay_triangles(shape).geoms)
    if not faces or len(faces)>2000:
        raise ValueError("finish_triangle_cap_or_empty")
    if any(t.geom_type!="Polygon" or len(t.exterior.coords)!=4 or
           not t.is_valid or t.area<=1e-10 or not shape.covers(t) for t in faces):
        raise ValueError("invalid_finish_triangles")
    if (not math.isclose(math.fsum(t.area for t in faces),shape.area,rel_tol=0,abs_tol=1e-9)
            or unary_union(faces).symmetric_difference(shape).area>1e-9):
        raise ValueError("finish_triangle_coverage_conflict")
    return [[float(x),float(y)] for t in faces for x,y in list(t.exterior.coords)[:3]]


def attach_registered_finish_reviews(scene, *, workspace, principal, records, book=None):
    """Called only after the existing authenticated scene workspace lookup."""
    if (workspace.tenant_id!=principal.tenant_id or
            workspace.scope.workspace_id not in principal.allowed_workspace_ids):
        raise PermissionError("finish_review_access_denied")
    scope=workspace.scope
    if scene.get("scope")!=scope.to_dict() or scene.get("readOnly") is not True:
        raise ValueError("finish_scene_scope_mismatch")
    records=tuple(records)
    if len(records)>2000:
        raise ValueError("finish_review_cap")
    used=set(); occupied_sides=set(); ids=set(); overlays=[]; priced=[]; triangle_count=0
    for r in records:
        if type(r) is not RegisteredWallFinishSceneReview:
            raise TypeError("registered wall finish review required")
        matches=[o for o in scene["objects"] if o["canonicalObjectId"]==r.canonical_object_id
                 and o["objectType"]=="wall" and o["renderState"]=="verified"]
        if len(matches)!=1:
            continue
        row=matches[0]; review=r.review
        if (row["objectRevision"]!=r.object_revision
                or row["source"]["originalGeometryRef"]!=r.original_geometry_ref
                or not r.original_geometry_ref
                or any(review.get(k)!=v for k,v in (
                    ("document_id",scope.document_id),("revision_id",scope.revision_id),
                    ("source_sha256",scope.source_sha256),("snapshot_id",scope.snapshot_id),
                    ("physical_face_id",r.physical_face_id),
                    ("wall_local_frame_id",r.wall_local_frame_id)))):
            continue
        face_key=(r.canonical_object_id,r.physical_face_id)
        if face_key in used:
            raise ValueError("duplicate_original_finish_face_review")
        used.add(face_key)
        checked=project_registered_finish_review(review)
        if checked["status"]!="REVIEW":
            continue
        if book is not None and scope.workspace_id in principal.allowed_preview_workspace_ids:
            from pb_vr_live_costing import price_registered_finish_review
            priced.extend(price_registered_finish_review(review=review,
                canonical_object_id=r.canonical_object_id,principal=principal,
                workspace=workspace,book=book))
        if (type(r.origin_at_start) is not bool or type(r.face_side) is not int
                or r.face_side not in (-1,1) or not r.placement_evidence_ids
                or any(type(v) is not str or not v.strip() for v in r.placement_evidence_ids)):
            continue
        geom=row["geometry"]
        if not geom or geom["kind"]!="wallFace":
            continue
        length=math.dist(geom["start"],geom["end"]); height=geom["heightM"]
        if (type(review.get("gross_wall_length_m")) not in (int,float)
                or type(review.get("gross_wall_height_m")) not in (int,float)
                or not math.isclose(length,review["gross_wall_length_m"],rel_tol=0,abs_tol=1e-8)
                or not math.isclose(height,review["gross_wall_height_m"],rel_tol=0,abs_tol=1e-8)):
            continue
        side_key=(r.canonical_object_id,r.face_side)
        if side_key in occupied_sides:
            raise ValueError("competing_physical_finish_face_side")
        occupied_sides.add(side_key)
        host=box(0,0,length,height)
        previous=[]
        source_geometries=dict(review.get("region_geometry",()))
        for region in checked["vr_wall_finish_regions"]:
            rid=region["region_id"]
            if rid in ids:
                raise ValueError("duplicate_finish_region_id")
            shape=wkb.loads(source_geometries[rid],hex=True)
            if (not shape.is_valid or shape.has_z or shape.difference(host).area>1e-9
                    or any(shape.intersection(p).area>1e-9 for p in previous)):
                raise ValueError("finish_region_outside_or_overlapping_model_wall")
            triangles=_triangles(shape)
            triangle_count+=len(triangles)//3
            if triangle_count>20000:
                raise ValueError("finish_scene_triangle_cap")
            previous.append(shape);ids.add(rid)
            overlays.append(dict(regionId=rid,objectId=row["objectId"],
                canonicalObjectId=r.canonical_object_id,objectRevision=r.object_revision,
                originalGeometryRef=r.original_geometry_ref,physicalFaceId=r.physical_face_id,
                wallLocalFrameId=r.wall_local_frame_id,sourceSha256=scope.source_sha256,
                snapshotId=scope.snapshot_id,finishCode=region["finish_code"],
                semanticFinish=region["semantic_finish"],areaM2=region["net_area_m2"],
                localTriangles=triangles,originAtStart=r.origin_at_start,faceSide=r.face_side,
                placementEvidenceIds=list(r.placement_evidence_ids),renderState="review",
                commercialAuthority=False))
    result=dict(scene)
    if overlays:
        result["sourceWallFinishRegions"]=overlays
    if priced:
        result["wallFinishCostingPreview"]=priced
    return result
