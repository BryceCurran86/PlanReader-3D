import {readFile,writeFile,mkdir,copyFile,readdir,rename,rm,chmod} from "node:fs/promises";
import {join,dirname} from "node:path";
import {fileURLToPath} from "node:url";
import {createHash} from "node:crypto";
import {execFileSync} from "node:child_process";
import sharp from "sharp";
import {plankAtlasPixels} from "../src/plankAtlas.ts";
const base=fileURLToPath(new URL("../",import.meta.url)),pub=join(base,"public"),root=join(pub,"compressed-assets");
const hash=b=>createHash("sha256").update(b).digest("hex"),version="uastc2-mips-v2";
const encoder=process.env.BASISU_PATH||join(base,"node_modules/basis_universal/bin",process.platform==="win32"?"basisu.exe":"basisu");
// npm's pinned Basis package does not retain the Unix executable bit.
// Repair only the bundled encoder, never chmod an arbitrary user override.
if(process.platform!=="win32"&&!process.env.BASISU_PATH)await chmod(encoder,0o755);
await mkdir(root,{recursive:true});await mkdir(join(pub,"basis"),{recursive:true});
for(const name of ["basis_transcoder.js","basis_transcoder.wasm"])await copyFile(join(base,"node_modules/three/examples/jsm/libs/basis",name),join(pub,"basis",name));
let old={};try{old=JSON.parse(await readFile(join(root,"manifest.json"),"utf8")).files;}catch{}
const files={};
async function encode(input,out,linear,transform){
 const bytes=await readFile(input),key=hash(Buffer.concat([bytes,Buffer.from(version+"|"+linear+"|"+transform)])),target=join(pub,out);
 const prior=files[out]??old[out];if(prior?.key===key){try{const b=await readFile(target);if(hash(b)===prior.sha256){files[out]=prior;return;}}catch{}}
 await mkdir(dirname(target),{recursive:true});
 const temp=target+".png",stage=target+".tmp.ktx2";
 let img=sharp(bytes).ensureAlpha();
 if(transform){
  const {data,info}=await img.raw().toBuffer({resolveWithObject:true});let pixels=new Uint8Array(data),w=info.width,h=info.height;
  if(transform.includes("neutral")){let mean=0;for(let i=0;i<pixels.length;i+=4)mean+=.2126*pixels[i]+.7152*pixels[i+1]+.0722*pixels[i+2];mean=Math.max(1,mean/(pixels.length/4));for(let i=0;i<pixels.length;i+=4){const v=.2126*pixels[i]+.7152*pixels[i+1]+.0722*pixels[i+2];pixels[i]=pixels[i+1]=pixels[i+2]=Math.max(0,Math.min(255,220+(v-mean)*.85));}}
  if(transform.includes("plank")){const channel=input.includes("normal")?"normal":input.includes("rough")?"roughness":"colour";pixels=plankAtlasPixels(pixels,w,h,channel,512);w=h=512;}
  img=sharp(pixels,{raw:{width:w,height:h,channels:4}}).flip();
 }
 try{
  await img.png().toFile(temp);
  execFileSync(encoder,["-ktx2","-uastc","-uastc_level","2","-mipmap","-max_threads","2",...(linear?["-linear"]:[]),"-file",temp,"-output_file",stage],{stdio:"pipe",timeout:120000});
  const b=await readFile(stage);if(b.length<80||b.subarray(0,12).toString("hex")!=="ab4b5458203230bb0d0a1a0a"||b.readUInt32LE(40)<2)throw Error("Invalid KTX2 mip chain "+out);
  await rename(stage,target);files[out]={key,sha256:hash(b),size:b.length,width:b.readUInt32LE(20),height:b.readUInt32LE(24),levels:b.readUInt32LE(40),linear};console.log("KTX2",out,b.length);
 }finally{await rm(temp,{force:true});await rm(stage,{force:true});}
}
const arch=join(pub,"architectural-assets");
for(const name of (await readdir(arch)).filter(n=>n.endsWith(".jpg")).sort()){
 const neutral=name.includes("colour")&&name!=="grass-colour.jpg";
 await encode(join(arch,name),"compressed-assets/"+name.replace(".jpg",".ktx2"),!name.includes("colour"),neutral?"neutral":"flip");
 if(name.startsWith("wood-"))await encode(join(arch,name),"compressed-assets/"+name.replace(".jpg","-plank.ktx2"),!name.includes("colour"),(neutral?"neutral-":"")+"plank");
}
const furniture=join(pub,"furniture-assets");
const manifest=JSON.parse(await readFile(join(furniture,"manifest.json"),"utf8"));
for(const id of Object.keys(manifest.models)){
 const dir=join(furniture,id),g=JSON.parse(await readFile(join(dir,"model.gltf"),"utf8"));
 const colour=new Set((g.materials??[]).flatMap(m=>[m.pbrMetallicRoughness?.baseColorTexture?.index,m.emissiveTexture?.index]).filter(Number.isInteger));
 for(let i=0;i<(g.textures??[]).length;i++){
  const t=g.textures[i],img=g.images[t.source],uri=img?.uri;if(!uri||!/^textures\/[a-zA-Z0-9_.-]+\.(jpg|jpeg|png)$/i.test(uri))throw Error("Unexpected model image "+id);
  const output=uri.replace(/\.[^.]+$/,colour.has(i)?"-srgb.ktx2":"-linear.ktx2");
  await encode(join(dir,uri),"furniture-assets/"+id+"/"+output,!colour.has(i),"");
  const source=g.images.push({uri:output,mimeType:"image/ktx2"})-1;
  t.extensions={...t.extensions,KHR_texture_basisu:{source}};
 }
 g.extensionsUsed=[...new Set([...(g.extensionsUsed??[]),"KHR_texture_basisu"])];
 await writeFile(join(dir,"compressed.gltf"),JSON.stringify(g));
}
await writeFile(join(root,"manifest.json"),JSON.stringify({version,files},null,2)+"\n");
console.log("Verified KTX2 assets",Object.keys(files).length,Object.values(files).reduce((n,f)=>n+f.size,0),"bytes");

