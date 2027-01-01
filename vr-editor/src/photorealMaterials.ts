/**
 * PlanReader 3D VR Editor — Procedural Photorealistic Material Library (G01–G15).
 *
 * Pure deterministic procedural PBR textures and physical shaders with zero
 * network dependencies, pooled through `renderPerformancePool` for high FPS
 * on both Desktop WebGL and Meta Quest 3 WebXR.
 */
import * as THREE from "three";
import { getCachedDetailMaps, getPooledMaterial } from "./renderPerformancePool.ts";
import type { DoorHardwareFinish } from "./wallAdditionProtocol.ts";

const clampByte = (v: number) => Math.max(0, Math.min(255, Math.round(v)));
const hash2 = (x: number, y: number) =>
  (((Math.imul(x + 313, 374761393) ^ Math.imul(y + 197, 668265263)) >>> 0) % 1021) / 1020;

function makeSharedTexture(bytes: Uint8Array, size: number, colorSpace: THREE.ColorSpace): THREE.DataTexture {
  const t = new THREE.DataTexture(bytes, size, size, THREE.RGBAFormat);
  t.colorSpace = colorSpace;
  t.wrapS = THREE.RepeatWrapping;
  t.wrapT = THREE.RepeatWrapping;
  t.magFilter = THREE.LinearFilter;
  t.minFilter = THREE.LinearMipmapLinearFilter;
  t.generateMipmaps = true;
  t.anisotropy = 4;
  t.userData.sharedTexture = true;
  t.needsUpdate = true;
  return t;
}

function normalAndRoughnessFromHeight(
  height: Float32Array,
  size: number,
  strength: number,
  baseRoughness: number,
  roughnessRange: number,
) {
  const nrm = new Uint8Array(size * size * 4);
  const rgh = new Uint8Array(size * size * 4);
  const at = (x: number, y: number) => height[((y + size) % size) * size + ((x + size) % size)];
  for (let y = 0; y < size; y++) {
    for (let x = 0; x < size; x++) {
      const dx = (at(x - 1, y) - at(x + 1, y)) * strength;
      const dy = (at(x, y - 1) - at(x, y + 1)) * strength;
      const len = Math.hypot(dx, dy, 1);
      const i = (y * size + x) * 4;
      nrm[i] = clampByte(127.5 * (1 + dx / len));
      nrm[i + 1] = clampByte(127.5 * (1 + dy / len));
      nrm[i + 2] = clampByte(127.5 * (1 + 1 / len));
      nrm[i + 3] = 255;
      const r = Math.max(0.06, Math.min(0.98, baseRoughness + (0.5 - at(x, y)) * roughnessRange));
      const rv = clampByte(r * 255);
      rgh[i] = rgh[i + 1] = rgh[i + 2] = rv;
      rgh[i + 3] = 255;
    }
  }
  return {
    normalMap: makeSharedTexture(nrm, size, THREE.NoColorSpace),
    roughnessMap: makeSharedTexture(rgh, size, THREE.NoColorSpace),
  };
}

