/** Distances are in metres along the same normalized view ray. Unknown or
 * invalid candidates never win, and a nearer visible noneditable surface
 * blocks selection behind it. A coincident surface wins over a slab. */
export function chooseVisibleObject<T>(
 candidates:readonly {distance:number;target:T;priority:number}[],
 obstruction:number,maxDistance:number,tolerance=.002,
):T|null{
 if(!Number.isFinite(maxDistance)||maxDistance<=0||Number.isNaN(obstruction)||obstruction<0||!Number.isFinite(tolerance)||tolerance<0)return null;
 const limit=Math.min(maxDistance,obstruction+tolerance);
 // Two linear scans avoid allocating/sorting hit arrays on repeated controller rays.
 // Anchor the tie window to the globally nearest eligible hit, not the current winner.
 let nearest=Infinity;
 for(const c of candidates){
  if(Number.isFinite(c.distance)&&c.distance>=0&&c.distance<=limit&&Number.isFinite(c.priority))nearest=Math.min(nearest,c.distance);
 }
 if(!Number.isFinite(nearest))return null;
 let best:typeof candidates[number]|undefined;
 for(const c of candidates){
  if(!Number.isFinite(c.distance)||c.distance<0||c.distance>limit||c.distance>nearest+tolerance||!Number.isFinite(c.priority))continue;
  if(!best||c.priority<best.priority||c.priority===best.priority&&c.distance<best.distance)best=c;
 }
 return best?.target??null;
}
