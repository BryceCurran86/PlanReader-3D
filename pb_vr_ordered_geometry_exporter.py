"""Generate complete 3D/VR SceneManifest + editable VR design copy from Ordered Geometry (Item #10).

Reads locked room polygons, exterior building envelope, authenticated wall-hosted
doors/windows/passages, floor finishes, flat & raked ceilings, concrete slab, and
pitched roof data directly from the Ordered Geometry engine (zero job-specific rules)
and produces BOTH:

1. ``review_scene.json`` — valid ``vr-editor`` ``SceneManifest`` (v1.0.0) with walls,
   room objects, and triangulated 3D ``sourceSurfaces`` (floors & ceilings) enabling
   verified VR teleportation.
2. ``editable_design_copy.json`` — valid ``planreader-local-vr-review`` (schema 1)
   full 3D walkable & editable house with:
   - Closed exterior wall ring (triggers ``connectedDraftShell`` for 3D concrete slab,
     pitched corrugated roof, eaves, fascia, gutters, and roof trusses)
   - Deduplicated internal partition walls
   - Physically punched 3D Doors (hinged, cavity slider, sliding, stacker, garage —
     with 3D jambs, architraves, leaves & hardware; ZERO doors covered over)
   - Physically punched 3D Windows (clear & frosted obscure glass, sill walls & lintels)
   - Physically punched 3D Open Passages
   - Exact room-polygon Ceilings (flat & raked profiles)
   - Room-by-room PBR Floor Finishes (vinyl, tiles, timber, concrete/epoxy, carpet)
"""
from __future__ import annotations

import json
import math
import re
from typing import Any, Mapping, Optional, Sequence

from shapely.geometry import LineString, Point, Polygon, box
from shapely.ops import unary_union

from pb_residential_wall_envelope import OUTDOOR_SPACE_RE

VR_ORDERED_EXPORTER_SCHEMA_VERSION = "1.0.0"

_OUTDOOR_UNENCLOSED_RE = re.compile(OUTDOOR_SPACE_RE.pattern + r"|\bDRIVEWAY\b", re.IGNORECASE)      # the take-off's own list


_BATHROOM_KINDS = ("shower", "toilet", "bath")
_WET_ROOM_NAME_RE = re.compile(r"\b(?:BATH|ENS|W\.?C|TOILET|PDR|POWDER|SHOWER|SHW|L'?D?DRY|LAUNDRY|LDY|WET)", re.IGNORECASE)


def _is_outdoor_unenclosed_room(display_name: str) -> bool:
    return bool(_OUTDOOR_UNENCLOSED_RE.search(str(display_name or "")))


def _outdoors(entry: Mapping[str, Any]) -> bool:
    return bool(entry.get("outside_the_walls")) or _is_outdoor_unenclosed_room(str(entry.get("display_name") or ""))


_FLOOR_HINT_MAP: dict[str, str] = {
    "vinyl": "vinyl",
    "tiles": "tile",
    "tile": "tile",
    "ceramic": "tile",
    "timber": "timber",
    "hardwood": "timber",
    "laminate": "timber",
    "carpet": "carpet",
    "concrete": "concrete",
    "epoxy": "concrete",
}


def _merge_intervals(intervals: Sequence[tuple[float, float]], *, tol: float = 0.02) -> list[tuple[float, float]]:
    if not intervals:
        return []
    ordered = sorted((min(a, b), max(a, b)) for a, b in intervals)
    merged: list[list[float]] = [[ordered[0][0], ordered[0][1]]]
    for a, b in ordered[1:]:
        if a <= merged[-1][1] + tol:
            merged[-1][1] = max(merged[-1][1], b)
        else:
            merged.append([a, b])
    return [(a, b) for a, b in merged]


def _subtract_intervals(length: float, cuts: Sequence[tuple[float, float]], *, min_seg: float = 0.04) -> list[tuple[float, float]]:
    if not cuts:
        return [(0.0, length)] if length >= min_seg else []
    merged = _merge_intervals([(max(0.0, a), min(length, b)) for a, b in cuts if b > a])
    kept: list[tuple[float, float]] = []
    cur = 0.0
    for a, b in merged:
        if a - cur >= min_seg:
            kept.append((cur, a))
        cur = max(cur, b)
    if length - cur >= min_seg:
        kept.append((cur, length))
    return kept


def _clean_simple_ring_m(
    poly_m: Polygon,
    *,
    ox: float,
    oy: float,
    simplify_tol_m: float = 0.06,
    min_edge_m: float = 0.08,
    max_vertices: int = 120,
) -> list[tuple[float, float]] | None:
    """Simplify and round a polygon exterior ring so it strictly passes vr-editor's outlineArea()."""
    if poly_m.is_empty:
        return None
    if not poly_m.is_valid:
        poly_m = poly_m.buffer(0)
    if poly_m.geom_type == "MultiPolygon":
        poly_m = max(poly_m.geoms, key=lambda g: g.area)
    if poly_m.is_empty or poly_m.geom_type != "Polygon" or poly_m.area < 0.05:
        return None

    for tol in (simplify_tol_m, simplify_tol_m * 1.8, simplify_tol_m * 3.0, 0.25):
        simp = poly_m.simplify(tol, preserve_topology=True)
        if simp.is_empty or simp.geom_type != "Polygon":
            continue
        raw = [(round(float(x) - ox, 3), round(float(y) - oy, 3)) for x, y in list(simp.exterior.coords)[:-1]]
        pts = _prune_ring_vertices(raw, min_edge_m=min_edge_m)
        if pts is None or len(pts) < 3 or len(pts) > max_vertices:
            continue
        if _ring_passes_vr_outline_area(pts):
            # Orient with positive signed area (matches starterHouse.ts -> exteriorSide="right" faces outward)
            twice = sum(pts[i][0] * pts[(i + 1) % len(pts)][1] - pts[i][1] * pts[(i + 1) % len(pts)][0] for i in range(len(pts)))
            if twice < 0:
                pts = list(reversed(pts))
            return pts
    return None


def _without_slopes_over_jogs(ring: list[tuple[float, float]], poly_m: Polygon, *, ox: float, oy: float, most_m: float = 0.20) -> list[tuple[float, float]]:
    """A small jog left out of the outline must not tilt the wall: it runs straight, where most of it is drawn. One drawn on an angle stays so."""
    drawn = [(float(x) - ox, float(y) - oy) for x, y in poly_m.exterior.coords]
    pts, inside = [list(q) for q in ring], Polygon(ring).buffer(0)
    for _ in range(4):
        moved = False
        for i in range(len(pts)):
            a, b = pts[i], pts[(i + 1) % len(pts)]
            k = 0 if abs(b[0] - a[0]) < abs(b[1] - a[1]) else 1
            off, long = abs(a[k] - b[k]), abs(a[1 - k] - b[1 - k])
            if not 0.0005 < off <= most_m or off > 0.09 * long:
                continue
            lo, hi = sorted((a[1 - k], b[1 - k]))
            along: dict[float, float] = {}
            for c, d in zip(drawn, drawn[1:]):
                if abs(c[k] - d[k]) < 0.002 and min(abs(c[k] - a[k]), abs(c[k] - b[k])) <= most_m:
                    share = min(hi, max(c[1 - k], d[1 - k])) - max(lo, min(c[1 - k], d[1 - k]))
                    if share > 0.0:
                        along[round(c[k], 3)] = along.get(round(c[k], 3), 0.0) + share
            if sum(along.values()) < 0.8 * long:
                continue
            # of two runs much the same length the inner one is the wall: a ledge or a slab's edge is drawn outside it, never inside
            much = [level for level, run in along.items() if run >= 0.6 * max(along.values())]
            middle = (lo + hi) / 2.0
            probe = [0.0, 0.0]
            probe[1 - k], probe[k] = middle, max(a[k], b[k]) + 0.25
            a[k] = b[k] = (max if inside.contains(Point(*probe)) else min)(much)
            moved = True
        if not moved:
            break
    out = [(round(x, 3), round(y, 3)) for x, y in pts]
    was, now = Polygon(ring), Polygon(out)
    return out if now.is_valid and abs(now.area - was.area) <= 0.03 * was.area and _ring_passes_vr_outline_area(out) else ring


def _closest_simple_ring_m(poly_m: Polygon, *, ox: float, oy: float) -> list[tuple[float, float]] | None:
    """The outline the VR editor takes that keeps closest to the room: one straightened further leaves a gap along the walls, with no cornice there."""
    from shapely.affinity import translate

    room = translate(poly_m.buffer(0), -ox, -oy)
    best, off = None, math.inf
    for tol, edge in ((0.004, 0.056), (0.01, 0.056), (0.02, 0.056), (0.05, 0.07)):
        ring = _clean_simple_ring_m(poly_m, ox=ox, oy=oy, simplify_tol_m=tol, min_edge_m=edge)
        if ring and (miss := Polygon(ring).buffer(0).symmetric_difference(room).area) < off - 1e-4:
            best, off = ring, miss
    return best


def _prune_ring_vertices(raw: Sequence[tuple[float, float]], *, min_edge_m: float = 0.08) -> list[tuple[float, float]] | None:
    pts = list(raw)
    for _ in range(12):
        changed = False
        # Remove consecutive duplicates / ultra-short edges
        dedup: list[tuple[float, float]] = []
        for p in pts:
            if not dedup or math.hypot(p[0] - dedup[-1][0], p[1] - dedup[-1][1]) >= min_edge_m:
                dedup.append(p)
            else:
                changed = True
        while len(dedup) >= 3 and math.hypot(dedup[0][0] - dedup[-1][0], dedup[0][1] - dedup[-1][1]) < min_edge_m:
            dedup.pop()
            changed = True
        pts = dedup
        if len(pts) < 3:
            return None
        # Remove collinear & near-collinear / spike reversals
        kept: list[tuple[float, float]] = []
        n = len(pts)
        for i in range(n):
            a = pts[(i - 1) % n]
            b = pts[i]
            c = pts[(i + 1) % n]
            v1x, v1y = b[0] - a[0], b[1] - a[1]
            v2x, v2y = c[0] - b[0], c[1] - b[1]
            l1, l2 = math.hypot(v1x, v1y), math.hypot(v2x, v2y)
            if l1 < 1e-6 or l2 < 1e-6:
                changed = True
                continue
            cross = abs(v1x * v2y - v1y * v2x) / (l1 * l2)
            dot = (v1x * v2x + v1y * v2y) / (l1 * l2)
            # Drop collinear continuation (dot > 0.999) OR collinear reversal / narrow spike (dot < -0.98)
            if cross < 0.015 and (dot > 0.99 or dot < -0.95):
                changed = True
                continue
            kept.append(b)
        pts = kept
        if len(pts) < 3:
            return None
        if not changed:
            break
    return pts if len(pts) >= 3 else None


def _seg_cross(a: tuple[float, float], b: tuple[float, float], c: tuple[float, float]) -> float:
    return (b[0] - a[0]) * (c[1] - a[1]) - (b[1] - a[1]) * (c[0] - a[0])


def _pt_on_seg(a: tuple[float, float], b: tuple[float, float], p: tuple[float, float], eps: float = 1e-6) -> bool:
    return (
        abs(_seg_cross(a, b, p)) <= eps
        and min(a[0], b[0]) - eps <= p[0] <= max(a[0], b[0]) + eps
        and min(a[1], b[1]) - eps <= p[1] <= max(a[1], b[1]) + eps
    )


def _segs_intersect(
    a: tuple[float, float], b: tuple[float, float], c: tuple[float, float], d: tuple[float, float], eps: float = 1e-6
) -> bool:
    s = _seg_cross(a, b, c)
    t = _seg_cross(a, b, d)
    u = _seg_cross(c, d, a)
    v = _seg_cross(c, d, b)
    if ((s > eps and t < -eps) or (s < -eps and t > eps)) and ((u > eps and v < -eps) or (u < -eps and v > eps)):
        return True
    return _pt_on_seg(a, b, c, eps) or _pt_on_seg(a, b, d, eps) or _pt_on_seg(c, d, a, eps) or _pt_on_seg(c, d, b, eps)


def _ring_passes_vr_outline_area(pts: Sequence[tuple[float, float]]) -> bool:
    """Mirror vr-editor's localOutline.ts outlineArea() validation exactly."""
    n = len(pts)
    if n < 3 or n > 128:
        return False
    eps = 1e-6
    twice = 0.0
    for i in range(n):
        a = pts[i]
        b = pts[(i + 1) % n]
        c = pts[(i + 2) % n]
        l = math.hypot(b[0] - a[0], b[1] - a[1])
        if l < 0.055 or l > 200.0:
            return False
        if abs(_seg_cross(a, b, c)) <= eps and ((a[0] - b[0]) * (c[0] - b[0]) + (a[1] - b[1]) * (c[1] - b[1])) > eps:
            return False
        twice += a[0] * b[1] - a[1] * b[0]
        for j in range(i + 2, n):
            if i == 0 and j == n - 1:
                continue
            if _segs_intersect(a, b, pts[j], pts[(j + 1) % n], eps=eps):
                return False
    area = abs(twice) / 2.0
    return math.isfinite(area) and area >= 0.01


def _ear_clip_triangulate(pts: Sequence[tuple[float, float]]) -> list[tuple[tuple[float, float], tuple[float, float], tuple[float, float]]]:
    """Deterministic ear-clipping triangulation for any simple 2D polygon (convex or concave)."""
    if len(pts) < 3:
        return []
    ring = list(pts)
    twice = sum(ring[i][0] * ring[(i + 1) % len(ring)][1] - ring[i][1] * ring[(i + 1) % len(ring)][0] for i in range(len(ring)))
    if twice < 0:
        ring.reverse()

    def _pt_in_tri(p: tuple[float, float], a: tuple[float, float], b: tuple[float, float], c: tuple[float, float]) -> bool:
        c1 = _seg_cross(a, b, p)
        c2 = _seg_cross(b, c, p)
        c3 = _seg_cross(c, a, p)
        return c1 >= -1e-9 and c2 >= -1e-9 and c3 >= -1e-9

    tris: list[tuple[tuple[float, float], tuple[float, float], tuple[float, float]]] = []
    guard = 0
    while len(ring) > 3 and guard < len(pts) * len(pts) + 10:
        guard += 1
        clipped = False
        n = len(ring)
        for i in range(n):
            a = ring[(i - 1) % n]
            b = ring[i]
            c = ring[(i + 1) % n]
            area2 = _seg_cross(a, b, c)
            if area2 <= 1e-7:
                continue
            contains_other = False
            for j in range(n):
                if j in ((i - 1) % n, i, (i + 1) % n):
                    continue
                if _pt_in_tri(ring[j], a, b, c):
                    contains_other = True
                    break
            if not contains_other:
                tris.append((a, b, c))
                ring.pop(i)
                clipped = True
                break
        if not clipped:
            break
    if len(ring) == 3:
        if abs(_seg_cross(ring[0], ring[1], ring[2])) > 1e-6:
            tris.append((ring[0], ring[1], ring[2]))
    return [t for t in tris if abs(_seg_cross(t[0], t[1], t[2])) * 0.5 > 1e-5]


OUTER_WALL_INSET_M = 0.07              # from the traced outside face to the middle of the wall
TRACED_WALL_MIN_SHARE = 0.97
LIGHT_WALL_BELOW_MM = 160.0


def _traced_outer_wall_m(page_result: Mapping[str, Any], room_entries: Sequence[Mapping[str, Any]], scale_m: float) -> Polygon | None:
    """The middle of the outer wall traced on the plan, when it holds the rooms; None leaves the outline to be made from the rooms."""
    ring = (page_result.get("exterior_wall_envelope") or {}).get("outer_ring_pdf_pts") or ()
    if len(ring) < 4:
        return None
    outer = Polygon([(float(x) * scale_m, float(y) * scale_m) for x, y in ring]).buffer(0)
    inside = outer.buffer(-OUTER_WALL_INSET_M, join_style=2)
    indoor = [e["poly_m"] for e in room_entries
              if e["role"] != "unclassified_enclosed_region" and not _is_outdoor_unenclosed_room(e.get("display_name", ""))]
    total = sum(p.area for p in indoor)
    if inside.geom_type != "Polygon" or not total or sum(p.intersection(outer).area for p in indoor) < TRACED_WALL_MIN_SHARE * total:
        return None
    return Polygon(inside.exterior.coords)


ROOF_OVER_CEILING_M = 0.2
HIGH_WALL_M = 0.2
BESIDE_A_CEILING_M = 0.2


def _raked_height(ceiling: Mapping[str, Any], point: Sequence[float]) -> float:
    """How high a raked ceiling is over a point of the plan."""
    profile = ceiling["profile"]
    k = 1 if profile["axis"] == "z" else 0
    lo, hi = sorted((float(ceiling["start"][k]), float(ceiling["end"][k])))
    t = max(0.0, min(1.0, (float(point[k]) - lo) / (hi - lo)))
    return float(ceiling["heightM"]) + float(profile["riseM"]) * (t if profile.get("highSide", "max") == "max" else 1.0 - t)


def _walls_up_to_raked_ceilings(walls: Sequence[Mapping[str, Any]], ceilings: Sequence[Mapping[str, Any]]) -> list[dict[str, Any]]:
    """Walls beside a raked ceiling rise with it. One that runs on past the room is cut where the room ends, never through an opening."""
    raked = [x for x in ceilings if (x.get("profile") or {}).get("kind") == "raked" and len(x.get("polygon") or ()) >= 3]
    out: list[dict[str, Any]] = []
    for wall in walls:
        (ax, ay), (bx, by) = wall["start"], wall["end"]
        length = math.hypot(bx - ax, by - ay)
        if not raked or length < 0.05:
            out.append(dict(wall))
            continue
        at = lambda d: [round(ax + (bx - ax) * d / length, 3), round(ay + (by - ay) * d / length, 3)]
        beside: list[tuple[float, float, Mapping[str, Any]]] = []
        for ceiling in raked:
            met = LineString([(ax, ay), (bx, by)]).intersection(Polygon(ceiling["polygon"]).buffer(BESIDE_A_CEILING_M, join_style=2))
            for g in getattr(met, "geoms", [met]):
                if g.geom_type != "LineString" or g.length < min(3 * BESIDE_A_CEILING_M, 0.9 * length):
                    continue
                d0, d1 = sorted(math.hypot(p[0] - ax, p[1] - ay) for p in (g.coords[0], g.coords[-1]))
                beside.append((0.0 if d0 < BESIDE_A_CEILING_M else d0 + 0.1, length if d1 > length - BESIDE_A_CEILING_M else d1 - 0.1, ceiling))
        cuts = []
        for d in sorted({round(v, 3) for b in beside for v in b[:2]}):
            for o in wall.get("openings") or ():                # move a cut off any opening it falls in
                lo, hi = float(o["offsetM"]) - 0.05, float(o["offsetM"]) + float(o["widthM"]) + 0.05
                if lo < d < hi:
                    d = lo if d - lo < hi - d else hi
            if 0.1 < d < length - 0.1 and all(abs(d - e) > 0.1 for e in cuts):
                cuts.append(round(d, 3))
        cuts = [e for e in sorted(cuts) if not any(float(o["offsetM"]) < e < float(o["offsetM"]) + float(o["widthM"]) for o in wall.get("openings") or ())]
        ends = [0.0, *cuts, length]
        for n, (d0, d1) in enumerate(zip(ends, ends[1:])):
            piece = dict(wall, start=at(d0) if n else list(wall["start"]), end=at(d1) if d1 < length else list(wall["end"]))
            if n:
                piece["proposalId"] = f"{wall['proposalId']}-r{n}"
            piece["openings"] = [dict(o, offsetM=round(float(o["offsetM"]) - d0, 4)) for o in wall.get("openings") or ()
                                 if d0 <= float(o["offsetM"]) + float(o["widthM"]) / 2.0 < d1 or (d1 == length and float(o["offsetM"]) >= d0)]
            over = [x for lo, hi, x in beside if lo <= (d0 + d1) / 2.0 <= hi]
            if over:
                a, b = (round(max(float(wall["heightM"]), *(_raked_height(x, at(d)) for x in over)), 3) for d in (d0, d1))
                piece["heightM"] = a
                if abs(a - b) > 1e-3:
                    piece["endHeightM"] = b
            out.append(piece)
    return out


_NO_FINISH_PRINTED = (("concrete", re.compile(r"GARAGE|CARPORT", re.I)), ("tile", re.compile(r"\b(?:WC|ENS|ENSUITE|BATH|L'?DRY|LAUNDRY|PDR|POWDER|TOILET)\b", re.I)),
                      ("open plan", re.compile(r"HALL|ENTRY|PASSAGE|CORRIDOR|LINEN|CUPBOARD|STORE|PANTRY|BROOM", re.I)))


def _finish_shown(entry: Mapping[str, Any], open_plan_finish: Optional[str]) -> Optional[str]:
    """What the model shows on a floor whose finish the plan does not print. For looks only: the take-off still says it is not printed."""
    for finish, pattern in _NO_FINISH_PRINTED:
        if pattern.search(str(entry.get("display_name") or "")):
            return open_plan_finish if finish == "open plan" else finish
    return open_plan_finish


def _split_roof(ceilings: Sequence[Mapping[str, Any]], ext_ring: Sequence[Sequence[float]], pitches: Sequence[float], plate_m: float) -> Optional[dict[str, Any]]:
    """Two single slopes meeting at a high wall: the roof of a plan that prints two pitches and arrows its sloping ceilings one way.

    One slope follows the ceilings up from the low outside wall to where they top out; the other printed pitch falls away behind it.
    The editor draws a single slope rising down or across the plan only, so ceilings falling the other way keep the plain roof."""
    sloping = [x for x in ceilings if (x.get("profile") or {}).get("kind") == "raked" and x.get("polygon")]
    sides = {(x["profile"]["axis"], x["profile"]["highSide"]) for x in sloping}
    if len(sides) != 1 or len(ext_ring) < 3 or len(set(pitches)) != 2:
        return None
    axis, high_side = sides.pop()
    if high_side != "max":
        return None
    k = 1 if axis == "z" else 0
    lead = max(sloping, key=lambda x: x["profile"]["riseM"])
    reach = [p[k] for p in lead["polygon"]]
    slope = math.degrees(math.atan2(lead["profile"]["riseM"], max(reach) - min(reach)))
    near = min(pitches, key=lambda p: abs(p - slope))
    if abs(near - slope) > 1.0:
        return None
    far = next(p for p in pitches if p != near)
    lo, hi = [min(p[i] for p in ext_ring) for i in (0, 1)], [max(p[i] for p in ext_ring) for i in (0, 1)]
    high, across = round(max(reach) + HIGH_WALL_M, 3), 1 - k                    # the upper roof runs over the high wall
    front, back = high - lo[k], hi[k] - high
    if not 1.0 < back <= front or min(near, far) < 5.0 or max(near, far) > 60.0:
        return None

    def section(n: int, kind: str, start: float, run: float, pitch: float) -> dict[str, Any]:
        at, size = [0.0, 0.0], [0.0, 0.0]
        at[k], at[across], size[k], size[across] = start, lo[across], run, hi[across] - lo[across]
        return {"id": f"roof@north~{n}", "levelId": "level-1", "kind": kind, "x": round(at[0], 3), "z": round(at[1], 3), "y": round(plate_m + ROOF_OVER_CEILING_M, 3),
                "width": round(size[0], 3), "depth": round(size[1], 3), "pitch": round(pitch, 2), "ridge": "x" if k else "z"}

    # the far slope is the back half of a gable whose front half lies hidden under the near slope
    eave = plate_m + ROOF_OVER_CEILING_M

    def upstand(a: Sequence[float], b: Sequence[float]) -> list[list[float]]:
        """The wall between the top plate and the roof over one straight run, as triangles."""
        under_near = (a[k] + b[k]) / 2.0 < high
        (al, ah), (bl, bh) = (((p[0], plate_m, p[1]), (p[0], eave + ((p[k] - lo[k]) * math.tan(math.radians(near)) if under_near
                                else (hi[k] - p[k]) * math.tan(math.radians(far))), p[1])) for p in (a, b))
        return [[round(v, 3) for v in q] for q in (al, bl, bh, al, bh, ah)]

    fills = []
    for a, b in zip(ext_ring, [*ext_ring[1:], ext_ring[0]]):
        t = (high - a[k]) / (b[k] - a[k]) if abs(b[k] - a[k]) > 1e-6 else -1.0
        middle = [a[i] + t * (b[i] - a[i]) for i in (0, 1)]
        for p, q in (((a, middle), (middle, b)) if 0.0 < t < 1.0 else ((a, b),)):
            if math.dist(p, q) > 0.05:
                fills.append({"id": f"gable@north~{len(fills) + 1}", "vertices": upstand(p, q)})
    return {"sections": [section(1, "skillion", lo[k], front, near), section(2, "gable", high - back, 2 * back, far)], "gables": fills[:64]}