// ── G07: Procedural MGP10 structural pine & LVL woodgrain textures ───────────
let timberMapsCache: { map: THREE.DataTexture; normalMap: THREE.DataTexture; roughnessMap: THREE.DataTexture } | null = null;
function structuralTimberMaps() {
  if (timberMapsCache) return timberMapsCache;
  const size = 128;
  const albedo = new Uint8Array(size * size * 4);
  const h = new Float32Array(size * size);
  for (let y = 0; y < size; y++) {
    for (let x = 0; x < size; x++) {
      const u = x / size;
      const v = y / size;
      const n = hash2(x, y);
      // Knot around (0.36, 0.54)
      const ku = u - 0.36;
      const kv = (v - 0.54) * 0.45;
      const knot = Math.exp(-90 * (ku * ku + kv * kv));
      const warp = 0.025 * Math.sin(v * Math.PI * 2) + 0.08 * knot * Math.sin((u - 0.36) * Math.PI * 4);
      const rings = Math.sin((u + warp) * Math.PI * 2 * 11 + Math.sin(v * Math.PI * 2) * 0.5);
      const fiber = Math.sin((u * 38 + v * 3) * Math.PI * 2) * 0.35;
      const shade = 226 + rings * 16 + fiber * 8 - knot * 48 + n * 7;
      const i = (y * size + x) * 4;
      albedo[i] = clampByte(shade);
      albedo[i + 1] = clampByte(shade * 0.96);
      albedo[i + 2] = clampByte(shade * 0.89);
      albedo[i + 3] = 255;
      h[y * size + x] = Math.max(0, Math.min(1, 0.54 + rings * 0.16 + fiber * 0.08 - knot * 0.22));
    }
  }
  const { normalMap, roughnessMap } = normalAndRoughnessFromHeight(h, size, 1.35, 0.78, 0.22);
  timberMapsCache = {
    map: makeSharedTexture(albedo, size, THREE.SRGBColorSpace),
    normalMap,
    roughnessMap,
  };
  return timberMapsCache;
}

// ── G08: Procedural F11 Structural Bracing Plywood texture (nail grid + veneer)
let bracingPlyCache: { map: THREE.DataTexture; normalMap: THREE.DataTexture; roughnessMap: THREE.DataTexture } | null = null;
function structuralBracingPlyMaps() {
  if (bracingPlyCache) return bracingPlyCache;
  const size = 128;
  const albedo = new Uint8Array(size * size * 4);
  const h = new Float32Array(size * size);
  for (let y = 0; y < size; y++) {
    for (let x = 0; x < size; x++) {
      const u = x / size;
      const v = y / size;
      const n = hash2(x, y);
      const veneer = Math.sin(u * Math.PI * 2 * 14 + Math.sin(v * Math.PI * 4) * 0.6) * 12;
      const crossGrain = Math.sin(v * Math.PI * 2 * 30) * 3;
      // AS 1684 perimeter & intermediate stud nailing grid dots (150 mm / 300 mm visual cue)
      const nearEdgeU = u < 0.045 || u > 0.955 || Math.abs(u - 0.5) < 0.015;
      const nearEdgeV = v < 0.045 || v > 0.955;
      const nailPitchU = (u * 8) % 1;
      const nailPitchV = (v * 16) % 1;
      const nailDot =
        (nearEdgeU && Math.hypot((u < 0.045 ? u - 0.024 : u > 0.955 ? u - 0.976 : u - 0.5), (nailPitchV - 0.5) / 16) < 0.011) ||
        (nearEdgeV && Math.hypot((nailPitchU - 0.5) / 8, (v < 0.045 ? v - 0.024 : v - 0.976)) < 0.011);
      // Clean F11 structural bracing stripe band across mid-height (generic AU engineering cue)
      const stencilBand = Math.abs(v - 0.52) < 0.018 && u > 0.14 && u < 0.86;
      const stencilDash = stencilBand && Math.floor(u * 26) % 3 !== 0;

      let r = 198 + veneer + crossGrain + n * 6;
      let g = 160 + veneer * 0.85 + crossGrain + n * 5;
      let b = 118 + veneer * 0.65 + crossGrain + n * 4;
      let elev = 0.55 + veneer * 0.006;

      if (stencilDash) {
        r = 128; g = 46; b = 42; // Structural red-oxide bracing band
      }
      if (nailDot) {
        r = 72; g = 78; b = 82; // Galvanized clouts / bracing nails
        elev = 0.82;
      }
      const i = (y * size + x) * 4;
      albedo[i] = clampByte(r);
      albedo[i + 1] = clampByte(g);
      albedo[i + 2] = clampByte(b);
      albedo[i + 3] = 255;
      h[y * size + x] = Math.max(0, Math.min(1, elev));
    }
  }
  const { normalMap, roughnessMap } = normalAndRoughnessFromHeight(h, size, 1.2, 0.82, 0.18);
  bracingPlyCache = {
    map: makeSharedTexture(albedo, size, THREE.SRGBColorSpace),
    normalMap,
    roughnessMap,
  };
  return bracingPlyCache;
}

