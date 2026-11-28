# Lined and insulated walls drawn as stacked filled bands: default-off experiment (MAX 7241647457)

## Observed (Maryborough plan page drawings, 29 Nov)
- Walls around the room edges checked are drawn as thin white **fill-only** rectangles (0.5 pt lining, 4.3 to 8.6 pt
  core or panel) with the visible face lines as separate black strokes; some walls stack two or three fills with no gap.
- The paired-stroke collectors need exactly one partner per line, so any wall with a middle lining line is rejected;
  white fills are otherwise treated as blank. Of the 58 Office/Cold Room/Freezer edge candidates, 40 had no body.
- Double-drawn face lines (about 0.6 pt apart) are read as separate thin "bodies".

## Inference
The wall body is the gap-free stack of painted bands between two drawn faces, not any one pair of lines.

## Proposed (default off, inside `bounded_wall_equivalence_shadow`)
`pb_stacked_band_wall_body_shadow.stacked_band_wall_bodies`:
- stacks contiguous opaque fill bands (no gap), total 1.2 to 14 pt (existing bounds); gaps separate walls;
- both outer edges drawn by visible black strokes (90%) from different paths; inner strokes are lining; a stack is split
  where a face is not drawn (windows, openings);
- length at least 8 pt; each end capped, junctioned or painted on; the body must also join the wall network (junction,
  continuation or a wall meeting its side), so a closed box alone is not a wall;
- door leaves of detected swing arcs excluded; white fill edges lying on a face belong to that face.
`combine_wall_bodies` merges a two-line or filled body lying inside a stacked wall into it (one owner per wall).
Nothing publishes from this by itself: it only names which candidate lines belong to one painted wall for the existing
bounded equivalence rule, with its unchanged direct-competitor and one-representative terms.

## Synthetic proof
35 tests on real PDF drawings: lined and stud walls, junctions, door gaps, windows, adjacent walls, translation and
rotation, split strokes, drawing order, grids, hatching, free-standing boxes, one property changed at a time from a
valid wall (grey or green ink, tint, too thick or thin, dashed faces, short, open end, no junction), shared-path faces,
filled-shape outlines, door leaf, combining rules and order independence, no mutation, and the option receiving the
pooled bodies.
20 single-line mutants caught.

## Originals (head `2f1bbdec7`, option on vs off)
Openings, hosted openings, host walls, rooms and firm quantities identical on all three plan sheets; no published wall
removed. Published page walls (earlier bounded rule → with stacked bodies): Maryborough 583 → 579, 3Laurel 210 → 212,
Lot16 89 → 93. No Office, Cold Room or Freezer edge is published yet.

## Limits
- A long white box meeting the wall network (a counter or bench drawn like a panel) is indistinguishable from a wall.
- Walls drawn with grey face lines, or white walls on a tinted background without strokes, are not recognised.
- On the Maryborough room edges most candidates now have a body, but still have a direct unowned competitor line, so
  they stay blocked; this experiment does not change the competitor rule.

## Authority boundaries
Equivalence is a publication gate; the option stays off until MAX accepts it with original retention. No scale,
quantity, host or benchmark file changes.

## Must not influence implementation
Room areas, which edges are wanted published, wall counts or benchmark values.
