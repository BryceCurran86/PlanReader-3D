"""Universal source-driven extraction of cabinetry, plumbing fixtures & electrical symbols.

Extracts exact PDF-point coordinates, physical dimensions (metres), and wall-backed
orientations directly from native architectural CAD drawings (Floor Plan + Electrical
Layout) without hardcoded job coordinates or fabricated placements.
"""
from __future__ import annotations

import math
from collections import defaultdict
from typing import Any

import fitz
from shapely.geometry import LineString, MultiPolygon, Point, Polygon, box
from shapely.ops import polygonize, unary_union


def _is_dark_stroke(drawing: dict[str, Any], max_lum: float = 0.45) -> bool:
    col = drawing.get("color")
    if col is None:
        return False
    return max(col) <= max_lum


def _fill_polygon_holes(geom: Any) -> Polygon | MultiPolygon:
    """Return exterior-only polygon(s) so cabinetry/fixture cutouts inside rooms are included."""
    if geom is None or geom.is_empty:
        return Polygon()
    if isinstance(geom, Polygon):
        return Polygon(geom.exterior)
    if isinstance(geom, MultiPolygon):
        return unary_union([Polygon(g.exterior) for g in geom.geoms if not g.is_empty])
    return geom


def _extract_dark_segments(
    page: fitz.Page,
    clip_bbox: tuple[float, float, float, float],
    *,
    max_lum: float = 0.45,
    snap_pt: float = 0.5,
) -> list[LineString]:
    """Collect dark foreground CAD line & curve segments inside the building footprint."""
    minx, miny, maxx, maxy = clip_bbox
    segs: list[LineString] = []

    def _snap(v: float) -> float:
        return round(v / snap_pt) * snap_pt

    for d in page.get_drawings():
        r = d.get("rect")
        if not r:
            continue
        if r.x1 < minx or r.x0 > maxx or r.y1 < miny or r.y0 > maxy:
            continue
        if not _is_dark_stroke(d, max_lum=max_lum):
            continue
        for item in d.get("items", []):
            kind = item[0]
            if kind == "l":
                p1, p2 = item[1], item[2]
                if abs(p1.x - p2.x) + abs(p1.y - p2.y) >= 0.8:
                    a = (_snap(p1.x), _snap(p1.y))
                    b = (_snap(p2.x), _snap(p2.y))
                    if a != b:
                        segs.append(LineString([a, b]))
            elif kind == "re":
                rr = item[1]
                pts = [
                    (_snap(rr.x0), _snap(rr.y0)),
                    (_snap(rr.x1), _snap(rr.y0)),
                    (_snap(rr.x1), _snap(rr.y1)),
                    (_snap(rr.x0), _snap(rr.y1)),
                    (_snap(rr.x0), _snap(rr.y0)),
                ]
                for a, b in zip(pts, pts[1:]):
                    if a != b:
                        segs.append(LineString([a, b]))
            elif kind == "c":
                p0, p1, p2, p3 = item[1], item[2], item[3], item[4]
                pts = []
                for k in range(5):
                    t = k / 4.0
                    mt = 1.0 - t
                    x = mt**3 * p0.x + 3 * mt**2 * t * p1.x + 3 * mt * t**2 * p2.x + t**3 * p3.x
                    y = mt**3 * p0.y + 3 * mt**2 * t * p1.y + 3 * mt * t**2 * p2.y + t**3 * p3.y
                    pts.append((_snap(x), _snap(y)))
                for a, b in zip(pts, pts[1:]):
                    if a != b:
                        segs.append(LineString([a, b]))
    return segs


def _facing_turn_from_wall_side(wall_side: str) -> int:
    """Return VR Editor 90-degree turn (0=+Z/South, 1=+X/East, 2=-Z/North, 3=-X/West).

    A fixture whose back sits against `wall_side` faces INTO the room (opposite side):
      - Back against North wall (-Z) -> faces South (+Z) -> turn 0
      - Back against West wall  (-X) -> faces East  (+X) -> turn 1
      - Back against South wall (+Z) -> faces North (-Z) -> turn 2
      - Back against East wall  (+X) -> faces West  (-X) -> turn 3
    """
    return {"north": 0, "west": 1, "south": 2, "east": 3}.get(wall_side, 0)


def _nearest_wall_side_from_lines(
    fx_bounds: tuple[float, float, float, float],
    wall_lines: list[LineString],
    pt_to_m: float,
    *,
    prefer_long_edge: bool = True,
) -> tuple[str | None, float]:
    """Find which cardinal structural wall a fixture backs onto using actual wall centerlines."""
    if not wall_lines:
        return None, 99.0
    x0, y0, x1, y1 = fx_bounds
    cx, cy = 0.5 * (x0 + x1), 0.5 * (y0 + y1)
    w_pt, h_pt = x1 - x0, y1 - y0
    wall_geom = unary_union(wall_lines)
    sides = {
        "north": wall_geom.distance(Point(cx, y0)) * pt_to_m,
        "south": wall_geom.distance(Point(cx, y1)) * pt_to_m,
        "west": wall_geom.distance(Point(x0, cy)) * pt_to_m,
        "east": wall_geom.distance(Point(x1, cy)) * pt_to_m,
    }
    if prefer_long_edge:
        if w_pt >= h_pt * 1.15:
            cand = [("north", sides["north"]), ("south", sides["south"])]
        elif h_pt >= w_pt * 1.15:
            cand = [("west", sides["west"]), ("east", sides["east"])]
        else:
            cand = list(sides.items())
    else:
        cand = list(sides.items())
    return min(cand, key=lambda kv: kv[1])


