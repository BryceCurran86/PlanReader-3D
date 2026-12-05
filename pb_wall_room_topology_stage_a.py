"""Stage A segment preparation for wall/room topology reconstruction (W2).

Implements ``docs/planreader_wall_room_topology_spec.md`` Section 4's Stage A
and the specific extensions called for in Sections 6.5 and 6.11:

    A1. split_segments_at_intersections   (pb_accuracy_v13_engines_v145, reused
                                            unmodified)
    A2. snap_geometry                     (pb_vector_geometry_v130, reused
                                            unmodified)
    + a hatch/dimension-line pre-filter (Section 6.11) applied BEFORE splitting,
      while the original segment dicts still carry their stroke/dash/layer
      metadata. Intersection splitting still uses the unmodified tuple-pair
      engine; additive ``primitive_lineage`` is reattached afterwards so live
      post-split fields stay the historical sentinels. The pre-filter must
      therefore still run on the original dicts, not after the rebuild.
    + a collinear degree-two merge pass (Section 6.5) applied AFTER snapping,
      to collapse a spurious mid-run junction left by a redundant shared
      vertex (e.g. a CAD export that splits one straight wall into two
      collinear segments at an arbitrary point). This is distinct from -- and
      does not replace -- ``snap_geometry``'s own endpoint-tolerance merging,
      which already closes small real gaps between fragments that do not
      share an endpoint at all (see the module-level note on tolerance_pt
      below).

Deliberately does NOT reuse ``pb_vector_geometry_v130.py`` by editing it in
place: that module is live in a separate, unrelated app entry point
(``pb_planreader_v126_app.py``) that this workstream does not own or want to
risk destabilizing. Its two functions are imported and called unmodified;
everything new lives here.

No PDF is opened by this module. No wall/room candidate, junction
classification, or canonical entity is produced here -- this is purely the
segment-graph preparation stage that later stages (W3 junction
classification, W4 wall-candidate assembly, W5 room-candidate assembly)
consume.
"""
from __future__ import annotations

import heapq
import math
import os
import re
from typing import Any, Dict, List, Sequence, Tuple

from pb_accuracy_v13_engines_v145 import split_segments_at_intersections
from pb_owner_native_page_checkpoint import checkpoint_geometry
from pb_vector_geometry_v130 import snap_geometry
from pb_wall_room_topology_short_fragment_audit import audit_short_source_fragments
from pb_wall_room_topology_primitive_lineage import (
    LINEAGE_KEY,
    attach_lineage_to_split_fragments,
    collinear_merge_leaf_edge_ids,
    empty_lineage,
    fabricated_live_fields,
    isolate_graph_lineage,
    isolated_lineage,
    lineage_from_edges,
    observe_snap_collapsed_fragments,
)

# A gap this small between two collinear fragment endpoints is treated as a
# drafting artifact (rounding, a CAD export's own tolerance) rather than a
# real physical gap. This is passed to snap_geometry as its endpoint-snap
# tolerance -- it is NOT the same thing as the collinear degree-two merge
# pass below, which handles fragments that already share one exact node.
# 2.5pt mirrors the angle-tolerance magnitude already used elsewhere in this
# codebase for "reasonable drafting tolerance" (pb_vector_geometry_v130's own
# 2.5-degree parallel-line check) -- picked for consistency, not derived from
# any project-specific measurement.
DEFAULT_GAP_SNAP_TOLERANCE_PT = 2.5

# A degree-two node whose two incident edges' angles differ by less than this
# is "collinear enough" to merge -- see merge_collinear_degree_two_nodes.
DEFAULT_COLLINEAR_ANGLE_TOLERANCE_DEG = 3.0
_DISTINCT_FACE_PARALLEL_SINE = math.sin(math.radians(DEFAULT_COLLINEAR_ANGLE_TOLERANCE_DEG))


def _native_face_evidence(segment: dict[str, Any]):
    """Source primitive ids and the widest native stroke width of a split fragment, or None when unknown.

    Only stroked source records carry a painted width; a coincident fill boundary adds none. A fragment with no
    finite positive native stroke width has unknown evidence.
    """
    lineage = segment.get(LINEAGE_KEY) or {}
    ids = frozenset(str(value) for value in lineage.get("source_primitive_ids") or () if str(value))
    widths = []
    for record in lineage.get("source_records") or ():
        try:
            width = float(record.get("width"))
        except (TypeError, ValueError):
            continue
        if math.isfinite(width) and width > 0:
            widths.append(width)
    if not ids or not widths:
        return None
    return ids, max(widths)


def _distinct_parallel_native_lines(end_a, end_b) -> bool:
    """True when two fragment ends belong to two distinct visible parallel native lines.

    Each end is (point, unit direction, native evidence). The lines must come from disjoint source primitives, be
    parallel within the existing collinear tolerance, and be offset sideways by more than half the sum of their
    native stroke widths, so their painted bands do not touch on the sheet: side by side (a face and its rebate,
    lining or setout line) or stepped end to end. A collinear gap, duplicate or jittered ink within the painted
    band, a corner and a junction are unaffected. Unknown native evidence never vetoes.
    """
    (pa, ua, ea), (pb, ub, eb) = end_a, end_b
    if ea is None or eb is None or ea[0] & eb[0]:
        return False
    if abs(ua[0] * ub[1] - ua[1] * ub[0]) > _DISTINCT_FACE_PARALLEL_SINE:
        return False
    wx, wy = pb[0] - pa[0], pb[1] - pa[1]
    offset = max(abs(wx * ua[1] - wy * ua[0]), abs(wx * ub[1] - wy * ub[0]))
    return offset > (ea[1] + eb[1]) / 2.0

