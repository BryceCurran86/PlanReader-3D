import type {FootprintBounds} from "./footprintResize.ts";
function valid(b:FootprintBounds|null|undefined):b is FootprintBounds{
 return !!b&&[b.minX,b.maxX,b.minZ,b.maxZ].every(Number.isFinite)&&b.maxX>b.minX&&b.maxZ>b.minZ;
}
/** Presentation datum only: no translations of source walls, floors, marks
 * or registered site coordinates. Center on the displayed house, not (0,0).
 * Keep the full surrounding site visible without shifting that center. */
export function planPresentationFrame(house:FootprintBounds|null|undefined,site?:FootprintBounds|null){
 if(!valid(house))return null;
 const x=(house.minX+house.maxX)/2,z=(house.minZ+house.maxZ)/2;
 const width=house.maxX-house.minX,depth=house.maxZ-house.minZ;
 const extent=Math.max(width/2+3,depth/2+3,valid(site)?Math.max(Math.abs(site.minX-x),Math.abs(site.maxX-x),Math.abs(site.minZ-z),Math.abs(site.maxZ-z))+1:0);
 // Keep 1m grid pitch at normal house sizes, uniformly scale very large sites.
 const gridScale=Math.max(1,Math.ceil(extent/25));
 return {x,z,width,depth,gridScale,floorWidth:Math.max(20,2*extent),floorDepth:Math.max(20,2*extent),
  overviewHeight:Math.min(100,Math.max(5,Math.hypot(width,depth)*.65+3))};
}
