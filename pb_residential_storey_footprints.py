"""CL13/CL29/CL30: what each storey's roof, slab and eaves are measured on.

* A storey's footprint is the outer wall line together with the covered outdoor spaces traced beside it. It is not the
  sum of the rooms: joining rooms across wall thicknesses leaves slits, and every slit adds its two edges to the eaves.
* A lower storey has roof only where the storey above does not stand on it, and only the ground storey has a slab.
  Storeys are stacked only when one stair is drawn on every level, going up on the lower and down on the upper.
"""
from __future__ import annotations

import re
from typing import Any, Mapping, Optional, Sequence

from shapely.affinity import affine_transform
from shapely.geometry import Polygon
from shapely.ops import unary_union
from pb_page_lettering import page_lettering

# Two drawn outlines of one wall on two sheets differ by less than this; a thinner strip is not a piece of roof.
OUTLINE_TOLERANCE_MM = 300.0
_OPEN_TO_SKY_RE = re.compile(r"\b(?:COURT|COURT\s?YARD|LIGHT\s?WELL|OPEN\s+TO\s+SKY|DRIVEWAY|GARDEN|PLANTER)\b", re.IGNORECASE)


_STOREY_RE = re.compile(r"\b(UPSTAIRS|DOWNSTAIRS|LOWER GROUND|UPPER GROUND|BASEMENT(?: LEVEL)?(?: \d+)?|MEZZANINE|LOFT|ATTIC|GROUND|LOWER|UPPER|FIRST|SECOND|THIRD|FOURTH|FIFTH|SIXTH|"
                        r"(?:LEVEL|STOREY) (?:\d+|ONE|TWO|THREE|FOUR|FIVE|SIX|SEVEN|EIGHT|NINE|TEN))\b", re.IGNORECASE)
_IN_WORDS = {w: k for k, w in enumerate(("ONE", "TWO", "THREE", "FOUR", "FIVE", "SIX", "SEVEN", "EIGHT", "NINE", "TEN"), 1)}
_HOME_RE = re.compile(r"\b(?:UNIT|DWELLING|TOWNHOUSE|VILLA|LOT|TYPE|APARTMENT)(?:S? ?\d+[A-Z]?(?: ?(?:-|\u2013|&|TO) ?\d+)?| [A-Z]\d{0,2})\b", re.IGNORECASE)      # "UNITS 1-4" are one building


_NUMBERED_FLAT_RE = re.compile(r"\b(?:APT|APARTMENT|UNIT|FLAT)\s*\.?\s*([A-Z]?\d{3,4})\b", re.IGNORECASE)   # 101, 502: the storey is in the number
_ANY_DWELLING_RE = re.compile(r"\b(?:APT|APARTMENT|UNIT|FLAT|DWELLING)\s*\.?\s*([A-Z]?\d{1,4})\b", re.IGNORECASE)
_ONE_FLAT_TITLE_RE = re.compile(r"^\s*(?:TYPICAL\s+)?(?:APARTMENT|UNIT|FLAT|DWELLING)(?:\s+TYPE)?\s+PLAN\s*$", re.IGNORECASE | re.MULTILINE)


_STOREY_TITLE_RE = re.compile(r"^.*?\b(" + _STOREY_RE.pattern[3:-3] + r")(?:\s+(?:FLOOR|LEVEL))?(?:\s+PLAN)?\s*$", re.IGNORECASE | re.MULTILINE)


def draws_several_storeys(page: Mapping[str, Any], text: str) -> bool:
    """One sheet with an outline for each of two or more storeys: their outlines added together are not one roof or one slab."""
    if not (page.get("exterior_wall_envelope") or {}).get("other_outer_rings_pdf_pts"):
        return False
    named = {m.group(1).upper() for m in re.finditer(_STOREY_RE.pattern + r"\s+(?:FLOOR|FFL|LEVEL|STOREY)\b", str(text or ""), re.IGNORECASE)}
    return len(named) >= 2


def sheets_drawn_twice(sheets: Sequence[tuple[int, str]]) -> dict[int, dict[str, Any]]:
    """Floor plan sheets whose floor another sheet of the set already draws, each with that sheet and why.

    Two printed proofs only: the same numbered flats (three of a floor's own numbers or more figures, so 502 is one flat of the whole set)
    on an earlier sheet, or a sheet titled as the plan of one flat in a set whose floor plans name several.
    """
    flats = {i: frozenset(n.upper() for n in _NUMBERED_FLAT_RE.findall(text or "")) for i, text in sheets}
    dwellings = {i: frozenset(n.upper() for n in _ANY_DWELLING_RE.findall(text or "")) for i, text in sheets}
    storeys = {i: {m.upper() for m in _STOREY_TITLE_RE.findall(text or "")} for i, text in sheets}
    other_storey = lambda i, j: bool(storeys[i] and storeys[j]) and not storeys[i] & storeys[j]       # a flat on two storeys keeps its number on both
    out: dict[int, dict[str, Any]] = {}
    for k, (i, text) in enumerate(sheets):
        same = next((j for j, _t in sheets[:k] if j not in out and len(flats[i]) >= 2 and flats[i] == flats[j] and not other_storey(i, j)), None)
        if same is not None:
            out[i] = {"page_index": same, "reason": "same_numbered_flats"}
            continue
        whole = next((j for j, _t in sheets if j != i and len(dwellings[j]) >= 2 and not _ONE_FLAT_TITLE_RE.search(_t or "")), None)
        if whole is not None and len(dwellings[i]) <= 1 and _ONE_FLAT_TITLE_RE.search(text or ""):
            out[i] = {"page_index": whole, "reason": "plan_of_one_flat"}
    return out


_VERSION_RE = re.compile(r"\b(?:ALT|ALTERNAT(?:E|IVE)|OPTION)\b(?=.*\bPLAN\b)", re.IGNORECASE)


def sheet_title_lines(page: Any) -> list[tuple[float, str]]:
    """Every line of lettering on a sheet with the size it is printed at, largest first."""
    found = [(round(max(float(s["size"]) for s in line["spans"]), 1), " ".join("".join(s["text"] for s in line["spans"]).split()))
             for block in page_lettering(page).get("blocks") or () for line in block.get("lines") or () if line.get("spans")]
    return sorted((f for f in found if f[1]), key=lambda f: -f[0])


def sheet_home(lines: Sequence[tuple[float, str]]) -> Optional[str]:
    """The one dwelling a floor plan's own title names: "DWELLING 2 - PROPOSED UPPER FLOOR PLAN". An area table names the others in smaller print."""
    titles = [(size, home.group().upper()) for size, text in lines if len(text) <= 60 and (home := _HOME_RE.search(text))
              and re.search(r"\bFLOOR\b|\bLEVEL\b", text, re.IGNORECASE) and not re.search(r"\bAREA|FLOOR\s+COVER", text, re.IGNORECASE)]
    top = {" ".join(h.split()) for size, h in titles if size == titles[0][0]}
    return top.pop() if len(top) == 1 else None


def plans_by_home(homes: Mapping[int, Optional[str]]) -> list[list[int]]:
    """The plans of each dwelling on their own where every plan's title names one, and they are not all the same; else all together."""
    groups: dict[str, list[int]] = {}
    for i, home in homes.items():
        if home is None:
            return [list(homes)]
        groups.setdefault(home, []).append(i)
    return list(groups.values())


