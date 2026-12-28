"""Windows and doors named on the dimension lines round the plan: "W4 2070", or D1 over 1080.

Such a sheet says which opening it is, how wide it is and, by the ticks each side, exactly where it stands in the wall behind the dimension
line. That places the opening whatever way the drafter draws it in the wall, even as a solid bar."""
from __future__ import annotations

import re
from typing import Any, Iterable, Mapping, Sequence

NAMED_THERE = "named_on_the_dimension_line"
SIZE_SLIP = 0.03
SIZE_SLIP_MM = 40.0
WALL_FROM_THE_LINE_MM = 15000.0          # a wall set back behind another part of the house
WALL_STRIP_MM = 110.0
WIDEST_MM = {"W": 6500.0, "D": 7000.0}
NARROWEST_MM = {"W": 300.0, "D": 600.0}
WIDEST_LEAF_MM = 1250.0
TAG_RE = re.compile(r"(W|D)\s?(\d{1,2}[A-Z]?)")
TAG_AND_SIZE_RE = re.compile(r"(W|D)\s?(\d{1,2}[A-Z]?)[\s:]+(\d{3,4})")


def tagged_sizes(tokens: Iterable[tuple[str, tuple[float, float, float, float]]]) -> list[tuple[str, str, tuple[float, float, float, float]]]:
    """(tag, size, box) for each size with an opening's tag printed on its line or straight over it."""
    tokens = [(str(t).strip().upper(), tuple(float(v) for v in b)) for t, b in tokens]
    out = []
    for text, box in tokens:
        m = TAG_AND_SIZE_RE.fullmatch(text)
        if m:
            out.append((m[1] + m[2], m[3], box))
    sizes = [(t, b) for t, b in tokens if re.fullmatch(r"\d{3,4}", t)]
    for text, t in tokens:
        m = TAG_RE.fullmatch(text)
        if not m:
            continue
        near = []
        for size, b in sizes:
            lies = 0 if b[2] - b[0] > b[3] - b[1] else 1                     # the way the lettering runs
            high = b[3 - lies] - b[1 - lies]
            middle, over = (t[lies] + t[lies + 2] - b[lies] - b[lies + 2]) / 2.0, (t[1 - lies] + t[3 - lies] - b[1 - lies] - b[3 - lies]) / 2.0
            ends = max(t[lies] - b[lies + 2], b[lies] - t[lies + 2])
            if abs(over) <= 0.4 * high and 0.0 <= ends <= 1.2 * high:
                near.append((ends, size, (min(t[0], b[0]), min(t[1], b[1]), max(t[2], b[2]), max(t[3], b[3]))))
            elif abs(middle) <= 0.35 * (b[lies + 2] - b[lies]) and 0.5 * high <= abs(over) <= 1.5 * high:
                near.append((abs(over), size, b))
        if len(near) == 1:
            out.append((m[1] + m[2], near[0][1], near[0][2]))
    return out


def openings_named_on_dimension_lines(tokens, drawings, outer_wall: Mapping[str, Any], openings: Sequence[Mapping[str, Any]], *, mm_per_pt: float) -> list[dict[str, Any]]:
    """The openings those sizes place in the outside wall, less the ones already read there."""
    from pb_residential_scale_chains import dimension_intervals

    ring = [tuple(float(v) for v in p[:2]) for p in (outer_wall or {}).get("outer_ring_pdf_pts") or ()]
    named = tagged_sizes(tokens)
    if len(ring) < 4 or not named or not mm_per_pt:
        return []
    drawings = list(drawings)
    turned = sum(a[0] * b[1] - b[0] * a[1] for a, b in zip(ring, ring[1:] + ring[:1])) > 0
    walls = []                                                               # (axis, level, from, to, way in)
    for (x0, y0), (x1, y1) in zip(ring, ring[1:] + ring[:1]):
        if abs(y0 - y1) <= 0.1 < abs(x1 - x0):
            walls.append(("h", (y0 + y1) / 2.0, min(x0, x1), max(x0, x1), 1.0 if (x1 > x0) == turned else -1.0))
        elif abs(x0 - x1) <= 0.1 < abs(y1 - y0):
            walls.append(("v", (x0 + x1) / 2.0, min(y0, y1), max(y0, y1), -1.0 if (y1 > y0) == turned else 1.0))
    slip, strip = SIZE_SLIP_MM / mm_per_pt, WALL_STRIP_MM / mm_per_pt
    found: dict[str, dict[str, Any]] = {}
    twice: set[str] = set()
    for tag, size, box in named:
        width = float(size)
        if not NARROWEST_MM[tag[0]] <= width <= WIDEST_MM[tag[0]]:
            continue
        for i in dimension_intervals([(size, box)], drawings):
            if abs(i["drawn_pt"] * mm_per_pt - width) > max(SIZE_SLIP * width, SIZE_SLIP_MM):
                continue
            lo, hi = i["from_pt"], i["to_pt"]
            # the wall this dimension line faces: the nearest one on the house's side whose length takes in the whole size
            facing = [(abs(level - i["level_pt"]), level, way) for axis, level, a, b, way in walls
                      if axis == i["axis"] and a - slip <= lo and hi <= b + slip and way * (level - i["level_pt"]) > 0]
            if not facing or min(facing)[0] * mm_per_pt > WALL_FROM_THE_LINE_MM:
                continue
            _far, level, way = min(facing)
            across = sorted((level, level + way * strip))
            bounds = [lo, across[0], hi, across[1]] if i["axis"] == "h" else [across[0], lo, across[1], hi]
            category = "window" if tag[0] == "W" else ("door" if width <= WIDEST_LEAF_MM else "sliding_door")
            one = {"kind": "window" if tag[0] == "W" else "door", "opening_category": category, "label": tag, "tag_bound": True,
                   "axis": "horizontal" if i["axis"] == "h" else "vertical", "bounds_pdf_pts": [round(v, 3) for v in bounds],
                   "gap_width_mm": width, "measured_opening_width_mm": width, "wall_thickness_mm": WALL_STRIP_MM, "gap_kind": NAMED_THERE, "detector": NAMED_THERE,
                   "evidence_basis": NAMED_THERE, "width_basis": "printed_with_its_tag_on_the_dimension_line", "glazing_line_count": 0,
                   "inner_line_intervals_pdf_pts": [], "physical_opening_authenticated": False}
            if tag in found and max(abs(a - b) for a, b in zip(found[tag]["bounds_pdf_pts"], one["bounds_pdf_pts"])) > slip:
                twice.add(tag)
            found.setdefault(tag, one)
    out = []
    for tag, one in found.items():
        axis = 0 if one["axis"] == "horizontal" else 1
        b = one["bounds_pdf_pts"]
        deep = 400.0 / mm_per_pt
        there = [o for o in openings if len(o.get("bounds_pdf_pts") or ()) == 4
                 and min(b[axis + 2], float(o["bounds_pdf_pts"][axis + 2])) - max(b[axis], float(o["bounds_pdf_pts"][axis])) > 0.2 * (b[axis + 2] - b[axis])
                 and float(o["bounds_pdf_pts"][1 - axis]) <= b[3 - axis] + deep and float(o["bounds_pdf_pts"][3 - axis]) >= b[1 - axis] - deep]
        if tag not in twice and not there:
            out.append(dict(one, opening_id=f"dimension-line-opening-{len(out) + 1:03d}"))
    return out
