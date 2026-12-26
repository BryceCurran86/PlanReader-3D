# GPT04 / GPT05 — residential donor audit and controlling route

Scope: residential houses and apartments only. Maryborough, the untrusted
Frozen120 reference set and VR integration remain archived/deferred; no
historical implementation or signed evidence is deleted. This document audits
the structural controller and identifies reusable downstream donors. It is not
a quantity or deployment acceptance receipt.

## Observed architecture, decisions and authority

- The currently exposed ordered-review app button in
  `pb_planreader_3d_app.py` calls `pb_geometry_fixed_wall_pipeline.run_ordered_geometry`.
  The module's CLI invokes that same function. The older
  `pb_geometry_only_engine.trace_structural_document` is a separate diagnostic
  contract: its exterior preflight intentionally abstains on tiled raster pages.
  Preserve it for historical regression/review, not as an alternate launch path
  or fallback for residential ordered review.
- Both native and raster routes already reuse historical source-native
  producers. Their evidence differs, so do not force native vectors to be
  inferred from raster dimensions or create a new quantity engine.
- Native geometry replay validates the exterior candidate in
  `reviewed_outer`, then runs the historic room kernel for provisional wall,
  opening and room evidence, including hash-supported retries. Those internal
  probes are NOT the final room stage. Lock the resulting wall inventory before
  final typed opening and bounded-region reconstruction. Earlier opening and
  label evidence can be used to establish walls, not to publish quantities.
- Raster review independently validates original painted boundary transitions
  and a source pixel lattice. It cannot certify a physical exterior or that
  fixtures have all been removed. It locks a pixel wall inventory and uses
  source symbol thresholds/contact evidence before bounded components.
- Before GPT05 the two routes emitted different raw stage names and only the
  renderer consumed them. Final candidate acceptance now uses a common ordered
  checkpoint receipt. Unrecognised, reordered, duplicate or incomplete stage
  emissions, source/page mismatch, missing wall-lock digest or attempted
  authority escalation fail closed. The native controller hashes the same
  wall/fill rows used by the historical room builder before and after the
  final stage. The raster producer already validates its original inventory
  digest after the room stage. Review candidates remain explicitly
  noncommercial and unauthorised for quantities.
- These changes are orchestration only: no threshold, coordinate, room
  identity, door-size rule, dimension figure or hardcoded job-specific
  condition is introduced. The current source controls are comparison
  evidence, not inputs. Unverified historical rules are donors, not authority.

## GPT04 — donor inventory and disposition

Disposition **reuse** means directly called by the ordered controller or its
existing selected producer. **Retain** means available and reviewed as a
candidate donor; full original-source acceptance/production integration is not
claimed. Do not recreate a verified producer in the new review lane.

