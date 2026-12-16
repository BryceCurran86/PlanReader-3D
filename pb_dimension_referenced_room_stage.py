"""Dimension-referenced room stage: an additional stage of the canonical source tracer.

The stage runs inside ``pb_new_source_trace_preview.source_native_trace_preview``, after the tracer's walls and room
rings exist (``wall_room_topology_ready``). It reads the page's own figured dimensions through the existing extractor
(``pb_figured_dimension_evidence.extract_dimension_evidence_bundle``) and checks the tracer's geometry against them.
It never replaces, reshapes or adds to the tracer's walls, closures or rings.

What it records, each as diagnostic evidence only:

* **Plan scale (CL01/CL02).** Every figure whose drawn length agrees with the page's consensus millimetres per point.
  A figure that disagrees is not a legitimate reference and is dropped, together with its ticks.
* **Reference lines (CL02/CL04).** A labelled figure's two endpoints, projected perpendicular to the dimension line.
  A reference line binds only to a parallel face of a wall strip the tracer itself recorded; otherwise it stays
  ``PROJECTED_UNAUTHENTICATED`` and is never a wall.
* **Unlabelled reference points (CL03).** Ticks and hashes that cross an accepted dimension line between its
  labelled endpoints, drawn in that dimension line's own stroke colour.
* **Perimeter registration (CL01).** Reference lines bound to the tracer's authenticated outer polygon, and whether
  the overall figures span that polygon on each axis.
* **Wall thickness (CL07).** A small figure (92 mm and the like) whose two reference lines bind to two opposite faces
  of one strip. A small figure is thickness evidence, never automatically a room dimension.
* **Room names (CL05).** The page's room-name lines bound to rings by the existing binder, and names printed beside
  dimension lines by the existing labelled-chain reader.
* **Ring references (CL06/CL08/CL09/CL10).** For every tracer ring, at any angle and any number of sides: each edge
  that lies on an authenticated reference line, corners where two such edges meet, figured spans between two of its
  own opposite edges, and, only when every edge is referenced, the polygon re-intersected from those lines. The
  tracer's own ring stays the geometry of record; a conflict is reported, never resolved by forcing a shape.

Nothing here is takeoff-eligible, commercial or a physical room identity.
"""
from __future__ import annotations

import colorsys
import hashlib
import math
from dataclasses import asdict, dataclass, field
from typing import Any, Iterable, Mapping, Optional, Sequence

SCHEMA_VERSION = "dimension_referenced_room_stage.v1"

SCALE_BIN = 0.01               # figures within 1 % of each other share a scale bin
SCALE_TOLERANCE = 0.015        # a figure is accepted within 1.5 % of the consensus ratio ...
SCALE_ABS_TOLERANCE_PT = 0.35  # ... or within 0.35 pt of drawn length, for figures only a few points long
MIN_SCALE_SUPPORT = 3          # at least three figures agree on the consensus ratio
FACE_TOLERANCE_PT = 1.0        # a reference line lies on a face within 1 pt
PARALLEL_TOLERANCE_DEG = 1.0
MIN_FACE_PT = 2.0              # faces shorter than this are corners, not faces
SMALL_FIGURE_MM = 400.0        # figures this small are wall-thickness evidence, not room dimensions
TICK_MAX_PT = 12.0             # a tick or hash crossing a dimension line is at most this long
ENDPOINT_MERGE_PT = 1.0        # a tick this close to a labelled endpoint is that endpoint

STATUS_FACE_BOUND = "FACE_BOUND"
STATUS_PROJECTED = "PROJECTED_UNAUTHENTICATED"
ROLE_LABELLED = "labelled_endpoint"
ROLE_UNLABELLED = "unlabelled_tick"

SCALE_CONSENSUS = "CONSENSUS"
SCALE_ABSTAINED = "ABSTAINED"
SCALE_CONFLICT = "CONFLICT"

RING_REFERENCE_CLOSED = "REFERENCE_CLOSED"
RING_REFERENCE_PARTIAL = "REFERENCE_PARTIAL"
RING_NO_REFERENCE = "NO_REFERENCE"


# ---------------------------------------------------------------- small geometry -------------------------------------
def _sub(a, b):
    return (a[0] - b[0], a[1] - b[1])


def _len(v) -> float:
    return math.hypot(v[0], v[1])


def _unit(v):
    n = _len(v)
    return (v[0] / n, v[1] / n) if n > 0 else (0.0, 0.0)


def _canonical_direction(d):
    """One sign per undirected direction, so parallel lines compare equal."""
    x, y = d
    if x < -1e-12 or (abs(x) <= 1e-12 and y < 0):
        return (-x, -y)
    return (x, y)


def _parallel(d1, d2, tol_deg: float = PARALLEL_TOLERANCE_DEG) -> bool:
    return abs(d1[0] * d2[1] - d1[1] * d2[0]) <= math.sin(math.radians(tol_deg))


def _distance_to_line(p, point, direction) -> float:
    v = _sub(p, point)
    return abs(v[0] * direction[1] - v[1] * direction[0])


def _intersect(p1, d1, p2, d2):
    den = d1[0] * d2[1] - d1[1] * d2[0]
    if abs(den) < 1e-9:
        return None
    t = ((p2[0] - p1[0]) * d2[1] - (p2[1] - p1[1]) * d2[0]) / den
    return (p1[0] + t * d1[0], p1[1] + t * d1[1])


def _segment_crossing(a0, a1, b0, b1):
    """Intersection point of two segments, strictly inside both, or None."""
    da, db = _sub(a1, a0), _sub(b1, b0)
    den = da[0] * db[1] - da[1] * db[0]
    if abs(den) < 1e-9:
        return None
    t = ((b0[0] - a0[0]) * db[1] - (b0[1] - a0[1]) * db[0]) / den
    u = ((b0[0] - a0[0]) * da[1] - (b0[1] - a0[1]) * da[0]) / den
    if 0.0 <= t <= 1.0 and 0.0 <= u <= 1.0:
        return (a0[0] + t * da[0], a0[1] + t * da[1])
    return None


def _shoelace(points) -> float:
    s = 0.0
    for i, (x0, y0) in enumerate(points):
        x1, y1 = points[(i + 1) % len(points)]
        s += x0 * y1 - x1 * y0
    return abs(s) / 2.0


def _ring_points(polygon) -> list:
    pts = [(float(x), float(y)) for x, y in polygon]
    if len(pts) > 1 and _len(_sub(pts[0], pts[-1])) < 1e-9:
        pts = pts[:-1]
    return pts


def _edges(points) -> list:
    return [(points[i], points[(i + 1) % len(points)]) for i in range(len(points))]


def _r(v, n=3):
    return round(float(v), n)


def _pt(p):
    return [_r(p[0]), _r(p[1])]


# ---------------------------------------------------------------- records --------------------------------------------
@dataclass(frozen=True)
class AcceptedFigure:
    observation_id: str
    raw_text: str
    value_mm: float
    endpoints: tuple
    drawn_pt: float
    dimension_line_id: Optional[str]
    small: bool
    recovered: bool = False   # CL03: read off a rail gap between two ticks, not bound by the extractor
    source_page_index: Optional[int] = None   # set only on a companion sheet's figure registered onto this page


@dataclass(frozen=True)
class ReferenceLine:
    line_id: str
    point: tuple            # a point the line passes through
    direction: tuple        # unit direction of the reference line (perpendicular to its dimension)
    role: str
    observation_ids: tuple
    status: str = STATUS_PROJECTED
    bound_strip_keys: tuple = ()
    outer_bound: bool = False
    companion_page_indices: tuple = ()   # companion sheets whose registered figures also place this line

    def to_dict(self) -> dict:
        return {"line_id": self.line_id, "point": _pt(self.point), "direction": [_r(self.direction[0], 6),
                _r(self.direction[1], 6)], "role": self.role, "observation_ids": list(self.observation_ids),
                "status": self.status, "bound_strip_keys": [str(k) for k in self.bound_strip_keys],
                "outer_bound": self.outer_bound, "companion_page_indices": list(self.companion_page_indices),
                "physical_wall_authenticated": False}


@dataclass
class DimensionReferenceStageResult:
    status: str
    reason_codes: list
    scale: dict
    figures: list = field(default_factory=list)
    reference_lines: list = field(default_factory=list)
    perimeter_registration: dict = field(default_factory=dict)
    wall_thickness_evidence: list = field(default_factory=list)
    rings: list = field(default_factory=list)
    named_dimensions: list = field(default_factory=list)
    exterior_role_witness: dict = field(default_factory=dict)
    shared_walls: list = field(default_factory=list)
    boundary_gaps: list = field(default_factory=list)
    page_role: dict = field(default_factory=dict)
    doorway_links: list = field(default_factory=list)
    open_plan_rooms: list = field(default_factory=list)
    companion_registrations: list = field(default_factory=list)

    def to_dict(self) -> dict:
        return {
            "schema_version": SCHEMA_VERSION, "status": self.status, "reason_codes": list(self.reason_codes),
            "scale": self.scale, "figures": self.figures,
            "reference_lines": [line.to_dict() for line in self.reference_lines],
            "perimeter_registration": self.perimeter_registration,
            "wall_thickness_evidence": self.wall_thickness_evidence, "rings": self.rings,
            "named_dimensions": self.named_dimensions, "exterior_role_witness": self.exterior_role_witness,
            "shared_walls": self.shared_walls, "boundary_gaps": self.boundary_gaps, "page_role": self.page_role,
            "doorway_links": self.doorway_links, "open_plan_rooms": self.open_plan_rooms,
            "companion_registrations": self.companion_registrations,
            "diagnostic_only": True, "takeoff_eligible": False, "commercial_projection_allowed": False,
            "physical_room_identity_issued": False, "tracer_geometry_changed": False,
        }


