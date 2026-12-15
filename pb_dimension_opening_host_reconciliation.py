"""Reconcile existing opening host frames with DH03/DH04 wall translations.

Returns derived frame proposals, never mutates or reuses a sealed source
receipt as authority for changed geometry. Whole-wall membership must agree
on a single translation and all frames must belong to the same source scope.
"""
from dataclasses import dataclass
from math import isfinite
from pb_opening_host_frame_authority import OpeningHostFrameEvidence


@dataclass(frozen=True)
class OpeningPlacement:
    opening_identity_id: str
    original_frame_record_id: str
    host_member_ids: tuple
    origin_pt: tuple
    axis_unit: tuple
    normal_unit: tuple
    u0_pt: float
    u1_pt: float
    wall_thickness_pt: float


def reconcile_opening_frames(frames, walls, reconstruction, *, mm_per_pt,
                             expected_scope, expected_opening_ids):
    """Return all placements or abstain atomically (None).

    Frames must have been replayed by the caller's original source authority.
    Only rigid normal translations are supported; along-wall lengths and
    opening offsets are preserved. No partial opening universe is accepted.
    """
    if reconstruction.status != "CANDIDATE" or not isfinite(mm_per_pt) or mm_per_pt <= 0:
        return None
    walls = tuple(walls)
    by_id = {w.wall_id: w for w in walls}
    if len(by_id) != len(walls) or set(reconstruction.wall_positions_mm) != set(by_id):
        return None
    frames = tuple(frames)
    expected = tuple(expected_opening_ids)
    if len(set(expected)) != len(expected):
        return None
    out = {}
    for frame in frames:
        if type(frame) is not OpeningHostFrameEvidence:
            return None
        selector = frame.selector
        scope = tuple(getattr(selector, k) for k in (
            "document_id", "revision_id", "source_sha256", "snapshot_id",
            "page_id", "decision_scope_id"))
        oid = frame.opening_identity_id
        if (scope != tuple(expected_scope) or not all(scope)
                or oid != selector.opening_identity_id or oid in out
                or not frame.record_id or not frame.host_binding_record_id
                or not frame.source_observation_ids or frame.coordinate_unit != "pdf_point"):
            return None
        ids = tuple(frame.whole_wall_candidate_ids)
        if not ids or len(set(ids)) != len(ids) or not set(ids) <= set(by_id):
            return None
        offsets = set()
        for key in ids:
            w = by_id[key]
            lo, hi = reconstruction.wall_positions_mm[key]
            delta = lo - w.lower_mm
            if not isfinite(delta) or abs((hi-w.upper_mm)-delta) > 1e-6:
                return None
            if w.axis == "x":
                offsets.add((delta/mm_per_pt, 0.0))
            elif w.axis == "y":
                offsets.add((0.0, delta/mm_per_pt))
            else:
                return None
        if len(offsets) != 1:
            return None
        dx, dy = next(iter(offsets))
        axis, normal = frame.axis_unit, frame.normal_unit
        if (len(axis) != 2 or len(normal) != 2 or len(frame.origin_pt) != 2
                or not all(isfinite(v) for v in (*axis,*normal,*frame.origin_pt,
                                                frame.u0_pt,frame.u1_pt,frame.wall_thickness_pt))
                or abs(sum(v*v for v in axis)-1) > 1e-6
                or abs(sum(v*v for v in normal)-1) > 1e-6
                or abs(sum(a*b for a,b in zip(axis,normal))) > 1e-6
                or abs(dx*axis[0]+dy*axis[1]) > 1e-6
                or frame.wall_thickness_pt <= 0 or frame.u0_pt < 0
                or frame.u1_pt <= frame.u0_pt or frame.whole_wall_length_pt is None
                or not isfinite(frame.whole_wall_length_pt)
                or frame.u1_pt > frame.whole_wall_length_pt):
            return None
        out[oid] = OpeningPlacement(oid, frame.record_id, ids,
            (frame.origin_pt[0]+dx, frame.origin_pt[1]+dy), axis, normal,
            frame.u0_pt, frame.u1_pt, frame.wall_thickness_pt)
    return out if set(out) == set(expected) else None
