"""Where the electrical plan draws each point, carried onto the floor plan so the 3D model shows it where it goes.

The two sheets are laid over each other by the words they share: a room name or note that is printed once on each. Nothing is placed unless
several of those words agree on one step and one size, and nothing is shown that the take-off does not count."""
from __future__ import annotations

import math
import re
from collections import Counter
from statistics import median
from typing import Any, Mapping, Optional, Sequence

AGREE_PT = 4.0
FEWEST_WORDS = 4
LEAST_LINE_PT, FEWEST_LINES, LINES_SHARE = 12.0, 12, 0.2
CEILING, WALL = "ceiling", "wall"
# what is drawn, the model's own part for it, where it is fixed, and the usual height of its middle above the floor
_PARTS = {
    "downlight_led": ("downlight", "lights-recessed-downlight-90-mm-white", CEILING, None),
    "ceiling_fan": ("ceiling_fan", "lights-ceiling-fan-1320-mm-white", CEILING, None),
    "exhaust_fan": ("exhaust_fan", "lights-ceiling-exhaust-grille-white", CEILING, None),
    "smoke_alarm": ("smoke_alarm", "electrical-smoke-alarm-white", CEILING, None),
    "gpo_power_point": ("power_point", "electrical-double-power-point-white", WALL, 300.0),
    "switch_control": ("light_switch", "electrical-single-light-switch-white", WALL, 1100.0),
    "data_tv_nbn": ("data_point", "electrical-data-point-white", WALL, 300.0),
}
_BY_NAME = (
    (re.compile(r"\bTV\b|\bTELEVISION\b"), ("tv_point", "electrical-tv-point-white", WALL, 300.0)),
    (re.compile(r"\bWALL\b.*\bLIGHT|\bLIGHT\b.*\bWALL\b"), ("wall_light", "lights-up-down-wall-light-white", WALL, 2100.0)),
    (re.compile(r"\bFLUORESCENT\b|\bBATTEN\b"), ("batten_light", "lights-linear-batten-1200-mm-white", CEILING, None)),
    (re.compile(r"\bPENDANT\b"), ("pendant_light", "lights-dome-pendant-white", CEILING, None)),
    (re.compile(r"\bISOLATOR\b"), ("isolator", "electrical-appliance-isolator-white", WALL, 1100.0)),
    (re.compile(r"\bWEATHER\s*PROOF\b"), ("outdoor_outlet", "electrical-outdoor-socket-cover-white", WALL, 1100.0)),
)
_HEIGHT_RE = re.compile(r"(?:@|\bLOCATED|\bAT)\s*(\d(?:\.\d+)?)\s*M\b")


def step_between(here: Sequence[Sequence[Any]], there: Sequence[Sequence[Any]]) -> Optional[tuple[float, float]]:
    """What to add to a place on the second sheet to stand on the same place of the first; None where the sheets do not agree."""
    def once(words: Sequence[Sequence[Any]]) -> dict[str, tuple[float, float]]:
        named = [(str(w[4]).strip().upper(), (w[0] + w[2]) / 2.0, (w[1] + w[3]) / 2.0) for w in words]
        many = Counter(n for n, _x, _y in named)
        return {n: (x, y) for n, x, y in named if many[n] == 1 and re.search(r"[A-Z]{3}", n)}

    a, b = once(here), once(there)
    steps = [(a[n][0] - b[n][0], a[n][1] - b[n][1], a[n]) for n in a.keys() & b.keys()]
    best: list[Any] = []
    for x, y, _at in steps:
        same = [s for s in steps if abs(s[0] - x) <= AGREE_PT and abs(s[1] - y) <= AGREE_PT]
        best = max(best, same, key=len)
    # a title block is in the same place on every sheet: words of the plan itself have to agree too, spread over it
    if len(best) < FEWEST_WORDS or max(math.dist(p[2], q[2]) for p in best for q in best) < 100.0:
        return None
    return median(s[0] for s in best), median(s[1] for s in best)


