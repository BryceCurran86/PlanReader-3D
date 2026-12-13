"""COM07: verify ≥11 mm flooring allowance on applicable finished-face boundaries.

Owner CU67: inside plasterboard face plus at least 11 mm applicable allowance;
shared different finishes meet beneath a closed door without gaps or overlap.

Verification / candidate geometry only — never FIRM measurement authority.
"""
from __future__ import annotations

import math
from typing import Any, Mapping, Sequence

from shapely.geometry import LineString, Polygon, box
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
    meet_tol_pt = float(meet_tolerance_mm) / mm_per

    # Optional: finished faces must sit at least allowance_pt inside structural
    # inside-face envelopes when those envelopes are supplied.
    structural = []
    for ring in structural_inside_face_rings_pdf_pts:
        poly = _poly(ring)
        if poly is None:
            return _deny(
                lane="cursor_com07_flooring_allowance",
                status="ABSTAINED",
                reason="invalid_structural_inside_face_ring",
            )
        structural.append(poly)

    clearance_rows = []
    if structural:
        host = unary_union(structural)
        eroded = host.buffer(-allowance_pt)
        if eroded.is_empty:
            return _deny(
                lane="cursor_com07_flooring_allowance",
                status="ABSTAINED",
                reason="structural_face_too_narrow_for_allowance",
                allowance_mm=float(allowance_mm),
            )
        for fid, face in zip(ids, faces):
            # covers() includes the exact allowance inset boundary.
            if not eroded.covers(face):
                clearance_rows.append(
                    {
                        "finish_id": fid,
                        "status": "ABSTAINED",
                        "reason": "finished_face_inside_allowance_not_verified",
                    }
                )
            else:
                clearance_rows.append(
                    {
                        "finish_id": fid,
                        "status": "CANDIDATE",
                        "reason": "finished_face_clears_owner_flooring_allowance",
                    }
                )
        if any(row["status"] != "CANDIDATE" for row in clearance_rows):
            return _deny(
                lane="cursor_com07_flooring_allowance",
                status="ABSTAINED",
                reason="flooring_allowance_clearance_unresolved",
                allowance_mm=float(allowance_mm),
                mm_per_pt=mm_per,
                clearance_rows=tuple(clearance_rows),
            )

    meeting_rows = []
    for doorway in shared_doorway_boxes_pdf_pts:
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
