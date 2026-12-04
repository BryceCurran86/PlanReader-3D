"""Original raster paint-to-W4 evidence, not a physical or commercial seal.

The public collector addresses the current source producer and a sealed wall
scope. Raw paint rectangles and snapped W2 paths are never physical authority.
"""
from __future__ import annotations

from collections import defaultdict
import math

from pb_migration_contracts import EvidenceResolutionStatus
from pb_physical_wall_candidate_authority import PhysicalWallCandidateAuthority
from pb_raster_unchanged_band_segments import detect_unchanged_raster_finished_face_pairs
from pb_source_visibility_authority import SourceVisibilityProducer


def _finite_line(line):
    return len(line) == 4 and all(type(v) in (int, float) and math.isfinite(v) for v in line)


def _band_interval(pair, line, dpi):
    """Intersect original line (not its snapped projection) with observed paint."""
    if not _finite_line(line):
        return None
    x0, y0, x1, y1 = pair.pixel_cell_bounds
    a, b, c, d = (v * dpi / 72.0 for v in line)
    # Roundoff only; this is not a topology snap or proximity match.
    eps = 1e-6
    if pair.orientation == 'horizontal':
        if abs(b-d) > eps or not y0 + eps < b < y1 - eps:
            return None
        lo, hi = max(x0, min(a,c)), min(x1, max(a,c))
    elif pair.orientation == 'vertical':
        if abs(a-c) > eps or not x0 + eps < a < x1 - eps:
            return None
        lo, hi = max(y0, min(b,d)), min(y1, max(b,d))
    else:
        return None
    return (lo, hi) if hi-lo > eps else None


def _covers(intervals, start, stop):
    cursor = start
    for lo, hi in sorted(intervals):
        if lo > cursor + 1e-6:
            return False
        cursor = max(cursor, hi)
    return cursor >= stop - 1e-6


def _link_pairs(pairs, records, observed, *, dpi):
    """Preserve rivals even when only one candidate spans the complete band."""
    rows = []
    by_id = defaultdict(list)
    for record in records:
        by_id[record.wall_candidate_id].append(record)
    for pair in pairs:
        coverage = defaultdict(list)
        receipts = defaultdict(set)
        blocked = set()
        for wid, members in by_id.items():
            for record in members:
                identity = record.physical_identity
                for primitive in identity.source_primitive_ids:
                    if primitive not in observed:
                        continue
                    oid, line = observed[primitive]
                    interval = _band_interval(pair, line, dpi)
                    if interval is None:
                        continue
                    coverage[wid].append(interval)
                    receipts[wid].add(oid)
                    if (not identity.usable or len(members) != 1 or
                            not all(p in observed for p in identity.source_primitive_ids)):
                        blocked.add(wid)
        x0,y0,x1,y1 = pair.pixel_cell_bounds
        start, stop = (x0,x1) if pair.orientation == 'horizontal' else (y0,y1)
        full = tuple(sorted(wid for wid, spans in coverage.items()
                            if wid not in blocked and _covers(spans,start,stop)))
        unique = full[0] if len(full)==1 and len(coverage)==1 else None
        rows.append(dict(orientation=pair.orientation,
                         pixel_cell_bounds=pair.pixel_cell_bounds,
                         face_segments_pdf_pts=pair.face_segments_pdf_pts,
                         overlapping_candidate_ids=tuple(sorted(coverage)),
                         fully_supported_candidate_ids=full,
                         unique_full_span_candidate_id=unique,
                         blocked_candidate_ids=tuple(sorted(blocked)),
                         source_observation_ids=tuple(sorted({o for v in receipts.values() for o in v})),
                         physical_wall_authenticated=False))
    return tuple(rows)


