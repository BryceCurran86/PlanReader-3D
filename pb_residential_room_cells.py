"""CL21/CL22/CL25: rooms closed by the drawn wall faces and the openings in them.

The room tracer works on a picture of the walls, and one gap it cannot see joins a whole house into one space. Here the wall
faces, at the line weight the sheet draws its walls in, are closed across every opening read. Each space they enclose is a
room. This is used only to part a traced space that holds several printed room names, to add a named room nothing traced, and
to name spaces from the PDF's own text. A space already traced on its own keeps its traced shape.
"""
from __future__ import annotations

import math
import re
from typing import Any, Mapping, Sequence

from pb_page_lettering import page_lettering
from pb_residential_stair_wells import FEWEST_TREADS_TO_A_STOREY, stair_shape

_NOT_A_ROOM_RE = re.compile(r"^(?:TO|FROM|REFER|SEE)\b|^\d+\s*BED(?:ROOM)?\s+(?:UNIT|APARTMENT|DWELLING|HOUSE|HOME|TYPE)|^\d+\s*B(?:ED)?\s*\+|^GARAGE\s+DOORS?$", re.IGNORECASE)      # "2B+TV/BED" is a kind of flat
MIN_ROOM_WIDTH_MM = 800.0
MIN_ROOM_M2 = 0.8
CUPBOARD_RE = re.compile(r"^(?:W?ROBES?|LINEN|LIN|CUPBOARD|CPD|STORE|PANTRY|BROOM|BR)\b", re.IGNORECASE)
MIN_CUPBOARD_WIDTH_MM = 350.0
MIN_CUPBOARD_M2 = 0.3
INSIDE = 0.85
MOSTLY = 0.70
COVERED = 0.70
WALL_STRIP_MM = 200.0
SOLID_TOUCH_MM = 45.0
ANGLED_GRID_PT = 0.05
MIN_OUTDOOR_M2 = 2.0
SAME_SPACE = 0.9
WHOLE_ROOM_READ = 0.5
BITE_MM = 650.0
DRAWN_ON_FLOOR = 0.6
MIN_LIVING_SPACE_M2 = 4.5      # a king size mattress is 3.7 m2, and no bedroom or living room is near that small
_LIVED_IN_RE = re.compile(r"\b(?:BED\s?(?:ROOM)?|MASTER|LIVING|LOUNGE|DINING|FAMILY|RUMPUS|MEALS|SITTING)\b(?!.*\b(?:ROBE|ENS|BATH|W\.?I\.?R)\b)", re.IGNORECASE)
SKIN_MM = 150.0
MAX_ROOM_M2 = 150.0
MAX_GARAGE_M2 = 400.0                  # a garage for boats and trucks, with a garage door in its own wall
_GARAGE_NAME_RE = re.compile(r"^(?:GARAGES?|WORKSHOP)\b(?!\s+(?:ENTRY|DOORS?|OVER|BELOW))", re.IGNORECASE)


NOTE_ABOUT_A_ROOM_RE = re.compile(r"\b(?:WALLS?|TO|ABOVE|HIGH|FOR|CEILINGS?|SPECIFICATIONS?|SCHEDULES?|DETAILS?|LEGEND|NOTES?)\b", re.IGNORECASE)      # "BATH WALL TILES TO 1200 HIGH" and "STAIR SPECIFICATION" name no room


def _with_room_below(lines, named_already=None) -> list[tuple[str, float, float, float]]:
    """The printed lines, with "ROOM" centred right under one word read as that word's own: "COMMS" over "ROOM" is the comms room.
    A word ``named_already`` finds is a room's name by itself ("LIVING"), and stays as it is printed."""
    out = list(lines)
    for room in [t for t in lines if t[0].upper().strip(" .,") == "ROOM"]:
        above = [t for t in out if t[0].upper().strip(" .,") != "ROOM" and abs(t[1] - room[1]) <= room[3] and 0.0 < room[2] - t[2] <= 1.8 * room[3]]
        if len(above) == 1 and len(above[0][0]) <= 20 and not (named_already and named_already.search(above[0][0])):
            word = above[0]
            out[out.index(word)] = (f"{word[0]} {room[0]}", word[1], (word[2] + room[2]) / 2.0, word[3])
            out.remove(room)
    return out


FEWEST_PRINTED_WORDS = 20


def lettering_is_drawn(words: Sequence[Sequence[Any]], box: Sequence[float]) -> bool:
    """Whether a plan's lettering is drawn as shapes, so only a picture of it can be read: hardly any real text stands on the
    plan itself. A title block can still carry plenty of its own."""
    on_plan = [w for w in words if box[0] <= (w[0] + w[2]) / 2.0 <= box[2] and box[1] <= (w[1] + w[3]) / 2.0 <= box[3]]
    return len(on_plan) < FEWEST_PRINTED_WORDS


_SHORT_FOR = ((re.compile(r"\bW/C\b"), "WC"), (re.compile(r"\bBATHRM\b"), "BATHROOM"), (re.compile(r"\bBEDRM\b"), "BEDROOM"), (re.compile(r"\bBALC\b\.?"), "BALCONY"),
              (re.compile(r"\bTOI\b\.?"), "TOILET"), (re.compile(r"\bLAUND?\b\.?"), "LAUNDRY"), (re.compile(r"\bLOUNG\b"), "LOUNGE"), (re.compile(r"^FLEXIBLE$"), "FLEXIBLE ROOM"),
              (re.compile(r"\bP['\u2019\u00b4]?W?DR\b['\u2019\u00b4]?|\bPWDR?\b"), "POWDER"), (re.compile(r"\bP['\u2019\u00b4]?TRY\b"), "PANTRY"),
              (re.compile(r"\bWET\s+RM\b\.?"), "WET ROOM"), (re.compile(r"\bSCUL\b\.?"), "SCULLERY"), (re.compile(r"\bW\.\s?C\b\.?"), "WC"))


def spelled_out(name: str) -> str:
    """The room name in full where the plan prints it short, so every trade sorts the room the same way."""
    for short, full in _SHORT_FOR:
        name = short.sub(full, name)
    return re.sub(r"^\d{1,2}(?:\.\d)?\s?M\s+(?=[A-Z])", "", name)          # "4M LIVING" says how wide the living room is


_GOES_ON_RE = re.compile(r"^(?:DRAINAGE|OVERFLOW|DIMENSIONS?|JOINERY|LAYOUTS?|BALUSTRADES?|SHELVING|NOTES?)\b", re.IGNORECASE)
_LEADS_TO_RE = re.compile(r"\b(?:TO|OF|FOR|THE|AND|WITH|REFER)$|\bNOTES?\s*:$", re.IGNORECASE)
LINE_APART, LETTERS_ALIKE = 1.8, 0.2


def names_inside_a_note(words: Sequence[Sequence[Any]], pattern) -> list[tuple[float, float]]:
    """Where a room's name is one line of a longer note: "BALCONY" over "DRAINAGE", or "KITCHEN" under "REFER TO"."""
    lines: dict[tuple, list] = {}
    for w in words or ():
        if len(w) >= 8 and w[7] is not None:
            lines.setdefault((w[5], w[6]), []).append(w)
    rows = [(" ".join(str(w[4]) for w in ws).strip(), min(w[0] for w in ws), min(w[1] for w in ws), max(w[2] for w in ws), max(w[3] for w in ws))
            for ws in lines.values()]
    level = [r for r in rows if r[3] - r[1] > 0.8 * (r[4] - r[2])]
    leads, goes_on = [r for r in level if _LEADS_TO_RE.search(r[0])], [r for r in level if _GOES_ON_RE.match(r[0])]
    out = []
    for name in (r for r in level if (leads or goes_on) and len(r[0]) <= 30 and pattern.search(r[0]) and "VOID" not in r[0].upper()):
        high = name[4] - name[2]

        def under(a, b) -> bool:
            return (0.0 < b[2] - a[2] <= LINE_APART * high and all(abs((r[4] - r[2]) - high) <= LETTERS_ALIKE * high for r in (a, b))
                    and (abs(a[1] - b[1]) <= high or abs((a[1] + a[3]) - (b[1] + b[3])) <= 2 * high))

        if any(under(name, r) for r in goes_on) or any(under(r, name) for r in leads):
            out.append(((name[1] + name[3]) / 2.0, (name[2] + name[4]) / 2.0))
    return out


def printed_room_names(words: Sequence[Sequence[Any]], pattern) -> list[tuple[str, float, float]]:
    """Room names as printed, a number kept with its word: "BED 01"."""
    out = []
    in_notes = names_inside_a_note(words, pattern)
    for text, x, y, _height in _with_room_below(_lines(words), pattern):
        if any(abs(x - a) < 1.0 and abs(y - b) < 1.0 for a, b in in_notes):
            continue
        if text.upper() == "PRIVATE":                  # "PRIVATE / OPEN / SPACE", a word to a line on apartment plans
            out.append(("PRIVATE OPEN SPACE", x, y))
            continue
        if len(text) > 30 or not pattern.search(text) or any(c in text for c in ":=") or _NOT_A_ROOM_RE.match(text) \
                or NOTE_ABOUT_A_ROOM_RE.search(text):
            continue
        out.append((spelled_out(text.upper().strip(" ,./")), x, y))
    return out


_SIZE_ALONE_RE = re.compile(r"^(?:\d{1,2}[, ]?)?\d{3}$")
CAPTION_IN_LINE_PT, CAPTION_BESIDE_PT = 2.0, 14.0


def names_beside_a_size(names, words: Sequence[Sequence[Any]]) -> list[tuple[str, float, float]]:
    """The names printed right against a bare size, as they are along a dimension line."""
    sizes = [(x, y) for text, x, y, _height in _lines(words) if _SIZE_ALONE_RE.match(text)]
    return [n for n in names if any(min(abs(a - n[1]), abs(b - n[2])) <= CAPTION_IN_LINE_PT
                                    and max(abs(a - n[1]), abs(b - n[2])) <= CAPTION_BESIDE_PT for a, b in sizes)]


def names_on_dimension_lines(names: Sequence[tuple[str, float, float]], words: Sequence[Sequence[Any]]) -> list[tuple[str, float, float]]:
    """Room names printed beside a size on a dimension line ("STORE 720") that the plan also prints in the room itself.

    They say what the size measures. They stand wherever the dimension line does, so they are no sign of a room there."""
    captions = names_beside_a_size(names, words)
    in_rooms = {n[0] for n in names if n not in captions}
    return [n for n in captions if n[0] in in_rooms]


def without_rooms_figured_twice(regions, names: Sequence[tuple[str, float, float]], words: Sequence[Sequence[Any]]) -> list[dict[str, Any]]:
    """A room sized from the dimension lines alone, standing clear of the room of that name the walls enclose, is the same room again.

    A plan that prints the name in as many rooms as there are boxes keeps them all: only a name read off a dimension line is left over.
    """
    from shapely.geometry import Polygon

    captions = names_beside_a_size(names, words)
    in_rooms = [str(n[0]).upper() for n in names if n not in captions]
    shaped = [(r, Polygon(r["polygon_pdf_pts"]).buffer(0), {part.strip().upper() for t in r.get("labels") or () for part in str(t).split("/")})
              for r in regions if len(r.get("polygon_pdf_pts") or ()) >= 3]
    traced = [(s, named) for r, s, named in shaped if not str(r.get("region_id") or "").startswith("outlined-figured-") and r.get("role") == "named_region"]
    gone = set()
    for r, shape, named in shaped:
        if not str(r.get("region_id") or "").startswith("outlined-figured-") or not named:
            continue
        same = [s for s, other in traced if named & other]
        if same and all(s.intersection(shape).area <= 0.1 * shape.area for s in same) and all(in_rooms.count(n) <= len(same) for n in named):
            gone.add(r["region_id"])
    return [r for r in regions if r.get("region_id") not in gone]


def without_dimension_line_rooms(regions, captions, names, outer_wall, beside_sizes=()) -> list[dict[str, Any]]:
    """Spaces outside the traced outer wall that only a dimension line names are the dimension line's own boxes, not rooms.

    ``beside_sizes``: names with a size against them. Outside the wall one is a caption when the room it names was read inside."""
    from shapely.geometry import Point, Polygon

    from pb_residential_wall_envelope import outline_shape

    outline = outline_shape(outer_wall)
    if outline is None or not (captions or beside_sizes):
        return list(regions)
    shaped = [(r, Polygon(r["polygon_pdf_pts"]).buffer(0)) for r in regions if r.get("role") == "named_region" and len(r.get("polygon_pdf_pts") or ()) >= 3]
    inside = {str(t).upper() for r, s in shaped if s.intersection(outline).area > 0.9 * s.area for t in r.get("labels") or ()}
    captions = [*captions, *(n for n in beside_sizes if n[0].upper() in inside)]
    names = [n for n in names if n not in captions]
    out = []
    for r in regions:
        ring = r.get("polygon_pdf_pts") or ()
        if r.get("role") == "named_region" and len(ring) >= 3:
            shape = Polygon(ring).buffer(0)
            if (shape.difference(outline).area > 0.9 * shape.area and any(shape.contains(Point(x, y)) for _t, x, y in captions)
                    and not any(shape.contains(Point(x, y)) for _t, x, y in names)):
                continue
        out.append(r)
    return out


_NOTE_HEADING_RE = re.compile(r"\bNOTES?\s*:?$", re.IGNORECASE)
MOST_NOTE_BOX_M2 = 12.0


def without_boxes_of_notes(regions, names: Sequence[tuple[str, float, float]], words: Sequence[Sequence[Any]]) -> list[dict[str, Any]]:
    """A framed note ("KITCHEN NOTE:" over its lines) is no room, and neither is a space closed by carrying walls on over a gap
    when the only names in it are those the dimension lines give their sizes."""
    from shapely.geometry import Point, Polygon

    headings = [(x, y) for text, x, y, _height in _lines(words) if _NOTE_HEADING_RE.search(text) and len(text.split()) >= 2]
    captions = names_beside_a_size(names, words)
    out = []
    for r in regions:
        ring = r.get("polygon_pdf_pts") or ()
        if len(ring) >= 3 and (headings or captions):
            shape = Polygon(ring).buffer(0)
            if (float(r.get("area_m2") or 0.0) <= MOST_NOTE_BOX_M2 and any(shape.contains(Point(p)) for p in headings)
                    and sum(shape.contains(Point((float(w[0]) + float(w[2])) / 2.0, (float(w[1]) + float(w[3])) / 2.0)) for w in words) >= 6):
                continue
            if str(r.get("region_id") or "").startswith("gap-closed-region-"):
                inside = [n for n in names if shape.contains(Point(n[1], n[2]))]
                if inside and all(n in captions for n in inside):
                    continue
        out.append(r)
    return out


FINISH_REACH = 3.0