def other_versions(lines: Mapping[int, Sequence[tuple[float, str]]]) -> dict[int, dict[str, Any]]:
    """Plans titled as an alternative to the set's own floor plan: one of them is built, not all."""
    alt = [i for i, found in lines.items() if any(len(t) <= 60 and _VERSION_RE.search(t) for _size, t in found)]
    main = [i for i in lines if i not in alt]
    return {i: {"page_index": main[0], "reason": "another_version"} for i in alt} if main else {}


# a building by its own name that stands in the yard. A garage or a studio may be a storey of the house, so neither is here
_OUTBUILDING_RE = re.compile(r"\s*(?:(?:PROPOSED|NEW|EXISTING)\s+)?(?:SHED|POOL\s?HOUSE|CABANA|WORKSHOP|GRANNY\s+FLAT|OUTBUILDING|STABLES?)\b(?=.*\bPLANS?\b)", re.IGNORECASE)


def outbuildings(titles: Mapping[int, Optional[str]]) -> set[int]:
    """The plans of a shed or pool house, which is no storey of the house, where the set draws the house as well."""
    found = {i for i, t in titles.items() if _OUTBUILDING_RE.match(str(t or ""))}
    return found if len(found) < len(titles) else set()


def outbuilding_name(title: str) -> str:
    """ "Pool House" from "Proposed Pool House Floor Plan & Elevations"."""
    words = re.split(r"\b(?:FLOOR\s+)?PLANS?\b", " ".join(str(title).split()), flags=re.IGNORECASE)[0]
    return re.sub(r"^(?:PROPOSED|NEW|EXISTING)\s+", "", words, flags=re.IGNORECASE).strip().title()


def may_be_storeys_of_one_building(titles: Sequence[Optional[str]]) -> bool:
    """False only when the plan titles show no plan stands on another: every one names the same storey, or each names its own home."""
    if len(titles) < 2:
        return False
    storeys = [tuple(sorted({m.upper() for m in _STOREY_RE.findall(str(t or ""))})) for t in titles]
    homes = [tuple(sorted({m.upper() for m in _HOME_RE.findall(str(t or ""))})) for t in titles]
    if all(storeys) and len(set(storeys)) == 1:
        return False
    return not (not any(storeys) and all(homes) and len(set(homes)) == len(homes))


_STAIR_WORD_RE = re.compile(r"\b(?:STAIRS?|STAIRWELL|STAIRCASE|LADDER|LOFT|UPSTAIRS|DOWNSTAIRS|UP|DN|DOWN|RISERS?|TREADS?)\b", re.IGNORECASE)
_SAME_HOUSE_AGAIN_RE = re.compile(r"\b(?:EXISTING|PROPOSED|DEMOLITION|AS[- ]BUILT|ALTERED)\b[^\n]*\bPLAN\b", re.IGNORECASE)
OTHER_SIZE = 0.10


def stand_on_the_ground_alone(pages: Sequence[Mapping[str, Any]], texts: Mapping[int, str]) -> set[int]:
    """Plans that are a building each, not floors of one: this sheet's title names no storey (the others name none either, or name a lower and an
    upper one of their own), it draws no stair, says nothing of one, and is another size than every other plan (the same house before and
    after work would be drawn to one size)."""
    named = {i: {m.group(1).upper() for line in str(t or "").splitlines() if re.search(r"\bPLANS?\b", line, re.IGNORECASE) for m in _STOREY_RE.finditer(line)} for i, t in texts.items()}
    if len(set().union(*named.values())) == 1 or any(_SAME_HOUSE_AGAIN_RE.search(str(t or "")) for t in texts.values()):
        return set()
    if any(not re.search(r"\bPLAN\b", str(t or ""), re.IGNORECASE) for t in texts.values()):
        return set()                                        # a sheet whose title was not read may be a floor of one of the others
    sizes: dict[int, Optional[tuple[float, float]]] = {}
    for p in pages:
        e, mm = p.get("exterior_wall_envelope") or {}, float(p.get("mm_per_pt") or 0.0)
        shape = _polygon(e.get("outer_ring_pdf_pts")) if e.get("status") == "CANDIDATE" else None
        if shape is None:                                   # no outline: the rooms read still show how big it is at least
            shape = unary_union([g for g in (_polygon(r.get("polygon_pdf_pts")) for r in p.get("regions") or ()) if g is not None])
        x0, y0, x1, y1 = shape.bounds if not shape.is_empty else (0.0, 0.0, 0.0, 0.0)
        sizes[int(p["page_index"])] = tuple(sorted(((x1 - x0) * mm, (y1 - y0) * mm))) if mm and x1 > x0 else None
    if None in sizes.values():
        return set()
    unlike = lambda a, b: any(abs(x / y - 1.0) > OTHER_SIZE for x, y in zip(sizes[a], sizes[b]))
    return {i for i in sizes if not named.get(i) and not next(p for p in pages if int(p["page_index"]) == i).get("stair_wells")
            and (next(p for p in pages if int(p["page_index"]) == i).get("exterior_wall_envelope") or {}).get("status") == "CANDIDATE"
            and not _STAIR_WORD_RE.search(str(texts.get(i) or "")) and all(unlike(i, j) for j in sizes if j != i)}


def _polygon(points) -> Optional[Polygon]:
    if not points or len(points) < 3:
        return None
    poly = Polygon([(float(p[0]), float(p[1])) for p in points]).buffer(0)
    return poly if poly.geom_type in ("Polygon", "MultiPolygon") and not poly.is_empty else None


def storey_footprint(envelope: Mapping[str, Any] | None, regions: Sequence[Mapping[str, Any]], mm_per_pt: float, *, with_decks: bool = True):
    """The storey's outline in PDF points, or None when its outer wall line was not traced. A house's deck outside the walls is boards, not slab."""
    if not mm_per_pt or not envelope or envelope.get("status") != "CANDIDATE":
        return None
    outer = _polygon(envelope.get("outer_ring_pdf_pts"))
    if outer is None:
        return None
    names = [(r, str(r.get("display_name") or "")) for r in regions]
    if not with_decks and sum(bool(re.search(r"\bKITCHEN\b", name, re.IGNORECASE)) for _, name in names) <= 3:      # in a block of flats a deck is a balcony on the slab
        from pb_residential_complete_trades import only_a_deck
        names = [(r, name) for r, name in names if not only_a_deck(name)]
    spaces = [p for r, name in names if r.get("role") == "named_region" and not _OPEN_TO_SKY_RE.search(name)
              and r.get("room_basis") != "drawn_edges_round_an_open_side"      # open at the side: the house stops at its wall
              and (p := _polygon(r.get("polygon_pdf_pts"))) is not None]
    reach = OUTLINE_TOLERANCE_MM / 2.0 / mm_per_pt
    joined = unary_union([outer, *spaces]).buffer(reach, join_style=2).buffer(-reach, join_style=2)
    for r, name in names:
        court = _polygon(r.get("polygon_pdf_pts")) if _OPEN_TO_SKY_RE.search(name) else None
        if court is not None:
            joined = joined.difference(court)
    return joined if not joined.is_empty else None


def stacked_storeys(pages: Sequence[Mapping[str, Any]]) -> dict[int, dict[str, Any]]:
    """Per page index: whether a storey is below it, and the outline of the storey above in that page's own points."""
    from pb_residential_stair_wells import shared_stair_corners_m

    levels = [p for p in pages if p.get("status") == "CANDIDATE" and p.get("regions")]
    if len(levels) < 2:
        return {}
    unproven = {int(p["page_index"]): {"stacking_unproven": True} for p in levels}
    corners = shared_stair_corners_m(levels)
    if not corners:
        return unproven
    marks = [set(p["stair_wells"][0].get("directions") or ()) for p in levels]
    if len(levels) == 2 and "DN" in marks[0] and "UP" in marks[1] and "UP" not in marks[0]:
        levels, corners, marks = levels[::-1], corners[::-1], marks[::-1]
    if any("UP" not in m for m in marks[:-1]) or any("DN" not in m for m in marks[1:]):
        return unproven
    return _stacked(levels, corners)


