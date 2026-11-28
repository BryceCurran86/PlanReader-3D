# Doors at a corner: report-only candidate producer (3Laurel, 29 Nov)

## Observed (live capture of unhosted openings, offline analysis)
- 57 unhosted openings find wall faces on one side only.
- Of the axis-aligned ones, 10 have exactly one painted wall body crossing the whole opening thickness at the other
  jamb; only **4** also have both wall faces (a face pair at the opening's thickness) on the present side.
- 27 find no wall candidate beyond the missing jamb at all; applying the endpoint tolerance gives no new host.

## Inference
These are doors at the end of a wall against a cross wall: the missing side is not a continuation but the side face of
the cross wall.

## Built (approved by MAX 7244721804 and the owner; `native_corner_jamb_shadow=True`, default off)
A native corner host: two faces of one wall on one side (the existing role rule), plus exactly one painted or checked
cross-wall body spanning the full opening band at the other jamb; the host is the present wall, the cross body recorded
as the closing jamb. Any second cross body, a partial span, an unpainted line, or a raster leg keeps the opening
unhosted. Tests: corner positives, cross walls that stop short, two cross walls, a window against a pilaster, rotations,
order, no change with the option off.

## Boundaries
The producer only records candidates beside its unchanged binding results (`corner_jamb_candidates()`): no host,
frame, quantity or existing binding can change, with the option on or off. Frame and quantity modules are untouched
(MAX's corner-frame work, #4751, is raster-only). Synthetic proof: 26 tests, 13 single-line mutants caught.

## Must not influence implementation
Which openings are wanted hosted, counts or areas.
