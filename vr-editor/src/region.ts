/** The country a house is for. The model stays in metres and every price as it was saved: only what is shown and typed follows the country.
 * For Australia, the default, every function here gives back exactly what it was given. */
export type Region={code:"AU"|"NZ"|"GB"|"CA"|"US";name:string;currency:string;symbol:string;tax:string;taxPercent:number;businessNumber:string;feet:boolean;letterPaper:boolean;locale:string;rooms:Record<string,string>};
const at=(code:Region["code"],name:string,currency:string,symbol:string,tax:string,taxPercent:number,businessNumber:string,locale:string,feet=false):Region=>({code,name,currency,symbol,tax,taxPercent,businessNumber,feet,letterPaper:feet,locale,rooms:{}});
export const REGIONS:readonly Region[]=[
 at("AU","Australia","AUD","$","GST",10,"ABN","en-AU"),
 at("NZ","New Zealand","NZD","$","GST",15,"NZBN","en-NZ"),
 at("GB","United Kingdom","GBP","£","VAT",20,"Company number","en-GB"),
 at("CA","Canada","CAD","$","GST/HST",0,"Business number","en-CA",true),
 at("US","United States","USD","$","sales tax",0,"EIN","en-US",true)];
let now:Region=REGIONS[0];
export const region=():Region=>now;
export const inAustralia=():boolean=>now.code==="AU";
export const locale=():string=>now.locale;
/** From the published house, or from the country picked for a practice house. Anything unknown is Australia. */
export function setRegion(value:unknown):Region{
 const given=(value&&typeof value==="object"?value:{code:value}) as Record<string,unknown>,known=REGIONS.find(r=>r.code===given.code)??REGIONS[0];
 const rooms:Record<string,string>={};
 if(given.rooms&&typeof given.rooms==="object")for(const [k,v] of Object.entries(given.rooms).slice(0,200))if(/^[A-Z][A-Z ./&'-]{0,39}$/.test(k)&&typeof v==="string"&&/^[\w ./&'-]{1,40}$/.test(v))rooms[k]=v;
 const tax=given.taxPercent;
 now=known.code==="AU"?REGIONS[0]:{...known,feet:typeof given.feet==="boolean"?given.feet:known.feet,rooms,taxPercent:typeof tax==="number"&&tax>=0&&tax<=100?tax:known.taxPercent};
 return now;
}

const part=(top:number,bottom:number):[number,number]=>{while(top&&top%2===0&&bottom>1){top/=2;bottom/=2;}return [top,bottom];};
/** 3810 is 12'-6". To the nearest sixteenth, as a tape reads. */
export function feetAndInches(mm:number):string{
 const all=Math.round(Math.abs(mm)/25.4*16),feet=Math.floor(all/192),inches=Math.floor(all%192/16),[top,bottom]=part(all%16,16);
 const inch=(inches||!top?String(inches):"")+(top?(inches?" ":"")+top+"/"+bottom:"")+'"';
 return (mm<0&&all?"-":"")+(feet?feet+"'-"+(inches||!top?inch:"0 "+inch):inch);
}
const UNIT:Record<string,number>={"'":304.8,ft:304.8,foot:304.8,feet:304.8,'"':25.4,in:25.4,inch:25.4,inches:25.4,mm:1,cm:10,m:1000};
const number=(s:string):number=>s.trim().split(/\s+/).reduce((sum,p)=>{const [a,b]=p.split("/");return sum+(b===undefined?Number(a):Number(a)/Number(b));},0);
/** What someone types for a size, in millimetres: 12'6", 12-6 1/2, 150", 14 ft, 2.4 m. A number alone is in `bare`. NaN when it is not a size. */
export function readLength(typed:string,bare:"ft"|"in"):number{
 let s=typed.trim().toLowerCase().replace(/[′’‘]/g,"'").replace(/[″”“]|''/g,'"').replace(/½/g," 1/2").replace(/¼/g," 1/4").replace(/¾/g," 3/4").replace(/,/g,"").replace(/\s+/g," ");
 const sign=s.startsWith("-")?-1:1;if(sign<0)s=s.slice(1).trim();
 const n="(\\d+(?:\\.\\d+)?(?: \\d+/\\d+)?|\\d*\\.\\d+|\\d+/\\d+)";
 let m=s.match(new RegExp("^"+n+"$"));if(m)return sign*number(m[1])*UNIT[bare];
 m=s.match(new RegExp("^"+n+" ?('|ft|foot|feet|\"|in|inch|inches|mm|cm|m)$"));if(m)return sign*number(m[1])*UNIT[m[2]];
 m=s.match(new RegExp("^(\\d+) ?(?:' ?-?|ft ?-?|foot|feet|-) ?"+n+" ?(?:\"|in|inch|inches)?$"));
 return m&&number(m[2])<12?sign*(Number(m[1])*304.8+number(m[2])*25.4):NaN;
}

/** A size on a drawing, where millimetres stand alone: 3810 or 12'-6". */
export const drawnSize=(mm:number):string=>now.feet?feetAndInches(mm):String(Math.round(mm));
const FEET_SCALES:Record<number,string>={12:`1"`,24:`1/2"`,48:`1/4"`,96:`1/8"`,192:`1/16"`};
/** 1:100, or 1/8" = 1'-0". */
export const drawnScale=(scale:number):string=>!now.feet?"1:"+scale:FEET_SCALES[scale]?FEET_SCALES[scale]+` = 1'-0"`:`1" = ${Math.round(scale/12)}'`;

