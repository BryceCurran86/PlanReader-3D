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
16 tests: verdicts at 0.1x, 1x and 10x scale and rotated; glazing, leaf and mullion keep a narrow opening; wall,
outside and jamb lines do not; own member lines excluded; real detector on a built PDF (tiny gap abstains only with the
option, a doorway unchanged); enabling after a proof refused; default off. 9 single-line mutants caught.

## Must not influence implementation
Opening counts, which openings are wanted, areas or benchmark values.
