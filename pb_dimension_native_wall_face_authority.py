"""Source-owned native wall face and figured thickness receipts.

No caller coordinates or thickness are accepted. Resolve the original wall
scope, replay native visible primitives and the existing trusted dimension
extractor. Narrow positive path: straight double-line walls with exact
parallel native face support and a unique local perpendicular figured
thickness witness touching both faces. Other cases abstain.
"""
from dataclasses import dataclass, field
from math import isfinite
from pb_migration_contracts import EvidenceResolutionStatus as Status, stable_contract_id
from pb_physical_wall_candidate_authority import (
    PhysicalWallCandidateAuthority, PhysicalWallCandidateSelector,
)
from pb_source_visibility_authority import SourceVisibilityProducer
from pb_physical_scale_authority import PhysicalScaleAuthority, PhysicalScaleSelector
from pb_cross_view_room_area_authority import _trusted_native_dimensions_for_page

_SEAL = object()
EPS = 1e-5


@dataclass(frozen=True)
class NativeWallFaceReceipt:
    record_id: str
    scope: tuple
    wall_id: str
    axis: str
    lower_pt: float
    upper_pt: float
    along_pt: tuple
    thickness_mm: float
    points_per_mm: float
    scale_record_id: str
    dimension_id: str
    source_face_observation_ids: tuple
    dimension_observation_ids: tuple
    _seal: object = field(repr=False, compare=False)

    def __post_init__(self):
        if self._seal is not _SEAL:
            raise TypeError("producer-owned receipt required")


def _line(g, axis):
    if len(g) != 4 or not all(isfinite(v) for v in g):
        return None
    p,q = g[axis],g[axis+2]
    a,b = sorted((g[1-axis],g[3-axis]))
    if abs(p-q)>EPS or b-a<=EPS:
        return None
    return p,a,b


def _covers(intervals, lo, hi):
    end=lo
    for a,b in sorted(intervals):
        if b < end-EPS:
            continue
        if a > end+EPS:
            return False
        end=max(end,b)
        if end>=hi-EPS:
            return True
    return False


def _face(record, ids, native, axis, lo, hi):
    fragments={f.edge_id:f for f in record.source_edge_fragments}
    positions=[]
    intervals=[]
    observations=set()
    for edge in ids:
        f=fragments.get(edge)
        if f is None or not f.source_primitive_ids:
            return None
        segment=_line(f.geometry,axis)
        if segment is None:
            return None
        p,a,b=segment
        parents=[]
        for raw in f.source_primitive_ids:
            row=native.get(raw)
            if row is None:
                return None
            g=_line(row[1],axis)
            if g is None or abs(g[0]-p)>EPS:
                return None
            parents.append((g[1],g[2]))
            observations.add(row[0])
        if not _covers(parents,a,b):
            return None
        positions.append(p)
        intervals.append((a,b))
    if not positions or max(positions)-min(positions)>EPS or not _covers(intervals,lo,hi):
        return None
    return positions[0],tuple(sorted(observations))


def _thickness_dimensions(dimensions, axis, lower, upper, lo, hi, ppm, face_ids):
    out=[]
    for d in dimensions:
        if d.orientation != ("horizontal" if axis==0 else "vertical"):
            continue
        a,b=sorted(d.endpoints_pt,key=lambda p:p[axis])
        if (abs(a[axis]-lower)>EPS or abs(b[axis]-upper)>EPS
                or abs(a[1-axis]-b[1-axis])>EPS
                or not lo-EPS<=a[1-axis]<=hi+EPS
                or not isfinite(d.value_mm) or d.value_mm<=0
                or abs(d.value_mm-(upper-lower)/ppm)>0.5):
            continue
        # Dimension lines and witnesses must not simply be the wall ink.
        proof=set(d.dimension_line_observation_ids)|set(d.witness_observation_ids)
        if (not d.text_receipt_id or len(d.witness_observation_ids)<2
                or not d.dimension_line_observation_ids or proof.intersection(face_ids)):
            continue
        out.append(d)
    return out


