"""Wall-local finish region allocation over the existing net-wall Boolean union.

This is a geometry consumer, not a source authority. All regions and the gross
and net wall polygons must come from authenticated producers in one metric
frame. Never multiply a finish height by the entire wall length unless that
extent is independently supplied. Do not re-subtract individual openings.
"""
from dataclasses import dataclass
import math

from shapely.geometry import Polygon, MultiPolygon
from shapely.ops import unary_union

_AREA_EPS = 1e-9


@dataclass(frozen=True)
class WallFinishRegion:
    region_id: str
    finish_code: str
    semantic_finish: str
    geometry: object


@dataclass(frozen=True)
class WallFinishAllocation:
    region_id: str
    finish_code: str
    semantic_finish: str
    gross_area_m2: float
    opening_deduction_m2: float
    net_area_m2: float
    net_geometry_wkb_hex: str


def _valid_polygon(shape):
    return (isinstance(shape, (Polygon, MultiPolygon)) and shape.is_valid
            and not shape.is_empty and math.isfinite(shape.area)
            and shape.area > 0 and all(math.isfinite(v) for v in shape.bounds))


def _same_area(a, b):
    return math.isclose(a, b, rel_tol=0, abs_tol=_AREA_EPS)


def allocate_wall_finish_regions(*, gross, net, regions):
    """Allocate an exact, complete gross face partition to the net wall.

    Regions may have different heights, nonrectangular extents or holes.
    The union of source regions must equal the gross wall; every material
    therefore receives only its own part of the canonical opening void union.
    Returns zero-area allocations for fully removed regions for audit; a
    customer issuer must not price those rows.
    """
    if (not _valid_polygon(gross) or not _valid_polygon(net)
            or net.difference(gross).area > _AREA_EPS):
        raise ValueError("invalid gross/net wall geometry")
    regions = tuple(regions)
    if not regions:
        raise ValueError("finish region inventory empty")
    ids = set()
    for i, region in enumerate(regions):
        if (type(region) is not WallFinishRegion
                or any(type(v) is not str or not v or v != v.strip()
                       for v in (region.region_id, region.finish_code, region.semantic_finish))
                or region.region_id in ids or not _valid_polygon(region.geometry)
                or region.geometry.difference(gross).area > _AREA_EPS):
            raise ValueError("invalid or competing wall finish region")
        ids.add(region.region_id)
        if any(region.geometry.intersection(r.geometry).area > _AREA_EPS
               for r in regions[:i]):
            raise ValueError("overlapping wall finish regions")
    coverage = unary_union([r.geometry for r in regions])
    if coverage.symmetric_difference(gross).area > _AREA_EPS:
        raise ValueError("incomplete gross wall finish coverage")
    out = []
    for r in sorted(regions, key=lambda r: r.region_id):
        part = r.geometry.intersection(net)
        area = part.area
        deduction = r.geometry.difference(net).area
        if not _same_area(area + deduction, r.geometry.area):
            raise ValueError("wall finish opening deduction disagreement")
        out.append(WallFinishAllocation(r.region_id, r.finish_code,
            r.semantic_finish, r.geometry.area, deduction, area,
            part.wkb_hex))
    if (not _same_area(math.fsum(r.gross_area_m2 for r in out), gross.area)
            or not _same_area(math.fsum(r.net_area_m2 for r in out), net.area)
            or not _same_area(math.fsum(r.opening_deduction_m2 for r in out),
                              gross.difference(net).area)):
        raise ValueError("wall finish partition does not conserve host area")
    return tuple(out)
