"""Residential roof, gable, eaves/soffit, fascia, gutter, downpipe, external finish & live trade costing.

100% general across residential houses and apartments — zero job-specific rules,
zero fabricated gables/overhangs/stud spacings, exact-cent Decimal costing with
standard editable estimating rate defaults and full live user editability.
"""
from __future__ import annotations

from collections import Counter
import csv
from decimal import Decimal, ROUND_HALF_UP
import io
import math
from pathlib import Path
import re
from typing import Any, Iterable, Mapping, Optional, Sequence

import fitz
from shapely.geometry import Polygon, box
from shapely.ops import unary_union
from pb_region import costing_in_local_units, current, say, starting_rate, tax_rate
from pb_residential_sheet_keys import in_a_key
from pb_shared_native_vector_inventory import page_text
from pb_page_lettering import page_lettering

ROOF_EXTERIOR_COSTING_SCHEMA_VERSION = "1.0.0"

_CENT = Decimal("0.01")
_HUNDRED = Decimal("100")

_ROOF_PITCH_RE = re.compile(
    r"(?:ROOF\s+SHEETING\s*@?\s*|PITCH\s*[:=@]?\s*|@\s*)(\d{1,2}(?:\.\d+)?)\s*(?:[°º]|DEG(?:REES?)?)(?:\s*PITCH)?"
    # "Roof @ 3o Pitch", "30° initial pitch": the degree sign may be typed as a letter o, but only where the word follows
    r"|(?<![\d.])(\d{1,2}(?:\.\d+)?)\s*(?:[°ºo]|DEG(?:REES?)?)\s*(?:INITIAL\s+|ROOF\s+)?PITCH",
    re.IGNORECASE,
)
_ROOF_MATERIAL_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("colorbond_sheet_roofing", re.compile(r"\bCOLORBOND\b.*?\bROOF(?:ING)?\b|\bROOF\s+SHEETING\b.*\bCOLORBOND\b|\bCOLORBOND\s+(?:SHEET|ROOF|CUSTOM\s+ORB|TRIMDEK|KLIP-?LOK)\b", re.IGNORECASE)),
    ("metal_sheet_roofing", re.compile(r"\b(?:SHEET\s+ROOFING|METAL\s+ROOF(?:ING)?|CORRUGATED\s+ROOF|ZINCALUME(?!\s+(?:FLASHINGS?|VALLEYS?|CAPPINGS?))|TRIMDEK)\b", re.IGNORECASE)),
    ("roof_tiles", re.compile(r"\b(?:CONCRETE|TERRACOTTA)\s+ROOF\s+TILES?\b|\bTILED\s+ROOF\b", re.IGNORECASE)),
)
_FASCIA_GUTTER_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("colorbond_fascia_and_gutter", re.compile(r"\bCOLORBOND\s+(?:FASCIA|GUTTER)|GUTTERS?\s+TO\s+BE\s+(?:SELECTED\s+)?COLORBOND\b", re.IGNORECASE)),
    ("box_gutter", re.compile(r"\bBOX\s+GUTTER\b", re.IGNORECASE)),
    ("quad_eaves_gutter", re.compile(r"\b(?:QUAD|EAVES?)\s+GUTTER\b", re.IGNORECASE)),
)
_SOFFIT_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("fc_sheet_soffit", re.compile(r"\b(?:4\.5\s*MM|6\s*MM)?\s*(?:F/?C|FIBRE\s+CEMENT)\s+(?:SHEET(?:ING)?|SOFFIT|EAVE)\b|\bEAVES?\s+OVERHANG\b.*?(?:F/?C|FIBRE\s+CEMENT)\b", re.IGNORECASE)),
    ("plasterboard_soffit", re.compile(r"\b(?:GYPROCK|PLASTERBOARD)\s+(?:EAVE|SOFFIT)\b", re.IGNORECASE)),
    ("timber_lined_soffit", re.compile(r"\b(?:TIMBER|VJ|CEDAR)\s+(?:LINED\s+)?(?:EAVE|SOFFIT)\b", re.IGNORECASE)),
)
_EXTERNAL_CLADDING_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("scyon_axon_cladding", re.compile(r"\bSCYON\b.*?\bAXON\b|\bAXON\s+WALL\s+CLADDING\b", re.IGNORECASE)),
    ("james_hardie_weatherboard_cladding", re.compile(r"\b(?:JAMES\s+HARDIE|NEWPORT\s+BOARD|LINEA|STRIA|MATRIX)\b.*?\bCLADDING\b|\bNEWPORT\s+BOARD\b", re.IGNORECASE)),
    ("brick_veneer", re.compile(r"\b(?:BRICK\s+VENEER|FACE\s+BRICK(?:WORK)?)\b", re.IGNORECASE)),
    ("rendered_masonry", re.compile(r"\b(?:RENDERED?\s+(?:BRICK|BLOCK|MASONRY|WALL)|ACRYLIC\s+RENDER)\b", re.IGNORECASE)),
    ("stone_clad_piers", re.compile(r"\bBRICK\s+PIER\b.*?\bSTONE\b|\bSTONE\s+CLADDING\b", re.IGNORECASE)),
    ("fc_or_general_cladding", re.compile(r"\b(?:FC\s+SHEET\s+CLADDING|WEATHERBOARD\s+CLADDING|WALL\s+CLADDING|COLORBOND\s+WALL)\b", re.IGNORECASE)),
)
_GABLE_RE = re.compile(r"\b(?:GABLE\s+END|DUTCH\s+GABLE|GABLE\s+WALL|GABLE\s+ROOF|BARGE\s*BOARD|GABLE\s+INFILL)\b", re.IGNORECASE)
_OUTDOOR_AREA_RE = re.compile(r"\b(ALFRESCO|PATIO|PORCH|VERANDAH|DECK)\b[\s:|]*(\d{1,3}(?:\.\d{1,2})?)\s*m[²2]", re.IGNORECASE)
_EAVE_OVERHANG_EXPLICIT_RE = re.compile(r"\b(?:EAVES?|OVERHANG)\s*(?:WIDTH|OF|AT|:|=)?\s*(300|450|500|600|750|900)\s*(?:MM)?\b", re.IGNORECASE)
_VALID_EAVE_MM = frozenset({300, 450, 500, 600, 750, 900})


def _money(val: Decimal) -> Decimal:
    return val.quantize(_CENT, rounding=ROUND_HALF_UP)


def _polygon_from_region(region: Mapping[str, Any]) -> Optional[Polygon]:
    pts = region.get("polygon_pdf_pts")
    if not pts or len(pts) < 3:
        return None
    holes = region.get("interior_hole_rings_pdf_pts") or ()
    poly = Polygon(pts, holes)
    if not poly.is_valid:
        poly = poly.buffer(0)
    if poly.is_empty or poly.geom_type != "Polygon":
        return None
    return poly


_CEILING_SQUARESET_ROOM_RE = re.compile(
    r"\b(?:SQUARE[\s-]*SET|SQ\.?\s*SET)\s+CEILING(?:\s+JUNCTION)?\s+(?:IN|TO|FOR)\s+(ENSUITE|ENS\.?|BATHROOM|BATH|KITCHEN|LIVING|DINING|ENTRY|LAUNDRY|WC|TOILET|HALL(?:WAY)?|MASTER(?:\s+BED)?|BED\s*\d+|MEDIA)\b",
    re.IGNORECASE,
)
_CEILING_SQUARESET_ALL_RE = re.compile(
    r"\b(?:SQUARE[\s-]*SET|SQ\.?\s*SET)\s+(?:(?:CEILINGS?|CORNICES?)\s+)?(?:THROUGHOUT|TO\s+ALL)\b|\bALL\s+CEILING(?:S|\s+AREAS?)?\s+(?:TO\s+BE\s+)?(?:SQUARE[\s-]*SET|SQ\.?\s*SET)\b",
    re.IGNORECASE,
)
_PRINTED_CORNICE_RE = re.compile(r"(?<!SET )\bCORNICE\b", re.IGNORECASE)
_ROOM_TITLE_RE = re.compile(
    r"^(?:ENSUITE|ENS\.?|BATH(?:ROOM)?|KITCHEN|LIVING|DINING|ENTRY|LAUNDRY|L'DRY|WC|TOILET|HALL(?:WAY)?|PASSAGE|MASTER(?:\s+BED)?|BED\s*\d+|MEDIA|GARAGE|ROBE|WIR|WIP|PANTRY|STUDY)$",
    re.IGNORECASE,
)


def _rooms_printed_with_a_cornice(page: fitz.Page) -> set[str]:
    """Rooms whose own ceiling note names a cornice, e.g. GARAGE / PLASTERBOARD / COVED CORNICE."""
    lines = []
    for block in page_lettering(page).get("blocks", ()):
        for line in block.get("lines", ()):
            text = " ".join("".join(s["text"] for s in line["spans"]).split())
            if text:
                lines.append((text, line["bbox"], tuple(round(v) for v in line["dir"])))
    titles = [x for x in lines if _ROOM_TITLE_RE.match(x[0])]
    cornice: set[str] = set()
    square: set[str] = set()
    for text, b, way in lines:
        is_square = bool(re.search(r"\bSQ(?:UARE|\.)?[\s-]*SET\b", text, re.IGNORECASE))
        if not is_square and not _PRINTED_CORNICE_RE.search(text):
            continue
        cx, cy = (b[0] + b[2]) / 2, (b[1] + b[3]) / 2
        along, down = (0, 1) if way[0] else (1, 0)
        near = []
        for name, t, tway in titles:
            if tway != way:
                continue
            d = (abs((t[0] + t[2]) / 2 - cx), abs((t[1] + t[3]) / 2 - cy))
            if d[along] <= 35.0 and d[down] <= 45.0:
                near.append((d[down] + d[along], name.upper()))
        if near:
            (square if is_square else cornice).add(min(near)[1])
    return cornice - square


def _rooms_a_note_means(page: fitz.Page, token: str, regions: Sequence[Mapping[str, Any]]) -> set[str]:
    """The one room a note stands closest to, when several rooms answer to the name in it."""
    pattern = _ROOM_TARGET_NORMALISE.get(token) or re.compile(re.escape(token), re.IGNORECASE)
    rooms = [(str(g.get("region_id")), poly) for g in regions
             if pattern.search(str(g.get("display_name") or "")) and (poly := _polygon_from_region(g)) is not None]
    if page.rotation or len(rooms) < 2:
        return {rid for rid, _ in rooms}
    notes = [b for b in page.get_text("blocks")
             if any(m.group(1).upper().strip(".") == token for m in _CEILING_SQUARESET_ROOM_RE.finditer(" ".join(b[4].split())))]
    if not notes:
        return {rid for rid, _ in rooms}
    return {min(rooms, key=lambda x: x[1].distance(box(*b[:4])))[0] for b in notes}


