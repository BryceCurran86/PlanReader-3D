"""Wall tile areas from interior elevations (shadow, evidence only).

Interior elevations draw tiled wall zones as a regular fine grey grid (one cell per tile) and carry
figured dimensions with tags: ``900`` over ``SHW`` (a shower width), ``2,100 TILES`` (a tiled height
from the floor), ``400 NICHE`` (a niche height), ``190 TILES`` (a tiled skirting). This module reads:

* **ceiling height** (set-wide): the vertical figured dimension on a section whose top end carries the
  ``FCL`` (finished ceiling level) label and whose bottom end is at an ``FFL`` label. Every such
  dimension in the set must agree, otherwise there is none;
* **niche width** (set-wide): horizontal figured values printed directly over a ``NICHE`` tag, usually on
  an enlarged plan. Every one in the set must agree, otherwise there is none;
* **tiled zone**: a connected regular tile grid on a sheet with a single ``1:N`` scale. Its height is the
  ceiling height when the drawn height matches it within 2 %, otherwise the one ``TILES``-tagged vertical
  value beside the zone that matches the drawn height within 2 %. A grid matching neither (a floor grid
  on a plan, a splashback without a figured height) is not a wall tile zone and is skipped. Its width is
  the one ``SHW``-tagged value under the zone when there is one (a shower zone drawn with its screen or
  bench return), otherwise the one value under the zone matching the drawn width within 2 %;
* **niche**: deducted when a ``NICHE`` label sits inside the zone; height from the ``NICHE``-tagged
  vertical value beside the zone, width from the set-wide niche width;
* **window**: deducted when a window is drawn wholly inside the zone. Its size is the set's window tag
  (``600 - 1,210 asw``: height - width, then a type code listed in a window legend) that the drawn window
  frame matches within 5 % on both axes; the deduction uses the tagged (figured) size. A window that
  matches no tag, or several sizes, or crosses the zone edge makes the zone abstain;
* **tile band without a grid** (skirting): a vertical ``TILES``-tagged dimension whose lower end sits on a
  floor line, times the horizontal dimension under that floor line that spans it and starts or ends next
  to the tagged dimension.

Anything not unique abstains. No room names, coordinates, pages or expected values; evidence only.
"""
from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal
import math
import re
from statistics import median
from typing import Any, Iterable, Mapping, Optional, Sequence

from shapely.geometry import box
from shapely.ops import unary_union

from pb_source_wall_bounded_room_dimension_shadow import MM_TO_PT_AT_FULL_SIZE, sheet_scale

STATUS_RESOLVED = "RESOLVED"
STATUS_ABSTAINED = "ABSTAINED"

KIND_SHOWER = "shower_zone"
KIND_WALL = "tiled_wall_zone"
KIND_BAND = "tile_band"

OPENING_POLICY = "niches_and_windows_deducted"

_TOL = 0.02
_FIGURE = re.compile(r"\d{1,2},\d{3}|\d{2,4}")
_LABEL_GAP_PT = 6.0
_LEVEL_SNAP_PT = 8.0
_SIDE_REACH_PT = 90.0
_BELOW_REACH_PT = 60.0
_TAG_GAP_PT = 10.0
_GRID_PAD_PT = 0.3

Rect = tuple[float, float, float, float]


@dataclass(frozen=True)
class WallTileZone:
    status: str
    reason: str
    kind: str
    zone_pdf_pts: Rect
    title: str = ""
    width_mm: Optional[float] = None
    height_mm: Optional[float] = None
    deduction_mm: tuple[tuple[float, float], ...] = ()
    area_m2: Optional[Decimal] = None
    opening_policy: str = OPENING_POLICY
    # Source identity: the printed figures this row read (PDF points on its sheet), besides ``zone_pdf_pts``.
    figure_bboxes: tuple[Rect, ...] = ()


@dataclass(frozen=True)
class _Text:
    text: str
    bbox: Rect
    vertical: bool

    @property
    def centre(self) -> tuple[float, float]:
        return ((self.bbox[0] + self.bbox[2]) / 2, (self.bbox[1] + self.bbox[3]) / 2)

    @property
    def value(self) -> Optional[float]:
        parts = self.text.split()
        return float(parts[0].replace(",", "")) if parts and _FIGURE.fullmatch(parts[0]) else None