def issue_native_wall_faces(source, wall_authority, scale_authority, selector):
    if (type(source) is not SourceVisibilityProducer
            or type(wall_authority) is not PhysicalWallCandidateAuthority
            or type(scale_authority) is not PhysicalScaleAuthority
            or type(selector) is not PhysicalWallCandidateSelector):
        raise TypeError("exact producer authorities required")
    scope=tuple(getattr(selector,k) for k in ("document_id","revision_id","source_sha256",
                 "snapshot_id","page_id","decision_scope_id"))
    doc,rev,sha,snap,page,decision=scope
    published=source.published_snapshot_for_revision(rev)
    if (published is None or (published.revision.document_id,published.revision.revision_id,
            published.revision.source_sha256,published.snapshot.snapshot_id)!=scope[:4]):
        return ()
    resolved=wall_authority.resolve_scope(selector)
    if (resolved.status is not Status.CORROBORATED or not resolved.scope_complete
            or resolved.scope_kind!="page" or decision!=f"wall-source:page-{page}"):
        return ()
    scale_selector=PhysicalScaleSelector(doc,rev,sha,snap,page,viewport_id=None)
    scale=scale_authority.resolve(scale_selector)
    if scale.status is not Status.CORROBORATED or scale.evidence is None:
        return ()
    ev=scale.evidence
    ppm=ev.points_per_mm
    if ev.selector!=scale_selector or not ev.record_id or not isfinite(ppm) or ppm<=0:
        return ()
    native={}
    for oid,obs in source.authority().authenticated_visible_observations(published):
        prefix="visible:segment:"
        if str(obs.page_id)!=page or not obs.source_primitive_ref.startswith(prefix):
            continue
        raw=obs.source_primitive_ref[len(prefix):]
        if raw in native:
            return ()
        native[raw]=(oid,tuple(float(v) for v in obs.geometry))
    dims=_trusted_native_dimensions_for_page(source,revision_id=rev,page_id=page,
                                            view_type="floor_plan")
    out=[]
    for record in resolved.records:
        w=record.wall_candidate
        if (not record.physical_identity.usable or w.status is not Status.CORROBORATED
                or w.representation!="double_line" or w.is_curved or len(w.centerline_pts)!=2):
            continue
        a,b=w.centerline_pts
        axis=0 if abs(a[0]-b[0])<=EPS else 1
        if abs(a[axis]-b[axis])>EPS:
            continue
        lo,hi=sorted((a[1-axis],b[1-axis]))
        if hi-lo<=EPS:
            continue
        first=_face(record,w.face_a_segment_ids,native,axis,lo,hi)
        second=_face(record,w.face_b_segment_ids or (),native,axis,lo,hi)
        if first is None or second is None or set(first[1])&set(second[1]):
            continue
        lower,upper=sorted((first[0],second[0]))
        if upper-lower<=EPS or abs((upper+lower)/2-a[axis])>EPS:
            continue
        face_ids=tuple(sorted(set(first[1]+second[1])))
        matched=_thickness_dimensions(dims,axis,lower,upper,lo,hi,ppm,face_ids)
        if len(matched)!=1:
            continue
        d=matched[0]
        proofs=tuple(sorted(set((d.text_observation_id,d.text_receipt_id,
                                *d.dimension_line_observation_ids,*d.witness_observation_ids))))
        payload=dict(scope=scope,wall_id=record.wall_candidate_id,axis="xy"[axis],
                     lower_pt=lower,upper_pt=upper,along_pt=(lo,hi),
                     thickness_mm=d.value_mm,points_per_mm=ppm,scale_record_id=ev.record_id,
                     dimension_id=d.dimension_id,source_face_observation_ids=face_ids,
                     dimension_observation_ids=proofs)
        out.append(NativeWallFaceReceipt(stable_contract_id("native_figured_wall_face",payload,
                                      digest_chars=32),**payload,_seal=_SEAL))
    return tuple(sorted(out,key=lambda r:r.wall_id))
