"""A closed space with its name and its area printed in it is that room, whatever the name, when the area is the one measured."""
from __future__ import annotations

import re
from typing import Any, Mapping, Sequence

AREA_AGREES = 0.03
AREA_ROUNDED_M2 = 0.6
LEAST_M2 = 3.0
_AREA_RE = re.compile(r"^(\d{1,4}(?:\.\d{1,2})?)\s*(?:M2|M²|SQM|㎡)?$", re.IGNORECASE)
_UNIT_RE = re.compile(r"^(?:M2|M²|SQM|㎡)\.?$", re.IGNORECASE)
_NO_FLOOR_RE = re.compile(r"\b(?:LIFT|VOID|RISER|DUCT|SHAFT|PLANTER|GARDEN|ROOF|TANK)\b", re.IGNORECASE)
_NO_NAME_RE = re.compile(r"\b(?:ADDITIONS?|EXTENSION|AREA|TOTAL|FLOOR|UNIT|LOT|SITE|HOUSE|DWELLING|EXISTING|PROPOSED|GFA|NLA)\b")      # what the figure is of, not a room


def _lines(tokens) -> list[list[tuple]]:
    """Words that stand on one line close together, left to right."""
    out: list[list[tuple]] = []
    for t in sorted(tokens, key=lambda t: (round(t[2]), t[1])):
        tall = t[4] - t[2]
        row = next((r for r in out if abs(r[-1][2] - t[2]) <= 0.4 * tall and -0.5 * tall <= t[1] - r[-1][3] <= 1.2 * tall), None)
        if row is None:
            out.append([t])
        else:
            row.append(t)
    return out


def rooms_with_their_area_printed(regions: Sequence[Mapping[str, Any]], words: Sequence[Sequence[Any]], *, mm_per_pt: float) -> list[dict[str, Any]]:
    from shapely.geometry import Point, Polygon

    from pb_residential_wall_envelope import OUTDOOR_SPACE_RE

    toks = [(str(w[4]).strip(), *(float(v) for v in w[:4])) for w in words or () if str(w[4]).strip()]
    out = []
    for r in regions:
        row = dict(r)
        out.append(row)
        if row.get("role") != "unclassified_enclosed_region" or len(row.get("polygon_pdf_pts") or ()) < 3 or row.get("roof_below"):
            continue
        shape = Polygon(row["polygon_pdf_pts"], [h for h in row.get("interior_hole_rings_pdf_pts") or () if len(h) >= 3]).buffer(0)
        area = shape.area * (mm_per_pt / 1000.0) ** 2
        if area < LEAST_M2:
            continue
        lines = _lines([t for t in toks if shape.contains(Point((t[1] + t[3]) / 2, (t[2] + t[4]) / 2))])
        said = set()
        for line in lines:
            text = " ".join(t[0] for t in line)
            m = _AREA_RE.match(line[0][0])
            if not m or not (len(line) == 1 and not line[0][0].replace(".", "").isdigit() or len(line) == 2 and _UNIT_RE.match(line[1][0])):
                continue
            if abs(float(m.group(1)) - area) > max(AREA_AGREES * area, AREA_ROUNDED_M2):
                continue
            x, top, tall = (line[0][1] + line[-1][3]) / 2, min(t[2] for t in line), line[0][4] - line[0][2]
            above = [q for q in lines if q is not line and 0 <= top - max(t[4] for t in q) + 0.6 * tall <= 2.0 * tall and q[0][1] - tall <= x <= q[-1][3] + tall]
            if above:
                name = " ".join(t[0] for t in max(above, key=lambda q: max(t[4] for t in q))).upper()
                if re.fullmatch(r"[A-Z][A-Z &/.'-]{2,30}", name) and text != name and not _NO_FLOOR_RE.search(name) and not _NO_NAME_RE.search(name) and not OUTDOOR_SPACE_RE.search(name):
                    said.add(name)
        if len(said) == 1:
            name = next(iter(said))
            name = "SERVICES ROOM" if name in ("SERVICE", "SERVICES") else name       # with its own floor area, and not a duct
            row.update(labels=[name], display_name=name, role="named_region", name_basis="its_name_over_an_area_that_agrees")
    return out