// ── G08: Galvanized zinc-spangle micro-roughness map for rods/straps/plates ──
let galvSpangleCache: { normalMap: THREE.DataTexture; roughnessMap: THREE.DataTexture } | null = null;
function galvanizedSpangleMaps() {
  if (galvSpangleCache) return galvSpangleCache;
  const size = 64;
  const h = new Float32Array(size * size);
  for (let y = 0; y < size; y++) {
    for (let x = 0; x < size; x++) {
      // Crystalline zinc spangle facets
      const cellX = Math.floor(x / 6);
      const cellY = Math.floor(y / 6);
      const facet = hash2(cellX * 7 + 3, cellY * 11 + 5);
      const micro = hash2(x, y) * 0.15;
      h[y * size + x] = 0.35 + facet * 0.5 + micro;
    }
  }
  galvSpangleCache = normalAndRoughnessFromHeight(h, size, 0.7, 0.30, 0.24);
  return galvSpangleCache;
}

// ── G09: Fibrous earthwool/glasswool cavity insulation batt texture ──────────
let insulationMapsCache: { map: THREE.DataTexture; normalMap: THREE.DataTexture; roughnessMap: THREE.DataTexture } | null = null;
function insulationBattMaps() {
  if (insulationMapsCache) return insulationMapsCache;
  const size = 128;
  const albedo = new Uint8Array(size * size * 4);
  const h = new Float32Array(size * size);
  for (let y = 0; y < size; y++) {
    for (let x = 0; x < size; x++) {
      const u = x / size;
      const v = y / size;
      const n = hash2(x, y);
      const strandA = Math.sin((u * 23 + v * 17) * Math.PI * 2 + n * 2.2);
      const strandB = Math.cos((u * 13 - v * 29) * Math.PI * 2 + n * 1.9);
      const fluff = 0.5 + 0.25 * strandA + 0.25 * strandB;
      // Subtle batt edge seam every 50% height
      const seam = Math.abs(v - 0.5) < 0.015 || v < 0.012 || v > 0.988;
      const shade = seam ? 0.72 : 0.84 + fluff * 0.22;
      const i = (y * size + x) * 4;
      albedo[i] = clampByte(226 * shade);
      albedo[i + 1] = clampByte(188 * shade);
      albedo[i + 2] = clampByte(106 * shade);
      albedo[i + 3] = 255;
      h[y * size + x] = seam ? 0.22 : Math.max(0, Math.min(1, 0.35 + fluff * 0.55));
    }
  }
  const { normalMap, roughnessMap } = normalAndRoughnessFromHeight(h, size, 1.9, 0.94, 0.12);
  insulationMapsCache = {
    map: makeSharedTexture(albedo, size, THREE.SRGBColorSpace),
    normalMap,
    roughnessMap,
  };
  return insulationMapsCache;
}

// ── G09: AS 3740 liquid-applied waterproofing membrane roller texture ─────────
let waterproofMapsCache: { normalMap: THREE.DataTexture; roughnessMap: THREE.DataTexture } | null = null;
function waterproofingMembraneMaps() {
  if (waterproofMapsCache) return waterproofMapsCache;
  const size = 64;
  const h = new Float32Array(size * size);
  for (let y = 0; y < size; y++) {
    for (let x = 0; x < size; x++) {
      const u = x / size;
      const v = y / size;
      const stipple = Math.sin(u * Math.PI * 28) * Math.cos(v * Math.PI * 28) * 0.2;
      h[y * size + x] = 0.5 + stipple + (hash2(x, y) - 0.5) * 0.28;
    }
  }
  waterproofMapsCache = normalAndRoughnessFromHeight(h, size, 0.85, 0.40, 0.18);
  return waterproofMapsCache;
}

