import { MAGNET_ACQUIRE } from "./wallMagnet.ts";
import type { MagnetDistance } from "./wallMagnet.ts";

export const DRAG_GAINS = [0.25, 1, 3, 5] as const;
type DragGain = typeof DRAG_GAINS[number];

export type EditorGestureSettings = {
  magnetic: boolean;
  magnetDistance: MagnetDistance; /** Drag a whole straight side at once, not just the piece picked. */ wholeSide?: boolean; /** Keep walls joined as they move. */ joined?: boolean;
  dragGain: DragGain;
};

export const DEFAULT_GESTURE_SETTINGS: EditorGestureSettings = {
  magnetic: true,
  magnetDistance: MAGNET_ACQUIRE,
  dragGain: 1,
};

export function nextDragGain(value: DragGain): DragGain {
  return DRAG_GAINS[(DRAG_GAINS.indexOf(value) + 1) % DRAG_GAINS.length];
}
