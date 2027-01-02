import {Fragment,jsx as one,jsxs as many} from "react/jsx-runtime";
import {inLocalWords} from "./words";
export {Fragment};
export const jsx:typeof one=(type,props,key)=>one(type,inLocalWords(type,props as Record<string,unknown>),key);
export const jsxs:typeof many=(type,props,key)=>many(type,inLocalWords(type,props as Record<string,unknown>),key);
