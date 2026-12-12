# Openings drawn as plan symbols at a printed size (owner-approved opening-detector review, 12 December 2026)

Owner instruction: recover Lot16's five missing openings from the original drawings, using swing paths, legitimate
dimension endpoints, door frames and structural wall hosts. Keep every previously authenticated opening and measurement,
and implement the rule generally, not for one project.

## Trace (observed on the original Lot16 p3, a 300 dpi wall picture under vector text)

| Item | What the drawing shows | Why the canonical raster path did not issue it |
| --- | --- | --- |
| Ensuite 870 | gap in the vertical wall, leaf open square to the wall, `870` inside the swing | candidate found, kind unresolved, no host |
| Laundry external 870 | gap in the bottom wall, leaf at the left jamb | only candidate spans the solid pier next to it |
| WC `870 CSD` | gap in the top wall, cavity slider leaf along the wall | not detected |
| Garage to entry 870 | gap between an orange-filled garage wall and a black pier; a red markup arrowhead sits in the doorway | not detected (coloured wall, markup) |
| `2124 CRNR STACK` | a glazing frame, two parallel lines about 92 mm apart, meeting another leg at a glass corner | not detected (no wall at the corner to interrupt) |

## Rule (`pb_drawn_opening_symbol_shadow`, `pb_drawn_opening_publication`; opt-in with `--layered-building-ceiling-totals`)

Every rule needs the page's printed `1:N` proven by its own dimension chains, and takes the wall thickness from the
plan's own chain figures.

- **Door width label** (500 to 1200 mm; never a figure of a dimension chain). The door is the one wall gap whose length
  is 0.9 to 1.35 times the width and whose span holds the label: the label's centre lies along the gap and within one
  door width of the wall.
  - Each jamb runs at least 1.5 wall thicknesses along the wall, so a markup arrowhead is not a jamb.
  - The wall band must be a wall thick (0.4 to 1.6 times the wall figure).
  - The leaf must be drawn, at least 0.8 of the width: square to the wall from a jamb (hinged) or along the wall
    (sliding).
  - The height is the document's corroborated AFL joinery head height, the same authority the canonical door rows use.
- **Opening code label** (`HHWW` plus a word naming the opening). The opening is a drawn frame of the coded width (0.85
  to 1.15 times). The frame is two parallel lines no further apart than the thickest wall, ending together within 3 pt,
  each end meeting a wall or a frame square to it.
- **Walls** are solid paint: black, or a strongly coloured fill. Text is blanked, and the mask is opened by half a wall
  thickness, so hatching and thin lines are not walls.
- **Ties and missing symbols:** a label with no symbol or with two abstains, and every candidate is kept.
- **Keeping issued openings:** a drawn opening lying on an opening the run already issues is that opening. It is listed
  as kept and not issued again. Only uncovered openings are added, as "To review" rows through the usual sealer,
  adapter and verifier.

## Results (switch on; development figures, map in the separate benchmark PR)

- **Lot16:**
  - The 14 drawn openings resolve. 8 lie on issued openings and are kept (7 doors and the 2127 stacker).
  - 6 are added: the five missing items, plus the `2142 BIFOLD`, which the benchmark leaves outside its scope as
    "bifold_or_other_internal_joinery_openings".
  - Benchmark: 24 / 1 / 2 on main's 40 mm allowance. The one outside is the WIR ceiling, which is within at 10 mm
    (#5268).
- **Page 11 (structural):** 12 labels, none resolved.

Synthetic tests cover:
- hinged and sliding doors, and a coded frame;
- look-alikes (no leaf, wrong width, label out of span, label far from the wall, chain figure, not a door width,
  coded frame of the wrong length, code without an opening word);
- a tie between two parallel walls;
- translation, text order and unrelated text;
- replay ids and no page change;
- publication keeping an issued opening, and refusing doors with no head height.
