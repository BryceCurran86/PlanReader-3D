import test from "node:test";import assert from "node:assert/strict";
import {chooseHouse,askedHouse,houseSlug} from "../src/houseChooser.ts";
const houses=["acacia","lot16","lot1732","co-a-lot1732"];
test("a full address opens its house without needing the list",()=>{
 assert.deepEqual(chooseHouse("?workspace=lot1732&mode=client",null),{kind:"open",workspace:"lot1732"});
 assert.equal(askedHouse("?workspace=lot1732").full,true);
});
test("short and untidy addresses go to the full one and keep the rest",()=>{
 for(const s of ["?lot1732","?LOT1732","?lot1732=","?Lot%201732","?workspace=LOT1732","?workspace=Lot+1732"])assert.deepEqual(chooseHouse(s,houses),{kind:"redirect",search:"?workspace=lot1732"},s);
 assert.deepEqual(chooseHouse("?lot16&mode=client&view=1,2",houses),{kind:"redirect",search:"?workspace=lot16&mode=client&view=1%2C2"});
});
test("a redirect always lands on an address that opens, so it cannot loop",()=>{
 for(const h of houses)assert.deepEqual(chooseHouse(chooseHouse("?"+h.toUpperCase(),houses).search,houses),{kind:"open",workspace:h});
});
test("no house named, or an unknown one, shows the list and never another house",()=>{
 assert.deepEqual(chooseHouse("",houses),{kind:"list",asked:null});
 assert.deepEqual(chooseHouse("?fbclid=abc",houses),{kind:"list",asked:null});
 assert.deepEqual(chooseHouse("?lot173",houses),{kind:"list",asked:"lot173"});
 for(const none of [[],null])assert.deepEqual(chooseHouse("?lot1732",none),{kind:"list",asked:"lot1732"});
 assert.deepEqual(chooseHouse("?workspace=!!",houses),{kind:"list",asked:"!!"});
});
test("the starter opens when asked for, for shared rooms and client links, or when there are no houses",()=>{
 for(const s of ["?starter","?room=ABC&role=client","?mode=client"])assert.deepEqual(chooseHouse(s,houses),{kind:"starter"},s);
 for(const none of [[],null])assert.deepEqual(chooseHouse("",none),{kind:"starter"});
});
test("names are tidied the way the server does",()=>assert.equal(houseSlug(" Lot 17/32_b-É "),"lot1732_b-é"));
