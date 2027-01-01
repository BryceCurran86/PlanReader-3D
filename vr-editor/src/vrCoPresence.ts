/**
 * Multi-User VR Co-Presence (Builder + Clients in the same 3D/VR house).
 * Supports 2, 3, or more simultaneous Quest 3 headsets and Desktop viewers
 * over the PlanReader VR Studio HTTPS server with live 3D avatars, VR hand
 * controllers, pointing laser beams, and real-time Builder -> Client draft sync.
 */
import * as THREE from "three";

export type CoPresenceRole = "builder" | "client";

export interface CoPresenceConfig {
  room: string;
  peerId: string;
  name: string;
  role: CoPresenceRole;
  workspace: string;
}

export interface CoPresenceLaser {
  origin: [number, number, number];
  target: [number, number, number];
}

export interface CoPresencePeer {
  peerId: string;
  name: string;
  role: CoPresenceRole;
  color: string;
  workspace: string;
  inVr: boolean;
  head: [number, number, number];
  yaw: number;
  pitch: number;
  leftHand?: [number, number, number] | null;
  rightHand?: [number, number, number] | null;
  laser?: CoPresenceLaser | null;
  lastSeen: number;
}

export interface CoPresenceResponse {
  room: string;
  serverTime: number;
  count: number;
  peers: CoPresencePeer[];
  sharedDraftRevision: number;
  sharedDraft?: unknown | null;
}

export function sanitizeRoomCode(raw: string): string {
  const cleaned = String(raw || "")
    .toUpperCase()
    .trim()
    .replace(/[^A-Z0-9_-]/g, "");
  return cleaned.slice(0, 40) || "HOUSE1";
}

export function generatePeerId(): string {
  const rand = Math.random().toString(36).slice(2, 10);
  return `peer-${Date.now().toString(36)}-${rand}`;
}

export function parseSessionUrlParams(search: string): {
  room: string | null;
  role: CoPresenceRole;
  name: string | null;
} {
  const params = new URLSearchParams(search);
  const rawRoom = params.get("room");
  const room = rawRoom && rawRoom.trim() ? sanitizeRoomCode(rawRoom) : null;
  const role: CoPresenceRole = params.get("role")?.toLowerCase() === "builder" ? "builder" : "client";
  const rawName = params.get("name")?.trim() || null;
  return { room, role, name: rawName ? rawName.slice(0, 40) : null };
}

export function buildClientJoinUrl(
  baseOrigin: string,
  workspace: string,
  room: string,
  clientName: string,
  role: CoPresenceRole = "client",
  access = "",
): string {
  const origin = baseOrigin.replace(/\/+$/, "");
  const params = new URLSearchParams();
  if (workspace) params.set("workspace", workspace);
  params.set("room", sanitizeRoomCode(room));
  params.set("role", role);
  if (clientName.trim()) params.set("name", clientName.trim());
  if (access) params.set("access", access);
  return `${origin}/?${params.toString()}`;
}

interface AvatarRig {
  root: THREE.Group;
  headGroup: THREE.Group;
  leftHand: THREE.Mesh;
  rightHand: THREE.Mesh;
  laserLine: THREE.Line;
  laserDot: THREE.Mesh;
  targetHead: THREE.Vector3;
  targetYaw: number;
  targetPitch: number;
  labelKey: string;
  disposables: Array<{ dispose: () => void }>;
}

function makeNameplateSprite(name: string, role: CoPresenceRole, accentHex: string): THREE.Sprite {
  const canvas = document.createElement("canvas");
  canvas.width = 512;
  canvas.height = 128;
  const ctx = canvas.getContext("2d");
  if (ctx) {
    ctx.fillStyle = "rgba(15, 23, 42, 0.88)";
    ctx.beginPath();
    ctx.roundRect?.(10, 14, 492, 100, 22);
    if (!ctx.roundRect) ctx.rect(10, 14, 492, 100);
    ctx.fill();
    ctx.strokeStyle = accentHex;
    ctx.lineWidth = 6;
    ctx.stroke();

    ctx.fillStyle = accentHex;
    ctx.font = "700 24px Segoe UI, sans-serif";
    ctx.fillText(role === "builder" ? "BUILDER (HOST)" : "CLIENT", 34, 52);

    ctx.fillStyle = "#f8fafc";
    ctx.font = "700 34px Segoe UI, sans-serif";
    ctx.fillText(name.slice(0, 22), 34, 94);
  }
  const texture = new THREE.CanvasTexture(canvas);
  texture.colorSpace = THREE.SRGBColorSpace;
  const material = new THREE.SpriteMaterial({ map: texture, depthTest: false, transparent: true });
  const sprite = new THREE.Sprite(material);
  sprite.scale.set(0.95, 0.24, 1);
  sprite.position.set(0, 0.34, 0);
  sprite.renderOrder = 20;
  return sprite;
}

