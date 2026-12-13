// Browser-driven smoke, using an already authenticated admin tab.
// The Chrome/Edge debugger is local only. Never launch a browser with an exposed debugger.
const [target, port, head] = process.argv.slice(2);
if (!target || !/^\d+$/.test(port || "") || !/^[a-f0-9]{40}$/.test(head || ""))
  throw Error("Usage: node tools/verify_live_release.mjs URL DEBUG_PORT EXPECTED_HEAD");
const url = new URL(target);
if (!["http:", "https:"].includes(url.protocol) || url.username || url.password)
  throw Error("invalid target URL");
const pages = await (await fetch("http://127.0.0.1:" + port + "/json/list", {signal:AbortSignal.timeout(5000)})).json();
const matches = pages.filter(p => {
  try { const u = new URL(p.url); return p.type==="page" && u.origin===url.origin && u.pathname===url.pathname; }
  catch { return false; }
});
if (matches.length !== 1) throw Error("exactly one authenticated target tab required");
const wsUrl = new URL(matches[0].webSocketDebuggerUrl);
if (wsUrl.hostname !== "127.0.0.1" && wsUrl.hostname !== "localhost")
  throw Error("debugger must be loopback");
const ws = new WebSocket(wsUrl);
await new Promise((resolve,reject)=>{ws.onopen=resolve;ws.onerror=reject;});
let seq=0;
const pending=new Map();
ws.onmessage=e=>{const v=JSON.parse(e.data);if(pending.has(v.id)){pending.get(v.id)(v);pending.delete(v.id);}};
function call(method,params={}) {
  return new Promise((resolve,reject)=>{
    const id=++seq;
    const timeout=setTimeout(()=>{pending.delete(id);reject(Error("CDP timeout"));},5000);
    pending.set(id,v=>{clearTimeout(timeout);v.error?reject(Error(v.error.message)):resolve(v.result);});
    ws.send(JSON.stringify({id,method,params}));
  });
}
async function evaluate(expression) {
  const v=await call("Runtime.evaluate",{expression,returnByValue:true,awaitPromise:true});
  if(v.exceptionDetails)throw Error("browser evaluation failed");
  return v.result.value;
}
const read = `(() => {
  const codes=[...document.querySelectorAll("pre")].map(n=>{try{return JSON.parse(n.innerText)}catch{return null}});
  return {origin:location.origin,path:location.pathname,marker:document.body.innerText.includes("Release build: "+${JSON.stringify(head)}),
    receipt:codes.find(r=>r?.schema==="planreader-live-smoke-v1")||null,
    error:!!document.querySelector('[data-testid="stException"]')};
})()`;
try {
  const before=await evaluate(read);
  if(!before.marker || before.error || before.origin!==url.origin || before.path!==url.pathname)
    throw Error("target app revision/route unavailable or app error");
  const clicked=await evaluate(`(() => {
    const b=[...document.querySelectorAll("button")].filter(n=>n.innerText.trim()==="Run release acceptance smoke");
    if(b.length!==1||b[0].disabled)return false;b[0].click();return true;
  })()`);
  if(!clicked)throw Error("authenticated release smoke button unavailable");
  for(let i=0;i<60;i++){
    await new Promise(r=>setTimeout(r,500));
    const now=await evaluate(read);
    if(!now.marker || now.error || now.origin!==url.origin || now.path!==url.pathname)throw Error("app changed or failed");
    const r=now.receipt;
    if(!r||r.run_id===before.receipt?.run_id)continue;
    const checks=["floor_installation","independent_ceiling","builder_pricing"];
    if(r.head!==head||r.observed_head!==head||r.passed!==true||!r.run_id||
       !checks.every(k=>r.checks?.[k]?.passed===true))
      throw Error("live smoke failed: "+JSON.stringify(r));
    console.log(JSON.stringify(r));process.exitCode=0;break;
  }
  if(process.exitCode!==0)throw Error("fresh live smoke receipt missing");
} finally {ws.close();}