def _lines(words: Iterable[Sequence[Any]]) -> list[_Text]:
    groups: dict[tuple[int, int], list[Sequence[Any]]] = {}
    for w in words:
        groups.setdefault((int(w[5]), int(w[6])), []).append(w)
    out = []
    for ws in groups.values():
        longest = max(ws, key=lambda w: (len(str(w[4])), float(w[0]), float(w[1])))
        vertical = (float(longest[3]) - float(longest[1])) > (float(longest[2]) - float(longest[0]))
        ordered = sorted(ws, key=lambda w: (int(w[7]) if len(w) > 7 else 0, float(w[0]), float(w[1])))
        bbox = (min(float(w[0]) for w in ws), min(float(w[1]) for w in ws),
                max(float(w[2]) for w in ws), max(float(w[3]) for w in ws))
        out.append(_Text(" ".join(str(w[4]) for w in ordered), bbox, vertical))
    return sorted(out, key=lambda t: (t.bbox, t.text))


def _tag(lines: Sequence[_Text], value: _Text) -> str:
    """The tag of a figured value: its own second word, or a single word directly under it (horizontal
    text) or directly beside it (vertical text)."""
    parts = value.text.upper().split()
    if len(parts) >= 2:
        return parts[1]
    vx0, _vy0, vx1, vy1 = value.bbox
    for t in lines:
        if t is value or t.vertical != value.vertical or len(t.text.split()) != 1 or t.value is not None:
            continue
        if value.vertical:
            if -2.0 <= t.bbox[0] - vx1 <= _TAG_GAP_PT and abs(t.centre[1] - value.centre[1]) <= 4.0:
                return t.text.upper()
        elif -2.0 <= t.bbox[1] - vy1 <= _LABEL_GAP_PT and min(t.bbox[2], vx1) - max(t.bbox[0], vx0) > 0:
            return t.text.upper()
    return ""


# --------------------------------------------------------------------------- set-wide values

def ceiling_height_from_sections(pages: Iterable[tuple[Sequence[Sequence[Any]], Iterable[Any]]]) -> Optional[float]:
    """The set's single FFL-to-FCL height. ``pages`` yields (native words, dimension observations)."""
    values = set()
    for words, observations in pages:
        labels = [w for w in words if str(w[4]).upper() in ("FCL", "FFL")]
        if not labels:
            continue
        for obs in observations:
            ends = getattr(obs, "endpoints", None)
            value = getattr(obs, "value", None)
            if getattr(obs, "orientation", "") != "vertical" or not ends:
                continue
            if not isinstance(value, (int, float)) or not math.isfinite(value) or value <= 0:
                continue
            line_x = float(ends[0][0])
            top, bottom = sorted((float(ends[0][1]), float(ends[1][1])))

            def labelled(name: str, y: float, low: float, high: float) -> bool:
                return any(
                    str(w[4]).upper() == name and low <= float(w[0]) - line_x <= high
                    and abs((float(w[1]) + float(w[3])) / 2 - y) <= _LEVEL_SNAP_PT
                    for w in labels
                )

            # The FCL label is printed against this dimension line; FFL may sit further out on a shared datum.
            if labelled("FCL", top, 0.0, _LABEL_GAP_PT) and labelled("FFL", bottom, -40.0, 40.0):
                values.add(float(value))
    return next(iter(values)) if len(values) == 1 else None


_SIZE = r"(\d{1,2},\d{3}|\d{3,4})"
_WINDOW_TAG = re.compile(_SIZE + r"\s*-\s*" + _SIZE + r"\s+([A-Za-z]{2,5})\b")
_LEGEND_CODE = re.compile(r"^\s*([A-Za-z]{2,5})\s+-\s+\S", re.M)
_WINDOW_MATCH_TOL = 0.05


def window_sizes_from_set(pages_text_blocks: Iterable[Iterable[str]]) -> frozenset[tuple[float, float]]:
    """(height, width) of every window tag in the set whose type code a window legend lists."""
    blocks = [str(b) for page in pages_text_blocks for b in page]
    codes = {m.group(1).upper() for b in blocks if "WINDOW" in b.upper() and "LEGEND" in b.upper()
             for m in _LEGEND_CODE.finditer(b)}
    sizes = set()
    for b in blocks:
        for m in _WINDOW_TAG.finditer(b):
            if m.group(3).upper() in codes:
                sizes.add((float(m.group(1).replace(",", "")), float(m.group(2).replace(",", ""))))
    return frozenset(sizes)


