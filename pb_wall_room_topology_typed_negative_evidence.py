"""Shadow typed-negative semantic evidence over retained and excluded W2 geometry (U2).

Perception nominates. Geometry relates. This module does not publish
quantities and does not delete or restore graph edges. Existing W2 metadata
exclusions stay unchanged. Status never becomes CORROBORATED.

Excluded primitives stay excluded. They may carry zero or more evidence atoms
at once; conflicting kinds remain CONFLICT. Exclusion reason codes may
support a nomination and are not a single-label winner.

Reuses ``EvidenceAtom`` / ``EvidenceResolutionStatus`` / ``stable_contract_id``.
"""
from __future__ import annotations

import math
from bisect import bisect_left, bisect_right
from collections import defaultdict
from contextlib import contextmanager
from contextvars import ContextVar
from typing import Any, Dict, List, Mapping, Optional, Sequence, Tuple

from pb_migration_contracts import EvidenceAtom, EvidenceResolutionStatus, stable_contract_id
from pb_wall_room_topology_primitive_lineage import LINEAGE_KEY

KIND_PHYSICAL_WALL = "physical_wall_linework"
KIND_DIMENSION = "dimension_annotation"
KIND_GLAZING = "glazing"
KIND_FURNITURE = "furniture"
KIND_TABLE = "table_or_schedule_frame"
KIND_GRID = "grid"
KIND_HATCH = "hatch_or_pattern"
KIND_SYMBOL = "symbol"
KIND_ANNOTATION_BORDER = "annotation_border"
KIND_UNKNOWN = "unknown"

POLARITY_SUPPORTING = "supporting"
POLARITY_OPPOSING = "opposing"
POLARITY_UNKNOWN = "unknown"

METHOD = "typed_negative_geometry_shadow"
GRAPH_ATOMS_KEY = "semantic_evidence_atoms"

_SUPPORTING_KINDS = frozenset({KIND_PHYSICAL_WALL})
_OPPOSING_KINDS = frozenset(
    {
        KIND_DIMENSION,
        KIND_GLAZING,
        KIND_FURNITURE,
        KIND_TABLE,
        KIND_GRID,
        KIND_HATCH,
        KIND_SYMBOL,
        KIND_ANNOTATION_BORDER,
    }
)

_ORTHO_DEG = 18.0
_PARALLEL_DEG = 12.0

# Exclusion reasons may support a kind. They never erase other nominations.
_EXCLUSION_KIND_HINTS = {
    "hatch_layer_excluded": (KIND_HATCH, POLARITY_OPPOSING, "exclusion_reason_hatch_layer"),
    "dimension_layer_excluded": (KIND_DIMENSION, POLARITY_OPPOSING, "exclusion_reason_dimension_layer"),
    "text_frame_layer_excluded": (KIND_ANNOTATION_BORDER, POLARITY_OPPOSING, "exclusion_reason_text_frame"),
}


def _exclusion_reason_codes(item: Mapping[str, Any]) -> Tuple[str, ...]:
    raw = item.get("raw") if "raw" in item and isinstance(item.get("raw"), Mapping) else item
    codes = [str(code) for code in (raw.get("reason_codes") or []) if code not in (None, "")]
    return tuple(sorted(set(codes)))


def _exclusion_hint_nominations(target: Mapping[str, Any]) -> List[Dict[str, Any]]:
    nominations: List[Dict[str, Any]] = []
    seen = set()
    for code in _exclusion_reason_codes(target):
        hint = _EXCLUSION_KIND_HINTS.get(code)
        if hint is None or hint[0] in seen:
            continue
        kind, polarity, reason = hint
        seen.add(kind)
        nominations.append(
            {
                "kind": kind,
                "polarity": polarity,
                "confidence": 0.35,
                "reason_codes": (reason, code),
                "feature_basis": {"exclusion_reason_codes": list(_exclusion_reason_codes(target))},
            }
        )
    return nominations


def _lineage_ids(edge: Mapping[str, Any]) -> List[str]:
    payload = edge.get(LINEAGE_KEY) or {}
    ids = [str(item) for item in (payload.get("source_primitive_ids") or []) if item not in (None, "")]
    raw = edge.get("id")
    if raw not in (None, "") and str(raw) not in ids:
        ids.append(str(raw))
    return sorted(set(ids))


def _length(x1: float, y1: float, x2: float, y2: float) -> float:
    return math.hypot(x2 - x1, y2 - y1)


def _angle_deg(x1: float, y1: float, x2: float, y2: float) -> float:
    return math.degrees(math.atan2(y2 - y1, x2 - x1)) % 180.0


def _angle_delta(a: float, b: float) -> float:
    d = abs(a - b) % 180.0
    return min(d, 180.0 - d)


def _mid(x1: float, y1: float, x2: float, y2: float) -> Tuple[float, float]:
    return ((x1 + x2) / 2.0, (y1 + y2) / 2.0)


def _bbox(x1: float, y1: float, x2: float, y2: float) -> Tuple[float, float, float, float]:
    return (min(x1, x2), min(y1, y2), max(x1, x2), max(y1, y2))


def _point_to_seg(px: float, py: float, x1: float, y1: float, x2: float, y2: float) -> float:
    dx, dy = x2 - x1, y2 - y1
    denom = dx * dx + dy * dy
    if denom <= 1e-12:
        return math.hypot(px - x1, py - y1)
    t = max(0.0, min(1.0, ((px - x1) * dx + (py - y1) * dy) / denom))
    return math.hypot(px - (x1 + t * dx), py - (y1 + t * dy))


def _project_t(px: float, py: float, x1: float, y1: float, x2: float, y2: float) -> float:
    dx, dy = x2 - x1, y2 - y1
    denom = dx * dx + dy * dy
    if denom <= 1e-12:
        return 0.0
    return ((px - x1) * dx + (py - y1) * dy) / denom


