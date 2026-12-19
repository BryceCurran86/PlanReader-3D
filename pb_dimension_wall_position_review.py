"""Diagnostic adapter from canonical dimension stage to DH03.2 solver.

The tracer has no independently sealed wall/endpoint/anchor receipts at this
seam. The IDs below are review identifiers only. Never consume this block as
physical authority or replace the tracer's geometry with its suggestions.
"""
from math import isfinite
from collections import defaultdict
from pb_dimension_wall_position_correction import (
    WallPosition, FiguredSpan, solve_wall_positions,
)


def propose_stage_wall_positions(stage, strips, *, allow_registered_companions=False):
    out = {"status": "ABSTAINED", "diagnostic_only": True,
           "takeoff_eligible": False, "tracer_geometry_changed": False,
           "translations_mm": {}, "corrected_positions_mm": {}, "rejected": {}}
    scale = stage.get("scale", {})
    if stage.get("status") != "CANDIDATE" or scale.get("status") != "CONSENSUS":
        return out
    factor = scale.get("mm_per_pt")
    if not isinstance(factor, (int, float)) or not isfinite(factor) or factor <= 0:
        return out
    # Only simple, elongated axis-aligned rectangular native strips. Never
    # accept raster-line pseudo strips, merged junction bodies or holes.
    walls = {}
    for raw_key, shape in strips.items():
        key = str(raw_key)
        if key.startswith("raster_line:") or key in walls:
            continue
        if not hasattr(shape, "exterior") or not shape.is_valid or shape.interiors:
            continue
        x0, y0, x1, y1 = shape.bounds
        dx, dy = x1 - x0, y1 - y0
        if min(dx, dy) <= 0 or max(dx, dy) < 3 * min(dx, dy):
            continue
        if abs(shape.area - dx * dy) > 1e-6:
            continue
        axis = "x" if dx < dy else "y"
        lo, hi = (x0, x1) if axis == "x" else (y0, y1)
        walls[key] = WallPosition(key, axis, lo * factor, hi * factor, "review:" + key)
    refs = stage.get("reference_lines", ())
    anchors = set()
    spans = []
    registered = {row.get("companion_page_index")
                  for row in stage.get("companion_registrations", ())
                  if row.get("status") == "REGISTERED"
                  and row.get("linework", {}).get("corroborated") is True}
    for figure in stage.get("figures", ()):
        source_page = figure.get("companion_page_index")
        if (figure.get("small_figure") or figure.get("recovered_from_rail_gap")
                or (source_page is not None and
                    (not allow_registered_companions or source_page not in registered))):
            continue
        oid = figure.get("observation_id")
        ends = figure.get("endpoints", ())
        if not oid or len(ends) != 2:
            continue
        a, b = ends
        axis = "x" if abs(b[0]-a[0]) > abs(b[1]-a[1]) else "y"
        i = 0 if axis == "x" else 1
        if abs(b[1-i]-a[1-i]) > 0.01:
            continue
        matches = []
        for end in sorted(ends, key=lambda p: p[i]):
            candidates = set()
            for ref in refs:
                if (ref.get("status") != "FACE_BOUND" or oid not in ref.get("observation_ids", ())
                        or len(ref.get("bound_strip_keys", ())) != 1
                        or (source_page is not None and source_page not in ref.get("companion_page_indices", ()))
                        or abs(ref["direction"][i]) > 0.01
                        or abs(ref["point"][i]-end[i]) > 0.01):
                    continue
                key = ref["bound_strip_keys"][0]
                wall = walls.get(key)
                if wall is None or wall.axis != axis:
                    continue
                for face in ("lower", "upper"):
                    if abs(getattr(wall, face+"_mm")/factor-end[i]) <= 1.0:
                        candidates.add((key, face, ref["line_id"], bool(ref.get("outer_bound"))))
            if len(candidates) != 1:
                break
            matches.append(next(iter(candidates)))
        if len(matches) != 2 or matches[0][0] == matches[1][0]:
            continue
        first, second = matches
        # Exterior alignment is a review-only reference frame, not a sealed anchor.
        anchors.update(m[0] for m in matches if m[3])
        spans.append(FiguredSpan(oid, first[0], first[1], second[0], second[1],
                                 figure["value_mm"], first[2], second[2]))
    from dataclasses import replace
    inputs = [replace(w, anchor_receipt="review-outer:"+w.wall_id)
              if w.wall_id in anchors else w for w in walls.values()]
    result = solve_wall_positions(inputs, spans, max_shift_mm=25.0)
    out.update(status="CANDIDATE" if result.translations_mm else "ABSTAINED",
               translations_mm=result.translations_mm,
               corrected_positions_mm=result.corrected_positions_mm,
               rejected=result.rejected)
    return out
