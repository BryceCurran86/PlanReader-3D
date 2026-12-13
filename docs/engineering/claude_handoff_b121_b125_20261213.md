# Handoff — Cursor B121–B125 lane (Claude), 13 December 2026

> **Historical handoff, recovered against main b10fa7217 on 13 December 2026.**
> The results below are Claude's development-run observations, not official offline
> Frozen120 results. The merge list is historical. #5268, #5280, #5281, #5285
> and #5229 are already integrated; #5282's default-on handoff and explicit
> off-mode forwarding are present in main through #5332. #5272 and #5287
> benchmark changes are staged together for review, not activated in main.
> The revised #5287 identity targets the authenticated tiled floor finish
> rather than the earlier plain floor-area fallback. Recheck this binding,
> both ceiling references and original customer rows on the final release
> candidate. Do not use these old development scores as release evidence.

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
