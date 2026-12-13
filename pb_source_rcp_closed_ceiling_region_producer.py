"""Closed ceiling regions discovered from a reflected ceiling plan (RCP) sheet (boundary producer B).

Nothing here is told where a ceiling is. On an RCP sheet the walls are drawn as dark filled bodies that run
through door heads, so every ceiling the walls enclose is a hole in the union of those bodies. This module:

* **qualifies the sheet**: its text names a reflected ceiling plan, and it carries exactly one standard drawing
  scale (``1 : 50``, ``1:100``; spaced or not; ratios that are not drawing scales such as ``1:8`` are ignored);
* **builds rings** from the union of the dark wall bodies (white fills drawn over a wall are its core and never
  open a ring), and keeps, for every ring, the source drawing indices of the wall bodies whose faces form it
  (``edge_source_ids``). Islands inside a ring (a column, a duct) are holes of the region. Grid lines,
  annotation, viewport frames and fixtures are strokes or text, never wall bodies, so they cannot close a ring;
* **binds marks**: a ceiling mark is a material code printed with a height (``GRID`` over ``2400``) inside the
  region, where the code is defined in the sheet's material legend or finishes schedule. A region with exactly
  one distinct mark resolves to that material and height; several distinct marks (an open plan crossing material
  or bulkhead zones that are not drawn as walls) abstain; no mark abstains. Codes the legend describes as
  cladding, soffit or signage are external and never resolve as an internal ceiling;
* **measures** the region at the authenticated scale (polygon area, any shape, holes deducted).

Evidence only: no room names, coordinates, pages or expected values, and nothing is published or sealed here.
"""
from __future__ import annotations

import itertools
import math
import re
from bisect import bisect_left
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from decimal import Decimal
from typing import Any

from shapely.geometry import LineString, Point, Polygon, box
from shapely.ops import unary_union

STATUS_RESOLVED = "RESOLVED"
STATUS_ABSTAINED = "ABSTAINED"

MM_PER_PT_AT_FULL_SIZE = 25.4 / 72.0
STANDARD_DRAWING_SCALES = frozenset({1, 2, 5, 10, 20, 25, 50, 100, 200, 250, 500, 1000, 1250, 2000, 2500, 5000})

_MIN_REGION_M2 = 0.5
_MIN_ISLAND_M2 = 0.1
_HEIGHT = re.compile(r"(?:(\d{4})(?:\s*mm)?|([1-9]\.\d{1,3})\s*m)", re.IGNORECASE)
_SLOPE_RATIO_PREFIX_RE = re.compile(r"\b(?:FALL|SLOPE|GRADE|GRADIENT|PITCH|RAMP)\s+1\s*:\s*\d{1,4}\b", re.IGNORECASE)
_CODE = re.compile(r"[A-Z][A-Z0-9]{1,5}")
_EXTERNAL_WORDS = ("CLADDING", "SOFFIT", "SIGNAGE", "EAVE", "EAVES", "CANOPY", "FASCIA")
_LEGEND_WORDS = ("MATERIAL", "MATERIALS", "SCHEDULE", "LEGEND", "FINISHES")
_FACE_TOL_PT = 0.6
_LEGEND_ROW_GAP_PT = 40.0
_MARK_PAIR_PT = 22.0

Rect = tuple[float, float, float, float]


@dataclass(frozen=True)
class CeilingMark:
    code: str
    height_mm: float
    code_bbox: Rect
    height_bbox: Rect


@dataclass(frozen=True)
class RcpCeilingRegion:
    status: str
    reason: str
    ring_pdf_pts: tuple[tuple[float, float], ...]
    hole_rings_pdf_pts: tuple[tuple[tuple[float, float], ...], ...]
    edge_source_ids: tuple[str, ...]
    scale: int
    area_m2: Decimal
    rectangular: bool
    side_lengths_mm: tuple[float, ...]
    marks: tuple[CeilingMark, ...]
    material_code: str | None = None
    ceiling_height_mm: float | None = None
    labels: tuple[str, ...] = ()


# --------------------------------------------------------------------------- sheet qualification

def drawing_scale(words: Sequence[Sequence[Any]]) -> int | None:
    """The sheet's single standard drawing scale, read from ``1:N`` or ``1 : N`` in native word order."""
    tokens = [str(w[4]) for w in sorted(words, key=lambda w: (int(w[5]), int(w[6]), int(w[7]) if len(w) > 7 else 0))]
    text = _SLOPE_RATIO_PREFIX_RE.sub(" ", " ".join(tokens))
    found = {int(n) for n in re.findall(r"(?<![\d.])1\s*:\s*(\d{1,4})(?![\d.])", text)}
    scales = found & STANDARD_DRAWING_SCALES
    return next(iter(scales)) if len(scales) == 1 else None


def is_reflected_ceiling_plan(words: Sequence[Sequence[Any]]) -> bool:
    upper = [str(w[4]).upper() for w in words]
    return any(a == "REFLECTED" and b == "CEILING" for a, b in itertools.pairwise(upper))


# --------------------------------------------------------------------------- display space

def to_display_space(words, drawings, matrix):
    """Words and drawings mapped by a page's rotation matrix, so rows and columns read as printed. ``matrix``
    is any object with ``a, b, c, d, e, f`` (e.g. ``fitz.Page.rotation_matrix``)."""
    a, b, c, d, e, f = (float(getattr(matrix, k)) for k in "abcdef")

    def pt(x, y):
        return (a * x + c * y + e, b * x + d * y + f)

    def rect(x0, y0, x1, y1):
        xs, ys = zip(pt(x0, y0), pt(x1, y1))
        return (min(xs), min(ys), max(xs), max(ys))

    out_words = [(*rect(*map(float, w[:4])), *w[4:]) for w in words]
    out_drawings = []
    for row in drawings:
        row = dict(row)
        r = _rect_of(row)
        if r is not None:
            row["rect"] = rect(*r)
        items = []
        for it in row.get("items") or ():
            if it and it[0] == "l":
                items.append(("l", _P(*pt(float(it[1].x), float(it[1].y))), _P(*pt(float(it[2].x), float(it[2].y)))))
            elif it and it[0] == "re":
                rr = it[1]
                items.append(("re", rect(float(rr.x0), float(rr.y0), float(rr.x1), float(rr.y1)), *it[2:]))
            else:
                items.append(it)
        row["items"] = items
        out_drawings.append(row)
    return out_words, out_drawings


@dataclass(frozen=True)
class _P:
    x: float
    y: float


# --------------------------------------------------------------------------- legend

def _text_lines(words: Sequence[Sequence[Any]]) -> list[tuple[str, Rect, int]]:
    groups: dict[tuple[int, int], list[Sequence[Any]]] = {}
    for w in words:
        groups.setdefault((int(w[5]), int(w[6])), []).append(w)
    out = []
    for (block, _line), ws in groups.items():
        ws = sorted(ws, key=lambda w: int(w[7]) if len(w) > 7 else 0)
        bbox = (min(float(w[0]) for w in ws), min(float(w[1]) for w in ws),
                max(float(w[2]) for w in ws), max(float(w[3]) for w in ws))
        out.append((" ".join(str(w[4]) for w in ws), bbox, block))
    return out


