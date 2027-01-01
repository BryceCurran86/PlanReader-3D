"""A deck read together with the garden beside it keeps only its deck.

Where no wall parts the two, a coloured plan still does: the garden is painted green up to the deck's edge.
Only flat paint on top counts, and a plan without colour is left as it was read."""
from __future__ import annotations

from collections.abc import Iterable, Mapping, Sequence
from typing import Any

PLANTED_BASIS = "painted_as_planted_ground"
MIN_PLANTED_SHARE = 0.2
MIN_PLANTED_M2 = 2.0
MIN_DECK_M2 = 1.0
NARROWEST_MM = 400.0
_CELLS_PER_PT = 2.0


def _is_green(colour: Sequence[float]) -> bool:
    return len(colour) == 3 and colour[1] > colour[0] + 0.05 and colour[1] > colour[2] + 0.05


def _rings(path: Mapping[str, Any]) -> list[list[tuple[float, float]]]:
    """The closed outlines of one filled path; a curve is taken straight between its ends."""
    rings, run = [], []
    for item in path["items"]:
        if item[0] == "re":
            r = item[1]
            rings.append([(r.x0, r.y0), (r.x1, r.y0), (r.x1, r.y1), (r.x0, r.y1)])
        elif item[0] == "qu":
            q = item[1]
            rings.append([(p.x, p.y) for p in (q.ul, q.ur, q.lr, q.ll)])
        else:
            start, end = item[1], item[-1]
            if run and abs(run[-1][0] - start.x) + abs(run[-1][1] - start.y) > 0.1:
                rings.append(run)
                run = []
            run = run or [(start.x, start.y)]
            run.append((end.x, end.y))
    return [r for r in [*rings, run] if len(r) > 2]


def _planted(shape, fills):
    """The part of a space whose top paint is green."""
    import cv2
    import numpy as np
    from shapely.geometry import Polygon
    from shapely.ops import unary_union

    x0, y0, x1, y1 = shape.bounds
    green = np.zeros((int((y1 - y0) * _CELLS_PER_PT) + 2, int((x1 - x0) * _CELLS_PER_PT) + 2), np.uint8)
    for path in fills:
        r = path["rect"]
        if r.x1 <= x0 or r.x0 >= x1 or r.y1 <= y0 or r.y0 >= y1:
            continue
        rings = [np.round((np.array(ring) - (x0, y0)) * _CELLS_PER_PT).astype(np.int32) for ring in _rings(path)]
        if rings:
            cv2.fillPoly(green, rings, 1 if _is_green(path["fill"]) else 0)
    found, _ = cv2.findContours(green, cv2.RETR_CCOMP, cv2.CHAIN_APPROX_SIMPLE)
    if _ is None:
        return Polygon()
    solid, gaps = [], []
    for ring, (_n, _p, _c, parent) in zip(found, _[0]):
        if len(ring) > 2:
            (solid if parent < 0 else gaps).append(Polygon([(x / _CELLS_PER_PT + x0, y / _CELLS_PER_PT + y0) for x, y in ring[:, 0]]).buffer(0))
    return unary_union(solid).difference(unary_union(gaps)).intersection(shape)


def _pieces(shape) -> list[Any]:
    return sorted((g for g in getattr(shape, "geoms", [shape]) if g.geom_type == "Polygon" and not g.is_empty), key=lambda g: -g.area)


def _with_shape(region: Mapping[str, Any], shape, m2: float) -> dict[str, Any]:
    shape = shape.simplify(0.4)
    holes = [[[round(x, 2), round(y, 2)] for x, y in h.coords] for h in shape.interiors]
    return {**region, "area_m2": round(shape.area * m2, 3), "polygon_pdf_pts": [[round(x, 2), round(y, 2)] for x, y in shape.exterior.coords],
            "interior_hole_rings_pdf_pts": holes, "holes_pdf_pts": holes}


