"""COM07: verify ≥11 mm flooring allowance on applicable finished-face boundaries.

Owner CU67: inside plasterboard face plus at least 11 mm applicable allowance;
shared different finishes meet beneath a closed door without gaps or overlap.

Verification / candidate geometry only — never FIRM measurement authority.
"""
from __future__ import annotations

import math
from typing import Any, Mapping, Sequence

from shapely.geometry import LineString, Point, Polygon, box
from shapely.ops import unary_union

# CU67 owner flooring allowance (mm past inside plasterboard finished face).
OWNER_FLOORING_ALLOWANCE_MM = 11.0
_DENY = {
    "measurement_authorized": False,
    "commercial_publishable": False,
    "takeoff_eligible": False,
    "prediction_input": False,
    "invents_floor_geometry": False,
}


def _deny(**extra: Any) -> dict[str, Any]:
    out = dict(_DENY)
    out.update(extra)
    return out


def _poly(ring: Sequence[Sequence[float]]) -> Polygon | None:
    try:
        pts = [(float(x), float(y)) for x, y in ring]
        if len(pts) >= 2 and pts[0] == pts[-1]:
            pts = pts[:-1]
        shape = Polygon(pts)
        if shape.is_valid and shape.area > 0 and math.isfinite(shape.area):
            return shape
    except (TypeError, ValueError):
        return None
    return None


def _shared_door_edge(
    a: Polygon,
    b: Polygon,
    doorway: Sequence[float] | None,
    *,
    tolerance_pt: float,
) -> LineString | None:
    """Return the shared finish edge under a closed door, if uniquely present."""
    inter = a.boundary.intersection(b.boundary)
    if inter.is_empty:
        return None
    if doorway is not None and len(doorway) == 4:
        door = box(*[float(v) for v in doorway])
        inter = inter.intersection(door.buffer(tolerance_pt))
        if inter.is_empty:
            return None
    geoms = []
    if inter.geom_type == "LineString":
        geoms = [inter]
    elif inter.geom_type == "MultiLineString":
        geoms = list(inter.geoms)
    elif inter.geom_type == "GeometryCollection":
        geoms = [g for g in inter.geoms if g.geom_type == "LineString" and g.length > 0]
    lines = [g for g in geoms if g.length > tolerance_pt]
    if len(lines) != 1:
        return None
    return lines[0]


