import {Fragment,jsxDEV as dev} from "react/jsx-dev-runtime";
import {inLocalWords} from "./words";
export {Fragment};
type Dev=(type:unknown,props:unknown,...rest:unknown[])=>unknown;
export const jsxDEV:Dev=(type,props,...rest)=>(dev as Dev)(type,inLocalWords(type,props as Record<string,unknown>),...rest);