def printed_finishes(words: Sequence[Sequence[Any]], pattern) -> list[tuple[str, float, float, float]]:
    """A finish printed on a line of its own, as it is under a room name: "CARPET", "TILES". Notes that mention one are left out."""
    out = []
    for text, x, y, height in _lines(words):
        m = pattern.search(text)
        if m and len(re.sub(r"\b(?:PLANKS?|BOARDS?|FLOOR(?:ING)?)\b", "", text, flags=re.IGNORECASE).strip()) <= len(m.group(0)) + 2:
            f = m.group(1).upper()
            out.append((" ".join(f.split()) if f not in ("TILE", "TILED") else "TILES", x, y, height))
    return out


def _spaced_letters_joined(ws: Sequence[Sequence[Any]]) -> str:
    """The words of one line as text. Letters printed apart ("G A R A G E") are one word, and a wider gap between them starts the next."""
    texts = [str(w[4]).strip() for w in ws]
    if len(texts) < 2 or not all(len(t) == 1 and t.isalpha() for t in texts):
        return " ".join(texts).strip()
    k = 0 if abs(float(ws[-1][0]) - float(ws[0][0])) >= abs(float(ws[-1][1]) - float(ws[0][1])) else 1
    gaps = [max(float(b[k]) - float(a[k + 2]), float(a[k]) - float(b[k + 2])) for a, b in zip(ws, ws[1:])]
    if min(gaps) < 0:
        return " ".join(texts)
    usual = sorted(gaps)[len(gaps) // 2]
    return texts[0] + "".join((" " if len(gaps) > 2 and g > 2.0 * usual + 0.5 else "") + t for g, t in zip(gaps, texts[1:]))


def _lines(words: Sequence[Sequence[Any]]) -> list[tuple[str, float, float, float]]:
    """Printed lines as (text, centre x, centre y, letter height). A block's lines are parted where its words stand apart."""
    groups: dict[tuple, list] = {}
    for k, w in enumerate(words or ()):
        groups.setdefault((w[5], w[6]) if len(w) >= 8 and w[7] is not None else (k,), []).append(w)
    out = []
    for ws in groups.values():
        box = (min(float(w[0]) for w in ws), min(float(w[1]) for w in ws), max(float(w[2]) for w in ws), max(float(w[3]) for w in ws))
        out.append((_spaced_letters_joined(ws), (box[0] + box[2]) / 2, (box[1] + box[3]) / 2,
                    min(box[2] - box[0], box[3] - box[1])))
    return out


def _between_solid_walls(solid_walls, openings, mm_per_pt: float):
    """What is left inside walls drawn as solid shapes once each opening is filled in. Shapes a hair apart are taken to touch."""
    from shapely.geometry import Polygon, box
    from shapely.ops import unary_union

    if len(solid_walls) < 4:
        return []
    touch = SOLID_TOUCH_MM / mm_per_pt
    boxes = [box(*(float(v) for v in o["bounds_pdf_pts"])) for o in openings or ()
             if o.get("axis") != "angled" and len(o.get("bounds_pdf_pts") or ()) == 4]
    solid = unary_union([g.buffer(touch, join_style=2) for g in (*solid_walls, *boxes)]).buffer(-touch, join_style=2)
    return [Polygon(ring) for g in getattr(solid, "geoms", [solid]) if g.geom_type == "Polygon" for ring in g.interiors]


POST_BETWEEN_GLASS_MM = 250.0


def _posts_between_openings(openings, mm_per_pt: float) -> list[Any]:
    """The two faces of the slim post between openings that stand end to end in one wall: too short to be drawn as wall."""
    from shapely.geometry import LineString

    rows: dict[int, list] = {0: [], 1: []}
    for o in openings or ():
        b = o.get("bounds_pdf_pts")
        if isinstance(b, (list, tuple)) and len(b) == 4 and o.get("axis") in ("horizontal", "vertical"):
            k = 0 if o["axis"] == "horizontal" else 1
            rows[k].append((float(b[k]), float(b[k + 2]), float(b[1 - k]), float(b[3 - k])))
    out = []
    for k, line in rows.items():
        line.sort()
        for i, (_a, end, m, n) in enumerate(line):
            for start, _e, m2, n2 in line[i + 1:]:
                if 0 < (start - end) * mm_per_pt <= POST_BETWEEN_GLASS_MM and abs(m - m2) <= 1.0 and abs(n - n2) <= 1.0:
                    out += [LineString([(end, p), (start, q)] if k == 0 else [(p, end), (q, start)]) for p, q in ((m, m2), (n, n2))]
    return out


def numbers_of_closed_spaces(page, cells, names, key, ocr_engine) -> list[tuple[str, float, float]]:
    """(name, x, y) for closed spaces with no name in them, on a sheet that numbers its rooms: each is read close up for its number."""
    from shapely.geometry import Point

    found = {str(n).upper() for n, _x, _y in names}
    left = {k: n for k, n in key.items() if str(n).upper() not in found}
    empty = [c for c in cells if not any(c.contains(Point(x, y)) for _n, x, y in names)]
    if not left or not empty:
        return []
    read = rooms_named_from_the_key(page, [{"polygon_pdf_pts": [list(p) for p in c.exterior.coords[:-1]]} for c in empty], left, ocr_engine)
    places = [(r["labels"][0], *c.representative_point().coords[0]) for c, r in zip(empty, read) if r.get("labels")]
    named = {n for n, _x, _y in places}
    left, empty = {k: n for k, n in left.items() if n not in named}, [c for c, r in zip(empty, read) if not r.get("labels")]
    if left and empty:                    # a lone 1 or 6 is read surely only with next to nothing else in view
        from pb_residential_outdoor_edges import numbers_in_small_views

        seen = numbers_in_small_views(page, empty, left, ocr_engine)
        places += [s for s in seen if not any(c.contains(Point(s[1], s[2])) and c.contains(Point(o[1], o[2])) for c in empty for o in seen if o is not s)]
    return places


SCREENED_CORNER_M2 = 2.0


def _whole_past_a_screen(spaces, square, names, mm_per_pt: float) -> list[Any]:
    """A line at an angle that only cuts a small nameless corner off a room is a shower screen or a bench, not a wall of the room."""
    from shapely.geometry import Point

    m2, printed = (mm_per_pt / 1000.0) ** 2, [Point(x, y) for _text, x, y in names]
    out = list(spaces)
    for whole in square:
        if not MIN_ROOM_M2 <= whole.area * m2 <= MAX_ROOM_M2:
            continue
        inside = sorted((s for s in out if whole.contains(s.representative_point())), key=lambda s: -s.area)
        cut = inside[1:]
        if cut and inside[0].area >= 0.5 * whole.area and sum(s.area for s in cut) * m2 <= SCREENED_CORNER_M2 \
                and sum(s.area for s in inside) >= 0.98 * whole.area and not any(s.contains(p) for s in cut for p in printed):
            out = [s for s in out if not any(s is q for q in inside)] + [whole]
    return out


def wall_cells(drawings, openings, *, mm_per_pt: float, wall_stroke_pt: float, region_of_interest=None, solid_walls=(), names=()):
    """Spaces closed by wall face lines, or by the edges of walls drawn as solid shapes, and by the openings between them.

    A space narrower than a room counts when ``names`` prints a cupboard's name in it."""
    import shapely
    from shapely.geometry import Point, box
    from shapely.ops import polygonize, unary_union

    from pb_residential_angled_walls import angled_faces
    from pb_residential_wall_envelope import _face_lines, _opening_closures

    lines = _face_lines(drawings, region_of_interest, 0.97 * wall_stroke_pt) + _opening_closures(openings, SOLID_TOUCH_MM / mm_per_pt)
    lines += _posts_between_openings(openings, mm_per_pt)
    angled = angled_faces(drawings, openings, mm_per_pt=mm_per_pt, weight=0.97 * wall_stroke_pt, region_of_interest=region_of_interest)
    square, lines = lines, lines + angled
    # two lines drawn over one another at an angle differ in the last decimals and never quite meet: they are joined on a fine grid
    spaces = list(polygonize(shapely.unary_union(lines, grid_size=ANGLED_GRID_PT) if angled else unary_union(lines))) if len(lines) >= 4 else []
    if angled and spaces:
        spaces = _whole_past_a_screen(spaces, list(polygonize(unary_union(square))) if len(square) >= 4 else [], names, mm_per_pt)
    # a wall drawn filled and outlined gives the same space twice; a space is kept once
    spaces += [c for c in _between_solid_walls(solid_walls, openings, mm_per_pt)
               if not any(c.intersection(s).area >= SAME_SPACE * max(c.area, s.area) for s in spaces)]
    half, m2 = MIN_ROOM_WIDTH_MM / 2.0 / mm_per_pt, (mm_per_pt / 1000.0) ** 2
    cupboards = [Point(x, y) for text, x, y in names if CUPBOARD_RE.match(text)]
    narrow = MIN_CUPBOARD_WIDTH_MM / 2.0 / mm_per_pt
    garages = [Point(x, y) for text, x, y in names if _GARAGE_NAME_RE.match(text)]
    bays = [box(*(float(v) for v in o["bounds_pdf_pts"])) for o in openings or () if o.get("opening_category") == "garage_door" and len(o.get("bounds_pdf_pts") or ()) == 4]
    return [c for c in spaces
            if MIN_ROOM_M2 <= c.area * m2 <= MAX_ROOM_M2 and not c.buffer(-half, join_style=2).is_empty
            or MIN_CUPBOARD_M2 <= c.area * m2 <= MAX_ROOM_M2 and any(c.contains(p) for p in cupboards)
            and not c.buffer(-narrow, join_style=2).is_empty
            or MAX_ROOM_M2 < c.area * m2 <= MAX_GARAGE_M2 and any(c.contains(p) for p in garages) and any(c.distance(b) * mm_per_pt <= SOLID_TOUCH_MM for b in bays)]


def named_rooms_left_inside(outer_wall, regions, names, drawings, openings, *, mm_per_pt: float, wall_stroke_pt: float, finishes=()) -> list[dict[str, Any]]:
    """Rooms inside the traced outer wall that nothing read, where a room name is printed in the space.

    The space is what the outer wall encloses, less every room already read and less the walls themselves. A room open to the next
    one has no wall on that side and is bounded there by the room already read.
    """
    from shapely.geometry import Point, Polygon, box
    from shapely.ops import polygonize, unary_union

    from pb_residential_wall_envelope import OUTDOOR_SPACE_RE, WALL_CELL_MM, _face_lines, _opening_closures, outline_shape

    outline = outline_shape(outer_wall)
    if outline is None:
        return []
    half, m2 = WALL_CELL_MM / 2.0 / mm_per_pt, (mm_per_pt / 1000.0) ** 2
    lines = _face_lines(drawings, None, 0.97 * wall_stroke_pt) + _opening_closures(openings)
    walls = [c for c in polygonize(unary_union(lines)) if c.buffer(-half, join_style=2).is_empty]
    walls += [box(*(float(v) for v in o["bounds_pdf_pts"])) for o in openings or () if len(o.get("bounds_pdf_pts") or ()) == 4 and o.get("axis") != "angled"]
    read = [Polygon(r["polygon_pdf_pts"]).buffer(0) for r in regions or () if len(r.get("polygon_pdf_pts") or ()) >= 3]
    left = outline.difference(unary_union([*read, *walls]))
    wide = MIN_ROOM_WIDTH_MM / 2.0 / mm_per_pt
    left = left.buffer(-wide, join_style=2).buffer(wide, join_style=2)
    out: list[dict[str, Any]] = []
    for c in sorted(getattr(left, "geoms", [left]), key=lambda g: -g.area):
        found = list(dict.fromkeys(text for text, x, y in names if c.contains(Point(x, y)) and not OUTDOOR_SPACE_RE.search(text)))
        if not found or not MIN_ROOM_M2 <= c.area * m2 <= MAX_ROOM_M2:
            continue
        near = list(dict.fromkeys(f for f, x, y, h in finishes if c.contains(Point(x, y))
                                  and any(c.contains(Point(a, b)) and Point(a, b).distance(Point(x, y)) <= FINISH_REACH * h for _t, a, b in names)))
        out.append({"region_id": f"inside-outer-wall-region-{len(out) + 1}", "labels": found, "display_name": " / ".join(found[:4]), "role": "named_region",
                    "area_m2": round(c.area * m2, 3), "polygon_pdf_pts": [[round(x, 3), round(y, 3)] for x, y in c.exterior.coords[:-1]],
                    "interior_hole_rings_pdf_pts": [], "holes_pdf_pts": [], "finish_hints": near,
                    "room_basis": "named_space_left_inside_the_outer_wall"})
    return out


def closed_spaces_nobody_read(cells, outer_wall, regions, openings, names, words, *, mm_per_pt: float) -> list[dict[str, Any]]:
    """Spaces with a wall or an opening on every side and a door into them, inside the outer wall, that no room was read in.

    Their name was not read, or the plan gives none: what they are called is settled afterwards. A space with an outdoor name in it, or a
    lift, duct or void, is not floor and stays out."""
    from shapely.geometry import Point, Polygon, box

    from pb_residential_wall_envelope import OUTDOOR_SPACE_RE, outline_shape

    outer = outline_shape(outer_wall)
    if outer is None:
        return []
    m2 = (mm_per_pt / 1000.0) ** 2
    read = [Polygon(r["polygon_pdf_pts"]).buffer(0) for r in regions or () if len(r.get("polygon_pdf_pts") or ()) >= 3]
    doors = [box(*(float(v) for v in o["bounds_pdf_pts"])) for o in openings or () if len(o.get("bounds_pdf_pts") or ()) == 4
             and o.get("opening_category") in ("door", "hinged_door", "cavity_slider")]
    printed = [(Point((float(w[0]) + float(w[2])) / 2, (float(w[1]) + float(w[3])) / 2), str(w[4])) for w in words or ()]
    out: list[dict[str, Any]] = []
    for c in sorted(cells, key=lambda g: g.area):
        if (c.area * m2 < MIN_UNNAMED_ROOM_M2 or c.interiors or c.intersection(outer).area < 0.95 * c.area
                or c.buffer(-MIN_CLOSED_SPACE_MM / 2.0 / mm_per_pt, join_style=2).is_empty
                or any(c.intersection(r).area > 0.05 * min(c.area, r.area) for r in read if not r.is_empty)
                or not any(d.distance(c) * mm_per_pt <= 150.0 for d in doors)
                or any(c.contains(p) and (NOT_FLOOR_RE.search(t) or OUTDOOR_SPACE_RE.search(t)) for p, t in printed)
                or any(c.contains(Point(x, y)) for _n, x, y in names)):
            continue
        read.append(c)
        out.append({"region_id": f"closed-space-region-{len(out) + 1}", "labels": [], "display_name": "Unlabelled region — review",
                    "role": "unclassified_enclosed_region", "area_m2": round(c.area * m2, 3),
                    "polygon_pdf_pts": [[round(x, 3), round(y, 3)] for x, y in c.exterior.coords[:-1]],
                    "interior_hole_rings_pdf_pts": [], "holes_pdf_pts": [], "finish_hints": [], "room_basis": "closed_space_with_a_door_that_nothing_read"})
    return out


MIN_CLOSED_SPACE_MM = 850.0


def _without_outlines_on_the_floor(cells, inside) -> list[Any]:
    """A shape that fills a hole in the space around it exactly, with no wall between them, is drawn on that floor: the two are one space.
    So is one that meets it along most of its edge, unless each has a room name of its own."""
    from shapely.geometry import Polygon
    from shapely.ops import unary_union

    cells, joined = list(cells), set()
    out = []
    for k, c in enumerate(cells):
        rings = []
        for ring in c.interiors:
            hole = Polygon(ring)
            fill = [j for j, d in enumerate(cells) if j != k and d.intersection(hole).area >= 0.97 * max(d.area, hole.area)]
            joined.update(fill)
            if not fill:
                rings.append(ring)
        out.append(Polygon(c.exterior, rings) if len(rings) < len(c.interiors) else c)
    out = [c for k, c in enumerate(out) if k not in joined]
    for d in sorted(out, key=lambda c: c.area):
        for k, c in enumerate(out):
            if c is d or c.area < d.area or c.distance(d) > 0 or c.intersection(d).area > 0.01 * d.area or (inside(d) and inside(c) and inside(d) != inside(c)):
                continue
            if c.boundary.intersection(d.boundary).length >= DRAWN_ON_FLOOR * d.length and (one := unary_union([c, d])).geom_type == "Polygon":
                out[k] = one
                out = [x for x in out if x is not d]
                break
    return out


GLASS_CUT_PAST_MM = 150.0
PIER_MM = 3000.0              # the longest wall between two windows taken to carry on from one to the other
SMALLEST_PART_M2 = 1.5


def outdoors_parted_at_the_glass(regions: Sequence[Mapping[str, Any]], openings, names, *, mm_per_pt: float) -> list[dict[str, Any]]:
    """A deck or a courtyard read as one space with the rooms behind it, parted at the windows and sliding doors between them.

    Glass is never inside a room, so a space that runs through some is more than one. It is parted only where the names then
    fall apart: an outdoor one alone on one side, a room on the other.
    """
    from shapely.geometry import Point, Polygon, box
    from shapely.ops import unary_union

    from pb_residential_wall_envelope import _all_outdoors

    past = GLASS_CUT_PAST_MM / mm_per_pt
    glass = []
    for o in openings or ():
        b = o.get("bounds_pdf_pts")
        if b and len(b) == 4 and o.get("axis") != "angled" and str(o.get("opening_category") or "") in ("window", "sliding_door", "stacker"):
            x0, y0, x1, y1 = (float(v) for v in b)
            glass.append(box(x0 - past, y0, x1 + past, y1) if x1 - x0 >= y1 - y0 else box(x0, y0 - past, x1, y1 + past))
    # the wall between two windows in one line is wall, hatched or not
    for i, g in enumerate(list(glass)):
        for h in glass[:i]:
            a, b = g.bounds, h.bounds
            for k in (0, 1):
                if (a[k + 2] - a[k] > a[3 - k] - a[1 - k] and b[k + 2] - b[k] > b[3 - k] - b[1 - k]
                        and min(a[3 - k], b[3 - k]) > max(a[1 - k], b[1 - k]) and 0 < max(a[k], b[k]) - min(a[k + 2], b[k + 2]) <= PIER_MM / mm_per_pt):
                    ends = sorted((a[k], a[k + 2], b[k], b[k + 2]))[1:3]
                    side = (max(a[1 - k], b[1 - k]), min(a[3 - k], b[3 - k]))
                    glass.append(box(ends[0], side[0], ends[1], side[1]) if k == 0 else box(side[0], ends[0], side[1], ends[1]))
    m2 = (mm_per_pt / 1000.0) ** 2
    out: list[dict[str, Any]] = []
    for r in regions:
        pts, labels = r.get("polygon_pdf_pts") or (), list(r.get("labels") or ())
        shape = Polygon(pts).buffer(0) if len(pts) >= 3 else Polygon()
        out_there = [t for t in labels if _all_outdoors(str(t))]
        through = [g for g in glass if shape.intersects(g)]
        if not through or not out_there or len(out_there) == len(labels):
            out.append(dict(r))
            continue
        left = shape.difference(unary_union(through))
        parts = [g for g in getattr(left, "geoms", [left]) if g.geom_type == "Polygon" and g.area * m2 >= SMALLEST_PART_M2]
        named = [(g, list(dict.fromkeys(t for t, x, y in names if g.contains(Point(x, y))))) for g in parts]
        outside = [g for g, found in named if found and all(_all_outdoors(str(t)) for t in found)]
        if not outside or not any(found and g not in outside for g, found in named):
            out.append(dict(r))
            continue
        for n, (g, found) in enumerate(named, start=1):
            row = dict(r, region_id=str(r.get("region_id") or "") if n == 1 else f"{r.get('region_id')}-{n}", labels=found,
                       display_name=" / ".join(found[:4]) if found else "Unlabelled region \u2014 review",
                       role="named_region" if found else "unclassified_enclosed_region", area_m2=round(g.area * m2, 3),
                       polygon_pdf_pts=[[round(x, 3), round(y, 3)] for x, y in g.exterior.coords[:-1]],
                       interior_hole_rings_pdf_pts=[[[round(x, 3), round(y, 3)] for x, y in ring.coords[:-1]] for ring in g.interiors],
                       finish_hints=[] if g in outside else list(r.get("finish_hints") or ()), room_basis="parted_at_the_glass_between_them")
            out.append(row)
    return out


def rooms_from_wall_cells(regions: Sequence[Mapping[str, Any]], cells, names, *, mm_per_pt: float, keep=(), finishes=()) -> list[dict[str, Any]]:
    """The regions, with merged ones parted, missing named rooms added and unnamed ones named. ``keep`` ids are never parted."""
    from shapely.geometry import Point, Polygon
    from shapely.ops import unary_union

    from pb_residential_wall_envelope import OUTDOOR_SPACE_RE

    m2 = (mm_per_pt / 1000.0) ** 2
    points = [(text, Point(x, y)) for text, x, y in names]

    def inside(shape) -> list[str]:
        return list(dict.fromkeys(text for text, p in points if shape.contains(p)))

    def finishes_in(shape) -> list[str]:
        near = [(f, Point(x, y), h) for f, x, y, h in finishes if shape.contains(Point(x, y))]
        return list(dict.fromkeys(f for f, at, h in near if any(shape.contains(p) and p.distance(at) <= FINISH_REACH * h for _t, p in points)))

    def same_name(one, other) -> bool:
        a, b = (re.sub(r"[^A-Z0-9]", "", str(t).upper()) for t in (one, other))
        return bool(a and b) and (a in b or b in a)

    shapes = []
    for r in regions:
        pts = r.get("polygon_pdf_pts") or ()
        shapes.append(Polygon(pts).buffer(0) if len(pts) >= 3 else Polygon())
    cells = _without_outlines_on_the_floor(cells, inside)
    named_cells = [(c, inside(c)) for c in cells]

    def made(cell, found, region_id, basis) -> dict[str, Any]:
        return {"region_id": region_id, "labels": found, "display_name": " / ".join(found[:4]) if found else "Unlabelled region — review",
                "role": "named_region" if found else "unclassified_enclosed_region", "area_m2": round(cell.area * m2, 3),
                "polygon_pdf_pts": [[round(x, 3), round(y, 3)] for x, y in cell.exterior.coords[:-1]],
                "interior_hole_rings_pdf_pts": [[[round(x, 3), round(y, 3)] for x, y in ring.coords[:-1]] for ring in cell.interiors],
                "holes_pdf_pts": [], "finish_hints": finishes_in(cell), "room_basis": basis}

    def clear_of(cell, others):
        """The space without floor another room already counts, and without a sliver of it left around that room."""
        taken = [o for o in others if not o.is_empty and cell.intersection(o).area * m2 > 0.005]
        if not taken:
            return cell
        for grow in (0.01, WALL_STRIP_MM / mm_per_pt):
            left = cell.difference(unary_union(taken).buffer(grow, join_style=2))
            left = max(getattr(left, "geoms", [left]), key=lambda g: g.area)
            if len(left.interiors) <= len(cell.interiors):
                break
        return left

    # One room traced in pieces, or with a bite out of it at a bench, an arrow or a door swing: its walls give the whole of it.
    def name_of(r, shape) -> list[str]:
        """The name it carries when that is printed in it, else the one that is."""
        printed, labels = inside(shape), list(r.get("labels") or ()) if r.get("role") == "named_region" else []
        return labels if any(same_name(t, p) for t in labels for p in printed) or not printed else printed

    read_as = [name_of(r, s) for r, s in zip(regions, shapes)]
    whole: dict[int, tuple[Any, list[str]]] = {}
    pieces: set[int] = set()
    for c, found in sorted(named_cells, key=lambda p: p[0].area):
        own = [k for k, s in enumerate(shapes) if k not in pieces and k not in whole and not s.is_empty and c.intersection(s).area >= INSIDE * s.area]
        zones = [k for k in own if str(regions[k].get("region_id") or "") in keep
                 and any(j != k and str(regions[j].get("region_id") or "") not in keep and shapes[j].intersection(shapes[k]).area >= MOSTLY * shapes[k].area for j in own)]
        own = [k for k in own if k not in zones]              # a size printed for a part of an open plan is a zone of that room
        others = [s for k, s in enumerate(shapes) if k not in own and k not in zones and not s.is_empty]
        named = [k for k in own if read_as[k]]
        if (not own or any(str(regions[k].get("region_id") or "") in keep for k in own)
                or any(c.intersection(s).area > 0.03 * c.area for s in others)
                or any(c.intersection(w).area > 0.03 * c.area for w, _f in whole.values())
                or any(d is not c and f and d.area < 0.9 * c.area and d.intersection(c).area >= INSIDE * d.area for d, f in named_cells)
                or sum(c.intersection(shapes[k]).area for k in own) < WHOLE_ROOM_READ * c.area):
            continue
        if len({tuple(read_as[k]) for k in named}) > 1:
            # an open plan read as two or more rooms: each keeps its own floor, and the bites out of it are filled to the walls
            taken = [shapes[k] for k in own]
            for k in named:
                rest = unary_union([s for j, s in zip(own, taken) if j != k]).buffer(0.01)
                full = shapes[k].buffer(BITE_MM / 2.0 / mm_per_pt, join_style=2).buffer(-BITE_MM / 2.0 / mm_per_pt, join_style=2)
                full = full.buffer(SKIN_MM / mm_per_pt, join_style=2).intersection(c).difference(rest)
                full = max(getattr(full, "geoms", [full]), key=lambda g: g.area)
                taken[own.index(k)] = full
                whole[k] = (full, inside(full))
            continue
        named.sort(key=lambda k: -shapes[k].area)
        if not found and (named or len(own) > 1 and max(c.intersection(shapes[k]).area for k in own) < MOSTLY * c.area):
            continue
        if named and not any(same_name(t, f) for t in read_as[named[0]] for f in found):
            continue
        first = (named or sorted(own, key=lambda k: -shapes[k].area))[0]
        whole[first] = (c, found)
        pieces |= {k for k in own if k != first}

    def rooms_shut_off(shape, others) -> list[Any]:
        """A traced space that runs over closed rooms as well as the open floor beside them: the rooms, then what is left of it.

        Each room is a wall-to-wall space with a name printed in it, nearly all of it in the traced space. The floor left has to
        carry a name of its own, unless two closed rooms of different names are in it, or there is nothing to say the space was more than one room."""
        shut: list[Any] = []
        for c, found in sorted(named_cells, key=lambda p: p[0].area):
            if not found or c.intersection(shape).area < 0.3 * c.area:
                continue
            if c.area * m2 < MIN_LIVING_SPACE_M2 and any(_LIVED_IN_RE.search(t) for t in found):
                continue                                              # the mattress or the table the name is printed on
            c = clear_of(c, [*others, *shut])
            if (c.geom_type == "Polygon" and c.area * m2 >= MIN_ROOM_M2 and inside(c) and c.intersection(shape).area >= MOSTLY * c.area
                    and c.area < shape.area):
                shut.append(c)
        if not shut:
            return []
        thin = WALL_STRIP_MM / mm_per_pt
        left = shape.difference(unary_union(shut).buffer(0.01, join_style=2)).buffer(-thin, join_style=2).buffer(thin, join_style=2)
        rest = []
        for g in getattr(left, "geoms", [left]):
            if g.is_empty or g.area * m2 < MIN_ROOM_M2:
                continue
            # a porch or deck past the closed front door is not the hall behind it
            for c, _found in named_cells:
                within, beyond = g.intersection(c), g.difference(c).buffer(-thin, join_style=2).buffer(thin, join_style=2)
                parts = [max(getattr(q, "geoms", [q]), key=lambda s: s.area) for q in (within, beyond) if not q.is_empty]
                if len(parts) == 2 and all(q.geom_type == "Polygon" and q.area * m2 >= MIN_ROOM_M2 for q in parts):
                    names_out = inside(parts[1])
                    if inside(parts[0]) and names_out and all(OUTDOOR_SPACE_RE.search(t) for t in names_out):
                        rest += parts
                        break
            else:
                rest.append(g)
        own = {t for c in shut for t in inside(c)}
        more_than_one = len({tuple(inside(c)) for c in shut}) > 1 or any(t not in own for g in rest for t in inside(g))
        return [*sorted(shut, key=lambda c: -c.area), *rest] if more_than_one else []

    out: list[dict[str, Any]] = []
    used: list[Any] = [c for c, _f in whole.values()]
    for k, (r, shape) in enumerate(zip(regions, shapes)):
        if k in pieces:
            continue
        if k in whole:
            c, found = whole[k]
            row = dict(r)
            made_row = made(c, found, str(r.get("region_id") or ""), "whole_space_between_its_wall_faces")
            made_row["finish_hints"] = made_row["finish_hints"] or list(r.get("finish_hints") or ())
            if read_as[k] and read_as[k] != list(r.get("labels") or ()):
                made_row.update(labels=read_as[k], display_name=" / ".join(read_as[k][:4]), role="named_region", name_basis="pdf_text_inside_the_space")
            elif row.get("role") == "named_region" or not found:
                made_row.pop("role")
                made_row.pop("labels"), made_row.pop("display_name")
            out.append({**row, **made_row})
            continue
        rid = str(r.get("region_id") or "")
        if rid in keep or shape.is_empty:
            out.append(dict(r))
            continue
        parts = [(c, found) for c, found in named_cells if c.intersection(shape).area >= INSIDE * c.area
                 and all(c.intersection(o).area <= 0.1 * c.area for j, o in enumerate(shapes) if j != k)]
        apart: list[tuple[Any, list[str]]] = []
        for c, found in sorted(parts, key=lambda p: -p[0].area):      # floor goes to one part only
            if all(c.intersection(o).area <= 0.1 * c.area for o, _f in apart):
                apart.append((c, found))
        parts = apart
        if sum(bool(found) for _c, found in parts) >= 2 and sum(c.area for c, _f in parts) >= COVERED * shape.area:
            for n, (c, found) in enumerate(sorted(parts, key=lambda p: -p[0].area), 1):
                c = clear_of(c, [o for j, o in enumerate(shapes) if j != k])
                out.append(made(c, inside(c), f"{rid}-{n}", "parted_by_wall_faces_closed_across_openings"))
                used.append(c)
            continue
        # an indoor space traced together with the balcony or yard beyond its closed wall and door
        most = [(c, found) for c, found in named_cells if found and c.intersection(shape).area >= MOSTLY * c.area
                and all(c.intersection(o).area <= 0.15 * c.area for j, o in enumerate(shapes) if j != k)]
        indoor = [(c, found) for c, found in most if not any(OUTDOOR_SPACE_RE.search(t) for t in found)]
        if len(indoor) == 1 and len(most) == 1:
            c, found = indoor[0]
            rest = shape.difference(c.buffer(0.01, join_style=2)).buffer(-200.0 / mm_per_pt, join_style=2).buffer(200.0 / mm_per_pt, join_style=2)
            rest = max(getattr(rest, "geoms", [rest]), key=lambda g: g.area) if not rest.is_empty else rest
            outside = [] if rest.is_empty else inside(rest)
            if outside and all(OUTDOOR_SPACE_RE.search(t) for t in outside) and rest.area * m2 >= MIN_OUTDOOR_M2:
                c = clear_of(c, [o for j, o in enumerate(shapes) if j != k])
                out.append(made(c, inside(c), f"{rid}-1", "parted_by_wall_faces_closed_across_openings"))
                out.append(made(rest, outside, f"{rid}-2", "outdoor_part_beyond_the_closed_wall"))
                used += [c, rest]
                continue
        if split := rooms_shut_off(shape, [o for j, o in enumerate(shapes) if j != k]):
            for n, part in enumerate(split, 1):
                out.append(made(part, inside(part), f"{rid}-{n}", "parted_by_wall_faces_closed_across_openings"))
                used.append(part)
            continue
        if len(most) == 1 and most[0][0].area * m2 >= MIN_LIVING_SPACE_M2:
            # a room traced together with a hall no name is printed in: the hall is closed too, a wall away from the room
            room = most[0][0]
            halls = [c for c, found in named_cells if not found and c.area * m2 >= MIN_UNNAMED_HALL_M2 and c.intersection(shape).area >= MOSTLY * c.area
                     and MIN_WALL_BETWEEN_MM <= room.distance(c) * mm_per_pt <= MAX_WALL_BETWEEN_MM and not room.convex_hull.contains(c.centroid)
                     and all(c.intersection(o).area <= 0.15 * c.area for j, o in enumerate(shapes) if j != k)]
            if len(halls) == 1 and shape.intersection(unary_union([room, *halls])).area >= COVERED * shape.area:
                for n, c in enumerate([room, *halls], 1):
                    c = clear_of(c, [o for j, o in enumerate(shapes) if j != k])
                    out.append(made(c, inside(c), f"{rid}-{n}", "parted_by_wall_faces_closed_across_openings"))
                    used.append(c)
                continue
        row = dict(r)
        if row.get("role") == "named_region" and row.get("labels") and not any(same_name(t, p) for t in row["labels"] for p in inside(shape)):
            # the name it carries is not printed in it: take the one that is, and never one printed in another space
            if found := inside(shape):
                row.update(labels=found, display_name=" / ".join(found[:4]), name_basis="pdf_text_inside_the_space")
            elif all((at := [p for text, p in points if same_name(t, text)])
                     and all(any(o.contains(p) for j, o in enumerate(shapes) if j != k) for p in at) for t in row["labels"]):
                row.update(labels=[], display_name="Unlabelled region — review", role="unclassified_enclosed_region",
                           name_basis="its_name_is_printed_in_another_space")
        if row.get("role") != "named_region" and (found := inside(shape)):
            row.update(labels=found, display_name=" / ".join(found[:4]), role="named_region", name_basis="pdf_text_inside_the_space")
            row["finish_hints"] = list(row.get("finish_hints") or ()) or finishes_in(shape)
        out.append(row)
        used.append(shape)
    used += [s for r, s in zip(regions, shapes) if str(r.get("region_id") or "") in keep]
    extra = 0
    for c, found in sorted(named_cells, key=lambda p: -p[0].area):
        if found and all(c.intersection(u).area <= 0.1 * c.area for u in used):
            clear = clear_of(c, used)
            if not (found := inside(clear)):
                continue
            extra += 1
            out.append(made(clear, found, f"wall-cell-region-{extra}", "enclosed_by_wall_faces_closed_across_openings"))
            used.append(c)
    return out


OPEN_TO_A_ROOM_MM = 500.0
MIN_UNNAMED_HALL_M2 = 3.0
MIN_WALL_BETWEEN_MM = 60.0           # a bench or a bed on the floor touches the room it stands in; a hall is a wall away
MAX_WALL_BETWEEN_MM = 420.0
MAX_CUPBOARD_M2 = 3.0
SHORT_CUPBOARD_NAMES = {"RO": "ROBE", "ROBE": "ROBE", "BIR": "ROBE", "W/R": "ROBE", "LIN": "LINEN", "LIN'": "LINEN", "BR": "BROOM", "BR'": "BROOM",
                        "ST": "STORE", "CPD": "CUPBOARD", "CO": "COATS", "PA": "PANTRY", "PTY": "PANTRY", "PR": "PANTRY", "FR": "FRIDGE SPACE"}


def without_rooms_inside_rooms(regions, *, keep=()) -> list[dict[str, Any]]:
    """A box read as a room that lies wholly in another room is drawn on that room's floor: a bed, a table, a mat.

    Its name belongs to the room around it, whose floor already counts it. Zones of an open plan with a printed size stay.
    """
    from shapely.geometry import Polygon

    shapes = [Polygon(r["polygon_pdf_pts"]).buffer(0) if len(r.get("polygon_pdf_pts") or ()) >= 3 else Polygon() for r in regions]
    rows, gone = [dict(r) for r in regions], set()
    for k in sorted(range(len(rows)), key=lambda k: shapes[k].area):
        if shapes[k].is_empty or str(rows[k].get("region_id") or "") in keep:
            continue
        around = [j for j in range(len(rows)) if j != k and j not in gone and shapes[j].area > 1.2 * shapes[k].area
                  and str(rows[j].get("region_id") or "") not in keep and shapes[j].intersection(shapes[k]).area >= 0.95 * shapes[k].area]
        if not around:
            continue
        room = rows[min(around, key=lambda j: shapes[j].area)]
        gone.add(k)
        new = [t for t in rows[k].get("labels") or () if t not in (room.get("labels") or ())] if rows[k].get("role") == "named_region" else []
        if new:
            labels = [*(room.get("labels") or ()), *new]
            room.update(labels=labels, display_name=" / ".join(labels[:4]), role="named_region")
    return [r for k, r in enumerate(rows) if k not in gone]


ONE_LINE_MM = 60.0
ROOF_WORD_RE = re.compile(r"\bROOF\b", re.IGNORECASE)


BESIDE_THE_BED_MM = 200.0


def beds_given_back_to_their_room(regions, *, mm_per_pt: float) -> list[dict[str, Any]]:
    """The bed or table a room's name is printed on, joined with the floor with no name that lies right round it.

    A space far too small for the bedroom or living room it is named as, with one nameless floor against at least half of its
    edge and no wall between them, is a piece of furniture on that floor."""
    from shapely.geometry import Polygon
    from shapely.ops import unary_union

    m2, reach = (mm_per_pt / 1000.0) ** 2, BESIDE_THE_BED_MM / 2.0 / mm_per_pt
    shapes = [Polygon(r["polygon_pdf_pts"], r.get("interior_hole_rings_pdf_pts") or ()).buffer(0) if len(r.get("polygon_pdf_pts") or ()) >= 3 else Polygon()
              for r in regions]
    out, gone = [dict(r) for r in regions], set()
    for i, r in enumerate(regions):
        bed = shapes[i]
        if r.get("role") != "named_region" or bed.is_empty or bed.area * m2 >= MIN_LIVING_SPACE_M2 \
                or not any(_LIVED_IN_RE.search(str(t)) for t in r.get("labels") or ()):
            continue
        near = [j for j, s in enumerate(shapes) if j != i and j not in gone and regions[j].get("role") != "named_region" and not s.is_empty
                and bed.exterior.intersection(s.buffer(2.0 * reach)).length >= 0.5 * bed.exterior.length]
        if len(near) != 1 or shapes[near[0]].area < bed.area:
            continue
        whole = unary_union([bed, shapes[near[0]]]).buffer(reach, join_style=2).buffer(-reach, join_style=2)
        whole = whole.difference(unary_union([s for k, s in enumerate(shapes) if k not in (i, near[0])]))
        whole = max(getattr(whole, "geoms", [whole]), key=lambda g: g.area)
        if whole.area < 0.98 * (bed.area + shapes[near[0]].area):
            continue
        gone.add(near[0])
        shapes[i] = whole
        out[i].update(area_m2=round(whole.area * m2, 3), polygon_pdf_pts=[[round(x, 3), round(y, 3)] for x, y in whole.exterior.coords[:-1]],
                      interior_hole_rings_pdf_pts=[[[round(x, 3), round(y, 3)] for x, y in ring.coords[:-1]] for ring in whole.interiors],
                      room_basis="floor_round_the_bed_its_name_is_printed_on",
                      finish_hints=list(r.get("finish_hints") or ()) or list(regions[near[0]].get("finish_hints") or ()))
    return [r for k, r in enumerate(out) if k not in gone]


def roofs_seen_below(regions, words, *, mm_per_pt: float) -> list[dict[str, Any]]:
    """Unnamed spaces with "ROOF" printed in them are the roof of the storey below, seen past the edge of this one."""
    from shapely.geometry import Point, Polygon

    at = [Point(x, y) for text, x, y, _h in _lines(words) if ROOF_WORD_RE.search(text) and len(text) <= 30]
    free = {k: Polygon(r["polygon_pdf_pts"]).buffer(0) for k, r in enumerate(regions)
            if r.get("role") != "named_region" and len(r.get("polygon_pdf_pts") or ()) >= 3}
    roofs = {k for k, s in free.items() if any(s.contains(p) for p in at)}
    while more := {k for k, s in free.items() if k not in roofs and any(s.distance(free[j]) * mm_per_pt <= ONE_LINE_MM for j in roofs)}:
        roofs |= more                               # parted from that roof by a line, not by a wall
    return [dict(r, roof_below=True) if k in roofs else dict(r) for k, r in enumerate(regions)]


def rooms_inside_or_outdoor(rooms, outer_wall) -> list[dict[str, Any]]:
    """The rooms that lie inside the outer wall, and the outdoor ones."""
    from shapely.geometry import Polygon
    from pb_residential_wall_envelope import OUTDOOR_SPACE_RE, outline_shape

    house, kept = outline_shape(outer_wall), []
    for r in rooms:
        shape = Polygon(r["polygon_pdf_pts"]).buffer(0)
        if house is None or OUTDOOR_SPACE_RE.search(str(r.get("display_name") or "")) or shape.intersection(house).area >= 0.5 * shape.area:
            kept.append(r)
    return kept


CLEAR_OF_THE_HOUSE_MM = 500.0


def standing_clear_of_the_house(room, outer_wall, *, mm_per_pt: float) -> bool:
    """Whether an indoor room lies wholly off by itself outside the outer wall, as the boxes between dimension lines do."""
    from shapely.geometry import Polygon
    from pb_residential_wall_envelope import OUTDOOR_SPACE_RE, outline_shape

    house = outline_shape(outer_wall) if outer_wall.get("status") == "CANDIDATE" else None
    return (house is not None and not OUTDOOR_SPACE_RE.search(str(room.get("display_name") or ""))
            and house.distance(Polygon(room["polygon_pdf_pts"]).buffer(0)) * mm_per_pt > CLEAR_OF_THE_HOUSE_MM)


def rooms_behind_wall_gaps(regions, drawings, openings, names, pattern, *, mm_per_pt: float, wall_stroke_pt: float, region_of_interest=None,
                           outer_wall=None, finishes=(), wanted=None) -> list[dict[str, Any]]:
    """Rooms whose name is printed but whose walls did not close: the wall lines are carried across the gap, and skew walls are taken in.

    Only floor no other room has, and only where one of the names left over is printed, becomes a room.
    """
    from shapely.geometry import Point, Polygon
    from shapely.ops import polygonize, unary_union

    from pb_residential_wall_envelope import GAP_REACH_MM, _angled_lines, _corners_closed, _face_lines, _gaps_closed, _opening_closures

    weight = 0.97 * wall_stroke_pt
    plain = _face_lines(drawings, region_of_interest, weight) + _opening_closures(openings, SOLID_TOUCH_MM / mm_per_pt)
    angled = _angled_lines(drawings, region_of_interest, weight, mm_per_pt)
    half, m2 = MIN_ROOM_WIDTH_MM / 2.0 / mm_per_pt, (mm_per_pt / 1000.0) ** 2
    out: list[dict[str, Any]] = []
    for corners in (False, True):
        missing = set(room_names_without_a_room([*regions, *out], names, pattern, mm_per_pt=mm_per_pt, outer_wall=outer_wall, past_the_wall=False)) if wanted is None else {
            t for t in wanted if not any(t in o["labels"] for o in out)}
        if not missing or not 4 <= len(plain) + len(angled) <= MAX_GAP_LINES:
            break
        lines = (_corners_closed(plain, GAP_REACH_MM, mm_per_pt) if corners else _gaps_closed(plain, GAP_REACH_MM, mm_per_pt)) + angled
        taken = unary_union([Polygon(r["polygon_pdf_pts"]).buffer(0) for r in [*regions, *out]
                             if len(r.get("polygon_pdf_pts") or ()) >= 3 and r.get("role") == "named_region"])
        for c in polygonize(unary_union(lines)):
            found = list(dict.fromkeys(text for text, x, y in names if text in missing and c.contains(Point(x, y))))
            if not found or not MIN_ROOM_M2 <= c.area * m2 <= MAX_ROOM_M2 or c.buffer(-half, join_style=2).is_empty or c.intersection(taken).area > 0.1 * c.area:
                continue
            c = c.difference(taken.buffer(0.01, join_style=2)) if c.intersects(taken) else c
            c = max(getattr(c, "geoms", [c]), key=lambda g: g.area)
            near = [f for f, x, y, h in finishes if c.contains(Point(x, y))]
            out.append({"region_id": f"gap-closed-region-{len(out) + 1}", "labels": found, "display_name": " / ".join(found[:4]), "role": "named_region",
                        "area_m2": round(c.area * m2, 3), "polygon_pdf_pts": [[round(x, 3), round(y, 3)] for x, y in c.exterior.coords[:-1]],
                        "interior_hole_rings_pdf_pts": [], "holes_pdf_pts": [], "finish_hints": list(dict.fromkeys(near)),
                        "room_basis": "wall_lines_carried_across_an_unread_gap"})
    return out


_PRIVATE_ROOM_RE = re.compile(r"\b(?:BED(?:ROOM)?|STUDY)\b", re.IGNORECASE)
PRIVATE_ROOMS_APART_MM = 2000.0
INSIDE_A_WALL_MM = 180.0


def bedrooms_parted(regions, drawings, openings, names, pattern, *, mm_per_pt: float, wall_stroke_pt: float, region_of_interest=None, finishes=()) -> list[dict[str, Any]]:
    """A space that closed round two or more bedrooms and the hall between them is parted along the lines of its own walls.

    Nothing is added or lost: each room is a part of that space, and what is left of it is the hall. Every bedroom must be found, or it stays whole."""
    from shapely.geometry import Point, Polygon
    from shapely.ops import unary_union

    m2, out = (mm_per_pt / 1000.0) ** 2, []
    for r in regions:
        ring = r.get("polygon_pdf_pts") or ()
        whole = Polygon(ring, r.get("interior_hole_rings_pdf_pts") or ()).buffer(0) if len(ring) >= 3 else Polygon()
        inside = [(t, x, y) for t, x, y in names if _PRIVATE_ROOM_RE.search(t) and whole.contains(Point(x, y))]
        private = [n for k, n in enumerate(inside) if all(math.dist(n[1:3], o[1:3]) * mm_per_pt >= PRIVATE_ROOMS_APART_MM for o in inside[:k])]
        if r.get("role") != "named_region" or len(private) < 2 or len({n[0] for n in private}) < len(private):
            out.append(r)
            continue
        others = [o for o in regions if o is not r]
        parts = [q for q in rooms_behind_wall_gaps(others, drawings, openings, private, pattern, mm_per_pt=mm_per_pt, wall_stroke_pt=wall_stroke_pt, region_of_interest=region_of_interest, finishes=finishes,
                                                   wanted=[n[0] for n in private])
                 if len(q["labels"]) == 1]
        shapes = [Polygon(q["polygon_pdf_pts"]).buffer(0).intersection(whole) for q in parts]
        rest = whole.difference(unary_union(shapes).buffer(1.0 / mm_per_pt, join_style=2)) if shapes else whole
        slim = INSIDE_A_WALL_MM / 2.0 / mm_per_pt                    # the space ran on into the walls beside it: no floor is that narrow
        rest = rest.buffer(-slim, join_style=2).buffer(slim, join_style=2).intersection(rest)
        rest = max(getattr(rest, "geoms", [rest]), key=lambda g: g.area)
        if ({q["labels"][0] for q in parts} != {n[0] for n in private} or rest.area * m2 < MIN_ROOM_M2
                or any(s.geom_type != "Polygon" or s.area < 0.97 * Polygon(q["polygon_pdf_pts"]).area for s, q in zip(shapes, parts))):
            out.append(r)
            continue
        left = [t for t in dict.fromkeys(t for t, x, y in names if rest.contains(Point(x, y))) if t in (r.get("labels") or ())]
        named = {k: v for k, v in r.items() if k not in ("labels", "display_name", "role", "area_m2", "polygon_pdf_pts", "interior_hole_rings_pdf_pts", "holes_pdf_pts", "room_basis", "region_id", "finish_hints")}
        rings = [[[round(x, 3), round(y, 3)] for x, y in h.coords[:-1]] for h in rest.interiors]
        out.append({**named, "region_id": r["region_id"], "labels": left, "display_name": " / ".join(left[:4]) or "HALL (no name on plan)", "role": "named_region",
                    "area_m2": round(rest.area * m2, 3), "polygon_pdf_pts": [[round(x, 3), round(y, 3)] for x, y in rest.exterior.coords[:-1]],
                    "interior_hole_rings_pdf_pts": rings, "holes_pdf_pts": rings, "finish_hints": [], "room_basis": "what_its_bedrooms_left"})
        out += [dict(q, region_id=f"{r['region_id']}-part-{k}", room_basis="parted_along_its_own_wall_lines") for k, q in enumerate(parts, 1)]
    return out


MAX_GAP_LINES = 6000
BESIDE_A_ROOM_NAME = frozenset("EX EXISTING NEW PROPOSED ROOM SUITE AREA OPEN PLAN".split())
ROUND_THE_PLAN_MM = 3000.0
NAME_SLIP_MM = 900.0
SAME_LINE_MM = 200.0


FADED_TEXT_MIN_GREY = 0.55


def faded_text_boxes(page) -> list[tuple[float, float, float, float]]:
    """Where the sheet prints words in light grey: the building as it stands, drawn faded behind the work."""
    out = []
    for block in page_lettering(page).get("blocks", ()):
        for line in block.get("lines", ()):
            for span in line.get("spans", ()):
                c = int(span.get("color") or 0)
                r, g, b = (c >> 16) / 255.0, ((c >> 8) & 255) / 255.0, (c & 255) / 255.0
                if span.get("text", "").strip() and min(r, g, b) >= FADED_TEXT_MIN_GREY and max(r, g, b) - min(r, g, b) <= 0.08 and min(r, g, b) < 0.97:
                    out.append(tuple(float(v) for v in span["bbox"]))
    return out


LEADER_TO_TEXT_PT = 4.0


def outdoors_named_by_an_arrow(regions, drawings, words) -> list[dict[str, Any]]:
    """A deck or porch with no name in it takes the one printed beside the plan, where a straight arrow runs from that name into it."""
    import math

    from shapely.geometry import Point, Polygon

    from pb_residential_wall_envelope import OUTDOOR_SPACE_RE

    out = [dict(r) for r in regions]
    shapes = [(r, Polygon(r["polygon_pdf_pts"]).buffer(0)) for r in out if len(r.get("polygon_pdf_pts") or ()) >= 3]
    names = [(str(w[4]).upper().strip(" ,.&"), tuple(float(v) for v in w[:4])) for w in words or () if OUTDOOR_SPACE_RE.fullmatch(str(w[4]).strip(" ,.&"))]
    names = [(t, b) for t, b in names if not any(s.contains(Point((b[0] + b[2]) / 2, (b[1] + b[3]) / 2)) for _r, s in shapes)]
    if not names:
        return out
    off = lambda b, p: math.hypot(max(b[0] - p[0], p[0] - b[2], 0.0), max(b[1] - p[1], p[1] - b[3], 0.0))
    for d in drawings or ():
        items = d.get("items") or ()
        if len(items) != 1 or items[0][0] != "l" or d.get("color") is None:
            continue
        ends = [(float(q[0]), float(q[1])) for q in items[0][1:3]]
        for at, tip in (ends, ends[::-1]):
            if not any(off(b, at) <= LEADER_TO_TEXT_PT for _t, b in names):
                continue
            into = [r for r, s in shapes if s.contains(Point(tip))]
            if len(into) != 1 or into[0].get("role") == "named_region":
                continue
            printed = [t for t, _b in sorted((n for n in names if off(n[1], at) <= 6 * LEADER_TO_TEXT_PT), key=lambda n: n[1][1])]
            into[0].update(labels=printed[:1], display_name=" / ".join(dict.fromkeys(printed)), role="named_region", name_basis="an_arrow_from_the_name_into_it")
    return out


_BATHROOM_NAME_RE = re.compile(r"(?:ENS|ENSUITE|BATH ?ROOM|BATH)\.?(?: ?\d)?")
_WET_NAME_RE = re.compile(r"\b(?:ENS|BATH|WC|W\.C|TOILET|POWDER|PDR|LDRY|LAUND|WET|AMENIT|SHOWER)")


def room_names_without_a_room(regions, names, pattern, *, mm_per_pt: float, outer_wall=None, faded=(), past_the_wall: bool = True) -> list[str]:
    """Room names printed on the plan in no space that was read. A name printed faded is the building as it stands, not the work.

    The plan is the ground the rooms that were read take up, and a little round it when no outer wall was traced to say where it ends.
    Notes, size strings and area tables mention rooms too: only a plain name counts.
    """
    from shapely.geometry import Point, Polygon, box
    from shapely.ops import unary_union

    from pb_residential_wall_envelope import outline_shape

    named = [(r, Polygon(r["polygon_pdf_pts"]).buffer(0)) for r in regions if r.get("role") == "named_region" and len(r.get("polygon_pdf_pts") or ()) >= 3]
    if not named:
        return []
    shapes = [s for _r, s in named]
    outline = outline_shape(outer_wall)
    plan = box(*unary_union([*shapes, *([outline] if outline is not None else [])]).bounds)
    if outline is None:
        plan = plan.buffer(ROUND_THE_PLAN_MM / mm_per_pt, join_style=2)
    left = []
    is_faded = lambda x, y: any(x0 <= x <= x1 and y0 <= y <= y1 for x0, y0, x1, y1 in faded)
    if all(is_faded(x, y) for _t, x, y in names):
        faded = ()                                      # a sheet that prints every name in grey fades nothing
    for text, x, y in names:
        if NOT_FLOOR_RE.search(text) or any(x0 <= x <= x1 and y0 <= y <= y1 for x0, y0, x1, y1 in faded):
            continue                                    # a void, lift or duct is no room left out of the floor
        # a name that slipped just outside the room it names is that room's; the same name further off is another home's room
        if not any(s.distance(Point(x, y)) * mm_per_pt <= (NAME_SLIP_MM if text in (r.get("labels") or ()) else 0.0) for r, s in named) and plan.contains(Point(x, y)) and not re.search(r"\d{3}", text) and {
                w for w in re.findall(r"[A-Z']{2,}", pattern.sub(" ", text.upper()))} <= BESIDE_A_ROOM_NAME:
            left.append(text)
        elif _BATHROOM_NAME_RE.fullmatch(text.strip().upper()):
            # a bathroom always has walls of its own: its name inside the bedroom means the two ran together
            around = [r for r, s in named if s.contains(Point(x, y))]
            if around and not any(_WET_NAME_RE.search(" ".join([str(r.get("display_name") or ""), *map(str, r.get("labels") or ())]).upper()) for r in around):
                left.append(text)
    if outline is not None and past_the_wall:
        left += _names_just_past_the_wall(names, outline, named, pattern, mm_per_pt=mm_per_pt, faded=faded)
    return sorted(set(left))


LEGEND_LINES = 4


def names_outside_the_legend(names, words) -> list[tuple[str, float, float]]:
    """Room names less those in a legend of short codes: "PA  PANTRY" under "FR  FRIDGE", one code below another with its meaning beside it."""
    toks = [(str(w[4]).strip(), *map(float, w[:4])) for w in words or () if str(w[4]).strip()]
    coded = [(c, t) for c in toks if re.fullmatch(r"[A-Z][A-Z0-9]{0,2}", c[0]) for t in toks
             if 0.0 < t[1] - c[3] <= 30.0 and abs((t[2] + t[4]) - (c[2] + c[4])) <= 4.0 and len(t[0]) >= 4 and t[0][0].isalpha()]
    legend = []
    for c, t in coded:
        column = [d for d, u in coded if abs(d[1] - c[1]) <= 2.5 and abs(u[1] - t[1]) <= 3.0 and abs(d[2] - c[2]) <= 12.0 * (c[4] - c[2])]
        if len({round(d[2]) for d in column}) >= LEGEND_LINES:
            legend.append(t)
    return [n for n in names if not any(t[1] <= n[1] <= t[3] and t[2] <= n[2] <= t[4] for t in legend)]


_SAME_ROOM = {"ENS": "ENSUITE", "LDRY": "LAUNDRY", "LAUND": "LAUNDRY", "TOILET": "WC", "TOI": "WC", "BATHROOM": "BATH", "BEDROOM": "BED", "KIT": "KITCHEN",
              "WARDROBE": "ROBE", "PDR": "POWDER", "FAM": "FAMILY", "MASTER": "BED"}


def _said_plainly(name: str) -> str:
    """A room's name with its short form written out, as "Ens." along a dimension line for the ensuite inside."""
    words = re.findall(r"[A-Z0-9]+", re.sub(r"['’.]", "", str(name).upper()))
    return " ".join(_SAME_ROOM.get(w, w) for w in words)


def _names_just_past_the_wall(names, outline, named, pattern, *, mm_per_pt: float, faded=()) -> list[str]:
    """A room built onto the house whose own walls were not read, as a sunroom of light frames: its name stands by itself close to the wall.

    The same names stand along the dimension lines too. Those share a line with one another, carry a size, or name a room already read."""
    from shapely.geometry import Point

    from pb_residential_wall_envelope import OUTDOOR_SPACE_RE

    read = {_said_plainly(t) for r, _s in named for t in [*(r.get("labels") or ()), *str(r.get("display_name") or "").split(" / ")]}
    line = SAME_LINE_MM / mm_per_pt
    past = [(t, x, y) for t, x, y in names if 0 < outline.distance(Point(x, y)) * mm_per_pt <= ROUND_THE_PLAN_MM]
    out = []
    for text, x, y in past:
        said = " ".join(text.upper().split())
        if (re.search(r"\d{2}", said) or _said_plainly(said) in read or OUTDOOR_SPACE_RE.search(said) or NOT_FLOOR_RE.search(said) or not pattern.fullmatch(said)
                or any(s.contains(Point(x, y)) for _r, s in named)
                or any(x0 <= x <= x1 and y0 <= y <= y1 for x0, y0, x1, y1 in faded)
                or any((u, v) != (x, y) and (abs(u - x) <= line or abs(v - y) <= line) for _t, u, v in past)):
            continue
        out.append(text)
    return out


def names_a_room_in_words(name: str) -> bool:
    """A size printed beside a small number (3500, 1 280) is a dimension, never the name a room key gives that number."""
    return re.search(r"[A-Za-z]{2}|W\.?C", str(name)) is not None


def key_numbers_by_row(key: Mapping[str, str], tokens) -> dict[str, str]:
    """The sheet's room key with the numbers that were not read: its names stand in one column, one to a row, numbered in order.

    Used only when every number that was read already agrees with its row, so a key in any other order is left alone."""
    out = dict(key)
    if len(out) < 3:                      # the first and last set the rows; a third has to agree with them
        return out
    clean = [(str(t["text"]).strip().strip('"').upper(), float(t["cx"]), float(t["cy"])) for t in tokens]
    rows: list[tuple[float, str]] = []
    known = [(n, name, y) for n, name in out.items() for text, _x, y in clean if text == name]
    if not known:
        return out
    top, bottom = min(y for _n, _t, y in known), max(y for _n, _t, y in known)
    pitch = (bottom - top) / max(max(int(n) for n in out) - min(int(n) for n in out), 1)
    if pitch <= 0:
        return out
    first = min(int(n) for n in out)
    for text, _x, y in clean:
        if len(text) >= 4 and re.search(r"[A-Z]{3}", text) and text not in out.values():
            rows.append((y, text))
    place = {int(n): min(y for m, _t, y in known if m == n) for n in out if any(m == n for m, _t, _y in known)}
    if any(abs(y - (top + (n - first) * pitch)) > 0.4 * pitch for n, y in place.items()):
        return out
    for n in range(1, max(int(m) for m in out) + 1):
        if str(n) in out:
            continue
        at = top + (n - first) * pitch
        found = {text for y, text in rows if abs(y - at) <= 0.35 * pitch}
        if len(found) == 1:
            out[str(n)] = found.pop()
    return out


def rooms_named_from_the_key(page, regions, key, ocr_engine, dpis=(200, 300), read_already=()) -> list[dict[str, Any]]:
    """Rooms on a sheet that numbers its rooms, read again close up for the numbers the whole sheet's reading missed.

    A number alone on the sheet is easily missed when the whole plan is read at once. It names a room left without one only when it
    is read surely, stands in the room, is in the sheet's key, and is the only such number there; a number that already names a room is
    not used twice. While names in the key are still not found, the larger named rooms are read for them too: an open plan holds several.
    ``read_already`` are the names already found on the plan, in a room or not."""
    import fitz
    import numpy as np
    from shapely.geometry import Point, Polygon, box

    from pb_residential_wall_envelope import OUTDOOR_SPACE_RE

    out = [dict(r) for r in regions]
    if not key or ocr_engine is None:
        return out
    used = {str(n).upper() for r in out for n in r.get("labels") or ()}

    def numbers_in(view, within=None) -> Any:
        shape = view if within is None else within
        clip = fitz.Rect(*view.bounds)
        for dpi in dpis:
            pix = page.get_pixmap(dpi=dpi, clip=clip, alpha=False)
            read = ocr_engine(np.frombuffer(pix.samples, dtype=np.uint8).reshape(pix.height, pix.width, pix.n))
            found = {}
            for text, corners, sure in zip(getattr(read, "txts", None) or (), getattr(read, "boxes", None) if getattr(read, "boxes", None) is not None else (),
                                           getattr(read, "scores", None) or ()):
                x, y = (clip[i] + sum(float(p[i]) for p in corners) / len(corners) * 72.0 / dpi for i in (0, 1))
                name = key.get(str(text).strip())
                if name and float(sure) >= 0.9 and name.upper() not in used and shape.contains(Point(x, y)):
                    found[name] = (x, y)
            yield found

    shapes = [(r, Polygon(r["polygon_pdf_pts"]).buffer(0)) for r in out if len(r.get("polygon_pdf_pts") or ()) >= 3]
    for r, shape in shapes:
        if r.get("role") == "named_region":
            continue
        for found in numbers_in(shape):
            if len(found) == 1:
                name = next(iter(found))
                used.add(name.upper())
                r.update(labels=[name], display_name=name, role="named_region", name_basis="number_read_close_up_and_named_in_the_room_key")
                break
    used |= {str(n).upper() for n in read_already}
    for r, shape in sorted(shapes, key=lambda t: -float(t[0].get("area_m2") or 0.0)):
        if r.get("role") != "named_region" or float(r.get("area_m2") or 0.0) < OPEN_PLAN_M2 or OUTDOOR_SPACE_RE.search(str(r.get("display_name"))):
            continue
        if not {str(n).upper() for n in key.values()} - used:
            break
        # a small figure is read surely only with little else in view, so a large room is read a piece at a time
        x0, y0, x1, y1 = shape.bounds
        found: dict[str, list[tuple[float, float]]] = {}
        for i in range(max(1, math.ceil((x1 - x0) / CLOSE_UP_PT))):
            for j in range(max(1, math.ceil((y1 - y0) / CLOSE_UP_PT))):
                part = box(x0 + i * CLOSE_UP_PT, y0 + j * CLOSE_UP_PT, x0 + (i + 1) * CLOSE_UP_PT, y0 + (j + 1) * CLOSE_UP_PT).buffer(CLOSE_UP_PT / 4.0, join_style=2)
                inner = part.buffer(-CUT_OFF_PT, join_style=2)      # a tag cut by the edge of the view leaves its number standing alone
                for name, at in next(numbers_in(part, shape.intersection(inner)), {}).items():
                    if not any(abs(at[0] - q[0]) + abs(at[1] - q[1]) < 6.0 for q in found.setdefault(name, [])):
                        found[name].append(at)
        more = [n for n, at in found.items() if len(at) == 1 and n not in (r.get("labels") or ()) and not OUTDOOR_SPACE_RE.search(n)]
        if more:
            used |= {n.upper() for n in more}
            r["labels"] = [*(r.get("labels") or ()), *more]
            r["display_name"] = " / ".join([str(r.get("display_name")), *more])
    return out


def open_plans_take_their_numbers(regions, numbers) -> list[dict[str, Any]]:
    """An open plan already named by one number takes the others that stand in it. ``numbers`` are (name, x, y) read on the plan."""
    from shapely.geometry import Point, Polygon

    from pb_residential_wall_envelope import OUTDOOR_SPACE_RE

    out = [dict(r) for r in regions]
    used = {str(n).upper() for r in out for n in r.get("labels") or ()}
    for name, x, y in numbers:
        if name.upper() in used or OUTDOOR_SPACE_RE.search(name):
            continue
        around = [r for r in out if len(r.get("polygon_pdf_pts") or ()) >= 3 and Polygon(r["polygon_pdf_pts"]).buffer(0).contains(Point(x, y))]
        r = min(around, key=lambda r: float(r.get("area_m2") or 0.0), default=None)
        if (r is None or r.get("role") != "named_region" or float(r.get("area_m2") or 0.0) < OPEN_PLAN_M2
                or OUTDOOR_SPACE_RE.search(str(r.get("display_name")))):
            continue
        used.add(name.upper())
        r["labels"] = [*(r.get("labels") or ()), name]
        r["display_name"] = " / ".join([str(r.get("display_name")), name])
    return out


CLOSE_UP_PT, CUT_OFF_PT = 110.0, 12.0
OPEN_PLAN_M2 = 18.0


# floor this large, and larger than the room it lies open to, is a space nobody named: a void or a room whose name was not read
MOST_GIVEN_TO_A_SMALLER_ROOM_M2 = 10.0


OUTER_WALL_MM = 450.0


LEAF_MM = 65.0                       # thickness an open door's leaf is drawn at
BENCH_DEEP_MM = (420.0, 950.0)
WIDER_THAN_A_PARTITION_MM = 300.0
_WASHED_IN_RE = re.compile(r"\b(?:BATH|BATHROOM|ENS|ENSUITE|WET ROOM|SHR|SHOWER|WC|TOILET|PDR|POWDER)\b", re.IGNORECASE)


def _open_door_leaves(lines, openings, *, mm_per_pt: float) -> list[Any]:
    """The leaves of doors drawn standing open: from one jamb, square to the wall, as long as the doorway is wide and thinner than a wall."""
    from shapely.geometry import box

    level = [(round(b[1], 2), b[0], b[2]) for q in lines if (b := q.bounds)[3] - b[1] < 0.05 and b[2] - b[0] > 0.5]
    plumb = [(round(b[0], 2), b[1], b[3]) for q in lines if (b := q.bounds)[2] - b[0] < 0.05 and b[3] - b[1] > 0.5]
    out, near = [], 90.0 / mm_per_pt
    for o in openings or ():
        b = o.get("bounds_pdf_pts") or ()
        if o.get("opening_category") not in ("door", "hinged_door") or len(b) != 4:
            continue
        flat = b[2] - b[0] >= b[3] - b[1]                                     # the wall runs across the page
        ends, faces = ((b[0], b[2]), (b[1], b[3])) if flat else ((b[1], b[3]), (b[0], b[2]))
        wide = ends[1] - ends[0]
        sides = [(at, lo, hi) for at, lo, hi in (plumb if flat else level) if abs((hi - lo) - wide) <= 0.08 * wide and min(abs(at - e) for e in ends) <= near
                 and min(abs(e - f) for e in (lo, hi) for f in faces) <= near and (hi <= faces[1] + near or lo >= faces[0] - near)]
        for i, one in enumerate(sides):
            for other in sides[i + 1:]:
                if 0.0 < abs(one[0] - other[0]) * mm_per_pt <= LEAF_MM and abs(one[1] - other[1]) <= 1.0 and abs(one[2] - other[2]) <= 1.0:
                    x0, x1 = sorted((one[0], other[0]))
                    lo, hi = min(one[1], other[1]), max(one[2], other[2])
                    out.append(box(x0, lo, x1, hi) if flat else box(lo, x0, hi, x1))
    return out


def _is_a_bench(cell, mm_per_pt: float) -> bool:
    """A vanity or bench front with its basins cut out of it, which leaves strips no wider than a wall round them."""
    x0, y0, x1, y1 = cell.bounds
    whole = (x1 - x0) * (y1 - y0)
    return (BENCH_DEEP_MM[0] <= min(x1 - x0, y1 - y0) * mm_per_pt <= BENCH_DEEP_MM[1] and cell.convex_hull.area >= 0.97 * whole
            and 0.4 * whole <= cell.area <= 0.97 * whole and not cell.buffer(-WIDER_THAN_A_PARTITION_MM / 2.0 / mm_per_pt, join_style=2).is_empty)


MOST_GAINED_SHARE = 0.35


def shared_once_named(regions, share_out, lifts=()) -> list[dict[str, Any]]:
    """The floor shared out again once doors have named more rooms: to the rooms they named, to wet rooms, and a little to any other.

    Not where the rooms were closed by painted walls or a lift was found: what is left over there is wall, lift and duct."""
    from shapely.geometry import Polygon
    from shapely.ops import unary_union

    before = [dict(r) for r in regions]
    if lifts or any("painted_walls" in str(r.get("room_basis") or "") for r in before):
        return before
    shape = lambda r: Polygon(r["polygon_pdf_pts"]).buffer(0) if len(r.get("polygon_pdf_pts") or ()) >= 3 else Polygon()
    after = {str(r.get("region_id")): r for r in share_out(before)}
    out, grown = [], []
    for r in before:
        new = after.get(str(r.get("region_id")))
        if r.get("role") != "named_region" or new is None:
            out.append(r)
            continue
        was, now = float(r.get("area_m2") or 0.0), float(new.get("area_m2") or 0.0)
        name = str(r.get("display_name") or "")
        if now > was and (r.get("name_basis") == "a_door_opens_into_it" or _WASHED_IN_RE.search(name) or now - was <= MOST_GAINED_SHARE * was):
            out.append(new)
            grown.append(shape(new))
        else:
            out.append(r)
    taken = unary_union(grown) if grown else Polygon()
    return [r for r in out if r.get("role") != "unclassified_enclosed_region" or shape(r).is_empty or shape(r).intersection(taken).area < 0.5 * shape(r).area]


def floor_given_to_its_rooms(outer_wall, regions, words, drawings, openings, *, mm_per_pt: float, wall_stroke_pt: float, solid_walls=(), stairs=(),
                             keep=(), names=()) -> list[dict[str, Any]]:
    """The regions, with the floor inside the outer wall that no room reached given to the room it lies open to.

    Walls are taken out and every wall line parts the floor. A piece with wall all round it is a cupboard of its own, named from what is
    printed in it. Stairs are left alone, and so is any larger closed space with no name: that still shows as floor not read.
    A region nothing named is shared out the same way, and stays on the list only for what is left of it."""
    from shapely.geometry import Point, Polygon, box
    from shapely.ops import polygonize, unary_union

    from pb_residential_wall_envelope import OUTDOOR_SPACE_RE, WALL_CELL_MM, _face_lines, _nicks_closed, _opening_closures, outline_shape

    outline = outline_shape(outer_wall)
    if outline is None or not regions:
        return [dict(r) for r in regions]
    m2, mm = (mm_per_pt / 1000.0) ** 2, 1.0 / mm_per_pt
    faces = _face_lines(drawings, None, 0.97 * wall_stroke_pt) + _opening_closures(openings)
    # an outer wall open at a nick in one corner is no wall at all to what follows; nicks indoors are benches, treads and ducts
    faces += [line for line in _nicks_closed(faces, mm_per_pt) if outline.boundary.distance(line) * mm_per_pt <= OUTER_WALL_MM]
    drawn = unary_union(faces) if faces else Polygon()
    half = WALL_CELL_MM / 2.0 * mm
    leaves = unary_union(_open_door_leaves(getattr(drawn, "geoms", [drawn]), openings, mm_per_pt=mm_per_pt))
    in_the_way = [c for c in polygonize(drawn) if c.buffer(-half, join_style=2).is_empty and not _is_a_bench(c, mm_per_pt)]
    strips = unary_union(in_the_way).difference(leaves.buffer(0.01, join_style=2))
    walls = [strips.difference(strips.buffer(-half, join_style=2).buffer(half, join_style=2))]       # floorboards and bench lines side by side are no wall
    walls += [box(*(float(v) for v in o["bounds_pdf_pts"])) for o in openings or () if len(o.get("bounds_pdf_pts") or ()) == 4 and o.get("axis") != "angled"]
    solid = unary_union([*walls, *solid_walls, *(stair_shape(s).buffer(SOLID_TOUCH_MM * mm, join_style=2) for s in stairs or ())])
    shapes = [Polygon(r["polygon_pdf_pts"], [h for h in r.get("interior_hole_rings_pdf_pts") or () if len(h) >= 3]).buffer(0)
              if len(r.get("polygon_pdf_pts") or ()) >= 3 else Polygon() for r in regions]
    nameless = {i: s for i, s in enumerate(shapes) if regions[i].get("role") != "named_region" and str(regions[i].get("region_id") or "") not in keep}
    shapes = [Polygon() if i in nameless else s for i, s in enumerate(shapes)]
    started_at = [s.area for s in shapes]
    line = drawn.buffer(10.0 * mm).difference(leaves.buffer(12.0 * mm, join_style=2))
    thin = MIN_CUPBOARD_WIDTH_MM / 2.0 * mm
    out, gap = [dict(r) for r in regions], SKIN_MM * mm
    wall_side = solid.buffer(25.0 * mm, join_style=2)
    # the edge of a shower, or its glass: far thinner than a wall, with floor on both sides of it
    slim = [c for c in in_the_way if c.buffer(-THINNEST_WALL_MM / 2.0 * mm, join_style=2).is_empty]
    thick = unary_union([*(c for c in in_the_way if not c.buffer(-THINNEST_WALL_MM / 2.0 * mm, join_style=2).is_empty), *solid_walls]).buffer(5.0 * mm, join_style=2)
    glass = unary_union([c for c in slim if c.boundary.intersection(thick).length <= 0.3 * c.length]).buffer(0.01, join_style=2)
    solid_when_wet = solid.difference(glass) if not glass.is_empty else solid
    wall_side_when_wet = solid_when_wet.buffer(25.0 * mm, join_style=2) if not glass.is_empty else wall_side
    washed_in = [bool(_WASHED_IN_RE.search(str(r.get("display_name") or ""))) and "/" not in str(r.get("display_name")) for r in regions]
    is_wet = lambda k: k < len(washed_in) and washed_in[k]
    made = 0
    boards = strips.buffer(-half, join_style=2).buffer(half, join_style=2)

    def as_one(k, piece):
        others = unary_union([s for j, s in enumerate(shapes) if j != k])
        one = unary_union([shapes[k], piece]).buffer(gap / 2.0 + 0.01, join_style=2).buffer(-gap / 2.0 - 0.01, join_style=2)
        one = unary_union([one.difference(unary_union([solid_when_wet if is_wet(k) else solid, others])), shapes[k], piece.difference(others)]).buffer(0)
        one = max(getattr(one, "geoms", [one]), key=lambda g: g.area)
        # a slit left between two lines side by side is not a wall to run skirting round
        return Polygon(one.exterior, [h for h in one.interiors if not Polygon(h).buffer(-THINNEST_WALL_MM / 2.0 * mm, join_style=2).is_empty])

    def touches_by_a_hair(one, room, piece) -> bool:
        """The two hold together only at a neck far too narrow to walk or reach through: a thin wall stands between them."""
        core = one.buffer(-HAIR_NECK_MM / 2.0 * mm, join_style=2)
        return one.area >= room.area + 0.9 * piece.area and not any(
            g.intersection(room).area >= 0.5 * room.area and g.intersection(piece).area >= 0.3 * piece.area for g in getattr(core, "geoms", [core]))

    passages = [box(*(float(v) for v in o["bounds_pdf_pts"])) for o in openings or ()
                if (o.get("opening_category") or o.get("category")) == "open_passage" and o.get("axis") != "angled" and len(o.get("bounds_pdf_pts") or ()) == 4]

    def through_an_open_passage(piece):
        """The one room this floor opens into where a passage with no door in it is drawn: the far end of a robe behind its shelves."""
        reached = {(k, i) for i, p in enumerate(passages) if p.distance(piece) <= gap / 3.0 for k, room in enumerate(shapes)
                   if not room.is_empty and p.distance(room) <= gap / 3.0}
        if len({k for k, _i in reached}) != 1:
            return None, Polygon()
        k = next(iter(reached))[0]
        one = unary_union([shapes[k], piece, *(passages[i].buffer(gap / 3.0, join_style=2) for _k, i in reached)])
        one = one.difference(unary_union([s for j, s in enumerate(shapes) if j != k])).buffer(0)
        one = max(getattr(one, "geoms", [one]), key=lambda g: g.area)
        return (k, Polygon(one.exterior, one.interiors)) if is_sound(one) else (None, Polygon())

    def is_sound(one) -> bool:
        """The outline as it is written down does not cross itself."""
        return Polygon([(round(x, 3), round(y, 3)) for x, y in one.exterior.coords]).is_valid

    # first parted at every wall line, then, for what is left behind sinks and bench fronts, at walls alone
    for parted_by in (line.difference(boards), Polygon()):
        left = outline.difference(unary_union([*shapes, solid, parted_by]))
        left = left.buffer(-thin, join_style=2).buffer(thin, join_style=2)
        pieces = sorted((g for g in getattr(left, "geoms", [left]) if g.area * m2 >= MIN_CUPBOARD_M2), key=lambda g: -g.area)
        for piece in pieces:
            best, length, joined = None, OPEN_TO_A_ROOM_MM * mm, Polygon()
            by_a_hair = None
            for k, room in enumerate(shapes):
                if room.is_empty or piece.distance(room) > gap:
                    continue
                # where the two meet with no wall between them; a line alone is a bench, a shelf, a door track or a floor joint
                near = piece.exterior.intersection(room.buffer(gap, join_style=2))
                between = unary_union([piece, room]).buffer(gap / 2.0, join_style=2).buffer(-gap / 2.0, join_style=2).difference(unary_union([piece, room]))
                met = max(near.difference(wall_side_when_wet if is_wet(k) else wall_side).length, near.difference(between.intersection(drawn).buffer(gap * 1.1)).length)
                if met >= length:
                    one = as_one(k, piece)
                    if not touches_by_a_hair(one, room, piece):
                        best, length, joined = k, met, one
                    elif piece.area * m2 < MAX_CUPBOARD_M2 and (by_a_hair is None or met > by_a_hair[1]) and is_sound(one):
                        by_a_hair = (k, met, one)
            # a shower behind its glass: no other room can take it, as those beside it are across a wall, so it is part of this one
            if by_a_hair is not None and (best is None or joined.area < shapes[best].area + 0.9 * piece.area):
                best, length, joined = by_a_hair
            # floor with a room name of its own printed in it is that room, not more of the one beside it
            own = [] if piece.area * m2 < MIN_ROOM_M2 else [n for n in dict.fromkeys(t for t, x, y in names if piece.contains(Point(x, y))
                   and not OUTDOOR_SPACE_RE.search(t)) if best is None or n not in (out[best].get("labels") or ())]
            if best is None and not own and piece.area * m2 > MAX_CUPBOARD_M2:
                best, joined = through_an_open_passage(piece)
            if best is not None and not own:
                if str(out[best].get("region_id") or "") in keep:
                    continue
                had = started_at[best] if best < len(started_at) else 0.0
                given = shapes[best].area - had + piece.area
                is_void = any(re.search(r"\bVOID\b", str(n), re.IGNORECASE) for n in out[best].get("labels") or ())       # open air with little drawn in it
                if given > had and given * m2 >= MOST_GIVEN_TO_A_SMALLER_ROOM_M2 and not is_void:
                    continue
                one = joined
                if one.area < shapes[best].area + 0.9 * piece.area:
                    continue
                shapes[best] = one
                out[best].update(area_m2=round(one.area * m2, 3), polygon_pdf_pts=[[round(x, 3), round(y, 3)] for x, y in one.exterior.coords[:-1]],
                                 interior_hole_rings_pdf_pts=[[[round(x, 3), round(y, 3)] for x, y in h.coords[:-1]] for h in one.interiors],
                                 floor_given_back_m2=round(float(out[best].get("floor_given_back_m2") or 0.0) + piece.area * m2, 3))
                continue
            if own:
                made += 1
                shapes.append(piece)
                out.append({"region_id": f"named-floor-region-{made}", "labels": own, "display_name": " / ".join(own[:4]), "role": "named_region",
                            "area_m2": round(piece.area * m2, 3), "polygon_pdf_pts": [[round(x, 3), round(y, 3)] for x, y in piece.exterior.coords[:-1]],
                            "interior_hole_rings_pdf_pts": [[[round(x, 3), round(y, 3)] for x, y in h.coords[:-1]] for h in piece.interiors],
                            "holes_pdf_pts": [], "finish_hints": [], "room_basis": "named_space_left_inside_the_outer_wall"})
                continue
            printed = list(dict.fromkeys(SHORT_CUPBOARD_NAMES[t] for w in words or () if (t := str(w[4]).strip().upper().rstrip(".,")) in SHORT_CUPBOARD_NAMES
                                         and piece.contains(Point((float(w[0]) + float(w[2])) / 2.0, (float(w[1]) + float(w[3])) / 2.0))))
            if piece.area * m2 > MAX_CUPBOARD_M2 and printed in ([], ["FRIDGE SPACE"]):       # FR on a floor that size is a fire rating
                if _rooms_opening_into(piece, openings, [(s, r) for s, r in zip(shapes, out)], mm) >= HALL_DOORWAYS and not any(
                        NOT_FLOOR_RE.search(str(w[4])) and piece.contains(Point((float(w[0]) + float(w[2])) / 2.0, (float(w[1]) + float(w[3])) / 2.0)) for w in words or ()):
                    made += 1
                    shapes.append(piece)
                    out.append({"region_id": f"hall-left-region-{made}", "labels": ["HALL"], "display_name": "HALL (no name on plan)", "role": "named_region",
                                "area_m2": round(piece.area * m2, 3), "polygon_pdf_pts": [[round(x, 3), round(y, 3)] for x, y in piece.exterior.coords[:-1]],
                                "interior_hole_rings_pdf_pts": [[[round(x, 3), round(y, 3)] for x, y in h.coords[:-1]] for h in piece.interiors],
                                "holes_pdf_pts": [], "finish_hints": [], "name_basis": "three_or_more_doorways_open_into_it", "room_basis": "named_space_left_inside_the_outer_wall"})
                continue
            around = piece.buffer(330.0 * mm, join_style=2).difference(piece.buffer(200.0 * mm, join_style=2))
            host = next((k for k, room in enumerate(shapes) if not room.is_empty and around.intersection(room).area >= 0.97 * around.area), None)
            if host is None and not printed and any(around.intersection(Polygon(s.exterior)).area >= 0.97 * around.area for s in nameless.values() if s.geom_type == "Polygon" and not s.is_empty):
                continue
            if host is not None and not printed:                    # floor on every side: a table, and the floor runs on under it
                room = shapes[host]
                one = Polygon(room.exterior, [h for h in room.interiors if not Polygon(h).buffer(gap).contains(piece)])
                if one.area > room.area:
                    shapes[host] = one
                    out[host].update(area_m2=round(one.area * m2, 3), polygon_pdf_pts=[[round(x, 3), round(y, 3)] for x, y in one.exterior.coords[:-1]],
                                     interior_hole_rings_pdf_pts=[[[round(x, 3), round(y, 3)] for x, y in h.coords[:-1]] for h in one.interiors])
                continue
            made += 1
            name = " / ".join(printed) or "CUPBOARD (no name on plan)"
            shapes.append(piece)
            out.append({"region_id": f"cupboard-region-{made}", "labels": printed or ["CUPBOARD"], "display_name": name, "role": "named_region",
                        "area_m2": round(piece.area * m2, 3), "polygon_pdf_pts": [[round(x, 3), round(y, 3)] for x, y in piece.exterior.coords[:-1]],
                        "interior_hole_rings_pdf_pts": [], "holes_pdf_pts": [], "finish_hints": [], "room_basis": "closed_space_left_inside_the_outer_wall"})
    gone = set()
    for i, shape in nameless.items():
        rest = shape.difference(unary_union([*shapes, solid])).buffer(-thin, join_style=2).buffer(thin, join_style=2)
        rest = max(getattr(rest, "geoms", [rest]), key=lambda g: g.area)
        if rest.is_empty or rest.area * m2 < MIN_CUPBOARD_M2:
            gone.add(i)
        elif rest.area < 0.9 * shape.area:
            out[i].update(area_m2=round(rest.area * m2, 3), polygon_pdf_pts=[[round(x, 3), round(y, 3)] for x, y in rest.exterior.coords[:-1]])
    return [r for i, r in enumerate(out) if i not in gone]


HALL_DOORWAYS = 3


def _rooms_opening_into(piece, openings, rooms, mm: float) -> int:
    """How many named indoor rooms have a door of their own onto this floor."""
    from shapely.geometry import box

    from pb_residential_wall_envelope import OUTDOOR_SPACE_RE

    near, seen = 200.0 * mm, set()
    for o in openings or ():
        if len(o.get("bounds_pdf_pts") or ()) != 4 or o.get("opening_category") not in ("door", "hinged_door", "cavity_slider", "sliding_door", "open_passage"):
            continue
        b = [float(v) for v in o["bounds_pdf_pts"]]
        k = 0 if b[2] - b[0] >= b[3] - b[1] else 1
        mid, long = (b[k] + b[k + 2]) / 2.0, (b[k + 2] - b[k]) / 4.0
        across = [(mid - long, b[1] - near, mid + long, b[3] + near), (b[0] - near, mid - long, b[2] + near, mid + long)][k]
        at = box(*across)                          # straight through it, not round its ends
        if at.intersects(piece):
            seen |= {n for n, (shape, r) in enumerate(rooms) if not shape.is_empty and r.get("role") == "named_region" and at.intersects(shape)
                     and not OUTDOOR_SPACE_RE.search(str(r.get("display_name") or ""))}
    return len(seen)


HALL_CUPBOARD_RE = re.compile(r"^(?:LINEN|BROOM)(?:\s+(?:CUPBOARD|CPD))?$")
HALL_CLOSET_RE = re.compile(r"^(?:LINEN|BROOM|ROBE|CUPBOARD)(?:\s+(?:CUPBOARD|CPD|\d))?$")
THINNEST_WALL_MM = 40.0


def named_by_what_is_printed_inside(regions: Sequence[Mapping[str, Any]], names: Sequence[tuple[str, float, float]]) -> list[dict[str, Any]]:
    """A room reshaped away from its old names takes the one printed in it.

    Only where every name it carries is printed inside some other room, and none of them in this one."""
    from shapely.geometry import Point, Polygon

    shapes = [Polygon(r["polygon_pdf_pts"]).buffer(0) if len(r.get("polygon_pdf_pts") or ()) >= 3 else None for r in regions]
    out = []
    for i, r in enumerate(regions):
        labels = [str(n) for n in r.get("labels") or ()]
        here = list(dict.fromkeys(n for n, x, y in names if shapes[i] is not None and shapes[i].contains(Point(x, y))))
        elsewhere = {n for n, x, y in names for k, s in enumerate(shapes) if k != i and s is not None and s.contains(Point(x, y))}
        nameless = r.get("role") == "named_region" and str(r.get("display_name")).endswith("(no name on plan)") and not str(r.get("display_name")).startswith("STAIR")
        if nameless and here and not set(here) & elsewhere:                      # "L'DRY" printed in what looked like a cupboard
            r = {**r, "labels": here, "display_name": " / ".join(here)}
        elif r.get("role") == "named_region" and labels and here and not set(labels) & set(here) and set(labels) <= elsewhere:
            r = {**r, "labels": here, "display_name": " / ".join(here)}
        out.append(dict(r))
    return out


def outdoors_kept_outside(regions: Sequence[Mapping[str, Any]], outer_wall, *, mm_per_pt: float) -> list[dict[str, Any]]:
    """A deck read on through its door into the house gives that piece back to the room it cuts into.

    Only a piece the room closes round on its own is moved; anything else stays as it was read."""
    from shapely.geometry import Polygon

    from pb_residential_wall_envelope import OUTDOOR_SPACE_RE, outline_shape

    out, house = [dict(r) for r in regions], outline_shape(outer_wall)
    if house is None or house.is_empty or not mm_per_pt:
        return out
    m2 = (mm_per_pt / 1000.0) ** 2
    shape = {i: Polygon(r["polygon_pdf_pts"]).buffer(0) for i, r in enumerate(out) if r.get("role") == "named_region" and len(r.get("polygon_pdf_pts") or ()) >= 3}
    outdoor = {i for i in shape if OUTDOOR_SPACE_RE.search(str(out[i].get("display_name") or ""))}
    for i in outdoor:
        inside = shape[i].intersection(house)
        if inside.is_empty or inside.area > 0.4 * shape[i].area:
            continue
        for k in shape.keys() - outdoor:
            closed = shape[k].buffer(600.0 / mm_per_pt, join_style=2).buffer(-600.0 / mm_per_pt, join_style=2)
            for part in getattr(inside.intersection(closed), "geoms", [inside.intersection(closed)]):
                if part.geom_type != "Polygon" or part.area * m2 < 0.3 or part.buffer(-150.0 / mm_per_pt).is_empty:
                    continue
                room = shape[k].union(part).buffer(0.5, join_style=2).buffer(-0.5, join_style=2)
                rest = shape[i].difference(house)
                if room.geom_type != "Polygon" or rest.geom_type != "Polygon" or rest.is_empty:
                    continue
                for n, new in ((k, room), (i, rest)):
                    out[n].update(polygon_pdf_pts=[[round(x, 3), round(y, 3)] for x, y in list(new.exterior.coords)[:-1]],
                                  area_m2=round(float(out[n]["area_m2"]) + (new.area - shape[n].area) * m2, 3))
                    shape[n] = new
    return out


def without_wall_slits(regions, *, mm_per_pt: float) -> list[dict[str, Any]]:
    """Two lines side by side inside a room are thinner than any wall: the floor runs across, and no skirting runs round them."""
    from shapely.geometry import Polygon

    half, m2 = THINNEST_WALL_MM / 2.0 / mm_per_pt, (mm_per_pt / 1000.0) ** 2
    out = []
    for r in regions:
        rings = r.get("interior_hole_rings_pdf_pts") or []
        slits = [h for h in rings if len(h) < 3 or Polygon(h).buffer(0).buffer(-half, join_style=2).is_empty]
        if slits:
            r = dict(r, interior_hole_rings_pdf_pts=[h for h in rings if h not in slits],
                     area_m2=round(float(r["area_m2"]) + sum(Polygon(h).buffer(0).area for h in slits if len(h) >= 3) * m2, 3))
        out.append(r)
    return out
HAIR_NECK_MM = 50.0           # two spaces that hold together at no more than this are not open to each other
MIN_HALL_M2 = 1.5


def halls_by_their_doorways(regions, openings, outer_ring, *, mm_per_pt: float, outer_wall=None) -> list[dict[str, Any]]:
    """A space with no name on the plan, inside the outer wall and with three or more doorways into it, is the hall between those rooms.

    So is a floor named only after the linen or broom cupboard along it, when it is too big to be the cupboard."""
    from shapely.geometry import Polygon, box

    from pb_imperial_sheets import country_of_the_plans
    from pb_residential_wall_envelope import outline_shape

    overseas = country_of_the_plans()          # closets open off the hall on American plans, and each has its name printed
    outer = outline_shape(outer_wall) if outer_wall else Polygon(outer_ring).buffer(0) if outer_ring and len(outer_ring) >= 4 else None
    doorways = [box(*o["bounds_pdf_pts"]) for o in openings or () if o.get("bounds_pdf_pts")
                and o.get("opening_category") in ("door", "hinged_door", "cavity_slider", "open_passage", "sliding_door")]
    out = []
    for r in regions:
        row = dict(r)
        cupboards = [str(t).upper() for t in row.get("labels") or ()]
        along_it = HALL_CUPBOARD_RE if overseas is None or float(row.get("area_m2") or 0) <= MAX_ROBE_M2 else HALL_CLOSET_RE
        named_for_a_cupboard = bool(cupboards) and all(along_it.match(t) for t in cupboards) and float(row.get("area_m2") or 0) > MAX_CUPBOARD_M2
        if (row.get("role") == "unclassified_enclosed_region" or named_for_a_cupboard) and outer is not None and len(row.get("polygon_pdf_pts") or ()) >= 3:
            shape = Polygon(row["polygon_pdf_pts"]).buffer(0)
            if (shape.area * (mm_per_pt / 1000.0) ** 2 >= MIN_HALL_M2 and shape.intersection(outer).area >= 0.95 * shape.area
                    and sum(d.distance(shape) * mm_per_pt <= 150.0 for d in doorways) >= HALL_DOORWAYS):
                row.update(labels=["HALL", *cupboards] if named_for_a_cupboard else ["HALL"],
                           display_name=f"HALL / {cupboards[0]}" if named_for_a_cupboard else "HALL (no name on plan)", role="named_region", name_basis="three_or_more_doorways_open_into_it")
        out.append(row)
    return out


MIN_UNNAMED_ROOM_M2 = 1.0
NOT_FLOOR_RE = re.compile(r"\b(?:LIFT|VOID|RISER|DUCT|SHAFT|PLANTER|GARDEN|ROOF|SERVICES?)\b", re.IGNORECASE)


PAINTED_FLOOR_BASIS = "outline_of_filled_walls_and_their_openings_round_every_named_dwelling"
NAMED_WITHOUT_A_NAME = ("a_door_opens_into_it", "three_or_more_doorways_open_into_it")
LEAST_CELL_M2 = 1.2
MAX_ROBE_M2 = 12.0
STRANGER_SHARE = 0.03
MAX_CAR_PARK_M2 = 5000.0
_CAR_PARK_RE = re.compile(r"CAR\s?PARK(?:ING)?\b", re.IGNORECASE)


def rooms_between_painted_walls(outer_wall, regions, painted, openings, words, *, mm_per_pt: float, keep=(), names=(), columns=(), names_elsewhere=()) -> list[dict[str, Any]]:
    """The regions of a floor whose solid walls close round every dwelling, with each unnamed space given as the whole of what its walls close.

    Benches, beds and tiles drawn on the floor part a room into pieces, or hide it. The outer wall here was proved from the same solid
    walls and openings, so the spaces between them are the rooms. A room that carries a printed name is left as it was read."""
    from shapely.geometry import Point, Polygon, box
    from shapely.ops import unary_union

    from pb_residential_shaded_floor_outline import BASIS as TINTED_FLOOR_BASIS
    from pb_residential_wall_envelope import OUTDOOR_SPACE_RE, _named_dwellings, outline_shape

    outline = outline_shape(outer_wall)
    if outline is None or (outer_wall or {}).get("basis") not in (PAINTED_FLOOR_BASIS, TINTED_FLOOR_BASIS) or not painted:
        return [dict(r) for r in regions]
    m2, touch = (mm_per_pt / 1000.0) ** 2, SOLID_TOUCH_MM / mm_per_pt
    thin = MIN_CUPBOARD_WIDTH_MM / 2.0 / mm_per_pt
    boxes = [box(*(float(v) for v in o["bounds_pdf_pts"])) for o in openings or () if len(o.get("bounds_pdf_pts") or ()) == 4 and o.get("axis") != "angled"]
    boxes += [Polygon(o["corners_pdf_pts"]) for o in openings or () if o.get("axis") == "angled" and len(o.get("corners_pdf_pts") or ()) == 4]
    solid = unary_union([g.buffer(touch, join_style=2) for g in (*painted, *boxes, *columns)]).buffer(-touch, join_style=2)
    left = outline.difference(solid).buffer(-thin, join_style=2).buffer(thin, join_style=2)
    cells = sorted((g for g in getattr(left, "geoms", [left]) if g.geom_type == "Polygon" and LEAST_CELL_M2 <= g.area * m2 <= (
                    MAX_CAR_PARK_M2 if outer_wall.get("basis") == TINTED_FLOOR_BASIS or any(_CAR_PARK_RE.match(t) and g.contains(Point(x, y)) for t, x, y in names) else MAX_ROOM_M2)), key=lambda g: -g.area)

    def nameless(r) -> bool:
        labels = [str(t) for t in r.get("labels") or ()]
        if labels and all(CUPBOARD_RE.match(t) for t in labels) and float(r.get("area_m2") or 0.0) > MAX_ROBE_M2 and str(r.get("region_id") or "") not in keep:
            return True          # the robe is one corner of it, and names no room that size
        return (str(r.get("region_id") or "") not in keep
                and (r.get("role") != "named_region" or r.get("name_basis") in NAMED_WITHOUT_A_NAME or "no name on plan" in str(r.get("display_name") or "")))

    shapes = [Polygon(r["polygon_pdf_pts"]).buffer(0) if len(r.get("polygon_pdf_pts") or ()) >= 3 else Polygon() for r in regions]
    # one traced space over two or more rooms, each with its name in it and closed by the walls, is those rooms
    with_name = [c for c in cells if any(c.contains(Point(x, y)) for _t, x, y in names)]
    merged = {i for i, s in enumerate(shapes) if not s.is_empty and str(regions[i].get("region_id") or "") not in keep
              and len(inner := [c for c in with_name if c.intersection(s).area >= MOSTLY * c.area]) >= 2
              and sum(c.area for c in inner) >= COVERED * s.area}
    if (outer_wall or {}).get("basis") == TINTED_FLOOR_BASIS:
        # walls at every angle: what was traced along square lines there gives way to the spaces the walls themselves close
        merged |= {i for i, s in enumerate(shapes) if not s.is_empty and str(regions[i].get("region_id") or "") not in keep
                   and not OUTDOOR_SPACE_RE.search(str(regions[i].get("display_name") or ""))
                   and (sum(c.intersection(s).area for c in cells) >= COVERED * s.area or any(c.intersection(s).area >= MOSTLY * c.area for c in cells))}
    named = [s for i, (r, s) in enumerate(zip(regions, shapes)) if not nameless(r) and i not in merged and not s.is_empty]
    dwellings = [(name, Point(at)) for name, at in _named_dwellings(words)]
    printed = [(str(w[4]).strip(), Point((float(w[0]) + float(w[2])) / 2.0, (float(w[1]) + float(w[3])) / 2.0)) for w in words or ()]
    gone: set[int] = set(merged)
    made: list[dict[str, Any]] = []
    split = unary_union([shapes[i] for i in merged])
    queue = list(cells)
    for cell in queue:
        if merged and cell.intersection(split).area > STRANGER_SHARE * cell.area:
            # a laundry or an entry read as a room of its own keeps its floor; the rest of the space is still a room
            own = [s for s in named if cell.intersection(s).area >= INSIDE * s.area]
            rest = cell.difference(unary_union(own).buffer(0.01, join_style=2)).buffer(-thin, join_style=2).buffer(thin, join_style=2) if own else cell
            cell, *others = sorted(getattr(rest, "geoms", [rest]), key=lambda g: -g.area)
            if own:                                                # a laundry nook cut off from it by the entry is read by its own name
                queue += [g for g in others if g.area * m2 >= MIN_CUPBOARD_M2 and any(g.contains(Point(x, y)) for _t, x, y in names)]
            if cell.is_empty or cell.area * m2 < MIN_CUPBOARD_M2:
                continue
        if any(cell.intersection(s).area > STRANGER_SHARE * cell.area for s in named) or any(OUTDOOR_SPACE_RE.search(t) and cell.contains(p) for t, p in printed):
            continue
        gone |= {i for i, s in enumerate(shapes) if nameless(regions[i]) and not s.is_empty and cell.intersection(s).area >= MOSTLY * s.area}
        row = {"region_id": f"painted-wall-region-{len(made) + 1}", "labels": [], "display_name": "Unlabelled region \u2014 review",
               "role": "unclassified_enclosed_region", "area_m2": round(cell.area * m2, 3),
               "polygon_pdf_pts": [[round(x, 3), round(y, 3)] for x, y in cell.exterior.coords[:-1]],
               "interior_hole_rings_pdf_pts": [[[round(x, 3), round(y, 3)] for x, y in h.coords[:-1]] for h in cell.interiors],
               "holes_pdf_pts": [], "finish_hints": [], "room_basis": "closed_by_the_painted_walls_and_their_openings"}
        if inside := [name for name, p in dwellings if cell.contains(p)]:
            row["dwelling"] = inside[0]
        found = sorted(dict.fromkeys(t for t, x, y in names if cell.contains(Point(x, y)) and not OUTDOOR_SPACE_RE.search(t)), key=lambda t: bool(CUPBOARD_RE.match(t)))
        if cell.area * m2 > MAX_ROOM_M2:                              # a lobby whose door was not read names no car park
            found = [t for t in found if _CAR_PARK_RE.match(t)]
        if found and not (all(CUPBOARD_RE.match(t) for t in found) and cell.area * m2 > MAX_ROBE_M2):       # a robe is one corner of a room that size
            row.update(labels=found, display_name=" / ".join(found[:4]), role="named_region", name_basis="pdf_text_inside_the_space")
        elif other := sorted(dict.fromkeys(t for t, x, y in names_elsewhere if cell.contains(Point(x, y)) and not OUTDOOR_SPACE_RE.search(t)), key=lambda t: bool(CUPBOARD_RE.match(t))):
            row.update(labels=other, display_name=" / ".join(other[:4]), role="named_region", name_basis="named_on_the_sheet_that_draws_this_flat")
        made.append(row)
    return [dict(r) for i, r in enumerate(regions) if i not in gone] + made


def rooms_by_their_door(regions, openings, words, *, mm_per_pt: float, outer_wall=None, stairs=()) -> list[dict[str, Any]]:
    """A closed space inside the outer wall with a door into it is a room, though its name was not read: its floor is counted under "no name on plan".

    A lift, a duct or a void may have a door too, so a space with such a word printed in it stays as it was, and so does one a stair fills.
    """
    from shapely.geometry import Point, Polygon, box

    from pb_residential_wall_envelope import outline_shape

    outer = outline_shape(outer_wall)
    if outer is None:
        return [dict(r) for r in regions]
    doors = [box(*o["bounds_pdf_pts"]) for o in openings or () if len(o.get("bounds_pdf_pts") or ()) == 4
             and (o.get("opening_category") in ("door", "hinged_door", "cavity_slider") or o.get("evidence_basis") == "white_leaf_shut_in_the_wall")]
    flights = [stair_shape(s) for s in stairs or () if len(s.get("bbox_pdf_pts") or ()) == 4]
    climbs = [stair_shape(s) for s in stairs or () if not s.get("directions") and sum(s.get("tread_lines") or ()) >= FEWEST_TREADS_TO_A_STOREY]
    out = []
    for r in regions:
        row = dict(r)
        if row.get("role") == "unclassified_enclosed_region" and len(row.get("polygon_pdf_pts") or ()) >= 3 and not row.get("roof_below"):
            space = Polygon(row["polygon_pdf_pts"]).buffer(0)      # a whole stair stands in it: the rest of the space is its landings
            m2, stair = (mm_per_pt / 1000.0) ** 2, max((c.intersection(space).area for c in climbs), default=0.0)
            if space.intersection(outer).area >= 0.95 * space.area and stair > 0.2 * space.area and (space.area - stair) * m2 >= MIN_UNNAMED_ROOM_M2:
                row.update(labels=["STAIR"], display_name="STAIR (no name on plan)", role="named_region", name_basis="a_whole_stair_is_drawn_in_it")
        if row.get("role") == "unclassified_enclosed_region" and len(row.get("polygon_pdf_pts") or ()) >= 3 and not row.get("roof_below"):
            shape = Polygon(row["polygon_pdf_pts"]).buffer(0)
            if (shape.area * (mm_per_pt / 1000.0) ** 2 >= MIN_UNNAMED_ROOM_M2 and shape.intersection(outer).area >= 0.95 * shape.area
                    and any(d.distance(shape) * mm_per_pt <= 150.0 for d in doors)
                    and not any(f.intersection(shape).area > 0.2 * shape.area for f in flights)
                    and not any(NOT_FLOOR_RE.search(str(w[4])) and shape.contains(Point((float(w[0]) + float(w[2])) / 2, (float(w[1]) + float(w[3])) / 2)) for w in words or ())):
                row.update(labels=["ROOM"], display_name=f"MAIN ROOM OF {row['dwelling']} (no name on plan)" if row.get("dwelling") else "ROOM (no name on plan)", role="named_region", name_basis="a_door_opens_into_it")
        out.append(row)
    return out
