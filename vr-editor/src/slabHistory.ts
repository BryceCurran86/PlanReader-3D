import type { HistoryAction } from "./editorControls.ts";
import { validSlab } from "./independentSlabs.ts";
import type { IndependentSlab } from "./independentSlabs.ts";

export type SlabHistory = {
  slabs: IndependentSlab[];
  past: IndependentSlab[][];
  future: IndependentSlab[][];
};

const HISTORY_LIMIT = 32;

export function freshSlabHistory(slabs: IndependentSlab[] = []): SlabHistory {
  return { slabs, past: [], future: [] };
}

export function recordSlabEdit(state: SlabHistory, slabs: IndependentSlab[]): SlabHistory {
  if (slabs === state.slabs) return state;
  return { slabs, past: [...state.past, state.slabs].slice(-HISTORY_LIMIT), future: [] };
}

export function stepSlabHistory(state: SlabHistory, action: HistoryAction): SlabHistory {
  const from = action === "undo" ? state.past : state.future;
  if (!from.length) return state;
  const slabs = from[from.length - 1];
  return action === "undo"
    ? { slabs, past: from.slice(0, -1), future: [...state.future, state.slabs] }
    : { slabs, past: [...state.past, state.slabs], future: from.slice(0, -1) };
}

// Use the grab-time slab as the baseline so a stale gesture cannot overwrite a newer edit.
export function replaceSlab(slabs: IndependentSlab[], previous: IndependentSlab, next: IndependentSlab): IndependentSlab[] {
  if (previous.id !== next.id || previous.levelId !== next.levelId || !validSlab(next)) return slabs;
  const index = slabs.indexOf(previous);
  if (index < 0) return slabs;
  if (previous.kind === next.kind && previous.x === next.x && previous.z === next.z &&
      previous.widthM === next.widthM && previous.depthM === next.depthM &&
      previous.topM === next.topM && previous.thicknessMm === next.thicknessMm &&
      (previous.finish ?? "plain") === (next.finish ?? "plain") &&
      JSON.stringify(previous.outline) === JSON.stringify(next.outline)) return slabs;
  return slabs.map((slab, i) => i === index ? next : slab);
}