_CEILING_SHADOWLINE_RE = re.compile(r"\b(?:P50\s+)?SHADOW[\s-]*LINE\s*(?:CEILING|JUNCTION|CORNICE|STOP)?\b", re.IGNORECASE)
_CORNICE_STYLE_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("cove_55mm", re.compile(r"\b55\s*MM\s*(?:COVE|STANDARD)?\s*CORNICE\b|\bCOVE\s*55\b", re.IGNORECASE)),
    ("cove_75mm", re.compile(r"\b75\s*MM\s*(?:COVE|STANDARD)?\s*CORNICE\b|\bCOVE\s*75\b", re.IGNORECASE)),
    ("cove_90mm", re.compile(r"\b90\s*MM\s*(?:COVE|STANDARD)?\s*CORNICE\b|\bCOVE\s*90\b", re.IGNORECASE)),
    ("symphony_cornice", re.compile(r"\bSYMPHONY\b.*?\bCORNICE\b|\bCORNICE\b.*?\bSYMPHONY\b", re.IGNORECASE)),
    ("trio_cornice", re.compile(r"\bTRIO\b.*?\bCORNICE\b|\bCORNICE\b.*?\bTRIO\b", re.IGNORECASE)),
    ("alto_cornice", re.compile(r"\bALTO\b.*?\bCORNICE\b|\bCORNICE\b.*?\bALTO\b", re.IGNORECASE)),
    ("tempo_cornice", re.compile(r"\bTEMPO\b.*?\bCORNICE\b|\bCORNICE\b.*?\bTEMPO\b", re.IGNORECASE)),
    ("concerto_cornice", re.compile(r"\bCONCERTO\b.*?\bCORNICE\b|\bCORNICE\b.*?\bCONCERTO\b", re.IGNORECASE)),
    ("stepped_cornice", re.compile(r"\bSTEPPED\s+CORNICE\b|\b3[\s-]*STEP\s+CORNICE\b", re.IGNORECASE)),
    ("colonial_or_scotia_cornice", re.compile(r"\b(?:COLONIAL|VICTORIAN|SCOTIA)\s+CORNICE\b", re.IGNORECASE)),
    ("shadowline_cornice", re.compile(r"\bSHADOW[\s-]*LINE\s+CORNICE\b", re.IGNORECASE)),
    ("standard_cove_cornice", re.compile(r"\bCOVE\s+CORNICE\b", re.IGNORECASE)),
    ("cornice_unspecified_style", re.compile(r"\bCORNICE\b", re.IGNORECASE)),
)
_SOFFIT_BEADING_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("timber_scotia_beading", re.compile(r"\b(?:TIMBER\s+)?(?:SOFFIT|EAVE[S]?)\s+SCOTIA\b|\bSCOTIA\s+(?:TO\s+)?(?:EAVE|SOFFIT)\b|\b(?:18|19|25|30)\s*[xX×]\s*(?:18|19|25|30)\s*(?:MM)?\s*(?:TIMBER\s+)?SCOTIA\b", re.IGNORECASE)),
    ("timber_quad_beading", re.compile(r"\b(?:TIMBER\s+)?(?:SOFFIT|EAVE[S]?)\s+QUAD\b|\bQUAD\s+(?:BEAD(?:ING)?\s+)?(?:TO\s+)?(?:EAVE|SOFFIT)\b|\b(?:18|19|25|30)\s*[xX×]\s*(?:18|19|25|30)\s*(?:MM)?\s*(?:TIMBER\s+)?QUAD\b", re.IGNORECASE)),
    ("timber_beading", re.compile(r"\bTIMBER\s+BEAD(?:ING)?\b|\b(?:SOFFIT|EAVE[S]?)\s+BEAD(?:ING)?\b|\bEAVE[S]?\s+MOULD(?:ING)?\b", re.IGNORECASE)),
    ("pvc_eaves_mould", re.compile(r"\bPVC\s+(?:EAVE[S]?|SOFFIT)\s+(?:MOULD|BEAD|TRIM|STRIP)\b", re.IGNORECASE)),
)
_ROOM_TARGET_NORMALISE: dict[str, re.Pattern[str]] = {
    "ENSUITE": re.compile(r"\b(?:ENS\.?|ENSUITE)\b", re.IGNORECASE),
    "ENS": re.compile(r"\b(?:ENS\.?|ENSUITE)\b", re.IGNORECASE),
    "BATHROOM": re.compile(r"\b(?:BATH|BATHROOM)\b", re.IGNORECASE),
    "BATH": re.compile(r"\b(?:BATH|BATHROOM)\b", re.IGNORECASE),
    "KITCHEN": re.compile(r"\b(?:KITCHEN|KIT)\b", re.IGNORECASE),
    "LIVING": re.compile(r"\bLIVING\b", re.IGNORECASE),
    "DINING": re.compile(r"\bDINING\b", re.IGNORECASE),
    "ENTRY": re.compile(r"\bENTRY\b", re.IGNORECASE),
    "LAUNDRY": re.compile(r"\b(?:LAUNDRY|L'DRY)\b", re.IGNORECASE),
    "WC": re.compile(r"\b(?:WC|TOILET)\b", re.IGNORECASE),
    "TOILET": re.compile(r"\b(?:WC|TOILET)\b", re.IGNORECASE),
    "MEDIA": re.compile(r"\bMEDIA\b", re.IGNORECASE),
}


_EAVE_WORD_RE = re.compile(r"O/?H|OVERHANGS?|EAVES?|SOFFITS?|TYP\.?", re.IGNORECASE)
_OUTSIDE_VIEW_RE = re.compile(r"\bELEVATIONS\b|\bOVERHANGS?\b|\b(?:NORTH|SOUTH|EAST|WEST|FRONT|REAR|LEFT|RIGHT|SIDE|STREET)(?:ERN)?(?:[\s-]+(?:EAST|WEST|SIDE|HAND))?\s+ELEVATION\b", re.IGNORECASE)
_PLAN_OR_FITTINGS_RE = re.compile(r"\b(?:FLOOR|SITE)\s+PLAN\b|\b(?:KITCHEN|WARDROBE|VANITY|CUPBOARDS?|BENCH\s*TOP|SPLASH\s*BACK|OVEN)\b", re.IGNORECASE)
_ROOF_SLOPE_RE = re.compile(r"\b\d{1,2}(?:\.\d{1,2})?\s*(?:°|DEG)", re.IGNORECASE)
_NOT_AN_EAVE_RE = re.compile(r"@|CRS\.?|CTS\.?|CENTRES|MIN\.?|MAX\.?|M2|MM|FCL|FFL|[WD]\d+\w?|\d*[xX]\d*", re.IGNORECASE)


def _eave_sizes_drawn(page: fitz.Page, text: str) -> list[int]:
    """Sizes that say how far a roof stands out on this sheet. An eave is measured across the sheet, never up it, so its size reads across:
    300 written up the side is a floor's thickness. It is marked as an overhang, or drawn to the sheet's own scale between two ticks."""
    from pb_residential_scale_chains import dimension_intervals

    words = [(str(w[4]).strip(), tuple(float(v) for v in w[:4])) for w in page_text(page, "words")]
    sizes = [(t, b) for t, b in words if t.isdigit() and int(t) in _VALID_EAVE_MM and b[2] - b[0] >= 1.2 * (b[3] - b[1])]
    if not sizes:
        return []
    out, unsure = [], []
    for token, b in sizes:
        high = b[3] - b[1]
        near = [t for t, o in words if o != b and max(o[0] - b[2], b[0] - o[2]) <= 1.5 * high and max(o[1] - b[3], b[1] - o[3]) <= 0.6 * high]
        if any(_NOT_AN_EAVE_RE.fullmatch(t) for t in near):
            continue
        if any(_EAVE_WORD_RE.fullmatch(t.strip("()")) for t in near):
            out.append(int(token))
        else:
            unsure.append((token, (b[0], b[1] + 0.15 * high, b[2], b[3] - 0.15 * high)))       # a font's box stands taller than its figures
    scales = {int(m) * 25.4 / 72.0 for m in re.findall(r"\b1\s*:\s*(\d{2,3})\b", text)}
    # benches and wardrobes are drawn to scale at these sizes too: a bare size counts only among the outside views of the house
    if unsure and scales and _OUTSIDE_VIEW_RE.search(text) and not _PLAN_OR_FITTINGS_RE.search(text):
        out += [int(i["value_mm"]) for i in dimension_intervals(unsure, page.get_drawings())
                if i["axis"] == "h" and any(abs(i["mm_per_pt"] / k - 1.0) < 0.04 for k in scales)]
    return out


def _eave_size_on_the_line(doc: Any, pages: Sequence[int], line_mm: float) -> Optional[int]:
    """The size the roof line on the floor plan agrees with, where a sheet that gives an eave prints that size too."""
    for i in pages:
        if 0 <= i < len(doc) and _eave_sizes_drawn(doc[i], page_text(doc[i], "text") or ""):
            for w in page_text(doc[i], "words"):
                if str(w[4]).isdigit() and int(w[4]) in _VALID_EAVE_MM and abs(int(w[4]) - line_mm) <= 10:
                    return int(w[4])
    return None


def _detect_eave_overhang_mm(doc: fitz.Document, elevation_and_section_pages: Sequence[int]) -> tuple[Optional[int], str]:
    """Detect printed eave overhang width (mm) from exterior elevations/sections without guessing."""
    explicit_hits: Counter[int] = Counter()
    isolated_dim_hits: Counter[int] = Counter()
    has_overhang_note = False

    for idx in elevation_and_section_pages:
        if not (0 <= idx < len(doc)):
            continue
        pg = doc[idx]
        txt = page_text(pg, "text") or ""
        # Never scan internal elevation sheets (where 900 mm is benchtop height, not roof eaves!)
        if re.search(r"\bINTERNAL\s+ELEVATIONS?\b", txt, re.IGNORECASE):
            continue
        if re.search(r"\b(?:OVERHANG|EAVES?|EAVE\s+BRACKET|SOFFIT)\b", txt, re.IGNORECASE):
            has_overhang_note = True
        for m in _EAVE_OVERHANG_EXPLICIT_RE.finditer(txt):
            explicit_hits[int(m.group(1))] += 1
        for val in _eave_sizes_drawn(pg, txt):
            isolated_dim_hits[val] += 1
            has_overhang_note = has_overhang_note or bool(_ROOF_SLOPE_RE.search(txt))       # drawn once, beside a roof with its slope given

    if explicit_hits:
        return explicit_hits.most_common(1)[0][0], "explicit_eave_overhang_callout"
    if isolated_dim_hits:
        best_val, best_count = isolated_dim_hits.most_common(1)[0]
        if best_count >= 2 or (has_overhang_note and best_count >= 1):
            return best_val, "elevation_overhang_dimension_consensus"
    return None, "eave_overhang_not_documented_on_sheets"


_DP_RE = re.compile(r"D\.?P\.?[,;]?", re.IGNORECASE)
_DEPOSITED_PLAN_RE = re.compile(r"\bD\.?P\.?\s*(?:NO\.?\s*)?:?\s*\d{3,}|\b(?:LOT|SECTION|VIDE|BY)\b|\bNO\b", re.IGNORECASE)          # the land title's number, not a pipe