def decks_without_their_gardens(regions: Iterable[Mapping[str, Any]], drawings: Sequence[Mapping[str, Any]], *, mm_per_pt: float) -> list[dict[str, Any]]:
    """Every outdoor space with its planted ground taken out. The ground stays on the plan as a space of its own, in no total."""
    from shapely.geometry import Polygon

    from pb_residential_wall_envelope import _all_outdoors

    out = [dict(r) for r in regions]
    if not mm_per_pt:
        return out
    m2, half = (mm_per_pt / 1000.0) ** 2, NARROWEST_MM / 2.0 / mm_per_pt
    fills = None
    for i, r in enumerate(list(out)):
        ring = r.get("polygon_pdf_pts") or ()
        if r.get("role") != "named_region" or len(ring) < 3 or not _all_outdoors(str(r.get("display_name") or "")):
            continue
        if fills is None:
            fills = [d for d in drawings if d.get("fill") and "f" in str(d.get("type")) and (d.get("fill_opacity") is None or d["fill_opacity"] > 0.9)]
            if not any(_is_green(d["fill"]) for d in fills):
                return out
        shape = Polygon(ring, [h for h in r.get("interior_hole_rings_pdf_pts") or () if len(h) > 2]).buffer(0)
        if shape.is_empty:
            continue
        # a leaf over the deck's edge is not ground, and a gap between two shrubs is not deck
        ground = _planted(shape, fills).buffer(half, join_style=2).buffer(-2 * half, join_style=2).buffer(half, join_style=2).intersection(shape)
        if ground.area * m2 < MIN_PLANTED_M2 or ground.area < MIN_PLANTED_SHARE * shape.area:
            continue
        deck = [g for g in _pieces(shape.difference(ground).buffer(-half, join_style=2).buffer(half, join_style=2).intersection(shape)) if g.area * m2 >= MIN_DECK_M2]
        beds = [g for g in _pieces(ground) if g.area * m2 >= MIN_DECK_M2]
        name, rid = r["display_name"], r["region_id"]
        out[i] = None
        for n, g in enumerate(deck):
            piece = {**_with_shape(r, g, m2), "region_id": rid if n == 0 else f"{rid}-part-{n + 1}", "planted_ground_taken_out_m2": round(ground.area * m2, 3) if n == 0 else 0.0}
            if n == 0:
                out[i] = piece
            else:
                out.append(piece)
        for n, g in enumerate(beds):
            out.append({**_with_shape(r, g, m2), "region_id": f"{rid}-planted-{n + 1}", "labels": [], "role": "unclassified_enclosed_region",
                        "display_name": f"Planted ground beside {name}", "room_basis": PLANTED_BASIS})
    return [r for r in out if r is not None]


_COMMON_PARTS = ("LIFT", "LOBBY", "FOYER", "CORRIDOR")
LARGEST_PLAIN_DECK_M2 = 40.0


def decks_read_with_a_lobby(regions: Iterable[Mapping[str, Any]], words: Iterable[Sequence[Any]]) -> list[dict[str, Any]]:
    """Marks a large, oddly shaped deck that holds the building's lift or lobby: more than the deck is in it, and nothing drawn says where it ends."""
    from shapely.geometry import Point, Polygon

    from pb_residential_wall_envelope import _all_outdoors

    out = [dict(r) for r in regions]
    said = [(str(w[4]).strip(" .,:/").upper(), (w[0] + w[2]) / 2.0, (w[1] + w[3]) / 2.0) for w in words]
    for r in out:
        ring, name = r.get("polygon_pdf_pts") or (), str(r.get("display_name") or "")
        names = [p.strip().upper() for p in name.split("/")]
        entry = any(n in ("ENTRY", "MAIN ENTRY", "LOBBY", "ENTRY LOBBY", "FOYER") for n in names) and any(_all_outdoors(n) for n in names)
        if r.get("role") != "named_region" or len(ring) < 3 or float(r.get("area_m2") or 0.0) < LARGEST_PLAIN_DECK_M2 or not (entry or _all_outdoors(name)):
            continue
        shape = Polygon(ring).buffer(0)
        if shape.is_empty or shape.area > 0.5 * shape.minimum_rotated_rectangle.area:
            continue
        if entry or any(t in _COMMON_PARTS and shape.contains(Point(x, y)) for t, x, y in said):
            r["more_than_the_deck"] = True
    return out


NO_NAME_OUTSIDE = "PATIO (no name on plan)"