export class CoPresenceAvatarLayer {
  readonly group = new THREE.Group();
  private readonly rigs = new Map<string, AvatarRig>();

  constructor() {
    this.group.name = "vr-copresence-avatars";
  }

  syncPeers(peers: CoPresencePeer[], localPeerId: string): void {
    const activeIds = new Set<string>();
    for (const peer of peers) {
      if (peer.peerId === localPeerId) continue;
      activeIds.add(peer.peerId);
      const labelKey = `${peer.name}|${peer.role}|${peer.color}`;
      let rig = this.rigs.get(peer.peerId);
      if (!rig || rig.labelKey !== labelKey) {
        if (rig) this.removeRig(peer.peerId);
        rig = this.createRig(peer, labelKey);
        this.rigs.set(peer.peerId, rig);
        this.group.add(rig.root);
      }
      const [hx, hy, hz] = peer.head.length === 3 && peer.head.every(Number.isFinite) ? peer.head : [0, 1.65, 0];
      rig.targetHead.set(hx, Math.max(0.4, Math.min(30, hy)), hz);
      rig.targetYaw = Number.isFinite(peer.yaw) ? peer.yaw : 0;
      rig.targetPitch = Number.isFinite(peer.pitch) ? Math.max(-1.2, Math.min(1.2, peer.pitch)) : 0;

      if (peer.leftHand && peer.leftHand.length === 3 && peer.leftHand.every(Number.isFinite)) {
        rig.leftHand.visible = true;
        rig.leftHand.position.set(peer.leftHand[0], peer.leftHand[1], peer.leftHand[2]);
      } else {
        rig.leftHand.visible = false;
      }

      if (peer.rightHand && peer.rightHand.length === 3 && peer.rightHand.every(Number.isFinite)) {
        rig.rightHand.visible = true;
        rig.rightHand.position.set(peer.rightHand[0], peer.rightHand[1], peer.rightHand[2]);
      } else {
        rig.rightHand.visible = false;
      }

      if (
        peer.laser &&
        peer.laser.origin.length === 3 &&
        peer.laser.target.length === 3 &&
        peer.laser.origin.every(Number.isFinite) &&
        peer.laser.target.every(Number.isFinite)
      ) {
        const pos = rig.laserLine.geometry.getAttribute("position") as THREE.BufferAttribute;
        pos.setXYZ(0, peer.laser.origin[0], peer.laser.origin[1], peer.laser.origin[2]);
        pos.setXYZ(1, peer.laser.target[0], peer.laser.target[1], peer.laser.target[2]);
        pos.needsUpdate = true;
        rig.laserLine.visible = true;
        rig.laserDot.visible = true;
        rig.laserDot.position.set(peer.laser.target[0], peer.laser.target[1], peer.laser.target[2]);
      } else {
        rig.laserLine.visible = false;
        rig.laserDot.visible = false;
      }
    }

    for (const id of [...this.rigs.keys()]) {
      if (!activeIds.has(id)) this.removeRig(id);
    }
  }

  tick(dtSeconds: number): void {
    const alpha = Math.min(1, Math.max(0.08, dtSeconds * 12));
    for (const rig of this.rigs.values()) {
      rig.headGroup.position.lerp(rig.targetHead, alpha);
      // Shortest-angle yaw interpolation
      let dy = rig.targetYaw - rig.headGroup.rotation.y;
      while (dy > Math.PI) dy -= Math.PI * 2;
      while (dy < -Math.PI) dy += Math.PI * 2;
      rig.headGroup.rotation.y += dy * alpha;
      rig.headGroup.rotation.x += (rig.targetPitch - rig.headGroup.rotation.x) * alpha;
    }
  }

  clear(): void {
    for (const id of [...this.rigs.keys()]) this.removeRig(id);
  }

  dispose(): void {
    this.clear();
  }

