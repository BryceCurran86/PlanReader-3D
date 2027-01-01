"""The ceiling height a plan prints inside a room: [CL 2310] in the bedroom of a house whose other rooms are 2405."""
from __future__ import annotations

import re
from typing import Any, Mapping, Sequence

from shapely.geometry import Point, Polygon

LOWEST_MM, HIGHEST_MM = 2100.0, 4500.0
# FCL is left out: it gives a level, not a height off the floor
_NAMED = r"(?:C\.?L\.?|C\.?H\.?|C/H|CLG\.?(?:\s*H(?:EIGH)?T\.?)?|CEILING(?:\s*(?:HEIGHT|HT\.?))?)"
_SIZE = r"(\d[.,]\d{1,3}|\d{4})"
_NOTE = re.compile(rf"^[\[(]?\s*(?:{_NAMED}\s*[:=@-]?\s*{_SIZE}\s*(?:MM|M)?|{_SIZE}\s*(?:MM|M)?\s*(?:HIGH\s+)?{_NAMED}(?:\s*HIGH)?)\s*[\])]?$", re.IGNORECASE)


def printed_height_mm(text: str) -> float | None:
    """2310 from "[CL 2310]", "CH: 2.7m" or "2,550 CLG". A range or a raked ceiling has no one height and gives nothing."""
    m = _NOTE.match(" ".join(str(text).split()))
    if not m:
        return None
    size = m.group(1) or m.group(2)
    value = float(size.replace(",", "")) if re.fullmatch(r"\d,\d{3}|\d{4}", size) else float(size.replace(",", ".")) * 1000.0
    return value if LOWEST_MM <= value <= HIGHEST_MM else None


def _lines(words: Sequence[Sequence[Any]]) -> list[tuple[str, float, float]]:
    """Each printed line with its middle; drawn lettering is already read a line at a time."""
    rows: dict[Any, list[Sequence[Any]]] = {}
    for n, w in enumerate(words or ()):
        if len(w) >= 5:
            rows.setdefault((w[5], w[6]) if len(w) >= 8 else ("read", n), []).append(w)
    out = []
    for row in rows.values():
        row = sorted(row, key=lambda w: w[7]) if len(row[0]) >= 8 else row
        out.append((" ".join(str(w[4]) for w in row), (min(float(w[0]) for w in row) + max(float(w[2]) for w in row)) / 2.0,
                    (min(float(w[1]) for w in row) + max(float(w[3]) for w in row)) / 2.0))
    return out


def room_ceiling_heights(regions: Sequence[Mapping[str, Any]], words: Sequence[Sequence[Any]]) -> dict[str, float]:
    """{region_id: mm} for each room with one ceiling height printed in it. Two different ones in a room settle nothing."""
    notes = [(mm, Point(x, y)) for text, x, y in _lines(words) if (mm := printed_height_mm(text)) is not None]
    if not notes:
        return {}
    rooms = []
    for r in regions or ():
        ring = r.get("polygon_pdf_pts") or ()
        if len(ring) >= 3 and r.get("region_id"):
            rooms.append((str(r["region_id"]), Polygon([(float(p[0]), float(p[1])) for p in ring]).buffer(0)))
    found: dict[str, set[float]] = {}
    for mm, at in notes:
        within = [(shape.area, rid) for rid, shape in rooms if shape.contains(at)]
        if within:
            found.setdefault(min(within)[1], set()).add(mm)          # a robe inside a bedroom is the smaller of the two
    return {rid: next(iter(heights)) for rid, heights in found.items() if len(heights) == 1}