def _count_downpipes(doc: fitz.Document, preferred_pages: Sequence[int]) -> tuple[int, Optional[int]]:
    """Count distinct drawn DP symbols on the roof plan (preferred) or floor plan, excluding legend rows."""
    for idx in preferred_pages:
        if not (0 <= idx < len(doc)):
            continue
        pg = doc[idx]
        lines: dict[tuple[Any, Any], list[tuple[Any, ...]]] = {}
        key_line = in_a_key(pg)
        for w in page_text(pg, "words"):
            if len(w) >= 8:
                lines.setdefault((w[5], w[6]), []).append(w)
        count = 0
        for ws in lines.values():
            line_txt = " ".join(str(w[4]) for w in sorted(ws, key=lambda x: x[7]))
            if re.search(r"\bDOWNPIPE\b|\bLEGEND\b", line_txt, re.IGNORECASE):
                continue
            marks = [w for w in ws if _DP_RE.fullmatch(str(w[4]).strip())]
            if marks and not _DEPOSITED_PLAN_RE.search(line_txt) and (len(marks) > 1 or len(line_txt) <= 30):          # a long line that says it once is a note
                count += sum(not key_line(w[:4]) for w in marks)
        if count > 0:
            return count, idx
    return 0, None


def reconstruct_complex_roof_sections(
    roof_envelope: Any,
    *,
    scale_m_per_pt: float,
    main_pitch_degrees: float,
    secondary_pitch_degrees: Optional[float] = None,
    outdoor_covered_areas: Optional[Mapping[str, float]] = None,
    gable_evidenced: bool = False,
) -> dict[str, Any]:
    """AG19 + AG20: decompose complex L/T/U-shaped roof footprints into orthogonal wings & roof sections.

    Computes per-wing plan/sloped areas, 3D ridge/hip/valley lengths, separate
    lower-pitch outdoor patio/alfresco roof planes, and independent gable end
    wall candidates (kept strictly separate from roof sheeting).
    """
    from shapely.geometry import box as _sbox

    if roof_envelope is None or roof_envelope.is_empty or not (0 < main_pitch_degrees < 65):
        return {
            "status": "ABSTAINED_NO_ENVELOPE_OR_PITCH",
            "section_count": 0,
            "sections": [],
            "valley_count": 0,
            "total_valley_lm": 0.0,
            "total_ridge_lm": 0.0,
            "total_hip_lm": 0.0,
            "total_sloped_roof_area_m2": None,
            "gables_kept_separate": True,
            "geometry_authority": "PROVISIONAL_ENVELOPE_ESTIMATE",
            "quantity_authorized": False,
        }

    poly = roof_envelope
    if poly.geom_type == "MultiPolygon":
        poly = max(poly.geoms, key=lambda g: g.area)
    if poly.geom_type != "Polygon" or poly.is_empty:
        return {
            "status": "ABSTAINED_NON_POLYGON_ROOF_ENVELOPE",
            "section_count": 0,
            "sections": [],
            "valley_count": 0,
            "total_valley_lm": 0.0,
            "total_ridge_lm": 0.0,
            "total_hip_lm": 0.0,
            "total_sloped_roof_area_m2": None,
            "gables_kept_separate": True,
            "geometry_authority": "PROVISIONAL_ENVELOPE_ESTIMATE",
            "quantity_authorized": False,
        }

    # Decompose orthogonal footprint into non-overlapping horizontal rectangular strips,
    # then merge contiguous strips of matching X-span into distinct roof wings.
    simp = poly.simplify(max(0.5, 0.25 / max(1e-6, scale_m_per_pt)), preserve_topology=True)
    coords = list(simp.exterior.coords)[:-1]
    ys = sorted({round(float(y), 2) for _, y in coords})
    # Cluster near-duplicate Y cuts within 0.35 m
    y_tol_pt = 0.35 / max(1e-6, scale_m_per_pt)
    clean_ys: list[float] = []
    for y in ys:
        if not clean_ys or (y - clean_ys[-1]) > y_tol_pt:
            clean_ys.append(y)

    x_min, y_min, x_max, y_max = poly.bounds
    raw_wings: list[list[float]] = []  # [x0, y0, x1, y1]
    for y0, y1 in zip(clean_ys, clean_ys[1:]):
        if (y1 - y0) * scale_m_per_pt < 0.8:
            continue
        band = poly.intersection(_sbox(x_min - 1.0, y0, x_max + 1.0, y1))
        if band.is_empty:
            continue
        geoms: list[Any] = []
        if band.geom_type == "Polygon":
            geoms = [band]
        elif band.geom_type in ("MultiPolygon", "GeometryCollection"):
            for sub in band.geoms:
                if sub.geom_type == "Polygon" and not sub.is_empty:
                    geoms.append(sub)
                elif sub.geom_type == "MultiPolygon":
                    geoms.extend(g for g in sub.geoms if not g.is_empty)
        for g in geoms:
            bx0, by0, bx1, by1 = g.bounds
            w_m = (bx1 - bx0) * scale_m_per_pt
            d_m = (by1 - by0) * scale_m_per_pt
            if w_m < 1.2 or d_m < 0.8:
                continue
            # Merge vertically contiguous strips whose X bounds match within 0.6 m
            merged = False
            for rw in raw_wings:
                if (
                    abs(rw[3] - by0) <= y_tol_pt * 1.5
                    and abs(rw[0] - bx0) * scale_m_per_pt <= 0.6
                    and abs(rw[2] - bx1) * scale_m_per_pt <= 0.6
                ):
                    rw[3] = by1
                    merged = True
                    break
            if not merged:
                raw_wings.append([bx0, by0, bx1, by1])

    if not raw_wings:
        raw_wings = [[x_min, y_min, x_max, y_max]]

    # Sort largest area wing first as primary main roof body
    raw_wings.sort(key=lambda b: (b[2] - b[0]) * (b[3] - b[1]), reverse=True)

    pitch_rad = math.radians(float(main_pitch_degrees))
    cos_p = math.cos(pitch_rad)
    tan_p = math.tan(pitch_rad)

    sections: list[dict[str, Any]] = []
    total_ridge_lm = 0.0
    total_hip_lm = 0.0
    total_valley_lm = 0.0
    valley_count = 0
    total_sloped_m2 = 0.0
    independent_gable_ends: list[dict[str, Any]] = []

    for idx_w, wb in enumerate(raw_wings):
        w_m = round((wb[2] - wb[0]) * scale_m_per_pt, 3)
        d_m = round((wb[3] - wb[1]) * scale_m_per_pt, 3)
        span_m = min(w_m, d_m)
        length_m = max(w_m, d_m)
        plan_m2 = round(w_m * d_m, 3)
        sloped_m2 = round(plan_m2 / cos_p, 3)
        half_span = span_m * 0.5
        rise_m = half_span * tan_p
        hip_single_m = math.sqrt(half_span * half_span + half_span * half_span + rise_m * rise_m)

        is_primary = idx_w == 0
        if is_primary:
            ridge_m = max(0.0, length_m - span_m) if not gable_evidenced else length_m
            hip_m = 0.0 if gable_evidenced else 4.0 * hip_single_m
            val_m = 0.0
            wing_type = "primary_main_roof"
        else:
            # Projecting wing intersecting main roof creates 2 valley lines and 1 free outer end
            ridge_m = max(0.5, length_m - half_span) if not gable_evidenced else length_m
            hip_m = 0.0 if gable_evidenced else 2.0 * hip_single_m
            val_m = 2.0 * hip_single_m
            valley_count += 2
            wing_type = "projecting_roof_wing"

        total_ridge_lm += ridge_m
        total_hip_lm += hip_m
        total_valley_lm += val_m
        total_sloped_m2 += sloped_m2

        if gable_evidenced:
            n_gables = 2 if is_primary else 1
            gable_tri_m2 = round(0.5 * span_m * rise_m, 4)
            independent_gable_ends.append({
                "wing_id": f"roof-wing-{idx_w + 1}",
                "gable_end_count": n_gables,
                "span_m": round(span_m, 3),
                "rise_m": round(rise_m, 3),
                "single_gable_triangle_area_m2": gable_tri_m2,
                "subtotal_gable_wall_area_m2": round(gable_tri_m2 * n_gables, 4),
                "kept_separate_from_roof_sheeting": True,
            })

        sections.append({
            "section_id": f"roof-wing-{idx_w + 1}",
            "section_kind": wing_type,
            "pitch_degrees": round(float(main_pitch_degrees), 2),
            "width_m": w_m,
            "depth_m": d_m,
            "plan_area_m2": plan_m2,
            "sloped_area_m2": sloped_m2,
            "ridge_lm": round(ridge_m, 3),
            "hip_lm": round(hip_m, 3),
            "valley_lm": round(val_m, 3),
            "bounds_pdf_pts": [round(v, 2) for v in wb],
        })

    # Add separate lower-pitch outdoor covered roof sections (Alfresco / Patio / Porch)
    for zone_name, z_area in sorted((outdoor_covered_areas or {}).items()):
        if not isinstance(z_area, (int, float)) or z_area <= 0:
            continue
        p_deg = float(secondary_pitch_degrees) if (isinstance(secondary_pitch_degrees, (int, float)) and 0 < secondary_pitch_degrees < 65) else float(main_pitch_degrees)
        sl_a = round(float(z_area) / math.cos(math.radians(p_deg)), 3)
        total_sloped_m2 += sl_a
        sections.append({
            "section_id": f"roof-outdoor-{zone_name.lower()}",
            "section_kind": "secondary_outdoor_covered_roof",
            "zone_name": zone_name,
            "pitch_degrees": round(p_deg, 2),
            "plan_area_m2": round(float(z_area), 3),
            "sloped_area_m2": sl_a,
            "ridge_lm": 0.0,
            "hip_lm": 0.0,
            "valley_lm": 0.0,
        })

    # Reconcile total sloped area with actual polygon area to avoid any rectangular-slice rounding drift
    exact_main_sloped = round((float(poly.area) * (scale_m_per_pt ** 2)) / cos_p, 3)
    return {
        "status": "PROVISIONAL_COMPLEX_ROOF_RECONSTRUCTED",
        "section_count": len(sections),
        "primary_and_wing_count": len(raw_wings),
        "has_complex_wing_intersections": len(raw_wings) > 1 or bool(outdoor_covered_areas),
        "sections": sections,
        "valley_count": valley_count,
        "total_ridge_lm": round(total_ridge_lm, 3),
        "total_hip_lm": round(total_hip_lm, 3),
        "total_valley_lm": round(total_valley_lm, 3),
        "exact_envelope_sloped_area_m2": exact_main_sloped,
        "total_sloped_roof_area_m2": round(total_sloped_m2, 3),
        "gables_kept_separate": True,
        "independent_gable_end_estimates": independent_gable_ends,
        "geometry_authority": "PROVISIONAL_ENVELOPE_ESTIMATE",
        "quantity_authorized": False,
    }


def _joined_rooms(regions: Sequence[Mapping[str, Any]], wall_pt: float = 5.0) -> Any:
    """The rooms with the walls between them closed up, for laying the roof plan over a floor whose outer wall was not traced."""
    rooms = [Polygon(r["polygon_pdf_pts"]).buffer(wall_pt, join_style=2) for r in regions if len(r.get("polygon_pdf_pts") or ()) >= 3]
    if not rooms:
        return None
    joined = unary_union(rooms).buffer(0.4 - wall_pt, join_style=2).buffer(wall_pt / 2, join_style=2)
    return max(getattr(joined, "geoms", [joined]), key=lambda g: g.area)