# Segments shorter than this are exempt from hatch-density suspicion by
# construction: this workstream does not attempt density-based hatch
# detection at all (see module docstring and the topology spec Section 6.11)
# specifically because a genuine short wall return (spec Section 6.8) is also
# a short segment, and the two must not be confused. Only deterministic
# metadata (dash pattern, layer name) is used to reject a segment here.
_HATCH_LAYER_KEYWORDS = ("hatch", "pattern", "fill", "shading")
_DIMENSION_LAYER_KEYWORDS = ("dim", "dimension", "annotation", "note")
# Added for W3's false-positive protection: a text box, callout, or leader
# line frame is not wall linework even when solid/undashed. Matched the same
# way as the hatch/dimension keywords above -- by layer name only, never by
# length or position -- and only catches a text-box border when the source
# PDF actually tags it with an identifiable layer name. A text/annotation
# frame with no identifying layer metadata at all is a known, honest gap left
# to later corroboration stages (see docs/planreader_wall_room_topology_spec.md
# Section 12/W9-11) -- not silently claimed as solved here.
_TEXT_FRAME_LAYER_KEYWORDS = ("text", "frame", "border", "leader", "callout", "label")
# Positive source metadata for an explicitly structural grid family. A bare
# "GRID" name is deliberately insufficient: only a layer that states both the
# structural domain and a grid role is excluded here.
_STRUCTURAL_GRID_LAYER_ROLES = {"grid", "grids", "gridline", "gridlines"}
_EXPLICIT_NON_WALL_LAYER_TOKEN_SETS = (
    frozenset({"marker", "section"}),
    frozenset({"shell", "roof"}),
)


def _angle_delta(a_deg: float, b_deg: float) -> float:
    d = abs(a_deg - b_deg) % 180.0
    return min(d, 180.0 - d)


def is_structural_candidate_segment(segment: Dict[str, Any]) -> Tuple[bool, List[str]]:
    """Return (keep, reason_codes) for a single raw segment dict (Section 6.11).

    Conservative by design: only excludes a segment when its own captured
    metadata (dashes, layer) matches a known non-structural drafting
    convention. Never excludes on length or position alone -- that risks
    discarding a genuine short wall return (Section 6.8), which this function
    must never do.
    """
    reason_codes: List[str] = []
    dashes = str(segment.get("dashes") or "").strip()
    # PyMuPDF's "dashes" field for a solid line is typically "[] 0" or empty;
    # any other non-trivial pattern indicates a dashed convention (hidden
    # line, centerline, dimension extension line) rather than solid wall
    # linework.
    if dashes and dashes not in ("", "[] 0", "[]"):
        reason_codes.append("dashed_line_excluded")

    layer = str(segment.get("layer") or "").strip().lower()
    if layer:
        if any(keyword in layer for keyword in _HATCH_LAYER_KEYWORDS):
            reason_codes.append("hatch_layer_excluded")
        if any(keyword in layer for keyword in _DIMENSION_LAYER_KEYWORDS):
            reason_codes.append("dimension_layer_excluded")
        if any(keyword in layer for keyword in _TEXT_FRAME_LAYER_KEYWORDS):
            reason_codes.append("text_frame_layer_excluded")
        layer_tokens = {
            token for token in re.findall(r"[a-z0-9]+", layer) if token
        }
        if (
            "structural" in layer_tokens
            and layer_tokens & _STRUCTURAL_GRID_LAYER_ROLES
        ):
            reason_codes.append("structural_grid_source_layer_excluded")
        if any(
            required_tokens <= layer_tokens
            for required_tokens in _EXPLICIT_NON_WALL_LAYER_TOKEN_SETS
        ):
            reason_codes.append("explicit_non_wall_source_layer_excluded")

    return (len(reason_codes) == 0, reason_codes)


def filter_structural_segments(
    segments: Sequence[Dict[str, Any]],
) -> Tuple[List[Dict[str, Any]], List[Dict[str, Any]]]:
    """Split raw segments into (structural_candidates, excluded_with_reasons).

    ``excluded_with_reasons`` entries are the original segment dict plus a
    ``"reason_codes"`` key, kept for observability rather than silently
    dropped from the return value entirely.
    """
    kept: List[Dict[str, Any]] = []
    excluded: List[Dict[str, Any]] = []
    for segment in segments:
        keep, reason_codes = is_structural_candidate_segment(segment)
        if keep:
            kept.append(segment)
        else:
            excluded.append({**segment, "reason_codes": reason_codes})
    return kept, excluded


def _segments_to_point_pairs(
    segments: Sequence[Dict[str, Any]],
) -> List[Tuple[Tuple[float, float], Tuple[float, float]]]:
    pairs = []
    for seg in segments:
        pairs.append(
            ((float(seg["x1"]), float(seg["y1"])), (float(seg["x2"]), float(seg["y2"])))
        )
    return pairs