// ── G14: Soft additive radial LED downlight ceiling glow sprite ──────────────
let downlightHaloTex: THREE.DataTexture | null = null;
export function downlightHaloTexture(): THREE.DataTexture {
  if (downlightHaloTex) return downlightHaloTex;
  const size = 64;
  const data = new Uint8Array(size * size * 4);
  for (let y = 0; y < size; y++) {
    for (let x = 0; x < size; x++) {
      const dx = (x + 0.5) / size - 0.5;
      const dy = (y + 0.5) / size - 0.5;
      const r = Math.min(1, Math.hypot(dx, dy) * 2);
      const glow = Math.pow(Math.max(0, 1 - r), 2.4);
      const i = (y * size + x) * 4;
      data[i] = 255;
      data[i + 1] = 238;
      data[i + 2] = 204;
      data[i + 3] = clampByte(glow * 145);
    }
  }
  const tex = new THREE.DataTexture(data, size, size, THREE.RGBAFormat);
  tex.colorSpace = THREE.SRGBColorSpace;
  tex.userData.sharedTexture = true;
  tex.needsUpdate = true;
  downlightHaloTex = tex;
  return tex;
}

// ── Public Photorealistic Pooled Materials (G01–G15) ─────────────────────────

/** G01: Vitreous china glazed porcelain for basins, toilets, and baths. */
export function vitreousChinaMaterial(color = 0xf7f8f6): THREE.MeshPhysicalMaterial {
  return getPooledMaterial(`vitreous-china:${color}`, () => {
    const m = new THREE.MeshPhysicalMaterial({
      color,
      roughness: 0.14,
      metalness: 0,
      ior: 1.52,
      clearcoat: 0.94,
      clearcoatRoughness: 0.06,
      envMapIntensity: 1.35,
    });
    m.name = "Vitreous china porcelain";
    m.userData.photorealUpgrade = "G01";
    return m;
  });
}

/** G01: Translucent glazed water meniscus sheen for toilet traps & basins. */
export function ceramicWaterMaterial(): THREE.MeshPhysicalMaterial {
  return getPooledMaterial("ceramic-water", () => {
    const m = new THREE.MeshPhysicalMaterial({
      color: 0xd6edf2,
      roughness: 0.04,
      metalness: 0,
      ior: 1.333,
      clearcoat: 1.0,
      clearcoatRoughness: 0.03,
      transparent: true,
      opacity: 0.58,
      depthWrite: false,
      envMapIntensity: 1.8,
    });
    m.userData.photorealUpgrade = "G01";
    return m;
  });
}

/** G02: Brushed / PVD tapware & hardware finish mapped from hex or finish name. */
export function pvdTapwareMaterial(finishOrColor: DoorHardwareFinish | number = "chrome"): THREE.MeshPhysicalMaterial {
  const key = `pvd-tapware:${finishOrColor}`;
  return getPooledMaterial(key, () => {
    if (typeof finishOrColor === "string") {
      const presets = {
        chrome: { color: 0xd2dadf, metalness: 1, roughness: 0.14, anisotropy: 0.15, clearcoat: 0.25 },
        "brushed-brass": { color: 0xc9a66b, metalness: 1, roughness: 0.30, anisotropy: 0.62, clearcoat: 0.10 },
        "brushed-nickel": { color: 0xbab7b0, metalness: 1, roughness: 0.29, anisotropy: 0.65, clearcoat: 0.10 },
        "matte-black": { color: 0x26292c, metalness: 0.05, roughness: 0.62, anisotropy: 0, clearcoat: 0.16 },
      }[finishOrColor];
      const m = new THREE.MeshPhysicalMaterial({ ...presets, envMapIntensity: 1.35 });
      m.userData.photorealUpgrade = "G02";
      return m;
    }
    const c = new THREE.Color(finishOrColor);
    const luma = c.r * 0.299 + c.g * 0.587 + c.b * 0.114;
    const isMatteDark = luma < 0.25;
    const m = new THREE.MeshPhysicalMaterial({
      color: finishOrColor,
      metalness: isMatteDark ? 0.12 : 0.96,
      roughness: isMatteDark ? 0.56 : 0.24,
      anisotropy: isMatteDark ? 0 : 0.52,
      clearcoat: isMatteDark ? 0.16 : 0.20,
      clearcoatRoughness: 0.22,
      envMapIntensity: isMatteDark ? 1.0 : 1.35,
    });
    m.userData.photorealUpgrade = "G02";
    return m;
  });
}

