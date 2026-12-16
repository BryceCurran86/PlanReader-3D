"""Candidate-only hash correction through the existing canonical barrier hook.

The original trace and source receipts are immutable. This opt-in geometry
preview may translate an unambiguous internal rectangular strip, then re-form
rooms using the existing tracer. It refuses lost joins, affected apertures,
changed room identity correspondence or unresolved opening evidence.
"""
from dataclasses import replace
from math import isfinite
from shapely.affinity import translate
from shapely.geometry import Polygon
from pb_user_assisted_review_topology import BarrierRecorder, _piece_key
from pb_dimension_wall_position_review import propose_stage_wall_positions


def reconstruct_hash_geometry(stage, original, recorder, outer_polygon, rerun):
    def fail(reason):
        return {"status": "ABSTAINED", "reason": reason,
                "source_trace_unchanged": True, "takeoff_eligible": False}
    proposal = propose_stage_wall_positions(stage, recorder.strips, allow_registered_companions=True)
    if proposal["rejected"]:
        return fail("wall_dimension_component_conflict")
    factor = stage.get("scale", {}).get("mm_per_pt")
    if not isinstance(factor, (float, int)) or not isfinite(factor) or factor <= 0:
        return fail("scale_unavailable")
    shifts = {k: v for k, v in proposal["translations_mm"].items() if abs(v) > 0.1}
    if not shifts:
        return fail("no_nonzero_wall_correction")
    outer = Polygon(outer_polygon)
    if outer.is_empty or not outer.is_valid:
        return fail("exterior_boundary_unresolved")
    if original.unresolved_gap_count:
        return fail("unresolved_wall_gap_requires_native_recovery")
    keys = {str(k): k for k in recorder.strips}
    if not set(shifts) <= set(keys):
        return fail("unknown_wall_owner")
    moved = {}
    for name, mm in shifts.items():
        key = keys[name]
        poly = recorder.strips[key]
        x0, y0, x1, y1 = poly.bounds
        d = mm / factor
        dx, dy = (d, 0) if x1-x0 < y1-y0 else (0, d)
        new = translate(poly, xoff=dx, yoff=dy)
        # Never move perimeter, aperture or aperture-host geometry in this
        # candidate route. The sealed opening correction producer is separate.
        paths = set(recorder.recovered_strip_paths.get(key, (key[0],)))
        if (not outer.contains(poly) or not outer.contains(new)
                or outer.boundary.distance(poly) <= abs(d)+0.05
                or outer.boundary.distance(new) <= 0.05
                or any(paths.intersection(c.wall_path_indices) for c in original.closures)
                or any(poly.distance(p) <= abs(d)+0.05 or new.distance(p) <= 0.05
                       for p in recorder.closures.values())):
            return fail("exterior_or_opening_host_correction_requires_separate_authority")
        moved[key] = new
    # Every existing join must remain connected; no new joins with unrelated
    # strips/fills. Re-form intersections using the existing topology builder.
    for key, new in moved.items():
        old = recorder.strips[key]
        for other_key, other in recorder.strips.items():
            if key == other_key:
                continue
            updated = moved.get(other_key, other)
            if (old.distance(other) <= 0.01) != (new.distance(updated) <= 0.01):
                return fail("wall_junction_connectivity_changed")
        for fill in recorder.fills.values():
            if (old.distance(fill) <= 0.01) != (new.distance(fill) <= 0.01):
                return fail("wall_fill_junction_connectivity_changed")
    applied = set()
    corrected = BarrierRecorder()
    def barrier_hook(view):
        strips = []
        for strip in view.strips:
            key = _piece_key(strip.path_index, strip.polygon)
            if key in moved:
                poly = moved[key]
                strip = replace(strip, x0=poly.bounds[0], y0=poly.bounds[1],
                                x1=poly.bounds[2], y1=poly.bounds[3], polygon=poly)
                applied.add(key)
            strips.append(strip)
        return corrected(replace(view, strips=tuple(strips)))
    candidate = rerun(barrier_hook)
    if applied != set(moved) or candidate.unresolved_gap_count:
        return fail("correction_not_applied_to_complete_barrier_inventory")
    expected = {_piece_key(k[0], moved.get(k, p)) for k,p in recorder.strips.items()}
    if (len(expected) != len(recorder.strips) or set(corrected.strips) != expected
            or set(corrected.fills) != set(recorder.fills)
            or set(corrected.closures) != set(recorder.closures)
            or candidate.closures != original.closures):
        return fail("barrier_or_opening_inventory_changed")
    # Pair old/new rings using mutual spatial overlap and source path/closure
    # membership. Never silently discard, merge or split a room here.
    old_rings, new_rings = tuple(original.rings), tuple(candidate.rings)
    if len(old_rings) != len(new_rings):
        return fail("room_count_changed")
    room_rows, used = [], set()
    polygons = {r.record_id: Polygon(r.polygon_pdf_pts, r.interior_hole_rings_pdf_pts)
                for r in new_rings}
    for old in old_rings:
        p = Polygon(old.polygon_pdf_pts, old.interior_hole_rings_pdf_pts)
        if not p.is_valid or p.is_empty:
            return fail("invalid_original_room")
        matches = []
        for r in new_rings:
            q = polygons[r.record_id]
            if (not q.is_valid or q.is_empty or r.status != old.status
                    or set(r.bounding_closure_ids) != set(old.bounding_closure_ids)
                    or set(r.bounding_wall_path_indices) != set(old.bounding_wall_path_indices)
                    or len(r.interior_hole_rings_pdf_pts) != len(old.interior_hole_rings_pdf_pts)):
                continue
            if p.intersection(q).area >= 0.95 * max(p.area, q.area):
                matches.append(r)
        if len(matches) != 1 or matches[0].record_id in used:
            return fail("room_correspondence_unresolved")
        r = matches[0]
        used.add(r.record_id)
        room_rows.append({"source_room_id": old.record_id,
                          "corrected_candidate_id": r.record_id,
                          "status": r.status.value,
                          "polygon_pdf_pts": r.polygon_pdf_pts,
                          "interior_hole_rings_pdf_pts": r.interior_hole_rings_pdf_pts,
                          "bounding_closure_ids": r.bounding_closure_ids,
                          "edge_owner_ids": r.edge_owner_ids})
    if not room_rows or not any(r["source_room_id"] != r["corrected_candidate_id"] for r in room_rows):
        return fail("no_room_geometry_reconstructed")
    return {"status": "CANDIDATE", "reason": "hash_positions_applied_before_room_reformation",
            "source_trace_unchanged": True, "takeoff_eligible": False,
            "translations_mm": shifts, "rooms": room_rows,
            "walls": [{"source_strip_key": str(k),
                       "polygon_pdf_pts": tuple(moved.get(k, p).exterior.coords)[:-1],
                       "interior_hole_rings_pdf_pts": [
                           tuple(h.coords)[:-1] for h in moved.get(k, p).interiors]}
                      for k,p in recorder.strips.items()],
            "fills": [{"polygon_pdf_pts": tuple(p.exterior.coords)[:-1],
                       "interior_hole_rings_pdf_pts": [tuple(h.coords)[:-1] for h in p.interiors]}
                      for p in recorder.fills.values()]}
