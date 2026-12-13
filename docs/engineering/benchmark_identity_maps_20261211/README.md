# Benchmark identity maps for the current production rows (2026-12-11)

Benchmark side only. One map per project, so that one folder can be given to
`tools.run_frozen120_owner_benchmark --identity-map-dir`. No production code, frozen benchmark file, tolerance or
denominator is changed. The earlier maps stay where they are for the older runs.

The private input bundle still held old maps. Its Maryborough map named four surfaces that no longer exist, so that
project was rejected, and its 3Laurel map matched none of the current rows.

## How an item is bound

By what and where it is on the drawing: source file, page, room or position, and finish code. Quantities were not used to
choose a binding. An item with no row of its own stays unbound and counts as missed.

| Project | Change | Evidence |
| --- | --- | --- |
| Maryborough | Office FT3 floor and Office GRID ceiling now name the current rows | page 7, room OFFICE, finish code FT3 / GRID |
| Maryborough | Both Food Prep items unbound | the run has its floor area but no FT3 or FPB row for it |
| Lot 16 | Walk-in robe door bound | opening box (425.3, 252.7)-(427.7, 276.5) on page 3; the benchmark places its label at y 253.8-261.2 beside it |
| Lot 16 | Front entry door bound | opening box (379.2, 305.8)-(382.6, 338.6) on page 3, in the porch wall at the 1200 entry door |
| Lot 16 | All 16 bindings of the 5 November map kept | the external laundry door has no row in this run, so it counts as missed |
| Q5446 | Ground-floor ensuite floor renamed | page 1, Ground-floor ensuite floor tiles; the only such row |
| Q5446 | First-floor bathroom and ground-floor living floors bound | page 2 First-floor bathroom, page 1 Ground-floor Living; one row each |
| 3Laurel | Copy of `3laurel_production_identity_map_20261211` | see that folder |
| 3Laurel | Main living and GF living ceilings bound (12 December 2026) | the whole-building ceiling rows of PR #5246: building 1 of 2 on page 3 (the main house, its GARAGE left out) and building 2 of 2 (the granny flat); bound by building outline and its rooms, not by value |

## Result on the runs of 11 December 2026

Development figures only. They come from online runs scored with `--saved-run-dir`, not from the official offline run, and every
project manifest is still `INCOMPLETE`, so no official score is published.

| Project | Items | Matched within tolerance | Outside tolerance | Missed |
| --- | --- | --- | --- | --- |
| Lot 16 | 27 | 17 | 0 | 10 |
| 3Laurel | 63 | 53 | 2 | 8 |
| Maryborough | 24 | 2 | 0 | 22 |
| Q5446 | 6 | 5 | 1 | 0 |
| All | 120 | 77 | 3 | 40 |

The Q5446 item outside tolerance is the first-floor bathroom floor: the run measures 4.13 m2, the figured 1910 x 3060 gives
5.84 m2. It stays bound, because it is the right room with a wrong measurement.

## Two ceiling bindings added on 12 December 2026

