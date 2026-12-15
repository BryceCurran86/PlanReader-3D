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

## Q5446 saved replay identity refresh (15 December 2026)

The owner replay at `a8bf58b7fde5ac485d2e8323c56959614ca04fff` issued all six architectural floor quantities, with six source roles processed and five supporting-role abstentions. The uploaded combined seal and customer projection are byte-identical to the checkpoint-bound project receipts. The first-floor bathroom row is source page 2, viewport `original_first_floor_vector_plan`, authenticated BATH finished face and tile scope, bbox (618.0, 447.24)-(672.24, 533.88) PDF pt. The source-owned face identity is `original_source_native_tiled_finished_room_face_de7e16840b911a8336682938d2a1148b`; it replaces only the stale bathroom binding. No other identity changes. The physical location and source evidence establish the candidate, not numeric similarity. A read-only exact family/object join on the saved seal gives five matches before and six unique matches within the unchanged 5% tolerance after this change; bathroom 5.843947 m² against 5.8446 m². This is a candidate benchmark-side map refresh, not an official score, live application test, or reauthentication of the drawings. The owner's exact private map bytes have not been supplied; reconcile the proposed binding with that map before activation, preserve its original checkpoint digest, and rescore saved evidence separately. No benchmark truth, production measurement, or quantity was changed.

## Maryborough and Lot16 saved-role evidence (15 December 2026)

Replay `a8bf58b7fde5ac485d2e8323c56959614ca04fff`. Maryborough's architectural checkpoint SHA-256 values match the supplied production summary, combined seal and customer projection bytes. Bind four additional benchmark items by named room, finish code, family and registered chain identity: PWD FT2/WFPB (`chain_room_7eb048249ec45c5b95e0f6820d385ff9`), Airlock FT2/WFPB (`chain_room_f2d682c1efc500789abb1be02e17a3ac`). Each family has one issued quantity per room. PWD has printed dimensions 3570 x 2200, Airlock 5044 x 1520; floor finish evidence is on page 11, ceiling RCP page 9, registered physical room page 7. This does not bind the three WC/shower pairs: their separate physical identities and equal quantities are present, but north/middle/south assignment via D07-D09 still needs source registration. Food Prep generic floor area is not a substitute for FT3 or FPB. Laundry lacks a wall-bounded registered dimension chain. No frozen truth changed.

Lot16 architectural and structural production summary hashes match their role checkpoints; architectural seal/customer hashes also match. The 39 architectural rows include 30 opening areas, 5 floor finishes, 1 plain floor, and 3 ceiling linings. All five historic drawn opening IDs documented above exist as door_area rows in this run; they are unmapped in the saved score. Rounded summary boxes show no substantial longitudinal overlap with issued aperture boxes for those five, but are not a substitute for full precision cross-producer ownership review. Existing repository-side bindings already name these IDs; no change needed there. The ensuite raked ceiling is expressly withheld at `native_ceiling_feature_present_but_composition_unresolved`: gross host 7.341428 m2, gross plus allowance 7.471 m2, skylight detected on p3; gross evidence is reference-only, net commercial authority false. Do not use it as an issued ceiling. Ensuite tiled floor is 7.181 m2, inconsistent with the current owner 4.97 m2 tiled-scope requirement; investigate boundaries without hard-coding values or rewriting frozen truth. Structural role processed 11 pages with no sealable quantities. Retain abstention; structural procurement not established by this run.

All proposed bindings are benchmark-side only; private replay map bytes are still required to authenticate the original map and stage a distinct saved-evidence rescore. No replay, full regression, or production quantity change.
