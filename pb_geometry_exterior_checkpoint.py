"""Exterior-first checkpoint for the isolated geometry engine.

Reuse the original source-native exterior preflight (#4440/#4442), including
the shared-dwelling outside-face walk, native aperture bridges and source
negative role audit. No interior room reconstruction or quantity authority.
"""
from shapely.geometry import Polygon
from pb_dimension_referenced_room_stage import stage_for_page


def _resolve_hosted_aperture_faces(page, points, missing, opening_bridges):
    """Use the old native aperture producer, never a hash-only extrapolation.

    At a real opening, the exterior follows the two structural jamb hosts.
    A window-frame/trim projection beyond their common plane is not a wall.
    The source trace stays immutable; only a separate exterior candidate may
    lose a small outward projection across the exact witnessed aperture.
    """
    from shapely.geometry import Point, box
    from pb_shared_native_vector_inventory import shared_native_drawings
    from pb_source_layer_roles import is_source_wall_layer

    polygon = Polygon(points)
    rows = list(shared_native_drawings(page))
    tolerance = 0.08  # native contact/rounding tolerance, not a wall join
    receipts, unresolved = [], []
    for edge in missing:
        a, b = edge["start"], edge["end"]
        along = 0 if abs(a[1]-b[1]) <= tolerance else 1 if abs(a[0]-b[0]) <= tolerance else None
        if along is None:
            unresolved.append(edge)
            continue
        normal = 1-along
        lo, hi = sorted((a[along], b[along]))
        old = (a[normal]+b[normal])/2
        midpoint = [(a[i]+b[i])/2 for i in range(2)]
        left, right = list(midpoint), list(midpoint)
        left[normal] -= tolerance
        right[normal] += tolerance
        minus, plus = polygon.contains(Point(left)), polygon.contains(Point(right))
        if minus == plus:
            unresolved.append(edge)
            continue
        sign = 1 if minus else -1
        matches = []
        for kind in ("windows", "swing"):
            for bridge in opening_bridges.get(kind, ()):
                bounds = bridge["bounds_pdf_pts"]
                if (bridge.get("axis") != ("h" if along == 0 else "v")
                        or abs(bounds[along]-lo) > tolerance
                        or abs(bounds[along+2]-hi) > tolerance):
                    continue
                ids = ((bridge.get("left_host_path_id"), bridge.get("right_host_path_id"))
                       if kind == "windows" else
                       (bridge.get("first_host_path_id"), bridge.get("second_host_path_id")))
                if (len(set(ids)) != 2 or any(type(i) is not int or not 0 <= i < len(rows) for i in ids)):
                    continue
                hosts = [rows[i] for i in ids]
                if any(not is_source_wall_layer(str(r.get("layer") or ""))
                       or not r.get("fill") or max(r["fill"][:3]) >= .3 for r in hosts):
                    continue
                host_bounds = sorted([tuple(r["rect"]) for r in hosts], key=lambda q:q[along])
                if (abs(host_bounds[0][along+2]-bounds[along]) > tolerance
                        or abs(host_bounds[1][along]-bounds[along+2]) > tolerance):
                    continue
                side = normal+2 if sign == 1 else normal
                plane = bounds[side]
                if any(abs(r[side]-plane) > tolerance for r in host_bounds):
                    continue
                outward = sign*(old-plane)
                thickness = bounds[normal+2]-bounds[normal]
                if outward < -tolerance or outward > thickness+tolerance:
                    continue
                # The native window marker itself must trace this full face.
                # For a swing, both real jamb caps and the swing arc are already
                # proved by the historical source-hosted door producer.
                if kind == "windows":
                    markers = bridge.get("marker_path_ids", ())
                    def marker_on_face(i):
                        if type(i) is not int or not 0 <= i < len(rows):
                            return False
                        for item in rows[i].get("items", ()):
                            if item[0] != "l":
                                continue
                            x, y = tuple(item[1]), tuple(item[2])
                            if (abs(x[normal]-plane) <= tolerance and abs(y[normal]-plane) <= tolerance
                                    and abs(min(x[along],y[along])-bounds[along]) <= tolerance
                                    and abs(max(x[along],y[along])-bounds[along+2]) <= tolerance):
                                return True
                        return False
                    # Exact marker is required for a geometric correction.
                    if outward > tolerance and not any(marker_on_face(i) for i in markers):
                        continue
                elif outward > tolerance:
                    # Do not move a swing aperture on a projected reference.
                    continue
                matches.append((kind, bridge, ids, plane, outward))
        if len(matches) != 1:
            unresolved.append(edge)
            continue
        kind, bridge, ids, plane, outward = matches[0]
        changed = False
        if outward > tolerance:
            # Subtract only the protrusion over the exact aperture span. Reject
            # if any original dark fill occupies that strip: never erase wall ink.
            bounds = bridge["bounds_pdf_pts"]
            limits = [0.0]*4
            # Include both exact source ends and the old rounded perimeter
            # vertices, so a sub-millipoint endpoint remnant cannot retain
            # the incorrect exterior extent.
            limits[along], limits[along+2] = min(lo,bounds[along]), max(hi,bounds[along+2])
            limits[normal], limits[normal+2] = sorted((plane, old+sign*tolerance))
            cut = box(*limits)
            occupied = False
            for row in rows:
                fill = row.get("fill")
                if not fill or max(fill[:3]) >= .3:
                    continue
                rect = row.get("rect")
                if rect is None:
                    continue
                ink_bounds = tuple(rect)
                if (min(ink_bounds[along+2],limits[along+2])-max(ink_bounds[along],limits[along]) > tolerance
                        and min(ink_bounds[normal+2],limits[normal+2])-max(ink_bounds[normal],limits[normal]) > tolerance):
                    occupied = True
                    break
            candidate = polygon.difference(cut)
            if (occupied or candidate.geom_type != "Polygon" or not candidate.is_valid
                    or candidate.is_empty or candidate.interiors
                    or not polygon.covers(candidate)
                    or polygon.area-candidate.area > cut.area+tolerance):
                unresolved.append(edge)
                continue
            polygon = candidate
            changed = True
        start, end = list(a), list(b)
        start[normal] = end[normal] = plane if changed else old
        receipts.append({"kind": kind, "native_host_path_ids": list(ids),
                         "original_edge": edge, "corrected_edge": [start,end],
                         "normal_offset_pt": round(outward,6),
                         "geometry_changed": changed, "physical_wall_authenticated": False})
    return tuple(polygon.exterior.coords)[:-1], receipts, unresolved


