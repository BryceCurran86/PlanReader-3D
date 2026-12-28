import assert from "node:assert/strict";
import { createServer } from "node:http";
import { readFile } from "node:fs/promises";
import { resolve, sep } from "node:path";
import { chromium } from "playwright";

const dist = resolve("dist");
const mime = { html: "text/html", js: "text/javascript", css: "text/css", json: "application/json", jpg: "image/jpeg", hdr: "application/octet-stream" };
const server = createServer(async (request, response) => {
  try {
    const path = new URL(request.url, "http://localhost").pathname;
    const file = resolve(dist, "." + (path === "/" ? "/index.html" : path));
    if (!file.startsWith(dist + sep)) throw new Error("Outside build");
    const content = await readFile(file);
    response.writeHead(200, { "Content-Type": mime[file.split(".").at(-1)] ?? "application/octet-stream" });
    response.end(content);
  } catch {
    response.writeHead(404).end();
  }
});
await new Promise(resolve => server.listen(0, "127.0.0.1", resolve));

let browser;
try {
  browser = await chromium.launch({
    ...(process.env.PLANREADER_TEST_CHROMIUM
      ? { executablePath: process.env.PLANREADER_TEST_CHROMIUM }
      : { channel: "chrome" }),
    headless: true,
    args: ["--use-angle=swiftshader", "--enable-unsafe-swiftshader"],
  });
  const page = await browser.newPage({ viewport: { width: 1280, height: 900 } });
  page.setDefaultTimeout(12000);
  const errors = [],assetErrors=[],externalRequests=[];
  page.on("pageerror", error => errors.push(error.message));
  page.on("console", message=>{if(message.type()==="error"&&/Local architectural HDR unavailable|Missing local photographic asset|Local photographic map unavailable/.test(message.text()))assetErrors.push(message.text());});
  page.on("request", request=>{if(/^https?:/.test(request.url())&&!request.url().startsWith("http://127.0.0.1:"))externalRequests.push(request.url());});
  await page.goto("http://127.0.0.1:" + server.address().port);
  const canvas = page.locator(".viewport canvas");
  await page.locator(".header-state").getByText("Editable starter house", {exact:true}).waitFor({state:"attached"});
  // Toolboxes open from the bar or by their own key.
  const openBox=name=>page.locator(".toolbox-bar").getByRole("button",{name:new RegExp(name+"$")}).click();
  await canvas.waitFor();
  await page.waitForFunction(()=>document.querySelector(".viewport canvas")?.dataset.architecturalEnvironment==="loaded",{},{timeout:30000});
  const photoFiles=await page.evaluate(async()=>{
    const manifest=await (await fetch("/architectural-assets/manifest.json")).json();
    const files=Object.entries(manifest.files);const decoded=[];
    for(const [name,info] of files){if(name.endsWith(".jpg")){const image=new Image();image.src="/architectural-assets/"+name;await image.decode();decoded.push({name,width:image.naturalWidth,height:image.naturalHeight});}}
    return {count:files.length,decoded};
  });
  // Check the exact published asset contract rather than the obsolete 13-file inventory.
  const expectedPhotos=["wood-colour","wood-normal","wood-rough","plaster-normal","plaster-rough","grass-colour","tile-colour","tile-normal","fabric-colour","fabric-normal","concrete-colour","brick-colour","brick-normal","brick-rough","concrete-normal","concrete-rough","block-colour","block-normal","block-rough","cladding-colour","cladding-normal","cladding-rough","plywood-colour","plywood-normal","plywood-rough","plaster-colour","vinyl-colour","vinyl-normal","vinyl-rough"].map(name=>name+".jpg").sort();
  assert.equal(photoFiles.count,expectedPhotos.length+1,"All photographic maps plus HDR must be packaged");
  assert.equal(photoFiles.decoded.length,expectedPhotos.length);
  assert.deepEqual(photoFiles.decoded.map(f=>f.name).sort(),expectedPhotos,"Every packaged photographic map must be present and decodable");
  // Verify the real renderer's material loader consumed the photos, not merely that URLs decode.
  await page.waitForFunction(()=>["wood-colour","wood-normal","wood-rough","plaster-normal","plaster-rough","grass-colour","concrete-colour"].every(name=>document.documentElement.getAttribute("data-photo-"+name)==="loaded"),undefined,{timeout:30000});
  assert.ok(photoFiles.decoded.every(f=>f.width>=512&&f.height>=512),"Photographic maps must decode at useful resolution");
  // Automatic subdivision increases the seven original wall segments at real
  // room junctions; the starter must still expose all four editable ceilings.
  const starterWalls=page.locator(".build-tools").getByText(/^Draft walls \(\d+\)$/);
  await starterWalls.waitFor();
  const starterCount=Number((await starterWalls.textContent()).match(/\((\d+)\)/)[1]);
  assert.ok(starterCount>7,"Starter must subdivide physical room junctions");
  const selection=page.locator("#selected-draft-object");
  // Distinct sibling panel keys must survive repeated selection updates.
  const outlinePanels=page.locator("details > summary").filter({hasText:/^Irregular local footprint/});
  const finishPanels=page.locator("details > summary").filter({hasText:/^Custom floor coverings\b/});
  assert.equal(await outlinePanels.count(),1,"One active-level footprint editor");
  assert.equal(await finishPanels.count(),1,"One active-level floor finish editor");
  for(let i=0;i<8;i++){
    await selection.selectOption("living-ceiling");
    await selection.selectOption("");
    assert.equal(await outlinePanels.count(),1,"Selection changes must not duplicate footprint editors");
    assert.equal(await finishPanels.count(),1,"Selection changes must not duplicate floor finish editors");
  }
  assert.equal(await selection.locator("option").count(),starterCount+5,"All subdivided walls and four ceilings are selectable");
  for(const id of ["living-ceiling","bedroom-one-ceiling","bedroom-two-ceiling","bath-ceiling"])
    assert.equal(await selection.locator('option[value="'+id+'"]').count(),1,"Every original room ceiling remains selectable");
  await selection.selectOption("living-ceiling");
  await page.getByLabel("Selected ceiling height (mm)",{exact:true}).fill("2600");
  await page.getByLabel("Selected ceiling height (mm)",{exact:true}).press("Tab");
  await selection.selectOption("");
  await selection.selectOption("living-ceiling");
  assert.equal(await page.getByLabel("Selected ceiling height (mm)",{exact:true}).inputValue(),"2600","Ceiling height must persist when reselected");
  const returnGeometry = page.getByRole("button", {name:"Return to original geometry", exact:true});
  await returnGeometry.click();
  const geometryHeight=page.getByLabel("Selected ceiling height (mm)", {exact:true});
  assert.notEqual(await geometryHeight.inputValue(),"2600","Selected ceiling restoration must restore only its geometry");
  await page.locator(".build-tools").getByRole("button", { name: "Undo", exact: true }).click();
  assert.equal(await geometryHeight.inputValue(),"2600","Undo must return the edited ceiling");

  const resetStarter = page.getByRole("button", { name: "Reset starter house…", exact: true });
  const ceilingHeight = page.getByLabel("Selected ceiling height (mm)", { exact: true });
  page.once("dialog", dialog => dialog.dismiss());
  await resetStarter.click();
  assert.equal(await ceilingHeight.inputValue(), "2600", "Cancelling must preserve the edited house");
  page.once("dialog", dialog => dialog.accept());
  await resetStarter.click();
  await selection.selectOption("living-ceiling");
  const originalHeight = await ceilingHeight.inputValue();
  assert.notEqual(originalHeight, "2600", "Confirming must restore the original ceiling");
  await page.locator(".build-tools").getByRole("button", { name: "Undo", exact: true }).click();
  await selection.selectOption("living-ceiling");
  assert.equal(await ceilingHeight.inputValue(), "2600", "One undo must restore the edited house");
  await page.locator(".build-tools").getByRole("button", { name: "Redo", exact: true }).click();
  await selection.selectOption("living-ceiling");
  assert.equal(await ceilingHeight.inputValue(), originalHeight, "Redo must restore the original house");
  // Exercise the actual shared shell history on the integrated trial build.
  const shellPanel=page.locator("details").filter({has:page.locator("summary").getByText("Roof details",{exact:true})});
  await openBox("Roof");
  await shellPanel.locator(":scope > summary").click();
  const pitch=shellPanel.getByLabel("Roof pitch (degrees)",{exact:true});
  const thickness=shellPanel.getByLabel("Slab thickness (mm)",{exact:true});
  const priorPitch=await pitch.inputValue(),priorSlab=await thickness.inputValue();
  const nextPitch=String(Number(priorPitch)===35?30:35),nextSlab=String(Number(priorSlab)===150?175:150);
  await pitch.fill(nextPitch);
  assert.equal(await pitch.inputValue(),nextPitch);
  await thickness.fill(nextSlab);
  assert.equal(await thickness.inputValue(),nextSlab);
  const shellUndo=page.locator(".build-tools").getByRole("button",{name:"Undo",exact:true});
  const shellRedo=page.locator(".build-tools").getByRole("button",{name:"Redo",exact:true});
  assert.equal(await shellUndo.getAttribute("title"),"Undo roof and main slab (Ctrl+Z)");
  await shellUndo.click();
  assert.equal(await thickness.inputValue(),priorSlab,"Undo must restore the actual slab setting");
  assert.equal(await pitch.inputValue(),nextPitch,"Slab undo must retain the roof edit");
  await shellUndo.click();
  assert.equal(await pitch.inputValue(),priorPitch,"Roof undo must restore pitch");
  await shellRedo.click();
  assert.equal(await pitch.inputValue(),nextPitch);
  await shellRedo.click();
  assert.equal(await thickness.inputValue(),nextSlab);
  await shellUndo.click();
  await shellUndo.click();
  await shellPanel.locator(":scope > summary").click();
  await openBox("Items");
  const starterSchedule=page.locator("#item-catalogue .catalogue-schedule");
  await starterSchedule.locator(":scope > summary").click();
  await starterSchedule.getByText("Individual placements", {exact:true}).click();
  const island=starterSchedule.locator("details li").filter({hasText:"Kitchen island 1600 mm · Pale oak"});
  const restoreIsland=island.getByRole("button", {name:"Return fitting to original", exact:true});
  assert.equal(await restoreIsland.count(),0,"An unchanged starter fitting needs no restore");
  await island.getByRole("button", {name:"X +100 mm", exact:true}).click();
  await restoreIsland.waitFor();
  await restoreIsland.click();
  await restoreIsland.waitFor({state:"hidden"});
  await page.locator("#item-catalogue").getByRole("button", {name:"Undo item placement", exact:true}).click();
  await restoreIsland.waitFor();
  await page.locator("#item-catalogue").getByRole("button", {name:"Undo item placement", exact:true}).click();
  await restoreIsland.waitFor({state:"hidden"});
  await openBox("Walls");
  await page.getByRole("button",{name:"Plan and files",exact:true}).click();
  await canvas.evaluate(element=>{window.starterCanvas=element;});
  await page.getByRole("button", { name: "Open example", exact: true }).click();
  try{await page.locator(".header-state").getByText("Example plan",{exact:true}).waitFor({state:"attached",timeout:40000});}
  catch(error){console.error("Example transition diagnostics",JSON.stringify({errors,assetErrors,header:await page.locator(".header-state").textContent(),alerts:await page.getByRole("alert").allTextContents()}));throw error;}
  await page.waitForFunction(()=>!window.starterCanvas.isConnected);
  await canvas.waitFor();
  const layoutClear = () => page.evaluate(() => {
    const canvas = document.querySelector(".viewport canvas");
    const bar = document.querySelector(".build-tools");
    return canvas.offsetHeight >= 315 &&
      bar.getBoundingClientRect().bottom <= canvas.getBoundingClientRect().top + 1;
  });
  assert.equal(await layoutClear(), true, "The editing toolbar must leave the canvas clear");
  await canvas.evaluate(element => { window.testCanvas = element; });

  const view = page.locator(".tool-strip");
  const tools = page.locator(".build-tools");
  const button = (area, name) => area.getByRole("button", { name, exact: true });
  await openBox("View");
  await button(view, "Top 3D").click();
  await page.keyboard.press("1");
  await button(tools, "Wall").click();
  await page.evaluate(() => new Promise(resolve => requestAnimationFrame(() => requestAnimationFrame(resolve))));
  await canvas.scrollIntoViewIfNeeded();
  await page.evaluate(() => new Promise(resolve => requestAnimationFrame(() => requestAnimationFrame(resolve))));
  const box = await canvas.boundingBox();
  for (const part of [0.40, 0.56]) await page.mouse.click(box.x + box.width * part, box.y + box.height / 2);
  const walls = tools.getByText("Draft walls (1)", { exact: true });
  await walls.waitFor();
  await page.keyboard.press("Control+z");
  await walls.waitFor({ state: "hidden" });
  await page.keyboard.press("Control+Shift+z");
  await walls.waitFor();
  await button(tools,"Done").click();
  await openBox("Walls");
  await page.getByLabel("Pick",{exact:true}).selectOption("walls");
  const wallId=await selection.locator("option").nth(1).getAttribute("value");
  await selection.selectOption(wallId);
  const position=page.getByLabel("Selected draft position",{exact:true});
  const originalPosition=await position.textContent();
  const coordinates = originalPosition.match(/-?\d+/g).map(Number);
  assert.ok(Math.abs(coordinates[1]-coordinates[3])<=50,"Horizontal screen placement in Top 3D must follow the overhead camera from the first click");
  await canvas.scrollIntoViewIfNeeded();
  await page.evaluate(()=>new Promise(resolve=>requestAnimationFrame(()=>requestAnimationFrame(resolve))));
  const directBox=await canvas.boundingBox();
  await page.mouse.move(directBox.x+directBox.width*.48,directBox.y+directBox.height*.5);
  await page.mouse.down();
  await page.mouse.move(directBox.x+directBox.width*.48,directBox.y+directBox.height*.5+35,{steps:8});
  await page.mouse.up();
  await page.waitForFunction(({id,before})=>document.querySelector("#selected-draft-object")?.value===id&&document.querySelector('output[aria-label="Selected draft position"]')?.textContent!==before,{id:wallId,before:originalPosition});
  const movedPosition=await position.textContent();
  assert.notEqual(movedPosition,originalPosition,"Direct drag changes geometry, not just selection or camera");
  await canvas.focus();
  await page.keyboard.press("Control+z");
  await page.waitForFunction(before=>document.querySelector('output[aria-label="Selected draft position"]')?.textContent===before,originalPosition);
  await walls.waitFor();
  await page.keyboard.press("Control+Shift+z");
  await page.waitForFunction(after=>document.querySelector('output[aria-label="Selected draft position"]')?.textContent===after,movedPosition);
  await walls.waitFor();

  await openBox("Items");
  const catalogue = page.locator("#item-catalogue");
  await catalogue.getByRole("searchbox").fill("sliding door");
  const results = catalogue.locator(".catalogue-results button");
  await results.filter({ hasText: /sliding door/i }).first().click();
  await page.locator(".catalogue-instructions").waitFor();
  assert.equal(await tools.locator(".build-tool[aria-pressed=true]").count(), 0);
  await page.keyboard.press("Escape");
  await page.locator(".catalogue-instructions").waitFor({ state: "hidden" });

  await openBox("Check");
  const review = page.locator("#panel-review");
  await review.locator("#review-status").selectOption("verified");
  await review.getByText("No objects match the current filters.").waitFor();
  assert.equal(await canvas.evaluate(element => window.testCanvas === element && element.isConnected), true,
    "Source filters must preserve the existing canvas");
  await button(review, "Clear filters").click();

  assert.equal(await page.getByRole("button",{name:/resize footprint/i}).count(),0,"The outline follows the walls; there is nothing to resize by hand");
  // The nudge pad moves a picked wall by exactly the typed distance, on the pad and with Ctrl and an arrow.
  await openBox("Walls");
  await selection.selectOption(wallId);
  const nudge=page.locator(".nudge-card"),start=async()=>(await position.textContent()).match(/-?\d+/g).map(Number);
  await nudge.getByLabel("Nudge by (mm)").fill("137");
  const at=await start();
  await nudge.getByRole("button",{name:"Nudge down",exact:true}).click();
  await page.waitForFunction(before=>document.querySelector('output[aria-label="Selected draft position"]')?.textContent.match(/-?\d+/g).map(Number)[1]!==before,at[1]);
  assert.deepEqual((await start()).map((v,i)=>v-at[i]),[0,137,0,137]);
  await canvas.focus();
  await page.keyboard.press("Control+ArrowUp");
  await page.waitForFunction(before=>document.querySelector('output[aria-label="Selected draft position"]')?.textContent.match(/-?\d+/g).map(Number)[1]===before,at[1]);
  // Every key is listed, and any option can be found by name.
  await page.keyboard.press("?");
  await page.locator(".key-card").getByText("Turn your head left or right on the spot").waitFor();
  await page.keyboard.press("?");
  await page.keyboard.press("/");
  await page.locator(".find-option input").fill("roof pitch");
  await page.keyboard.press("Enter");
  await page.locator(".inspector-title").filter({hasText:/^Roof/}).waitFor();
  // Turning on the spot keeps your feet still: the wall you look at leaves, the canvas stays.
  await page.keyboard.press("f");
  await page.keyboard.down("ArrowRight");await page.waitForTimeout(300);await page.keyboard.up("ArrowRight");
  assert.equal(await canvas.evaluate(element=>window.testCanvas===element&&element.isConnected),true);
  await page.keyboard.press("t");
  // An odd-shaped slab from four corners and Enter.
  await openBox("Slabs");
  await button(view,"Draw any shape").click();
  await page.evaluate(()=>new Promise(resolve=>requestAnimationFrame(()=>requestAnimationFrame(resolve))));
  const ground=await canvas.boundingBox();
  for(const [x,y] of [[.1,.12],[.24,.12],[.24,.2],[.17,.2],[.17,.32],[.1,.32]]){await page.mouse.move(ground.x+ground.width*x,ground.y+ground.height*y);await page.waitForTimeout(80);await page.mouse.click(ground.x+ground.width*x,ground.y+ground.height*y);}
  await page.keyboard.press("Enter");
  await page.locator(".build-hint").getByText(/Slab added/).waitFor();
  await openBox("Framing");

  const stage=view.locator(".stage-select select");
  const board=view.locator("label").filter({hasText:/^Board/}).locator("select");
  for(const value of ["framing","rough-in","lock-up","insulation","set","undercoat","finished"]){
    await stage.selectOption(value);
    await page.evaluate(()=>new Promise(resolve=>requestAnimationFrame(()=>requestAnimationFrame(resolve))));
    assert.equal(await canvas.evaluate(element=>window.testCanvas===element&&element.isConnected),true,"Construction stages must preserve the existing 3D renderer");
  }
  await stage.selectOption("set");
  for(const value of ["wet-area","fire-rated","standard"]){
    await board.selectOption(value);
    await page.evaluate(()=>new Promise(resolve=>requestAnimationFrame(()=>requestAnimationFrame(resolve))));
    assert.equal(await board.inputValue(),value);
  }
  await stage.selectOption("finished");
  await page.setViewportSize({ width: 390, height: 844 });
  await page.waitForFunction(() => innerWidth === 390 && document.documentElement.scrollWidth <= 391);
  assert.equal(await layoutClear(), true, "The toolbar obscures the narrow-view canvas");
  await page.setViewportSize({width:1280,height:900});
  await openBox("Walls");
  await selection.selectOption(wallId);
  assert.equal(await selection.inputValue(),wallId);
  await openBox("View");
  await button(view,"Architectural plan (2D)").click();
  const plan=page.getByRole("region",{name:"Architectural plan preview"});
  await plan.waitFor();
  const image=plan.locator("canvas");
  await image.waitFor();
  await page.waitForFunction(()=>{
    const canvas=document.querySelector('canvas[aria-label="2D architectural plan drawing"]');
    return canvas?.getContext("2d")?.getImageData(0,0,1,1).data[3]===255;
  });
  const measurements = plan.getByLabel("Plan selection measurements");
  await measurements.waitFor();
  assert.match(await measurements.textContent(), /Wall \d+ mm long/, "2D must show the selected 3D wall");
  const beforePlanEdit = await position.textContent();
  await image.scrollIntoViewIfNeeded();
  // Grab the cyan selection handle drawn by the real plan renderer.
  const grab = await image.evaluate(element => {
    const {width, height} = element;
    const pixels = element.getContext("2d").getImageData(0, 0, width, height).data;
    let minX = width, minY = height, maxY = 0;
    const matches = (x,y) => {
      const i = (y * width + x) * 4;
      return pixels[i] === 8 && pixels[i+1] === 127 && pixels[i+2] === 140;
    };
    for (let y = 0; y < height; y++) for (let x = 0; x < width && x <= minX; x++) {
      if (!matches(x,y)) continue;
      if (x < minX) { minX = x; minY = y; maxY = y; }
      else { minY = Math.min(minY,y); maxY = Math.max(maxY,y); }
      break;
    }
    const box = element.getBoundingClientRect();
    return minX < width ? {x:box.x+(minX+4)/width*box.width,y:box.y+(minY+maxY)/2/height*box.height} : null;
  });
  assert.ok(grab, "Selected wall must be highlighted in 2D");
  await page.mouse.move(grab.x, grab.y);
  await page.mouse.down();
  await page.mouse.move(grab.x + 20, grab.y + 20, {steps:4});
  await page.waitForFunction(()=>document.querySelector('[aria-label="Plan selection measurements"]')?.dataset.preview==="true");
  await page.mouse.up();
  await page.waitForFunction(before=>document.querySelector('output[aria-label="Selected draft position"]')?.textContent!==before,beforePlanEdit);
  const afterPlanEdit = await position.textContent();
  await button(view,"Return to 3D").click();
  await plan.waitFor({state:"hidden"});
  await canvas.waitFor();
  assert.equal(await selection.inputValue(),wallId);
  assert.equal(await position.textContent(),afterPlanEdit,"The 3D editor must receive the geometry changed in plan view");
  assert.deepEqual(errors, [], "Browser runtime exceptions");
  assert.deepEqual(assetErrors, [], "Photographic assets must load without decoder errors");
  assert.deepEqual(externalRequests, [], "Runtime must not contact an external asset provider");
  console.log("Browser checks passed: plan opening, tool switching, drawing, undo/redo, filtering, nudging, key list, option search, slab drawing, construction stage/board switching, architectural plan and narrow layout.");
} finally {
  await browser?.close();
  server.closeAllConnections();
  server.close();
}
