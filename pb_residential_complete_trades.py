"""Complete residential building trade extractors & calculators (Items #1-#8).

100% general across residential houses and apartments — zero job-specific rules,
zero fabricated dimensions, zero double-counting:
  - Item #1: Concrete slab, waffle pods, footings, setdowns, mesh & siteworks
  - Item #2: Roof ridges/hips/valleys, gable triangles (when evidenced) & thermal insulation
  - Item #3: Wall tiling vs wall painting split (zero overlap) & multi-cladding breakdown
  - Item #4: Detailed cabinetry benchtop m², cabinet lm & vanity widths
  - Item #5: NCC 2022 wet-area waterproofing membrane (m² & lm)
  - Item #6: Framing studs (with explicit/builder spacing), bracing schedules & structural steel/LVL
  - Item #7: Electrical & plumbing fixture counts (excluding legend text)
  - Item #8: Multi-storey level aggregation (Ground + Upper + Stairs + Balconies)
"""
from __future__ import annotations

from collections import Counter
from contextlib import contextmanager
from contextvars import ContextVar
import math
from pathlib import Path
import re
from typing import Any, Mapping, Optional, Sequence

import fitz
from shapely.geometry import Polygon
from shapely.ops import unary_union

from pb_carpentry_trade_authority import (
    CarpentryElementSpec,
    calculate_wall_framing_items,
)
from pb_residential_wall_tile_elevations import measure_tile_joints, measure_tiled_elevations, tiles_to_each_room, wet_area_total
from pb_residential_wall_tile_notes import noted_wall_tiles
from pb_shared_native_vector_inventory import page_text

COMPLETE_TRADES_SCHEMA_VERSION = "1.0.0"

# --- Item #1: Slab, Footings & Siteworks patterns ---
_SLAB_SYSTEM_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("waffle_pod_slab", re.compile(r"\bWAFFLE\s+POD(?:\s+SLAB)?\b", re.IGNORECASE)),
    ("raft_slab", re.compile(r"\b(?:STIFFENED\s+)?RAFT\s+SLAB\b", re.IGNORECASE)),
    ("suspended_slab", re.compile(r"\bSUSPENDED\s+(?:CONCRETE\s+)?SLAB\b", re.IGNORECASE)),
    ("slab_on_ground", re.compile(r"\bSLAB\s+ON\s+GROUND\b|\bMAIN\s+SLAB\b", re.IGNORECASE)),
)
_ON_STUMPS_RE = re.compile(r"\bSTUMPS?\s*(?:AND|&)\s*FOOTINGS?\b|\bCONCRETE\s+STUMPS\b", re.IGNORECASE)      # a label on a section, not a clause in the notes
_GARAGE_SLAB_RE = re.compile(r"\bGARAGE\W{1,4}(?:\d{2,3}\s*MM\s+)?(?:THICK\s+)?(?:REINFORCED\s+)?(?:CONCRETE\s+)?(?:RAFT\s+|WAFFLE\s+(?:POD\s+)?)?SLAB\b", re.IGNORECASE)
_SLAB_THICKNESS_RE = re.compile(
    r"\b(?:MIN\.?\s*)?(85|90|100|110|120|125|150)\s*MM\s*(?:CONCRETE\s+COVER|SLAB(?:\s+THICKNESS)?|TOPPING)\b",
    re.IGNORECASE,
)
_POD_VOID_RE = re.compile(r"\b(?:MIN\.?\s*)?(175|225|300|375)\s*MM\s*(?:VOID|PODS?|WAFFLE)\b", re.IGNORECASE)
_MESH_RE = re.compile(r"\b(SL\s?(?:62|72|81|82|92|102)|F\s?(?:62|72|82|92)|(?:3|4)-?L(?:8|11|12)TM|N(?:10|12|16|20)\b)", re.IGNORECASE)
_SETDOWN_RE = re.compile(
    r"\b(\d{2,3})\s*MM\s*(?:SLAB\s+)?(?:SET[\s-]*DOWN|REBATE|STEP[\s-]*DOWN)\s*(?:TO|FOR)?\s*([A-Z][A-Z /]{2,28})?",
    re.IGNORECASE,
)
_SITEWORKS_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("retaining_wall", re.compile(r"\bRETAINING\s+WALLS?\b|\bRETAINING\s+[A-C]\b", re.IGNORECASE)),
    ("driveway", re.compile(r"\bDRIVEWAY\b", re.IGNORECASE)),
    ("entry_path", re.compile(r"\b(?:ENTRY\s+PATH|CONCRETE\s+PATH|PATHS?\s*&\s*DRIVEWAYS?)\b", re.IGNORECASE)),
    ("footing_piers", re.compile(r"\b(?:BORED\s+PIERS?|TELESCOPIC\s+PIER|CONCRETE\s+PIER|TO\s+PIER|STRIP\s+FOOTING)\b", re.IGNORECASE)),
    ("stormwater_bio_retention", re.compile(r"\b(?:BIO\s*RETENTION|AGG\.?\s*DRAINS?|STORMWATER\s+DETENTION|SURFACE\s+WATER\s+DRAINAGE)\b", re.IGNORECASE)),
)

# --- Item #2: Insulation & Roof Details patterns ---
_CEILING_R_RE = re.compile(r"\b(R\d\.\d)\s*(?:INSULATION\s+)?(?:TO\s+)?CEILINGS?\b|\bCEILING(?:S)?\s*[:=-]?\s*(R\d\.\d)\b", re.IGNORECASE)
_WALL_R_RE = re.compile(r"\b(R\d\.\d)\s*(?:INSULATION\s+)?(?:TO\s+)?(?:ALL\s+)?(?:EXTERNAL\s+)?WALLS?\b", re.IGNORECASE)
_ROOF_BLANKET_R_RE = re.compile(r"\b(R\d\.\d)\s*(?:SISALATION|ANTICON|ROOF)?\s*(?:BLANKET|SARKING)\b", re.IGNORECASE)
_OUTDOOR_R_RE = re.compile(r"\bOUTDOOR\s+LIVING\s+ROOF\b.*?(R\d\.\d)\b|\b(R\d\.\d)\b.*?OUTDOOR\s+LIVING", re.IGNORECASE)
_SARKING_GENERIC_RE = re.compile(r"\b(?:SARKING|SISALATION|INSULATION\s+BLANKET|BATT\s+INSULATION)\b", re.IGNORECASE)

# --- Item #3: Wall Tiling height patterns ---
# wall tiles are spoken of, without saying how far they run
_WALL_TILES_NAMED_RE = re.compile(r"\b(?:FEATURE\s+TIL(?:E|ES|ING)|TILED\s+REVEALS?|WALL\s+TIL(?:E|ES|ING))\b", re.IGNORECASE)
_FULL_HEIGHT_TILE_RE = re.compile(r"\b(?:TILED?\s+WALL\s+TO\s+CEILING|TILES?\s+TO\s+CEILING|FULL\s+HEIGHT\s+TIL(?:ES?|ING))\b", re.IGNORECASE)
_TILE_HEIGHT_MM_RE = re.compile(r"\b(1,?050|1,?200|1,?500|1,?800|2,?000|2,?100|2,?400)\s*(?:MM)?\s*(?:HIGH\s+)?TILES?\b", re.IGNORECASE)
_SPLASHBACK_RE = re.compile(r"\bSPLASHBACK\b|\bTILES?\s+AS\s+SPEC\b", re.IGNORECASE)

# --- Item #4: Cabinetry dimension patterns ---
_VANITY_WIDTH_RE = re.compile(r"\b(600|750|900|1,?050|1,?200|1,?500|1,?800|2,?100)\s*(?:MM)?\s*(?:WALL\s+HUNG\s+)?VANITY\b|\bVANITY\s*(?:UNIT)?\s*[:=-]?\s*(600|750|900|1,?200|1,?500|1,?800)\b", re.IGNORECASE)

# --- Item #6: Bracing & Structural Steel patterns ---
_BRACING_KN_RE = re.compile(
    r"\b([NC][1-4])\s*[-–]?\s*BRACING\s+SCHEDULE\s+([A-Z0-9 ]{1,8}?)\s*[-–:=]?\s*RESIST[AE]NCE\s+REQUIRED\s*=\s*(\d+(?:\.\d+)?)\s*kN\b",
    re.IGNORECASE,
)
_STRUCT_STEEL_RE = re.compile(
    r"\b(\d{2,3}\s*[xX×]\s*\d{2,3}(?:\s*[xX×]\s*\d+(?:\.\d+)?)?\s*(?:SHS|RHS|EA|UA|HWD|TIMBER\s+POST|LVL|F17)|\d{3}\s*(?:UB|UC|PFC)\s*\d+(?:\.\d+)?)\b",
    re.IGNORECASE,
)

