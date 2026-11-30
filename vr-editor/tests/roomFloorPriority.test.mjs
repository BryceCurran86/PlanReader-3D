import test from "node:test";
import assert from "node:assert/strict";
import {preferRoomFloor,localFloorFinishLift} from "../src/catalogueScene.ts";
test("room finish takes priority over nearby parent floor but not a closer wall or fitting",()=>{
 const parent={hostId:"draft-floor:ground",distance:1};
 const room={hostId:"draft-room-floor:living",distance:1.004};
 const wall={hostId:"draft-wall:wall",distance:.8};
 assert.equal(preferRoomFloor([parent,room]),room);
 assert.equal(preferRoomFloor([wall,parent,room]),wall);
 assert.equal(preferRoomFloor([parent,{...room,distance:1.1}]),parent);
 assert.equal(preferRoomFloor([]),undefined);
});
test("local room finish lift stays above the parent finish",()=>{
 assert.ok(localFloorFinishLift("draft-room-floor:living")>localFloorFinishLift("draft-floor:ground"));
 assert.ok(localFloorFinishLift("draft-room-floor:living")<=.003);
});
