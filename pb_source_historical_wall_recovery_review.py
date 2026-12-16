"""Recover original native wall-face/jamb candidates; not wall or room authority."""
from __future__ import annotations

from hashlib import sha256

from pb_layered_wall_doorway_room_ring_shadow import (
    _collect_merged_collinear_dark_face_strips,
    _collect_door_jamb_return_strips,
    _without_door_owned_paths,
)
from pb_next_wall_ring_preview import (
    _clip_drawing_items, _entry_primitive_count, _collect_stroke_pair_strips,
)
from pb_source_segmented_door_swing_shadow import collect_source_black_segmented_door_swings
from pb_source_structural_cleanup import explicitly_nonwall_layer
from pb_source_layer_roles import source_wall_layer_role


def _receipt(strip, rows, *, independent_jamb_support=False):
    ids = strip.native_path_indices()
    return {
        "native_path_indices": list(ids),
        "bounds_pdf_pts": [float(v) for v in strip.polygon.bounds],
        "source_path_roles": [
            "explicit_nonwall_layer" if explicitly_nonwall_layer(rows[i].get("layer"))
            else "explicit_wall_layer" if source_wall_layer_role(rows[i].get("layer")) is not None
            else "unknown" for i in ids
        ],
        "independent_paired_jamb_support": independent_jamb_support,
        "physical_wall_authenticated": False,
        "measurement_authorized": False,
        "commercial_publishable": False,
    }


def recover_double_outline_junction_bands(rows):
    """Recover drawn multi-line wall cores between two native T-junctions.

    A complete duplicated face run must have independently drawn perpendicular
    returns going away from the core at both ends on both sides. Equal-length
    parallel grid, hatch, fixture and shelf strokes alone cannot qualify.
    No line extension, inferred thickness, closure or role promotion.
    """
    from collections import defaultdict
    from bisect import bisect_left, bisect_right
    from math import isfinite
    from shapely.geometry import box
    from pb_next_wall_ring_preview import _Strip, _xy, NOISE_PT
    from pb_layered_wall_doorway_room_ring_shadow import _is_black, _visible_source_stroke_paint

    lines = {True: [], False: []}
    for idx, row in enumerate(rows):
        if not row or row.get("fill") is not None or not _is_black(row.get("color")):
            continue
        if not _visible_source_stroke_paint(row):
            continue
        if explicitly_nonwall_layer(row.get("layer")):
            continue
        if "".join(str(row.get("dashes") or "").split()) not in {"", "[]0"}:
            continue
        # Refuse mixed diagonal/axis paths; never consume the diagnostic
        # path-role module as production evidence.
        if any(item and item[0] == "l"
               and abs(_xy(item[1])[0]-_xy(item[2])[0]) > NOISE_PT
               and abs(_xy(item[1])[1]-_xy(item[2])[1]) > NOISE_PT
               for item in row.get("items", ())):
            continue
        for item in row.get("items", ()):
            if not item or item[0] != "l":
                continue
            (x,y),(X,Y) = _xy(item[1]),_xy(item[2])
            if not all(isfinite(v) for v in (x,y,X,Y)):
                continue
            if abs(y-Y)<=NOISE_PT and abs(x-X)>NOISE_PT:
                lines[True].append((idx,(y+Y)/2,min(x,X),max(x,X)))
            elif abs(x-X)<=NOISE_PT and abs(y-Y)>NOISE_PT:
                lines[False].append((idx,(x+X)/2,min(y,Y),max(y,Y)))

    result = []
    for horizontal in (True,False):
        # Use the original per-line endpoints, not a merged invented run.
        groups = defaultdict(list)
        for row in lines[horizontal]:
            if row[3]-row[2] >= 30.:
                groups[round(row[2],3),round(row[3],3)].append(row)
        transverse = sorted(lines[not horizontal],key=lambda r:r[1])
        levels = [r[1] for r in transverse]

        def return_ids(at, face, direction):
            nearby=transverse[bisect_left(levels,at-NOISE_PT):bisect_right(levels,at+NOISE_PT)]
            return {r[0] for r in nearby if (
                (direction<0 and abs(r[3]-face)<=NOISE_PT and face-r[2]>=8.)
                or (direction>0 and abs(r[2]-face)<=NOISE_PT and r[3]-face>=8.))}

        for runs in groups.values():
            # Collapse only duplicate geometry; keep every source ordinal.
            perps=defaultdict(set)
            for idx,perp,lo,hi in runs:
                perps[round(perp,3)].add(idx)
            positions=sorted(perps)
            if len(positions)<4:
                continue
            twins=[]
            for low,high in zip(positions,positions[1:]):
                if .12 <= high-low <= .8:
                    twins.append((low,high))
            lo,hi=runs[0][2:]
            candidates=[]
            for a,b in twins:
                for c,d in twins:
                    if not (1.2<=c-b<=8. and d-a<=8.):
                        continue
                    # Reject another full-length face within the proposed core.
                    if any(b<p<c for p in positions):
                        continue
                    # The outer two faces must meet true returns going away,
                    # never a cross stroke connecting the two faces.
                    ends=[return_ids(lo,a,-1),return_ids(hi,a,-1),
                          return_ids(lo,d,1),return_ids(hi,d,1)]
                    if not all(ends) or len(set.union(*ends))<4:
                        continue
                    ids=set.union(*(perps[p] for p in (a,b,c,d)),*ends)
                    bounds=(lo,a,hi,d) if horizontal else (a,lo,d,hi)
                    candidates.append((bounds,ids))
            # Multiple competing assemblies on the same span must not elect
            # a winner by source order. Preserve disjoint assemblies only.
            for bounds,ids in candidates:
                poly=box(*bounds)
                if any(other!=bounds and poly.intersection(box(*other)).area>1e-6
                       for other,_ in candidates):
                    continue
                result.append(_Strip(min(ids),*bounds,poly,path_indices=tuple(sorted(ids))))
    return result


