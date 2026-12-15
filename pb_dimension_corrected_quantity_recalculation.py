"""Metric recalculation for corrected geometry, without commercial promotion.

The geometric quantities here are not finish areas or signed takeoff rows.
Independent ceiling planes, finished-face rules, wall heights and vertical
opening placements remain required inputs to their respective calculations.
"""
from math import isfinite, sqrt
from shapely.geometry import Polygon, box
from shapely.ops import unary_union


def room_metrics(shell_mm, holes_mm=()):
    p=Polygon(shell_mm,holes_mm)
    if not p.is_valid or not isfinite(p.area) or p.area<=0:
        raise ValueError("invalid_room")
    return {"plan_area_m2":p.area/1e6,"boundary_length_m":p.length/1000}


def ceiling_plane_area(shell_mm, holes_mm, *, rise_per_run_x, rise_per_run_y):
    """One independently owned ceiling plane, not a room-derived ceiling."""
    if not all(isfinite(v) for v in (rise_per_run_x,rise_per_run_y)):
        raise ValueError("invalid_slope")
    return room_metrics(shell_mm,holes_mm)["plan_area_m2"]*sqrt(
        1+rise_per_run_x**2+rise_per_run_y**2)


def wall_face_metrics(*, length_m, height_m, openings):
    """Rectangular wall elevation and complete local rectangular void inventory.

    Opening tuples are authenticated (u0,u1,z0,z1) in metres in the same
    corrected wall-local frame. Union deductions avoid double counting.
    """
    if not all(isfinite(v) and v>0 for v in (length_m,height_m)):
        raise ValueError("invalid_wall_dimensions")
    voids=[]
    for u0,u1,z0,z1 in openings:
        if (not all(isfinite(v) for v in (u0,u1,z0,z1))
                or not 0<=u0<u1<=length_m or not 0<=z0<z1<=height_m):
            raise ValueError("opening_outside_wall")
        voids.append(box(u0,z0,u1,z1))
    gross=length_m*height_m
    deduction=unary_union(voids).area if voids else 0.0
    return {"gross_m2":gross,"opening_deduction_m2":deduction,
            "net_m2":gross-deduction}


def material_cost(quantity, *, coverage_per_unit, coats, waste_fraction, unit_rate):
    """Unrounded material consumption and cost for independently specified rates."""
    if (not all(isfinite(v) for v in (quantity,coverage_per_unit,coats,waste_fraction,unit_rate))
            or quantity<0 or coverage_per_unit<=0 or coats<=0 or waste_fraction<0 or unit_rate<0):
        raise ValueError("invalid_material_specification")
    units=quantity*coats*(1+waste_fraction)/coverage_per_unit
    return {"material_units":units,"material_cost":units*unit_rate}


def recalculate_receipt_rooms(receipt):
    """Project corrected plan geometry; do not infer finish or ceiling identity."""
    from pb_dimension_corrected_geometry_authority import CorrectedGeometryReceipt
    if type(receipt) is not CorrectedGeometryReceipt:
        raise TypeError("correction receipt required")
    return tuple((rid,room_metrics(shell,holes)) for rid,shell,holes in receipt.room_polygons_mm)
