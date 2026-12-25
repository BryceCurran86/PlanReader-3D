import assert from "node:assert/strict";
import test from "node:test";
import { updateBuild } from "../src/buildPlacement.ts";
import { outlineArea } from "../src/localOutline.ts";
import { scopeKey } from "../src/reviewDraft.ts";
import { roomFloorVertices, subdivideFloorRegions } from "../src/roomFloorRegions.ts";
import { isSceneManifest } from "../src/types.ts";
import { restoreVrReview, saveVrReview } from "../src/vrDraftSave.ts";
import { localIndicativeWallCost, vrDraftTakeoff } from "../src/vrDraftTakeoff.ts";

function makeSyntheticHouseManifest() {
  const wallCoords = [
    ["ext-n", [0, 0], [12, 0]],
    ["ext-e", [12, 0], [12, 8]],
    ["ext-s", [12, 8], [0, 8]],
    ["ext-w", [0, 8], [0, 0]],
    ["party-1", [6, 0], [6, 8]],
    ["int-1", [0, 4], [6, 4]],
    ["int-2", [6, 4], [12, 4]],
  ];
  return {
    schemaVersion: "1.0.0",
    scope: {
      workspaceId: "99",
      projectId: "SYNTH-MULTI-ROOM-HOUSE",
      documentId: "99",
      revisionId: "document-sha256:" + "c".repeat(64),
      snapshotId: "unverified-workspace-review:" + "d".repeat(64),
      sourceSha256: "c".repeat(64),
      modelRevision: 0,
    },
    coordinateSystem: {
      unit: "metres",
      sourceToModelTransform: null,
      renderOrigin: [0, 0, 0],
    },
    readOnly: true,
    objects: wallCoords.map(([id, start, end]) => ({
      objectId: id,
      canonicalObjectId: null,
      objectType: "wall",
      levelId: "level-1",
      objectRevision: "r1",
      authority: "review",
      renderState: "review",
      geometry: { kind: "wallFace", start, end, heightM: 2.59 },
      dimensions: { lengthM: Math.hypot(end[0] - start[0], end[1] - start[1]), heightM: 2.59 },
      source: {
        sourceFileId: null,
        page: 3,
        sheet: "page-3",
        sourceRegion: null,
        originalGeometryRef: `source-native:${id}`,
        currentGeometryRef: id,
      },
      quantityLinks: [],
      unresolvedIssues: ["canonical_identity_unresolved"],
      canEdit: false,
    })),
    commercialQuantityPublicationAllowed: false,
  };
}