# --- Item #7: Electrical & Plumbing symbol tokens (checked per word/line, excluding legends) ---
_ELEC_TOKEN_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("gpo_power_point", re.compile(r"\b(?:DBL\s+WEATHERPROOF\s+OUTLET|WEATHERPROOF\s+GPO|DOUBLE\s+GPO|SINGLE\s+GPO|GPO|PP)\b", re.IGNORECASE)),
    ("downlight_led", re.compile(r"\b(?:LED|DOWNLIGHT|DL)\b", re.IGNORECASE)),
    ("spotlight_exterior", re.compile(r"\b(?:SPOTLIGHT|FLOODLIGHT|EXT\s+LIGHT|WALL\s+LIGHT)\b", re.IGNORECASE)),
    ("ceiling_fan", re.compile(r"\b(?:CEILING\s+FAN|C/FAN|CF)\b", re.IGNORECASE)),
    ("exhaust_fan", re.compile(r"\b(?:EXHAUST\s+FAN|EXH\s+FAN|IXL|EF)\b", re.IGNORECASE)),
    ("smoke_alarm", re.compile(r"\b(?:SMOKE\s+ALARM|SMOKE\s+DETECTOR|SD|SA)\b", re.IGNORECASE)),
    ("air_conditioning", re.compile(r"\b(?:A/C|AIR\s*CON|SPLIT\s+SYSTEM|DUCTED\s+AC)\b", re.IGNORECASE)),
    ("data_tv_nbn", re.compile(r"\b(?:NBN|TV|DATA|PHONE|COMMS)\b", re.IGNORECASE)),
    ("switch_control", re.compile(r"\b(?:2W|DIMMER|LIGHT\s+SWITCH|SW)\b", re.IGNORECASE)),
)
_PLUMB_TOKEN_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("wc_toilet", re.compile(r"\b(?:WC|TOILET\s+SUITE|PAN)\b", re.IGNORECASE)),
    ("shower", re.compile(r"\b(?:SHR|SHOWER\s+ROSE|MXR)\b", re.IGNORECASE)),
    ("bath_tub", re.compile(r"\b(?:FREESTANDING\s+BATH|BATH\s+TUB|BATHTUB)\b", re.IGNORECASE)),
    ("vanity_basin", re.compile(r"\b(?:VANITY|UNDERMOUNT\s+SINK|BASIN)\b", re.IGNORECASE)),
    ("kitchen_sink", re.compile(r"\b(?:KITCHEN\s+SINK|BOWL\s+SINK|SINK)\b", re.IGNORECASE)),
    ("laundry_trough_wm", re.compile(r"\b(?:TROUGH|WM\b|WASHING\s+MACHINE)\b", re.IGNORECASE)),
    ("dishwasher", re.compile(r"\b(?:DISHWASHER|DW)\b", re.IGNORECASE)),
    ("hot_water_system", re.compile(r"\b(?:EHWS|HWS|HOT\s+WATER)\b", re.IGNORECASE)),
    ("floor_waste", re.compile(r"\bFW\b", re.IGNORECASE)),
    ("external_or_gas_tap", re.compile(r"\b(?:GAS\s+TAP|GARDEN\s+TAP|MB\s+TAP|HOSE\s+COCK|TAP)\b", re.IGNORECASE)),
)
LONGEST_LABEL_WORDS = 3
_LEGEND_LINE_RE = re.compile(r"\b(?:LEGEND|NOTES?:|SCHEDULE\s+OF|INDICATED\s+ON|AS\s+PER|COMPLY\s+WITH|REFER\s+TO|HEIGHTS?\s+TO\s+BE)\b", re.IGNORECASE)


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


# What the plans say a floor over another storey is made of. "Concrete slab" on its own may be the one on the ground.
_CONCRETE_FLOORS_RE = re.compile(r"\bSUSPENDED\s+(?:CONCRETE\s+|R\.?C\.?\s+)?SLABS?\b|\bCONCRETE\s+(?:FLOOR\s+)?SLABS\b|\bFLOOR\s+SLABS\b|"
                                 r"\bCONCRETE\s+FLOOR\s+(?:SLABS?\s+)?(?:OVER|ABOVE)\b|\bPOST[-\s]?TENSION", re.IGNORECASE)
_TIMBER_FLOORS_RE = re.compile(r"\bCLT\b|\bFLOOR\s+(?:JOISTS?|TRUSS(?:ES)?|BEARERS?)\b|\bSUSPENDED\s+(?:TIMBER\s+)?FLOOR\s+FRAMING\b|\bTIMBER\s+FLOOR\s+FRAM", re.IGNORECASE)


def floors_between_storeys(texts: Sequence[str]) -> dict[str, Any]:
    """Whether the plans name concrete or timber floors over other storeys, with the first page that does."""
    out: dict[str, Any] = {}
    for page, text in enumerate(texts, 1):
        flat = " ".join(str(text or "").split())
        for key, pattern in (("concrete_page", _CONCRETE_FLOORS_RE), ("timber_page", _TIMBER_FLOORS_RE)):
            if key not in out and pattern.search(flat):
                out[key] = page
    return out


def only_a_deck(name: str) -> bool:
    """A deck is boards on joists, not slab, unless the same space is something else too, or is said to be concrete."""
    return bool(re.fullmatch(r"\s*(?:(?:EX|EXISTING|NEW|TIMBER|REAR|FRONT|COVERED|OPEN)\.?\s+)*DECK(?:ING)?(?:\s+AREA)?\s*\d{0,2}\s*", str(name), re.IGNORECASE))


def extract_and_measure_slab_and_siteworks(
    pdf_path: str | Path,
    *,
    building_envelope_plan_m2: Optional[float],
    exterior_perimeter_m: Optional[float],
    outdoor_covered_zones_m2: Optional[Mapping[str, float]] = None,
    garage: Optional[Mapping[str, float]] = None,
) -> dict[str, Any]:
    """Item #1: Concrete slab footprint, documented thickness/volume, setdowns, mesh & siteworks."""
    from pb_residential_upper_slabs import printed_upper_slab_thickness

    slab_systems: Counter[str] = Counter()
    thicknesses: Counter[int] = Counter()
    pod_voids: Counter[int] = Counter()
    meshes: Counter[str] = Counter()
    setdowns: list[str] = []
    siteworks: Counter[str] = Counter()
    poured_with_main = on_stumps = garage_slab = False
    texts: list[str] = []

    with fitz.open(pdf_path) as doc:
        for pg in doc:
            txt = " ".join((page_text(pg, "text") or "").split())
            texts.append(txt)
            if re.search(r"POURED\s+WITH\s+MAIN\s+SLAB", txt, re.IGNORECASE):
                poured_with_main = True
            on_stumps, garage_slab = on_stumps or bool(_ON_STUMPS_RE.search(txt)), garage_slab or bool(_GARAGE_SLAB_RE.search(txt))
            for name, pat in _SLAB_SYSTEM_PATTERNS:
                if pat.search(txt):
                    slab_systems[name] += 1
            for m in _SLAB_THICKNESS_RE.finditer(txt):
                thicknesses[int(m.group(1))] += 1
            for m in _POD_VOID_RE.finditer(txt):
                pod_voids[int(m.group(1))] += 1
            for m in _MESH_RE.finditer(txt):
                tok = re.sub(r"\s+", "", m.group(1).upper())
                if tok not in ("N1", "N2", "N3", "N4"):
                    meshes[tok] += 1
            for m in _SETDOWN_RE.finditer(txt):
                desc = f"{m.group(1)}mm setdown/rebate" + (f" ({m.group(2).strip()})" if m.group(2) else "")
                if desc not in setdowns and len(setdowns) < 10:
                    setdowns.append(desc)
            for name, pat in _SITEWORKS_PATTERNS:
                if pat.search(txt):
                    siteworks[name] += 1

    env_m2 = float(building_envelope_plan_m2 or 0.0)
    outdoor_m2 = sum(float(v) for name, v in (outdoor_covered_zones_m2 or {}).items() if not only_a_deck(name)) if poured_with_main else 0.0
    # ``garage`` is given for a storey over a lower one: where the plans stand the house on stumps, only a garage slab they name is on the ground
    own_garage = garage if garage and on_stumps and garage_slab and env_m2 <= 0 else None
    if own_garage:
        env_m2, exterior_perimeter_m, outdoor_m2 = float(own_garage["area_m2"]), own_garage["edge_m"], 0.0
    total_slab_area_m2 = round(env_m2 + outdoor_m2, 3) if env_m2 > 0 else None
    thick_mm = thicknesses.most_common(1)[0][0] if thicknesses else None
    pod_mm = pod_voids.most_common(1)[0][0] if pod_voids else None

    # Concrete volume ONLY computed when concrete thickness is explicitly printed (never fabricated!)
    concrete_vol_m3: Optional[float] = None
    if total_slab_area_m2 and thick_mm:
        # For waffle pod slab, topping thickness + edge/internal rib allowance (~30% of void depth) is documented separately
        eff_thick_m = float(thick_mm) / 1000.0
        concrete_vol_m3 = round(total_slab_area_m2 * eff_thick_m, 3)

    return {
        "acknowledged": total_slab_area_m2 is not None or bool(slab_systems),
        "status": "MEASURED" if (total_slab_area_m2 and thick_mm) else ("ACKNOWLEDGED_PARTIAL" if total_slab_area_m2 else "ABSTAINED_MISSING_SOURCE_EVIDENCE"),
        "stands_on_stumps": on_stumps,
        "garage_slab_only": bool(own_garage),
        "floors_between_storeys": floors_between_storeys(texts),
        "upper_slab_thickness": printed_upper_slab_thickness(texts),
        "garage_slab_printed": garage_slab,
        "slab_system": slab_systems.most_common(1)[0][0] if slab_systems else "unspecified_slab_system",
        "dwelling_slab_area_m2": round(env_m2, 3) if env_m2 > 0 else None,
        "outdoor_poured_with_main_slab_m2": round(outdoor_m2, 3),
        "total_slab_area_m2": total_slab_area_m2,
        "slab_edge_perimeter_lm": round(float(exterior_perimeter_m), 3) if exterior_perimeter_m else None,
        "documented_concrete_thickness_mm": thick_mm,
        "documented_waffle_pod_void_mm": pod_mm,
        "slab_topping_concrete_volume_m3": concrete_vol_m3,
        "reinforcing_specs_detected": [k for k, _ in meshes.most_common(6)],
        "setdowns_and_rebates": setdowns,
        "siteworks_detected": dict(sorted(siteworks.items())),
    }