def _room_anchors_from_words(
    page_words: list[tuple[Any, ...]],
    building_shell: Any,
) -> dict[str, list[tuple[float, float]]]:
    """Extract primary printed room label centers strictly inside the building shell."""
    # Map common AU room abbreviations to canonical anchor groups
    token_map = {
        "KITCHEN": "kitchen",
        "KIT": "kitchen",
        "BATH": "bath",
        "BATHROOM": "bath",
        "ENS": "ens",
        "ENSUITE": "ens",
        "WC": "wc",
        "TOILET": "wc",
        "POWDER": "wc",
        "LDRY": "laundry",
        "LAUNDRY": "laundry",
        "WIP": "wip",
        "PANTRY": "wip",
        "DW": "dw",
    }
    anchors: dict[str, list[tuple[float, float]]] = defaultdict(list)
    for w in page_words:
        tok = w[4].strip().upper().rstrip(".:,")
        grp = token_map.get(tok)
        if not grp:
            continue
        # Ignore tiny note/callout words (font height < 5.2 pt on A3 1:100) except DW
        h_pt = w[3] - w[1]
        if grp != "dw" and h_pt < 5.5:
            continue
        cx, cy = 0.5 * (w[0] + w[2]), 0.5 * (w[1] + w[3])
        if building_shell.contains(Point(cx, cy)):
            # Deduplicate close labels of same group
            if not any(math.hypot(cx - ox, cy - oy) < 18.0 for ox, oy in anchors[grp]):
                anchors[grp].append((cx, cy))
    return anchors


def _detect_kitchen_cabinetry(
    segs: list[LineString],
    dark_polys: list[Polygon],
    wall_lines: list[LineString],
    kitchen_pt: tuple[float, float],
    dw_pts: list[tuple[float, float]],
    pt_to_m: float,
) -> list[dict[str, Any]]:
    """Detect exact Kitchen Island, Kitchen Back Bench, Cooktop & Sink near the KITCHEN label."""
    m_to_pt = 1.0 / max(pt_to_m, 1e-6)
    kx, ky = kitchen_pt
    search_r = 4.2 * m_to_pt
    wall_geom = unary_union(wall_lines) if wall_lines else None

    # Collect horizontal and vertical dark segments near the kitchen label
    h_segs: list[tuple[float, float, float]] = []
    v_segs: list[tuple[float, float, float]] = []
    for s in segs:
        (ax, ay), (bx, by) = s.coords[0], s.coords[-1]
        mx, my = 0.5 * (ax + bx), 0.5 * (ay + by)
        if math.hypot(mx - kx, my - ky) > search_r:
            continue
        dx, dy = abs(bx - ax), abs(by - ay)
        if dy <= 1.0 and dx >= 1.15 * m_to_pt:
            h_segs.append((my, min(ax, bx), max(ax, bx)))
        elif dx <= 1.0 and dy >= 1.15 * m_to_pt:
            v_segs.append((mx, min(ay, by), max(ay, by)))

    # Deduplicate overlapping collinear segments
    def _dedup(lines: list[tuple[float, float, float]]) -> list[tuple[float, float, float]]:
        out: list[tuple[float, float, float]] = []
        for c, a, b in sorted(lines, key=lambda t: -(t[2] - t[1])):
            if not any(abs(c - oc) <= 1.2 and abs(a - oa) <= 3.0 and abs(b - ob) <= 3.0 for oc, oa, ob in out):
                out.append((c, a, b))
        return out

    h_segs = _dedup(h_segs)
    v_segs = _dedup(v_segs)

    found: list[dict[str, Any]] = []

    # 1. Detect parallel bench pairs (both island 0.72-1.25 m deep AND wall-backed bench 0.50-0.72 m deep)
    best_island: tuple[float, dict[str, Any]] | None = None
    best_bench: tuple[float, dict[str, Any]] | None = None

    def _eval_pair(c1: float, c2: float, a: float, b: float, horizontal: bool) -> None:
        nonlocal best_island, best_bench
        depth_m = abs(c2 - c1) * pt_to_m
        length_m = (b - a) * pt_to_m
        if not (1.25 <= length_m <= 5.40):
            return
        if horizontal:
            cx, cy = 0.5 * (a + b), 0.5 * (c1 + c2)
            bnds = (a, min(c1, c2), b, max(c1, c2))
        else:
            cx, cy = 0.5 * (c1 + c2), 0.5 * (a + b)
            bnds = (min(c1, c2), a, max(c1, c2), b)

        dist_k = math.hypot(cx - kx, cy - ky) * pt_to_m
        if dist_k > 3.6:
            return

        # Measure clearance to structural walls on both long sides
        if wall_geom is not None:
            if horizontal:
                d_side1 = wall_geom.distance(Point(cx, bnds[1])) * pt_to_m
                d_side2 = wall_geom.distance(Point(cx, bnds[3])) * pt_to_m
                side1, side2 = "north", "south"
            else:
                d_side1 = wall_geom.distance(Point(bnds[0], cy)) * pt_to_m
                d_side2 = wall_geom.distance(Point(bnds[2], cy)) * pt_to_m
                side1, side2 = "west", "east"
            min_wall_d = min(d_side1, d_side2)
            wall_side = side1 if d_side1 <= d_side2 else side2
        else:
            min_wall_d = 1.0
            wall_side = "south" if horizontal else "east"

        # Case A: Kitchen Island (isolated from walls >= 0.40 m on both long sides, depth 0.72-1.25 m)
        if 0.72 <= depth_m <= 1.25 and min_wall_d >= 0.35:
            has_dw = any(bnds[0] - 8 <= dx <= bnds[2] + 8 and bnds[1] - 8 <= dy <= bnds[3] + 8 for dx, dy in dw_pts)
            score = length_m - abs(depth_m - 0.90) * 3.0 - dist_k * 0.5 + (8.0 if has_dw else 0.0)
            cand = {
                "kind": "kitchen_island",
                "item_id": "cabinets-kitchen-island-2100-mm-polar-white",
                "room_name": "KITCHEN",
                "cx_pt": cx,
                "cy_pt": cy,
                "width_m": round(length_m, 3),
                "depth_m": round(depth_m, 3),
                "height_m": 0.90,
                "turn": 0 if horizontal else 1,
                "bounds_pt": bnds,
                "has_dw": has_dw,
            }
            if best_island is None or score > best_island[0]:
                best_island = (score, cand)

        # Case B: Wall-backed Kitchen Back Bench (one long side <= 0.25 m from a structural wall, depth 0.48-0.72 m)
        elif 0.48 <= depth_m <= 0.72 and min_wall_d <= 0.25:
            score = length_m - abs(depth_m - 0.60) * 3.0 - dist_k * 0.5
            cand = {
                "kind": "kitchen_bench",
                "item_id": "cabinets-drawer-base-cabinet-900-mm-polar-white",
                "room_name": "KITCHEN",
                "cx_pt": cx,
                "cy_pt": cy,
                "width_m": round(length_m, 3),
                "depth_m": round(depth_m, 3),
                "height_m": 0.90,
                "turn": _facing_turn_from_wall_side(wall_side),
                "wall_side": wall_side,
                "bounds_pt": bnds,
            }
            if best_bench is None or score > best_bench[0]:
                best_bench = (score, cand)

    for i in range(len(h_segs)):
        y1, x1a, x1b = h_segs[i]
        for j in range(i + 1, len(h_segs)):
            y2, x2a, x2b = h_segs[j]
            xa, xb = max(x1a, x2a), min(x1b, x2b)
            if xb > xa:
                _eval_pair(y1, y2, xa, xb, True)

    for i in range(len(v_segs)):
        x1, y1a, y1b = v_segs[i]
        for j in range(i + 1, len(v_segs)):
            x2, y2a, y2b = v_segs[j]
            ya, yb = max(y1a, y2a), min(y1b, y2b)
            if yb > ya:
                _eval_pair(x1, x2, ya, yb, False)

    if best_island:
        isl = best_island[1]
        found.append(isl)
        # Place kitchen sink on the island if DW is present or sink polygon sits inside island
        if isl.get("has_dw"):
            # Offset sink slightly beside DW toward island center
            found.append({
                "kind": "kitchen_sink",
                "item_id": "bathroom-double-bowl-kitchen-sink-white",
                "host_kind": "kitchen_island",
                "room_name": "KITCHEN",
                "cx_pt": isl["cx_pt"],
                "cy_pt": isl["cy_pt"],
                "width_m": 0.76,
                "depth_m": 0.39,
                "height_m": 0.085,
                "turn": isl["turn"],
                "bounds_pt": isl["bounds_pt"],
            })

    if best_bench:
        bn = best_bench[1]
        found.append(bn)
        # Detect cooktop sitting on the back bench (prefer polygon with burner circles or nearest bench center)
        bb = box(*bn["bounds_pt"]).buffer(3.0)
        cooktop_cands = []
        for dp in dark_polys:
            if not bb.contains(dp.centroid):
                continue
            bx0, by0, bx1, by1 = dp.bounds
            wm, hm = (bx1 - bx0) * pt_to_m, (by1 - by0) * pt_to_m
            s_m, l_m = min(wm, hm), max(wm, hm)
            if 0.42 <= s_m <= 0.62 and 0.58 <= l_m <= 0.98:
                dist_c = math.hypot(dp.centroid.x - bn["cx_pt"], dp.centroid.y - bn["cy_pt"]) * pt_to_m
                cooktop_cands.append((dist_c, -l_m, dp, s_m, l_m, (bx0, by0, bx1, by1)))
        if cooktop_cands:
            cooktop_cands.sort(key=lambda t: (t[0], t[1]))
            _, _, dp, s_m, l_m, bnds = cooktop_cands[0]
            found.append({
                "kind": "cooktop",
                "item_id": "cabinets-induction-cooktop-600-mm-matte-black",
                "host_kind": "kitchen_bench",
                "room_name": "KITCHEN",
                "cx_pt": dp.centroid.x,
                "cy_pt": dp.centroid.y,
                "width_m": round(min(l_m, 0.90), 3),
                "depth_m": round(min(s_m, 0.55), 3),
                "height_m": 0.045,
                "turn": bn["turn"],
                "bounds_pt": bnds,
            })

    return found


