"""Exterior-first checkpoint for the isolated geometry engine.

Reuse the original source-native exterior preflight (#4440/#4442), including
the shared-dwelling outside-face walk, native aperture bridges and source
negative role audit. No interior room reconstruction or quantity authority.
"""
from shapely.geometry import Polygon
from pb_dimension_referenced_room_stage import stage_for_page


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
        report["status"] = "PARTIAL"
        report["reason"] = "exterior_edges_require_source_dimension_review"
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
        for edge in report.get("dimensions", {}).get("exterior_role_witness", {}).get("unwitnessed_edges", ()):
            draw([edge["start"], edge["end"]], (0.9, 0.08, 0.05), 3)
        return target.get_pixmap(matrix=fitz.Matrix(2,2), alpha=False).tobytes("png")
