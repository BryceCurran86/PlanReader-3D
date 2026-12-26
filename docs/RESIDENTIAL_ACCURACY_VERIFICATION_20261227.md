# Residential accuracy verification, 27 December 2026

Code checked: `b67b704d3f222fbc30f23338deecf29db3a5d3ee`. Later commits on this branch are documents only.

## 96-item score

The three houses were read again from their original PDF drawings and scored against the signed answer files. The answer files were not changed.

| House | Items | Matched | Missed | Outside tolerance | Read time while other jobs ran |
|---|---|---|---|---|---|
| 3Laurel | 63 | 63 | 0 | 0 | 241 s |
| Lot16 | 27 | 27 | 0 | 0 | 253 s |
| Q5446 | 6 | 6 | 0 | 0 | 355 s |
| **Total** | **96** | **96** | **0** | **0** | |

These three houses were used while the app was developed, so 96 of 96 does not predict the score on a new plan. The status figures below cover plans that have no answer file.

## Acacia

- Net floor area is 148.2 m², up from 110.0 m² in the version on `antigravity/planreader-unified-main` (`096c07d8b`). The entry portico is now included.
- Entry, living, kitchen and meals have no walls between them, so they are measured as one 70.2 m² space. The water tank and services in the legend are not rooms. The legend therefore does not give 14 separate traced rooms.
- Six real hinged doors are found and bound to their walls. The other two of the eight swings are fridge and pantry cupboard doors, and are not counted as doors.
- One 2.1 m² space has no name that the app can read, and is listed for review.

## Q5446 speed: target not met

| Read | Time | Target |
|---|---|---|
| First read, nothing kept | 99 s (about 155 s before) | under 45 s |
| Same plan opened again | about 38 s | under 45 s |

The output is byte-identical to the slower version, including the roof pitch, the roof tile note and the heights. A first read under 45 s would need text read at lower resolution, which risks those notes, so it was not done.

## Apartment block

One seven-level set was read from start to finish. Areas are net room floors.

| Level | Floor m² | Outside wall m | Windows and doors |
|---|---|---|---|
| Basement | 407.4 | 112.1 | 8 |
| Ground (shops) | 47.0 (review) | 39.2 (review) | 15 |
| First | 318.9 | 134.9 | 36 |
| Second | 318.4 | 134.9 | 39 |
| Third | 318.4 | 134.9 | 37 |
| Fourth | 317.9 | 134.9 | 40 |
| Fifth | 165.9 | 71.9 | 25 |

- Every floor and ceiling total is marked "Needs review", because part of each floor was not read as a room.
- Wall areas are blank. The set prints no ceiling height in a form that the app reads, and none was assumed.
- The ground-floor shops are only partly read, because their fronts are open.
- There is no answer file for this set. Selected floors were compared with the drawings by eye, not every quantity.
- `tests/test_residential_apartment_block_end_to_end.py` covers a made-up block from basement to top floor.

## Other plans

Share of take-off lines by status. "Measured" means that the app read the line from the drawing. It does not mean that somebody checked the line against an answer.

| Plans | Lines | Measured | Estimate | Needs review |
|---|---|---|---|---|
| Ten house plans | 716 | 60% | 13% | 27% |
| 47 public plan sets | 3,610 | 48% | 8% | 44% |

## Tests

3,659 passed, 20 skipped, 4 expected failures and 2 failures. Both failures are in `tests/test_gpt2_original_doorway_jamb_source_chain.py`. They belong to a retired project and also fail on the version before this work.

## Known gaps

- Window heights that are drawn on an elevation but not printed, and elevations supplied as pictures.
- Several house alterations where the outside walls do not close. Their slab line is held for review.
- Vanities are counted as one for each bathroom or ensuite, not from the drawn fixture.
- The company price-list import has tests for keeping companies apart, but no real supplier file has been uploaded on screen.