def extract_and_measure_roof_exterior_envelope(
    pdf_path: str | Path,
    *,
    regions: Sequence[Mapping[str, Any]],
    mm_per_pt: Optional[float],
    wall_height_mm: Optional[float],
    dominant_pitch_degrees: Optional[float] = None,
    registration: Optional[Mapping[str, Any]] = None,
    floor_plan_page_index: int = 0,
    external_wall_net_area_m2: Optional[float] = None,
    external_wall_gross_area_m2: Optional[float] = None,
    exterior_perimeter_m: Optional[float] = None,
    ocr_page_text: Mapping[int, str] | None = None,
    read_picture: Any = None,
    region_ids_without_cornice: Iterable[str] = (),
    ocr_eave_widths_mm: Sequence[int] = (),
    footprint: Any = None,
    footprint_without_decks: Any = None,
    storey: Mapping[str, Any] | None = None,
    outer_wall_unread: bool = False,
) -> dict[str, Any]:
    """Trades 10 & 11: Roofs, gables (separate), eaves/soffit, fascia, gutters, downpipes & external finishes.

    ``ocr_page_text`` carries OCR text of sheets whose text is drawn as glyph
    outlines (no native words); it is read by the same printed-spec patterns.
    ``footprint`` is the storey's traced outline (PDF points); without one the
    joined rooms are used. ``storey`` says what stands above and below it.
    """
    sheets = (registration or {}).get("sheets") or ()
    elev_sec_pages = sorted({
        int(s["page_index"])
        for s in sheets
        if isinstance(s.get("page_index"), int)
        and str(s.get("role") or s.get("sheet_role") or "") in ("elevation", "section")
    })
    roof_pages = sorted({
        int(s["page_index"])
        for s in sheets
        if isinstance(s.get("page_index"), int)
        and str(s.get("role") or s.get("sheet_role") or "") == "roof_plan"
    })

    pitches_found: Counter[float] = Counter()
    roof_materials: Counter[str] = Counter()
    fascia_gutter_specs: Counter[str] = Counter()
    soffit_specs: Counter[str] = Counter()
    external_cladding_specs: Counter[str] = Counter()
    cladding_callouts: list[str] = []
    gable_mentions: list[str] = []
    outdoor_covered_areas: dict[str, float] = {}
    outdoor_on_this_sheet: dict[str, float] = {}
    square_set_target_tokens: set[str] = set()
    square_set_whole_house = False
    square_set_region_ids: dict[str, set[str]] = {}
    rooms_with_cornice: set[str] = set()
    shadowline_detected = False
    cornice_styles_found: Counter[str] = Counter()
    soffit_beading_found: Counter[str] = Counter()
    eave_overhang_mm: Optional[int] = None
    eave_basis = "eave_overhang_not_documented_on_sheets"
    downpipe_count = 0
    downpipe_source_page: Optional[int] = None

    drawn_roof: Optional[dict[str, Any]] = None
    with fitz.open(pdf_path) as doc:
        all_pages = list(range(len(doc)))
        one_storey = not ((storey or {}).get("storey_above") or (storey or {}).get("storey_below"))
        under_roof = footprint if footprint is not None and not outer_wall_unread else _joined_rooms(regions)
        if getattr(under_roof, "geom_type", "") == "MultiPolygon":      # a patio that stands clear of the house
            house = max(under_roof.geoms, key=lambda g: g.area)
            under_roof = house if house.area >= 0.85 * under_roof.area else under_roof
        top_storey = bool((storey or {}).get("storey_below") and not (storey or {}).get("storey_above"))
        if mm_per_pt and (one_storey or top_storey) and getattr(under_roof, "geom_type", "") == "Polygon":
            from pb_residential_roof_plan_faces import roof_over_house

            drawn_roof = roof_over_house(doc, under_roof, mm_per_pt=float(mm_per_pt), pages=all_pages, skip_page=floor_plan_page_index, read_picture=read_picture)
            bare = footprint_without_decks
            if not drawn_roof and getattr(bare, "geom_type", "") == "Polygon" and under_roof.difference(bare).area > 0.01 * bare.area:      # a deck the roof does not cover
                drawn_roof = roof_over_house(doc, bare, mm_per_pt=float(mm_per_pt), pages=all_pages, skip_page=floor_plan_page_index, read_picture=read_picture)
            if top_storey and drawn_roof and not roof_is_only_over(under_roof, drawn_roof, float(mm_per_pt)):
                drawn_roof = None
        if not elev_sec_pages:
            elev_sec_pages = [i for i in all_pages if i != floor_plan_page_index]

        eave_overhang_mm, eave_basis = _detect_eave_overhang_mm(doc, elev_sec_pages)
        if eave_overhang_mm is None and ocr_eave_widths_mm:
            widths = Counter(int(v) for v in ocr_eave_widths_mm).most_common()
            if len(widths) == 1 or widths[0][1] > widths[1][1]:
                eave_overhang_mm, eave_basis = widths[0][0], "printed_dimension_labelled_eave"
        # a section often gives two sizes, to the fascia and to the outside of the gutter: the roof line on the floor plan says which is the eave
        two_sizes = eave_basis == "elevation_overhang_dimension_consensus"
        if (eave_overhang_mm is None or two_sizes) and mm_per_pt and footprint is not None and not outer_wall_unread and not (storey or {}).get("storey_above") and 0 <= floor_plan_page_index < len(doc):
            from pb_residential_eaves_on_the_floor_plan import eave_width_drawn

            line = next((w for o in (footprint, footprint_without_decks) if o is not None
                         and (w := eave_width_drawn(doc[floor_plan_page_index], o, mm_per_pt=float(mm_per_pt)))), None)
            if line is not None and eave_overhang_mm is None:
                eave_overhang_mm, eave_basis = line, "broken_roof_line_on_the_floor_plan"
            elif line is not None and abs(line - eave_overhang_mm) > 10:
                eave_overhang_mm = _eave_size_on_the_line(doc, elev_sec_pages, line) or eave_overhang_mm
        from pb_plan_questions import ENTERED, entered_roof

        answered = {} if drawn_roof else entered_roof()          # what the estimator said, used only where the drawings say nothing
        roof_entered: dict[str, Any] = {}
        if eave_overhang_mm is None and "eaves_mm" in answered:
            eave_overhang_mm, eave_basis = int(answered["eaves_mm"]), ENTERED
            roof_entered["eaves_mm"] = eave_overhang_mm
        # Prefer roof plan for downpipe count, fallback to floor plan then other sheets
        dp_priority = list(roof_pages) + [floor_plan_page_index] + [
            i for i in all_pages if i not in roof_pages and i != floor_plan_page_index
        ]
        downpipe_count, downpipe_source_page = _count_downpipes(doc, dp_priority)
        # with no roof plan to count them on, each floor plan shows the pipes at its own eaves: the building has those of the plan that shows most
        if downpipe_source_page not in roof_pages:
            for above in (storey or {}).get("floor_plans_above") or ():
                more, page_above = _count_downpipes(doc, [above])
                if more > downpipe_count:
                    downpipe_count, downpipe_source_page = more, page_above

        for idx in all_pages:
            raw_txt = page_text(doc[idx], "text") or ""
            flat_txt = " ".join(raw_txt.split())
            # OCR text of an outlined-text sheet is matched one printed line at a
            # time: joining a whole sheet would let a pattern span unrelated notes.
            ocr_lines = [" ".join(line.split()) for line in str((ocr_page_text or {}).get(idx) or "").splitlines()]
            ocr_lines = [line for line in ocr_lines if line]
            for text in [flat_txt, *ocr_lines]:
                for m in _ROOF_PITCH_RE.finditer(text):
                    val = round(float(m.group(1) or m.group(2)), 1)
                    if 1.0 <= val <= 55.0:
                        pitches_found[val] += 1
            for name, pat in _ROOF_MATERIAL_PATTERNS:
                if pat.search(flat_txt) or any(pat.search(line) for line in ocr_lines):
                    roof_materials[name] += 1
            for name, pat in _FASCIA_GUTTER_PATTERNS:
                if pat.search(flat_txt):
                    fascia_gutter_specs[name] += 1
            for name, pat in _SOFFIT_PATTERNS:
                if pat.search(flat_txt):
                    soffit_specs[name] += 1
            for name, pat in _SOFFIT_BEADING_PATTERNS:
                if pat.search(flat_txt):
                    soffit_beading_found[name] += 1
            for name, pat in _CORNICE_STYLE_PATTERNS:
                if pat.search(flat_txt):
                    cornice_styles_found[name] += 1
                    break
            if _CEILING_SQUARESET_ALL_RE.search(flat_txt):
                square_set_whole_house = True
            if _CEILING_SHADOWLINE_RE.search(flat_txt):
                shadowline_detected = True
            for m in _CEILING_SQUARESET_ROOM_RE.finditer(flat_txt):
                tok = m.group(1).upper().strip(".")
                square_set_target_tokens.add(tok)
                if idx == floor_plan_page_index:
                    square_set_region_ids.setdefault(tok, set()).update(_rooms_a_note_means(doc[idx], tok, regions))
            if "CORNICE" in flat_txt.upper():
                rooms_with_cornice |= _rooms_printed_with_a_cornice(doc[idx])
            for name, pat in _EXTERNAL_CLADDING_PATTERNS:
                for m in pat.finditer(flat_txt):
                    external_cladding_specs[name] += 1
                    snippet = m.group(0).strip()
                    if snippet not in cladding_callouts and len(cladding_callouts) < 12:
                        cladding_callouts.append(snippet)
            for m in _GABLE_RE.finditer(flat_txt):
                gable_mentions.append(f"p{idx+1}:{m.group(0).strip()}")
            for m in _OUTDOOR_AREA_RE.finditer(flat_txt):
                zone = m.group(1).upper()
                area_v = float(m.group(2))
                if 0.5 <= area_v <= 200.0 and idx == floor_plan_page_index:
                    outdoor_on_this_sheet.setdefault(zone, round(area_v, 2))
                if 0.5 <= area_v <= 200.0 and zone not in outdoor_covered_areas:
                    outdoor_covered_areas[zone] = round(area_v, 2)

    # Compute exact building envelope & roof eaves geometry in metres
    scale_m = (float(mm_per_pt) / 1000.0) if (isinstance(mm_per_pt, (int, float)) and mm_per_pt > 0) else None
    building_env_m2 = 0.0
    building_perim_m = float(exterior_perimeter_m or 0.0)
    roof_pieces: Optional[list[dict[str, Any]]] = None
    roof_plan_area_m2: Optional[float] = None
    eaves_soffit_area_m2: Optional[float] = None
    fascia_lm: Optional[float] = None
    gutter_lm: Optional[float] = None
    sloped_roof_area_m2: Optional[float] = None
    secondary_patio_roof_area_m2: Optional[float] = None

    room_polys = [p for r in regions if (p := _polygon_from_region(r)) is not None]
    above_not_traced = bool((storey or {}).get("storey_above") and (storey or {}).get("outline_above") is None)
    if scale_m and room_polys:
        bridge_pt = min(6.0, max(1.5, 110.0 / float(mm_per_pt)))
        env = footprint if footprint is not None else unary_union(
            [p.buffer(bridge_pt, join_style=2) for p in room_polys]
        ).buffer(-bridge_pt * 0.5, join_style=2)
        if not env.is_empty:
            building_env_m2 = float(env.area) * (scale_m * scale_m)
            if building_perim_m <= 0:
                if env.geom_type == "Polygon":
                    building_perim_m = float(env.exterior.length) * scale_m
                elif env.geom_type == "MultiPolygon":
                    building_perim_m = sum(float(g.exterior.length) for g in env.geoms) * scale_m

            eave_m = (float(eave_overhang_mm) / 1000.0) if eave_overhang_mm else 0.0
            eave_pt = eave_m / scale_m if eave_m > 0 else 0.0
            roof_env = env.buffer(eave_pt, join_style=2) if eave_pt > 0 else env
            roof_plan_area_m2 = round(float(roof_env.area) * (scale_m * scale_m), 3)
            eaves_soffit_area_m2 = round(max(0.0, roof_plan_area_m2 - building_env_m2), 3) if eave_m > 0 else 0.0
            if roof_env.geom_type == "Polygon":
                eave_perim_m = float(roof_env.exterior.length) * scale_m
            elif roof_env.geom_type == "MultiPolygon":
                eave_perim_m = sum(float(g.exterior.length) for g in roof_env.geoms) * scale_m
            else:
                eave_perim_m = building_perim_m
            if footprint is not None:
                from pb_residential_storey_footprints import roof_of_storey

                own = roof_of_storey(footprint, (storey or {}).get("outline_above"), eave_m * 1000.0, float(mm_per_pt))
                roof_env, roof_plan_area_m2 = own["outline"], own["plan_area_m2"]
                eaves_soffit_area_m2, eave_perim_m = own["soffit_m2"], own["eaves_lm"]
                building_perim_m, roof_pieces = own["wall_under_eaves_lm"], own["pieces"]
            fascia_lm = round(eave_perim_m, 3)
            gutter_lm = round(eave_perim_m, 3)
    if (storey or {}).get("storey_below"):     # counted from the whole drawing set, so booked once, on the lowest storey
        outdoor_covered_areas, downpipe_count, downpipe_source_page = {}, 0, None
    elif footprint is not None:                # a covered space traced inside the footprint already has its roof there
        traced = " / ".join(str(r.get("display_name") or "").upper() for r in regions)
        outdoor_covered_areas = {z: a for z, a in outdoor_covered_areas.items() if z not in traced}

    if drawn_roof:                             # the roof plan shows the whole roof, with the patio and porch under it
        roof_plan_area_m2, sloped_roof_area_m2 = drawn_roof["roof_plan_m2"], drawn_roof["sloped_m2"]
        if drawn_roof["soffit_m2"] is not None:
            eaves_soffit_area_m2 = drawn_roof["soffit_m2"]
        if drawn_roof["eave_widths_mm"]:
            eave_overhang_mm, eave_basis = drawn_roof["eave_widths_mm"][0], "roof_edge_to_wall_line_on_the_roof_plan"
        fascia_lm, gutter_lm = drawn_roof["edge_lm"], drawn_roof["gutter_lm"] if drawn_roof["gutter_lm"] is not None else gutter_lm
    main_pitch = dominant_pitch_degrees
    if main_pitch is None and (drawn_roof or {}).get("slopes"):      # the pitch printed on most of the roof plan
        by_area: Counter[float] = Counter()
        for slope in drawn_roof["slopes"]:
            if slope.get("pitch_deg"):
                by_area[float(slope["pitch_deg"])] += slope["plan_m2"]
        main_pitch = by_area.most_common(1)[0][0] if by_area else None
    if main_pitch is None and pitches_found:
        main_pitch = max(pitches_found.keys())
    if main_pitch is None and "pitch_deg" in answered:
        main_pitch = roof_entered["pitch_deg"] = float(answered["pitch_deg"])
    if outer_wall_unread:     # rooms joined across their walls are not the building's outline
        building_env_m2 = building_perim_m = 0.0
        roof_plan_area_m2 = eaves_soffit_area_m2 = fascia_lm = gutter_lm = None
    under_ground = bool((storey or {}).get("under_ground"))
    if under_ground and not drawn_roof:
        roof_plan_area_m2 = eaves_soffit_area_m2 = fascia_lm = gutter_lm = None
    if above_not_traced:      # this storey's roof starts where the one above stops, and that line is not known
        roof_plan_area_m2 = eaves_soffit_area_m2 = fascia_lm = gutter_lm = None
    # An outline alone does not say there are eaves: a parapet or box-gutter roof has none.
    roof_read = bool(main_pitch is not None or roof_materials or fascia_gutter_specs or eave_overhang_mm)
    if not roof_read:
        fascia_lm = gutter_lm = None
    secondary_pitches = sorted(p for p in pitches_found if main_pitch is None or abs(p - main_pitch) >= 2.0)

    if not drawn_roof and roof_plan_area_m2 and isinstance(main_pitch, (int, float)) and 0 < main_pitch < 65:
        sloped_roof_area_m2 = round(roof_plan_area_m2 / math.cos(math.radians(float(main_pitch))), 3)

    roof_table: Optional[dict[str, Any]] = None
    if not drawn_roof and one_storey and not outer_wall_unread and footprint is not None and mm_per_pt:
        from pb_residential_roof_plan_faces import printed_roof_area

        with fitz.open(pdf_path) as doc:
            roof_table = printed_roof_area(doc, house_m2=footprint.area * (float(mm_per_pt) / 1000.0) ** 2, pages=range(len(doc)), skip_page=floor_plan_page_index,
                                           pitch_deg=main_pitch if isinstance(main_pitch, (int, float)) else None)
        if roof_table:                         # the whole roof, with the patio and porch under it
            sloped_roof_area_m2, roof_plan_area_m2 = roof_table["sloped_m2"], roof_table["roof_plan_m2"] or roof_plan_area_m2

    # Separate outdoor covered roof (Alfresco / Patio / Porch) using secondary pitch if printed
    outdoor_plan_m2 = round(sum(outdoor_covered_areas.values()), 2)
    if outdoor_plan_m2 > 0 and not drawn_roof and not roof_table:                # the roof plan already shows the roof over them
        patio_pitch = secondary_pitches[0] if secondary_pitches else (main_pitch or 0.0)
        secondary_patio_roof_area_m2 = round(
            outdoor_plan_m2 / math.cos(math.radians(float(patio_pitch))), 3
        ) if 0 < patio_pitch < 65 else outdoor_plan_m2

    # Gables kept strictly separate from roof sheeting — NEVER fabricate gables if none are evidenced
    gable_evidenced = len(gable_mentions) > 0
    if not gable_evidenced and "shape" in answered:
        roof_entered["shape"] = answered["shape"]
    gable_wall_area_m2 = 0.0 if not gable_evidenced else None
    gable_status = "NO_GABLES_EVIDENCED_HIP_OR_SKILLION" if not gable_evidenced else "GABLE_EVIDENCE_REQUIRES_ELEVATION_SPAN_BINDING"

    wall_h_m = (float(wall_height_mm) / 1000.0) if (isinstance(wall_height_mm, (int, float)) and wall_height_mm > 0) else None
    downpipe_drop_lm = round(downpipe_count * wall_h_m, 3) if (downpipe_count > 0 and wall_h_m) else None

    primary_cladding = external_cladding_specs.most_common(1)[0][0] if external_cladding_specs else "unspecified_external_cladding"
    cladding_basis = None
    if not external_cladding_specs:
        from pb_plan_questions import entered_outside_walls

        if said_walls := entered_outside_walls():
            primary_cladding, cladding_basis = said_walls, ENTERED
    primary_roof_mat = roof_materials.most_common(1)[0][0] if roof_materials else "unspecified_roof_sheeting"
    primary_gutter_spec = fascia_gutter_specs.most_common(1)[0][0] if fascia_gutter_specs else "unspecified_fascia_gutter"
    primary_soffit_spec = soffit_specs.most_common(1)[0][0] if soffit_specs else "unspecified_soffit_lining"

    # Interior ceiling-to-wall junctions: separate Square-Set / Shadowline lm vs Cornice lm per room (ZERO double count!)
    specific_cornice_styles = [k for k, _ in cornice_styles_found.most_common() if k != "cornice_unspecified_style"]
    primary_cornice_style = (
        specific_cornice_styles[0]
        if specific_cornice_styles
        else ("cornice_style_tbc_by_builder" if cornice_styles_found else "cornice_profile_not_specified_on_sheets")
    )
    square_set_lm = 0.0
    shadowline_lm = 0.0
    cornice_lm = 0.0
    ceiling_junction_rooms: list[dict[str, Any]] = []
    without_cornice = {str(rid) for rid in region_ids_without_cornice}
    if scale_m:
        for reg in regions:
            poly = _polygon_from_region(reg)
            if poly is None or str(reg.get("region_id") or "") in without_cornice:
                continue
            rname = str(reg.get("display_name") or reg.get("region_id") or "")
            perim_m = round(float(poly.length) * scale_m, 3)
            if re.search(r"\b(?:VOID|OPEN\s+TO\s+SKY|UNLINED)\b", rname, re.IGNORECASE):
                continue
            is_room_sq = square_set_whole_house and not any(
                re.search(rf"\b{re.escape(name)}(?!\w)", rname, re.IGNORECASE) for name in rooms_with_cornice
            )
            if not is_room_sq and square_set_target_tokens:
                for tok in square_set_target_tokens:
                    if tok in square_set_region_ids:
                        if str(reg.get("region_id")) in square_set_region_ids[tok]:
                            is_room_sq = True
                            break
                        continue
                    tpat = _ROOM_TARGET_NORMALISE.get(tok)
                    if tpat and tpat.search(rname):
                        is_room_sq = True
                        break
                    if tok in rname.upper():
                        is_room_sq = True
                        break
            if is_room_sq:
                jtype = "square_set"
                square_set_lm += perim_m
            elif shadowline_detected:
                jtype = "shadowline"
                shadowline_lm += perim_m
            else:
                jtype = primary_cornice_style
                cornice_lm += perim_m
            ceiling_junction_rooms.append({
                "region_id": reg.get("region_id"),
                "display_name": rname,
                "junction_type": jtype,
                "length_lm": perim_m,
            })

    # External soffit timber beading / scotia / quad / PVC mould along external wall-to-soffit perimeter
    soffit_beading_spec = (
        soffit_beading_found.most_common(1)[0][0]
        if soffit_beading_found
        else ("timber_beading_or_scotia_style_tbc" if (eaves_soffit_area_m2 or 0.0) > 0 else "none_no_eaves_soffit")
    )
    soffit_beading_lm = round(building_perim_m, 3) if ((eaves_soffit_area_m2 or 0.0) > 0 and building_perim_m > 0) else 0.0

    # AG20: Complex multi-section roof reconstruction (orthogonal wing decomposition,
    # ridge/hip/valley geometry, secondary lower-pitch patio/alfresco planes, separate gables)
    complex_roof: dict[str, Any] = {
        "status": "ABSTAINED_NO_ENVELOPE_OR_PITCH",
        "section_count": 0,
        "sections": [],
        "valley_count": 0,
        "total_valley_lm": 0.0,
        "total_ridge_lm": 0.0,
        "total_hip_lm": 0.0,
        "total_sloped_roof_area_m2": None,
        "gables_kept_separate": True,
        "geometry_authority": "PROVISIONAL_ENVELOPE_ESTIMATE",
        "quantity_authorized": False,
    }
    if scale_m and room_polys and roof_plan_area_m2 and isinstance(main_pitch, (int, float)) and 0 < main_pitch < 65 and roof_entered.get("shape") not in ("flat", "skillion"):
        complex_roof = reconstruct_complex_roof_sections(
            roof_env,
            scale_m_per_pt=scale_m,
            main_pitch_degrees=float(main_pitch),
            secondary_pitch_degrees=float(secondary_pitches[0]) if secondary_pitches else None,
            outdoor_covered_areas=outdoor_covered_areas,
            gable_evidenced=gable_evidenced or roof_entered.get("shape") == "gable",
        )

    from pb_residential_roof_parts import labels_on_the_roof, printed_centres
    roof_labels, centres = {}, {}
    if roof_plan_area_m2:
        with fitz.open(pdf_path) as _set:
            centres = printed_centres([page_text(pg, "text") or "" for pg in _set])
            if drawn_roof:
                roof_labels = labels_on_the_roof(_set[drawn_roof["page_index"]])

    return {
        "schema_version": ROOF_EXTERIOR_COSTING_SCHEMA_VERSION,
        "roof_and_drainage": {
            "roof_labels": roof_labels,
            "printed_centres": centres,
            "acknowledged": roof_plan_area_m2 is not None,
            "status": "MEASURED" if drawn_roof else "PROVISIONAL_ENVELOPE_ESTIMATE" if sloped_roof_area_m2 is not None else ("ACKNOWLEDGED_PARTIAL" if roof_plan_area_m2 else "ABSTAINED_MISSING_SOURCE_EVIDENCE"),
            "geometry_authority": "PROVISIONAL_ENVELOPE_ESTIMATE",
            "quantity_authorized": False,
            "roof_material": primary_roof_mat,
            "main_pitch_degrees": main_pitch,
            "secondary_pitches_degrees": secondary_pitches,
            "eave_overhang_mm": eave_overhang_mm,
            "eave_overhang_basis": eave_basis,
            "fascia_and_gutter_basis": (
                "no_roof_evidence_on_sheets" if not roof_read else "eaves_line" if eave_overhang_mm else "wall_line_eave_not_read"
            ),
            "roof_plan_reading": drawn_roof,
            **({"roof_entered": roof_entered} if roof_entered else {}),
            "roof_area_table": roof_table,
            "roof_outline_basis": (
                "roof_plan" if drawn_roof else
                "under_ground" if under_ground else
                "storey_above_not_traced" if above_not_traced else
                "joined_rooms" if footprint is None
                else "outer_wall_line_less_storey_above" if (storey or {}).get("outline_above") is not None else "outer_wall_line"
            ),
            "building_envelope_plan_m2": round(building_env_m2, 3),
            "roof_plan_area_incl_eaves_m2": roof_plan_area_m2,
            "sloped_main_roof_sheeting_area_m2": sloped_roof_area_m2,
            "outdoor_covered_zones_m2": outdoor_covered_areas,
            "outdoor_areas_on_this_sheet_m2": outdoor_on_this_sheet,
            "secondary_patio_roof_sheeting_area_m2": secondary_patio_roof_area_m2,
            "complex_roof_reconstruction": complex_roof,
            "gables": {
                "kept_separate_from_roof_sheeting": True,
                "gable_evidenced": gable_evidenced,
                "status": gable_status,
                "gable_wall_area_m2": gable_wall_area_m2,
                "evidence_mentions": gable_mentions[:10],
            },
            "roof_pieces": roof_pieces,
            "eaves_soffit_lining_spec": primary_soffit_spec,
            "eaves_soffit_area_m2": eaves_soffit_area_m2,
            "external_soffit_beading_spec": soffit_beading_spec,
            "external_soffit_beading_lm": soffit_beading_lm,
            "fascia_and_gutter_spec": primary_gutter_spec,
            "fascia_lm": fascia_lm,
            "gutter_lm": gutter_lm,
            "downpipe_count": downpipe_count,
            "downpipe_source_page": (downpipe_source_page + 1) if downpipe_source_page is not None else None,
            "total_downpipe_drop_lm": downpipe_drop_lm,
        },
        "ceiling_wall_junctions": {
            "acknowledged": len(ceiling_junction_rooms) > 0,
            "status": "MEASURED" if ceiling_junction_rooms else "ABSTAINED_MISSING_SOURCE_EVIDENCE",
            "primary_cornice_style": primary_cornice_style,
            "detected_cornice_styles": dict(sorted(cornice_styles_found.items())),
            "square_set_target_rooms_detected": sorted(square_set_target_tokens),
            "square_set_lm": round(square_set_lm, 3),
            "shadowline_lm": round(shadowline_lm, 3),
            "cornice_lm": round(cornice_lm, 3),
            "total_ceiling_junction_lm": round(square_set_lm + shadowline_lm + cornice_lm, 3),
            "double_counting_prevented": True,
            "rooms": ceiling_junction_rooms,
        },
        "external_finishes": {
            "acknowledged": external_wall_net_area_m2 is not None or bool(external_cladding_specs),
            "status": "MEASURED" if external_wall_net_area_m2 is not None else "ACKNOWLEDGED_PARTIAL",
            "primary_cladding_system": primary_cladding,
            **({"cladding_basis": cladding_basis} if cladding_basis else {}),
            "all_detected_cladding_systems": dict(sorted(external_cladding_specs.items())),
            "source_callouts": cladding_callouts,
            "external_wall_gross_area_m2": external_wall_gross_area_m2,
            "external_wall_net_area_m2": external_wall_net_area_m2,
            "eaves_soffit_area_m2": eaves_soffit_area_m2,
            "external_soffit_beading_spec": soffit_beading_spec,
            "external_soffit_beading_lm": soffit_beading_lm,
            "fascia_lm": fascia_lm,
            "gutter_lm": gutter_lm,
            "downpipe_count": downpipe_count,
        },
    }