ROOF_TRIM = {"overhangM": 0.3, "fasciaM": 0.17, "gutterWidthM": 0.13, "gutterDepthM": 0.14, "materials": {}}


_UPHILL = {"top": (0.0, 1.0), "bottom": (0.0, -1.0), "left": (1.0, 0.0), "right": (-1.0, 0.0)}


def _wall_top(wall: Mapping[str, Any], at: Sequence[float]) -> float:
    (ax, ay), (bx, by) = wall["start"], wall["end"]
    length2 = (bx - ax) ** 2 + (by - ay) ** 2
    t = max(0.0, min(1.0, ((at[0] - ax) * (bx - ax) + (at[1] - ay) * (by - ay)) / length2)) if length2 else 0.0
    return float(wall["heightM"]) + t * (float(wall.get("endHeightM") or wall["heightM"]) - float(wall["heightM"]))


def _slopes_without_slivers(shapes: Sequence[Polygon]) -> list[Polygon]:
    """The same slopes with every strip under 200 mm wide (a fascia line, a gutter line) given to the slope it lies along."""
    bodies, strips = [], []
    for s in shapes:
        wide = s.buffer(-0.1, join_style=2).buffer(0.1, join_style=2).intersection(s)
        body = max(getattr(wide, "geoms", [wide]), key=lambda g: g.area)
        if body.geom_type != "Polygon" or body.area < 0.6 * s.area:
            body = s
        bodies.append(body)
        left = s.difference(body)
        strips += [g for g in getattr(left, "geoms", [left]) if g.geom_type == "Polygon" and g.area > 1e-4]
    for strip in sorted(strips, key=lambda g: -g.area):
        touch = [(b.boundary.intersection(strip.buffer(0.005)).length, i) for i, b in enumerate(bodies)]
        if max(touch)[0] > 0.02:
            i = max(touch)[1]
            joined = bodies[i].union(strip).buffer(0.004, join_style=2).buffer(-0.004, join_style=2)
            if joined.geom_type == "Polygon":
                bodies[i] = Polygon(joined.exterior)
    return bodies


def _slopes_meeting_exactly(shapes: Sequence[Polygon]) -> list[Polygon]:
    """The same slopes with corners that should be one corner made one, to the millimetre, and kept on every edge that runs through them."""
    corners: list[tuple[float, float]] = []

    def corner(p: Sequence[float]) -> tuple[float, float]:
        near = min(corners, key=lambda q: math.dist(p, q), default=None)
        if near is None or math.dist(p, near) > 0.07:
            near = (round(p[0], 3), round(p[1], 3))
            corners.append(near)
        return near

    rings = [[corner(p) for p in s.exterior.coords[:-1]] for s in shapes]
    out = []
    for shape, ring in zip(shapes, rings):
        full: list[tuple[float, float]] = []
        for a, b in zip(ring, ring[1:] + ring[:1]):
            if a == b:
                continue
            line = LineString([a, b])
            on = sorted((line.project(Point(q)), q) for q in corners if q not in (a, b) and line.distance(Point(q)) < 0.04)
            full += [a, *(q for d, q in on if 0.02 < d < line.length - 0.02)]
        new = Polygon(full) if len(full) >= 3 else shape
        out.append(new if new.is_valid and abs(new.area - shape.area) < 0.03 * shape.area + 0.05 else shape)
    return out


class _PlannedRoof:
    """The slopes read off the roof plan, stood on the outside walls: each rises from the plate over the wall it falls to."""

    def __init__(self, reading: Mapping[str, Any], ext_ring: Sequence[Sequence[float]], plate_m: float, ox: float, oy: float) -> None:
        house = Polygon(ext_ring).buffer(0)
        self.house, self.plate, self.slopes = house, plate_m, []
        lapped = any(x.get("laps_under_m") for x in reading["slopes"])
        shapes = [Polygon([(x - ox, y - oy) for x, y in f["outline_m"]]).buffer(0) for f in reading["slopes"]]
        for f, shape in zip(reading["slopes"], shapes):
            up, climb = _UPHILL[f["falls_to"]], math.tan(math.radians(float(f["pitch_deg"])))
            under = shape.intersection(house)
            if under.is_empty:
                under = shape
            run = lambda p, up=up: p[0] * up[0] + p[1] * up[1]
            parts = [g for g in getattr(under, "geoms", [under]) if g.geom_type == "Polygon"]
            foot = min(run(p) for g in parts for p in g.exterior.coords)
            lap = float(f.get("laps_under_m") or 0.0)
            if lap:
                above = unary_union([o for o, g in zip(shapes, reading["slopes"]) if not g.get("laps_under_m")])
                ring = list(shape.exterior.coords)
                sweep = [Polygon([a, b, (b[0] + up[0] * lap, b[1] + up[1] * lap), (a[0] + up[0] * lap, a[1] + up[1] * lap)]).buffer(0) for a, b in zip(ring, ring[1:])]
                grown = unary_union([shape, *sweep]).intersection(unary_union([shape, above]).buffer(0.12, join_style=2)).buffer(-0.03, join_style=2).buffer(0.03, join_style=2)
                shape = max((g for g in getattr(grown, "geoms", [grown]) if g.geom_type == "Polygon"), key=lambda g: g.area)
            self.slopes.append({"shape": Polygon(shape.exterior.coords).simplify(0.02), "up": up, "climb": climb, "pitch": float(f["pitch_deg"]), "foot": foot,
                                "layer": 0 if lap or not lapped else 1})

        self._level_hips()

    def _level_hips(self) -> None:
        """Two slopes are at one height all along the hip or valley between them, so on a hipped roof one slope fixes the
        next, steps between a raised part and a lower one included. The whole then sits where no slope is below the top of its own wall."""
        slopes = self.slopes
        if len(slopes) < 3:
            return
        meets = []
        shapes = _slopes_meeting_exactly(_slopes_without_slivers([x["shape"] for x in slopes]))
        for i, a in enumerate(shapes):
            for j in range(i):
                shared = a.boundary.intersection(shapes[j].boundary)
                for g in getattr(shared, "geoms", [shared]):
                    if g.geom_type == "LineString" and not g.is_empty:
                        (x0, y0), (x1, y1) = g.coords[0], g.coords[-1]
                        if min(abs(x1 - x0), abs(y1 - y0)) > 0.2:
                            meets.append((g.length, i, j, ((x0 + x1) / 2.0, (y0 + y1) / 2.0)))
        if not meets:
            return
        for x, shape in zip(slopes, shapes):
            x["shape"] = shape
        climbed = lambda i, p: (p[0] * slopes[i]["up"][0] + p[1] * slopes[i]["up"][1]) * slopes[i]["climb"]
        group, down = {i: i for i in range(len(slopes))}, dict.fromkeys(range(len(slopes)), 0.0)     # how far each plane is let down
        for _length, i, j, p in sorted(meets, reverse=True):
            if group[i] != group[j]:
                lower, old = (climbed(j, p) - down[j]) - (climbed(i, p) - down[i]), group[j]
                for n in [n for n in group if group[n] == old]:
                    group[n], down[n] = group[i], down[n] + lower
        outside = unary_union([s.buffer(0.02, join_style=2) for s in shapes]).buffer(-0.02, join_style=2).boundary.buffer(0.1)
        for g in set(group.values()):
            members, over = [n for n in group if group[n] == g], []
            for i in members:
                (ux, uy), ring = slopes[i]["up"], shapes[i].exterior.coords
                low = min(q[0] * ux + q[1] * uy for q in ring)
                foot = [LineString([a, b]) for a, b in zip(ring, ring[1:]) if abs(a[0] * ux + a[1] * uy - low) < 0.03 and abs(b[0] * ux + b[1] * uy - low) < 0.03]
                if sum(f.intersection(outside).length for f in foot) > 1.0 and 0.0 <= slopes[i]["foot"] - low <= 1.2:      # a gutter, out past its own wall
                    over.append(slopes[i]["foot"] * slopes[i]["climb"] - down[i])
            if over:
                for i in members:
                    slopes[i]["foot"] = (down[i] + min(over)) / slopes[i]["climb"]

    def height(self, slope: Mapping[str, Any], at: Sequence[float]) -> float:
        return self.plate + ROOF_OVER_CEILING_M + (at[0] * slope["up"][0] + at[1] * slope["up"][1] - slope["foot"]) * slope["climb"]

    def over(self, at: Sequence[float], layer: Optional[int] = None) -> Optional[Mapping[str, Any]]:
        here = [x for x in self.slopes if (layer is None or x["layer"] == layer) and x["shape"].buffer(0.12).contains(Point(at))]
        return max(here, key=lambda x: (x["layer"], x["shape"].contains(Point(at)), -self.height(x, at))) if here else None

    def hang(self, ceilings: Sequence[dict[str, Any]]) -> None:
        """A sloping ceiling follows the roof it hangs under."""
        for item in ceilings:
            profile = item.get("profile") or {}
            slope = self.over(Polygon(item["polygon"]).representative_point().coords[0]) if profile.get("kind") == "raked" else None
            if slope is None:
                continue
            k = 1 if slope["up"][1] else 0
            if profile["axis"] != "xz"[k] or profile["highSide"] != ("max" if slope["up"][k] > 0 else "min") or abs(
                    math.degrees(math.atan2(profile["riseM"], abs(item["end"][k] - item["start"][k]))) - slope["pitch"]) > 1.0:
                continue
            low = item["start"] if slope["up"][k] > 0 else item["end"]
            item["heightM"] = round(max(self.plate, self.height(slope, low) - ROOF_OVER_CEILING_M), 3)

    def sections(self) -> list[dict[str, Any]]:
        out = []
        for n, x in enumerate(self.slopes[:32]):
            x0, z0, x1, z1 = x["shape"].bounds
            low = (x0 if x["up"][0] >= 0 else x1, z0 if x["up"][1] >= 0 else z1)
            out.append({"id": f"roof@north~{n + 1}", "levelId": "level-1", "kind": "skillion", "x": round(x0, 3), "z": round(z0, 3), "y": round(self.height(x, low), 3),
                        "width": round(x1 - x0, 3), "depth": round(z1 - z0, 3), "pitch": round(x["pitch"], 2), "ridge": "x" if x["up"][1] else "z",
                        "high": "max" if sum(x["up"]) > 0 else "min", "layer": x["layer"],
                        "outline": [[round(px - x0, 3), round(pz - z0, 3)] for px, pz in x["shape"].exterior.coords[:-1]]})
        return out


def _eaves_over_walls(sections: list[dict[str, Any]], walls: Sequence[Mapping[str, Any]]) -> list[dict[str, Any]]:
    """Note the outer wall each roof edge hangs past, and by how much, so that edge goes with the wall when it is moved in the editor."""
    outer = [w for w in walls if (w.get("assembly") or {}).get("sourceRole") == "exterior" and math.dist(w["start"], w["end"]) > 0.3]
    for s in sections:
        ring = [(x + s["x"], z + s["z"]) for x, z in s["outline"]]
        turn = 1.0 if sum(a[0] * b[1] - b[0] * a[1] for a, b in zip(ring, ring[1:] + ring[:1])) > 0 else -1.0
        follows: list[list[Any]] = []
        for i, (a, b) in enumerate(zip(ring, ring[1:] + ring[:1])):
            run = math.dist(a, b)
            if run < 0.05:
                continue
            ux, uz = (b[0] - a[0]) / run, (b[1] - a[1]) / run
            nx, nz = uz * turn, -ux * turn                            # outwards
            best: Optional[tuple[float, str]] = None
            for w in outer:
                p, q = w["start"], w["end"]
                if abs((q[0] - p[0]) * uz - (q[1] - p[1]) * ux) / math.dist(p, q) > 0.02:
                    continue
                past = (a[0] - p[0]) * nx + (a[1] - p[1]) * nz
                along = sorted((v[0] - a[0]) * ux + (v[1] - a[1]) * uz for v in (p, q))
                shared = min(run, along[1]) - max(0.0, along[0])
                if -0.2 < past < 1.2 and shared > 0.3 * min(run, along[1] - along[0]) and (best is None or past < best[0]):
                    best = (past, w["proposalId"])
            if best:
                follows.append([i, best[1], round(best[0], 4)])
        if follows:
            s["follows"] = follows
    return sections


def _planned_roof(reading: Optional[Mapping[str, Any]], ext_ring: Sequence[Sequence[float]], plate_m: float, ox: float, oy: float) -> Optional[_PlannedRoof]:
    slopes = (reading or {}).get("slopes") or ()
    if not reading or not reading.get("laid_over_floor_plan") or len(ext_ring) < 3 or not 1 <= len(slopes) <= 32:
        return None
    if any(f.get("falls_to") not in _UPHILL or not 0.5 <= float(f["pitch_deg"]) <= 60.0 for f in slopes):
        return None
    return _PlannedRoof(reading, ext_ring, plate_m, ox, oy)


def _outdoor_floors_and_posts(covered: Sequence[Mapping[str, Any]], roof: _PlannedRoof, walls: Sequence[Mapping[str, Any]], *, ox: float, oy: float,
                              slab_mm: int) -> tuple[list[dict[str, Any]], list[dict[str, Any]], list[dict[str, Any]]]:
    """The floor of every patio and porch, a post up to the roof at each of its corners that no wall holds up, and the beams between them."""
    posts: list[dict[str, Any]] = []
    beams: list[dict[str, Any]] = []
    floors: list[dict[str, Any]] = []
    lines = [LineString([w["start"], w["end"]]) for w in walls if math.dist(w["start"], w["end"]) > 0.05]
    for entry in covered:
        shape = Polygon([(x - ox, y - oy) for x, y in entry["outline_m"]]).buffer(0)
        finish = next((v for k, v in (("TILE", "tile"), ("TIMBER", "timber"), ("DECK", "timber"), ("EXPOSED", "exposed")) if str(entry.get("floor") or "").startswith(k)), "broom")
        for x0, z0, x1, z1 in _rectangles_over(shape, 1.0):
            floors.append({"id": f"design-outdoor-slab-{len(floors) + 1}", "kind": "alfresco", "levelId": "level-1", "x": round(x0, 3), "z": round(z0, 3), "widthM": round(x1 - x0, 3),
                           "depthM": round(z1 - z0, 3), "topM": -0.02, "thicknessMm": slab_mm,
                           "finish": finish})
        inner = shape.buffer(-0.07, join_style=2)
        if inner.geom_type != "Polygon" or inner.is_empty:
            continue
        ring = list(inner.simplify(0.05).exterior.coords)
        for a, b in zip(ring, ring[1:]):
            slopes = roof.over(a), roof.over(b)
            if None in slopes or math.dist(a, b) < 0.5 or slopes[0] is not slopes[1] or any(line.distance(Point((a[0] + b[0]) / 2, (a[1] + b[1]) / 2)) < 0.3 for line in lines):
                continue
            reach = 0.14 / math.dist(a, b)                       # run on to bear over the wall or post at each end
            ends = [(p[0] + (p[0] - q[0]) * reach, p[1] + (p[1] - q[1]) * reach) for p, q in ((a, b), (b, a))]
            beams.append({"id": f"beam-{len(beams) + 1}", "levelId": "level-1", "widthM": 0.07, "depthM": 0.2,
                          **{k: [round(p[0], 3), round(roof.height(slopes[0], p) - 0.29, 3), round(p[1], 3)] for k, p in zip(("from", "to"), ends)}})
        for at in ring[:-1]:
            slope = roof.over(at)
            if slope is None or any(line.distance(Point(at)) < 0.35 for line in lines) or any(math.dist(at, (p["x"], p["z"])) < 0.5 for p in posts):
                continue
            posts.append({"id": f"post-{len(posts) + 1}", "levelId": "level-1", "x": round(at[0], 3), "z": round(at[1], 3), "widthM": 0.135,
                          "heightM": round(roof.height(slope, at) - 0.38, 3)})
    return posts[:64], floors, beams[:64]


def _put_in_high_windows(walls: Sequence[dict[str, Any]], windows: Sequence[Mapping[str, Any]], *, scale_m: float, ox: float, oy: float) -> int:
    """The windows a plan notes above an opening, set in the high wall they stand on. One that does not fit under its top is left to review."""
    placed = 0
    for x in windows:
        line, head = x.get("wall_line_pdf_pts"), x.get("head_height_mm")
        if not line or not head:
            continue
        a, b = ((p[0] * scale_m - ox, p[1] * scale_m - oy) for p in line)
        width, height = float(x["width_mm"]) / 1000.0, float(x["height_mm"]) / 1000.0
        middle, best = ((a[0] + b[0]) / 2, (a[1] + b[1]) / 2), None
        for wall in walls:
            s0, e0 = wall["start"], wall["end"]
            length = math.dist(s0, e0)
            if length < width + 0.04:
                continue
            ux, uz = (e0[0] - s0[0]) / length, (e0[1] - s0[1]) / length
            if abs(ux * (b[1] - a[1]) - uz * (b[0] - a[0])) > 0.05 * width:
                continue
            along = (middle[0] - s0[0]) * ux + (middle[1] - s0[1]) * uz
            off = abs(-(middle[0] - s0[0]) * uz + (middle[1] - s0[1]) * ux)
            start = min(max(along - width / 2, 0.02), length - width - 0.02)
            if off > 0.4 or abs(start - (along - width / 2)) > 0.3:
                continue
            ends = [(s0[0] + ux * d, s0[1] + uz * d) for d in (start, start + width)]
            if min(_wall_top(wall, p) for p in ends) < head / 1000.0 + 0.02:
                continue
            if any(start < float(o["offsetM"]) + float(o["widthM"]) and float(o["offsetM"]) < start + width
                   and float(o.get("sillHeightM") or 0.0) + float(o["heightM"]) > head / 1000.0 - height for o in wall.get("openings") or ()):
                continue
            if best is None or off < best[0]:
                best = (off, start, wall)
        if best:
            best[2].setdefault("openings", []).append({"openingId": x["opening_id"], "openingKind": "window", "offsetM": round(best[1], 4), "widthM": round(width, 4),
                                                       "heightM": round(height, 4), "sillHeightM": round(head / 1000.0 - height, 4), "glassFinish": "clear"})
            placed += 1
    return placed


def _gable_walls(ring: Sequence[Sequence[float]], plate_m: float, pitch_deg: float) -> list[dict[str, Any]]:
    """The wall between the top plate and one pitched roof, all round the house. The roof is the one the editor draws: its ridge runs
    with the longest outside wall, halfway across. The editor leaves every gable open unless the model lists the wall that closes it."""
    edges = list(zip(ring, [*ring[1:], ring[0]]))
    a, b = max(edges, key=lambda e: math.dist(*e))
    angle, slope = math.atan2(b[1] - a[1], b[0] - a[0]), math.tan(math.radians(pitch_deg))
    across = lambda p: -p[0] * math.sin(angle) + p[1] * math.cos(angle)
    lo, hi = min(map(across, ring)), max(map(across, ring))
    ridge = (lo + hi) / 2.0
    top = lambda p: plate_m + max(0.0, min(across(p) - lo, hi - across(p))) * slope
    fills: list[dict[str, Any]] = []
    for a, b in edges:
        u, v = across(a), across(b)
        run = [a, b]
        if (u - ridge) * (v - ridge) < 0:
            t = (ridge - u) / (v - u)
            run.insert(1, [a[i] + (b[i] - a[i]) * t for i in (0, 1)])
        vertices: list[list[float]] = []
        for p, q in zip(run, run[1:]):
            low_p, low_q, high_p, high_q = (p[0], plate_m, p[1]), (q[0], plate_m, q[1]), (p[0], top(p), p[1]), (q[0], top(q), q[1])
            for rises, triangle in ((high_p, (low_p, high_p, high_q)), (high_q, (low_p, high_q, low_q))):
                if rises[1] > plate_m + 0.01 and math.dist(p, q) > 0.05:
                    vertices += [[round(n, 4) for n in corner] for corner in triangle]
        if vertices:
            fills.append({"id": f"gable@north~{len(fills) + 1}", "vertices": vertices})
    return fills[:64]


def _rectangles_over(shape: Any, least_m2: float = 2.0) -> list[tuple[float, float, float, float]]:
    """The widest rectangles that fit an outline, overlapping where a wing runs into the house, until next to nothing is left uncovered."""
    out: list[tuple[float, float, float, float]] = []
    for part in (g for g in getattr(shape, "geoms", [shape]) if g.geom_type == "Polygon" and g.area >= least_m2):
        xs, zs = (sorted({round(p[i], 2) for p in part.exterior.coords}) for i in (0, 1))
        fits = [r for a, x0 in enumerate(xs) for x1 in xs[a + 1:] for b, z0 in enumerate(zs) for z1 in zs[b + 1:]
                if x1 - x0 >= 1.0 and z1 - z0 >= 1.0 and part.intersection(r := box(x0, z0, x1, z1)).area >= 0.96 * r.area]
        left, first = part, True
        while fits and left.area >= least_m2 and len(out) < 12:
            best = max(fits, key=(lambda r: (min(r.bounds[2] - r.bounds[0], r.bounds[3] - r.bounds[1]), r.area)) if first else
                       (lambda r: (left.intersection(r).area, r.area)))
            if left.intersection(best).area < least_m2 / 2.0:
                break
            out.append(best.bounds)
            left, first = left.difference(best), False
    return out


class _HipsOver:
    """The stand-in hips of one floor, asked the way a traced roof is: which one is over a point, and how high."""

    def __init__(self, sections: Sequence[Mapping[str, Any]]) -> None:
        self.sections = list(sections)

    def over(self, at: Sequence[float]) -> Optional[Mapping[str, Any]]:
        under = [s for s in self.sections if s["x"] <= at[0] <= s["x"] + s["width"] and s["z"] <= at[1] <= s["z"] + s["depth"]]
        return max(under, key=lambda s: self.height(s, at), default=None)

    def height(self, s: Mapping[str, Any], at: Sequence[float]) -> float:
        in_from_edge = min(at[0] - s["x"], s["x"] + s["width"] - at[0], at[1] - s["z"], s["z"] + s["depth"] - at[1])
        return s["y"] + in_from_edge * math.tan(math.radians(s["pitch"]))


def _patios_on_the_plan(page_result: Mapping[str, Any]) -> list[dict[str, Any]]:
    """The named patios, porches and alfrescos of one floor plan, outlined in metres on the sheet. A deck or courtyard has no roof."""
    _rooms, _ring, scale_m, _ox, _oy = _extract_rooms_and_origin(page_result)
    out = []
    for region in page_result.get("regions") or ():
        name, points = str(region.get("display_name") or "").upper(), region.get("polygon_pdf_pts") or ()
        if len(points) >= 3 and re.search(r"\b(?:ALFRESCO|PATIO|PORCH|POR'|VERANDAH?|PORTICO)", name):
            shape = Polygon([(x * scale_m, y * scale_m) for x, y in points]).buffer(0)
            square = box(*shape.bounds) if shape.area >= 0.75 * box(*shape.bounds).area else shape       # a step or door swing traced out of its edge
            if square.geom_type == "Polygon":
                out.append({"name": name, "floor": None, "outline_m": list(square.exterior.coords)[:-1]})
    return out


def _hipped_roofs(walls: Sequence[Mapping[str, Any]], levels: Sequence[str], pitch_deg: float, eave_m: float,
                  patios: Sequence[Polygon] = (), kind: str = "hip") -> Optional[dict[str, Any]]:
    """Hipped roofs over a house of several storeys: one over the top floor, and one over whatever of a lower floor has nothing above it.

    The editor's plain roof setting puts a whole roof on every floor, inside the rooms above. A hip closes on all sides, so no gable wall
    is made up; the shape itself is a stand-in until the roof is read from the elevations. `kind` is another shape when the estimator gave one."""
    rings: list[Any] = []
    plates: list[float] = []
    for level in levels:
        outside = [w for w in walls if w["levelId"] == level and (w.get("assembly") or {}).get("sourceRole") == "exterior"]
        ring = Polygon([w["start"] for w in outside]) if len(outside) >= 3 else Polygon()
        if ring.is_empty or not ring.is_valid:
            return None
        rings.append(ring)
        plates.append(max(float(w["heightM"]) for w in outside))
    drop = 0.0 if kind == "flat" else eave_m * math.tan(math.radians(pitch_deg))                     # the roof crosses the wall at the plate and runs on down to the eave
    sections = []
    for n, level in enumerate(levels):
        whole = unary_union([rings[n], *(patios if n == 0 else ())]).buffer(0.3, join_style=2).buffer(-0.3, join_style=2) if patios and n == 0 else rings[n]
        bare = whole if n + 1 == len(levels) else whole.difference(rings[n + 1].buffer(0.15, join_style=2))
        pieces = _rectangles_over(bare.buffer(0))
        # one slope over the whole floor: every piece lies in the same plane, rising across the shorter way
        low_x, low_z = (min(r[i] for r in pieces) for i in (0, 1)) if pieces else (0.0, 0.0)
        one_way = bool(pieces) and max(r[2] for r in pieces) - low_x >= max(r[3] for r in pieces) - low_z
        for x0, z0, x1, z1 in pieces:
            width, depth = x1 - x0 + 2 * eave_m, z1 - z0 + 2 * eave_m
            rise = ((z0 - low_z) if one_way else (x0 - low_x)) * math.tan(math.radians(pitch_deg)) if kind == "skillion" else 0.0
            sections.append({"id": f"roof@north~{len(sections) + 1}", "levelId": level, "kind": kind, "x": round(x0 - eave_m, 3), "z": round(z0 - eave_m, 3),
                             "y": round(plates[n] - drop + 0.05 + rise, 3), "width": round(width, 3), "depth": round(depth, 3), "pitch": round(pitch_deg, 2),
                             "ridge": "x" if (one_way if kind == "skillion" else width >= depth) else "z"})
    return {**ROOF_TRIM, "sections": sections[:32]} if any(s["levelId"] == levels[-1] for s in sections) else None


