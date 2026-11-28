# Opening flank walls that end within snap distance of the opening: default-off experiment (MAX 7241230504)

## Observed (original Lot16 plan page, 29 Nov, head `20001340a`)
- The plan page leaves four raster openings unbound after the ordinary and G17 recovery compositions, all for
  `raster_source_band_*_source_primitive_unmapped`.
- The short flank pieces **are** source observations and **are** in the opening-local (supplemental) wall set; the
  other flank is an ordinary wall. Only the step that combines the two sets
  (`_resolve_opening_local_mixed_scope_source_band`) can bind them.
- That step admits a wall only when `_candidate_host_roles` says its end meets the opening edge within
  `max(0.5, min(2.0, 2% of opening length))` (0.5 pt here). First failing gate per opening:
  - one real flank wall ends 0.58 pt inside the opening;
  - one ends 2.48 pt inside it (the raster source line runs that far past the jamb);
  - one flank wall is a six-edge chain with a short jog, so the straight-wall test rejects it;
  - one flank (5.8 pt long, 2.6 pt thick) is too stubby for the raster line detector (length < 3 × thickness).

## Inference
The single-scope raster flank resolver already accepts a flank end within the 2.5 pt endpoint snap tolerance
(`DEFAULT_GAP_SNAP_TOLERANCE_PT`) of the authenticated flank end. The combining step's pre-filter and final
whole-wall check are stricter than the resolver they feed, so walls the same-scope path would accept are dropped.

## Proposed (default off, `flank_snap_end_tolerance_shadow=True`)
In the combining step only, the wall END may sit within the existing snap tolerance of the opening edge. Everything
else is unchanged: the wall must still be straight and parallel, extend beyond the opening by the existing minimum,
own the exact flank source primitive in the authenticated band (unchanged resolver), pass physical-equivalence, and
the existing shared-member exclusivity. The two other gates (jogged chain, stubby flank) are not touched.

## Authority boundaries
Host binding feeds opening areas, so the option stays off until MAX accepts it with original retention. No scale,
quantity, wall-candidate or benchmark file changes.

## Must not influence implementation
Which Lot16 openings or areas are wanted, expected quantities or counts. The tolerance is the repository's existing
snap tolerance, not a value fitted to the four openings.

## Second slice: source-straight flanks, `flank_source_straight_shadow` (MAX 7242315489, default off)
The six-edge flank chain is one authenticated raster source line (78.5 pt, perfectly straight); the chain leans only
where endpoints snapped onto junctions (0.3 pt jogs; one 2.5 pt piece at 6.8 degrees). In the combining step only, a
wall with no role takes axis data from its single authenticated source line when every chain point is within the snap
tolerance of that line, the chain runs one way and the line covers it. Several source lines, leaning or short lines,
strays, folds and non-simple chains get nothing. 11 further tests, 10 single-line mutants caught; originals retention
waits for the shared host. The stubby 5.8 pt flank is not built: no line source exists for it (aspect rule of the
raster line detector), so nothing independent proves it as a wall line.