/** G03: Polished engineered quartz stone benchtop material (pooled texture maps). */
export function engineeredStoneBenchtopMaterial(color = 0xf1efe9): THREE.MeshPhysicalMaterial {
  return getPooledMaterial(`engineered-stone:${color}`, () => {
    const maps = getCachedDetailMaps("stone", 256);
    const m = new THREE.MeshPhysicalMaterial({
      color,
      map: maps.map,
      normalMap: maps.normalMap,
      roughnessMap: maps.roughnessMap,
      normalScale: new THREE.Vector2(0.18, 0.18),
      roughness: 0.58,
      metalness: 0.02,
      ior: 1.54,
      clearcoat: 0.56,
      clearcoatRoughness: 0.16,
      envMapIntensity: 1.28,
    });
    m.name = "Engineered quartz stone benchtop";
    m.userData.photorealUpgrade = "G03";
    return m;
  });
}

/** G04: 2-pack polyurethane satin cabinet front material (pooled texture maps). */
export function twoPackCabinetFrontMaterial(color = 0xe8e5de): THREE.MeshPhysicalMaterial {
  return getPooledMaterial(`two-pack-cabinet:${color}`, () => {
    const maps = getCachedDetailMaps("plaster", 256);
    const m = new THREE.MeshPhysicalMaterial({
      color,
      normalMap: maps.normalMap,
      roughnessMap: maps.roughnessMap,
      normalScale: new THREE.Vector2(0.06, 0.06),
      roughness: 0.44,
      metalness: 0.02,
      clearcoat: 0.34,
      clearcoatRoughness: 0.24,
      envMapIntensity: 1.12,
    });
    m.name = "2-pack polyurethane cabinet front";
    m.userData.photorealUpgrade = "G04";
    return m;
  });
}

/** G04: Warm 3000K recessed under-cabinet LED task lighting strip. */
export function underCabinetLedMaterial(): THREE.MeshStandardMaterial {
  return getPooledMaterial("under-cabinet-led", () => {
    const m = new THREE.MeshStandardMaterial({
      color: 0xfff4df,
      emissive: 0xffd59c,
      emissiveIntensity: 1.85,
      roughness: 0.25,
    });
    m.userData.photorealUpgrade = "G04";
    return m;
  });
}

/** G06: Optical Fresnel Grade-A toughened shower safety glass (AS 1288). */
export function showerSafetyGlassMaterial(): THREE.MeshPhysicalMaterial {
  return getPooledMaterial("shower-safety-glass", () => {
    const m = new THREE.MeshPhysicalMaterial({
      color: 0xdff1ef,
      roughness: 0.05,
      metalness: 0,
      ior: 1.52,
      clearcoat: 1.0,
      clearcoatRoughness: 0.04,
      transparent: true,
      opacity: 0.22,
      depthWrite: false,
      side: THREE.DoubleSide,
      envMapIntensity: 1.85,
      transmission: 0,
    });
    m.name = "AS 1288 Grade-A shower safety glass";
    m.userData.photorealUpgrade = "G06";
    return m;
  });
}