def _ceilings_up_to_the_walls(polys: Sequence[Polygon], walls: Sequence[Mapping[str, Any]], ext_ring: Sequence[tuple[float, float]],
                              *, reach_m: float = 1.3, step_m: float = 0.1) -> tuple[list[Polygon], list[Polygon]]:
    """Each room's ceiling carried to the walls around it, then the ceilings of cupboards and robes no room covers.

    ``polys`` are in the model's own metres. A room traced round a bench, a vanity or a door leaf stops short of the wall there, which
    left holes open to the roof.
    """
    if len(ext_ring) < 3:
        return list(polys), []
    bands = [LineString([w["start"], w["end"]]).buffer(max(0.05, float(w["assembly"]["thicknessMm"]) / 2000.0), cap_style=3)
             for w in walls if math.dist(w["start"], w["end"]) > 0.02]
    space = Polygon(ext_ring).buffer(0).difference(unary_union(bands))

    def joined_to(shape, seed):
        parts = [g for g in getattr(shape, "geoms", [shape]) if g.geom_type == "Polygon" and g.intersection(seed).area > 1e-4]
        return max(parts, key=lambda g: g.intersection(seed).area) if parts else None

    # a hall drawn inside the open living area is its own room: the area round it stops at it, or neither could reach its walls
    apart = []
    for i, p in enumerate(polys):
        inside = [o for k, o in enumerate(polys) if k != i and o.area < p.area and o.intersection(p).area >= 0.5 * o.area]
        apart.append((joined_to(p.difference(unary_union(inside)), p) or p) if inside else p)
    polys = apart
    grown: list[Any] = []
    for p in polys:
        start = joined_to(p.intersection(space), p)
        grown.append(start if start is not None and start.area >= 0.5 * p.area else p)
    fixed = [g is p for g, p in zip(grown, polys)]          # outside the walls: left as it is
    for _ in range(int(round(reach_m / step_m))):
        for i, g in enumerate(grown):
            if fixed[i]:
                continue
            near = [o for k, o in enumerate(grown) if k != i and o.distance(g) <= step_m * 1.5]
            wider = g.buffer(step_m, join_style=2).intersection(space)
            wider = joined_to(wider.difference(unary_union(near)) if near else wider, g)
            if wider is not None and wider.area > g.area:
                grown[i] = wider
    # a post or pier in a room is roofed over; a room that wraps round other rooms leaves them their own ceilings and floors
    grown = [Polygon(g.exterior.coords, [h for h in g.interiors if any(k != i and Polygon(h).intersection(o).area >= 0.2 for k, o in enumerate(grown))])
             if g.interiors else g for i, g in enumerate(grown)]
    left = space.difference(unary_union(grown)).buffer(-0.05, join_style=2).buffer(0.05, join_style=2)
    cupboards = [Polygon(g.exterior.coords) for g in getattr(left, "geoms", [left]) if g.geom_type == "Polygon" and g.area >= 0.2]
    return grown, cupboards


def _without_holes(poly: Polygon) -> list[Polygon]:
    """The same area in pieces with no hole in any: cut straight across at each hole, so the pieces meet and nothing is left open between them."""
    from shapely.geometry import box

    if not poly.interiors:
        return [poly]
    x0, y0, x1, y1 = poly.bounds
    hx0, hy0, hx1, hy1 = Polygon(max(poly.interiors, key=lambda h: Polygon(h).area)).bounds
    mid = (hx0 + hx1) / 2.0 if x1 - x0 >= y1 - y0 else (hy0 + hy1) / 2.0
    sides = (box(x0 - 1, y0 - 1, mid, y1 + 1), box(mid, y0 - 1, x1 + 1, y1 + 1)) if x1 - x0 >= y1 - y0 else (box(x0 - 1, y0 - 1, x1 + 1, mid), box(x0 - 1, mid, x1 + 1, y1 + 1))
    cut = [g for side in sides for g in getattr(poly.intersection(side), "geoms", [poly.intersection(side)]) if g.geom_type == "Polygon" and g.area >= 0.01]
    return [q for g in cut for q in _without_holes(g)]


def _off_square_deg(a: Sequence[float], b: Sequence[float]) -> float:
    """How far an edge is off level or plumb, in degrees, 0 to 45."""
    turn = math.degrees(math.atan2(b[1] - a[1], b[0] - a[0])) % 90.0
    return min(turn, 90.0 - turn)


def _squared_up(poly: Polygon) -> Polygon:
    """Outline edges a few degrees off level or plumb are tracing noise: each is set straight at its own middle."""
    pts = [list(p) for p in list(poly.simplify(0.06).exterior.coords)[:-1]]
    n = len(pts)
    if n < 4:
        return poly
    new = [p[:] for p in pts]
    for i in range(n):
        a, b = pts[i], pts[(i + 1) % n]
        if _off_square_deg(a, b) <= 5.0:
            k = 0 if abs(b[0] - a[0]) < abs(b[1] - a[1]) else 1
            new[i][k] = new[(i + 1) % n][k] = (a[k] + b[k]) / 2.0
    out = Polygon(new)
    return out if out.is_valid and abs(out.area - poly.area) <= 0.03 * poly.area else poly


def _extract_rooms_and_origin(
    page_result: Mapping[str, Any],
) -> tuple[list[dict[str, Any]], Polygon | None, float, float, float]:
    """Return normalised room records, exterior envelope Polygon (in pdf-scaled metres), scale_m, ox, oy."""
    ev = page_result.get("residential_review") or {}
    da = ev.get("dimension_authority") or {}
    mm_per_pt = da.get("mm_per_pt")
    scale_m = (float(mm_per_pt) / 1000.0) if (isinstance(mm_per_pt, (int, float)) and mm_per_pt > 0) else 0.035278

    mm = ev.get("measurements") or {}
    nt = ev.get("unified_nine_trade_takeoff") or {}
    nt_meas = nt.get("measurements") or {}
    floor_by_rid = {
        str(r.get("region_id")): r
        for r in (nt_meas.get("floor_measurements") or mm.get("floor_measurements") or ())
        if isinstance(r, Mapping) and r.get("region_id")
    }
    ceil_by_rid = {
        str(r.get("region_id")): r
        for r in (nt_meas.get("ceiling_measurements") or mm.get("ceiling_measurements") or ())
        if isinstance(r, Mapping) and r.get("region_id")
    }
    deep_raked = ((ev.get("deep_trades") or {}).get("raked_and_skylights_by_room") or {}).get("rooms") or {}

    # Prefer resolved/consolidated regions if available (merges thin-line fixture subregions & carries native room labels)
    consol = ev.get("fixture_subregion_consolidation") or {}
    raw_regions = ev.get("resolved_regions") or consol.get("consolidated_regions") or page_result.get("regions") or ()

    # Pre-parse parent polygons so we only skip open-plan subzones that geometrically overlap their parent
    # (never skip physically separate adjacent built-in robes/linen cupboards whose area is rolled into a figured room!)
    raw_poly_by_rid: dict[str, Polygon] = {}
    for idx, reg in enumerate(raw_regions):
        pts = reg.get("polygon_pdf_pts") or ()
        if len(pts) < 3:
            continue
        rid = str(reg.get("region_id") or f"room-{idx + 1:03d}")
        p = Polygon([(float(x) * scale_m, float(y) * scale_m) for x, y in pts])
        if not p.is_valid:
            p = p.buffer(0)
        if p.geom_type == "MultiPolygon":
            p = max(p.geoms, key=lambda g: g.area)
        if not p.is_empty and p.geom_type == "Polygon":
            raw_poly_by_rid[rid] = p

    room_entries: list[dict[str, Any]] = []
    room_polys_m: list[Polygon] = []
    for idx, reg in enumerate(raw_regions):
        pts = reg.get("polygon_pdf_pts") or ()
        if len(pts) < 3:
            continue
        rid = str(reg.get("region_id") or f"room-{idx + 1:03d}")
        poly_m = raw_poly_by_rid.get(rid)
        if poly_m is None:
            continue
        fl = floor_by_rid.get(rid) or {}
        parent_rid = fl.get("included_in_parent_figured_region_id")
        if parent_rid and str(parent_rid) in raw_poly_by_rid:
            parent_poly = raw_poly_by_rid[str(parent_rid)]
            if poly_m.area > 0 and (poly_m.intersection(parent_poly).area / poly_m.area) >= 0.45:
                continue
        role_s = str(reg.get("role") or "")
        min_area = 0.25 if role_s in ("unclassified_enclosed_region", "narrow_void_review") else 0.08
        if poly_m.is_empty or poly_m.geom_type != "Polygon" or poly_m.area < min_area:
            continue
        dname = str(reg.get("display_name") or rid)
        cl = ceil_by_rid.get(rid) or {}
        dr = deep_raked.get(rid) or {}
        raw_finish = str(fl.get("flooring_finish") or "").strip().lower()
        ceil_prof = str(cl.get("ceiling_profile") or dr.get("ceiling_profile") or "flat").lower()
        room_entries.append({
            "region_id": rid,
            "display_name": dname,
            "role": role_s,
            "poly_m": poly_m,
            "floor_finish": _FLOOR_HINT_MAP.get(raw_finish),
            "open_to_sky": bool(fl.get("open_to_sky")),
            "ceiling_profile": ceil_prof,
            "ceiling_pitch_deg": cl.get("pitch_degrees") or dr.get("pitch_degrees"),
            "ceiling_falls": cl.get("falls_towards"),
            "skylight_count": int(dr.get("skylight_count") or 0),
            "bulkhead_count": int(dr.get("bulkhead_count") or 0),
        })
        room_polys_m.append(poly_m)

    if not room_polys_m:
        return [], None, scale_m, 0.0, 0.0

    for entry, whole in zip(room_entries, _without_drawn_line_slits(room_polys_m, DRAWN_LINE_SLIT_M)):
        entry["poly_m"] = whole
    room_polys_m = [entry["poly_m"] for entry in room_entries]

    traced = _traced_outer_wall_m(page_result, room_entries, scale_m)
    if traced is not None:
        room_entries = [e for e in room_entries if not (e["role"] == "unclassified_enclosed_region"
                                                        and e["poly_m"].intersection(traced).area < 0.5 * e["poly_m"].area)]
        for entry in room_entries:
            entry["outside_the_walls"] = entry["poly_m"].intersection(traced).area < 0.5 * entry["poly_m"].area
        room_polys_m = [entry["poly_m"] for entry in room_entries]

    # Build ONE unified, clean exterior building envelope ONLY from ENCLOSED interior rooms
    # (never wrap open outdoor PATIO / PORCH / ALFRESCO / BALCONY zones in solid exterior brick walls!).
    enclosed_polys_m = [
        e["poly_m"] for e in room_entries if not _outdoors(e)
    ] or room_polys_m
    enclosed_polys_m = [p.simplify(0.03) for p in enclosed_polys_m]    # a corner traced as a dozen tiny edges grows spikes when widened

    env = None
    for bridge_m in (0.22, 0.45, 0.85, 1.40):
        candidate = unary_union([p.buffer(bridge_m, join_style=2) for p in enclosed_polys_m]).buffer(
            -(bridge_m - 0.06), join_style=2
        )
        if candidate.is_empty:
            continue
        if candidate.geom_type == "Polygon":
            env = Polygon(candidate.exterior.coords)
            break
        if candidate.geom_type == "MultiPolygon":
            env = candidate
    if env is None or env.is_empty:
        env = unary_union(enclosed_polys_m)
    if env.geom_type == "MultiPolygon":
        env = max(env.geoms, key=lambda g: g.area)
    if env.geom_type == "Polygon" and env.interiors:
        env = Polygon(env.exterior.coords)
    # Remove tiny sawtooth indents & narrow untraced built-in robe notches (<= 1.35m wide)
    # via morphological closing on the outer shell while preserving real patios/porches (> 1.8m).
    if env.geom_type == "Polygon":
        smoothed = env.buffer(0.68, join_style=2).buffer(-0.68, join_style=2)
        if not smoothed.is_empty and smoothed.geom_type == "Polygon":
            env = Polygon(smoothed.exterior.coords)
        env = _squared_up(env)
    if traced is not None:                                  # the outer wall as traced on the plan, not a guess around the rooms
        env = traced

    all_bounds = unary_union([env, *room_polys_m]).bounds
    ox = round(float(all_bounds[0]), 3)
    oy = round(float(all_bounds[1]), 3)
    return room_entries, env, scale_m, ox, oy


def _extract_unique_wall_segments_m(
    regions: Sequence[Mapping[str, Any]],
    *,
    scale_m_per_pt: float,
) -> list[tuple[tuple[float, float], tuple[float, float]]]:
    """Extract clean axis-aligned & sloped wall segments in metres, deduplicating shared internal partitions."""
    raw_segs: list[tuple[tuple[float, float], tuple[float, float]]] = []
    for reg in regions:
        if str(reg.get("role") or "") == "unclassified_enclosed_region":
            continue
        if _is_outdoor_unenclosed_room(str(reg.get("display_name") or "")):
            continue
        pts = reg.get("polygon_pdf_pts") or ()
        if len(pts) < 3:
            continue
        poly = Polygon(pts).simplify(0.5, preserve_topology=True)
        if poly.is_empty or poly.geom_type != "Polygon":
            continue
        coords = list(poly.exterior.coords)
        for i in range(len(coords) - 1):
            x0, y0 = float(coords[i][0]) * scale_m_per_pt, float(coords[i][1]) * scale_m_per_pt
            x1, y1 = float(coords[i + 1][0]) * scale_m_per_pt, float(coords[i + 1][1]) * scale_m_per_pt
            if math.hypot(x1 - x0, y1 - y0) >= 0.12:
                raw_segs.append(((x0, y0), (x1, y1)))

    deduped: list[tuple[tuple[float, float], tuple[float, float]]] = []
    for a, b in raw_segs:
        seg_line = LineString([a, b])
        dx, dy = b[0] - a[0], b[1] - a[1]
        L = math.hypot(dx, dy)
        ux, uy = dx / L, dy / L
        duplicate = False
        for ea, eb in deduped:
            edx, edy = eb[0] - ea[0], eb[1] - ea[1]
            eL = math.hypot(edx, edy)
            eux, euy = edx / eL, edy / eL
            if abs(ux * eux + uy * euy) < 0.985:
                continue
            existing_line = LineString([ea, eb])
            if seg_line.distance(existing_line) <= 0.18:
                p0 = (a[0] - ea[0]) * eux + (a[1] - ea[1]) * euy
                p1 = (b[0] - ea[0]) * eux + (b[1] - ea[1]) * euy
                ov = min(max(p0, p1), eL) - max(min(p0, p1), 0.0)
                if ov >= 0.70 * min(L, eL):
                    duplicate = True
                    break
        if not duplicate:
            deduped.append((a, b))
    return deduped


DRAWN_LINE_SLIT_M = 0.17      # a single drawn line (door leaf, bench edge, arrow) leaves a slit this wide; the thinnest wall leaves about 0.24


def _without_drawn_line_slits(polys: Sequence[Polygon], width_m: float) -> list[Polygon]:
    """Each room with the slits narrower than ``width_m`` closed, never over another room."""
    half = width_m / 2.0
    out: list[Polygon] = []
    for i, poly in enumerate(polys):
        closed = poly.buffer(half, join_style=2).buffer(-half, join_style=2)
        added = closed.difference(poly)
        near = [q for k, q in enumerate(polys) if k != i and q.distance(poly) < width_m]
        if near and not added.is_empty:
            added = added.difference(unary_union(near))
        whole = unary_union([poly, added]).buffer(0)
        if whole.geom_type == "MultiPolygon":
            whole = max(whole.geoms, key=lambda g: g.area)
        out.append(whole if whole.geom_type == "Polygon" and whole.is_valid and whole.area >= poly.area - 1e-9 else poly)
    return out


CEILING_SLIT_M = 0.30
DIRECT_WALL_MIN_SHARE = 0.85
# What vr-editor/src/itemPlacement.ts accepts. One item outside these limits used to make the editor refuse the whole house.
_EDITOR_CABINET_RE = re.compile(r"^cabinets-.*(?:cabinet|vanity|island|bench)")
_EDITOR_CABINET_MAX_WIDTH_M = 3.0
_EDITOR_MIN_SIDE_M = 0.05


def _sized_for_editor(item: Mapping[str, Any], fx: Mapping[str, Any]) -> list[dict[str, Any]]:
    """The floor item at its drawn size in the editor's own terms. A bench wider than one cabinet may be becomes equal cabinets."""
    if fx.get("angle_deg"):                                         # its room stands at an angle; the editor turns the other way round to the sheet
        item = dict(item, rotationDeg=round((int(item.get("turn", 0)) * 90.0 - float(fx["angle_deg"])) % 360.0, 2) % 360.0)
    if not (fx.get("width_m") and fx.get("depth_m") and fx.get("height_m")):
        return [dict(item)]
    width, depth, height = (float(fx[k]) for k in ("width_m", "depth_m", "height_m"))
    if not _EDITOR_CABINET_RE.match(str(item["itemId"])):
        w, h, d = (round(max(_EDITOR_MIN_SIDE_M, v), 3) for v in (width, height, depth))
        return [dict(item, fixtureSize={"widthM": w, "heightM": h, "depthM": d})]
    count = max(1, math.ceil(width / _EDITOR_CABINET_MAX_WIDTH_M - 1e-6))
    each = width / count
    options = {"widthM": round(max(0.25, each), 3), "heightM": round(min(2.5, max(0.35, height)), 3),
               "depthM": round(min(1.2, max(0.25, depth)), 3), "front": "flat", "handle": "bar",
               "frontColor": 0xE3DFD4, "handleColor": 0x2D3337, "topColor": 0xF0ECE2}
    out = []
    for k in range(count):
        along = (k - (count - 1) / 2.0) * each
        x, y, z = item["point"]
        off = math.radians(float(fx.get("angle_deg") or 0.0)) + (math.pi / 2.0 if int(item.get("turn", 0)) % 2 else 0.0)        # the way its length runs on the plan
        point = [round(x + along * math.cos(off), 3), y, round(z + along * math.sin(off), 3)]
        out.append(dict(item, id=item["id"] if k == 0 else f"{item['id']}-{k + 1}", point=point, cabinet=dict(options)))
    return out


def _point_on_worktop(parent: Mapping[str, Any], wx: float, wz: float, turn: int, fx: Mapping[str, Any]) -> list[float]:
    """Where a sink or cooktop sits, measured from the middle of its own benchtop as the editor does, not from the house corner."""
    size = parent.get("cabinet") or {}
    bench_w, bench_d, bench_h = (float(size.get(k) or v) for k, v in (("widthM", 0.9), ("depthM", 0.6), ("heightM", 0.9)))
    angle = math.radians(parent["rotationDeg"]) if parent.get("rotationDeg") is not None else int(parent.get("turn", 0)) * math.pi / 2.0
    dx, dz = wx - parent["point"][0], wz - parent["point"][2]
    along = dx * math.cos(angle) - dz * math.sin(angle)
    back = dx * math.sin(angle) + dz * math.cos(angle)
    across = (turn - int(parent.get("turn", 0))) % 2
    half = [float(fx.get(k) or 0.5) / 2.0 for k in (("depth_m", "width_m") if across else ("width_m", "depth_m"))]
    keep = lambda v, room: round(max(-room, min(room, v)), 4) if room > 0 else 0.0
    return [keep(along, bench_w / 2.0 - half[0]), round(0.0235 * bench_h, 5), keep(back, bench_d / 2.0 - half[1])]


def _extract_internal_walls_from_direct_cad_segments(
    cad_segments_pdf_pts: Sequence[Mapping[str, Any]],
    ext_ring_pts: Sequence[tuple[float, float]],
    env_poly_m: Polygon | None,
    *,
    scale_m: float,
    ox: float,
    oy: float,
) -> list[tuple[tuple[float, float], tuple[float, float]]]:
    """Build exact internal partition walls directly from merged CAD structural wall centerlines.

    Clips out exterior eave/downpipe ticks outside the building envelope and subtracts
    segments already covered by the closed exterior wall ring.
    """
    ext_edges = list(zip(ext_ring_pts, (*ext_ring_pts[1:], *ext_ring_pts[:1]))) if len(ext_ring_pts) >= 3 else []
    clip_poly = None
    if env_poly_m is not None and not env_poly_m.is_empty:
        # Translate env_poly_m into origin-normalised (0..W, 0..H) VR space and pad slightly
        # so wall centerlines sitting on the inside face of exterior walls are retained.
        from shapely.affinity import translate
        clip_poly = translate(env_poly_m, xoff=-ox, yoff=-oy).buffer(0.18, join_style=2)

    def _covered(
        a: tuple[float, float],
        b: tuple[float, float],
        pool: Sequence[tuple[tuple[float, float], tuple[float, float]]],
        dist_tol: float,
    ) -> list[tuple[float, float]]:
        dx, dy = b[0] - a[0], b[1] - a[1]
        L = math.hypot(dx, dy)
        if L < 0.15:
            return [(0.0, L)]
        ux, uy = dx / L, dy / L
        cuts: list[tuple[float, float]] = []
        for ea, eb in pool:
            edx, edy = eb[0] - ea[0], eb[1] - ea[1]
            eL = math.hypot(edx, edy)
            if eL < 0.05:
                continue
            eux, euy = edx / eL, edy / eL
            if abs(ux * eux + uy * euy) < 0.96:
                continue
            p0 = (ea[0] - a[0]) * ux + (ea[1] - a[1]) * uy
            p1 = (eb[0] - a[0]) * ux + (eb[1] - a[1]) * uy
            lo, hi = max(0.0, min(p0, p1)), min(L, max(p0, p1))
            if hi - lo <= 0.02 or abs(p1 - p0) < 1e-6:
                continue
            n0 = -(ea[0] - a[0]) * uy + (ea[1] - a[1]) * ux
            n1 = -(eb[0] - a[0]) * uy + (eb[1] - a[1]) * ux
            if any(abs(n0 + (n1 - n0) * (t - p0) / (p1 - p0)) > dist_tol for t in (lo, hi)):
                continue
            cuts.append((lo, hi))
        return cuts

    candidates: list[tuple[float, tuple[float, float], tuple[float, float]]] = []
    for seg in cad_segments_pdf_pts:
        sp = seg.get("start")
        ep = seg.get("end")
        if not (isinstance(sp, (list, tuple)) and isinstance(ep, (list, tuple)) and len(sp) == 2 and len(ep) == 2):
            continue
        ax, ay = float(sp[0]) * scale_m - ox, float(sp[1]) * scale_m - oy
        bx, by = float(ep[0]) * scale_m - ox, float(ep[1]) * scale_m - oy
        line = LineString([(ax, ay), (bx, by)])
        if clip_poly is not None:
            clipped = line.intersection(clip_poly)
            if clipped.is_empty:
                continue
            parts = list(clipped.geoms) if hasattr(clipped, "geoms") else [clipped]
        else:
            parts = [line]
        for part in parts:
            if part.geom_type != "LineString" or part.length < 0.28:
                continue
            coords = list(part.coords)
            p_a = (round(coords[0][0], 3), round(coords[0][1], 3))
            p_b = (round(coords[-1][0], 3), round(coords[-1][1], 3))
            L = math.hypot(p_b[0] - p_a[0], p_b[1] - p_a[1])
            if L >= 0.28:
                candidates.append((L, p_a, p_b))

    candidates.sort(key=lambda item: -item[0])
    internals: list[tuple[tuple[float, float], tuple[float, float]]] = []
    for L, a, b in candidates:
        cuts = _covered(a, b, ext_edges, dist_tol=0.38)
        cuts += _covered(a, b, internals, dist_tol=0.25)
        ux, uy = (b[0] - a[0]) / L, (b[1] - a[1]) / L
        for lo, hi in _subtract_intervals(L, cuts, min_seg=0.32):
            sa = (round(a[0] + ux * lo, 3), round(a[1] + uy * lo, 3))
            sb = (round(a[0] + ux * hi, 3), round(a[1] + uy * hi, 3))
            internals.append((sa, sb))
    return internals


