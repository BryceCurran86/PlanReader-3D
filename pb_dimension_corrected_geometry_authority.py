"""Replayable corrected geometry receipt; original source authority is immutable.

The receipt is minted only from native face producer output and independently
replayed dimension/room/opening authorities. No caller-supplied coordinates,
scale, anchors, or correction result can be promoted through this entry point.
This narrow producer supports complete page-scoped orthogonal room graphs.
"""
from dataclasses import dataclass, field
from math import isfinite
from pb_migration_contracts import EvidenceResolutionStatus as Status, stable_contract_id
from pb_dimension_native_wall_face_authority import issue_native_wall_faces, EPS
from pb_dimension_wall_position_correction import WallPosition, FiguredSpan, solve_wall_positions
from pb_dimension_room_junction_reconstruction import OwnedRing, OwnedRoom, reconstruct_rooms
from pb_dimension_opening_host_reconciliation import reconcile_opening_frames
from pb_cross_view_room_area_authority import _trusted_native_dimensions_for_page
from pb_source_room_face_authority import SourceRoomFaceAuthority, SourceRoomFaceSelector
from pb_opening_host_frame_authority import OpeningHostFrameAuthority
from pb_source_wall_topology_authority import build_source_wall_topology_authority

_SEAL=object()


@dataclass(frozen=True)
class CorrectedGeometryReceipt:
    record_id: str
    scope: tuple
    face_receipt_ids: tuple
    dimension_ids: tuple
    original_room_ids: tuple
    original_opening_frame_ids: tuple
    wall_positions_mm: tuple
    room_polygons_mm: tuple
    opening_origins_pt: tuple
    mm_per_pt: float
    room_edge_owners: tuple
    wall_translations_mm: tuple
    original_room_polygons_mm: tuple
    opening_plan_frames: tuple
    _seal: object=field(repr=False,compare=False)

    def __post_init__(self):
        if self._seal is not _SEAL:
            raise TypeError("producer-owned correction receipt required")


def _endpoint_matches(faces, axis, point):
    i=0 if axis=="x" else 1
    return [(f,side) for f in faces if f.axis==axis
            and f.along_pt[0]-EPS<=point[1-i]<=f.along_pt[1]+EPS
            for side in ("lower","upper")
            if abs(getattr(f,side+"_pt")-point[i])<=EPS]


def _owned_ring(record, faces, factor):
    pts=tuple(record.polygon_pdf_pts)
    if len(pts)>1 and pts[0]==pts[-1]:
        pts=pts[:-1]
    if len(pts)<4 or getattr(record, "interior_hole_rings_pdf_pts", ()):
        # No hole-owned correction is available in this producer yet.
        return None
    from shapely.geometry import Polygon
    original = Polygon(pts)
    if (not original.is_valid or not isfinite(record.area_page_pts2)
            or abs(original.area - record.area_page_pts2) > max(1e-6, original.area*1e-9)):
        return None
    by_edge={}
    for owner, edge in record.boundary_wall_edges:
        key=tuple(sorted(tuple(p) for p in edge))
        if key in by_edge:
            return None
        by_edge[key]=owner
    owners=[]
    for a,b in zip(pts,pts[1:]+pts[:1]):
        key=tuple(sorted((tuple(a),tuple(b))))
        owner=by_edge.get(key)
        if owner not in faces:
            return None
        owners.append(owner)
    if len(by_edge)!=len(owners):
        return None
    return OwnedRing(record.record_id,tuple(tuple(v*factor for v in p) for p in pts),
                     tuple(owners),record.record_id)