_ORDINALS = ("GROUND", "FIRST", "SECOND", "THIRD", "FOURTH", "FIFTH", "SIXTH")


def storey_rank(title: Optional[str]) -> Optional[float]:
    """How high a plan's title says its storey is, ground at nought; None when it names no storey, or more than one."""
    found = {m.upper() for m in _STOREY_RE.findall(str(title or ""))}
    # "LEVEL 1, 2 & 3" and "LEVEL 5-6" are several storeys drawn once
    if len(found) != 1 or re.search(r"\bTYPICAL\b|\d\s*(?:,|&|\+|-|–|\bAND\b|\bTO\b)\s*\d", str(title), re.IGNORECASE):
        return None
    name = found.pop()
    number = int(m.group()) if (m := re.search(r"\d+$", name)) else _IN_WORDS.get(name.split()[-1])
    if name.startswith("BASEMENT"):
        return -float(number or 1)
    if name.startswith(("LEVEL", "STOREY")):
        return float(number or 0)
    return {"LOWER GROUND": -0.5, "UPPER GROUND": 0.5, "MEZZANINE": 0.5, "LOFT": 50.0, "ATTIC": 50.0, "LOWER": -0.5, "UPPER": 1.0, "DOWNSTAIRS": 0.0, "UPSTAIRS": 1.0}.get(
        name, float(_ORDINALS.index(name)) if name in _ORDINALS else None)


_ROOF_TERRACE_RE = re.compile(r"\bROOF\s+(?:TERRACE|TOP|DECK)\b", re.IGNORECASE)
_ROOF_TERRACE_RANK = 60.0


def storey_span(title: Optional[str]) -> Optional[tuple[float, float]]:
    """The lowest and highest storey a plan is drawn for: "LEVEL 1, 2 & 3 PLAN" is first to third; None when it names none, or leaves one out."""
    from pb_residential_numbered_storey_heights import storeys_titled

    rank = storey_rank(title)
    if rank is not None:
        return rank, rank
    named = _STOREY_RE.findall(str(title or ""))
    if not named and _ROOF_TERRACE_RE.search(str(title or "")):
        return _ROOF_TERRACE_RANK, _ROOF_TERRACE_RANK
    levels = sorted(storeys_titled(title))
    if len(levels) < 2 or any(not n.upper().startswith("LEVEL") for n in named) or levels != list(range(levels[0], levels[-1] + 1)):
        return None
    return float(levels[0]), float(levels[-1])


def sheet_storey_title(lines: Sequence[str]) -> Optional[str]:
    """The one storey, or run of storeys, a sheet's own "... PLAN" lines name; None when they name none or differ."""
    found: dict[tuple[float, float], str] = {}
    for line in lines:
        text = re.sub(r"\s*\((?:UNIT|DWELLING|TOWNHOUSE|VILLA|LOT|TYPE)[^)]*\)$", "", " ".join(str(line).split()), flags=re.IGNORECASE)      # "(Units 1-4)" says whose floor it is
        named_after = re.fullmatch(r"(?:PROPOSED )?FLOOR PLANS?(?: -)? " + _STOREY_RE.pattern + r"(?: (?:FLOOR|LEVEL))?", text, re.IGNORECASE)      # "Floor Plan Level 1"
        if len(text) <= 60 and (named_after or re.search(r"\bPLANS?\s*$", text, re.IGNORECASE)) and not re.search(
                r"\b(?:SITE|MANAGEMENT|AREA|CEILING|LANDSCAPE|DEMOLITION|SLAB|DRAINAGE|LIGHTING|ELECTRICAL|EXISTING)\b", text, re.IGNORECASE):
            span = storey_span(text)
            if span is not None:
                found.setdefault(span, text)
    if not found:                       # a title block may print it on two lines: "FLOOR PLAN", then "GROUND FLOOR"
        tidy = [re.sub(r"\bBASE\WENT\b", "BASEMENT", " ".join(str(line).split()), flags=re.IGNORECASE) for line in lines]
        for plan, storey in zip(tidy, tidy[1:]):
            if re.fullmatch(r"(?:PROPOSED )?FLOOR PLANS?", plan, re.IGNORECASE) and re.fullmatch(_STOREY_RE.pattern + r"(?: (?:FLOOR|LEVEL))?", storey, re.IGNORECASE):
                span = storey_span(storey)
                if span is not None:
                    found.setdefault(span, f"{storey} - {plan}")
    return next(iter(found.values())) if len(found) == 1 else None


_LOWER_FLOOR_RE = re.compile(r"\b(?:GROUND\s+(?:FLOOR|PLAN|STOREY|LEVEL\s+(?:FLOOR|PLAN))|BASEMENT|BASE\WENT|LEVEL\s+0+)\b", re.IGNORECASE)


def titles_read_together(lettering: Mapping[int, Sequence[str]], titles: Mapping[int, Optional[str]]) -> dict[int, Optional[str]]:
    """Storey titles for sheets whose lettering is drawn or a picture, and for the one sheet titled only "Floor Plan" beside a single plan of a floor
    over it ("Upstairs Floor Plan"). A sheet that draws two storeys of its own stands on none of the others, so it is left out."""
    own = {i: {m.group(1).upper() for t in lettering.get(i) or () if re.search(r"\bPLAN\b", str(t), re.IGNORECASE) for m in _STOREY_RE.finditer(str(t))} for i in titles}
    out = {i: t or sheet_storey_title(lettering.get(i) or ()) for i, t in titles.items() if t or len(own[i]) < 2}
    unnamed = [i for i, t in out.items() if storey_span(t) is None]
    spans = [storey_span(t) for i, t in out.items() if i not in unnamed]
    if len(unnamed) == 1 and len(spans) == 1 and spans[0][0] == 1.0 and any(
            re.fullmatch(r"(?:PROPOSED )?FLOOR PLAN\.?", " ".join(str(t).split()), re.IGNORECASE) for t in lettering.get(unnamed[0]) or ()):
        out[unnamed[0]] = "GROUND FLOOR PLAN"
    return out


def names_a_floor_under_level_one(texts: Sequence[str]) -> bool:
    """Whether any sheet speaks of a ground floor or basement; where none does, "Level 1" is the floor on the ground."""
    return any(_LOWER_FLOOR_RE.search(" ".join(str(t or "").split())) for t in texts)


EDGE_ON_EDGE_MM = 120.0
SAME_WALLS, WALLS_AT_THE_SAME_PLACE = 0.85, 0.30      # share of the upper storey's outer wall standing on the lower one's
CLEARLY_BEST = 0.80
INSIDE_THE_LOWER = 0.95
MOST_PLACES = 20000


MOST_OF_THE_WALLS, NO_OTHER_PLACE, ALL_INSIDE = 0.5, 0.7, 0.98


