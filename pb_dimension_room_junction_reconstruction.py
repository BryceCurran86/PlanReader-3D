"""DH04: atomic reconstruction of an existing orthogonal wall/room graph.

Only existing, explicitly owned edges are moved. No proximity-based owners,
new walls, missing junctions or inferred room closures are introduced.
This is a geometry kernel; caller must independently authenticate input
receipts and reissue source-bound physical authority before publication.
"""
from dataclasses import dataclass
from math import isfinite
from shapely.geometry import Polygon
from pb_dimension_wall_position_correction import CorrectionResult, WallPosition


@dataclass(frozen=True)
class OwnedRing:
    ring_id: str
    vertices_mm: tuple
    edge_wall_ids: tuple
    receipt: str


@dataclass(frozen=True)
class OwnedRoom:
    room_id: str
    shell: OwnedRing
    holes: tuple = ()


@dataclass(frozen=True)
class Reconstruction:
    status: str
    reason: str
    rooms: dict
    wall_positions_mm: dict


def reconstruct_rooms(walls, correction, rooms, *, tolerance_mm=0.1,
                      max_vertex_shift_mm=35.0):
    """Re-intersect adjacent translated wall faces; fail atomically on conflict.

    Inputs are existing topology in a common authenticated metric frame.
    Only orthogonal, entirely wall-owned rings are supported. Openings and
    non-wall-owned boundaries must be reconciled upstream or abstain.
    """
    def fail(reason):
        return Reconstruction("ABSTAINED", reason, {}, {})
    if (type(correction) is not CorrectionResult or correction.rejected
            or not correction.translations_mm):
        return fail("correction_unavailable_or_conflicted")
    if not (isfinite(tolerance_mm) and isfinite(max_vertex_shift_mm)
            and 0 < tolerance_mm <= max_vertex_shift_mm):
        return fail("invalid_limits")
    walls, rooms = tuple(walls), tuple(rooms)
    by_id = {w.wall_id: w for w in walls}
    if len(by_id) != len(walls) or not rooms:
        return fail("duplicate_or_missing_topology")
    if len({r.room_id for r in rooms}) != len(rooms):
        return fail("duplicate_room")
    shifts = correction.translations_mm
    if set(shifts) != set(correction.corrected_positions_mm) or not set(shifts) <= set(by_id):
        return fail("unknown_correction_owner")
    positions = {}
    for key, w in by_id.items():
        if (type(w) is not WallPosition or not w.physical_receipt
                or w.axis not in ("x", "y") or not all(isfinite(v) for v in (w.lower_mm, w.upper_mm))
                or w.lower_mm >= w.upper_mm):
            return fail("invalid_wall")
        d = shifts.get(key, 0.0)
        if not isfinite(d) or abs(d) > max_vertex_shift_mm or (w.anchor_receipt and d != 0):
            return fail("invalid_shift")
        expected = (w.lower_mm + d, w.upper_mm + d)
        if key in shifts and correction.corrected_positions_mm[key] != expected:
            return fail("correction_position_mismatch")
        positions[key] = expected
    seen = set()
    owners_used = set()
    junctions = {}

    def ring_points(ring):
        if not ring.receipt or not ring.ring_id or ring.ring_id in seen:
            raise ValueError("invalid_ring_identity")
        seen.add(ring.ring_id)
        pts = tuple(tuple(p) for p in ring.vertices_mm)
        n = len(pts)
        if n < 4 or n != len(ring.edge_wall_ids) or len(set(pts)) != n:
            raise ValueError("invalid_ring")
        if any(len(p) != 2 or not all(isfinite(v) for v in p) for p in pts):
            raise ValueError("invalid_vertex")
        lines = []
        for i, key in enumerate(ring.edge_wall_ids):
            w = by_id.get(key)
            if w is None:
                raise ValueError("unresolved_edge_owner")
            owners_used.add(key)
            a, b = pts[i], pts[(i+1)%n]
            axis = 0 if w.axis == "x" else 1
            if abs(a[axis]-b[axis]) > tolerance_mm or abs(a[1-axis]-b[1-axis]) <= tolerance_mm:
                raise ValueError("edge_orientation_conflict")
            matches = [j for j, face in enumerate((w.lower_mm,w.upper_mm))
                       if abs(a[axis]-face) <= tolerance_mm and abs(b[axis]-face) <= tolerance_mm]
            if len(matches) != 1:
                raise ValueError("edge_face_unbound")
            lines.append((axis, positions[key][matches[0]]))
        rebuilt = []
        for i, p in enumerate(pts):
            a, b = lines[i-1], lines[i]
            if a[0] == b[0]:
                if abs(a[1]-b[1]) > tolerance_mm:
                    raise ValueError("parallel_junction_conflict")
                q = list(p)
                q[a[0]] = a[1]
                q = tuple(q)
            else:
                q = (a[1],b[1]) if a[0] == 0 else (b[1],a[1])
            if sum((x-y)**2 for x,y in zip(p,q))**0.5 > max_vertex_shift_mm:
                raise ValueError("vertex_shift_exceeds_limit")
            if p in junctions and junctions[p] != q:
                raise ValueError("shared_junction_conflict")
            junctions[p] = q
            rebuilt.append(q)
        for i in range(n):
            p,q = pts[i],pts[(i+1)%n]
            u,v = rebuilt[i],rebuilt[(i+1)%n]
            axis = 1-lines[i][0]
            if (q[axis]-p[axis])*(v[axis]-u[axis]) <= 0:
                raise ValueError("edge_collapsed_or_reversed")
        return tuple(rebuilt)

    originals, corrected, output = {}, {}, {}
    try:
        for room in rooms:
            shell = ring_points(room.shell)
            holes = tuple(ring_points(h) for h in room.holes)
            old = Polygon(room.shell.vertices_mm, [h.vertices_mm for h in room.holes])
            new = Polygon(shell, holes)
            if not old.is_valid or not new.is_valid or min(old.area,new.area) <= 0:
                return fail("invalid_room_polygon")
            originals[room.room_id], corrected[room.room_id] = old,new
            output[room.room_id] = {"shell_mm": shell, "holes_mm": holes}
    except (ValueError, TypeError, IndexError) as exc:
        return fail(str(exc))
    if not {k for k,d in shifts.items() if d != 0} <= owners_used:
        return fail("moved_wall_not_in_room_graph")
    keys = sorted(output)
    for i,a in enumerate(keys):
        for b in keys[i+1:]:
            if (originals[a].intersection(originals[b]).area > tolerance_mm**2
                    or corrected[a].intersection(corrected[b]).area > tolerance_mm**2):
                return fail("room_overlap")
    return Reconstruction("CANDIDATE", "junctions_rebuilt_pending_authority",
                          output, positions)