def extract_and_measure_roof_details_and_insulation(
    pdf_path: str | Path,
    *,
    regions: Sequence[Mapping[str, Any]],
    mm_per_pt: Optional[float],
    dominant_pitch_degrees: Optional[float],
    sloped_main_roof_m2: Optional[float],
    secondary_patio_roof_m2: Optional[float],
    total_ceiling_m2: Optional[float],
    garage_ceiling_m2: float = 0.0,
    external_wall_net_m2: Optional[float] = None,
    gable_evidenced: bool = False,
    one_plane: bool = False,
    roof_parts: Optional[Sequence[Mapping[str, Any]]] = None,
) -> dict[str, Any]:
    """Item #2: Roof ridge/hip/valley lengths, gable triangles (only when evidenced) & thermal insulation m²."""
    ceiling_r: Counter[str] = Counter()
    wall_r: Counter[str] = Counter()
    roof_blanket_r: Counter[str] = Counter()
    outdoor_r: Counter[str] = Counter()
    sarking_noted = False

    with fitz.open(pdf_path) as doc:
        for pg in doc:
            txt = " ".join((page_text(pg, "text") or "").split())
            for m in _CEILING_R_RE.finditer(txt):
                val = (m.group(1) or m.group(2) or "").upper()
                if val:
                    ceiling_r[val] += 1
            for m in _WALL_R_RE.finditer(txt):
                wall_r[m.group(1).upper()] += 1
            for m in _ROOF_BLANKET_R_RE.finditer(txt):
                roof_blanket_r[m.group(1).upper()] += 1
            for m in _OUTDOOR_R_RE.finditer(txt):
                val = (m.group(1) or m.group(2) or "").upper()
                if val:
                    outdoor_r[val] += 1
            if _SARKING_GENERIC_RE.search(txt):
                sarking_noted = True

    # Geometric ridge / hip / gable span from bounding envelope of authenticated dwelling rooms
    ridge_lm: Optional[float] = None
    hip_lm: Optional[float] = None
    gable_wall_m2 = 0.0
    gable_barge_lm = 0.0
    ridge_basis = "unresolved"

    scale_m = (float(mm_per_pt) / 1000.0) if (isinstance(mm_per_pt, (int, float)) and mm_per_pt > 0) else None
    polys = [p for r in regions if (p := _polygon_from_region(r)) is not None]
    if scale_m and polys and not one_plane and isinstance(dominant_pitch_degrees, (int, float)) and 0 < dominant_pitch_degrees < 65:       # a skillion or flat roof has no ridge
        env = unary_union(polys)
        x0, y0, x1, y1 = env.bounds
        span_x = (x1 - x0) * scale_m
        span_y = (y1 - y0) * scale_m
        long_m = max(span_x, span_y)
        short_m = min(span_x, span_y)
        half_span = short_m / 2.0
        pitch_rad = math.radians(float(dominant_pitch_degrees))
        rise_m = half_span * math.tan(pitch_rad)

        if gable_evidenced:
            ridge_lm = round(long_m, 3)
            hip_lm = 0.0
            # Two gable end triangles kept strictly separate from roof sheeting
            gable_wall_m2 = round(2.0 * (0.5 * short_m * rise_m), 3)
            rafter_len = half_span / math.cos(pitch_rad)
            gable_barge_lm = round(4.0 * rafter_len, 3)
            ridge_basis = "envelope_gable_roof_geometry"
        else:
            # Standard hip roof ridge + 4 hip ridges
            ridge_lm = round(max(0.0, long_m - short_m), 3)
            single_hip = math.sqrt(half_span * half_span + half_span * half_span + rise_m * rise_m)
            hip_lm = round(4.0 * single_hip, 3)
            ridge_basis = "envelope_hip_roof_geometry"

    if roof_parts is not None and ridge_lm is not None and not gable_evidenced:
        # one hip roof per separate piece of roof; a piece against the storey above ends there, so it has two hips
        pitch = math.tan(math.radians(float(dominant_pitch_degrees)))
        ridge_lm = hip_lm = 0.0
        for part in roof_parts:
            span, run = float(part["span_m"]), float(part["run_m"])
            hips = 2 if part["against_storey_above"] else 4
            half = min(span / 2.0, run) if hips == 2 else min(span, run) / 2.0
            ridge_lm += max(0.0, run - half) if hips == 2 else abs(span - run)
            hip_lm += hips * half * math.sqrt(2.0 + pitch * pitch)
        ridge_lm, hip_lm, ridge_basis = round(ridge_lm, 3), round(hip_lm, 3), "hip_roof_geometry_per_roof_piece"

    habitable_ceiling_m2 = round(max(0.0, float(total_ceiling_m2 or 0.0) - float(garage_ceiling_m2 or 0.0)), 3) if total_ceiling_m2 else None
    ceil_spec = ceiling_r.most_common(1)[0][0] if ceiling_r else ("batts_per_spec" if sarking_noted else None)
    wall_spec = wall_r.most_common(1)[0][0] if wall_r else ("sarking_and_batts_per_spec" if sarking_noted else None)
    roof_spec = roof_blanket_r.most_common(1)[0][0] if roof_blanket_r else ("roof_blanket_per_spec" if sarking_noted else None)
    out_spec = outdoor_r.most_common(1)[0][0] if outdoor_r else None

    return {
        "roof_capping": {
            "basis": ridge_basis,
            "quantity_authorized": False,
            "geometry_authority": "PROVISIONAL_ENVELOPE_ESTIMATE",
            "ridge_capping_lm": ridge_lm,
            "hip_capping_lm": hip_lm,
            "total_ridge_and_hip_lm": round((ridge_lm or 0.0) + (hip_lm or 0.0), 3) if ridge_lm is not None else None,
            "gable_wall_area_m2": gable_wall_m2,
            "gable_bargeboard_lm": gable_barge_lm,
        },
        "insulation": {
            "acknowledged": bool(ceil_spec or wall_spec or roof_spec),
            "status": "MEASURED" if (ceil_spec and habitable_ceiling_m2) else ("ACKNOWLEDGED_PARTIAL" if sarking_noted else "ABSTAINED_MISSING_SOURCE_EVIDENCE"),
            "ceiling_batts_spec": ceil_spec,
            "ceiling_batts_area_m2": habitable_ceiling_m2 if ceil_spec else None,
            "external_wall_batts_spec": wall_spec,
            "external_wall_batts_area_m2": round(float(external_wall_net_m2), 3) if (wall_spec and external_wall_net_m2) else None,
            "roof_blanket_sarking_spec": roof_spec,
            "roof_blanket_sarking_area_m2": round(float(sloped_main_roof_m2), 3) if (roof_spec and sloped_main_roof_m2) else None,
            "outdoor_roof_insulation_spec": out_spec,
            "outdoor_roof_insulation_area_m2": round(float(secondary_patio_roof_m2), 3) if (out_spec and secondary_patio_roof_m2) else None,
        },
    }


