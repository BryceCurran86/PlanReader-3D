"""Wall-local finish region allocation over the existing net-wall Boolean union.

This is a geometry consumer, not a source authority. All regions and the gross
and net wall polygons must come from authenticated producers in one metric
frame. Never multiply a finish height by the entire wall length unless that
extent is independently supplied. Do not re-subtract individual openings.
"""
from dataclasses import dataclass, asdict
import math

from shapely import wkb
from shapely.geometry import Polygon, MultiPolygon, box
from shapely.affinity import affine_transform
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
            and not shape.is_empty and not shape.has_z and math.isfinite(shape.area)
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


def _elevation_allocations(*, gross, net, host, source_regions, metres_per_point, orientation=None):
    """Map elevation-local source extents; never silently choose an orientation."""
    if (type(metres_per_point) not in (int,float) or not math.isfinite(metres_per_point)
            or metres_per_point<=0 or not _valid_polygon(host) or not _valid_polygon(gross)
            or not _valid_polygon(net)):
        raise ValueError("invalid elevation metric or host")
    x0,y0,x1,y1=host.bounds
    gx0,gy0,gx1,gy1=gross.bounds
    if (not host.equals(box(*host.bounds)) or not gross.equals(box(*gross.bounds))
            or not math.isclose((x1-x0)*metres_per_point,gx1-gx0,rel_tol=0,abs_tol=1e-9)
            or not math.isclose((y1-y0)*metres_per_point,gy1-gy0,rel_tol=0,abs_tol=1e-9)):
        raise ValueError("independent elevation metric does not equal gross wall")
    s=metres_per_point
    frames=((s,0,0,-s,gx0-s*x0,gy1+s*y0),
            (-s,0,0,-s,gx1+s*x0,gy1+s*y0))
    if orientation not in (None, 'left', 'right'):
        raise ValueError('unresolved wall orientation')
    if orientation is not None:
        frames = (frames[0 if orientation == 'left' else 1],)*2
    source_regions = tuple(source_regions)
    rows=[]
    for frame in frames:
        regions=tuple(WallFinishRegion(r.region_id,r.finish_code,r.semantic_finish,
                                       affine_transform(r.geometry,frame)) for r in source_regions)
        rows.append(allocate_wall_finish_regions(gross=gross,net=net,regions=regions))
    if any(not math.isclose(a.net_area_m2,b.net_area_m2,rel_tol=0,abs_tol=1e-9)
           for a,b in zip(*rows)):
        raise ValueError("wall face horizontal orientation affects opening allocation")
    return tuple(rows)


def allocate_elevation_finish_regions(**kwargs):
    """Legacy quantity review: invariant area is not proof of placement."""
    left, _ = _elevation_allocations(**kwargs)
    return tuple({k:v for k,v in asdict(r).items() if k!="net_geometry_wkb_hex"}
                 for r in left)


def review_elevation_finish_region_geometry(**kwargs):
    """Return coordinates only if both source-supported orientations agree.

    A uniquely scaled gross outline resolves the origin and floor datum.
    Equal area under reflection is insufficient for placing a finish in VR;
    each region's *geometry* must be invariant as well. No guessed orientation.
    """
    left, right = _elevation_allocations(**kwargs)
    invariant = all(
        wkb.loads(a.net_geometry_wkb_hex, hex=True).equals(
            wkb.loads(b.net_geometry_wkb_hex, hex=True))
        for a,b in zip(left,right)
    )
    rows = tuple({k:v for k,v in asdict(r).items() if k!="net_geometry_wkb_hex"}
                 for r in left)
    return {
        "coordinate_status": ("opening_frame_registered" if kwargs.get("orientation") is not None
                              else "reflection_invariant" if invariant
                              else "horizontal_orientation_unresolved"),
        "sections": rows,
        "region_geometry": (tuple((r.region_id,r.net_geometry_wkb_hex)
                                  for r in left) if invariant else ()),
    }