@checkpoint_geometry("wall-fragment-lineage")
def _point_pairs_to_segment_dicts(
    pairs: Sequence[Tuple[Tuple[float, float], Tuple[float, float]]],
    *,
    id_prefix: str = "split",
    source_segments: Sequence[Dict[str, Any]] | None = None,
    source_parent_indexes: Sequence[int] | None = None,
    retain_native_clip_sequence_shadow: bool = False,
) -> List[Dict[str, Any]]:
    """Rebuild historical split dicts, plus additive plural lineage when sources exist.

    Live ``width`` / ``stroke`` / ``fill`` / ``layer`` / ``dashes`` remain the
    fabricated sentinels so existing consumers do not start treating unknown
    graphic state as supplied. Source evidence is in ``primitive_lineage``.
    """
    if source_segments is None:
        if source_parent_indexes is not None:
            raise ValueError("exact split source parents require original source segments")
        live = fabricated_live_fields()
        return [
            {
                "id": f"{id_prefix}_{idx}",
                "x1": p1[0],
                "y1": p1[1],
                "x2": p2[0],
                "y2": p2[1],
                **live,
                LINEAGE_KEY: empty_lineage(),
            }
            for idx, (p1, p2) in enumerate(pairs)
        ]
    return attach_lineage_to_split_fragments(
        pairs, source_segments, id_prefix=id_prefix,
        source_parent_indexes=source_parent_indexes,
        retain_native_clip_sequence_shadow=retain_native_clip_sequence_shadow,
    )


