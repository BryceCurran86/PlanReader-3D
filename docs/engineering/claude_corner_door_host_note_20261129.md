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
A native corner candidate: exactly one side has host faces (the existing role rule and equivalence), and they are one
face pair at the opening thickness; the other jamb has exactly one near face on the jamb and one far face 1.2 to 14 pt
beyond it, both crossing the whole opening band (within the snap tolerance); nothing runs through the aperture, no
second wall crosses it, and all four faces use their own source primitives. It works from source-owned wall candidates,
not from painted bodies (an earlier draft of this note said otherwise). Tests: corner positives (rotated, mirrored,
reordered), both sides occupied, one face, wrong spacing, off-centre, two face pairs, cross walls partial, beside or too
thick, two far faces, lines on the jamb, walls through or across the aperture, shared or missing source primitives.

## Originals (3Laurel and Lot16, `a3f65d3e6`, option off and on)
Nothing changed with the option on (openings, hosts, walls, rooms, firm values identical). 87 corner searches on 3Laurel,
no candidate. The four doors identified offline turned out to be gaps 0.3 pt long (drawing breaks, not doorways): three
end in ambiguous face equivalence, one has no cross wall. A gap shorter than the wall is thick now abstains. Of 126
3Laurel host searches, 37 are under 1 pt long and 12 more under 5 pt: opening existence is admitting micro-gaps.

## Boundaries
The producer only records candidates beside its unchanged binding results (`corner_jamb_candidates()`): no host,
frame, quantity or existing binding can change, with the option on or off. Frame and quantity modules are untouched
(MAX's corner-frame work, #4751, is raster-only). Synthetic proof: 26 tests, 13 single-line mutants caught.

## Must not influence implementation
Which openings are wanted hosted, counts or areas.