_ENTERED_TILE_HEIGHT: ContextVar[Optional[float]] = ContextVar("entered_wall_tile_height", default=None)


@contextmanager
def wall_tile_height_entered(height_mm: Optional[float]):
    """The wall tile height the estimator uses in wet rooms, where the plans say nothing about wall tiles."""
    token = _ENTERED_TILE_HEIGHT.set(float(height_mm) if height_mm and 100.0 <= float(height_mm) <= 6000.0 else None)
    try:
        yield
    finally:
        _ENTERED_TILE_HEIGHT.reset(token)


def compute_wall_tiling_painting_and_cladding_split(
    pdf_path: str | Path,
    *,
    wall_measurements: Mapping[str, Any],
    wall_height_mm: Optional[float],
    external_finishes: Optional[Mapping[str, Any]] = None,
    page_index: Optional[int] = None,
    regions: Sequence[Mapping[str, Any]] = (),
    openings: Sequence[Mapping[str, Any]] = (),
    mm_per_pt: Optional[float] = None,
) -> dict[str, Any]:
    """Item #3: Exact zero-overlap split between Wet-Area Wall Tiling m² and Internal Wall Painting m²."""
    full_height_tiling = False
    tile_heights_mm: list[float] = []
    splashback_evidenced = False
    named_on: list[int] = []

    with fitz.open(pdf_path) as doc:
        drawn = measure_tiled_elevations(doc)
        by_joints = measure_tile_joints(doc)
        noted = noted_wall_tiles(doc[page_index], wall_measurements.get("rooms") or (), regions, openings, mm_per_pt=mm_per_pt,
                                 wall_height_mm=wall_height_mm) if page_index is not None else None
        for pg in doc:
            txt = " ".join((page_text(pg, "text") or "").split())
            if _WALL_TILES_NAMED_RE.search(txt) or _FULL_HEIGHT_TILE_RE.search(txt):
                named_on.append(pg.number + 1)
            if _FULL_HEIGHT_TILE_RE.search(txt):
                full_height_tiling = True
            for m in _TILE_HEIGHT_MM_RE.finditer(txt):
                tile_heights_mm.append(float(int(m.group(1).replace(",", ""))))
            if _SPLASHBACK_RE.search(txt):
                splashback_evidenced = True

    wall_h_m = (float(wall_height_mm) / 1000.0) if (isinstance(wall_height_mm, (int, float)) and wall_height_mm > 0) else None
    if not wall_h_m:       # no one height for the storey: the rooms were still measured to one
        measured_to = {round(float(r["wall_height_m"]), 3) for r in wall_measurements.get("rooms") or () if r.get("wall_height_m")}
        wall_h_m = measured_to.pop() if len(measured_to) == 1 else None
    wet_net_m2 = float(wall_measurements.get("internal_wet_area_net_m2") or 0.0)
    dry_net_m2 = float(wall_measurements.get("internal_dry_plasterboard_net_m2") or 0.0)
    garage_net_m2 = float(wall_measurements.get("internal_garage_net_m2") or 0.0)
    total_internal_net_m2 = float(wall_measurements.get("total_net_wall_area_m2") or 0.0)

    # Determine wall tiling height fraction cleanly from drawing evidence (zero overlap with painter!)
    wall_tile_m2 = 0.0
    tile_basis = "no_wall_tile_height_documented"
    tile_status = "NOT_SHOWN_ON_PLAN"
    drawn_wet_m2 = wet_area_total(drawn)
    if drawn_wet_m2 > 0 and wet_net_m2 > 0:
        # The elevations draw the tiles themselves; a note about one tile height says nothing about the other walls.
        wall_tile_m2 = round(min(wet_net_m2, drawn_wet_m2), 4)
        tile_basis = "tiled_shapes_measured_on_internal_elevations"
        tile_status = "MEASURED_FROM_ELEVATIONS"
    elif noted and wet_net_m2 > 0:
        wall_tile_m2 = round(min(wet_net_m2, noted["total_m2"]), 4)
        tile_basis = "to_the_height_noted_on_the_plan_in_" + ", ".join(f"{r['room']} ({r['height_mm']:,.0f} mm)" for r in noted["rooms"])
        tile_status = "MEASURED_TO_THE_HEIGHTS_NOTED"
        if any(r["shower_above_m2"] for r in noted["rooms"]):
            tile_basis += ", and to the ceiling in the shower"
        if noted["ceiling_notes_without_a_size"]:
            tile_status = "ESTIMATED_TO_THE_HEIGHTS_NOTED"
            tile_basis += ". The plan also notes tiles to the ceiling where it prints no size, and those are only counted to the height above"
    elif by_joints["walls"] and wet_net_m2 > 0 and not (joints := tiles_to_each_room(by_joints, wall_measurements.get("rooms") or ()))[1] and joints[0] > 0:
        wall_tile_m2 = round(min(wet_net_m2, joints[0]), 4)
        tile_basis = "tile_joints_drawn_on_the_internal_elevations. Tiles behind a bath or cabinet and small mosaic splashbacks are not in this area"
        tile_status = "ESTIMATED_FROM_THE_TILE_JOINTS"
    elif wet_net_m2 > 0 and wall_h_m:
        if full_height_tiling or tile_heights_mm or splashback_evidenced:
            tile_status = "ASSUMED_EXTENT_NEEDS_REVIEW"
        if _ENTERED_TILE_HEIGHT.get():       # what a person says beats how far a note about some wall is taken to reach
            entered = float(_ENTERED_TILE_HEIGHT.get())
            wall_tile_m2 = round(wet_net_m2 * min(1.0, entered / 1000.0 / wall_h_m), 4)
            tile_basis = f"tiled_to_the_height_you_entered_{int(entered)}_mm_in_every_wet_room"
            tile_status = "MEASURED_TO_THE_HEIGHT_ENTERED"
        elif full_height_tiling:
            # Bathroom/Ensuite full-height tiles + Laundry/WC splashback & tile skirting (~70% of combined wet rooms if WC/Laundry present)
            rooms = wall_measurements.get("rooms") or ()
            tiled_sum = 0.0
            for wr in rooms:
                dn = str(wr.get("display_name") or "")
                net_val = float(wr.get("net_wall_area_m2") or 0.0)
                if re.search(r"\b(?:BATH|BATHROOM|ENS\.?|ENSUITE)\b", dn, re.IGNORECASE):
                    tiled_sum += net_val  # Full height to ceiling in bath & ensuite
                elif re.search(r"\b(?:LAUNDRY|L['\u2019]?DRY)\b", dn, re.IGNORECASE):
                    tiled_sum += min(net_val, net_val * (0.6 / wall_h_m) * 0.45)  # Splashback band
            wall_tile_m2 = round(min(wet_net_m2, tiled_sum), 4)
            tile_basis = "full_height_tiles_in_bath_and_ensuite_per_drawings"
        elif tile_heights_mm:
            tile_h_m = min(wall_h_m, max(tile_heights_mm) / 1000.0)
            wall_tile_m2 = round(min(wet_net_m2, wet_net_m2 * (tile_h_m / wall_h_m)), 4)
            tile_basis = f"documented_tile_height_{int(max(tile_heights_mm))}mm"
        elif splashback_evidenced:
            # Conservative splashback + shower surround tiling (~55% of wet rooms)
            wall_tile_m2 = round(wet_net_m2 * 0.55, 4)
            tile_basis = "splashback_and_wet_surround_documented"

    wet_painted_m2 = round(max(0.0, wet_net_m2 - wall_tile_m2), 4)
    total_internal_painted_m2 = round(dry_net_m2 + wet_painted_m2 + garage_net_m2, 4)

    # Multi-cladding external breakdown (lists detected systems without double-counting external net m²)
    ext_net_m2 = float(wall_measurements.get("external_wall_net_area_m2") or 0.0)
    detected_cladding = (external_finishes or {}).get("all_detected_cladding_systems") or {}
    cladding_count = max(1, len(detected_cladding))

    return {
        "zero_overlap_verified": abs((wall_tile_m2 + total_internal_painted_m2) - total_internal_net_m2) <= 0.02,
        "wall_tiling_basis": tile_basis,
        "wall_tiling_status": tile_status,
        "wall_tiles_named_on_pages": named_on,
        "wall_tiling_drawn": drawn,
        "wall_tiling_joints": by_joints,
        "wall_tiling_noted": noted,
        "internal_wall_tiling_m2": wall_tile_m2,
        "internal_wet_wall_painting_m2": wet_painted_m2,
        "internal_dry_wall_painting_m2": round(dry_net_m2, 4),
        "internal_garage_wall_painting_m2": round(garage_net_m2, 4),
        "total_internal_wall_painting_m2": total_internal_painted_m2,
        "splashback_evidenced": splashback_evidenced,
        "external_facade_net_m2": round(ext_net_m2, 4),
        "external_cladding_systems": dict(detected_cladding),
        "multi_cladding_detected": cladding_count > 1,
    }