def spaces_parted_at_their_doors(regions: Iterable[Mapping[str, Any]], openings: Iterable[Mapping[str, Any]], names: Iterable[Sequence[Any]],
                                 drawings: Sequence[Mapping[str, Any]], *, mm_per_pt: float) -> list[dict[str, Any]]:
    """Two spaces read as one across a shut door are two: an entry hall is floor indoors, and the deck past its doors is not.

    Each part keeps the names printed in it. A part with none is outdoors when planted beds are painted in it; otherwise it keeps the joint name."""
    import math

    from shapely.geometry import LineString, Point, Polygon

    out: list[dict[str, Any]] = [dict(r) for r in regions]
    if not mm_per_pt:
        return out
    m2, printed = (mm_per_pt / 1000.0) ** 2, [(str(n[0]), Point(float(n[1]), float(n[2]))) for n in names]
    doors = []
    for o in openings:
        line = o.get("closed_line_pdf_pts") or ()
        if o.get("opening_category") == "door" and o.get("detector") == "drawn_swing_arc" and len(line) == 2:
            (x0, y0), (x1, y1) = line
            if length := math.hypot(x1 - x0, y1 - y0):
                ex, ey = (x1 - x0) * 350.0 / mm_per_pt / length, (y1 - y0) * 350.0 / mm_per_pt / length          # on into the jambs
                doors.append((LineString(line), LineString([(x0 - ex, y0 - ey), (x1 + ex, y1 + ey)])))
    done = []
    for r in out:
        ring = r.get("polygon_pdf_pts") or ()
        both = [n.strip() for n in str(r.get("display_name") or "").split("/") if n.strip()]
        if r.get("role") != "named_region" or len(ring) < 3 or len(both) < 2:
            done.append(r)
            continue
        shape = Polygon(ring, [h for h in r.get("interior_hole_rings_pdf_pts") or () if len(h) > 2]).buffer(0)
        parts = [shape]
        for door, cut in doors:
            if door.intersection(shape).length >= 0.8 * door.length:
                split = [g for part in parts for g in _pieces(part.difference(cut.buffer(0.3, cap_style=2))) if g.area * m2 >= MIN_DECK_M2]
                parts = split if len(split) > len(parts) else parts
        if len(parts) < 2:
            done.append(r)
            continue
        inside = [[n for n in both if any(said.upper() == n.upper() and g.covers(at) for said, at in printed)] for g in parts]
        if sum(bool(n) for n in inside) < 2:                 # both names on one side of the door: nothing says what the other side is
            done.append(r)
            continue
        green = [d for d in drawings if d.get("fill") and "f" in str(d.get("type")) and (d.get("fill_opacity") is None or d["fill_opacity"] > 0.9)]
        for k, (g, said) in enumerate(sorted(zip(parts, inside), key=lambda x: (not x[1], -x[0].area))):
            named = " / ".join(said)
            if not said:
                named = NO_NAME_OUTSIDE if _planted(g, green).area >= 0.1 * g.area else str(r["display_name"])
            done.append({**_with_shape(r, g, m2), "region_id": r["region_id"] if k == 0 else f"{r['region_id']}-past-door-{k}",
                         "display_name": named, "labels": said, "room_basis": "parted_at_a_shut_door"})
    return done


NO_NAME_LOBBY = "LOBBY (no name on plan)"
FINEST_PAVING_MM, COARSEST_PAVING_MM = 150.0, 1300.0
FEWEST_LINES = 4