def niche_width_from_set(pages_words: Iterable[Sequence[Sequence[Any]]]) -> Optional[float]:
    """The set's single niche width: horizontal values printed over a NICHE tag, on any sheet."""
    values = set()
    for words in pages_words:
        lines = _lines(words)
        values |= {t.value for t in lines if not t.vertical and t.value is not None and _tag(lines, t) == "NICHE"}
    return next(iter(values)) if len(values) == 1 else None


# --------------------------------------------------------------------------- tile grids

def _grid_zones(drawings: Sequence[Mapping[str, Any]]) -> list[Rect]:
    """Connected regular grids of thin grey unfilled orthogonal lines."""
    segments = []
    for row in drawings:
        if not isinstance(row, Mapping) or row.get("fill") is not None:
            continue
        colour = row.get("color")
        if not colour or len(colour) < 3 or not (0.5 < min(colour[:3]) and max(colour[:3]) < 0.95):
            continue
        for item in row.get("items", ()):
            if item and item[0] == "l":
                a, b = item[1], item[2]
                ax, ay, bx, by = float(a.x), float(a.y), float(b.x), float(b.y)
                if abs(ax - bx) < 0.2 or abs(ay - by) < 0.2:
                    segments.append((min(ax, bx), min(ay, by), max(ax, bx), max(ay, by)))
    if not segments:
        return []
    merged = unary_union([box(x0 - _GRID_PAD_PT, y0 - _GRID_PAD_PT, x1 + _GRID_PAD_PT, y1 + _GRID_PAD_PT)
                          for x0, y0, x1, y1 in segments])
    zones = []
    for part in getattr(merged, "geoms", [merged]):
        x0, y0, x1, y1 = part.bounds
        inside = [s for s in segments if s[0] >= x0 and s[2] <= x1 and s[1] >= y0 and s[3] <= y1]
        xs = sorted({round(s[0], 1) for s in inside if s[2] - s[0] < 0.2})
        ys = sorted({round(s[1], 1) for s in inside if s[3] - s[1] < 0.2})
        if _regular(xs) and _regular(ys):
            zones.append((x0 + _GRID_PAD_PT, y0 + _GRID_PAD_PT, x1 - _GRID_PAD_PT, y1 - _GRID_PAD_PT))
    return sorted(zones, key=lambda r: (r[1], r[0]))


def _regular(positions: Sequence[float]) -> bool:
    gaps = [b - a for a, b in zip(positions, positions[1:]) if b - a > 0.5]
    if len(gaps) < 2:
        return False
    typical = median(gaps)
    return sum(1 for g in gaps if abs(g - typical) <= 0.05 * typical) >= 2


def _nearest(zones: Sequence[Rect], zone: Rect, text: _Text, *, side: bool) -> bool:
    """Whether ``text`` sits beside (``side``) or under ``zone`` and nearer to it than to any other zone."""
    def distance(z: Rect) -> float:
        cx, cy = text.centre
        if side:
            if not (z[1] - 5 <= cy <= z[3] + 5) or z[0] <= cx <= z[2]:
                return math.inf
            gap = z[0] - cx if cx < z[0] else cx - z[2]
            return gap if gap <= _SIDE_REACH_PT else math.inf
        if not (z[0] - 2 <= cx <= z[2] + 2):
            return math.inf
        gap = cy - z[3]
        return gap if 0 < gap <= _BELOW_REACH_PT else math.inf

    mine = distance(zone)
    return math.isfinite(mine) and all(distance(other) > mine for other in zones if other != zone)


def _view_titles(lines: Sequence[_Text]) -> list[_Text]:
    """View titles: horizontal non-figure text set clearly larger than the sheet's ordinary text."""
    horizontal = [t for t in lines if not t.vertical]
    if not horizontal:
        return []
    typical = median(t.bbox[3] - t.bbox[1] for t in horizontal)
    return [t for t in horizontal if t.value is None and (t.bbox[3] - t.bbox[1]) >= 1.5 * typical]


def _title(titles: Sequence[_Text], zone: Rect) -> str:
    """The view a zone belongs to: on the nearest title row under the zone, the last title starting left of the
    zone's right edge (view titles sit under their view, aligned to its left)."""
    x0, _y0, x1, y1 = zone
    below = [t for t in titles if 0 < t.bbox[1] - y1 <= 140.0 and t.bbox[0] <= x1]
    if not below:
        return ""
    row_top = min(t.bbox[1] for t in below)
    row = [t for t in below if t.bbox[1] - row_top <= 3.0]
    return max(row, key=lambda t: (t.bbox[0], t.text)).text