  private createRig(peer: CoPresencePeer, labelKey: string): AvatarRig {
    const disposables: Array<{ dispose: () => void }> = [];
    const accent = new THREE.Color(peer.color || (peer.role === "builder" ? "#f59e0b" : "#38bdf8"));
    const root = new THREE.Group();
    const headGroup = new THREE.Group();
    const initHead = new THREE.Vector3(peer.head[0] || 0, Math.max(0.4, peer.head[1] || 1.65), peer.head[2] || 0);
    headGroup.position.copy(initHead);
    headGroup.rotation.order = "YXZ";

    // Head sphere
    const headGeo = new THREE.SphereGeometry(0.125, 20, 16);
    const headMat = new THREE.MeshStandardMaterial({ color: accent, roughness: 0.42, metalness: 0.08 });
    const headMesh = new THREE.Mesh(headGeo, headMat);
    headGroup.add(headMesh);
    disposables.push(headGeo, headMat);

    // VR headset visor (faces -Z)
    const visorGeo = new THREE.BoxGeometry(0.19, 0.085, 0.075);
    const visorMat = new THREE.MeshStandardMaterial({ color: 0x0f172a, roughness: 0.2, metalness: 0.6 });
    const visor = new THREE.Mesh(visorGeo, visorMat);
    visor.position.set(0, 0.01, -0.105);
    headGroup.add(visor);
    disposables.push(visorGeo, visorMat);

    // Builder hard-hat brim accent
    if (peer.role === "builder") {
      const hatGeo = new THREE.CylinderGeometry(0.145, 0.145, 0.025, 20);
      const hatMat = new THREE.MeshStandardMaterial({ color: 0xfacc15, roughness: 0.35, metalness: 0.15 });
      const hat = new THREE.Mesh(hatGeo, hatMat);
      hat.position.set(0, 0.09, -0.01);
      headGroup.add(hat);
      disposables.push(hatGeo, hatMat);
    }

    // Translucent architectural torso below head
    const torsoGeo = new THREE.CylinderGeometry(0.14, 0.21, 0.56, 18);
    const torsoMat = new THREE.MeshStandardMaterial({
      color: accent,
      roughness: 0.55,
      metalness: 0.05,
      transparent: true,
      opacity: 0.78,
    });
    const torso = new THREE.Mesh(torsoGeo, torsoMat);
    torso.position.set(0, -0.44, 0);
    headGroup.add(torso);
    disposables.push(torsoGeo, torsoMat);

    // Floating nameplate
    if (typeof document !== "undefined") {
      const sprite = makeNameplateSprite(peer.name, peer.role, peer.color || "#38bdf8");
      headGroup.add(sprite);
      disposables.push(sprite.material, ...(sprite.material.map ? [sprite.material.map] : []));
    }

    root.add(headGroup);

    // Left & right VR controller hands (in world space)
    const handGeo = new THREE.SphereGeometry(0.055, 14, 12);
    const handMat = new THREE.MeshStandardMaterial({ color: accent, roughness: 0.35, metalness: 0.15 });
    const leftHand = new THREE.Mesh(handGeo, handMat);
    const rightHand = new THREE.Mesh(handGeo, handMat);
    leftHand.visible = false;
    rightHand.visible = false;
    root.add(leftHand, rightHand);
    disposables.push(handGeo, handMat);

    // Live pointing laser beam (world space)
    const laserGeo = new THREE.BufferGeometry().setFromPoints([new THREE.Vector3(), new THREE.Vector3(0, 0, -1)]);
    const laserMat = new THREE.LineBasicMaterial({ color: accent, transparent: true, opacity: 0.85 });
    const laserLine = new THREE.Line(laserGeo, laserMat);
    laserLine.visible = false;
    const dotGeo = new THREE.SphereGeometry(0.035, 12, 10);
    const dotMat = new THREE.MeshBasicMaterial({ color: accent });
    const laserDot = new THREE.Mesh(dotGeo, dotMat);
    laserDot.visible = false;
    root.add(laserLine, laserDot);
    disposables.push(laserGeo, laserMat, dotGeo, dotMat);

    return {
      root,
      headGroup,
      leftHand,
      rightHand,
      laserLine,
      laserDot,
      targetHead: initHead.clone(),
      targetYaw: peer.yaw || 0,
      targetPitch: peer.pitch || 0,
      labelKey,
      disposables,
    };
  }

  private removeRig(peerId: string): void {
    const rig = this.rigs.get(peerId);
    if (!rig) return;
    this.group.remove(rig.root);
    for (const d of rig.disposables) d.dispose();
    this.rigs.delete(peerId);
  }
}
