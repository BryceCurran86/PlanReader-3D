import assert from "node:assert/strict";
import test from "node:test";
import {
  MAX_DRAFT_WALLS,
  MAX_POLYGON_VERTICES,
  updateBuild,
} from "../src/buildPlacement.ts";
import { outlineArea } from "../src/localOutline.ts";
import { roomFloorVertices, subdivideFloorRegions } from "../src/roomFloorRegions.ts";
import { scopeKey } from "../src/reviewDraft.ts";
import { isSceneManifest } from "../src/types.ts";
import { restoreVrReview, saveVrReview } from "../src/vrDraftSave.ts";
import { localIndicativeWallCost, vrDraftTakeoff } from "../src/vrDraftTakeoff.ts";

function makeFullHouseScene(wallCount = 60) {
  const objects = [];
  for (let i = 0; i < wallCount; i++) {
    objects.push({
      objectId: `wall-${i + 1}`,
      canonicalObjectId: null,
      objectType: "wall",
      levelId: "level-1",
      objectRevision: "r1",
      authority: "review",
      renderState: "review",
      geometry: { kind: "wallLine", start: [0, i * 0.5], end: [4, i * 0.5] },
      dimensions: { lengthM: 4 },
      source: {
        sourceFileId: null,
        page: 3,
        sheet: "page-3",
        sourceRegion: null,
        originalGeometryRef: `source-native:wall-${i + 1}`,
        currentGeometryRef: `wall-${i + 1}`,
      },
      quantityLinks: [],
      unresolvedIssues: ["canonical_identity_unresolved"],
      canEdit: false,
    });
  }
  return {
    schemaVersion: "1.0.0",
    scope: {
      workspaceId: "3",
      projectId: "FULL-HOUSE-TEST",
      documentId: "3",
      revisionId: "document-sha256:" + "a".repeat(64),
      snapshotId: "unverified-workspace-review:" + "b".repeat(64),
      sourceSha256: "a".repeat(64),
      modelRevision: 0,
    },
    coordinateSystem: {
      unit: "metres",
      sourceToModelTransform: null,
      renderOrigin: [0, 0, 0],
    },
    readOnly: true,
    objects,
    commercialQuantityPublicationAllowed: false,
  };
}

