# Layered plan measurement and opening reconciliation (2026-12-11)

## Observed behaviour (clean main 0c83e95af, 3Laurel page 3)

- 1,555 wall candidates, 1,367 without a proven identity; 141 opening candidates, 40 with an area.
- One printed size (`1,800 - 2,410 asw`) is bound to several records of the same window (outer and inner frame line) and
  to unrelated wall breaks, and each became an area row: 32 window rows for 16 printed windows.
- The seven `ceiling lining` rows are the printed floor-area table (297.50 m2 total), not measured ceilings.
- 22 finish rows (7 ceiling, 7 floor finish, 8 wall tile) come from issuers registered to this one file's hash.

## What is added (all default off)

1. `pb_native_balanced_area_table`: reads any printed area table whose rows add up to its own printed total.
2. `pb_opening_label_aperture_reconciliation` (`--opening-reconciliation report|apply|apply-with-dimensions`): gives every
   opening record one answer by comparing its drawn gap with its own printed size. `apply` withdraws repeated areas.
3. `pb_layered_plan_measurement_shadow` (`--layered-plan-measurement`, or `python -m tools.measure_layered_plan`): for a
   drawing that names its wall layers, measures walls, openings, rooms, flat ceilings and net wall faces, and answers
   every unresolved wall candidate. Review report only; nothing is sealed or sent to the customer rows.

Inputs are layer words, drawn ink and printed figures. No file name, hash, project, expected quantity, default height or
title-block scale is used. Anything the sheet does not settle is left open and counted.

## Result on 3Laurel page 3 (observations, not tuning targets)

| Item | Result |
| --- | --- |
| Unresolved wall candidates | 355 on a named wall, 85 partly, 923 on none (floor, joinery, plumbing, electrical, door leaves), 4 without geometry |
| Physical walls | 47 straight walls, plus 13 openings that fill the space between two crossing walls; each of the 46 sizes has one wall |
| Candidates tied to walls | 351 of the 440 on wall ink run along a measured wall (329 along one, 22 along two); 58 of the 60 have a candidate |
| Wall runs | external 67.6 m, internal 71.8 m (openings excluded) |
| Openings | every one of the 46 printed sizes placed at one gap: 16 windows, 25 doors, 5 openings without a door |
| Regions | 25 closed regions, 247.4 m2; tiles 23.4, vinyl 177.6, concrete 35.2, 11.3 with no finish printed |
| Printed checks | building outline 204.48 m2 against 204.50 printed; second outline 59.63 against 60.0 (outside the 0.5 % check) |
| Ceiling height | 2,700, printed on pages 4, 5 and 7; every figure agrees |

## Against the file-specific 3Laurel issuers

| Row | Issuer m2 | General reader m2 | Why they differ |
| --- | --- | --- | --- |
| Media floor | 13.146 | 13.146 | same (both frame to frame) |
| GF ensuite/laundry floor | 6.489 | 6.596 | issuer uses finished faces, 10 mm in from the frame on each side |
| Main WC floor | 1.732 | 1.785 | same reason |
| Bathroom floor | 5.170 | 5.293 | issuer uses other printed finished figures (1,880 x 2,750) |
| Laundry floor | 5.174 | 4.496 + 0.647 linen | issuer's rectangle runs through the linen partition |
| Beds 2 and 3 floor | 12.600 each | 11.418 + 1.007 robe | issuer's 4,200 x 3,000 runs through the robe partition |
| Wall tiles (8 rows) | 21.300 | none | needs a tile height per wall, which this reader does not read |
| Ceiling (7 rows) | 297.500 | 247.432 | issuer's rows are the printed floor-area table, with outdoor areas and walls |

**Room areas and wall faces here run to the wall bodies as drawn, which on this sheet is the stud frame, not the lining.**

## Owner-approved publication

On 11 December 2026 the owner approved publishing 3Laurel's opening counts and widths and its floor, ceiling and net wall
areas (as frame sizes), and removing the 16 duplicate windows. `python -m tools.publish_layered_plan ... --owner-approved`
issues one standalone list through the existing sealer, commercial adapter and verifier. Rows are `corroborated` and
"To review"; nothing is marked firm.

