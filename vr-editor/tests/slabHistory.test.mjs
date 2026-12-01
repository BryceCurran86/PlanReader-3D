import test from "node:test";
import assert from "node:assert/strict";
import { addIndependentSlab, readSlabs } from "../src/independentSlabs.ts";
import { freshSlabHistory, recordSlabEdit, replaceSlab, stepSlabHistory } from "../src/slabHistory.ts";
import { historyTarget } from "../src/editorControls.ts";
import { buildMenuLayout, EMPTY_ITEM_BROWSER } from "../src/catalogueMenu.ts";
import { EMPTY_BUILD } from "../src/buildPlacement.ts";

test("add, resize, finish and remove each round-trip as one slab history step", () => {
  const initial = freshSlabHistory();
  const added = recordSlabEdit(initial, addIndependentSlab(initial.slabs, "drive", "Ground", "driveway", 1, 2));
  const otherLevel = recordSlabEdit(added, addIndependentSlab(added.slabs, "upper", "First", "alfresco", 1, 2));
  const [drive, upper] = otherLevel.slabs;
  const resized = recordSlabEdit(otherLevel, replaceSlab(otherLevel.slabs, drive, { ...drive, x: 2, widthM: 4 }));
  const current = resized.slabs[0];
  const finished = recordSlabEdit(resized, replaceSlab(resized.slabs, current, { ...current, finish: "polished" }));
  const removed = recordSlabEdit(finished, [upper]);

  const restored = stepSlabHistory(removed, "undo");
  assert.deepEqual(readSlabs(JSON.parse(JSON.stringify(restored.slabs))), finished.slabs);
  assert.equal(restored.slabs[1], upper);
  const unpainted = stepSlabHistory(restored, "undo");
  assert.equal(unpainted.slabs[0].finish, undefined);
  const original = stepSlabHistory(unpainted, "undo");
  assert.equal(original.slabs[0], drive);
  assert.deepEqual(stepSlabHistory(stepSlabHistory(original, "undo"), "undo").slabs, []);
  assert.deepEqual(stepSlabHistory(stepSlabHistory(stepSlabHistory(original, "redo"), "redo"), "redo").slabs, [upper]);
});

test("invalid, unchanged and stale slab edits retain redo", () => {
  const slabs = addIndependentSlab([], "drive", "Ground", "driveway", 0, 0);
  const [drive] = slabs;
  const changed = recordSlabEdit(freshSlabHistory(slabs), replaceSlab(slabs, drive, { ...drive, widthM: 5 }));
  assert.equal(replaceSlab(changed.slabs, drive, { ...drive, depthM: 5 }), changed.slabs);
  const undone = stepSlabHistory(changed, "undo");
  for (const next of [{ ...drive, finish: "plain" }, { ...drive, widthM: 0 }, { ...drive, levelId: "First" }]) {
    assert.equal(recordSlabEdit(undone, replaceSlab(undone.slabs, drive, next)), undone);
  }
  const divergent = recordSlabEdit(undone, replaceSlab(undone.slabs, drive, { ...drive, depthM: 7 }));
  assert.deepEqual(divergent.future, []);
  assert.equal(divergent.slabs[0].depthM, 7);
});

test("slab editing uses current desktop history and exposes Undo and Redo inside both VR slab menus", () => {
  assert.equal(historyTarget("inspect", "slab", false), "slab");
  assert.equal(historyTarget("draw", "slab", false), "draw");
  const [slab] = addIndependentSlab([], "drive", "Ground", "driveway", 0, 0);
  for (const selectedSlab of [undefined, slab]) {
    const menu = buildMenuLayout(EMPTY_BUILD, "Ground", EMPTY_ITEM_BROWSER, undefined,
      false, 0, "", "finished", false, undefined, { mode: "inspect", canUndo: true, canRedo: false },
      { slabTools: true, canAddSlab: true, selectedSlab, selectedWall: null,
        gridM: 0.1, axis: "free", nudgeM: 0.1, pinned: false, help: false, deleteArmed: false });
    const undo = menu.buttons.find(button => button.label === "Undo");
    const redo = menu.buttons.find(button => button.label === "Redo");
    assert.deepEqual(undo.action, { area: "history", action: "undo" });
    assert.deepEqual(redo.action, { area: "history", action: "redo" });
    assert.equal(!!undo.disabled, false);
    assert.equal(!!redo.disabled, true);
  }
});