| Capability | Existing implementation / entry point | Disposition and remaining gate |
| --- | --- | --- |
| PDF page selection | `pb_source_floor_plan_page_scope.classify_source_floor_plan_pages` | Reuse. Positive floor-plan role required; unresolved pages must be visible. |
| Source modality | `pb_new_source_modality_router.classify_source_page_modality` | Reuse. Distinguish native from tiled raster before geometry. |
| Native path/word inventory | `pb_shared_native_vector_inventory.shared_native_drawings`, `shared_native_words` | Reuse. Preserve original path ordinals, no destructive PDF edits. |
| Typed drafting/finish cleanup | `pb_source_structural_cleanup.explicitly_nonwall_layer`, `pb_geometry_approved_interior.structural_rows`, `pb_layered_wall_doorway_room_ring_shadow.mask_native_outline_recovery_drawings` | Reuse. Full fixture exclusion remains GPT07/GPT19. |
| Native exterior and aperture continuity | `pb_new_exterior_wall_preflight.attempt_source_native_outer_wall_first`, `pb_geometry_exterior_checkpoint.exterior_checkpoint` | Reuse with fail-closed exterior evidence and replay. Physical exterior acceptance is separate GPT08. |
| Native wall/room kernel | `pb_next_wall_ring_preview.build_layered_wall_doorway_room_rings`, `pb_user_assisted_review_topology.BarrierRecorder` | Reuse. Provisional room probes do not publish; preserve real wall fills, wall strips, and holes. |
| Historic short-wall/paired-jamb recovery | `pb_source_historical_wall_recovery_review.dimension_gap_requests_native_review`, `accepts_paired_jamb_retry`, `accepts_dimension_gap_split` | Reuse, source-supported retry only. No hardcoded room counts. GPT11/12 resolve outstanding geometry. |
| Figured dimension/end-hash binding and companion registration | `pb_dimension_referenced_room_stage.stage_for_page`, `register_companion`, `wall_thickness_evidence` | Reuse. Preserve actual source-page evidence and unbound hashes; AG05/GPT10 validate. |
| Bounded position corrections | `pb_geometry_hash_correction.reconstruct_hash_geometry`, `pb_dimension_wall_position_review.propose_stage_wall_positions` | Reuse as correction review, not silently replacing the locked physical inventory. |
| Native aperture candidates | `pb_source_window_footprint_continuity.detect_exterior_window_footprint_bridges`, `pb_source_swing_door_footprint_continuity.detect_exterior_swing_door_footprint_bridges`, `pb_source_sliding_door_footprint_continuity.detect_exterior_sliding_door_footprint_bridges`, `pb_source_garage_door_footprint_continuity.detect_exterior_garage_door_footprint_bridges`, `pb_source_internal_swing_room_barrier.detect_source_internal_swing_room_barriers`, `pb_source_native_cavity_slider_jamb_shadow.match_source_native_cavity_sliders` | Reuse through `collect_openings`; AG06–AG13 own semantic accuracy, jamb rule and missing source opening hosts. |
| Raster boundary and source pixels | `pb_raster_perimeter_candidate.trace_source_raster_inside_face_candidate`, `trace_closed_inside_face_pixels`, `pb_new_raster_source_wall_trace.trace_source_raster_wall_lines` | Reuse; source-paint evidence is not physical exterior certification. |
| Raster short walls and contact repair | `pb_raster_hash_short_wall_review.review_short_hash_bands`, `pb_drawn_opening_symbol_shadow.find_drawn_openings`, `pb_raster_fixed_wall_contacts.recover_raster_contacts` | Reuse. Source-contact/threshold evidence only; retained rejections require review. |
| Final raster regions | `pb_raster_ordered_geometry_review.review_raster_ordered_geometry`, `_exact_component_polygon` | Reuse. Exact pixel-cell polygon fallback preserves holes and avoids losing invalid contours, not evidence of correct finish regions. |
| Final native regions/shared spaces | `pb_geometry_fixed_wall_pipeline.form_fixed_rooms`, `pb_geometry_shared_room_recovery.recover_historical_shared_rooms`, `pb_source_room_label_authority._normalized_room_line` | Reuse. Preserve unlabelled components and avoid invented separating walls; GPT15–20 remain. |
| Source-native canonical trace | `pb_canonical_source_trace_runtime.trace_canonical_source_page` | Retain existing legacy/ordinary app consumers and source-native preview infrastructure; GPT06/29 decide producer handoff and avoid repeat automatic tracing. Never claim the ordered diagnostic is a physical canonical seal. |
| Existing dimensional/height authority | `pb_measurement_input_authority`, `pb_wall_height_authority.build_wall_height_quantity` | Retain, AG04/05/14/15; must receive authenticated source-owned entities, not candidate PDF points. |
| Independent floor and ceiling measurement | `pb_live_floor_area_quantity_publication.publish_live_canonical_room_area_quantities`, `pb_live_ceiling_area_quantity_publication.publish_live_ceiling_area_quantities`, `pb_universal_raked_pitched_ceiling_issuer.measure_documented_raked_ceiling` | Retain, AG16/17/21/22; no assumption floor equals ceiling. |
| Finishes, flooring boundaries | `pb_universal_multisheet_material_binding.bind_multisheet_material_specifications`, `pb_live_floor_installation_costing.authenticate_original_finished_face_boundaries`, `authenticate_original_doorway_transitions`, `pb_bound_wall_finish_quantity_authority.SourceBoundWallFinishQuantityProducer` | Retain, AG18–20. Connect verified room/face/opening identities rather than compute a competing finish model. |
| Opening/gross/net wall quantities | `pb_live_opening_area_quantity_publication.publish_live_opening_area_quantities`, `pb_wall_gross_area_quantity.build_gross_wall_area_quantity`, `pb_wall_net_area_quantity.build_net_wall_area_quantity` | Retain, AG12/23. Nominal jamb width rule requires hosted opening, explicit exceptions and verified height; no guessed deductions. |
| Costing and VR | `pb_live_floor_installation_costing.project_live_floor_installation_work`, `pb_structural_costing_app.make_structural_costing_app`, `pb_vr_editor_scene_manifest.compile_editor_scene` | Retain; GPT28/32/33 later. VR deferred. |

