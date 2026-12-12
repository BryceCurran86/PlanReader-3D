/** Four board widths by two board lengths. End joints are staggered by row
 * and the same sample coordinates drive diffuse, normal and roughness maps.
 * Tileable and bounded; decorative only, never a quantity layout. */
export const PLANK_ATLAS_COLUMNS=4, PLANK_ATLAS_LENGTHS=2;
export type PlankChannel="colour"|"normal"|"roughness"|"relief";
const wrap=(n:number,m:number)=>((n%m)+m)%m;
const byte=(n:number)=>Math.max(0,Math.min(255,Math.round(n)));
export function plankAtlasPixels(source:ArrayLike<number>,width:number,height:number,channel:PlankChannel,size=512){
 if(!Number.isInteger(width)||!Number.isInteger(height)||width<1||height<1||source.length!==width*height*4||!Number.isInteger(size)||size<16||size>512)throw new RangeError("Invalid plank atlas input");
 const data=new Uint8Array(size*size*4);
 const stagger=[0,.5,.25,.75],tones=[.96,1.025,.91,1.02,1.04,.95,1.01,.97];
 for(let y=0;y<size;y++)for(let x=0;x<size;x++){
  const u=(x+.5)/size*PLANK_ATLAS_COLUMNS,v=(y+.5)/size*PLANK_ATLAS_LENGTHS;
  const col=Math.floor(u),boardU=u-col,shift=v+stagger[col],row=wrap(Math.floor(shift),PLANK_ATLAS_LENGTHS),boardV=shift-Math.floor(shift);
  const id=col*PLANK_ATLAS_LENGTHS+row;
  const sx=Math.floor(wrap((boardU*.72+id*.137),1)*width),sy=Math.floor(wrap((boardV*.88+id*.217),1)*height);
  const i=(y*size+x)*4,j=(sy*width+sx)*4;
  const edgeU=Math.min(boardU,1-boardU),edgeV=Math.min(boardV,1-boardV);
  const jointU=edgeU<.012,jointV=edgeV<.004,bevelU=edgeU<.028,bevelV=edgeV<.009;
  const joint=jointU||jointV,bevel=bevelU||bevelV;
  if(channel==="normal"&&(joint||bevel)){
   const dx=jointU?0:bevelU?(boardU<.5?-0.30:.30):0,dy=jointV?0:bevelV?(boardV<.5?-0.30:.30):0;
   const len=Math.hypot(dx,dy,1);
   data[i]=byte(127.5*(1+dx/len));data[i+1]=byte(127.5*(1+dy/len));data[i+2]=byte(127.5*(1+1/len));
  }else for(let k=0;k<3;k++){
   const q=source[j+k];
   data[i+k]=channel==="colour"?byte(q*tones[id]*(joint?.62:bevel?.88:1)):channel==="roughness"?byte(joint?218:bevel?178:q+(id%4-1.5)*5):channel==="relief"?byte(joint?72:bevel?105:q):q;
  }
  data[i+3]=255;
 }
 return data;
}
