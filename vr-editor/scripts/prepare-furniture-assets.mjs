import {mkdir,readFile,writeFile,rename} from "node:fs/promises";
import {createHash} from "node:crypto";
import {fileURLToPath} from "node:url";
import {join,dirname} from "node:path";
const root=fileURLToPath(new URL("../public/furniture-assets/",import.meta.url));
const ids=["dining_chair_02","dining_table","coffee_table_round_01","sofa_03","modern_arm_chair_01","painted_wooden_nightstand","sofa_02","mid_century_lounge_chair","side_table_01"];
const hash=(kind,data)=>createHash(kind).update(data).digest("hex");
const fetchChecked=async(url)=>{
 const u=new URL(url);
 if(u.protocol!=="https:"||!["api.polyhaven.com","dl.polyhaven.org"].includes(u.hostname))throw Error("Unexpected provider origin");
 const response=await fetch(u,{headers:{"User-Agent":"PlanReader-VR-AssetBuild/1.0"},signal:AbortSignal.timeout(45000)});
 if(!response.ok)throw Error("Furniture asset request "+response.status);
 return response;
};
let previous={};
try{previous=JSON.parse(await readFile(join(root,"manifest.json"),"utf8")).models;}catch{}
const models={};
for(const id of ids){
 const dir=join(root,id);
 await mkdir(dir,{recursive:true});
 const old=previous[id];
 let valid=!!old&&old.license==="CC0-1.0";
 if(valid)for(const [name,m] of Object.entries(old.files)){
  try{const bytes=await readFile(join(dir,name));valid&&=bytes.length===m.size&&hash("sha256",bytes)===m.sha256;}catch{valid=false;}
 }
 if(valid){models[id]=old;continue;}
 const meta=await (await fetchChecked("https://api.polyhaven.com/files/"+id)).json();
 const main=meta.gltf?.["1k"]?.gltf;if(!main)throw Error("Missing glTF "+id);
 const files={"model.gltf":main,...main.include};
 const receipts={};
 let sum=0;
 for(const [name,m] of Object.entries(files)){
  if(!/^(?:textures\/)?[a-zA-Z0-9_.-]+$/.test(name)||name.includes("..")||!Number.isInteger(m.size)||m.size<=0||m.size>3_000_000||!(/^[a-f0-9]{32}$/i.test(m.md5)))throw Error("Unsafe or oversized asset "+name);
  sum+=m.size;if(sum>5_000_000)throw Error("Asset size limit "+id);
  const bytes=Buffer.from(await (await fetchChecked(m.url)).arrayBuffer());
  if(bytes.length!==m.size||hash("md5",bytes)!==m.md5.toLowerCase())throw Error("Asset checksum "+name);
  if(name==="model.gltf"){
   const gltf=JSON.parse(bytes.toString("utf8"));
   if(gltf.asset?.version!=="2.0"||[...(gltf.buffers??[]),...(gltf.images??[])].some(x=>x.uri&&!Object.hasOwn(files,x.uri)))throw Error("Unregistered model dependency");
  }
  const target=join(dir,name);await mkdir(dirname(target),{recursive:true});
  await writeFile(target+".tmp",bytes);await rename(target+".tmp",target);
  receipts[name]={size:bytes.length,sha256:hash("sha256",bytes),url:m.url,md5:m.md5};
 }
 models[id]={license:"CC0-1.0",source:"https://polyhaven.com/a/"+id,files:receipts};
 console.log("Prepared furniture",id,sum,"bytes");
}
await writeFile(join(root,"manifest.json"),JSON.stringify({schema:1,provider:"Poly Haven",models},null,2)+"\n");
console.log("Verified furniture assets",Object.keys(models).length);
