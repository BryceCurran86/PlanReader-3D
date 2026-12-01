/** Distances are in metres along the same normalized view ray. Unknown or
 * invalid candidates never win, and a nearer visible noneditable surface
 * blocks selection behind it. A coincident surface wins over a slab. */
export function chooseVisibleObject<T>(
 candidates:readonly {distance:number;target:T;priority:number}[],
 obstruction:number,maxDistance:number,tolerance=.002,
):T|null{
 if(!Number.isFinite(maxDistance)||maxDistance<=0||Number.isNaN(obstruction)||obstruction<0)return null;
 const valid=candidates.filter(c=>Number.isFinite(c.distance)&&c.distance>=0&&c.distance<=maxDistance&&c.distance<=obstruction+tolerance);
 if(!valid.length)return null;
 const nearest=Math.min(...valid.map(c=>c.distance));
 return valid.filter(c=>c.distance<=nearest+tolerance).sort((a,b)=>a.priority-b.priority||a.distance-b.distance)[0].target;
}