def _extract_internal_wall_segments_m(
    room_entries: Sequence[Mapping[str, Any]],
    ext_ring_pts: Sequence[tuple[float, float]],
    *,
    ox: float,
    oy: float,
) -> list[tuple[tuple[float, float], tuple[float, float]]]:
    """Extract deduplicated internal partition segments in origin-normalised metres, excluding exterior edges."""
    ext_edges: list[tuple[tuple[float, float], tuple[float, float]]] = []
    n_ext = len(ext_ring_pts)
    for i in range(n_ext):
        ext_edges.append((ext_ring_pts[i], ext_ring_pts[(i + 1) % n_ext]))

    def _snap_ortho(a: tuple[float, float], b: tuple[float, float]) -> tuple[tuple[float, float], tuple[float, float], bool]:
        dx, dy = b[0] - a[0], b[1] - a[1]
        L = math.hypot(dx, dy)
        if L < 1e-6:
            return a, b, False
        square = 0.25 if L < 0.9 else 0.08
        if abs(dx) <= square * L:
            xm = round((a[0] + b[0]) * 0.5, 3)
            return (xm, round(a[1], 3)), (xm, round(b[1], 3)), True
        if abs(dy) <= square * L:
            ym = round((a[1] + b[1]) * 0.5, 3)
            return (round(a[0], 3), ym), (round(b[0], 3), ym), True
        return (round(a[0], 3), round(a[1], 3)), (round(b[0], 3), round(b[1], 3)), False

    def _covered_intervals(
        a: tuple[float, float],
        b: tuple[float, float],
        pool: Sequence[tuple[tuple[float, float], tuple[float, float]]],
        dist_tol: float,
    ) -> list[tuple[float, float]]:
        dx, dy = b[0] - a[0], b[1] - a[1]
        L = math.hypot(dx, dy)
        if L < 0.15:
            return [(0.0, L)]
        ux, uy = dx / L, dy / L
        cuts: list[tuple[float, float]] = []
        for ea, eb in pool:
            edx, edy = eb[0] - ea[0], eb[1] - ea[1]
            eL = math.hypot(edx, edy)
            if eL < 0.05:
                continue
            eux, euy = edx / eL, edy / eL
            if abs(ux * eux + uy * euy) < 0.96:
                continue
            p0 = (ea[0] - a[0]) * ux + (ea[1] - a[1]) * uy
            p1 = (eb[0] - a[0]) * ux + (eb[1] - a[1]) * uy
            lo, hi = max(0.0, min(p0, p1)), min(L, max(p0, p1))
            if hi - lo <= 0.02 or abs(p1 - p0) < 1e-6:
                continue
            n0 = -(ea[0] - a[0]) * uy + (ea[1] - a[1]) * ux
            n1 = -(eb[0] - a[0]) * uy + (eb[1] - a[1]) * ux
            if any(abs(n0 + (n1 - n0) * (t - p0) / (p1 - p0)) > dist_tol for t in (lo, hi)):
                continue
            cuts.append((lo, hi))
        return cuts

    # Merge tiny unlabelled fixture/shower sub-regions (< 2.5 m²) into their adjacent wet room
    # (BATH / ENS / LDRY) BEFORE wall extraction so glass shower screens & bathtub edges
    # never become full-height 2.55m solid plasterboard walls cutting across wet rooms.
    _WET_ROOM_RE = re.compile(r"\b(?:BATH|ENS|ENSUITE|SHOWER|LDRY|LAUNDRY)\b", re.IGNORECASE)
    merged_polys: list[Polygon] = []
    consumed_indices: set[int] = set()
    for idx_e, entry in enumerate(room_entries):
        if _outdoors(entry):
            consumed_indices.add(idx_e)
            continue
        if _WET_ROOM_RE.search(str(entry.get("display_name") or "")):
            wet_poly = entry["poly_m"]
            for idx_sub, sub in enumerate(room_entries):
                if idx_sub == idx_e or idx_sub in consumed_indices:
                    continue
                if str(sub.get("role") or "") != "unclassified_enclosed_region":
                    continue
                sp = sub["poly_m"]
                if sp.area <= 2.5 and wet_poly.distance(sp) <= 0.25:
                    u = unary_union([wet_poly.buffer(0.12, join_style=2), sp.buffer(0.12, join_style=2)]).buffer(-0.12, join_style=2)
                    if not u.is_empty and u.geom_type == "Polygon":
                        wet_poly = Polygon(u.exterior.coords)
                        consumed_indices.add(idx_sub)
            merged_polys.append(wet_poly)
            consumed_indices.add(idx_e)
    for idx_e, entry in enumerate(room_entries):
        if idx_e not in consumed_indices:
            merged_polys.append(entry["poly_m"])

    # Collect candidate internal partition edges from ENCLOSED rooms only, healing
    # narrow interior fixture/island/vanity/cooktop cutouts (<= 1.25m).
    raw_candidates: list[tuple[float, tuple[float, float], tuple[float, float]]] = []
    for poly_clean in merged_polys:
        healed = poly_clean.buffer(0.62, join_style=2).buffer(-0.62, join_style=2)
        if not healed.is_empty and healed.geom_type == "Polygon":
            encroaches = any(
                other is not poly_clean
                and other.area > 0.3
                and healed.intersection(other).area > 0.20 * other.area
                for other in merged_polys
            )
            if not encroaches:
                poly_clean = Polygon(healed.exterior.coords)
        ring = _clean_simple_ring_m(poly_clean, ox=ox, oy=oy, simplify_tol_m=0.12, min_edge_m=0.22)
        if not ring:
            continue
        m = len(ring)
        for i in range(m):
            a, b, is_ortho = _snap_ortho(ring[i], ring[(i + 1) % m])
            L = math.hypot(b[0] - a[0], b[1] - a[1])
            if L < 0.35:
                continue
            # Drop short non-orthogonal diagonal micro-slivers at wall junctions
            if not is_ortho and L < 0.70:
                continue
            raw_candidates.append((L, a, b))

    # Process longest partition walls first and subtract any overlapping parallel band
    # (within 0.42m of exterior or 0.36m of already-accepted internal walls) so ZERO
    # duplicate double walls can ever be emitted.
    raw_candidates.sort(key=lambda item: -item[0])
    internals: list[tuple[tuple[float, float], tuple[float, float]]] = []
    for L, a, b in raw_candidates:
        cuts = _covered_intervals(a, b, ext_edges, dist_tol=0.42)
        cuts += _covered_intervals(a, b, internals, dist_tol=0.36)
        ux, uy = (b[0] - a[0]) / L, (b[1] - a[1]) / L
        for lo, hi in _subtract_intervals(L, cuts, min_seg=0.40):
            sa = (round(a[0] + ux * lo, 3), round(a[1] + uy * lo, 3))
            sb = (round(a[0] + ux * hi, 3), round(a[1] + uy * hi, 3))
            internals.append((sa, sb))
    return internals


def _floors_under_fittings(room_entries: Sequence[dict[str, Any]], fixtures: Sequence[Mapping[str, Any]], scale_m: float) -> None:
    """A room traced round its vanity or its bench runs on under it, or the fitting's front would be built as a wall."""
    rooms = [e["poly_m"] for e in room_entries]
    for fx in fixtures:
        b = fx.get("bounds_pt") or ()
        if fx.get("source") != "drawn" or fx.get("host_kind") or fx.get("kind") == "shower" or len(b) != 4 or fx.get("angle_deg"):
            continue
        x0, y0, x1, y1 = (float(v) * scale_m for v in b)
        front = {0: ((x0 + x1) / 2.0, y1 + 0.10), 1: (x1 + 0.10, (y0 + y1) / 2.0), 2: ((x0 + x1) / 2.0, y0 - 0.10), 3: (x0 - 0.10, (y0 + y1) / 2.0)}[int(fx.get("turn") or 0) % 4]
        at = min(range(len(rooms)), key=lambda k: rooms[k].distance(Point(*front)), default=None)
        if at is None or rooms[at].distance(Point(*front)) > 0.15:
            continue
        others = unary_union([p.buffer(0.06, join_style=2) for k, p in enumerate(rooms) if k != at] or [Polygon()])
        under = box(x0, y0, x1, y1).difference(others)
        whole = unary_union([rooms[at].buffer(0.05, join_style=2), under.buffer(0.05, join_style=2)]).buffer(-0.05, join_style=2).difference(others.buffer(-0.06, join_style=2))
        if whole.geom_type == "Polygon" and whole.area >= rooms[at].area:
            rooms[at] = whole
            room_entries[at]["poly_m"] = whole


def _straight_runs(shape: Any, *, thin: float = 0.05, thick: float = 0.26, least: float = 0.30) -> list[tuple[tuple[float, float], tuple[float, float]]]:
    """The middle lines of the straight wall-thick strips a shape is made of."""
    from shapely.affinity import translate

    out: list[tuple[tuple[float, float], tuple[float, float]]] = []
    if shape.is_empty:
        return out
    for along in (0, 1):
        def shift(g: Any, d: float, along: int = along) -> Any:
            return translate(g, d, 0.0) if along == 0 else translate(g, 0.0, d)

        steps = [k * least / 6.0 for k in range(7)]
        core = shape
        for d in steps[1:]:
            core = core.intersection(shift(shape, -d))
        runs = unary_union([shift(core, d) for d in steps]) if not core.is_empty else core
        for part in getattr(runs, "geoms", [runs]):
            if part.is_empty or part.geom_type != "Polygon":
                continue
            bx = part.bounds
            long, wide = bx[along + 2] - bx[along], bx[3 - along] - bx[1 - along]
            if thin <= wide <= thick and long >= max(least, 2.0 * wide) and part.area >= 0.75 * long * wide:
                mid = (bx[1 - along] + bx[3 - along]) / 2.0
                out.append(((bx[0], mid), (bx[2], mid)) if along == 0 else ((mid, bx[1]), (mid, bx[3])))
    return sorted(out, key=lambda w: -math.dist(*w))


def _not_yet_walled(around_rooms: Sequence[tuple[tuple[float, float], tuple[float, float]]], drawn: Sequence[tuple[tuple[float, float], tuple[float, float]]],
                    ) -> list[tuple[tuple[float, float], tuple[float, float]]]:
    """The room edges no drawn wall stands on: a wall drawn in lines the reader missed still parts the two rooms."""
    out = []
    for a, b in around_rooms:
        long = math.dist(a, b)
        ux, uy = (b[0] - a[0]) / long, (b[1] - a[1]) / long
        cuts = []
        for c, d in drawn:
            if abs((d[0] - c[0]) * uy - (d[1] - c[1]) * ux) > 0.1 * math.dist(c, d) or abs(-(c[0] - a[0]) * uy + (c[1] - a[1]) * ux) > 0.36:
                continue
            lo, hi = sorted((q[0] - a[0]) * ux + (q[1] - a[1]) * uy for q in (c, d))
            if hi > 0.0 and lo < long:
                cuts.append((max(0.0, lo), min(long, hi)))
        out += [((round(a[0] + ux * lo, 3), round(a[1] + uy * lo, 3)), (round(a[0] + ux * hi, 3), round(a[1] + uy * hi, 3)))
                for lo, hi in _subtract_intervals(long, cuts, min_seg=0.40)]
    return out


def _without_open_gaps(missed: Sequence[tuple[tuple[float, float], tuple[float, float]]], gaps_pdf_pts: Sequence[Sequence[float]],
                       openings: Sequence[Mapping[str, Any]], *, scale_m: float, ox: float, oy: float) -> list[tuple[tuple[float, float], tuple[float, float]]]:
    """Leave out a room edge that only spans a gap the plan leaves open between two walls, unless a door or a window stands in it."""
    def placed(b: Sequence[float]) -> list[float]:
        return [float(v) * scale_m - (ox, oy)[k % 2] for k, v in enumerate(b)]

    holes = [box(*placed(o["bounds_pdf_pts"])).buffer(0.15) for o in openings if len(o.get("bounds_pdf_pts") or ()) == 4]
    gaps = [LineString([g[:2], g[2:]]).buffer(0.25, cap_style=3) for g in map(placed, gaps_pdf_pts)]
    return [w for w in missed if any(h.intersects(LineString(w)) for h in holes) or not any(g.contains(LineString(w)) for g in gaps)]


def _slots_in_floors(room_entries: Sequence[Mapping[str, Any]], ox: float, oy: float) -> list[Any]:
    """The slots a wall's thickness wide that the floors were traced round."""
    from shapely.affinity import translate

    floors = [translate(e["poly_m"], -ox, -oy) for e in room_entries if not _outdoors(e)]
    return [f.buffer(0.14, join_style=2).buffer(-0.14, join_style=2).difference(f.buffer(0.002)) for f in floors]


def _walls_inside_rooms(room_entries: Sequence[Mapping[str, Any]], internals: Sequence[tuple[tuple[float, float], tuple[float, float]]],
                        ext_ring_pts: Sequence[tuple[float, float]], shapes: Sequence[Any], *, ox: float, oy: float,
                        ) -> list[tuple[tuple[float, float], tuple[float, float]]]:
    """Walls standing in one open room, a pantry's or a nib: the straight runs of these shapes that no wall stands on yet."""
    from shapely.affinity import translate

    indoors = unary_union([translate(e["poly_m"], -ox, -oy).buffer(0.15) for e in room_entries if not _outdoors(e)] or [Polygon()])
    have = [LineString(w) for w in internals]
    ring = [LineString([a, b]) for a, b in zip(ext_ring_pts, (*ext_ring_pts[1:], *ext_ring_pts[:1]))]
    out: list[tuple[tuple[float, float], tuple[float, float]]] = []
    for shape in shapes:
        for line in _straight_runs(shape):
            body = LineString(line)
            along = 0 if line[0][1] == line[1][1] else 1
            near = [w.buffer(0.30, cap_style=2) for w in (*have, *ring) if abs(w.coords[0][1 - along] - w.coords[-1][1 - along]) < max(0.05, 0.02 * w.length)]
            if near and body.intersection(unary_union(near)).length > 0.3 * body.length or body.intersection(indoors).length < 0.9 * body.length:
                continue
            out.append(tuple((round(q[0], 3), round(q[1], 3)) for q in line))
            have.append(body)
    return out


_SHELVED_ROOM_RE = re.compile(r"\b(?:WIR|W\.I\.R|ROBE|WALK.IN|DRESS\w*|LINEN|STORE|PANTRY|WIP|WIL)\b", re.IGNORECASE)


def _without_fittings_and_leaves(internals: Sequence[tuple[tuple[float, float], tuple[float, float]]], room_entries: Sequence[Mapping[str, Any]],
                                 fixtures: Sequence[Mapping[str, Any]], openings: Sequence[Mapping[str, Any]], *, scale_m: float, ox: float, oy: float,
                                 ) -> list[tuple[tuple[float, float], tuple[float, float]]]:
    """Leave out a line that parts no two rooms and is the edge of a bench or a bath, the front of a shelf, or an open door leaf."""
    from shapely.affinity import translate

    rooms = [(str(e.get("display_name") or ""), translate(e["poly_m"], -ox, -oy).buffer(0.06, join_style=2)) for e in room_entries]
    edges, islands = [], []
    for fx in fixtures:
        b = fx.get("bounds_pt") or ()
        if fx.get("source") == "drawn" and not fx.get("host_kind") and len(b) == 4:
            if fx.get("corners_pt"):
                edges.append(Polygon([(float(x) * scale_m - ox, float(y) * scale_m - oy) for x, y in fx["corners_pt"]]).buffer(0.02, join_style=2))
                continue
            x0, y0, x1, y1 = (float(v) * scale_m - (ox, oy)[k % 2] for k, v in enumerate(b))
            out = [0.12] * 4                                             # left, top, right, bottom; nothing behind it, where its wall stands
            out[{0: 1, 1: 0, 2: 3, 3: 2}[int(fx.get("turn") or 0) % 4]] = -0.02
            edges.append(box(x0 - out[0], y0 - out[1], x1 + out[2], y1 + out[3]))
            if fx.get("kind") == "kitchen_island":
                islands.append(box(x0, y0, x1, y1).buffer(0.2, join_style=2))
    doors = [box(b[0] * scale_m - ox, b[1] * scale_m - oy, b[2] * scale_m - ox, b[3] * scale_m - oy) for b in
             ([float(v) for v in o["bounds_pdf_pts"]] for o in openings if o.get("kind") != "window" and len(o.get("bounds_pdf_pts") or ()) == 4)]

    def open_leaf(a: Sequence[float], b: Sequence[float]) -> bool:
        """It stands square to a doorway from one jamb, is as long as the doorway is wide, and its far end touches nothing."""
        long = math.dist(a, b)
        for door in doors:
            x0, y0, x1, y1 = door.bounds
            across = x1 - x0 >= y1 - y0
            if abs((b[0] - a[0]) if across else (b[1] - a[1])) > 0.1 * long or not 0.75 <= long / max(x1 - x0, y1 - y0, 0.1) <= 1.2:
                continue
            near, far = sorted((a, b), key=lambda q: door.distance(Point(*q)))
            jamb = min(abs(near[0] - x0), abs(near[0] - x1)) if across else min(abs(near[1] - y0), abs(near[1] - y1))
            if door.distance(Point(*near)) <= 0.2 and jamb <= 0.2 and not any(LineString(w).distance(Point(*far)) < 0.12 for w in internals if w != (a, b)):
                return True
        return False

    def parting(w: Sequence[Sequence[float]]) -> bool:
        long = math.dist(*w)
        nx, ny = -(w[1][1] - w[0][1]) / long, (w[1][0] - w[0][0]) / long
        return not any(all(room.intersection(LineString([(q[0] + d * nx, q[1] + d * ny) for q in w])).length > 0.8 * long for d in (0.2, -0.2)) for _, room in rooms)

    firm = [LineString(w) for w in internals if parting(w)]
    kept = []
    for a, b in internals:
        long = math.dist(a, b)
        nx, ny = -(b[1] - a[1]) / long, (b[0] - a[0]) / long
        body = LineString([a, b])
        sides = [LineString([(q[0] + d * nx, q[1] + d * ny) for q in (a, b)]) for d in (0.2, -0.2)]
        same = next((name for name, room in rooms if all(room.intersection(side).length > 0.8 * long for side in sides)), None)
        if same is not None:
            # an island stands free: a line along it that reaches no wall is its own edge or overhang, or the dimension beside it
            if any(shape.contains(body) for shape in islands) and not any(LineString(w).distance(body) < 0.3 for w in internals if w != (a, b) and not any(
                    shape.contains(LineString(w)) for shape in islands)):
                continue
            if any(shape.intersection(body).length > 0.85 * long for shape in edges) or open_leaf(a, b):
                continue
            shelf = [LineString(w) for w in internals if w != (a, b) and abs((w[1][0] - w[0][0]) * nx + (w[1][1] - w[0][1]) * ny) < 0.05 * math.dist(*w)
                     and 0.3 <= abs((w[0][0] - a[0]) * nx + (w[0][1] - a[1]) * ny) <= 0.7] if _SHELVED_ROOM_RE.search(same) else []
            beside = lambda line: min((line.distance(w) for w in firm if abs((w.coords[1][0] - w.coords[0][0]) * nx + (w.coords[1][1] - w.coords[0][1]) * ny) < 0.05 * w.length  # noqa: E731
                                       and w.buffer(6.0, cap_style=2).intersection(line).length > 0.5 * line.length), default=99.0)
            if any(w.buffer(0.75, cap_style=2).intersection(body).length > 0.6 * long and (w in firm or beside(body) < beside(w)) for w in shelf):
                continue
        kept.append((a, b))
    return kept


def _recover_uncovered_partition_tails(
    room_entries: Sequence[Mapping[str, Any]],
    ext_ring_pts: Sequence[tuple[float, float]],
    draft_walls: Sequence[Mapping[str, Any]],
    *, ox: float, oy: float,
) -> list[tuple[tuple[float, float], tuple[float, float]]]:
    """Add only partly suppressed source boundary tails to the review copy.

    Existing wall IDs, coordinates and opening homes are immutable here.
    Any candidate near a known aperture is conservatively withheld.
    """
    ext_edges = list(zip(ext_ring_pts, (*ext_ring_pts[1:], *ext_ring_pts[:1])))
    existing = [(tuple(w["start"]), tuple(w["end"])) for w in draft_walls
                if (w.get("assembly") or {}).get("sourceRole") == "internal"]
    aperture_lines = []
    for w in draft_walls:
        a, b = w["start"], w["end"]
        length = math.dist(a, b)
        if length < 1e-6:
            continue
        ux, uy = (b[0]-a[0])/length, (b[1]-a[1])/length
        for opening in w.get("openings", []):
            lo, hi = opening["offsetM"], opening["offsetM"] + opening["widthM"]
            aperture_lines.append(LineString([(a[0]+ux*lo,a[1]+uy*lo),(a[0]+ux*hi,a[1]+uy*hi)]))

    def _covered_intervals(
        a: tuple[float, float], b: tuple[float, float],
        pool: Sequence[tuple[tuple[float, float], tuple[float, float]]], dist_tol: float,
    ) -> list[tuple[float, float]]:
        """Only remove the actual longitudinal overlap of nearby parallel faces."""
        dx, dy = b[0] - a[0], b[1] - a[1]
        length = math.hypot(dx, dy)
        if length < 0.08:
            return [(0.0, length)]
        ux, uy = dx / length, dy / length
        cuts: list[tuple[float, float]] = []
        for ea, eb in pool:
            edx, edy = eb[0] - ea[0], eb[1] - ea[1]
            elength = math.hypot(edx, edy)
            if elength < 0.05 or abs((dx * edx + dy * edy) / (length * elength)) < 0.97:
                continue
            p0 = (ea[0] - a[0]) * ux + (ea[1] - a[1]) * uy
            p1 = (eb[0] - a[0]) * ux + (eb[1] - a[1]) * uy
            lo, hi = max(0.0, min(p0, p1)), min(length, max(p0, p1))
            if hi - lo < 0.02 or abs(p1 - p0) < 1e-9:
                continue
            # Check separation at BOTH ends of the overlapping interval.
            # A nearby crossing at one end is not a shared wall face.
            n0 = -(ea[0] - a[0]) * uy + (ea[1] - a[1]) * ux
            n1 = -(eb[0] - a[0]) * uy + (eb[1] - a[1]) * ux
            if any(abs(n0 + (n1 - n0) * (t - p0) / (p1 - p0)) > dist_tol for t in (lo, hi)):
                continue
            cuts.append((lo, hi))
        return cuts

    tails = []
    for entry in room_entries:
        if _outdoors(entry):
            continue
        ring = _clean_simple_ring_m(entry["poly_m"], ox=ox, oy=oy, simplify_tol_m=0.12, min_edge_m=0.22)
        if not ring:
            continue
        for a,b in zip(ring, (*ring[1:], ring[0])):
            length = math.dist(a,b)
            if length < 0.45:
                continue
            cuts = _covered_intervals(a,b,ext_edges,0.42)
            cuts += _covered_intervals(a,b,[*existing,*tails],0.36)
            if not cuts:
                continue  # Never admit unrelated new room edges.
            ux,uy = (b[0]-a[0])/length,(b[1]-a[1])/length
            for lo,hi in _subtract_intervals(length,cuts,min_seg=0.45):
                segment=((a[0]+ux*lo,a[1]+uy*lo),(a[0]+ux*hi,a[1]+uy*hi))
                line=LineString(segment)
                if any(line.distance(aperture)<0.12 for aperture in aperture_lines):
                    continue
                tails.append(segment)
    return tails