This completes the architecture-level donor audit, not every implementation
audit or historic acceptance check. Downstream producer audit and production
reconnection are distinct assigned tasks. Reuse forward, not wholesale merge.

### Ordered-review completeness report

The ordered-review screen provides a per-document completeness report and
review-only CSV and PDF downloads. It lists the existing candidate schedule
rows and unresolved review observations without adding page or storey totals.
The source SHA and page or plan identity are retained. Even a schedule row
labelled `Measured` is a candidate here, not an authorised quantity. Every
set is excluded in this report because full source scope, applicable items,
physical and measurement authority, and customer acceptance are not established
by ordered review. An empty candidate list is not proof of zero work. Failed
schedule checks and potential storey overlaps remain visible as review holds.
When no electrical or plumbing fixtures are detected, the candidate count
remains unresolved rather than zero. Electrical observations deferred from an
upper storey remain unverified until their lower-storey accounting is checked.
Pages with unproven roles and classified floor-plan pages without a review
result are also listed as unresolved; neither implies that work is absent.
Classified non-floor-plan pages are listed because their applicable trade
evidence has not been independently reconciled in this report, even when some
evidence from those pages informed automatic review.
The screen does not combine candidate pages or multiply repeated-level plans
without reconciled physical identities, and does not offer bulk staging for
those unreconciled plans. The raw multi-page review also leaves storey
relationships and combined quantities unresolved; candidate page count does
not establish a building or storey count. Empty door, window and floor
observations remain unresolved rather than zero, and an opening area total is
withheld if any candidate opening lacks dimensions. Missing wet-room evidence
also remains unresolved; a mixed or unclosed wet room holds the waterproofing
total while retaining other room-level review candidates. Shower-wall
allowances and assumed heights remain estimates, not measured dimensions.

## GPT05 — controlling stage contract

`run_ordered_geometry` is the sole new residential ordered-review controller
called by the app and CLI. Its report includes a versioned controller, the
classification of every source page, and a common `pipeline_receipt` for each
selected floor-plan page. Mixed physical viewports are blocked; a bound floor
plan with legend alone is allowed.

1. Isolate selected original floor plan; bind source digest, page and modality.
2. Complete exterior source review (native reviewed candidate or source-paint
   raster witness). A failed exterior cannot launch final wall work.
3. Lock source wall inventory and dimension/hash evidence.
4. Collect typed opening candidates/contact thresholds.
5. Form and classify bounded-region candidates using locked wall inventory.

The controller enforces the ordered producer checkpoints at execution time.
Candidate results must agree with emitted checkpoints and preserve original
source identity and the wall lock. Earlier native topology probes and raster
hash observations remain internal evidence, not a finished room stage. The
receipt describes completed *review stages*, not authenticated physical
geometry; a blocked page has an explicit stop reason and no accepted candidate.
Raw producer stage names, geometric data and the existing overlay renderer
are retained. No source-specific pipeline branch is permitted; modality routes
are selected from original evidence, not project name.