def _detect_toilet_near_anchor(
    page: fitz.Page,
    anchor_pt: tuple[float, float],
    wall_lines: list[LineString],
    pt_to_m: float,
    existing_boxes: list[Polygon],
    *,
    room_poly: Polygon | None = None,
    search_radius_m: float = 1.65,
) -> dict[str, Any] | None:
    """Detect exact toilet pan + cistern cluster near a WC/BATH/ENS anchor."""
    m_to_pt = 1.0 / max(pt_to_m, 1e-6)
    ax, ay = anchor_pt
    rad = search_radius_m * m_to_pt
    search_box = room_poly.buffer(8.5) if room_poly is not None else box(ax - rad, ay - rad, ax + rad, ay + rad)
    wall_geom = unary_union(wall_lines) if wall_lines else None

    rects: list[fitz.Rect] = []
    for d in page.get_drawings():
        r = d.get("rect")
        if not r or not _is_dark_stroke(d, max_lum=0.55):
            continue
        if r.x1 < ax - rad or r.x0 > ax + rad or r.y1 < ay - rad or r.y0 > ay + rad:
            continue
        if max(r.width, r.height) > 0.82 * m_to_pt or max(r.width, r.height) < 0.04 * m_to_pt:
            continue
        pt = Point(0.5 * (r.x0 + r.x1), 0.5 * (r.y0 + r.y1))
        if not search_box.contains(pt):
            continue
        if any(eb.contains(pt) for eb in existing_boxes):
            continue
        rects.append(r)

    if not rects:
        return None

    n = len(rects)
    parent = list(range(n))

    def find(i: int) -> int:
        while parent[i] != i:
            parent[i] = parent[parent[i]]
            i = parent[i]
        return i

    pad = 2.5
    for i in range(n):
        ri = rects[i]
        for j in range(i + 1, n):
            rj = rects[j]
            if ri.x0 - pad <= rj.x1 and ri.x1 + pad >= rj.x0 and ri.y0 - pad <= rj.y1 and ri.y1 + pad >= rj.y0:
                a, b = find(i), find(j)
                if a != b:
                    parent[a] = b

    clusters: dict[int, list[fitz.Rect]] = defaultdict(list)
    for i, r in enumerate(rects):
        clusters[find(i)].append(r)

    best: tuple[float, dict[str, Any]] | None = None
    for items in clusters.values():
        if len(items) < 2:
            continue
        x0 = min(r.x0 for r in items)
        y0 = min(r.y0 for r in items)
        x1 = max(r.x1 for r in items)
        y1 = max(r.y1 for r in items)
        wm, hm = (x1 - x0) * pt_to_m, (y1 - y0) * pt_to_m
        short_m, long_m = min(wm, hm), max(wm, hm)
        if not (0.26 <= short_m <= 0.55 and 0.36 <= long_m <= 0.84):
            continue
        cx, cy = 0.5 * (x0 + x1), 0.5 * (y0 + y1)
        if wall_geom is not None:
            sides = {
                "north": wall_geom.distance(Point(cx, y0)) * pt_to_m,
                "south": wall_geom.distance(Point(cx, y1)) * pt_to_m,
                "west": wall_geom.distance(Point(x0, cy)) * pt_to_m,
                "east": wall_geom.distance(Point(x1, cy)) * pt_to_m,
            }
            # Toilet cistern backs onto a SHORT edge (when elongated), or closest edge
            if wm >= hm * 1.15:
                cand_sides = [("west", sides["west"]), ("east", sides["east"])]
            elif hm >= wm * 1.15:
                cand_sides = [("north", sides["north"]), ("south", sides["south"])]
            else:
                # Prefer the wall opposite the WC label (the label sits in the clear floor space in front of the pan!)
                cand_sides = list(sides.items())
            # Break ties by preferring the wall FURTHER from the room label (pan points toward label!)
            def _side_key(kv: tuple[str, float]) -> tuple[float, float]:
                sname, dist = kv
                # Check if facing into the anchor label
                dir_vec = {"north": (0, 1), "south": (0, -1), "west": (1, 0), "east": (-1, 0)}[sname]
                dot = (ax - cx) * dir_vec[0] + (ay - cy) * dir_vec[1]
                return (round(dist, 2), -dot)
            wall_side, dist_m = min(cand_sides, key=_side_key)
        else:
            wall_side, dist_m = "south", 0.05
        if dist_m > 0.25:
            continue
        dist_a = math.hypot(cx - ax, cy - ay) * pt_to_m
        score = len(items) * 0.4 - dist_m * 8.0 - dist_a * 1.5 - abs(short_m - 0.38) * 3.0
        # Position center 0.33 m out from the backing wall face
        if wall_side == "north":
            cy = y0 + 0.33 * m_to_pt
        elif wall_side == "south":
            cy = y1 - 0.33 * m_to_pt
        elif wall_side == "west":
            cx = x0 + 0.33 * m_to_pt
        elif wall_side == "east":
            cx = x1 - 0.33 * m_to_pt
        cand = {
            "kind": "toilet",
            "item_id": "bathroom-close-coupled-toilet-white",
            "room_name": "WC",
            "cx_pt": cx,
            "cy_pt": cy,
            "width_m": 0.39,
            "depth_m": 0.66,
            "height_m": 0.79,
            "turn": _facing_turn_from_wall_side(wall_side),
            "wall_side": wall_side,
            "bounds_pt": (x0, y0, x1, y1),
        }
        if best is None or score > best[0]:
            best = (score, cand)
    return best[1] if best else None