@checkpoint_geometry("wall-snap")
def _snap_geometry_indexed(
    segments: Sequence[Dict[str, Any]],
    tolerance_pt: float = DEFAULT_GAP_SNAP_TOLERANCE_PT,
    *,
    include_endpoint_assignments: bool = False,
    exact_endpoint_index_shadow: bool = False,
    immutable_exact_endpoints_shadow: bool = False,
    complete_link_snap_shadow: bool = False,
) -> Dict[str, Any]:
    """Exact Stage-A equivalent of snap_geometry with a local endpoint index.

    Candidate membership is unchanged: a node is eligible iff its current
    centroid is within tolerance_pt. The same lowest-distance / lowest-existing
    node index wins because candidates are visited in ascending node id and the
    historical strict distance comparison is retained. Node centroids still
    move by the same running mean after every accepted endpoint by default.
    The separately opt-in immutable exact endpoint shadow retains each matched
    zero-distance source coordinate instead of re-averaging identical floats.
    """
    if type(exact_endpoint_index_shadow) is not bool:
        raise ValueError("exact endpoint index shadow must be explicit boolean")
    if type(immutable_exact_endpoints_shadow) is not bool:
        raise ValueError("immutable exact endpoint shadow must be explicit boolean")
    if immutable_exact_endpoints_shadow and not (exact_endpoint_index_shadow and tolerance_pt == 0):
        raise ValueError("immutable exact endpoint shadow requires indexed zero tolerance")
    if type(complete_link_snap_shadow) is not bool:
        raise ValueError("complete link snap shadow must be explicit boolean")
    if complete_link_snap_shadow and (exact_endpoint_index_shadow or tolerance_pt <= 0):
        raise ValueError("complete link snap shadow requires positive tolerance")
    if exact_endpoint_index_shadow and tolerance_pt != 0:
        raise ValueError("exact endpoint index shadow requires zero tolerance")
    if tolerance_pt <= 0 and not exact_endpoint_index_shadow:
        return snap_geometry(segments, tolerance_pt=tolerance_pt)
    if exact_endpoint_index_shadow:
        if any(not math.isfinite(float(seg[key]))
               for seg in segments for key in ("x1", "y1", "x2", "y2")):
            if immutable_exact_endpoints_shadow:
                raise ValueError("immutable exact endpoint source must be finite")
            return snap_geometry(segments, tolerance_pt=tolerance_pt)
        # Legacy zero-mode never exposed these optional audit assignments.
        include_endpoint_assignments = False

    nodes: List[Dict[str, Any]] = []
    # Default positive-tolerance snap only: the native fragment ends already on each node, so two distinct visible
    # parallel lines (a face and its rebate, lining or setout line) never share a node. Exact-zero and the shadows
    # keep their historical membership.
    distinct_face_veto = not (exact_endpoint_index_shadow or complete_link_snap_shadow)
    node_ends: list[list[Any]] = []
    endpoint_assignments: Dict[str, Tuple[int, int]] = {}
    # Shadow-only complete-link membership. Every native split endpoint in a
    # candidate node must be within the original tolerance of the NEW point,
    # rather than only the continually drifting running centroid.
    original_endpoint_samples: List[List[Tuple[float, float]]] = []
    rejected_running_centroid_joins = 0
    # A bin is a lookup aid, never a geometric join tolerance. Zero-mode still
    # uses the unchanged exact distance predicate and running-centroid update.
    cell_size = 1.0 if exact_endpoint_index_shadow else float(tolerance_pt)
    grid: Dict[Tuple[int, int], set[int]] = {}

    def cell_for(x: float, y: float) -> Tuple[int, int]:
        return (
            math.floor(float(x) / cell_size),
            math.floor(float(y) / cell_size),
        )

    def add_to_grid(node_idx: int) -> None:
        node = nodes[node_idx]
        grid.setdefault(cell_for(node["x"], node["y"]), set()).add(node_idx)

    def move_in_grid(node_idx: int, old_cell: Tuple[int, int]) -> None:
        node = nodes[node_idx]
        if exact_endpoint_index_shadow and not (
            math.isfinite(node["x"]) and math.isfinite(node["y"])
        ):
            # Preserve a legacy overflowed graph node, which cannot match any
            # finite endpoint. Do not floor infinity or invent a new position.
            members = grid.get(old_cell)
            if members is not None:
                members.discard(node_idx)
                if not members:
                    grid.pop(old_cell, None)
            return
        new_cell = cell_for(nodes[node_idx]["x"], nodes[node_idx]["y"])
        if new_cell == old_cell:
            return
        members = grid.get(old_cell)
        if members is not None:
            members.discard(node_idx)
            if not members:
                grid.pop(old_cell, None)
        grid.setdefault(new_cell, set()).add(node_idx)

    def locate(pt: Tuple[float, float], end=None) -> int:
        px, py = pt[0], pt[1]
        cx, cy = cell_for(px, py)
        best = -1
        best_d = tolerance_pt + 1.0
        if not complete_link_snap_shadow:
            for dx in (-1, 0, 1):
                gx = cx + dx
                for dy in (-1, 0, 1):
                    bucket = grid.get((gx, cy + dy))
                    if not bucket:
                        continue
                    for idx in bucket:
                        node = nodes[idx]
                        nx = node["x"]
                        ny = node["y"]
                        if abs(nx - px) > tolerance_pt or abs(ny - py) > tolerance_pt:
                            continue
                        d = math.hypot(nx - px, ny - py)
                        if d <= tolerance_pt and (d < best_d or (d == best_d and idx < best)):
                            if end is not None and any(
                                _distinct_parallel_native_lines(end, member) for member in node_ends[idx]
                            ):
                                continue
                            best, best_d = idx, d
        else:
            candidate_indexes: set[int] = set()
            for dx in (-1, 0, 1):
                for dy in (-1, 0, 1):
                    candidate_indexes.update(grid.get((cx + dx, cy + dy), ()))
            ordered_candidates = sorted(candidate_indexes)
            for idx in ordered_candidates:
                node = nodes[idx]
                d = math.hypot(node["x"] - px, node["y"] - py)
                if d <= tolerance_pt and d < best_d:
                    if any(
                        math.hypot(previous[0] - px, previous[1] - py)
                        > tolerance_pt
                        for previous in original_endpoint_samples[idx]
                    ):
                        continue
                    best, best_d = idx, d

            nonlocal rejected_running_centroid_joins
            for idx in ordered_candidates:
                node = nodes[idx]
                d = math.hypot(node["x"] - px, node["y"] - py)
                if d <= tolerance_pt and any(
                    math.hypot(old[0] - px, old[1] - py) > tolerance_pt
                    for old in original_endpoint_samples[idx]
                ):
                    rejected_running_centroid_joins += 1
        if best >= 0:
            node = nodes[best]
            if immutable_exact_endpoints_shadow:
                # Membership already required d==0. Averaging identical source
                # floats can move a decimal endpoint by an ULP and disconnect
                # its next identical occurrence. Keep the exact source value.
                node["samples"] += 1
                return best
            if complete_link_snap_shadow:
                original_endpoint_samples[best].append(pt)
            if end is not None:
                node_ends[best].append(end)
            old_cell = cell_for(node["x"], node["y"])
            count = node["samples"] + 1
            node["x"] = (node["x"] * node["samples"] + pt[0]) / count
            node["y"] = (node["y"] * node["samples"] + pt[1]) / count
            node["samples"] = count
            move_in_grid(best, old_cell)
            return best

        nodes.append(
            {"id": len(nodes), "x": pt[0], "y": pt[1], "samples": 1}
        )
        if complete_link_snap_shadow:
            original_endpoint_samples.append([pt])
        node_ends.append([end] if end is not None else [])
        add_to_grid(len(nodes) - 1)
        return len(nodes) - 1

    edges = []
    located: list[tuple[int, int] | None] = [None] * len(segments)
    pending = []
    for index, seg in enumerate(segments):
        p1 = (float(seg["x1"]), float(seg["y1"]))
        p2 = (float(seg["x2"]), float(seg["y2"]))
        end1 = end2 = None
        if distinct_face_veto:
            evidence = _native_face_evidence(seg)
            length = math.hypot(p2[0] - p1[0], p2[1] - p1[1])
            if evidence is not None and length > tolerance_pt:
                ux, uy = (p2[0] - p1[0]) / length, (p2[1] - p1[1]) / length
                end1, end2 = (p1, (ux, uy), evidence), (p2, (-ux, -uy), evidence)
        pending.append((index, p1, p2, end1, end2))
    # With the veto, ends of native lines longer than the tolerance place nodes first (in input order); every other
    # end joins afterwards, so a short cap between two close faces cannot first collapse onto itself and then decide
    # which face keeps the node. Without the veto the single historical pass is unchanged.
    passes = ([item for item in pending if item[3] is not None], [item for item in pending if item[3] is None]) \
        if distinct_face_veto else (pending,)
    for batch in passes:
        for index, p1, p2, end1, end2 in batch:
            located[index] = (locate(p1, end1), locate(p2, end2))
    for seg, (a, b) in zip(segments, located):
        if include_endpoint_assignments:
            segment_id = seg.get("id")
            if (not isinstance(segment_id, str) or not segment_id
                    or segment_id in endpoint_assignments):
                raise ValueError("missing or duplicate split id in W2 endpoint trace")
            endpoint_assignments[segment_id] = (a, b)
        if a == b:
            continue
        edge = dict(seg)
        edge.update({"a": a, "b": b})
        edge["length_pt"] = math.hypot(
            float(seg["x2"]) - float(seg["x1"]),
            float(seg["y2"]) - float(seg["y1"]),
        )
        edge["angle_deg"] = math.degrees(
            math.atan2(
                float(seg["y2"]) - float(seg["y1"]),
                float(seg["x2"]) - float(seg["x1"]),
            )
        ) % 180.0
        edges.append(edge)

    adjacency: Dict[int, List[int]] = {idx: [] for idx in range(len(nodes))}
    for edge_index, edge in enumerate(edges):
        adjacency[edge["a"]].append(edge_index)
        adjacency[edge["b"]].append(edge_index)
    for node in nodes:
        node["degree"] = len(adjacency[node["id"]])
    result = {"nodes": nodes, "edges": edges, "adjacency": adjacency}
    if include_endpoint_assignments:
        result["endpoint_snap_assignments"] = endpoint_assignments
    if complete_link_snap_shadow:
        result["complete_link_snap_shadow"] = {
            "enabled": True,
            "running_centroid_eligible_joins_rejected": rejected_running_centroid_joins,
            "retained_original_endpoint_sample_count": sum(
                len(samples) for samples in original_endpoint_samples
            ),
            "source_wall_role_authenticated": False,
            "diagnostic_only": True,
        }
    return result