def _area(width: float, height: float, deductions: Sequence[tuple[float, float]]) -> Decimal:
    gross = Decimal(str(width)) * Decimal(str(height))
    less = sum((Decimal(str(w)) * Decimal(str(h)) for w, h in deductions), Decimal(0))
    return ((gross - less) / Decimal(1_000_000)).normalize()


def _within(a: float, b: float) -> bool:
    return abs(a - b) <= _TOL * max(a, b)


def _drawn_rects(drawings) -> list[Rect]:
    out = []
    for row in drawings:
        rect = row.get("rect") if isinstance(row, Mapping) else None
        if rect is None:
            continue
        r = (float(rect.x0), float(rect.y0), float(rect.x1), float(rect.y1)) if hasattr(rect, "x0") else tuple(map(float, rect))
        if r[2] - r[0] >= 8.0 and r[3] - r[1] >= 8.0:
            out.append(r)
    return out


def _window_deductions(rects, zone: Rect, scale: int, window_sizes, lines) -> Optional[tuple[tuple[float, float], ...]]:
    """Tagged sizes (width, height) of windows drawn inside ``zone``; ``None`` when a window cannot be sized."""
    if not window_sizes:
        return ()
    pt_to_mm = scale / MM_TO_PT_AT_FULL_SIZE

    def sizes_for(r: Rect) -> set[tuple[float, float]]:
        w, h = (r[2] - r[0]) * pt_to_mm, (r[3] - r[1]) * pt_to_mm
        return {(sw, sh) for sh, sw in window_sizes
                if abs(w - sw) <= _WINDOW_MATCH_TOL * sw and abs(h - sh) <= _WINDOW_MATCH_TOL * sh}

    matched = [(r, sizes_for(r)) for r in rects]
    matched = [(r, s) for r, s in matched if s]
    # Nested outlines of one window (trim, frame, sash) form one window.
    windows: list[tuple[Rect, set]] = []
    for r, s in sorted(matched, key=lambda m: -((m[0][2] - m[0][0]) * (m[0][3] - m[0][1]))):
        host = next((w for w in windows if w[0][0] - 1 <= r[0] and r[2] <= w[0][2] + 1
                     and w[0][1] - 1 <= r[1] and r[3] <= w[0][3] + 1), None)
        if host is None:
            windows.append((r, set(s)))
        else:
            host[1].update(s)
    out = []
    for r, sizes in windows:
        overlaps = min(r[2], zone[2]) - max(r[0], zone[0]) > 0 and min(r[3], zone[3]) - max(r[1], zone[1]) > 0
        if not overlaps:
            continue
        inside = zone[0] - 0.5 <= r[0] and r[2] <= zone[2] + 0.5 and zone[1] - 0.5 <= r[1] and r[3] <= zone[3] + 0.5
        labelled_niche = any(t.text.upper() == "NICHE" and r[0] < t.centre[0] < r[2] and r[1] < t.centre[1] < r[3]
                             for t in lines)
        if labelled_niche:
            continue
        if not inside or len(sizes) != 1:
            return None
        out.append(next(iter(sizes)))
    return tuple(sorted(out))


