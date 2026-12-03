import test from "node:test";
import assert from "node:assert/strict";
import {scaledDraftPointer} from "../src/buildScene.ts";
test("pointer sensitivity scales displacement around original grab point",()=>{
 assert.deepEqual(scaledDraftPointer([4,6],[5,8],1),[5,8]);
 assert.deepEqual(scaledDraftPointer([4,6],[5,8],.25),[4.25,6.5]);
 assert.deepEqual(scaledDraftPointer([4,6],[5,8],3),[7,12]);
 assert.deepEqual(scaledDraftPointer([4,6],[4,6],5),[4,6]);
 assert.deepEqual(scaledDraftPointer([4,6],[5,8],NaN),[5,8]);
 assert.deepEqual(scaledDraftPointer([4,6],[5,8],100),[9,16]);
});