def recover_source_painted_body_strips(rows):
    """Adapt existing painted-body producer to canonical candidate strips.

    Only independently faced, ended and network-supported painted bodies
    are used. A body is not the padded historical single-face candidate
    that led us to it. Keep the native fill and face lineage unchanged.
    """
    from shapely.geometry import box
    from pb_next_wall_ring_preview import _Strip
    from pb_stacked_band_wall_body_shadow import stacked_band_wall_bodies
    strips = []
    for body in stacked_band_wall_bodies(rows):
        ids = tuple(sorted(body.path_indices))
        if not body.painted or not ids or any(
                not 0 <= i < len(rows) or not rows[i].get("items")
                or explicitly_nonwall_layer(rows[i].get("layer")) for i in ids):
            continue
        a,b=body.along
        c,d=body.across
        bounds=(a,c,b,d) if body.horizontal else (c,a,d,b)
        if b<=a or d<=c:
            continue
        strips.append(_Strip(ids[0],*bounds,box(*bounds),path_indices=ids))
    return strips


def source_paired_jamb_returns(rows, *, paired=None):
    """Reuse the original source return producer with independent pair hosts.

    No speculative merged single-face band can act as a supporting wall.
    Original swing-owned strokes are inert for the pair search.
    """
    witnesses = collect_source_black_segmented_door_swings(rows)
    if not witnesses:
        return []
    wall_ink = _without_door_owned_paths(rows, witnesses)
    hosts = _collect_stroke_pair_strips(wall_ink) if paired is None else paired
    return _collect_door_jamb_return_strips(rows, witnesses, hosts)


