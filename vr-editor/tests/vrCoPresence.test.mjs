import test from "node:test";
import assert from "node:assert/strict";
import {
  buildClientJoinUrl,
  CoPresenceAvatarLayer,
  parseSessionUrlParams,
  sanitizeRoomCode,
} from "../src/vrCoPresence.ts";

test("room code sanitization and client join URL generation produce clean Quest 3 links", () => {
  assert.equal(sanitizeRoomCode(" lot 1732! "), "LOT1732");
  assert.equal(sanitizeRoomCode(""), "HOUSE1");
  const url = buildClientJoinUrl("https://192.168.0.219:8443/", "lot1732", "lot 1732", "Client 1");
  assert.equal(
    url,
    "https://192.168.0.219:8443/?workspace=lot1732&room=LOT1732&role=client&name=Client+1",
  );
  const parsed = parseSessionUrlParams(new URL(url).search);
  assert.deepEqual(parsed, { room: "LOT1732", role: "client", name: "Client 1" });
});

test("CoPresenceAvatarLayer spawns remote Builder and Client avatars, hides self, and prunes departed peers", () => {
  const layer = new CoPresenceAvatarLayer();
  const peers = [
    {
      peerId: "builder-1",
      name: "Bryce",
      role: "builder",
      color: "#f59e0b",
      workspace: "lot1732",
      inVr: true,
      head: [2.0, 1.7, 3.0],
      yaw: 0.5,
      pitch: -0.1,
      leftHand: [1.7, 1.2, 2.8],
      rightHand: [2.3, 1.25, 2.7],
      laser: { origin: [2.3, 1.25, 2.7], target: [2.3, 1.25, 0.5] },
      lastSeen: Date.now() / 1000,
    },
    {
      peerId: "client-1",
      name: "Client 1",
      role: "client",
      color: "#38bdf8",
      workspace: "lot1732",
      inVr: true,
      head: [4.0, 1.62, 3.5],
      yaw: -0.8,
      pitch: 0.0,
      leftHand: null,
      rightHand: null,
      laser: null,
      lastSeen: Date.now() / 1000,
    },
    {
      peerId: "client-2",
      name: "Client 2",
      role: "client",
      color: "#10b981",
      workspace: "lot1732",
      inVr: true,
      head: [5.0, 1.6, 3.2],
      yaw: -1.1,
      pitch: 0.05,
      leftHand: null,
      rightHand: null,
      laser: null,
      lastSeen: Date.now() / 1000,
    },
  ];

  // From Client 1's headset, Builder and Client 2 should both appear (2 remote avatars)
  layer.syncPeers(peers, "client-1");
  assert.equal(layer.group.children.length, 2);
  layer.tick(0.05);

  // Client 2 leaves -> only Builder remains
  layer.syncPeers(peers.slice(0, 2), "client-1");
  assert.equal(layer.group.children.length, 1);

  layer.dispose();
  assert.equal(layer.group.children.length, 0);
});