def _carry_walls_across_end_openings(walls: list[dict[str, Any]], openings: Sequence[Mapping[str, Any]], *, scale_m: float, ox: float, oy: float) -> int:
    """Carry an inside wall on over an opening drawn between its end and the next wall, so the opening has its own wall to stand in."""
    carried = 0
    for op in openings:
        b = op.get("bounds_pdf_pts")
        if not (isinstance(b, (list, tuple)) and len(b) == 4) or str(op.get("wall_location") or "") == "external":
            continue
        lo = (min(b[0], b[2]) * scale_m - ox, min(b[1], b[3]) * scale_m - oy)
        hi = (max(b[0], b[2]) * scale_m - ox, max(b[1], b[3]) * scale_m - oy)
        axis = 0 if hi[0] - lo[0] >= hi[1] - lo[1] else 1
        wide, level = hi[axis] - lo[axis], (lo[1 - axis] + hi[1 - axis]) / 2.0
        if wide < 0.5:
            continue
        in_line = [w for w in walls if abs(w["start"][1 - axis] - level) <= 0.12 and abs(w["end"][1 - axis] - level) <= 0.12]
        spans = [(min(w["start"][axis], w["end"][axis]), max(w["start"][axis], w["end"][axis])) for w in in_line]
        if any(min(h, hi[axis]) - max(l, lo[axis]) >= 0.5 * wide for l, h in spans):
            continue                                        # it already stands in a wall
        for w, (l, h) in zip(in_line, spans):
            if (w.get("assembly") or {}).get("sourceRole") != "internal":
                continue
            far = hi[axis] if abs(h - lo[axis]) <= 0.15 else lo[axis] if abs(l - hi[axis]) <= 0.15 else None
            if far is None:
                continue
            end = "end" if (w["end"][axis] > w["start"][axis]) == (far == hi[axis]) else "start"
            point = list(w[end])
            point[axis] = round(far, 3)
            w[end] = point
            carried += 1
            break
        else:
            # no wall stands in line with it at all: it stands in one of its own, between the walls it runs from and to
            if any(abs(w["start"][1 - axis] - level) <= 0.35 and abs(w["end"][1 - axis] - level) <= 0.35 and min(h, hi[axis]) > max(l, lo[axis])
                   for w in walls for l, h in [sorted((w["start"][axis], w["end"][axis]))]):
                continue
            stops = [w["start"][axis] for w in walls if abs(w["start"][axis] - w["end"][axis]) < 0.05
                     and min(w["start"][1 - axis], w["end"][1 - axis]) - 0.45 <= level <= max(w["start"][1 - axis], w["end"][1 - axis]) + 0.45]
            before = [v for v in stops if lo[axis] - 1.0 <= v <= lo[axis] + 0.1]
            after = [v for v in stops if hi[axis] - 0.1 <= v <= hi[axis] + 1.0]
            like = next((w for w in walls if (w.get("assembly") or {}).get("sourceRole") == "internal"), None)
            if not before or not after or like is None or len(walls) >= 490:
                continue
            ends = [[round(v, 3), round(level, 3)] if axis == 0 else [round(level, 3), round(v, 3)] for v in (max(before), min(after))]
            walls.append({**like, "assembly": dict(like["assembly"]), "proposalId": f"design-int-door-wall-{carried + 1:03d}", "start": ends[0], "end": ends[1], "openings": []})
            carried += 1
    return carried


def _drawn_swing(
    op: Mapping[str, Any], wall: Mapping[str, Any], *, scale_m: float, ox: float, oy: float, mid: float,
) -> tuple[str, str] | None:
    """Which end the drawn leaf hangs from and which side it opens to, seen along the wall the door stands in."""
    hinges, ends = op.get("hinge_pdf_pts") or (), op.get("open_leaf_end_pdf_pts") or ()
    if len(hinges) != 1 or len(ends) != 1:                 # a pair of leaves is not one swing
        return None
    (sx, sy), (ex, ey) = wall["start"], wall["end"]
    length = math.hypot(ex - sx, ey - sy)
    ux, uy = (ex - sx) / length, (ey - sy) / length
    hx, hy = (float(hinges[0][0]) * scale_m - ox, float(hinges[0][1]) * scale_m - oy)
    tx, ty = (float(ends[0][0]) * scale_m - ox, float(ends[0][1]) * scale_m - oy)
    across = -(tx - hx) * uy + (ty - hy) * ux
    if abs(across) < 0.25:
        return None
    return ("start" if (hx - sx) * ux + (hy - sy) * uy < mid else "end"), ("left" if across > 0 else "right")


TWO_PANEL_LEAST_M = 1.2                                             # as localDoorMotion.ts


def _mark_doors_without_a_track(draft_walls: Sequence[Mapping[str, Any]]) -> None:
    """Sliding/cavity doors need a clear adjacent track on their host wall (matching localDoorMotion.ts); the editor refuses the
    whole building over one that claims a track it does not have, so this runs again once the walls have their final lengths."""
    for wall in draft_walls:
        ops = wall["openings"]
        ops.sort(key=lambda r: r["offsetM"])
        w_len = math.hypot(wall["end"][0] - wall["start"][0], wall["end"][1] - wall["start"][1])
        for idx, row in enumerate(ops):
            mech = row.get("doorMechanism")
            if mech not in ("sliding", "cavity"):
                continue
            off = float(row["offsetM"])
            wid = float(row["widthM"])
            others = [e for j, e in enumerate(ops) if j != idx]
            has_right = (off + 2.0 * wid) <= w_len + 1e-6 and not any(
                e["offsetM"] < (off + 2.0 * wid - 1e-6) and (e["offsetM"] + e["widthM"]) > (off + wid + 1e-6)
                for e in others
            )
            has_left = (off - wid) >= -1e-6 and not any(
                e["offsetM"] < (off - 1e-6) and (e["offsetM"] + e["widthM"]) > (off - wid + 1e-6)
                for e in others
            )
            if has_right or has_left:
                row.pop("doorMotionUnverified", None)
            else:
                row["doorMotionUnverified"] = True


POCKET_WALL_OFF_LINE_M = 0.10


def _cavity_doors_on_one_wall_with_their_pockets(walls: list[dict[str, Any]]) -> int:
    """A cavity door slides into the wall beside it. Where that wall was read as a second one, a little off the door's line, the two are one wall."""
    joined = 0
    for wall in list(walls):
        if not any(o.get("doorMechanism") == "cavity" and o.get("doorMotionUnverified") for o in wall["openings"]):
            continue
        for axis in (0, 1):
            across = 1 - axis
            if abs(wall["start"][across] - wall["end"][across]) > 0.01:
                continue
            level = wall["start"][across]
            lo, hi = sorted((wall["start"][axis], wall["end"][axis]))
            beside = [w for w in walls if w is not wall and w.get("assembly") == wall.get("assembly") and w["heightM"] == wall["heightM"]
                      and w["levelId"] == wall["levelId"] and abs(w["start"][across] - w["end"][across]) <= 0.01
                      and abs(w["start"][across] - level) <= POCKET_WALL_OFF_LINE_M
                      and min(abs(min(w["start"][axis], w["end"][axis]) - hi), abs(max(w["start"][axis], w["end"][axis]) - lo)) <= 0.06]
            if len(beside) != 1:
                continue
            other = beside[0]
            keep = max((wall, other), key=lambda w: abs(w["end"][axis] - w["start"][axis]))
            low = min(lo, other["start"][axis], other["end"][axis])
            high = max(hi, other["start"][axis], other["end"][axis])
            openings = []
            for w in (wall, other):
                way = 1.0 if w["end"][axis] > w["start"][axis] else -1.0
                for o in w["openings"]:
                    if way < 0 and (o.get("doorHingeEnd") or o.get("doorSwingSide")):
                        o["doorHingeEnd"] = "start" if o.get("doorHingeEnd") == "end" else "end"
                        o["doorSwingSide"] = "right" if o.get("doorSwingSide") == "left" else "left"
                    at = w["start"][axis] + way * o["offsetM"]
                    o["offsetM"] = round((at if way > 0 else at - o["widthM"]) - low, 4)
                    openings.append(o)
            line = keep["start"][across]
            wall["start"], wall["end"] = ([low, line], [high, line]) if axis == 0 else ([line, low], [line, high])
            wall["openings"] = openings
            walls[:] = [w for w in walls if w is not other]
            joined += 1
            break
    if joined:
        _mark_doors_without_a_track(walls)
    return joined


def _project_openings_onto_draft_walls(
    draft_walls: list[dict[str, Any]],
    openings: Sequence[Mapping[str, Any]],
    *,
    scale_m: float,
    ox: float,
    oy: float,
    wall_h_m: float,
    default_door_h_m: float,
) -> dict[str, int]:
    """Host authenticated doors, windows, and passages cleanly onto PlacedWall records (zero overlaps)."""
    counts = {"door": 0, "window": 0, "passage": 0, "unhosted": 0}
    used_ids: set[str] = set()

    for idx, op in enumerate(openings):
        b = op.get("bounds_pdf_pts")
        if not (isinstance(b, (list, tuple)) and len(b) == 4):
            counts["unhosted"] += 1
            continue
        x0 = float(b[0]) * scale_m - ox
        y0 = float(b[1]) * scale_m - oy
        x1 = float(b[2]) * scale_m - ox
        y1 = float(b[3]) * scale_m - oy
        obox = box(min(x0, x1), min(y0, y1), max(x0, x1), max(y0, y1))
        ocx, ocy = (x0 + x1) * 0.5, (y0 + y1) * 0.5
        box_w, box_h = abs(x1 - x0), abs(y1 - y0)

        cat = str(op.get("opening_category") or op.get("category") or "").lower()
        wall_loc = str(op.get("wall_location") or "").lower()
        is_window = cat == "window" or bool(op.get("glazing_type"))
        is_passage = cat in ("open_passage", "passage", "square_set_opening")
        op_kind = "window" if is_window else ("passage" if is_passage else "door")

        # Resolve authenticated width (metres)
        w_mm = op.get("measured_opening_width_mm") or op.get("opening_width_mm") or op.get("printed_width_mm") or op.get("width_mm")
        if isinstance(w_mm, (int, float)) and w_mm >= 300:
            width_m = float(w_mm) / 1000.0
        else:
            width_m = max(box_w, box_h)
        width_m = max(0.35, min(6.0, round(width_m, 4)))

        # Resolve authenticated height & sill (metres)
        if op_kind == "window":
            h_mm = op.get("opening_height_mm") or op.get("height_mm")
            sill_mm = op.get("sill_height_mm")
            head_mm = op.get("head_height_mm")
            h_m = (float(h_mm) / 1000.0) if (isinstance(h_mm, (int, float)) and 300 <= h_mm <= wall_h_m * 1000) else min(1.20, max(0.50, wall_h_m - 1.10))
            if isinstance(sill_mm, (int, float)) and 0 <= sill_mm < wall_h_m * 1000 - 300:
                sill_m = float(sill_mm) / 1000.0
            elif isinstance(head_mm, (int, float)) and head_mm > h_m * 1000:
                sill_m = max(0.0, float(head_mm) / 1000.0 - h_m)
            else:
                sill_m = max(0.0, default_door_h_m - h_m)          # window heads line up with the door heads
            if sill_m + h_m > wall_h_m - 0.05:
                sill_m = max(0.0, wall_h_m - h_m - 0.05)
                if sill_m + h_m > wall_h_m - 0.05:
                    h_m = max(0.35, wall_h_m - 0.10)
                    sill_m = 0.05
        else:
            sill_m = 0.0
            h_mm = op.get("head_height_mm") or op.get("opening_height_mm") or op.get("height_mm")
            if isinstance(h_mm, (int, float)) and 1800 <= h_mm <= wall_h_m * 1000 - 20:
                h_m = float(h_mm) / 1000.0
            else:
                h_m = min(default_door_h_m, max(1.85, wall_h_m - 0.15))

        # Score candidate host walls (prefer matching external/internal role + parallel alignment + closest distance)
        best_wall = None
        best_score = (999.0, 999.0)
        best_offset = 0.0
        best_clamped_w = width_m
        prefer_ext = (wall_loc == "external") or is_window or cat in ("garage_door", "corner_stacker", "stacker", "sliding_door", "bifold")

        for wall in draft_walls:
            sx, sy = wall["start"]
            ex, ey = wall["end"]
            dx, dy = ex - sx, ey - sy
            L = math.hypot(dx, dy)
            if L < 0.40:
                continue
            ux, uy = dx / L, dy / L
            wline = LineString([(sx, sy), (ex, ey)])
            dist = wline.distance(obox)
            if dist > 0.35:
                continue
            # Project opening box onto wall axis
            corners = [(x0, y0), (x1, y0), (x1, y1), (x0, y1)]
            projs = [(cx - sx) * ux + (cy - sy) * uy for cx, cy in corners]
            t_center = (ocx - sx) * ux + (ocy - sy) * uy
            if t_center < -0.25 or t_center > L + 0.25:
                continue
            span_along = max(projs) - min(projs)
            span_perp = abs((x1 - x0) * (-uy) + (y1 - y0) * ux)
            # Prefer wall aligned along the opening's longer dimension
            align_penalty = 0.0 if (span_along >= span_perp * 0.75 or max(box_w, box_h) < 0.25) else 0.45
            is_ext_wall = (wall.get("assembly") or {}).get("sourceRole") == "exterior"
            role_penalty = 0.0 if (is_ext_wall == prefer_ext) else 0.18
            score = (round(dist + align_penalty + role_penalty, 4), dist)
            if score < best_score:
                w_fit = min(width_m, L - 0.04)
                if w_fit < 0.30:
                    continue
                off = max(0.02, min(L - w_fit - 0.02, t_center - w_fit * 0.5))
                best_score = score
                best_wall = wall
                best_offset = off
                best_clamped_w = w_fit

        if best_wall is None:
            counts["unhosted"] += 1
            continue

        # Ensure non-overlapping placement along host wall (vrDraftSave.ts requires > 1e-6 clearance)
        existing = best_wall["openings"]
        lo = round(best_offset, 4)
        hi = round(best_offset + best_clamped_w, 4)
        w_len = math.hypot(best_wall["end"][0] - best_wall["start"][0], best_wall["end"][1] - best_wall["start"][1])
        overlap = False
        # one window may stand over another: only what shares the same piece of wall is in the way
        beside = [e for e in existing if min(sill_m + h_m, float(e["sillHeightM"]) + float(e["heightM"])) - max(sill_m, float(e["sillHeightM"])) > -0.02]
        for e in beside:
            elo = float(e["offsetM"])
            ehi = elo + float(e["widthM"])
            ov = min(hi, ehi) - max(lo, elo)
            if ov > -0.01:
                if lo < elo and hi > elo - 0.01:
                    hi = round(elo - 0.02, 4)
                elif hi > ehi and lo < ehi + 0.01:
                    lo = round(ehi + 0.02, 4)
                else:
                    overlap = True
                    break
        if overlap or (hi - lo) < 0.30 or lo < 0.0 or hi > w_len:
            counts["unhosted"] += 1
            continue
        if any(min(hi, float(e["offsetM"]) + float(e["widthM"])) - max(lo, float(e["offsetM"])) > -0.002 for e in beside):
            counts["unhosted"] += 1
            continue

        raw_oid = str(op.get("opening_id") or f"{op_kind}-{idx + 1:03d}")
        oid = raw_oid
        suffix = 1
        while oid in used_ids:
            suffix += 1
            oid = f"{raw_oid}-{suffix}"
        used_ids.add(oid)

        entry: dict[str, Any] = {
            "openingId": oid,
            "openingKind": op_kind,
            "offsetM": round(lo, 4),
            "widthM": round(hi - lo, 4),
            "heightM": round(h_m, 4),
            "sillHeightM": round(sill_m, 4),
        }

        if op_kind == "window":
            glaz = str(op.get("glazing_type") or "").lower()
            entry["glassFinish"] = "frosted" if "obscure" in glaz else "clear"
        elif op_kind == "door":
            w_eff = entry["widthM"]
            if cat == "garage_door":
                entry["doorMechanism"] = "garage"
            elif cat in ("corner_stacker", "stacker", "bifold"):
                if w_eff >= 2.0:
                    entry["doorMechanism"] = "wide-stacker"
                elif w_eff >= 1.5:
                    entry["doorMechanism"] = "stacker"
                else:
                    entry["doorMechanism"] = "sliding"
            elif cat == "cavity_slider":
                entry["doorMechanism"] = "cavity"
            elif cat in ("sliding_door", "robe_slider"):
                # leaves sliding past each other in the opening; one leaf that wide would need its own width of clear wall beside it
                entry["doorMechanism"] = "two-panel" if w_eff >= TWO_PANEL_LEAST_M else "sliding"
            else:
                entry["doorMechanism"] = "swing"
                sw = str(op.get("swing_direction") or "").lower()
                drawn = _drawn_swing(op, best_wall, scale_m=scale_m, ox=ox, oy=oy, mid=(lo + hi) * 0.5)
                if drawn:
                    entry["doorHingeEnd"], entry["doorSwingSide"] = drawn
                elif "hinge:low" in sw and ("swing:left" in sw or "swing:right" in sw):
                    entry["doorHingeEnd"] = "start"
                    entry["doorSwingSide"] = "left" if "swing:left" in sw else "right"
                elif "hinge:high" in sw and ("swing:left" in sw or "swing:right" in sw):
                    entry["doorHingeEnd"] = "end"
                    entry["doorSwingSide"] = "left" if "swing:left" in sw else "right"
                else:
                    entry["doorSwingUnverified"] = True

        existing.append(entry)
        counts[op_kind] += 1

    _mark_doors_without_a_track(draft_walls)
    return counts


def build_vr_scene_manifest_from_ordered_geometry(
    page_result: Mapping[str, Any],
    *,
    workspace_id: str = "ordered-vr",
    project_id: str = "ORDERED-VR",
    for_editable_overlay: bool = False,
) -> dict[str, Any]:
    """Emit a valid vr-editor SceneManifest (v1.0.0) with walls, room floors, ceilings, and physical cutouts."""
    ev = page_result.get("residential_review") or {}
    he = ev.get("heights_evidence") or {}
    wall_h_mm = he.get("ceiling_height_mm") or he.get("plate_height_mm")
    wall_h_m = round(float(wall_h_mm) / 1000.0, 3) if (isinstance(wall_h_mm, (int, float)) and wall_h_mm > 0) else None
    source_sha = str(page_result.get("source_sha256") or "0" * 64).lower()
    if not re.fullmatch(r"[0-9a-f]{64}", source_sha):
        source_sha = "0" * 64
    snapshot_id = str(page_result.get("wall_inventory_sha256") or source_sha)[:16]
    page_no = int(page_result.get("page_index") or 0) + 1
    oa = ev.get("opening_completeness_audit") or {}
    openings = oa.get("openings") or ()

    room_entries, env, scale_m, ox, oy = _extract_rooms_and_origin(page_result)

    # Opening boxes in metres
    opening_boxes_m: list[tuple[Mapping[str, Any], Any]] = []
    for op in openings:
        b = op.get("bounds_pdf_pts")
        if isinstance(b, (list, tuple)) and len(b) == 4:
            x0, y0, x1, y1 = [float(v) * scale_m for v in b]
            opening_boxes_m.append((op, box(min(x0, x1), min(y0, y1), max(x0, x1), max(y0, y1))))

    regions = page_result.get("regions") or ()
    wall_segs = _extract_unique_wall_segments_m(regions, scale_m_per_pt=scale_m)
    if env is None and wall_segs:
        all_pts = [pt for seg in wall_segs for pt in seg]
        ox = round(min(p[0] for p in all_pts), 3)
        oy = round(min(p[1] for p in all_pts), 3)

    objects: list[dict[str, Any]] = []
    source_surfaces: list[dict[str, Any]] = []
    cutout_count = 0
    seg_idx = 0

    # The editable house draws its own framed walls. Room edges sent as well would stand beside them as thin walls nobody can delete.
    for a, b in () if for_editable_overlay else wall_segs:
        dx, dy = b[0] - a[0], b[1] - a[1]
        L = math.hypot(dx, dy)
        if L < 0.08:
            continue
        ux, uy = dx / L, dy / L
        line = LineString([a, b])

        cuts: list[tuple[float, float]] = []
        for _op, obox in opening_boxes_m:
            if line.distance(obox) <= 0.20:
                bx0, by0, bx1, by1 = obox.bounds
                corners = [(bx0, by0), (bx1, by0), (bx1, by1), (bx0, by1)]
                projs = [(cx - a[0]) * ux + (cy - a[1]) * uy for cx, cy in corners]
                t0, t1 = min(projs), max(projs)
                if min(t1, L) - max(t0, 0.0) >= 0.35:
                    cuts.append((max(0.0, t0), min(L, t1)))

        if cuts:
            cutout_count += len(_merge_intervals(cuts))
        solid_runs = _subtract_intervals(L, cuts, min_seg=0.05)

        for r0, r1 in solid_runs:
            seg_idx += 1
            sx = round(a[0] + ux * r0 - ox, 4)
            sy = round(a[1] + uy * r0 - oy, 4)
            ex = round(a[0] + ux * r1 - ox, 4)
            ey = round(a[1] + uy * r1 - oy, 4)
            seg_len = round(r1 - r0, 4)
            if (not for_editable_overlay) and wall_h_m is not None:
                geom: dict[str, Any] = {"kind": "wallFace", "start": [sx, sy], "end": [ex, ey], "heightM": wall_h_m}
                dims = {"lengthM": seg_len, "heightM": wall_h_m}
            else:
                geom = {"kind": "wallLine", "start": [sx, sy], "end": [ex, ey]}
                dims = {"lengthM": seg_len}
            objects.append({
                "objectId": f"ordered-wall-{seg_idx:04d}",
                "canonicalObjectId": None,
                "objectType": "wall",
                "levelId": "level-1",
                "objectRevision": source_sha[:16],
                "authority": "review",
                "renderState": "review",
                "geometry": geom,
                "dimensions": dims,
                "source": {
                    "sourceFileId": None,
                    "page": page_no,
                    "sheet": f"page-{page_no}",
                    "sourceRegion": None,
                    "originalGeometryRef": f"ordered-geometry:p{page_no}:wall-{seg_idx:04d}",
                    "currentGeometryRef": f"ordered-wall-{seg_idx:04d}",
                },
                "quantityLinks": [],
                "unresolvedIssues": [],
                "canEdit": False,
            })

    # Emit room objects + triangulated 3D floor (and standalone ceiling) SourceSurfaces
    floor_surfaces_emitted = 0
    ceiling_surfaces_emitted = 0
    for idx, entry in enumerate(room_entries):
        ring = _clean_simple_ring_m(entry["poly_m"], ox=ox, oy=oy, simplify_tol_m=0.04, min_edge_m=0.06)
        if not ring:
            continue
        tris = _ear_clip_triangulate(ring)
        if not tris:
            continue
        tri_area = sum(abs(_seg_cross(t[0], t[1], t[2])) * 0.5 for t in tris)
        if tri_area <= 0.05:
            continue
        room_oid = f"ordered-room-{idx + 1:03d}"
        canon_id = f"canonical-room-{idx + 1:03d}"
        orig_ref = f"ordered-geometry:p{page_no}:room-{idx + 1:03d}"
        objects.append({
            "objectId": room_oid,
            "canonicalObjectId": canon_id,
            "objectType": "room",
            "levelId": "level-1",
            "objectRevision": source_sha[:16],
            "authority": "verified_geometry",
            "renderState": "verified",
            "geometry": None,
            "dimensions": {"areaM2": round(tri_area, 4)},
            "source": {
                "sourceFileId": None,
                "page": page_no,
                "sheet": f"page-{page_no}",
                "sourceRegion": entry["display_name"],
                "originalGeometryRef": orig_ref,
                "currentGeometryRef": room_oid,
            },
            "quantityLinks": [],
            "unresolvedIssues": [],
            "canEdit": False,
        })
        floor_verts = [[p[0], 0.0, p[1]] for tri in tris for p in tri]
        source_surfaces.append({
            "surfaceId": f"floor-{room_oid}",
            "objectId": room_oid,
            "objectRevision": source_sha[:16],
            "canonicalObjectId": canon_id,
            "kind": "floor",
            "vertices": floor_verts,
            "areaM2": round(tri_area, 6),
            "geometryEvidenceId": f"geom-floor-{room_oid}",
            "triangulationEvidenceId": f"tri-floor-{room_oid}",
            "originalGeometryRef": orig_ref,
            "sourceSha256": source_sha,
            "snapshotId": snapshot_id,
            "renderState": "verified",
            "commercialAuthority": False,
        })
        floor_surfaces_emitted += 1
        if (not for_editable_overlay) and wall_h_m is not None and entry["ceiling_profile"] != "excluded_unlined":
            ceil_verts = [[p[0], wall_h_m, p[1]] for tri in tris for p in tri]
            source_surfaces.append({
                "surfaceId": f"ceiling-{room_oid}",
                "objectId": room_oid,
                "objectRevision": source_sha[:16],
                "canonicalObjectId": canon_id,
                "kind": "ceiling",
                "vertices": ceil_verts,
                "areaM2": round(tri_area, 6),
                "geometryEvidenceId": f"geom-ceiling-{room_oid}",
                "triangulationEvidenceId": f"tri-ceiling-{room_oid}",
                "originalGeometryRef": orig_ref,
                "sourceSha256": source_sha,
                "snapshotId": snapshot_id,
                "renderState": "verified",
                "commercialAuthority": False,
            })
            ceiling_surfaces_emitted += 1

    manifest: dict[str, Any] = {
        "schemaVersion": "1.0.0",
        "scope": {
            "workspaceId": str(workspace_id),
            "projectId": str(project_id),
            "documentId": "doc-1",
            "revisionId": source_sha[:12],
            "snapshotId": snapshot_id,
            "sourceSha256": source_sha,
            "modelRevision": 1,
        },
        "coordinateSystem": {
            "unit": "metres",
            "sourceToModelTransform": None,
            "renderOrigin": [0.0, 0.0, 0.0],
        },
        "readOnly": True,
        "objects": objects,
        "commercialQuantityPublicationAllowed": False,
        "cutoutSummary": {
            "inputWallSegments": len(wall_segs),
            "emittedSplitWallPanels": seg_idx,
            "punchedOpeningCutouts": cutout_count,
            "doorsCoveredOver": 0,
            "floorSurfaces": floor_surfaces_emitted,
            "ceilingSurfaces": ceiling_surfaces_emitted,
        },
    }
    if source_surfaces:
        manifest["sourceSurfaces"] = source_surfaces
    return manifest