def verify_flooring_allowance_boundaries(
    *,
    finished_face_rings_pdf_pts: Sequence[Sequence[Sequence[float]]],
    mm_per_pt: float | None,
    flooring_rings_pdf_pts: Sequence[Sequence[Sequence[float]]] = (),
    finish_ids: Sequence[str] = (),
    shared_doorway_boxes_pdf_pts: Sequence[Sequence[float]] = (),
    structural_inside_face_rings_pdf_pts: Sequence[Sequence[Sequence[float]]] = (),
    allowance_mm: float = OWNER_FLOORING_ALLOWANCE_MM,
    meet_tolerance_mm: float = 0.5,
) -> dict[str, Any]:
    """Verify allowance offset and closed-door finish meetings.

    ``mm_per_pt`` must be caller-supplied from independent scale authority.
    """
    if type(allowance_mm) not in (int, float) or not math.isfinite(float(allowance_mm)) or float(allowance_mm) < 11.0:
        return _deny(
            lane="cursor_com07_flooring_allowance",
            status="ABSTAINED",
            reason="allowance_mm_below_owner_minimum_11",
            allowance_mm=allowance_mm,
        )
    if mm_per_pt is None or type(mm_per_pt) not in (int, float) or not math.isfinite(float(mm_per_pt)) or float(mm_per_pt) <= 0:
        return _deny(
            lane="cursor_com07_flooring_allowance",
            status="ABSTAINED",
            reason="independent_scale_mm_per_pt_unavailable",
        )
    faces = []
    for ring in finished_face_rings_pdf_pts:
        poly = _poly(ring)
        if poly is None:
            return _deny(
                lane="cursor_com07_flooring_allowance",
                status="ABSTAINED",
                reason="invalid_finished_face_ring",
            )
        faces.append(poly)
    if len(faces) < 1:
        return _deny(
            lane="cursor_com07_flooring_allowance",
            status="ABSTAINED",
            reason="no_finished_face_rings",
        )

    ids = tuple(str(x) for x in finish_ids) if finish_ids else tuple(f"finish-{i}" for i in range(len(faces)))
    if len(ids) != len(faces) or len(set(ids)) != len(ids):
        return _deny(
            lane="cursor_com07_flooring_allowance",
            status="ABSTAINED",
            reason="finish_id_lineage_unresolved",
        )

    mm_per = float(mm_per_pt)
    allowance_pt = float(allowance_mm) / mm_per
    if (type(meet_tolerance_mm) not in (int, float)
            or not math.isfinite(meet_tolerance_mm) or not 0 <= meet_tolerance_mm <= .5):
        return _deny(lane="cursor_com07_flooring_allowance", status="ABSTAINED",
                     reason="invalid_meeting_tolerance")
    meet_tol_pt = float(meet_tolerance_mm) / mm_per

    # The original finished plasterboard faces are the reference, not
    # the proposed flooring. Require an independently supplied flooring
    # footprint; do not infer compliance from an inset or a nominal number.
    if len(flooring_rings_pdf_pts) != len(faces):
        return _deny(lane="cursor_com07_flooring_allowance", status="ABSTAINED",
                     reason="independent_flooring_coverage_unavailable")
    reference_faces = tuple(faces)
    faces = [_poly(ring) for ring in flooring_rings_pdf_pts]
    if any(face is None for face in faces):
        return _deny(lane="cursor_com07_flooring_allowance", status="ABSTAINED",
                     reason="invalid_flooring_coverage_ring")
    for i, face in enumerate(faces):
        if any(face.intersection(other).area > 1e-9 for other in faces[i+1:]):
            return _deny(lane="cursor_com07_flooring_allowance", status="ABSTAINED",
                         reason="competing_flooring_coverage")
    doors = []
    for raw in shared_doorway_boxes_pdf_pts:
        try:
            bounds = tuple(float(v) for v in raw)
            if (len(bounds) != 4 or not all(map(math.isfinite, bounds))
                    or bounds[0] >= bounds[2] or bounds[1] >= bounds[3]):
                raise ValueError
            doors.append(box(*bounds))
        except (TypeError, ValueError):
            return _deny(lane="cursor_com07_flooring_allowance", status="ABSTAINED",
                         reason="invalid_shared_doorway_box")
    door_union = unary_union(doors)
    coverage = unary_union(faces)
    structural = [_poly(ring) for ring in structural_inside_face_rings_pdf_pts]
    if any(p is None for p in structural):
        return _deny(lane="cursor_com07_flooring_allowance", status="ABSTAINED",
                     reason="invalid_structural_inside_face_ring")
    if structural and not unary_union(structural).buffer(1e-9).covers(coverage):
        return _deny(lane="cursor_com07_flooring_allowance", status="ABSTAINED",
                     reason="flooring_exceeds_independent_host_envelope")
    clearance_rows = []
    for fid, reference, face in zip(ids, reference_faces, faces):
        # Extend OUTWARD from the actual finished plasterboard face.
        # The only exception is an explicitly supplied doorway meeting
        # region, where the combined adjacent finishes must cover the area.
        required = reference.buffer(allowance_pt, join_style=2)
        ordinary = required.difference(door_union)
        shared = required.intersection(door_union)
        if (not face.buffer(1e-9).covers(ordinary)
                or not coverage.buffer(1e-9).covers(shared)
                or not face.buffer(1e-9).covers(reference.difference(door_union))):
            return _deny(lane="cursor_com07_flooring_allowance", status="ABSTAINED",
                         reason="flooring_outward_allowance_unresolved",
                         finish_id=fid, allowance_mm=float(allowance_mm))
        clearance_rows.append({"finish_id": fid, "status": "CANDIDATE",
                               "reason": "flooring_covers_outward_finished_face_allowance"})
    meeting_rows = []
    for doorway in shared_doorway_boxes_pdf_pts:
        # A touching edge somewhere inside the aperture is insufficient.
        # The entire doorway must be covered, including its wall depth.
        if not coverage.buffer(1e-9).covers(box(*doorway)):
            return _deny(lane="cursor_com07_flooring_allowance",status="ABSTAINED",
                         reason="bare_floor_within_closed_door_aperture")
        if doorway is None or len(doorway) != 4:
            return _deny(
                lane="cursor_com07_flooring_allowance",
                status="ABSTAINED",
                reason="invalid_shared_doorway_box",
            )
        matches = []
        for i, a in enumerate(faces):
            for j in range(i + 1, len(faces)):
                edge = _shared_door_edge(a, faces[j], doorway, tolerance_pt=max(meet_tol_pt, 1e-3))
                if edge is not None:
                    matches.append((ids[i], ids[j], edge.length))
        if len(matches) != 1:
            meeting_rows.append(
                {
                    "doorway_box_pdf_pts": tuple(float(v) for v in doorway),
                    "status": "ABSTAINED",
                    "reason": (
                        "shared_finish_edge_under_closed_door_unresolved"
                        if not matches
                        else "ambiguous_shared_finish_edge_under_closed_door"
                    ),
                }
            )
            continue
        # Gap / overlap: faces should touch along the edge without interior overlap.
        a_id, b_id, edge_len = matches[0]
        id_to_face = dict(zip(ids, faces))
        a = id_to_face[a_id]
        b = id_to_face[b_id]
        overlap_area = a.intersection(b).area
        gap = a.distance(b)
        if overlap_area > meet_tol_pt * meet_tol_pt:
            meeting_rows.append(
                {
                    "doorway_box_pdf_pts": tuple(float(v) for v in doorway),
                    "finish_ids": (a_id, b_id),
                    "status": "ABSTAINED",
                    "reason": "finish_overlap_under_closed_door",
                    "overlap_area_pt2": overlap_area,
                }
            )
        elif gap > meet_tol_pt:
            meeting_rows.append(
                {
                    "doorway_box_pdf_pts": tuple(float(v) for v in doorway),
                    "finish_ids": (a_id, b_id),
                    "status": "ABSTAINED",
                    "reason": "finish_gap_under_closed_door",
                    "gap_pt": gap,
                }
            )
        else:
            meeting_rows.append(
                {
                    "doorway_box_pdf_pts": tuple(float(v) for v in doorway),
                    "finish_ids": (a_id, b_id),
                    "status": "CANDIDATE",
                    "reason": "shared_finishes_meet_beneath_closed_door",
                    "shared_edge_length_pt": edge_len,
                }
            )

    if shared_doorway_boxes_pdf_pts and any(row["status"] != "CANDIDATE" for row in meeting_rows):
        return _deny(
            lane="cursor_com07_flooring_allowance",
            status="ABSTAINED",
            reason="closed_door_finish_meeting_unresolved",
            allowance_mm=float(allowance_mm),
            mm_per_pt=mm_per,
            clearance_rows=tuple(clearance_rows),
            meeting_rows=tuple(meeting_rows),
        )

    return _deny(
        lane="cursor_com07_flooring_allowance",
        status="CANDIDATE",
        reason="flooring_allowance_boundaries_verified_for_commercial_review",
        allowance_mm=float(allowance_mm),
        mm_per_pt=mm_per,
        allowance_pt=allowance_pt,
        finish_count=len(faces),
        clearance_rows=tuple(clearance_rows),
        meeting_rows=tuple(meeting_rows),
    )