def _has_opposing_endpoint_rays(node, far1, far2) -> bool:
    """A straight continuation passes through the shared node, not back over it.

    Same-side overlapping edges cannot be replaced by their far-end chord:
    that would erase their common source interval. No extra join tolerance.
    """
    dx1, dy1 = far1["x"] - node["x"], far1["y"] - node["y"]
    dx2, dy2 = far2["x"] - node["x"], far2["y"] - node["y"]
    l1, l2 = math.hypot(dx1, dy1), math.hypot(dx2, dy2)
    if not (math.isfinite(l1) and math.isfinite(l2) and l1 > 0 and l2 > 0):
        return False
    return (dx1 / l1) * (dx2 / l2) + (dy1 / l1) * (dy2 / l2) < 0


def merge_collinear_degree_two_nodes(
    graph: Dict[str, Any],
    angle_tolerance_deg: float = DEFAULT_COLLINEAR_ANGLE_TOLERANCE_DEG,
    *,
    preserve_overlapping_spans_shadow: bool = False,
) -> Dict[str, Any]:
    """Collapse a degree-two node whose two incident edges are collinear.

    Fixes the case (topology spec Section 6.5 / test T9) where a single
    straight wall was drawn -- or exported -- as two segments sharing one
    exact endpoint with nothing else connecting there: after
    ``snap_geometry``, that shared endpoint is a real graph node with
    degree 2, which is not a genuine junction (Section 7's junction
    classifier would otherwise have to special-case it as a spurious
    L_CORNER). This pass removes it and produces one logical edge spanning
    both original segments' far endpoints instead.

    Does not merge a degree-two node whose two incident edges are NOT
    collinear (a real corner) -- that is a genuine L_CORNER, left untouched
    for Section 7's junction classifier.

    Operates on ``snap_geometry``'s own output shape unchanged: returns a new
    graph dict with the same ``{"nodes", "edges", "adjacency"}`` keys. Nodes
    that were merged away are retained in ``nodes`` (so any external
    ``node_id`` reference already collected elsewhere stays resolvable) but
    have their ``degree`` set to ``0`` and gain a ``"merged_into_edge"`` key
    naming the id of the edge that replaced their two incident edges.
    """
    if type(preserve_overlapping_spans_shadow) is not bool:
        raise ValueError("overlap preservation shadow must be explicit boolean")
    nodes = [dict(n) for n in graph["nodes"]]
    edges = []
    for edge in graph["edges"]:
        copied = dict(edge)
        copied[LINEAGE_KEY] = isolated_lineage(edge.get(LINEAGE_KEY))
        edges.append(copied)

    def other_endpoint(edge: Dict[str, Any], node_idx: int) -> int:
        return edge["b"] if edge["a"] == node_idx else edge["a"]

    def incident_edge_indices(node_idx: int) -> List[int]:
        return [i for i, e in enumerate(edges) if e.get("_removed") is not True and (e["a"] == node_idx or e["b"] == node_idx)]

    # Tracks, for an edge id that later gets superseded by a further merge
    # (a chain of 3+ collinear fragments merges pairwise, so an intermediate
    # merged edge can itself be merged again), what it was replaced by. A
    # node whose "merged_into_edge" was set to an id that is later
    # superseded must have that reference redirected to the FINAL surviving
    # edge id at the end -- otherwise it points to an edge this function
    # itself already removed from its own output, which is not resolvable
    # by any caller. See docs/planreader_wall_room_topology_spec.md's W4
    # notes for the real 3-fragment case this was found against.
    redirect: Dict[str, str] = {}

    changed = True
    safety_cap = len(edges) + 1
    iterations = 0
    while changed and iterations < safety_cap:
        changed = False
        iterations += 1
        for node in nodes:
            node_idx = node["id"]
            if node.get("degree", 0) != 2 or node.get("merged_into_edge"):
                continue
            incident = incident_edge_indices(node_idx)
            if len(incident) != 2:
                continue
            e1_idx, e2_idx = incident
            e1, e2 = edges[e1_idx], edges[e2_idx]
            if _angle_delta(e1["angle_deg"], e2["angle_deg"]) > angle_tolerance_deg:
                continue

            far1 = other_endpoint(e1, node_idx)
            far2 = other_endpoint(e2, node_idx)
            if far1 == far2:
                # A collinear pair that forms a loop back to the same far
                # node (degenerate geometry) -- do not merge, leave as-is.
                continue

            n_far1, n_far2 = nodes[far1], nodes[far2]
            if preserve_overlapping_spans_shadow and not _has_opposing_endpoint_rays(node, n_far1, n_far2):
                continue
            merged_id = f"merged_{e1.get('id', e1_idx)}_{e2.get('id', e2_idx)}"
            merged_edge = {
                **e1,
                "id": merged_id,
                "a": far1,
                "b": far2,
                "x1": n_far1["x"],
                "y1": n_far1["y"],
                "x2": n_far2["x"],
                "y2": n_far2["y"],
            }
            merged_edge["length_pt"] = math.hypot(
                merged_edge["x2"] - merged_edge["x1"], merged_edge["y2"] - merged_edge["y1"]
            )
            merged_edge["angle_deg"] = math.degrees(
                math.atan2(merged_edge["y2"] - merged_edge["y1"], merged_edge["x2"] - merged_edge["x1"])
            ) % 180.0
            merged_edge["collinear_merge_source_edge_ids"] = [
                e1.get("id", e1_idx),
                e2.get("id", e2_idx),
            ]
            # Immediate ids stay as above for existing callers. Leaf ids and
            # primitive lineage union recursively so A+B then AB+C keeps A,B,C.
            # Live graphic fields remain e1's historical sentinels; conflicts
            # are recorded on primitive_lineage, not resolved by picking e1.
            merged_edge["collinear_merge_leaf_edge_ids"] = collinear_merge_leaf_edge_ids(e1, e2)
            merged_edge[LINEAGE_KEY] = isolated_lineage(lineage_from_edges(e1, e2))

            edges[e1_idx]["_removed"] = True
            edges[e2_idx]["_removed"] = True
            edges.append(merged_edge)
            node["degree"] = 0
            node["merged_into_edge"] = merged_id
            redirect[str(e1.get("id", e1_idx))] = merged_id
            redirect[str(e2.get("id", e2_idx))] = merged_id
            changed = True
            break  # restart the node scan against the updated edge list

    final_edges = [e for e in edges if not e.get("_removed")]
    adjacency: Dict[int, List[int]] = {n["id"]: [] for n in nodes}
    for edge_index, edge in enumerate(final_edges):
        adjacency[edge["a"]].append(edge_index)
        adjacency[edge["b"]].append(edge_index)
    for node in nodes:
        if not node.get("merged_into_edge"):
            node["degree"] = len(adjacency[node["id"]])
            continue
        # Resolve through the redirect chain to the final surviving edge --
        # a node's own recorded target may itself have been superseded by a
        # later merge round (see the "redirect" comment above).
        target = node["merged_into_edge"]
        seen_targets = {target}
        while target in redirect:
            target = redirect[target]
            if target in seen_targets:
                break  # defensive: never spin on a malformed redirect cycle
            seen_targets.add(target)
        node["merged_into_edge"] = target

    return {"nodes": nodes, "edges": final_edges, "adjacency": adjacency}