def _grid_zone_rows(lines, zones, scale, ceiling_height_mm, niche_width_mm, drawings=(), window_sizes=frozenset()) -> list[WallTileZone]:
    rects = _drawn_rects(drawings)
    pt_to_mm = scale / MM_TO_PT_AT_FULL_SIZE
    titles = _view_titles(lines)
    out = []
    for zone in zones:
        drawn_w = (zone[2] - zone[0]) * pt_to_mm
        drawn_h = (zone[3] - zone[1]) * pt_to_mm
        side = [t for t in lines if t.vertical and t.value is not None and _nearest(zones, zone, t, side=True)]
        below = [t for t in lines if not t.vertical and t.value is not None and _nearest(zones, zone, t, side=False)]
        title = _title(titles, zone)
        used: list[_Text] = []
        if ceiling_height_mm is not None and _within(drawn_h, ceiling_height_mm):
            height = ceiling_height_mm
        else:
            fitting = [t for t in side if _tag(lines, t) == "TILES" and _within(drawn_h, t.value)]
            fits = {t.value for t in fitting}
            if len(fits) != 1:
                continue  # not a wall tile zone with a figured height
            height = next(iter(fits))
            used += fitting
        shower_texts = [t for t in below if _tag(lines, t) == "SHW"]
        shower = {t.value for t in shower_texts}
        if len(shower) > 1:
            out.append(WallTileZone(STATUS_ABSTAINED, "several_shower_widths", KIND_SHOWER, zone, title))
            continue
        if shower:
            kind, width = KIND_SHOWER, next(iter(shower))
            used += shower_texts
        else:
            fitting = [t for t in below if _within(drawn_w, t.value)]
            fits = {t.value for t in fitting}
            if len(fits) != 1:
                out.append(WallTileZone(STATUS_ABSTAINED, "zone_width_not_figured_uniquely", KIND_WALL, zone, title,
                                        None, height))
                continue
            kind, width = KIND_WALL, next(iter(fits))
            used += fitting
        deductions: tuple[tuple[float, float], ...] = ()
        niche_inside = any(
            t.text.upper() == "NICHE" and not t.vertical
            and zone[0] < t.centre[0] < zone[2] and zone[1] < t.centre[1] < zone[3]
            for t in lines
        )
        if niche_inside:
            niche_texts = [t for t in side if _tag(lines, t) == "NICHE"]
            heights = {t.value for t in niche_texts}
            if len(heights) != 1 or niche_width_mm is None:
                out.append(WallTileZone(STATUS_ABSTAINED, "niche_dimensions_not_unique", kind, zone, title,
                                        width, height))
                continue
            deductions = ((niche_width_mm, next(iter(heights))),)
            used += niche_texts
        windows = _window_deductions(rects, zone, scale, window_sizes, lines)
        if windows is None:
            out.append(WallTileZone(STATUS_ABSTAINED, "window_in_zone_not_sized_uniquely", kind, zone, title,
                                    width, height))
            continue
        deductions += windows
        reason = "shower_width_times_tile_height" if kind == KIND_SHOWER else "zone_width_times_tile_height"
        out.append(WallTileZone(STATUS_RESOLVED, reason, kind, zone, title, width, height, deductions,
                                _area(width, height, deductions), figure_bboxes=_bboxes(used)))
    return out


# --------------------------------------------------------------------------- bands without a grid

def _floor_strokes(drawings) -> list[tuple[float, float, float]]:
    """Heavy dark horizontal stroked lines (x0, x1, y)."""
    out = []
    for row in drawings:
        if not isinstance(row, Mapping) or row.get("fill") is not None or (row.get("width") or 0) < 0.5:
            continue
        colour = row.get("color")
        if not colour or len(colour) < 3 or max(colour[:3]) > 0.3:
            continue
        for item in row.get("items", ()):
            if item and item[0] == "l":
                a, b = item[1], item[2]
                if abs(float(a.y) - float(b.y)) < 0.2 and abs(float(a.x) - float(b.x)) > 20:
                    out.append((min(float(a.x), float(b.x)), max(float(a.x), float(b.x)), float(a.y)))
    return out


def _bboxes(texts) -> tuple[Rect, ...]:
    return tuple(sorted({tuple(round(float(v), 2) for v in t.bbox) for t in texts}))


def _band_rows(lines, drawings, observations, zones) -> list[WallTileZone]:
    titles = _view_titles(lines)
    strokes = _floor_strokes(drawings)
    horizontal = [o for o in observations
                  if getattr(o, "orientation", "") == "horizontal" and getattr(o, "endpoints", None)]
    out = []
    for obs in observations:
        ends = getattr(obs, "endpoints", None)
        if getattr(obs, "orientation", "") != "vertical" or not ends:
            continue
        text = next((t for t in lines if t.vertical and t.value == obs.value
                     and all(abs(a - b) <= 1.0 for a, b in zip(t.bbox, obs.bbox))), None)
        if text is None or _tag(lines, text) != "TILES":
            continue
        line_x = float(ends[0][0])
        floor_y = max(float(ends[0][1]), float(ends[1][1]))
        if any(z[1] - 5 <= floor_y <= z[3] + 5 and z[0] - _SIDE_REACH_PT <= line_x <= z[2] + _SIDE_REACH_PT
               for z in zones):
            continue  # a gridded zone's own height
        if not any(abs(y - floor_y) <= 1.5 and min(abs(x0 - line_x), abs(x1 - line_x)) <= 30.0
                   for x0, x1, y in strokes):
            continue  # the band does not start at a floor line
        spans: dict[float, list[Any]] = {}
        for h in horizontal:
            (hx0, hy), (hx1, _hy) = sorted((tuple(map(float, h.endpoints[0])), tuple(map(float, h.endpoints[1]))))
            if not (0 < hy - floor_y <= _BELOW_REACH_PT) or hx0 <= line_x <= hx1:
                continue
            if min(abs(hx0 - line_x), abs(hx1 - line_x)) > 30.0:
                continue
            if any(abs(y - floor_y) <= 1.5 and x0 <= hx0 + 2 and x1 >= hx1 - 2 for x0, x1, y in strokes):
                spans.setdefault(float(h.value), []).append((hx0, hx1, h))
        bbox = tuple(map(float, obs.bbox))
        if len(spans) != 1:
            if spans:
                out.append(WallTileZone(STATUS_ABSTAINED, "band_length_not_unique", KIND_BAND, bbox, "", None,
                                        float(obs.value)))
            continue
        width, ((hx0, hx1, h), *_rest) = next(iter(spans.items()))
        top = min(float(ends[0][1]), float(ends[1][1]))
        zone = (hx0, top, hx1, floor_y)
        out.append(WallTileZone(STATUS_RESOLVED, "floor_length_times_tile_band", KIND_BAND, zone, _title(titles, zone),
                                width, float(obs.value), (), _area(width, float(obs.value), ()),
                                figure_bboxes=_bboxes([text, *(_Text("", tuple(map(float, h.bbox)), False),)])))
    return out


