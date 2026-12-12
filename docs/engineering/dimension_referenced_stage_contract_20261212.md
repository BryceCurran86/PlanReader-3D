# Dimension-referenced stage: output contract (12 Dec 2026)

Producer: `pb_dimension_referenced_room_stage.run_stage`, called from `pb_new_source_trace_preview.source_native_trace_preview(..., dimension_reference_stage=True)` after `wall_room_topology_ready`. Summary key: `dimension_reference_stage`. Schema: `dimension_referenced_room_stage.v1`.

## Page scope (owner, 12 Dec, as revised)

The owner replaced the floor-plan-only rule: horizontal dimensions come from every dimension-bearing plan sheet, and elevations and sections never supply them. `dimension_page_scope(decision)` reads the existing `pb_source_floor_plan_page_scope` decision (or the caller's `page_role=`):

| Scope | Sheets | What the stage does on that page |
|---|---|---|
| `structural_floor_plan` | positively classified floor plans, mixed sheets included | runs, against the tracer's own strips and rings |
| `companion_dimension_plan` | other horizontal plans: finishes & partitions (`other_drawing`), set-out, enlarged layouts, reflected ceiling, slab, structural | abstains (`companion_plan_consumed_by_its_floor_plan`); its figures are registered onto the floor plan instead, never traced as walls here |
| `not_a_horizontal_plan` | elevation, section, detail, schedule, legend, specification, roof | abstains (`not_a_floor_plan_page`) without reading dimensions |
| `page_role_unproven` | no decision, or unproven | abstains without reading dimensions |

**Mixed sheets** (`plan_view_isolation`). A sheet whose other views are only legends, schedules or notes is read whole, minus any resolved legend or schedule box. A sheet that also carries another drawing view (an elevation beside the plan) is read only inside its one resolved plan viewport; without one it abstains (`mixed_sheet_plan_viewport_unresolved`). Maryborough A110 and Lot16's floor plan are mixed with a legend only, so they are read whole.

**Companion registration** (`discover_companion_plans`, `register_companion`, `transform_companion`). Once per document (cached by source SHA), every page is classified from native titles; each companion-scope sheet is read with the existing extractor (consensus scale, figures, rail ticks, its long drawn lines). On the floor plan, each companion is registered by:

1. scale ratio from the two consensus scales;
2. for each quarter-turn, every axis-aligned companion figure votes for offsets that put **both** of its reference lines on traced wall faces at once; each axis's winner needs ≥ 3 figures and a clear margin over any rival more than 36 pt away;
3. an independent check: the two sheets' own long drawn lines must coincide at the registration (≥ 12 lines, ≥ 15 %, and ≥ 2× the identity transform and the registration nudged 24 pt each way); when a symmetric plan leaves several quarter-turns, the linework must pick one by 2×.

Only companion figures whose two reference lines both land on traced faces here are kept (ticks likewise); projected companion lines are never kept. Kept figures carry `companion_page_index`; lines carry `companion_page_indices`. Each attempt, registered or not, is in `companion_registrations` with its support, rivals and linework counts.

On the originals: Maryborough A140 (finishes & partitions) registers onto A110 at (−78, 0) pt, quarter-turn 0, with 616 of 1196 A140 long lines coinciding with A110 against ≤ 92 at any other tested offset; 12 of its 31 figures land on A110's traced faces. 3Laurel's slab plan registers at (−32.5, −116) pt with 41 of 68 figures. Every enlarged layout, site, grid, canopy and ceiling sheet abstains.

**Hook** (MAX's `pb_new_source_trace_preview`): pass the page's decision as `page_role=` and do not pre-exclude mixed sheets; the stage applies its own scope. `floor_plan_page: bool` still works (False skips, True marks a structural plan).

## Authority

Every block is diagnostic. The top level always carries:

```
diagnostic_only: true
takeoff_eligible: false
commercial_projection_allowed: false
physical_room_identity_issued: false
tracer_geometry_changed: false
```

The tracer's rings, strips, closures and PNG are the geometry of record. A consumer (Plan Mapper, measurement, VR) may draw these records or use them to rank and explain. It must not:

- treat a reference line as a wall;
- replace a ring with `reference_polygon_pdf_pts`;
- issue a quantity from any field here.

Promotion needs a separate authority binding.

## Coordinates

All points are native PDF points, in the same frame as `page.get_drawings()` and the canonical model. Millimetres come from the stage's own consensus scale (`scale.mm_per_pt`).

## Top-level fields

| Field | Meaning |
|---|---|
| `status` | `CANDIDATE`, `ABSTAINED` (no consensus scale, or no reference line on a traced face), or `ERROR` (the stage raised; the trace itself is unaffected). |
| `scale` | `{status: CONSENSUS/ABSTAINED/CONFLICT, mm_per_pt, support, figures_accepted, drawing_scale_denominator, rival_support}` |
| `figures[]` | Accepted figures: `{observation_id, text, value_mm, endpoints, small_figure, recovered_from_rail_gap}`. A figure is accepted only when its drawn length agrees with the consensus scale. |
| `reference_lines[]` | `{line_id, point, direction, role (labelled_endpoint/unlabelled_tick), observation_ids, status (FACE_BOUND/PROJECTED_UNAUTHENTICATED), bound_strip_keys, outer_bound, physical_wall_authenticated: false}` |
| `perimeter_registration` | Per axis: outer extent in mm, outer-bound reference lines, overall figure, and whether they agree. |
| `exterior_role_witness` | Outer edges of at least 600 mm, each witnessed or not by a figure drawn wholly outside the ring. Gives `status` (WITNESSED/PARTIAL/UNWITNESSED), the witnessed length fraction and the unwitnessed edges. `exterior_role_authenticated_here: false`. |
| `wall_thickness_evidence[]` | Small figures (at most 400 mm): `AUTHENTICATED_THICKNESS` with `strip_keys` when both reference lines lie on opposite faces of one strip, else `UNBOUND_SMALL_FIGURE`. `room_dimension: false` always. |
| `rings[]` | One row per tracer ring; see below. |
| `shared_walls[]` (CL15) | From the tracer's `edge_owner_ids`: `{owner_id, kind (shared_internal_wall/single_room_face/doorway_closure/wall_on_three_or_more_rings), ring_record_ids, room_names, both_room_identities_named, authenticated_thickness_mm}` |
| `boundary_gaps[]` | Open gaps of at most 3000 mm between collinear traced faces on one reference line, inside a ring: `{reference_line_id, start, end, gap_mm, strip_keys_either_side, ring_record_ids, room_names, status: OPEN_GAP_ON_REFERENCE_LINE, closed_here: false}` |
| `doorway_links[]` (CL17) | Every doorway closure the tracer used, with the exact polygon edge it forms on each ring: `{closure_id, polygon_edges[{ring_record_id, edge_index, start, end, length_mm}], ring_record_ids, room_names, kind (door_between_two_rooms / door_to_untraced_side), chord_width_mm, closure_created_here: false}` |
| `open_plan_rooms[]` (CL16) | Rings holding two or more distinct names, kept as one physical parent: `{physical_parent_ring_id, section_names, section_label_count, section_boundary_gap_candidates, doorway_closure_ids, dividing_wall_created: false, sections_split_here: false}` |
| `named_dimensions[]` | Names printed beside dimension lines (existing labelled-chain reader): `{room_name, observation_id, value_mm, ring_record_ids, spans_named_ring}` |

## Ring rows

The fields are:

- `ring_record_id`, `tracer_status`, `room_names`, `colour_rgb` (stable per ring id)
- `status`: `REFERENCE_CLOSED`, `REFERENCE_PARTIAL` or `NO_REFERENCE`
- `referenced_perimeter_fraction`, `vertex_count`, `rectangular`
- `edges[]`: `{start, end, length_pt, axis_aligned, reference_line_id}`, with `reference_corners[]` and `figured_spans[]`
- `tracer_area_m2_review`, `reference_polygon_pdf_pts`, `reference_area_m2_review`
- `wall_width_pocket` (true, false or null)
- `wall_junctions[]` (CL13): one per vertex, `{vertex, turn_deg, status (JUNCTION_AUTHENTICATED / WALL_JUNCTION_UNREFERENCED / DOORWAY_JAMB / JUNCTION_OWNER_UNKNOWN), junction_kind (two_wall_junction / same_wall_return / mixed), edge_owner_ids, reference_line_ids}`. A junction is authenticated when both edges are traced wall faces on face-bound reference lines that intersect at the vertex.
- `geometry_of_record: "tracer_ring"`, `takeoff_eligible: false`

`reference_polygon_pdf_pts` is present only when every edge is referenced. It is the ring's own edges re-intersected from their reference lines, never a rectangle fitted to the room.

## Suggested VR / Plan Mapper use

- **Overlay:** draw `reference_lines` in their ring's `colour_rgb` (dashed when `PROJECTED_UNAUTHENTICATED`), as the progress stage `dimension_reference_lines` does.
- **Review queue:**
  - rings that are `REFERENCE_PARTIAL` with a high `referenced_perimeter_fraction`;
  - `boundary_gaps`;
  - `exterior_role_witness.unwitnessed_edges`;
  - rings where `abs(reference_area_m2_review - tracer_area_m2_review)` is large.
- **Wall thickness hint:** `AUTHENTICATED_THICKNESS` rows give the drafter's own thickness for the named strips. Wall placement stays with the canonical strips.

## Animation frames (CL19)

`ANIMATION_FRAMES` lists five frames in order, with progress fractions between .560 and .580:

1. `dimension_figures`
2. `dimension_reference_lines`
3. `dimension_reference_faces`
4. `dimension_room_references`
5. `dimension_junctions_and_gaps`

`draw_stage_frame(canvas, result, name)` draws one frame. The tracer hook reports them in place of the single `dimension_reference_lines` snapshot:

```python
for name, fraction in ANIMATION_FRAMES:
    frame_canvas = _new_native_frame_canvas(stage_doc, document, page_index, frame)
    draw_stage_frame(frame_canvas, staged, name)
    _report(name, fraction, snapshot=frame_canvas)
```


## Raster plans (owner item 6, 12 December)

`stage_for_page(..., raster_segments=...)` takes an image-backed page's raster line candidates (the tracer's
`raster_source_trace.candidate_axis_segments_pdf_pts`). `raster_segment_strips` keeps axis-aligned candidates of at
least 600 mm and keys them `raster_line:<index>`; figured reference lines may bind to them exactly as to traced strips.
A binding is evidence only: the raster candidate stays "not wall or exterior", and no line or wall is authenticated.

Lot16 p3 (raster walls, vector dimensions): 1:100 consensus (26 support), 67 reference lines; 0 bound without the raster
candidates, 50 bound with them. Against shifted candidates (null): 48 of 67 at identity vs 19–39 shifted by 1.5–6 pt.

Wall thickness now needs two distinct faces under the two ends of a small figure, the figure's length apart (within
max(0.5 pt, 25 %)) and side by side: both faces of one traced strip, or two raster line candidates. One face under both
ends no longer counts. On 3Laurel the authenticated set is unchanged (44 of 50); five shared walls lose a contradictory
or neighbouring thickness (three had carried both 70 and 90 mm).

For MAX: on the raster route, pass `raster_segments=raster_trace.candidate_axis_segments_pdf_pts` when calling the stage.
