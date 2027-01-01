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