def _paved_patches(shape, drawings: Sequence[Mapping[str, Any]], mm_per_pt: float) -> list[tuple[Any, float]]:
    """Every patch inside a space drawn with an even square grid, with the size of its squares. Two grids of another pen or size are two patches."""
    from statistics import median

    from shapely.geometry import LineString, box
    from shapely.ops import unary_union

    pens: dict[Any, dict[str, list[tuple[float, float, float]]]] = {}
    x0, y0, x1, y1 = shape.bounds
    for d in drawings:
        r = d["rect"]
        if not d.get("color") or "s" not in str(d.get("type")) or str(d.get("dashes") or "[] 0") != "[] 0" or r.x1 < x0 or r.x0 > x1 or r.y1 < y0 or r.y0 > y1:
            continue
        for item in d["items"]:
            if item[0] != "l":
                continue
            a, b = item[1], item[2]
            level = abs(a.y - b.y) < 0.1
            if level == (abs(a.x - b.x) < 0.1):
                continue
            inside = LineString([(a.x, a.y), (b.x, b.y)]).intersection(shape)
            for part in getattr(inside, "geoms", [inside]):
                if part.length * mm_per_pt >= 2 * FINEST_PAVING_MM:
                    px0, py0, px1, py1 = part.bounds
                    pen = (tuple(round(c, 2) for c in d["color"]), round(d.get("width") or 0.0, 2))
                    pens.setdefault(pen, {"level": [], "upright": []})["level" if level else "upright"].append((py0, px0, px1) if level else (px0, py0, py1))
    out = []
    for lines in pens.values():
        strips, sizes = [], []
        for way in ("level", "upright"):
            runs, gaps = sorted(set(lines[way])), {}
            for i, (at, lo, hi) in enumerate(runs):
                beside = next((a - at for a, l, h in runs[i + 1:] if a - at > 0.5 and min(hi, h) - max(lo, l) > 0.5 * min(hi - lo, h - l)), None)
                if beside is not None and FINEST_PAVING_MM <= beside * mm_per_pt <= COARSEST_PAVING_MM:
                    gaps[i] = beside
            if len(gaps) < FEWEST_LINES - 1:
                break
            # the edge of a paving is often drawn with its own pen, so the squares are the spacing that comes up most
            even = max(([g for g in gaps.values() if abs(g - each) <= 0.06 * each] for each in gaps.values()), key=len)
            size = median(even)
            if len(even) < FEWEST_LINES - 1 or len(even) < 0.4 * len(gaps):
                break
            half = 1.02 * size          # the last line may stand a whole square from the edge; the lines across it say where that is
            strips.append(unary_union([box(lo, at - half, hi, at + half) if way == "level" else box(at - half, lo, at + half, hi) for at, lo, hi in runs]))
            sizes.append(size)
        if len(strips) == 2 and abs(sizes[0] - sizes[1]) <= 0.1 * max(sizes):
            narrow = 200.0 / mm_per_pt
            patch = strips[0].intersection(strips[1]).intersection(shape).buffer(-narrow, join_style=2).buffer(narrow, join_style=2).intersection(shape)
            out += [(g, sizes[0] * mm_per_pt) for g in _pieces(patch)]
    return out


def decks_by_their_own_paving(regions: Iterable[Mapping[str, Any]], drawings: Sequence[Mapping[str, Any]], names: Iterable[Sequence[Any]],
                              openings: Iterable[Mapping[str, Any]], *, mm_per_pt: float) -> list[dict[str, Any]]:
    """A deck read together with the lobby is the patch of its own paving round its name.

    Another paving that several doors open on to is the lobby, floor indoors. What is left has no paving and no name, so it is in no total."""
    from shapely.geometry import LineString, Point, Polygon

    m2 = (mm_per_pt / 1000.0) ** 2 if mm_per_pt else 0.0
    said = [(str(n[0]).strip().upper(), Point(float(n[1]), float(n[2]))) for n in names]
    doors = [LineString(o["closed_line_pdf_pts"]) for o in openings if o.get("opening_category") == "door" and len(o.get("closed_line_pdf_pts") or ()) == 2]
    done: list[dict[str, Any]] = []
    for r in (dict(r) for r in regions):
        if not r.get("more_than_the_deck") or not m2:
            done.append(r)
            continue
        shape = Polygon(r["polygon_pdf_pts"], [h for h in r.get("interior_hole_rings_pdf_pts") or () if len(h) > 2]).buffer(0)
        name = str(r.get("display_name") or "").strip().upper()
        here = [at for text, at in said if text == name and shape.covers(at)]
        patches = _paved_patches(shape, drawings, mm_per_pt)
        decks = [g for g, _size in patches if any(g.covers(at) for at in here) and MIN_DECK_M2 <= g.area * m2 <= 0.5 * shape.area * m2]
        if not here or len(decks) != len(here):
            done.append(r)
            continue
        r.pop("more_than_the_deck")
        left = shape
        for k, g in enumerate(decks):
            done.append({**_with_shape(r, g, m2), "region_id": r["region_id"] if k == 0 else f"{r['region_id']}-paved-{k + 1}", "room_basis": "its_own_paving"})
            left = left.difference(g)
        lobbies = [g for g, _size in patches if g not in decks and g.area * m2 >= 2 * MIN_PLANTED_M2 and sum(d.distance(g) * mm_per_pt <= 400.0 for d in doors) >= 2]
        for k, g in enumerate(lobbies):
            g = g.difference(decks[0].buffer(0.1))
            if g.geom_type == "Polygon":
                done.append({**_with_shape(r, g, m2), "region_id": f"{r['region_id']}-lobby-{k + 1}", "labels": ["LOBBY"], "display_name": NO_NAME_LOBBY, "room_basis": "its_own_paving"})
                left = left.difference(g)
        half = NARROWEST_MM / 2.0 / mm_per_pt
        for k, g in enumerate(g for g in _pieces(left.buffer(-half, join_style=2).buffer(half, join_style=2)) if g.area * m2 >= MIN_DECK_M2):
            done.append({**_with_shape(r, g, m2), "region_id": f"{r['region_id']}-unnamed-{k + 1}", "labels": [], "role": "unclassified_enclosed_region",
                         "display_name": f"Unpaved space beside {r['display_name']}", "room_basis": "left_beside_paving"})
    return done