The two whole-house ceiling items name the rows that `--layered-building-ceiling-totals` gives (PR #5246, off by default).
Without that switch the rows do not exist, so the two items count as missed, as before: the 11 December runs still score
77 / 3 / 40. With the switch on, the 3Laurel run of 12 December scores 79 matched, 3 outside tolerance, 38 missed.

## Open-space and Lot16 ceilings, and the unmapped-row ledger (12 December 2026)

Six more ceiling items name rows that exist only with `--layered-building-ceiling-totals`: the four 3Laurel porch and
alfresco ceilings (bound by their row of the p3 area table; the plan prints "ALFRESCO CEILING LINED" / "PORCH CEILING
LINED") and the Lot16 garage flat and WIR raked ceilings (bound by their tagged rooms on p3). Without the switch the
items stay missed, as before. With it (online handoff runs): 3Laurel 59 / 2 / 2, Lot16 18 / 1 / 8.

`ledger_unmapped_rows.py` puts every row of a run in one class. On the switch-on 3Laurel run: 61 bound; 236 others =
117 + 21 opening width / height / count rows, 7 openings no item names, 10 room floor areas, 25 net-wall rows,
19 floor finishes, 37 tile pieces; no row repeats another's measurement.

## B125 truth correction: owner ruling of 12 December 2026

The owner ruled that the two rear shower walls deduct the 600 x 1210 mm obscure window as well as the niche. Each
elevation (A0.12 Ensuite A, A0.15 GF Ens/Ldry C) draws that window inside the tiled wall. `3laurel-wall-tile-ensuite-rear-flat-after-niche-area` becomes
1.68 x 2.7 - 0.24 - 0.726 = 3.570 m2 (was 4.296) and `3laurel-wall-tile-gf-ensuite-rear-flat-after-niche-area`
becomes 1.87 x 2.7 - 0.24 - 0.726 = 4.083 m2 (was 4.809). Item ids are kept. The same change is made in
`reference_takeoff.json`, the manifest's verified items and reference digest, `object_universe.json`,
`reference_truth_draft.json` and `verification_report.json`; the eight-face tile total becomes 19.8482 m2. Bindings are
unchanged. On the switch-on run of 12 December 3Laurel scores 61 / 0 / 2. The two missed items are the 600 x 1210 obscure
windows: the benchmark gives neither a position, so neither can be bound by location.

## Obscure-window positions (proposed amendment, 12 December 2026, for owner review)

The two `600 x 1210 ASW obs` items had no position, so neither could be bound. The proposal adds a
`source_bbox_pdf_pt` to each in `object_universe.json`, as the other windows already have: the box of its two-line
`600 - 1,210 / asw obs` callout on A0.3. They are numbered left to right: 01 = (201.8, 462.9)-(237.2, 478.7),
02 = (792.1, 172.6)-(827.5, 188.4). The 3Laurel item numbering follows no single rule, so this order is a choice. Both
items are 0.726 m2, so swapping them changes no score.
`bind_by_location.py collect` (run on a scratch copy, so the 11 December folder is unchanged) then binds each item to
the one row below its callout, and no other binding changes. Values were not read. 3Laurel switch-on run: **63 / 0 / 0**.

## Lot16 walk-in robe: owner ruling of 12 December 2026

The owner ruled that the walk-in robe is the printed 1820 mm clear width. The p3 inner chain reads `70 | 1820 | 70 | 1000 | 70`, and the 1000 is the ensuite
shower. The WIR floor becomes 1.82 x 1.62 = 2.9484 m2 (was 4.6818) and the WIR raked ceiling becomes 2.9484 / cos 12 =
3.014269 m2 (was 4.786394). The same change is made in the takeoff, the manifest's verified items and reference digest,
`object_universe.json`, `reference_truth_draft.json` and `verification_report.json`. The totals that include the WIR
become 47.567941 m2 (three ceiling planes), 8.4394 m2 (ensuite and WIR floors) and 8.627941 m2 (raked ceiling surfaces).

`lot16-floor-wir-area` is bound to the WIR's floor finish row (production PR #5251, behind the switch). No finish is
printed in the WIR, so the row takes the VINYL of BED 1, the room it opens off (owner rule: a WIR has the floor of the room it opens
off unless the plan says otherwise). Lot16 switch-on run: 19 / 1 / 7. The one item outside tolerance is the WIR ceiling.
The measured 3.014 m2 equals the corrected truth; the owner's 40 mm allowance makes the row 3.289 m2. Whether the
allowance applies to rooms sized by printed clear dimensions is still the owner's call.

## 3Laurel living ceilings: why the printed areas differ (owner ruling of 12 December 2026)

The two living-ceiling entries used the p3 area table's floor-region figures: GF living 60 m2 and main living 168.1 m2.
The owner asked why these differ from the measured ceilings, to be documented before the benchmark is corrected. The
measurements, from the original p3 vector drawing with the layered builder (production code, nothing fitted to these figures):

| Region | Printed (area table) | Engine's outline at outside face of external walls | Rooms at inside wall faces | Room perimeters | Inside face + 10 mm allowance |
|---|---|---|---|---|---|
| GF (granny flat) | 60 | 59.632 | 55.480 (4 rooms) | 61.36 m | **56.094** |
| Main living + garage | 168.1 + 36.4 = 204.5 | 204.48 | 156.792 (20 rooms) + garage 35.16 | 213.26 m (living) | **158.925** (living) |

Each printed figure agrees with the engine's outline taken at the outside face of the external walls: within 0.6 % for
the GF and 0.01 % for main plus garage. The area table is a gross floor area, so it includes the plan area of the external
and internal walls. A ceiling is lined between the wall faces, so the ceiling is smaller by that wall footprint (about
4.2 m2 in the GF and 9.7 m2 in the main living). The 40 mm allowance used earlier had hidden part of this gap; it was not
a measuring error.

Correction: the two entries become the inside-face area plus the owner's 10 mm allowance past every wall face (perimeter
x 10 mm): 56.094 and 158.925. The printed figures stay in the benchmark as independent references: the closure check
keeps `declared_reference_plan_area_m2` 297.5 and records the -13.081 m2 difference instead of hiding it. The two
3Laurel floor-region entries (60 / 168.1) are floor areas and are unchanged. 3Laurel switch-on run at 10 mm: 63 / 0 / 0.

## Lot16 openings recovered by drawn symbols (production #5280, owner-approved review of 12 December 2026)

The five Lot16 opening items are bound to the drawn-opening rows of #5280 (switch on). Each production id is the stable id
of its drawn symbol on p3: `drawn_opening_*`, keyed by source, page and the symbol's box.

| Item | Drawn symbol on p3 (pt) | Row |
| --- | --- | --- |
| `lot16-internal-access-0870-ensuite-area` | wall gap 425.3,223.7 to 427.7,247.7, hinged leaf | 0.87 x 2.1 = 1.827 |
| `lot16-internal-access-0870-wc-area` | wall gap 633.4,329.8 to 658.3,333.4, cavity slider | 1.827 |
| `lot16-internal-access-0870-garage-to-entry-area` | wall gap 550.6,342.0 to 575.3,344.2, hinged leaf | 1.827 |
| `lot16-0870-laundry-external-01-area` | wall gap 692.4,426.2 to 716.2,429.6, hinged leaf (was bound to the pier candidate, never issued) | 1.827 |
| `lot16-2124-corner-stack-01-area` | frame 885.8,279.4 to 951.6,282.2 | 2.1 x 2.4 = 5.04 |

Lot16 switch-on run with this map: 24 / 1 / 2. The one outside is the WIR ceiling at main's 40 mm allowance, which is
within at 10 mm (#5268). The two missed items are the L-shaped ensuite's ceiling and floor.

## Lot16 ensuite: the whole L (owner ruling of 13 December 2026)

The ensuite on p3 is the 2890 x 1900 rectangle (chains 70 | 2890 | 70 and 1900 | 70) plus the 1000 mm shower bay beside the
WIR (inner chain 70 | 1820 | 70 | 1000 | 70), running 70 + 1620 down (left chain 1900 | 70 | 1620 | 90). The bay was in no
other item. Floor is 7.181 m2, and the raked ceiling 7.341428 m2 (/ cos 12). Both are bound to the L-shaped chain room of
production #5285 (`chain_room_669bb0d5405317ebf0dccb428f4c0af0`). The floor binding now targets the existing
`chain_room_floor_669bb0d5405317ebf0dccb428f4c0af0` in `floor_finish_area`, verified as TILES by original same-sheet
pattern evidence in #5300. No second floor row is added. The original clear area is unchanged; #5300 must be merged
before using this revised map. The earlier 27 / 0 / 0 switch-on development result is not an official Frozen120 result.