def review_scoped_historical_wall_candidates(rows, *, viewport):
    """Original filtered rows in an independently resolved native plan extent.

    Keep all source ordinals. The old face collector can find drafting or
    equipment contours, so no recovered band is inserted into wall barriers.
    Jamb support derived from a speculative merged face is kept distinct
    from a return that is supported by the existing paired-face collector.
    """
    scoped = _clip_drawing_items(rows, viewport)
    if _entry_primitive_count(scoped) > 20000:
        return None
    witnesses = collect_source_black_segmented_door_swings(scoped)
    wall_ink = _without_door_owned_paths(scoped, witnesses)
    paired = _collect_stroke_pair_strips(wall_ink)
    merged = _collect_merged_collinear_dark_face_strips(wall_ink)
    jambs = _collect_door_jamb_return_strips(scoped, witnesses, paired + merged)
    independent = _collect_door_jamb_return_strips(scoped, witnesses, paired)
    junction_bands = recover_double_outline_junction_bands(wall_ink)
    painted_bodies = recover_source_painted_body_strips(wall_ink)
    def key(strip):
        return strip.native_path_indices(), tuple(strip.polygon.bounds)
    independently_supported = {key(s) for s in independent}
    return {
        "merged_face_candidates": [_receipt(s, scoped) for s in merged],
        "door_jamb_candidates": [
            _receipt(s, scoped, independent_jamb_support=key(s) in independently_supported)
            for s in jambs
        ],
        "source_painted_body_candidates": [_receipt(s, scoped) for s in painted_bodies],
        "source_painted_body_candidate_count": len(painted_bodies),
        "double_outline_junction_candidates": [_receipt(s, scoped) for s in junction_bands],
        "double_outline_junction_candidate_count": len(junction_bands),
        "existing_paired_face_count": len(paired),
        "merged_face_candidate_count": len(merged),
        "door_jamb_candidate_count": len(jambs),
        "independent_paired_jamb_candidate_count": len(independently_supported),
    }


def recover_historical_wall_candidate_review(source_bytes, rows, *, source_sha256, page_index):
    """Resolve the actual original plan view before inspecting historical ink.

    A missing/ambiguous source view never licenses an assumed page crop.
    The caller receives evidence for review only; no canonical barrier or
    commercial quantity is created by this recovery.
    """
    packet = {
        "source_sha256": source_sha256, "page_index": page_index,
        "status": "ABSTAINED", "topology_only": True,
        "applies_to_canonical_barriers": False,
        "physical_wall_authenticated": False,
        "measurement_authorized": False, "commercial_publishable": False,
    }
    if sha256(source_bytes).hexdigest() != source_sha256:
        return dict(packet, reason="source_digest_mismatch")
    from pb_source_visibility_authority import SourceVisibilityProducer
    from pb_viewport_segmentation import segment_source_page_viewports, is_authoritative_derived_viewport
    source = SourceVisibilityProducer(producer_method="live-physical-net-wall", producer_version="1")
    page_id = str(page_index + 1)
    published = source.ingest_native_pdf_bytes(
        document_id="live-source:" + source_sha256[:32],
        source_bytes=source_bytes, source_locator="memory://original-source-wall-review.pdf",
        page_ids=(page_id,),
    )
    if published is None:
        return dict(packet, reason="source_page_unavailable")
    views = [
        v for v in segment_source_page_viewports(
            source, revision_id=published.revision.revision_id,
            page_id=page_id, physical_plan_view_shadow=True)
        if v.view_type == "floor_plan" and v.bounding_box is not None
        and (v.status == "resolved" or is_authoritative_derived_viewport(v))
    ]
    if len(views) != 1:
        return dict(packet, reason="unique_original_floor_plan_view_unresolved")
    view = views[0]
    evidence = review_scoped_historical_wall_candidates(rows, viewport=tuple(view.bounding_box))
    if evidence is None:
        return dict(packet, reason="source_structural_primitive_cap")
    return dict(packet, status="CANDIDATE", reason="historical_source_candidates_recovered_for_review",
                viewport_id=view.view_id, viewport_pdf_pts=list(view.bounding_box), **evidence)


