"""The concrete floors between storeys: what is left of each after its openings, its balconies, and its volume where a thickness is known."""
from __future__ import annotations

import re
from contextlib import contextmanager
from contextvars import ContextVar
from typing import Any, Mapping, Optional, Sequence

_SHAFT_RE = re.compile(r"(?:[A-Z]{0,8}\s+)?(?:LIFT|SHAFT|RISER|DUCT|CHUTE|STAIRS?|STAIRWELL|STAIRWAY)(?:\s+(?:SHAFT|WELL|RISER|DUCT))?(?:\s*(?:NO\.?\s*)?[A-Z0-9]{1,2})?", re.IGNORECASE)
_MARK_RE = re.compile(r"LIFT|SHAFT|RISERS?|DUCT", re.IGNORECASE)
LARGEST_SHAFT_M2 = 12.0
_BALCONY_RE = re.compile(r"\b(?:BALCON(?:Y|IES)|LOGGIA)\b", re.IGNORECASE)
_THICKNESS_RE = re.compile(r"\b(1[2-9]\d|2\d\d|3\d\d)\s*(?:MM)?\s*(?:THK\.?|THICK)?\s*SUSPENDED\s+(?:CONCRETE\s+|R\.?C\.?\s+)?SLABS?\b"
                           r"|\bSUSPENDED\s+(?:CONCRETE\s+|R\.?C\.?\s+)?SLABS?\W{1,4}(1[2-9]\d|2\d\d|3\d\d)\s*(?:MM|THK|THICK)", re.IGNORECASE)
_ENTERED: ContextVar[Optional[float]] = ContextVar("entered_upper_slab_thickness", default=None)
THICKNESS_KEY = "upper_slab"


@contextmanager
def upper_slab_thickness_entered(thickness_mm: Optional[float]):
    token = _ENTERED.set(float(thickness_mm) if thickness_mm and 80.0 <= float(thickness_mm) <= 600.0 else None)
    try:
        yield
    finally:
        _ENTERED.reset(token)


def printed_upper_slab_thickness(texts: Sequence[str]) -> Optional[tuple[int, int]]:
    """The one thickness the plans print for a suspended slab, with its page; None where they print none or several."""
    found: dict[int, int] = {}
    for page, text in enumerate(texts, 1):
        for m in _THICKNESS_RE.finditer(" ".join(str(text or "").split())):
            found.setdefault(int(m.group(1) or m.group(2)), page)
    return next(iter(found.items())) if len(found) == 1 else None


def _is_a_shaft(name: str) -> bool:
    """Every part of the name is a stair, lift or duct: "LIFT LOBBY" and "LIVING / STAIR" have a floor."""
    parts = [p.strip(" .()") for p in re.split(r"[/&,]", name) if p.strip(" .()")]
    return bool(parts) and all(_SHAFT_RE.fullmatch(p) for p in parts)


def _shape(ring):
    from shapely.geometry import Polygon

    return Polygon(ring).buffer(0) if len(ring or ()) >= 3 else None


def slab_of_this_floor(outer_wall: Mapping[str, Any] | None, regions: Sequence[Mapping[str, Any]], stairs: Sequence[Mapping[str, Any]],
                       mm_per_pt: float | None, printed_thickness: Optional[tuple[int, int]] = None, void_ids: Sequence[str] = (),
                       stairs_from_below: Sequence[int] = (), words: Sequence[Sequence[Any]] = ()) -> Optional[dict[str, Any]]:
    """Openings, balconies and edge of the slab a floor stands on, or None where its outside wall did not close."""
    from shapely.geometry import Point
    from shapely.ops import unary_union

    from pb_residential_stair_wells import stair_shape
    from pb_residential_wall_envelope import outline_shape

    outline = outline_shape(outer_wall) if (outer_wall or {}).get("status") == "CANDIDATE" else None
    if outline is None or not mm_per_pt:
        return None
    m2 = (float(mm_per_pt) / 1000.0) ** 2
    named = [(str(r.get("display_name") or ""), s) for r in regions if r.get("role") == "named_region" and (s := _shape(r.get("polygon_pdf_pts"))) is not None]
    shafts = [(n, s) for n, s in named if _is_a_shaft(n)]
    voids = [s for r in regions if str(r.get("region_id")) in set(map(str, void_ids)) and (s := _shape(r.get("polygon_pdf_pts"))) is not None]
    marks = [Point((w[0] + w[2]) / 2.0, (w[1] + w[3]) / 2.0) for w in words if _MARK_RE.fullmatch(str(w[4]).strip(" .,:()"))]
    enclosed = [s for r in regions if r.get("role") != "named_region" and (s := _shape(r.get("polygon_pdf_pts"))) is not None and s.area * m2 <= LARGEST_SHAFT_M2]
    marked = [s for s in enclosed if any(s.contains(p) for p in marks)]
    shafts += [("LIFT OR SHAFT", s) for s in marked]
    wells = [stair_shape(s) for i, s in enumerate(stairs or ()) if s.get("floor_is_open") or i in set(stairs_from_below)]
    holes = unary_union([s for _n, s in shafts] + wells + voids).intersection(outline) if shafts or wells or voids else None
    past = [p for n, s in named if _BALCONY_RE.search(n) for p in [s.difference(outline)] if p.area * m2 >= 0.5]
    balconies = unary_union(past) if past else None
    edge = unary_union([outline, *past]).buffer(120.0 / mm_per_pt, join_style=2).buffer(-120.0 / mm_per_pt, join_style=2)
    entered = _ENTERED.get()
    return {
        "openings_m2": round(holes.area * m2, 3) if holes is not None else 0.0,
        "opening_names": sorted({n for n, _s in shafts} | ({"STAIR"} if wells else set()) | ({"VOID"} if voids else set())),
        "net_m2": round((outline.area - (holes.area if holes is not None else 0.0)) * m2, 3),
        "balconies_m2": round(balconies.area * m2, 3) if balconies is not None else 0.0, "balcony_count": len(past),
        "edge_lm": round(sum(g.exterior.length for g in getattr(edge, "geoms", [edge])) * mm_per_pt / 1000.0, 3),
        "thickness_mm": printed_thickness[0] if printed_thickness else entered,
        "thickness_page": printed_thickness[1] if printed_thickness else None,
    }


__all__ = ["THICKNESS_KEY", "printed_upper_slab_thickness", "slab_of_this_floor", "upper_slab_thickness_entered"]
