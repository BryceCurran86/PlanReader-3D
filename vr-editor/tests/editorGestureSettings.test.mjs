import test from "node:test";
import assert from "node:assert/strict";
import { DEFAULT_GESTURE_SETTINGS, DRAG_GAINS, nextDragGain } from "../src/editorGestureSettings.ts";
import { MAGNET_DISTANCES } from "../src/wallMagnet.ts";

test("desktop and VR use the same drag gain presets and preserve the original defaults", () => {
  assert.deepEqual(DEFAULT_GESTURE_SETTINGS, { magnetic: true, magnetDistance: .22, dragGain: 1 });
  assert.ok(MAGNET_DISTANCES.includes(DEFAULT_GESTURE_SETTINGS.magnetDistance));
  assert.deepEqual(DRAG_GAINS.map(nextDragGain), [1, 3, 5, .25]);
});
