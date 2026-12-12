# Dimension-referenced stage: output contract (12 Dec 2026)

Producer: `pb_dimension_referenced_room_stage.run_stage`, called from `pb_new_source_trace_preview.source_native_trace_preview(..., dimension_reference_stage=True)` after `wall_room_topology_ready`. Summary key: `dimension_reference_stage`. Schema: `dimension_referenced_room_stage.v1`.

## Page scope (owner, 12 Dec)

The stage runs on floor-plan pages only. `stage_for_page` asks the existing `pb_source_floor_plan_page_scope` (or takes the caller's `floor_plan_page: bool`). Every other page is skipped without reading its dimensions: site, elevation, roof, slab, ceiling and finishes sheets, plus pages whose role is unproven. A skipped page returns `status: ABSTAINED` with `reason_codes: ["not_a_floor_plan_page"]`. `page_role` records the decision.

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
