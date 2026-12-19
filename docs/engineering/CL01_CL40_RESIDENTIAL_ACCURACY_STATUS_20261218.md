# CL01–CL40 residential accuracy: status, 18 December 2026

Branch `antigravity/planreader-unified-main` (PR #5387). Commits `450bef178`, `63f1505c9`, `2175cc4b5`, `5243a6206` pushed;
`e1eb1cc7c` and this update local. Every output named here is review-only
(`quantity_authorized=False`, `commercial_publishable=False`). Frozen `reference_takeoff.json`
and source originals were not touched; originals were read in place.

"Done here" means coded, wired into `run_ordered_geometry`, unit-tested and replayed on the
original PDFs. "Earlier code, not rechecked" means an AG/T-era function exists but this
session did not re-verify it on the four plans. "Open" means not done.

## Replay (four originals, latest code)

| Plan | Route | Seconds | Change vs session baseline |
|---|---|---|---|
| Q5446 | outlined CAD (pages 0, 1) | 131–152 | 0 → 21 + 19 drawn openings; envelope, scale check, plate 2440 from elevation |
| Lot16 | raster underlay (page 2) | 31–34 | rows, regions, openings identical; additive review fields only |
| 3Laurel | native vector (page 2) | 54 (was 66–122) | rows, regions, openings identical; additive review fields only |
| Acacia | native → CAD-review fallback (page 1) | 35 | was ABSTAINED; now CANDIDATE review, 4 regions, 11 openings |

Tests: 1086 passed, 3 skipped (one environment-only test deselected: it scans local
`.claude/worktrees` copies).

## Item status

Refreshed 19 December. "Done" means coded, wired, tested and seen working on an original PDF. Every other row says what is missing.

| Item | Status | Evidence / gap |
|---|---|---|
| CL01 router, deskew | Done | Falls back to the CAD review where the native route abstains; tilted sheets straightened |
| CL02 several drawings on a sheet | Partly | Works on a made-up two-plan sheet; no real sheet of that kind found. At half size most rooms stay untraced |
| CL03 scale against dimensions | Done | Acacia prints no sizes and is listed for confirmation |
| CL04 turned and tilted sheets | Done | Turned 90/180/270 and tilted copies of the originals |
| CL05 title block | Done | |
| CL06 furniture, lettering | Partly | Room lettering no longer read as wall; Lot16 reports fixture removal incomplete |
| CL07 wall thickness | Done | Includes angled walls |
| CL08 plasterboard or stud face | Done | Read from the plan's own note: frame on Derbyshire 2020, Canterbury, Penrith; lining on 3Laurel. Where no note is printed, that is stated |
| CL09 short walls and nibs | Partly | Lot16 5, 3Laurel 49; none reported on Q5446 or Acacia |
| CL10 outer wall | Partly | Q5446, Derbyshire, NatHERS, Tarneit trace; Canterbury and QECAD stay unresolved and say so |
| CL11 dimensions to walls | Partly | Every printed size is tested at both ends. Owned: Lot16 56 of 77, 3Laurel 45 of 59, Tarneit 75 of 96, QECAD 95 of 127. The rest are listed with value and place |
| CL12 dimension runs | Done | |
| CL13 storey alignment | Done | Q5446 |
| CL14, CL19 elevations, schedules | Partly | Printed schedule tables and door notes now read. Openings with a height: Tarneit 24 of 29, Canterbury 22 of 28, Derbyshire 13 of 19, NatHERS 14 of 25 |
| CL15 100 % accountability | Partly | Every printed size is owned or listed; not all are owned. See CL11 |
| CL16 openings | Partly | Tarneit and Canterbury still list tags or openings not read |
| CL17 jambs and architraves | Done | |
| CL18 sliders, stackers, garage doors | Partly | No corner glass on any plan here to check against |
| CL20 open passages | Done | |
| CL21 every space listed | Done | Named, or listed as unresolved |
| CL22 open-plan rooms | Partly | Open-plan spaces stay one measured region; merged rooms now part at walls and doorways |
| CL23 zones, no duplicates | Done | |
| CL24 stairs | Done | Q5446 opening 5.86 m2 and the 1.03 m2 space under the stair |
| CL25 Acacia, apartments | Partly | Apartment: every named room on the two unit floors traces, balconies apart. Acacia: laundry and bathroom names not read |
| CL26 heights fail closed | Done | Also read between level labels, storey by storey, from ceiling-plan notes and the pitching height |
| CL27 raked ceilings, gables | Partly | Lot16; pitch is not tied to a room on the others |
| CL28 bulkheads, skylights | Done | Unsized skylights are removed or held for entry |
| CL29, CL30 roofs, eaves | Partly | Nothing is measured where the outer wall or eave width is not read |
| CL31 finishes | Partly | Floor finish printed under a room name goes with that room; wall finish is not tied to a wall face |
| CL32 floor extension | Done | 3Laurel bathroom traces 5.16 m2 against 5.17 m2 printed |
| CL33 wall tiling | Partly | Measured where elevations draw the tiles (3Laurel 34.4 m2). Lot16 does not draw them, so its 63.7 m2 is a flagged assumption |
| CL34 square set, cornice | Done | Read by room from the notes |
| CL35 framing | Partly | Wall runs only where the outer wall is traced; truss spacing only where printed |
| CL36 cabinetry | Partly | Measured on Lot16 and 3Laurel; abstains on Acacia |
| CL37 waterproofing, electrical | Partly | Shower walls measured where elevations draw them; otherwise a stated allowance. A wet room joined to a dry one is not measured |
| CL38 keys and cents | Done | |
| CL39 publication blocked while unresolved | Done | |
| CL40 tests, CI, 45 s | Partly | Under 45 s: Lot16, Acacia, NatHERS, Derbyshire. Over: Canterbury 51, QECAD 64, 3Laurel 66, Tarneit 94, Q5446 107, Manor 224 |

## Why Q5446 is not under 45 s

Profile of one run: page-title recovery reads each sheet's title bands once (39 OCR calls,
~85 s, no repeats), the outlined floor-plan reader 8 calls (~26 s), height sheets 2 calls
after the cache. All three run the same RapidOCR detector on the six available cores.
Reducing further means reading less (lower resolution or fewer bands), which changes OCR
output and needs its own accuracy check; not done.

## Tried and not kept (18 December, later)

Closing every detected door, window and slider gap in the outlined route's room mask before
room extraction (open passages left open): Acacia regions identical with it on or off (its
rooms stay open through the six abstained swings and undetected SD1/SD2/SD5/SD6/W-gaps);
Q5446 ground split off GUEST 7.8 m² and first floor split three bedrooms, but also produced
an 11 m² region labelled WC. Mixed result on a plan whose region areas feed scored floor
items, so it was reverted. Acacia room tracing (CL25) needs its slider/window frame
convention (a frame line drawn across the opening) recognised as an opening first.

## CI on the pushed head

