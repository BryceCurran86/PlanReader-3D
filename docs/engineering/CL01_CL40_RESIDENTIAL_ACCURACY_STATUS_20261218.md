# CL01–CL40 residential accuracy: status, 18 December 2026

Branch `antigravity/planreader-unified-main` (PR #5387). Commits `450bef178`, `63f1505c9`, `2175cc4b5`, `5243a6206` pushed;
`e1eb1cc7c` and this update local. Every output named here is review-only
(`quantity_authorized=False`, `commercial_publishable=False`). Frozen `reference_takeoff.json`
and source originals were not touched; originals were read in place.

"Done here" means coded, wired into `run_ordered_geometry`, unit-tested and replayed on the
original PDFs. "Earlier code, not rechecked" means an AG/T-era function exists but this
session did not re-verify it on the four plans. "Open" means not done.

## Replay (four originals, latest code)

| Plan | Route | Seconds | Change vs session baseline |
|---|---|---|---|
| Q5446 | outlined CAD (pages 0, 1) | 131–152 | 0 → 21 + 19 drawn openings; envelope, scale check, plate 2440 from elevation |
| Lot16 | raster underlay (page 2) | 31–34 | rows, regions, openings identical; additive review fields only |
| 3Laurel | native vector (page 2) | 54 (was 66–122) | rows, regions, openings identical; additive review fields only |
| Acacia | native → CAD-review fallback (page 1) | 35 | was ABSTAINED; now CANDIDATE review, 4 regions, 11 openings |

Tests: 1086 passed, 3 skipped (one environment-only test deselected: it scans local
`.claude/worktrees` copies).

## Item status

| Item | Status | Evidence / gap |
|---|---|---|
| CL01 router + deskew | Partly done here | Native route that abstains now falls back to the CAD review (Acacia). Deskew: earlier code, not rechecked |
| CL02 multi-viewport | Earlier code, not rechecked | |
| CL03 scale vs dimension chains | Partly done here | Envelope extent vs printed overalls (0.5%): Q5446 ground VERIFIED, first floor UNVERIFIED (0.9%/3.2%) and flagged. Not yet ≥3 chains |
| CL04 rotation/skew | Earlier code, not rechecked | |
| CL05 title block | Done here | Lot16 rev E construction; 3Laurel R3 construction; Acacia preliminary, sheet 2/10; Q5446 sales/development, ground/first |
| CL06–CL09 wall mask, thickness, faces, nibs | Earlier code, not rechecked | Acacia wall mask misses walls (thin double lines, frames across door openings) |
| CL10 closed exterior perimeter | Done here (outlined route) | Q5446 ground 57.425 m / 159.8 m², first 50.825 m L-shape / 121.75 m² |
| CL11–CL12 dimension binding, sub-chains | Earlier code, not rechecked | |
| CL13–CL14 multi-storey, elevations | Earlier code, not rechecked | |
| CL15 hash accountability | Earlier code, not rechecked | |
| CL16 drawn doors/windows | Done here (outlined route) | Q5446 21 + 19; Acacia dashed swings stitched (8 arcs, 2 bound, 6 abstain: frame line drawn across the opening). Not wired into the native route (3Laurel filled walls) |
| CL17 jamb = boundary, nominal widths | Partly done here | Jamb-to-jamb gap; printed width bound only within 60 mm |
| CL18 sliders/stackers/bifolds | Partly done here | Tag-based CS/SD/SGD/ST/BF/GD; sidelight rule |
| CL19 schedules to elevations | Earlier code, not rechecked | |
| CL20 open passages | Done here (outlined route) | Jamb caps both ends, no wall alongside |
| CL21 space accounting | Done here | Printed names without a region listed; blocks sign-off (Acacia) |
| CL22–CL24 complex rooms, closets, voids | Earlier code, not rechecked | |
| CL25 Acacia + apartment | Open | Acacia runs (fallback) but 4 of 14 legend spaces traced; no apartment plan validated |
| CL26 heights, fail closed | Done here (outlined route) | OCR plate height only when its nearest label says PLATE(S) |
| CL27–CL28 raked ceilings, bulkheads | Earlier code, not rechecked | 3Laurel reports 2 bulkheads, pitch 25°; Lot16 raked zones |
| CL29–CL30 roofs, eaves | Partly done here | Outlined-text elevations now read by OCR one printed line at a time: Q5446 concrete roof tiles @ 22.5° (was none). Eave width still fail-closed on Q5446 (the 450 figure is a separate token beside "EAVE -") |
| CL31–CL37 finishes, framing, cabinetry, waterproofing, electrical | Earlier code, not rechecked | Lot16 and 3Laurel MEASURED rows; Q5446/Acacia electrical and plumbing ABSTAINED (no such sheets) |
| CL38 keys and cent parity | Earlier code, not rechecked | |
| CL39 publication blockers | Done here | Non-construction issue, unverified scale, unaccounted printed spaces added to the checklist |
| CL40 tests, CI, <45 s/plan | Partly done | Tests added and passing locally; CI not run (not pushed). Lot16 and Acacia under 45 s; 3Laurel 54 s; Q5446 131–152 s, of which ~85 s is page-title OCR of ten sheets |

## Why Q5446 is not under 45 s

Profile of one run: page-title recovery reads each sheet's title bands once (39 OCR calls,
~85 s, no repeats), the outlined floor-plan reader 8 calls (~26 s), height sheets 2 calls
after the cache. All three run the same RapidOCR detector on the six available cores.
Reducing further means reading less (lower resolution or fewer bands), which changes OCR
output and needs its own accuracy check; not done.