test("multi-room house design copy supports all opening families, irregular ceilings, edits and instant costing", () => {
  const manifest = makeSyntheticHouseManifest();
  assert.equal(isSceneManifest(manifest), true);
  const key = scopeKey(manifest);

  // L-shaped open-plan living/dining/kitchen polygon (36 m2, smaller than 6x8=48 m2 bbox).
  const lShapedPoly = [
    [0.14, 0.14],
    [5.86, 0.14],
    [5.86, 3.86],
    [3.0, 3.86],
    [3.0, 7.86],
    [0.14, 7.86],
  ];
  assert.ok(outlineArea(lShapedPoly) > 30 && outlineArea(lShapedPoly) < 38);

  const designCopy = {
    format: "planreader-local-vr-review",
    schema: 1,
    previewOnly: true,
    commercialPublicationAllowed: false,
    source: { ...manifest.scope },
    sourceKey: key,
    geometry: {
      walls: [
        {
          scopeKey: key,
          proposalId: "design-ext-n",
          levelId: "level-1",
          start: [0, 0],
          end: [12, 0],
          heightM: 2.59,
          assembly: { profile: "brick-veneer-timber", thicknessMm: 240, exteriorSide: "left" },
          openings: [
            { openingId: "win-1", openingKind: "window", offsetM: 1.5, widthM: 1.8, heightM: 1.2, sillHeightM: 0.9 },
            { openingId: "stack-1", openingKind: "door", doorMechanism: "stacker", offsetM: 7.0, widthM: 2.7, heightM: 2.1, sillHeightM: 0 },
          ],
        },
        {
          scopeKey: key,
          proposalId: "design-ext-e",
          levelId: "level-1",
          start: [12, 0],
          end: [12, 8],
          heightM: 2.59,
          assembly: { profile: "brick-veneer-timber", thicknessMm: 240, exteriorSide: "left" },
          openings: [
            { openingId: "gar-1", openingKind: "door", doorMechanism: "garage", offsetM: 1.5, widthM: 4.8, heightM: 1.8, sillHeightM: 0, heightUnverified: true },
          ],
        },
        {
          scopeKey: key,
          proposalId: "design-ext-s",
          levelId: "level-1",
          start: [12, 8],
          end: [0, 8],
          heightM: 2.59,
          assembly: { profile: "brick-veneer-timber", thicknessMm: 240, exteriorSide: "left" },
          openings: [
            { openingId: "entry-1", openingKind: "door", doorMechanism: "swing", offsetM: 5.0, widthM: 1.0, heightM: 2.1, sillHeightM: 0 },
          ],
        },
        {
          scopeKey: key,
          proposalId: "design-ext-w",
          levelId: "level-1",
          start: [0, 8],
          end: [0, 0],
          heightM: 2.59,
          assembly: { profile: "brick-veneer-timber", thicknessMm: 240, exteriorSide: "left" },
          openings: [],
        },
        {
          scopeKey: key,
          proposalId: "design-party-1",
          levelId: "level-1",
          start: [6, 0],
          end: [6, 8],
          heightM: 2.59,
          assembly: { profile: "blockwork", thicknessMm: 190, exteriorSide: "left" },
          openings: [],
        },
        {
          scopeKey: key,
          proposalId: "design-int-1",
          levelId: "level-1",
          start: [0, 4],
          end: [6, 4],
          heightM: 2.59,
          assembly: { profile: "internal-timber", thicknessMm: 116, exteriorSide: "left" },
          openings: [
            { openingId: "cs-1", openingKind: "door", doorMechanism: "cavity", offsetM: 2.2, widthM: 0.87, heightM: 2.1, sillHeightM: 0 },
          ],
        },
        {
          scopeKey: key,
          proposalId: "design-int-2",
          levelId: "level-1",
          start: [6, 4],
          end: [12, 4],
          heightM: 2.59,
          assembly: { profile: "internal-timber", thicknessMm: 116, exteriorSide: "left" },
          openings: [
            { openingId: "sw-1", openingKind: "door", doorMechanism: "swing", offsetM: 1.0, widthM: 0.87, heightM: 2.1, sillHeightM: 0 },
          ],
        },
      ],
      ceilings: [
        {
          scopeKey: key,
          proposalId: "design-ceiling-living",
          levelId: "level-1",
          start: [0.14, 0.14],
          end: [5.86, 7.86],
          heightM: 2.59,
          polygon: lShapedPoly,
        },
        {
          scopeKey: key,
          proposalId: "design-ceiling-bed1",
          levelId: "level-1",
          start: [6.14, 0.14],
          end: [11.86, 3.86],
          heightM: 2.59,
          polygon: [[6.14, 0.14], [11.86, 0.14], [11.86, 3.86], [6.14, 3.86]],
        },
        {
          scopeKey: key,
          proposalId: "design-ceiling-garage",
          levelId: "level-1",
          start: [6.14, 4.14],
          end: [11.86, 7.86],
          heightM: 2.59,
          polygon: [[6.14, 4.14], [11.86, 4.14], [11.86, 7.86], [6.14, 7.86]],
        },
      ],
    },
    services: [],
    slabs: [{ id: "slab-1", kind: "house", levelId: "level-1", x: 0, z: 0, widthM: 12, depthM: 8, topM: 0, thicknessMm: 100, finish: "plain" }],
    shell: { roof: "gable", pitchDeg: 22.5, slabMm: 100, slabEnabled: true },
    history: [],
    future: [],
    catalogue: { items: [], history: [], future: [] },
  };

  const manifestSnapshot = JSON.stringify(manifest);
  const restored = restoreVrReview(manifest, designCopy);
  assert.equal(restored.build.walls.length, 7);
  assert.equal(restored.build.walls.find(w => w.proposalId === "design-ext-e").openings[0].doorMechanism, "garage");
  assert.equal(restored.build.walls.find(w => w.proposalId === "design-ext-e").openings[0].heightUnverified, true);
  assert.equal(restored.build.ceilings.length, 3);
  assert.equal(restored.shell?.roof, "gable");
  assert.equal(restored.shell?.pitchDeg, 22.5);

  const regions = subdivideFloorRegions(restored.build.ceilings, restored.build.walls);
  assert.ok(regions.length >= 3);
  const slabTop = [[0, 0, 0], [12, 0, 0], [12, 0, 8], [0, 0, 0], [12, 0, 8], [0, 0, 8]];
  for (const region of regions) {
    assert.ok(roomFloorVertices(slabTop, region).length >= 6);
  }

  const baseTakeoff = vrDraftTakeoff(restored.build);
  const baseCost = Number(localIndicativeWallCost(baseTakeoff, "150").replace(/[^0-9.]/g, ""));
  assert.ok(baseTakeoff.wallNetFaceM2 > 100);
  assert.ok(baseTakeoff.ceilingCandidateM2 > 70 && baseTakeoff.ceilingCandidateM2 < 85);
  assert.ok(baseCost > 15000);

  // Move internal partition and confirm instant wall-area + cost update, undo/redo, and save/reopen.
  const intWall = restored.build.walls.find(w => w.proposalId === "design-int-2");
  assert.ok(intWall);
  const sizes = { wallHeightM: 2.59, widthM: 0.87, heightM: 2.1 };
  const edited = updateBuild(
    restored.build,
    { kind: "adjust", previous: intWall, wall: { ...intWall, start: [6, 4.5], end: [12, 4.5], heightM: 2.8 } },
    key,
    "level-1",
    sizes,
  );
  const editedTakeoff = vrDraftTakeoff(edited);
  const editedCost = Number(localIndicativeWallCost(editedTakeoff, "150").replace(/[^0-9.]/g, ""));
  assert.ok(editedTakeoff.wallNetFaceM2 > baseTakeoff.wallNetFaceM2);
  assert.ok(editedCost > baseCost);

  const undone = updateBuild(edited, { kind: "undo" }, key, "level-1", sizes);
  assert.equal(vrDraftTakeoff(undone).wallNetFaceM2, baseTakeoff.wallNetFaceM2);
  const redone = updateBuild(undone, { kind: "redo" }, key, "level-1", sizes);
  assert.equal(vrDraftTakeoff(redone).wallNetFaceM2, editedTakeoff.wallNetFaceM2);

  const saved = JSON.parse(saveVrReview(manifest, redone, restored.itemDraft, undefined, restored.slabs, restored.shell));
  const reopened = restoreVrReview(manifest, saved);
  assert.equal(reopened.build.walls.length, 7);
  assert.equal(reopened.build.walls.find(w => w.proposalId === "design-ext-e").openings[0].heightUnverified, true);
  assert.equal(reopened.build.ceilings.length, 3);
  assert.equal(JSON.stringify(manifest), manifestSnapshot);
});
