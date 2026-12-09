"""Metric allocation within a separately authenticated physical parent.

Pure geometry validator: callers must authenticate source receipts independently.
This module does not issue FIRM quantities or convert shadow records to authority.
"""
from __future__ import annotations

from dataclasses import dataclass
import math

from shapely.geometry import Polygon


@dataclass(frozen=True)
class SectionMetric:
    section_id: str
    boundary_receipt_ids: tuple[str, ...]
    polygon_pdf_pts: tuple[tuple[float, float], ...]


def _ring(points, holes=()):
    cleaned_rings = []
    for ring in (points, *holes):
        seq = tuple(ring)
        if (
            len(seq) >= 4
            and len(seq[0]) == 2
            and len(seq[-1]) == 2
            and seq[0] == seq[-1]
        ):
            seq = seq[:-1]
        if len(seq) < 3 or any(
            len(p) != 2 or any(type(x) not in (int, float) or not math.isfinite(x)
                               for x in p) for p in seq
        ):
            raise ValueError("invalid section coordinates")
        if len({(float(p[0]), float(p[1])) for p in seq}) < 3:
            raise ValueError("degenerate section coordinates")
        cleaned_rings.append(seq)
    polygon = Polygon(cleaned_rings[0], cleaned_rings[1:])
    if (
        not polygon.is_valid
        or not polygon.exterior.is_simple
        or not math.isfinite(polygon.area)
        or polygon.area <= 0
    ):
        raise ValueError("invalid section polygon")
    return polygon


def allocate_authenticated_section_metrics(*, parent_ring, parent_area_m2,
                                           sections, interior_holes=(),
                                           allow_shared_divider_receipts: bool = False):
    """Allocate area by constant area scale on one verified source metric plane.

    The caller must establish that the parent area and native polygon describe
    the same physical extent and metric plane before calling. Do not infer
    scale from an unrelated figured rectangle. Reject overlaps, reused
    boundary receipts (unless ``allow_shared_divider_receipts=True``, in which
    case a physical divider receipt may be shared by at most two boundary-touching
    sections), duplicate IDs and out-of-parent geometry. Return the
    unallocated remainder separately; never silently assign it to a finish.
    """
    if (type(parent_area_m2) not in (int, float)
            or not math.isfinite(parent_area_m2) or parent_area_m2 <= 0):
        raise ValueError("invalid parent metric area")
    if type(allow_shared_divider_receipts) is not bool:
        raise ValueError("allow_shared_divider_receipts must be bool")
    parent = _ring(parent_ring, interior_holes)
    overlap_eps = 1e-9 * parent.area
    selected = []
    ids = set()
    receipt_owners: dict[str, list[Polygon]] = {}
    for section in sections:
        if type(section) is not SectionMetric:
            raise ValueError("invalid section record")
        key = section.section_id
        refs = section.boundary_receipt_ids
        if (type(key) is not str or not key or key.strip() != key or key in ids
                or type(refs) is not tuple or not refs
                or any(type(ref) is not str or not ref or ref.strip() != ref for ref in refs)
                or len(set(refs)) != len(refs)):
            raise ValueError("duplicate or invalid section ownership")
        polygon = _ring(section.polygon_pdf_pts)
        for ref in refs:
            prior = receipt_owners.get(ref)
            if prior:
                if not allow_shared_divider_receipts or len(prior) >= 2:
                    raise ValueError("duplicate or invalid section ownership")
                if polygon.boundary.intersection(prior[0].boundary).length <= 1e-9:
                    raise ValueError("shared divider receipt requires shared section boundary")
        if not parent.covers(polygon):
            raise ValueError("section outside parent or covers exclusion")
        if any(polygon.intersection(other).area > overlap_eps for _, other in selected):
            raise ValueError("overlapping sections")
        selected.append((key, polygon))
        ids.add(key)
        for ref in refs:
            receipt_owners.setdefault(ref, []).append(polygon)
    areas = tuple(sorted((key, polygon.area / parent.area * parent_area_m2)
                         for key, polygon in selected))
    if any(not math.isfinite(value) or value <= 0 for _, value in areas):
        raise ValueError("invalid derived section metric")
    remaining = parent_area_m2 - math.fsum(value for _, value in areas)
    if remaining < -1e-9 * parent_area_m2:
        raise ValueError("section allocation exceeds parent")
    return areas, max(0.0, remaining)