def _close_wall_junction_gaps(draft_walls: list[dict[str, Any]]) -> int:
    """Close genuine thickness-scale L/T/angled wall junction gaps without filling doorways (AG-R09, AG-R15).

    In architectural CAD, internal partitions frequently terminate at the inside face
    of a perpendicular wall (thickness/2 away from its centreline), leaving 50–140 mm
    air gaps in centreline-based 3D meshes. This routine uses ``WallSpatialIndex``
    (O(N log N)) to extend non-collinear wall endpoints cleanly to the intersecting
    wall centreline while shifting ``start``-side opening offsets so every door and
    window stays at its exact physical world coordinate.
    """
    if len(draft_walls) < 2:
        return 0
    try:
        from planreader_performance.spatial_index import WallSpatialIndex
    except Exception:
        WallSpatialIndex = None  # type: ignore[assignment]

    id_to_idx = {id(w): idx for idx, w in enumerate(draft_walls)}
    spatial = WallSpatialIndex(draft_walls) if WallSpatialIndex is not None else None
    closed = 0

    def _shift_start(wall: dict[str, Any], new_start: list[float], ext_m: float) -> None:
        wall["start"] = new_start
        for op in wall.get("openings") or ():
            op["offsetM"] = round(float(op.get("offsetM", 0.0)) + ext_m, 4)

    for i, wa in enumerate(draft_walls):
        for ep_key in ("start", "end"):
            sx, sz = float(wa["start"][0]), float(wa["start"][1])
            ex, ez = float(wa["end"][0]), float(wa["end"][1])
            len_a = math.hypot(ex - sx, ez - sz)
            if len_a < 0.05:
                continue
            if ep_key == "start":
                px, pz = sx, sz
                ux, uz = -(ex - sx) / len_a, -(ez - sz) / len_a
            else:
                px, pz = ex, ez
                ux, uz = (ex - sx) / len_a, (ez - sz) / len_a

            thick_a = float((wa.get("assembly") or {}).get("thicknessMm", 116)) / 1000.0
            cands = spatial.query_near_point(px, pz, 0.28) if spatial is not None else draft_walls

            best: Optional[tuple[float, int, float, float, float, float]] = None
            for wb in cands:
                j = id_to_idx.get(id(wb), -1)
                if j < 0 or j == i:
                    continue
                bsx, bsz = float(wb["start"][0]), float(wb["start"][1])
                bex, bez = float(wb["end"][0]), float(wb["end"][1])
                bdx, bdz = bex - bsx, bez - bsz
                len_b = math.hypot(bdx, bdz)
                if len_b < 0.05:
                    continue
                bux, buz = bdx / len_b, bdz / len_b
                # Non-collinear only: never bridge a collinear doorway or hallway opening!
                det = ux * (-buz) - uz * (-bux)
                if abs(det) < 0.25:
                    continue
                thick_b = float((wb.get("assembly") or {}).get("thicknessMm", 116)) / 1000.0
                max_reach = min(0.24, (thick_a + thick_b) * 0.65 + 0.035)
                rx, rz = bsx - px, bsz - pz
                t_ray = (rx * (-buz) - rz * (-bux)) / det
                t_seg_m = (ux * rz - uz * rx) / det
                if not (0.002 < t_ray <= max_reach):
                    continue
                # Allow slight L-corner overshoot on B (when both walls stopped at each other's face)
                if -max_reach <= t_seg_m <= len_b + max_reach:
                    if best is None or t_ray < best[0]:
                        best = (t_ray, j, t_seg_m, len_b, bux, buz)

            if best is not None:
                t_ray, j, t_seg_m, len_b, bux, buz = best
                ix = round(px + ux * t_ray, 3)
                iz = round(pz + uz * t_ray, 3)
                if ep_key == "start":
                    _shift_start(wa, [ix, iz], t_ray)
                else:
                    wa["end"] = [ix, iz]
                closed += 1
                # If L-corner where B also stopped short, extend B to the exact same corner!
                wb = draft_walls[j]
                if t_seg_m < -0.002:
                    _shift_start(wb, [ix, iz], abs(t_seg_m))
                    closed += 1
                elif t_seg_m > len_b + 0.002:
                    wb["end"] = [ix, iz]
                    closed += 1

    return closed


MAX_PLACED_ITEMS = 300          # the editor holds no more
SERVICE_REACH_M = 0.9           # a point is drawn beside the wall it is on


def _wall_point(walls: Sequence[Mapping[str, Any]], x: float, z: float, height_m: float) -> Optional[dict[str, Any]]:
    """The spot on the nearest wall for a point drawn beside it, on the side it is drawn and clear of doors and windows."""
    best: Optional[tuple[float, dict[str, Any]]] = None
    for wall in walls:
        (x0, z0), (x1, z1) = wall["start"], wall["end"]
        long = math.hypot(x1 - x0, z1 - z0)
        if long < 0.25 or height_m > float(wall.get("heightM") or 0.0) - 0.1:
            continue
        ux, uz = (x1 - x0) / long, (z1 - z0) / long
        along = min(long - 0.09, max(0.09, (x - x0) * ux + (z - z0) * uz))
        for o in wall.get("openings") or ():
            low, high = float(o["offsetM"]), float(o["offsetM"]) + float(o["widthM"])
            sill = float(o.get("sillHeightM") or 0.0)
            if low - 0.09 < along < high + 0.09 and sill - 0.07 < height_m < sill + float(o["heightM"]) + 0.07:
                along = low - 0.1 if along - low < high - along else high + 0.1      # beside the opening, not in it
        if not 0.05 <= along <= long - 0.05:
            continue
        px, pz = x0 + ux * along, z0 + uz * along
        off = math.hypot(x - px, z - pz)
        if off > SERVICE_REACH_M or best is not None and off >= best[0]:
            continue
        side = 1 if (x - px) * uz - (z - pz) * ux >= 0 else -1
        best = off, {"hostId": f"draft-wall:{wall['proposalId']}", "target": "wall", "point": [round(px, 3), round(height_m, 3), round(pz, 3)],
                     "normal": [round(uz * side, 6), 0, round(-ux * side, 6)], "side": side, "anchor": {"kind": "wall", "offsetM": round(along, 3)}}
    return best[1] if best else None


OVERHEAD_MIDDLE_M = 1.86              # a 720 mm cupboard from 1,500 mm up, 600 mm clear of the benchtop
_CUPBOARD_WIDTHS_MM = (900, 600, 300)


def _cupboards_along(lo: float, hi: float) -> list[tuple[float, int]]:
    """The cupboards that fill a run: the middle of each and its width in millimetres, with what is left over shared at both ends."""
    left, wides = round((hi - lo) * 1000.0) + 20, []
    for w in _CUPBOARD_WIDTHS_MM:
        while left >= w:
            wides.append(w)
            left -= w
    at, out = (lo + hi - sum(wides) / 1000.0) / 2.0, []
    for w in wides:
        out.append((at + w / 2000.0, w))
        at += w / 1000.0
    return out


def _opening_behind(walls: Sequence[Mapping[str, Any]], hit: Mapping[str, Any], wide_mm: int, low: float, high: float) -> bool:
    wall = next(w for w in walls if hit["hostId"] == f"draft-wall:{w['proposalId']}")
    a, z = hit["anchor"]["offsetM"] - wide_mm / 2000.0, hit["anchor"]["offsetM"] + wide_mm / 2000.0
    return any(float(o["offsetM"]) < z - 0.02 and float(o["offsetM"]) + float(o["widthM"]) > a + 0.02
               and float(o.get("sillHeightM") or 0.0) < high and float(o.get("sillHeightM") or 0.0) + float(o["heightM"]) > low for o in wall.get("openings") or ())


def source_wall_height_mm(page_result: Mapping[str, Any]) -> float | None:
    """The wall height read for this plan or typed in for it. Without one its walls cannot stand in 3D."""
    he = (page_result.get("residential_review") or {}).get("heights_evidence") or {}
    high = he.get("ceiling_height_mm") or he.get("plate_height_mm") or page_result.get("authenticated_ceiling_height_mm")     # or printed in the rooms
    return float(high) if isinstance(high, (int, float)) and high > 0 else None


# Owner's rule, 1 January 2027: a plan that prints no wall height stands in 3D at this one, marked as assumed. The take-off never measures with it.
ASSUMED_3D_WALL_HEIGHT_MM = 2400.0
ASSUMED_3D_WALL_HEIGHT = "assumed_standard_wall_height"
WALL_AREA_RATE_KEYS = ("external_facade_cladding", "internal_walls_dry_plasterboard", "insulation_wall_batts")


def assumed_wall_height_message(pages: Sequence[Mapping[str, Any]]) -> str:
    """Which of these plans stand in 3D at the assumed wall height, and how to put in the real one. Empty when none."""
    bare = [int(p.get("page_index", 0)) + 1 for p in pages if source_wall_height_mm(p) is None]
    if not bare:
        return ""
    return (f"No wall height was found for PDF page{'s' if len(bare) > 1 else ''} {', '.join(map(str, bare))}, so the 3D walls there are an assumed {ASSUMED_3D_WALL_HEIGHT_MM:,.0f} mm high. "
            "The take-off does not use this height. If the walls are another height, answer the ceiling height question on the review screen, press \"Use these answers\", then publish.")


