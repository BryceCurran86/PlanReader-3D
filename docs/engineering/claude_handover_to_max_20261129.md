# Claude → GPT MAX handover (MAX takeover 7245365276, 29 Nov 2026)

## Branch
`claude/consolidated-speed-c01-c10-20261126`, draft PR #4810, base main `731d5f67`. Every switch below is **default
off**; the default path changes only the speed release, the #4166 cached-proof re-check and a VR outline fix
(`9714c1136`, VR has ported it). No commercial output, benchmark, mapping or quantity file is changed.

## Switches, evidence and open decisions
| switch (module) | state | originals evidence | decision / next |
| --- | --- | --- | --- |
| `micro_gap_opening_opposition_shadow` (opening authority) | validation (head `7fee7ab32`) | openings 3Laurel 180→141, Maryborough 330→211, Lot16 22→22; walls, rooms, firm identical; hosted 53→50, 71→18 | review 3 Maryborough hosted drops and the 0.5 to 1.0 band before promotion |
| `bounded_wall_equivalence_shadow` (+ stacked bands, local rival, painted-only, checked two-line) | validation | `9714c1136`: openings, hosts (71/53/16), rooms, firm identical; page walls 489→497, 203→205, 60→64; no body released twice | promotion; Office/Cold Room/Freezer sides stay blocked |
| `flank_snap_end_tolerance_shadow`, `flank_source_straight_shadow` (mixed-scope host) | validation | Lot16 recovery 18→21 bound, none lost; 9 firm identical; parity re-run on `62aa96461` | promotion |
| `native_corner_jamb_shadow` (report only, host producer) | validation | 3Laurel and Lot16 identical off/on; **0 candidates** | keep or drop |
| `floor_grid_cell_veto_shadow` | validation | withholds 241 Maryborough, 81 3Laurel tile-cell rooms, 0 Lot16; firm unchanged | promotion; BATH/WC rings are only candidates |
| earlier register switches | see `claude_cl_r01_r30_ledger_20261128.md` | | |

Notes per slice: `claude_bounded_wall_equivalence_note_20261129.md`, `claude_stacked_band_wall_body_note_20261129.md`,
`claude_local_rival_note_20261129.md`, `claude_painted_release_note_20261129.md`,
`claude_flank_snap_end_tolerance_note_20261129.md`, `claude_corner_door_host_note_20261129.md`,
`claude_micro_gap_opening_note_20261129.md`, `claude_floor_grid_cell_veto_note_20261129.md`,
`claude_room_side_competitors_note_20261129.md`.

## Corrections made today (do not reuse the earlier claims)
- Most releases of the first bounded rule (79 of 90) rested on lines drawn twice, not walls.
- The BATH/WC plan rings are single-label candidates with 16 to 83% of their edges off wall evidence.
- The "four corner doors" were 0.3 pt drawing breaks; withdrawn.

## The 25 items (7245349133): where each stands
| # | item | status |
| --- | --- | --- |
| 1 | micro-gap originals | done: see the micro-gap note; every drop classified |
| 2 | 3Laurel external perimeter | not closed: footprint-first abstains (self-intersecting), ledger R10 |
| 3 | 14 internal access doors | reference side only reconciled; doors unbound (door port pieces on #4810/main, ledger R19) |
| 4 | robe/linen sliders | cavity-slider shadows on main need explicit internal-wall layers (R16); not matched |
| 5 | 23 external openings | census on main; 3Laurel 53 of 180 openings hosted |
| 6 | unhosted openings | 3Laurel: 93 without host band, 32 ambiguous equivalence; one-sided 57 (19 within snap, 27 no wall beyond; end tolerance adds none); Lot16 one stubby raster flank |
| 7 | temporary doorway closures | layered builder closures exist; no wall quantity issued |
| 8 | BATH/WC rings | candidates only (above) |
| 9 | open-plan living/kitchen | not started |
| 10 | dual dwelling dividing wall | shadows on main; no original with a floor plan found (R12) |
| 11 | Maryborough Office | genuine doorway-closed ring; no side on a published wall; competitors classified |
| 12 | Cold Room sides | 1 of 4 published (painted release) |
| 13 | Freezer sides | 2 of 4 published |
| 14 | Food Prep / Wash Up | both tagged FT3, nothing drawn between: shared finish candidate, no partition |
| 15 | Maryborough external footprint | not done |
| 16 | Lot16 retention | 21 recovery bindings and 9 firm values retained |
| 17 | Lot16 host/frame precursor | flank slices only |
| 18 | Lot16 exterior closure | footprint abstains (R10) |
| 19 | Q5446 boundaries/hosts | labels are outlined shapes; page 2 yields no openings (use an authentic plan page) |
| 20 | donor inventory | `claude_cursor_lane_donor_inventory_20261123.md`, `claude_guided_review_donor_inventory_20261127.md` |
| 21 | production reachability | nothing wired; all default off |
| 22 | job-specific selectors | none added; not audited |
| 23 | speed | 28 Nov: four originals 2101 → 1624 s, outputs identical |
| 24 | CI and main | green except the VR test fixed here; main `731d5f67` merged |
| 25 | frozen120 | not run by Claude |

## Local evidence (owner machine only, never commit)
`CLAUDE_HANDOVER_20261129/` in the owner's PlanReader-3D folder: run scripts, count JSONs and captures for every result
above. Captures contain drawing geometry; keep them local.