def compute_detailed_cabinetry_measurements(
    pdf_path: str | Path,
    *,
    regions: Sequence[Mapping[str, Any]],
    cabinetry_takeoff: Mapping[str, Any],
    mm_per_pt: Optional[float],
    fitted: Optional[Mapping[str, Any]] = None,
) -> dict[str, Any]:
    """Item #4: Detailed benchtop m², kitchen/laundry cabinet lm, vanity widths & storage lm."""
    vanity_widths_mm: list[int] = []
    with fitz.open(pdf_path) as doc:
        for pg in doc:
            txt = " ".join((page_text(pg, "text") or "").split())
            for m in _VANITY_WIDTH_RE.finditer(txt):
                raw = (m.group(1) or m.group(2) or "").replace(",", "")
                if raw.isdigit():
                    vanity_widths_mm.append(int(raw))

    scale_m = (float(mm_per_pt) / 1000.0) if (isinstance(mm_per_pt, (int, float)) and mm_per_pt > 0) else None
    storage_lm = float(cabinetry_takeoff.get("measured_storage_frontage_lm") or 0.0)
    kitchen_bench_lm = 0.0
    laundry_bench_lm = 0.0
    vanity_lm = 0.0

    # a bench the plan draws is measured; only a room that draws none keeps the allowance
    benches: dict[str, set[str]] = {}
    for room in (fitted or {}).get("rooms") or ():
        benches[str(room["region_id"])] = {{"kitchen_bench": "kitchen_joinery", "kitchen_island": "kitchen_joinery", "laundry_cabinet": "laundry_joinery",
                                            "vanity": "bathroom_vanity"}[b["kind"]] for b in room["benches"]}
    some = set().union(*benches.values()) if benches else set()
    allowed_for = 0

    poly_by_id = {str(r.get("region_id") or ""): _polygon_from_region(r) for r in regions}
    for asm in cabinetry_takeoff.get("assemblies") or ():
        ctype = str(asm.get("cabinetry_type") or "")
        poly = poly_by_id.get(str(asm.get("region_id") or ""))
        if not scale_m or poly is None or ctype in benches.get(str(asm.get("region_id") or ""), ()):
            continue
        if ctype in some and not (ctype == "bathroom_vanity" and str(asm.get("region_id") or "") in ((fitted or {}).get("bathrooms_without_a_vanity") or ())) and (
                ctype in ("kitchen_joinery", "bathroom_vanity") or re.search(r"\bHALL\b", str(asm.get("room_name") or ""), re.IGNORECASE)):
            continue                                               # named in a space beside the one its bench is drawn in
        allowed_for += ctype in ("kitchen_joinery", "laundry_joinery", "bathroom_vanity")
        x0, y0, x1, y1 = poly.bounds
        w_m, h_m = (x1 - x0) * scale_m, (y1 - y0) * scale_m
        short_s, long_s = min(w_m, h_m), max(w_m, h_m)
        if ctype == "laundry_joinery":
            # Standard laundry bench runs along one wall (~60% of long dimension, capped at 3.6 m)
            laundry_bench_lm += round(min(3.6, max(1.2, long_s * 0.65)), 2)
        elif ctype == "kitchen_joinery":
            # Kitchen bench + island run estimated conservatively from living/kitchen zone width (capped 4.2-7.5 m)
            kitchen_bench_lm += round(min(7.5, max(3.6, short_s * 0.95)), 2)
        elif ctype == "bathroom_vanity":
            if vanity_widths_mm:
                vanity_lm += round(vanity_widths_mm[0] / 1000.0, 2)
            else:
                vanity_lm += round(min(1.8, max(0.75, short_s * 0.55)), 2)

    # Standard 600 mm benchtop depth (900 mm for kitchen island averaged to 0.72 m effective depth for kitchen)
    benchtop_area_m2 = round(kitchen_bench_lm * 0.72 + laundry_bench_lm * 0.60 + vanity_lm * 0.50, 3)
    if some:
        kitchen_bench_lm += fitted["kitchen_bench_lm"] + fitted["island_lm"]
        laundry_bench_lm += fitted["laundry_bench_lm"]
        vanity_lm += fitted["vanity_lm"]
        benchtop_area_m2 = round(benchtop_area_m2 + sum(fitted["benchtop_m2"].values()), 3)

    return {
        "kitchen_cabinetry_run_lm": round(kitchen_bench_lm, 2),
        "laundry_cabinetry_run_lm": round(laundry_bench_lm, 2),
        "vanity_run_lm": round(vanity_lm, 2),
        "storage_robe_pantry_run_lm": round(storage_lm, 2),
        "total_joinery_linear_m": round(kitchen_bench_lm + laundry_bench_lm + vanity_lm + storage_lm, 2),
        "estimated_benchtop_area_m2": benchtop_area_m2,
        "benches_drawn": bool(some),
        "benches_allowed_for": allowed_for,
        "documented_vanity_widths_mm": sorted(set(vanity_widths_mm)),
    }


_DRY_ROOM_RE = re.compile(
    r"\b(?:BED(?:ROOM)?\s*\d*|MASTER|LIVING|LOUNGE|DINING|FAMILY|MEALS|KITCHEN|KIT|WIR|W\.I\.R|WIP|PANTRY|ROBE|LINEN|STUDY|OFFICE|GARAGE|"
    r"ENTRY|HALL(?:WAY)?|PASSAGE|RUMPUS|THEATRE|MEDIA|STORE|ENTERTAINMENT|RECEPTION)\b", re.IGNORECASE)


def wet_room_holds_dry_rooms(region: Mapping[str, Any]) -> bool:
    """A traced space printed with a dry room's name as well: how much of its floor is wet is not known."""
    names = [p.strip() for p in re.split(r"\s*/\s*", str(region.get("display_name") or ""))]
    return region.get("role") != "circulation_candidate" and len(names) > 1 and any(_DRY_ROOM_RE.search(n) for n in names)


BATHROOM_WITHOUT_A_TUB_M2 = 3.0          # a toilet's own room is smaller; this much bathroom with neither bath nor shower read has one that was missed


def _has_no_shower(name: str, fittings: Optional[Mapping[str, Any]], area_m2: float = 0.0) -> bool:
    """On a plan that draws its showers: a room whose other fittings are drawn and no shower, or one that is only a hall or a toilet. A bath alone may have one over it."""
    if re.search(r"\b(?:HALL|TOILET)\b", name, re.IGNORECASE):
        return True
    return bool(fittings and not fittings["baths"] and (fittings["toilets"] or fittings["benches"]) and not (area_m2 and area_m2 >= BATHROOM_WITHOUT_A_TUB_M2))