PR head `064b76711` (contains `5243a6206`): 134 checks pass, full-regression shards were
still pending at the time of writing, 1 failure: `web-viewer` (VR editor headless-browser
control test timing out on the "Connected draft building shell" summary). The same job also
failed on `79a3d3139`, `d792f3fda` and `2c40d249a`, before these commits; it does not touch
the Python changed here. Locally, `tests/test_source_roof_covering_authority.py` has two
failures that also fail with this work stashed (they read a locally cached Lamu PDF).

## Opening tags and corner gaps (18 December, later)

Kept (`fc30c2e29`): an opening tag binds only beside its own gap (within its length along the
wall, within 900 mm across). Removed wrong labels on Q5446 (W02, W10) and Acacia (SD1) open
passages; W02 now labels a window. Nothing else changed in the replay.

Dropped: a gap may end at a perpendicular wall (corner). Found Acacia SD1, the living-room
east slider and the bedroom 1 slider, but added 16 false windows on Q5446 where interior
fittings draw thin lines inside a wall band.

CI update on `064b76711`: 140 pass, 8 pending, 5 fail. `web-viewer` as above. `shard (3.13/3.14, 0)`
fail on one test, `tests/test_saas_pages_and_deploy_smoke.py` (HTTP 404 in the deploy smoke
report; test added in `d792f3fda`, SaaS pages); 10279 other tests in that shard pass.
`test (3.13/3.14)` only aggregate the shard result. None of the five touch the residential
Python changed here.

## CL07 drawn-face wall thickness: measured, not wired

Wall-face reconciliation abstains on Q5446 and Acacia (`authenticated_wall_thickness_required`):
outlined-text plans have no readable printed wall figure. Separation of paired heavy faces,
length-weighted, rounded to 5 mm:

| Plan | ≥0.7 pt faces | ≥0.45 pt faces | Printed (authenticated) |
|---|---|---|---|
| 3Laurel p2 | 70 (40.8 m), 90 (15 m) | same | 70 internal, 220 external |
| Q5446 p0 | 145 (12 m), 150 (10 m) | 105 (4 m), 95 (4 m) | none |
| Q5446 p1 | 145 (0.4 m) | 95 (4 m), 100 (3 m) | none |
| Acacia p1 | 150 (31 m), 255 (20 m) | same | none |

The 3Laurel internal value agrees with print, but its 220 mm external wall is a filled shape
and never appears as a face pair; Q5446 covers ~22 m of ~146 m of wall and changes with the
stroke-weight threshold; whether drawn faces are structural or finished (CL08) is not known.
Not wired: it would hand reconciliation a guessed structural thickness.

## Recheck of earlier-era stages on the four replays (no code change)

| Item | Q5446 p0/p1 | Lot16 | 3Laurel | Acacia |
|---|---|---|---|---|
| CL11/12 dimension hashes unmatched | 0 / 0 | 67 | 98 | 0 |
| CL13/14 multi-sheet alignment | ALIGNED_EVIDENCE, 3 linked sheets, 0 scale-aligned | 10 linked, 7 scale-aligned | 8 linked, 4 scale-aligned | 5 linked, 5 scale-aligned |
| CL19 tabular schedules | no schedule rows | no schedule rows | no schedule rows | schedule page 10 found, 0 rows |
| CL23 fixture sub-region consolidation | ABSTAINED (no thickness) | CONSOLIDATED 7 | CONSOLIDATED 1 | ABSTAINED (no thickness) |
| CL38 duplicate opening keys | 0 / 0 | 0 | 0 | 0 |

Reading: CL38 holds (no duplicate opening keys). CL19 produces no schedule rows on any of
the four plans, so schedule-to-elevation binding is not exercised. CL11/12 leave 67 (Lot16)
and 98 (3Laurel) dimension hashes without a bound wall owner; Q5446/Acacia report 0 because
their outlined text yields no hash-bound figures, not because chains reconcile. CL23 depends
on a wall thickness, which outlined plans lack (see CL07).

## CL25 Acacia: glazed wall sides now close rooms

Cause: Acacia draws sliders and windows (SD1/SD2/W1/W2...) as dark 0.24 pt frame lines; the
outlined room mask only admitted frame strokes >= 0.35 pt, so whole glazed room sides were open.
Rule (`_thin_wall_face_frame_lines`): a thin dark axis line is admitted only when it lies on a
drawn wall bar's face line and has a partner line one wall thickness away (how a frame in a wall
is drawn), and then passes the same extent, length (250 mm-18 m) and wall-end checks as every
other frame stroke. Fixture and furniture lines do not form such pairs.

| Plan | Before | After |
|---|---|---|
| Acacia p1 | BEDROOM 1 + 3 unlabelled scraps | LIVING/ENTRY/KITCHEN/MEALS open plan (66.5 m2, also takes POWDER ROOM through its door), WINTER COURT 18.2, BEDROOM 1 10.0, BEDROOM 2 9.3, 2 scraps |
| Q5446 p0 | | identical |
| Q5446 p1 | | new WC 1.18 m2 (real room closed by its W17 frame; checked on the drawing); two neighbouring unlabelled regions -0.2/+0.4 m2 |
| Lot16, 3Laurel | | identical (native route) |

The six Q5446 benchmark items bind to tiled-face and alfresco producers whose regions are unchanged.
Still open on Acacia: powder room leaks through its doorway; KITCHEN/MEALS legend numbers are inside
the open-plan region but not bound as labels; laundry, bathroom, carport, living court, water tank and
services not traced.

### CL22/CL25 follow-up: doorways closed along drawn door swings

`_swing_doorway_chords`: each drawn swing arc (solid or dashed, from `find_swing_arcs`) offers its two
axis-aligned radii (hinge to arc end) as frame-stroke candidates. They pass the room mask's existing
rule that both ends touch a wall, so the closed-leaf line across the doorway is kept and the open leaf
(ending in the room) is not. This closes doors beside wall corners that the straight-gap bridge misses.

| Plan | Effect (checked on the drawings) |
|---|---|
| Acacia p1 | BATHROOM (5.15 m2) separated from the open plan; its red room number "9" is not read by OCR so it stays unlabelled |
| Q5446 p0 | GUEST (7.79 m2) separated from the kitchen/entry region; under-stair store and the cupboard by W10 separated |
| Q5446 p1 | 32 m2 "BED / W.I.R" blob split into BED 2, BED 3, BED 4 and the hall |
| Lot16, 3Laurel | identical |

Acacia still open: POWDER ROOM and LAUNDRY join the open plan; OCR misses red room numbers 5, 6, 7, 9.

### CL25 follow-up: one-sided doorway face lines

Cavity-slider doorways (Acacia powder room, laundry) are drawn with a single thin line on one wall face;
the slider leaf sits inside the wall band. Such a face line is now also admitted when one of its ends
touches a drawn wall bar. Acacia: POWDER ROOM (2.01 m2) and LAUNDRY (1.90 m2, unlabelled: OCR misses its
red "5") now separate. Q5446, Lot16, 3Laurel identical.