def _gaps_regular(values: Sequence[float]) -> bool:
    if len(values) < 2:
        return False
    ordered = sorted(values)
    gaps = [ordered[i + 1] - ordered[i] for i in range(len(ordered) - 1)]
    gaps = [g for g in gaps if g > 1e-6]
    if len(gaps) < 2:
        return False
    mid = sorted(gaps)[len(gaps) // 2]
    if mid <= 1e-6:
        return False
    return max(gaps) / mid <= 2.4 and min(gaps) / mid >= 0.4



_SOURCE_GRID_REASON = "source_lineage_dense_orthogonal_lattice"
_SOURCE_GRID_COORD_TOL = 1e-6
_SOURCE_GRID_MIN_GAP_SUPPORT = 3
_SOURCE_GRID_MIN_PERPENDICULAR_INTERSECTIONS = 2

# Shadow switch (default off, 2026-12-12). One sheet can carry several floor-tile lattices drawn in the same graphic
# state but at different spacings (one per room). Pooled, a line of one lattice can sit between two lines of another, so
# its immediate pooled neighbours are not at the lattice spacing and the line is not nominated. With the switch on, a
# line's neighbours are only the parallel same-style lines whose extent overlaps it: the lines of its own lattice.
_LOCAL_LATTICE_SHADOW: ContextVar[bool] = ContextVar("source_grid_local_lattice_shadow", default=False)


@contextmanager
def source_grid_local_lattice_shadow(enabled: bool = True):
    """Within this block the composite-room grid sidecar judges each lattice by its own overlapping lines."""
    if type(enabled) is not bool:
        raise TypeError("source_grid_local_lattice_shadow requires an explicit boolean")
    token = _LOCAL_LATTICE_SHADOW.set(enabled)
    try:
        yield
    finally:
        _LOCAL_LATTICE_SHADOW.reset(token)


def _source_grid_local_gaps(records, orientation: str) -> List[Tuple[float, ...]]:
    """For each record, the gaps to the nearest overlapping parallel record on each side (0 to 2 values)."""
    rows = sorted(
        (_source_grid_axis_coordinate(record, orientation), *_source_grid_interval(record, orientation), index)
        for index, record in enumerate(records)
    )
    gaps: List[Tuple[float, ...]] = [()] * len(records)
    for position, (coordinate, start, end, index) in enumerate(rows):
        found = []
        for step in (-1, 1):
            other = position + step
            while 0 <= other < len(rows):
                other_coordinate, other_start, other_end, _other_index = rows[other]
                if (abs(other_coordinate - coordinate) > _SOURCE_GRID_COORD_TOL
                        and min(end, other_end) - max(start, other_start) > _SOURCE_GRID_COORD_TOL):
                    found.append(abs(other_coordinate - coordinate))
                    break
                other += step
        gaps[index] = tuple(found)
    return gaps


# A CAD lattice line is often broken where a symbol or tag sits on it. The wall graph joins collinear pieces across a
# break up to its own snap tolerance, so a short end piece decides whether the joined wall is grid. Under the shadow
# switch a same-family piece on a proven line's exact coordinate, within that tolerance of it, continues the line.
_SOURCE_GRID_CONTINUATION_GAP_PT = 2.5   # pb_wall_room_topology_stage_a.DEFAULT_GAP_SNAP_TOLERANCE_PT


def _source_grid_continuations(records, orientation: str, proven_ids: set, record_ids: Sequence[str]) -> Dict[str, str]:
    """Unproven records that continue a proven record on the same coordinate across a break of at most 2.5 pt."""
    rows: Dict[float, List[Tuple[float, float, str]]] = defaultdict(list)
    for record, source_id in zip(records, record_ids):
        if source_id:
            rows[_source_grid_axis_coordinate(record, orientation)].append(
                (*_source_grid_interval(record, orientation), source_id))
    continued: Dict[str, str] = {}
    for pieces in rows.values():
        pieces.sort()
        changed = True
        while changed:
            changed = False
            for start, end, source_id in pieces:
                if source_id in proven_ids or source_id in continued:
                    continue
                for other_start, other_end, other_id in pieces:
                    if other_id == source_id or not (other_id in proven_ids or other_id in continued):
                        continue
                    gap = max(other_start - end, start - other_end)
                    if gap <= _SOURCE_GRID_CONTINUATION_GAP_PT:
                        continued[source_id] = continued.get(other_id, other_id)
                        changed = True
                        break
    return continued


def _source_grid_supported(gap: float, ordered: Sequence[float], tolerance: float) -> bool:
    return bisect_right(ordered, gap + tolerance) - bisect_left(ordered, gap - tolerance) >= _SOURCE_GRID_MIN_GAP_SUPPORT


def _stable_source_grid_value(value: Any) -> Any:
    if isinstance(value, float):
        if not math.isfinite(value):
            return str(value)
        return round(value, 9)
    if isinstance(value, (list, tuple)):
        return tuple(_stable_source_grid_value(item) for item in value)
    if isinstance(value, Mapping):
        return tuple(
            sorted(
                (str(key), _stable_source_grid_value(item))
                for key, item in value.items()
            )
        )
    return value


def _source_grid_record_key(record: Mapping[str, Any]) -> Tuple[Any, ...]:
    return tuple(
        _stable_source_grid_value(record.get(key))
        for key in (
            "id",
            "kind",
            "kind_present",
            "x1",
            "y1",
            "x2",
            "y2",
            "page_coords_present",
            "path_index",
            "width",
            "width_present",
            "stroke",
            "stroke_present",
            "fill",
            "fill_present",
            "layer",
            "layer_present",
            "dashes",
            "dashes_present",
        )
    )


def _source_grid_orientation(record: Mapping[str, Any]) -> Optional[str]:
    if not bool(record.get("page_coords_present")):
        return None
    try:
        x1 = float(record["x1"])
        y1 = float(record["y1"])
        x2 = float(record["x2"])
        y2 = float(record["y2"])
    except (KeyError, TypeError, ValueError, OverflowError):
        return None
    if not all(math.isfinite(value) for value in (x1, y1, x2, y2)):
        return None
    if abs(y2 - y1) <= _SOURCE_GRID_COORD_TOL and abs(x2 - x1) > _SOURCE_GRID_COORD_TOL:
        return "horizontal"
    if abs(x2 - x1) <= _SOURCE_GRID_COORD_TOL and abs(y2 - y1) > _SOURCE_GRID_COORD_TOL:
        return "vertical"
    return None


def _source_grid_solid_dashes(value: object) -> bool:
    return " ".join(str(value or "").strip().split()) in {"", "[]", "[] 0", "[ ] 0"}


def _source_grid_style(record: Mapping[str, Any]) -> Optional[Tuple[Any, ...]]:
    if not bool(record.get("kind_present")) or str(record.get("kind") or "") != "line":
        return None
    if _source_grid_orientation(record) is None:
        return None
    if not bool(record.get("width_present")) or not bool(record.get("stroke_present")):
        return None
    if bool(record.get("fill_present")):
        return None
    if bool(record.get("layer_present")) and "wall" in str(record.get("layer") or "").lower():
        return None
    if bool(record.get("dashes_present")) and not _source_grid_solid_dashes(record.get("dashes")):
        return None
    try:
        width = float(record.get("width"))
    except (TypeError, ValueError, OverflowError):
        return None
    if not math.isfinite(width) or width <= 0.0:
        return None
    return (
        round(width, 9),
        _stable_source_grid_value(record.get("stroke")),
        _source_grid_solid_dashes(record.get("dashes")),
    )


def _source_grid_axis_coordinate(record: Mapping[str, Any], orientation: str) -> float:
    if orientation == "horizontal":
        return round((float(record["y1"]) + float(record["y2"])) * 0.5, 6)
    return round((float(record["x1"]) + float(record["x2"])) * 0.5, 6)


def _source_grid_interval(
    record: Mapping[str, Any], orientation: str
) -> Tuple[float, float]:
    if orientation == "horizontal":
        values = (float(record["x1"]), float(record["x2"]))
    else:
        values = (float(record["y1"]), float(record["y2"]))
    return tuple(sorted(values))


def _source_grid_spacing(
    coordinates: Sequence[float],
    *,
    tolerance: float,
) -> Tuple[float, int]:
    values = tuple(sorted({round(float(value), 6) for value in coordinates}))
    gaps = tuple(
        right - left
        for left, right in zip(values, values[1:])
        if right - left > _SOURCE_GRID_COORD_TOL
    )
    if not gaps:
        return 0.0, 0
    best_spacing = 0.0
    best_support = 0
    # Sorted sliding window preserves the original subtraction predicate,
    # including floating-point tolerance boundaries and smallest-gap ties.
    ordered = sorted(gaps)
    lower = upper = 0
    for candidate in ordered:
        while lower < len(ordered) and candidate - ordered[lower] > tolerance:
            lower += 1
        upper = max(upper, lower)
        while upper < len(ordered) and ordered[upper] - candidate <= tolerance:
            upper += 1
        support = upper - lower
        if support > best_support or (
            support == best_support
            and (best_spacing <= 0.0 or candidate < best_spacing)
        ):
            best_spacing = candidate
            best_support = support
    return best_spacing, best_support


def _source_grid_candidate_on_spacing(
    record: Mapping[str, Any],
    *,
    orientation: str,
    coordinates: Sequence[float],
    spacing: float,
    tolerance: float,
) -> bool:
    if spacing <= 0.0:
        return False
    values = tuple(sorted({round(float(value), 6) for value in coordinates}))
    coordinate = _source_grid_axis_coordinate(record, orientation)
    try:
        index = values.index(coordinate)
    except ValueError:
        return False
    gaps = []
    if index > 0:
        gaps.append(coordinate - values[index - 1])
    if index + 1 < len(values):
        gaps.append(values[index + 1] - coordinate)
    return any(abs(value - spacing) <= tolerance for value in gaps)


def _source_grid_perpendicular_intersections(
    record: Mapping[str, Any],
    *,
    orientation: str,
    perpendicular: Sequence[Mapping[str, Any]],
) -> int:
    start, end = _source_grid_interval(record, orientation)
    fixed = _source_grid_axis_coordinate(record, orientation)
    crossings = set()
    for other in perpendicular:
        other_orientation = "vertical" if orientation == "horizontal" else "horizontal"
        other_fixed = _source_grid_axis_coordinate(other, other_orientation)
        other_start, other_end = _source_grid_interval(other, other_orientation)
        if (
            start - _SOURCE_GRID_COORD_TOL
            <= other_fixed
            <= end + _SOURCE_GRID_COORD_TOL
            and other_start - _SOURCE_GRID_COORD_TOL
            <= fixed
            <= other_end + _SOURCE_GRID_COORD_TOL
        ):
            crossings.add(round(other_fixed, 6))
    return len(crossings)


def _source_grid_crossing_index(perpendicular, orientation):
    other_orientation = "vertical" if orientation == "horizontal" else "horizontal"
    rows = sorted(
        (_source_grid_axis_coordinate(r, other_orientation),
         *_source_grid_interval(r, other_orientation))
        for r in perpendicular
    )
    return tuple(r[0] for r in rows), tuple(rows)


def _indexed_source_grid_crossings(record, orientation, index):
    coordinates, rows = index
    start, end = _source_grid_interval(record, orientation)
    fixed = _source_grid_axis_coordinate(record, orientation)
    lo = bisect_left(coordinates, start - _SOURCE_GRID_COORD_TOL)
    hi = bisect_right(coordinates, end + _SOURCE_GRID_COORD_TOL)
    return len({
        round(other_fixed, 6)
        for other_fixed, other_start, other_end in rows[lo:hi]
        if other_start - _SOURCE_GRID_COORD_TOL <= fixed <= other_end + _SOURCE_GRID_COORD_TOL
    })


def _source_lineage_grid_nominations(
    context: Sequence[Mapping[str, Any]],
    *,
    local_lattice: bool = False,
) -> Dict[str, Dict[str, Any]]:
    """Recover grid opposition from immutable U1 native-source lineage.

    Stage A splits long crossing source lines at every intersection. The legacy
    U2 grid heuristic intentionally reads W2 fragment geometry, so a dense source
    lattice can become many short fragments that no longer look like long
    parallels. This helper reconstructs only the original producer-owned source
    line records already carried by U1. It emits the existing KIND_GRID role;
    it never deletes geometry or raises authority.

    Positive nomination is deliberately source-relative and fail-closed:
    - exact native line coordinates and singleton source paths;
    - explicit solid stroke/width, no fill, and no wall-named layer;
    - more than one explicit source width, with only the thinnest family eligible;
    - the same graphic-state family present on both orthogonal axes;
    - repeated source-coordinate spacing; and
    - at least two perpendicular intersections for the nominated source line.
    """

    records_by_id: Dict[str, List[Mapping[str, Any]]] = defaultdict(list)
    for item in context:
        raw = item.get("raw")
        if not isinstance(raw, Mapping):
            continue
        lineage = raw.get(LINEAGE_KEY)
        if not isinstance(lineage, Mapping):
            continue
        for source_record in lineage.get("source_records") or ():
            if not isinstance(source_record, Mapping):
                continue
            source_id = str(source_record.get("id") or "").strip()
            if source_id:
                records_by_id[source_id].append(source_record)

    unique_records: Dict[str, Mapping[str, Any]] = {}
    for source_id, candidates in records_by_id.items():
        keys = {_source_grid_record_key(record) for record in candidates}
        if len(keys) == 1:
            unique_records[source_id] = candidates[0]

    explicit_widths = set()
    for record in unique_records.values():
        if not bool(record.get("width_present")):
            continue
        try:
            width = float(record.get("width"))
        except (TypeError, ValueError, OverflowError):
            continue
        if math.isfinite(width) and width > 0.0:
            explicit_widths.add(round(width, 9))
    if len(explicit_widths) < 2:
        return {}
    minimum_width = min(explicit_widths)

    path_members: Dict[object, set[str]] = defaultdict(set)
    for source_id, record in unique_records.items():
        path_index = record.get("path_index")
        if path_index is not None:
            path_members[path_index].add(source_id)

    families: Dict[Tuple[Any, ...], Dict[str, List[Mapping[str, Any]]]] = defaultdict(
        lambda: {"horizontal": [], "vertical": []}
    )
    record_id_by_key: Dict[Tuple[Any, ...], str] = {}
    for source_id, record in unique_records.items():
        style = _source_grid_style(record)
        orientation = _source_grid_orientation(record)
        path_index = record.get("path_index")
        if (
            style is None
            or orientation is None
            or float(style[0]) != minimum_width
            or path_index is None
            or len(path_members.get(path_index, ())) != 1
        ):
            continue
        families[style][orientation].append(record)
        record_id_by_key[_source_grid_record_key(record)] = source_id

    proven: Dict[str, Dict[str, Any]] = {}
    for style, axes in families.items():
        horizontal = tuple(axes["horizontal"])
        vertical = tuple(axes["vertical"])
        if not horizontal or not vertical:
            continue
        tolerance = max(float(style[0]), _SOURCE_GRID_COORD_TOL)
        summaries = {}
        for orientation, records in (
            ("horizontal", horizontal),
            ("vertical", vertical),
        ):
            coordinates = tuple(
                _source_grid_axis_coordinate(record, orientation)
                for record in records
            )
            spacing, support = _source_grid_spacing(
                coordinates,
                tolerance=tolerance,
            )
            summaries[orientation] = (coordinates, spacing, support)

        for orientation, records, perpendicular in (
            ("horizontal", horizontal, vertical),
            ("vertical", vertical, horizontal),
        ):
            coordinates, spacing, support = summaries[orientation]
            # With the local-lattice switch each record is checked against repeated local gaps below instead.
            if support < _SOURCE_GRID_MIN_GAP_SUPPORT and not local_lattice:
                continue
            values = tuple(sorted({round(float(value), 6) for value in coordinates}))
            eligible_coordinates = set()
            if spacing > 0.0:
                for left, right in zip(values, values[1:]):
                    if abs((right - left) - spacing) <= tolerance:
                        eligible_coordinates.update((left, right))
            other_orientation = "vertical" if orientation == "horizontal" else "horizontal"
            perpendicular_count = len({
                _source_grid_axis_coordinate(other, other_orientation)
                for other in perpendicular
            })
            parallel_count = len(set(coordinates))
            crossing_index = _source_grid_crossing_index(perpendicular, orientation)
            local_gaps = _source_grid_local_gaps(records, orientation) if local_lattice else None
            ordered_local = sorted(g for pair in local_gaps for g in pair) if local_lattice else ()
            for position, record in enumerate(records):
                if local_lattice:
                    if not any(_source_grid_supported(g, ordered_local, tolerance) for g in local_gaps[position]):
                        continue
                elif _source_grid_axis_coordinate(record, orientation) not in eligible_coordinates:
                    continue
                intersections = _indexed_source_grid_crossings(record, orientation, crossing_index)
                if intersections < _SOURCE_GRID_MIN_PERPENDICULAR_INTERSECTIONS:
                    continue
                source_id = record_id_by_key.get(_source_grid_record_key(record))
                if not source_id:
                    continue
                proven[source_id] = {
                    "source_primitive_id": source_id,
                    "orientation": orientation,
                    "family_width_pt": float(style[0]),
                    "parallel_coordinate_count": parallel_count,
                    "perpendicular_coordinate_count": perpendicular_count,
                    "repeated_parallel_gap_count": support,
                    "perpendicular_intersection_count": intersections,
                    "representative_spacing_pt": round(spacing, 6),
                }
            if local_lattice:
                ids = [record_id_by_key.get(_source_grid_record_key(record)) for record in records]
                for source_id, parent in _source_grid_continuations(records, orientation, set(proven), ids).items():
                    proven[source_id] = {**proven[parent], "source_primitive_id": source_id,
                                         "collinear_continuation_of": parent}

    nominations: Dict[str, Dict[str, Any]] = {}
    for target in context:
        raw = target.get("raw")
        if not isinstance(raw, Mapping):
            continue
        lineage = raw.get(LINEAGE_KEY)
        if not isinstance(lineage, Mapping):
            continue
        source_ids = tuple(
            sorted(
                {
                    str(record.get("id") or "").strip()
                    for record in lineage.get("source_records") or ()
                    if isinstance(record, Mapping)
                    and str(record.get("id") or "").strip()
                }
            )
        )
        if not source_ids or any(source_id not in proven for source_id in source_ids):
            continue
        feature_rows = [proven[source_id] for source_id in source_ids]
        nominations[target["id"]] = {
            "kind": KIND_GRID,
            "polarity": POLARITY_OPPOSING,
            "confidence": 0.6,
            "reason_codes": (_SOURCE_GRID_REASON,),
            "feature_basis": {
                "source_primitive_ids": list(source_ids),
                "source_lineage_grid_proof": feature_rows,
            },
        }
    return nominations


def _as_geom(item: Mapping[str, Any]) -> Optional[Dict[str, Any]]:
    try:
        x1 = float(item["x1"])
        y1 = float(item["y1"])
        x2 = float(item["x2"])
        y2 = float(item["y2"])
    except (KeyError, TypeError, ValueError):
        return None
    length = _length(x1, y1, x2, y2)
    if length <= 1e-9:
        return None
    return {
        "id": str(item.get("id") or ""),
        "x1": x1,
        "y1": y1,
        "x2": x2,
        "y2": y2,
        "length": length,
        "angle": _angle_deg(x1, y1, x2, y2),
        "mid": _mid(x1, y1, x2, y2),
        "source_primitive_ids": _lineage_ids(item),
        "raw": item,
    }


def _context_items(graph: Mapping[str, Any]) -> List[Dict[str, Any]]:
    items: List[Dict[str, Any]] = []
    for edge in graph.get("edges") or []:
        geom = _as_geom(edge)
        if geom:
            geom["retained"] = True
            items.append(geom)
    for segment in graph.get("excluded_segments") or []:
        geom = _as_geom(segment)
        if geom:
            geom["retained"] = False
            items.append(geom)
    items.sort(key=lambda item: (item["id"], item["x1"], item["y1"], item["x2"], item["y2"]))
    return items


def _word_inside(word: Mapping[str, Any], box: Tuple[float, float, float, float]) -> bool:
    bbox = word.get("bbox") or []
    if len(bbox) != 4:
        return False
    x0, y0, x1, y1 = (float(v) for v in bbox)
    return box[0] <= x0 and box[1] <= y0 and box[2] >= x1 and box[3] >= y1


def _rectangle_loops(graph: Mapping[str, Any], by_id: Mapping[str, Mapping[str, Any]]) -> List[Tuple[str, ...]]:
    """Walk 4-cycles from Stage-A adjacency. Do not scan every 4-tuple of edges."""
    adjacency: Dict[int, List[Tuple[int, str]]] = defaultdict(list)
    pair_edges: Dict[Tuple[int, int], List[str]] = defaultdict(list)
    for edge in graph.get("edges") or []:
        edge_id = str(edge.get("id") or "")
        if edge_id not in by_id or "a" not in edge or "b" not in edge:
            continue
        a, b = int(edge["a"]), int(edge["b"])
        adjacency[a].append((b, edge_id))
        adjacency[b].append((a, edge_id))
        pair_edges[(a, b)].append(edge_id)
        pair_edges[(b, a)].append(edge_id)
    loops: List[Tuple[str, ...]] = []
    seen = set()
    for start in sorted(adjacency):
        for n1, e1 in adjacency[start]:
            if n1 <= start:
                continue
            for n2, e2 in adjacency[n1]:
                if n2 <= start:
                    continue
                for n3, e3 in adjacency[n2]:
                    if n3 <= n1 or n3 == n2:
                        continue
                    closing_edges = pair_edges.get((n3, start))
                    if not closing_edges:
                        continue
                    for e4 in closing_edges:
                        members = tuple(sorted({e1, e2, e3, e4}))
                        if len(members) != 4 or members in seen:
                            continue
                        sides = [by_id[item] for item in members]
                        angles = [item["angle"] for item in sides]
                        ortho = 0
                        para = 0
                        for i, left in enumerate(angles):
                            for right in angles[i + 1 :]:
                                delta = _angle_delta(left, right)
                                if delta <= _PARALLEL_DEG:
                                    para += 1
                                elif abs(delta - 90.0) <= _ORTHO_DEG:
                                    ortho += 1
                        if para >= 2 and ortho >= 2:
                            seen.add(members)
                            loops.append(members)
    return loops


def _loop_bbox(loop: Sequence[str], by_id: Mapping[str, Mapping[str, Any]]) -> Tuple[float, float, float, float]:
    xs: List[float] = []
    ys: List[float] = []
    for edge_id in loop:
        item = by_id[edge_id]
        xs.extend([item["x1"], item["x2"]])
        ys.extend([item["y1"], item["y2"]])
    return (min(xs), min(ys), max(xs), max(ys))


def _inside_box(item: Mapping[str, Any], box: Tuple[float, float, float, float], pad: float = 0.0) -> bool:
    x0, y0, x1, y1 = box
    return (
        x0 - pad <= item["x1"] <= x1 + pad
        and y0 - pad <= item["y1"] <= y1 + pad
        and x0 - pad <= item["x2"] <= x1 + pad
        and y0 - pad <= item["y2"] <= y1 + pad
    )


def _line_family_key(item: Mapping[str, Any]) -> Tuple[Any, ...]:
    angle = round(item["angle"] / 6.0) * 6.0
    ux = math.cos(math.radians(angle))
    uy = math.sin(math.radians(angle))
    offset = item["x1"] * (-uy) + item["y1"] * ux
    return (round(ux, 2), round(uy, 2), round(offset, 1))


def _family_host(members: Sequence[Mapping[str, Any]]) -> Dict[str, Any]:
    first = members[0]
    ux = math.cos(math.radians(first["angle"]))
    uy = math.sin(math.radians(first["angle"]))
    points = []
    for item in members:
        points.append((item["x1"], item["y1"]))
        points.append((item["x2"], item["y2"]))
    projections = [px * ux + py * uy for px, py in points]
    lo = min(projections)
    hi = max(projections)
    x1, y1 = lo * ux, lo * uy
    x2, y2 = hi * ux, hi * uy
    # Recover the offset so the reconstructed host sits on the family line.
    offset = first["x1"] * (-uy) + first["y1"] * ux
    x1, y1 = x1 + (-uy) * offset, y1 + ux * offset
    x2, y2 = x2 + (-uy) * offset, y2 + ux * offset
    host = {
        "id": "+".join(sorted(item["id"] for item in members)),
        "x1": x1,
        "y1": y1,
        "x2": x2,
        "y2": y2,
        "length": _length(x1, y1, x2, y2),
        "angle": first["angle"],
        "mid": _mid(x1, y1, x2, y2),
        "source_primitive_ids": sorted({pid for item in members for pid in item["source_primitive_ids"]}),
        "raw": members[0]["raw"],
        "member_ids": [item["id"] for item in members],
    }
    return host


def _array_nominations(
    host: Mapping[str, Any],
    context: Sequence[Mapping[str, Any]],
    family_len_by_id: Optional[Mapping[str, float]] = None,
) -> List[Dict[str, Any]]:
    host_len = host["length"]
    if host_len <= 1e-6:
        return []
    family_len_by_id = family_len_by_id or {}
    member_ids = set(host.get("member_ids") or [host["id"]])
    others = [item for item in context if item["id"] not in member_ids]
    near = [
        item
        for item in others
        if _point_to_seg(item["mid"][0], item["mid"][1], host["x1"], host["y1"], host["x2"], host["y2"])
        <= max(host_len * 0.12, 1e-6)
    ]
    nominations: List[Dict[str, Any]] = []
    ticks = [
        item
        for item in near
        if family_len_by_id.get(item["id"], item["length"]) / host_len <= 0.22
        and _angle_delta(item["angle"], host["angle"]) >= 90.0 - _ORTHO_DEG
    ]
    tick_ts = [
        _project_t(item["mid"][0], item["mid"][1], host["x1"], host["y1"], host["x2"], host["y2"])
        for item in ticks
    ]
    if len(ticks) >= 2 and (_gaps_regular(tick_ts) or len(ticks) >= 3):
        nominations.append(
            {
                "kind": KIND_DIMENSION,
                "polarity": POLARITY_OPPOSING,
                "confidence": 0.55,
                "reason_codes": ("perpendicular_tick_array",),
                "feature_basis": {"tick_count": len(ticks), "host_length": host_len},
            }
        )
    hatch = [
        item
        for item in near
        if family_len_by_id.get(item["id"], item["length"]) / host_len <= 0.28
    ]
    if len(hatch) >= 6:
        lengths = [item["length"] for item in hatch]
        mean = sum(lengths) / len(lengths)
        spread = max(abs(v - mean) for v in lengths) / max(mean, 1e-6)
        if spread <= 0.45:
            nominations.append(
                {
                    "kind": KIND_HATCH,
                    "polarity": POLARITY_OPPOSING,
                    "confidence": 0.5,
                    "reason_codes": ("dense_short_near_host",),
                    "feature_basis": {"near_short_count": len(hatch), "length_spread": spread},
                }
            )
    mullions = [
        item
        for item in others
        if 0.12 <= family_len_by_id.get(item["id"], item["length"]) / host_len <= 0.6
        and _angle_delta(item["angle"], host["angle"]) <= _PARALLEL_DEG
        and _point_to_seg(item["mid"][0], item["mid"][1], host["x1"], host["y1"], host["x2"], host["y2"])
        <= host_len * 0.2
    ]
    crossing_mullions = [
        item
        for item in others
        if 0.12 <= family_len_by_id.get(item["id"], item["length"]) / host_len <= 0.7
        and _angle_delta(item["angle"], host["angle"]) >= 90.0 - _ORTHO_DEG
        and _point_to_seg(item["mid"][0], item["mid"][1], host["x1"], host["y1"], host["x2"], host["y2"])
        <= host_len * 0.15
    ]
    mullion_pool = crossing_mullions or mullions
    mullion_ts = [
        _project_t(item["mid"][0], item["mid"][1], host["x1"], host["y1"], host["x2"], host["y2"])
        for item in mullion_pool
    ]
    if len(mullion_pool) >= 3 and _gaps_regular(mullion_ts) and len(hatch) < 6:
        nominations.append(
            {
                "kind": KIND_GLAZING,
                "polarity": POLARITY_OPPOSING,
                "confidence": 0.5,
                "reason_codes": ("regular_parallel_mullion_array",),
                "feature_basis": {"mullion_count": len(mullion_pool)},
            }
        )
    grid = [
        item
        for item in others
        if item["length"] / host_len >= 0.5
        and _angle_delta(item["angle"], host["angle"]) <= _PARALLEL_DEG
    ]
    grid_offsets = [
        (item["mid"][0] - host["mid"][0]) * math.sin(math.radians(host["angle"]))
        - (item["mid"][1] - host["mid"][1]) * math.cos(math.radians(host["angle"]))
        for item in grid
    ]
    if len(grid) >= 3 and _gaps_regular(grid_offsets):
        nominations.append(
            {
                "kind": KIND_GRID,
                "polarity": POLARITY_OPPOSING,
                "confidence": 0.5,
                "reason_codes": ("regular_long_parallels",),
                "feature_basis": {"parallel_count": len(grid)},
            }
        )
    table_cross = [
        item
        for item in others
        if 0.3 <= family_len_by_id.get(item["id"], item["length"]) / host_len <= 1.4
        and _angle_delta(item["angle"], host["angle"]) >= 90.0 - _ORTHO_DEG
        and _point_to_seg(item["mid"][0], item["mid"][1], host["x1"], host["y1"], host["x2"], host["y2"])
        <= host_len * 0.12
    ]
    table_ts = [
        _project_t(item["mid"][0], item["mid"][1], host["x1"], host["y1"], host["x2"], host["y2"])
        for item in table_cross
    ]
    if len(table_cross) >= 3 and _gaps_regular(table_ts) and len(hatch) < 6:
        nominations.append(
            {
                "kind": KIND_TABLE,
                "polarity": POLARITY_OPPOSING,
                "confidence": 0.5,
                "reason_codes": ("regular_long_crossers",),
                "feature_basis": {"crosser_count": len(table_cross)},
            }
        )
    return nominations


def _nominations_for_target(
    target: Mapping[str, Any],
    context: Sequence[Mapping[str, Any]],
    *,
    words: Sequence[Mapping[str, Any]],
    loops: Sequence[Tuple[str, ...]],
    by_id: Mapping[str, Mapping[str, Any]],
) -> List[Dict[str, Any]]:
    host_len = target["length"]
    others = [item for item in context if item["id"] != target["id"]]
    near = [
        item
        for item in others
        if _point_to_seg(item["mid"][0], item["mid"][1], target["x1"], target["y1"], target["x2"], target["y2"])
        <= max(host_len * 0.12, 1e-6)
    ]
    nominations: List[Dict[str, Any]] = []
    crosses = [
        item
        for item in near
        if item["length"] / host_len <= 0.35
        and _angle_delta(item["angle"], target["angle"]) >= 90.0 - _ORTHO_DEG
        and abs(_project_t(item["mid"][0], item["mid"][1], target["x1"], target["y1"], target["x2"], target["y2"]) - 0.5)
        <= 0.2
    ]
    if 1 <= len(crosses) <= 2:
        nominations.append(
            {
                "kind": KIND_SYMBOL,
                "polarity": POLARITY_OPPOSING,
                "confidence": 0.4,
                "reason_codes": ("small_crossing_mark",),
                "feature_basis": {"cross_count": len(crosses)},
            }
        )

    target_loops = [loop for loop in loops if target["id"] in loop]
    for loop in target_loops:
        box = _loop_bbox(loop, by_id)
        interior = [
            item
            for item in others
            if item["id"] not in loop and _inside_box(item, box, pad=host_len * 0.02)
        ]
        interior_long = [item for item in interior if item["length"] > host_len * 0.25]
        word_hits = sum(1 for word in words if _word_inside(word, box))
        orientations = {0 if item["angle"] < 45 or item["angle"] > 135 else 1 for item in interior}
        if len(interior) >= 6 and len(orientations) >= 2:
            nominations.append(
                {
                    "kind": KIND_TABLE,
                    "polarity": POLARITY_OPPOSING,
                    "confidence": 0.5,
                    "reason_codes": ("rectangular_interior_grid",),
                    "feature_basis": {"loop": list(loop), "interior_count": len(interior)},
                }
            )
        if interior and not interior_long and (word_hits >= 1 or len(interior) >= 2):
            nominations.append(
                {
                    "kind": KIND_ANNOTATION_BORDER,
                    "polarity": POLARITY_OPPOSING,
                    "confidence": 0.45,
                    "reason_codes": ("outer_rectangle_enclosing_short_marks",),
                    "feature_basis": {"loop": list(loop), "word_hits": word_hits, "interior_count": len(interior)},
                }
            )
        if not interior_long:
            nominations.append(
                {
                    "kind": KIND_FURNITURE,
                    "polarity": POLARITY_OPPOSING,
                    "confidence": 0.45,
                    "reason_codes": ("closed_orthogonal_four_cycle",),
                    "feature_basis": {"loop": list(loop)},
                }
            )

    dashes = str((target["raw"].get(LINEAGE_KEY) or {}).get("source_records") or "")
    live_dashes = str(target["raw"].get("dashes") or "")
    solid = live_dashes in ("", "[] 0", "[]") and "dashed" not in dashes.lower()
    if host_len > 0 and solid:
        nominations.append(
            {
                "kind": KIND_PHYSICAL_WALL,
                "polarity": POLARITY_SUPPORTING,
                "confidence": 0.4,
                "reason_codes": ("solid_retained_stroke",),
                "feature_basis": {"length_pt": host_len},
            }
        )

    return nominations


def _atom(
    *,
    document_id: str,
    page_id: str,
    viewport_id: Optional[str],
    target: Mapping[str, Any],
    nomination: Mapping[str, Any],
) -> EvidenceAtom:
    retained = bool(target.get("retained", True))
    exclusion_codes = list(_exclusion_reason_codes(target))
    raw = target.get("raw") if isinstance(target.get("raw"), Mapping) else {}
    payload = {
        "kind": nomination["kind"],
        "method": METHOD,
        "target_edge_id": target["id"],
        "source_primitive_ids": list(target["source_primitive_ids"]),
        "reason_codes": list(nomination["reason_codes"]),
        "feature_basis": nomination["feature_basis"],
        "polarity": nomination["polarity"],
    }
    if not retained:
        payload["target_role"] = "excluded"
        payload["exclusion_reason_codes"] = exclusion_codes
    return EvidenceAtom(
        evidence_id=stable_contract_id("ev", payload),
        document_id=document_id,
        page_id=page_id,
        kind=str(nomination["kind"]),
        method=METHOD,
        viewport_id=viewport_id or None,
        bbox=_bbox(target["x1"], target["y1"], target["x2"], target["y2"]),
        confidence=float(nomination["confidence"]),
        status=EvidenceResolutionStatus.CANDIDATE,
        reason_codes=tuple(nomination["reason_codes"]),
        metadata={
            "polarity": nomination["polarity"],
            "target_edge_id": target["id"],
            "source_primitive_ids": list(target["source_primitive_ids"]),
            "feature_basis": nomination["feature_basis"],
            "retained": retained,
            "exclusion_reason_codes": exclusion_codes,
            "layer": raw.get("layer"),
            "dashes": raw.get("dashes"),
        },
    )


def bundle_status(atoms: Sequence[EvidenceAtom]) -> EvidenceResolutionStatus:
    kinds = {atom.kind for atom in atoms}
    polarities = {str((atom.metadata or {}).get("polarity") or "") for atom in atoms}
    if not atoms or kinds == {KIND_UNKNOWN}:
        return EvidenceResolutionStatus.ABSTAINED
    if POLARITY_SUPPORTING in polarities and POLARITY_OPPOSING in polarities:
        return EvidenceResolutionStatus.CONFLICT
    if len(kinds & _OPPOSING_KINDS) > 1:
        return EvidenceResolutionStatus.CONFLICT
    return EvidenceResolutionStatus.CANDIDATE


def _emit_atoms_for_target(
    *,
    target: Mapping[str, Any],
    nominations: Sequence[Mapping[str, Any]],
    document_id: str,
    page_id: str,
    viewport_id: Optional[str],
) -> List[EvidenceAtom]:
    pending = list(nominations)
    if not pending:
        pending = [
            {
                "kind": KIND_UNKNOWN,
                "polarity": POLARITY_UNKNOWN,
                "confidence": 0.0,
                "reason_codes": ("no_typed_semantic_feature",),
                "feature_basis": {},
            }
        ]
    atoms: List[EvidenceAtom] = []
    seen_kinds = set()
    for nomination in sorted(pending, key=lambda item: (item["kind"], item["reason_codes"])):
        if nomination["kind"] in seen_kinds:
            continue
        seen_kinds.add(nomination["kind"])
        atoms.append(
            _atom(
                document_id=document_id,
                page_id=page_id,
                viewport_id=viewport_id,
                target=target,
                nomination=nomination,
            )
        )
    return atoms


def _generic_family_grid_nominations(
    context: Sequence[Mapping[str, Any]],
    *,
    retained: bool,
) -> Dict[str, Dict[str, Any]]:
    """Return only the legacy family-grid nominations used for KIND_GRID dedup.

    This is the exact KIND_GRID slice of _array_nominations(). It exists so the
    source-lineage grid fastpath can preserve full-U2 same-kind precedence
    without evaluating unrelated dimension/hatch/glazing/table/furniture rules.
    """
    selected = [item for item in context if bool(item.get("retained")) is bool(retained)]
    families: Dict[Tuple[Any, ...], List[Dict[str, Any]]] = defaultdict(list)
    for target in selected:
        families[_line_family_key(target)].append(target)

    # Native orientations are modulo 180 degrees. Build a one-time index
    # instead of rescanning every source segment for every recovered line family.
    # The original angular/length predicates remain the final decisions.
    angle_bins: Dict[int, List[Mapping[str, Any]]] = defaultdict(list)
    for item in context:
        angle = item["angle"]
        if math.isfinite(angle):
            angle_bins[math.floor(angle) % 180].append(item)

    out: Dict[str, Dict[str, Any]] = {}
    for members in families.values():
        host = _family_host(members)
        host_len = host["length"]
        if host_len <= 1e-6 or not math.isfinite(host["angle"]):
            continue
        member_ids = set(host.get("member_ids") or [host["id"]])
        grid_offsets = []
        theta = math.radians(host["angle"])
        sin_theta, cos_theta = math.sin(theta), math.cos(theta)
        for angle_bin in range(
            math.floor(host["angle"] - _PARALLEL_DEG),
            math.floor(host["angle"] + _PARALLEL_DEG) + 1,
        ):
            for item in angle_bins.get(angle_bin % 180, ()):
                if (
                    item["id"] in member_ids
                    or not (
                        item["length"] / host_len >= 0.5
                        and _angle_delta(item["angle"], host["angle"]) <= _PARALLEL_DEG
                    )
                ):
                    continue
                grid_offsets.append(
                    (item["mid"][0] - host["mid"][0]) * sin_theta
                    - (item["mid"][1] - host["mid"][1]) * cos_theta
                )
        # _gaps_regular sorts the offsets; candidate order does not change
        # original KIND_GRID polarity, opposition or source membership.
        if len(grid_offsets) < 3 or not _gaps_regular(grid_offsets):
            continue
        nomination = {
            "kind": KIND_GRID,
            "polarity": POLARITY_OPPOSING,
            "confidence": 0.5,
            "reason_codes": ("regular_long_parallels",),
            "feature_basis": {"parallel_count": len(grid_offsets)},
        }
        for member in members:
            out[member["id"]] = nomination
    return out


def collect_source_lineage_grid_evidence(
    graph: Mapping[str, Any],
    *,
    document_id: str,
    page_id: str,
    viewport_id: Optional[str] = None,
) -> Tuple[EvidenceAtom, ...]:
    """Collect only source-lineage KIND_GRID atoms with full-U2 identity semantics.

    Physical-wall composite-room consumers need one narrow U2 signal:
    source_lineage_dense_orthogonal_lattice. Running the complete U2
    classifier here is unnecessary and expensive on dense CAD pages.

    This *source-provenance sidecar* is intentionally independent of the
    legacy regular_long_parallels nomination. Full U2 keeps its existing
    single-kind precedence and output unchanged. However, if the SAME W2
    source edge independently satisfies the stronger complete native-source
    orthogonal lattice proof, a legacy GRID nomination must not erase that
    independent producer-owned ancestry from the composite-room authority.

    Only _source_lineage_grid_nominations can add a sidecar. A legacy family
    nomination alone, geometry proximity, graphic colour, or short fragments
    without a full original-source proof never become authenticated grid.
    Every emitted atom remains CANDIDATE and opposing, not a FIRM wall role.
    """
    context = _context_items(graph)
    source_grid = _source_lineage_grid_nominations(context, local_lattice=_LOCAL_LATTICE_SHADOW.get())
    if not source_grid:
        return ()

    atoms: List[EvidenceAtom] = []
    for target in context:
        nomination = source_grid.get(target["id"])
        if nomination is None:
            continue
        atoms.extend(
            _emit_atoms_for_target(
                target=target,
                nominations=(nomination,),
                document_id=document_id,
                page_id=page_id,
                viewport_id=viewport_id,
            )
        )
    atoms.sort(key=lambda atom: atom.evidence_id)
    return tuple(atoms)

def collect_typed_semantic_evidence(
    graph: Mapping[str, Any],
    *,
    document_id: str,
    page_id: str,
    viewport_id: Optional[str] = None,
    words: Sequence[Mapping[str, Any]] = (),
) -> Tuple[EvidenceAtom, ...]:
    """Nominate supporting and opposing semantic atoms on retained and excluded geometry."""
    context = _context_items(graph)
    retained = [item for item in context if item.get("retained")]
    excluded = [item for item in context if not item.get("retained")]
    by_id = {item["id"]: item for item in context if item["id"]}
    loops = _rectangle_loops(graph, by_id)
    source_grid_noms = _source_lineage_grid_nominations(context)
    family_noms: Dict[str, List[Dict[str, Any]]] = defaultdict(list)
    families: Dict[Tuple[Any, ...], List[Dict[str, Any]]] = defaultdict(list)
    for target in retained:
        families[_line_family_key(target)].append(target)
    family_len_by_id = {
        item["id"]: _family_host(members)["length"]
        for members in families.values()
        for item in members
    }
    for members in families.values():
        host = _family_host(members)
        for nomination in _array_nominations(host, context, family_len_by_id):
            for member in members:
                family_noms[member["id"]].append(nomination)
    excluded_families: Dict[Tuple[Any, ...], List[Dict[str, Any]]] = defaultdict(list)
    for target in excluded:
        excluded_families[_line_family_key(target)].append(target)
    excluded_family_len = {
        item["id"]: _family_host(members)["length"]
        for members in excluded_families.values()
        for item in members
    }
    excluded_family_noms: Dict[str, List[Dict[str, Any]]] = defaultdict(list)
    for members in excluded_families.values():
        host = _family_host(members)
        for nomination in _array_nominations(host, context, excluded_family_len):
            for member in members:
                excluded_family_noms[member["id"]].append(nomination)
    atoms: List[EvidenceAtom] = []
    for target in retained:
        nominations = list(family_noms.get(target["id"]) or [])
        source_grid = source_grid_noms.get(target["id"])
        if source_grid is not None:
            nominations.append(source_grid)
        nominations.extend(
            _nominations_for_target(target, context, words=words, loops=loops, by_id=by_id)
        )
        atoms.extend(
            _emit_atoms_for_target(
                target=target,
                nominations=nominations,
                document_id=document_id,
                page_id=page_id,
                viewport_id=viewport_id,
            )
        )
    for target in excluded:
        nominations = list(excluded_family_noms.get(target["id"]) or [])
        source_grid = source_grid_noms.get(target["id"])
        if source_grid is not None:
            nominations.append(source_grid)
        nominations.extend(_exclusion_hint_nominations(target))
        nominations.extend(
            _nominations_for_target(target, context, words=words, loops=loops, by_id=by_id)
        )
        atoms.extend(
            _emit_atoms_for_target(
                target=target,
                nominations=nominations,
                document_id=document_id,
                page_id=page_id,
                viewport_id=viewport_id,
            )
        )
    atoms.sort(key=lambda atom: atom.evidence_id)
    return tuple(atoms)


def attach_typed_semantic_evidence(
    graph: Mapping[str, Any],
    *,
    document_id: str,
    page_id: str,
    viewport_id: Optional[str] = None,
    words: Sequence[Mapping[str, Any]] = (),
) -> Dict[str, Any]:
    """Copy the graph and add a sidecar atom list. Geometry keys stay intact."""
    atoms = collect_typed_semantic_evidence(
        graph,
        document_id=document_id,
        page_id=page_id,
        viewport_id=viewport_id,
        words=words,
    )
    out = dict(graph)
    out[GRAPH_ATOMS_KEY] = [atom.to_dict() for atom in atoms]
    out["semantic_evidence_bundle_status"] = {
        edge_id: bundle_status(group).value
        for edge_id, group in _group_by_edge(atoms).items()
    }
    return out


def _group_by_edge(atoms: Sequence[EvidenceAtom]) -> Dict[str, List[EvidenceAtom]]:
    grouped: Dict[str, List[EvidenceAtom]] = defaultdict(list)
    for atom in atoms:
        grouped[str((atom.metadata or {}).get("target_edge_id") or "")].append(atom)
    return dict(grouped)


def census_semantic_evidence(atoms: Sequence[EvidenceAtom]) -> Dict[str, Any]:
    kinds = {kind: 0 for kind in sorted(_OPPOSING_KINDS | _SUPPORTING_KINDS | {KIND_UNKNOWN})}
    polarities = {POLARITY_SUPPORTING: 0, POLARITY_OPPOSING: 0, POLARITY_UNKNOWN: 0}
    for atom in atoms:
        kinds[atom.kind] = kinds.get(atom.kind, 0) + 1
        polarity = str((atom.metadata or {}).get("polarity") or POLARITY_UNKNOWN)
        polarities[polarity] = polarities.get(polarity, 0) + 1
    grouped = _group_by_edge(atoms)
    conflicts = sum(1 for group in grouped.values() if bundle_status(group) == EvidenceResolutionStatus.CONFLICT)
    abstained = sum(1 for group in grouped.values() if bundle_status(group) == EvidenceResolutionStatus.ABSTAINED)
    excluded_atoms = [
        atom for atom in atoms if (atom.metadata or {}).get("retained") is False
    ]
    return {
        "atom_count": len(atoms),
        "kinds": kinds,
        "polarities": polarities,
        "conflict_edge_bundles": conflicts,
        "abstained_edge_bundles": abstained,
        "retained_edge_bundles": len(grouped),
        "excluded_target_atoms": len(excluded_atoms),
    }


def assert_graph_geometry_unchanged(before: Mapping[str, Any], after: Mapping[str, Any]) -> None:
    before_edges = list(before.get("edges") or [])
    after_edges = list(after.get("edges") or [])
    if len(before_edges) != len(after_edges):
        raise AssertionError("U2 must not add or delete Stage-A edges")
    for left, right in zip(before_edges, after_edges):
        for key in ("id", "x1", "y1", "x2", "y2", "a", "b"):
            if left.get(key) != right.get(key):
                raise AssertionError(f"U2 mutated edge geometry field {key}")
    before_excluded = [str(item.get("id") or "") for item in (before.get("excluded_segments") or [])]
    after_excluded = [str(item.get("id") or "") for item in (after.get("excluded_segments") or [])]
    if before_excluded != after_excluded:
        raise AssertionError("U2 must not add, delete, or restore excluded segments")
    after_edge_ids = {str(edge.get("id") or "") for edge in after_edges}
    leaked = [seg_id for seg_id in after_excluded if seg_id and seg_id in after_edge_ids]
    if leaked:
        raise AssertionError(f"U2 restored excluded geometry into edges: {leaked}")