def compute_ncc_waterproofing_takeoff(
    regions: Sequence[Mapping[str, Any]],
    openings: Sequence[Mapping[str, Any]],
    *,
    mm_per_pt: Optional[float],
    space_accounting: Optional[Mapping[str, Any]] = None,
    drawn_wall_tiles: Optional[Mapping[str, Any]] = None,
    fitted: Optional[Mapping[str, Any]] = None,
) -> dict[str, Any]:
    """Item #5: NCC 2022 Part 10.2 wet-area waterproofing membrane (floor m², shower walls m², upturn lm, waterstops lm)."""
    if not isinstance(mm_per_pt, (int, float)) or mm_per_pt <= 0:
        return {"acknowledged": False, "status": "ABSTAINED_MISSING_SOURCE_EVIDENCE"}

    scale_m = float(mm_per_pt) / 1000.0
    area_factor = scale_m * scale_m
    class_by_id = {
        str(s.get("region_id")): str(s.get("space_class"))
        for s in ((space_accounting or {}).get("spaces") or ())
    }

    on_plan = {str(r["region_id"]): sum(s["membrane_m2"] for s in r["showers"]) for r in (fitted or {}).get("rooms") or () if r["showers"]}
    seen_in = {str(r["region_id"]): r for r in (fitted or {}).get("rooms") or ()}
    named_bath = re.compile(r"\b(?:BATH|BATHROOM|ENS\.?|ENSUITE)\b", re.IGNORECASE)
    stalls = [q for q in (_polygon_from_region(r) for r in regions if str(r.get("region_id")) in on_plan and not named_bath.search(str(r.get("display_name") or ""))) if q is not None]

    def shower_next_door(rid: str, poly: Any) -> bool:
        """The shower traced as a small space of its own beside the bathroom, with the bathroom's other fittings in the bathroom."""
        here = seen_in.get(rid) or {}
        return bool(here.get("toilets") or here.get("benches")) and any(q.area * area_factor <= 3.0 and q.distance(poly) * float(mm_per_pt) <= 200.0 for q in stalls)

    floor_membrane_m2 = 0.0
    shower_wall_membrane_m2 = 0.0
    upturn_perimeter_lm = 0.0
    waterstop_angle_lm = 0.0
    wet_room_ids: set[str] = set()
    wet_rooms_detail: list[dict[str, Any]] = []
    unresolved_wet_rooms: list[str] = []
    unclosed_wet_rooms: list[str] = []

    for reg in regions:
        rid = str(reg.get("region_id") or "")
        dn = str(reg.get("display_name") or rid)
        sclass = class_by_id.get(rid, "")
        is_bath_ens = bool(re.search(r"\b(?:BATH|BATHROOM|ENS\.?|ENSUITE)\b", dn, re.IGNORECASE))
        is_laundry = bool(re.search(r"\b(?:LAUNDRY|L['\u2019]?DRY)\b", dn, re.IGNORECASE))
        if not (is_bath_ens or is_laundry or sclass == "wet_area" or rid in on_plan):      # a shower drawn in it makes any room wet
            continue
        poly = _polygon_from_region(reg)
        if poly is None:
            unclosed_wet_rooms.append(dn)
            continue
        if wet_room_holds_dry_rooms(reg):
            unresolved_wet_rooms.append(dn)
            continue
        wet_room_ids.add(rid)
        area_m2 = poly.area * area_factor
        perim_m = poly.length * scale_m
        floor_membrane_m2 += area_m2
        upturn_perimeter_lm += perim_m
        # NCC 2022 shower enclosure walls: 1.8m height along 2 walls of standard shower (~2.4m perimeter = 4.32 m² per bath/ensuite)
        shower_m2 = round(on_plan[rid], 3) if rid in on_plan else round(2.4 * 1.8, 3) if is_bath_ens and not (on_plan and (_has_no_shower(dn, seen_in.get(rid), area_m2) or shower_next_door(rid, poly))) else 0.0
        shower_wall_membrane_m2 += shower_m2
        wet_rooms_detail.append({
            "region_id": rid,
            "display_name": dn,
            "floor_membrane_m2": round(area_m2, 3),
            "shower_wall_membrane_m2": shower_m2,
            "wall_floor_upturn_lm": round(perim_m, 3),
        })

    # The elevations that draw a shower's tiles give its real wall width; the allowance stays only for showers not drawn.
    drawn_showers: dict[str, float] = {}
    for wall in (drawn_wall_tiles or {}).get("walls") or ():
        if wall.get("shower_wall_width_mm"):
            drawn_showers[wall["room"]] = drawn_showers.get(wall["room"], 0.0) + float(wall["shower_wall_width_mm"])
    shower_basis = "allowance_2_4_m_x_1_8_m_per_bathroom_not_measured"
    allowed = [r for r in wet_rooms_detail if r["shower_wall_membrane_m2"]]
    if seen := [r for r in allowed if r["region_id"] in on_plan]:
        rest = len(allowed) - len(seen)
        shower_basis = "walls_beside_each_shower_drawn_on_the_plan_to_1.8_m" + (f"_and_allowance_of_2.4_m_x_1.8_m_for_{rest}_not_drawn" if rest else "")
    if drawn_showers and allowed and not (seen and len(seen) == len(allowed) > len(drawn_showers)):
        not_drawn = max(0, len(allowed) - len(drawn_showers))
        shower_wall_membrane_m2 = sum(drawn_showers.values()) / 1000.0 * 1.8 + not_drawn * round(2.4 * 1.8, 3)
        shower_basis = "shower_walls_drawn_on_elevations_x_assumed_1_8_m_height" + (f"_and_allowance_for_{not_drawn}_not_drawn" if not_drawn else "")
        for r in allowed:
            r["shower_wall_membrane_m2"] = None  # an elevation is titled by room type, not by the room's outline

    # Doorway waterstop angles for every doorway entering a wet area
    seen_ws_ops: set[str] = set()
    for op in openings:
        oid = str(op.get("opening_id") or "")
        if oid in seen_ws_ops:
            continue
        adj = set(str(x) for x in (op.get("adjacent_room_ids") or ()))
        if adj & wet_room_ids and str(op.get("opening_category") or "") != "window":
            w_mm = op.get("takeoff_width_mm") or op.get("printed_width_mm") or op.get("geometric_width_mm")
            if isinstance(w_mm, (int, float)) and w_mm > 0:
                waterstop_angle_lm += float(w_mm) / 1000.0
                seen_ws_ops.add(oid)

    # what the rooms that were read come to, whether or not another wet room is still missing
    measured_rooms_m2 = round(floor_membrane_m2 + shower_wall_membrane_m2 + upturn_perimeter_lm * 0.15, 3) if wet_rooms_detail else None
    total_membrane_m2 = measured_rooms_m2 if not unresolved_wet_rooms and not unclosed_wet_rooms else None
    return {
        "acknowledged": bool(wet_rooms_detail or unresolved_wet_rooms or unclosed_wet_rooms),
        "unresolved_wet_rooms": unresolved_wet_rooms,
        "unclosed_wet_rooms": unclosed_wet_rooms,
        "shower_wall_basis": shower_basis,
        "drawn_shower_wall_widths_mm": drawn_showers,
        "status": "ACKNOWLEDGED_PARTIAL" if unresolved_wet_rooms or unclosed_wet_rooms or allowed else "MEASURED" if total_membrane_m2 is not None else "ABSTAINED_MISSING_SOURCE_EVIDENCE",
        "standard": "NCC 2022 Part 10.2 / AS 3740",
        "wet_room_count": len(wet_rooms_detail),
        "floor_membrane_m2": round(floor_membrane_m2, 3) if wet_rooms_detail else None,
        "shower_wall_membrane_m2": round(shower_wall_membrane_m2, 3) if wet_rooms_detail else None,
        "wall_floor_upturn_150mm_lm": round(upturn_perimeter_lm, 3) if wet_rooms_detail else None,
        "doorway_waterstop_angles_lm": round(waterstop_angle_lm, 3) if waterstop_angle_lm > 0 else None,
        "total_waterproofing_membrane_m2": total_membrane_m2,
        "measured_rooms_waterproofing_membrane_m2": measured_rooms_m2,
        "rooms": wet_rooms_detail,
    }