WALL_BETWEEN_MM = 400.0                     # the thickest wall between a lobby and the flats or the lift beside it
BOXED_IN = 0.85
PARTY_WALL_MM = 250.0


def outline_round_its_lobbies(envelope: Mapping[str, Any], regions: Iterable[Mapping[str, Any]], *, mm_per_pt: float) -> dict[str, Any]:
    """The outside wall taken round a lobby that was first read as part of a deck, and so was left out of the building.

    What stands beside the lobby goes in with it only when building closes it in on nearly every side, as it does a lift shaft; a void or a
    planter has an open side and stays out."""
    from shapely.geometry import Polygon
    from shapely.ops import unary_union

    from pb_residential_wall_envelope import outline_shape

    house = outline_shape(envelope)
    rows = [r for r in regions if r.get("room_basis") in ("its_own_paving", "left_beside_paving") and len(r.get("polygon_pdf_pts") or ()) >= 3]
    shape_of = lambda r: Polygon(r["polygon_pdf_pts"], [h for h in r.get("interior_hole_rings_pdf_pts") or () if len(h) > 2]).buffer(0)
    wall = WALL_BETWEEN_MM / mm_per_pt if mm_per_pt else 0.0
    lobbies = [g for g in (shape_of(r) for r in rows if r.get("display_name") == NO_NAME_LOBBY) if house is not None and g.distance(house) <= wall]
    lobbies = [g for g in lobbies if g.difference(house).area > 0.5 * g.area]
    if not lobbies:
        return dict(envelope)
    inside = unary_union([house, *lobbies])
    taken = list(lobbies)
    for g in sorted((shape_of(r) for r in rows if r.get("room_basis") == "left_beside_paving"), key=lambda g: g.area):
        edge = g.exterior
        if edge.length and edge.intersection(inside.buffer(wall, join_style=2)).length >= BOXED_IN * edge.length:
            taken.append(g)
            inside = inside.union(g)
    half = wall / 2.0
    # only the walls beside what was taken in are closed up: every other corner of the outline stays as it was traced
    beside = unary_union(taken).buffer(1.5 * wall, join_style=2)
    closed = inside.union(inside.buffer(half, join_style=2).buffer(-half, join_style=2).intersection(beside))
    # a slit thinner than a wall is the wall two flats share, not ground outside
    slit = PARTY_WALL_MM / 2.0 / mm_per_pt
    closed = closed.union(closed.buffer(slit, join_style=2).buffer(-slit, join_style=2))
    # what the building now goes right round (a shaft, a cupboard) is in it
    shapes = [Polygon(g.exterior) for g in getattr(closed, "geoms", [closed])]
    m = mm_per_pt / 1000.0
    shapes = sorted((g.simplify(0.05) for g in shapes if g.area * m * m >= MIN_PLANTED_M2), key=lambda g: -g.area)
    x0, y0, x1, y1 = shapes[0].bounds
    rings = [[[round(x, 3), round(y, 3)] for x, y in g.exterior.coords] for g in shapes]
    kept = {k: v for k, v in envelope.items() if k != "other_outer_rings_pdf_pts"}
    return {**kept, "outer_ring_pdf_pts": rings[0], **({"other_outer_rings_pdf_pts": rings[1:]} if rings[1:] else {}), "detached_part_count": len(rings) - 1,
            "perimeter_m": round(sum(g.exterior.length for g in shapes) * m, 3), "footprint_area_m2": round(sum(g.area for g in shapes) * m * m, 3),
            "bbox_m": [round((x1 - x0) * m, 3), round((y1 - y0) * m, 3)], "lobbies_taken_in": len(lobbies), "traced_perimeter_m": envelope.get("perimeter_m")}