/** G07: Structural pine MGP10 / LVL / galvanized steel stick-frame materials. */
export function structuralTimberMaterial(role: string, isSteel = false): THREE.MeshStandardMaterial {
  const key = `struct-frame:${isSteel ? "steel" : "timber"}:${role}`;
  return getPooledMaterial(key, () => {
    if (isSteel) {
      const spangle = galvanizedSpangleMaps();
      const steelColors: Record<string, number> = {
        "bottom-plate": 0x8b989e, "top-plate": 0x8b989e, stud: 0x9faeb4,
        king: 0x7e8d93, trimmer: 0x7e8d93, lintel: 0x6c7980,
        sill: 0x8b989e, cripple: 0x9faeb4, nogging: 0x94a3a9, "end-backing": 0x9faeb4,
      };
      const m = new THREE.MeshPhysicalMaterial({
        color: steelColors[role] ?? 0x98a6ac,
        metalness: 0.84,
        roughness: 0.34,
        normalMap: spangle.normalMap,
        roughnessMap: spangle.roughnessMap,
        normalScale: new THREE.Vector2(0.35, 0.35),
        envMapIntensity: 1.25,
      });
      m.userData.photorealUpgrade = "G07";
      return m;
    }
    const maps = structuralTimberMaps();
    const timberColors: Record<string, number> = {
      "bottom-plate": 0x9c8266, // Treated termite-resistant bottom plate
      "top-plate": 0xc2935d,
      stud: 0xd6aa70,
      king: 0xc8965a,
      trimmer: 0xc8965a,
      lintel: 0x9b7220, // Laminated LVL header beam
      sill: 0xc09058,
      cripple: 0xd6aa70,
      nogging: 0xcfa46c,
      "end-backing": 0xd6aa70,
      "ceiling-frame": 0xcfa268,
      "roof-frame": 0xf0d3a2, // Dry pine, lit a little so it reads inside a closed roof
    };
    const m = new THREE.MeshStandardMaterial({
      color: timberColors[role] ?? 0xcfa268,
      map: maps.map,
      normalMap: maps.normalMap,
      roughnessMap: maps.roughnessMap,
      normalScale: new THREE.Vector2(0.55, 0.55),
      roughness: 0.84,
      metalness: 0,
      envMapIntensity: 0.9,
    });
    if (role === "roof-frame") {
      m.normalScale.setScalar(0.28);
      m.emissive.setHex(0xb08a58); m.emissiveMap = maps.map; m.emissiveIntensity = 0.3;
    }
    m.userData.photorealUpgrade = "G07";
    return m;
  });
}

/** G08: Structural F11 plywood bracing sheet material (nail grid + veneer). */
export function structuralBracingPlyMaterial(): THREE.MeshStandardMaterial {
  return getPooledMaterial("au-bracing-ply-f11", () => {
    const maps = structuralBracingPlyMaps();
    const m = new THREE.MeshStandardMaterial({
      color: 0xffffff,
      map: maps.map,
      normalMap: maps.normalMap,
      roughnessMap: maps.roughnessMap,
      normalScale: new THREE.Vector2(0.45, 0.45),
      roughness: 0.86,
      metalness: 0,
    });
    m.name = "AS 1684 F11 structural bracing plywood";
    m.userData.photorealUpgrade = "G08";
    return m;
  });
}

/** G08: Galvanized structural steel hardware (cyclone rods, washers, straps, nail plates). */
export function galvanizedHardwareMaterial(kind: "rod" | "washer" | "strap" | "nail-plate" | "nut"): THREE.MeshPhysicalMaterial {
  return getPooledMaterial(`galv-hardware:${kind}`, () => {
    const spangle = galvanizedSpangleMaps();
    const tint =
      kind === "rod" ? 0xa5aeb4 :
      kind === "washer" ? 0xb5bec4 :
      kind === "nut" ? 0x8e989e :
      kind === "nail-plate" ? 0xbdc6cc : 0x9aa6ae;
    const m = new THREE.MeshPhysicalMaterial({
      color: tint,
      metalness: 0.88,
      roughness: 0.30,
      clearcoat: 0.16,
      clearcoatRoughness: 0.32,
      normalMap: spangle.normalMap,
      roughnessMap: spangle.roughnessMap,
      normalScale: new THREE.Vector2(0.45, 0.45),
      envMapIntensity: 1.35,
    });
    if (kind === "nail-plate") {
      // Plates sit inside a closed roof: dull zinc, or they mirror the sky outside.
      m.metalness = 0.3; m.roughness = 0.62; m.clearcoat = 0; m.envMapIntensity = 0.55;
      m.emissive.setHex(0x6d7478); m.emissiveIntensity = 0.3;
    }
    m.userData.photorealUpgrade = "G08";
    return m;
  });
}

