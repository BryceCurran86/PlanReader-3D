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