def _rows(words: Sequence[Sequence[Any]]) -> list[list[Sequence[Any]]]:
    """Printed rows (display space): horizontal words grouped by baseline, split where the gap is a column."""
    flat = sorted((w for w in words if (float(w[2]) - float(w[0])) >= (float(w[3]) - float(w[1])) * 0.6 or len(str(w[4])) == 1),
                  key=lambda w: ((float(w[1]) + float(w[3])) / 2, float(w[0])))
    rows: list[list[Sequence[Any]]] = []
    for w in flat:
        cy = (float(w[1]) + float(w[3])) / 2
        if rows and abs(cy - (float(rows[-1][0][1]) + float(rows[-1][0][3])) / 2) <= 2.0:
            rows[-1].append(w)
        else:
            rows.append([w])
    out = []
    for row in rows:
        row.sort(key=lambda w: float(w[0]))
        run = [row[0]]
        for w in row[1:]:
            height = float(w[3]) - float(w[1])
            if float(w[0]) - float(run[-1][2]) > 6.0 * height:
                out.append(run)
                run = [w]
            else:
                run.append(w)
        out.append(run)
    return out


def _same_block_wrapped_ceiling_description(row, native_lines, *, heading_x):
    """A native same-block wrapped description, not independent metric authority."""
    if len(row) != 1 or len(row[0]) < 8:
        return None
    word = row[0]
    code = str(word[4]).strip().upper()
    if (not _CODE.fullmatch(code) or code in {
            "CODE", "TYPE", "ROOM", "WALL", "FLOOR", "DOOR", "NOTE",
            "FIRE", "LEGEND", "HEIGHT"}):
        return None
    block, line = word[5], word[6]
    if type(block) is not int or type(line) is not int:
        return None
    if tuple(native_lines.get((block, line), ())) != (word,):
        return None
    members = native_lines.get((block, line+1), ())
    if not 2 <= len(members) <= 64:
        return None
    ordered = sorted(members, key=lambda w: w[7])
    ordinals = [w[7] for w in ordered]
    if (any(type(n) is not int for n in ordinals)
            or ordinals != list(range(ordinals[0], ordinals[0]+len(ordinals)))):
        return None
    y0 = min(float(w[1]) for w in ordered)
    x0 = min(float(w[0]) for w in ordered)
    if (abs(x0-heading_x) > 120.0 or y0 <= float(word[1])
            or y0-float(word[3]) > _LEGEND_ROW_GAP_PT):
        return None
    description = " ".join(str(w[4]) for w in ordered).strip().upper()
    if (sum(any(c.isalpha() for c in str(w[4])) for w in ordered) < 2
            or not re.search(r"\b(?:PLASTERBOARD|PLASTER BOARD|GYPSUM BOARD|FIBRE CEMENT|FIBER CEMENT|CEILING GRID|SUSPENDED CEILING)\b",
                             description)
            or _is_external(description)):
        return None
    return description


def defined_codes(words: Sequence[Sequence[Any]]) -> dict[str, str]:
    """Material codes the sheet defines: printed rows (display space) under a legend / material / schedule heading,
    left-aligned with it (within 120 pt) and running on from it without a break (each row within
    ``_LEGEND_ROW_GAP_PT`` of the previous one), that start with a code token and go on with at least two
    descriptive words."""
    rows = sorted(_rows(words), key=lambda r: (float(r[0][1]), float(r[0][0])))
    native_lines: dict[tuple[int, int], list[Sequence[Any]]] = {}
    for word in words:
        if len(word) >= 8 and type(word[5]) is int and type(word[6]) is int:
            native_lines.setdefault((word[5], word[6]), []).append(word)
    out: dict[str, str] = {}
    conflicting: set[str] = set()
    for heading in rows:
        if not any(word in _LEGEND_WORDS for w in heading for word in str(w[4]).upper().replace(":", " ").split()):
            continue
        hx, last_y = float(heading[0][0]), float(heading[0][3])
        consumed_description_lines = set()
        for row in rows:
            x0, y0 = float(row[0][0]), float(row[0][1])
            if y0 <= float(heading[0][1]) or abs(x0 - hx) > 120.0:
                continue
            if y0 - last_y > _LEGEND_ROW_GAP_PT:
                break
            last_y = max(last_y, float(row[0][3]))
            if any(len(w) >= 8 and (w[5], w[6]) in consumed_description_lines for w in row):
                # The same native description cannot also be a second code.
                continue
            tokens = [str(w[4]) for w in row]
            if not tokens or not _CODE.fullmatch(tokens[0].upper()) or tokens[0].isdigit():
                continue
            if len(tokens) == 1:
                desc = _same_block_wrapped_ceiling_description(row, native_lines, heading_x=hx)
                if desc is None:
                    continue
                consumed_description_lines.add((row[0][5], row[0][6] + 1))
            elif len(tokens) >= 3 and sum(1 for t in tokens[1:] if any(ch.isalpha() for ch in t)) >= 2:
                desc = " ".join(tokens[1:]).upper()
            else:
                continue
            code_key = tokens[0].upper()
            if code_key in out and out[code_key] != desc:
                conflicting.add(code_key)
            else:
                out[code_key] = desc
    for code_key in conflicting:
        out.pop(code_key, None)
    return out


def _is_external(description: str) -> bool:
    return any(word in description.split() or word in description for word in _EXTERNAL_WORDS)


# --------------------------------------------------------------------------- rings

def _rect_of(row: Mapping[str, Any]) -> Rect | None:
    rect = row.get("rect") if isinstance(row, Mapping) else None
    if rect is None:
        return None
    r = (float(rect.x0), float(rect.y0), float(rect.x1), float(rect.y1)) if hasattr(rect, "x0") else tuple(map(float, rect))
    return r if r[2] > r[0] and r[3] > r[1] else None


def _wall_bodies(drawings: Sequence[Mapping[str, Any]]) -> list[tuple[int, Rect]]:
    bodies = []
    for index, row in enumerate(drawings):
        if not isinstance(row, Mapping):
            continue
        fill = row.get("fill")
        if not fill or len(fill) < 3 or max(float(v) for v in fill[:3]) >= 0.3:
            continue
        r = _rect_of(row)
        if r is not None and _is_solid_rect(row, r):
            bodies.append((index, r))
    return bodies


def _is_solid_rect(row: Mapping[str, Any], r: Rect) -> bool:
    """A filled body is used only when its path is its bounding rectangle (``re`` or four axis-aligned lines);
    filled glyphs, arrows and hatching are not walls."""
    items = row.get("items") or ()
    if len(items) == 1 and items[0] and items[0][0] == "re":
        return True
    if items and all(it and it[0] == "l" for it in items) and len(items) in (3, 4):
        pts = [(float(p.x), float(p.y)) for it in items for p in (it[1], it[2])]
        return all(abs(x - r[0]) < 0.05 or abs(x - r[2]) < 0.05 for x, _ in pts) and \
            all(abs(y - r[1]) < 0.05 or abs(y - r[3]) < 0.05 for _, y in pts)
    return False


def _ring_coords(ring) -> tuple[tuple[float, float], ...]:
    coords = list(ring.coords)[:-1]
    return tuple((round(x, 3), round(y, 3)) for x, y in coords)


def _edge_ids(ring_poly: Polygon, bodies: Sequence[tuple[int, Rect]]) -> tuple[str, ...]:
    boundary = ring_poly.exterior
    ids = []
    for index, r in bodies:
        if boundary.distance(box(*r)) <= _FACE_TOL_PT and boundary.buffer(_FACE_TOL_PT).intersection(box(*r)).area > 0.5:
            ids.append(f"drawing:{index}")
    return tuple(sorted(ids, key=lambda s: int(s.split(":")[1])))


