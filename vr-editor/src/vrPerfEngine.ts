/** WebGL / Three.js Adaptive GPU Performance Engine, Geometry/Material Pool & 2D Spatial Hash Grid (PV06–PV10).
 *
 * Pure deterministic TypeScript — zero DOM/WebGL side effects required for unit testing.
 */
import type { PlanPoint, PlacedWall } from "./buildPlacement.ts";

export type QualityTier = "ultra" | "balanced" | "quest-fast";

export type QualityPreset = {
  tier: QualityTier;
  label: string;
  maxPixelRatio: number;
  shadowMapSize: number;
  shadowsEnabled: boolean;
  lodFullDetailM: number;
  lodMediumDetailM: number;
  maxDynamicLights: number;
};

export const QUALITY_PRESETS: Record<QualityTier, QualityPreset> = {
  ultra: {
    tier: "ultra",
    label: "Ultra Desktop",
    maxPixelRatio: 2.0,
    shadowMapSize: 2048,
    shadowsEnabled: true,
    lodFullDetailM: 18,
    lodMediumDetailM: 40,
    maxDynamicLights: 16,
  },
  balanced: {
    tier: "balanced",
    label: "Balanced 3D",
    maxPixelRatio: 1.5,
    shadowMapSize: 1024,
    shadowsEnabled: true,
    lodFullDetailM: 12,
    lodMediumDetailM: 28,
    maxDynamicLights: 8,
  },
  "quest-fast": {
    tier: "quest-fast",
    label: "Quest 3 / Mobile Fast",
    maxPixelRatio: 1.0,
    shadowMapSize: 512,
    shadowsEnabled: false,
    lodFullDetailM: 8,
    lodMediumDetailM: 18,
    maxDynamicLights: 4,
  },
};

/** Detect optimal default quality tier from user agent / XR capability (PV06). */
export function detectRecommendedQualityTier(userAgent = "", xrActive = false): QualityTier {
  const ua = userAgent.toLowerCase();
  if (xrActive || ua.includes("quest") || ua.includes("oculus") || ua.includes("mobile") || ua.includes("android")) {
    return "quest-fast";
  }
  return "balanced";
}

/** Rolling EMA frame-time tracker that recommends dynamic pixel-ratio / shadow throttling without capping XR (PV06). */
export class AdaptivePerfController {
  private emaFrameMs = 16.67;
  private frames = 0;
  private tier: QualityTier;

  constructor(initialTier: QualityTier = "balanced") {
    this.tier = initialTier;
  }

  recordFrame(deltaMs: number): { fps: number; emaFrameMs: number; recommendedTier: QualityTier } {
    const clamped = Math.max(1, Math.min(250, Number.isFinite(deltaMs) ? deltaMs : 16.67));
    this.emaFrameMs = this.frames === 0 ? clamped : this.emaFrameMs * 0.9 + clamped * 0.1;
    this.frames += 1;

    // Hysteresis prevents rapid oscillation between quality tiers
    if (this.frames >= 20) {
      if (this.emaFrameMs > 28 && this.tier === "ultra") {
        this.tier = "balanced";
      } else if (this.emaFrameMs > 34 && this.tier === "balanced") {
        this.tier = "quest-fast";
      } else if (this.emaFrameMs < 13 && this.tier === "quest-fast") {
        this.tier = "balanced";
      }
    }
    return {
      fps: Math.round(1000 / Math.max(1, this.emaFrameMs)),
      emaFrameMs: Math.round(this.emaFrameMs * 10) / 10,
      recommendedTier: this.tier,
    };
  }

  getTier(): QualityTier {
    return this.tier;
  }

  setTier(next: QualityTier): void {
    this.tier = next;
  }
}

/** Reference-counted Geometry & Material Deduplication Pool to eliminate duplicate GPU allocations & leaks (PV07). */
export type DisposableResource = { dispose: () => void };