Future downstream gates, presently blocked/deferred:
physical geometry authentication → metric dimensions/heights → materials and
finish boundaries → existing independent quantity issuers → costing/customer
publication. VR is deferred. The controller deliberately does not invoke
unfinished measurement stages, manufacture quantity authority, or change the
ordinary Analyse/legacy measurement route. GPT06 and GPT29 explicitly cover
deduplication and automatic Analyse integration; GPT24–26 cover independent
multi-plan reference verification.

## Acceptance

- Validate both source modalities, mixed sheet rejection, bad source, invalid
  stage sequence (including duplicates, missing/tampered stage receipts), wall
  mutation and authority escalation with targeted tests.
- Replay Lot16 and 3Laurel on original PDF bytes outside the repository.
  Compare all old output fields and PNG bytes with the same pre-change
  snapshot; the new controller receipt and page selection are additive.
- No old benchmark score/denominator change, no deployment, no private PDF,
  source coordinate dump or customer record committed. CI is source-free.

### Local verification receipt (17 Dec 2026)

- Focused existing geometry workflow test selection: **142 passed**.
- Lot16 original Rev E, tiled raster, selected PDF sheet 3: 14.804 s,
  15 opening candidates, 30 bounded region candidates, zero unbound recognised
  labels; all pre-existing report fields and room markup bytes identical to
  the restored pre-change local snapshot.
- 3Laurel original Rev 3, native vector, selected PDF sheet 3: 44.582 s,
  46 opening candidates, 29 bounded region candidates, zero unbound recognised
  labels; all pre-existing report fields and room markup bytes identical to
  the pre-change local snapshot. Native wall inventory retained.
- Both routes accepted the same five-stage review receipt; all downstream
  quantity/authentication gates remain blocked and VR deferred.
- Local unpacked snapshot was reconciled against all changed-file blob IDs
  of pre-change PR #5384 head dd6ed4baaeb3317873807f618d9578b439b8204a.
  Whole-tree exact archive provenance was not independently verified.
  Python 3.12.16 with repository-pinned Shapely 2.1.2, PyMuPDF 1.28.0,
  OpenCV 4.14.0 and NumPy 2.3.5. This is replay retention, not signed
  residential benchmark accuracy or production/CI approval.

## GPT06 — remove duplicate residential review work (17 Dec 2026)

Observed duplicate: the Plan Mapper ordered geometry expander ran the
document controller, then fell through to an independent automatic legacy
page trace. Changing a selected drawing could start a second geometry
producer even when the ordered document was already reviewed. The result
schemas are not interchangeable, so promoting the ordered topology to the
canonical quantity contract would be unsafe.

Implemented:
- Plan Mapper defaults to the residential ordered review mode. It returns
  before selected-page image generation, legacy canonical tracing, guided
  manual measurement tools and the old 3D preview. The existing guided/manual
  tools are still explicitly selectable and do not launch the ordered review.
  No old code or signed customer records removed; invalid mode fails closed.
- The same ordered document controller runs once on explicit launch. Page
  selection, display reruns and repeat requests reuse a session-private,
  bounded cache (existing SharedPdfGeometryCache, 6 entries/32 MiB). Report
  keys include exact source SHA, workspace/document scope, controller version,
  review-cache revision and runtime library version; cached JSON is immutable and decoded to a
  fresh object on read. An explicit Refresh intentionally recomputes; source
  changes invalidate admission. Only the selected candidate overlay is
  rendered, and repeated rendering is cached with the exact page-receipt
  digest. On abstention no competing geometry detector is called.
- Where storey stacking is unproven, fallback title reads use the same
  SHA-bound PDF bytes as the controller. A failed storey reconciliation
  stops the review instead of silently removing the overlap hold.
- Reused the existing bounded shared-native-inventory scope over the full
  ordered document execution (rather than only within the source preview).
  Exact untouched ordinary drawing/word extraction can now be shared across
  controller, exterior and interior consumers. No change to independent
  physical/metric source verification, OCR source authority, or geometry
  algorithms. Do not share differently configured/mutable input evidence.