def _room_label_boxes(source_words):
    """Whole literal original room-name lines only; never invents geometry."""
    from collections import defaultdict
    from shapely.geometry import box
    from pb_source_room_label_authority import _normalized_room_line

    lines = defaultdict(list)
    for w in source_words:
        if len(w) >= 8:
            lines[w[5], w[6]].append(w)
    labels = []
    for words in lines.values():
        words.sort(key=lambda w: w[7])
        if _normalized_room_line(" ".join(str(w[4]) for w in words)):
            labels.append(box(min(w[0] for w in words), min(w[1] for w in words),
                              max(w[2] for w in words), max(w[3] for w in words)))
    return tuple(labels)


def accepts_paired_jamb_retry(before, after, original_barriers, retried_barriers,
                              *, viewport, source_words):
    """Monotonic candidate topology retry; no room/metric authentication.

    A retry must retain every prior candidate, wall/fill and closure; newly
    enclosed regions must contain a whole literal original room-name line,
    stay within the source-owned extent, and not overlap a competing ring.
    Existing abstentions may be resolved, but never at the cost of a
    previously retained enclosure or opening.
    """
    from shapely.geometry import Polygon, box
    if not all(set(getattr(original_barriers, k)) <= set(getattr(retried_barriers, k))
               for k in ("strips", "fills", "closures")):
        return False
    if not {c.closure_id for c in before.closures} <= {c.closure_id for c in after.closures}:
        return False
    old = {r.record_id for r in before.rings if r.status.value == "candidate"}
    new = {r.record_id for r in after.rings if r.status.value == "candidate"}
    if not old <= new:
        return False
    if not (new - old or set(retried_barriers.strips) - set(original_barriers.strips)):
        return False
    # A label is additional negative filtering only; it never creates a wall,
    # closes an opening, or grants physical/measurement authority.
    labels = _room_label_boxes(source_words)
    extent = box(*viewport)
    polygons = []
    for ring in after.rings:
        if ring.status.value != "candidate":
            continue
        poly = Polygon(ring.polygon_pdf_pts, ring.interior_hole_rings_pdf_pts)
        if not poly.is_valid or poly.is_empty:
            return False
        if ring.record_id not in old and (
            not extent.contains(poly) or not any(poly.covers(label) for label in labels)):
            return False
        if any(poly.intersection(other).area > 1e-6 for other in polygons):
            return False
        polygons.append(poly)
    return True


def needs_labelled_dark_room_retry(result, *, viewport, source_words):
    """Retry only for uncovered literal room labels inside the source extent."""
    from shapely.geometry import Polygon, box

    prior = [r for r in result.rings if r.status.value == "candidate"]
    if not prior:
        return True  # preserve the established zero-room recovery path
    extent = box(*viewport)
    polys = [Polygon(r.polygon_pdf_pts, r.interior_hole_rings_pdf_pts) for r in prior]
    if any(p.is_empty or not p.is_valid for p in polys):
        return False
    return any(extent.covers(label) and not any(p.covers(label) for p in polys)
               for label in _room_label_boxes(source_words))


def needs_historical_wall_retry(result, *, viewports, source_words):
    """Permit existing native recovery on partial topology, not just zero rooms.

    Only an uncovered literal label within a known exterior trace viewport
    triggers the additional work. The later independent floor-plan viewport
    resolution and existing retry acceptance gates remain mandatory.
    A viewport is not a wall or measurement authority.
    """
    if not any(r.status.value == "candidate" for r in result.rings):
        return True
    return any(needs_labelled_dark_room_retry(
        result, viewport=viewport, source_words=source_words,
    ) for viewport in viewports)