def _is_rectangle(poly: Polygon) -> bool:
    coords = list(poly.exterior.coords)[:-1]
    return len(coords) == 4 and math.isclose(poly.area, poly.envelope.area, rel_tol=1e-4)


def _sides_mm(poly: Polygon, mm_per_pt: float) -> tuple[float, ...]:
    coords = list(poly.exterior.coords)
    return tuple(round(math.dist(a, b) * mm_per_pt, 1) for a, b in itertools.pairwise(coords))


# --------------------------------------------------------------------------- marks

def _parse_mark_height_mm(text: str) -> float | None:
    m = _HEIGHT.fullmatch(str(text).strip())
    if m is None:
        return None
    val = float(m.group(1)) if m.group(1) is not None else round(float(m.group(2)) * 1000.0, 3)
    return val if 1800.0 <= val <= 9000.0 else None


def _marks_in(poly: Polygon, words: Sequence[Sequence[Any]], codes: Mapping[str, str]) -> list[CeilingMark]:
    inside = [w for w in words if poly.contains(Point((float(w[0]) + float(w[2])) / 2, (float(w[1]) + float(w[3])) / 2))]
    code_words = sorted(
        (w for w in inside if str(w[4]).upper() in codes),
        key=lambda w: (float(w[0]), float(w[1])),
    )
    height_words: list[tuple[Sequence[Any], float]] = []
    for w in inside:
        hv = _parse_mark_height_mm(str(w[4]))
        if hv is not None:
            height_words.append((w, hv))
    best_height_for_code: dict[int, tuple[int, Sequence[Any], float]] = {}
    height_claimants: dict[int, list[int]] = {}
    for ci, cw in enumerate(code_words):
        cx, cy = (float(cw[0]) + float(cw[2])) / 2, (float(cw[1]) + float(cw[3])) / 2
        # A ceiling mark prints the code directly over (or beside) its height, centred on the same axis.
        near = []
        for hi, (h, hv) in enumerate(height_words):
            hx, hy = (float(h[0]) + float(h[2])) / 2, (float(h[1]) + float(h[3])) / 2
            stacked = abs(hx - cx) <= 6.0 and 0.0 < hy - cy <= _MARK_PAIR_PT
            beside = abs(hy - cy) <= 3.0 and 0.0 < hx - cx <= _MARK_PAIR_PT * 1.5
            if stacked or beside:
                near.append((math.hypot(hx - cx, hy - cy), hi, h, hv))
        if not near:
            continue
        near.sort(key=lambda n: (n[0], n[1]))
        if len(near) > 1 and math.isclose(near[0][0], near[1][0], abs_tol=0.5):
            continue  # two heights equally close: not a mark
        _d, hi, hw, hv = near[0]
        best_height_for_code[ci] = (hi, hw, hv)
        height_claimants.setdefault(hi, []).append(ci)
    marks = []
    for ci, (hi, hw, hv) in best_height_for_code.items():
        if len(height_claimants.get(hi, ())) != 1:
            continue  # two codes competing for one height: abstain deterministically
        cw = code_words[ci]
        marks.append(CeilingMark(str(cw[4]).upper(), hv, tuple(map(float, cw[:4])), tuple(map(float, hw[:4]))))
    return marks


def _labels_in(poly: Polygon, words: Sequence[Sequence[Any]], codes: Mapping[str, str]) -> tuple[str, ...]:
    """Room-name text inside the region: word lines not defined as codes; a single short token counts only when it
    occurs once on the sheet (repeated short tokens are fixture symbols)."""
    counts: dict[str, int] = {}
    for w in words:
        counts[str(w[4]).upper()] = counts.get(str(w[4]).upper(), 0) + 1
    out = []
    for text, r, _b in _text_lines(words):
        if not poly.contains(Point((r[0] + r[2]) / 2, (r[1] + r[3]) / 2)):
            continue
        tokens = text.upper().split()
        wordlike = all(t.replace("-", "").isalpha() or t in ("&", "/") for t in tokens) if tokens else False
        if wordlike and not any(t in codes for t in tokens) and (len(tokens) > 1 or len(tokens[0]) > 3 or counts.get(tokens[0], 0) == 1):
            out.append(text.upper())
    return tuple(sorted(set(out)))


# --------------------------------------------------------------------------- producer

def discover_rcp_ceiling_regions(
    words: Sequence[Sequence[Any]],
    drawings: Sequence[Mapping[str, Any]],
    *,
    rotation_matrix: Any = None,
) -> tuple[RcpCeilingRegion, ...]:
    """Regions in display-space PDF points (``rotation_matrix`` maps native page space to display space)."""
    if rotation_matrix is not None:
        words, drawings = to_display_space(words, drawings, rotation_matrix)
    if not is_reflected_ceiling_plan(words):
        return ()
    scale = drawing_scale(words)
    if scale is None:
        return ()
    mm_per_pt = MM_PER_PT_AT_FULL_SIZE * scale
    m2_per_pt2 = Decimal(str(mm_per_pt)) ** 2 / Decimal(1_000_000)
    bodies = _wall_bodies(drawings)
    if not bodies:
        return ()
    # White fills drawn over walls are wall cores (two dark faces with a white centre), not openings: a wall
    # body counts as drawn wherever it is painted, so white ink never opens a ring.
    shapes = [box(*r) for _index, r in bodies]
    # Close hairline gaps between abutting bodies without bridging real openings.
    walls = unary_union(shapes).buffer(0.25, join_style=2).buffer(-0.25, join_style=2)
    components = list(getattr(walls, "geoms", [walls]))
    codes = defined_codes(words)
    out = []
    for component in components:
        for interior in component.interiors:
            region = Polygon(interior)
            if not region.is_valid:
                region = region.buffer(0)
            # Islands deducted from a ceiling are columns, ducts or shafts; small filled glyphs (the dark quadrants
            # of a light-fitting symbol) are not.
            islands = [c for c in components if c is not component and region.contains(c)
                       and Decimal(str(c.area)) * m2_per_pt2 >= Decimal(str(_MIN_ISLAND_M2))]
            if islands:
                region = region.difference(unary_union([Polygon(c.exterior) for c in islands]))
            if not isinstance(region, Polygon) or region.is_empty:
                continue
            area = (Decimal(str(region.area)) * m2_per_pt2).quantize(Decimal("0.0001"))
            if area < Decimal(str(_MIN_REGION_M2)):
                continue
            marks = _marks_in(region, words, codes)
            internal = [m for m in marks if not _is_external(codes.get(m.code, ""))]
            distinct = sorted({(m.code, m.height_mm) for m in internal})
            common = {
                "ring_pdf_pts": _ring_coords(region.exterior),
                "hole_rings_pdf_pts": tuple(_ring_coords(h) for h in region.interiors),
                "edge_source_ids": _edge_ids(Polygon(region.exterior), bodies),
                "scale": scale,
                "area_m2": area.normalize(),
                "rectangular": _is_rectangle(region) and not region.interiors,
                "side_lengths_mm": _sides_mm(Polygon(region.exterior), mm_per_pt),
                "marks": tuple(sorted(marks, key=lambda m: (m.code, m.height_mm, m.code_bbox))),
                "labels": _labels_in(region, words, codes),
            }
            if len(distinct) == 1:
                code, height = distinct[0]
                out.append(RcpCeilingRegion(STATUS_RESOLVED, "single_defined_ceiling_mark", material_code=code,
                                            ceiling_height_mm=height, **common))
            elif not distinct:
                reason = "external_marks_only" if marks else "no_ceiling_mark_in_region"
                out.append(RcpCeilingRegion(STATUS_ABSTAINED, reason, **common))
            else:
                out.append(RcpCeilingRegion(STATUS_ABSTAINED, "competing_ceiling_marks_in_region", **common))
    return tuple(sorted(out, key=lambda r: (min(p[1] for p in r.ring_pdf_pts), min(p[0] for p in r.ring_pdf_pts))))


