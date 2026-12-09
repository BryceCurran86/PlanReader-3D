"""VR directional indirect lighting / GI irradiance, room reflection probes,
PBR material detail calibration, furniture/asset instancing & triangle budget
optimization, and distance-based LOD selection.

Implements AG56-AG60 with zero project-specific rules.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Any, Dict, List, Optional, Sequence, Tuple


Point3D = Tuple[float, float, float]


# ---------------------------------------------------------------------------
# AG56: Directional indirect lighting / GI irradiance solver
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class DirectionalGIResult:
    direct_lux: float
    indirect_bounce_lux: float
    total_illuminance_lux: float
    ambient_fill_ratio: float
    bounce_count: int


def compute_directional_gi_irradiance(
    *,
    sun_elevation_deg: float,
    sun_intensity_lux: float = 65000.0,
    sky_fill_lux: float = 8000.0,
    window_aperture_area_m2: float = 3.0,
    room_floor_area_m2: float = 16.0,
    surface_albedo: float = 0.65,
    partition_occlusion: float = 0.15,
    bounce_count: int = 3,
) -> DirectionalGIResult:
    """Compute directional sun/sky aperture daylighting and multi-bounce GI fill."""
    elev_rad = math.radians(max(0.0, min(90.0, float(sun_elevation_deg))))
    sin_elev = math.sin(elev_rad)
    albedo = max(0.05, min(0.92, float(surface_albedo)))
    occl = max(0.0, min(0.95, float(partition_occlusion)))
    aperture_ratio = max(0.0, min(1.0, float(window_aperture_area_m2) / max(1.0, float(room_floor_area_m2))))

    direct = (sun_intensity_lux * sin_elev * 0.25 + sky_fill_lux * 0.5) * aperture_ratio * (1.0 - occl)
    bounces = max(1, min(6, int(bounce_count)))
    # Geometric series multi-bounce radiosity approximation
    indirect = 0.0
    energy = direct * albedo
    for _ in range(bounces):
        indirect += energy
        energy *= albedo * 0.85

    total = direct + indirect
    fill_ratio = indirect / total if total > 1e-6 else 0.0
    return DirectionalGIResult(
        direct_lux=round(direct, 2),
        indirect_bounce_lux=round(indirect, 2),
        total_illuminance_lux=round(total, 2),
        ambient_fill_ratio=round(fill_ratio, 4),
        bounce_count=bounces,
    )


# ---------------------------------------------------------------------------
# AG57: Room reflection probes placement
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class RoomReflectionProbe:
    room_id: str
    position_xyz: Point3D
    box_min_xyz: Point3D
    box_max_xyz: Point3D
    blend_distance_m: float
    cubemap_resolution: int


def place_room_reflection_probes(
    rooms: Sequence[Dict[str, Any]],
    *,
    default_ceiling_height_m: float = 2.4,
    cubemap_resolution: int = 256,
) -> Tuple[RoomReflectionProbe, ...]:
    """Place parallax-corrected reflection probes at the interior centroid of each room."""
    probes: List[RoomReflectionProbe] = []
    for room in rooms:
        rid = str(room.get("id", "room"))
        poly = [(float(p[0]), float(p[1])) for p in room.get("polygon", ())]
        if len(poly) < 3:
            continue
        xs = [p[0] for p in poly]
        ys = [p[1] for p in poly]
        min_x, max_x = min(xs), max(xs)
        min_y, max_y = min(ys), max(ys)
        cx = sum(xs) / len(xs)
        cy = sum(ys) / len(ys)
        floor_z = float(room.get("floor_z_m", 0.0))
        ceil_h = max(2.0, float(room.get("ceiling_height_m", default_ceiling_height_m)))
        cz = floor_z + ceil_h * 0.55  # Eye-level / mid-upper interior reflection height
        span = min(max_x - min_x, max_y - min_y)
        blend = max(0.15, min(0.50, span * 0.12))
        probes.append(
            RoomReflectionProbe(
                room_id=rid,
                position_xyz=(round(cx, 4), round(cy, 4), round(cz, 4)),
                box_min_xyz=(round(min_x, 4), round(min_y, 4), round(floor_z, 4)),
                box_max_xyz=(round(max_x, 4), round(max_y, 4), round(floor_z + ceil_h, 4)),
                blend_distance_m=round(blend, 4),
                cubemap_resolution=int(cubemap_resolution),
            )
        )
    return tuple(probes)


# ---------------------------------------------------------------------------
# AG58: PBR material detail calibration
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class PBRMaterialProfile:
    material_class: str
    roughness: float
    metalness: float
    normal_scale: float
    uv_tile_size_m: Tuple[float, float]
    specular_ior: float


_PBR_PRESETS: Dict[str, Tuple[float, float, float, Tuple[float, float], float]] = {
    "plasterboard": (0.86, 0.0, 0.25, (1.2, 1.2), 1.48),
    "timber": (0.48, 0.0, 0.45, (1.8, 0.9), 1.50),
    "ceramic_tile": (0.28, 0.0, 0.55, (0.6, 0.6), 1.52),
    "concrete": (0.78, 0.0, 0.60, (2.0, 2.0), 1.50),
    "carpet": (0.94, 0.0, 0.70, (0.8, 0.8), 1.45),
    "brushed_metal": (0.32, 0.92, 0.20, (0.5, 0.5), 1.50),
    "glass": (0.04, 0.0, 0.0, (1.0, 1.0), 1.52),
    "brick": (0.84, 0.0, 0.85, (1.2, 0.6), 1.50),
}


def calibrate_pbr_material_profile(material_class: str) -> PBRMaterialProfile:
    """Return physically calibrated PBR parameters and metric UV tile size."""
    key = str(material_class).strip().lower().replace(" ", "_")
    rough, metal, normal, uv, ior = _PBR_PRESETS.get(key, (0.75, 0.0, 0.35, (1.0, 1.0), 1.50))
    return PBRMaterialProfile(
        material_class=key or "generic",
        roughness=rough,
        metalness=metal,
        normal_scale=normal,
        uv_tile_size_m=uv,
        specular_ior=ior,
    )


# ---------------------------------------------------------------------------
# AG59: Furniture / asset instancing & triangle-budget optimization
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class InstancedAssetBatch:
    asset_key: str
    instance_ids: Tuple[str, ...]
    triangles_per_instance: int
    total_triangles: int
    draw_calls: int


@dataclass(frozen=True)
class AssetOptimizationReport:
    batches: Tuple[InstancedAssetBatch, ...]
    original_draw_calls: int
    optimized_draw_calls: int
    total_triangles: int
    triangle_budget: int
    within_budget: bool
    decimated_asset_keys: Tuple[str, ...]


def optimize_furniture_asset_batches(
    assets: Sequence[Dict[str, Any]],
    *,
    triangle_budget: int = 150000,
) -> AssetOptimizationReport:
    """Group identical assets into instanced draw calls and enforce triangle budgets."""
    grouped: Dict[str, List[Dict[str, Any]]] = {}
    for asset in assets:
        key = str(asset.get("asset_key", asset.get("mesh_id", "generic")))
        grouped.setdefault(key, []).append(asset)

    batches: List[InstancedAssetBatch] = []
    total_tris = 0
    for key, items in sorted(grouped.items()):
        tri_per = max(12, int(items[0].get("triangles", 500)))
        ids = tuple(str(x.get("id", f"{key}_{i}")) for i, x in enumerate(items))
        batch_tris = tri_per * len(ids)
        total_tris += batch_tris
        batches.append(
            InstancedAssetBatch(
                asset_key=key,
                instance_ids=ids,
                triangles_per_instance=tri_per,
                total_triangles=batch_tris,
                draw_calls=1,
            )
        )

    decimated: List[str] = []
    if total_tris > triangle_budget and total_tris > 0:
        scale = triangle_budget / float(total_tris)
        adjusted: List[InstancedAssetBatch] = []
        new_total = 0
        for b in batches:
            new_per = max(12, int(math.floor(b.triangles_per_instance * scale)))
            if new_per < b.triangles_per_instance:
                decimated.append(b.asset_key)
            bt = new_per * len(b.instance_ids)
            new_total += bt
            adjusted.append(
                InstancedAssetBatch(
                    asset_key=b.asset_key,
                    instance_ids=b.instance_ids,
                    triangles_per_instance=new_per,
                    total_triangles=bt,
                    draw_calls=1,
                )
            )
        batches = adjusted
        total_tris = new_total

    return AssetOptimizationReport(
        batches=tuple(batches),
        original_draw_calls=len(assets),
        optimized_draw_calls=len(batches),
        total_triangles=total_tris,
        triangle_budget=int(triangle_budget),
        within_budget=(total_tris <= triangle_budget),
        decimated_asset_keys=tuple(decimated),
    )


# ---------------------------------------------------------------------------
# AG60: Distance-based LOD selector for VR frame budgets
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class LODSelection:
    lod_tier: str  # LOD0 | LOD1 | LOD2 | LOD3 | CULLED
    triangle_ratio: float
    cast_shadows: bool
    cull: bool


def select_distance_lod_tier(
    camera_distance_m: float,
    *,
    object_radius_m: float = 0.75,
    cull_distance_m: float = 35.0,
) -> LODSelection:
    """Select deterministic VR LOD tier from camera distance and object bounding radius."""
    dist = max(0.0, float(camera_distance_m))
    radius = max(0.1, float(object_radius_m))
    # Normalize distance by object radius so large structural assets stay detailed longer.
    eff = dist / max(0.5, radius)

    if dist >= cull_distance_m:
        return LODSelection(lod_tier="CULLED", triangle_ratio=0.0, cast_shadows=False, cull=True)
    if eff <= 5.0:
        return LODSelection(lod_tier="LOD0", triangle_ratio=1.0, cast_shadows=True, cull=False)
    if eff <= 12.0:
        return LODSelection(lod_tier="LOD1", triangle_ratio=0.50, cast_shadows=True, cull=False)
    if eff <= 22.0:
        return LODSelection(lod_tier="LOD2", triangle_ratio=0.25, cast_shadows=False, cull=False)
    return LODSelection(lod_tier="LOD3", triangle_ratio=0.10, cast_shadows=False, cull=False)