def place_on(lower, upper, mm_per_pt: float, *, last_resort: bool = False) -> Optional[tuple[float, float]]:
    """How far to slide the upper outline, in points, so that it stands on the lower one, or None unless one place is clearly the one.

    ``last_resort``: nothing else the sheets draw shows the place, so a floor set back from the one below is placed by half its walls, where it then
    stands wholly inside and no other place comes near. Against every pair of floors proved by a stair, a lift or shared lines, that is always the same place."""
    import numpy as np
    import shapely
    from shapely.affinity import translate

    a, b = (g.simplify(30.0 / mm_per_pt) for g in (lower, upper))
    ring_points = lambda g: [p for x in getattr(g, "geoms", [g]) for p in x.exterior.coords[:-1]]
    places = np.array([(p[0] - q[0], p[1] - q[1]) for p in ring_points(a) for q in ring_points(b)] + [(0.0, 0.0)])
    places = places[np.unique(np.round(places * mm_per_pt / 60.0).astype(int), axis=0, return_index=True)[1]]
    if len(places) > MOST_PLACES:
        return None
    near = a.boundary.buffer(EDGE_ON_EDGE_MM / mm_per_pt)
    shapely.prepare(near)
    on_edge = []
    for ring in (x.exterior for x in getattr(b, "geoms", [b])):
        n = max(4, int(ring.length * mm_per_pt / 250.0))
        on_edge += [ring.interpolate(k / n, normalized=True).coords[0] for k in range(n)]
    pts = np.array(on_edge)
    share = np.array([shapely.contains_xy(near, pts[:, 0] + x, pts[:, 1] + y).mean() for x, y in places])
    top = int(np.argmax(share))
    away = np.hypot(*(places - places[top]).T) * mm_per_pt > 600.0
    if away.any() and share[away].max() > (NO_OTHER_PLACE if last_resort else CLEARLY_BEST) * share[top]:
        return None
    dx, dy = (float(v) for v in places[top])
    # sheets of one set put every storey at the same place on the page: then fewer shared walls are proof enough
    if float(np.hypot(dx, dy)) * mm_per_pt <= 150.0 and share[top] >= WALLS_AT_THE_SAME_PLACE:
        dx = dy = 0.0
    elif share[top] < (MOST_OF_THE_WALLS if last_resort else SAME_WALLS):
        return None
    moved = translate(b, dx, dy)
    return (dx, dy) if moved.intersection(a).area >= (ALL_INSIDE if last_resort else INSIDE_THE_LOWER) * moved.area else None


OVERLAP_BY_SHARED_LINES = 0.5


def place_by_shared_lines(lower, upper, mm_per_pt: float, lines_on, pages: tuple[int, int], *, over_the_ground: bool) -> Optional[tuple[float, float]]:
    """The same as ``place_on``, from the site and grid lines both sheets draw. A floor over a basement must still stand inside it."""
    from shapely.affinity import translate

    from pb_residential_shared_sheet_lines import offset_by_shared_lines, offset_by_the_outline_drawn_below

    found = lines_on(*pages)
    step = offset_by_shared_lines(lower, upper, mm_per_pt, *found) if found else None
    if step is None and found:
        step = offset_by_the_outline_drawn_below(lower, upper, mm_per_pt, found[0], found[2])
        if step is not None:                                # the lower sheet draws this floor over it, wherever it stands
            return step if translate(upper, *step).intersection(lower).area > 0 else None
    if step is None:
        return None
    moved = translate(upper, *step)
    shared = moved.intersection(lower).area
    if over_the_ground:                                     # a floor may bridge or overhang the one below; what is past a basement may be on the ground
        return step if shared >= OVERLAP_BY_SHARED_LINES * min(moved.area, lower.area) else None
    return step if shared >= INSIDE_THE_LOWER * moved.area else None


def mark_shared_stairs(reports: Sequence[Mapping[str, Any]], storeys: dict[int, dict[str, Any]]) -> None:
    """The same stair is drawn on the floor it leaves and the floor it reaches. Each storey learns which of its stairs come up through its floor
    (``stairs_from_below``) and which are drawn again above (``stairs_also_above``), by their place on numbers in ``stair_wells``."""
    from shapely.affinity import translate

    from pb_residential_stair_wells import stair_shape

    standing: dict[tuple[Any, int], tuple[int, float, list[Any], list[Any]]] = {}
    for r in reports:
        i = int(r["page_index"])
        s = storeys.get(i) or {}
        shift = s.get("shift_to_lowest_pts")
        if r.get("status") == "CANDIDATE" and shift is not None and s.get("level") is not None and r.get("mm_per_pt"):
            standing[(s.get("building"), s["level"])] = (i, float(r["mm_per_pt"]), [translate(stair_shape(w), *shift) for w in r.get("stair_wells") or ()],
                                                       [list(w.get("directions") or ()) for w in r.get("stair_wells") or ()])
    printed = {int(r["page_index"]): [w.get("printed_sizes") for w in r.get("stair_wells") or ()] for r in reports}
    for (building, level), (i, mm, wells, marks) in standing.items():
        over = standing.get((building, level + 1))
        if not over or abs(over[1] / mm - 1.0) > 0.01:
            continue
        pairs = {(a, b) for a, low in enumerate(wells) for b, high in enumerate(over[2]) if low.intersection(high).area >= 0.4 * min(low.area, high.area) > 0}
        # a flight marked UP is cut short below, so it may miss the rest of its stair: the one still marked DN above is the same stair
        up = [a for a, d in enumerate(marks) if d == ["UP"] and a not in {p[0] for p in pairs}]
        down = [b for b, d in enumerate(over[3]) if d == ["DN"] and b not in {p[1] for p in pairs}]
        if len(up) == len(down):
            pairs |= set(zip(up, down))
        for a, b in sorted(pairs):
            storeys[i].setdefault("stairs_also_above", []).append(a)
            storeys[over[0]].setdefault("stairs_from_below", []).append(b)
            if printed[i][a]:                                       # often printed on the lower sheet only
                storeys[over[0]].setdefault("stair_sizes_below", {})[b] = printed[i][a]


LIFTS_AGREE_MM = 150.0


def lifts_named(page: Any) -> list[tuple[float, float]]:
    """Where a sheet names a lift: the word on a line of its own, as "LIFT CONTROL" is a note."""
    return [((line["bbox"][0] + line["bbox"][2]) / 2.0, (line["bbox"][1] + line["bbox"][3]) / 2.0)
            for block in page_lettering(page).get("blocks") or () for line in block.get("lines") or ()
            if re.fullmatch(r"\W*(?:PASSENGER\s+)?LIFT(?:\s*(?:NO\.?\s*)?\d)?\W*", " ".join("".join(s["text"] for s in line["spans"]).split()), re.IGNORECASE)]


def place_by_lifts(lower, upper, mm_per_pt: float, lower_lifts, upper_lifts, *, over_the_ground: bool) -> Optional[tuple[float, float]]:
    """The same from the lifts both plans name, as a lift stands over itself on every floor. Where one place fits as well as another, none."""
    from shapely.affinity import translate
    from shapely.geometry import Point

    # between the wings of a block the lift stands off an open walkway, outside every outline but still within the building
    among = lambda lifts, outline: [p for p in lifts if outline.buffer(1000.0 / mm_per_pt).contains(Point(p))] or [p for p in lifts if outline.convex_hull.contains(Point(p))]
    a, b = among(lower_lifts, lower), among(upper_lifts, upper)
    if not a or not b or len(a) * len(b) > 400:
        return None
    near = lower.boundary.buffer(EDGE_ON_EDGE_MM / mm_per_pt)
    places: list[tuple[int, float, tuple[float, float]]] = []
    for p in a:
        for q in b:
            step = (p[0] - q[0], p[1] - q[1])
            if any(max(abs(step[0] - o[2][0]), abs(step[1] - o[2][1])) * mm_per_pt <= LIFTS_AGREE_MM for o in places):
                continue
            on = sum(any(max(abs(t[0] + step[0] - s[0]), abs(t[1] + step[1] - s[1])) * mm_per_pt <= LIFTS_AGREE_MM for s in a) for t in b)
            moved = translate(upper, *step)
            shared = moved.intersection(lower).area
            least = OVERLAP_BY_SHARED_LINES * min(moved.area, lower.area) if over_the_ground else INSIDE_THE_LOWER * moved.area
            if shared >= least:
                places.append((on, moved.boundary.intersection(near).length / moved.length, step))
    places.sort(key=lambda o: (-o[0], -o[1]))
    if not places or len(places) > 1 and places[1][0] == places[0][0] and places[1][1] > min(0.6 * places[0][1], places[0][1] - 0.2):
        return None
    return places[0][2]