def step_between_walls(here: Sequence[Mapping[str, Any]], there: Sequence[Mapping[str, Any]], box: Sequence[float]) -> Optional[tuple[float, float]]:
    """The same, from the building itself: both sheets draw the same walls, so their lines of equal length are all one step apart."""
    def lines(drawings: Sequence[Mapping[str, Any]], inside: Optional[Sequence[float]]) -> dict[tuple[bool, int], set[tuple[float, float]]]:
        out: dict[tuple[bool, int], set[tuple[float, float]]] = {}
        for d in drawings:
            for it in d.get("items") or ():
                if it[0] == "l":
                    ends = [(it[1].x, it[1].y, it[2].x, it[2].y)]
                elif it[0] == "re":
                    r = it[1]
                    ends = [(r.x0, r.y0, r.x1, r.y0), (r.x0, r.y0, r.x0, r.y1)]
                else:
                    continue
                for x0, y0, x1, y1 in ends:
                    wide, high = abs(x1 - x0), abs(y1 - y0)
                    if min(wide, high) > 0.05 or max(wide, high) < LEAST_LINE_PT:
                        continue
                    at = (round((x0 + x1) / 2, 1), round((y0 + y1) / 2, 1))
                    if inside is None or inside[0] - 9 <= at[0] <= inside[2] + 9 and inside[1] - 9 <= at[1] <= inside[3] + 9:
                        out.setdefault((wide > high, round(max(wide, high) * 5)), set()).add(at)
        return out

    a, b = lines(here, box), lines(there, None)
    votes: Counter[tuple[int, int]] = Counter()
    kinds = 0
    for kind in a.keys() & b.keys():
        if len(a[kind]) * len(b[kind]) > 400:
            continue                                       # hatching and grids, alike everywhere
        kinds += 1
        votes.update({(round((p[0] - q[0]) * 2), round((p[1] - q[1]) * 2)) for p in a[kind] for q in b[kind]})
    if not votes:
        return None
    def near(v: tuple[int, int]) -> int:
        return sum(votes[v[0] + i, v[1] + j] for i in (-1, 0, 1) for j in (-1, 0, 1))
    first = max(votes.most_common(40), key=lambda v: near(v[0]))[0]
    rest = max((n for v, n in votes.items() if max(abs(v[0] - first[0]), abs(v[1] - first[1])) > 6), default=0)
    if near(first) < max(FEWEST_LINES, LINES_SHARE * kinds) or near(first) < 2 * rest:
        return None
    return first[0] / 2.0, first[1] / 2.0


def part_for(item: str, group: str) -> Optional[tuple[str, str, str, Optional[float]]]:
    said = " ".join(str(item).upper().split())
    part = next((p for rx, p in _BY_NAME if rx.search(said)), None) or _PARTS.get(group)
    if part and part[2] == WALL and len(found := set(_HEIGHT_RE.findall(said))) == 1:
        part = (*part[:3], float(found.pop()) * 1000.0)
    return part


def services_in_place(doc: Any, page_index: int, electrical: Mapping[str, Any], shell: Any) -> list[dict[str, Any]]:
    """Every counted symbol that stands in the house on this floor plan, in this plan's own points."""
    from pb_residential_electrical_legend import group_of
    from pb_shared_native_vector_inventory import shared_native_drawings, shared_native_words

    out: list[dict[str, Any]] = []
    steps: dict[int, Optional[tuple[float, float]]] = {}
    box = shell.bounds
    here = [w for w in shared_native_words(doc[page_index]) if box[0] - 5 <= (w[0] + w[2]) / 2 <= box[2] + 5 and box[1] - 5 <= (w[1] + w[3]) / 2 <= box[3] + 5]

    def put(item: str, group: str, points: Sequence[Sequence[float]], page: int) -> None:
        part = part_for(item, group)
        if not part or not points:
            return
        if not 0 <= page < len(doc):
            return
        if page not in steps:
            steps[page] = (0.0, 0.0) if page == page_index else (
                step_between(here, shared_native_words(doc[page])) or step_between_walls(shared_native_drawings(doc[page_index]), shared_native_drawings(doc[page]), box))
        if steps[page] is None:
            return
        from shapely.geometry import Point

        for x, y in points:
            x, y = float(x) + steps[page][0], float(y) + steps[page][1]
            if shell.distance(Point(x, y)) <= 6.0:
                out.append({"kind": part[0], "item_id": part[1], "target": part[2], "height_mm": part[3], "cx_pt": round(x, 2), "cy_pt": round(y, 2), "says": item, "drawn_on_page": page + 1, "source": "electrical_plan"})

    for s in electrical.get("drawn_symbols") or ():
        put(str(s.get("item") or ""), group_of(str(s.get("item") or "")), s.get("points_pdf_pts") or (), int(s.get("page_index", -1)))
    sheets = [int(n) - 1 for n in electrical.get("source_pages") or ()]
    for group, points in (electrical.get("drawn_over_points_pdf_pts") or {}).items():
        put(group.replace("_", " "), group, points, sheets[0] if len(sheets) == 1 else -1)
    return out


def no_more_than_counted(found: Sequence[Mapping[str, Any]], electrical: Mapping[str, Any]) -> list[Mapping[str, Any]]:
    """Symbols told by their size alone are shown only where they are no more than the take-off counts of that kind."""
    counted = electrical.get("counts_by_type") or {}
    if not counted:
        return []
    kinds = {part[0]: group for group, part in _PARTS.items()}
    many = Counter(str(f.get("kind")) for f in found)
    return [f for f in found if many[str(f.get("kind"))] <= int(counted.get(kinds.get(str(f.get("kind")), ""), 0))]


__all__ = ["step_between", "part_for", "services_in_place", "no_more_than_counted"]