# Editable default AUD trade rates (standard residential estimating defaults
# for painting/plasterboard/cladding/doors/windows/skirting/architraves/fascia/gutter/downpipes/soffit,
# plus standard residential supply+install placeholders clearly flagged as editable by the owner).
DEFAULT_EDITABLE_TRADE_RATES_AUD: dict[str, dict[str, Any]] = {
    "internal_walls_dry_plasterboard": {"label": "Internal Walls — Dry Plasterboard Painting (Net)", "unit": "m²", "rate": 28.00, "source": "Standard estimating default"},
    "internal_walls_wet_area": {"label": "Internal Walls — Wet Area Un-tiled Painting (Net)", "unit": "m²", "rate": 30.00, "source": "Standard estimating default"},
    "internal_wall_tiling": {"label": "Internal Walls — Wet-Area Wall Tiling (Zero Overlap)", "unit": "m²", "rate": 95.00, "source": "Editable trade default"},
    "internal_walls_garage": {"label": "Internal Walls — Garage (Net)", "unit": "m²", "rate": 28.00, "source": "Standard estimating default"},
    "external_facade_cladding": {"label": "External Facade Cladding / Finish (Net)", "unit": "m²", "rate": 42.00, "source": "Standard estimating default"},
    "doors_supply_hang": {"label": "Doors (Supply / Finish Allowance)", "unit": "No.", "rate": 220.00, "source": "Standard estimating default"},
    "windows_supply_finish": {"label": "Windows (Jamb / Finish Allowance)", "unit": "No.", "rate": 280.00, "source": "Standard estimating default"},
    "ceilings_lined": {"label": "Ceilings — Flat & Raked (Independent)", "unit": "m²", "rate": 25.00, "source": "Standard estimating default"},
    "ceiling_junction_square_set": {"label": "Ceiling-to-Wall Junction — Square Set", "unit": "lm", "rate": 18.00, "source": "Editable trade default"},
    "ceiling_junction_shadowline": {"label": "Ceiling-to-Wall Junction — P50 Shadowline", "unit": "lm", "rate": 24.00, "source": "Editable trade default"},
    "ceiling_junction_cornice": {"label": "Ceiling-to-Wall Junction — Cornice (Editable Style)", "unit": "lm", "rate": 14.00, "source": "Standard estimating default"},
    "flooring_standard": {"label": "Flooring — Vinyl / Carpet / Timber (+11 mm)", "unit": "m²", "rate": 60.00, "source": "Standard estimating default"},
    "flooring_tiles": {"label": "Flooring — Wet-Area Tiles (+11 mm)", "unit": "m²", "rate": 85.00, "source": "Editable trade default"},
    "flooring_epoxy": {"label": "Flooring — Garage Epoxy Coating (0 mm ext)", "unit": "m²", "rate": 95.00, "source": "Standard estimating default"},
    "flooring_concrete": {"label": "Flooring — Garage Concrete Seal (0 mm ext)", "unit": "m²", "rate": 42.00, "source": "Standard estimating default"},
    "skirting_timber": {"label": "Skirting — Timber (Net Dry Rooms)", "unit": "lm", "rate": 15.00, "source": "Standard estimating default"},
    "skirting_wet_tile": {"label": "Skirting — Wet-Area Tile Skirting", "unit": "lm", "rate": 22.00, "source": "Editable trade default"},
    "architraves": {"label": "Architraves (Jamb Boundary Rule)", "unit": "lm", "rate": 15.00, "source": "Standard estimating default"},
    "cabinetry_assemblies": {"label": "Cabinetry & Joinery Assemblies", "unit": "No.", "rate": 1850.00, "source": "Editable trade default"},
    "framing_wall_plates": {"label": "Framing — Wall Plates (Bottom + Double Top)", "unit": "lm", "rate": 18.00, "source": "Editable trade default"},
    "framing_lintels": {"label": "Framing — Opening Lintels (Order Length)", "unit": "lm", "rate": 45.00, "source": "Editable trade default"},
    "roof_sheeting_main": {"label": "Roof Sheeting — Main Sloped Roof", "unit": "m²", "rate": 65.00, "source": "Editable trade default"},
    "roof_sheeting_patio": {"label": "Roof Sheeting — Alfresco / Patio / Porch", "unit": "m²", "rate": 65.00, "source": "Editable trade default"},
    "roof_ridge_and_hip_capping": {"label": "Roof Ridge & Hip Capping / Flashing", "unit": "lm", "rate": 28.00, "source": "Editable trade default"},
    "gable_end_wall_cladding": {"label": "Gable End Wall Triangles (Separate from Roof)", "unit": "m²", "rate": 65.00, "source": "Editable trade default"},
    "eaves_soffit_lining": {"label": "Eaves / Soffit Lining", "unit": "m²", "rate": 38.00, "source": "Standard estimating default"},
    "outdoor_ceiling_lining": {"label": "Patio, Porch & Carport Lining", "unit": "m²", "rate": 38.00, "source": "Standard estimating default"},
    "external_soffit_beading": {"label": "External Soffit Timber Beading / Scotia / Quad", "unit": "lm", "rate": 12.00, "source": "Standard estimating default"},
    "fascia": {"label": "Fascia (Colorbond / Timber)", "unit": "lm", "rate": 20.00, "source": "Standard estimating default"},
    "gutters": {"label": "Eaves Gutters", "unit": "lm", "rate": 18.00, "source": "Standard estimating default"},
    "downpipes": {"label": "Downpipes", "unit": "No.", "rate": 32.00, "source": "Standard estimating default"},
    "slab_concrete_area": {"label": "Concrete Slab & Footing System (Plan Area)", "unit": "m²", "rate": 165.00, "source": "Editable trade default"},
    "suspended_slab_area": {"label": "Suspended Concrete Floors & Balconies (Plan Area)", "unit": "m²", "rate": 280.00, "source": "Editable trade default"},
    "insulation_ceiling_batts": {"label": "Insulation — Ceiling Batts (Excl. Garage)", "unit": "m²", "rate": 16.00, "source": "Editable trade default"},
    "insulation_wall_batts": {"label": "Insulation — External Wall Batts & Wrap", "unit": "m²", "rate": 14.00, "source": "Editable trade default"},
    "insulation_roof_sarking": {"label": "Insulation — Roof Sarking / Anticon Blanket", "unit": "m²", "rate": 18.00, "source": "Editable trade default"},
    "waterproofing_membrane": {"label": "Wet-Area Waterproofing Membrane (NCC 2022)", "unit": "m²", "rate": 58.00, "source": "Editable trade default"},
    "waterproofing_waterstop_angles": {"label": "Wet-Area Doorway Waterstop Angles", "unit": "lm", "rate": 25.00, "source": "Editable trade default"},
    "electrical_fixtures": {"label": "Electrical Points & Fixtures Allowance", "unit": "No.", "rate": 145.00, "source": "Editable trade default"},
    "plumbing_fixtures": {"label": "Plumbing Points & Fixtures Allowance", "unit": "No.", "rate": 420.00, "source": "Editable trade default"},
}