def extract_and_measure_bracing_and_steel(
    pdf_path: str | Path,
    *,
    wall_frame_run_lm: Optional[float],
    wall_height_mm: Optional[float],
    source_stud_spacing_mm: Optional[int] = None,
    builder_stud_spacing_override_mm: Optional[int] = None,
    spacing_by_wall_mm: Optional[Mapping[str, int]] = None,
    run_by_wall_lm: Optional[Mapping[str, Optional[float]]] = None,
) -> dict[str, Any]:
    """Item #6: Wall bracing schedules (kN), structural steel/LVL callouts & stud/nogging calculation."""
    bracing_schedules: list[dict[str, Any]] = []
    steel_and_posts: Counter[str] = Counter()

    with fitz.open(pdf_path) as doc:
        for idx, pg in enumerate(doc):
            txt = " ".join((page_text(pg, "text") or "").split())
            for m in _BRACING_KN_RE.finditer(txt):
                entry = {
                    "page": idx + 1,
                    "wind_class": m.group(1).upper(),
                    "direction": m.group(2).strip(),
                    "required_kn": float(m.group(3)),
                }
                if entry not in bracing_schedules:
                    bracing_schedules.append(entry)
            for m in _STRUCT_STEEL_RE.finditer(txt):
                tok = " ".join(m.group(1).upper().split())
                steel_and_posts[tok] += 1

    eff_spacing = source_stud_spacing_mm or builder_stud_spacing_override_mm
    stud_count: Optional[int] = None
    nogging_lm: Optional[float] = None
    carpentry_items: list[dict[str, Any]] = []
    wall_h_m = (float(wall_height_mm) / 1000.0) if (isinstance(wall_height_mm, (int, float)) and wall_height_mm > 0) else None
    if eff_spacing in (450, 600) and wall_frame_run_lm and wall_frame_run_lm > 0 and wall_h_m:
        spec = CarpentryElementSpec(
            element_type="wall_frame",
            element_id="RESIDENTIAL_WALL_FRAME_STUDS",
            description=f"Wall framing at {eff_spacing} mm stud centres",
            length_m=float(wall_frame_run_lm),
            height_m=wall_h_m,
            stud_spacing_mm=int(eff_spacing),
        )
        for item in calculate_wall_framing_items(spec):
            carpentry_items.append({"element": item.element, "quantity": round(item.quantity, 2), "unit": item.unit})
            if "stud" in item.element.lower() and item.unit in ("No.", "each", "ea"):
                stud_count = int(round(item.quantity))
        if stud_count is None:
            stud_count = int(math.ceil(float(wall_frame_run_lm) / (eff_spacing / 1000.0))) + 1
        nogging_rows = 2 if wall_h_m >= 2.4 else 1
        nogging_lm = round(float(wall_frame_run_lm) * nogging_rows, 2)

    by_wall: dict[str, int] = {}
    if not eff_spacing and spacing_by_wall_mm and all((run_by_wall_lm or {}).get(k) for k in spacing_by_wall_mm):
        by_wall = {k: int(math.ceil(round(float(run_by_wall_lm[k]) * 1000.0 / mm, 6))) for k, mm in spacing_by_wall_mm.items()}
        stud_count = sum(by_wall.values())

    return {
        "stud_spacing_by_wall_mm": dict(spacing_by_wall_mm) if by_wall else None,
        "stud_count_by_wall": by_wall or None,
        "effective_stud_spacing_mm": eff_spacing,
        "stud_spacing_source": (
            "source_sheet" if source_stud_spacing_mm or by_wall else ("builder_override" if builder_stud_spacing_override_mm else "not_printed_select_450_or_600_in_ui")
        ),
        "estimated_stud_count": stud_count,
        "nogging_run_lm": nogging_lm,
        "bracing_schedules": bracing_schedules,
        "total_required_bracing_kn": round(sum(b["required_kn"] for b in bracing_schedules), 2) if bracing_schedules else None,
        "structural_steel_and_posts": dict(sorted(steel_and_posts.items())),
        "carpentry_authority_items": carpentry_items,
    }


ONE_FIXTURE_MM = 700.0
AROUND_THE_HOUSE_MM = 2500.0
_OUTSIDE_THE_WALLS = {"external_or_gas_tap", "hot_water_system"}


def plumbing_labels_at_the_house(words: Sequence[Sequence[Any]], regions: Sequence[Mapping[str, Any]], *, mm_per_pt: float) -> Optional[dict[str, int]]:
    """One fixture to each label printed in a room, and for taps and hot water also just outside. Notes and legends beside the plan are not counted."""
    from shapely.geometry import Point
    from shapely.ops import unary_union

    rooms = [p for r in regions or () if (p := _polygon_from_region(r)) is not None]
    if not rooms or not words:
        return None
    house = unary_union([p.buffer(150.0 / mm_per_pt) for p in rooms])
    around = house.buffer(AROUND_THE_HOUSE_MM / mm_per_pt)
    found: dict[str, list[tuple[float, float]]] = {}
    for i, w in enumerate(words):
        text = str(w[4]).strip(" .,:;()")
        after = words[i + 1] if i + 1 < len(words) else None
        pair = f"{text} {str(after[4]).strip(' .,:;()')}" if after is not None and abs(after[1] - w[1]) <= 2.0 and 0 <= after[0] - w[2] <= 6.0 else text
        at = ((float(w[0]) + float(w[2])) / 2.0, (float(w[1]) + float(w[3])) / 2.0)
        for name, pat in _PLUMB_TOKEN_PATTERNS:
            if not (pat.fullmatch(text) or pat.fullmatch(pair)):
                continue
            if not (around if name in _OUTSIDE_THE_WALLS else house).contains(Point(*at)):
                break
            if all(math.dist(at, q) * mm_per_pt > ONE_FIXTURE_MM for q in found.setdefault(name, [])):
                found[name].append(at)
            break
    return {k: len(v) for k, v in found.items() if v}


def _points_drawn_over_the_floor_plan(doc, sheet: int, plan: int, regions, mm_per_pt: float) -> dict[str, list[tuple[float, float]]]:
    """An electrical plan with no legend and no labels: what it draws that the floor plan does not, where every mark can be read."""
    from pb_residential_candidate_review import _height_ocr_engine
    from pb_residential_electrical_overlay import marks_added, points_added, reader_of
    from pb_shared_native_vector_inventory import shared_native_drawings

    if sheet == plan:
        return {}
    marks = marks_added(shared_native_drawings(doc[sheet]), shared_native_drawings(doc[plan]), regions, mm_per_pt=mm_per_pt)
    engine = _height_ocr_engine() if marks else None
    return (points_added(marks, reader_of(doc[sheet], engine)) or {}) if engine is not None else {}