def dimension_gap_requests_native_review(stage):
    """Read-only trigger; no gap can supply new structural geometry.

    Require an actual face-bound dimension reference, distinct traced
    supports on either side, and a positive gap inside a candidate ring.
    The subsequent historical recovery still requires independent original
    source evidence and must preserve the prior topology.
    """
    if stage is None or stage.status != "CANDIDATE":
        return False
    bound = {line.line_id for line in stage.reference_lines
             if line.status == "FACE_BOUND" and line.bound_strip_keys}
    for gap in stage.boundary_gaps:
        sides = gap.get("strip_keys_either_side", ())
        if (gap.get("status") == "OPEN_GAP_ON_REFERENCE_LINE"
                and gap.get("reference_line_id") in bound
                and gap.get("closed_here") is False
                and gap.get("physical_wall_authenticated") is False
                and gap.get("gap_mm", 0) > 0
                and gap.get("ring_record_ids")
                and len(sides) == 2 and all(sides)
                and not set(sides[0]).intersection(sides[1])):
            return True
    return False



def accepts_dimension_gap_split(before, after, original_barriers, retried_barriers,
                                *, viewport, source_words, dimension_stage):
    """Accept a source-backed split of an erroneous joined candidate ring.

    Hashes select the gap for investigation; only new native wall pieces from
    the existing recovery producer can partition it. All old wall/fill and
    opening evidence survives. Unrelated rooms may not disappear or move.
    """
    from shapely.geometry import Polygon, LineString, box
    from shapely.ops import unary_union

    if not dimension_gap_requests_native_review(dimension_stage):
        return False
    if not all(set(getattr(original_barriers, k)) <= set(getattr(retried_barriers, k))
               for k in ("strips", "fills", "closures")):
        return False
    if not {c.closure_id for c in before.closures} <= {c.closure_id for c in after.closures}:
        return False
    added = [poly for key, poly in retried_barriers.strips.items()
             if key not in original_barriers.strips]
    if not added or any(p.is_empty or not p.is_valid for p in added):
        return False
    new_wall = unary_union(added)
    def polygons(result):
        return {r.record_id: Polygon(r.polygon_pdf_pts, r.interior_hole_rings_pdf_pts)
                for r in result.rings if r.status.value == "candidate"}
    old, new = polygons(before), polygons(after)
    removed = set(old) - set(new)
    introduced = set(new) - set(old)
    if not removed or not introduced:
        return False
    if any(p.is_empty or not p.is_valid for p in (*old.values(), *new.values())):
        return False
    if any(not old[k].equals(new[k]) for k in set(old) & set(new)):
        return False
    extent = box(*viewport)
    labels = _room_label_boxes(source_words)
    used = set()
    bound = {line.line_id for line in dimension_stage.reference_lines
             if line.status == "FACE_BOUND" and line.bound_strip_keys}
    for rid in removed:
        parent = old[rid]
        gaps = [g for g in dimension_stage.boundary_gaps
                if rid in g.get("ring_record_ids", ())
                and g.get("reference_line_id") in bound
                and g.get("status") == "OPEN_GAP_ON_REFERENCE_LINE"
                and g.get("closed_here") is False]
        # Require full span coverage, not just a nearby piece or midpoint.
        if not any(new_wall.buffer(0.05).covers(LineString([g["start"], g["end"]]))
                   for g in gaps):
            return False
        children = {k: new[k] for k in introduced if parent.buffer(1e-6).covers(new[k])}
        if len(children) < 2 or used.intersection(children):
            return False
        if any(not extent.covers(p) or not any(p.covers(label) for label in labels)
               for p in children.values()):
            return False
        # Exact partition: the only lost room area is occupied by the new
        # source-backed wall. Do not silently discard another room or space.
        remaining = parent.difference(new_wall)
        combined = unary_union(list(children.values()))
        if remaining.symmetric_difference(combined).area > 1e-5:
            return False
        used.update(children)
    if used != introduced:
        return False
    values = list(new.values())
    return not any(p.intersection(q).area > 1e-6 for i, p in enumerate(values)
                   for q in values[i+1:])