def roof_is_only_over(outline: Any, drawn_roof: Mapping[str, Any], mm_per_pt: float) -> bool:
    """The drawn roof is this top storey's own: a roof plan that shows the lower roofs too would count what the storey below already has."""
    if not drawn_roof.get("laid_over_floor_plan"):
        return False
    eave_mm = max([float(v) for v in drawn_roof.get("eave_widths_mm") or ()], default=600.0)
    most = outline.buffer((eave_mm + 150.0) / mm_per_pt, join_style=2).area * (mm_per_pt / 1000.0) ** 2
    return float(drawn_roof["roof_plan_m2"]) <= 1.05 * most


ROOF_OR_SLAB_RATES = ("slab_", "roof_", "eaves_", "external_soffit", "fascia", "gutters", "downpipes", "insulation_roof")


def cost_for_levels(live_costing: Mapping[str, Any], levels: Sequence[int]) -> dict[str, Any]:
    """The cost of every level one plan is drawn for. Its roof and slab are there once, however many levels the plan stands for."""
    from copy import deepcopy

    out = deepcopy(dict(live_costing))
    n = len(levels)
    if n < 2 or not out.get("lines"):
        return out
    subtotal, extra = Decimal("0.00"), {k: Decimal("0.00") for k in ("labour", "material", "subcontract")}
    for line in out["lines"]:
        if not str(line.get("rate_key") or "").startswith(ROOF_OR_SLAB_RATES):
            before = Decimal(str(line["line_total"]))
            unit = sum(Decimal(str(line.get(f"{k}_rate") or 0)) for k in extra)
            for k in extra:
                if unit:
                    extra[k] += before * (n - 1) * Decimal(str(line.get(f"{k}_rate") or 0)) / unit
            line["line_total"] = float(_money(before * n))
            for field in ("quantity", "effective_quantity"):
                if isinstance(line.get(field), (int, float)):
                    line[field] = round(line[field] * n, 3)
            said = f"Counted for levels {', '.join(map(str, levels))}, which this one plan is drawn for"
            line["check_first"] = ". ".join(filter(None, (str(line.get("check_first") or ""), said)))
        subtotal += Decimal(str(line["line_total"]))
    for k, more in extra.items():
        out[f"{k}_subtotal_ex_gst"] = float(_money(Decimal(str(out.get(f"{k}_subtotal_ex_gst") or 0)) + more))
    margin = _money(subtotal * Decimal(str(out.get("margin_pct") or 0)) / _HUNDRED)
    gst = _money((subtotal + margin) * Decimal(str(out.get("gst_pct") or 0)) / _HUNDRED)
    out.update(subtotal_ex_gst=float(subtotal), margin_amount=float(margin), total_ex_gst=float(subtotal + margin), gst_amount=float(gst),
               grand_total_inc_gst=float(subtotal + margin + gst), levels_counted=list(levels))
    return out