def build_vr_editable_design_from_ordered_geometry(
    page_result: Mapping[str, Any],
    manifest: Mapping[str, Any],
    *,
    user_confirmed_wall_height_mm: Optional[float] = None,
    include_authenticated_fixtures: bool = True,
) -> dict[str, Any]:
    """Emit a schema-valid ``planreader-local-vr-review`` (v1) full 3D house for vr-editor (AG18, AG19, T67-T71).

    Never silently fabricates unsupported wall heights or roof pitches (AG19):
    - Uses authenticated ceiling/plate height (or explicit user_confirmed_wall_height_mm), else the owner's 2,400 mm, named as assumed.
    - Sets shell roof mode to 'off' if neither pitch nor flat-roof evidence exists.
    - Auto-places authenticated bathroom/kitchen/laundry fixtures & ceiling downlights strictly inside rooms.
    """
    ev = page_result.get("residential_review") or {}
    he = ev.get("heights_evidence") or {}
    if (src_wall_h_mm := source_wall_height_mm(page_result)) is not None:
        wall_h_mm = src_wall_h_mm
        height_authority = "user_confirmed_nominal_height" if he.get("ceiling_height_basis") == "entered_by_the_estimator" else "authenticated_source_height"
    elif isinstance(user_confirmed_wall_height_mm, (int, float)) and 1800.0 <= float(user_confirmed_wall_height_mm) <= 6000.0:
        wall_h_mm = float(user_confirmed_wall_height_mm)
        height_authority = "user_confirmed_nominal_height"
    else:
        wall_h_mm = ASSUMED_3D_WALL_HEIGHT_MM
        height_authority = ASSUMED_3D_WALL_HEIGHT

    wall_h_m = round(max(1.8, min(6.0, wall_h_mm / 1000.0)), 4)
    head_h_mm = he.get("joinery_head_height_mm") or he.get("door_head_height_mm")
    if isinstance(head_h_mm, (int, float)) and 1800.0 <= float(head_h_mm) <= wall_h_mm - 50.0:
        default_door_h_m = round(float(head_h_mm) / 1000.0, 4)
    else:
        default_door_h_m = round(min(2.04, max(1.80, wall_h_m - 0.20)), 4)

    roof_ext = ev.get("roof_and_exterior") or {}
    roof_info = roof_ext.get("roof_and_drainage") or roof_ext.get("roof") or {}
    ext_fin = roof_ext.get("external_finishes") or {}
    complete_trades = ev.get("complete_trades") or {}
    slab_info = complete_trades.get("slab_and_siteworks") or complete_trades.get("slab_footings_siteworks") or {}

    cladding_text = str(ext_fin.get("primary_cladding_system") or ext_fin.get("primary_cladding") or "").lower()
    if "brick" in cladding_text:
        ext_profile, ext_thick = "brick-veneer-timber", 253
    elif "block" in cladding_text or "masonry" in cladding_text:
        ext_profile, ext_thick = "blockwork", 190
    else:
        ext_profile, ext_thick = "external-timber", 140
    # A house with brick named on it may be mostly light-clad: the drawn thickness at its outside openings says which it is.
    outside_ids = {str(o.get("opening_id")) for o in (ev.get("opening_completeness_audit") or {}).get("openings") or () if o.get("wall_location") == "external"}
    drawn_thick = sorted(float(o["wall_thickness_mm"]) for o in page_result.get("openings") or ()
                         if isinstance(o, Mapping) and str(o.get("opening_id")) in outside_ids and o.get("wall_thickness_mm"))
    if len(drawn_thick) >= 4 and drawn_thick[len(drawn_thick) // 2] < LIGHT_WALL_BELOW_MM:
        ext_profile, ext_thick = "external-timber", 140

    scope = dict(manifest["scope"])
    source_key = json.dumps(
        [
            scope["workspaceId"],
            scope["projectId"],
            scope["documentId"],
            scope["revisionId"],
            scope["snapshotId"],
            scope["sourceSha256"],
            scope["modelRevision"],
        ],
        separators=(",", ":"),
    )

    room_entries, env, scale_m, ox, oy = _extract_rooms_and_origin(page_result)
    if env is not None and ext_thick / 2000.0 > OUTER_WALL_INSET_M and _traced_outer_wall_m(page_result, room_entries, scale_m) is not None:
        further = env.buffer(OUTER_WALL_INSET_M - ext_thick / 2000.0, join_style=2)                  # a thicker wall's middle stands further in
        env = further if further.geom_type == "Polygon" and not further.is_empty else env
    ext_ring = _clean_simple_ring_m(env, ox=ox, oy=oy, simplify_tol_m=0.14, min_edge_m=0.22) if env is not None else None
    ext_ring = _without_slopes_over_jogs(ext_ring, env, ox=ox, oy=oy) if ext_ring else ext_ring
    direct_cad_segs = page_result.get("structural_wall_segments_pdf_pts") or ()
    _res_rev = page_result.get("residential_review") if isinstance(page_result.get("residential_review"), Mapping) else {}
    source_fx = page_result.get("source_fixtures_and_electrical") or _res_rev.get("source_fixtures_and_electrical") or {}
    _floors_under_fittings(room_entries, source_fx.get("floor_fixtures") or (), scale_m)
    if direct_cad_segs:
        from pb_residential_wall_segments import without_breakfast_bars
        direct_cad_segs = without_breakfast_bars(direct_cad_segs, page_result.get("regions") or (), source_fx.get("floor_fixtures") or (), scale_m * 1000.0)
    internal_segs = _extract_internal_wall_segments_m(room_entries, ext_ring or (), ox=ox, oy=oy)
    using_direct_cad_walls = False
    if direct_cad_segs:
        drawn_segs = _extract_internal_walls_from_direct_cad_segments(
            direct_cad_segs,
            ext_ring or (),
            env,
            scale_m=scale_m,
            ox=ox,
            oy=oy,
        )
        # Drawn wall bars are often only part of the walls (outlined plans give a handful for a whole house). They replace
        # the walls around the rooms only when they account for them; otherwise whole rooms would lose their walls and doors.
        around_rooms = sum(math.dist(a, b) for a, b in internal_segs)
        if sum(math.dist(a, b) for a, b in drawn_segs) >= DIRECT_WALL_MIN_SHARE * around_rooms:
            missed = _without_open_gaps(_not_yet_walled(internal_segs, drawn_segs), source_fx.get("open_gaps_pdf_pts") or (),
                                        [o for o in page_result.get("openings") or () if isinstance(o, Mapping)], scale_m=scale_m, ox=ox, oy=oy)
            internal_segs, using_direct_cad_walls = [*drawn_segs, *missed], True
    if not using_direct_cad_walls:
        # too few drawn bars to go by alone, but one that starts at a wall and stands on none yet is a wall inside an open room
        bars = _extract_internal_walls_from_direct_cad_segments(
            [w for w in direct_cad_segs if 60.0 <= float(w.get("thickness_mm") or 0.0) <= 160.0], ext_ring or (), env, scale_m=scale_m, ox=ox, oy=oy)
        ring = list(zip(ext_ring or (), (*(ext_ring or ())[1:], *(ext_ring or ())[:1])))
        standing = [LineString(w) for w in (*internal_segs, *ring)]
        internal_segs = [*internal_segs, *(w for w in _not_yet_walled(bars, [*internal_segs, *ring]) if math.dist(*w) >= 0.7
                                           and any(line.distance(Point(*q)) < 0.25 for line in standing for q in w))]
        internal_segs = [*internal_segs, *_walls_inside_rooms(room_entries, internal_segs, ext_ring or (), _slots_in_floors(room_entries, ox, oy), ox=ox, oy=oy)]
    internal_segs = _without_fittings_and_leaves(internal_segs, room_entries, source_fx.get("floor_fixtures") or (),
                                                 [o for o in page_result.get("openings") or () if isinstance(o, Mapping)], scale_m=scale_m, ox=ox, oy=oy)
    filled = [Polygon([(float(x) * scale_m - ox, float(y) * scale_m - oy) for x, y in q]).buffer(0) for q in source_fx.get("filled_walls_pdf_pts") or () if len(q) >= 4]
    if filled:
        inside = _walls_inside_rooms(room_entries, internal_segs, ext_ring or (), [unary_union(filled)], ox=ox, oy=oy)
        every = [LineString(w) for w in (*internal_segs, *inside, *zip(ext_ring or (), (*(ext_ring or ())[1:], *(ext_ring or ())[:1])))]
        # one that touches no other wall and runs along an island is the island's own back
        alone = [w for w in inside if sum(line.distance(LineString(w)) < 0.3 for line in every) < 2]
        backs = [w for w in alone if w not in _without_fittings_and_leaves(alone, room_entries, source_fx.get("floor_fixtures") or (), (), scale_m=scale_m, ox=ox, oy=oy)]
        internal_segs = [*internal_segs, *(w for w in inside if w not in backs)]

    draft_walls: list[dict[str, Any]] = []
    # 1. Closed exterior wall ring -> drives connectedDraftShell (slab + pitched roof + eaves + fascia + gutters!)
    if ext_ring:
        n_ext = len(ext_ring)
        for i in range(n_ext):
            a = ext_ring[i]
            b = ext_ring[(i + 1) % n_ext]
            draft_walls.append({
                "scopeKey": source_key,
                "proposalId": f"design-ext-wall-{i + 1:03d}",
                "levelId": "level-1",
                "start": [a[0], a[1]],
                "end": [b[0], b[1]],
                "heightM": wall_h_m,
                "assembly": {
                    "profile": ext_profile,
                    "thicknessMm": ext_thick,
                    "exteriorSide": "right",
                    "sourceRole": "exterior",
                },
                "openings": [],
            })

    # 2. Internal partition walls
    for i, (a, b) in enumerate(internal_segs):
        if len(draft_walls) >= 490:
            break
        draft_walls.append({
            "scopeKey": source_key,
            "proposalId": f"design-int-wall-{i + 1:03d}",
            "levelId": "level-1",
            "start": [round(a[0], 3), round(a[1], 3)],
            "end": [round(b[0], 3), round(b[1], 3)],
            "heightM": wall_h_m,
            "assembly": {
                "profile": "internal-timber",
                "thicknessMm": 116,
                "exteriorSide": "left",
                "sourceRole": "internal",
            },
            "openings": [],
        })

    # 3. Host every authenticated door, window, and open passage onto its physical 3D wall
    oa = ev.get("opening_completeness_audit") or {}
    drawn_by_id = {str(o.get("opening_id")): o for o in page_result.get("openings") or () if isinstance(o, Mapping) and o.get("hinge_pdf_pts")}
    openings = [
        {**o, **{k: drawn_by_id[str(o.get("opening_id"))].get(k) for k in ("hinge_pdf_pts", "open_leaf_end_pdf_pts")}}
        if str(o.get("opening_id")) in drawn_by_id else o
        for o in oa.get("openings") or ()
    ]
    _carry_walls_across_end_openings(draft_walls, openings, scale_m=scale_m, ox=ox, oy=oy)
    opening_counts = _project_openings_onto_draft_walls(
        draft_walls,
        openings,
        scale_m=scale_m,
        ox=ox,
        oy=oy,
        wall_h_m=wall_h_m,
        default_door_h_m=default_door_h_m,
    )
    _cavity_doors_on_one_wall_with_their_pockets(draft_walls)

    # Recover source-boundary tails only after hosting all existing openings.
    # Existing wall identities and the opening assignments are never reselected.
    recovered_tails = []
    if (not using_direct_cad_walls) and (not opening_counts["unhosted"]):
        recovered_tails = _recover_uncovered_partition_tails(room_entries, ext_ring or (), draft_walls, ox=ox, oy=oy)
    added_tail_count = 0
    for a,b in recovered_tails:
        if len(draft_walls) >= 490:
            break
        draft_walls.append({
            "scopeKey": source_key,
            "proposalId": f"design-int-tail-{added_tail_count + 1:03d}",
            "levelId": "level-1",
            "start": [round(a[0],3),round(a[1],3)],
            "end": [round(b[0],3),round(b[1],3)],
            "heightM": wall_h_m,
            "assembly": {"profile": "internal-timber","thicknessMm":116,"exteriorSide":"left","sourceRole":"internal"},
            "openings": [],
        })
        added_tail_count += 1

    # 3c. Thickness-aware L/T/angled wall junction closure (AG-R09 + AG-R15 WallSpatialIndex)
    closed_junction_gaps = _close_wall_junction_gaps(draft_walls)

    # 4. Room-polygon Ceilings + Raked profiles + Per-Room PBR Floor Finishes
    draft_ceilings: list[dict[str, Any]] = []
    raked_ceiling_count = 0
    floor_finish_rooms = 0
    living = [e for e in room_entries if e.get("floor_finish") and re.search(r"LIVING|FAMILY|KITCHEN|DINING|MEALS", str(e.get("display_name") or ""), re.I)]
    open_plan_finish = max(living, key=lambda e: e["poly_m"].area)["floor_finish"] if living else None
    from shapely.affinity import translate

    own_ceiling_m = {str(r.get("region_id")): float(r["wall_height_m"]) for r in (((ev.get("unified_nine_trade_takeoff") or {}).get("measurements") or {}).get("wall_measurements") or {}).get("rooms") or ()
                     if r.get("wall_height_basis") == "printed_in_the_room" and r.get("wall_height_m")}
    lined = _without_drawn_line_slits([e["poly_m"] for e in room_entries], CEILING_SLIT_M)     # a ceiling runs over a short nib wall
    lined, cupboards = _ceilings_up_to_the_walls([translate(p, -ox, -oy) for p in lined], draft_walls, ext_ring or ())
    lined = [translate(p, ox, oy) for p in (*lined, *cupboards)]
    pieces = [(idx, part, entry, piece) for idx, entry in enumerate([*room_entries, *({"display_name": "Cupboard"} for _ in cupboards)])
              if not _outdoors(entry) and not entry.get("open_to_sky") for part, piece in enumerate(_without_holes(lined[idx]))]
    for idx, part, entry, piece in pieces:
        entry = dict(entry, poly_m=piece)
        ring = _closest_simple_ring_m(entry["poly_m"], ox=ox, oy=oy)
        if not ring:
            # Safe fallback: inscribed axis-aligned rectangle strictly inside bounds if polygon had micro-spikes
            bx0, by0, bx1, by1 = entry["poly_m"].bounds
            rx0, rz0 = round(float(bx0) - ox, 3), round(float(by0) - oy, 3)
            rx1, rz1 = round(float(bx1) - ox, 3), round(float(by1) - oy, 3)
            if (rx1 - rx0) >= 0.25 and (rz1 - rz0) >= 0.25:
                cand_ring = [(rx0, rz0), (rx1, rz0), (rx1, rz1), (rx0, rz1)]
                if _ring_passes_vr_outline_area(cand_ring):
                    ring = cand_ring
        if not ring:
            continue
        xs = [p[0] for p in ring]
        zs = [p[1] for p in ring]
        x0, x1 = min(xs), max(xs)
        z0, z1 = min(zs), max(zs)
        if (x1 - x0) < 0.20 or (z1 - z0) < 0.20:
            continue
        ceil_item: dict[str, Any] = {
            "scopeKey": source_key,
            "proposalId": f"design-ceiling-{idx + 1:03d}" + (f"-{part + 1}" if part else ""),
            "levelId": "level-1",
            "start": [round(x0, 3), round(z0, 3)],
            "end": [round(x1, 3), round(z1, 3)],
            "heightM": round(min(wall_h_m, own_ceiling_m.get(str(entry.get("region_id")), wall_h_m)), 4),
            "polygon": [[p[0], p[1]] for p in ring],
        }
        if entry.get("floor_finish"):
            floor_finish_rooms += 1
        if shown := entry.get("floor_finish") or _finish_shown(entry, open_plan_finish):
            ceil_item["previewFloorFinish"] = shown
        if entry.get("ceiling_profile") == "raked":
            pitch_deg = entry.get("ceiling_pitch_deg") or roof_info.get("main_pitch_degrees") or roof_info.get("pitch_degrees") or 12.0
            span_x, span_z = x1 - x0, z1 - z0
            axis = "z" if span_z >= span_x else "x"
            span = max(span_x, span_z)
            rise_m = round(min(4.5, max(0.20, span * 0.5 * math.tan(math.radians(float(pitch_deg))))), 3)
            high = "max"
            if way := entry.get("ceiling_falls"):                # the arrow on the plan says which way it falls
                axis = "z" if way in ("top", "bottom") else "x"
                rise_m = round(min(4.5, max(0.05, (span_z if axis == "z" else span_x) * math.tan(math.radians(float(pitch_deg))))), 3)
                high = "max" if way in ("top", "left") else "min"
            if wall_h_m + rise_m <= 19.5:
                ceil_item["profile"] = {"kind": "raked", "axis": axis, "riseM": rise_m, "highSide": high}
                raked_ceiling_count += 1
        draft_ceilings.append(ceil_item)

    # 5. Concrete House Slab + Authenticated Roof Mode (AG19: never invent unsupported roof pitch/type)
    raw_slab_mm = slab_info.get("documented_concrete_thickness_mm") or slab_info.get("slab_thickness_mm")
    if isinstance(raw_slab_mm, (int, float)) and raw_slab_mm > 0:
        slab_mm = int(round(max(50.0, min(600.0, float(raw_slab_mm)))))
        slab_authority = "documented"
    else:
        slab_mm = 100
        slab_authority = "provisional_nominal"

    raw_pitch = roof_info.get("main_pitch_degrees") or roof_info.get("pitch_degrees")
    roof_said = roof_info.get("roof_entered") or {}                # what the estimator answered, where the drawings show no roof
    gable_evidenced = bool((roof_info.get("gables") or {}).get("gable_evidenced"))
    if isinstance(raw_pitch, (int, float)) and 5.0 <= float(raw_pitch) <= 60.0:
        roof_pitch: Optional[float] = round(float(raw_pitch), 2)
        roof_mode = "gable"
        roof_authority = "entered_by_the_estimator" if "pitch_deg" in roof_said else "authenticated_pitch"
    elif isinstance(raw_pitch, (int, float)) and 0.0 <= float(raw_pitch) < 5.0:
        roof_pitch = 15.0  # readShell requires pitchDeg in [5..60] even for flat
        roof_mode = "flat"
        roof_authority = "entered_by_the_estimator" if "pitch_deg" in roof_said else "authenticated_flat_or_low_pitch"
    elif gable_evidenced:
        roof_pitch = 22.0
        roof_mode = "gable"
        roof_authority = "gable_evidenced_pitch_unprinted"
    else:
        roof_pitch = 15.0
        roof_mode = "off"
        roof_authority = "unresolved_no_fabricated_roof"

    slabs: list[dict[str, Any]] = []
    if env is not None and not ext_ring:
        minx, miny, maxx, maxy = env.bounds
        w_m = round(min(100.0, max(0.5, float(maxx - minx))), 3)
        d_m = round(min(100.0, max(0.5, float(maxy - miny))), 3)
        slabs.append({
            "id": "design-house-slab-1",
            "kind": "house",
            "levelId": "level-1",
            "x": 0.0,
            "z": 0.0,
            "widthM": w_m,
            "depthM": d_m,
            "topM": 0.0,
            "thicknessMm": slab_mm,
            "finish": "plain",
        })

    shell: dict[str, Any] = {
        "roof": roof_mode,
        "pitchDeg": roof_pitch,
        "slabMm": slab_mm,
        "slabEnabled": True,
    }

    printed = {float(o["pitch_degrees"]) for o in (ev.get("ceiling_features") or {}).get("pitch_observations") or () if o.get("pitch_degrees")}
    reading = roof_info.get("roof_plan_reading")
    planned = _planned_roof(reading, ext_ring or (), wall_h_m, ox, oy)
    if planned:
        planned.hang(draft_ceilings)
        shell["roof"] = "off"                                    # the sections are the roof
        roof_authority = "slopes_traced_on_the_roof_plan"
    elif roof_mode == "gable" and (split := _split_roof(draft_ceilings, ext_ring or (), sorted(printed), wall_h_m)):
        shell["roofOptions"] = {**ROOF_TRIM, **split}
        # the sloping ceilings hang under one roof plane, so a room set back from the low outside wall starts higher
        near = split["sections"][0]
        k, climb = (1 if near["ridge"] == "x" else 0), math.tan(math.radians(near["pitch"]))
        for item in draft_ceilings:
            if (item.get("profile") or {}).get("kind") == "raked":
                item["heightM"] = round(wall_h_m + max(0.0, float(item["start"][k]) - near["xz"[k]]) * climb, 3)
        shell["roof"] = "off"                                    # sections stand in for the editor's one roof over the whole outline
        roof_authority = "two_printed_pitches_meeting_where_the_sloping_ceilings_top_out"

    raised = _walls_up_to_raked_ceilings(draft_walls, draft_ceilings)
    if shell["roof"] == "gable" and ext_ring:
        # the editor sits its one roof on the highest outside wall, so those stay at the plate and the gable walls close the rest
        outside = {w["proposalId"] for w in draft_walls if (w.get("assembly") or {}).get("sourceRole") == "exterior"}
        raised = [w for w in draft_walls if w["proposalId"] in outside] + _walls_up_to_raked_ceilings(
            [w for w in draft_walls if w["proposalId"] not in outside], draft_ceilings)
        shell["roofOptions"] = {**ROOF_TRIM, "gables": _gable_walls(ext_ring, wall_h_m, float(roof_pitch))}
    draft_walls = raised
    if not planned and not shell.get("roofOptions", {}).get("sections") and roof_said.get("shape") in ("hip", "skillion", "flat"):
        slope = {"flat": 2.0, "skillion": 5.0, "hip": 22.5}[roof_said["shape"]] if not raw_pitch else float(raw_pitch)
        if roofs := _hipped_roofs(draft_walls, ["level-1"], slope, _eave_of(page_result), kind=roof_said["shape"]):
            shell.update(roof="off", roofOptions=roofs)
            roof_mode, roof_authority = roof_said["shape"], "entered_by_the_estimator"
    elif not planned and shell["roof"] == "off" and roof_said.get("shape") == "gable" and ext_ring and not shell.get("roofOptions"):
        roof_mode, roof_pitch, roof_authority = "gable", 22.5, "entered_by_the_estimator"                     # the shape is known and the slope is not
        shell.update(roof="gable", pitchDeg=22.5, roofOptions={**ROOF_TRIM, "gables": _gable_walls(ext_ring, wall_h_m, 22.5)})
    high_windows = ((ev.get("unified_nine_trade_takeoff") or {}).get("high_windows")) or ()
    high_windows_placed = _put_in_high_windows(draft_walls, high_windows, scale_m=scale_m, ox=ox, oy=oy)
    if planned:
        shell["roofOptions"] = {**ROOF_TRIM, "sections": _eaves_over_walls(planned.sections(), draft_walls)}         # the editor closes the walls up to it
        posts, outdoor_slabs, beams = _outdoor_floors_and_posts(reading.get("covered_outside") or (), planned, draft_walls, ox=ox, oy=oy, slab_mm=slab_mm)
        shell["roofOptions"].update(posts=posts, beams=beams)
        slabs += outdoor_slabs

    # 5b. Rooms whose printed floor level is below the rest of the house: their floor and the walls round them go down to it
    from pb_residential_floor_levels import room_floor_drops, walls_down_to_their_floors

    regions_read = ev.get("resolved_regions") or (ev.get("fixture_subregion_consolidation") or {}).get("consolidated_regions") or page_result.get("regions") or ()
    drops = room_floor_drops(regions_read, page_result.get("openings") or (), page_result.get("ocr_words") or (), mm_per_pt=scale_m * 1000.0)
    low_floors: list[tuple[Polygon, float]] = []
    if drops and len(draft_walls) < 480:
        from shapely.affinity import translate as _moved

        standing = [(_moved(e["poly_m"], -ox, -oy), drops.get(e["region_id"], 0.0)) for e in room_entries if not _outdoors(e)]
        low_floors = [(p, d) for p, d in standing if d]
        draft_walls = walls_down_to_their_floors(draft_walls, standing)
        for item in draft_ceilings:
            shape = Polygon(item["polygon"]).buffer(0)
            over = max(standing, key=lambda s: s[0].intersection(shape).area, default=None)
            if over and over[1] and over[0].intersection(shape).area >= 0.5 * shape.area:
                item["floorDropM"] = over[1]
        for slab in slabs:                                      # a patio at house level stands on the lower ground round it
            slab["thicknessMm"] = int(min(600, slab["thicknessMm"] + 1000 * max((d for _p, d in low_floors), default=0.0)))

    _mark_doors_without_a_track(draft_walls)
    # 6. Source-first exact cabinetry, plumbing fixtures, ceiling lights, ceiling fans & smoke alarms
    placed_items: list[dict[str, Any]] = []
    placed_fixtures = 0
    placed_downlights = placed_wall_services = services_not_placed = 0
    fixtures_outside = 0
    src_floor_fx: list[Mapping[str, Any]] = list(source_fx.get("floor_fixtures") or ())
    src_ceil_fx: list[Mapping[str, Any]] = list(source_fx.get("ceiling_fixtures") or ())

    def _find_ceiling_host_for_xz(wx: float, wz: float) -> Optional[dict[str, Any]]:
        if not draft_ceilings:
            return None
        best_c: Optional[dict[str, Any]] = None
        best_d = 1e9
        here = Point(wx, wz)
        for c in draft_ceilings:
            d = Polygon(c["polygon"]).distance(here)
            if d < best_d:
                best_d = d
                best_c = c
        return best_c if best_d <= 0.15 else None          # a light drawn off the ceilings stays off the model

    if include_authenticated_fixtures and draft_ceilings:
        # 6A. Place exact source-evidenced floor cabinetry & plumbing fixtures (from CAD floor plan)
        parent_benches: dict[str, list[tuple[Any, dict[str, Any]]]] = {}
        # Place floor-hosted items first so worktop-hosted items (cooktop, kitchen sink) can attach to them
        floor_first = [f for f in src_floor_fx if not f.get("host_kind") and f.get("kind") != "overhead_cupboard"]
        worktop_next = [f for f in src_floor_fx if f.get("host_kind")]
        floors = [env] if env is not None else [e["poly_m"] for e in room_entries]        # a bench or vanity is drawn out of its room's floor
        dry_rooms = [e["poly_m"] for e in room_entries if e["role"] != "unclassified_enclosed_region" and not _WET_ROOM_NAME_RE.search(e["display_name"])]
        for fi, fx in enumerate(floor_first):
            wx = round(float(fx["cx_pt"]) * scale_m - ox, 3)
            wz = round(float(fx["cy_pt"]) * scale_m - oy, 3)
            fb = fx.get("bounds_pt") or ()
            if fx.get("kind") in _BATHROOM_KINDS and len(fb) == 4:
                middle = Point((fb[0] + fb[2]) * scale_m / 2.0, (fb[1] + fb[3]) * scale_m / 2.0)
                if fx.get("source") != "drawn" and any(p.contains(middle) for p in dry_rooms):
                    continue                                # robe shelves drawn like a shower tray
            if min(p.distance(Point(wx + ox, wz + oy)) for p in floors) > 0.10:
                fixtures_outside += 1                       # not standing in the house: never drawn out in the yard
                continue
            pid = f"src-fx-{fi + 1:03d}"
            kind = str(fx.get("kind") or "")
            item_entry: dict[str, Any] = {
                "id": pid,
                "itemId": str(fx["item_id"]),
                "hostId": "draft-floor:level-1",
                "target": "floor",
                "point": [wx, 0.002, wz],
                "normal": [0, 1, 0],
                "side": 1,
                "turn": int(fx.get("turn", 0)) % 4,
            }
            if down := next((d for p, d in low_floors if p.contains(Point(wx, wz))), 0.0):
                item_entry["point"][1] = round(0.002 - down, 3)
            pieces = _sized_for_editor(item_entry, fx)
            placed_items += pieces
            placed_fixtures += 1
            if kind in ("kitchen_island", "kitchen_bench", "vanity", "laundry_cabinet"):
                for piece in pieces:
                    parent_benches.setdefault(kind, []).append((fx.get("bench"), piece))

        for wi, fx in enumerate(worktop_next):
            hk = str(fx.get("host_kind") or "")
            if not parent_benches.get(hk):
                continue
            wx = round(float(fx["cx_pt"]) * scale_m - ox, 3)
            wz = round(float(fx["cy_pt"]) * scale_m - oy, 3)
            under = [b for number, b in parent_benches[hk] if number == fx.get("bench")] or [b for _number, b in parent_benches[hk]]
            parent = min(under, key=lambda b: math.hypot(b["point"][0] - wx, b["point"][2] - wz))
            parent_pid = parent["id"]
            turn = int(fx.get("turn", 0)) % 4
            on_top = _point_on_worktop(parent, wx, wz, turn, fx)
            item_entry = {
                "id": f"src-wt-{wi + 1:03d}",
                "itemId": str(fx["item_id"]),
                "hostId": f"worktop:{parent_pid}",
                "target": "worktop",
                "point": on_top,
                "normal": [0, 1, 0],
                "side": 1,
                "turn": (turn - int(parent.get("turn", 0))) % 4,
            }
            # the editor sizes floor items only; a benchtop fitting keeps its catalogue size
            placed_items.append(item_entry)
            placed_fixtures += 1

        # Overhead cupboards hang on the wall behind their bench, in the widths they are made, and leave any window clear
        for oi, fx in enumerate(f for f in src_floor_fx if f.get("kind") == "overhead_cupboard" and not f.get("angle_deg")):
            x0, y0, x1, y1 = (float(v) * scale_m for v in fx["bounds_pt"])
            up = fx.get("wall_side") in ("west", "east")
            lo, hi = (y0 - oy, y1 - oy) if up else (x0 - ox, x1 - ox)
            back = {"north": y0 - oy, "south": y1 - oy, "west": x0 - ox, "east": x1 - ox}[str(fx["wall_side"])] + (0.05 if fx["wall_side"] in ("north", "west") else -0.05)
            for n, (middle, wide) in enumerate(_cupboards_along(lo, hi)):
                wx, wz = (back, middle) if up else (middle, back)
                hit = _wall_point(draft_walls, wx, wz, OVERHEAD_MIDDLE_M)
                if hit is None or len(placed_items) >= MAX_PLACED_ITEMS or abs(hit["normal"][0 if up else 2]) < 0.99 or math.hypot(hit["point"][0] - wx, hit["point"][2] - wz) > 0.35:
                    continue
                if abs((hit["point"][2] if up else hit["point"][0]) - middle) > 0.03 or _opening_behind(draft_walls, hit, wide, OVERHEAD_MIDDLE_M - 0.36, OVERHEAD_MIDDLE_M + 0.36):
                    continue
                placed_items.append({"id": f"src-oh-{oi + 1:02d}-{n + 1}", "itemId": f"cabinets-overhead-cupboard-{wide}-mm-polar-white", "turn": 0, **hit})
                placed_fixtures += 1

        # 6B. Place exact source-evidenced ceiling electrical points (smoke alarms, downlights, ceiling fans, exhaust fans)
        for ei, cf in enumerate(src_ceil_fx):
            wx = round(float(cf["cx_pt"]) * scale_m - ox, 3)
            wz = round(float(cf["cy_pt"]) * scale_m - oy, 3)
            c_item = _find_ceiling_host_for_xz(wx, wz)
            if not c_item or len(placed_items) >= MAX_PLACED_ITEMS:
                services_not_placed += 1
                continue
            x0, z0 = c_item["start"]
            x1, z1 = c_item["end"]
            xf = round(min(0.95, max(0.05, (wx - x0) / max(x1 - x0, 0.1))), 3)
            zf = round(min(0.95, max(0.05, (wz - z0) / max(z1 - z0, 0.1))), 3)
            placed_items.append({
                "id": f"src-el-{ei + 1:03d}",
                "itemId": str(cf["item_id"]),
                "hostId": f"draft-ceiling:{c_item['proposalId']}",
                "target": "ceiling",
                "point": [wx, wall_h_m, wz],
                "normal": [0, -1, 0],
                "side": 1,
                "turn": 0,
                "anchor": {"kind": "ceiling", "xFraction": xf, "zFraction": zf},
            })
            placed_downlights += 1

        # 6C. Power points, switches and other points on the walls, where the electrical plan draws them. No light, fan or point is guessed into a room.
        for wi, ws in enumerate(source_fx.get("wall_services") or ()):
            hit = _wall_point(draft_walls, float(ws["cx_pt"]) * scale_m - ox, float(ws["cy_pt"]) * scale_m - oy, float(ws.get("height_mm") or 300.0) / 1000.0)
            if hit is None or len(placed_items) >= MAX_PLACED_ITEMS:
                services_not_placed += 1
                continue
            placed_items.append({"id": f"src-ws-{wi + 1:03d}", "itemId": str(ws["item_id"]), "turn": 0, **hit})
            placed_wall_services += 1

    raked_by_id = {x["proposalId"]: x for x in draft_ceilings if (x.get("profile") or {}).get("kind") == "raked"}
    for item in placed_items:                                    # lights and fans hang from the slope, not from the plate height
        if host := raked_by_id.get(str(item.get("hostId") or "").removeprefix("draft-ceiling:")):
            item["point"][1] = round(_raked_height(host, (item["point"][0], item["point"][2])), 3)

    return {
        "format": "planreader-local-vr-review",
        "schema": 1,
        "previewOnly": True,
        "commercialPublicationAllowed": False,
        "source": scope,
        "sourceKey": source_key,
        "geometry": {
            "walls": draft_walls,
            "ceilings": draft_ceilings,
            "designStoreys": [],
            "floorFinishRegions": [],
        },
        "services": [],
        "slabs": slabs,
        "shell": shell,
        "history": [],
        "future": [],
        "catalogue": {
            "items": placed_items,
            "history": [],
            "future": [],
        },
        "orderedGeometrySummary": {
            "heightAuthority": height_authority,
            "slabThicknessAuthority": slab_authority,
            "roofAuthority": roof_authority,
            **({"roofShapeEntered": roof_said["shape"]} if roof_said.get("shape") and not planned else {}),
            "exteriorWalls": len(ext_ring) if ext_ring else 0,
            "internalWalls": len(internal_segs) + added_tail_count,
            "recoveredPartitionTails": added_tail_count,
            "closedJunctionGaps": closed_junction_gaps,
            "doors": opening_counts["door"],
            "windows": opening_counts["window"],
            "passages": opening_counts["passage"],
            "unhostedOpenings": opening_counts["unhosted"],
            "unverifiedOpeningDimensions": sum(
                bool(op.get("widthUnverified") or op.get("heightUnverified") or op.get("sillUnverified"))
                for wall in draft_walls for op in wall.get("openings", ())
            ),
            "roomCeilings": len(draft_ceilings),
            "rakedCeilings": raked_ceiling_count,
            "roomFloorFinishes": floor_finish_rooms,
            "placedFixtures": placed_fixtures,
            "fixturesOutsideHouse": fixtures_outside,
            "placedDownlights": placed_downlights,
            "placedWallServices": placed_wall_services,
            "servicesNotPlaced": services_not_placed,
            "slabThicknessMm": slab_mm,
            "lowerFloors": len(low_floors),
            "roofMode": "split" if (shell.get("roofOptions") or {}).get("sections") else shell["roof"],
            "roofPitchDeg": shell["pitchDeg"] if roof_mode != "off" else None,
            "doorsCoveredOver": 0,
            # a point of the sheet lies in the model at point x metresPerPt - from
            "planFrames": [{"levelId": "level-1", "page": int(page_result.get("page_index") or 0), "metresPerPt": scale_m, "fromX": ox, "fromZ": oy}],
        },
    }


# ---------------------------------------------------------------------------
# T68 + AG20: Live VR Edit -> 17-Trade Takeoff & AUD Quote Recalculation
# ---------------------------------------------------------------------------
def _quantities_of_a_vr_draft(edited_vr_draft: Mapping[str, Any]) -> tuple[dict[str, float], dict[str, Any]]:
    """What an editor draft's own walls, ceilings, openings and placed items come to, by rate key."""
    geom = edited_vr_draft.get("geometry") or {}
    walls = geom.get("walls") or ()
    ceilings = geom.get("ceilings") or ()
    shell = edited_vr_draft.get("shell") or {}

    ext_run_m = 0.0
    int_run_m = 0.0
    ext_gross_m2 = 0.0
    int_gross_m2 = 0.0
    ext_op_deduct_m2 = 0.0
    int_op_deduct_m2 = 0.0
    door_count = 0
    window_count = 0
    architrave_lm = 0.0
    doorway_skirting_deduct_lm = 0.0

    for w in walls:
        s, e = w.get("start") or [0, 0], w.get("end") or [0, 0]
        L = math.hypot(float(e[0]) - float(s[0]), float(e[1]) - float(s[1]))
        H = float(w.get("heightM") or 0.0)
        H = (H + float(w.get("endHeightM") or H)) / 2.0
        is_ext = (w.get("assembly") or {}).get("sourceRole") == "exterior"
        if is_ext:
            ext_run_m += L
            ext_gross_m2 += L * H
        else:
            int_run_m += L
            int_gross_m2 += L * H * 2.0  # both faces of internal partition
        for op in w.get("openings") or ():
            ow = float(op.get("widthM") or 0.0)
            oh = float(op.get("heightM") or 0.0)
            kind = str(op.get("openingKind") or "")
            if is_ext:
                ext_op_deduct_m2 += ow * oh
            else:
                int_op_deduct_m2 += ow * oh * 2.0
            if kind == "door":
                door_count += 1
                doorway_skirting_deduct_lm += ow * (1.0 if is_ext else 2.0)
                architrave_lm += (2.0 * oh + ow) * (1.0 if is_ext else 2.0)
            elif kind == "window":
                window_count += 1
                architrave_lm += 2.0 * (ow + oh)

    floor_by_hint: dict[str, float] = {}
    total_ceil_m2 = 0.0
    total_floor_m2 = 0.0
    total_room_perim_m = 0.0
    for c in ceilings:
        poly_pts = c.get("polygon")
        if poly_pts and len(poly_pts) >= 3:
            p = Polygon(poly_pts)
            area = float(p.area)
            perim = float(p.length)
        else:
            s, e = c.get("start") or [0, 0], c.get("end") or [0, 0]
            w_m, d_m = abs(float(e[0]) - float(s[0])), abs(float(e[1]) - float(s[1]))
            area = w_m * d_m
            perim = 2.0 * (w_m + d_m)
        total_floor_m2 += area
        total_room_perim_m += perim
        prof = c.get("profile") or {}
        if prof.get("kind") == "raked" and float(prof.get("riseM") or 0.0) > 0:
            s, e = c.get("start") or [0, 0], c.get("end") or [0, 0]
            span = max(0.5, abs(float(e[0]) - float(s[0])) if prof.get("axis") == "x" else abs(float(e[1]) - float(s[1])))
            slope_factor = math.hypot(span, float(prof["riseM"])) / span
            total_ceil_m2 += area * slope_factor
        else:
            total_ceil_m2 += area
        hint = str(c.get("previewFloorFinish") or "standard").lower()
        floor_by_hint[hint] = floor_by_hint.get(hint, 0.0) + area

    # Count placed cabinetry, plumbing & electrical items from VR draft catalogue
    cat_items = (edited_vr_draft.get("catalogue") or {}).get("items") or ()
    cab_count = 0
    plumb_count = 0
    elec_count = 0
    for it in cat_items:
        iid = str(it.get("itemId") or "").lower()
        if iid.startswith("cabinets-"):
            cab_count += 1
        elif iid.startswith("bathroom-") or iid.startswith("tapware-"):
            plumb_count += 1
        elif iid.startswith("lights-") or iid.startswith("electrical-"):
            elec_count += 1

    ext_net_m2 = max(0.0, ext_gross_m2 - ext_op_deduct_m2)
    int_net_m2 = max(0.0, (int_gross_m2 + ext_gross_m2) - (int_op_deduct_m2 + ext_op_deduct_m2))
    plates_lm = (ext_run_m + int_run_m) * 3.0
    skirting_lm = max(0.0, total_room_perim_m - doorway_skirting_deduct_lm)
    in_sections = bool((shell.get("roofOptions") or {}).get("sections"))
    pitch_deg = float(shell.get("pitchDeg") or 0.0) if shell.get("roof") == "gable" or in_sections else 0.0
    roof_m2 = (total_floor_m2 / math.cos(math.radians(pitch_deg))) if ((shell.get("roof") != "off" or in_sections) and 0.0 <= pitch_deg < 65.0) else 0.0
    # Estimate ground-level slab area (level-1 ceilings only so 2-storey doesn't double-count slab)
    ground_floor_m2 = 0.0
    for c in ceilings:
        if c.get("levelId") and c.get("levelId") != "level-1":
            continue
        poly_pts = c.get("polygon")
        if poly_pts and len(poly_pts) >= 3:
            ground_floor_m2 += float(Polygon(poly_pts).area)
        else:
            s, e = c.get("start") or [0, 0], c.get("end") or [0, 0]
            ground_floor_m2 += abs(float(e[0]) - float(s[0])) * abs(float(e[1]) - float(s[1]))
    if ground_floor_m2 <= 0 and total_floor_m2 > 0:
        ground_floor_m2 = total_floor_m2

    all_square_set = bool(ceilings) and all(str(c.get("junction") or "") == "square-set" for c in ceilings)
    live_qty_updates: dict[str, float] = {
        "slab_concrete_area": round(ground_floor_m2, 3),
        "framing_wall_plates": round(plates_lm, 3),
        "external_facade_cladding": round(ext_net_m2, 3),
        "internal_walls_dry_plasterboard": round(int_net_m2, 3),
        "doors_supply_hang": float(door_count),
        "windows_supply_finish": float(window_count),
        "ceilings_lined": round(total_ceil_m2, 3),
        "ceiling_junction_square_set": round(total_room_perim_m, 3) if all_square_set else 0.0,
        "ceiling_junction_cornice": 0.0 if all_square_set else round(total_room_perim_m, 3),
        "architraves": round(architrave_lm, 3),
        "skirting_timber": round(skirting_lm, 3),
        "flooring_tiles": round(floor_by_hint.get("tile", 0.0), 3),
        "flooring_concrete": round(floor_by_hint.get("concrete", 0.0), 3),
        "flooring_standard": round(sum(v for k, v in floor_by_hint.items() if k not in ("tile", "concrete")), 3),
        "insulation_ceiling_batts": round(total_ceil_m2, 3),
        "insulation_wall_batts": round(ext_net_m2, 3),
    }
    if roof_m2 > 0:
        live_qty_updates["roof_sheeting_main"] = round(roof_m2, 3)
        live_qty_updates["fascia"] = round(ext_run_m, 3)
        live_qty_updates["gutters"] = round(ext_run_m, 3)
    if cab_count > 0:
        live_qty_updates["cabinetry_assemblies"] = float(cab_count)
    if plumb_count > 0:
        live_qty_updates["plumbing_fixtures"] = float(plumb_count)
    if elec_count > 0:
        live_qty_updates["electrical_fixtures"] = float(elec_count)
    metrics = {
        "wall_count": len(walls),
        "door_count": door_count,
        "window_count": window_count,
        "external_net_wall_m2": round(ext_net_m2, 3),
        "internal_net_wall_m2": round(int_net_m2, 3),
        "floor_area_m2": round(total_floor_m2, 3),
        "ceiling_area_m2": round(total_ceil_m2, 3),
        "roof_area_m2": round(roof_m2, 3),
    }
    return live_qty_updates, metrics


def recalculate_takeoff_from_vr_draft(
    base_live_costing: Mapping[str, Any],
    edited_vr_draft: Mapping[str, Any],
    *,
    rate_overrides: Optional[Mapping[str, float]] = None,
    margin_pct: Optional[float] = None,
    gst_pct: Optional[float] = None,
    published_vr_draft: Optional[Mapping[str, Any]] = None,
) -> dict[str, Any]:
    """The live price of an edited house, in the money and at the tax of the country it was published for."""
    from pb_region import region_of_costing, working_in
    with working_in(region_of_costing(base_live_costing)):
        return _recalculated(base_live_costing, edited_vr_draft, rate_overrides, margin_pct, gst_pct, published_vr_draft)


def _recalculated(base_live_costing: Mapping[str, Any], edited_vr_draft: Mapping[str, Any], rate_overrides: Optional[Mapping[str, float]], margin_pct: Optional[float],
                  gst_pct: Optional[float], published_vr_draft: Optional[Mapping[str, Any]]) -> dict[str, Any]:
    """Recalculate physical quantities and exact-cent AUD costing live from an edited vr-editor draft (T68 + AG20).

    The quantities measured off the plans stand. With the draft as it was published, each moves by what the edit added or took
    away in the model, so an unedited model costs exactly what the take-off does.
    """
    from decimal import Decimal, ROUND_HALF_UP
    from pb_region import current, starting_rate, tax_rate
    from pb_residential_roof_exterior_costing import DEFAULT_EDITABLE_TRADE_RATES_AUD

    live_qty_updates, metrics = _quantities_of_a_vr_draft(edited_vr_draft)
    published = _quantities_of_a_vr_draft(published_vr_draft)[0] if published_vr_draft else None
    overrides = dict(rate_overrides or {})
    m_pct = float(margin_pct if margin_pct is not None else base_live_costing.get("margin_pct") or 0.0)
    g_pct = tax_rate(gst_pct if gst_pct is not None else base_live_costing.get("gst_pct"))

    def _m(d: Decimal) -> Decimal:
        return d.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)

    new_lines: list[dict[str, Any]] = []
    sub_dec = Decimal("0.00")
    existing_lines = list(base_live_costing.get("lines") or ())
    seen_keys: set[str] = set()
    on_assumed_walls = False
    if existing_lines:
        for ln in existing_lines:
            rk = str(ln.get("rate_key") or "")
            seen_keys.add(rk)
            measured = float(ln.get("quantity") or 0.0)
            if published is None:
                qty = live_qty_updates.get(rk, measured)
            else:
                qty = max(0.0, measured + live_qty_updates.get(rk, 0.0) - published.get(rk, 0.0))
            if qty <= 0:
                continue
            rate = float(overrides.get(rk, ln.get("unit_rate") or starting_rate(DEFAULT_EDITABLE_TRADE_RATES_AUD.get(rk) or {})))
            lt = _m(Decimal(str(round(qty, 4))) * Decimal(str(round(rate, 2))))
            sub_dec += lt
            new_lines.append({**dict(ln), "trade": str(ln.get("trade") or ln.get("item") or rk), "quantity": round(qty, 3), "unit_rate": round(rate, 2), "line_total": float(lt)})
    else:
        # Generic AU residential ratebook fallback: build full live trade estimate directly from VR geometry.
        # With no take-off costing to go by, the walls are priced as they stand, so a height nobody printed is named on their lines.
        on_assumed_walls = any((d.get("orderedGeometrySummary") or {}).get("heightAuthority") == ASSUMED_3D_WALL_HEIGHT for d in (published_vr_draft or {}, edited_vr_draft)) and any(
            abs(float(w.get("heightM") or 0.0) * 1000.0 - ASSUMED_3D_WALL_HEIGHT_MM) < 1.0 for w in (edited_vr_draft.get("geometry") or {}).get("walls") or ())
        for rk, qty in live_qty_updates.items():
            if qty <= 0:
                continue
            spec = DEFAULT_EDITABLE_TRADE_RATES_AUD.get(rk) or {}
            rate = float(overrides.get(rk, starting_rate(spec)))
            if rate <= 0 and current().code == "AU":
                continue
            lt = _m(Decimal(str(round(qty, 4))) * Decimal(str(round(rate, 2))))
            sub_dec += lt
            new_lines.append({
                "rate_key": rk,
                "trade": str(spec.get("label") or rk) + (f" (walls assumed {ASSUMED_3D_WALL_HEIGHT_MM:,.0f} mm high)" if on_assumed_walls and rk in WALL_AREA_RATE_KEYS else ""),
                "unit": str(spec.get("unit") or "m²"),
                "quantity": round(qty, 3),
                "unit_rate": round(rate, 2),
                "line_total": float(lt),
                "rate_source": "Generic AU residential ratebook",
            })

    margin_amt = _m(sub_dec * Decimal(str(m_pct)) / Decimal("100"))
    pre_gst = sub_dec + margin_amt
    gst_amt = _m(pre_gst * Decimal(str(g_pct)) / Decimal("100"))
    grand = pre_gst + gst_amt

    base_ex = float(base_live_costing.get("subtotal_ex_gst") or 0.0)
    base_inc = float(base_live_costing.get("grand_total_inc_gst") or 0.0)
    return {
        "schema_version": VR_ORDERED_EXPORTER_SCHEMA_VERSION,
        "recalculated_from_vr_draft": True,
        "geometry_metrics": metrics,
        "priced_on_assumed_wall_height_mm": ASSUMED_3D_WALL_HEIGHT_MM if on_assumed_walls else None,
        "subtotal_ex_gst": float(sub_dec),
        "margin_amount": float(margin_amt),
        "gst_pct": g_pct,
        "gst_amount": float(gst_amt),
        "grand_total_inc_gst": float(grand),
        "delta_ex_gst": round(float(sub_dec) - base_ex, 2),
        "delta_inc_gst": round(float(grand) - base_inc, 2),
        "lines": new_lines,
    }