# ---------------------------------------------------------------- CL01/CL02 scale --------------------------------------
def consensus_scale(observations: Sequence[Any]) -> tuple[dict, list[AcceptedFigure]]:
    """The page's millimetres per point and the figures that agree with it.

    Only figures with two drawn endpoints and a millimetre value take part. The ratio bin with the most figures wins;
    a tie between two bins is a conflict, and fewer than ``MIN_SCALE_SUPPORT`` figures abstain.
    """
    rows = []
    for o in observations:
        ends = getattr(o, "endpoints", None)
        value = getattr(o, "value", None)
        if not ends or getattr(o, "unit", "mm") != "mm" or not isinstance(value, (int, float)) or value <= 0:
            continue
        a, b = (float(ends[0][0]), float(ends[0][1])), (float(ends[1][0]), float(ends[1][1]))
        drawn = _len(_sub(b, a))
        if drawn <= 0:
            continue
        rows.append((o, a, b, drawn, float(value) / drawn))
    bins: dict[int, list] = {}
    for row in rows:
        if row[3] < 4 * SCALE_ABS_TOLERANCE_PT / SCALE_TOLERANCE:   # short figures carry too little length to vote
            continue
        bins.setdefault(round(math.log(row[4]) / math.log1p(SCALE_BIN)), []).append(row)
    ranked = sorted(bins.items(), key=lambda kv: (-len(kv[1]), kv[0]))
    # neighbouring bins are one scale split by rounding
    merged = []
    for key, members in ranked:
        support = len(members) + len(bins.get(key - 1, ())) + len(bins.get(key + 1, ()))
        merged.append((support, key))
    merged.sort(key=lambda t: (-t[0], t[1]))
    if not merged or merged[0][0] < MIN_SCALE_SUPPORT:
        return {"status": SCALE_ABSTAINED, "mm_per_pt": None, "support": merged[0][0] if merged else 0,
                "figures_considered": len(rows)}, []
    best_support, best_key = merged[0]
    rivals = [s for s, k in merged[1:] if abs(k - best_key) > 2]
    if rivals and rivals[0] >= best_support:
        return {"status": SCALE_CONFLICT, "mm_per_pt": None, "support": best_support,
                "rival_support": rivals[0], "figures_considered": len(rows)}, []
    voters = [r for k in (best_key - 1, best_key, best_key + 1) for r in bins.get(k, ())]
    ratios = sorted(r[4] for r in voters)
    scale = ratios[len(ratios) // 2]
    accepted = []
    for o, a, b, drawn, ratio in rows:
        expected = float(o.value) / scale
        if abs(ratio / scale - 1.0) <= SCALE_TOLERANCE or abs(drawn - expected) <= SCALE_ABS_TOLERANCE_PT:
            accepted.append(AcceptedFigure(str(o.dimension_id), str(getattr(o, "raw_text", "")), float(o.value),
                                           (a, b), drawn, None, float(o.value) <= SMALL_FIGURE_MM))
    points_per_mm = 1.0 / scale
    return {"status": SCALE_CONSENSUS, "mm_per_pt": _r(scale, 6), "support": best_support,
            "figures_considered": len(rows), "figures_accepted": len(accepted),
            "drawing_scale_denominator": round(72.0 / 25.4 / points_per_mm, 1),
            "rival_support": rivals[0] if rivals else 0}, accepted


# ---------------------------------------------------------------- CL02/CL03 reference lines ----------------------------
def _attach_dimension_lines(accepted: list[AcceptedFigure], bindings: Sequence[Any]) -> list[AcceptedFigure]:
    line_of = {str(b.observation_id): getattr(b, "dimension_line_id", None) for b in bindings}
    return [AcceptedFigure(f.observation_id, f.raw_text, f.value_mm, f.endpoints, f.drawn_pt,
                           line_of.get(f.observation_id), f.small) for f in accepted]


def _rails(figures: Sequence[AcceptedFigure]) -> list[dict]:
    """Accepted figures grouped by the dimension line (rail) they are drawn on."""
    rails: list[dict] = []
    for f in figures:
        a, b = f.endpoints
        u = _canonical_direction(_unit(_sub(b, a)))
        for rail in rails:
            if _parallel(rail["u"], u, 0.5) and _distance_to_line(a, rail["origin"], rail["u"]) <= 0.5:
                rail["figures"].append(f)
                break
        else:
            rails.append({"u": u, "origin": a, "figures": [f]})
    for rail in rails:
        ts = [_dot(_sub(p, rail["origin"]), rail["u"]) for f in rail["figures"] for p in f.endpoints]
        rail["low"], rail["high"] = min(ts), max(ts)
        rail["labelled"] = sorted(ts)
    return rails


def _dot(a, b) -> float:
    return a[0] * b[0] + a[1] * b[1]


def recover_rail_points(figures: Sequence[AcceptedFigure], observations: Sequence[Any], segments: Sequence[Any],
                        mm_per_pt: float) -> tuple[list[tuple], list[AcceptedFigure]]:
    """CL03: ticks and hashes on an accepted rail that no labelled endpoint explains, and the figures they recover.

    A tick is a short stroke, not parallel to the rail, in the rail's own stroke colour, crossing the rail's line
    within the rail's drawn extent (the union of its figures and the collinear segments that continue it). Between
    two consecutive ticks, a printed figure of the extractor that was not bound to geometry is recovered only when
    exactly one such figure sits over that gap, close to the rail, and its value equals the gap at the page scale.
    """
    by_id = {getattr(s, "segment_id", None): s for s in segments}
    accepted_ids = {f.observation_id for f in figures}
    unlabelled: list[tuple] = []
    recovered: list[AcceptedFigure] = []
    seg_rows = []
    for s in segments:
        s0 = (float(s.start[0]), float(s.start[1]))
        s1 = (float(s.end[0]), float(s.end[1]))
        seg_rows.append((s, s0, s1, _len(_sub(s1, s0))))
    for rail in _rails(figures):
        u, origin = rail["u"], rail["origin"]
        n = _canonical_direction((-u[1], u[0]))
        colours = {getattr(by_id.get(f.dimension_line_id), "stroke_color_rgb", None) for f in rail["figures"]}
        colours.discard(None)
        low, high = rail["low"], rail["high"]
        # Extend only along the same drawn rail and stroke colour. Resolve
        # connected intervals to a fixed point so PDF path order cannot
        # change which legitimate terminal hashes are visible.
        continuations = []
        for s, s0, s1, length in seg_rows:
            if colours and getattr(s, "stroke_color_rgb", None) not in colours:
                continue
            if (length > TICK_MAX_PT and _parallel(_unit(_sub(s1, s0)), u, 0.5)
                    and _distance_to_line(s0, origin, u) <= 0.5
                    and _distance_to_line(s1, origin, u) <= 0.5):
                continuations.append(sorted((_dot(_sub(s0, origin), u),
                                             _dot(_sub(s1, origin), u))))
        for t0, t1 in sorted(continuations):
            if t1 >= low - 0.5 and t0 <= high + 0.5:
                low, high = min(low, t0), max(high, t1)
        for t0, t1 in sorted(continuations, reverse=True):
            if t1 >= low - 0.5 and t0 <= high + 0.5:
                low, high = min(low, t0), max(high, t1)
        ticks = []
        for s, s0, s1, length in seg_rows:
            if length > TICK_MAX_PT or length <= 0 or _parallel(_unit(_sub(s1, s0)), u, 10.0):
                continue
            if colours and getattr(s, "stroke_color_rgb", None) not in colours:
                continue
            hit = _intersect(origin, u, s0, _unit(_sub(s1, s0)))
            if hit is None:
                continue
            along_seg = _dot(_sub(hit, s0), _unit(_sub(s1, s0)))
            if not (-0.25 <= along_seg <= length + 0.25):
                continue
            t = _dot(_sub(hit, origin), u)
            if low - 0.5 <= t <= high + 0.5 and all(abs(t - x) > 0.5 for x in ticks):
                ticks.append(t)
        ticks.sort()
        for t in ticks:
            if all(abs(t - x) > ENDPOINT_MERGE_PT for x in rail["labelled"]):
                point = (origin[0] + t * u[0], origin[1] + t * u[1])
                unlabelled.append((point, n, rail["figures"][0].observation_id))
        spans = {(round(min(_dot(_sub(p, origin), u) for p in f.endpoints), 1),
                  round(max(_dot(_sub(p, origin), u) for p in f.endpoints), 1)) for f in rail["figures"]}
        for t0, t1 in zip(ticks, ticks[1:]):
            if (round(t0, 1), round(t1, 1)) in spans:
                continue
            gap_mm = (t1 - t0) * mm_per_pt
            matches = []
            for o in observations:
                value, box = getattr(o, "value", None), getattr(o, "bbox", None)
                if str(getattr(o, "dimension_id", "")) in accepted_ids or not box or getattr(o, "unit", "mm") != "mm" \
                        or not isinstance(value, (int, float)) or value <= 0:
                    continue
                c = ((box[0] + box[2]) / 2.0, (box[1] + box[3]) / 2.0)
                tc = _dot(_sub(c, origin), u)
                size = max(box[2] - box[0], box[3] - box[1], 1.0)
                if not (t0 < tc < t1) and abs(tc - (t0 + t1) / 2.0) > size:
                    continue   # a figure wider than its gap may centre just outside the ticks
                if _distance_to_line(c, origin, u) > size:
                    continue
                if abs(gap_mm - float(value)) <= max(SCALE_TOLERANCE * float(value), SCALE_ABS_TOLERANCE_PT * mm_per_pt):
                    matches.append(o)
            if len(matches) == 1:
                o = matches[0]
                a = (origin[0] + t0 * u[0], origin[1] + t0 * u[1])
                b = (origin[0] + t1 * u[0], origin[1] + t1 * u[1])
                recovered.append(AcceptedFigure(str(o.dimension_id), str(getattr(o, "raw_text", "")), float(o.value),
                                                (a, b), t1 - t0, None, float(o.value) <= SMALL_FIGURE_MM, True))
                accepted_ids.add(str(o.dimension_id))
    return unlabelled, recovered


def reference_lines_from_figures(figures: Sequence[AcceptedFigure], unlabelled_points: Sequence[tuple] = (),
                                 companion_pages: Optional[Mapping[str, int]] = None) -> list[ReferenceLine]:
    """Labelled endpoints, then unlabelled ticks, merged where they coincide."""
    raw: list[tuple] = []   # (point, direction, role, observation_id)
    companion_page = dict(companion_pages or {})
    companion_page.update({f.observation_id: f.source_page_index for f in figures if f.source_page_index is not None})
    for f in figures:
        a, b = f.endpoints
        u = _unit(_sub(b, a))
        n = _canonical_direction((-u[1], u[0]))
        raw.append((a, n, ROLE_LABELLED, f.observation_id))
        raw.append((b, n, ROLE_LABELLED, f.observation_id))
    for point, direction, oid in unlabelled_points:
        raw.append((point, direction, ROLE_UNLABELLED, oid))
    lines: list[dict] = []
    for point, direction, role, oid in raw:
        for line in lines:
            if _parallel(line["direction"], direction, 0.5) and \
                    _distance_to_line(point, line["point"], line["direction"]) <= ENDPOINT_MERGE_PT / 2:
                line["observation_ids"].add(oid)
                if role == ROLE_LABELLED:
                    line["role"] = ROLE_LABELLED
                break
        else:
            lines.append({"point": point, "direction": direction, "role": role, "observation_ids": {oid}})
    # an unlabelled tick that lies on any labelled reference line is that line
    out = []
    for i, line in enumerate(sorted(lines, key=lambda l: (l["direction"], l["point"]))):
        key = (round(line["direction"][0], 4), round(line["direction"][1], 4), _r(line["point"][0], 2),
               _r(line["point"][1], 2))
        lid = "ref_" + hashlib.sha256(repr(key).encode()).hexdigest()[:12]
        pages = tuple(sorted({companion_page[o] for o in line["observation_ids"] if o in companion_page}))
        out.append(ReferenceLine(lid, line["point"], line["direction"], line["role"],
                                 tuple(sorted(line["observation_ids"])), companion_page_indices=pages))
    return out


# ---------------------------------------------------------------- CL04 binding to wall faces ---------------------------
def _outlines(polygon) -> list:
    """Point rings of a point sequence or of a shapely (Multi)Polygon, holes included."""
    if hasattr(polygon, "geoms"):
        return [ring for part in polygon.geoms for ring in _outlines(part)]
    if hasattr(polygon, "exterior"):
        return [_ring_points(polygon.exterior.coords)] + [_ring_points(i.coords) for i in polygon.interiors]
    return [_ring_points(polygon)]


def _faces_of(polygons: Mapping[Any, Sequence]) -> list[tuple]:
    faces = []
    for key, polygon in polygons.items():
        for pts in _outlines(polygon):
            for p0, p1 in _edges(pts):
                if _len(_sub(p1, p0)) >= MIN_FACE_PT:
                    faces.append((key, p0, p1, _canonical_direction(_unit(_sub(p1, p0)))))
    return faces


def _line_on_face(line_point, line_dir, face) -> bool:
    _key, p0, p1, d = face
    if not _parallel(d, line_dir):
        return False
    mid = ((p0[0] + p1[0]) / 2.0, (p0[1] + p1[1]) / 2.0)
    return _distance_to_line(mid, line_point, line_dir) <= FACE_TOLERANCE_PT


def bind_reference_lines(lines: Sequence[ReferenceLine], strips: Mapping[Any, Sequence],
                         outer_polygon: Sequence = ()) -> list[ReferenceLine]:
    """A reference line is face-bound only where a parallel face of a traced wall strip lies on it."""
    faces = _faces_of(strips)
    outer_faces = _faces_of({"outer": outer_polygon}) if outer_polygon else []
    out = []
    for line in lines:
        keys = tuple(sorted({str(f[0]) for f in faces if _line_on_face(line.point, line.direction, f)}))
        outer = any(_line_on_face(line.point, line.direction, f) for f in outer_faces)
        status = STATUS_FACE_BOUND if keys or outer else STATUS_PROJECTED
        out.append(ReferenceLine(line.line_id, line.point, line.direction, line.role, line.observation_ids,
                                 status, keys, outer, line.companion_page_indices))
    return out


# ---------------------------------------------------------------- CL01 perimeter registration ---------------------------
def perimeter_registration(lines: Sequence[ReferenceLine], figures: Sequence[AcceptedFigure],
                           outer_polygon: Sequence, mm_per_pt: Optional[float]) -> dict:
    if not outer_polygon or mm_per_pt is None:
        return {"status": "ABSTAINED", "reason": "no_outer_polygon_or_scale"}
    pts = _ring_points(outer_polygon)
    xs, ys = [p[0] for p in pts], [p[1] for p in pts]
    bound = [l for l in lines if l.outer_bound]
    axes = {}
    for name, direction, extent in (("x", (0.0, 1.0), max(xs) - min(xs)), ("y", (1.0, 0.0), max(ys) - min(ys))):
        # reference lines running along ``direction`` fix the coordinate on the other axis
        on_axis = [l for l in bound if _parallel(l.direction, direction)]
        spans = [f for f in figures
                 if _parallel(_canonical_direction(_unit(_sub(f.endpoints[1], f.endpoints[0]))),
                              _canonical_direction((direction[1], direction[0])))]
        best = max(spans, key=lambda f: f.drawn_pt, default=None)
        span_mm = best.value_mm if best else None
        axes[name] = {
            "outer_extent_mm": _r(extent * mm_per_pt, 1),
            "outer_reference_lines": len(on_axis),
            "overall_figure_mm": span_mm,
            "overall_figure_matches_extent": (span_mm is not None
                                              and abs(span_mm - extent * mm_per_pt) <= max(30.0, 0.003 * span_mm)),
        }
    registered = all(a["outer_reference_lines"] >= 2 for a in axes.values())
    return {"status": "REGISTERED" if registered else "PARTIAL" if bound else "ABSTAINED",
            "outer_bound_reference_lines": len(bound), "axes": axes,
            "physical_exterior_authenticated_here": False}


def _inside(point, polygon_pts) -> bool:
    x, y = point
    inside = False
    for (x0, y0), (x1, y1) in _edges(polygon_pts):
        if (y0 > y) != (y1 > y) and x < x0 + (y - y0) * (x1 - x0) / (y1 - y0):
            inside = not inside
    return inside


def exterior_role_witness(lines: Sequence[ReferenceLine], figures: Sequence[AcceptedFigure], outer_polygon: Sequence,
                          mm_per_pt: Optional[float], *, min_edge_mm: float = 600.0) -> dict:
    """CL11/MAX01: are the outer ring's faces the faces the drafter dimensioned from outside the building?

    An outer edge is witnessed when a reference line of a figure drawn wholly outside the ring lies on it. Only edges
    at least ``min_edge_mm`` long are counted, so returns and nibs do not decide. Evidence only: the preflight's own
    status is not changed here.
    """
    if not outer_polygon or mm_per_pt is None:
        return {"status": "ABSTAINED", "reason": "no_outer_polygon_or_scale"}
    pts = _outlines(outer_polygon)[0]
    outside_ids = {f.observation_id for f in figures
                   if not _inside(f.endpoints[0], pts) and not _inside(f.endpoints[1], pts)}
    candidates = [l for l in lines if set(l.observation_ids) & outside_ids]
    edges, witnessed_mm, counted_mm = [], 0.0, 0.0
    for p0, p1 in _edges(pts):
        length_mm = _len(_sub(p1, p0)) * mm_per_pt
        if length_mm < min_edge_mm:
            continue
        d = _canonical_direction(_unit(_sub(p1, p0)))
        hit = next((l for l in candidates if _line_on_face(l.point, l.direction, (None, p0, p1, d))), None)
        counted_mm += length_mm
        witnessed_mm += length_mm if hit else 0.0
        edges.append({"start": _pt(p0), "end": _pt(p1), "length_mm": _r(length_mm, 1),
                      "reference_line_id": hit.line_id if hit else None})
    unwitnessed = [e for e in edges if e["reference_line_id"] is None]
    fraction = witnessed_mm / counted_mm if counted_mm else 0.0
    status = ("WITNESSED" if edges and not unwitnessed
              else "PARTIAL" if witnessed_mm > 0 else "UNWITNESSED")
    return {"status": status, "witnessed_length_fraction": _r(fraction, 4), "counted_edges": len(edges),
            "unwitnessed_edges": unwitnessed, "outside_figures": len(outside_ids),
            "min_edge_mm": min_edge_mm, "exterior_role_authenticated_here": False}


# ---------------------------------------------------------------- CL07 wall thickness ------------------------------------
def _face_span(face, axis) -> tuple:
    t0, t1 = _dot(face[1], axis), _dot(face[2], axis)
    return min(t0, t1), max(t0, t1)


def _opposite_face_pairs(on_a: Sequence[tuple], on_b: Sequence[tuple], face_dir, drawn_pt: float) -> list[tuple]:
    """Two distinct faces, one under each end of a small figure, the figure's length apart and side by side.

    Both faces must belong to one traced strip, or each be a raster line candidate (an image-backed page draws a wall
    as two separate lines). One face under both ends (a hairline, or a line midway between them) is not a thickness.
    """
    across = (-face_dir[1], face_dir[0])
    tolerance = max(0.5, 0.25 * drawn_pt)
    pairs = []
    for fa in on_a:
        for fb in on_b:
            if fa is fb or (fa[1], fa[2]) == (fb[1], fb[2]):
                continue
            ka, kb = str(fa[0]), str(fb[0])
            if ka != kb and not (ka.startswith(RASTER_STRIP_PREFIX) and kb.startswith(RASTER_STRIP_PREFIX)):
                continue
            separation = abs(_dot(_sub(fb[1], fa[1]), across))
            if abs(separation - drawn_pt) > tolerance:
                continue
            (a0, a1), (b0, b1) = _face_span(fa, face_dir), _face_span(fb, face_dir)
            if min(a1, b1) - max(a0, b0) <= 0:
                continue
            pairs.append((ka, kb))
    return pairs


def wall_thickness_evidence(figures: Sequence[AcceptedFigure], lines: Sequence[ReferenceLine],
                            strips: Mapping[Any, Sequence], mm_per_pt: float) -> list[dict]:
    """Small figures whose two reference lines meet two opposite faces of the same strip."""
    by_point = []
    for line in lines:
        by_point.append(line)
    faces = _faces_of(strips)
    out = []
    for f in figures:
        if not f.small:
            continue
        a, b = f.endpoints
        u = _unit(_sub(b, a))
        n = _canonical_direction((-u[1], u[0]))
        on_a = [face for face in faces if _line_on_face(a, n, face)]
        on_b = [face for face in faces if _line_on_face(b, n, face)]
        shared = sorted({key for pair in _opposite_face_pairs(on_a, on_b, n, f.drawn_pt) for key in pair})
        measured = f.drawn_pt * mm_per_pt
        out.append({
            "observation_id": f.observation_id, "value_mm": f.value_mm, "measured_mm": _r(measured, 1),
            "strip_keys": shared,
            "status": "AUTHENTICATED_THICKNESS" if shared else "UNBOUND_SMALL_FIGURE",
            "room_dimension": False,
        })
    return out


# ---------------------------------------------------------------- CL06 colour -------------------------------------------
def ring_colour(ring_id: str) -> tuple[float, float, float]:
    """A stable, saturated colour per ring identity: the same ring draws the same colour on every run."""
    h = int(hashlib.sha256(str(ring_id).encode()).hexdigest()[:8], 16) / 0xFFFFFFFF
    return tuple(round(c, 4) for c in colorsys.hsv_to_rgb(h, 0.85, 0.85))


# ---------------------------------------------------------------- CL08/CL09/CL10 rings -----------------------------------
def ring_references(ring: Any, lines: Sequence[ReferenceLine], figures: Sequence[AcceptedFigure],
                    mm_per_pt: Optional[float], names: Sequence[str] = ()) -> dict:
    pts = _outlines(ring.polygon_pdf_pts)[0]
    bound = [l for l in lines if l.status == STATUS_FACE_BOUND]
    edges = []
    for p0, p1 in _edges(pts):
        length = _len(_sub(p1, p0))
        d = _canonical_direction(_unit(_sub(p1, p0)))
        match = None
        if length >= MIN_FACE_PT:
            for line in bound:
                if _line_on_face(line.point, line.direction, (None, p0, p1, d)):
                    match = line
                    break
        edges.append({"start": _pt(p0), "end": _pt(p1), "length_pt": _r(length),
                      "axis_aligned": abs(d[0]) < 1e-3 or abs(d[1]) < 1e-3,
                      "reference_line_id": match.line_id if match else None, "_line": match})
    perimeter = sum(e["length_pt"] for e in edges) or 1.0
    referenced = sum(e["length_pt"] for e in edges if e["_line"] is not None)
    corners = []
    for i, e in enumerate(edges):
        nxt = edges[(i + 1) % len(edges)]
        if e["_line"] is not None and nxt["_line"] is not None:
            corners.append({"vertex": e["end"], "lines": [e["reference_line_id"], nxt["reference_line_id"]]})
    # spans between two of this ring's own opposite referenced edges
    spans = []
    edge_lines = {e["reference_line_id"] for e in edges if e["_line"] is not None}
    for f in figures:
        if f.small:
            continue
        a, b = f.endpoints
        u = _unit(_sub(b, a))
        n = _canonical_direction((-u[1], u[0]))
        ids = []
        for end in (a, b):
            hit = next((e["reference_line_id"] for e in edges if e["_line"] is not None
                        and _line_on_face(end, n, (None, e["_line"].point, (e["_line"].point[0] + n[0],
                                                                         e["_line"].point[1] + n[1]), n))), None)
            ids.append(hit)
        if all(ids) and ids[0] != ids[1]:
            spans.append({"observation_id": f.observation_id, "value_mm": f.value_mm, "edge_lines": ids})
    status = (RING_REFERENCE_CLOSED if edges and all(e["_line"] is not None for e in edges if e["length_pt"]
                                                     >= MIN_FACE_PT)
              else RING_REFERENCE_PARTIAL if referenced > 0 else RING_NO_REFERENCE)
    reference_polygon = None
    reference_area_m2 = None
    if status == RING_REFERENCE_CLOSED:
        long_edges = [e for e in edges if e["_line"] is not None]
        poly = []
        for i, e in enumerate(long_edges):
            nxt = long_edges[(i + 1) % len(long_edges)]
            if _parallel(e["_line"].direction, nxt["_line"].direction):
                continue   # collinear run along one line
            hit = _intersect(e["_line"].point, e["_line"].direction, nxt["_line"].point, nxt["_line"].direction)
            if hit is not None:
                poly.append(hit)
        if len(poly) >= 3:
            reference_polygon = [_pt(p) for p in poly]
            if mm_per_pt is not None:
                reference_area_m2 = _r(_shoelace(poly) * (mm_per_pt / 1000.0) ** 2, 4)
    tracer_area_m2 = _r(float(ring.area_pt2) * (mm_per_pt / 1000.0) ** 2, 4) if mm_per_pt is not None else None
    for e in edges:
        e.pop("_line")
    rid = str(ring.record_id)
    return {
        "ring_record_id": rid, "tracer_status": getattr(getattr(ring, "status", None), "value", None),
        "room_names": list(names), "colour_rgb": list(ring_colour(rid)), "status": status,
        "referenced_perimeter_fraction": _r(referenced / perimeter, 4),
        "vertex_count": len(pts),
        "rectangular": len(pts) == 4 and all(e["axis_aligned"] for e in edges),
        "edges": edges, "reference_corners": corners, "figured_spans": spans,
        "tracer_area_m2_review": tracer_area_m2,
        "reference_polygon_pdf_pts": reference_polygon, "reference_area_m2_review": reference_area_m2,
        "geometry_of_record": "tracer_ring", "takeoff_eligible": False,
    }


def wall_width_pocket(ring: Any, strips: Mapping[Any, Any], *, noise_pt: float = 0.5) -> Optional[bool]:
    """MAX05/CL25 (recovered from #5032): a ring that cannot hold half the local wall width on every side is a pocket
    between wall faces (a post, a cavity, a jamb return), not a room.

    The local width is the median width of the traced strips that touch the ring's boundary, each strip's width read
    as its area over half its perimeter (exact for a rectangle, close for a long thin band). None when no strip
    touches the ring. The ring itself is never removed or changed here.
    """
    from shapely.geometry import Polygon

    try:
        outline = _outlines(ring.polygon_pdf_pts)[0]
        polygon = Polygon(outline, getattr(ring, "interior_hole_rings_pdf_pts", ()) or ())
    except Exception:
        return None
    if not polygon.is_valid or polygon.is_empty:
        return None
    widths = []
    for strip in strips.values():
        shape = strip if hasattr(strip, "area") else Polygon(_outlines(strip)[0])
        if shape.is_empty or shape.length <= 0 or shape.distance(polygon.boundary) > 2 * noise_pt:
            continue
        a, perimeter = float(shape.area), float(shape.length)
        disc = (perimeter / 2.0) ** 2 - 4.0 * a     # sides of the rectangle with this area and perimeter
        if disc < 0:
            continue
        width = (perimeter / 2.0 - math.sqrt(disc)) / 2.0
        if width > noise_pt:
            widths.append(width)
    if not widths:
        return None
    widths.sort()
    local = widths[len(widths) // 2]
    return polygon.buffer(-local / 2.0, join_style=2).is_empty


def shared_wall_identities(rings: Sequence[Any], names_by_ring: Mapping[str, Sequence[str]],
                           thickness_rows: Sequence[Mapping[str, Any]] = ()) -> list[dict]:
    """CL15: for every wall owner the tracer recorded on ring edges, the rings (and their names) on its faces.

    Read only from the tracer's own ``edge_owner_ids``; doorway closures are listed separately so a door between two
    rooms is not read as a wall between them. A wall bounded by exactly two rings is a shared internal wall.
    """
    thickness_by_path: dict[int, set] = {}
    for row in thickness_rows:
        if row.get("status") == "AUTHENTICATED_THICKNESS":
            for key in row.get("strip_keys", ()):
                index = _strip_path_index(key)
                if index is not None:
                    thickness_by_path.setdefault(index, set()).add(float(row["value_mm"]))
    owners: dict[str, set] = {}
    for ring in rings:
        rid = str(ring.record_id)
        for edge_owners in getattr(ring, "edge_owner_ids", ()) or ():
            for owner in edge_owners:
                owners.setdefault(str(owner), set()).add(rid)
    out = []
    for owner in sorted(owners):
        ring_ids = sorted(owners[owner])
        closure = "closure" in owner.lower() or owner.lower().startswith(("door", "aperture"))
        kind = ("doorway_closure" if closure else "shared_internal_wall" if len(ring_ids) == 2
                else "single_room_face" if len(ring_ids) == 1 else "wall_on_three_or_more_rings")
        path = _owner_path_index(owner)
        out.append({"owner_id": owner, "kind": kind, "ring_record_ids": ring_ids,
                    "room_names": [list(names_by_ring.get(r, ())) for r in ring_ids],
                    "both_room_identities_named": kind == "shared_internal_wall"
                    and all(names_by_ring.get(r) for r in ring_ids),
                    "authenticated_thickness_mm": sorted(thickness_by_path.get(path, ())) if path is not None else []})
    return out


MAX_BOUNDARY_GAP_MM = 3000.0   # wider openings between collinear wall ends are open-plan, not missing segments


def boundary_gap_candidates(lines: Sequence[ReferenceLine], strips: Mapping[Any, Any], rings: Sequence[Any],
                            mm_per_pt: float, names_by_ring: Mapping[str, Sequence[str]] = (),
                            *, max_gap_mm: float = MAX_BOUNDARY_GAP_MM) -> list[dict]:
    """CL14: open gaps between two traced wall faces on one dimension reference line that a room ring flows through.

    The drafter dimensioned to this line, and traced wall faces lie on it on both sides of the gap, yet no wall or
    doorway closure is there (the ring would not pass through a closure). Each gap is reported with the ring and its
    names. It is never closed here and never becomes a wall: it may be a missing segment, an unmarked opening or a
    genuine open-plan connection, and only source evidence elsewhere can say which.
    """
    from shapely.geometry import Point, Polygon

    names_by_ring = dict(names_by_ring or {})
    ring_polys = []
    for ring in rings:
        try:
            poly = Polygon(_outlines(ring.polygon_pdf_pts)[0], getattr(ring, "interior_hole_rings_pdf_pts", ()) or ())
        except Exception:
            continue
        if poly.is_valid and not poly.is_empty:
            ring_polys.append((str(ring.record_id), poly))
    faces = _faces_of(strips)
    out = []
    seen = set()
    for line in lines:
        if line.status != STATUS_FACE_BOUND:
            continue
        intervals = []
        for face in faces:
            if _line_on_face(line.point, line.direction, face):
                t0 = _dot(_sub(face[1], line.point), line.direction)
                t1 = _dot(_sub(face[2], line.point), line.direction)
                intervals.append((min(t0, t1), max(t0, t1), str(face[0])))
        intervals.sort()
        merged = []
        for lo, hi, key in intervals:
            if merged and lo <= merged[-1][1] + 0.5:
                merged[-1][1] = max(merged[-1][1], hi)
                merged[-1][2].add(key)
            else:
                merged.append([lo, hi, {key}])
        for (lo0, hi0, keys0), (lo1, hi1, keys1) in zip(merged, merged[1:]):
            gap_mm = (lo1 - hi0) * mm_per_pt
            if gap_mm <= 0 or gap_mm > max_gap_mm:
                continue
            a = (line.point[0] + hi0 * line.direction[0], line.point[1] + hi0 * line.direction[1])
            b = (line.point[0] + lo1 * line.direction[0], line.point[1] + lo1 * line.direction[1])
            mid = Point((a[0] + b[0]) / 2.0, (a[1] + b[1]) / 2.0)
            holders = [rid for rid, poly in ring_polys if poly.contains(mid)]
            if not holders:
                continue
            key = (round(a[0], 1), round(a[1], 1), round(b[0], 1), round(b[1], 1))
            if key in seen:
                continue
            seen.add(key)
            out.append({
                "reference_line_id": line.line_id, "start": _pt(a), "end": _pt(b), "gap_mm": _r(gap_mm, 1),
                "strip_keys_either_side": [sorted(keys0), sorted(keys1)], "ring_record_ids": holders,
                "room_names": [list(names_by_ring.get(r, ())) for r in holders],
                "status": "OPEN_GAP_ON_REFERENCE_LINE", "physical_wall_authenticated": False,
                "closed_here": False,
            })
    return out


def _owner_kind(owner: str) -> str:
    o = str(owner).lower()
    if "closure" in o or o.startswith(("door", "aperture")):
        return "closure"
    if o.startswith(("layered_wall_strip:", "layered_wall_fill:")):
        return "wall"
    return "other"


def _owner_path_index(owner: str) -> Optional[int]:
    if _owner_kind(owner) != "wall":
        return None
    try:
        return int(str(owner).rsplit(":", 1)[1])
    except (ValueError, IndexError):
        return None


def _strip_path_index(key: Any) -> Optional[int]:
    """Path index of a recorder strip key ``(path_index, x0, y0, x1, y1)``, also when the key arrives as its str."""
    if isinstance(key, tuple) and key:
        key = key[0]
    try:
        return int(str(key).strip("()").split(",")[0])
    except ValueError:
        return None


def _edge_owners(ring: Any, edge_count: int) -> list[tuple]:
    owners = list(getattr(ring, "edge_owner_ids", ()) or ())
    return owners if len(owners) == edge_count else [()] * edge_count


def wall_junctions(ring: Any, row: Mapping[str, Any], lines: Sequence[ReferenceLine],
                   *, vertex_tolerance_pt: float = FACE_TOLERANCE_PT) -> list[dict]:
    """CL13: every corner of a ring, classified from the tracer's own edge owners and the reference lines.

    A wall junction is authenticated when both edges meeting at the vertex are traced wall faces, both lie on
    face-bound dimension reference lines, and those two lines intersect at the vertex. Any angle is allowed. A corner
    with a doorway closure on one side is a jamb, not a wall junction. Nothing is moved.
    """
    edges = row["edges"]
    n = len(edges)
    if n < 3:
        return []
    by_id = {l.line_id: l for l in lines}
    owners = _edge_owners(ring, n)
    out = []
    for i in range(n):
        a, b = edges[i - 1], edges[i]
        oa, ob = owners[i - 1], owners[i]
        kinds = {_owner_kind(o) for o in (*oa, *ob)}
        vertex = b["start"]
        da = _unit(_sub(a["end"], a["start"]))
        db = _unit(_sub(b["end"], b["start"]))
        turn = math.degrees(math.atan2(da[0] * db[1] - da[1] * db[0], _dot(da, db)))
        la, lb = by_id.get(a["reference_line_id"]), by_id.get(b["reference_line_id"])
        meets = None
        if la is not None and lb is not None and not _parallel(la.direction, lb.direction):
            hit = _intersect(la.point, la.direction, lb.point, lb.direction)
            meets = hit is not None and _len(_sub(hit, vertex)) <= vertex_tolerance_pt
        if "closure" in kinds:
            status = "DOORWAY_JAMB"
        elif kinds == {"wall"} and meets:
            status = "JUNCTION_AUTHENTICATED"
        elif kinds == {"wall"}:
            status = "WALL_JUNCTION_UNREFERENCED"
        else:
            status = "JUNCTION_OWNER_UNKNOWN"
        wall_a = {o for o in oa if _owner_kind(o) == "wall"}
        wall_b = {o for o in ob if _owner_kind(o) == "wall"}
        out.append({
            "vertex": vertex, "turn_deg": _r(turn, 2), "status": status,
            "junction_kind": ("same_wall_return" if wall_a and wall_a == wall_b
                              else "two_wall_junction" if wall_a and wall_b else "mixed"),
            "edge_owner_ids": [list(oa), list(ob)],
            "reference_line_ids": [a["reference_line_id"], b["reference_line_id"]],
        })
    return out


def doorway_room_links(rings: Sequence[Any], ring_rows: Sequence[Mapping[str, Any]],
                       names_by_ring: Mapping[str, Sequence[str]], mm_per_pt: Optional[float]) -> list[dict]:
    """CL17: each doorway closure the tracer used, tied to the exact edge it forms on each room polygon it bounds.

    Read from the tracer's ``edge_owner_ids``: no closure is created, moved or widened here.
    """
    chords: dict[str, list] = {}
    for ring, row in zip(rings, ring_rows):
        edges = row["edges"]
        for idx, owners in enumerate(_edge_owners(ring, len(edges))):
            for owner in owners:
                if _owner_kind(owner) == "closure":
                    e = edges[idx]
                    chords.setdefault(str(owner), []).append({
                        "ring_record_id": row["ring_record_id"], "edge_index": idx, "start": e["start"],
                        "end": e["end"],
                        "length_mm": _r(e["length_pt"] * mm_per_pt, 1) if mm_per_pt is not None else None})
    out = []
    for owner in sorted(chords):
        rows = chords[owner]
        ring_ids = sorted({r["ring_record_id"] for r in rows})
        widths = [r["length_mm"] for r in rows if r["length_mm"] is not None]
        out.append({
            "closure_id": owner, "polygon_edges": rows, "ring_record_ids": ring_ids,
            "room_names": [list(names_by_ring.get(r, ())) for r in ring_ids],
            "kind": ("door_between_two_rooms" if len(ring_ids) == 2
                     else "door_to_untraced_side" if len(ring_ids) == 1 else "closure_on_many_rings"),
            "chord_width_mm": max(widths) if widths else None,
            "closure_created_here": False,
        })
    return out


def open_plan_rooms(ring_rows: Sequence[Mapping[str, Any]], gaps: Sequence[Mapping[str, Any]],
                    links: Sequence[Mapping[str, Any]]) -> list[dict]:
    """CL16: rings that hold two or more distinct room names are one physical room with several finish sections.

    The ring stays one physical parent room; its named sections, the open reference-line gaps inside it and the doors
    on it are listed. No dividing wall or section line is created.
    """
    out = []
    for row in ring_rows:
        names = list(dict.fromkeys(row["room_names"]))
        if len(names) < 2:
            continue
        rid = row["ring_record_id"]
        out.append({
            "physical_parent_ring_id": rid, "section_names": names,
            "section_label_count": len(row["room_names"]),
            "section_boundary_gap_candidates": [g for g in gaps if rid in g["ring_record_ids"]],
            "doorway_closure_ids": [l["closure_id"] for l in links if rid in l["ring_record_ids"]],
            "dividing_wall_created": False, "sections_split_here": False,
        })
    return out


# ---------------------------------------------------------------- CL05 names ---------------------------------------------
def _named_dimensions(words: Sequence[Sequence[Any]], figures: Sequence[AcceptedFigure]) -> list[dict]:
    from pb_labelled_chain_room_dimension_shadow import chain_labels
    from pb_layered_ring_room_label_binding_shadow import source_room_names

    @dataclass(frozen=True)
    class _Dim:
        endpoints_pt: tuple
        orientation: str
        value_mm: float

    axis = [f for f in figures
            if abs(f.endpoints[0][0] - f.endpoints[1][0]) < 1e-3 or abs(f.endpoints[0][1] - f.endpoints[1][1]) < 1e-3]
    dims = [_Dim(f.endpoints, "horizontal" if abs(f.endpoints[0][1] - f.endpoints[1][1]) < 1e-3 else "vertical",
                 f.value_mm) for f in axis]
    names = source_room_names(words)
    out = []
    for n, d in sorted(chain_labels(names, dims).items()):
        out.append({"room_name": names[n].text, "observation_id": axis[d].observation_id,
                    "value_mm": axis[d].value_mm, "small_figure": axis[d].small})
    return out


# ---------------------------------------------------------------- stage entry -------------------------------------------
def run_stage(*, observations: Sequence[Any], bindings: Sequence[Any] = (), segments: Sequence[Any] = (),
              strips: Mapping[Any, Sequence], rings: Sequence[Any], outer_polygon: Sequence = (),
              words: Sequence[Sequence[Any]] = (), source_sha256: str = "", page_index: int = 0,
              companions: Sequence[CompanionPlan] = (), structural_linework: Sequence = (),
              register_on_exterior_first: bool = False
              ) -> DimensionReferenceStageResult:
    def register(companion, factor):
        # A reviewed exterior is a stable datum. Reuse the original full
        # offset/rotation/linework gates; never reuse a guessed transform.
        # Only registration uses this datum. The transformed endpoints below
        # must still bind to genuine current wall faces, not the polygon.
        if register_on_exterior_first and len(outer_polygon) >= 4:
            outer_row = register_companion(companion, {"exterior": outer_polygon}, factor, structural_linework)
            if outer_row["status"] == "REGISTERED":
                return dict(outer_row, registration_datum="reviewed_exterior")
        row = register_companion(companion, strips, factor, structural_linework)
        return dict(row, registration_datum="traced_wall_faces") if register_on_exterior_first else row
    scale, accepted = consensus_scale(observations)
    proven_companions = {}
    if scale["status"] != SCALE_CONSENSUS:
        # No native dimension bars is not a reason to discard a registered
        # dimension sheet. Reuse the existing registration authority with a
        # same-scale hypothesis; it must independently prove offsets, rotation,
        # coincident native linework and wall-face endpoints. Never override a
        # conflicting native scale or infer a differently scaled plan here.
        if scale["status"] == SCALE_ABSTAINED:
            proven_scales = []
            for companion in companions:
                if companion.scale.get("status") != SCALE_CONSENSUS:
                    continue
                hypothesis = float(companion.scale["mm_per_pt"])
                row = register(companion, hypothesis)
                if row["status"] != "REGISTERED":
                    continue
                c_figures, _, _ = transform_companion(companion, row, strips)
                if len(c_figures) < MIN_SCALE_SUPPORT:
                    continue
                proven_companions[(companion.page_index, hypothesis)] = row
                proven_scales.append((hypothesis, companion.page_index))
            if proven_scales:
                proven_scales.sort()
                hypothesis = proven_scales[len(proven_scales) // 2][0]
                if all(abs(value / hypothesis - 1.0) <= SCALE_TOLERANCE
                       for value, _ in proven_scales):
                    scale = {**scale, "status": SCALE_CONSENSUS, "mm_per_pt": hypothesis,
                             "drawing_scale_denominator": round(72.0 / 25.4 * hypothesis, 1),
                             "scale_source": "same_scale_registered_companion",
                             "source_page_indices": sorted({page for _, page in proven_scales})}
        if scale["status"] != SCALE_CONSENSUS:
            return DimensionReferenceStageResult("ABSTAINED", ["no_consensus_plan_scale"], scale)
    mm_per_pt = float(scale["mm_per_pt"])
    figures = _attach_dimension_lines(accepted, bindings)
    unlabelled, recovered = recover_rail_points(figures, observations, segments, mm_per_pt)
    figures = figures + recovered
    registrations, companion_pages = [], {}
    for companion in companions:
        row = proven_companions.get((companion.page_index, mm_per_pt))
        if row is None:
            row = register(companion, mm_per_pt)
        if row["status"] == "REGISTERED":
            c_figures, c_ticks, pages = transform_companion(companion, row, strips)
            figures = figures + c_figures
            unlabelled = list(unlabelled) + c_ticks
            companion_pages.update(pages)
            row["figures_on_traced_faces"] = len(c_figures)
            row["figures_read"] = len(companion.figures)
            row["ticks_on_traced_faces"] = len(c_ticks)
        registrations.append(row)
    lines = bind_reference_lines(reference_lines_from_figures(figures, unlabelled, companion_pages), strips,
                                 outer_polygon)
    names_by_ring: dict[str, list] = {}
    if words:
        from pb_layered_ring_room_label_binding_shadow import bind_ring_room_names, source_room_names
        try:
            for b in bind_ring_room_names(rings, source_room_names(words), source_sha256=source_sha256,
                                          page_index=page_index):
                if b.room_names:
                    names_by_ring[b.ring_record_id] = list(b.room_names)
        except Exception:   # a name binder failure must not change tracer evidence
            names_by_ring = {}
    ring_rows = [ring_references(r, lines, figures, mm_per_pt, names_by_ring.get(str(r.record_id), ()))
                 for r in rings]
    for ring, row in zip(rings, ring_rows):
        row["wall_width_pocket"] = wall_width_pocket(ring, strips)
        row["wall_junctions"] = wall_junctions(ring, row, lines)
    named = []
    if words:
        try:
            named = _named_dimensions(words, figures)
        except Exception:
            named = []
    # CL05: a name printed beside a dimension agrees with a ring only when that ring carries the same name and the
    # named figure spans two of that ring's own referenced edges
    for row in named:
        holders = [r for r in ring_rows if row["room_name"] in r["room_names"]]
        row["ring_record_ids"] = [r["ring_record_id"] for r in holders]
        row["spans_named_ring"] = any(any(sp["observation_id"] == row["observation_id"] for sp in r["figured_spans"])
                                      for r in holders)
    reasons = []
    if not any(l.status == STATUS_FACE_BOUND for l in lines):
        reasons.append("no_reference_line_on_a_traced_face")
    thickness = wall_thickness_evidence(figures, lines, strips, mm_per_pt)
    gaps = boundary_gap_candidates(lines, strips, rings, mm_per_pt, names_by_ring)
    links = doorway_room_links(rings, ring_rows, names_by_ring, mm_per_pt)
    return DimensionReferenceStageResult(
        "CANDIDATE" if not reasons else "ABSTAINED", reasons, scale,
        figures=[{"observation_id": f.observation_id, "text": f.raw_text, "value_mm": f.value_mm,
                  "endpoints": [_pt(f.endpoints[0]), _pt(f.endpoints[1])], "small_figure": f.small,
                  "recovered_from_rail_gap": f.recovered, "companion_page_index": f.source_page_index}
                 for f in figures],
        reference_lines=lines,
        perimeter_registration=perimeter_registration(lines, figures, outer_polygon, mm_per_pt),
        wall_thickness_evidence=thickness,
        rings=ring_rows, named_dimensions=named,
        exterior_role_witness=exterior_role_witness(lines, figures, outer_polygon, mm_per_pt),
        shared_walls=shared_wall_identities(rings, names_by_ring, thickness),
        boundary_gaps=gaps, doorway_links=links, open_plan_rooms=open_plan_rooms(ring_rows, gaps, links),
        companion_registrations=registrations)


# ---------------------------------------------------------------- page scope and companion plans (owner, 12 Dec) -------
REASON_NOT_FLOOR_PLAN = "not_a_floor_plan_page"
REASON_COMPANION_PAGE = "companion_plan_consumed_by_its_floor_plan"
REASON_MIXED_UNISOLATED = "mixed_sheet_plan_viewport_unresolved"

SCOPE_STRUCTURAL = "structural_floor_plan"
SCOPE_COMPANION = "companion_dimension_plan"
SCOPE_EXCLUDED = "not_a_horizontal_plan"
SCOPE_UNPROVEN = "page_role_unproven"

# Views that print no plan dimension rails of their own: sharing a sheet with them needs no viewport isolation.
_NON_DRAWING_VIEWS = frozenset({"legend", "schedule", "specification", "register", "notes", "unknown"})
# Horizontal plan views a companion dimension sheet may be (existing page-role vocabulary). Elevations, sections,
# details, schedules, legends, roof and site sheets are not: their figures are vertical or of another level.
_COMPANION_ROLES = frozenset({"other_drawing", "setout", "floor_finish_plan", "reflected_ceiling_plan", "slab_plan",
                              "structural_plan"})
_HORIZONTAL_PLAN_VIEWS = frozenset({"floor_plan", "floor_finish_plan", "reflected_ceiling_plan"})

REG_BIN_PT = 0.5               # translation votes are binned to half a point
REG_MIN_AXIS_SUPPORT = 3       # at least three companion reference lines agree on each axis's offset
REG_RIVAL_SEPARATION_PT = 36.0 # a rival offset nearer than this is one wall face sliding onto its twin
REG_MIN_MARGIN = 2             # the winning offset beats the best rival by at least this many lines ...
REG_MIN_RATIO = 1.5            # ... and by this factor
MAX_COMPANION_PAGES = 8
LINEWORK_MIN_PT = 20.0         # straight drawn lines at least this long take part in linework corroboration
LINEWORK_MIN_HITS = 12         # a registration is corroborated by at least this many coinciding drawn lines ...
LINEWORK_MIN_FRACTION = 0.15   # ... and this share of the companion's lines ...
LINEWORK_NULL_FACTOR = 2.0     # ... and at least twice as many as at the identity or a nudged transform
LINEWORK_NUDGE_PT = 24.0


def page_role_decision(page: Any, page_index: int) -> Any:
    """The existing source page-role decision for one page (``pb_source_floor_plan_page_scope``), or None."""
    from pb_source_floor_plan_page_scope import classify_source_floor_plan_pages

    try:
        (decision,) = classify_source_floor_plan_pages(page.parent, [int(page_index)],
                                                       allow_corroborated_ocr_titles=True).decisions
    except Exception:  # unreadable role evidence never runs the stage
        return None
    return decision


def floor_plan_page_decision(page: Any, page_index: int) -> tuple[bool, str, str]:
    """(is_floor_plan, classification, reason) from the existing source floor-plan page scope."""
    decision = page_role_decision(page, page_index)
    if decision is None:
        return False, "unproven", "page_role_unreadable"
    from pb_source_floor_plan_page_scope import FLOOR_PLAN

    return decision.classification == FLOOR_PLAN, str(decision.classification), str(decision.reason_code)


def dimension_page_scope(decision: Any) -> str:
    """Which part a page plays in dimension evidence, from the existing page-role decision.

    A positively classified floor plan is the structural plan the tracer's walls belong to. A horizontal plan of
    another role (partitions and finishes, set-out, enlarged layouts, reflected ceiling, slab) is a companion whose
    figures may be registered onto a structural plan. Elevations, sections, details, schedules, legends, roof and site
    sheets, and unproven pages, supply no horizontal plan dimension.
    """
    if decision is None:
        return SCOPE_UNPROVEN
    classification = str(getattr(decision, "classification", ""))
    if classification == "floor_plan":
        return SCOPE_STRUCTURAL
    if classification != "not_floor_plan":
        return SCOPE_UNPROVEN
    return SCOPE_COMPANION if str(getattr(decision, "sheet_role", "")) in _COMPANION_ROLES else SCOPE_EXCLUDED


def plan_view_isolation(page: Any, page_index: int, decision: Any, scope: str) -> tuple[bool, Optional[tuple], list]:
    """(usable, plan bbox or None, excluded bboxes) for reading a sheet's plan dimensions.

    A sheet whose other views are only legends, schedules and notes needs no isolation; their resolved boxes are
    still excluded. A sheet that also carries another drawing view (an elevation beside the plan) is read only inside
    a resolved plan viewport; without one it is not read at all.
    """
    if not bool(getattr(decision, "is_mixed_sheet", False)):
        return True, None, []
    others = {str(v) for v in getattr(decision, "viewport_types", ())} - _NON_DRAWING_VIEWS - _HORIZONTAL_PLAN_VIEWS
    from pb_source_floor_plan_page_scope import segment_page_viewports

    try:
        viewports = list(segment_page_viewports(page, page_number=int(page_index) + 1))
    except Exception:
        viewports = []
    resolved = [v for v in viewports if getattr(v, "bounding_box", None) is not None
                and str(getattr(v, "status", "")) in ("resolved", "derived")]
    excluded = [tuple(map(float, v.bounding_box)) for v in resolved if str(v.view_type) in _NON_DRAWING_VIEWS]
    if not others:
        return True, None, excluded
    wanted = {"floor_plan"} if scope == SCOPE_STRUCTURAL else set(_HORIZONTAL_PLAN_VIEWS)
    plans = [tuple(map(float, v.bounding_box)) for v in resolved if str(v.view_type) in wanted]
    if len(plans) != 1:
        return False, None, excluded
    return True, plans[0], excluded


def _in_box(p, box) -> bool:
    return box[0] <= p[0] <= box[2] and box[1] <= p[1] <= box[3]


def isolate_observations(observations: Sequence[Any], plan_box: Optional[tuple], excluded: Sequence[tuple]) -> list:
    """Observations whose drawn endpoints both lie in the plan view and in no excluded (legend/schedule) box."""
    out = []
    for o in observations:
        ends = getattr(o, "endpoints", None)
        if ends:
            pts = [(float(e[0]), float(e[1])) for e in ends]
            if plan_box is not None and not all(_in_box(p, plan_box) for p in pts):
                continue
            if any(_in_box(p, box) for box in excluded for p in pts):
                continue
        out.append(o)
    return out


@dataclass(frozen=True)
class CompanionPlan:
    """A companion sheet's accepted figures and unlabelled ticks in its own native frame; nothing bound yet."""
    page_index: int
    title: str
    sheet_role: str
    scale: dict
    figures: tuple
    unlabelled: tuple
    linework: tuple = ()   # the sheet's long straight drawn lines, ((x0, y0), (x1, y1)), for corroboration


def companion_plan_evidence(page: Any, page_index: int, decision: Any) -> Optional[CompanionPlan]:
    """Read one companion sheet's plan dimensions with the existing extractor: scale, figures and rail ticks."""
    from pb_figured_dimension_evidence import extract_dimension_evidence_bundle

    if dimension_page_scope(decision) != SCOPE_COMPANION:
        return None
    usable, plan_box, excluded = plan_view_isolation(page, page_index, decision, SCOPE_COMPANION)
    if not usable:
        return None
    bundle = extract_dimension_evidence_bundle(page, page_num=page_index + 1)
    observations = isolate_observations(bundle.observations, plan_box, excluded)
    scale, accepted = consensus_scale(observations)
    if scale["status"] != SCALE_CONSENSUS:
        return None
    figures = _attach_dimension_lines(accepted, bundle.bindings)
    unlabelled, recovered = recover_rail_points(figures, observations, bundle.observed_geometry,
                                                float(scale["mm_per_pt"]))
    figures = [AcceptedFigure(f.observation_id, f.raw_text, f.value_mm, f.endpoints, f.drawn_pt, f.dimension_line_id,
                              f.small, f.recovered, int(page_index)) for f in figures + recovered]
    return CompanionPlan(int(page_index), str(getattr(decision, "title", "") or ""),
                         str(getattr(decision, "sheet_role", "")), scale, tuple(figures), tuple(unlabelled),
                         page_linework(page))


_COMPANION_CACHE: dict = {}


def discover_companion_plans(document: Any, structural_page_index: int, *, cache_key: str = "",
                             decisions: Optional[Sequence[Any]] = None) -> list:
    """Companion plan sheets of one document, ranked by accepted figures; discovered once per document.

    Every page is classified with the existing page-role scope (native titles); only companion-role pages are read
    for dimensions, and each is read once per document.
    """
    from pb_source_floor_plan_page_scope import classify_source_floor_plan_pages

    key = (cache_key or id(document), int(getattr(document, "page_count", 0)))
    if key not in _COMPANION_CACHE:
        found = []
        if decisions is None:   # a caller that already holds the document's page roles passes them
            try:
                # native titles only: a sheet whose role needs OCR stays unproven and is never a companion
                decisions = classify_source_floor_plan_pages(document, list(range(document.page_count))).decisions
            except Exception:
                decisions = ()
        for decision in decisions:
            if dimension_page_scope(decision) != SCOPE_COMPANION:
                continue
            try:
                plan = companion_plan_evidence(document[decision.page_index], decision.page_index, decision)
            except Exception:  # an unreadable companion contributes nothing
                plan = None
            if plan is not None:
                found.append(plan)
        found.sort(key=lambda c: (-len(c.figures), c.page_index))
        if len(_COMPANION_CACHE) >= 4:
            _COMPANION_CACHE.pop(next(iter(_COMPANION_CACHE)))
        _COMPANION_CACHE[key] = found[:MAX_COMPANION_PAGES]
    return [c for c in _COMPANION_CACHE[key] if c.page_index != int(structural_page_index)]


def page_linework(page: Any, *, limit: int = 20000) -> tuple:
    """The page's straight drawn line items at least ``LINEWORK_MIN_PT`` long, in the drawing frame."""
    out = []
    try:
        from pb_shared_native_vector_inventory import shared_native_drawings

        drawings = shared_native_drawings(page)
    except Exception:
        return ()
    for d in drawings:
        for item in d.get("items", ()):
            if item and item[0] == "l":
                a, b = (float(item[1].x), float(item[1].y)), (float(item[2].x), float(item[2].y))
                if _len(_sub(b, a)) >= LINEWORK_MIN_PT:
                    out.append((a, b))
                    if len(out) >= limit:
                        return tuple(out)
    return tuple(out)


def _linework_index(linework: Sequence) -> dict:
    index: dict = {}
    for a, b in linework:
        if abs(a[0] - b[0]) <= 0.2:
            index.setdefault(("v", round(a[0] / REG_BIN_PT)), []).append((min(a[1], b[1]), max(a[1], b[1])))
        elif abs(a[1] - b[1]) <= 0.2:
            index.setdefault(("h", round(a[1] / REG_BIN_PT)), []).append((min(a[0], b[0]), max(a[0], b[0])))
    return index


def _linework_hits(linework: Sequence, index: Mapping, xf) -> int:
    """Companion lines that, transformed, lie within a drawn line of this page on the same axis."""
    hits = 0
    for a, b in linework:
        p, q = xf(a), xf(b)
        if abs(p[0] - q[0]) <= 0.2:
            key, c, lo, hi = "v", p[0], min(p[1], q[1]), max(p[1], q[1])
        elif abs(p[1] - q[1]) <= 0.2:
            key, c, lo, hi = "h", p[1], min(p[0], q[0]), max(p[0], q[0])
        else:
            continue
        b0 = round(c / REG_BIN_PT)
        if any(l - 1.0 <= lo and hi <= h + 1.0 for kb in (b0 - 1, b0, b0 + 1) for l, h in index.get((key, kb), ())):
            hits += 1
    return hits


def linework_corroboration(companion: CompanionPlan, structural_linework: Sequence, k: int, ratio: float,
                           tx: float, ty: float) -> dict:
    """Independent check of a registration: the companion's own drawn lines coincide with this page's drawn lines.

    The same drawing on two sheets shares its linework. The hit count at the registration is compared with the
    identity transform (shared sheet borders and title blocks) and with the registration nudged on each axis.
    """
    index = _linework_index(structural_linework)

    def _xf_at(dx, dy):
        return lambda p: (lambda q: (q[0] + dx, q[1] + dy))(_rotate((p[0] * ratio, p[1] * ratio), k))
    hits = _linework_hits(companion.linework, index, _xf_at(tx, ty))
    nulls = [_linework_hits(companion.linework, index, lambda p: (float(p[0]), float(p[1])))]
    for dx, dy in ((LINEWORK_NUDGE_PT, 0), (-LINEWORK_NUDGE_PT, 0), (0, LINEWORK_NUDGE_PT), (0, -LINEWORK_NUDGE_PT)):
        nulls.append(_linework_hits(companion.linework, index, _xf_at(tx + dx, ty + dy)))
    n = len(companion.linework)
    ok = (hits >= LINEWORK_MIN_HITS and hits >= LINEWORK_MIN_FRACTION * n and
          hits >= LINEWORK_NULL_FACTOR * max(nulls))
    return {"companion_lines": n, "coinciding_lines": hits, "null_max": max(nulls), "corroborated": ok}


def _rotate(p, k: int):
    x, y = p
    for _ in range(k % 4):
        x, y = -y, x
    return (x, y)


def _figure_offsets(pairs: Sequence[tuple], targets: Sequence[float]) -> list:
    """Offset bins ranked by how many figures they carry wholly onto targets: both reference lines on faces at once.

    A single line lands on some face at almost any offset on a dense plan; a figure's two lines, a fixed printed
    distance apart, land on two faces together only at the true offset (or a twin of it).
    """
    tbins = {round(t / REG_BIN_PT) for t in targets}
    near = tbins | {b + 1 for b in tbins} | {b - 1 for b in tbins}
    votes: dict[int, set] = {}
    for i, (a, b) in enumerate(pairs):
        ba, bb = round(a / REG_BIN_PT), round(b / REG_BIN_PT)
        for tb in tbins:
            off = tb - ba
            if bb + off in near:
                votes.setdefault(off, set()).add(i)
    merged = [(len(votes[o] | votes.get(o - 1, set()) | votes.get(o + 1, set())), o) for o in votes]
    merged.sort(key=lambda t: (-t[0], t[1]))
    return merged


def register_companion(companion: CompanionPlan, strips: Mapping[Any, Sequence], mm_per_pt: float,
                       structural_linework: Sequence = ()) -> dict:
    """Register a companion sheet onto this page's traced wall faces: quarter-turn, scale ratio and translation.

    The scale ratio comes from the two consensus scales. For each quarter-turn, every axis-aligned companion figure
    votes for the offsets that put both its reference lines on parallel traced wall faces at once. The winning offset
    on each axis must carry at least ``REG_MIN_AXIS_SUPPORT`` figures and beat every rival further than
    ``REG_RIVAL_SEPARATION_PT`` away by a clear margin, and one quarter-turn must win outright. The winner must then be
    corroborated independently by the two sheets' own drawn linework (``linework_corroboration``). Anything less
    abstains.
    """
    den_c = companion.scale.get("drawing_scale_denominator")
    if companion.scale.get("status") != SCALE_CONSENSUS or not mm_per_pt:
        return {"companion_page_index": companion.page_index, "companion_title": companion.title,
                "companion_sheet_role": companion.sheet_role, "companion_scale_denominator": den_c,
                "status": "ABSTAINED", "reason": "companion_scale_not_consensus"}
    ratio = float(companion.scale["mm_per_pt"]) / float(mm_per_pt)
    faces = _faces_of(strips)
    face_x = [((f[1][0] + f[2][0]) / 2.0) for f in faces if _parallel(f[3], (0.0, 1.0))]
    face_y = [((f[1][1] + f[2][1]) / 2.0) for f in faces if _parallel(f[3], (1.0, 0.0))]
    trials = []
    for k in range(4):
        xs, ys = [], []
        for f in companion.figures:
            a = _rotate((f.endpoints[0][0] * ratio, f.endpoints[0][1] * ratio), k)
            b = _rotate((f.endpoints[1][0] * ratio, f.endpoints[1][1] * ratio), k)
            u = _canonical_direction(_unit(_sub(b, a)))
            if _parallel(u, (1.0, 0.0)):        # a horizontal figure: its reference lines are vertical (x = const)
                xs.append((a[0], b[0]))
            elif _parallel(u, (0.0, 1.0)):
                ys.append((a[1], b[1]))
        rx, ry = _figure_offsets(xs, face_x), _figure_offsets(ys, face_y)
        if not rx or not ry:
            continue

        def _best(ranked):
            support, b = ranked[0]
            rival = max((s for s, o in ranked[1:] if abs(o - b) * REG_BIN_PT > REG_RIVAL_SEPARATION_PT), default=0)
            return support, b * REG_BIN_PT, rival
        trials.append((k, _best(rx), _best(ry), len(xs), len(ys)))
    row = {"companion_page_index": companion.page_index, "companion_title": companion.title,
           "companion_sheet_role": companion.sheet_role, "companion_scale_denominator": den_c,
           "scale_ratio": _r(ratio, 6), "status": "ABSTAINED", "quarter_turns": None, "translation_pt": None,
           "support": None, "rival_support": None}
    if not trials:
        row["reason"] = "no_axis_aligned_companion_figures_on_traced_faces"
        return row

    def _clear(s, rival):
        return s >= REG_MIN_AXIS_SUPPORT and s >= rival + REG_MIN_MARGIN and s >= REG_MIN_RATIO * rival
    trials.sort(key=lambda t: (-(t[1][0] + t[2][0]), t[0]))
    k, (sx, tx, rvx), (sy, ty, rvy), nx, ny = trials[0]
    row.update(quarter_turns=k, translation_pt=[_r(tx), _r(ty)], support={"x": sx, "y": sy, "x_figures": nx,
               "y_figures": ny}, rival_support={"x": rvx, "y": rvy})
    # every quarter-turn whose figures fix a unique offset on both axes is a candidate; a symmetric plan can leave
    # several, and only the sheets' own linework then tells them apart
    best_votes = sx + sy
    candidates = [t for t in trials if _clear(t[1][0], t[1][2]) and _clear(t[2][0], t[2][2])
                  and (t[1][0] + t[2][0]) * REG_MIN_RATIO > best_votes]
    if not candidates:
        row["reason"] = "registration_offset_not_unique"
        return row
    checked = []
    for t in candidates:
        check = linework_corroboration(companion, structural_linework, t[0], ratio, t[1][1], t[2][1])
        checked.append((check["coinciding_lines"], t, check))
    checked.sort(key=lambda c: (-c[0], c[1][0]))
    hits, (k, (sx, tx, rvx), (sy, ty, rvy), nx, ny), check = checked[0]
    other = max((c[0] for c in checked[1:]), default=0)
    check["other_rotation_max"] = other
    row.update(quarter_turns=k, translation_pt=[_r(tx), _r(ty)], support={"x": sx, "y": sy, "x_figures": nx,
               "y_figures": ny}, rival_support={"x": rvx, "y": rvy,
                                                "other_rotations": [c[1][0] for c in checked[1:]]},
               linework=check)
    if check["corroborated"] and hits >= LINEWORK_NULL_FACTOR * other:
        row["status"] = "REGISTERED"
        row["reason"] = None
    elif check["corroborated"]:
        row["reason"] = "registration_rotation_not_unique"
    else:
        row["reason"] = "registration_not_corroborated_by_linework"
    return row


def transform_companion(companion: CompanionPlan, registration: Mapping[str, Any], strips: Mapping[Any, Sequence]
                        ) -> tuple[list, list, dict]:
    """A registered companion's figures and ticks in this page's frame, kept only where they land on traced faces.

    A figure is kept only when both its reference lines lie on a parallel traced wall face here; a tick only when
    its own line does. Projected companion lines are never kept, so a companion's other views, notes and finish
    annotations cannot place a reference line on this page.
    """
    k = int(registration["quarter_turns"])
    ratio = float(registration["scale_ratio"])
    tx, ty = registration["translation_pt"]

    def _xf(p):
        q = _rotate((float(p[0]) * ratio, float(p[1]) * ratio), k)
        return (q[0] + tx, q[1] + ty)
    faces = _faces_of(strips)

    def _on_face(point, direction) -> bool:
        return any(_line_on_face(point, direction, f) for f in faces)
    figures, ticks, pages = [], [], {}
    for f in companion.figures:
        a, b = _xf(f.endpoints[0]), _xf(f.endpoints[1])
        u = _unit(_sub(b, a))
        n = _canonical_direction((-u[1], u[0]))
        pages[f.observation_id] = companion.page_index
        if _on_face(a, n) and _on_face(b, n):
            figures.append(AcceptedFigure(f.observation_id, f.raw_text, f.value_mm, (a, b), _len(_sub(b, a)),
                                          f.dimension_line_id, f.small, f.recovered, companion.page_index))
    for point, direction, oid in companion.unlabelled:
        p = _xf(point)
        d = _canonical_direction(_rotate(direction, k))
        if _on_face(p, d):
            ticks.append((p, d, oid))
    return figures, ticks, pages


RASTER_SEGMENT_MIN_MM = 600.0   # a raster line candidate shorter than this is too short to carry a wall face
RASTER_STRIP_PREFIX = "raster_line:"


def raster_segment_strips(segments: Sequence[Sequence[float]], mm_per_pt: Optional[float] = None,
                          *, min_mm: float = RASTER_SEGMENT_MIN_MM) -> dict:
    """Owner item 6: on an image-backed plan the tracer's raster line candidates stand in for traced wall faces.

    Each axis-aligned candidate ``(x0, y0, x1, y1)`` in PDF points becomes a two-point strip keyed
    ``raster_line:<index>``, so ``bind_reference_lines`` can test whether a figured reference line lies on it. Binding
    is evidence only: a raster candidate stays "not wall or exterior" in the tracer, and a bound line stays
    ``physical_wall_authenticated: False``. Candidates shorter than ``min_mm`` (or 600 mm at an unknown scale, taken
    as 1:100) are dropped, as are slanted or zero-length rows.
    """
    scale = float(mm_per_pt) if mm_per_pt else 25.4 * 100 / 72
    out = {}
    for index, row in enumerate(segments or ()):
        try:
            x0, y0, x1, y1 = (float(v) for v in row[:4])
        except (TypeError, ValueError):
            continue
        if abs(x0 - x1) > 0.01 and abs(y0 - y1) > 0.01:
            continue
        if math.hypot(x1 - x0, y1 - y0) * scale < min_mm:
            continue
        out[f"{RASTER_STRIP_PREFIX}{index}"] = [(x0, y0), (x1, y1)]
    return out


def _bundle_scale(observations: Sequence[Any]) -> Optional[float]:
    scale, _ = consensus_scale(observations)
    return float(scale["mm_per_pt"]) if scale.get("status") == SCALE_CONSENSUS else None


def stage_for_page(page: Any, *, page_index: int, strips: Mapping[Any, Sequence], rings: Sequence[Any],
                   outer_polygon: Sequence = (), words: Sequence[Sequence[Any]] = (),
                   source_sha256: str = "", floor_plan_page: Optional[bool] = None,
                   page_role: Any = None, companion_plans: Any = "auto",
                   raster_segments: Sequence[Sequence[float]] = (),
                   register_on_exterior_first: bool = False) -> DimensionReferenceStageResult:
    """Read the page's figured dimensions with the existing extractor, then run the stage on a structural floor plan.

    ``page_role`` takes the caller's existing page-role decision (``SourceFloorPlanPageDecision``); without it the
    existing scope classifies the page. ``floor_plan_page`` is the older bool form: False skips the page, True marks
    it a floor plan. A mixed sheet is read only where ``plan_view_isolation`` allows. A companion plan page (finishes
    and partitions, set-out, enlarged layout) abstains here: its figures are registered onto its document's floor plan
    instead. ``companion_plans`` is "auto" (discovered once per document), a sequence of ``CompanionPlan`` or ().
    ``raster_segments`` takes an image-backed page's raster line candidates (``raster_segment_strips``); figured lines
    may then bind to them as well as to traced strips.
    """
    from pb_figured_dimension_evidence import extract_dimension_evidence_bundle

    if floor_plan_page is not None and type(floor_plan_page) is not bool:
        raise TypeError("floor_plan_page must be a bool or None")
    decision = page_role if page_role is not None else (None if floor_plan_page is False
                                                         else page_role_decision(page, page_index))
    if floor_plan_page is False:
        scope = SCOPE_EXCLUDED
    elif floor_plan_page is True:
        scope = SCOPE_STRUCTURAL
    else:
        scope = dimension_page_scope(decision)
    role = {"classification": str(getattr(decision, "classification", "not_floor_plan" if floor_plan_page is False
                                          else "unproven")) if decision is not None or floor_plan_page is False
            else "unproven",
            "reason_code": str(getattr(decision, "reason_code", "caller_page_role")),
            "sheet_role": str(getattr(decision, "sheet_role", "")), "is_mixed_sheet":
            bool(getattr(decision, "is_mixed_sheet", False)), "dimension_scope": scope}
    if floor_plan_page is True and decision is None:
        role["classification"] = "floor_plan"

    def _abstain(reason):
        result = DimensionReferenceStageResult("ABSTAINED", [reason], {})
        result.page_role = role
        return result
    if scope == SCOPE_COMPANION:
        return _abstain(REASON_COMPANION_PAGE)
    if scope != SCOPE_STRUCTURAL:
        return _abstain(REASON_NOT_FLOOR_PLAN)
    usable, plan_box, excluded = plan_view_isolation(page, page_index, decision, SCOPE_STRUCTURAL)
    if not usable:
        return _abstain(REASON_MIXED_UNISOLATED)
    role["plan_viewport_isolated"] = plan_box is not None
    bundle = extract_dimension_evidence_bundle(page, page_num=page_index + 1)
    observations = isolate_observations(bundle.observations, plan_box, excluded)
    if companion_plans == "auto":
        try:
            companions = discover_companion_plans(page.parent, page_index, cache_key=source_sha256)
        except Exception:  # discovery is evidence only; its failure leaves this page's own figures
            companions = []
    else:
        companions = list(companion_plans or ())
    if raster_segments:
        strips = {**dict(strips), **raster_segment_strips(raster_segments, _bundle_scale(observations))}
    result = run_stage(observations=observations, bindings=bundle.bindings, segments=bundle.observed_geometry,
                       strips=strips, rings=rings, outer_polygon=outer_polygon, words=words,
                       source_sha256=source_sha256, page_index=page_index, companions=companions,
                       structural_linework=page_linework(page) if companions else (),
                       register_on_exterior_first=register_on_exterior_first)
    result.page_role = role
    return result


def draw_stage(canvas: Any, result: DimensionReferenceStageResult, *, extent: float = 4000.0) -> None:
    """CL06/CL19: each ring outlined in its own colour; reference lines on its edges in that colour; others grey."""
    import fitz

    colour_of_line = {}
    for ring in result.rings:
        colour = tuple(ring["colour_rgb"])
        pts = [fitz.Point(*e["start"]) for e in ring["edges"]]
        if len(pts) >= 3:
            canvas.draw_polyline(pts + [pts[0]], color=colour, width=0.8)
        for e in ring["edges"]:
            if e["reference_line_id"]:
                colour_of_line.setdefault(e["reference_line_id"], colour)
    for line in result.reference_lines:
        (px, py), (dx, dy) = line.point, line.direction
        colour = colour_of_line.get(line.line_id)
        if colour is None:
            colour = (0.55, 0.55, 0.55) if line.status == STATUS_FACE_BOUND else (0.8, 0.8, 0.8)
        dashes = None if line.status == STATUS_FACE_BOUND else "[3 3] 0"
        canvas.draw_line(fitz.Point(px - dx * extent, py - dy * extent), fitz.Point(px + dx * extent,
                         py + dy * extent), color=colour, width=0.5 if colour_of_line.get(line.line_id) else 0.3,
                         dashes=dashes)


# ---------------------------------------------------------------- CL19 animation frames ----------------------------------
# Ordered progress frames for the tracer's progress callback, after ``wall_room_topology_ready`` (.56). Each frame
# draws on top of the original page; the caller reports them in this order with these fractions.
ANIMATION_FRAMES: tuple[tuple[str, float], ...] = (
    ("dimension_figures", .560),               # accepted figures and the ones recovered from rail gaps
    ("dimension_reference_lines", .565),       # every reference line, projected
    ("dimension_reference_faces", .570),       # face-bound lines solid, unauthenticated ones dashed
    ("dimension_room_references", .575),       # each room in its colour, its referenced edges thick
    ("dimension_junctions_and_gaps", .580),    # authenticated junctions, doorway jambs, open gaps, pockets
)
_GREY, _LIGHT, _RED, _GREEN, _AMBER = (.55, .55, .55), (.8, .8, .8), (.85, .1, .1), (.05, .6, .2), (.95, .6, .05)


def _draw_figures(canvas, result):
    import fitz

    for f in result.figures:
        (ax, ay), (bx, by) = f["endpoints"]
        canvas.draw_line(fitz.Point(ax, ay), fitz.Point(bx, by),
                         color=_AMBER if f["recovered_from_rail_gap"] else (.1, .3, .9), width=0.9)


def _draw_lines(canvas, result, *, by_status: bool, extent: float = 4000.0, colours: Mapping[str, tuple] = ()):
    import fitz

    colours = dict(colours or {})
    for line in result.reference_lines:
        (px, py), (dx, dy) = line.point, line.direction
        bound = line.status == STATUS_FACE_BOUND
        colour = colours.get(line.line_id) or (_GREY if (bound or not by_status) else _LIGHT)
        canvas.draw_line(fitz.Point(px - dx * extent, py - dy * extent), fitz.Point(px + dx * extent, py + dy * extent),
                         color=colour, width=0.5 if line.line_id in colours else 0.3,
                         dashes=None if (bound or not by_status) else "[3 3] 0")


def _draw_rooms(canvas, result, *, extent: float = 4000.0):
    import fitz

    colour_of_line = {}
    for ring in result.rings:
        colour = tuple(ring["colour_rgb"])
        pts = [fitz.Point(*e["start"]) for e in ring["edges"]]
        if len(pts) >= 3:
            canvas.draw_polyline(pts + [pts[0]], color=colour, width=0.8)
        for e in ring["edges"]:
            if e["reference_line_id"]:
                colour_of_line.setdefault(e["reference_line_id"], colour)
                canvas.draw_line(fitz.Point(*e["start"]), fitz.Point(*e["end"]), color=colour, width=2.0)
    _draw_lines(canvas, result, by_status=True, extent=extent, colours=colour_of_line)


def _draw_junctions_and_gaps(canvas, result):
    import fitz

    for ring in result.rings:
        for j in ring.get("wall_junctions", ()):
            colour = {"JUNCTION_AUTHENTICATED": _GREEN, "DOORWAY_JAMB": _AMBER}.get(j["status"])
            if colour is not None:
                canvas.draw_circle(fitz.Point(*j["vertex"]), 1.6, color=colour, width=0.8)
        if ring.get("wall_width_pocket"):
            pts = [fitz.Point(*e["start"]) for e in ring["edges"]]
            canvas.draw_polyline(pts + [pts[0]], color=_RED, width=1.2)
    for g in result.boundary_gaps:
        canvas.draw_line(fitz.Point(*g["start"]), fitz.Point(*g["end"]), color=_RED, width=2.0)


def draw_stage_frame(canvas: Any, result: DimensionReferenceStageResult, frame: str, *,
                     extent: float = 4000.0) -> None:
    """Draw one named ``ANIMATION_FRAMES`` frame; each frame repeats what the earlier frames established."""
    names = [name for name, _ in ANIMATION_FRAMES]
    if frame not in names:
        raise ValueError(f"unknown frame {frame!r}")
    step = names.index(frame)
    _draw_figures(canvas, result)
    if step == 1:
        _draw_lines(canvas, result, by_status=False, extent=extent)
    elif step == 2:
        _draw_lines(canvas, result, by_status=True, extent=extent)
    elif step >= 3:
        _draw_rooms(canvas, result, extent=extent)
    if step >= 4:
        _draw_junctions_and_gaps(canvas, result)