def exterior_checkpoint(page, attempt, *, page_index, source_sha256):
    points = attempt.polygon_pdf_pts
    walk = attempt.source_outside_face_walk
    report = {
        "status": "ABSTAINED", "reason": attempt.reason,
        "source_sha256": source_sha256, "page_index": page_index,
        "native_preflight_status": attempt.status,
        "polygon_pdf_pts": points,
        "review_only_polygon_pdf_pts": attempt.diagnostic_unsealed_ring_pdf_pts,
        "native_path_indices": attempt.source_wall_path_ids,
        "outside_band_reviews": [row.to_dict() for row in attempt.diagnostic_outside_wall_band_census],
        "outside_walk": walk.to_dict() if walk is not None else None,
        "party_dividers": [row.to_dict() for row in attempt.shared_dwelling_divider_candidates],
        "opening_bridges": {
            "windows": [row.to_dict() for row in attempt.window_footprint_bridges],
            "swing": [row.to_dict() for row in attempt.swing_door_footprint_bridges],
            "sliding": [row.to_dict() for row in attempt.sliding_door_footprint_bridges],
            "garage": [row.to_dict() for row in attempt.garage_door_footprint_bridges],
        },
        "interior_tracing_allowed": False, "physical_exterior_authenticated": False,
        "quantity_authorized": False, "commercial_publishable": False,
    }
    # A separate audit of unresolved original bands. This never changes
    # the source preflight decision or removes any wall from the inventory.
    if any(row.get("disposition") == "unresolved_veto" for row in report["outside_band_reviews"]):
        from pb_geometry_exterior_residual_roles import review_exterior_band_roles
        audit = review_exterior_band_roles(page, report)
        if audit is not None:
            report["residual_role_review"] = audit
    if (attempt.status == "ABSTAINED"
            and attempt.reason == "source_exterior_other_wall_ink_outside_candidate"
            and report["review_only_polygon_pdf_pts"]):
        from pb_geometry_exterior_residual_roles import review_ring_dimension_conflicts
        report["ring_dimension_review"] = review_ring_dimension_conflicts(page, report)
    if getattr(attempt, "framed_shopfront_assemblies", ()):
        report["framed_shopfront_assemblies"] = [r.to_dict() for r in attempt.framed_shopfront_assemblies]
        from pb_geometry_nested_entrance_rail_review import review_nested_entrance_rail
        rail_review = review_nested_entrance_rail(page, report)
        if rail_review is not None:
            report["nested_entrance_rail_review"] = rail_review
    if attempt.status != "CANDIDATE" or len(points) < 4 or len(attempt.source_wall_path_ids) < 4:
        return report
    polygon = Polygon(points)
    if polygon.is_empty or not polygon.is_valid or polygon.area <= 0:
        report["reason"] = "invalid_exterior_ring"
        return report
    if attempt.shared_dwelling_divider_candidates and (
            walk is None or walk.status != "CANDIDATE"
            or walk.unclosed_dwelling_sides
            or walk.enclosed_dwelling_zone_count < 2
            or walk.other_source_wall_band_count):
        report["reason"] = "historical_shared_dwelling_outside_face_not_complete"
        return report
    if any(row.get("disposition") == "unresolved_veto" for row in report["outside_band_reviews"]):
        report["reason"] = "unresolved_original_outside_wall_band"
        return report
    # Compare dimensions with the source-proven outline BEFORE forming rooms.
    # The outer polygon is the only structural face inventory at this stage.
    dims = stage_for_page(page, page_index=page_index, strips={"exterior": points},
                          rings=(), outer_polygon=points, source_sha256=source_sha256,
                          companion_plans="auto")
    report["dimensions"] = dims.to_dict()
    # A printed overall figure can include outdoor columns or porch slabs.
    # Only figures whose two endpoints refer to the actual exterior extrema
    # can corroborate the structural span; never stretch the wall ring to fit.
    scale = dims.scale.get("mm_per_pt")
    if scale:
        from pb_dimension_referenced_room_stage import FACE_TOLERANCE_PT
        for i, axis in enumerate(("x", "y")):
            lo, hi = min(p[i] for p in points), max(p[i] for p in points)
            aligned, other = [], []
            for figure in report["dimensions"]["figures"]:
                a, b = sorted(figure["endpoints"], key=lambda p: p[i])
                if abs(a[1-i]-b[1-i]) > FACE_TOLERANCE_PT or b[i]-a[i] <= FACE_TOLERANCE_PT:
                    continue
                if (abs(a[i]-lo) <= FACE_TOLERANCE_PT and abs(b[i]-hi) <= FACE_TOLERANCE_PT
                        and all(any(ref.outer_bound and figure["observation_id"] in ref.observation_ids
                                    and abs(ref.point[i]-end[i]) <= FACE_TOLERANCE_PT
                                    and abs(ref.direction[i]) <= 0.02
                                    for ref in dims.reference_lines) for end in (a,b))):
                    aligned.append(figure["value_mm"])
                elif b[i]-a[i] > hi-lo+FACE_TOLERANCE_PT:
                    other.append(figure["value_mm"])
            report.setdefault("endpoint_checked_extents", {})[axis] = {
                "drawn_span_mm": round((hi-lo)*scale, 1),
                "endpoint_aligned_figures_mm": sorted(set(aligned)),
                "longer_nonmatching_figures_mm": sorted(set(other)),
            }
    witness = dims.exterior_role_witness
    registration = dims.perimeter_registration
    if dims.status != "CANDIDATE" or registration.get("status") != "REGISTERED":
        report["reason"] = "exterior_dimension_registration_unresolved"
        return report
    if witness.get("status") != "WITNESSED":
        missing = witness.get("unwitnessed_edges", ())
        corrected, receipts, unresolved = _resolve_hosted_aperture_faces(
            page, points, missing, report["opening_bridges"]) if missing else (points, [], [])
        report["source_topology_polygon_pdf_pts"] = points
        report["polygon_pdf_pts"] = corrected
        report["native_aperture_face_receipts"] = receipts
        report["remaining_unwitnessed_edges"] = unresolved
        report["exterior_candidate_geometry_changed"] = any(r["geometry_changed"] for r in receipts)
        # A changed candidate must be reviewed independently of the immutable
        # source topology before the interior consumer can use it.
        if unresolved or not receipts or report["exterior_candidate_geometry_changed"]:
            report["status"] = "PARTIAL"
            report["reason"] = ("corrected_aperture_faces_pending_exterior_validation"
                                if not unresolved and receipts else
                                "exterior_edges_require_source_dimension_review")
            return report
    report.update(status="CANDIDATE", reason="native_perimeter_and_long_edge_hashes_corroborated",
                  interior_tracing_allowed=True)
    return report