Verification: 217 selected local tests passed, including duplicate launch
and overlay reuse, session/workspace/document isolation, changed original,
abstention/no fallback, attempted authority escalation, explicit legacy route
and unknown-mode rejection. Actual app dispatcher executed in an isolated
test; no full running Streamlit browser session or customer delivery tested.

| Original | Controller runtime | Observed raw drawing/word cache hits | Opening/region candidates | Full GPT05 report and PNG |
| --- | ---: | ---: | --- | --- |
| Lot16 (raster) | 13.743 s | 1 / 1 | 15 / 30 | identical |
| 3Laurel (native) | 43.298 s | 2 / 4 | 46 / 29 | identical |

Raw cache hit counts are observations inside the new run (not a measured
difference against the previous run). Runtime is one local observation, not
a general speedup benchmark. The main saving is avoiding an extra legacy
trace and repeating a complete ordered review on UI interaction.

GPT06 review-route consolidation is not GPT29 normal Analyse integration:
ordinary production/customer and legacy guided tools retain their original
canonical evidence contracts. Authenticating and wiring a single physical
measurement graph is still required; no quantities or VR access are promoted.
Maryborough and Frozen120 original-source benchmark remain shelved.

## GPT07 — Automatic nonstructural source cleanup (residential review)

Observed before change: the native exterior preview already uses original
outlined-lettering, named annotation, text-frame and anonymous drafting
exclusions. The separately replayed native interior only reused the
wheel-stop/fixture/grouped fallback plus named nonwall layers. Native
section/elevation marker layers were not explicitly excluded in that
interior pass. Raster review separated walls from thin line barriers but
had no positively corroborated detached printed-glyph exclusion. Flattened
image pixels do not identify semantic fixture, wall or aperture ownership.

Implemented:
- Native ordered interior reuses the existing historical glyph, annotation,
  text-frame, dimension/leader and sheet-frame donors rather than a new
  tracer. Exclude explicit section/elevation/detail markers in the interior
  mask. Preserve original path ordinals, original raw words/drawings, and
  protected wall/opening/typed-post evidence. Record exact excluded native
  path indices and per-stage counts. No new structural role is assigned.
- Raster ordered review can discard only barrier pixels belonging to a
  separately connected character-shaped island corroborated by multiple
  detached glyphs inside an original printed word box. No bounding-box paint
  erasure or deletion by colour/size alone. The existing wall inventory,
  short hash bands, exterior contour and aperture symbol boxes veto the
  exclusion; source pixels and opening readers stay unchanged. Ambiguous
  fixtures/ink explicitly remain unresolved. This is a barrier cleanup, not
  a physical wall classifier or proof that raster fixtures are gone.
- UI reports the actual exclusion count and the incomplete fixture review.
  Controller version v2 prevents older cached v1 results being reused.
  Exterior replay, locked walls, opening and region stage order is unchanged.

Private original-source replays: selected structural sheet 3 in both
documents, original source hashes unchanged, candidate-only review.

| Observation | Lot16 raster | 3Laurel native |
| --- | ---: | ---: |
| Source cleanup | 0 safely excluded glyph barrier pixels | 8,540 of 11,030 native paths excluded |
| Native additional exclusions | not applicable | 123 more than previous 8,417-path exclusion |
| Opening review candidates (before/after) | 15/15 | 46/46 |
| Bounded regions (before/after) | 30/30 | 29/29 |
| Unbound recognised labels | 0 | 0 |

3Laurel exclusions: 39 historical fixture/grouped paths, 1,127 named
annotation paths, 7,374 remaining typed nonwall paths. New interior
exclusion catches the additional view-marker paths. Native strip inventory
504→505 (one extra existing-source strip witness, no added wall area), fills
25→25. Exact geometric union symmetric difference zero for both wall
strips and fills. All 29 named/role-labelled region polygons have exact
geometry matches; accepted exterior and opening records unchanged. Lot16
wall digest, opening and region records unchanged. Both rendered candidate
PNG byte digests match GPT06. Counts and exact geometry retention are
regression controls, NOT an independently verified total room/door count.

