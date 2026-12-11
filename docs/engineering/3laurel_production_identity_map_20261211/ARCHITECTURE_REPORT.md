# 3Laurel identity map for the layered-plan customer list: architecture report (2026-12-11)

## Observed behaviour

- `sealed_reconciliation.py` matches a sealed row to a benchmark item only when the row's `object_identity_refs` equal
  the refs named in the identity map, and the family matches. It never reads labels, names or values.
- The map of 20 November 2026 has 45 bindings. All name ids of the earlier readers (`physical_opening_existence_*`,
  `3laurel:surface:*`). Draft PR #5208 replaces that customer list with 296 rows whose ids start `layered_plan_`, so the
  old map finds nothing in it.
- A `layered_plan_` object id is a hash of the source digest, the page and the object's box on that page. The measured
  value is not part of it, so a changed value keeps its binding and a moved box loses it.
- Every new customer row carries its box on the page (`source_trace.source_bbox`). The benchmark's object universe
  records the printed label box of 33 of the 41 openings. The other items name a room, a view or a printed callout.
- The old map has three pairs of items whose two ids are records of one physical window. See the README.

## Inference

Both sides can be placed on the same sheet, so the pairing can be computed from positions alone and checked by anyone
who holds the coordinates, without the drawing.

## Proposed change (benchmark side only)

1. `location_evidence.json`: for each of the 63 items, where the item is on the drawing (printed boxes); for each
   production object of the four scored families, its id, page and box. No values and no text from the title block.
2. `bind_by_location.py bind`: pairs them with the rules below and writes `identity_map.json` and `unbound_items.json`.
3. A test that rebuilds the map from the evidence, checks the refusals, and reconciles the new sealed run through the
   unchanged reconciler and evaluator.

| Rule | Used for | An item is bound when |
| --- | --- | --- |
| callout | openings with a printed size | the text runs along exactly one opening's gap, with its middle inside the gap and no further off than its own text height |
| faces_label | two porch entry doors | exactly one opening is the first one met going straight out from the porch label without passing right through a room |
| outside_wall_of_room | garage side door | exactly one opening on the garage boundary leads outside and belongs to no other item |
| room_label | plan rooms | exactly one object of that family contains every printed label of the item |
| plan_markers | wet rooms on detail sheets | exactly one floor contains that room's elevation markers |
| elevation_view | wall tiles | exactly one tiled zone is in the named view and holds its `SHW` or `NICHE` tag, where the item names one |

No rule picks the nearest, the first or the best value. Zero or several candidates, or one object claimed by two items,
leaves the item unbound with its reason.

## Not changed

Production code, `benchmarks/frozen_holdout/full_plan_v2/**` (truth, tolerances, evaluator, reconciler), the two earlier
maps and their tests.

## Benchmark observations that must not influence the bindings

Expected quantities are not read by the binder and are not in the evidence file. Matched and outside-tolerance results
are read only after the map is fixed. Two shower walls are outside tolerance and stay bound.
