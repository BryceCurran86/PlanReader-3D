# Judging competitors where they run beside a painted wall: default-off experiment (MAX 7242315489)

## Observed (Maryborough plan viewport, 29 Nov)
For ring-edge walls with a body, the unowned "direct" competitors were mostly: bent chains that only touch the
stretch with perpendicular parts (treated as rivals wherever they go), lines made of the same body's own strokes over
the contested stretch (unowned only because the long chain continues into other bodies), and real foreign lines.

## Inference
A competitor claims a wall only where it actually runs beside it; there, ink from the body's own source paths inside
its thickness is that wall, not a rival.

## Proposed (default off, inside `bounded_wall_equivalence_shadow`)
For an unowned competitor of a wall whose body is **painted** (filled or stacked bands): only the parts of its chain
and source lines running beside the stretch within the existing reach count. None: no rival. All of them the body's
own paths inside its thickness, covering the claim, and the competitor not already published: no rival. Anything
foreign, unknown, leaning or already published stays a rival. Shared primitives, other viewport or level, owned
competitors and two-line (unpainted) bodies keep the earlier rule. Grey, green and fill-only ink are never ignored.

## Evidence (saved capture, offline)
Published walls on the page scope: baseline 489, with stacked bodies 579, with this rule 584; every earlier release
kept; no two releases claim one stretch of one body. First published room edges: Cold Room edge 2 (216.9 pt wall,
4.3 pt painted body) and Freezer edges 0 and 2 (8.6 pt body). 20 tests, 16 single-line mutants caught.

## Found while measuring (for MAX)
Of the 90 releases the earlier bounded rule added here (before this change), 79 rest on two-line "bodies" about 1.2 pt
wide, which are lines drawn twice rather than walls (one repeats at a 12.5 pt pitch, like fixtures). This rule does not
act on unpainted bodies; whether the earlier rule should also require paint is MAX's decision.

## Authority boundaries
Equivalence is a publication gate; stays off until MAX accepts it with original retention. No scale, quantity, host or
benchmark file changes.

## Must not influence implementation
Which edges are wanted published, areas, counts or benchmark values.