def render_exterior_checkpoint(page, report):
    """Show only native exterior and unresolved reference edges on the original."""
    import fitz
    with fitz.open() as doc:
        target = doc.new_page(width=page.rect.width, height=page.rect.height)
        target.show_pdf_page(target.rect, page.parent, page.number)
        # show_pdf_page uses display coordinates; convert the native outline.
        def draw(points, colour, width):
            pts = [fitz.Point(*p) * page.rotation_matrix for p in points]
            if len(pts) >= 2:
                target.draw_polyline(pts, color=colour, width=width)
        points = report.get("polygon_pdf_pts") or report.get("review_only_polygon_pdf_pts")
        if points:
            draw([*points, points[0]], (0.0, 0.48, 0.78), 1.8)
        remaining = report.get("remaining_unwitnessed_edges",
            report.get("dimensions", {}).get("exterior_role_witness", {}).get("unwitnessed_edges", ()))
        for edge in remaining:
            draw([edge["start"], edge["end"]], (0.9, 0.08, 0.05), 3)
        for receipt in report.get("native_aperture_face_receipts", ()):
            draw(receipt["corrected_edge"], (0.08, 0.58, 0.22), 2.7)
        return target.get_pixmap(matrix=fitz.Matrix(2,2), alpha=False).tobytes("png")