def issue_corrected_geometry(source, wall_authority, scale_authority, selector,
                             room_authority, opening_authority,
                             *, opening_selectors, opening_universe_authority,
                             opening_universe_selector, physical_opening_authority):
    """Recompute the full correction transaction from original producer lookups.

    No commercial quantities are issued here. Source authority remains
    immutable; consumers must independently replay this record before using it.
    """
    from pb_opening_universe_completeness_authority import OpeningUniverseCompletenessAuthority
    if (type(room_authority) is not SourceRoomFaceAuthority
            or type(opening_authority) is not OpeningHostFrameAuthority
            or type(opening_universe_authority) is not OpeningUniverseCompletenessAuthority):
        raise TypeError("exact producer-owned authorities required")
    scope=tuple(getattr(selector,k) for k in ("document_id","revision_id","source_sha256",
                "snapshot_id","page_id","decision_scope_id"))
    faces=issue_native_wall_faces(source,wall_authority,scale_authority,selector)
    walls_scope=wall_authority.resolve_scope(selector)
    if not faces or {f.wall_id for f in faces}!={r.wall_candidate_id for r in walls_scope.records}:
        return None
    factor=1/faces[0].points_per_mm
    if any(f.scope!=scope or f.points_per_mm!=faces[0].points_per_mm for f in faces):
        return None
    # Do not guess a fixed datum from wall ordering. Until an independent
    # absolute-position authority is available, exterior walls are retained
    # unchanged as the boundary of the correction transaction.
    topology=build_source_wall_topology_authority(wall_authority)
    from pb_wall_role_authority import WallRoleSelector
    walls=[]
    for f in faces:
        # The exact exterior selector is resolved against source topology,
        # never a tracer outer-bound flag or an unverified caller anchor.
        try:
            key=WallRoleSelector(document_id=scope[0],revision_id=scope[1],
                source_sha256=scope[2],snapshot_id=scope[3],page_id=scope[4],
                decision_scope_id=scope[5],physical_wall_id=f.wall_id)
            t=topology.get_evidence(key)
        except (TypeError,AttributeError):
            return None
        if t is None or t.is_ambiguous:
            return None
        anchor=t.evidence_id if t.bounds_exterior else ""
        walls.append(WallPosition(f.wall_id,f.axis,f.lower_pt*factor,
                                 f.upper_pt*factor,f.record_id,anchor))
    dims=_trusted_native_dimensions_for_page(source,revision_id=scope[1],
                                              page_id=scope[4],view_type="floor_plan")
    spans=[]
    for d in dims:
        if d.orientation not in ("horizontal","vertical") or d.value_mm<=0:
            continue
        axis="x" if d.orientation=="horizontal" else "y"
        i=0 if axis=="x" else 1
        a,b=sorted(d.endpoints_pt,key=lambda p:p[i])
        first,second=_endpoint_matches(faces,axis,a),_endpoint_matches(faces,axis,b)
        if len(first)!=1 or len(second)!=1 or first[0][0]==second[0][0]:
            continue
        f,side=first[0]
        g,other_side=second[0]
        if (len(d.witness_observation_ids) < 2 or not d.text_receipt_id
                or len(d.witness_observation_ids) != len(d.witness_geometries)):
            continue
        # Use actual source observation receipts, not synthetic endpoint IDs.
        # Each extension witness must independently intersect the bound face
        # and dimension endpoint along the perpendicular direction.
        def witness_ids(face, point):
            result = set()
            for oid, geom in zip(d.witness_observation_ids, d.witness_geometries):
                if not oid or len(geom) != 4 or not all(isfinite(v) for v in geom):
                    continue
                p, q = geom[:2], geom[2:]
                if (abs(p[i] - point[i]) <= EPS and abs(q[i] - point[i]) <= EPS
                        and min(p[1-i], q[1-i]) - EPS <= point[1-i] <= max(p[1-i], q[1-i]) + EPS
                        and max(min(p[1-i], q[1-i]), face.along_pt[0])
                            <= min(max(p[1-i], q[1-i]), face.along_pt[1]) + EPS):
                    result.add(oid)
            return result
        first_ids, second_ids = witness_ids(f, a), witness_ids(g, b)
        if len(first_ids) != 1 or len(second_ids) != 1 or first_ids & second_ids:
            continue
        spans.append(FiguredSpan(d.dimension_id,f.wall_id,side,g.wall_id,other_side,
                                 d.value_mm,next(iter(first_ids)),next(iter(second_ids))))
    result=solve_wall_positions(walls,spans,max_shift_mm=25.0)
    if result.rejected or not any(abs(v)>EPS for v in result.translations_mm.values()):
        return None
    rooms=room_authority.resolve_scope(SourceRoomFaceSelector(*scope))
    if rooms.status is not Status.CORROBORATED or not rooms.scope_complete:
        return None
    owned=[]
    for record in rooms.records:
        ring=_owned_ring(record,{f.wall_id:f for f in faces},factor)
        if ring is None:
            return None
        owned.append(OwnedRoom(record.record_id,ring))
    rebuilt=reconstruct_rooms(walls,result,owned)
    if rebuilt.status!="CANDIDATE":
        return None
    # Universe must be resolved by the existing producer, not a supplied count.
    universe=opening_universe_authority.resolve(opening_universe_selector)
    if (universe.status is not Status.CORROBORATED or universe.record is None
            or not universe.source_decode_complete or not universe.semantic_enumeration_complete
            or not universe.decision_scope_complete):
        return None
    u=universe.record
    if (u.document_id,u.revision_id,u.source_sha256,u.snapshot_id,u.decision_scope_id)!=(*scope[:4],scope[5]) or tuple(u.page_ids)!=(scope[4],):
        return None
    frames=[]
    for sel in opening_selectors:
        frame=opening_authority.resolve(sel)
        if frame.status is not Status.CORROBORATED or frame.evidence is None:
            return None
        frames.append(frame.evidence)
    # Completeness accounts for source observations, not physical identity IDs.
    # Replay every representative through the original existence authority.
    from pb_physical_opening_authority import PhysicalOpeningAuthority
    from pb_source_observation_authority import ObservationSelector
    if type(physical_opening_authority) is not PhysicalOpeningAuthority:
        return None
    representatives=tuple(u.accounted_source_observation_ids)
    if len(representatives)!=len(u.accounted_member_ids) or len(set(representatives))!=len(representatives):
        return None
    identities=[]
    for oid in representatives:
        proof=physical_opening_authority.prove_existence(ObservationSelector(
            document_id=scope[0],revision_id=scope[1],source_sha256=scope[2],
            snapshot_id=scope[3],observation_id=oid))
        record=proof.existence_record
        if (proof.status is not Status.CORROBORATED or record is None
                or (record.document_id,record.revision_id,record.source_sha256,
                    record.snapshot_id,str(record.page_id))!=scope[:5]
                or oid not in record.source_observation_ids):
            return None
        identities.append(record.record_id)
    if len(set(identities))!=len(identities) or set(identities)!={f.opening_identity_id for f in frames}:
        return None
    openings=reconcile_opening_frames(frames,walls,rebuilt,mm_per_pt=factor,
                                     expected_scope=scope,expected_opening_ids=identities)
    if openings is None:
        return None
    payload=dict(scope=scope,face_receipt_ids=tuple(sorted(f.record_id for f in faces)),
                 dimension_ids=tuple(sorted(s.observation_id for s in spans)),
                 original_room_ids=tuple(sorted(r.record_id for r in rooms.records)),
                 original_opening_frame_ids=tuple(sorted(f.record_id for f in frames)),
                 wall_positions_mm=tuple(sorted(rebuilt.wall_positions_mm.items())),
                 room_polygons_mm=tuple((k,v["shell_mm"],v["holes_mm"]) for k,v in sorted(rebuilt.rooms.items())),
                 mm_per_pt=factor,
                 room_edge_owners=tuple((r.room_id,r.shell.edge_wall_ids) for r in owned),
                 wall_translations_mm=tuple(sorted(result.translations_mm.items())),
                 original_room_polygons_mm=tuple((r.room_id,r.shell.vertices_mm) for r in owned),
                 opening_plan_frames=tuple((k,v.host_member_ids,v.origin_pt,v.axis_unit,v.u0_pt,v.u1_pt) for k,v in sorted(openings.items())),
                 opening_origins_pt=tuple((k,v.origin_pt,v.u0_pt,v.u1_pt) for k,v in sorted(openings.items())))
    return CorrectedGeometryReceipt(stable_contract_id("corrected_dimension_geometry",payload,
                                    digest_chars=32),**payload,_seal=_SEAL)