Acacia now traces every walled interior space: open-plan living/entry/kitchen/meals (57.1 m2), powder,
laundry, bathroom, bedroom 1, bedroom 2, winter court. Carport, living court, water tank and services
have no enclosing walls and are correctly not traced. Remaining: laundry and bathroom labels (red room
numbers not read by OCR), laundry tub bench strip split off as a 1.08 m2 scrap (fixture consolidation
needs a wall thickness, see CL07).

## CL25 apartment plan: NSW Manor Homes (four units)

`other plans/09_NSW_Planning_Manor_Homes_01_Studio_Johnston.pdf`: ground floor (units 1-2) page 17, first
floor (units 3-4) page 18, site page 2. Before: all three pages abstained (native exterior gate, then the CAD
review found no closed rooms). Cause: walls are unstroked 25% grey solid fills, lighter than the 22% wall-ink
limit. `_solid_wall_fill_polygons` admits neutral fills up to 35% grey whose thickness (2 x area / perimeter)
is 40-300 mm and length >= 300 mm.

After (page 17): BED 02 x2, BATH 01 x2, LDRY x2, UNIT SERVICES x2, lobby (split in two along the mirror line),
STAIR. Page 18: same units plus two 73 m2 merged living regions. Still open: BED 01, BATH 02 and
living/kitchen/dining leak through windows and doors drawn outside the solid wall fills; page 2 (site) has no
checked scale. Four reference plans: rooms and outputs unchanged (Acacia wall-inventory hash only).

## Audit of remaining earlier-era items (four replays, r15)

| Item | Finding |
|---|---|
| CL01 deskew, CL04 rotation/skew, CL02 multi-viewport | Not exercised: all five plan sheets are unrotated A3 with one plan viewport each. No evidence either way. |
| CL06 furniture filter | Lot16 source cleanup reports original retained, fixture removal incomplete; outlined route excludes < 0.35 pt fixture lines and now admits thin lines only as paired/anchored wall-face frames. |
| CL09 short walls/nibs | Lot16 5, 3Laurel 49 recovered; Q5446 and Acacia 0 (structural authentication abstains without a wall thickness, CL07). |
| CL15 hash accountability | Lot16 67 and 3Laurel 98 dimension hashes without a bound wall owner (not 100%). |
| CL22 complex rooms | Door-swing closure now separates Q5446 GUEST and three first-floor bedrooms; L-shaped and open-plan regions trace as single regions. |
| CL24 stair voids | No stair void or under-stair store reported on Q5446 (two storeys); under-stair store now traced as an unlabelled region only. Not done. |
| CL27/CL28 ceilings | Lot16 raked zones + skylights (12 deg); 3Laurel bulkhead + square-set (25 deg); Q5446 and Acacia: no features. Q5446 prints "DENOTES 300mm DEEP BULKHEAD TO PLASTER FACE" (read by OCR) but the ceiling-feature stage reads native text only. Gap; that stage's files are being edited by another session, so not changed here. Room pitch assignment unauthenticated on all four. |
| CL31-CL34 finishes | Wall finish observations: Lot16 6, 3Laurel 12, Q5446 0, Acacia 0; physical face assignment unauthenticated on all. |
| CL35 framing | ACKNOWLEDGED_PARTIAL on all four. |
| CL36 cabinetry | MEASURED Lot16/3Laurel; partial Q5446; abstained Acacia. |
| CL37 waterproofing/electrical | Costed rows only where a source sheet exists; Q5446/Acacia electrical and plumbing abstain. |
| CL38 | Fixed (above). |

## 96-item residential score (Lot16 27, 3Laurel 63, Q5446 6); Frozen120 and Maryborough not used

Method: `tools/gpt3_owner_all_source_role_handoff.produce_all_source_roles` per project with the official
worker settings (native input coverage, finish text shadow, abstention receipts, layered building ceilings,
chain room areas), originals read in place, then
`benchmarks/frozen_holdout/full_plan_v2/run_selected_project_scoreboard.py` for the three projects with the
committed maps in `docs/engineering/benchmark_identity_maps_20261211`. Each run in a clean git worktree.