# --------------------------------------------------------------------------- figured extents from other sheets
#
# A ceiling ring drawn on the RCP is the drawn wall face; the set states room sizes as figured dimensions on its
# plans (often to the frame face, a fraction of a point outside the drawn face). A figured size is bound to a
# ring side only through geometry:
#
# * the other sheet is **registered** to the RCP by a translation that many wall strokes of that sheet support
#   (a stroke and an RCP ring edge of the same orientation and length, offset by the same amount at both ends);
#   the peak must be well separated from any other offset;
# * a dimension line on the registered sheet **ends on both opposite faces** of the ring (within
#   ``_FIGURE_FACE_TOL_PT``) and its figured value agrees with its own drawn span at the RCP's scale (within 1 %);
# * every bound figure for an axis states **one value**; otherwise the axis abstains.
#
# Room names play no part: a figure is never taken because a label matches.

_REG_MIN_EDGE_PT = 40.0
_REG_LEN_TOL_PT = 0.6
_REG_MIN_SUPPORT = 8
_REG_MIN_MARGIN = 2.5
_FIGURE_FACE_TOL_PT = 1.5
_FIGURE_SPAN_REL_TOL = 0.01
_NEAR_RECT_TOL_PT = 1.0


@dataclass(frozen=True)
class SheetRegistration:
    sheet_id: str
    dx: float
    dy: float
    support: int
    runner_up: int
    k: float = 1.0  # the sheet's points times k, plus (dx, dy), are RCP points


@dataclass(frozen=True)
class FiguredCeilingExtent:
    status: str
    reason: str
    region: RcpCeilingRegion
    width_mm: float | None = None   # along display x
    depth_mm: float | None = None   # along display y
    figured_area_m2: Decimal | None = None
    dimension_ids: tuple[str, ...] = ()
    sheet_ids: tuple[str, ...] = ()
    figured_box_pdf_pts: tuple[float, float, float, float] | None = None  # RCP display space, where the figures end


@dataclass(frozen=True)
class OtherSheet:
    """Another sheet of the set, already in display space: ``drawings`` as PyMuPDF rows, ``observations`` objects
    with ``value``, ``endpoints`` ((x, y), (x, y)) and ``dimension_id``. ``scale`` is the sheet's own
    authenticated drawing scale (``drawing_scale``); None means it is taken to be the RCP's."""
    sheet_id: str
    drawings: Sequence[Mapping[str, Any]]
    observations: Sequence[Any]
    scale: int | None = None
    words: Sequence[Any] = ()  # display-space word rows (x0, y0, x1, y1, text, ...): labels of reference bubbles


def _axis_segments(points: Sequence[tuple[float, float]]) -> list[tuple[str, float, float, float]]:
    out = []
    for (ax, ay), (bx, by) in itertools.pairwise(points):
        if abs(ax - bx) < 0.05 and abs(ay - by) >= _REG_MIN_EDGE_PT:
            out.append(("v", ax, min(ay, by), max(ay, by)))
        elif abs(ay - by) < 0.05 and abs(ax - bx) >= _REG_MIN_EDGE_PT:
            out.append(("h", ay, min(ax, bx), max(ax, bx)))
    return out


def _dark_strokes(drawings: Sequence[Mapping[str, Any]]) -> list[tuple[str, float, float, float]]:
    """Axis-aligned dark strokes, each as drawn and also merged into maximal collinear runs (a wall face drawn in
    pieces between junctions, as enlarged plans do, is one face)."""
    pieces: dict[tuple[str, float], list[tuple[float, float]]] = {}
    for row in drawings:
        colour = row.get("color") if isinstance(row, Mapping) else None
        if not colour or len(colour) < 3 or max(float(v) for v in colour[:3]) >= 0.3:
            continue
        for it in row.get("items") or ():
            if not it or it[0] != "l":
                continue
            ax, ay, bx, by = float(it[1].x), float(it[1].y), float(it[2].x), float(it[2].y)
            if abs(ax - bx) < 0.05 and abs(ay - by) >= 0.5:
                pieces.setdefault(("v", round(ax, 1)), []).append((min(ay, by), max(ay, by)))
            elif abs(ay - by) < 0.05 and abs(ax - bx) >= 0.5:
                pieces.setdefault(("h", round(ay, 1)), []).append((min(ax, bx), max(ax, bx)))
    out = set()
    for (kind, c), spans in pieces.items():
        for lo, hi in spans:
            if hi - lo >= _REG_MIN_EDGE_PT:
                out.add((kind, c, lo, hi))
        spans.sort()
        run_lo, run_hi = spans[0]
        for lo, hi in spans[1:] + [(math.inf, math.inf)]:
            if lo <= run_hi + 0.3:
                run_hi = max(run_hi, hi)
                continue
            if run_hi - run_lo >= _REG_MIN_EDGE_PT:
                out.add((kind, c, run_lo, run_hi))
            run_lo, run_hi = lo, hi
    return sorted(out)