`pb_layered_plan_publication` also uses two readers that were merged but unused: printed finished room sizes on detail
sheets and tiled zones on interior elevations. So this list needs none of the file-specific issuers:

- openings: all 24 reconciled live rows reproduced, 22 openings added;
- floor finishes: all 7 issuer values reproduced, 15 rows added, so every enclosed floor has a finish;
- wall tiles: 6 of 8 issuer values reproduced and 7 surfaces added. The other two are 3.570 and 4.083 instead of 4.296 and
  4.809, because the window in each wall is deducted (owner ruling of 4 December 2026, see #4981);
- ceiling: 25 measured flat ceilings replace the seven rows that were the printed floor-area table.

### Normal whole-project result

The owner then asked for this list to be the normal result. A whole-project handoff (`--family-group all`) now adopts it when
the drawing confirms itself: exactly one page measures, every printed opening size has its gap, at least one outline agrees
with the sheet's printed area table, and no family of the existing result would be lost. Otherwise the run keeps its existing
result and says why under `layered_plan_publication` in the summary. Of the ten local benchmark documents only 3Laurel page 3
qualifies. `--no-layered-plan-publication` turns it off; runs that use an owner door lane keep the live rows.

The replaced result stays whole and sealed under `superseded_by_layered_plan/`. The frozen V2 identity map for 3Laurel names
those older identities, so scoring must read that folder until a separate benchmark change maps the new ones.

The scale is still the corroborated dimension-witness scale described above. Rows remain `corroborated` and "To review".

A region with no printed finish takes one from its drawn floor pattern (strokes on a layer named for the floor finish) only
when every labelled room with the same pattern, lines or grid at the same spacing, has that one finish. On 3Laurel that is
150 mm lines for vinyl and a 300 mm grid for tiles. It gives both hallways, the robes, the ensuite toilet and the linen
cupboard their finish. Printed finished sizes replace a plan room only when both sides match that one room, 0 to 100 mm
smaller. Porches and alfrescos have no enclosing walls. Their tiles take the area printed in the plan's
own balanced area table, and only when the plan names as many tiled porches as the table has porch rows.

A skirting gets the full printed wall length only when its top edge is drawn along the whole wall. Every other tiled
surface (skirtings broken by a door, splashbacks, tiles beside a window) is measured from the tile face as drawn
(`pb_source_tiled_face`): the CAD paints each tiled surface as its own face, already cut round doors, cabinets and
windows. A face counts only when a printed TILES height, a tile note, or the same joints in the same elevation prove it,
and only when at least three printed lengths on the sheet agree with its stated scale. Of the 15 areas
already published, 11 read the same this way. Three shower walls differ only by the niche and window that their rows
deduct, and one is part of a larger face. Those 15 rows are unchanged; 22 more surfaces are added (8.28 m2), and they say
`scaled_geometry`. Those rows still deduct the niche; a niche whose back is
drawn with tile joints, at the deducted size, gets its own row (three of 0.24 m2). Its four sides follow from
the depth the sheet draws: at least two cuts through a recess of that size must agree (60 mm here, 0.12 m2 per niche).

A splashback the sheet marks is taken as tile when it is ruled with joints both ways; the owner confirmed the kitchen's is
tiled. That adds 1.35 and 0.42 m2. Anything missing is in `not_published.json`, which is now empty for this set.
The issuers and their registry are unchanged; a normal run now keeps their rows only in the superseded folder.

## Limits

- Only drawings with named wall layers and solid wall fills. The other nine original PDFs tried abstain completely.
- Axis-aligned walls only; a raked or bulkhead ceiling is not detected beyond disagreeing printed heights.
- A region open to its neighbour through an unproven interruption is reported as one region naming both.
- Net wall face uses the printed opening size, not the frame size.
- No identity is granted to any wall candidate and no existing authority changed. Retiring the
  file-specific issuers, which still produce the superseded result, is a separate change.