# ---------------------------------------------------------------------------
# T73: Multi-storey VR design exporter (designStoreys + multi-level walls/ceilings)
# ---------------------------------------------------------------------------
MAX_WALLS, MAX_STOREYS = 495, 9


def buildings_to_stack(report: Mapping[str, Any]) -> list[list[Mapping[str, Any]]]:
    """The floor plans of each building whose storeys are known to stand one over another, lowest first."""
    found: dict[str, dict[int, Mapping[str, Any]]] = {}
    for p in report.get("pages") or ():
        at = p.get("storey_standing")
        if p.get("status") == "CANDIDATE" and not p.get("already_drawn_on") and at:
            found.setdefault(str(at.get("building") or ""), {}).setdefault(int(at["level"]), p)
    from pb_residential_storeys_on_one_sheet import each_storey

    beside = [each_storey(p) for p in report.get("pages") or () if p.get("status") == "CANDIDATE" and not p.get("already_drawn_on") and not p.get("storey_standing")]
    return [*([storeys[k] for k in sorted(storeys)] for storeys in found.values() if len(storeys) > 1), *(two for two in beside if len(two) > 1)]


def _levels_drawn_here(page: Mapping[str, Any]) -> int:
    schedule = ((page.get("residential_review") or {}).get("unified_nine_trade_takeoff") or {}).get("schedule") or {}
    levels = schedule.get("levels_on_this_plan")
    return levels if isinstance(levels, int) and 1 < levels <= 60 else 1


def build_multistorey_vr_design_from_ordered_geometry(
    report: Mapping[str, Any],
    manifest: Mapping[str, Any],
    *,
    user_confirmed_wall_height_mm: Optional[float] = None,
) -> dict[str, Any]:
    """Combine multiple candidate floor-plan pages into one stacked multi-storey planreader-local-vr-review v1 draft (T73).

    Every storey brings its walls, ceilings, floor finishes, fittings and services. A storey that would not fit whole in the editor is left
    out whole, and named in the summary."""
    import hashlib as _hl

    candidates = [p for p in (report.get("pages") or ()) if p.get("status") == "CANDIDATE" and not p.get("already_drawn_on")]
    candidates = [p for p in candidates if not p.get("separate_building")] or candidates       # a shed is not a storey of the house
    if not candidates:
        raise ValueError("no_candidate_pages_for_multistorey_vr")
    if all(p.get("storey_standing") for p in candidates):
        candidates.sort(key=lambda p: int(p["storey_standing"]["level"]))

    base_design = build_vr_editable_design_from_ordered_geometry(
        candidates[0], manifest, user_confirmed_wall_height_mm=user_confirmed_wall_height_mm,
    )
    if len(candidates) == 1:
        return base_design

    base_walls, base_ceilings, base_items = (len(base_design["geometry"]["walls"]), len(base_design["geometry"]["ceilings"]), len(base_design["catalogue"]["items"]))
    all_walls = list(base_design["geometry"]["walls"])
    all_ceilings = list(base_design["geometry"]["ceilings"])
    all_items = list(base_design["catalogue"]["items"])
    design_storeys: list[dict[str, Any]] = []
    prev_level_id = "level-1"

    # Each storey is drawn from its own corner; the reading says where one stands over the other, or the stair drawn on every level does.
    from pb_residential_stair_wells import shared_stair_corners_m

    origins = [_extract_rooms_and_origin(p)[2:5] for p in candidates]
    stood = [p.get("storey_standing") for p in candidates]
    lined_up_by = "storeys_as_read"
    if all(stood) and len({str(s.get("building") or "") for s in stood}) == 1:
        moves = [tuple(origins[k][1 + a] + float(s["shift_to_lowest_pts"][a]) * origins[k][0] - origins[0][1 + a]
                       - float(stood[0]["shift_to_lowest_pts"][a]) * origins[0][0] for a in (0, 1)) for k, s in enumerate(stood)]
    elif stair := shared_stair_corners_m(candidates):
        lined_up_by = "shared_drawn_stair"
        moves = [tuple((origins[k][1 + a] - stair[k][a]) - (origins[0][1 + a] - stair[0][a]) for a in (0, 1)) for k in range(len(candidates))]
    else:
        lined_up_by = "not_lined_up_no_shared_stair"
        moves = [(0.0, 0.0)] * len(candidates)

    copies = [(k, n) for k, p in enumerate(candidates) for n in range(_levels_drawn_here(p))][1:]      # "LEVEL 1-3" is one plan and three storeys
    subs: dict[int, dict[str, Any]] = {0: base_design}
    left_out: list[int] = []
    frames = list(base_design["orderedGeometrySummary"].get("planFrames") or ())
    top_page, top_level = 0, "level-1"
    items_left_out = 0
    for lvl_idx, (k, _copy) in enumerate(copies, start=2):
        sub = subs.get(k) or subs.setdefault(k, build_vr_editable_design_from_ordered_geometry(
            candidates[k], manifest, user_confirmed_wall_height_mm=user_confirmed_wall_height_mm))
        walls = subs[0]["geometry"]["walls"][:base_walls] if k == 0 else sub["geometry"]["walls"]
        ceilings = subs[0]["geometry"]["ceilings"][:base_ceilings] if k == 0 else sub["geometry"]["ceilings"]
        if left_out or lvl_idx > MAX_STOREYS or len(all_walls) + len(walls) > MAX_WALLS or len(all_ceilings) + len(ceilings) > MAX_WALLS:
            left_out.append(int(candidates[k].get("page_index", k)) + 1)
            continue

        def _over(point: Sequence[float], by: tuple[float, float] = moves[k]) -> list[float]:
            return [round(point[0] + by[0], 3), round(point[-1] + by[1], 3)]

        # Match vr-editor designStoreys.ts regex /^design-level-[a-f0-9]{32}$/
        lvl_hash = _hl.md5(f"{manifest['scope']['sourceSha256']}:storey:{lvl_idx}".encode("utf-8")).hexdigest()
        lvl_id = f"design-level-{lvl_hash}"
        sub_h = max((float(w["heightM"]) for w in walls), default=2.4)
        design_storeys.append({
            "id": lvl_id,
            "above": prev_level_id,
            "heightM": round(max(2.0, min(6.0, sub_h)), 3),
            "floorDepthM": 0.30,
        })
        for f in subs[k]["orderedGeometrySummary"].get("planFrames") or ():
            own = frames[0] if k == 0 else f
            frames.append({**own, "levelId": lvl_id, "fromX": round(own["fromX"] - moves[k][0], 4), "fromZ": round(own["fromZ"] - moves[k][1], 4)})
        renamed: dict[str, str] = {}
        for w in walls:
            w2 = dict(w)
            w2["proposalId"] = renamed[str(w["proposalId"])] = f"design-s{lvl_idx}-{str(w['proposalId']).removeprefix('design-')}"
            w2["levelId"] = lvl_id
            w2["start"], w2["end"] = _over(w["start"]), _over(w["end"])
            all_walls.append(w2)
        for c in ceilings:
            c2 = dict(c)
            c2["proposalId"] = renamed[str(c["proposalId"])] = f"design-s{lvl_idx}-{str(c['proposalId']).removeprefix('design-')}"
            c2["levelId"] = lvl_id
            c2["start"], c2["end"] = _over(c["start"]), _over(c["end"])
            if c.get("polygon"):
                c2["polygon"] = [_over(q) for q in c["polygon"]]
            all_ceilings.append(c2)
        own_items = subs[0]["catalogue"]["items"][:base_items] if k == 0 else sub["catalogue"]["items"]
        for item in own_items:
            if len(all_items) >= MAX_PLACED_ITEMS:
                items_left_out += 1
                continue
            host, _, on = str(item["hostId"]).partition(":")
            on = lvl_id if host == "draft-floor" else f"s{lvl_idx}-{on}" if host == "worktop" else renamed.get(on, "")
            if not on:
                items_left_out += 1
                continue
            x, z = _over((item["point"][0], item["point"][2]))
            all_items.append({**item, "id": f"s{lvl_idx}-{item['id']}", "hostId": f"{host}:{on}", "point": [x, item["point"][1], z]})
        prev_level_id = top_level = lvl_id
        top_page = k

    base_design["geometry"]["walls"] = all_walls
    base_design["geometry"]["ceilings"] = all_ceilings
    base_design["geometry"]["designStoreys"] = design_storeys
    base_design["catalogue"]["items"] = all_items
    shell = base_design["shell"]
    summary = base_design["orderedGeometrySummary"]
    summary["planFrames"] = frames
    top_shell = subs[top_page]["shell"]
    traced = [] if left_out or not design_storeys else list((top_shell.get("roofOptions") or {}).get("sections") or ())
    measured = subs[top_page]["orderedGeometrySummary"].get("roofAuthority") == "slopes_traced_on_the_roof_plan"
    pitched = next((s for s in (top_shell, shell) if s.get("roof") == "gable"), None)
    ground_walls = [w for w in all_walls if w["levelId"] == "level-1"]
    ground_options = shell.pop("roofOptions", None) or {}                                  # those belong to a house of one storey
    if left_out:
        shell.update(roof="off")                                                           # the top of the building is not shown
    elif traced and measured:
        number = len(design_storeys) + 1
        wall_names = {str(w["proposalId"]).removeprefix("design-"): w["proposalId"] for w in all_walls if w["levelId"] == top_level}
        carried = []
        for section in traced:
            x, z = _over_by((section["x"], section["z"]), moves[top_page])
            carried.append({**section, "id": f"s{number}-{section['id']}", "levelId": top_level, "x": x, "z": z, **({"follows": [
                [f[0], wall_names[f"s{number}-{str(f[1]).removeprefix('design-')}"], *f[2:]] for f in section["follows"]
                if f"s{number}-{str(f[1]).removeprefix('design-')}" in wall_names]} if section.get("follows") else {})})
        lower = _roofs_below_the_top(candidates, all_walls, design_storeys, pitched, float(carried[0].get("pitch") or 22.5))
        shell.update(roof="off", roofOptions={**ROOF_TRIM, "sections": carried + lower})
        summary.update(roofMode="split", roofShapeAuthority="slopes_traced_on_the_roof_plan", roofAuthority="slopes_traced_on_the_roof_plan")
    elif pitched or (shape_said := subs[top_page]["orderedGeometrySummary"].get("roofShapeEntered")):
        shape_said = subs[top_page]["orderedGeometrySummary"].get("roofShapeEntered")
        slope = float(pitched["pitchDeg"]) if pitched else float(next((s["pitch"] for s in (top_shell.get("roofOptions") or {}).get("sections") or ()), 22.5))
        eave_m = _eave_of(candidates[-1])
        ox, oy = origins[0][1:]
        patios = _patios_on_the_plan(candidates[0])
        if roofs := _hipped_roofs(all_walls, ["level-1", *(x["id"] for x in design_storeys)], slope, eave_m,
                                  [Polygon([(x - ox, y - oy) for x, y in c["outline_m"]]).buffer(0) for c in patios], kind=shape_said or "hip"):
            hips = _HipsOver([x for x in roofs["sections"] if x["levelId"] == "level-1"])
            posts, _floors, beams = _outdoor_floors_and_posts(patios, hips, ground_walls, ox=ox, oy=oy, slab_mm=100)
            roofs.update({k: v for k, v in (("posts", posts), ("beams", beams)) if v})
            shell.update(roof="off", roofOptions=roofs)
            summary.update(roofMode="hip_sections", roofShapeAuthority="entered_by_the_estimator" if shape_said else "stand_in_not_read_from_elevations")
    elif ground_options.get("sections"):
        shell.update(roof="off")                                                           # a roof over the ground floor is not this building's
        summary.update(roofMode="off", roofAuthority="unresolved_no_fabricated_roof")
    for key in ("exteriorWalls", "internalWalls", "doors", "windows", "passages", "roomCeilings", "placedFixtures", "placedDownlights", "placedWallServices", "servicesNotPlaced"):
        summary[key] = sum(int(subs[k]["orderedGeometrySummary"].get(key) or 0) for k in [0, *(k for k, _n in copies[:len(design_storeys)])])
    if any(subs[k]["orderedGeometrySummary"]["heightAuthority"] == ASSUMED_3D_WALL_HEIGHT for k in [0, *(k for k, _n in copies[:len(design_storeys)])]):
        summary["heightAuthority"] = ASSUMED_3D_WALL_HEIGHT
    summary["storeyCount"] = 1 + len(design_storeys)
    summary["storeysLinedUpBy"] = lined_up_by
    summary["pagesNotShown"] = sorted(set(left_out))
    summary["itemsNotShown"] = items_left_out
    return base_design


def _over_by(point: Sequence[float], by: Sequence[float]) -> tuple[float, float]:
    return round(point[0] + by[0], 3), round(point[1] + by[1], 3)


def _eave_of(page: Mapping[str, Any]) -> float:
    drainage = (((page.get("residential_review") or {}).get("unified_nine_trade_takeoff") or {}).get("roof_and_exterior") or {}).get("roof_and_drainage") or {}
    return min(1.2, max(0.0, float(drainage.get("eave_overhang_mm") or 0.0) / 1000.0))


def _roofs_below_the_top(candidates: Sequence[Mapping[str, Any]], walls: Sequence[Mapping[str, Any]], storeys: Sequence[Mapping[str, Any]],
                         pitched: Optional[Mapping[str, Any]], pitch: float) -> list[dict[str, Any]]:
    """The roofs over what each lower storey reaches past the one above, where the plans say this building's roof is pitched."""
    if not pitched and pitch < 5.0:
        return []
    levels = ["level-1", *(s["id"] for s in storeys)]
    roofs = _hipped_roofs(walls, levels, float((pitched or {}).get("pitchDeg") or pitch), _eave_of(candidates[-1])) or {}
    return [s for s in roofs.get("sections") or () if s["levelId"] != levels[-1]]


def takeoff_reference(pages: Sequence[Mapping[str, Any]], design: Optional[Mapping[str, Any]] = None) -> dict[str, Any]:
    """What the model's parts are called in the take-off, storey by storey from the lowest, so that a part tapped in 3D can show its lines and its plan page."""
    storeys = []
    for page in pages:
        takeoff = (page.get("residential_review") or {}).get("unified_nine_trade_takeoff") or {}
        rows = (takeoff.get("schedule") or {}).get("rows") or ()
        rooms = {f"design-ceiling-{i + 1:03d}": [str(e.get("display_name") or "Room"), round(float(e["poly_m"].area), 2)]
                 for i, e in enumerate(_extract_rooms_and_origin(page)[0])}
        openings = {str(o["opening_id"]): [str(o.get("opening_category") or "").replace("_", " "), o.get("takeoff_width_mm"), o.get("opening_height_mm"), [str(n) for n in o.get("adjacent_room_names") or ()]]
                    for o in takeoff.get("openings") or () if o.get("opening_id")}
        storeys += [{"page": int(page.get("page_index", 0)) + 1, "rooms": rooms, "openings": openings,
                     "lines": {str(r["key"]): [str(r["item"]), r.get("quantity"), str(r.get("unit") or ""), str(r.get("status") or "")] for r in rows},
                     **({"assumedWallHeightMm": ASSUMED_3D_WALL_HEIGHT_MM} if source_wall_height_mm(page) is None else {})}] * _levels_drawn_here(page)
    shown = 1 + len(((design or {}).get("geometry") or {}).get("designStoreys") or ()) if design is not None else len(storeys)
    return {"storeys": storeys[:shown]}