def register_sheet(regions: Sequence[RcpCeilingRegion], sheet: OtherSheet) -> SheetRegistration | None:
    """The translation (display space) carrying ``sheet`` onto the RCP, or None when no offset is clearly
    supported by matching wall strokes."""
    edges = []
    for r in regions:
        ring = list(r.ring_pdf_pts) + [r.ring_pdf_pts[0]]
        edges += _axis_segments(ring)
    if not regions:
        return None
    k = sheet.scale / regions[0].scale if sheet.scale else 1.0
    strokes = [(kind, c * k, lo * k, hi * k) for kind, c, lo, hi in _dark_strokes(sheet.drawings)]
    by_kind: dict[str, list[tuple[str, float, float, float]]] = {"h": [], "v": []}
    for s in strokes:
        by_kind[s[0]].append(s)
    votes: dict[tuple[int, int], list[tuple[float, float]]] = {}
    for kind, c, lo, hi in edges:
        for _k, c2, lo2, hi2 in by_kind[kind]:
            if abs((hi - lo) - (hi2 - lo2)) > _REG_LEN_TOL_PT or abs((lo - lo2) - (hi - hi2)) > _REG_LEN_TOL_PT:
                continue
            along, across = ((lo - lo2) + (hi - hi2)) / 2.0, c - c2
            offset = (across, along) if kind == "v" else (along, across)
            votes.setdefault((round(offset[0]), round(offset[1])), []).append(offset)
    if not votes:
        return None

    def support(key):  # a peak and its 1 pt neighbours (sub-point offsets straddle a rounding boundary)
        return sum(len(votes.get((key[0] + i, key[1] + j), ())) for i in (-1, 0, 1) for j in (-1, 0, 1))

    ranked = sorted(votes, key=lambda k: (-support(k), k))
    best = ranked[0]
    rivals = [support(k) for k in ranked[1:] if max(abs(k[0] - best[0]), abs(k[1] - best[1])) > 2]
    runner = max(rivals, default=0)
    total = support(best)
    if total < _REG_MIN_SUPPORT or total < _REG_MIN_MARGIN * runner:
        return None
    near = [o for k, v in votes.items() if max(abs(k[0] - best[0]), abs(k[1] - best[1])) <= 1 for o in v]
    dx = sorted(o[0] for o in near)[len(near) // 2]
    dy = sorted(o[1] for o in near)[len(near) // 2]
    return SheetRegistration(sheet.sheet_id, round(dx, 3), round(dy, 3), total, runner, k)


def _near_rectangle(region: RcpCeilingRegion) -> bool:
    if region.hole_rings_pdf_pts:
        return False
    xs = [p[0] for p in region.ring_pdf_pts]
    ys = [p[1] for p in region.ring_pdf_pts]
    x0, x1, y0, y1 = min(xs), max(xs), min(ys), max(ys)
    # Every vertex lies on (within a fraction of a point of) the envelope: drafting jogs where walls of slightly
    # different thickness meet, not a recess.
    return all(min(abs(x - x0), abs(x - x1), abs(y - y0), abs(y - y1)) <= _NEAR_RECT_TOL_PT
               for x, y in region.ring_pdf_pts)


def _registered_figures(registrations, mm_per_pt: float) -> list[tuple[str, float, float, float, str, str]]:
    """Every figure of the registered sheets in RCP points as ``(axis, lo, hi, value, dimension_id, sheet_id)``,
    kept only when the figure agrees with its own drawn span at the RCP's scale."""
    out = []
    for sheet, reg in registrations:
        for obs in sheet.observations:
            ends = getattr(obs, "endpoints", None)
            value = getattr(obs, "value", None)
            if not ends or value is None:
                continue
            (ax, ay), (bx, by) = ((float(ends[0][0]) * reg.k + reg.dx, float(ends[0][1]) * reg.k + reg.dy),
                                  (float(ends[1][0]) * reg.k + reg.dx, float(ends[1][1]) * reg.k + reg.dy))
            if abs(ay - by) < 0.05:
                axis, lo, hi = "x", min(ax, bx), max(ax, bx)
            elif abs(ax - bx) < 0.05:
                axis, lo, hi = "y", min(ay, by), max(ay, by)
            else:
                continue
            if abs(float(value) - (hi - lo) * mm_per_pt) > _FIGURE_SPAN_REL_TOL * float(value):
                continue
            out.append((axis, lo, hi, float(value), str(getattr(obs, "dimension_id", "")), sheet.sheet_id))
    return out


def _area_m2(w: float, d: float) -> Decimal:
    return (Decimal(str(w)) * Decimal(str(d)) / Decimal(1_000_000)).normalize()


def bind_figured_extents(
    regions: Sequence[RcpCeilingRegion],
    sheets: Sequence[OtherSheet],
    rcp_datums: Sequence[tuple[str, float, str]] = (),
) -> tuple[FiguredCeilingExtent, ...]:
    """Figured width and depth for every resolved, (near-)rectangular RCP region from registered sheets, and
    figured bays inside open regions that abstained on competing marks (``figured_open_plan_bays``).
    ``rcp_datums`` are the RCP's own cross-page reference lines (``reference_datums``)."""
    registrations = [(s, register_sheet(regions, s)) for s in sheets]
    registrations = [(s, reg) for s, reg in registrations if reg is not None]
    out = []
    for region in regions:
        if region.reason == "competing_ceiling_marks_in_region":
            out += figured_open_plan_bays(region, registrations, rcp_datums)
            continue
        if region.status != STATUS_RESOLVED:
            continue
        if not (region.rectangular or _near_rectangle(region)):
            out.append(FiguredCeilingExtent(STATUS_ABSTAINED, "ring_not_rectangular", region))
            continue
        mm_per_pt = MM_PER_PT_AT_FULL_SIZE * region.scale
        xs = [p[0] for p in region.ring_pdf_pts]
        ys = [p[1] for p in region.ring_pdf_pts]
        faces = {"x": (min(xs), max(xs)), "y": (min(ys), max(ys))}
        bound: dict[str, list[tuple[float, str, str]]] = {"x": [], "y": []}
        ends: dict[str, list[tuple[float, float]]] = {"x": [], "y": []}
        for axis, lo, hi, value, ident, sheet_id in _registered_figures(registrations, mm_per_pt):
            f_lo, f_hi = faces[axis]
            if abs(lo - f_lo) <= _FIGURE_FACE_TOL_PT and abs(hi - f_hi) <= _FIGURE_FACE_TOL_PT:
                bound[axis].append((value, ident, sheet_id))
                ends[axis].append((lo, hi))
        reason = ""
        for axis in ("x", "y"):
            values = {v for v, _i, _s in bound[axis]}
            if not values:
                reason = f"no_figured_{axis}_dimension_on_ring_faces"
            elif len(values) > 1:
                reason = f"competing_figured_{axis}_dimensions"
            if reason:
                break
        if reason:
            out.append(FiguredCeilingExtent(STATUS_ABSTAINED, reason, region))
            continue
        w, d = bound["x"][0][0], bound["y"][0][0]
        ids = tuple(sorted({i for axis in "xy" for _v, i, _s in bound[axis] if i}))
        sheet_ids = tuple(sorted({s for axis in "xy" for _v, _i, s in bound[axis]}))
        fbox = tuple(round(sorted(e[i] for e in ends[axis])[len(ends[axis]) // 2], 3)
                     for i, axis in ((0, "x"), (0, "y"), (1, "x"), (1, "y")))
        out.append(FiguredCeilingExtent(STATUS_RESOLVED, "figured_dimensions_end_on_ring_faces", region, w, d,
                                        _area_m2(w, d), ids, sheet_ids, fbox))
    return tuple(out)


# Owner ruling (4 Dec): where the plan's figured size and the RCP's drawn wall position differ by a drafting
# offset, the figured plan size governs. The offset accepted at a figure's free end is bounded.
_PLAN_RCP_OFFSET_MAX_MM = 150.0
_BAY_MIN_INSIDE = 0.97
_BAY_OVERLAP_CONFLICT = 0.05
_BAY_SIDE_MIN_WALL_SHARE = 1.0 / 3.0


_DASH_GAP_MAX_PT = 15.0
_DASH_MIN_PIECES = 3
_BUBBLE_MIN_PT, _BUBBLE_MAX_PT = 12.0, 60.0


def _dashed_runs(drawings: Sequence[Mapping[str, Any]]) -> list[tuple[str, float, float, float]]:
    """Axis-aligned dashed runs of any colour: at least ``_DASH_MIN_PIECES`` collinear pieces separated by gaps
    (a solid line is a wall or an extension line, never a section boundary)."""
    pieces: dict[tuple[str, float], list[tuple[float, float]]] = {}
    for row in drawings:
        if not isinstance(row, Mapping) or not row.get("color"):
            continue
        for it in row.get("items") or ():
            if not it or it[0] != "l":
                continue
            ax, ay, bx, by = float(it[1].x), float(it[1].y), float(it[2].x), float(it[2].y)
            if abs(ax - bx) < 0.05 and abs(ay - by) >= 0.5:
                pieces.setdefault(("v", round(ax, 1)), []).append((min(ay, by), max(ay, by)))
            elif abs(ay - by) < 0.05 and abs(ax - bx) >= 0.5:
                pieces.setdefault(("h", round(ay, 1)), []).append((min(ax, bx), max(ax, bx)))
    out = []
    for (kind, c), spans in pieces.items():
        spans.sort()
        run = [spans[0]]
        for lo, hi in [*spans[1:], (math.inf, math.inf)]:
            gap = lo - max(h for _l, h in run)
            if 0.3 < gap <= _DASH_GAP_MAX_PT or -0.3 <= gap <= 0.3 and lo != math.inf:
                run.append((lo, hi))
                continue
            gaps = sum(1 for (_a, b), (c2, _d) in itertools.pairwise(run) if c2 - b > 0.3)
            if len(run) >= _DASH_MIN_PIECES and gaps >= _DASH_MIN_PIECES - 1:
                out.append((kind, c, run[0][0], max(h for _l, h in run)))
            run = [(lo, hi)]
    return out


def _bubbles(drawings: Sequence[Mapping[str, Any]]) -> list[tuple[float, float, float]]:
    """Circular reference bubbles (grid and section heads): closed curve paths with a square bounding box."""
    out = []
    for row in drawings:
        if not isinstance(row, Mapping):
            continue
        items = row.get("items") or ()
        r = _rect_of(row)
        if r is None or not items or not all(it and it[0] == "c" for it in items) or len(items) < 4:
            continue
        w, h = r[2] - r[0], r[3] - r[1]
        if _BUBBLE_MIN_PT <= w <= _BUBBLE_MAX_PT and abs(w - h) <= 0.1 * w:
            out.append(((r[0] + r[2]) / 2.0, (r[1] + r[3]) / 2.0, w / 2.0))
    return out


def reference_datums(words: Sequence[Any], drawings: Sequence[Mapping[str, Any]]) -> list[tuple[str, float, str]]:
    """Cross-page reference lines (grid / set-out lines) of a sheet: a dashed run headed, beyond one of its ends
    and on its own axis, by a reference bubble that holds exactly one label word. Returns (kind, coordinate,
    label); ``h`` runs sit at a y, ``v`` runs at an x. A datum positions drawings against each other; it is never
    a wall or a ceiling boundary."""
    labelled = []
    for bx, by, br in _bubbles(drawings):
        inside = [str(w[4]) for w in words
                  if math.dist(((float(w[0]) + float(w[2])) / 2, (float(w[1]) + float(w[3])) / 2), (bx, by)) < br]
        if len(inside) == 1:
            labelled.append((bx, by, br, inside[0]))
    found = {}
    for kind, c, lo, hi in _dashed_runs(drawings):
        for bx, by, _br, label in labelled:
            across, along = (by, bx) if kind == "h" else (bx, by)
            if abs(across - c) <= _FIGURE_FACE_TOL_PT and (along < lo or along > hi):
                found.setdefault((kind, round(c, 1), label), (kind, c, label))
    return sorted(found.values())


def _bay_sides_bounded(q, poly: Polygon, ring, offset_pt: float, sections=()) -> bool:
    x0, y0, x1, y1 = q.bounds
    boundary = poly.exterior.buffer(offset_pt)
    corners = [Point(v) for v in ring]
    closures = 0
    for a, b in (((x0, y0), (x1, y0)), ((x1, y0), (x1, y1)), ((x1, y1), (x0, y1)), ((x0, y1), (x0, y0))):
        side = LineString([a, b])
        if side.intersection(boundary).length >= _BAY_SIDE_MIN_WALL_SHARE * side.length:
            continue
        kind, c, lo, hi = ("h", a[1], min(a[0], b[0]), max(a[0], b[0])) if a[1] == b[1] else \
            ("v", a[0], min(a[1], b[1]), max(a[1], b[1]))
        if any(k == kind and abs(sc - c) <= _FIGURE_FACE_TOL_PT and min(shi, hi) - max(slo, lo) >= 0.9 * (hi - lo)
               for k, sc, slo, shi in sections):
            continue  # a source-drawn section boundary divides the open plan here
        if any(c.distance(Point(e)) <= _FIGURE_FACE_TOL_PT for e in (a, b) for c in corners):
            closures += 1
            continue
        return False
    return closures <= 1


def figured_open_plan_bays(region: RcpCeilingRegion, registrations,
                           rcp_datums: Sequence[tuple[str, float, str]] = ()) -> list[FiguredCeilingExtent]:
    """Ceiling bays inside an open region that abstained on competing marks.

    A bay is the rectangle spanned by one horizontal and one vertical figure of a registered sheet, where:

    * each figure agrees with its own drawn span (``_registered_figures``);
    * each figure has one end on a face line of the region (within ``_FIGURE_FACE_TOL_PT``; a face line is the
      line through any axis-aligned edge of the region's ring, so a free wall end counts) and its other end on
      a face line within the accepted plan/RCP drafting offset. The offset only reconciles a boundary the
      figure's own sheet draws independently, never creates one: at an end beyond the RCP's face that sheet must
      draw, along that side of the bay at the figure's end, either a wall (a dark solid stroke over at least a
      third of the side) or a section boundary (a dashed run over the side that stays inside the open region,
      ends on its walls at both ends and has no reference bubble; a grid or set-out line does not qualify), or
      the figure is set out from a validated cross-page datum: the end lies on a reference line (``reference_datums``)
      that the RCP carries too, under the same label and at the same registered position, and that sheet draws the
      physical wall along that side of the bay within the offset of it (over at least a third of the side). The
      datum positions the figure; the wall, not the datum, bounds the bay;
    * the rectangle lies inside the region widened by that offset (at least 97 %), is at least 0.5 m2 and holds exactly one distinct
      internal ceiling mark, which gives its material and height;
    * it is a bay of the drawn walls: every side runs along the region's boundary for at least a third of its
      length (within the accepted offset) or along a qualified section boundary of a registered sheet, except at
      most one side, which closes the bay from a free wall end (a vertex of the region's ring at one end of that
      side).

    Different candidate rectangles that overlap leave both ambiguous (abstained); figures that only read one
    bay resolve it. Labels play no part."""
    mm_per_pt = MM_PER_PT_AT_FULL_SIZE * region.scale
    offset_pt = _PLAN_RCP_OFFSET_MAX_MM / mm_per_pt
    poly = Polygon(region.ring_pdf_pts, region.hole_rings_pdf_pts)
    allowed = poly.buffer(offset_pt, join_style=2)  # inside, up to the accepted drafting offset
    ring = [*region.ring_pdf_pts, region.ring_pdf_pts[0]]
    lines = {"x": set(), "y": set()}
    for (ax, ay), (bx, by) in itertools.pairwise(ring):
        if abs(ax - bx) < 0.05:
            lines["x"].add(ax)
        elif abs(ay - by) < 0.05:
            lines["y"].add(ay)

    def to_rcp(reg, kind, c, lo, hi):
        along = reg.dy if kind == "v" else reg.dx
        return (kind, c * reg.k + (reg.dx if kind == "v" else reg.dy), lo * reg.k + along, hi * reg.k + along)

    sheet_strokes, sheet_sections, sheet_datums = {}, {}, {}
    for sheet, reg in registrations:
        sheet_strokes[sheet.sheet_id] = [to_rcp(reg, *st) for st in _dark_strokes(sheet.drawings)]
        # Positional reference: a datum of this sheet counts only where the RCP has the same label at the same
        # registered position (the datum confirms the alignment of the two drawings, label for label).
        validated = []
        for kind, c, label in reference_datums(getattr(sheet, "words", ()), sheet.drawings):
            at = c * reg.k + (reg.dx if kind == "v" else reg.dy)
            same = [rc for rk, rc, rl in rcp_datums if rk == kind and rl == label]
            if len(same) == 1 and abs(same[0] - at) <= _FIGURE_FACE_TOL_PT:
                validated.append((kind, at, label))
        sheet_datums[sheet.sheet_id] = validated
        heads = [(x * reg.k + reg.dx, y * reg.k + reg.dy, r * reg.k) for x, y, r in _bubbles(sheet.drawings)]
        sections = []
        for run in _dashed_runs(sheet.drawings):
            kind, c, lo, hi = to_rcp(reg, *run)
            ends = [(c, lo), (c, hi)] if kind == "v" else [(lo, c), (hi, c)]
            # A section boundary divides the open region: it stays inside it, ends on its walls at both ends and
            # carries no reference bubble (a grid or set-out line runs on through the building to a bubble).
            line = LineString(ends)
            if allowed.intersection(line).length < 0.95 * line.length:
                continue
            if any(poly.exterior.distance(Point(e)) > offset_pt for e in ends):
                continue
            if any(math.dist(e, (bx, by)) <= br + _FIGURE_FACE_TOL_PT for e in ends for bx, by, br in heads):
                continue
            sections.append((kind, c, lo, hi))
        sheet_sections[sheet.sheet_id] = sections
    all_sections = [sec for secs in sheet_sections.values() for sec in secs]
    # A qualified section boundary is a face of the bays it divides, as a wall is.
    face_lines = {"x": set(lines["x"]) | {c for k, c, _lo, _hi in all_sections if k == "v"},
                  "y": set(lines["y"]) | {c for k, c, _lo, _hi in all_sections if k == "h"}}

    def anchored(axis: str, lo: float, hi: float) -> bool:
        d = sorted(min(abs(v - line) for line in face_lines[axis]) for v in (lo, hi))
        return d[0] <= _FIGURE_FACE_TOL_PT and d[1] <= offset_pt

    figures = [f for f in _registered_figures(registrations, mm_per_pt) if face_lines[f[0]] and anchored(f[0], f[1], f[2])]
    # The figure's own sheet, in RCP points: a free end beyond the RCP's face is accepted only where that sheet
    # draws the wall there (the offset is then a difference between two drawn walls, not a relaxation).

    def covered(spans, lo, hi) -> float:
        total, reach = 0.0, lo
        for a, b in sorted(spans):
            a, b = max(a, reach), min(b, hi)
            if b > a:
                total, reach = total + b - a, b
        return total

    def corroborated(f, q) -> tuple[str, ...] | None:
        """None when an end beyond the RCP face is not independently drawn; else the datums the figure is set
        out from (empty when its ends are drawn walls or sections)."""
        axis, lo, hi, _value, _ident, sheet_id = f
        x0, y0, x1, y1 = q.bounds
        across = (y0, y1) if axis == "x" else (x0, x1)
        used = []
        for end in (lo, hi):
            if min(abs(end - line) for line in lines[axis]) <= _FIGURE_FACE_TOL_PT:
                continue
            kind = "v" if axis == "x" else "h"
            side = across[1] - across[0]
            wall = any(k == kind and abs(c - end) <= _FIGURE_FACE_TOL_PT
                       and min(b, across[1]) - max(a, across[0]) >= _BAY_SIDE_MIN_WALL_SHARE * side
                       for k, c, a, b in sheet_strokes.get(sheet_id, ()))
            section = any(k == kind and abs(c - end) <= _FIGURE_FACE_TOL_PT
                          and min(b, across[1]) - max(a, across[0]) >= 0.9 * side
                          for k, c, a, b in sheet_sections.get(sheet_id, ()))
            if wall or section:
                continue
            datums = [label for k, c, label in sheet_datums.get(sheet_id, ())
                      if k == kind and abs(c - end) <= _FIGURE_FACE_TOL_PT]
            physical = covered([(a, b) for k, c, a, b in sheet_strokes.get(sheet_id, ())
                                if k == kind and abs(c - end) <= offset_pt], *across)
            if len(datums) == 1 and physical >= _BAY_SIDE_MIN_WALL_SHARE * side:
                used.append(f"datum:{sheet_id}:{kind}:{datums[0]}")
                continue
            return None
        return tuple(used)

    horizontal = [f for f in figures if f[0] == "x"]
    vertical = [f for f in figures if f[0] == "y"]
    candidates: dict[tuple, tuple] = {}
    unsupported: dict[tuple, tuple] = {}
    for fx in horizontal:
        for fy in vertical:
            q = box(fx[1], fy[1], fx[2], fy[2])
            if q.area * (mm_per_pt / 1000.0) ** 2 < _MIN_REGION_M2:
                continue
            if allowed.intersection(q).area < _BAY_MIN_INSIDE * q.area:
                continue
            if not _bay_sides_bounded(q, poly, ring, offset_pt, all_sections):
                continue
            marks = [m for m in region.marks if q.contains(Point((m.code_bbox[0] + m.code_bbox[2]) / 2,
                                                                 (m.code_bbox[1] + m.code_bbox[3]) / 2))]
            distinct = {(m.code, m.height_mm) for m in marks}
            if len(distinct) != 1:
                continue
            key = (fx[3], fy[3], round(fx[1]), round(fx[2]), round(fy[1]), round(fy[2]))
            cx, cy = corroborated(fx, q), corroborated(fy, q)
            if cx is None or cy is None:
                # Reported, never resolved: the bay's boundary is not independently drawn.
                unsupported.setdefault(key, (q, marks))
                continue
            entry = candidates.setdefault(key, (q, fx[3], fy[3], next(iter(distinct)), marks, set(), set(), set()))
            entry[5].update(i for i in (fx[4], fy[4]) if i)
            entry[6].update((fx[5], fy[5]))
            entry[7].update((*cx, *cy))
    keys = list(candidates)
    out = []
    for key in keys:
        q, w, d, (code, height), marks, ids, sheet_ids, datums = candidates[key]
        resolved_reason = "figured_bay_set_out_from_cross_page_datum" if datums else "figured_bay_in_open_region"
        rivals = [k for k in keys if k != key and candidates[k][0].intersection(q).area
                  > _BAY_OVERLAP_CONFLICT * min(q.area, candidates[k][0].area)]
        x0, y0, x1, y1 = q.bounds
        bay = RcpCeilingRegion(
            STATUS_RESOLVED if not rivals else STATUS_ABSTAINED,
            resolved_reason if not rivals else "overlapping_figured_bays",
            ring_pdf_pts=tuple((round(x, 3), round(y, 3)) for x, y in ((x0, y0), (x1, y0), (x1, y1), (x0, y1))),
            hole_rings_pdf_pts=(),
            edge_source_ids=region.edge_source_ids,
            scale=region.scale,
            area_m2=(Decimal(str(q.area)) * Decimal(str(mm_per_pt)) ** 2 / Decimal(1_000_000)).quantize(Decimal("0.0001")).normalize(),
            rectangular=True,
            side_lengths_mm=_sides_mm(q, mm_per_pt),
            marks=tuple(sorted(marks, key=lambda m: (m.code, m.height_mm, m.code_bbox))),
            material_code=code if not rivals else None,
            ceiling_height_mm=height if not rivals else None,
            labels=(),
        )
        if rivals:
            out.append(FiguredCeilingExtent(STATUS_ABSTAINED, "overlapping_figured_bays", bay))
        else:
            out.append(FiguredCeilingExtent(STATUS_RESOLVED, resolved_reason, bay, w, d, _area_m2(w, d),
                                            tuple(sorted(ids | datums)), tuple(sorted(sheet_ids)),
                                            tuple(round(v, 3) for v in q.bounds)))
    for key, (q, marks) in unsupported.items():
        if key in candidates or any(c[0].intersection(q).area > _BAY_OVERLAP_CONFLICT * min(q.area, c[0].area)
                                    for c in candidates.values()):
            continue
        x0, y0, x1, y1 = q.bounds
        bay = RcpCeilingRegion(
            STATUS_ABSTAINED, "bay_boundary_not_drawn_on_figure_sheet",
            ring_pdf_pts=tuple((round(x, 3), round(y, 3)) for x, y in ((x0, y0), (x1, y0), (x1, y1), (x0, y1))),
            hole_rings_pdf_pts=(), edge_source_ids=region.edge_source_ids, scale=region.scale,
            area_m2=(Decimal(str(q.area)) * Decimal(str(mm_per_pt)) ** 2 / Decimal(1_000_000)).quantize(Decimal("0.0001")).normalize(),
            rectangular=True, side_lengths_mm=_sides_mm(q, mm_per_pt),
            marks=tuple(sorted(marks, key=lambda m: (m.code, m.height_mm, m.code_bbox))),
        )
        out.append(FiguredCeilingExtent(STATUS_ABSTAINED, "bay_boundary_not_drawn_on_figure_sheet", bay,
                                        figured_box_pdf_pts=tuple(round(v, 3) for v in q.bounds)))
    return out


# --------------------------------------------------------------------------- tick-terminated dimension segments

_FIGURE = re.compile(r"\d{1,2},?\d{3}|\d{2,3}")
_TICK_MIN_PT, _TICK_MAX_PT = 1.5, 10.0
_FIGURE_OFFSET_MAX_PT = 6.0


@dataclass(frozen=True)
class DimensionSegment:
    """A figured dimension read from the drawing: ``value`` (mm) printed alongside one straight segment of a
    dimension line whose two ends carry oblique ticks. ``endpoints`` are the tick points."""
    value: float
    endpoints: tuple[tuple[float, float], tuple[float, float]]
    dimension_id: str


def tick_dimension_segments(words: Sequence[Sequence[Any]], drawings: Sequence[Mapping[str, Any]]) -> tuple[DimensionSegment, ...]:
    """Figures printed against tick-terminated segments of a dimension chain (display space).

    A segment is the span of an axis-aligned dark stroke between two consecutive oblique ticks (short strokes
    at roughly 45 degrees pivoted on it); the stroke may overshoot its end ticks. A figure belongs to it when the figure's text runs parallel to it, sits within
    ``_FIGURE_OFFSET_MAX_PT`` of it on one side and is centred on it (within 10 % of its length, at least 3 pt).
    A segment with no figure, or with several, yields nothing."""
    straight, ticks = [], []
    for index, row in enumerate(drawings):
        colour = row.get("color") if isinstance(row, Mapping) else None
        if not colour or len(colour) < 3 or max(float(v) for v in colour[:3]) >= 0.3:
            continue
        for j, it in enumerate(row.get("items") or ()):
            if not it or it[0] != "l":
                continue
            ax, ay, bx, by = float(it[1].x), float(it[1].y), float(it[2].x), float(it[2].y)
            dx, dy = abs(ax - bx), abs(ay - by)
            if dx < 0.05 and dy > _TICK_MAX_PT:
                straight.append(("v", ax, min(ay, by), max(ay, by), f"tick_dim:{index}:{j}"))
            elif dy < 0.05 and dx > _TICK_MAX_PT:
                straight.append(("h", ay, min(ax, bx), max(ax, bx), f"tick_dim:{index}:{j}"))
            elif _TICK_MIN_PT <= math.hypot(dx, dy) <= _TICK_MAX_PT and dx > 0.3 * dy and dy > 0.3 * dx:
                ticks.append(((ax, ay), (bx, by)))

    # a half-tick ends at its pivot; a full slash crosses the line at its midpoint
    pivots = [point for a, b in ticks for point in (a, b, ((a[0] + b[0]) / 2.0, (a[1] + b[1]) / 2.0))]
    # (across, along) of every pivot, ordered across the line, so one line reads only the pivots beside it
    pivots_by_kind = {"v": sorted(pivots), "h": sorted((y, x) for x, y in pivots)}

    def ticks_on(kind: str, c: float, lo: float, hi: float) -> list[float]:
        """Positions along the line where an oblique tick is pivoted on it (a dimension line may run on past
        its end ticks as an overshoot)."""
        ordered = pivots_by_kind[kind]
        out = set()
        for across, along in ordered[bisect_left(ordered, (c - 0.4,)):bisect_left(ordered, (c + 0.4,))]:
            if abs(across - c) <= 0.3 and lo - 0.3 <= along <= hi + 0.3:
                out.add(round(along, 2))
        return sorted(out)

    figures = []
    for w in words:
        text = str(w[4])
        if _FIGURE.fullmatch(text):
            figures.append((float(text.replace(",", "")), tuple(float(v) for v in w[:4])))
    out: dict[tuple, DimensionSegment] = {}
    for kind, c, line_lo, line_hi, ident in straight:
        stops = ticks_on(kind, c, line_lo, line_hi)
        for lo, hi in itertools.pairwise(stops):
            if hi - lo <= _TICK_MAX_PT:
                continue
            ends = ((c, lo), (c, hi)) if kind == "v" else ((lo, c), (hi, c))
            seg = _figure_for(kind, c, lo, hi, figures)
            if seg is not None:
                out.setdefault((kind, round(c, 2), lo, hi), DimensionSegment(seg, ends, ident))
    return tuple(out[k] for k in sorted(out))


def _figure_for(kind: str, c: float, lo: float, hi: float, figures) -> float | None:
    """The one figure printed parallel to, beside and centred on the span ``lo..hi`` of the line at ``c``."""
    mid, tol = (lo + hi) / 2.0, max(3.0, 0.1 * (hi - lo))
    found = []
    for value, (x0, y0, x1, y1) in figures:
        if kind == "v":
            parallel, along, gap = (y1 - y0) > (x1 - x0), (y0 + y1) / 2.0, min(abs(x1 - c), abs(x0 - c))
        else:
            parallel, along, gap = (x1 - x0) > (y1 - y0), (x0 + x1) / 2.0, min(abs(y1 - c), abs(y0 - c))
        if parallel and abs(along - mid) <= tol and gap <= _FIGURE_OFFSET_MAX_PT:
            found.append(value)
    return found[0] if len(found) == 1 else None