@checkpoint_geometry("wall-collinear-merge")
def _merge_collinear_degree_two_nodes_indexed(
    graph: Dict[str, Any],
    angle_tolerance_deg: float = DEFAULT_COLLINEAR_ANGLE_TOLERANCE_DEG,
    *,
    preserve_overlapping_spans_shadow: bool = False,
) -> Dict[str, Any]:
    """Exact active-incidence equivalent of merge_collinear_degree_two_nodes."""
    if type(preserve_overlapping_spans_shadow) is not bool:
        raise ValueError("overlap preservation shadow must be explicit boolean")
    nodes = [dict(n) for n in graph["nodes"]]
    edges = []
    for edge in graph["edges"]:
        copied = dict(edge)
        copied[LINEAGE_KEY] = isolated_lineage(edge.get(LINEAGE_KEY))
        edges.append(copied)

    def other_endpoint(edge: Dict[str, Any], node_idx: int) -> int:
        return edge["b"] if edge["a"] == node_idx else edge["a"]

    active_incident: Dict[int, set[int]] = {node["id"]: set() for node in nodes}
    for edge_index, edge in enumerate(edges):
        active_incident.setdefault(edge["a"], set()).add(edge_index)
        active_incident.setdefault(edge["b"], set()).add(edge_index)

    node_position = {node["id"]: pos for pos, node in enumerate(nodes)}
    queue = [
        pos
        for pos, node in enumerate(nodes)
        if node.get("degree", 0) == 2 and not node.get("merged_into_edge")
    ]
    heapq.heapify(queue)
    queued = set(queue)
    redirect: Dict[str, str] = {}
    merge_count = 0
    safety_cap = len(edges) + 1

    def requeue(node_idx: int) -> None:
        pos = node_position.get(node_idx)
        if pos is None or pos in queued:
            return
        node = nodes[pos]
        if node.get("degree", 0) != 2 or node.get("merged_into_edge"):
            return
        heapq.heappush(queue, pos)
        queued.add(pos)

    while queue and merge_count < safety_cap:
        pos = heapq.heappop(queue)
        queued.discard(pos)
        node = nodes[pos]
        node_idx = node["id"]
        if node.get("degree", 0) != 2 or node.get("merged_into_edge"):
            continue

        incident = sorted(active_incident.get(node_idx, ()))
        if len(incident) != 2:
            continue
        e1_idx, e2_idx = incident
        e1, e2 = edges[e1_idx], edges[e2_idx]
        if _angle_delta(e1["angle_deg"], e2["angle_deg"]) > angle_tolerance_deg:
            continue

        far1 = other_endpoint(e1, node_idx)
        far2 = other_endpoint(e2, node_idx)
        if far1 == far2:
            continue

        n_far1, n_far2 = nodes[far1], nodes[far2]
        if preserve_overlapping_spans_shadow and not _has_opposing_endpoint_rays(node, n_far1, n_far2):
            continue
        merged_id = f"merged_{e1.get('id', e1_idx)}_{e2.get('id', e2_idx)}"
        merged_edge = {
            **e1,
            "id": merged_id,
            "a": far1,
            "b": far2,
            "x1": n_far1["x"],
            "y1": n_far1["y"],
            "x2": n_far2["x"],
            "y2": n_far2["y"],
        }
        merged_edge["length_pt"] = math.hypot(
            merged_edge["x2"] - merged_edge["x1"],
            merged_edge["y2"] - merged_edge["y1"],
        )
        merged_edge["angle_deg"] = math.degrees(
            math.atan2(
                merged_edge["y2"] - merged_edge["y1"],
                merged_edge["x2"] - merged_edge["x1"],
            )
        ) % 180.0
        merged_edge["collinear_merge_source_edge_ids"] = [
            e1.get("id", e1_idx),
            e2.get("id", e2_idx),
        ]
        merged_edge["collinear_merge_leaf_edge_ids"] = (
            collinear_merge_leaf_edge_ids(e1, e2)
        )
        merged_edge[LINEAGE_KEY] = isolated_lineage(lineage_from_edges(e1, e2))

        edges[e1_idx]["_removed"] = True
        edges[e2_idx]["_removed"] = True
        active_incident[e1["a"]].discard(e1_idx)
        active_incident[e1["b"]].discard(e1_idx)
        active_incident[e2["a"]].discard(e2_idx)
        active_incident[e2["b"]].discard(e2_idx)

        new_index = len(edges)
        edges.append(merged_edge)
        active_incident.setdefault(far1, set()).add(new_index)
        active_incident.setdefault(far2, set()).add(new_index)

        node["degree"] = 0
        node["merged_into_edge"] = merged_id
        redirect[str(e1.get("id", e1_idx))] = merged_id
        redirect[str(e2.get("id", e2_idx))] = merged_id
        merge_count += 1

        # The legacy implementation restarts the whole node scan after a merge.
        # Only the two far endpoints can have changed eligibility, so requeue
        # them; the min-heap preserves the same earliest-node merge order.
        requeue(far1)
        requeue(far2)

    final_edges = [edge for edge in edges if not edge.get("_removed")]
    adjacency: Dict[int, List[int]] = {node["id"]: [] for node in nodes}
    for edge_index, edge in enumerate(final_edges):
        adjacency[edge["a"]].append(edge_index)
        adjacency[edge["b"]].append(edge_index)
    for node in nodes:
        if not node.get("merged_into_edge"):
            node["degree"] = len(adjacency[node["id"]])
            continue
        target = node["merged_into_edge"]
        seen_targets = {target}
        while target in redirect:
            target = redirect[target]
            if target in seen_targets:
                break
            seen_targets.add(target)
        node["merged_into_edge"] = target

    return {"nodes": nodes, "edges": final_edges, "adjacency": adjacency}


