/** One list drives the keys, the badges on the buttons and the printed key card, so they can never disagree. */
export const TOOLBOXES=[
 {id:"walls",key:"1",label:"Walls",hint:"Draw, move, stretch, square up and group walls"},
 {id:"openings",key:"2",label:"Doors & windows",hint:"Place doors, windows and openings and set their sizes"},
 {id:"rooms",key:"3",label:"Rooms",hint:"Ceilings, floor coverings and room finishes"},
 {id:"slabs",key:"4",label:"Slabs",hint:"House slab, plain and odd-shaped concrete slabs"},
 {id:"roof",key:"5",label:"Roof",hint:"Roof shape, pitch, gutters, gables and skylights"},
 {id:"items",key:"6",label:"Items",hint:"Cabinets, fixtures, furniture and finishes"},
 {id:"framing",key:"7",label:"Framing",hint:"See every piece of timber and what clashes"},
 {id:"view",key:"8",label:"View",hint:"Cameras, light, headset and display"},
 {id:"site",key:"9",label:"Site",hint:"Block, boundary, fence and storeys"},
 {id:"check",key:"0",label:"Check",hint:"Review, notes, costs and source evidence"},
] as const;
export type ToolboxId=typeof TOOLBOXES[number]["id"]|"file";
export const KEY_GUIDE:readonly {title:string;keys:readonly [string,string][]}[]=[
 {title:"Look and walk",keys:[["← →","Turn your head left or right on the spot"],["↑ ↓","Look up or down"],["W A S D","Walk forward, left, back, right"],["Q / E","Go down / up"],["Shift","Hold to go faster"],["Alt","Hold to go slower"]]},
 {title:"Views",keys:[["F","First person: stand in the house at eye level"],["B","Bird's-eye 3D"],["T","Top view"],["P","2D floor plan"],["O","Turn on the spot, or swing round the house"],["X","Framing view on or off"]]},
 {title:"Move what you picked",keys:[["Ctrl + arrows","Nudge by the step you typed"],["Ctrl + PgUp / PgDn","Raise or lower by the step"],["M","Mouse drags walls, or looks around"],["L","Move one piece, or the whole side"],["J","Keep walls joined, on or off"],["G","Group or ungroup the whole side"],["U","Square up the walls"],["H","Door: hinge on the other side"],["K","Door: open the other way"],["Delete","Delete it"]]},
 {title:"Draw",keys:[["N","New wall"],["Enter","Finish the slab you are drawing"],["Backspace","Take back the last corner"],["Shift","Hold for an angled side"],["Esc","Stop or let go"]]},
 {title:"Everything else",keys:[["1 to 0","Open a toolbox"],["/","Find any option by name"],["Ctrl + Z / Y","Undo / redo"],["Ctrl + S","Save"],["?","Show or hide this list"]]},
];