def labelled_dark_painted_room_recovery(before, dark, *, viewport, source_words):
    """Transfer labelled dark-painted room candidates without legend/title pockets.

    The Next collector historically omitted the dark-painted face/jamb pathway.
    When that pathway still recovers enclosed rings, keep only candidates that
    wholly cover an original room-name line inside the source viewport, retain
    every prior closure identity, and refuse overlapping ownership. Never marks
    physical/measurement/commercial authority.
    """
    from dataclasses import replace
    from shapely.geometry import Polygon, box

    labels = _room_label_boxes(source_words)
    if not labels:
        return None, "original_room_label_inventory_empty"
    extent = box(*viewport)
    prior_closures = {c.closure_id: c for c in before.closures}
    dark_closures = {c.closure_id: c for c in dark.closures}
    old_rings = [r for r in before.rings if r.status.value == "candidate"]
    old = {r.record_id: r for r in old_rings}
    if len(old) != len(old_rings):
        return None, "dark_painted_recovery_prior_identity_conflict"
    if any(not set(r.bounding_closure_ids) <= set(prior_closures) for r in old_rings):
        return None, "labelled_room_closure_lineage_incomplete"
    # Keep the actual original records, not a replacement built by another
    # producer. This also makes overlap checking independent of ring order.
    kept = list(old_rings)
    polygons = []
    for ring in old_rings:
        poly = Polygon(ring.polygon_pdf_pts, getattr(ring, "interior_hole_rings_pdf_pts", ()))
        if not poly.is_valid or poly.is_empty:
            return None, "dark_painted_recovery_prior_identity_conflict"
        if any(poly.intersection(other).area > 1e-6 for other in polygons):
            return None, "labelled_dark_painted_rooms_overlap"
        polygons.append(poly)
    new_rings = []
    seen = set(old)
    for ring in dark.rings:
        if ring.status.value != "candidate":
            continue
        if ring.record_id in old:
            if ring != old[ring.record_id]:
                return None, "dark_painted_recovery_prior_identity_conflict"
            continue
        poly = Polygon(ring.polygon_pdf_pts, getattr(ring, "interior_hole_rings_pdf_pts", ()))
        if not poly.is_valid or poly.is_empty or not extent.contains(poly):
            continue
        if not any(poly.covers(label) for label in labels):
            continue
        # An independently minted duplicate of an already retained room
        # contributes no new geometry or identity. Never replace the old one.
        if any(poly.equals(other) for other in polygons[:len(old_rings)]):
            continue
        if ring.record_id in seen or any(poly.intersection(other).area > 1e-6 for other in polygons):
            return None, "labelled_dark_painted_rooms_overlap"
        seen.add(ring.record_id)
        new_rings.append(ring)
        kept.append(ring)
        polygons.append(poly)
    if not new_rings:
        return None, "labelled_dark_painted_room_candidates_unavailable"
    needed = {str(v) for ring in new_rings for v in ring.bounding_closure_ids}
    if not needed <= set(dark_closures):
        return None, "labelled_room_closure_lineage_incomplete"
    # Preserve existing closures exactly, including ones unrelated to these
    # rooms. For nonempty prior topology, do not add a second identity at a
    # physically overlapping closure. Missing geometry is not proof.
    def closure_shape(c):
        try:
            a, b = c.gap_interval
            lo, hi = c.band
            shape = box(a, lo, b, hi) if c.horizontal else box(lo, a, hi, b)
            return shape if shape.is_valid and shape.area > 0 else None
        except (AttributeError, TypeError, ValueError):
            return None

    prior_shapes = [closure_shape(c) for c in prior_closures.values()]
    closures = []
    for cid in sorted(needed):
        closure = dark_closures[cid]
        if cid in prior_closures:
            if closure != prior_closures[cid]:
                return None, "dark_painted_recovery_prior_closure_conflict"
            closures.append(prior_closures[cid])
            continue
        if old and prior_closures:
            shape = closure_shape(closure)
            if shape is None or any(p is None or shape.intersection(p).area > 1e-6
                                    for p in prior_shapes):
                return None, "dark_painted_recovery_prior_closure_conflict"
        closures.append(closure)
    closures.extend(c for cid, c in prior_closures.items() if cid not in needed)
    closures = tuple(closures)
    if hasattr(dark, "__dataclass_fields__"):
        recovered = replace(dark, rings=tuple(kept), closures=closures)
    else:
        from types import SimpleNamespace

        recovered = SimpleNamespace(
            status=getattr(dark, "status", None),
            reason_codes=getattr(dark, "reason_codes", ()),
            rings=tuple(kept),
            closures=closures,
            wall_strip_count=getattr(dark, "wall_strip_count", 0),
            wall_gap_count=getattr(dark, "wall_gap_count", 0),
            unresolved_gap_count=getattr(dark, "unresolved_gap_count", 0),
            non_strip_wall_fill_count=getattr(dark, "non_strip_wall_fill_count", 0),
            unplaced_swing_count=getattr(dark, "unplaced_swing_count", 0),
            ambiguous_swing_count=getattr(dark, "ambiguous_swing_count", 0),
        )
    return recovered, "labelled_dark_painted_rooms_recovered_for_review"