def apply_costing_review_holds(live_costing: Mapping[str, Any], nine_trade_takeoff: Mapping[str, Any]) -> None:
    """Keep schedule holds on review pricing, including after rates are changed."""
    schedule = nine_trade_takeoff.get("schedule") or {}
    review_notes = {
        row["key"]: row.get("note") or "Quantity requires review"
        for row in schedule.get("rows") or ()
        if row.get("status") == "Needs review" or "choose" in str(row.get("note") or "").lower()       # measured, with the product still to pick
    }
    rate_parents = {
        "internal_walls_dry_plasterboard": "inner_wall",
        "internal_walls_wet_area": "inner_wall",
        "internal_wall_tiling": "inner_wall",
        "internal_walls_garage": "inner_wall",
        "external_facade_cladding": "outer_wall",
        "insulation_wall_batts": "outer_wall",
        "ceilings_lined": "ceiling",
        "outdoor_ceiling_lining": "ceiling_outdoor",
        "insulation_ceiling_batts": "ceiling",
        "ceiling_junction_square_set": "cornice",
        "ceiling_junction_shadowline": "cornice",
        "ceiling_junction_cornice": "cornice",
        "flooring_standard": "floor",
        "flooring_tiles": "floor",
        "flooring_epoxy": "floor",
        "flooring_concrete": "floor",
        "skirting_timber": "skirting",
        "skirting_wet_tile": "tile_skirting",
        "waterproofing_membrane": "membrane",
        "waterproofing_waterstop_angles": "waterstop",
        "architraves": "architrave",
        "framing_lintels": "lintels",
        "framing_wall_plates": "plates",
        "suspended_slab_area": "slab_between",
        "electrical_fixtures": "electrical",
        "plumbing_fixtures": "plumbing",
    }
    specific_parents = {
        "flooring_tiles": "floor.tiles",
        "flooring_epoxy": "floor.epoxy",
        "flooring_concrete": "floor.concrete",
        "ceiling_junction_square_set": "cornice.square_set",
        "ceiling_junction_shadowline": "cornice.shadowline",
        "ceiling_junction_cornice": "cornice.cornice",
    }
    for line in live_costing.get("lines") or ():
        key = str(line.get("rate_key") or "")
        reasons = []
        if rate_parents.get(key) in review_notes:
            reasons.append(review_notes[rate_parents[key]])
        if specific_parents.get(key) in review_notes:
            reasons.append(review_notes[specific_parents[key]])
        if key == "flooring_standard":
            reasons.extend(note for parent, note in review_notes.items()
                           if parent.startswith("floor.") and parent not in ("floor.tiles", "floor.epoxy", "floor.concrete"))
        if key in ("doors_supply_hang", "windows_supply_finish", "framing_lintels", "architraves") and "openings" in review_notes:
            reasons.append(review_notes["openings"])
        if schedule.get("storeys_may_overlap") and key.startswith(ROOF_OR_SLAB_RATES):
            reasons.append("May be counted on more than one floor. Check before use")
        existing = str(line.get("check_first") or "")
        for reason in reasons:
            if reason not in existing:
                existing = ". ".join(filter(None, (existing, reason)))
        if existing:
            line["check_first"] = existing