test("scalable geometry caps support full multi-room house (>25 walls, >25 polygon vertices)", () => {
  assert.ok(MAX_DRAFT_WALLS >= 500);
  assert.ok(MAX_POLYGON_VERTICES >= 128);

  const scene = makeFullHouseScene(60);
  assert.equal(isSceneManifest(scene), true);
  const key = scopeKey(scene);

  // Build 40-vertex irregular non-self-intersecting polygon (exceeds legacy 25-vertex cap).
  const poly40 = [];
  for (let i = 0; i < 40; i++) {
    const angle = (2 * Math.PI * i) / 40;
    const r = i % 2 === 0 ? 5.0 : 4.2;
    poly40.push([Number((6 + r * Math.cos(angle)).toFixed(3)), Number((6 + r * Math.sin(angle)).toFixed(3))]);
  }
  assert.ok(outlineArea(poly40) > 40);

  const walls = Array.from({ length: 60 }, (_, i) => ({
    scopeKey: key,
    proposalId: `design-wall-${i + 1}`,
    levelId: "level-1",
    start: [0, Number((i * 0.5).toFixed(2))],
    end: [4, Number((i * 0.5).toFixed(2))],
    heightM: 2.7,
    assembly: { profile: i < 10 ? "external-timber" : "internal-timber", thicknessMm: i < 10 ? 140 : 116, exteriorSide: "left" },
    openings: i === 0 ? [{ openingId: "door-1", openingKind: "door", offsetM: 1.0, widthM: 0.9, heightM: 2.04, sillHeightM: 0 }] : [],
  }));
  const ceilings = [
    {
      scopeKey: key,
      proposalId: "design-ceiling-irregular-1",
      levelId: "level-1",
      start: [1, 1],
      end: [11, 11],
      heightM: 2.7,
      polygon: poly40,
    },
  ];
  const draftPayload = {
    format: "planreader-local-vr-review",
    schema: 1,
    previewOnly: true,
    commercialPublicationAllowed: false,
    source: { ...scene.scope },
    sourceKey: key,
    geometry: { walls, ceilings },
    services: [],
    slabs: [{ id: "slab-1", kind: "house", levelId: "level-1", x: 0, z: 0, widthM: 12, depthM: 30, topM: 0, thicknessMm: 100, finish: "plain" }],
    shell: { roof: "off", pitchDeg: 22, slabMm: 100, slabEnabled: true },
    history: [],
    future: [],
    catalogue: { items: [], history: [], future: [] },
  };

  const sceneSnapshot = JSON.stringify(scene);
  const restored = restoreVrReview(scene, draftPayload);
  assert.equal(restored.build.walls.length, 60);
  assert.equal(restored.build.ceilings.length, 1);
  assert.equal(restored.build.ceilings[0].polygon.length, 40);
  assert.equal(restored.slabs.length, 1);

  // Triangulate floor regions & compute instant takeoff on the restored real-scale house.
  const regions = subdivideFloorRegions(restored.build.ceilings, restored.build.walls);
  assert.ok(regions.length >= 1);
  const slabTop = [[0, 0, 0], [20, 0, 0], [20, 0, 20], [0, 0, 0], [20, 0, 20], [0, 0, 20]];
  const floorVerts = roomFloorVertices(slabTop, regions[0]);
  assert.ok(floorVerts.length >= 9);

  const beforeTakeoff = vrDraftTakeoff(restored.build);
  assert.ok(beforeTakeoff.wallNetFaceM2 > 600);
  // Irregular 40-vertex star polygon area (~66 m2) must be smaller than its 10x10=100 m2 bbox.
  assert.ok(beforeTakeoff.ceilingCandidateM2 > 40 && beforeTakeoff.ceilingCandidateM2 < 90);
  const beforeCost = Number(localIndicativeWallCost(beforeTakeoff, "150").replace(/[^0-9.]/g, ""));
  assert.ok(beforeCost > 90000);

  // Edit a wall in the local design copy -> takeoff & instant cost change, immutable source scene untouched.
  const wall0 = restored.build.walls[0];
  const sizes = { wallHeightM: 2.7, widthM: 0.9, heightM: 2.04 };
  const edited = updateBuild(
    restored.build,
    { kind: "adjust", previous: wall0, wall: { ...wall0, end: [6, 0] } },
    key,
    "level-1",
    sizes,
  );
  const afterTakeoff = vrDraftTakeoff(edited);
  assert.ok(afterTakeoff.wallNetFaceM2 > beforeTakeoff.wallNetFaceM2);
  const afterCost = Number(localIndicativeWallCost(afterTakeoff, "150").replace(/[^0-9.]/g, ""));
  assert.ok(afterCost > beforeCost);
  assert.equal(JSON.stringify(scene), sceneSnapshot);

  // Undo & redo preserve full 60-wall state cleanly.
  const undone = updateBuild(edited, { kind: "undo" }, key, "level-1", sizes);
  assert.equal(vrDraftTakeoff(undone).wallNetFaceM2, beforeTakeoff.wallNetFaceM2);
  const redone = updateBuild(undone, { kind: "redo" }, key, "level-1", sizes);
  assert.equal(vrDraftTakeoff(redone).wallNetFaceM2, afterTakeoff.wallNetFaceM2);

  // Save and reopen roundtrip preserves all 60 walls and 40-vertex irregular ceiling.
  const saved = JSON.parse(saveVrReview(scene, edited, restored.itemDraft, undefined, restored.slabs, restored.shell));
  const reopened = restoreVrReview(scene, saved);
  assert.equal(reopened.build.walls.length, 60);
  assert.equal(reopened.build.ceilings[0].polygon.length, 40);

  // Stale/tampered sourceSha256 is still rejected fail-closed.
  const wrongShaScene = { ...scene, scope: { ...scene.scope, sourceSha256: "f".repeat(64) } };
  assert.throws(() => restoreVrReview(wrongShaScene, saved));
});