def resolve_elevation_wall_tiles(
    words: Sequence[Sequence[Any]],
    drawings: Sequence[Mapping[str, Any]],
    *,
    ceiling_height_mm: Optional[float],
    niche_width_mm: Optional[float] = None,
    dimension_observations: Sequence[Any] = (),
    window_sizes_mm: frozenset[tuple[float, float]] = frozenset(),
) -> tuple[WallTileZone, ...]:
    scale = sheet_scale(words)
    if scale is None:
        return ()
    lines = _lines(words)
    zones = _grid_zones(drawings)
    out = _grid_zone_rows(lines, zones, scale, ceiling_height_mm, niche_width_mm, drawings, window_sizes_mm)
    out += _band_rows(lines, drawings, dimension_observations, zones)
    return tuple(sorted(out, key=lambda z: (z.zone_pdf_pts[1], z.zone_pdf_pts[0], z.kind)))


def resolve_document_elevation_tile_zones(document, page_indices):
    """Read selected elevation pages using original set-wide figured witnesses.

    No supplied expected areas or fallback dimensions. Page indices select
    the consumer's existing source scope, not a measurement rule.
    """
    from pb_figured_dimension_evidence import extract_dimension_evidence_bundle
    indices = tuple(sorted(set(page_indices)))
    if any(type(i) is not int or not 0 <= i < len(document) for i in indices):
        raise ValueError("invalid elevation page scope")
    words = [page.get_text("words") for page in document]
    niche = niche_width_from_set(words)
    windows = window_sizes_from_set([[b[4] for b in page.get_text("blocks")] for page in document])
    observations = {}
    def dimensions(i):
        if i not in observations:
            observations[i] = extract_dimension_evidence_bundle(document[i], page_num=i + 1).observations
        return observations[i]
    height = ceiling_height_from_sections((w, dimensions(i)) for i, w in enumerate(words)
        if {"FCL", "FFL"} <= {str(row[4]).upper() for row in w})
    return {i: resolve_elevation_wall_tiles(words[i], document[i].get_drawings(),
        ceiling_height_mm=height, niche_width_mm=niche, window_sizes_mm=windows,
        dimension_observations=dimensions(i)) for i in indices}


def select_unique_elevation_tile_zone(zones, *, title, width_mm, height_mm, kind=None):
    """Bind a registered view/figure identity to one resolved native zone.

    Ambiguous matches, missing figures and nonpositive/invalid areas refuse;
    an expected area never participates in selection.
    """
    normalize = lambda value: " ".join(str(value).casefold().split())
    matches = [z for z in zones if normalize(z.title) == normalize(title)
               and z.width_mm == width_mm and z.height_mm == height_mm
               and (kind is None or z.kind == kind)]
    if len(matches) != 1:
        return None
    z = matches[0]
    if (z.status != STATUS_RESOLVED or not z.figure_bboxes or z.area_m2 is None
            or not z.area_m2.is_finite() or z.area_m2 <= 0
            or z.opening_policy != OPENING_POLICY
            or z.area_m2 != _area(z.width_mm, z.height_mm, z.deduction_mm)):
        return None
    return z
