# Micro-gap discrimination in opening existence: default off (owner approval; MAX 7245213898)

## Observed (3Laurel host-search capture, 29 Nov)
37 of 126 unhosted-opening searches were gaps under 1 pt long and 12 more under 5 pt: two broken face lines with two
jambs a hairline apart satisfy the jamb-bounded pattern.

## Rule (`micro_gap_opening_opposition_shadow=True`, default off)
For `jamb_bounded_two_face_interruption` candidates only, in the discovery proof path (a named, seeded opening is not
touched):
- host wall thickness = spread of the structure's own face lines, measured independently of the gap;
- if the gap is shorter than that thickness **and** no line is drawn only inside the aperture (within a quarter of the
  thickness past the jambs: glazing, a leaf, a mullion), the proof abstains with
  `opening_gap_shorter_than_host_wall_thickness`. The candidate is retained; no wall or closure is invented.
The comparison is a ratio of two lengths on the same page, so it gives the same verdict at every drawing scale; no
fixed point size is used. When an authenticated scale exists, the same ratio holds in millimetres; scale is therefore
not needed for the verdict and is recorded by the measurement, not used to decide. Frames that cannot be measured keep
today's behaviour.

## Not used as evidence, and why
Wall ink that runs past the jambs is wall continuing, not opening evidence. A tag drawn near the gap is not ownership at
this stage; the originals report counts such cases for review.

## Synthetic proof
19 tests: verdicts at 0.1x, 1x and 10x scale and rotated; glazing, leaf and mullion keep a narrow opening; wall,
outside and jamb lines do not; own member lines excluded; real detector on a built PDF (tiny gap abstains only with the
option, a doorway unchanged); enabling after a proof refused; default off. 9 single-line mutants caught.

## Originals (off vs on, head `7fee7ab32`; option off at `5e2baf26f`, same default behaviour)
| drawing | openings | hosted | walls, rooms, firm values |
| --- | --- | --- | --- |
| 3Laurel | 180 → 141 | 53 → 50 | identical (292 rooms, 30 firm) |
| Maryborough plan | 330 → 211 | 71 → 18 | identical (683 rooms; no firm values on this page) |
| Lot16 | 22 → 22 | 16 → 16 | identical (61 rooms, 9 firm) |
| Q5446 page 2 | 0 → 0 | 0 → 0 | no openings on that page; not a useful test |

No opening was added and no kept opening changed host. Provenance of dropped openings:
- 3Laurel: 39 (33 under 0.5 pt, 6 of 1 to 5 pt). One was typed "door" but its gap is 0.00 pt with the wall face running
  through. Of the 3 hosted ones, all have the wall face continuing across.
- Maryborough: 119 (103 under 0.5 pt, 5 of 0.5 to 1 pt, 11 of 1 to 5 pt); the wall face continues across 111. Of the 53
  hosted ones, 50 have the face continuing; **3 have a clear gap at 0.5 to 1.0 of the wall thickness and need review**.
  One dropped opening had a tag nearby.

Review before any promotion: those 3, and the gaps at 0.5 to 1.0 of wall thickness (6 on 3Laurel, 16 on Maryborough).
Not promoted; default off.

## Must not influence implementation
Opening counts, which openings are wanted, areas or benchmark values.