def _exact_face_cycles(rows):
    """Closed pixel-face chains only, with no snapping, cap or doorway guess.

    Closed paint cells are not automatically rooms or exterior perimeters.
    Ignore nonunique edges and any polygon with unrepresented holes.
    """
    from shapely.geometry import LineString
    from shapely.ops import polygonize
    owned = defaultdict(list)
    for row in rows:
        owner = row['unique_full_span_candidate_id']
        if owner is not None:
            for edge in row['face_segments_pdf_pts']:
                key = tuple(sorted((tuple(edge[:2]),tuple(edge[2:]))))
                owned[key].append(owner)
    lines = [LineString(edge) for edge, owners in owned.items() if len(owners)==1]
    cycles = []
    for polygon in polygonize(lines):
        if not polygon.is_valid or polygon.area <= 0 or polygon.interiors:
            continue
        coords = tuple(tuple(p) for p in polygon.exterior.coords)
        keys = [tuple(sorted((a,b))) for a,b in zip(coords,coords[1:])]
        if any(len(owned.get(key,())) != 1 for key in keys):
            continue
        cycles.append(dict(polygon_pdf_pts=coords, area_pdf_pts2=polygon.area,
                           wall_candidate_ids=tuple(sorted({owned[key][0] for key in keys})),
                           physical_room_authenticated=False, exterior_authenticated=False))
    return tuple(cycles)


def collect_raster_finished_face_ownership(source, authority, selector):
    """Use current original snapshot, actual raster observations and W4 scope."""
    if type(source) is not SourceVisibilityProducer or type(authority) is not PhysicalWallCandidateAuthority:
        raise TypeError('producer-owned source and wall authority required')
    scope = authority.resolve_scope(selector)
    if scope.status not in (EvidenceResolutionStatus.CORROBORATED, EvidenceResolutionStatus.CANDIDATE):
        raise ValueError('wall candidate scope unavailable')
    names = ('document_id','revision_id','source_sha256','snapshot_id','page_id')
    if any(getattr(scope,n) != getattr(selector,n) for n in names):
        raise ValueError('foreign wall scope')
    published = source.published_snapshot_for_revision(scope.revision_id)
    if (published is None or published.revision.document_id != scope.document_id or
            published.revision.source_sha256 != scope.source_sha256 or
            published.snapshot.snapshot_id != scope.snapshot_id or
            source._producer.current_revision_id(scope.document_id) != scope.revision_id):
        raise ValueError('stale or foreign source scope')
    dpi = 300
    pair = source._original_g17_render_pair_shadow(**{n:getattr(scope,n) for n in names},dpi=dpi)
    image, full = pair
    if image[1] != full[1] or image[2] != full[2] or image[2].rotation != 0:
        raise ValueError('original raster native frame mismatch or unsupported rotation')
    observed = {}
    scope_ids = set(scope.source_observation_ids)
    for oid, observation in source.authority().authenticated_visible_observations(published,bind_page_id=scope.page_id):
        ref = observation.source_primitive_ref
        if oid not in scope_ids or not ref.startswith('visible:raster_segment:'):
            continue
        key = ref[len('visible:'):]
        if key in observed:
            raise ValueError('duplicate original raster observation address')
        observed[key] = (oid, tuple(observation.geometry))
    faces = detect_unchanged_raster_finished_face_pairs(image[0],full[0],dpi=dpi)
    if scope.viewport_bbox is not None:
        x0,y0,x1,y1=scope.viewport_bbox
        faces=tuple(p for p in faces if all(x0 <= e[0] <= x1 and x0 <= e[2] <= x1 and y0 <= e[1] <= y1 and y0 <= e[3] <= y1 for e in p.face_segments_pdf_pts))
    rows=_link_pairs(faces,scope.records,observed,dpi=dpi)
    cycles=_exact_face_cycles(rows)
    return dict(**{n:getattr(scope,n) for n in names}, decision_scope_id=scope.decision_scope_id,
                scope_kind=scope.scope_kind, viewport_id=scope.viewport_id,
                paint_face_pairs=rows, exact_closed_paint_cycles=cycles,
                physical_wall_authenticated=False, exterior_authenticated=False,
                commercial_quantity_authority=False)
