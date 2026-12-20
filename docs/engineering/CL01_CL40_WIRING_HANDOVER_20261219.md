# CL01–CL40: what is on the branch and what is left to wire (19 December 2026)

Branch `antigravity/planreader-unified-main`, PR #5387 (draft). Detail and evidence for each item:
`CL01_CL40_RESIDENTIAL_ACCURACY_STATUS_20261218.md`.

## Already wired: do not build these again

`run_ordered_geometry(pdf)` in `pb_geometry_fixed_wall_pipeline.py` is the one entry point. Each floor plan page in its report
has a `residential_review`, built by `collect_candidate_evidence`. `pb_ordered_geometry_review_ui.py` already calls it and shows
the costing and the checklist. New this round, all inside that run:

| What | Where it comes from | Where to read it in `residential_review` |
|---|---|---|
| Sheet turned or skewed, drawings sharing a sheet | `pb_sheet_orientation.py`, `pb_sheet_drawing_isolation.py` | report `sheet_orientation`; page result |
| Scale against printed dimensions, sub-sums | `pb_residential_scale_chains.py` | `scale_chain_check`, `dimension_chain_sums`, `scale_set_by_dimensions` |
| Doors, windows, cavity sliders | `pb_residential_wall_gap_openings.py`, `pb_residential_swing_door_arcs.py` | `opening_completeness_audit.openings` |
| Inside or outside wall, rooms each opening is in | `pb_residential_opening_rules.py` | `wall_location`, `adjacent_room_ids` on each opening |
| Opening heights from elevations and schedule | `pb_residential_opening_heights.py` | `opening_height_mm`; its source in `height_evidence` |
| Stair voids, storeys above and below, roof per storey | `pb_residential_stair_wells.py`, `pb_residential_storey_footprints.py` | `roof_and_exterior`, `complete_trades` |
| Keyed bulkheads | `pb_residential_bulkhead_hatch.py` | `ceiling_features.keyed_bulkheads` |
| Everything the estimator must settle | `pb_unified_building_takeoff.py` | `discrepancy_review_checklist.items` |

Skylights with no printed size are separate: `pb_skylight_size_requests.py` publishes the ceiling with nothing taken off, and
`pb_planreader_v133_app.py` shows the size panel under the header on every page. It is wired.

## Left to wire

1. **App take-off table.** `pb_auto_geometry_v1219.py` fills `takeoff_rows` from its own opening, room, floor and ceiling producers.
   It does not read `residential_review`. The residential trades reach only the review screen, its exports and VR.
   Adding them needs one owner per quantity: Lot16 and 3Laurel already publish rows from the other producers, and a second row
   for the same thing is a duplicate (CL38).
2. **Checklist answers.** Sizes and heights typed against checklist items have no store, except skylights. The store and replay in
   `pb_skylight_size_requests.py` is the pattern to copy.
3. **Publication block (CL39).** These outputs carry `quantity_authorized=False` and `commercial_publishable=False`. Wiring must
   keep both flags and must not publish a quantity that has an open checklist item against it.

## Keep true when wiring

* Read the report; do not call the producers again. Each run shares one OCR and drawing cache.
* A missing height, scale or room name stays missing. Do not fill a default.
* Do not edit the geometry result inside the evidence step: the pipeline checks its digest and stops.
* `reference_takeoff.json` and the source PDFs are not to be edited. Maryborough and Frozen120 stay shelved.

## State

| Check | Result |
|---|---|
| 96 residential items | 92 within tolerance, 4 outside, 0 missed, 0 lineage conflicts. The official 96 also needs PRs #5272 and #5287 |
| Residential tests | All pass except two in `test_gpt2_original_doorway_jamb_source_chain.py` that need the Maryborough PDF |
| Time on mains power | Lot16 35 s, 3Laurel 45 s, Q5446 44 s a floor, Acacia 34 s |

Not done: robe sliders, stackers, roller doors, corner glass, angled walls, several floor plans at different scales on one sheet,
apartment living areas, and fresh checks of the items the status table marks "not rechecked".
