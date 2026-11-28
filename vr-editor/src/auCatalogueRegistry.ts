/** Australian catalogue sources: reference ranges, not verified SKU imports.
 * Do not imply manufacturer endorsement, stock, exact colour or pricing.
 * Stable IDs are independent of display names. */
export type CatalogueSource={id:string;manufacturer:string;category:string;url:string;status:"reference-only";assetRights:"unconfirmed"};
const source=(id:string,manufacturer:string,category:string,url:string):CatalogueSource=>({id,manufacturer,category,url,status:"reference-only",assetRights:"unconfirmed"});
export const AU_CATALOGUE_SOURCES:readonly CatalogueSource[]=[
 source("colorbond","BlueScope COLORBOND","roofing","https://colorbond.com/colours"),
 source("lysaght","Lysaght","roofing","https://lysaght.com/"),
 source("monier","Monier","roof tiles","https://www.monier.com.au/"),
 source("bristile","Bristile","roof tiles","https://www.bristileroofing.com.au/"),
 source("dulux","Dulux","paint","https://www.dulux.com.au/specifier/colour/"),
 source("haymes","Haymes","paint","https://www.haymespaint.com.au/"),
 source("taubmans","Taubmans","paint","https://www.taubmans.com.au/"),
 source("wattyl","Wattyl","paint","https://www.wattyl.com.au/"),
 source("clipsal","Clipsal","electrical","https://www.clipsal.com/"),
 source("hager","Hager","electrical","https://hager.com/au/"),
 source("legrand","Legrand","electrical","https://www.legrand.com.au/"),
 source("phoenix","Phoenix Tapware","tapware","https://www.phoenixtapware.com.au/"),
 source("abi","ABI Interiors","tapware","https://www.abiinteriors.com.au/"),
 source("caroma","Caroma","bathroom","https://www.caroma.com.au/"),
 source("reece","Reece","plumbing","https://www.reece.com.au/"),
 source("karndean","Karndean","flooring","https://www.karndean.com/"),
 source("godfrey-hirst","Godfrey Hirst","flooring","https://www.godfreyhirst.com/"),
 source("beaumont","Beaumont Tiles","tiles","https://www.beaumont-tiles.com.au/"),
 source("verosol","Verosol","window coverings","https://verosol.com.au/"),
 source("luxaflex","Luxaflex","window coverings","https://www.luxaflex.com.au/"),
 source("bd","B&D","garage doors","https://www.bnd.com.au/"),
 source("steel-line","Steel-Line","garage doors","https://www.steel-line.com.au/"),
 source("polytec","Polytec","cabinetry","https://www.polytec.com.au/"),
 source("laminex","Laminex","cabinetry","https://www.laminex.com.au/"),
 source("capral","Capral","windows and doors","https://www.capral.com.au/"),
];
export type ReferenceColour={id:string;name:string;rgb:number;range:"classic"|"matt";sourceId:"colorbond";accuracy:"illustrative"};
const classic=[
 ["dover-white","Dover White",0xf9fbf1],["surfmist","Surfmist",0xe4e2d5],["evening-haze","Evening Haze",0xc5c2aa],["southerly","Southerly",0xd2d1cb],["dune","Dune",0xb1ada3],["paperbark","Paperbark",0xcabfa4],["classic-cream","Classic Cream",0xe9deb9],["shale-grey","Shale Grey",0xbdbfba],["bluegum","Bluegum",0x969799],["windspray","Windspray",0x888b8a],["gully","Gully",0x857e73],["jasper","Jasper",0x6d655b],["wallaby","Wallaby",0x77776f],["basalt","Basalt",0x6d7278],["woodland-grey","Woodland Grey",0x535851],["monument","Monument",0x35363a],["night-sky","Night Sky",0x252628],["ironstone","Ironstone",0x3e4654],["deep-ocean","Deep Ocean",0x364152],["cottage-green","Cottage Green",0x304c3c],["pale-eucalypt","Pale Eucalypt",0x7c846a],["manor-red","Manor Red",0x733f43]
] as const;
const matt=[["surfmist","Surfmist",0xeae9e0],["dune","Dune",0xbdb3a7],["shale-grey","Shale Grey",0xc6c9c4],["bluegum","Bluegum",0x969b9b],["basalt","Basalt",0x5f615d],["monument","Monument",0x292e2a]] as const;
export const AU_METAL_COLOURS:readonly ReferenceColour[]=[...classic.map(([id,name,rgb])=>({id:"classic-"+id,name,rgb,range:"classic" as const,sourceId:"colorbond" as const,accuracy:"illustrative" as const})),...matt.map(([id,name,rgb])=>({id:"matt-"+id,name,rgb,range:"matt" as const,sourceId:"colorbond" as const,accuracy:"illustrative" as const}))];
export const AU_ROOF_PROFILE_REFERENCES=[
 {sourceId:"lysaght",profiles:["CUSTOM ORB","TRIMDEK","KLIP-LOK","SPANDEK","LONGLINE 305","SNAPSEAM"]},
 {sourceId:"monier",profiles:["Madison","Cambridge","Horizon","Atura","Tudor","Elabana","Urban Shingle","Nouveau","Marseille"]}
] as const;
export function catalogueSource(id:string){return AU_CATALOGUE_SOURCES.find(s=>s.id===id);}