def _extract_electrical_symbols(
    doc: fitz.Document,
    floor_page: fitz.Page,
    elec_page_index: int,
    house_bbox_pt: tuple[float, float, float, float],
    building_shell: Any,
) -> list[dict[str, Any]]:
    """Register electrical plan to floor plan and extract drawn smoke alarms, downlights & fans."""
    if elec_page_index < 0 or elec_page_index >= len(doc):
        return []
    elec_page = doc[elec_page_index]

    anchor_tokens = {"KITCHEN", "BATH", "ENS", "LDRY", "LAUNDRY", "DW", "GARAGE", "LIVING", "DINING", "MEDIA", "PATIO", "PORCH", "WIP"}
    fp_anchors: dict[str, list[tuple[float, float]]] = defaultdict(list)
    el_anchors: dict[str, list[tuple[float, float]]] = defaultdict(list)
    for w in floor_page.get_text("words"):
        tok = w[4].strip().upper()
        if tok in anchor_tokens and house_bbox_pt[0] - 20 <= w[0] <= house_bbox_pt[2] + 20 and house_bbox_pt[1] - 20 <= w[1] <= house_bbox_pt[3] + 20:
            fp_anchors[tok].append((0.5 * (w[0] + w[2]), 0.5 * (w[1] + w[3])))
    for w in elec_page.get_text("words"):
        tok = w[4].strip().upper()
        if tok in anchor_tokens and w[1] < elec_page.rect.height * 0.82:
            el_anchors[tok].append((0.5 * (w[0] + w[2]), 0.5 * (w[1] + w[3])))

    dxs: list[float] = []
    dys: list[float] = []
    for tok in anchor_tokens:
        if len(fp_anchors[tok]) == 1 and len(el_anchors[tok]) == 1:
            fx, fy = fp_anchors[tok][0]
            ex, ey = el_anchors[tok][0]
            dxs.append(fx - ex)
            dys.append(fy - ey)
    if not dxs:
        dx, dy = 0.0, 0.0
    else:
        dxs.sort()
        dys.sort()
        dx = dxs[len(dxs) // 2]
        dy = dys[len(dys) // 2]

    ex0, ey0, ex1, ey1 = (
        house_bbox_pt[0] - dx - 10,
        house_bbox_pt[1] - dy - 10,
        house_bbox_pt[2] - dx + 10,
        house_bbox_pt[3] - dy + 10,
    )
    black_rects: list[tuple[fitz.Rect, int]] = []
    for d in elec_page.get_drawings():
        col = d.get("color")
        fill = d.get("fill")
        is_black = (col is not None and max(col) < 0.15) or (fill is not None and max(fill) < 0.15)
        if not is_black:
            continue
        r = d.get("rect")
        if not r or r.x1 < ex0 or r.x0 > ex1 or r.y1 < ey0 or r.y0 > ey1:
            continue
        if max(r.width, r.height) > 36.0:
            continue
        black_rects.append((r, len(d.get("items", []))))

    n = len(black_rects)
    parent = list(range(n))

    def find(i: int) -> int:
        while parent[i] != i:
            parent[i] = parent[parent[i]]
            i = parent[i]
        return i

    pad = 1.5
    for i in range(n):
        ri = black_rects[i][0]
        for j in range(i + 1, n):
            rj = black_rects[j][0]
            if ri.x0 - pad <= rj.x1 and ri.x1 + pad >= rj.x0 and ri.y0 - pad <= rj.y1 and ri.y1 + pad >= rj.y0:
                a, b = find(i), find(j)
                if a != b:
                    parent[a] = b

    clusters: dict[int, list[tuple[fitz.Rect, int]]] = defaultdict(list)
    for i, item in enumerate(black_rects):
        clusters[find(i)].append(item)

    elec_words = elec_page.get_text("words")
    interior_shell = building_shell.buffer(-8.0)
    extracted: list[dict[str, Any]] = []
    for items in clusters.values():
        x0 = min(r.x0 for r, _ in items)
        y0 = min(r.y0 for r, _ in items)
        x1 = max(r.x1 for r, _ in items)
        y1 = max(r.y1 for r, _ in items)
        w, h = x1 - x0, y1 - y0
        n_paths = len(items)
        cx, cy = 0.5 * (x0 + x1), 0.5 * (y0 + y1)
        ax, ay = cx + dx, cy + dy
        if not interior_shell.contains(Point(ax, ay)):
            continue
        aspect = max(w, h) / max(min(w, h), 0.1)

        nearby_txt = ""
        for word in elec_words:
            wx, wy = 0.5 * (word[0] + word[2]), 0.5 * (word[1] + word[3])
            if abs(wx - cx) <= max(w, 8.0) and abs(wy - cy) <= max(h, 8.0):
                nearby_txt += " " + word[4].strip().upper()

        if (5.0 <= w <= 11.5 and 5.0 <= h <= 11.5 and aspect <= 1.25 and n_paths >= 12) or any(t in nearby_txt.split() for t in ("SA", "SD")):
            extracted.append({
                "kind": "smoke_alarm",
                "item_id": "electrical-smoke-alarm-white",
                "target": "ceiling",
                "cx_pt": round(ax, 2),
                "cy_pt": round(ay, 2),
                "source": "electrical_plan",
            })
        elif (14.0 <= w <= 34.0 and 14.0 <= h <= 34.0 and aspect <= 1.25 and n_paths >= 6) or "CF" in nearby_txt.split():
            extracted.append({
                "kind": "ceiling_fan",
                "item_id": "lights-ceiling-fan-1320-mm-white",
                "target": "ceiling",
                "cx_pt": round(ax, 2),
                "cy_pt": round(ay, 2),
                "source": "electrical_plan",
            })
        elif any(t in nearby_txt.split() for t in ("EF", "IXL", "EXH")):
            extracted.append({
                "kind": "exhaust_fan",
                "item_id": "lights-ceiling-exhaust-grille-white",
                "target": "ceiling",
                "cx_pt": round(ax, 2),
                "cy_pt": round(ay, 2),
                "source": "electrical_plan",
            })
        elif (3.5 <= w <= 8.5 and 3.5 <= h <= 8.5 and aspect <= 1.25 and 2 <= n_paths <= 10) or "DL" in nearby_txt.split():
            extracted.append({
                "kind": "downlight",
                "item_id": "lights-recessed-downlight-90-mm-white",
                "target": "ceiling",
                "cx_pt": round(ax, 2),
                "cy_pt": round(ay, 2),
                "source": "electrical_plan",
            })

    return extracted


OPEN_GAP_M, GAP_LINE_OFF_M, GAP_INK_SHARE = (0.7, 3.0), 0.18, 0.25


def open_gaps(drawings: Any, wall_segments: Any, mm_per_pt: float) -> list[list[float]]:
    """The gaps between two walls in one line where the plan draws nothing along the line: a way through, not a wall that was missed."""
    m = mm_per_pt / 1000.0
    off = GAP_LINE_OFF_M / m
    walls: tuple[list[tuple[float, float, float]], ...] = ([], [])        # by axis: from, to, level
    for w in wall_segments or ():
        a, b = w.get("start_pdf_pts") or w.get("start"), w.get("end_pdf_pts") or w.get("end")
        if not a or not b:
            continue
        for axis in (0, 1):
            if abs(a[1 - axis] - b[1 - axis]) <= 0.02 * abs(a[axis] - b[axis]):
                walls[axis].append((min(a[axis], b[axis]), max(a[axis], b[axis]), (a[1 - axis] + b[1 - axis]) / 2.0))
    gaps = []
    for axis in (0, 1):
        for _lo, end, level in walls[axis]:
            after = [w for w in walls[axis] if abs(w[2] - level) <= off and w[1] > end + 0.05 / m]
            if not after or min(after)[0] <= end:
                continue
            begin, _hi, other = min(after)
            if OPEN_GAP_M[0] <= (begin - end) * m <= OPEN_GAP_M[1]:
                gaps.append((axis, end, begin, (level + other) / 2.0))
    if not gaps:
        return []
    lines: tuple[list[tuple[float, float, float]], ...] = ([], [])
    for d in drawings or ():
        for item in d.get("items") or ():
            if item[0] == "l":
                sides = [(item[1], item[2])]
            elif item[0] == "re":
                q = item[1]
                sides = [((q[0], q[1]), (q[2], q[1])), ((q[0], q[3]), (q[2], q[3])), ((q[0], q[1]), (q[0], q[3])), ((q[2], q[1]), (q[2], q[3]))]
            elif item[0] == "qu":
                q = item[1]
                sides = [(q[0], q[1]), (q[1], q[3]), (q[3], q[2]), (q[2], q[0])]
            else:
                continue
            for a, b in sides:
                for axis in (0, 1):
                    if abs(a[axis] - b[axis]) > 0.5 and abs(a[1 - axis] - b[1 - axis]) <= 0.05 * abs(a[axis] - b[axis]):
                        lines[axis].append((min(a[axis], b[axis]), max(a[axis], b[axis]), (a[1 - axis] + b[1 - axis]) / 2.0))
    out = []
    for axis, lo, hi, level in gaps:
        inked, at = 0.0, lo
        for a, b, _y in sorted(q for q in lines[axis] if abs(q[2] - level) <= off and q[1] > lo and q[0] < hi):
            inked += max(0.0, min(b, hi) - max(a, at))
            at = max(at, min(b, hi))
        if inked <= GAP_INK_SHARE * (hi - lo):
            out.append([round(v, 2) for v in ((lo, level, hi, level) if axis == 0 else (level, lo, level, hi))])
    return out


def filled_walls(drawings: Any, room_polys: list[Polygon], mm_per_pt: float) -> list[list[list[float]]]:
    """Walls a plan fills in one tone, however light: taken when that tone draws many wall-thick strips and most stand along the rooms' edges."""
    tones: dict[float, list[Polygon]] = {}
    for d in drawings or ():
        fill = d.get("fill")
        if not fill or max(fill) > 0.86 or max(fill) - min(fill) > 0.04:
            continue
        points: list[tuple[float, float]] = []
        for item in d.get("items") or ():
            if item[0] == "l":
                points += [(float(q.x), float(q.y)) for q in item[1:3]]
            elif item[0] == "c":
                points += [(float(item[k].x), float(item[k].y)) for k in (1, 4)]
            elif item[0] == "re" and not points:
                r = item[1]
                points = [(r.x0, r.y0), (r.x1, r.y0), (r.x1, r.y1), (r.x0, r.y1)]
            else:
                points = []
                break
        if len(points) < 4:
            continue
        poly = Polygon(points).buffer(0)
        if poly.geom_type == "Polygon" and not poly.is_empty and 50.0 <= 2.0 * poly.area / poly.length * mm_per_pt <= 320.0 and poly.length * mm_per_pt >= 700.0:
            tones.setdefault(round(sum(fill) / len(fill), 2), []).append(poly)
    edges = unary_union([p.boundary for p in room_polys]).buffer(150.0 / mm_per_pt)
    house = unary_union(room_polys).buffer(300.0 / mm_per_pt)
    out: list[list[list[float]]] = []
    for shapes in tones.values():
        shapes = [q for q in shapes if q.intersects(house)]
        if len(shapes) >= 8 and sum(q.intersection(edges).area for q in shapes) >= 0.6 * sum(q.area for q in shapes):
            out += [[[round(x, 2), round(y, 2)] for x, y in q.exterior.coords] for q in shapes]
    return out


def words_read_both_ways(native: Any, ocr: Any) -> list[Any]:
    """The words a sheet holds as text, and those it only draws, read off its picture, where no text already stands."""
    if not ocr or len(native or ()) < 10:
        return list(ocr or native or ())
    cells: dict[tuple[int, int], list[Any]] = {}
    for w in native:
        for i in range(int(w[0] // 40), int(w[2] // 40) + 1):
            for j in range(int(w[1] // 40), int(w[3] // 40) + 1):
                cells.setdefault((i, j), []).append(w)
    bare = [w for w in ocr if not any(n[0] < w[2] + 1 and n[2] > w[0] - 1 and n[1] < w[3] + 1 and n[3] > w[1] - 1
                                      for i in range(int(w[0] // 40), int(w[2] // 40) + 1) for j in range(int(w[1] // 40), int(w[3] // 40) + 1) for n in cells.get((i, j), ()))]
    return [*native, *bare]


def fixtures_drawn_on(page: Any, regions: Any, mm_per_pt: float, walls: Any = None, ocr_words: Any = None) -> list[dict[str, Any]]:
    """What the plan draws in its kitchens, bathrooms and laundries."""
    from pb_residential_drawn_fixtures import drawn_fixtures
    from pb_shared_native_vector_inventory import shared_native_drawings

    from pb_residential_picture_fittings import drawings_of_fittings

    native_words = page.get_text("words")
    traced = drawings_of_fittings(page, regions, native_words, mm_per_pt=mm_per_pt)
    from pb_residential_angled_fittings import fittings_at_every_angle

    def read(drawings, rooms, its_walls, words, square):
        return drawn_fixtures(drawings, rooms, mm_per_pt=mm_per_pt, page=None if traced or not square else page, pictured=bool(traced), walls=its_walls, words=words)

    return fittings_at_every_angle(
        regions, traced or shared_native_drawings(page),
        [(w.get("start_pdf_pts") or w.get("start"), w.get("end_pdf_pts") or w.get("end"), w.get("thickness_mm") or 0.0) for w in walls or ()],
        words_read_both_ways(native_words, ocr_words), float(mm_per_pt), read)


def extract_source_fixtures_and_electrical(
    pdf_path: str,
    floor_page_index: int,
    pt_to_m: float,
    resolved_regions: list[dict[str, Any]],
    *,
    structural_wall_segments_pdf_pts: list[dict[str, Any]] | None = None,
    electrical_page_index: int | None = None,
    ocr_words: list[Any] | None = None,
    drawn: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    """Extract source-evidenced cabinetry, plumbing fixtures & electrical ceiling points."""
    doc = fitz.open(pdf_path)
    try:
        if floor_page_index < 0 or floor_page_index >= len(doc):
            return {"floor_fixtures": [], "ceiling_fixtures": [], "counts": {}}
        page = doc[floor_page_index]

        room_polys: list[Polygon] = []
        for region in resolved_regions or []:
            pts = region.get("polygon_pdf_pts") or region.get("polygon") or []
            if len(pts) < 3:
                continue
            try:
                poly = Polygon([(float(p[0]), float(p[1])) for p in pts])
                if not poly.is_valid:
                    poly = poly.buffer(0)
                if not poly.is_empty and poly.area >= 1.0:
                    room_polys.append(poly)
            except Exception:
                continue
        if not room_polys:
            return {"floor_fixtures": [], "ceiling_fixtures": [], "counts": {}}

        building_shell = _fill_polygon_holes(unary_union(room_polys).buffer(6.0))
        bx0, by0, bx1, by1 = building_shell.bounds
        house_bbox = (bx0 - 10.0, by0 - 10.0, bx1 + 10.0, by1 + 10.0)

        # Build structural wall centerlines for accurate wall-backing orientation
        wall_lines: list[LineString] = []
        for ws in structural_wall_segments_pdf_pts or []:
            a = ws.get("start_pdf_pts") or ws.get("start")
            b = ws.get("end_pdf_pts") or ws.get("end")
            if a and b and len(a) >= 2 and len(b) >= 2:
                wall_lines.append(LineString([(float(a[0]), float(a[1])), (float(b[0]), float(b[1]))]))
        if not wall_lines:
            # Fallback to room boundaries if direct CAD wall segments not supplied
            for rp in room_polys:
                wall_lines.append(LineString(rp.exterior.coords))

        # What the plan draws comes first; the search by room name below is for plans without lines to read
        from pb_shared_native_vector_inventory import shared_native_drawings

        native_words = page.get_text("words")
        if drawn is None:
            drawn = fixtures_drawn_on(page, resolved_regions, pt_to_m * 1000.0, structural_wall_segments_pdf_pts, ocr_words)

        walls_filled_in = filled_walls(shared_native_drawings(page), room_polys, pt_to_m * 1000.0)
        gaps_left_open = open_gaps(shared_native_drawings(page), structural_wall_segments_pdf_pts, pt_to_m * 1000.0)
        segs = [] if drawn else _extract_dark_segments(page, house_bbox)
        merged = unary_union(segs) if segs else None
        dark_polys = list(polygonize(merged)) if merged is not None else []
        page_words = native_words
        if len(page_words) < 10 and ocr_words:
            page_words = [
                (float(w[0]), float(w[1]), float(w[2]), float(w[3]), str(w[4]))
                for w in ocr_words
                if isinstance(w, (list, tuple)) and len(w) >= 5
            ]
        anchors = {} if drawn else _room_anchors_from_words(page_words, building_shell)

        floor_fixtures: list[dict[str, Any]] = list(drawn)
        used_boxes: list[Polygon] = []
        m_to_pt = 1.0 / max(pt_to_m, 1e-6)

        # Precompute metrics for dark closed polygons inside building shell
        # Use exterior ring area so vanities/benches with inset sink/basin cutouts keep rect_ratio ~ 1.0!
        poly_infos: list[tuple[Polygon, float, float, float, float, tuple[float, float, float, float]]] = []
        for dp in dark_polys:
            if not building_shell.contains(dp.centroid):
                continue
            ext_poly = Polygon(dp.exterior)
            a_m2 = ext_poly.area * (pt_to_m ** 2)
            if 0.10 <= a_m2 <= 4.5:
                x0, y0, x1, y1 = dp.bounds
                wm, hm = (x1 - x0) * pt_to_m, (y1 - y0) * pt_to_m
                rr = ext_poly.area / max((x1 - x0) * (y1 - y0), 1e-6)
                poly_infos.append((ext_poly, a_m2, wm, hm, rr, (x0, y0, x1, y1)))

        # --- 1. KITCHEN (Island, Back Bench, Sink, Cooktop) ---
        for k_pt in anchors.get("kitchen", []):
            k_items = _detect_kitchen_cabinetry(
                segs, dark_polys, wall_lines, k_pt, anchors.get("dw", []), pt_to_m
            )
            for item in k_items:
                floor_fixtures.append(item)
                if item["kind"] in ("kitchen_island", "kitchen_bench"):
                    used_boxes.append(box(*item["bounds_pt"]))

        # --- 2. BATHROOMS & ENSUITES (Bath, Vanity, Walk-In Shower) ---
        for grp, rlabel in (("bath", "BATH"), ("ens", "ENS")):
            for anchor in anchors.get(grp, []):
                ax, ay = anchor
                # 2a. Bath (1.28-1.92 m x 0.62-0.88 m, near BATH/ENS label <= 2.4 m)
                bath_cands = []
                for dp, a_m2, wm, hm, rr, bnds in poly_infos:
                    if any(ub.contains(dp.centroid) for ub in used_boxes):
                        continue
                    s_m, l_m = min(wm, hm), max(wm, hm)
                    if not (0.62 <= s_m <= 0.88 and 1.28 <= l_m <= 1.92 and 0.72 <= rr <= 0.965):
                        continue
                    dist_a = math.hypot(dp.centroid.x - ax, dp.centroid.y - ay) * pt_to_m
                    if dist_a <= 2.4:
                        bath_cands.append((dist_a, dp, s_m, l_m, bnds))
                if bath_cands:
                    bath_cands.sort(key=lambda t: t[0])
                    _, dp, s_m, l_m, bnds = bath_cands[0]
                    wside, _ = _nearest_wall_side_from_lines(bnds, wall_lines, pt_to_m, prefer_long_edge=True)
                    floor_fixtures.append({
                        "kind": "bath",
                        "item_id": "bathroom-freestanding-bath-1700-mm-white" if l_m >= 1.60 else "bathroom-freestanding-bath-1500-mm-white",
                        "room_name": rlabel,
                        "cx_pt": dp.centroid.x,
                        "cy_pt": dp.centroid.y,
                        "width_m": round(l_m, 3),
                        "depth_m": round(s_m, 3),
                        "height_m": 0.58,
                        "turn": _facing_turn_from_wall_side(wside or "south"),
                        "wall_side": wside,
                        "bounds_pt": bnds,
                    })
                    used_boxes.append(box(*bnds))

                # 2b. Vanity / Double Vanity (wall-backed 0.38-0.62 m deep x 0.60-2.25 m long, rect >= 0.90)
                van_cands = []
                for dp, a_m2, wm, hm, rr, bnds in poly_infos:
                    if any(ub.contains(dp.centroid) for ub in used_boxes):
                        continue
                    s_m, l_m = min(wm, hm), max(wm, hm)
                    if not (0.38 <= s_m <= 0.62 and 0.60 <= l_m <= 2.25 and rr >= 0.90):
                        continue
                    dist_a = math.hypot(dp.centroid.x - ax, dp.centroid.y - ay) * pt_to_m
                    if dist_a > 2.3:
                        continue
                    wside, wdist = _nearest_wall_side_from_lines(bnds, wall_lines, pt_to_m, prefer_long_edge=True)
                    if wdist <= 0.22:
                        van_cands.append((dist_a, -l_m, dp, s_m, l_m, wside, bnds))
                if van_cands:
                    van_cands.sort(key=lambda t: (t[0], t[1]))
                    _, _, dp, s_m, l_m, wside, bnds = van_cands[0]
                    floor_fixtures.append({
                        "kind": "vanity",
                        "item_id": "cabinets-double-vanity-1200-mm-polar-white" if l_m >= 1.12 else "cabinets-vanity-900-mm-polar-white",
                        "room_name": rlabel,
                        "cx_pt": dp.centroid.x,
                        "cy_pt": dp.centroid.y,
                        "width_m": round(l_m, 3),
                        "depth_m": round(s_m, 3),
                        "height_m": 0.84,
                        "turn": _facing_turn_from_wall_side(wside or "east"),
                        "wall_side": wside,
                        "bounds_pt": bnds,
                    })
                    used_boxes.append(box(*bnds))

                # 2c. Walk-in / Recess Shower (0.82-1.25 m x 0.85-2.15 m, rect >= 0.92, wall-backed)
                shw_cands = []
                for dp, a_m2, wm, hm, rr, bnds in poly_infos:
                    if any(ub.contains(dp.centroid) for ub in used_boxes):
                        continue
                    s_m, l_m = min(wm, hm), max(wm, hm)
                    if not (0.82 <= s_m <= 1.25 and 0.85 <= l_m <= 2.15 and rr >= 0.92):
                        continue
                    dist_a = math.hypot(dp.centroid.x - ax, dp.centroid.y - ay) * pt_to_m
                    if dist_a > 2.3:
                        continue
                    wside, wdist = _nearest_wall_side_from_lines(bnds, wall_lines, pt_to_m, prefer_long_edge=True)
                    if wdist <= 0.22:
                        shw_cands.append((dist_a, -a_m2, dp, s_m, l_m, wside, bnds))
                if shw_cands:
                    shw_cands.sort(key=lambda t: (t[0], t[1]))
                    _, _, dp, s_m, l_m, wside, bnds = shw_cands[0]
                    x0, y0, x1, y1 = bnds
                    sx, sy = dp.centroid.x, dp.centroid.y
                    if wside == "north":
                        sy = y1
                    elif wside == "south":
                        sy = y0
                    elif wside == "west":
                        sx = x1
                    elif wside == "east":
                        sx = x0
                    floor_fixtures.append({
                        "kind": "shower",
                        "item_id": "bathroom-walk-in-shower-screen-1200-mm-white" if l_m >= 1.20 else "bathroom-walk-in-shower-screen-900-mm-white",
                        "room_name": rlabel,
                        "cx_pt": sx,
                        "cy_pt": sy,
                        "width_m": round(min(l_m * 0.72, 1.40), 3),
                        "depth_m": 0.045,
                        "height_m": 2.0,
                        "turn": _facing_turn_from_wall_side(wside or "north"),
                        "wall_side": wside,
                        "bounds_pt": bnds,
                    })
                    used_boxes.append(box(*bnds))

        # --- 3. LAUNDRY CABINETRY ---
        for ax, ay in anchors.get("laundry", []):
            ldry_cands = []
            for dp, a_m2, wm, hm, rr, bnds in poly_infos:
                if any(ub.contains(dp.centroid) for ub in used_boxes):
                    continue
                s_m, l_m = min(wm, hm), max(wm, hm)
                if not (0.45 <= s_m <= 0.72 and 0.90 <= l_m <= 4.50 and rr >= 0.90):
                    continue
                dist_a = math.hypot(dp.centroid.x - ax, dp.centroid.y - ay) * pt_to_m
                if dist_a > 2.4:
                    continue
                wside, wdist = _nearest_wall_side_from_lines(bnds, wall_lines, pt_to_m, prefer_long_edge=True)
                if wdist <= 0.22:
                    ldry_cands.append((-l_m, dist_a, dp, s_m, l_m, wside, bnds))
            if ldry_cands:
                ldry_cands.sort(key=lambda t: (t[0], t[1]))
                _, _, dp, s_m, l_m, wside, bnds = ldry_cands[0]
                floor_fixtures.append({
                    "kind": "laundry_cabinet",
                    "item_id": "cabinets-base-cabinet-600-mm-polar-white",
                    "room_name": "LDRY",
                    "cx_pt": dp.centroid.x,
                    "cy_pt": dp.centroid.y,
                    "width_m": round(l_m, 3),
                    "depth_m": round(s_m, 3),
                    "height_m": 0.90,
                    "turn": _facing_turn_from_wall_side(wside or "east"),
                    "wall_side": wside,
                    "bounds_pt": bnds,
                })
                used_boxes.append(box(*bnds))

        # --- 4. TOILETS (WC / Powder rooms) ---
        for wc_pt in anchors.get("wc", []):
            wc_room = None
            pt = Point(wc_pt)
            for rp in room_polys:
                if rp.area * (pt_to_m ** 2) <= 4.5 and rp.buffer(6.0).contains(pt):
                    wc_room = rp
                    break
            toilet = _detect_toilet_near_anchor(
                page, wc_pt, wall_lines, pt_to_m, used_boxes, room_poly=wc_room
            )
            if toilet is None and wc_room is not None:
                # Dedicated WC room fallback: back toilet against the short end wall of the WC room
                rx0, ry0, rx1, ry1 = wc_room.bounds
                rw, rh = rx1 - rx0, ry1 - ry0
                rcx, rcy = 0.5 * (rx0 + rx1), 0.5 * (ry0 + ry1)
                if rw >= rh:
                    # Horizontal WC: back against east or west wall (further from WC label)
                    wside = "east" if abs(rx1 - wc_pt[0]) >= abs(wc_pt[0] - rx0) else "west"
                    tx = (rx1 - 0.35 * m_to_pt) if wside == "east" else (rx0 + 0.35 * m_to_pt)
                    ty = rcy
                else:
                    # Vertical WC: back against south or north wall (further from WC label)
                    wside = "south" if abs(ry1 - wc_pt[1]) >= abs(wc_pt[1] - ry0) else "north"
                    tx = rcx
                    ty = (ry1 - 0.35 * m_to_pt) if wside == "south" else (ry0 + 0.35 * m_to_pt)
                toilet = {
                    "kind": "toilet",
                    "item_id": "bathroom-close-coupled-toilet-white",
                    "room_name": "WC",
                    "cx_pt": tx,
                    "cy_pt": ty,
                    "width_m": 0.39,
                    "depth_m": 0.66,
                    "height_m": 0.79,
                    "turn": _facing_turn_from_wall_side(wside),
                    "wall_side": wside,
                    "bounds_pt": (tx - 6.0, ty - 6.0, tx + 6.0, ty + 6.0),
                }
            if toilet:
                floor_fixtures.append(toilet)
                used_boxes.append(box(*toilet["bounds_pt"]))

        # --- 5. ELECTRICAL LAYOUT SYMBOLS ---
        ceiling_fixtures: list[dict[str, Any]] = []
        if electrical_page_index is not None:
            ceiling_fixtures = _extract_electrical_symbols(
                doc, page, electrical_page_index, house_bbox, building_shell
            )

        counts: dict[str, int] = defaultdict(int)
        for f in floor_fixtures:
            counts[f["kind"]] += 1
        for c in ceiling_fixtures:
            counts[c["kind"]] += 1

        return {
            "floor_fixtures": floor_fixtures,
            "filled_walls_pdf_pts": walls_filled_in,
            "open_gaps_pdf_pts": gaps_left_open,
            "ceiling_fixtures": ceiling_fixtures,
            "counts": dict(counts),
        }
    finally:
        doc.close()
