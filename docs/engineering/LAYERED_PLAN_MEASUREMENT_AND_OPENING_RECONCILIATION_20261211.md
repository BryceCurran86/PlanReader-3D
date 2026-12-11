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
| Wall runs | external 67.6 m, internal 71.8 m (openings excluded) |
| Openings | every one of the 46 printed sizes placed at one gap: 16 windows, 24 doors, 6 sizes without a stated kind |
| Regions | 25 closed regions, 247.4 m2; tiles 23.4, vinyl 177.6, concrete 35.2, 11.3 with no finish printed |
| Printed checks | building outline 204.48 m2 against 204.50 printed; second outline 59.63 against 60.0 (outside the 0.5 % check) |
| Ceiling height | 2,700, printed on pages 4, 5 and 7; every figure agrees |

## Limits

- Only drawings with named wall layers and solid wall fills. The other nine original PDFs tried abstain completely.
- Axis-aligned walls only; a raked or bulkhead ceiling is not detected beyond disagreeing printed heights.
- A region open to its neighbour through an unproven interruption is reported as one region naming both.
- Net wall face uses the printed opening size, not the frame size.
- No identity is granted to any wall candidate and no existing authority changed. Publishing any of these measurements, or
  replacing the file-specific issuers with them, needs a separate authority-promotion review.
