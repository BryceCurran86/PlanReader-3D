# Handoff — Cursor B121–B125 lane (Claude), 13 December 2026

## Where things stand

| Task | State |
| --- | --- |
| B121, 3Laurel unmapped extras | All 234 extras are classed, and none repeats a measurement. The 5 internal openings with no benchmark item are 2,100 × 1,000, 2 × 1,030 and 2 × 900. |
| B122, duplicate issuance | None in the combined run. |
| B123, Lot16 missing 10 | **27 / 0 / 0** with everything below combined locally (online, not official). |
| B124, 3Laurel missing 8 | 63 / 0 / 0 combined (online). |
| B125, 3Laurel inaccurate 2 | Truth corrected in #5272 (inside-face plus 10 mm). |

Nothing has been merged by Claude. GPT MAX does the official offline runs and the merges (hub issue #4764).

## Open PRs, in merge order

1. **#5268 (production, 10 mm allowance):** already merged.
2. **#5272 (benchmark):** 3Laurel living ceilings 56.094 / 158.925, inside-face plus 10 mm. The README documents the printed-area discrepancy.
3. **#5280 (production):** drawn-opening symbols. Lot16's 5 missing openings are recovered; issued openings are kept.
4. **#5281 (map):** binds those 5 openings.
5. **#5282 (production, stacked on #5280):** `--layered-building-ceiling-totals` on by default. Owner said "Yes, after verify": merge only after GPT MAX verifies.
6. **#5285 (production):** an L-shaped room is the whole L (owner: "Yes, full L"). The Lot16 ensuite is 7.181 m².
7. **#5287 (benchmark):** Lot16 ensuite truth is the whole L (floor 7.181, ceiling 7.341428), with the ensuite bound to #5285's L room. tests/benchmarks: 812 passed.

README conflict: resolved on #5272 (merge commit 7b29164ca, keeping both sections). #5287 also appends a section, so keep every section if it conflicts again.

## Open item the owner raised last: "first get the door closed"

The Lot16 ensuite's floor finish abstains, so it issues a plain `floor_area` row instead of a TILES finish row. The cause is that one of its doorway labels opens into a space the fill could not close off: `doorway_neighbour_finish_words` returns `leaked`.

Labels near the ensuite on p3:
- `870` at (415.6, 276.5), the Bed 1 side door;
- `870` at (439.7, 240.0) and (439.7, 253.8), the WIR door labels just below the ensuite bottom wall;
- `NICHE` at (481.2, 267.3), inside the shower bay.

The NICHE label is the likely leak: it sits inside the room's own bay, so the reader treats it as a doorway.

Even when closed, the neighbours print VINYL (Bed 1 and the WIR), while the benchmark says the ensuite is TILES and the plan prints no TILES inside the ensuite. Owner rule: "same as the room unless specifically stated on the plan or notes". Check the wet-area notes before deciding the finish.

## Local state

- `%USERPROFILE%\w130`:
  - `local/combo2-20261213` = #5285 + #5282 + #5280, used for the runs.
  - Run outputs are in `%USERPROFILE%\B121-125-{Lot16,3Laurel,Mary,Q5446}-L` (all four finished: the L rule changes only the Lot16 ensuite; other chain rooms are identical).
- Scoring: `PYTHONPATH=. python -B <scratch>/score1.py <project> <run>.json <map>`, run from `w131`.
- Source PDFs are read in place from `%USERPROFILE%\OneDrive\Desktop\documents\sources`.

## AntiGravity work checked (13 December 2026)

- **Already on main:**
  - AntiGravity's December branches (AG01–AG95, H-series, TC-series) are merged.
  - `ag-r07-r08-swing-width-text-door-height` and the local-only `ag-r01-cursor-typography-schedule-admit` both exist on main in equivalent form, as #5202 and #5201.
- **Last AntiGravity handoff** (10 December, kept in AntiGravity's local notes, not in the repo):
  - It left a work-in-progress patch, `wip_single_axis_door_kind_recovery.patch`, that is not committed anywhere. The patch has a known `NameError` (`figured_single_axis_mm` is undefined in that scope).
  - Its targets: Lot16 openings `81a45c3a3…` and `a68d0b7d7…` (the laundry pier candidate), and 3Laurel door `8b30c300d…`.
  - The two Lot16 doors are now recovered by #5280's drawn-symbol rule. If the canonical path later issues them, #5280 keeps those rows and does not issue the doors again (it checks the issued opening boxes after the canonical run). The patch is therefore not needed for B123.
  - 3Laurel's internal doors are outside B121–B125: those 18 doors are blocked on the host wall band, which belongs to MAX.
- **Owner rules from that handoff that still hold:**
  - Keep the 0.95 parent-cover gate in `pb_source_floor_finish_correspondence_registrar.py`.
  - Never synthesize `room_polygon_pdf_pts` from a target box.
  - Food Prep FT3 is an open-plan section, not an exclusive room.
  - None of #5272 or #5280–#5288 touches these.
- **Not in this lane:** Q5446's three sealed floor faces (4.128, 13.2795, 4.2473) still need owner map binding.
- **Other local-only AntiGravity branches** in `PlanReader-AG96-125-Dec09`: about 80 October shadow modules (fire, structural, HVAC, wet-area waterproofing and so on) that never reached main. None bears on B121–B125.

## Final handoff for the GPT agents (13 December 2026, end of Claude allowance)

### P01: everything is pushed

| Branch | Head | What |
| --- | --- | --- |
| `claude/rescue-cursor-mb-r06-20261213` (#5338) | rescue commit on main `5901eb5a8` | Cursor's 13 uncommitted Maryborough r06 files (schedule tag-beside-leaf binding, door-schedule fallback, host frames). 640 related tests pass. Not reviewed for intent. |
| `claude/repro-combo-20261213` | `00be07a42` | Local combination used for the Lot16 27/27 and 3Laurel 63/63 runs (#5285 + #5282 + #5280 on the main of that time). Reproduction only, not for merge. |
| `claude/lot16-ensuite-l-truth-20261213` (#5287) | pushed | Lot16 ensuite truth = the whole L (7.181 / 7.341428); ensuite map bindings. |
| `claude/3laurel-living-ceiling-truth-20261212` (#5272) | `7b29164ca` | 3Laurel living ceilings = inside face + 10 mm. |
| `claude/layered-totals-default-on-20261213` (#5282) | pushed | Switch on by default. Owner: merge only after GPT MAX verifies. |
| `claude/handoff-b121-b125-20261213` (#5288) | this file | Handoff. |

Already merged by MAX: #5268 (10 mm), #5280/#5281 (drawn openings and map; wired into the takeoff by #5291), #5285 (L rooms).

### P02: Maryborough run with #5338

Running at handoff: `%USERPROFILE%\B5338-Mary` (log `B5338-Mary.log`). Compare its `production_summary.json` `family_counts` with `%USERPROFILE%\B121-125-Mary-L` (main without #5338: ceiling_area 6, floor_area 8, floor_finish_area 6, wall_net_area 6). If the run did not finish, rerun with the command in P04, from `claude/rescue-cursor-mb-r06-20261213`.

### P03: known failing connections, in order of impact

1. **Maryborough FT3 Food Prep CONFLICT** (+3 official rows, per AntiGravity):
   - `pb_source_floor_finish_correspondence_registrar.py` matches Food Prep but fails the 0.95 parent-cover gate. The W4 polygon includes the open passage.
   - That failure is intended. The fix needs an owner decision on how an open-plan section's finish is published. Do not loosen the gate.
2. **Maryborough windows W01/W05:**
   - They resolve as `OpeningElevationFrameAreaRecord` on p29 but never reach the plan openings on p7.
   - The wiring is at `pb_live_physical_opening_void_composition.py` about lines 681 and 1298.
   - W02/W06 abstain.
3. **Maryborough FT2 wet areas** (WC/shower ×3, PWD, airlock, laundry) and the WFPB ceilings are not issued.
4. **Lot16 ensuite floor finish:**
   - `pb_source_chain_bounded_room_shadow.doorway_neighbour_finish_words` treats the `NICHE` word inside the shower bay as a doorway, because `_OPENING_LABEL` includes NICHE. Its fill leaks, so `pb_chain_room_ceiling_publication._floor_choice` abstains and a plain `floor_area` row is issued, which the map already binds.
   - Closing the leak would make the ensuite inherit VINYL, because the plan prints no TILES inside it. The owner has not yet answered whether the finish comes from the wet-area notes. Do not change it before that ruling.
5. **3Laurel's 18 internal doors:** blocked on `no_authenticated_host_wall_band` (MAX's wall band). They are not in the frozen items.

### P04: reproducing Lot16 27/27 and 3Laurel 63/63

From a checkout of main with #5272, #5282 and #5287 applied (or `claude/repro-combo-20261213` plus the two truth PRs):

```powershell
$env:PYTHONPATH="."
python -B tools/run_source_closed_project_handoff.py --pdf "<sources>\1. Construction Plans - Lot 16 Power (REV E).pdf" --project-id au_qld_lot16_power --family-group all --output-dir <out>\Lot16
python -B tools/run_source_closed_project_handoff.py --pdf "<sources>\3LAUREL - Construction Plan Set Rev3 08.05.26.pdf" --project-id au_qld_3laurel --family-group all --output-dir <out>\3Laurel
```

- Before #5282 merges, add `--layered-building-ceiling-totals` (after it merges, the switch is the default).
- Scoring: compare `<out>\<project>\<project_id>.json` (sealed quantities) with the frozen truth through `docs/engineering/benchmark_identity_maps_20261211/<project_id>.identity_map.json`, as `tools/run_frozen120_owner_benchmark.py benchmark` does.
- Expected: Lot16 27 within / 0 outside / 0 missed (2 extras: the 2142 BIFOLD and one other); 3Laurel 63 / 0 / 0 (234 extras, all classed by `ledger_unmapped_rows.py`, none duplicated).
- These were online runs (rapidocr available). They are not official until MAX's offline replay.

### Owner ruling on the ensuite finish (13 December 2026)

"take it from the wet area notes i guess. if its not on the floor plan"

Rule to implement: when no finish is printed inside a room on the floor plan, take its floor finish from the plan set's wet-area notes. Only do this if a note names a floor finish for wet areas (or for that room); otherwise keep the plain floor area row.

Checked on Lot16:
- The wet-area note on p1 ("ALL WET AREAS TO BE CONSTRUCTED IN ACCORDANCE WITH NCC 2019 BCA - VOL 2, PART 3.8.1") names no floor finish.
- The "TILES AS SPEC." on p10–11 is wall tiling on the internal elevations.
- The two "TILES" labels on p3 stand in other rooms.

So the ensuite keeps its plain 7.181 m² floor_area row, which the map already binds within tolerance. Implement the rule where a note does name a finish (for example "WET AREA FLOORS: TILES"), in `pb_chain_room_ceiling_publication._floor_choice`, as a fallback after the room's own label and before the doorway neighbours. It must apply only to wet rooms identified by their printed names (ENS, BATH, WC, LDRY, SHR), and must abstain when two notes disagree.

### Correction (owner, 13 December): the ensuite tiles ARE marked on the floor plan

"no the tiles are marked on the floor plan". The ensuite on p3 is filled with a fine square tile-grid hatch. No word marks it; the word "TILES" appears on p3 only at the ALFRESCO (950,235) and the PORCH (342,314). The p3 LEGEND (36,239) lists symbols only, not hatches.

To implement:
- In `pb_chain_room_ceiling_publication._floor_choice`, when the room prints no finish word, compare the room's floor hatch (pattern period and direction inside `room.parts`, text blanked) with the hatch of rooms on the same sheet that do print a finish word.
- Take that finish only when exactly one finish word's rooms share the pattern. Abstain on ties or no match. This must run before the doorway-neighbour inheritance.
- Check whether the existing `pb_source_wall_material_hatch_pattern_binding_shadow.py` can be reused for this.
- Expected Lot16 effect: the ensuite floor becomes a TILES `floor_finish_area` row of 7.181 m². Its map binding must then move from `floor_area` to `floor_finish_area` (benchmark PR).