| Commit | Within tolerance | Outside | Missed | Unsupported extra outputs | Lineage conflicts |
|---|---|---|---|---|---|
| `79a3d3139` (before this session) | 91 | 3 | 2 | 238 | 0 |
| `47886a29a` (this session's code) | 91 | 3 | 2 | 238 | 0 |

The three sealed runs are byte-identical between the two commits, so this session's changes do not move
the 96-item score. All 96 items are executed. Failing items (same in both):

| Item | State |
|---|---|
| lot16-floor-ensuite-area | outside tolerance (30.8%) - the L-ensuite case of the Dec 13 ruling |
| lot16-ceiling-ensuite-raked-12deg-area | missed - same ensuite |
| 3laurel-ceiling-gf-living-area | outside tolerance (6.5%) |
| 3laurel-ceiling-main-living-area | outside tolerance (5.5%) |
| q5446-first-bath-floor-tiling-area | missed |

This local reproduction gives 91/96, not the 94/96 frozen / 96/96 recorded in the launch runbook; the
difference predates this session and is in the 3Laurel living ceilings and the Q5446 first-floor bath.

### Follow-up: the five failing items explained

| Item | Cause | Status |
|---|---|---|
| q5446-first-bath-floor-tiling-area | Stale map: bound face f821644c, the 12 Dec bathroom face cut at the bath-tub line (4.128 m2). Production now traces the whole BATH (face de7e1684, page 2 first-floor viewport, same room box), 5.844 m2 vs truth 5.8446 | Fixed by map-only commit b2a5dfb0f (bound by room/page/viewport evidence) -> 92/96 |
| 3laurel-ceiling-gf-living-area, -main-living-area | Committed truth is printed gross areas 60 / 168.1. Owner ruling (inside-face + 10 mm) is PR #5272, still OPEN: 56.094 / 158.925. Production outputs exactly 56.094 / 158.925 | Needs #5272 merged (it edits reference_takeoff.json, which this goal must not touch) -> 94/96 |
| lot16-floor-ensuite-area | Committed truth 5.491 m2; owner ruling (whole L) is 7.181 m2 in PR #5287, still OPEN. Production outputs 7.181 | Needs #5287 merged -> 95/96 with #5272 |
| lot16-ceiling-ensuite-raked-12deg-area | Ruled truth 7.341 m2 (#5287). Production derives 7.471 m2 gross but withholds it: `native_ceiling_feature_present_but_composition_unresolved` (SKYLIGHT printed in the room), a deliberate gate added 14-15 Dec | Stays missed even with #5287; the skylight void needs source evidence. Gate not weakened |

Score on committed truth with current maps: 92 within / 2 outside / 2 missed / 0 lineage conflicts.

Correction: an earlier revision of this section said the Lot16 ruling branch was never committed. It is PR #5287.

### Skylights with no size (owner rule, 18 December 2026)

A skylight the plans give no usable size for no longer holds its ceiling back. The ceiling is published as if the
skylight were not there, its description starts "SKYLIGHT NOT DEDUCTED, SIZE NEEDED", and the app asks for the size
under the page header as soon as plans are read (`pb_skylight_size_requests.py`): enter it, keep the ceiling
undeducted, or leave it in review. The size entered survives re-reading the same plans; a row changed by hand is never
overwritten. Unsized bulkheads, coffers, soffits and access hatches are still held back.

The Lot16 ensuite ceiling is now published at 7.471 m2, so nothing in the 96 is missed. This replaces the "withheld"
status in the table above. Scores with this change:

| Truth used | Within | Outside | Missed |
|---|---|---|---|
| Committed truth | 92 | 4 | 0 |
| With the rulings in open PRs #5272 and #5287 (scored in a throwaway copy; no truth file changed here) | 96 | 0 | 0 |

### Apartment plan: bedrooms and bathrooms (CL25)

On the Manor Homes sheet (PDF page 18) all four bedrooms and all four bathrooms now trace; before, both BED 01 and both
BATH 02 leaked. Two general rules were added to `pb_residential_ingestion_suite.py`:

- a dark-grey hairline is a window line only where it reaches a wall and crosses a gap in it (a wall's own outline is
  drawn the same way and must not thicken the wall);
- a small solid block flush against a solid wall (a wall end or door jamb drawn separately) is part of that wall.

| Room | Before | After |
|---|---|---|
| BED 01 (both units) | leaked | 10.7 m2 |
| BATH 02 (both units) | leaked | 4.3 m2 |
| BED 02 (both units) | 9.9 / 9.8 m2, robe included | 8.8 m2, its neighbour's robe separate (0.8 m2) |

Full replays of Lot16, 3Laurel, Q5446 and Acacia are identical before and after. The printed sheet gives no room
areas, so these sizes were checked by eye against the drawn walls, not against a reference. Living, kitchen, dining
and hall are one open space and still leak on this page.

### Keyed bulkheads (CL28)

Q5446 prints a hatched swatch beside "DENOTES 300mm DEEP BULKHEAD". `pb_residential_bulkhead_hatch.py` learns that hatch
(angle, pen, colour, spacing) and measures every matching patch on the same page: 7 on the ground floor and 5 on the
first floor, all visible on the drawing. Where the opening is dimensioned the lengths agree within the spacing of the
hatch (90 mm): 1507 against 1500, 2011 against 2020, 1113 against 1130, 770 against 820. The first-floor key was garbled
by OCR, so only that line is read again at 300 dpi; page-wide OCR is unchanged.

Length, width, printed depth, underside area and the area of one face are review evidence. Which faces are exposed is
not assumed, so nothing is added to the ceiling quantity. Lot16, 3Laurel and Acacia print no such key and report none.

### Q5446 speed, with identical output

| Plan | Before | After |
|---|---|---|
| Q5446 (two floor plans) | 149 s | 96 s |
| Acacia | 39 s | 31 s |
| Lot16 | 32 s | 31 s |
| 3Laurel | 53 s | 51 s |

The full results of all four plans are identical before and after (field-by-field comparison). OCR resolution, models and
settings are unchanged. Two changes:

- The search for thin wall lines compares each line only with lines near its level (7.4 s to 1.0 s on Q5446).
- `pb_parallel_ocr_reads.py` reads up to three images side by side. On 38 title-block images and 12 plan-page images the
  words, boxes and scores were exactly those of one-at-a-time reading. One inference thread per reader changed some
  scores, so it is not used.

Side-by-side reading needs about 1.9 GB of free memory for two readers and 2.6 GB for three. A small server keeps reading
one image at a time, at the old speed. Parity was measured on Windows only.

Q5446 is about 48 s per floor plan, still above the 45 s target when its sheets are counted per plan, and 96 s for the set.
What remains is mostly OCR with every core busy.

### Stair openings (CL24)

`pb_residential_stair_wells.py` finds a stair from evenly spaced treads with an UP or DN mark, and extends it to the drawn
walls. On Q5446 it finds the stair on both floors: 240 mm going, upstairs opening 2213 x 2649 mm, 5.86 m2 (the plan prints
"2250 STAIR VOID"). On the ground floor it names the enclosed region under the upper flight as the under-stair space.
Acacia and the two apartment pages report no stair.

The multi-storey step now takes the opening off the upper floor only where a counted room covers it. It also used to
subtract a room named "Stair" twice; that is fixed. On Q5446 no named upstairs room covers the opening, so nothing is deducted.

### Room lettering read as wall, and stair alignment (CL06, CL13, CL21)

Outlined CAD draws bold room names as solid shapes. They were read as wall and bridged to the nearest real wall, which cut
notches into rooms and made them too small. Ink wholly inside a word OCR has read is now lettering. "MASTER", "M.P.R" and
"LDRY" are also recognised as room names.

| Q5446 room | Before | After |
|---|---|---|
| Bed 2 with its walk-in robe | 8.70 + 0.85 m2 | 11.82 m2 |
| Bed 3 with robe entry | 8.88 m2 | 10.32 m2 |
| Bed 4 with robe entry | 6.27 + 1.62 m2 | 9.40 m2 |
| Master with robe entry | 20.60 m2, unnamed | 22.14 m2 |
| M.P.R | 7.43 m2, unnamed | 8.18 m2 |
| Guest with robe | 7.79 m2 | 11.13 m2 |
| Upstairs named rooms | 38.3 m2 | 73.6 m2 |

The printed first-floor area (121.81 m2) is gross: it also holds walls, halls, the stair and cupboards. The halls carry no
printed name and stay unnamed. These rooms were checked by eye against the drawing; the sheet prints no net room areas.
The provisional, unpublished Q5446 cost estimate rises with the corrected areas. Lot16, 3Laurel and Acacia are unchanged.

Floors are lined up on the stair they share when each level shows exactly one and the two agree, instead of on the corner
of whichever rooms happen to be named.

### Run time per plan (CL40, 19 December)

| Plan | At the start | Now | Per floor plan |
|---|---|---|---|
| Q5446 (two floor plans) | 149 s | 89 s | 44.7 s |
| 3Laurel | 53 s | 42 s | 42 s |
| Lot16 | 32 s | 31 s | 31 s |
| Acacia | 39 s | 27 s | 27 s |

All are under 45 s per floor plan on the six-thread Windows test machine; Q5446 has almost no margin and a slower or busier
machine will exceed it. Full results were compared field by field after each step and did not change.

The later gains come from doing repeated work once per run: page text (506 readings of 10 pages on Q5446), dimension
evidence, sheet roles, and decoded drawings. The drawing store keeps its 32 MB limit on small servers and may use 192 MB
when at least 2 GB is free.

### Sheets filed sideways or upside down (CL04, 19 December)

Before: turning any of the test plans lost the floor plan or its geometry. Now each sheet's reading direction is found
from its text, or from its drawn lettering when the set shows no floor plan, and the sheet is traced from an upright
copy. The report keeps the original file as its source and stores the map back to the original page.

| Plan | Turned copy | Measured values | Different from upright |
|---|---|---|---|
| Lot16 | content turned 270 | 2,002 | 0 |
| 3Laurel | page turned 90 | 3,882 | 0 |
| Q5446 | page turned 270 | 2,799 | 0 |
| Acacia | page turned 90 | 668 | 0 |

Lot16 and Acacia also kept their rooms at all six turns (90, 180 and 270, by page setting and by content); Acacia's
areas were compared there, Lot16's only by room names and count. These are turned copies of our plans, not sheets a
customer filed that way.

Not covered: an outlined set in which only some sheets are sideways while a
floor plan is already readable. Checking drawn lettering adds about 33 s on Q5446, only when no floor plan was found.

### Slightly tilted sheets (CL04, 19 December)

Tilt up to 3.5 degrees is read from the sheet's text, then its ruled lines, then (scans only) the picture, and removed in
the same upright copy. Tilted copies of the four plans, traced in full:

| Plan | Tilt | Result against upright |
|---|---|---|
| Lot16 | 1.7 | all 2,076 values the same |
| Acacia | -2.5 | all 704 the same |
| 3Laurel | 0.8 | all 1,904 take-off values the same |
| Q5446 | 3.0 | one door reads its printed 720 instead of the drawn 770.5; everything else the same |
| Q5446 | -1.2 | all 2,859 shared values the same; 44 fields on the upright side have no counterpart |

Scan tilt is measured to about 0.05 degrees on drawn test scans. No full take-off from a real scanned house plan was
compared. In the local library of drawings, no straight sheet was flagged.

The tilted Q5446 runs exposed two faults that did not depend on tilt, both fixed:

- **CL01**: "ELECTRICAL FIRST FLOOR PLAN" counted as another storey whenever its title could be read. Service plans of a
  storey are no longer measured as floor plans.
- **CL11**: LIVING could take 3710 (size over the walls) instead of 3230 (the room), because both are printed at the same
  place. The figure that the drawn walls agree with is now taken.

### Scale against dimension chains (CL03, 19 December)

Each printed size is matched to the drawn interval it is centred on (by position, never by length), and printed size over
drawn length is compared with the scale in use. At least three chains, with both directions represented, must agree within
0.5% (or 5 mm on short intervals).

| Plan sheet | Sizes agreeing | Chains across / down | Measured scale error | Result |
|---|---|---|---|---|
| Lot16 | 77 of 78 | 12 / 19 | -0.013% | VERIFIED |
| 3Laurel | 51 of 73 | 12 / 11 | -0.004% | VERIFIED |
| Q5446 ground | 80 of 88 | 13 / 17 | +0.010% | VERIFIED |
| Q5446 first | 72 of 77 | 11 / 14 | +0.035% | VERIFIED |
| Acacia | none printed | | | Cannot be checked |

A scale the chains contradict, or one that cannot be checked, is now listed for review and blocks sign-off. Before this,
Acacia's unchecked scale was not mentioned. The first floor of Q5446 is no longer called unverified; its outside walls
still differ from the printed overall sizes and that is listed separately. 3Laurel's 22 other sizes were not each
explained; the ones inspected sat over a wall thickness or a different interval.

Run time varies on the test machine: Q5446 took 89 to 100 s over eight runs on the same day (45 to 50 s per floor plan),
with the same spread before this change. Treat the 45 s target as borderline for Q5446, not met with margin.

### Sub-dimensions against overalls (CL12, 19 December)

Each overall size is compared with the run of printed sizes drawn over exactly the same length on a parallel line, wall
thicknesses included, to 2 mm.

| Plan sheet | Runs that add up | Disagree | Runs with an unread part |
|---|---|---|---|
| Lot16 | 23 | 0 | 25 |
| 3Laurel | 1 | 0 | 1 |
| Q5446 ground | 5 | 0 | 15 |
| Q5446 first | 6 | 0 | 15 |
| Acacia | no dimensions | | |

A disagreement is listed for review and blocks sign-off. A part with no printed size, or one the reader missed, is listed
as a gap and never filled from the drawing. 3Laurel reconciles only one run: most of its runs do not share both ends with
a printed overall.

### Spaces counted once (CL21, CL23, CL38, CL39, 19 December)

Audit of all four plans' outputs: no duplicate room, opening or rate keys; every costing line equals quantity x rate; line,
subtotal, GST and grand totals agree to the cent; no quantity is authorised for quoting.

It also found the same space measured more than once on the outlined route. Fixed:

- LIVING, FAMILY and MEALS lie inside Q5446's traced open-plan room. Floors already left them out; ceilings, wall lining,
  skirting, cornice and internal framing counted them again.
- Outdoor spaces (alfresco, porch, court) were lined on every side like a room. They are now listed separately.
- ALFRESCO and PORCH were drawn over the dimension strip above the plan, and the porch was counted twice (PORCH, POR').
  A room now stands at its label in the building; a printed area with no printed sides goes to the traced space.
- The building summary reported no stairs unless a room was named one.

| Quantity | Q5446 ground before | after | Acacia before | after |
|---|---|---|---|---|
| Wall lining m2 | 528.6 | 345.4 | 309.6 | 265.0 |
| Ceilings m2 | 183.0 | 136.2 | unchanged | |
| Floors m2 | 139.8 | 137.3 | unchanged | |
| Skirting m | 130.5 | 83.9 | unchanged | |
| Cornice m | 223.3 | 148.2 | 114.7 | 98.2 |
| Unpublished estimate inc GST | $113,662 | $100,298 | $67,432 | $62,950 |

Lot16, 3Laurel and Q5446's first floor did not change. None of these corrected figures has been compared with a signed
take-off; the shapes were checked on the drawing by eye.

### Drawings sharing a sheet, and reduced sheets (CL02, CL03, 19 December)

- **A plan beside a detail, section, elevation or roof plan** was refused. The other drawing is now cleared from a
  temporary copy when blank paper surrounds it, and the plan is traced alone. If they touch, the sheet is still refused.
  Checked by drawing a "TYPICAL DETAIL, 1:20" in blank paper on each original plan sheet: Lot16 (15,940 values) and Acacia
  (5,998) identical; Q5446 differs in 12 text-box positions; 3Laurel's quantities, rooms, openings and total are identical
  (opening numbers are dealt in another order).
- **A sheet saved at another paper size.** The Tarneit plan (`other plans/07_Lot646`) prints 1:75 but is an A2 sheet saved
  at A3. Its printed sizes agree on 37.42 mm/pt against 26.46, so areas came out at half. Ten or more agreeing printed
  sizes in both directions now set the scale, and the review list says so. It now checks as VERIFIED.
- A clock time such as 1:50:18 is no longer read as a scale; of several printed scales, the one nearest the plan's title is used.
- A plan whose title stands beside it, with a legend, is no longer refused (`other plans/19_QECAD_CD_Set_01`).

Not done: several floor plans on one sheet, each measured at its own scale. The one real plan-and-roof sheet found
(`extra_CP_Drafting`, US feet and inches) stays refused: its roof is a picture and a watermark crosses both drawings.
Elevations of a reduced set still use their printed scale; the review list asks for them to be checked. The Tarneit plan's
openings are not found yet.

### Openings on other offices' plans (CL16, 19 December)

Four of seven other plans tried returned no openings. Walls were only recognised when drawn at 0.7 pt or heavier. Fixed:

- The wall line weight is now read from each sheet. The drawn door swings decide it: the right reading is the one where
  most swings close across a wall gap. The usual weight stays when it already explains half of them.
- A door hung hard against a cross wall is found, but only when its drawn swing confirms it.
- A door arc drawn as separate touching chords is one swing, and the leaf's end line no longer counts as wall.
- A wall-weight line that has lost its CAD layer name still rules out a gap (it made brick piers look like windows).
- The review list names the printed window and door tags when more are printed than were read, and counts unresolved swings.

| Plan | Doors before, after | Windows before, after | Printed tags still short |
|---|---|---|---|
| Canterbury (10) | 0, 8 of 8 swings | 0, 3 | 11 window tags |
| NatHERS upper (01) | 0, 10 of 10 swings | 0, 0 | 12 window tags |
| Tarneit (07) | 0, 7 | 0, 0 | 10 window, 21 door tags |
| Derbyshire (02) | 0, 4 | 4, 3 | 15 window, 15 door tags |
| QECAD 01 (19) | refused, 8 | refused, 21 | none printed |
| Acacia | 2, 4 | 6, 6 | none printed |
| Noosa (08, angled walls) | 0, 0 | 0, 0 | 4 window tags |

Lot16, 3Laurel and Q5446 quantities did not change. Boxes were checked on the drawings by eye; no signed opening schedule
exists for these plans. The window counts above were then improved; see the next section.

### Windows drawn inside an unbroken wall (CL16, 19 December)

Many offices run the wall's face line straight past a window, so there is no gap to find. Such a window is now read when
a printed window tag stands beside it, a jamb line crosses the wall at each end, at least three frame lines start and stop
between those jambs, and the wall carries on past both. Two lights either side of a mullion are one window; a pier between
two windows is wall.

| Plan | Printed window tags | Windows read before, after |
|---|---|---|
| Canterbury (10) | 11 | 3, 11 |
| NatHERS upper (01) | 12 | 0, 12 |
| NatHERS lower (01) | 3 | 0, 2 |
| Tarneit (07) | 9 | 0, 9 |
| Derbyshire (02) | 15 | 3, 9 |

Canterbury's widths agree with the size codes printed beside the windows (for example SF1216 read 1570 to 1580 mm, AF0918
read 1803 mm). NatHERS prints 1810 mm for W1, W12, W14 and W15; they
read 1809 to 1812 mm. Derbyshire's unread ones are mostly corner glass and one window over a bench; the review list still asks
for them. All four main plans are unchanged.

### Doorways with a line across them, and tagged sliding doors (CL16, 19 December)

A swing door is now read when its closed leaf reaches between two drawn jambs and the same wall carries on past both, even
if a threshold or face line runs across the doorway. A printed door tag beside a drawn frame with no swing is also a door;
a tag that already has an opening beside it is not used again.

| Plan | Drawn swings resolved before, after | Doors read before, after |
|---|---|---|
| QECAD 01 (19) | 8 of 18, 18 of 18 | 8, 18 |
| Tarneit (07) | 8 of 13, 13 of 13 | 7, 12 (one is a pair) |
| Canterbury (10) | 8 of 8, 8 of 8 | 8, 10 |
| NatHERS lower (01) | 0 of 1, 1 of 1 | 0, 1 |
| Derbyshire (02) | 2 of 5, 3 of 5 | 4, 5 |

QECAD's doors sit on their printed 720 and 820 labels. Canterbury's two sliding doors read 1480 and 2410 mm beside the
printed SF2415 and FS2424. All four main plans are unchanged. Still unread: robe sliders and stackers drawn beside the
wall line, cavity sliders, roller doors, Acacia's entry door and the door to room 8, and all angled walls (Noosa).

### Acacia openings that run up to a crossing wall (CL16, CL25, 19 December)

- A window or sliding door between a wall end and the face of a wall standing across is read when both sill lines and the
  glass between them fill the gap and none runs past it.
- A swing door hung hard against a crossing wall is read when the wall on its other side runs on at wall line weight, so
  fridge and pantry cupboard doors beside a bench are still left out.
- A door whose arc ends slightly off the hinge line now matches its own gap (Acacia's entry door with its side window).

Acacia: 11 openings before, 19 now: 6 doors and 13 windows or sliding doors, every one seen on the drawing (W1 is the
entry door's side window). The two unresolved swings are the fridge and pantry. Its draft estimate moves from $63,557.35
to $63,317.01. SD2 and SD5 are counted as windows because their sideways tags were not recognised. Derbyshire's last two swings also resolve (5 of 5, 7 doors). Lot16, 3Laurel and Q5446 are unchanged.

### Cavity sliders (CL18, 19 December)

A cavity slider is read where a wall gap has a door leaf of its own width (within 150 mm) drawn sliding into the wall at
one end and reaching into the gap. No label is needed. A first version that looked for a leaf in a wall without a gap gave
eleven results, all false, and was dropped.

| Plan | Cavity sliders read | Check |
|---|---|---|
| QECAD 01 (19) | 2 | 821 and 813 mm beside two printed "820 CSD" |
| Canterbury (10) | 1 | 954 mm gap, 920 mm leaf, printed "2340x920 CSD" |
| Tarneit (07) | 3 (were open passages) | tags D-05, D-19, D-22 |
| Derbyshire (02) | 1 (was "door") | tag D14 |
| Acacia | 3 new | seen on the drawing |

Not read: two on Acacia whose 1020 mm leaf is narrower than its 1200 mm passage, and Derbyshire's D4, D7, D9 and D10.
Acacia now has 22 openings; its draft estimate moves from $63,317.01 to $64,194.75. Lot16, 3Laurel and Q5446 are unchanged.

### Roof, eaves and slab per storey (CL13, CL29, CL30, CL35, 19 December)

Three faults in the priced draft, found by comparing eaves length with the outside wall length:

1. Fascia and gutter came from joining the rooms. Gaps wider than the join stayed open and both their edges were counted
   (Q5446 ground 105 lm and Acacia 116 lm, on outside walls of 57 m and 78 m). The traced outer wall line is used now.
2. On a two-storey house each floor got a full roof and a ground slab. Floors are now stacked on the stair drawn on both
   (UP below, DN above). The lower roof is what the upper floor leaves uncovered, and only the lowest storey has a slab.
3. Q5446 prints its eave as "450" over "EAVE -"; it was not read. It is read now, only with the word EAVE touching it.

| Q5446 | Before | Now | Printed on the plan |
|---|---|---|---|
| Ground roof, plan area without eaves | 148.9 m² | 48.7 m² | garage 36.40 + alfresco 12.00 = 48.4 m² |
| First-floor roof, plan area without eaves | 80.6 m² | 121.8 m² | 121.81 m² |
| Slab | 148.9 + 80.6 m² | 174.5 m² | 123.89 + 4.08 + 36.40 + 12.00 = 176.4 m² |
| Fascia, ground + first | 197.0 lm | 81.5 lm | not printed |

Acacia shows no roof pitch, material or eave, so it now has no fascia or gutter quantity. Its slab follows the outer wall
line (130.2 m², was 95.7 m²). Checklist items were added for floors that cannot be stacked and for an eave that was not read.
Lot16 and 3Laurel quantities do not change; their outer wall line comes from the native route, which this step does not use.

### Doors taken off the right walls (CL17, CL20, CL34, 19 December)

On plans read by the CAD review route (Q5446, Acacia) a door between a named room and an unnamed hall was called external,
because only one named room was found beside it. Its area then came off the outside cladding and not the inside walls. Room
outlines there also stop 65 to 90 mm short of the wall face while the skirting and wall steps looked 53 mm, so most doors
were never taken off (Q5446 first floor: 0.0 lm of doorways in the skirting).

* An opening is external when it is on the traced outer wall line, or opens onto a traced court. Windows are never moved inside.
* A room owns an opening when it runs along at least half of it within 130 mm. A room round the corner does not.

| | Before | Now |
|---|---|---|
| Q5446 first floor, dry skirting | 79.5 lm | 75.4 lm |
| Q5446 ground, dry skirting | 83.9 lm | 77.1 lm |
| Q5446 both floors, dry wall lining | 456.8 m² | 434.5 m² |
| Q5446 both floors, outside wall | 231.8 m² | 249.2 m² |
| Q5446 both floors, architraves | 117.2 lm | 161.5 lm |
| Acacia, dry skirting | 62.0 lm | 47.6 lm |

Openings with no printed height are now listed in the checklist (Q5446 9 + 11 windows, Acacia all 22): their area is still
inside the wall quantities. Known gap: Acacia's laundry door opens onto the part of the court that does not trace, so it is
read as internal. Lot16 and 3Laurel quantities do not change.

### Opening heights from the elevations and the schedule (CL14, CL19, 19 December)

`pb_residential_opening_heights.py` reads heights the plan does not print. Heights already printed on the plan are kept.

* Elevation: the openings along an outside wall and the frames on an elevation are lined up by width and spacing, as seen
  from outside. At least two places must agree, no other fit may be as good, and with only two places nothing between them may
  be unexplained. Each storey takes its own row. A printed size code (`DS1415`) that disagrees drops the height.
* Schedule: a frame's printed width and height go to the openings with its tag. With no tag read, a height is used only when
  every unplaced entry of that width has the same one and every frame of that width was read.

| Plan | Outside openings with a height before | Now | Check |
|---|---|---|---|
| Q5446 ground | 0 of 13 | 13 of 13 | 5 of the 5 size codes read agree (nominal hundreds) |
| Q5446 first floor | 0 of 11 | 11 of 11 | 7 of the 7 size codes read agree |
| Acacia | 0 of 15 | 15 of 15 | printed schedule sizes, two from the south elevation agree with the schedule within 3 mm |
| 3Laurel (check only) | printed | unchanged | 11 windows measured on the elevations are all within 3 mm of the printed height |

Wall areas now lose those openings: Q5446 outside wall 249.2 to 213.6 m², Acacia 210.2 to 156.1 m².
Still open: Acacia's 7 internal doors, for which no height is printed; they are on the checklist. Elevations drawn at another scale than the plan, and sets whose storeys cannot be stacked,
are not matched. 3Laurel and Lot16 have no traced outer ring on this route, so their unprinted hinged door heights stay open.

### Under 45 seconds a plan (CL40, 19 December)

On outlined plans the OCR engines stood idle while walls were traced. The next plan and the height and schedule sheets are now
read during that time. A reading is looked up by its exact pixels, so the engines, resolution and images are unchanged, and at
most 160 MB of images wait. The full Q5446 and Acacia reports are identical before and after, field by field.

| | Before | Now |
|---|---|---|
| Q5446, two floors | 95 to 97 s | 87 to 88 s (about 44 s a floor) |
| Acacia | 37 s | 34 s |
| Lot16 / 3Laurel | 35 / 44 s | 35 / 45 s |

Measured on one six-processor laptop on mains power. On battery it runs at well under half speed (3Laurel 113 s with the old and
the new code, Q5446 174 s old and 152 s new), so the 45 s figure holds on mains power only. A smaller host reads one image at a
time and is slower.

### Sliding doors, garage doors, angled walls, several plans on a sheet (CL02, CL07, CL16, CL18, 19 December)

Lot16, 3Laurel, Q5446 and Acacia replays: quantities, rooms, openings and totals identical; only audit fields were added.

- **Sliding robe doors and stackers** (`pb_residential_sliding_panels.py`): lapping panels between two jambs. A robe behind them,
  a door tag or the printed word names them; otherwise they go on the checklist. QECAD 8 robes and 2 linen doors, Tarneit 3 robes
  and 2 stackers.
- **Garage doors** (`pb_residential_garage_doors.py`): a wide doorway the plan calls sectional, panel lift, tilt or roller, or tags
  RD/GD. QECAD 2, Nat 1, Canterbury 1, Derbyshire 2.
- **Angled walls** (`pb_residential_angled_walls.py`): openings only. Noosa 0 to 5; several of its windows and all rooms between angled
  walls are still not read. No false result on the other plans.
- **Several floor plans on one sheet**: each is measured at its own scale and reported against the original sheet. No real sheet of
  this kind was found (cover pages with drawing lists and a "not to scale" brochure are left alone), so it was proved on a local
  test sheet made of two originals at 1:100 and 1:200: openings 19 of 19 and 23 of 25, widths the same as on their own sheets.
  Rooms on the half-size plan mostly do not trace, because wall line rules are in paper points; some room names are lost on the
  larger sheet. Sheets whose titles are drawn as outlines are not split.
- Corner glass: none of the extra plans has any, so nothing new was proved.

### Outer walls and rooms on other offices' plans (CL10, CL21, CL22, CL25, CL30, CL31, CL35, CL37, 19 December)

- An outer wall that was looked for and did not close no longer borrows the outline of the rooms. Outside wall, framing, slab
  edge, roof, eaves, fascia and gutter are left out and listed for review. Before, QECAD showed 258 m and Canterbury 175 m.
- Where the usual line weight leaves the wall open, it is read again at the sheet's own weight, leaving off tanks, pads and
  downpipes. It stands only when a printed overall agrees within 0.5 %. NatHERS: 18,921 x 15,860 mm against 18,920 x 15,860
  printed. Tarneit: width 11,227 against 11,230; its traced depth, 21,402, matches no printed overall.
- Wall faces closed across the openings part merged spaces and add or name rooms: Tarneit 4 spaces to 14, QECAD 18 spaces
  named, the NatHERS garage added. Q5446 and Acacia rooms are unchanged.
- NSW Manor Homes, two unit floors: living/kitchen/dining 45.9 and 43.2 m2 per unit, balconies 13.9 and 14.0 m2 set apart,
  BED 01 and both bathrooms traced, four D04 stacker doors at 4,100 mm as printed. The two living figures differ because
  one unit's cupboard is a separate unlabelled space. The outer wall is still unresolved, so outside quantities are left out.

### Heights, schedules, tiling and printed sizes (CL08, CL11, CL14, CL15, CL19, CL26, CL32-CL34, CL37, 19 December, later)

**Ceiling heights.** Tarneit, NatHERS, Derbyshire, Canterbury and QECAD had no wall areas because no height was read. It is now
read from the size drawn between a floor-level and a ceiling or plate label (Tarneit 2740, QECAD 2740, NatHERS 2500 lower and
2450 ground), from a ceiling plan's notes (Derbyshire 2700) or from the printed pitching height (Canterbury 2745). A storey takes
only its own height; a plan whose storey is not named takes none where the sheets differ.

**Schedule tables.** One opening to a line or one to a column, with sill and head where printed, also on untitled sheets and
sheets stored sideways. The printed tag decides. Without a tag, a height is used only where every entry of that width agrees; an
entry with an illegible height, or a tag given two sizes, rules itself out. An internal-door note covers internal doors only.

| Plan | Openings with a height, before | After | Outside wall net m2, before | After |
|---|---|---|---|---|
| Tarneit | 0 of 29 | 24 of 29 | 178.9 | 133.5 |
| Derbyshire | 3 of 19 | 13 of 19 | 212.5 | 186.0 |
| Canterbury | 1 of 28 | 22 of 28 | outer wall not traced | outer wall not traced |
| NatHERS ground | 13 of 25 | 14 of 25 | 160.1 | 160.1 |

**Wall tiles.** Tile areas are measured from the shapes the internal elevations draw, less windows. 3Laurel changes from an assumed
104.8 m2 to 34.4 m2. Shower waterproofing uses the same walls.

**Times** were taken with nothing else running, before the schedule tables were added. Runs since then shared the machine with tests.

### Whole rooms, sloping ceilings and the VR storeys (CL18, CL22, CL25, 19 December, latest)

A room is now the whole space between its wall faces, including robes and linen cupboards. A ceiling printed RAKED, RAKING, SLOPED or
SLOPING is measured on the slope at the pitch printed on the ceiling, else the plan's main pitch. An arrow ending in DN gives the fall.

| Plan | Floors m2 | Ceilings m2 | Inside walls m2 | Floor inside the outer wall not read |
|---|---|---|---|---|
| Lot 1732 | 218.83 | 217.45 | 523.44 (estimate) | 0 |
| Lot16 | 181.45 | 180.44 | 433.84 (estimate) | 0 |
| 3Laurel | 249.94 | 246.10 | 642.95 | 0 |
| QECAD | 251.21 | 246.03 | 756.92 | not checked, outer wall not traced |
| Q5446 (two storeys) | 266.47 | 262.65 | 703.33 | 6.81 |
| Derbyshire | 211.88 | 209.39 | 447.93 | 5.77 |
| Acacia | 97.59 | 95.78 | 189.64 | 14.54 |
| Tarneit | 177.35 | 173.51 | 619.40 | 14.03 |

Plans with floor not read show Needs review. These totals agree with themselves; only the 96 scored items are compared with a reference.

**Not done.** Walls under a sloping ceiling are measured to the standard height, so that total is marked Estimate and names the rooms.
NatHERS slopes only part of its open room, and all of it is taken as sloping. A printed second roof pitch is not yet used for the
roof area in the take-off.

**VR.** An upper storey stands over the ground floor where the stair drawn on both puts it. A plan with two printed pitches and arrowed
ceilings gets its split roof; ceilings falling down or to the right of the sheet still get the plain roof.

### Floor behind beds and benches, and closed roofs in VR (CL22, CL25, 19 December, later)

Floor inside the outer wall that no room reached now goes to the room it is open to, or is listed as a cupboard when it has wall all round.
The stair has its own row and is left out of the floor and ceiling totals. Replayed on ten plans: no plan counts a floor twice. Tarneit
(2.09 m2, two vanities) and Canterbury (3.98 m2, one space with no name) still have floor not read, so their totals show Needs review. QECAD and NatHERS outside walls are still held.

| Plan | Floors m2 | Ceilings m2 | Inside walls m2 | Outside walls m2 |
|---|---|---|---|---|
| 3Laurel | 249.94 | 246.10 | 642.95 | 184.53 |
| Lot 16 | 181.45 | 180.44 | 433.84 Estimate | 135.08 Estimate |
| Q5446 | 269.81 | 265.73 | 716.80 | 212.61 |
| Lot 1732 | 219.18 | 217.82 | 521.02 Estimate | 130.10 |
| Acacia | 107.32 | 105.33 | 238.65 | 119.37 |
| Derbyshire | 217.60 | 215.08 | 452.37 | 149.33 |
| Canterbury | 183.39 review | 181.26 review | 525.37 review | 144.19 |
| QECAD | 251.21 | 246.03 | 756.92 | held |
| NatHERS | 201.53 | 201.46 | 523.60 Estimate | held |
| Tarneit | 194.39 review | 190.60 review | 587.19 review | 135.26 |

**Corrected.** Acacia was marked Measured while its bathroom and laundry were in no total and its open courtyard was counted as floor and
ceiling. Room numbers missed on the whole sheet are now read again close up and named from the key; a space left without a name holds the
totals; a court open to the sky has its own row. Lot 16 and 3Laurel have no traced outer wall on this path, so the floor check cannot run
there and their rows say so.

**VR.** Gable ends are closed. Inside walls rise with a sloping ceiling. Every room shows a floor finish; where the plan prints none it is for
looks only and the take-off still says so. A house of several storeys gets hipped roofs with the printed eaves, over the top floor and
over any lower floor with nothing above it. **The roof shape is a stand-in:** hip or gable is not yet read from the elevations, so 3Laurel
shows a gable at the back where its plan draws a hip, and Lot 16 shows one roof where its plan draws several.