const TO:Record<string,[string,number]>={"m²":["sq ft",10.763910417],m2:["sq ft",10.763910417],"m³":["cu yd",1.307950619],m3:["cu yd",1.307950619],lm:["lin ft",3.280839895],m:["ft",3.280839895]};
/** A quantity and its unit as the country measures them. */
export function measure(quantity:number,unit:string):[number,string]{const to=now.feet?TO[unit.trim().toLowerCase()]:undefined;return to?[quantity*to[1],to[0]]:[quantity,unit];}
type Line={quantity?:number;unit?:string;unit_rate?:number};
/** Priced lines in local units. What each line comes to does not change. */
export function localLines<T extends Line>(lines:readonly T[]):T[]{
 return now.feet?lines.map(l=>{const [by,unit]=measure(1,l.unit??"");return by===1?l:{...l,unit,quantity:Number(l.quantity??0)*by,unit_rate:Number(l.unit_rate??0)/by};}):[...lines];
}

const N="(?<![\\d.,#\\w])(-?\\d{1,3}(?:,\\d{3})+(?:\\.\\d+)?|-?\\d+(?:\\.\\d+)?)";
const SIZE=new RegExp(N+"(\\s?)(m²|m³|mm|lm|m2|m)(?![\\w²³/])","g"),TWO=/(?<![\d.,])(\d{1,3}(?:,\d{3})+|\d{2,5})\s*([x×])\s*(\d{1,3}(?:,\d{3})+|\d{2,5})\s?mm\b/g;
const CODE=/\s*\((?:NCC|BCA)(?: 20\d\d)?\)|(?<!Australian )\b(?:AS(?:\/NZS)?\s?\d{4}(?:\.\d+)*(?:[:-]\d{4})?|NCC(?: 20\d\d)?)\b/g;
const plain=(s:string)=>Number(s.replace(/,/g,""));
/** The editor's wording as the country says it. */
export function say(text:string):string{
 if(now.code==="AU"||!text)return text;
 if(now.tax!=="GST")text=text.replace(/\bGST\b(?!\/HST)/g,now.tax);
 text=text.replace(/\bABN\b/g,now.businessNumber).replace(/\bAUD\b/g,now.currency);
 if(now.symbol!=="$")text=text.replace(/(?<!A)\$(?=\s?-?[\d%])/g,now.symbol);
 // names of Australian paint and roofing ranges mean nothing elsewhere
 text=text.replace(/Australian (?=Colorbond|Finish)|\bAU (?=Finishes)| ?\(Laminex\/Polytec\)/g,"").replace(/Colorbond(?: Steel)?/g,"Steel").replace(/\bDulux(?=,)/g,"paint").replace(/\bDulux /g,"");
 if(now.code!=="NZ")text=text.replace(CODE,m=>/^\s*\(/.test(m)?"":"Australian "+m);
 if(now.feet)text=text.replace(TWO,(_,a,x,b)=>feetAndInches(plain(a))+" "+x+" "+feetAndInches(plain(b)))
  .replace(SIZE,(_,n,_gap,unit)=>{if(unit==="mm")return feetAndInches(plain(n));const [q,u]=measure(plain(n),unit);return q.toLocaleString("en-US",{minimumFractionDigits:1,maximumFractionDigits:1})+" "+u;});
 if(now.feet)text=text.replace(/\b(Width|Height|Sill|Ceiling) mm\b/g,"$1").replace(/\b([Ff]loor) m²/g,"$1 sq ft").replace(/\bin (?:mm|millimetres)\b/g,"in feet and inches").replace(/metric scale/g,"scale");
 for(const [known,own] of Object.entries(now.rooms))if(text.includes(known))text=text.replace(new RegExp("(?<![\\w])"+known.replace(/[.*+?^${}()|[\]\\]/g,"\\$&")+"(?![\\w])","g"),own);
 return text;
}
/** A printed page: its words, not its styles or its pictures. */
export function sayPage(html:string):string{
 if(now.code==="AU")return html;
 if(now.letterPaper)html=html.replace("size: A4","size: letter");
 const from=html.indexOf("</style>");
 return (html.slice(0,from).replace('lang="en-AU"',`lang="${now.locale}"`)+html.slice(from).replace(/>[^<]+</g,t=>say(t.replace(/&quot;/g,'"'))));
}
/** The words on an SVG drawing. */
export const sayDrawing=(svg:string):string=>now.code==="AU"?svg:svg.replace(/>[^<]+</g,t=>say(t.replace(/&quot;/g,'"')));
/** Words drawn onto signs and menus inside the 3D view. */
export function sayOnSigns():void{
 const proto=typeof CanvasRenderingContext2D==="undefined"?null:CanvasRenderingContext2D.prototype as CanvasRenderingContext2D&{said?:boolean};
 if(!proto||proto.said)return;
 proto.said=true;
 for(const name of ["fillText","strokeText"] as const){const draw=proto[name];proto[name]=function(this:CanvasRenderingContext2D,text:string,...at:[number,number,number?]){return draw.call(this,say(String(text)),...at);};}
 const size=proto.measureText;proto.measureText=function(text:string){return size.call(this,say(String(text)));};
}
