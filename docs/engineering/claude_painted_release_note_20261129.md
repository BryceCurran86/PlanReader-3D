# Painted bodies only, plus a checked two-line rule: default-off experiment (MAX 7243667456)

## Observed (Maryborough plan page, saved capture)
79 of the 90 earlier releases rested on two-line "bodies" about 1.2 pt wide: lines drawn twice (some repeated at an even
pitch), not walls.

## Change (only inside `bounded_wall_equivalence_shadow`)
A wall can be released only when its body is painted (filled or stacked bands) or is a two-line body with its own wall
evidence (`authenticated_two_line_bodies`):
- faces more than twice the stroke-cluster distance apart (each face may itself be several lines within it), with
  clear space between the strokes;
- faces from at least two source paths;
- both ends capped, junctioned or continued, and joined to the wall network (the stacked-body end test);
- not one of three or more evenly spaced like bodies (fixtures, stairs, shelving, grids);
- not a door leaf of a detected swing arc.
Every body still counts for competition, so no veto is weakened and no colour is excluded.

## Evidence (offline, saved capture)
Page walls: baseline 489, previous rule 584, this rule 497; baseline kept, nothing new beyond the previous rule. New
releases: 6 painted, 2 two-line (2.0 pt). Room sides unchanged (Cold Room 1 of 4, Freezer 2 of 4, Office none). 19
tests, 9 single-line mutants caught; two earlier producer tests now use a capped, joined wall, with a new bare-pair case
that releases nothing.

## Limits
Two-line walls that are free-standing, open-ended or one of three evenly spaced walls stay blocked until other evidence
authenticates them. The thickness floor (1.6 pt) follows from the cluster distance, not from a drawing's values; it was
added after seeing that hairline pairs 1.2 to 1.3 pt apart passed the clear-space test.

## Originals (head `9714c1136`, option on vs off)
Openings, hosted openings, host walls, rooms and firm quantities identical on all three plan sheets; no release doubles
a wall body; the default path is unchanged. Published page walls (off → on; previous rule): Maryborough 489 → 497 (584),
3Laurel 203 → 205 (212), Lot16 60 → 64 (93). Lot16: only the 4 freed walls change ID form. Maryborough room sides:
Cold Room 1 of 4, Freezer 2 of 4, Office none.

## Authority boundaries
Publication gate, default off; originals retention waits for the shared host after MAX's replay.

## Must not influence implementation
Which walls or room sides are wanted published, counts, areas or benchmark values.