@checkpoint_geometry("wall-graph")
def build_wall_graph_for_viewport(
    segments: Sequence[Dict[str, Any]],
    *,
    gap_snap_tolerance_pt: float = DEFAULT_GAP_SNAP_TOLERANCE_PT,
    collinear_angle_tolerance_deg: float = DEFAULT_COLLINEAR_ANGLE_TOLERANCE_DEG,
    exact_endpoint_index_shadow: bool = False,
    exact_split_parent_lineage_shadow: bool = False,
    preserve_overlapping_spans_shadow: bool = False,
    immutable_exact_endpoints_shadow: bool = False,
    partition_exact_collinear_overlaps_shadow: bool = False,
    complete_link_snap_shadow: bool = False,
    retain_native_clip_sequence_shadow: bool = False,
    order_free_snap_shadow: bool = False,
    retain_leaf_fragments_shadow: bool = False,
) -> Dict[str, Any]:
    """Run the full Stage A pipeline for one viewport's already-scoped segments.

    ``segments`` must already be scoped to a single viewport (topology spec
    Section 4 -- viewport ownership is this function's caller's
    responsibility, not this function's). Returns a graph dict shaped exactly
    like ``pb_vector_geometry_v130.snap_geometry``'s own output
    (``{"nodes", "edges", "adjacency"}``), after intersection-splitting,
    endpoint-snapping, and collinear-merge have all been applied, plus an
    ``"excluded_segments"`` key recording what Section 6.11's pre-filter
    removed and why (never silently dropped from observability).

    ``exact_split_parent_lineage_shadow`` is explicit shadow-only provenance:
    retain the actual splitter emitter alongside existing plural containment
    parents. It does not alter topology or authorize structural wall roles.

    Two additional explicit source-only policies preserve same-side overlap
    intervals and immutable exactly equal vertices. Both are off by default;
    neither supplies structural wall, host, measurement or quantity authority.

    ``order_free_snap_shadow`` (default off) decides the endpoint snap from the
    geometry alone, so input order and stubs no longer than the tolerance cannot
    move a corner (pb_wall_room_topology_order_free_snap_shadow). Shadow only.

    ``retain_leaf_fragments_shadow`` (default off) also returns each split
    fragment's own endpoints and source ids before snapping, for the report-only
    lineage identity (pb_wall_lineage_identity_shadow). Nothing else changes.
    """
    if type(partition_exact_collinear_overlaps_shadow) is not bool:
        raise ValueError("exact collinear partition shadow must be explicit boolean")
    if partition_exact_collinear_overlaps_shadow and not (
        exact_endpoint_index_shadow and exact_split_parent_lineage_shadow
        and preserve_overlapping_spans_shadow and immutable_exact_endpoints_shadow
        and gap_snap_tolerance_pt == 0
    ):
        raise ValueError("exact collinear partition shadow requires all exact source-incidence policies")
    if type(immutable_exact_endpoints_shadow) is not bool:
        raise ValueError("immutable exact endpoint shadow must be explicit boolean")
    if immutable_exact_endpoints_shadow and not (exact_endpoint_index_shadow and gap_snap_tolerance_pt == 0):
        raise ValueError("immutable exact endpoint shadow requires indexed zero tolerance")
    if type(exact_endpoint_index_shadow) is not bool:
        raise ValueError("exact endpoint index shadow must be explicit boolean")
    if exact_endpoint_index_shadow and gap_snap_tolerance_pt != 0:
        raise ValueError("exact endpoint index shadow requires zero tolerance")
    if type(exact_split_parent_lineage_shadow) is not bool:
        raise ValueError("exact split parent lineage shadow must be explicit boolean")
    if type(retain_native_clip_sequence_shadow) is not bool:
        raise ValueError("native clip sequence shadow must be explicit boolean")
    if type(preserve_overlapping_spans_shadow) is not bool:
        raise ValueError("overlap preservation shadow must be explicit boolean")
    if type(complete_link_snap_shadow) is not bool:
        raise ValueError("complete link snap shadow must be explicit boolean")
    if complete_link_snap_shadow and (
        exact_endpoint_index_shadow
        or immutable_exact_endpoints_shadow
        or preserve_overlapping_spans_shadow
        or partition_exact_collinear_overlaps_shadow
    ):
        # Complete-link replay answers "which original endpoints may share one
        # positive-tolerance node"; the exact-incidence policies answer the
        # opposite question for zero tolerance. They act on the same W2 source
        # scope and have never been exercised together, so they stay exclusive.
        raise ValueError("complete link snap shadow is exclusive with the exact source-incidence shadows")
    if type(retain_leaf_fragments_shadow) is not bool:
        raise ValueError("leaf fragment retention shadow must be explicit boolean")
    if type(order_free_snap_shadow) is not bool:
        raise ValueError("order-free snap shadow must be explicit boolean")
    if order_free_snap_shadow and (
        gap_snap_tolerance_pt <= 0
        or complete_link_snap_shadow
        or exact_endpoint_index_shadow
        or immutable_exact_endpoints_shadow
        or partition_exact_collinear_overlaps_shadow
    ):
        # It replaces the positive-tolerance snap decision only.
        raise ValueError("order-free snap shadow requires the positive-tolerance snap alone")
    structural_segments, excluded_segments = filter_structural_segments(segments)
    point_pairs = _segments_to_point_pairs(structural_segments)
    parent_indexes: List[int] | None = [] if exact_split_parent_lineage_shadow else None
    split_pairs = split_segments_at_intersections(point_pairs, **(
        {"source_parent_indexes": parent_indexes} if parent_indexes is not None else {}
    ))
    split_segment_dicts = _point_pairs_to_segment_dicts(
        split_pairs, source_segments=structural_segments,
        source_parent_indexes=parent_indexes,
        retain_native_clip_sequence_shadow=retain_native_clip_sequence_shadow,
    )
    if partition_exact_collinear_overlaps_shadow:
        from pb_wall_room_topology_collinear_partition_shadow import partition_exact_collinear_fragments
        split_segment_dicts = partition_exact_collinear_fragments(split_segment_dicts)
    audit_short_source = os.environ.get("GPTMAX_W2_SHORT_SOURCE_AUDIT") == "1"
    if order_free_snap_shadow:
        from pb_wall_room_topology_order_free_snap_shadow import order_free_snap_geometry

        snapped_graph = order_free_snap_geometry(
            split_segment_dicts,
            gap_snap_tolerance_pt,
            include_endpoint_assignments=audit_short_source,
        )
    else:
        snapped_graph = _snap_geometry_indexed(
            split_segment_dicts,
            tolerance_pt=gap_snap_tolerance_pt,
            include_endpoint_assignments=audit_short_source,
            **({"exact_endpoint_index_shadow": True} if exact_endpoint_index_shadow else {}),
            **({"immutable_exact_endpoints_shadow": True} if immutable_exact_endpoints_shadow else {}),
            **({"complete_link_snap_shadow": True} if complete_link_snap_shadow else {}),
        )
    isolate_graph_lineage(snapped_graph)
    snap_collapsed_fragments = observe_snap_collapsed_fragments(
        split_segment_dicts, snapped_graph
    )
    merged_graph = _merge_collinear_degree_two_nodes_indexed(
        snapped_graph, angle_tolerance_deg=collinear_angle_tolerance_deg,
        **({"preserve_overlapping_spans_shadow": True} if preserve_overlapping_spans_shadow else {}),
    )
    merged_graph["excluded_segments"] = excluded_segments
    merged_graph["snap_collapsed_fragments"] = snap_collapsed_fragments
    if complete_link_snap_shadow:
        merged_graph["complete_link_snap_shadow"] = (
            snapped_graph["complete_link_snap_shadow"]
        )
    if order_free_snap_shadow:
        merged_graph["order_free_snap_shadow"] = snapped_graph["order_free_snap_shadow"]
    if retain_leaf_fragments_shadow:
        merged_graph["leaf_fragments_shadow"] = {
            str(fragment.get("id")): {
                "points": (fragment.get("x1"), fragment.get("y1"), fragment.get("x2"), fragment.get("y2")),
                "source_primitive_ids": tuple(
                    (fragment.get(LINEAGE_KEY) or {}).get("source_primitive_ids") or ()
                ),
            }
            for fragment in split_segment_dicts
        }
    # Explicit opt-in diagnostic only. This is an observational source
    # provenance ledger; it never changes the wall graph or creates hosts.
    if audit_short_source:
        merged_graph["short_source_fragment_retention_audit"] = (
            audit_short_source_fragments(
                split_segment_dicts, snapped_graph, merged_graph,
                max_length_pt=gap_snap_tolerance_pt,
                producer_reported_collapsed_fragments=snap_collapsed_fragments,
            )
        )
    return merged_graph