TREAD_MM, FEWEST_TREADS, TREADS_CLEAR = (600.0, 1600.0), 8, 1.5


def level_lines(page: Any) -> Any:
    """Every line of a sheet that runs level or upright, as (left, top, right, bottom)."""
    import numpy as np

    from pb_shared_native_vector_inventory import shared_native_drawings

    out = []
    for d in shared_native_drawings(page):
        for i in d.get("items") or ():
            if i[0] == "l":
                out.append((i[1][0], i[1][1], i[2][0], i[2][1]))
            elif i[0] == "re":
                r = i[1]
                out += [(r.x0, r.y0, r.x1, r.y0), (r.x0, r.y1, r.x1, r.y1), (r.x0, r.y0, r.x0, r.y1), (r.x1, r.y0, r.x1, r.y1)]
    lines = np.array(out, dtype=float).reshape(-1, 4)
    lines = np.stack([np.minimum(lines[:, 0], lines[:, 2]), np.minimum(lines[:, 1], lines[:, 3]), np.maximum(lines[:, 0], lines[:, 2]), np.maximum(lines[:, 1], lines[:, 3])], axis=1)
    return lines[np.minimum(lines[:, 2] - lines[:, 0], lines[:, 3] - lines[:, 1]) < 0.1]


OUTLINE_DRAWN, OUTLINE_CLEAR, TREADS_WITH_IT = 0.75, 1.3, 4


def _drawn_below(outline, lines, dx: float, dy: float, mm_per_pt: float) -> float:
    """The share of an outline, moved by (dx, dy), that some line of the sheet lies along, broken lines included."""
    import numpy as np

    near, whole, met = 60.0 / mm_per_pt, 0.0, 0.0
    for g in getattr(outline, "geoms", [outline]):
        c = [(x + dx, y + dy) for x, y in g.simplify(1.0).exterior.coords]
        for p, q in zip(c, c[1:]):
            ax = 0 if abs(p[0] - q[0]) >= abs(p[1] - q[1]) else 1
            lo, hi = sorted((p[ax], q[ax]))
            on = (np.abs(lines[:, 1 - ax] - p[1 - ax]) < near) & (lines[:, ax + 2] > lo) & (lines[:, ax] < hi) & (lines[:, ax + 2] - lines[:, ax] > 0.5)
            whole += hi - lo
            end = lo
            for a, b in sorted((float(a), float(b)) for a, b in lines[on][:, [ax, ax + 2]]):
                if min(b, hi) > end:
                    met += min(b, hi) - max(a, end)
                    end = min(b, hi)
    return met / whole if whole else 0.0


def _by_the_outline_above(ranked, upper, lower_lines, cell: float, mm_per_pt: float) -> Optional[tuple[float, float]]:
    """A ground floor plan often shows the storey over it as a broken line: of the places where a few treads agree, the one it is drawn at."""
    places: list[tuple[float, float, float]] = []
    for n, _v, o in ranked:
        if n < TREADS_WITH_IT or len(places) >= 60:
            break
        places.append((_drawn_below(upper, lower_lines, o[0] * cell, o[1] * cell, mm_per_pt), o[0] * cell, o[1] * cell))
    if not places:
        return None
    share, dx, dy = max(places)
    rest = max((s for s, x, y in places if max(abs(x - dx), abs(y - dy)) * mm_per_pt > 120.0), default=0.0)
    return (dx, dy) if share >= OUTLINE_DRAWN and share >= OUTLINE_CLEAR * rest else None


def place_by_stair_treads(lower, upper, mm_per_pt: float, lower_lines, upper_lines, upper_wells: Sequence[Any]) -> Optional[tuple[float, float]]:
    """A stair is drawn on the floor it leaves and the floor it reaches: slide the upper plan until its treads lie on treads of the lower one.

    One place has to bring together eight or more of them, and either every one or half as many again as any other place does."""
    import numpy as np
    from shapely.affinity import translate

    if not len(lower_lines) or not len(upper_lines):
        return None
    size = lambda a: np.maximum(a[:, 2] - a[:, 0], a[:, 3] - a[:, 1]) * mm_per_pt
    treads = []
    for well in upper_wells:
        x0, y0, x1, y1 = well.buffer(100.0 / mm_per_pt).bounds
        inside = (upper_lines[:, 0] >= x0) & (upper_lines[:, 2] <= x1) & (upper_lines[:, 1] >= y0) & (upper_lines[:, 3] <= y1)
        long = size(upper_lines)
        treads.append(upper_lines[inside & (long >= TREAD_MM[0]) & (long <= TREAD_MM[1])])
    treads = np.unique(np.round(np.concatenate(treads), 1), axis=0) if treads else np.empty((0, 4))
    if not FEWEST_TREADS <= len(treads) <= 400:
        return None
    cell = 30.0 / mm_per_pt
    votes: dict[tuple[int, int], set[int]] = {}
    for k, t in enumerate(treads):
        same = np.abs((lower_lines[:, 2] - lower_lines[:, 0]) - (t[2] - t[0])) + np.abs((lower_lines[:, 3] - lower_lines[:, 1]) - (t[3] - t[1])) < 20.0 / mm_per_pt
        for dx, dy in (lower_lines[same][:, :2] - t[:2]):
            votes.setdefault((round(dx / cell), round(dy / cell)), set()).add(k)
    near = lambda o: len(set().union(*(votes.get((o[0] + i, o[1] + j), ()) for i in (-1, 0, 1) for j in (-1, 0, 1))))
    ranked = sorted(((near(o), len(v), o) for o, v in votes.items() if len(v) >= 2), reverse=True)
    by_outline = _by_the_outline_above(ranked, upper, lower_lines, cell, mm_per_pt)
    if by_outline is not None:
        moved = translate(upper, *by_outline)
        return by_outline if moved.intersection(lower).area >= OVERLAP_BY_SHARED_LINES * min(moved.area, lower.area) else None
    if not ranked or ranked[0][0] < FEWEST_TREADS:
        return None
    top = ranked[0]
    rest = next((n for n, _v, o in ranked if max(abs(o[0] - top[2][0]), abs(o[1] - top[2][1])) * cell * mm_per_pt > 120.0), 0)
    if top[0] < TREADS_CLEAR * rest and not (top[0] == len(treads) and rest < top[0]):       # a whole flight on a whole flight: one step along, one is left over
        return None
    step = (top[2][0] * cell, top[2][1] * cell)
    moved = translate(upper, *step)
    return step if moved.intersection(lower).area >= OVERLAP_BY_SHARED_LINES * min(moved.area, lower.area) else None


FEWEST_NUMBERED, MOST_RISERS, GOING_MM = 5, 24, (180.0, 420.0)
MOST_ACROSS_MM, FEWEST_TREADS_NUMBERED = 1300.0, 4