Lot16 source inspection: no corroborated glyph barrier pixels could be
safely erased. Compact detached neutral-line components were not found in
the inspected building interior; do not assume fixtures therefore vanish.
Remaining raster fixture, joinery and ambiguous wall-like ink must be
resolved with positive symbol/source ownership rather than masking by room
labels or deleting all short lines. Native cleanup wired and original
retention verified; GPT07 **partial** overall pending safe raster semantic
fixture removal and independent structural review. No Maryborough or
Frozen120 source benchmark reactivation. No quantities, publication,
commercial authority or VR changes.

## Consolidated residential review — Antigravity AG01–AG25 + GPT04–GPT07

Reconciled all five Antigravity commits (head
`e9a38909f5903989332160fb8200d6f0bb0e9a30`) into the GPT geometry review
(head `36c415ca82d28d27f3e78bbd5f777a9d9140b000`). Preserve both histories
and one active ordered controller. The old door-candidate API and source
modality routing defaults remain unchanged; residential extensions require
explicit opt-in. The active ordered UI, not the superseded legacy route,
displays the evidence review.

Actual producer order: source role selection and cleanup, accepted exterior
review, fixed wall/hash inventory, typed apertures/contacts, bounded regions,
then companion-sheet evidence, dimension consensus/jamb audit, height/pitch/
finish observations, and raw region calculations. Producer callbacks are
recorded only when they execute. If the physical geometry is not accepted,
stop; if the read-only residential evidence step fails, preserve the accepted
geometry and report abstention. No evidence sidecar may mutate locked walls,
openings or region polygons. No quantities are authorised merely by a scale
consensus, a proposed jamb box, or a printed height. Independent physical
authentication remains the next gate. Nominal plate datums are not a
finished ceiling assignment; roof pitch alone is not room-ceiling pitch.
When equally supported dimension chains cannot agree on one scale, the
outlined-vector review abstains instead of selecting by input order or falling
back to a printed ratio, second reading, or scale bar.
No default plasterboard deduction, doorway threshold extension, or flat
ceiling fallback is enabled for ordered review. Existing donor math is
retained for future authenticated inputs.

Private original-source replays (unchanged source hashes; sheet 3 each):

| Retention control | Lot16 | 3Laurel |
| --- | ---: | ---: |
| Locked wall inventory digest | unchanged | unchanged |
| Existing opening IDs, kinds, labels, bounds and existing fields | 15/15 | 46/46 |
| Additional opening candidates | 10 | 0 |
| Exact existing region polygons and interior rings | 30/30 | 29/29 |
| Raw floor candidate regions | 15 | 25 |
| Explicitly unresolved regions | 15 | 4 |
| Raw floor candidate subtotal (m², not installed flooring) | 176.2201 | 245.0905 |
| Authorised finished floor, ceiling or wall totals | none | none |

Lot16 extends the source-symbol evidence with the entry, garage,
corner stacker, square-set open passage and six windows; these are review
candidates, not new topology thresholds. Previously recognised opening
fields remain identical; extra evidence is additive. Exact pantry and
laundry abbreviations label two existing regions without moving a boundary.
3Laurel exterior, wall inventory, openings, regions and native baseline
are unchanged. Counts are retention controls, not ground-truth counts.
The selected local regression suite passed 339 tests and one private-source
test skipped; the skipped test separately passed on the actual Lot16 PDF.
A compare-only independent reference review found remaining room area
differences, so no commercial or publication gate has been lifted.

Next single-engine work: authenticate references and faces for the discrepant
Lot16 bedroom/WIR polygons, resolve the whole L-shaped ensuite and separate
finish subregions, resolve narrow hall/fixture/short-wall ambiguities, review
every new aperture's true jamb hosts and the rejected obscured window, verify
companion-sheet spatial alignment, and then enable only source-supported
finished quantities. Complete 3Laurel independent references rather than
assuming previous benchmark totals are correct. Keep the prior engine
history; reuse individual proven modules as inputs become authenticated.
Maryborough, Frozen120, commercial releases and VR integration remain shelved.