/** G09: AS 3740 liquid-applied wet-area waterproofing membrane material. */
export function waterproofingMembraneMaterial(): THREE.MeshPhysicalMaterial {
  return getPooledMaterial("as3740-waterproofing-membrane", () => {
    const maps = waterproofingMembraneMaps();
    const m = new THREE.MeshPhysicalMaterial({
      color: 0x22849a,
      roughness: 0.38,
      metalness: 0,
      clearcoat: 0.36,
      clearcoatRoughness: 0.28,
      normalMap: maps.normalMap,
      roughnessMap: maps.roughnessMap,
      normalScale: new THREE.Vector2(0.35, 0.35),
      side: THREE.DoubleSide,
      polygonOffset: true,
      polygonOffsetFactor: -3,
      polygonOffsetUnits: -3,
      envMapIntensity: 1.05,
    });
    m.name = "AS 3740 wet-area waterproofing membrane";
    m.userData.photorealUpgrade = "G09";
    return m;
  });
}

/** G09: AS 3740 polyurethane bond-breaker perimeter fillet tape material. */
export function bondBreakerFilletMaterial(): THREE.MeshStandardMaterial {
  return getPooledMaterial("as3740-bond-breaker", () => {
    const m = new THREE.MeshStandardMaterial({
      color: 0x627078,
      roughness: 0.55,
      metalness: 0.05,
    });
    m.userData.photorealUpgrade = "G09";
    return m;
  });
}

/** G09: Fibrous golden-amber R-value thermal/acoustic cavity insulation batt material. */
export function cavityInsulationMaterial(): THREE.MeshStandardMaterial {
  return getPooledMaterial("cavity-insulation-batt", () => {
    const maps = insulationBattMaps();
    const m = new THREE.MeshStandardMaterial({
      color: 0xffffff,
      map: maps.map,
      normalMap: maps.normalMap,
      roughnessMap: maps.roughnessMap,
      normalScale: new THREE.Vector2(0.85, 0.85),
      roughness: 0.96,
      metalness: 0,
      side: THREE.DoubleSide,
      polygonOffset: true,
      polygonOffsetFactor: 1,
      polygonOffsetUnits: 1,
    });
    m.name = "Thermal/acoustic cavity insulation batt";
    m.userData.photorealUpgrade = "G09";
    return m;
  });
}

/** G11: Black 200um damp-proof membrane & PVC plumbing stub materials for slab stage. */
export function dampProofMembraneMaterial(): THREE.MeshPhysicalMaterial {
  return getPooledMaterial("slab-dpm-poly", () => {
    const m = new THREE.MeshPhysicalMaterial({
      color: 0x1d2124,
      roughness: 0.42,
      metalness: 0.04,
      clearcoat: 0.28,
      clearcoatRoughness: 0.35,
      side: THREE.DoubleSide,
    });
    m.userData.photorealUpgrade = "G11";
    return m;
  });
}

export function pvcPlumbingStubMaterial(): THREE.MeshPhysicalMaterial {
  return getPooledMaterial("slab-pvc-stub", () => {
    const m = new THREE.MeshPhysicalMaterial({
      color: 0xd8dce0,
      roughness: 0.28,
      metalness: 0,
      clearcoat: 0.35,
      clearcoatRoughness: 0.22,
    });
    m.userData.photorealUpgrade = "G11";
    return m;
  });
}