export class GeometryMaterialPool<T extends DisposableResource = DisposableResource> {
  private readonly entries = new Map<string, { resource: T; refs: number }>();
  private hits = 0;
  private misses = 0;

  acquire(key: string, factory: () => T): T {
    const existing = this.entries.get(key);
    if (existing) {
      existing.refs += 1;
      this.hits += 1;
      return existing.resource;
    }
    this.misses += 1;
    const resource = factory();
    this.entries.set(key, { resource, refs: 1 });
    return resource;
  }

  release(key: string): boolean {
    const existing = this.entries.get(key);
    if (!existing) return false;
    existing.refs -= 1;
    if (existing.refs <= 0) {
      existing.resource.dispose();
      this.entries.delete(key);
      return true;
    }
    return false;
  }

  disposeAll(): number {
    let count = 0;
    for (const entry of this.entries.values()) {
      entry.resource.dispose();
      count += 1;
    }
    this.entries.clear();
    return count;
  }

  stats(): { activeCount: number; hits: number; misses: number; hitRate: number } {
    const total = this.hits + this.misses;
    return {
      activeCount: this.entries.size,
      hits: this.hits,
      misses: this.misses,
      hitRate: total > 0 ? Math.round((this.hits / total) * 1000) / 1000 : 0,
    };
  }
}

/** Compute discrete LOD level from camera distance & active quality preset (PV08). */
export function computeLodTier(distanceM: number, tier: QualityTier = "balanced"): 0 | 1 | 2 {
  const preset = QUALITY_PRESETS[tier];
  if (distanceM <= preset.lodFullDetailM) return 0; // Full detail (trims, hardware, shadows)
  if (distanceM <= preset.lodMediumDetailM) return 1; // Medium detail (simplified meshes)
  return 2; // Far proxy
}

/** 2D Spatial Hash Grid for O(1) wall neighborhood queries on large 200+ wall plans (PV08). */
export class WallSpatialGrid {
  private readonly cellSizeM: number;
  private readonly cells = new Map<string, PlacedWall[]>();

  constructor(walls: readonly PlacedWall[], cellSizeM = 2.0) {
    this.cellSizeM = Math.max(0.25, cellSizeM);
    for (const w of walls) {
      const minCx = Math.floor(Math.min(w.start[0], w.end[0]) / this.cellSizeM);
      const maxCx = Math.floor(Math.max(w.start[0], w.end[0]) / this.cellSizeM);
      const minCz = Math.floor(Math.min(w.start[1], w.end[1]) / this.cellSizeM);
      const maxCz = Math.floor(Math.max(w.start[1], w.end[1]) / this.cellSizeM);
      for (let cx = minCx; cx <= maxCx; cx++) {
        for (let cz = minCz; cz <= maxCz; cz++) {
          const k = `${cx}:${cz}`;
          let bucket = this.cells.get(k);
          if (!bucket) {
            bucket = [];
            this.cells.set(k, bucket);
          }
          bucket.push(w);
        }
      }
    }
  }

  queryRadius(point: PlanPoint, radiusM: number): PlacedWall[] {
    const r = Math.max(0, radiusM);
    const minCx = Math.floor((point[0] - r) / this.cellSizeM);
    const maxCx = Math.floor((point[0] + r) / this.cellSizeM);
    const minCz = Math.floor((point[1] - r) / this.cellSizeM);
    const maxCz = Math.floor((point[1] + r) / this.cellSizeM);
    const seen = new Set<string>();
    const out: PlacedWall[] = [];
    for (let cx = minCx; cx <= maxCx; cx++) {
      for (let cz = minCz; cz <= maxCz; cz++) {
        const bucket = this.cells.get(`${cx}:${cz}`);
        if (!bucket) continue;
        for (const w of bucket) {
          if (!seen.has(w.proposalId)) {
            seen.add(w.proposalId);
            out.push(w);
          }
        }
      }
    }
    return out;
  }
}