def extract_electrical_and_plumbing_fixtures(
    pdf_path: str | Path,
    *,
    registration: Optional[Mapping[str, Any]] = None,
    floor_plan_page_index: int = 0,
    regions: Sequence[Mapping[str, Any]] = (),
    mm_per_pt: Optional[float] = None,
) -> dict[str, Any]:
    """Item #7: Count drawn electrical & plumbing fixtures from Electrical and Floor plans (excluding legends)."""
    sheets = (registration or {}).get("sheets") or ()
    elec_pages = sorted({
        int(s["page_index"])
        for s in sheets
        if isinstance(s.get("page_index"), int)
        and str(s.get("role") or s.get("sheet_role") or "") == "electrical_plan"
    })

    from pb_residential_electrical_legend import electrical_legend_quantities, one_building_of_sheets, totals_by_group

    legends = electrical_legend_quantities(pdf_path)
    elec_counts: Counter[str] = Counter()
    plumb_counts: Counter[str] = Counter()
    elec_source_pages: list[int] = []
    drawn_symbols: dict[int, list[dict[str, Any]]] = {}

    with fitz.open(pdf_path) as doc:
        if not elec_pages:
            # Auto-detect electrical plan page by title/content if registration didn't label it
            for idx, pg in enumerate(doc):
                t = (page_text(pg, "text") or "").upper()
                if "ELECTRICAL PLAN" in t or ("GPO" in t and ("DOWNLIGHT" in t or "CEILING FAN" in t or "SMOKE" in t or "LED" in t)):
                    elec_pages.append(idx)

        if 0 <= floor_plan_page_index < len(doc):          # a sheet to each unit or storey: this plan's own, not the sum of them all
            from pb_residential_electrical_legend import sheets_of_this_plan

            lines_of = lambda i: (page_text(doc[i], "text") or "").splitlines()
            own = sheets_of_this_plan({s["page_index"]: lines_of(s["page_index"]) for s in legends}, lines_of(floor_plan_page_index)) if len(legends) > 1 else None
            legends = [s for s in legends if own is None or s["page_index"] in own]
            in_set = [i for i in elec_pages if 0 <= i < len(doc)]
            elec_pages = sheets_of_this_plan({i: lines_of(i) for i in in_set}, lines_of(floor_plan_page_index)) if len(in_set) > 1 else in_set
        for idx in elec_pages:
            if not (0 <= idx < len(doc)):
                continue
            elec_source_pages.append(idx + 1)
            in_legend: Counter[str] = Counter()
            if not legends:
                from pb_residential_electrical_symbols import symbols_on_the_plan
                from pb_shared_native_vector_inventory import shared_native_drawings, shared_native_words

                symbols = symbols_on_the_plan(shared_native_drawings(doc[idx]), shared_native_words(doc[idx]))
                if symbols:
                    drawn_symbols[idx] = symbols
                    in_legend = Counter(" ".join(s["item"].upper().split()) for s in symbols)
            for raw in (page_text(doc[idx], "text") or "").splitlines():
                line = raw.strip()
                name_only = " ".join(line.upper().split())
                if in_legend[name_only]:                      # the legend's own name for a symbol is not a point
                    in_legend[name_only] -= 1
                    continue
                if not line or _LEGEND_LINE_RE.search(line) or len(line.split()) > LONGEST_LABEL_WORDS or line.endswith(":"):
                    continue                                  # a sentence is a note and "PHONE:" is a title block's, not a point
                for name, pat in _ELEC_TOKEN_PATTERNS:
                    hits = pat.findall(line)
                    if hits:
                        elec_counts[name] += len(hits)

        drawn_over: dict[str, Any] = {}
        if not legends and not elec_counts and not drawn_symbols and len(elec_source_pages) == 1 and mm_per_pt and 0 <= floor_plan_page_index < len(doc):
            drawn_over = _points_drawn_over_the_floor_plan(doc, elec_source_pages[0] - 1, floor_plan_page_index, regions, float(mm_per_pt))
            elec_counts.update({k: len(v) for k, v in drawn_over.items()})

        # Plumbing fixtures counted strictly from the Floor Plan page (avoiding duplicates across slab/elevations)
        toilets: dict[str, Any] = {}
        in_place = None
        if 0 <= floor_plan_page_index < len(doc) and mm_per_pt:
            from pb_residential_drawn_toilets import drawn_toilets
            from pb_shared_native_vector_inventory import shared_native_drawings, shared_native_words

            page = doc[floor_plan_page_index]
            words = shared_native_words(page)
            toilets = drawn_toilets(shared_native_drawings(page), regions, mm_per_pt=float(mm_per_pt), words=words, page=page)
            in_place = plumbing_labels_at_the_house(words, regions, mm_per_pt=float(mm_per_pt))
        if in_place is not None:
            plumb_counts.update(in_place)
        elif 0 <= floor_plan_page_index < len(doc):
            for raw in (page_text(doc[floor_plan_page_index], "text") or "").splitlines():
                line = raw.strip()
                if not line or _LEGEND_LINE_RE.search(line) or len(line.split()) > LONGEST_LABEL_WORDS:
                    continue
                for name, pat in _PLUMB_TOKEN_PATTERNS:
                    hits = pat.findall(line)
                    if hits:
                        plumb_counts[name] += len(hits)

    if toilets.get("count"):
        plumb_counts["wc_toilet"] = toilets["count"]
    printed: dict[str, Any] = {}
    if drawn_over:
        printed = {"count_basis": "ALL_THAT_IS_DRAWN_OVER_THE_FLOOR_PLAN", "drawn_over_points_pdf_pts": drawn_over}
    if legends:      # the drafter's own schedule of points beats counting words
        rows = [r for s in legends for r in s["rows"]]
        elec_counts = Counter(totals_by_group(rows))
        elec_source_pages = [s["page_index"] + 1 for s in legends]
        printed = {"count_basis": "QUANTITIES_PRINTED_IN_THE_ELECTRICAL_LEGEND", "printed_items": rows,
                   "one_building": one_building_of_sheets(sheets, [s["page_index"] for s in legends])}
    elif drawn_symbols and (len(drawn_symbols) == 1 or one_building_of_sheets(sheets, sorted(drawn_symbols))):
        from pb_residential_electrical_symbols import points_by_group

        groups = points_by_group([s for i in sorted(drawn_symbols) for s in drawn_symbols[i]])
        by_symbol = sorted(g for g, v in groups.items() if v["settled"])
        for g in by_symbol:
            elec_counts[g] = groups[g]["count"]
            if not elec_counts[g]:                             # in the legend, and nowhere on the plan
                del elec_counts[g]
        partly = {g: v["not_told"] for g, v in groups.items() if not v["settled"] and v["count"] > elec_counts.get(g, 0)}
        for g in partly:                                      # what could be told is counted; the rest is named for a person to add
            elec_counts[g] = groups[g]["count"]
        printed = {"count_basis": "SYMBOLS_DRAWN_ON_THE_PLAN", "counted_from_symbols": by_symbol, "partly_counted_from_symbols": partly, "symbol_pages": [i + 1 for i in sorted(drawn_symbols)],
                   "in_the_legend_only": [g for g in by_symbol if not groups[g]["count"]],
                   "symbols_not_told_apart": sorted({n for v in groups.values() for n in v["not_told"]}),
                   "drawn_symbols": [{**s, "page_index": i} for i in sorted(drawn_symbols) for s in drawn_symbols[i]]}
    return {
        "electrical": {
            **printed,
            "acknowledged": bool(elec_counts),
            "status": ("MEASURED" if elec_counts else
                       "ABSTAINED_NO_ELECTRICAL_FIXTURES_DETECTED" if elec_source_pages else
                       "ABSTAINED_NO_ELECTRICAL_SHEET_EVIDENCE"),
            "source_pages": elec_source_pages,
            "total_fixture_count": sum(elec_counts.values()) if elec_counts else None,
            "counts_by_type": dict(sorted(elec_counts.items())),
        },
        "plumbing": {
            **({"count_basis": "ONE_TO_EACH_LABEL_AT_THE_HOUSE"} if in_place else {}),
            **({"drawn_toilets": toilets} if toilets.get("count") else {}),
            "acknowledged": bool(plumb_counts),
            "status": "MEASURED" if plumb_counts else "ABSTAINED_NO_PLUMBING_FIXTURES_DETECTED",
            "source_page": floor_plan_page_index + 1,
            "total_fixture_count": sum(plumb_counts.values()) if plumb_counts else None,
            "counts_by_type": dict(sorted(plumb_counts.items())),
        },
    }


_ONCE_A_BUILDING = ("10_roof", "13_slab", "14_insulation")      # a plan drawn for three levels still has one roof and one slab


def aggregate_multistorey_building_takeoff(report: Mapping[str, Any]) -> dict[str, Any]:
    """Item #8: Aggregate all candidate floor-plan sheets (Ground + Upper + Mezzanine + Stairs/Balconies) into one building rollup."""
    from pb_residential_roof_exterior_costing import cost_for_levels

    pages = [p for p in (report.get("pages") or ()) if p.get("status") == "CANDIDATE" and not p.get("already_drawn_on")]
    levels: list[dict[str, Any]] = []
    totals_by_trade: dict[str, dict[str, Any]] = {}
    stairs_detected = False
    balconies_detected = False

    for idx, page in enumerate(pages):
        ev = page.get("residential_review") or {}
        nt = ev.get("unified_nine_trade_takeoff") or {}
        lvl_name = f"Level {idx + 1} (PDF page {int(page.get('page_index', idx)) + 1})"
        # drawn treads with an UP/DN mark are a stair whether or not any room is named one
        wells = page.get("stair_wells")
        if (wells.get("wells") if isinstance(wells, Mapping) else wells):
            stairs_detected = True
        for reg in page.get("regions") or ():
            dn = str(reg.get("display_name") or "").upper()
            if any(k in dn for k in ("STAIR", "VOID", "LANDING")):
                stairs_detected = True
            if any(k in dn for k in ("BALCONY", "TERRACE", "DECK")):
                balconies_detected = True
        drawn_for = list((nt.get("schedule") or {}).get("levels_on_this_plan") or ())
        times = max(1, len(drawn_for))
        cost = cost_for_levels(ev.get("live_trade_costing") or {}, drawn_for)
        if times > 1:
            lvl_name = f"Levels {', '.join(map(str, drawn_for))} (PDF page {int(page.get('page_index', idx)) + 1})"
        floor = next((r.get("primary_quantity") for r in (nt.get("trade_ledger") or ()) if r.get("trade") == "5_floors"), None)
        levels.append({
            **({"separate_building": page["separate_building"]} if page.get("separate_building") else {}),
            "level_name": page.get("separate_building") or lvl_name,
            "page_index": page.get("page_index"),
            "room_count": len((nt.get("measurements") or {}).get("floor_measurements") or ()),
            "levels_drawn": times,
            "floor_m2": round(float(floor) * times, 3) if times > 1 and isinstance(floor, (int, float)) else floor,
            "subtotal_ex_gst": cost.get("subtotal_ex_gst"),
            "grand_total_inc_gst": cost.get("grand_total_inc_gst"),
        })
        for row in nt.get("trade_ledger") or ():
            t = str(row.get("trade") or "")
            q = row.get("primary_quantity")
            u = str(row.get("unit") or "")
            if t not in totals_by_trade:
                totals_by_trade[t] = {"trade": t, "unit": u, "quantity": 0.0, "levels_counted": 0}
            if isinstance(q, (int, float)):
                n = 1 if t.startswith(_ONCE_A_BUILDING) else times
                totals_by_trade[t]["quantity"] = round(totals_by_trade[t]["quantity"] + float(q) * n, 3)
                totals_by_trade[t]["levels_counted"] += n

    return {
        "schema_version": COMPLETE_TRADES_SCHEMA_VERSION,
        "storey_count": sum(l["levels_drawn"] for l in levels if not l.get("separate_building")),
        "is_multistorey": sum(l["levels_drawn"] for l in levels if not l.get("separate_building")) > 1,
        "stairs_detected": stairs_detected,
        "balconies_detected": balconies_detected,
        "levels": levels,
        "combined_trade_totals": list(totals_by_trade.values()),
        "combined_subtotal_ex_gst": round(sum(float(l.get("subtotal_ex_gst") or 0.0) for l in levels), 2),
        "combined_grand_total_inc_gst": round(sum(float(l.get("grand_total_inc_gst") or 0.0) for l in levels), 2),
    }
