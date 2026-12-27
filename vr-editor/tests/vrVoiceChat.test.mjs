import test from "node:test";
import assert from "node:assert/strict";
import { buildServerQrImageUrl, WebRtcVoiceRoom } from "../src/vrVoiceChat.ts";

test("buildServerQrImageUrl encodes Quest 3 Multi-VR link cleanly for local SVG QR endpoint", () => {
  const link = "https://192.168.0.219:8443/?workspace=lot1732&room=LOT1732&role=client&name=Client+1";
  const qrUrl = buildServerQrImageUrl(link);
  assert.ok(qrUrl.startsWith("/api/vr-studio/qr.svg?data="));
  assert.equal(decodeURIComponent(qrUrl.split("data=")[1]), link);
});

test("WebRtcVoiceRoom degrades gracefully in non-browser Node environment", async () => {
  const room = new WebRtcVoiceRoom("LOT1732", "peer-1");
  assert.equal(room.isActive(), false);
  const started = await room.start(["peer-2"]);
  assert.equal(started, false);
  room.setMuted(true);
  assert.equal(room.isMuted(), true);
  room.stop();
});