def derive_flooring_installation_coverage(*, finished_face_rings_pdf_pts,
        finish_ids, mm_per_pt, allowed_installation_rings_pdf_pts,
        closed_door_thresholds=(), allowance_mm=OWNER_FLOORING_ALLOWANCE_MM):
    """Owner-rule installation geometry, separate from clear room measurements.

    Requires independently resolved finished faces, the complete permissible
    installation envelope, and exact closed-door threshold geometry. A threshold
    includes the actual aperture polygon, the independently authenticated
    closed leaf line, and the two surface IDs. No wall-centre assumption,
    clipping away of the mandatory allowance, or unallocated doorway is allowed.
    Caller must resolve the source evidence; this geometry helper cannot certify
    that supplied rings are original source observations.
    """
    from shapely.ops import split
    def fail(reason):
        return _deny(lane="cursor_com07_flooring_installation",status="ABSTAINED",reason=reason)
    if (type(mm_per_pt) not in (int,float) or not math.isfinite(mm_per_pt) or mm_per_pt<=0
            or type(allowance_mm) not in (int,float) or not math.isfinite(allowance_mm)
            or allowance_mm<OWNER_FLOORING_ALLOWANCE_MM):
        return fail("independent_scale_or_owner_allowance_unavailable")
    ids=tuple(finish_ids)
    refs=tuple(_poly(r) for r in finished_face_rings_pdf_pts)
    hosts=tuple(_poly(r) for r in allowed_installation_rings_pdf_pts)
    if (not refs or len(ids)!=len(refs) or len(set(ids))!=len(ids)
            or any(type(i) is not str or not i.strip() for i in ids)
            or not hosts or any(p is None for p in (*refs,*hosts))):
        return fail("independent_finished_faces_or_installation_host_unavailable")
    if any(a.intersection(b).area>1e-9 for i,a in enumerate(refs) for b in refs[i+1:]):
        return fail("finished_face_ownership_overlap")
    host=unary_union(hosts)
    offset=allowance_mm/mm_per_pt
    required={i:p.buffer(offset,join_style=2) for i,p in zip(ids,refs)}
    ref_by_id=dict(zip(ids,refs))
    installed=dict(required)
    used_apertures=[]
    used_ids=set()
    door_proofs=[]
    for door in closed_door_thresholds:
        try:
            opening_id=door["opening_id"]
            owners=tuple(door["finish_ids"])
            aperture=_poly(door["aperture_ring_pdf_pts"])
            endpoints=tuple(tuple(float(v) for v in pt) for pt in door["closed_leaf_line_pdf_pts"])
            evidence=tuple(door["source_evidence_ids"])
            line=LineString(endpoints)
        except (KeyError,TypeError,ValueError):
            return fail("invalid_closed_door_source_geometry")
        if (type(opening_id) is not str or not opening_id or opening_id in used_ids
                or len(owners)!=2 or owners[0]==owners[1] or not set(owners)<=set(ids)
                or not evidence or any(type(e) is not str or not e for e in evidence)
                or aperture is None or len(endpoints)!=2 or not line.is_valid
                or line.length<=0 or not host.covers(aperture)
                or not aperture.covers(line) or not all(aperture.boundary.distance(
                    Point(pt))<=1e-8 for pt in endpoints)
                or any(aperture.intersection(p).area>1e-9 for p in used_apertures)):
            return fail("closed_door_line_or_ownership_unresolved")
        parts=tuple(split(aperture,line).geoms)
        # A real door can close flush with one finished wall face.
        # In that case the entire aperture belongs to the opposite finish.
        # Prove both adjacent owners and the exact seam; do not invent a
        # tiny artificial sliver to make an interior split possible.
        boundary_leaf=aperture.boundary.covers(line)
        mapping={}
        if boundary_leaf:
            if len(parts)!=1:
                return fail("closed_leaf_boundary_conflict")
            flush=[i for i in owners if ref_by_id[i].boundary.covers(line)]
            if len(flush)!=1:
                return fail("closed_door_flush_face_unresolved")
            other=next(i for i in owners if i!=flush[0])
            if (ref_by_id[other].boundary.intersection(aperture.boundary.difference(line)).length<=1e-8
                    or ref_by_id[other].intersection(line).length>1e-8
                    or any(ref_by_id[i].intersection(aperture).area>1e-9 for i in owners)):
                return fail("closed_door_adjacent_finished_face_unresolved")
            mapping={flush[0]:Polygon(),other:aperture}
        else:
            if len(parts)!=2 or any(p.geom_type!="Polygon" for p in parts):
                return fail("closed_leaf_does_not_split_full_aperture")
            # The correct piece is the one adjoining the corresponding
            # original finished face, not a centroid or wall centre.
            for part in parts:
                hits=[i for i in owners if part.boundary.intersection(ref_by_id[i].boundary).length>1e-8
                      or part.intersection(ref_by_id[i]).area>1e-9]
                if len(hits)!=1 or hits[0] in mapping:
                    return fail("closed_door_adjacent_finished_face_unresolved")
                mapping[hits[0]]=part
            if set(mapping)!=set(owners):
                return fail("closed_door_adjacent_finished_face_unresolved")
        for owner in owners:
            installed[owner]=installed[owner].difference(aperture).union(mapping[owner])
        used_apertures.append(aperture);used_ids.add(opening_id)
        door_proofs.append({"opening_id":opening_id,"finish_ids":owners,
                            "closed_leaf_line_pdf_pts":endpoints,
                            "aperture_ring_pdf_pts":tuple(aperture.exterior.coords),
                            "source_evidence_ids":evidence})
    union=unary_union(tuple(installed.values()))
    if not host.buffer(1e-9).covers(union):
        return fail("required_outward_allowance_exceeds_proven_host")
    for i,owner in enumerate(ids):
        shape=installed[owner]
        if (shape.geom_type!="Polygon" or shape.interiors or not shape.is_valid
                or any(shape.intersection(installed[other]).area>1e-9 for other in ids[i+1:])):
            return fail("installation_overlap_or_unresolved_shape")
        applicable=required[owner].difference(unary_union(used_apertures))
        if not shape.buffer(1e-9).covers(applicable):
            return fail("required_outward_allowance_uncovered")
    for proof,aperture in zip(door_proofs,used_apertures):
        a,b=(installed[i] for i in proof["finish_ids"])
        # A seam continuing beneath the adjacent wall can touch the
        # jamb perimeter. Only the shared edge INSIDE the aperture must
        # coincide exactly with the independently proven closed leaf.
        line=LineString(proof["closed_leaf_line_pdf_pts"])
        common=a.boundary.intersection(b.boundary).intersection(aperture)
        shared=(common.intersection(line) if aperture.boundary.covers(line)
                else common.difference(aperture.boundary))
        if (not union.buffer(1e-9).covers(aperture)
                or not shared.buffer(1e-9).covers(line)
                or shared.difference(line.buffer(1e-9)).length>1e-8):
            return fail("closed_door_gap_overlap_or_inexact_leaf_line")
    return _deny(lane="cursor_com07_flooring_installation",status="CANDIDATE",
        reason="owner_allowance_installation_geometry_resolved",
        allowance_mm=allowance_mm,mm_per_pt=mm_per_pt,
        finish_ids=ids,door_proofs=tuple(door_proofs),
        flooring_rings_pdf_pts=tuple(tuple(installed[i].exterior.coords) for i in ids),
        installed_area_m2=tuple(installed[i].area*mm_per_pt**2/1e6 for i in ids),
        clear_area_m2=tuple(ref_by_id[i].area*mm_per_pt**2/1e6 for i in ids))
