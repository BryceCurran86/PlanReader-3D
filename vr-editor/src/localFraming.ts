import {region} from "./region.ts";
/** How far apart timbers usually stand in each country, in metres, centre to centre. Something to look at and to start from: no engineer, span table or code has been asked. */
export type LocalFraming={stud:number;nogging:number;joist:number;truss:number};
const INCHES_16=.4064,INCHES_24=.6096,AMERICAN:LocalFraming={stud:INCHES_16,nogging:1.2192,joist:INCHES_16,truss:INCHES_24};
const USUAL:Record<ReturnType<typeof region>["code"],LocalFraming>={
 AU:{stud:.45,nogging:1.2,joist:.6,truss:.9},NZ:{stud:.6,nogging:.8,joist:.6,truss:.9},GB:{stud:.6,nogging:1.2,joist:.6,truss:.6},CA:AMERICAN,US:AMERICAN};
export const localFraming=():LocalFraming=>USUAL[region().code];
/** What the truss preview says about where its spacing came from. */
export const trussSpacingAuthority=():string=>`illustrative_${Math.round(localFraming().truss*1000)}mm_not_schedule`;