def numbered_treads(page: Any) -> dict[int, list[tuple[float, float]]]:
    """Where a sheet prints the numbers of a stair's treads, "1 2 3 4": each beside the next one up or down, a tread's going away."""
    from pb_shared_native_vector_inventory import shared_native_words

    out: dict[int, list[tuple[float, float]]] = {}
    for w in shared_native_words(page):
        text = str(w[4]).strip()
        if text.isdigit() and 1 <= int(text) <= MOST_RISERS:
            out.setdefault(int(text), []).append(((float(w[0]) + float(w[2])) / 2.0, (float(w[1]) + float(w[3])) / 2.0))
    return out


def place_by_numbered_treads(lower, upper, mm_per_pt: float, lower_numbers: Mapping[int, Sequence[tuple[float, float]]],
                             upper_numbers: Mapping[int, Sequence[tuple[float, float]]], lower_lines, upper_lines) -> Optional[tuple[float, float]]:
    """A stair whose treads are numbered on both floors: the same numbers lie on each other at one place only.

    Five in a row have to agree, each a tread from the next, and no other place may bring as many as two thirds of them together.
    The numbers say which tread is which, but may be printed at either side of the flight: the treads' own lines say exactly where."""
    from shapely.affinity import translate
    from shapely.geometry import Point

    about = 500.0 / mm_per_pt
    near = lambda outline, numbers: {n: [p for p in at if outline.buffer(about).contains(Point(p))] for n, at in numbers.items()}
    low, high = near(lower, lower_numbers), near(upper, upper_numbers)
    cell = 40.0 / mm_per_pt
    votes: dict[tuple[int, int], dict[int, tuple[float, float, float, float]]] = {}
    for n in set(low) & set(high):
        for a in low[n]:
            for b in high[n]:
                step = (a[0] - b[0], a[1] - b[1])
                for i in (-1, 0, 1):
                    for j in (-1, 0, 1):
                        votes.setdefault((round(step[0] / cell) + i, round(step[1] / cell) + j), {})[n] = (*step, *a)

    def in_a_row(found: Mapping[int, tuple[float, float, float, float]]) -> list[int]:
        best, run = [], []
        for n in sorted(found):
            follows = run and n == run[-1] + 1 and GOING_MM[0] <= ((found[n][2] - found[run[-1]][2]) ** 2 + (found[n][3] - found[run[-1]][3]) ** 2) ** 0.5 * mm_per_pt <= GOING_MM[1]
            run = [*run, n] if follows else [n]
            best = max(best, run, key=len)
        return best

    ranked = sorted(((len(in_a_row(v)), k) for k, v in votes.items() if len(v) >= 3), reverse=True)
    if not ranked or ranked[0][0] < FEWEST_NUMBERED:
        return None
    count, key = ranked[0]
    if any(3 * n > 2 * count for n, k in ranked if max(abs(k[0] - key[0]), abs(k[1] - key[1])) > 3):
        return None
    run = in_a_row(votes[key])
    dx, dy = (sorted(votes[key][n][i] for n in run)[len(run) // 2] for i in (0, 1))
    first, last = votes[key][run[0]], votes[key][run[-1]]
    up = 0 if abs(first[2] - last[2]) > abs(first[3] - last[3]) else 1            # the way the flight runs on the page
    exact = _where_the_treads_meet(lower_lines, upper_lines, up, sorted((first[2 + up], last[2 + up])), first[3 - up], (dx, dy), mm_per_pt)
    if exact is None:
        return None
    dx, dy = exact
    moved = translate(upper, dx, dy)
    return (dx, dy) if moved.intersection(lower).area >= OVERLAP_BY_SHARED_LINES * min(moved.area, lower.area) else None


def _where_the_treads_meet(lower_lines, upper_lines, up: int, run: Sequence[float], level: float, step: tuple[float, float], mm_per_pt: float) -> Optional[tuple[float, float]]:
    """The place near ``step``, within half a tread along the flight and a flight's width across it, where most tread lines of both sheets are one."""
    import numpy as np

    reach, half, across = MOST_ACROSS_MM / mm_per_pt, 110.0 / mm_per_pt, 1 - up

    def treads(lines, shift):
        lo, hi = run[0] - shift[up] - 2 * half, run[1] - shift[up] + 2 * half
        long, at = (lines[:, across + 2] - lines[:, across]) * mm_per_pt, lines[:, up]
        beside = (lines[:, across] <= level - shift[across] + reach) & (lines[:, across + 2] >= level - shift[across] - reach)
        return lines[(lines[:, up + 2] - lines[:, up] < 0.1) & (long >= TREAD_MM[0]) & (long <= TREAD_MM[1]) & (at >= lo) & (at <= hi) & beside]

    if not len(lower_lines) or not len(upper_lines):
        return None
    here, there = treads(lower_lines, (0.0, 0.0)), treads(upper_lines, step)
    votes: dict[tuple[int, int], set[int]] = {}
    cell = 30.0 / mm_per_pt
    for k, t in enumerate(there):
        same = here[np.abs((here[:, across + 2] - here[:, across]) - (t[across + 2] - t[across])) < 30.0 / mm_per_pt]
        for s in same[:, :2] - t[:2]:
            if abs(s[up] - step[up]) <= half and abs(s[across] - step[across]) <= reach:
                votes.setdefault((round(s[0] / cell), round(s[1] / cell)), set()).add(round(float(t[up]) * mm_per_pt / 60.0))
    if not votes:
        return None
    near = lambda o: len(set().union(*(votes.get((o[0] + i, o[1] + j), ()) for i in (-1, 0, 1) for j in (-1, 0, 1))))
    count, best = max((near(o), o) for o in votes)
    rest = max((near(o) for o in votes if max(abs(o[0] - best[0]), abs(o[1] - best[1])) > 3), default=0)
    return (best[0] * cell, best[1] * cell) if count >= FEWEST_TREADS_NUMBERED and count >= TREADS_CLEAR * rest else None


MOSTLY_ON_THE_LOWER = 0.7


def title_place(page: Any) -> Optional[tuple[float, float]]:
    """Where the one storey title of a sheet starts, on a sheet that holds one."""
    from pb_sheet_drawing_isolation import _storey_titles

    found = [box for kind, _text, box in _storey_titles(page) if kind == "floor_plan"]
    return (found[0][0], found[0][1]) if len(found) == 1 else None


def place_by_titles(lower, upper, mm_per_pt: float, lower_title, upper_title, *, layout_known: bool = False) -> Optional[tuple[float, float]]:
    """Two plans of one sheet, side by side with their titles on one line: the titles stand as far apart as the plans do.

    The walls have to bear it out, on these two or (``layout_known``) on another pair of the same set."""
    from shapely.affinity import translate

    if not lower_title or not upper_title or abs(lower_title[1] - upper_title[1]) > 2.0 or abs(lower_title[0] - upper_title[0]) * mm_per_pt < 1000.0:
        return None
    step = (lower_title[0] - upper_title[0], lower_title[1] - upper_title[1])
    moved = translate(upper, *step)
    if moved.intersection(lower).area < MOSTLY_ON_THE_LOWER * min(moved.area, lower.area):
        return None
    near = lower.boundary.buffer(EDGE_ON_EDGE_MM / mm_per_pt)
    return step if layout_known or moved.boundary.intersection(near).length >= WALLS_AT_THE_SAME_PLACE * moved.boundary.length else None


def storeys_by_their_outer_walls(pages: Sequence[Mapping[str, Any]], titles: Mapping[int, Optional[str]], *, drawn_twice: Sequence[int] = (),
                                 lines_on=None, lifts_on=None, title_on=None, layout_known: bool = False, level_lines_on=None, numbers_on=None,
                                 level_one_is_the_ground=None) -> dict[int, dict[str, Any]]:
    """Storeys stacked where no stair shows it: each titled as a storey of its own, and its outer wall standing on the one below at one clear place.

    ``lines_on(lower page, upper page)`` gives both sheets' lines and the lines of the sheet frame, asked for only where the walls do not tell.
    """
    levels = [p for p in pages if p.get("status") == "CANDIDATE" and p.get("regions") and int(p["page_index"]) not in drawn_twice]
    spans = {int(p["page_index"]): storey_span(titles.get(int(p["page_index"]))) for p in levels}
    ranks = {i: s and s[0] for i, s in spans.items()}
    if len(levels) < 2 or None in ranks.values() or len(set(ranks.values())) != len(ranks):
        return {}
    levels = sorted(levels, key=lambda p: ranks[int(p["page_index"])])
    order = sorted(ranks.values())
    runs = sorted(spans.values())
    if any(b[0] <= a[1] for a, b in zip(runs, runs[1:])):
        return {}
    gap = next((k for k, (a, b) in enumerate(zip(runs, runs[1:]), 1) if b[0] - a[1] > 1.5 and b[0] < 50.0), None)
    if gap is not None:                                     # a storey between them is on no plan that was read
        return _either_side_of_a_gap(levels[:gap], levels[gap:], titles, lines_on=lines_on, lifts_on=lifts_on, title_on=title_on, layout_known=layout_known, level_lines_on=level_lines_on, numbers_on=numbers_on)
    # a basement or ground floor whose outer wall did not close is known to be below the rest: the floors above are stacked without it
    traced = [(p.get("exterior_wall_envelope") or {}).get("status") == "CANDIDATE" for p in levels]
    # and a roof terrace or attic whose outer wall did not close is known to be above them
    over_all = []
    while levels and not traced[-1] and sum(traced) >= 2:
        over_all.insert(0, levels.pop())
        traced.pop(), order.pop()
    first = max((i + 1 for i, ok in enumerate(traced) if not ok), default=0)
    under_gap, levels, order = levels[:first], levels[first:], order[first:]
    if any(traced[:first]) and len(levels) < 2:
        return {}                                           # one floor over the gap: nothing shows the sheets are one building
    if not levels:
        return {}
    scale = float(levels[0].get("mm_per_pt") or 0.0)
    if not scale or any(abs(float(p.get("mm_per_pt") or 0.0) / scale - 1.0) > 0.01 for p in levels):
        return {}
    outlines = []
    for p in levels:
        e = p.get("exterior_wall_envelope") or {}
        parts = [_polygon(r) for r in (e.get("outer_ring_pdf_pts"), *(e.get("other_outer_rings_pdf_pts") or ()))] if e.get("status") == "CANDIDATE" else []
        if not parts or None in parts:
            return {}
        outlines.append(unary_union(parts))
    at = [(0.0, 0.0)]
    by_lines = by_lifts = by_titles = by_treads = False
    for k, (lower, upper) in enumerate(zip(outlines, outlines[1:])):
        step = place_on(lower, upper, scale)
        if step is None and title_on is not None:
            step = place_by_titles(lower, upper, scale, title_on(int(levels[k]["page_index"])), title_on(int(levels[k + 1]["page_index"])), layout_known=layout_known)
            by_titles = by_titles or step is not None
        if step is None and numbers_on is not None and level_lines_on is not None:
            a, b = int(levels[k]["page_index"]), int(levels[k + 1]["page_index"])
            step = place_by_numbered_treads(lower, upper, scale, numbers_on(a), numbers_on(b), level_lines_on(a), level_lines_on(b))
            by_treads = by_treads or step is not None
        if step is None and level_lines_on is not None and levels[k + 1].get("stair_wells"):
            from pb_residential_stair_wells import stair_shape

            step = place_by_stair_treads(lower, upper, scale, level_lines_on(int(levels[k]["page_index"])), level_lines_on(int(levels[k + 1]["page_index"])),
                                         [stair_shape(w) for w in levels[k + 1]["stair_wells"]])
            by_treads = by_treads or step is not None
        if step is None and lines_on is not None:
            step = place_by_shared_lines(lower, upper, scale, lines_on, (int(levels[k]["page_index"]), int(levels[k + 1]["page_index"])),
                                         over_the_ground=order[k] >= 0.0)
            by_lines = by_lines or step is not None
        if step is None and lifts_on is not None:
            step = place_by_lifts(lower, upper, scale, lifts_on(int(levels[k]["page_index"])), lifts_on(int(levels[k + 1]["page_index"])),
                                  over_the_ground=order[k] >= 0.0)
            by_lifts = by_lifts or step is not None
        if step is None:
            step = place_on(lower, upper, scale, last_resort=True)
        if step is None:
            return {}
        at.append((at[-1][0] + step[0], at[-1][1] + step[1]))
    # the same point of the building on every sheet, in metres
    out = _stacked(levels, [(-x * scale / 1000.0, -y * scale / 1000.0) for x, y in at])
    for s in out.values():
        s["stacked_by"] = "outer_walls_and_lifts" if by_lifts else "outer_walls_and_titles" if by_titles else "stair_treads" if by_treads else "outer_walls_and_shared_lines" if by_lines else "outer_walls"
    level_one = order[0] == 1.0 and not under_gap and bool(re.search(r"\b(?:LEVEL|STOREY) (?:1|ONE)\b", str(titles.get(int(levels[0]["page_index"]))), re.IGNORECASE))
    if (order[0] >= 0.5 or len(under_gap)) and not (level_one and level_one_is_the_ground is not None and level_one_is_the_ground()):         # the first floor is the lowest one read, but it stands on another: no slab under it
        out[int(levels[0]["page_index"])]["storey_below"] = True
    if any(traced[:first]):
        # floors under one whose walls did not close have a storey over them, at a place that is not known: no roof, and one slab
        for i, p in enumerate(under_gap):
            out[int(p["page_index"])] = {"level": i, "shift_to_lowest_pts": None, "storey_below": i > 0, "storey_above": True, "outline_above": None,
                                         "stacked_by": "titles_under_a_floor_not_traced"}
        for p in levels:
            out[int(p["page_index"])]["level"] += len(under_gap)
    if over_all:
        # how far it covers the floor under it is not known, so that floor's roof is held; nothing of either stands on the ground
        top = out[int(levels[-1]["page_index"])]
        top.update(storey_above=True, outline_above=None)
        for i, p in enumerate(over_all, 1):
            out[int(p["page_index"])] = {"level": top["level"] + i, "shift_to_lowest_pts": None, "storey_below": True, "storey_above": i < len(over_all), "outline_above": None,
                                         "stacked_by": "titles_over_a_floor_not_traced"}
    for i, s in out.items():                                # a basement reaching past the floor over it has ground or paving there, never a roof with gutters
        span = storey_span(titles.get(i))
        if span and span[1] <= -1:
            s["under_ground"] = True
    return out


def _either_side_of_a_gap(lower, upper, titles, **how) -> dict[int, dict[str, Any]]:
    """The storeys under a floor nobody read, and those over it, each stacked among themselves.

    The top one below has a storey over it at a place that is not known, so its roof is held; nothing above the gap stands on the ground."""
    out = storeys_by_their_outer_walls(lower, titles, **how)
    if not out:
        return {}
    over = storeys_by_their_outer_walls(upper, titles, **how) if len(upper) > 1 else {
        int(upper[0]["page_index"]): {"level": 0, "shift_to_lowest_pts": None, "storey_below": True, "storey_above": False, "outline_above": None}}
    if not over:
        return {}
    top = max(out.values(), key=lambda s: s["level"])
    top.update(storey_above=True, outline_above=None)
    base = top["level"] + 2
    for s in over.values():
        s.update(level=s["level"] + base, storey_below=True, shift_to_lowest_pts=None, stacked_by="titles_over_a_floor_not_read")
    return {**out, **over}


def _stacked(levels: Sequence[Mapping[str, Any]], corners: Sequence[tuple[float, float]]) -> dict[int, dict[str, Any]]:
    out: dict[int, dict[str, Any]] = {}
    for i, page in enumerate(levels):
        above = None
        if i + 1 < len(levels):
            upper = levels[i + 1]
            outline = storey_footprint(upper.get("exterior_wall_envelope"), upper["regions"], upper["mm_per_pt"])
            if outline is not None:
                s_up, s_here = upper["mm_per_pt"] / 1000.0, page["mm_per_pt"] / 1000.0
                k = s_up / s_here
                above = affine_transform(outline, [k, 0, 0, k, (corners[i][0] - corners[i + 1][0]) / s_here,
                                                   (corners[i][1] - corners[i + 1][1]) / s_here])
        s_low, s_here = levels[0]["mm_per_pt"] / 1000.0, page["mm_per_pt"] / 1000.0
        # moves this storey's points onto the lowest storey's, where both are drawn at one scale
        shift = ((corners[0][0] - corners[i][0]) / s_low, (corners[0][1] - corners[i][1]) / s_low) if abs(s_low / s_here - 1.0) <= 0.01 else None
        out[int(page["page_index"])] = {"level": i, "shift_to_lowest_pts": shift, "storey_below": i > 0, "storey_above": i + 1 < len(levels), "outline_above": above}
    return out


PAST_THE_LOWER_M2 = 10.0


def floor_above_past_this_one_m2(footprint, storey: Mapping[str, Any] | None, mm_per_pt: float) -> float:
    """How much of the storey above stands past the lowest one: over a slope it is on the ground, and needs a slab of its own."""
    above = (storey or {}).get("outline_above")
    if footprint is None or above is None or (storey or {}).get("storey_below") or not mm_per_pt:
        return 0.0
    reach = OUTLINE_TOLERANCE_MM / mm_per_pt
    past = above.difference(footprint).buffer(-reach, join_style=2).buffer(reach, join_style=2).area * (mm_per_pt / 1000.0) ** 2
    return round(past, 1) if past >= PAST_THE_LOWER_M2 else 0.0


def basement_past_the_floor_above_m2(footprint, storey: Mapping[str, Any] | None, mm_per_pt: float) -> float:
    """How much of a basement no floor stands on: it has a slab over it all the same."""
    above = (storey or {}).get("outline_above")
    if footprint is None or above is None or not (storey or {}).get("under_ground") or not mm_per_pt:
        return 0.0
    reach = OUTLINE_TOLERANCE_MM / mm_per_pt
    past = footprint.difference(above).buffer(-reach, join_style=2).buffer(reach, join_style=2).area * (mm_per_pt / 1000.0) ** 2
    return round(past, 1) if past >= PAST_THE_LOWER_M2 else 0.0


GARAGE_WALL_MM = 250.0


def garage_to_the_outside(footprint, regions: Sequence[Mapping[str, Any]], mm_per_pt: float) -> dict[str, float] | None:
    """The one garage inside this storey with the outer walls round it: its area, and the length of its edge."""
    from shapely.geometry import Polygon

    rooms = [r for r in regions if len(r.get("polygon_pdf_pts") or ()) >= 4]
    garages = [r for r in rooms if re.fullmatch(r"(?:(?:DOUBLE|SINGLE|2 CAR|1 CAR)\s+)?GARAGE", str(r.get("display_name") or "").strip(), re.IGNORECASE)]
    if footprint is None or len(garages) != 1 or not mm_per_pt:
        return None
    wall, notch = GARAGE_WALL_MM / mm_per_pt, 600.0 / mm_per_pt
    shape = Polygon(garages[0]["polygon_pdf_pts"]).buffer(0).buffer(wall, join_style=2)
    shape = shape.buffer(notch, join_style=2).buffer(-notch, join_style=2).intersection(footprint)      # a door leaf or a post cuts no slab
    shape = max(getattr(shape, "geoms", [shape]), key=lambda g: g.area)
    scale = mm_per_pt / 1000.0
    return {"area_m2": round(shape.area * scale * scale, 3), "edge_m": round(shape.simplify(2.0).length * scale, 3)} if shape.area > 0 else None


def roof_of_storey(footprint, outline_above, eave_mm: float, mm_per_pt: float) -> dict[str, Any]:
    """Roof outline, its plan area, the eaves length and the soffit area, leaving out what the storey above covers."""
    from shapely.geometry import MultiPolygon

    scale = mm_per_pt / 1000.0
    reach = OUTLINE_TOLERANCE_MM / 2.0 / mm_per_pt
    under = footprint
    if outline_above is not None:
        under = footprint.difference(outline_above).buffer(-reach, join_style=2).buffer(reach, join_style=2)
        under = under.difference(outline_above)
    roof = under.buffer(eave_mm / mm_per_pt, join_style=2) if eave_mm > 0 and not under.is_empty else under
    if outline_above is not None:
        roof = roof.difference(outline_above)
    parts = [g for g in getattr(roof, "geoms", [roof]) if g.geom_type == "Polygon" and g.area * scale * scale >= 0.5]
    roof = MultiPolygon(parts)
    edge = unary_union([g.exterior for g in parts]) if parts else None
    if edge is not None and outline_above is not None:       # where the roof meets the upper wall there is no gutter
        edge = edge.difference(outline_above.buffer(2.0 * reach, join_style=2))
    pieces = []
    for g in parts:
        x0, y0, x1, y1 = g.bounds
        w, d = (x1 - x0) * scale, (y1 - y0) * scale
        touch = g.exterior.intersection(outline_above.buffer(reach, join_style=2)) if outline_above is not None else None
        if touch is None or touch.length < reach:
            pieces.append({"span_m": round(w, 3), "run_m": round(d, 3), "against_storey_above": False})
            continue
        # the roof runs away from the longer side it leans on
        along_x = sum(abs(b[0] - a[0]) for s in getattr(touch, "geoms", [touch]) if s.geom_type == "LineString" for a, b in zip(s.coords, s.coords[1:]))
        along_x = along_x >= touch.length / 2.0
        pieces.append({"span_m": round(w if along_x else d, 3), "run_m": round(d if along_x else w, 3), "against_storey_above": True})
    return {
        "pieces": pieces, "outline": roof, "plan_area_m2": round(roof.area * scale * scale, 3),
        "eaves_lm": round(edge.length * scale, 3) if edge is not None else 0.0,
        "soffit_m2": round(max(0.0, roof.difference(under).area) * scale * scale, 3) if eave_mm > 0 else 0.0,
        "wall_under_eaves_lm": round(sum(g.exterior.difference(outline_above.buffer(2.0 * reach, join_style=2)).length if outline_above is not None
                                         else g.exterior.length for g in getattr(under, "geoms", [under]) if g.geom_type == "Polygon") * scale, 3),
    }
