# Wall outline continuity: one parent room for an open-plan section

Candidate topology only. No wall, opening, length, area, quantity or customer authority follows from this change. Frozen120 is unaffected
and no score is claimed.

## Observed repository behaviour (main `c338fd35e`)

`review_original_section_quantity` abstains on an undirected open-plan section with `section_parent_ring_unresolved_or_ambiguous`. The
layered builder does find the enclosure, but returns one very large region in which unrelated rooms are merged and wall gaps stay open.

Causes, in source order:

| Cause | What the source draws | What the builder did |
|---|---|---|
| Rounding | a 1.2 pt wall band stored as 1.1999... | refused the swing that closes it |
| Door frame | frame lines from the closed leaf to the next wall | not collected: short, unpaired; rooms leak beside the door |
| Wall step | both faces of a short jog between two walls | not collected: under the long-face minimum |
| Door with no wall gap | leaf, and a frame reaching a wall at both ends | no raw gap, so no closure |
| Open passage | floor pattern stops at the wall and runs on through the gap | reported as a wall breach unless a printed opening note exists |

Fixing the rounding alone is unsafe: it turns the merged region into a false candidate room. That is why the leak check below is part of
the same switch.

## Change

New module `pb_source_wall_outline_continuity_shadow.py`, reached only through the builder keyword `wall_outline_continuity`
(default `False`, dark-painted sources only). Off, the builder is unchanged and does not import it.

1. **Door frames.** The wall depth is read from the jamb strokes at each end of a closed leaf. Only strokes inside that depth, beside the
   doorway, that end on wall ink are kept.
2. **Wall steps.** Black strokes joined end point to end point between the ends of two long wall faces. Each face needs its opposite face
   drawn. Shower screens, shelves and bench ends fail this.
3. **Framed leaf doorway.** A leaf no wall gap hosts closes on its own line when its frame reaches wall ink at both ends.
4. **Floor pattern.** An evenly spaced, non-black line family that stops at the wall on both sides of a gap and runs through it unbroken
   shows an open passage. Opening ink in the gap still vetoes it, and so do the existing depth rules. No wall or chord is inserted.
5. **Leak check (fail closed).** A region whose two sides of one closed door meet only through a crack beside its frame is not a room.

`review_original_section_quantity` uses the switch as a last resort: only when it built the rings itself, no earlier reading owns the
label, and the review is not directed. Exactly one owner is needed; two abstain. The labels become **sections of one parent room**; a label
is never a measurement boundary, and area and publication fields stay empty or false.

## Not changed

Scale, the 2.5 pt snap, the 20,000 primitive cap, evidence vocabulary, quantity schema, directed review, customer output, benchmark files.

## Local evidence (private originals, read in place, counts only)

| Page | Switch off | Switch on |
|---|---|---|
| Service station floor plan | labelled section abstains; no parent | one candidate parent holding all its labelled sections; six neighbouring rooms separate |
| Duplex floor plan (filled walls) | 53 rings, 44 candidates | 53 rings, 44 candidates, same rooms |
| Service station amenities plans (3) | 156 / 139 / 133 candidates | 164 / 140 / 134; no labelled room lost |
| Other house plans (4 sets) | | no labelled room lost or merged |

Benchmark observations did not set any threshold.

## Limits

- A recess opening off a room with no drawn evidence in the gap still abstains.
- Pages over the primitive cap still abstain.
- The last resort costs one more full-page build for a section that would otherwise abstain.
- Raster pages are out of scope.