def retain_recovered_room_barriers(before, recovered, strips, fills, *, prior_room_ids=()):
    """Reconcile the exact original barriers for accepted historical rooms.

    Do not promote the entire dense historical ink inventory. A strip must
    both contact a selected ring and carry native path ownership declared by
    that ring's producer. Preserve all prior pieces, and retain composite
    source ordinals rather than reducing a paired wall to its first path.
    Ambiguous same-key geometry or incomplete room lineage abstains.
    """
    from shapely.geometry import Polygon
    from pb_layered_wall_doorway_room_ring_shadow import NOISE_PT
    from pb_user_assisted_review_topology import BarrierRecorder, _piece_key

    merged = BarrierRecorder(
        strips=dict(before.strips), fills=dict(before.fills),
        closures=dict(before.closures),
        recovered_strip_paths=dict(before.recovered_strip_paths),
    )
    # The prior candidate objects and their existing recorder have already
    # been retained unchanged by the caller. Authenticate every newly added
    # room against the dark producer's own pieces, not against prior ink.
    prior_ids = frozenset(prior_room_ids)
    for ring in recovered.rings:
        if ring.status.value != "candidate" or getattr(ring, "record_id", None) in prior_ids:
            continue
        face = Polygon(ring.polygon_pdf_pts, ring.interior_hole_rings_pdf_pts)
        if not face.is_valid or face.is_empty:
            return None
        # Match-only representation noise, identical to the original
        # ring builder's boundary inventory. The actual piece is unchanged.
        local = face.buffer(NOISE_PT * 2)
        required = set(ring.bounding_wall_path_indices)
        required_fills = {
            int(owner.rsplit(":", 1)[1])
            for owners in ring.edge_owner_ids for owner in owners
            if owner.startswith("layered_wall_fill:")
        }
        found = set()
        found_fills = set()
        for strip in strips:
            ids = set(strip.native_path_indices())
            if not ids.intersection(required) or not strip.polygon.intersects(local):
                continue
            key = _piece_key(strip.path_index, strip.polygon)
            previous = merged.strips.get(key)
            if previous is not None and not previous.equals(strip.polygon):
                return None
            merged.strips[key] = strip.polygon
            merged.recovered_strip_paths[key] = tuple(sorted(
                ids | set(merged.recovered_strip_paths.get(key, ()))
            ))
            found.update(ids)
        for index, polygon in fills:
            if index not in required_fills or not polygon.intersects(local):
                continue
            key = _piece_key(index, polygon)
            previous = merged.fills.get(key)
            if previous is not None and not previous.equals(polygon):
                return None
            merged.fills[key] = polygon
            found_fills.add(index)
        if not required.issubset(found) or not required_fills.issubset(found_fills):
            return None
    return merged