/** G12: Upholstered fabric with physical cloth sheen (sofas, beds, dining chairs). */
export function upholsteryFabricMaterial(color: number, roughness = 0.90): THREE.MeshPhysicalMaterial {
  return getPooledMaterial(`upholstery:${color}:${Math.round(roughness * 100)}`, () => {
    const sheenColor = new THREE.Color(color).lerp(new THREE.Color(0xffffff), 0.35);
    const m = new THREE.MeshPhysicalMaterial({
      color,
      roughness,
      metalness: 0,
      sheen: 0.62,
      sheenRoughness: 0.70,
      sheenColor,
      envMapIntensity: 0.85,
    });
    m.userData.photorealUpgrade = "G12";
    return m;
  });
}

/** G12: Clearcoated Australian hardwood furniture tabletop material. */
export function hardwoodFurnitureMaterial(color: number): THREE.MeshPhysicalMaterial {
  return getPooledMaterial(`hardwood-furniture:${color}`, () => {
    const maps = getCachedDetailMaps("grain", 256);
    const m = new THREE.MeshPhysicalMaterial({
      color,
      map: maps.map,
      normalMap: maps.normalMap,
      roughnessMap: maps.roughnessMap,
      normalScale: new THREE.Vector2(0.32, 0.32),
      roughness: 0.46,
      metalness: 0,
      clearcoat: 0.42,
      clearcoatRoughness: 0.26,
      envMapIntensity: 1.15,
    });
    m.userData.photorealUpgrade = "G12";
    return m;
  });
}

/** G13: Colorbond metallic clearcoat material for roof flashings, gutters, fascia, downpipes. */
export function colorbondMetalTrimMaterial(color = 0x3a4046): THREE.MeshPhysicalMaterial {
  return getPooledMaterial(`colorbond-trim:${color}`, () => {
    const m = new THREE.MeshPhysicalMaterial({
      color,
      roughness: 0.32,
      metalness: 0.44,
      clearcoat: 0.32,
      clearcoatRoughness: 0.28,
      side: THREE.DoubleSide,
      envMapIntensity: 1.38,
    });
    m.userData.photorealUpgrade = "G13";
    return m;
  });
}

/** G14: Soft additive ceiling LED downlight halo (zero extra shadow lights). */
export function recessedDownlightHaloMaterial(): THREE.MeshBasicMaterial {
  return getPooledMaterial("downlight-halo", () => {
    const m = new THREE.MeshBasicMaterial({
      map: downlightHaloTexture(),
      transparent: true,
      opacity: 0.68,
      depthWrite: false,
      blending: THREE.AdditiveBlending,
      side: THREE.DoubleSide,
    });
    m.userData.photorealUpgrade = "G14";
    return m;
  });
}

/** Catalogue summary of all 15 graphics upgrades for live diagnostics & tests. */
export const GRAPHICS_UPGRADES_CATALOG = [
  "G01_vitreous_china_glaze_and_water_meniscus",
  "G02_pvd_brushed_metallic_tapware_and_handles",
  "G03_engineered_quartz_stone_benchtop_clearcoat",
  "G04_two_pack_satin_cabinetry_and_under_cab_led",
  "G05_complete_door_furnishings_levers_snibs_stops_kickplate",
  "G06_as1288_fresnel_frameless_shower_safety_glass",
  "G07_procedural_mgp10_pine_lvl_and_steel_frame_grain",
  "G08_f11_ply_bracing_stencil_and_galvanized_cyclone_hardware",
  "G09_as3740_waterproofing_membrane_and_fibrous_insulation",
  "G10_plasterboard_micro_grain_compound_and_eggshell_primer",
  "G11_concrete_slab_dpm_lip_and_plumbing_riser_stubs",
  "G12_physical_sheen_upholstery_and_clearcoat_hardwood_furniture",
  "G13_colorbond_metallic_clearcoat_roof_and_rainwater_goods",
  "G14_recessed_led_downlight_additive_halo_and_plaster_sheen",
  "G15_calibrated_golden_hour_dusk_and_interior_fill_grading",
] as const;