def compute_live_trade_costing(
    nine_trade_takeoff: Mapping[str, Any],
    *,
    roof_exterior: Optional[Mapping[str, Any]] = None,
    complete_trades: Optional[Mapping[str, Any]] = None,
    rate_overrides: Optional[Mapping[str, float]] = None,
    lms_splits: Optional[Mapping[str, Mapping[str, Any]]] = None,
    margin_pct: float = 0.0,
    gst_pct: Optional[float] = None,
    currency: Optional[str] = None,
) -> dict[str, Any]:
    """Compute exact-cent, zero-double-billing live trade costing over the unified takeoff (AG02 + T59)."""
    overrides = {str(k): float(v) for k, v in (rate_overrides or {}).items() if isinstance(v, (int, float)) and v >= 0}
    lms_map = dict(lms_splits or {})
    meas = nine_trade_takeoff.get("measurements") or {}
    wm = meas.get("wall_measurements") or {}
    sk = nine_trade_takeoff.get("skirting") or {}
    ar = nine_trade_takeoff.get("architraves") or {}
    cb = nine_trade_takeoff.get("cabinetry") or {}
    fr = nine_trade_takeoff.get("framing") or {}
    ledger_by_trade = {row.get("trade"): row for row in (nine_trade_takeoff.get("trade_ledger") or ())}
    rd = (roof_exterior or {}).get("roof_and_drainage") or {}
    cj = (roof_exterior or {}).get("ceiling_wall_junctions") or {}
    ct = complete_trades or nine_trade_takeoff.get("complete_trades") or {}
    wt_split = ct.get("wall_tiling_and_painting_split") or {}
    slab_info = ct.get("slab_and_siteworks") or {}
    roof_ins = ct.get("roof_details_and_insulation") or {}
    rcap = roof_ins.get("roof_capping") or {}
    ins = roof_ins.get("insulation") or {}
    wp = ct.get("waterproofing") or {}
    ep = ct.get("electrical_and_plumbing") or {}

    wet_paint_m2 = (
        wt_split.get("internal_wet_wall_painting_m2")
        if wt_split.get("zero_overlap_verified")
        else wm.get("internal_wet_area_net_m2")
    )
    wet_tile_wall_m2 = wt_split.get("internal_wall_tiling_m2") if wt_split.get("zero_overlap_verified") else None

    floor_by_fin = meas.get("floor_totals_by_finish_m2") or {}
    floor_tiles_m2 = float(floor_by_fin.get("tiles") or 0.0) + float((meas.get("outdoor_floor_totals_by_finish_m2") or {}).get("tiles") or 0.0)
    floor_epoxy_m2 = float(floor_by_fin.get("epoxy") or 0.0)
    floor_concrete_m2 = float(floor_by_fin.get("concrete") or 0.0)
    floor_std_m2 = sum(
        float(v or 0.0)
        for k, v in floor_by_fin.items()
        if k not in ("tiles", "epoxy", "concrete")
    )

    windows = (ledger_by_trade.get("3_windows") or {}).get("primary_quantity")
    if high := len(nine_trade_takeoff.get("high_windows") or ()):          # listed on their own line, but windows to buy and fit all the same
        windows = (windows or 0.0) + high
    raw_quantities: list[tuple[str, Optional[float]]] = [
        ("slab_concrete_area", slab_info.get("total_slab_area_m2")),
        ("suspended_slab_area", slab_info.get("upper_slab_to_price_m2")),
        ("internal_walls_dry_plasterboard", wm.get("internal_dry_plasterboard_net_m2")),
        ("internal_walls_wet_area", wet_paint_m2),
        ("internal_wall_tiling", wet_tile_wall_m2),
        ("internal_walls_garage", wm.get("internal_garage_net_m2")),
        ("external_facade_cladding", wm.get("external_wall_net_area_m2")),
        ("doors_supply_hang", (ledger_by_trade.get("2_doors") or {}).get("primary_quantity")),
        ("windows_supply_finish", windows),
        ("ceilings_lined", meas.get("total_ceiling_area_m2")),
        ("ceiling_junction_square_set", cj.get("square_set_lm")),
        ("ceiling_junction_shadowline", cj.get("shadowline_lm")),
        ("ceiling_junction_cornice", cj.get("cornice_lm")),
        ("flooring_standard", round(floor_std_m2, 4) if floor_std_m2 > 0 else None),
        ("flooring_tiles", round(floor_tiles_m2, 4) if floor_tiles_m2 > 0 else None),
        ("flooring_epoxy", round(floor_epoxy_m2, 4) if floor_epoxy_m2 > 0 else None),
        ("flooring_concrete", round(floor_concrete_m2, 4) if floor_concrete_m2 > 0 else None),
        ("skirting_timber", sk.get("total_net_skirting_lm")),
        ("skirting_wet_tile", sk.get("total_wet_area_tile_skirting_lm")),
        ("architraves", ar.get("total_architrave_lm")),
        ("cabinetry_assemblies", cb.get("assembly_count")),
        ("framing_wall_plates", fr.get("total_wall_plates_lm")),
        ("framing_lintels", fr.get("total_lintel_order_length_lm")),
        ("roof_sheeting_main", rd.get("sloped_main_roof_sheeting_area_m2")),
        ("roof_sheeting_patio", rd.get("secondary_patio_roof_sheeting_area_m2")),
        ("roof_ridge_and_hip_capping", rcap.get("total_ridge_and_hip_lm")),
        ("gable_end_wall_cladding", rcap.get("gable_wall_area_m2")),
        ("eaves_soffit_lining", rd.get("eaves_soffit_area_m2")),
        ("outdoor_ceiling_lining", (rd.get("roof_plan_reading") or {}).get("covered_lining_m2") or meas.get("outdoor_ceiling_area_m2")),      # the roof plan's own figure covers the same porches
        ("external_soffit_beading", rd.get("external_soffit_beading_lm")),
        ("fascia", rd.get("fascia_lm")),
        ("gutters", rd.get("gutter_lm")),
        ("downpipes", rd.get("downpipe_count")),
        ("insulation_ceiling_batts", ins.get("ceiling_batts_area_m2")),
        ("insulation_wall_batts", ins.get("external_wall_batts_area_m2")),
        ("insulation_roof_sarking", ins.get("roof_blanket_sarking_area_m2")),
        ("waterproofing_membrane", wp.get("total_waterproofing_membrane_m2") if wp.get("total_waterproofing_membrane_m2") is not None
         else wp.get("measured_rooms_waterproofing_membrane_m2")),
        ("waterproofing_waterstop_angles", wp.get("doorway_waterstop_angles_lm")),
        ("electrical_fixtures", (ep.get("electrical") or {}).get("total_fixture_count")),
        ("plumbing_fixtures", (ep.get("plumbing") or {}).get("total_fixture_count")),
    ]

    lines: list[dict[str, Any]] = []
    seen_rate_keys: set[str] = set()
    subtotal_dec = Decimal("0.00")
    labour_sub_dec = Decimal("0.00")
    material_sub_dec = Decimal("0.00")
    subcontract_sub_dec = Decimal("0.00")

    for key, qty in raw_quantities:
        if not isinstance(qty, (int, float)) or qty <= 0 or key in seen_rate_keys:
            continue
        seen_rate_keys.add(key)
        meta = DEFAULT_EDITABLE_TRADE_RATES_AUD[key]
        lms = lms_map.get(key) or {}
        waste_pct = max(0.0, float(lms.get("waste_pct") or 0.0))
        markup_pct = max(0.0, float(lms.get("markup_pct") or 0.0))
        eff_qty = float(qty) * (1.0 + waste_pct / 100.0)
        rate_val = overrides.get(key, starting_rate(meta))
        eff_rate_val = rate_val * (1.0 + markup_pct / 100.0)
        # Price the printed (3 dp) quantity so quantity x unit rate = line total to the cent.
        qty_dec = Decimal(str(round(eff_qty, 3)))
        rate_dec = Decimal(str(round(eff_rate_val, 2)))
        line_total = _money(qty_dec * rate_dec)
        subtotal_dec += line_total

        lr = lms.get("labour_rate")
        mr = lms.get("material_rate")
        sr = lms.get("subcontract_rate")
        if any(isinstance(v, (int, float)) for v in (lr, mr, sr)):
            l_tot = _money(qty_dec * Decimal(str(round(float(lr or 0.0), 2))))
            m_tot = _money(qty_dec * Decimal(str(round(float(mr or 0.0), 2))))
            s_tot = _money(qty_dec * Decimal(str(round(float(sr or 0.0), 2))))
        else:
            l_tot, m_tot, s_tot = Decimal("0.00"), Decimal("0.00"), line_total
        labour_sub_dec += l_tot
        material_sub_dec += m_tot
        subcontract_sub_dec += s_tot

        lines.append({
            "rate_key": key,
            "item": meta["label"],
            "quantity": round(float(qty), 3),
            "waste_pct": round(waste_pct, 2),
            "effective_quantity": float(qty_dec),
            "unit": meta["unit"],
            "labour_rate": round(float(lr), 2) if isinstance(lr, (int, float)) else 0.0,
            "material_rate": round(float(mr), 2) if isinstance(mr, (int, float)) else 0.0,
            "subcontract_rate": round(float(sr), 2) if isinstance(sr, (int, float)) else float(rate_dec),
            "markup_pct": round(markup_pct, 2),
            "unit_rate": float(rate_dec),
            "line_total": float(line_total),
            "rate_source": "owner_override" if key in overrides else meta["source"] if rate_val else "No rate entered yet",
        })

    apply_costing_review_holds({"lines": lines}, nine_trade_takeoff)

    # AG02: Zero-double-billing invariant audit
    lines_by_key = {ln["rate_key"]: ln for ln in lines}
    wall_sum_ok = True
    int_net_wall = wm.get("total_net_wall_area_m2")
    if isinstance(int_net_wall, (int, float)) and int_net_wall > 0:
        billed_int_wall = sum(
            float((lines_by_key.get(k) or {}).get("quantity") or 0.0)
            for k in ("internal_walls_dry_plasterboard", "internal_walls_wet_area", "internal_wall_tiling", "internal_walls_garage")
        )
        wall_sum_ok = abs(billed_int_wall - float(int_net_wall)) <= 0.05
    junc_sum_ok = True
    tot_junc = cj.get("total_ceiling_junction_lm")
    if isinstance(tot_junc, (int, float)) and tot_junc > 0:
        billed_junc = sum(
            float((lines_by_key.get(k) or {}).get("quantity") or 0.0)
            for k in ("ceiling_junction_square_set", "ceiling_junction_shadowline", "ceiling_junction_cornice")
        )
        junc_sum_ok = abs(billed_junc - float(tot_junc)) <= 0.05
    sum_check = sum((Decimal(str(ln["line_total"])) for ln in lines), Decimal("0.00")) == subtotal_dec

    margin_dec = Decimal(str(max(0.0, float(margin_pct))))
    gst_dec = Decimal(str(max(0.0, tax_rate(gst_pct))))
    margin_amt = _money(subtotal_dec * (margin_dec / _HUNDRED))
    pre_gst = subtotal_dec + margin_amt
    gst_amt = _money(pre_gst * (gst_dec / _HUNDRED))
    grand_total = pre_gst + gst_amt

    return {
        "schema_version": ROOF_EXTERIOR_COSTING_SCHEMA_VERSION,
        "currency": currency or current().currency,
        "double_billing_prevented": bool(wall_sum_ok and junc_sum_ok and sum_check and len(seen_rate_keys) == len(lines)),
        "anti_double_billing_audit": {
            "unique_rate_keys": len(seen_rate_keys) == len(lines),
            "wall_tiling_painting_conservation": wall_sum_ok,
            "ceiling_junction_conservation": junc_sum_ok,
            "exact_cent_subtotal_match": sum_check,
        },
        "rates_editable": True,
        "quantity_authorized": False,
        "commercial_publishable": False,
        "labour_subtotal_ex_gst": float(labour_sub_dec),
        "material_subtotal_ex_gst": float(material_sub_dec),
        "subcontract_subtotal_ex_gst": float(subcontract_sub_dec),
        "subtotal_ex_gst": float(subtotal_dec),
        "margin_pct": float(margin_dec),
        "margin_amount": float(margin_amt),
        "total_ex_gst": float(pre_gst),
        "gst_pct": float(gst_dec),
        "gst_amount": float(gst_amt),
        "grand_total_inc_gst": float(grand_total),
        "lines": lines,
    }


def export_priced_boq_csv(live_costing: Mapping[str, Any]) -> str:
    """Export the live priced trade costing schedule to clean CSV."""
    buf = io.StringIO()
    writer = csv.writer(buf)
    live_costing = costing_in_local_units(live_costing)
    curr = live_costing.get("currency", "AUD")
    writer.writerow(["Rate Key", "Trade Item", "Quantity", "Unit", f"Unit Rate ({curr})", f"Total ({curr})", "Rate Source", "Authorised", "Check first"])
    for ln in live_costing.get("lines") or ():
        writer.writerow([
            ln["rate_key"],
            say(ln["item"]),
            # The priced quantity (after waste), so Quantity x Unit Rate = Total.
            ln.get("effective_quantity", ln["quantity"]),
            ln["unit"],
            f"{ln['unit_rate']:.2f}",
            f"{ln['line_total']:.2f}",
            ln["rate_source"],
            "NO (Review Only)",
            say(ln.get("check_first", "")),
        ])
    writer.writerow(["", say("Subtotal (Ex GST)"), "", "", "", f"{live_costing.get('subtotal_ex_gst', 0.0):.2f}", "", "", ""])
    if live_costing.get("margin_pct"):
        writer.writerow(["", f"Margin ({live_costing['margin_pct']}%)", "", "", "", f"{live_costing.get('margin_amount', 0.0):.2f}", "", "", ""])
    writer.writerow(["", say(f"GST ({live_costing.get('gst_pct', 10.0)}%)"), "", "", "", f"{live_costing.get('gst_amount', 0.0):.2f}", "", "", ""])
    writer.writerow(["", say(f"Grand Total (Inc GST, {curr})"), "", "", "", f"{live_costing.get('grand_total_inc_gst', 0.0):.2f}", "", "NO (Review Only)", ""])
    return buf.getvalue()
